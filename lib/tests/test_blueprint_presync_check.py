"""Tests for blueprint_presync_check — verdict logic, rendering, API helpers (HTTP + revision lookups mocked)."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))

import blueprint_presync_check as p


class _Resp:
    def __init__(self, payload, status=200, link=""):
        self._p, self.status_code, self.headers = payload, status, {"Link": link}

    def json(self):
        if isinstance(self._p, Exception):
            raise self._p
        return self._p


def _change(atype="wiki_page", ctype="updated", locked=False, aid=1, name="N",
            url="https://c/courses/1/pages/my-page"):
    return {"asset_type": atype, "change_type": ctype, "locked": locked,
            "asset_id": aid, "asset_name": name, "html_url": url}


# --- _get / small helpers --------------------------------------------------

def test_get_paginates(monkeypatch):
    monkeypatch.setattr(p, "CANVAS_BASE_URL", "https://c.edu")
    pages = iter([_Resp([1], link='<https://c.edu/n>; rel="next"'), _Resp([2])])
    monkeypatch.setattr(p.requests, "get", lambda *a, **k: next(pages))
    assert p._get("/x") == [1, 2]


@pytest.mark.parametrize("resp", [_Resp([], status=500), _Resp(ValueError("bad"))])
def test_get_failures_return_none(monkeypatch, resp):
    monkeypatch.setattr(p.requests, "get", lambda *a, **k: resp)
    assert p._get("/x") is None


def test_get_network_error_returns_none(monkeypatch):
    def boom(*a, **k):
        raise ConnectionError()
    monkeypatch.setattr(p.requests, "get", boom)
    assert p._get("/x") is None


def test_section_ids(monkeypatch):
    monkeypatch.setattr(p, "_get", lambda *a, **k: [{"id": 1}, {"id": 2}, {}, "x"])
    assert p.get_section_ids("5") == ["1", "2"]
    monkeypatch.setattr(p, "_get", lambda *a, **k: {"err": 1})
    assert p.get_section_ids("5") == []
    monkeypatch.setattr(p, "_get", lambda *a, **k: None)
    assert p.get_section_ids("5") == []


def test_slug_from():
    assert p._slug_from({"html_url": "https://c/courses/1/pages/intro-page"}) == "intro-page"
    assert p._slug_from({"html_url": "https://c/courses/1/quizzes/3"}) is None
    assert p._slug_from({}) is None


# --- analyze_page ----------------------------------------------------------

def test_analyze_page_flags_only_local_edits(monkeypatch):
    bodies = {"s1": {"body": "behind"}, "s2": {"body": "local edit"}, "s3": None}
    monkeypatch.setattr(p, "get_page_revision_hashes", lambda bp, slug: {"H(behind)", "H(current)"})
    monkeypatch.setattr(p, "get_page_with_body", lambda sid, slug: bodies[sid])
    monkeypatch.setattr(p, "_hash", lambda body: f"H({body})")
    assert p.analyze_page("bp", "slug", ["s1", "s2", "s3"]) == ["s2"]


def test_analyze_page_no_revisions_is_silent(monkeypatch):
    monkeypatch.setattr(p, "get_page_revision_hashes", lambda *a: set())
    monkeypatch.setattr(p, "get_page_with_body", lambda *a: {"body": "x"})
    assert p.analyze_page("bp", "slug", ["s1"]) == []


# --- run_preflight ---------------------------------------------------------

def test_preflight_error(monkeypatch):
    monkeypatch.setattr(p, "get_unsynced_changes", lambda bp: None)
    assert p.run_preflight("bp", []) == {"verdict": "error"}


def test_preflight_nothing_pending(monkeypatch):
    monkeypatch.setattr(p, "get_unsynced_changes", lambda bp: [])
    r = p.run_preflight("bp", [])
    assert r["verdict"] == "nothing_pending" and r["pending"] == 0


def test_preflight_locked_and_non_content_are_other(monkeypatch):
    monkeypatch.setattr(p, "get_unsynced_changes", lambda bp: [
        _change(locked=True), _change(ctype="deleted"), _change(atype="web_link")])
    r = p.run_preflight("bp", ["s1"])
    assert r["verdict"] == "ready" and len(r["other"]) == 3
    assert "locked" in r["other"][0]["why"]
    assert "not a content overwrite" in r["other"][1]["why"]
    assert "not content-evaluated" in r["other"][2]["why"]


def test_preflight_page_local_edit_is_at_risk(monkeypatch):
    monkeypatch.setattr(p, "get_unsynced_changes", lambda bp: [_change()])
    monkeypatch.setattr(p, "analyze_page", lambda bp, slug, secs: ["s2"])
    r = p.run_preflight("bp", ["s1", "s2"])
    assert r["verdict"] == "at_risk"
    assert r["at_risk"][0]["sections_local_edit"] == ["s2"]


def test_preflight_page_merely_behind_is_ready(monkeypatch):
    monkeypatch.setattr(p, "get_unsynced_changes", lambda bp: [_change()])
    monkeypatch.setattr(p, "analyze_page", lambda *a: [])
    r = p.run_preflight("bp", ["s1"])
    assert r["verdict"] == "ready" and r["at_risk"] == [] and r["other"] == []


def test_preflight_page_without_slug_not_analyzed(monkeypatch):
    monkeypatch.setattr(p, "get_unsynced_changes", lambda bp: [_change(url="")])

    def must_not_call(*a):
        raise AssertionError("analyze_page called without slug")

    monkeypatch.setattr(p, "analyze_page", must_not_call)
    assert p.run_preflight("bp", ["s1"])["verdict"] == "ready"


def test_preflight_unverifiable_gives_review_and_at_risk_outranks(monkeypatch):
    changes = [_change(atype="assignment", aid=2)]
    monkeypatch.setattr(p, "get_unsynced_changes", lambda bp: changes)
    assert p.run_preflight("bp", [])["verdict"] == "review"
    changes.append(_change())
    monkeypatch.setattr(p, "analyze_page", lambda *a: ["s1"])
    r = p.run_preflight("bp", ["s1"])
    assert r["verdict"] == "at_risk" and len(r["unverifiable"]) == 1


# --- rendering -------------------------------------------------------------

def test_lock_lines_known_and_unknown():
    recs = [{"asset_type": "wiki_page", "asset_id": 1, "asset_name": "P"},
            {"asset_type": "quizzes::quiz", "asset_id": 2, "asset_name": "Q"},
            {"asset_type": "Mystery", "asset_id": 3, "asset_name": "M"}]
    text = "\n".join(p._lock_lines("BP", recs))
    assert "content_type=wiki_page" in text and "content_type=quiz" in text
    assert "no restrict_item content_type for asset_type 'Mystery'" in text


def test_render_nothing_pending():
    lines = p._render("5", {"verdict": "nothing_pending", "pending": 0}, False, "T")
    assert "NOTHING_PENDING" in "\n".join(lines)
    assert lines[-1].startswith("No pending unsynced")


def _res(**kw):
    base = {"verdict": "ready", "pending": 1, "at_risk": [], "unverifiable": [], "other": []}
    base.update(kw)
    return base


def test_render_ready_message_and_other_count():
    text = "\n".join(p._render("5", _res(other=[{}, {}]), False, "T"))
    assert "No unlocked content changes at risk" in text
    assert "(2 pending change(s) not at risk" in text


def test_render_at_risk_and_suggest_locks():
    rec = {"asset_name": "Pg", "asset_type": "wiki_page", "asset_id": 1,
           "sections_local_edit": ["s1", "s2"]}
    unv = {"asset_name": "Asg", "asset_type": "assignment", "asset_id": 2}
    r = _res(verdict="at_risk", at_risk=[rec], unverifiable=[unv])
    text = "\n".join(p._render("5", r, False, "T"))
    assert "WILL BE SKIPPED" in text and "s1, s2" in text and "CAN'T PRE-VERIFY" in text
    assert "--suggest-locks" not in text
    text = "\n".join(p._render("5", r, True, "T"))
    assert "--suggest-locks" in text and "precautionary" in text
    assert "content_type=wiki_page" in text and "content_type=assignment" in text


# --- _write_report ---------------------------------------------------------

def test_write_report_md_triggers_pdf_pair(tmp_path, monkeypatch):
    import _md_to_pdf
    called = []
    monkeypatch.setattr(_md_to_pdf, "render_pair", lambda path: called.append(path))
    md = tmp_path / "r.md"
    p._write_report(md, "body")
    assert md.read_text() == "body\n" and called == [md]


def test_write_report_non_md_skips_pdf(tmp_path, monkeypatch):
    import _md_to_pdf
    monkeypatch.setattr(_md_to_pdf, "render_pair",
                        lambda path: (_ for _ in ()).throw(AssertionError("should not render")))
    p._write_report(tmp_path / "r.txt", "body")

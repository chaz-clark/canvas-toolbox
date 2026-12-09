"""Tests for course_alignment_audit — outcome↔criterion↔module chain (pure logic; HTTP mocked)."""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))

import course_alignment_audit as c


class _Resp:
    def __init__(self, payload, status=200, link=""):
        self._p, self.status_code, self.headers = payload, status, {"Link": link}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self):
        return self._p


# --- extract_criterion_outcome_id -----------------------------------------

@pytest.mark.parametrize("crit,expected", [
    ({"learning_outcome_id": 5}, 5),
    ({"learning_outcome_id": "7"}, 7),
    ({"outcome_id": 9}, 9),
    ({"learning_outcome_id": "abc", "outcome_id": 3}, 3),  # bad primary falls through
    ({"learning_outcome_id": None}, None),
    ({"learning_outcome_id": 0}, None),
    ({}, None),
])
def test_extract_criterion_outcome_id(crit, expected):
    assert c.extract_criterion_outcome_id(crit) == expected


# --- _significant_tokens ---------------------------------------------------

def test_significant_tokens_strips_html_stopwords_short():
    toks = c._significant_tokens("<p>The students will ANALYZE data-driven models</p>")
    assert toks == {"analyze", "data-driven", "models"}


def test_significant_tokens_empty():
    assert c._significant_tokens("") == set()
    assert c._significant_tokens(None) == set()


# --- HTTP helpers ----------------------------------------------------------

def test_get_returns_none_on_error(monkeypatch, capsys):
    monkeypatch.setattr(c.requests, "get", lambda *a, **k: _Resp({}, status=500))
    assert c._get("/x") is None
    assert "WARN: GET /x failed" in capsys.readouterr().err


def test_get_ok(monkeypatch):
    monkeypatch.setattr(c.requests, "get", lambda *a, **k: _Resp({"a": 1}))
    assert c._get("/x") == {"a": 1}


def test_get_paged_follows_next(monkeypatch):
    pages = iter([_Resp([1], link='<https://c/n>; rel="next"'), _Resp([2])])
    monkeypatch.setattr(c.requests, "get", lambda *a, **k: next(pages))
    assert c._get_paged("/x") == [1, 2]


def test_get_paged_non_list_wrapped_and_error_stops(monkeypatch):
    monkeypatch.setattr(c.requests, "get", lambda *a, **k: _Resp({"id": 1}))
    assert c._get_paged("/x") == [{"id": 1}]
    monkeypatch.setattr(c.requests, "get", lambda *a, **k: _Resp([], status=500))
    assert c._get_paged("/x") == []


# --- module overviews ------------------------------------------------------

def test_pull_module_overviews(monkeypatch):
    modules = [
        {"id": 1, "name": "M1", "position": 1, "items": [
            {"type": "Page", "page_url": "intro"},
            {"type": "Page"},                    # no page_url -> skipped
            {"type": "Assignment", "page_url": "no"},
        ]},
        {"id": 2, "name": "M2"},
    ]
    monkeypatch.setattr(c, "_get_paged", lambda *a, **k: modules)
    monkeypatch.setattr(c, "_get", lambda path, params=None:
                        {"body": "<b>Regression analysis</b>"} if path.endswith("/intro") else None)
    out = c.pull_module_overviews("5")
    assert out[0]["tokens"] == {"regression", "analysis"}
    assert out[1]["text"] == "" and out[1]["tokens"] == set()


def test_local_module_overviews(tmp_path):
    (tmp_path / "wk1").mkdir()
    (tmp_path / "wk1" / "b.html").write_text("<p>second page</p>")
    (tmp_path / "wk1" / "a.html").write_text("<p>first page</p>")
    course = SimpleNamespace(dir=tmp_path, modules=[
        SimpleNamespace(slug="wk1", title="Week 1", meta={"position": 4}),
        SimpleNamespace(slug="wk2", title="Week 2", meta={}),
    ])
    out = c.local_module_overviews(course)
    assert out[0]["id"] == "wk1" and out[0]["position"] == 4
    assert out[0]["text"].index("first") < out[0]["text"].index("second")  # sorted files
    assert out[1]["position"] == 1 and out[1]["text"] == ""


# --- audit_alignment -------------------------------------------------------

def _clo(id_, desc="", title=""):
    return {"id": id_, "description": desc, "title": title}


def _mod(id_, name, text):
    return {"id": id_, "name": name, "tokens": c._significant_tokens(text)}


def test_audit_no_outcomes_unverified():
    r = c.audit_alignment([], [], [])
    assert r["verdict"] == "unverified" and "no course outcomes" in r["reason"]
    r = c.audit_alignment([{"description": "no id"}], [], [])
    assert r["verdict"] == "unverified"


def test_audit_complete_chain():
    clos = [_clo(1, "Analyze regression models using statistical software", "CLO1")]
    asg = [{"id": 10, "name": "HW", "rubric": [
        {"id": "c1", "description": "Model fit", "learning_outcome_id": 1}]}]
    mods = [_mod("m1", "Modeling", "regression models statistical analysis software")]
    r = c.audit_alignment(clos, asg, mods)
    assert r["verdict"] == "complete"
    o = r["outcomes"][0]
    assert o["status"] == "covered" and o["short_description"] == "CLO1"
    assert o["linked_criteria"][0]["assignment_name"] == "HW"
    assert o["plausible_modules"][0]["module_name"] == "Modeling"
    assert r["criteria"][0]["status"] == "linked"


def test_audit_orphan_outcome_and_criterion_partial():
    clos = [_clo(1, "Analyze regression models"), _clo(2, "Design experiments")]
    asg = [{"id": 10, "name": "HW", "rubric": [
        {"id": "c1", "description": "A", "learning_outcome_id": 1},
        {"id": "c2", "description": "B"},                       # orphan criterion
        {"id": "c3", "description": "C", "learning_outcome_id": 999},  # unknown outcome
    ]}]
    r = c.audit_alignment(clos, asg, [])
    assert r["verdict"] == "partial"
    assert r["orphan_outcome_count"] == 1       # outcome 2
    assert r["orphan_criterion_count"] == 2     # c2 + c3
    statuses = {o["id"]: o["status"] for o in r["outcomes"]}
    assert statuses == {1: "untaught_outcome", 2: "orphan_outcome"}
    assert r["untaught_outcome_count"] == 1


def test_audit_untaught_is_advisory_only():
    clos = [_clo(1, "Analyze regression models")]
    asg = [{"id": 1, "name": "A", "rubric": [{"id": "c", "learning_outcome_id": 1}]}]
    r = c.audit_alignment(clos, asg, [_mod("m", "Unrelated", "gardening")])
    assert r["verdict"] == "complete" and r["untaught_outcome_count"] == 1


def test_audit_module_match_needs_three_shared_tokens():
    clos = [_clo(1, "Analyze regression models")]
    asg = [{"id": 1, "name": "A", "rubric": [{"id": "c", "learning_outcome_id": 1}]}]
    r = c.audit_alignment(clos, asg, [_mod("m", "Two", "regression models only")])
    assert r["outcomes"][0]["plausible_modules"] == []


def test_audit_string_cartridge_ids_preserved():
    clos = [_clo("g126f5", "Analyze regression models")]
    asg = [{"id": 1, "name": "A", "rubric": [{"id": "c", "outcome_id": "g126f5"}]}]
    r = c.audit_alignment(clos, asg, [])
    # string id isn't numeric so extract_criterion_outcome_id coerces via int() and fails -> orphan
    assert r["outcomes"][0]["id"] == "g126f5"
    assert r["criteria"][0]["status"] == "orphan_criterion"


def test_audit_numeric_string_clo_id_coerced():
    r = c.audit_alignment([_clo("4", "x")], [{"id": 1, "rubric": [
        {"id": "c", "learning_outcome_id": 4}]}], [])
    assert r["outcomes"][0]["id"] == 4 and r["outcomes"][0]["linked_criteria"]


def test_audit_non_list_rubric_ignored():
    r = c.audit_alignment([_clo(1, "x")], [{"id": 1, "rubric": None}, {"id": 2, "rubric": "bad"}], [])
    assert r["criteria"] == [] and r["verdict"] == "partial"


# --- rendering -------------------------------------------------------------

def _full_result():
    clos = [
        _clo(1, "Analyze regression models using statistical software", "Covered CLO"),
        _clo(2, "Design experiments carefully", "Orphan CLO"),
        _clo(3, "Evaluate ethical implications thoroughly", "Untaught CLO"),
    ]
    asg = [{"id": 10, "name": "HW1", "rubric": [
        {"id": "a", "description": "Model fit", "learning_outcome_id": 1},
        {"id": "b", "description": "Ethics essay", "learning_outcome_id": 3},
        {"id": "c", "description": "Neat formatting"},
    ]}]
    mods = [_mod("m1", "Modeling", "regression models statistical software analysis")]
    return c.audit_alignment(clos, asg, mods)


def test_render_markdown_unverified():
    res = c.audit_alignment([], [], [])
    text = "\n".join(c._render_markdown("1", "Course", res, False, "T"))
    assert "unverified" in text and "## Summary" not in text


def test_render_markdown_sections():
    text = "\n".join(c._render_markdown("1", "Course X", _full_result(), False, "TS"))
    assert "# Course Alignment Audit — Course X" in text and "**Generated:** TS" in text
    assert "## ⛔ Orphan outcomes" in text and "Orphan CLO (id=2)" in text
    assert "## ⛔ Orphan criteria" in text and "Neat formatting" in text and "### HW1" in text
    assert "## ⚠ Untaught outcomes" in text and "Untaught CLO" in text
    assert "Covered outcomes" not in text            # only in detailed mode
    assert "`alignment_chain`: **partial**" in text
    assert "**2** of 3 criteria linked" in text


def test_render_markdown_detailed_includes_covered():
    text = "\n".join(c._render_markdown("1", "C", _full_result(), True, "T"))
    assert "## ✅ Covered outcomes" in text and "Covered CLO (id=1)" in text
    assert "_HW1:_ Model fit" in text and "Modeling" in text


def test_render_json_summary():
    res = _full_result()
    out = c._render_json("1", "C", res, "T")
    assert out["tool"] == "course_alignment_audit"
    assert out["verdict"] == out["alignment_chain"] == "partial"
    assert out["summary"] == {
        "outcome_count": 3, "criterion_count": 3, "linked_criteria_count": 2,
        "orphan_outcomes": 1, "orphan_criteria": 1, "untaught_outcomes_soft": 1,
    }


def test_write_report_md_and_non_md(tmp_path, monkeypatch):
    import _md_to_pdf
    called = []
    monkeypatch.setattr(_md_to_pdf, "render_pair", lambda p: called.append(p))
    c._write_report(tmp_path / "r.md", "body")
    c._write_report(tmp_path / "r.json", "{}")
    assert (tmp_path / "r.md").read_text() == "body\n"
    assert called == [tmp_path / "r.md"]

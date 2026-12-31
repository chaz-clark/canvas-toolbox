"""Tier 1 — blueprint_exception_report: post-sync exception severity + lock script (BYU-59).

Read-only report tool; classification/rendering/subscription helpers tested
with stubbed HTTP (no credentials).
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import blueprint_exception_report as R  # noqa: E402


@pytest.mark.parametrize("kind,sev", [
    ("due_dates", "PASS"), ("availability_dates", "PASS"),
    ("points", "WARN"), ("state", "WARN"), ("settings", "WARN"),
    ("content", "FAIL"), ("deleted", "FAIL"),
    ("brand_new_kind", "WARN"),  # unknown → surfaced as WARN, never dropped
])
def test_classify(kind, sev):
    assert R._classify(kind) == sev


def _item(name, atype, aid, *kinds):
    return {"asset_name": name, "asset_type": atype, "asset_id": aid,
            "exceptions": [{"conflicting_changes": list(kinds)}]}


def test_section_verdict_is_worst_case():
    assert R._section_verdict([]) == "PASS"
    assert R._section_verdict([_item("a", "Assignment", 1, "due_dates")]) == "PASS"
    assert R._section_verdict([_item("a", "Assignment", 1, "points"),
                               _item("b", "Assignment", 2, "due_dates")]) == "WARN"
    assert R._section_verdict([_item("a", "Assignment", 1, "points"),
                               _item("b", "WikiPage", 2, "content")]) == "FAIL"
    assert R._section_verdict([{"exceptions": None}, {}]) == "PASS"


def test_format_lock_curl_contains_restrict_params():
    s = R._format_lock_curl("415130", "wiki_page", 77)
    assert "/courses/415130/blueprint_templates/default/restrict_item" in s
    assert "content_type=wiki_page" in s and "content_id=77" in s
    assert "restricted=true" in s and "restrictions[content]=true" in s
    assert "$CANVAS_API_TOKEN" in s and "Bearer tok" not in s  # never inlines a real token


def test_block_no_exceptions():
    verdict, lines, locks = R.build_section_block("Sec A", "5", [{"asset_name": "x"}], True, "1")
    assert verdict == "PASS" and "No exceptions reported." in lines[-1] and locks == []


def test_block_groups_by_type_sorted_by_count():
    items = [_item("a", "Assignment", 1, "points"), _item("b", "Assignment", 2, "points"),
             _item("c", "WikiPage", 3, "content")]
    verdict, lines, locks = R.build_section_block("Sec A", "5", items, False, "1")
    text = "\n".join(lines)
    assert verdict == "FAIL" and "SEC A (course 5)" in lines[0]
    assert text.index("[WARN] points × 2") < text.index("[FAIL] content × 1")
    assert "3 exception(s) across 2 type(s)" in text
    assert locks == []  # suggest_locks off


def test_block_truncates_after_twenty():
    items = [_item(f"n{i}", "Assignment", i, "points") for i in range(25)]
    _, lines, _ = R.build_section_block("S", "5", items, False, "1")
    assert any("… and 5 more" in ln for ln in lines)


def test_suggest_locks_only_for_content_and_deleted_with_known_types():
    items = [
        _item("Page", "WikiPage", 3, "content"),
        _item("Gone", "Quizzes::Quiz", 4, "deleted"),
        _item("Weird", "MysteryType", 5, "content"),
        _item("Pts", "Assignment", 6, "points"),       # WARN-only: no lock suggested
        _item("NoId", "Assignment", None, "content"),   # missing id: skip-suggest
    ]
    _, _, locks = R.build_section_block("S", "5", items, True, "415130")
    joined = "\n".join(locks)
    assert "content_type=wiki_page" in joined and "content_id=3" in joined
    assert "content_type=quiz" in joined and "content_id=4" in joined
    assert "content_id=6" not in joined
    assert joined.count("SKIP-SUGGEST") == 2  # MysteryType + the item with no id


class _Resp:
    def __init__(self, body, status=200):
        self._b, self.status_code = body, status

    def json(self):
        if isinstance(self._b, Exception):
            raise self._b
        return self._b


@pytest.fixture
def http(monkeypatch):
    monkeypatch.setattr(R, "CANVAS_BASE_URL", "https://c")
    box = {"resp": _Resp([])}

    def fake(url, **kw):
        if isinstance(box["resp"], Exception):
            raise box["resp"]
        return box["resp"]

    monkeypatch.setattr(R.requests, "get", fake)
    return box


def test_classify_subscription_ok(http):
    http["resp"] = _Resp([{"id": 321}])
    assert R.classify_subscription("5", {"5"}) == ("ok", 321)


@pytest.mark.parametrize("resp", [_Resp([], 403), _Resp([]), _Resp(ValueError("bad json")),
                                  OSError("down")])
def test_classify_subscription_associated_but_unreadable(http, resp):
    http["resp"] = resp
    assert R.classify_subscription("5", {"5"}) == ("unreadable", None)


def test_classify_subscription_not_associated(http):
    http["resp"] = _Resp([], 403)
    assert R.classify_subscription("5", {"6"}) == ("not_associated", None)
    http["resp"] = OSError("down")
    assert R.classify_subscription("5", set()) == ("not_associated", None)


def test_most_recent_migration_picks_max_created_at(monkeypatch):
    monkeypatch.setattr(R, "_get", lambda ep, params=None: [
        {"id": 1, "created_at": "2026-01-01T00:00:00Z"},
        {"id": 3, "created_at": "2026-03-01T00:00:00Z"},
        {"id": 2, "created_at": "2026-02-01T00:00:00Z"},
    ])
    assert R.get_most_recent_migration("1") == (3, "2026-03-01T00:00:00Z")
    monkeypatch.setattr(R, "_get", lambda ep, params=None: [])
    assert R.get_most_recent_migration("1") == (None, None)
    monkeypatch.setattr(R, "_get", lambda ep, params=None: None)  # unread isn't "none"
    with pytest.raises(SystemExit):
        R.get_most_recent_migration("1")


def test_subscription_id_and_associated_ids(monkeypatch):
    monkeypatch.setattr(R, "_get", lambda ep, params=None: [{"id": 9}])
    assert R.get_subscription_id("5") == 9
    monkeypatch.setattr(R, "_get", lambda ep, params=None: None)
    assert R.get_subscription_id("5") is None
    monkeypatch.setattr(R, "_get", lambda ep, params=None: [{"id": 5}, {"id": None}, "x"])
    assert R.get_blueprint_associated_ids("1") == {"5"}
    monkeypatch.setattr(R, "_get", lambda ep, params=None: {"not": "list"})
    assert R.get_blueprint_associated_ids("1") == set()

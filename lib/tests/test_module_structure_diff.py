"""Tests for module_structure_diff — slug/requirement helpers, env check, fetch_course (HTTP mocked)."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))

import module_structure_diff as m


class _Resp:
    def __init__(self, payload, link="", status=200, text=""):
        self._p, self.headers, self.status_code, self.text = payload, {"Link": link}, status, text

    def json(self):
        return self._p


def test_slug():
    assert m._slug("Week 1: Intro & Setup!") == "week-1-intro-setup"
    assert m._slug("  A__B  C ") == "a-b-c"
    assert m._slug(None) == ""
    assert len(m._slug("x" * 200)) == 80


def test_requirement_mode():
    assert m._requirement_mode({"requirement_count": 1}) == "one"
    assert m._requirement_mode({"requirement_count": 3}) == "all"
    assert m._requirement_mode({}) == "all"


def test_item_req():
    assert m._item_req({}) == "—"
    assert m._item_req({"completion_requirement": None}) == "—"
    assert m._item_req({"completion_requirement": {"type": "must_view"}}) == "must_view"
    assert m._item_req(
        {"completion_requirement": {"type": "min_score", "min_score": 80}}) == "min_score>=80"
    assert m._item_req({"completion_requirement": {"foo": 1}}) == "?"


def test_headers_uses_bearer(monkeypatch):
    monkeypatch.setattr(m, "CANVAS_API_TOKEN", "abc")
    assert m._headers() == {"Authorization": "Bearer abc"}


def test_check_env_exits_listing_missing(monkeypatch, capsys):
    monkeypatch.setattr(m, "CANVAS_BASE_URL", "https://")
    monkeypatch.setattr(m, "CANVAS_API_TOKEN", "")
    monkeypatch.setattr(m, "MASTER_COURSE_ID", "1")
    monkeypatch.setattr(m, "BLUEPRINT_COURSE_ID", "")
    with pytest.raises(SystemExit) as e:
        m._check_env()
    assert e.value.code == 1
    out = capsys.readouterr().out
    assert "CANVAS_BASE_URL" in out and "CANVAS_API_TOKEN" in out
    assert "BLUEPRINT_COURSE_ID" in out and "MASTER_COURSE_ID" not in out


def test_check_env_ok(monkeypatch):
    monkeypatch.setattr(m, "CANVAS_BASE_URL", "https://c.edu")
    monkeypatch.setattr(m, "CANVAS_API_TOKEN", "t")
    monkeypatch.setattr(m, "MASTER_COURSE_ID", "1")
    monkeypatch.setattr(m, "BLUEPRINT_COURSE_ID", "2")
    m._check_env()  # no exit


def test_get_paginates(monkeypatch):
    monkeypatch.setattr(m, "CANVAS_BASE_URL", "https://c.edu")
    pages = [
        _Resp([1], link='<https://c.edu/api/v1/n?page=2>; rel="next", <x>; rel="last"'),
        _Resp([2]),
    ]
    it = iter(pages)
    monkeypatch.setattr(m.requests, "get", lambda *a, **k: next(it))
    assert m._get("/x") == [1, 2]


def test_get_returns_dict_directly(monkeypatch):
    monkeypatch.setattr(m.requests, "get", lambda *a, **k: _Resp({"id": 1}))
    assert m._get("/x") == {"id": 1}


def test_get_exits_on_http_error(monkeypatch, capsys):
    monkeypatch.setattr(m.requests, "get",
                        lambda *a, **k: _Resp(None, status=404, text="nope"))
    with pytest.raises(SystemExit):
        m._get("/x")
    assert "404" in capsys.readouterr().out


def test_fetch_course_builds_structure(monkeypatch):
    modules = [
        {"id": 1, "name": "Week 1", "position": 1, "require_sequential_progress": True,
         "requirement_count": 1},
        {"id": 2, "name": "Week 2", "position": 2, "prerequisite_module_ids": [1, 99]},
    ]
    items = {
        1: [{"title": "Read Me", "type": "Page",
             "completion_requirement": {"type": "must_view"}}],
        2: [],
    }

    def fake_get(endpoint, params=None):
        if endpoint.endswith("/modules"):
            return modules
        mid = int(endpoint.split("/modules/")[1].split("/")[0])
        return items[mid]

    monkeypatch.setattr(m, "_get", fake_get)
    out = m.fetch_course("5")
    assert set(out) == {"week-1", "week-2"}
    w1, w2 = out["week-1"], out["week-2"]
    assert w1["sequential"] is True and w1["requirement_mode"] == "one"
    assert w1["items"][("read-me", "Page")]["req"] == "must_view"
    assert w2["prereqs"] == ["<id 99>", "Week 1"]  # sorted; unknown id labelled
    assert w2["sequential"] is False and w2["requirement_mode"] == "all"

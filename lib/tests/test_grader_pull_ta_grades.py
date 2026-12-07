"""Tests for grader_pull_ta_grades — env resolution, pagination, filtering (HTTP mocked)."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
import requests

sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))

import grader_pull_ta_grades as g


class _Resp:
    def __init__(self, payload, link="", status=200):
        self._p, self.headers, self.status_code = payload, {"Link": link}, status

    def json(self):
        return self._p

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code}")


def test_env_canvas(monkeypatch):
    monkeypatch.setenv("CANVAS_API_TOKEN", "t")
    monkeypatch.setenv("CANVAS_BASE_URL", "canvas.edu/")
    monkeypatch.setenv("CANVAS_COURSE_ID", "5")
    assert g._env_canvas(None) == ("t", "5", "https://canvas.edu")
    assert g._env_canvas("9")[1] == "9"


def test_get_paged_follows_link_header(monkeypatch):
    calls = []
    pages = [
        _Resp([{"id": 1}], link='<https://c.edu/api/v1/x?page=2>; rel="next"'),
        _Resp([{"id": 2}]),
    ]

    def fake_get(url, headers=None, params=None, timeout=None):
        calls.append((url, params))
        return pages[len(calls) - 1]

    monkeypatch.setattr(g.requests, "get", fake_get)
    out = g._get_paged("https://c.edu", {}, "/x", {"a": 1})
    assert out == [{"id": 1}, {"id": 2}]
    assert calls[0][1] == {"a": 1, "per_page": 100}
    assert calls[1][1] is None  # next URL carries its own query string


def test_get_paged_non_list_returns_wrapped(monkeypatch):
    monkeypatch.setattr(g.requests, "get", lambda *a, **k: _Resp({"id": 1}))
    assert g._get_paged("https://c.edu", {}, "/x") == [{"id": 1}]


def test_get_paged_raises_on_http_error(monkeypatch):
    monkeypatch.setattr(g.requests, "get", lambda *a, **k: _Resp([], status=403))
    with pytest.raises(requests.HTTPError):
        g._get_paged("https://c.edu", {}, "/x")


SUBS = [
    {"user_id": 1, "grade": "A", "score": 9.0, "workflow_state": "graded"},
    {"user_id": 2, "grade": None, "score": None, "workflow_state": "unsubmitted"},
    {"user_id": 3, "grade": None, "score": None, "workflow_state": "deleted"},
    {"user_id": 4, "grade": None, "score": None, "workflow_state": "submitted"},
    {"user_id": 5, "grade": "B", "score": 8, "workflow_state": None},
]


def test_pull_ta_grades_skips_unsubmitted_and_deleted(monkeypatch):
    monkeypatch.setattr(g, "_get_paged", lambda *a, **k: SUBS)
    out = g.pull_ta_grades("b", {}, "1", 10, include_workflow_state=False)
    assert [r["user_id"] for r in out] == [1, 4, 5]
    assert out[0] == {"user_id": 1, "grade": "A", "score": 9.0}


def test_pull_ta_grades_includes_workflow_state(monkeypatch):
    monkeypatch.setattr(g, "_get_paged", lambda *a, **k: SUBS)
    out = g.pull_ta_grades("b", {}, "1", 10, include_workflow_state=True)
    assert out[0]["workflow_state"] == "graded"
    assert out[2]["workflow_state"] == ""  # None state normalized


def test_pull_ta_grades_hits_assignment_submissions_path(monkeypatch):
    seen = {}
    monkeypatch.setattr(g, "_get_paged",
                        lambda base, h, path, params=None: seen.setdefault("p", path) and [])
    g.pull_ta_grades("b", {}, "77", 12, False)
    assert seen["p"] == "/courses/77/assignments/12/submissions"

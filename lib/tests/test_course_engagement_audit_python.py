"""Tests for _course_engagement_audit_python — Link pagination + fallback (HTTP mocked)."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
import requests

sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))

import _course_engagement_audit_python as ea


class _Resp:
    def __init__(self, payload, link="", status=200):
        self._p, self.headers, self.status_code = payload, {"Link": link}, status

    def json(self):
        return self._p

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code))


def test_paged_get_follows_next_not_blind_increment(monkeypatch):
    urls = []
    pages = iter([
        _Resp([{"a": 1}], link='<https://c/x?page=2>; rel="next"'),
        _Resp([{"a": 2}]),  # no next link -> must stop (issue #67)
    ])

    def fake_get(url, headers=None, params=None, timeout=None):
        urls.append((url, params))
        return next(pages)

    monkeypatch.setattr(ea.requests, "get", fake_get)
    out = ea._paged_get("https://c", {}, "/x", {"k": "v"})
    assert out == [{"a": 1}, {"a": 2}]
    assert len(urls) == 2
    assert urls[0][1] == {"k": "v", "per_page": 100}
    assert urls[1][1] is None


def test_paged_get_handles_null_json(monkeypatch):
    monkeypatch.setattr(ea.requests, "get", lambda *a, **k: _Resp(None))
    assert ea._paged_get("https://c", {}, "/x", {}) == []


def test_paged_get_tolerate_errors_returns_empty(monkeypatch):
    monkeypatch.setattr(ea.requests, "get", lambda *a, **k: _Resp([], status=404))
    assert ea._paged_get("https://c", {}, "/x", {}, tolerate_errors=True) == []


def test_paged_get_raises_without_tolerance(monkeypatch):
    monkeypatch.setattr(ea.requests, "get", lambda *a, **k: _Resp([], status=404))
    with pytest.raises(requests.HTTPError):
        ea._paged_get("https://c", {}, "/x", {})


def test_fetch_discussion_entries_filters_user(monkeypatch):
    def fake_paged(base, headers, path, params, tolerate_errors=False):
        if path.endswith("/discussion_topics"):
            return [{"id": 1}, {"id": 2}, {"title": "no id"}]
        if "/1/entries" in path:
            return [
                {"user_id": 7, "created_at": "c1", "updated_at": "u1"},
                {"user_id": 8, "created_at": "other"},
            ]
        return [{"user_id": "7", "created_at": "c2"}]  # str id still matches

    monkeypatch.setattr(ea, "_paged_get", fake_paged)
    out = ea.fetch_discussion_entries("b", "1", {}, 7)
    assert out == ["u1", "c1", "c2"]


def test_run_python_fallback_success(monkeypatch):
    monkeypatch.setattr(ea, "fetch_student_submissions",
                        lambda *a: [{"submitted_at": "t1"}, {"submitted_at": None}, {}])
    monkeypatch.setattr(ea, "fetch_discussion_entries", lambda *a: ["d1"])
    out = ea.run_python_fallback(base_url="b", course_id="1", token="t", user_ids=[1, 2])
    assert out == [
        {"user_id": 1, "submission_timestamps": ["t1"], "discussion_timestamps": ["d1"]},
        {"user_id": 2, "submission_timestamps": ["t1"], "discussion_timestamps": ["d1"]},
    ]


def test_run_python_fallback_http_error_yields_empty_record(monkeypatch, capsys):
    def boom(*a):
        raise requests.HTTPError("500")

    monkeypatch.setattr(ea, "fetch_student_submissions", boom)
    out = ea.run_python_fallback(base_url="b", course_id="1", token="t", user_ids=[9])
    assert out == [{"user_id": 9, "submission_timestamps": [], "discussion_timestamps": []}]
    assert "[WARN] Failed to fetch student 9" in capsys.readouterr().err


def test_run_python_fallback_sends_bearer(monkeypatch):
    seen = {}

    def fake_subs(base, cid, headers, uid):
        seen["h"] = headers
        return []

    monkeypatch.setattr(ea, "fetch_student_submissions", fake_subs)
    monkeypatch.setattr(ea, "fetch_discussion_entries", lambda *a: [])
    ea.run_python_fallback(base_url="b", course_id="1", token="TKN", user_ids=[1])
    assert seen["h"] == {"Authorization": "Bearer TKN"}

"""Tests for _course_engagement_audit_python — paging, replies and failed lookups (HTTP mocked)."""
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


def test_paged_get_raises_when_canvas_refuses(monkeypatch):
    monkeypatch.setattr(ea.requests, "get", lambda *a, **k: _Resp([], status=404))
    with pytest.raises(requests.HTTPError):
        ea._paged_get("https://c", {}, "/x", {})


def _canvas(monkeypatch, views, topics=({"id": 1},), subs=lambda uid: [], groups=None):
    """groups: group id -> its topics, or a status. views: topic id -> the replies Canvas gives, in order (a status, an error or a view)."""
    monkeypatch.setattr(ea.time, "sleep", lambda s: None)

    def get(url, headers=None, params=None, timeout=None):
        if url.endswith("/groups"):
            return _Resp({}, status=groups) if isinstance(groups, int) else _Resp([{"id": g} for g in groups or {}])
        if "/groups/" in url and url.endswith("/discussion_topics"):
            got = groups[int(url.split("/")[-2])]
            return (_Resp({}, status=got) if isinstance(got, int) else
                    _Resp([] if params.get("only_announcements") else got))
        if url.endswith("/discussion_topics"):
            return _Resp([{"id": 99}] if 99 in views and params.get("only_announcements") else
                         [] if params.get("only_announcements") else list(topics))
        if url.endswith("/students/submissions"):
            got = subs(params["student_ids[]"])
            return got if isinstance(got, _Resp) else _Resp(got)
        got = views[int(url.split("/")[-2])].pop(0)
        if isinstance(got, Exception):
            raise got
        return _Resp({}, status=got) if isinstance(got, int) else _Resp(got)
    monkeypatch.setattr(ea.requests, "get", get)


def _run(ids):
    return ea.fetch_engagement(base_url="b", course_id="1", token="t", user_ids=ids)


def test_replies_at_any_depth_count_as_activity(monkeypatch):
    _canvas(monkeypatch, {1: [{
        "view": [{"user_id": 8, "created_at": "post", "replies": [
            {"user_id": 7, "created_at": "reply", "replies": [{"user_id": 9, "created_at": "deep"}]}]},
            {"deleted": True}],
        "new_entries": [{"user_id": "7", "created_at": "new"}]}]})
    rows, unread = _run([7, 8, 9])
    assert [r["discussion_timestamps"] for r in rows] == [["reply", "new"], ["post"], ["deep"]] and unread == 0


def test_an_edit_by_someone_else_isnt_the_students_activity(monkeypatch):
    _canvas(monkeypatch, {1: [{"view": [
        {"user_id": 7, "created_at": "c", "updated_at": "teacher edited", "editor_id": 1},
        {"user_id": 8, "created_at": "c", "updated_at": "own edit", "editor_id": 8}]}]})
    rows, _ = _run([7, 8])
    assert [r["discussion_timestamps"] for r in rows] == [["c"], ["c", "own edit"]]


def test_a_discussion_canvas_is_still_putting_together_is_asked_again(monkeypatch):
    _canvas(monkeypatch, {1: [503, requests.ConnectionError(), {"view": [{"user_id": 7, "created_at": "c"}]}]})
    rows, unread = _run([7])
    assert rows[0]["discussion_timestamps"] == ["c"] and unread == 0


def test_discussions_that_cant_be_read_are_counted(monkeypatch):
    _canvas(monkeypatch, {1: [403], 2: [503, 503, 503], 3: [{"view": []}]}, [{"id": 1}, {"id": 2}, {"id": 3}])
    assert _run([7])[1] == 2


def test_a_student_canvas_didnt_answer_for_is_never_shown_as_inactive(monkeypatch, capsys):
    _canvas(monkeypatch, {1: [{"view": []}]},
            subs=lambda uid: _Resp([], status=500) if uid == "9" else [{"submitted_at": "t1"}, {"submitted_at": None}])
    rows, _ = _run([7, 9])
    assert [r["checked"] for r in rows] == [True, False] and rows[0]["submission_timestamps"] == ["t1"]
    assert "Failed to fetch student 9" in capsys.readouterr().err


def test_when_no_discussion_could_be_listed_the_count_is_minus_one(monkeypatch):
    _canvas(monkeypatch, {})
    monkeypatch.setattr(ea, "fetch_discussion_activity", lambda *a: (_ for _ in ()).throw(requests.HTTPError("500")))
    assert _run([7])[1] == -1


def test_it_signs_in_with_the_token(monkeypatch):
    seen = []
    monkeypatch.setattr(ea.requests, "get", lambda url, headers=None, **k: seen.append(headers) or _Resp([]))
    _run([1])
    assert seen and all(h == {"Authorization": "Bearer t"} for h in seen)


def test_a_reply_to_an_announcement_counts(monkeypatch):
    _canvas(monkeypatch, {99: [{"view": [{"user_id": 1, "replies": [{"user_id": 7, "created_at": "c"}]}]}]}, topics=())
    assert _run([7])[0][0]["discussion_timestamps"] == ["c"]


def test_one_garbled_discussion_doesnt_lose_the_others(monkeypatch):
    class Garbled(_Resp):
        def json(self):
            raise ValueError
    _canvas(monkeypatch, {1: [{"view": [{"user_id": 7, "created_at": "c"}]}], 2: [None]}, [{"id": 1}, {"id": 2}])
    real = ea.requests.get
    monkeypatch.setattr(ea.requests, "get", lambda url, **k: Garbled(None) if "/2/view" in url else real(url, **k))
    rows, unread = _run([7])
    assert rows[0]["discussion_timestamps"] == ["c"] and unread == 1


def test_posts_in_a_groups_discussions_count(monkeypatch):  # #1100
    _canvas(monkeypatch, {1: [{"view": []}], 50: [{"view": [
        {"user_id": 7, "created_at": "group post", "replies": [{"user_id": 8, "created_at": "group reply"}]}]}]},
        groups={5: [{"id": 50}], 6: []})
    rows, unread = _run([7, 8])
    assert [r["discussion_timestamps"] for r in rows] == [["group post"], ["group reply"]] and unread == 0


def test_a_group_that_cant_be_read_is_counted_and_the_rest_still_count(monkeypatch):
    course = {1: [{"view": [{"user_id": 7, "created_at": "c"}]}]}
    _canvas(monkeypatch, {**course, 50: [403]}, groups={5: [{"id": 50}], 6: 403})
    rows, unread = _run([7])
    assert rows[0]["discussion_timestamps"] == ["c"] and unread == 2
    _canvas(monkeypatch, {1: [{"view": []}]}, groups=403)  # not even the list of groups
    assert _run([7])[1] == 1

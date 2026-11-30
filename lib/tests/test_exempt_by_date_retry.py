"""Tests — exempt_by_date survives a dropped connection (#445).

Excusing (or unexcusing) is an update: sending it again changes nothing, so it's
retried. One that still gets no answer may have landed, so the submission is read
back before calling it not done. A read that fails stops the run before anything
changes. The run stops after 3 assignments in a row get no answer, and ends by
naming what was excused, what wasn't and what wasn't tried. Sleeps are skipped.
"""
import json
import sys
from pathlib import Path

import pytest
import requests

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import _canvas_retry as cr  # noqa: E402
import exempt_by_date as ebd  # noqa: E402


class _Resp:
    def __init__(self, status=200, body=None):
        self.status_code, self.headers, self.links = status, {}, {}
        self._body = {} if body is None else body
        self.text = json.dumps(self._body)

    def json(self):
        return self._body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.exceptions.HTTPError(f"HTTP {self.status_code}")


def _canvas(monkeypatch, route):
    calls = []

    def make(method):
        def call(url, **kwargs):
            calls.append((method, url))
            out = route(method, url, kwargs)
            if isinstance(out, Exception):
                raise out
            return out
        return call
    for m in ("get", "put"):
        monkeypatch.setattr(requests, m, make(m.upper()))
    monkeypatch.setattr(cr.time, "sleep", lambda s: None)
    return calls


def _puts(calls):
    return sum(1 for m, _ in calls if m == "PUT")


def test_an_excusal_is_retried_through_a_dropped_connection(monkeypatch):
    answers = [requests.exceptions.ConnectionError("reset"), _Resp(200, {"excused": True})]
    calls = _canvas(monkeypatch, lambda m, u, k: answers.pop(0))
    assert ebd.excuse_submission("https://x", "1", 2, 3, "t") == "" and _puts(calls) == 2


def test_an_excusal_with_no_answer_that_landed_is_confirmed_by_reading_back(monkeypatch):
    def route(method, url, kwargs):
        if method == "PUT":
            return requests.exceptions.ConnectionError("reset")
        return _Resp(200, {"excused": True})  # the submission, read back
    _canvas(monkeypatch, route)
    assert ebd.excuse_submission("https://x", "1", 2, 3, "t") == ""


def test_an_excusal_with_no_answer_that_didnt_land_says_so(monkeypatch):
    def route(method, url, kwargs):
        if method == "PUT":
            return requests.exceptions.ConnectionError("reset")
        return _Resp(200, {"excused": False})
    _canvas(monkeypatch, route)
    why = ebd.excuse_submission("https://x", "1", 2, 3, "t")
    assert why.startswith(ebd.NO_ANSWER)


def test_still_busy_after_the_retries_is_named_as_busy(monkeypatch):
    def route(method, url, kwargs):  # still excused when read back: it didn't land
        return _Resp(503, {}) if method == "PUT" else _Resp(200, {"excused": True})
    _canvas(monkeypatch, route)
    assert ebd.unexcuse_submission("https://x", "1", 2, 3, "t").startswith(ebd.STILL_BUSY)


def test_no_answer_and_no_read_back_is_unsure_not_not_done(monkeypatch):
    _canvas(monkeypatch, lambda m, u, k: requests.exceptions.ConnectionError("down"))
    why = ebd.excuse_submission("https://x", "1", 2, 3, "t")
    assert why.startswith(ebd.NO_ANSWER) and ebd.UNCONFIRMED in why


def test_a_server_error_is_read_back_not_called_a_refusal(monkeypatch):
    def route(method, url, kwargs):
        return _Resp(500, {}) if method == "PUT" else _Resp(200, {"excused": True})
    _canvas(monkeypatch, route)
    assert ebd.excuse_submission("https://x", "1", 2, 3, "t") == ""  # it had landed
    _canvas(monkeypatch, lambda m, u, k: _Resp(500, {}) if m == "PUT" else _Resp(200, {}))
    why = ebd.excuse_submission("https://x", "1", 2, 3, "t")
    assert "refused" not in why and "error" in why


ASSIGNMENTS = [{"id": 10 + n, "name": f"M{n}", "due_at": "2026-11-15T06:59:00Z",
                "points_possible": 10, "published": True} for n in range(5)]


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("CANVAS_API_TOKEN", "t")
    monkeypatch.setenv("CANVAS_BASE_URL", "https://x")
    monkeypatch.setenv("CANVAS_COURSE_ID", "1")
    monkeypatch.setattr(ebd, "load_env", lambda: None)
    monkeypatch.setattr(ebd, "_course_guard", lambda *a, **k: None)
    monkeypatch.setattr(ebd, "fetch_active_filter", lambda *a, **k: ({5}, {}, 999))


def _run(monkeypatch, capsys, *argv):
    monkeypatch.setattr(sys, "argv", ["exempt_by_date.py", "--user-id", "5", *argv])
    rc = ebd.main()
    cap = capsys.readouterr()
    return rc, cap.out + cap.err


def test_a_failed_assignment_read_changes_nothing(monkeypatch, capsys, env):
    calls = _canvas(monkeypatch, lambda m, u, k: _Resp(500, {}))
    rc, out = _run(monkeypatch, capsys, "--before-date", "2026-12-01", "--apply")
    assert rc == 1 and _puts(calls) == 0 and "Nothing was changed" in out


def test_a_failed_excused_list_read_changes_nothing(monkeypatch, capsys, env):
    calls = _canvas(monkeypatch, lambda m, u, k: requests.exceptions.ConnectionError("down"))
    rc, out = _run(monkeypatch, capsys, "--undo", "--apply")
    assert rc == 1 and _puts(calls) == 0 and "Nothing was changed" in out


def test_the_run_stops_and_names_what_it_didnt_try(monkeypatch, capsys, env):
    monkeypatch.setattr(ebd, "fetch_published_assignments", lambda *a: ASSIGNMENTS)

    def route(method, url, kwargs):
        if method == "PUT":
            return requests.exceptions.ConnectionError("down")
        return _Resp(200, {"excused": False})
    calls = _canvas(monkeypatch, route)
    rc, out = _run(monkeypatch, capsys, "--before-date", "2026-12-01", "--apply")
    assert rc == 1 and _puts(calls) == 3 * 4  # 3 assignments, 4 tries each
    assert "Not tried: 2" in out and "M3" in out.split("Not tried: 2")[1]
    assert "Not done: 3" in out and "M0" in out.split("Not done: 3")[1]


def test_a_mixed_run_names_each_side(monkeypatch, capsys, env):
    monkeypatch.setattr(ebd, "fetch_published_assignments", lambda *a: ASSIGNMENTS[:2])
    puts = []

    def route(method, url, kwargs):
        if method == "PUT":
            puts.append(url)
            return _Resp(200, {"excused": True}) if len(puts) == 1 else _Resp(403, {})
        return _Resp(200, {"excused": False})
    _canvas(monkeypatch, route)
    rc, out = _run(monkeypatch, capsys, "--before-date", "2026-12-01", "--apply")
    assert rc == 1 and "Excused 1/2" in out
    assert "Not done: 1" in out and "M1" in out.split("Not done: 1")[1] and "refused" in out


def test_the_excused_list_follows_canvas_next_links_not_page_numbers(monkeypatch):
    """students/submissions pages by bookmark: page=2 answers 400 ("Invalid page;
    please restart iteration and follow `next` links"), seen on a local Canvas.
    Asking by page number made --undo fail for any student with a submission."""
    first = "https://x/api/v1/courses/1/students/submissions"
    second = first + "?page=bookmark:abc"

    def route(method, url, kwargs):
        if "page" in (kwargs.get("params") or {}) and kwargs["params"]["page"] != 1:
            return _Resp(400, {"errors": [{"page": "Invalid page"}]})
        r = _Resp(200, [{"assignment_id": 10, "excused": True}, {"assignment_id": 11}]
                  if url == first else [{"assignment_id": 12, "excused": True}])
        r.links = {"next": {"url": second}} if url == first else {}
        return r
    calls = _canvas(monkeypatch, route)
    assert ebd.fetch_excused_assignments("https://x", "1", 2, "t") == [10, 12]
    assert [u for _, u in calls] == [first, second]



def test_unsure_excusals_are_listed_as_unsure(monkeypatch, capsys, env):
    monkeypatch.setattr(ebd, "fetch_published_assignments", lambda *a: ASSIGNMENTS[:1])
    _canvas(monkeypatch, lambda m, u, k: requests.exceptions.ConnectionError("down"))
    rc, out = _run(monkeypatch, capsys, "--before-date", "2026-12-01", "--apply")
    assert rc == 1 and "Unsure: 1" in out and "Not done" not in out


def test_undo_end_to_end_stops_and_reports(monkeypatch, capsys, env):
    excused = [{"assignment_id": 10 + n, "excused": True} for n in range(5)]

    def route(method, url, kwargs):
        if method == "PUT":
            return requests.exceptions.ConnectionError("down")
        if url.endswith("/students/submissions"):
            return _Resp(200, excused)
        return _Resp(200, {"excused": True})  # read back: still excused
    calls = _canvas(monkeypatch, route)
    rc, out = _run(monkeypatch, capsys, "--undo", "--apply")
    assert rc == 1 and _puts(calls) == 3 * 4
    assert "Not done: 3" in out and "Not tried: 2" in out and "assignment 13" in out


def test_a_list_that_fails_partway_changes_nothing(monkeypatch, capsys, env):
    first = "https://x/api/v1/courses/1/students/submissions"

    def route(method, url, kwargs):
        if url == first:
            r = _Resp(200, [{"assignment_id": 10, "excused": True}])
            r.links = {"next": {"url": first + "?page=bookmark:x"}}
            return r
        return _Resp(500, {})
    calls = _canvas(monkeypatch, route)
    rc, out = _run(monkeypatch, capsys, "--undo", "--apply")
    assert rc == 1 and _puts(calls) == 0 and "Nothing was changed" in out


def test_still_busy_counts_toward_the_stop(monkeypatch):
    seen = []

    def set_one(aid):
        seen.append(aid)
        return f"{ebd.STILL_BUSY} after several tries (HTTP 503)"
    done, not_done, unsure, not_tried = ebd.apply_all(
        [(n, f"a{n}") for n in range(5)], set_one, "Excused")
    assert seen == [0, 1, 2] and not_tried == ["a3", "a4"]

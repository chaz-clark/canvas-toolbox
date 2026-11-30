"""Tests — student_quiz_time_extension survives a dropped connection (#445).

A Classic Quiz extension whose reply was lost isn't sent again: the quiz's
submissions are read back (extra time and attempts show there) and it counts as
done if they match, unsure if not. A New Quiz accommodation can't be read back
(L38), so a lost reply is unsure, with the Moderate page named to check. A read
that fails stops the run before anything changes, and the run stops after 3
quizzes in a row get no answer. Sleeps are skipped.
"""
import json
import re
import sys
from pathlib import Path

import requests

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import _canvas_retry as cr  # noqa: E402
import student_quiz_time_extension as sqt  # noqa: E402

UID = 900001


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


class _Course:
    """Classic quizzes 1..n (30 min), and optionally one New Quiz 900501.
    cut: (kind) whose next POST Canvas carries out, then the reply is lost.
    hide: read-back doesn't show it yet. fail: GET kinds answering 500."""

    def __init__(self, quizzes=1, new_quiz=False):
        self.quizzes = {n: {"id": n, "title": f"Quiz {n}", "time_limit": 30}
                        for n in range(1, quizzes + 1)}
        self.new_quiz = new_quiz
        self.extensions: dict[int, dict] = {}   # quiz id -> {extra_time, extra_attempts}
        self.nq_posts = 0
        self.cut: set = set()
        self.hide = False
        self.fail: set = set()

    def route(self, method, url, kwargs):
        path = url.split("/api/")[1]
        if method == "GET" and path == "v1/courses/1/quizzes":
            if "list" in self.fail:
                return _Resp(500, {})
            page = (kwargs.get("params") or {}).get("page", 1)
            return _Resp(200, list(self.quizzes.values()) if page == 1 else [])
        m = re.fullmatch(r"v1/courses/1/quizzes/(\d+)", path)
        if method == "GET" and m:
            return _Resp(500, {}) if "quiz" in self.fail else _Resp(
                200, self.quizzes[int(m.group(1))])
        m = re.fullmatch(r"v1/courses/1/quizzes/(\d+)/extensions", path)
        if method == "POST" and m:
            qid = int(m.group(1))
            data = kwargs["data"]
            self.extensions[qid] = {"extra_time": data.get("quiz_extensions[][extra_time]"),
                                    "extra_attempts": data.get("quiz_extensions[][extra_attempts]")}
            if "classic" in self.cut:
                self.cut.discard("classic")
                return requests.exceptions.ReadTimeout("the reply never came")
            return _Resp(200, {"quiz_extensions": [{"user_id": str(UID)}]})
        m = re.fullmatch(r"v1/courses/1/quizzes/(\d+)/submissions", path)
        if method == "GET" and m:
            ext = {} if self.hide else self.extensions.get(int(m.group(1)), {})
            subs = [{"user_id": UID, **ext}] if ext else []
            return _Resp(200, {"quiz_submissions": subs})
        if method == "GET" and path == "quiz/v1/courses/1/quizzes":
            return _Resp(200, [{"id": 900501, "title": "NQ", "quiz_settings": {
                "has_time_limit": True, "session_time_limit_in_seconds": 600}}]
                if self.new_quiz else [])
        if method == "POST" and path.endswith("/accommodations"):
            self.nq_posts += 1
            if "new" in self.cut:
                self.cut.discard("new")
                return requests.exceptions.ReadTimeout("the reply never came")
            return _Resp(200, {"successful": [{"user_id": UID}], "failed": []})
        raise AssertionError((method, path))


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
    for m in ("get", "post"):
        monkeypatch.setattr(requests, m, make(m.upper()))
    monkeypatch.setattr(cr.time, "sleep", lambda s: None)
    return calls


def _run(monkeypatch, capsys, course, *argv):
    monkeypatch.setenv("CANVAS_API_TOKEN", "t")
    monkeypatch.setenv("CANVAS_BASE_URL", "https://x")
    monkeypatch.setenv("CANVAS_COURSE_ID", "1")
    monkeypatch.setattr(sqt, "_course_guard", lambda *a, **k: None)
    calls = _canvas(monkeypatch, course.route)
    monkeypatch.setattr(sys, "argv", ["student_quiz_time_extension.py", "--user-id", str(UID),
                                      "--no-force-recalc", *argv])
    rc = sqt.main()
    cap = capsys.readouterr()
    return rc, calls, cap.out + cap.err


def _posts(calls, tail):
    return sum(1 for m, u in calls if m == "POST" and u.endswith(tail))


def test_a_quiz_read_is_retried_through_a_dropped_connection(monkeypatch):
    answers = [requests.exceptions.ConnectionError("reset"), _Resp(200, {"id": 1})]
    calls = _canvas(monkeypatch, lambda m, u, k: answers.pop(0))
    assert sqt.fetch_quiz("https://x", "1", 1, "t") == {"id": 1} and len(calls) == 2


def test_a_quiz_that_cant_be_read_changes_nothing(monkeypatch, capsys):
    course = _Course()
    course.fail.add("quiz")
    rc, calls, out = _run(monkeypatch, capsys, course, "--quiz-id", "1",
                          "--multiplier", "1.5", "--apply")
    assert rc == 1 and _posts(calls, "/extensions") == 0 and "Nothing was changed" in out


def test_a_quiz_list_that_cant_be_read_changes_nothing(monkeypatch, capsys):
    course = _Course()
    course.fail.add("list")
    rc, calls, out = _run(monkeypatch, capsys, course, "--all-timed",
                          "--multiplier", "1.5", "--apply")
    assert rc == 1 and not any(m == "POST" for m, _ in calls) and "Nothing was changed" in out


def test_a_lost_classic_reply_is_confirmed_by_reading_back(monkeypatch, capsys):
    course = _Course()
    course.cut.add("classic")
    rc, calls, out = _run(monkeypatch, capsys, course, "--quiz-id", "1",
                          "--multiplier", "1.5", "--apply")
    assert rc == 0 and _posts(calls, "/extensions") == 1 and "UNSURE" not in out


def test_a_lost_classic_reply_that_doesnt_read_back_is_unsure(monkeypatch, capsys):
    course = _Course()
    course.cut.add("classic")
    course.hide = True
    rc, calls, out = _run(monkeypatch, capsys, course, "--quiz-id", "1",
                          "--multiplier", "1.5", "--apply")
    assert rc == 1 and _posts(calls, "/extensions") == 1
    assert "Unsure: 1" in out and "Quiz 1" in out.split("Unsure: 1")[1]


def test_a_lost_new_quiz_reply_is_unsure_and_names_the_moderate_page(monkeypatch, capsys):
    course = _Course(quizzes=0, new_quiz=True)
    course.cut.add("new")
    rc, calls, out = _run(monkeypatch, capsys, course, "--all-timed",
                          "--multiplier", "1.5", "--apply")
    assert rc == 1 and course.nq_posts == 1
    assert "Unsure: 1" in out and "Moderate" in out


def test_still_busy_after_the_retries_is_not_done_and_named(monkeypatch, capsys):
    course = _Course()

    def route(method, url, kwargs):
        if method == "POST":
            return _Resp(503, {})
        return _Course.route(course, method, url, kwargs)
    monkeypatch.setattr(course, "route", route)
    rc, _, out = _run(monkeypatch, capsys, course, "--quiz-id", "1",
                      "--multiplier", "1.5", "--apply")
    assert rc == 1 and "Not done: 1" in out and "still busy" in out


def test_the_run_stops_when_canvas_stops_answering(monkeypatch, capsys):
    course = _Course(quizzes=5)

    def route(method, url, kwargs):
        if method == "POST":
            return requests.exceptions.ConnectionError(
                "Failed to establish a new connection: [Errno 61] Connection refused")
        return _Course.route(course, method, url, kwargs)
    monkeypatch.setattr(course, "route", route)
    rc, calls, out = _run(monkeypatch, capsys, course, "--all-timed",
                          "--multiplier", "1.5", "--apply")
    assert rc == 1 and _posts(calls, "/extensions") == 3 * 4  # 3 quizzes, 4 tries each
    assert "Not tried: 2" in out and "Quiz 5" in out.split("Not tried: 2")[1]

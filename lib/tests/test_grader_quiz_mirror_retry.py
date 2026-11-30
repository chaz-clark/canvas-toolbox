"""Tests — grader_quiz_mirror survives a dropped connection without duplicating (#445).

The mirror makes a Classic quiz per New Quiz, then one call per question, then a
module link. None of those can be sent twice safely: a second quiz with the same
title is the duplicate this tool exists to avoid, a second question changes the
quiz's points, a second link shows the quiz twice. So a create whose reply was
lost is looked for instead (the quiz by title, a question by name, the link in the
module). A read that fails stops the run rather than counting as "nothing there",
and --rebuild never creates when the old quiz wasn't deleted. Sleeps are skipped.
"""
import json
import re
import sys
from pathlib import Path

import pytest
import requests

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import _canvas_retry as cr  # noqa: E402
import grader_quiz_mirror as gqm  # noqa: E402

BASE = "https://canvas.test"
_SPEC = {"source_pattern": "stand.?up", "module_id": 7, "description": "<p>d</p>",
         "questions": [{"name": "Missed", "any_answer": True},
                       {"name": "Hours", "any_answer": True}]}


class _Resp:
    def __init__(self, status=200, body=None):
        self.status_code, self.headers = status, {}
        self._body = {} if body is None else body
        self.text = json.dumps(self._body)

    def json(self):
        return self._body


class _Course:
    """A course that remembers what was made in it. cut: {(method, kind)} whose
    next request Canvas carries out, then the reply is lost. hide: kinds a lookup
    doesn't show yet. down: kinds that get no answer at all. fail: kinds that
    answer 500."""

    def __init__(self, sources=1):
        self.sources = [{"id": 100 + n, "name": f"Standup Week {n + 1}", "due_at": None,
                         "assignment_group_id": 3, "submission_types": ["external_tool"]}
                        for n in range(sources)]
        self.quizzes: dict[int, dict] = {}
        self.links: list[int] = []
        self.next_id = 500
        self.cut: set = set()
        self.hide: set = set()
        self.down: set = set()
        self.fail: set = set()

    def _page(self, items, kwargs):
        return _Resp(200, items if kwargs.get("params", {}).get("page", 1) == 1 else [])

    def route(self, method, url, kwargs):
        path = url.split("/api/v1")[1]
        kind = ("quizzes" if re.fullmatch(r"/courses/1/quizzes", path) else
                "questions" if path.endswith("/questions") else
                "items" if path.endswith("/modules/7/items") else
                "assignments" if path == "/courses/1/assignments" else
                "quiz" if re.fullmatch(r"/courses/1/quizzes/\d+", path) else path)
        if kind in self.down:
            return requests.exceptions.ConnectionError("down")
        if (method, kind) in self.fail or kind in self.fail:
            return _Resp(500, {"errors": "x"})
        cut = (method, kind) in self.cut
        self.cut.discard((method, kind))
        lost = requests.exceptions.ReadTimeout("the reply never came")
        if method == "GET" and kind == "assignments":
            return self._page(self.sources, kwargs)
        if method == "GET" and kind == "quizzes":
            shown = [] if "quizzes" in self.hide else [
                {"id": i, "title": q["title"]} for i, q in self.quizzes.items()]
            return self._page(shown, kwargs)
        if method == "POST" and kind == "quizzes":
            self.next_id += 1
            self.quizzes[self.next_id] = {"title": kwargs["data"]["quiz[title]"], "questions": []}
            return lost if cut else _Resp(200, {"id": self.next_id})
        qid = int(re.search(r"/quizzes/(\d+)", path).group(1)) if "/quizzes/" in path else None
        if method == "POST" and kind == "questions":
            self.quizzes[qid]["questions"].append(kwargs["data"]["question[question_name]"])
            return lost if cut else _Resp(200, {"id": 1})
        if method == "GET" and kind == "questions":
            shown = [] if "questions" in self.hide else [
                {"question_name": n} for n in self.quizzes[qid]["questions"]]
            return self._page(shown, kwargs)
        if method == "POST" and kind == "items":
            self.links.append(int(kwargs["data"]["module_item[content_id]"]))
            return lost if cut else _Resp(200, {"id": 1})
        if method == "GET" and kind == "items":
            shown = [] if "items" in self.hide else [
                {"type": "Quiz", "content_id": c} for c in self.links]
            return self._page(shown, kwargs)
        if method == "PUT" and kind == "quiz":
            return _Resp(200, {"id": qid})
        if method == "GET" and kind == "quiz":
            return _Resp(200, {"id": qid, "points_possible": len(self.quizzes[qid]["questions"])})
        if method == "DELETE" and kind == "quiz":
            self.quizzes.pop(qid, None)
            return _Resp(200, {})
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
    for m in ("get", "put", "post", "delete"):
        monkeypatch.setattr(requests, m, make(m.upper()))
    monkeypatch.setattr(cr.time, "sleep", lambda s: None)
    return calls


def _run(monkeypatch, capsys, tmp_path, course, *argv):
    spec = tmp_path / "spec.json"
    spec.write_text(json.dumps(_SPEC))
    monkeypatch.setenv("CANVAS_API_TOKEN", "t")
    monkeypatch.setenv("CANVAS_COURSE_ID", "1")
    monkeypatch.setenv("CANVAS_BASE_URL", BASE)
    monkeypatch.setattr(gqm, "guard_enforce", lambda *a, **k: None)
    calls = _canvas(monkeypatch, course.route)
    monkeypatch.setattr(sys, "argv", ["grader_quiz_mirror.py", "--spec", str(spec), *argv])
    rc = gqm.main()
    return rc, calls, capsys.readouterr().out


def _posts(calls, tail):
    return sum(1 for m, u in calls if m == "POST" and u.endswith(tail))


def test_a_page_canvas_refuses_raises_instead_of_looping(monkeypatch):
    _canvas(monkeypatch, lambda m, u, k: _Resp(403, {"errors": [{"message": "unauthorized"}]}))
    with pytest.raises(gqm.ReadFailed):
        gqm.pages(f"{BASE}/api/v1/courses/1/quizzes", {})


def test_it_stops_when_it_cant_read_the_existing_quizzes(monkeypatch, capsys, tmp_path):
    course = _Course()
    course.fail.add(("GET", "quizzes"))
    rc, calls, out = _run(monkeypatch, capsys, tmp_path, course, "--create")
    assert rc == 1 and not any(m == "POST" for m, _ in calls)
    assert "Nothing was created" in out


def test_a_clean_run_makes_one_complete_mirror(monkeypatch, capsys, tmp_path):
    course = _Course()
    rc, _, out = _run(monkeypatch, capsys, tmp_path, course, "--create")
    assert rc == 0 and len(course.quizzes) == 1 and course.links == [501]
    assert course.quizzes[501]["questions"] == ["Missed", "Hours"]


def test_a_quiz_whose_reply_was_lost_is_found_by_title(monkeypatch, capsys, tmp_path):
    course = _Course()
    course.cut.add(("POST", "quizzes"))
    rc, calls, out = _run(monkeypatch, capsys, tmp_path, course, "--create")
    assert rc == 0 and _posts(calls, "/courses/1/quizzes") == 1 and len(course.quizzes) == 1
    assert course.quizzes[501]["questions"] == ["Missed", "Hours"] and course.links == [501]


def test_a_quiz_not_found_after_a_lost_reply_is_unsure_and_gets_nothing_more(
        monkeypatch, capsys, tmp_path):
    course = _Course()
    course.cut.add(("POST", "quizzes"))
    course.hide.add("quizzes")
    rc, calls, out = _run(monkeypatch, capsys, tmp_path, course, "--create")
    assert rc == 1 and _posts(calls, "/courses/1/quizzes") == 1
    assert _posts(calls, "/questions") == 0 and "UNSURE" in out and "--rebuild" in out


def test_a_question_whose_reply_was_lost_is_not_sent_twice(monkeypatch, capsys, tmp_path):
    course = _Course()
    course.cut.add(("POST", "questions"))
    rc, _, out = _run(monkeypatch, capsys, tmp_path, course, "--create")
    assert rc == 0 and course.quizzes[501]["questions"] == ["Missed", "Hours"]


def test_a_question_that_cant_be_confirmed_is_unsure_not_resent(monkeypatch, capsys, tmp_path):
    course = _Course()
    course.cut.add(("POST", "questions"))
    course.hide.add("questions")
    rc, _, out = _run(monkeypatch, capsys, tmp_path, course, "--create")
    assert rc == 1 and course.quizzes[501]["questions"] == ["Missed", "Hours"]
    assert "UNSURE" in out and "Missed" in out.split("UNSURE")[1]


def test_a_module_link_whose_reply_was_lost_is_not_doubled(monkeypatch, capsys, tmp_path):
    course = _Course()
    course.cut.add(("POST", "items"))
    rc, _, out = _run(monkeypatch, capsys, tmp_path, course, "--create")
    assert rc == 0 and course.links == [501]


def test_rebuild_never_creates_when_the_old_quiz_wasnt_deleted(monkeypatch, capsys, tmp_path):
    course = _Course()
    course.quizzes[400] = {"title": "Standup Week 1", "questions": ["Missed", "Hours"]}
    course.fail.add(("DELETE", "quiz"))
    rc, calls, out = _run(monkeypatch, capsys, tmp_path, course, "--rebuild")
    assert rc == 1 and _posts(calls, "/courses/1/quizzes") == 0 and list(course.quizzes) == [400]
    assert "not done" in out.lower()


def test_the_run_stops_when_canvas_stops_answering(monkeypatch, capsys, tmp_path):
    course = _Course(sources=5)

    def route(method, url, kwargs):
        if method == "POST":
            return requests.exceptions.ConnectionError(
                "Failed to establish a new connection: [Errno 61] Connection refused")
        return _Course.route(course, method, url, kwargs)
    monkeypatch.setattr(course, "route", route)
    rc, calls, out = _run(monkeypatch, capsys, tmp_path, course, "--create")
    assert rc == 1 and _posts(calls, "/courses/1/quizzes") == 3 * 4  # 3 sources, 4 tries each
    assert "Not tried: 2" in out


def test_still_busy_after_the_retries_counts_toward_the_stop(monkeypatch, capsys, tmp_path):
    course = _Course(sources=5)

    def route(method, url, kwargs):
        if method == "POST":
            return _Resp(503, {"errors": "busy"})
        return _Course.route(course, method, url, kwargs)
    monkeypatch.setattr(course, "route", route)
    rc, calls, out = _run(monkeypatch, capsys, tmp_path, course, "--create")
    assert rc == 1 and "Not tried: 2" in out

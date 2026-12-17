"""Tests — grading_scheme_setup survives a dropped connection without duplicating (#445).

Canvas has no endpoint to edit a grading scheme, so a second copy can't be fixed in
place. A create whose reply was cut is never sent again: the scheme is looked for by
title after a pause. A read that fails is never taken as "nothing there": not a
title search (that would create a second scheme), and not the count of scored
submissions (that would get past --convert-graded and reinterpret earned grades).
Sleeps are skipped.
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
import grading_scheme_setup as gss  # noqa: E402

_TIERS = "Pass:80,Fail:0"


class _Resp:
    def __init__(self, status=200, body=None):
        self.status_code, self.headers, self.links = status, {}, {}
        self._body = {} if body is None else body
        self.text = json.dumps(self._body)

    def json(self):
        return self._body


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
    for m in ("get", "put", "post"):
        monkeypatch.setattr(requests, m, make(m.upper()))
    monkeypatch.setattr(cr.time, "sleep", lambda s: None)
    monkeypatch.setattr(gss, "CANVAS_API_TOKEN", "t")
    monkeypatch.setattr(gss, "CANVAS_BASE_URL", "https://x")
    return calls


def test_reads_are_retried_through_a_dropped_connection(monkeypatch):
    answers = [requests.exceptions.ConnectionError("reset"), _Resp(200, {"id": 1})]
    calls = _canvas(monkeypatch, lambda m, u, k: answers.pop(0))
    assert gss._get("/courses/1") == {"id": 1} and len(calls) == 2


def test_a_title_search_that_fails_is_not_no_such_scheme(monkeypatch):
    _canvas(monkeypatch, lambda m, u, k: _Resp(500, {}))
    with pytest.raises(gss.ReadFailed):
        gss.find_existing("1", "Scale")


def _scheme_pages(monkeypatch, second):
    """Page 1 holds 100 other schemes (the account's among them); page 2 is `second`."""
    first = "https://x/api/v1/courses/1/grading_standards"

    def route(method, url, kwargs):
        if url == first:
            r = _Resp(200, [{"id": i, "title": f"Other {i}"} for i in range(100)])
            r.links = {"next": {"url": first + "?page=2"}}
            return r
        assert url == first + "?page=2"
        return second
    return _canvas(monkeypatch, route)


def test_a_scheme_on_a_later_page_is_found(monkeypatch):
    """#910: past 100 schemes, a title on page 2 was missed and created again."""
    calls = _scheme_pages(monkeypatch, _Resp(200, [{"id": 555, "title": "Scale"}]))
    assert gss.find_existing("1", "Scale")["id"] == 555 and len(calls) == 2


def test_a_later_page_that_fails_is_not_no_such_scheme(monkeypatch):
    _scheme_pages(monkeypatch, _Resp(500, {}))
    with pytest.raises(gss.ReadFailed):
        gss.find_existing("1", "Scale")


def test_a_submissions_read_that_fails_is_not_zero_scored(monkeypatch):
    _canvas(monkeypatch, lambda m, u, k: _Resp(500, {}))
    with pytest.raises(gss.ReadFailed):
        gss.scored_count("1", 9)


def _two_pages(monkeypatch, second):
    """150 submissions: page 1 has 100 without a score, page 2 is `second`."""
    first_url = "https://x/api/v1/courses/1/assignments/10/submissions"

    def route(method, url, kwargs):
        if url == first_url:
            r = _Resp(200, [{"score": None}] * 100)
            r.headers["Link"] = f'<{first_url}?page=bookmark:2>; rel="next"'
            r.links = {"next": {"url": first_url + "?page=bookmark:2"}}
            return r
        return second
    return _canvas(monkeypatch, route)


def test_scored_work_past_the_first_100_submissions_is_counted(monkeypatch):
    """#581: only page 1 was read, so this counted 0 and got past --convert-graded."""
    _two_pages(monkeypatch, _Resp(200, [{"score": None}] * 49 + [{"score": 4.0}]))
    assert gss.scored_count("1", 10) == 1


def test_a_second_page_that_fails_is_a_failed_read_not_a_partial_count(monkeypatch):
    _two_pages(monkeypatch, _Resp(500, {}))
    with pytest.raises(gss.ReadFailed):
        gss.scored_count("1", 10)


def test_attaching_is_refused_when_the_only_score_is_on_page_two(monkeypatch, capsys):
    course = _Course()
    first_url = "https://x/api/v1/courses/1/assignments/10/submissions"

    def route(method, url, kwargs):
        if method == "GET" and url == first_url:
            r = _Resp(200, [{"score": None}] * 100)
            r.links = {"next": {"url": first_url + "?page=bookmark:2"}}
            return r
        if method == "GET" and url.startswith(first_url + "?page="):
            return _Resp(200, [{"score": None}] * 49 + [{"score": 4.0}])
        return _Course.route(course, method, url, kwargs)
    monkeypatch.setattr(course, "route", route)
    rc, calls, out = _run(monkeypatch, capsys, course, "--assignment-ids", "10")
    assert rc == 2 and "1 scored submission" in out and "REFUSING to attach" in out
    assert not any(m == "PUT" and u.endswith("/assignments/10") for m, u in calls)


class _Course:
    """cut_create: Canvas makes the scheme, then the reply is cut.
    search_lags: the new scheme isn't listed yet. fail: endpoints answering 500."""

    def __init__(self):
        self.schemes, self.posts = [], 0
        self.cut_create = self.search_lags = False
        self.fail: set[str] = set()
        self.course = {"id": 1, "grading_standard_id": None}
        self.assignment = {"id": 10, "name": "Lab", "grading_type": "points",
                           "grading_standard_id": None}

    def route(self, method, url, kwargs):
        path = url.split("/api/v1")[1]
        if any(path.endswith(f) for f in self.fail) and method == "GET":
            return _Resp(500, {"errors": "x"})
        if path == "/courses/1/grading_standards" and method == "GET":
            return _Resp(200, [] if self.search_lags else self.schemes)
        if path == "/courses/1/grading_standards" and method == "POST":
            self.posts += 1
            entries = kwargs["json"]["grading_scheme_entry"]
            self.schemes.append({"id": 7, "title": kwargs["json"]["title"],
                                 "context_type": "Course",
                                 "grading_scheme": [{"name": e["name"], "value": e["value"] / 100}
                                                    for e in entries]})
            if self.cut_create:
                return requests.exceptions.ReadTimeout("the reply never came")
            return _Resp(200, self.schemes[-1])
        if path == "/courses/1" and method == "GET":
            return _Resp(200, self.course)
        if path == "/courses/1" and method == "PUT":
            self.course["grading_standard_id"] = kwargs["json"]["course"]["grading_standard_id"]
            return _Resp(200, self.course)
        if path == "/courses/1/assignments/10" and method == "GET":
            return _Resp(200, self.assignment)
        if path == "/courses/1/assignments/10" and method == "PUT":
            self.assignment.update(kwargs["json"]["assignment"])
            return _Resp(200, self.assignment)
        if path == "/courses/1/assignments/10/submissions" and method == "GET":
            return _Resp(200, [{"score": None}])
        raise AssertionError((method, path))


def _run(monkeypatch, capsys, course, *extra):
    calls = _canvas(monkeypatch, course.route)
    monkeypatch.setattr(gss.guard, "enforce", lambda **k: None)
    monkeypatch.setattr(sys, "argv", ["grading_scheme_setup.py", "--course-id", "1",
                                      "--title", "Scale", "--tiers", _TIERS, "--apply", *extra])
    rc = gss.main()
    return rc, calls, capsys.readouterr().out


def test_it_stops_when_it_cant_check_for_an_existing_scheme(monkeypatch, capsys):
    course = _Course()
    course.fail.add("/grading_standards")
    rc, calls, out = _run(monkeypatch, capsys, course)
    assert rc == 1 and course.posts == 0
    assert "Nothing was created" in out


def test_a_scheme_whose_reply_was_cut_is_found_by_title(monkeypatch, capsys):
    course = _Course()
    course.cut_create = True
    rc, calls, out = _run(monkeypatch, capsys, course)
    assert rc == 0 and course.posts == 1 and len(course.schemes) == 1
    assert "it was created" in out and "created and verified" in out


def test_a_scheme_not_found_after_a_cut_reply_is_unsure_and_not_sent_again(monkeypatch, capsys):
    course = _Course()
    course.cut_create, course.search_lags = True, True
    rc, calls, out = _run(monkeypatch, capsys, course)
    assert rc == 1 and course.posts == 1
    assert "Unsure" in out and "couldn't be confirmed in Canvas" in out
    assert "Running the same command again is safe" in out


def test_attaching_stops_when_scored_work_cant_be_counted(monkeypatch, capsys):
    """A failed read must not count as 0 scored: that would get past --convert-graded."""
    course = _Course()
    course.fail.add("/assignments/10/submissions")
    rc, calls, out = _run(monkeypatch, capsys, course, "--assignment-ids", "10")
    assert rc == 1 and not any(m == "PUT" and u.endswith("/assignments/10") for m, u in calls)
    assert "couldn't count" in out and course.assignment["grading_standard_id"] is None


def test_a_course_default_that_cant_be_read_back_isnt_blamed_on_permissions(monkeypatch, capsys):
    course = _Course()
    reads = []

    def route(method, url, kwargs):
        if method == "GET" and url.endswith("/api/v1/courses/1"):
            reads.append(1)
            return _Resp(500, {"errors": "x"})
        return _Course.route(course, method, url, kwargs)
    monkeypatch.setattr(course, "route", route)
    rc, calls, out = _run(monkeypatch, capsys, course, "--set-course-default")
    assert rc == 1 and "couldn't be read back" in out and "permissions" not in out


def test_an_attach_that_cant_be_read_back_says_so(monkeypatch):
    _canvas(monkeypatch, lambda m, u, k: _Resp(200, {}))
    monkeypatch.setattr(gss, "_get", lambda *a, **k: None)
    problems = gss.attach_to_assignments("1", 7, [10])
    assert list(problems) == [10] and "couldn't be read back" in problems[10]


def test_an_attach_update_is_retried_through_a_dropped_connection(monkeypatch):
    answers = [requests.exceptions.ConnectionError("reset"), _Resp(200, {})]
    calls = _canvas(monkeypatch, lambda m, u, k: answers.pop(0))
    monkeypatch.setattr(gss, "_get", lambda *a, **k: {"grading_type": "letter_grade",
                                                      "grading_standard_id": 7})
    assert gss.attach_to_assignments("1", 7, [10]) == {} and len(calls) == 2


def test_the_next_run_after_unsure_reuses_the_scheme_that_landed(monkeypatch, capsys):
    course = _Course()
    course.cut_create, course.search_lags = True, True
    rc, _, out = _run(monkeypatch, capsys, course)
    assert rc == 1 and "Unsure" in out
    course.search_lags = False  # the next run, once Canvas lists it
    rc, _, out = _run(monkeypatch, capsys, course)
    assert rc == 0 and course.posts == 1 and len(course.schemes) == 1
    assert "already exists" in out and "tiers match" in out


def test_a_course_default_that_landed_without_an_answer_is_confirmed_by_reading_back(
        monkeypatch, capsys):
    course = _Course()

    def route(method, url, kwargs):
        if method == "PUT" and url.endswith("/api/v1/courses/1"):
            _Course.route(course, method, url, kwargs)  # Canvas applies it...
            return requests.exceptions.ConnectionError("reset")  # ...the reply is lost
        return _Course.route(course, method, url, kwargs)
    monkeypatch.setattr(course, "route", route)
    rc, _, out = _run(monkeypatch, capsys, course, "--set-course-default")
    assert rc == 0 and "course default set" in out


def test_a_course_default_canvas_was_too_busy_for_isnt_blamed_on_permissions(monkeypatch, capsys):
    course = _Course()

    def route(method, url, kwargs):
        if method == "PUT" and url.endswith("/api/v1/courses/1"):
            return _Resp(503, {"errors": "busy"})
        return _Course.route(course, method, url, kwargs)
    monkeypatch.setattr(course, "route", route)
    rc, _, out = _run(monkeypatch, capsys, course, "--set-course-default")
    assert rc == 1 and "still busy" in out and "permissions" not in out


def test_a_failed_course_default_says_the_attach_was_not_tried(monkeypatch, capsys):
    course = _Course()

    def route(method, url, kwargs):
        if method == "PUT" and url.endswith("/api/v1/courses/1"):
            return _Resp(403, {"errors": "unauthorized"})
        return _Course.route(course, method, url, kwargs)
    monkeypatch.setattr(course, "route", route)
    rc, calls, out = _run(monkeypatch, capsys, course, "--set-course-default",
                          "--assignment-ids", "10")
    assert rc == 1 and "not tried" in out and "1 assignment" in out
    assert not any(m == "PUT" and u.endswith("/assignments/10") for m, u in calls)


def test_a_partial_attach_names_what_landed_and_what_didnt(monkeypatch, capsys):
    course = _Course()
    other = {"id": 11, "name": "Quiz", "grading_type": "points", "grading_standard_id": None}

    def route(method, url, kwargs):
        if url.endswith("/assignments/11") and method == "GET":
            return _Resp(200, other)
        if url.endswith("/assignments/11") and method == "PUT":
            return _Resp(403, {"errors": "unauthorized"})
        if url.endswith("/assignments/11/submissions"):
            return _Resp(200, [])
        return _Course.route(course, method, url, kwargs)
    monkeypatch.setattr(course, "route", route)
    rc, _, out = _run(monkeypatch, capsys, course, "--assignment-ids", "10,11")
    assert rc == 1
    assert "attached and verified: 10" in out
    assert "11" in out.split("not attached")[1] and "refused (HTTP 403)" in out

"""Tests — student_late_accommodation survives a dropped connection (#445).

An override is a create, but Canvas keeps one override per student per assignment
and refuses a second (L49). An override whose reply was lost still isn't sent
again: the assignment's overrides are read back after a pause, and it counts as
done if the tool's own override for this student is there, unsure if not. Repairs
and removals are updates and deletes, retried; a removal that already landed comes
back "not found", which is done. A read that fails never counts as "nothing there"
and the run stops after 3 assignments in a row get no answer. Sleeps are skipped.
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
import student_late_accommodation as sla  # noqa: E402

UID = 100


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


_TAKEN = {"errors": {"assignment_override_students": [
    {"message": "already belongs to an assignment override", "type": "taken"}]}}


class _Course:
    """Assignments 1..n, each with an overrides list. Canvas refuses a second
    override for the same student (L49). cut: kinds whose next request Canvas
    carries out, then the reply is lost. hide: the override list reads empty.
    fail: GET kinds answering 500. lost_before_landing: the POST's reply is lost
    and it didn't land."""

    def __init__(self, n=1):
        self.assignments = {a: {"id": a, "name": f"A{a}", "published": True,
                                "due_at": "2026-12-20T06:59:00Z"} for a in range(1, n + 1)}
        self.overrides: dict[int, list] = {a: [] for a in self.assignments}
        self.next_id = 50
        self.posts = 0
        self.cut: set = set()
        self.hide = False
        self.fail: set = set()
        self.lost_before_landing = False

    def route(self, method, url, kwargs):
        path = url.split("/api/v1")[1].split("?")[0]
        lost = requests.exceptions.ReadTimeout("the reply never came")
        if path == "/courses/1/assignments" and method == "GET":
            if "list" in self.fail:
                return _Resp(500, {})
            page = (kwargs.get("params") or {}).get("page", 1)
            return _Resp(200, list(self.assignments.values()) if page == 1 else [])
        if path == "/courses/1/enrollments":
            return _Resp(200, [{"enrollment_state": "active"}])
        if path.startswith("/courses/1/modules"):
            return _Resp(200, [])
        m = re.fullmatch(r"/courses/1/assignments/(\d+)", path)
        if m and method == "GET":
            return _Resp(500, {}) if "assignment" in self.fail else _Resp(
                200, self.assignments[int(m.group(1))])
        m = re.fullmatch(r"/courses/1/assignments/(\d+)/overrides", path)
        if m and method == "GET":
            if "overrides" in self.fail:
                return _Resp(500, {})
            return _Resp(200, [] if self.hide else self.overrides[int(m.group(1))])
        if m and method == "POST":
            aid, data = int(m.group(1)), kwargs["data"]
            self.posts += 1
            if self.lost_before_landing:
                return lost
            if any(UID in o["student_ids"] for o in self.overrides[aid]):
                return _Resp(400, _TAKEN)
            self.next_id += 1
            o = {"id": self.next_id, "student_ids": [UID],
                 "title": data["assignment_override[title]"], "lock_at": None,
                 "due_at": data.get("assignment_override[due_at]")}
            self.overrides[aid].append(o)
            if "post" in self.cut:
                self.cut.discard("post")
                return lost
            return _Resp(201, o)
        m = re.fullmatch(r"/courses/1/assignments/(\d+)/overrides/(\d+)", path)
        if m and method == "DELETE":
            aid, oid = int(m.group(1)), int(m.group(2))
            before = len(self.overrides[aid])
            self.overrides[aid] = [o for o in self.overrides[aid] if o["id"] != oid]
            if len(self.overrides[aid]) == before:
                return _Resp(404, {"errors": [{"message": "The specified resource does not exist."}]})
            if "delete" in self.cut:
                self.cut.discard("delete")
                return requests.exceptions.ConnectionError("Connection aborted.")
            return _Resp(200, {"id": oid})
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
    for m in ("get", "post", "put", "delete"):
        monkeypatch.setattr(requests, m, make(m.upper()))
    monkeypatch.setattr(cr.time, "sleep", lambda s: None)
    return calls


def _run(monkeypatch, capsys, course, *argv):
    monkeypatch.setenv("CANVAS_API_TOKEN", "t")
    monkeypatch.setenv("CANVAS_BASE_URL", "https://x")
    monkeypatch.setenv("CANVAS_COURSE_ID", "1")
    monkeypatch.setattr(sla, "_course_guard", lambda *a, **k: None)
    calls = _canvas(monkeypatch, course.route)
    monkeypatch.setattr(sys, "argv", ["student_late_accommodation.py", "--user-id", str(UID),
                                      "--no-force-recalc", *argv])
    rc = sla.main()
    cap = capsys.readouterr()
    return rc, calls, cap.out + cap.err


def test_an_assignment_read_is_retried_through_a_dropped_connection(monkeypatch):
    answers = [requests.exceptions.ConnectionError("reset"), _Resp(200, {"id": 1})]
    calls = _canvas(monkeypatch, lambda m, u, k: answers.pop(0))
    assert sla.fetch_assignment("https://x", "1", 1, "t") == {"id": 1} and len(calls) == 2


def test_an_assignment_list_that_cant_be_read_changes_nothing(monkeypatch, capsys):
    course = _Course()
    course.fail.add("list")
    rc, calls, out = _run(monkeypatch, capsys, course, "--all", "--apply")
    assert rc == 1 and course.posts == 0 and "Nothing was changed" in out


def test_a_lost_override_reply_is_confirmed_by_reading_back(monkeypatch, capsys):
    course = _Course()
    course.cut.add("post")
    rc, _, out = _run(monkeypatch, capsys, course, "--assignment-id", "1", "--apply")
    assert rc == 0 and course.posts == 1 and len(course.overrides[1]) == 1
    assert "confirmed by reading it back" in out


def test_a_lost_override_reply_that_doesnt_read_back_is_unsure(monkeypatch, capsys):
    course = _Course()
    course.lost_before_landing = True
    rc, _, out = _run(monkeypatch, capsys, course, "--assignment-id", "1", "--apply")
    assert rc == 1 and course.posts == 1 and "Unsure: 1" in out and "Not done" not in out


def test_a_server_error_on_the_override_is_read_back(monkeypatch, capsys):
    course = _Course()

    def route(method, url, kwargs):
        if method == "POST":
            _Course.route(course, method, url, kwargs)  # Canvas makes it...
            return _Resp(500, {})                       # ...and answers 500
        return _Course.route(course, method, url, kwargs)
    monkeypatch.setattr(course, "route", route)
    rc, _, out = _run(monkeypatch, capsys, course, "--assignment-id", "1", "--apply")
    assert rc == 0 and len(course.overrides[1]) == 1 and "confirmed by reading it back" in out


def test_a_removal_that_landed_before_its_reply_was_lost_is_done(monkeypatch, capsys):
    course = _Course()
    course.overrides[1] = [{"id": 7, "student_ids": [UID], "title": sla._OVERRIDE_TITLE}]
    course.cut.add("delete")
    rc, _, out = _run(monkeypatch, capsys, course, "--assignment-id", "1", "--remove", "--apply")
    assert rc == 0 and course.overrides[1] == [] and "[FAIL]" not in out


def test_an_override_list_that_cant_be_read_for_remove_is_not_done(monkeypatch, capsys):
    course = _Course(n=2)
    course.fail.add("overrides")
    rc, _, out = _run(monkeypatch, capsys, course, "--all", "--remove", "--apply")
    assert rc == 1 and "Not done: 2" in out


def test_an_assignment_that_cant_be_read_is_not_done_and_the_run_goes_on(monkeypatch, capsys):
    course = _Course(n=2)
    reads = []

    def route(method, url, kwargs):
        if method == "GET" and re.search(r"/assignments/\d+$", url.split("?")[0]):
            reads.append(url)
            if len(reads) == 1:
                return _Resp(500, {})
        return _Course.route(course, method, url, kwargs)
    monkeypatch.setattr(course, "route", route)
    rc, _, out = _run(monkeypatch, capsys, course, "--all", "--apply")
    assert rc == 1 and "Not done: 1" in out and len(course.overrides[2]) == 1


def test_the_run_stops_when_canvas_stops_answering(monkeypatch, capsys):
    course = _Course(n=5)

    def route(method, url, kwargs):
        if method == "POST":
            return requests.exceptions.ConnectionError(
                "Failed to establish a new connection: [Errno 61] Connection refused")
        return _Course.route(course, method, url, kwargs)
    monkeypatch.setattr(course, "route", route)
    rc, calls, out = _run(monkeypatch, capsys, course, "--all", "--apply")
    posts = sum(1 for m, _ in calls if m == "POST")
    assert rc == 1 and posts == 3 * 4 and "Not tried: 2" in out


# --- review: what the read-back confirms, causes, counts --------------------

def test_an_older_override_isnt_taken_for_this_runs_after_a_lost_reply(monkeypatch, capsys):
    """An old late grace that still has its Until date: Canvas refuses the new one
    (L49), and the read-back must repair the old one, not call it confirmed."""
    course = _Course()
    old = {"id": 7, "student_ids": [UID], "title": sla._OVERRIDE_TITLE,
           "lock_at": "2026-12-21T06:59:00Z", "due_at": "2026-12-20T06:59:00Z"}
    course.overrides[1] = [old]
    puts = []

    def route(method, url, kwargs):
        if method == "POST":
            _Course.route(course, method, url, kwargs)  # refused: taken...
            return requests.exceptions.ReadTimeout("the reply never came")  # ...reply lost
        if method == "PUT":
            puts.append(kwargs["data"])
            old["lock_at"] = None
            return _Resp(200, dict(old))
        return _Course.route(course, method, url, kwargs)
    monkeypatch.setattr(course, "route", route)
    rc, _, out = _run(monkeypatch, capsys, course, "--assignment-id", "1", "--apply")
    assert rc == 0 and len(puts) == 1 and "[FIXED]" in out
    assert "confirmed by reading it back" not in out


def test_an_older_reschedule_isnt_taken_for_a_different_one(monkeypatch, capsys):
    course = _Course()
    course.overrides[1] = [{"id": 7, "student_ids": [UID], "title": sla._SHIFT_TITLE,
                            "due_at": "2026-12-22T06:59:00Z", "lock_at": None}]
    course.lost_before_landing = True
    rc, _, out = _run(monkeypatch, capsys, course, "--assignment-id", "1",
                      "--shift-by-days", "3", "--apply")
    assert "confirmed by reading it back" not in out and "--remove it first" in out


def test_remove_counts_only_what_it_removed(monkeypatch, capsys):
    course = _Course(n=2)
    course.fail.add("overrides")
    rc, _, out = _run(monkeypatch, capsys, course, "--all", "--remove", "--apply")
    assert "Removed 0" in out and "Removed -" not in out


def test_a_refusal_isnt_called_no_answer_and_doesnt_stop_the_run(monkeypatch, capsys):
    course = _Course(n=5)

    def route(method, url, kwargs):
        if method == "GET" and re.search(r"/assignments/\d+$", url.split("?")[0]):
            return _Resp(404, {})
        return _Course.route(course, method, url, kwargs)
    monkeypatch.setattr(course, "route", route)
    rc, _, out = _run(monkeypatch, capsys, course, "--all", "--apply")
    assert rc == 1 and "Not done: 5" in out and "Not tried" not in out
    assert "didn't answer" not in out and "HTTP 404" in out


def test_a_failed_check_after_a_refusal_says_running_again_may_help(monkeypatch, capsys):
    course = _Course()
    course.overrides[1] = [{"id": 7, "student_ids": [UID], "title": sla._OVERRIDE_TITLE,
                            "lock_at": None}]
    course.fail.add("overrides")
    rc, _, out = _run(monkeypatch, capsys, course, "--assignment-id", "1", "--apply")
    assert rc == 1 and "couldn't read the overrides" in out
    assert "already belongs to an assignment override" in out


def test_a_repair_canvas_is_too_busy_for_is_named_and_counts_toward_the_stop(monkeypatch, capsys):
    course = _Course(n=4)
    for a in course.overrides:
        course.overrides[a] = [{"id": 70 + a, "student_ids": [UID], "title": sla._OVERRIDE_TITLE,
                                "lock_at": "2026-12-21T06:59:00Z"}]

    def route(method, url, kwargs):
        if method == "PUT":
            return _Resp(503, {})
        return _Course.route(course, method, url, kwargs)
    monkeypatch.setattr(course, "route", route)
    rc, _, out = _run(monkeypatch, capsys, course, "--all", "--apply")
    assert rc == 1 and "still busy" in out and "Not tried: 1" in out


def test_a_reschedule_preview_survives_a_failed_read(monkeypatch, capsys):
    course = _Course()
    course.fail.add("assignment")
    rc, _, out = _run(monkeypatch, capsys, course, "--assignment-id", "1", "--shift-by-days", "3")
    assert rc == 1 and "couldn't read" in out


def test_a_run_says_how_many_were_done(monkeypatch, capsys):
    course = _Course(n=2)
    rc, _, out = _run(monkeypatch, capsys, course, "--all", "--apply")
    assert rc == 0 and "Done: 2" in out

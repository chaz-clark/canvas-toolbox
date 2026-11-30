"""Tests — the peer review tools survive a dropped connection without duplicating (#445).

peer_review_setup creates an assignment, then its peer rubric. A create whose reply
was cut is never sent again: it's looked for (the assignment by title, the rubric on
the assignment) after a pause. A title search that fails is not "no such assignment",
which would create a second one.

peer_review_assign creates reviewer pairings. A pairing whose reply was lost isn't
sent again in the run: the read-back at the end shows whether it landed (L45 shows
only that a repeat sent later is safe, which is what a re-run does). The report's
counts come from that read-back. The run stops when Canvas stops answering, and a
read-back that fails says the result is unknown. Sleeps are skipped.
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
import peer_review_assign as pra  # noqa: E402
import peer_review_setup as prs  # noqa: E402

_SPEC = "Prepared?:yesno;Effort:1-5"


class _Resp:
    def __init__(self, status=200, body=None):
        self.status_code, self.headers = status, {}
        self._body = {} if body is None else body
        self.text = json.dumps(self._body)

    def json(self):
        return self._body


def _canvas(monkeypatch, route):
    """requests.get/post answer through route(method, url, kwargs); calls recorded."""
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
    return calls


# --- peer_review_setup -------------------------------------------------------

def test_setup_reads_are_retried_through_a_dropped_connection(monkeypatch):
    answers = [requests.exceptions.ConnectionError("reset"), _Resp(200, ["x"])]
    calls = _canvas(monkeypatch, lambda m, u, k: answers.pop(0))
    monkeypatch.setattr(prs, "CANVAS_BASE_URL", "https://x")
    assert prs._get("/courses/1/features/enabled") == ["x"] and len(calls) == 2


def test_a_title_search_that_fails_is_not_no_such_assignment(monkeypatch):
    monkeypatch.setattr(prs, "_get", lambda *a, **k: None)
    with pytest.raises(prs.ReadFailed):
        prs.find_existing("1", "Prep")


class _SetupCanvas:
    """A course for peer_review_setup. cut_assignment / cut_rubric: Canvas makes it,
    then the reply is cut. search_lags: a new assignment isn't in the search yet."""

    def __init__(self):
        self.assignment = None
        self.rubric_posts = 0
        self.cut_assignment = self.cut_rubric = self.search_lags = False

    def route(self, method, url, kwargs):
        if method == "GET" and url.endswith("/features/enabled"):
            return _Resp(200, [])
        if method == "GET" and url.endswith("/courses/1/assignments"):
            return _Resp(200, [] if (self.search_lags or not self.assignment) else [self.assignment])
        if method == "GET" and url.endswith("/assignments/9"):
            return _Resp(200, self.assignment)
        if method == "POST" and url.endswith("/courses/1/assignments"):
            self.assignment = {"id": 9, "name": "Prep", "published": False, "peer_reviews": True,
                               "anonymous_peer_reviews": True, "automatic_peer_reviews": False}
            if self.cut_assignment:
                return requests.exceptions.ReadTimeout("the reply never came")
            return _Resp(200, self.assignment)
        if method == "POST" and url.endswith("/courses/1/rubrics"):
            self.rubric_posts += 1
            self.assignment["rubric"] = [{"description": "Prepared?"}, {"description": "Effort"}]
            if self.cut_rubric:
                return requests.exceptions.ReadTimeout("the reply never came")
            return _Resp(200, {"rubric": {"id": 1}})
        raise AssertionError((method, url))


def _setup(monkeypatch, capsys, canvas):
    calls = _canvas(monkeypatch, canvas.route)
    monkeypatch.setattr(prs, "CANVAS_API_TOKEN", "t")
    monkeypatch.setattr(prs, "CANVAS_BASE_URL", "https://x")
    monkeypatch.setattr(prs.guard, "enforce", lambda **k: None)
    monkeypatch.setattr(sys, "argv", ["peer_review_setup.py", "--course-id", "1",
                                      "--title", "Prep", "--criteria", _SPEC, "--apply"])
    rc = prs.main()
    return rc, calls, capsys.readouterr().out


def _posts(calls, tail):
    return sum(1 for m, u in calls if m == "POST" and u.endswith(tail))


def test_setup_stops_when_it_cant_check_for_an_existing_assignment(monkeypatch, capsys):
    canvas = _SetupCanvas()

    def route(method, url, kwargs):
        if method == "GET" and url.endswith("/courses/1/assignments"):
            return _Resp(500, {"errors": "x"})
        return canvas.route(method, url, kwargs)
    monkeypatch.setattr(canvas, "route", route)
    rc, calls, out = _setup(monkeypatch, capsys, canvas)
    assert rc == 1 and not any(m == "POST" for m, _ in calls)
    assert "Nothing was created" in out and "didn't answer, or refused" in out


def test_an_assignment_whose_reply_was_cut_is_found_by_title(monkeypatch, capsys):
    canvas = _SetupCanvas()
    canvas.cut_assignment = True
    rc, calls, out = _setup(monkeypatch, capsys, canvas)
    assert rc == 0 and _posts(calls, "/courses/1/assignments") == 1
    assert canvas.rubric_posts == 1 and "it was created" in out


def test_an_assignment_not_found_after_a_cut_reply_is_unsure_and_not_sent_again(monkeypatch, capsys):
    canvas = _SetupCanvas()
    canvas.cut_assignment, canvas.search_lags = True, True
    rc, calls, out = _setup(monkeypatch, capsys, canvas)
    assert rc == 1 and _posts(calls, "/courses/1/assignments") == 1 and canvas.rubric_posts == 0
    assert "UNSURE" in out and "Running the same command again is safe" in out


def test_a_cut_reply_then_a_failed_search_is_unsure_not_a_crash(monkeypatch, capsys):
    canvas = _SetupCanvas()
    canvas.cut_assignment = True
    searches = []

    def route(method, url, kwargs):
        if method == "GET" and url.endswith("/courses/1/assignments"):
            searches.append(1)
            if len(searches) > 1:  # the first search (before creating) answers
                return _Resp(500, {"errors": "x"})
        return _SetupCanvas.route(canvas, method, url, kwargs)
    monkeypatch.setattr(canvas, "route", route)
    rc, calls, out = _setup(monkeypatch, capsys, canvas)
    assert rc == 1 and _posts(calls, "/courses/1/assignments") == 1 and "UNSURE" in out


def test_a_rubric_whose_reply_was_cut_is_found_on_the_assignment(monkeypatch, capsys):
    canvas = _SetupCanvas()
    canvas.cut_rubric = True
    rc, calls, out = _setup(monkeypatch, capsys, canvas)
    assert rc == 0 and canvas.rubric_posts == 1
    assert "the rubric is on the assignment" in out and "peer rubric attached and verified" in out


# --- peer_review_assign ------------------------------------------------------

def test_a_pairing_whose_reply_was_lost_is_not_sent_again(monkeypatch):
    calls = _canvas(monkeypatch, lambda m, u, k: requests.exceptions.ReadTimeout("t"))
    monkeypatch.setattr(pra, "CANVAS_BASE_URL", "https://x")
    ok, why = pra._post("/courses/1/assignments/5/submissions/7/peer_reviews", {"user_id": "2"})
    assert not ok and why.startswith(pra.NO_ANSWER) and len(calls) == 1


def test_a_pairing_canvas_never_received_is_retried(monkeypatch):
    refused = requests.exceptions.ConnectionError(
        "Failed to establish a new connection: [Errno 61] Connection refused")
    answers = [refused, _Resp(200, {"id": 1})]
    calls = _canvas(monkeypatch, lambda m, u, k: answers.pop(0))
    monkeypatch.setattr(pra, "CANVAS_BASE_URL", "https://x")
    ok, _ = pra._post("/courses/1/assignments/5/submissions/7/peer_reviews", {"user_id": "2"})
    assert ok and len(calls) == 2


def test_still_busy_after_the_retries_counts_as_no_answer(monkeypatch):
    _canvas(monkeypatch, lambda m, u, k: _Resp(503, {"errors": "busy"}))
    monkeypatch.setattr(pra, "CANVAS_BASE_URL", "https://x")
    ok, why = pra._post("/courses/1/assignments/5/submissions/7/peer_reviews", {"user_id": "2"})
    assert not ok and why.startswith(pra.NO_ANSWER)


def test_assign_reads_are_retried_through_a_dropped_connection(monkeypatch):
    answers = [requests.exceptions.ConnectionError("reset"), _Resp(200, [{"id": 1}])]
    calls = _canvas(monkeypatch, lambda m, u, k: answers.pop(0))
    monkeypatch.setattr(pra, "CANVAS_BASE_URL", "https://x")
    assert pra._get_all("/courses/1/group_categories") == [{"id": 1}] and len(calls) == 2


_IDS = [11, 12, 13, 14]


class _AssignCanvas:
    def __init__(self, post_result=(True, ""), readback=True):
        self.posts, self.post_result, self.readback = [], post_result, readback
        self.landed_every = 1  # every Nth pairing sent is in Canvas

    def get_all(self, endpoint, params=None):
        if endpoint.endswith("/assignments/5"):
            return {"id": 5, "name": "Prep", "peer_reviews": True, "group_category_id": None}
        if endpoint == "/group_categories/3":
            return {"id": 3, "name": "Groups", "self_signup": None}
        if endpoint == "/group_categories/3/groups":
            return [{"id": 30}]
        if endpoint == "/groups/30/users":
            return [{"id": i} for i in _IDS]
        if endpoint.endswith("/enrollments"):
            return [{"user_id": i} for i in _IDS]
        if endpoint.endswith("/submissions"):
            return [{"id": 100 + i, "user_id": i, "workflow_state": "submitted"} for i in _IDS]
        if endpoint.endswith("/peer_reviews"):
            if not self.posts:
                return []
            return None if not self.readback else [
                {"assessor_id": int(f["user_id"]), "user_id": int(ep.split("/submissions/")[1]
                                                                   .split("/")[0]) - 100}
                for n, (ep, f) in enumerate(self.posts) if n % self.landed_every == 0]
        raise AssertionError(endpoint)

    def post(self, endpoint, form):
        self.posts.append((endpoint, form))
        return self.post_result


def _assign(monkeypatch, capsys, canvas):
    monkeypatch.setattr(pra, "CANVAS_API_TOKEN", "t")
    monkeypatch.setattr(pra, "CANVAS_BASE_URL", "https://x")
    monkeypatch.setattr(pra.guard, "enforce", lambda **k: None)
    monkeypatch.setattr(pra, "_get_all", canvas.get_all)
    monkeypatch.setattr(pra, "_post", canvas.post)
    monkeypatch.setattr(sys, "argv", ["peer_review_assign.py", "--course-id", "1",
                                      "--assignment-id", "5", "--group-set-id", "3", "--apply"])
    return pra.main(), capsys.readouterr().out


def test_pairing_stops_when_canvas_stops_answering(monkeypatch, capsys):
    """The 3 replies were lost but the pairings landed: the read-back decides."""
    canvas = _AssignCanvas(post_result=(False, pra.NO_ANSWER + " (the reply was lost)"))
    rc, out = _assign(monkeypatch, capsys, canvas)
    assert rc == 1 and len(canvas.posts) == 3  # of 12 pairings, then nothing more is sent
    assert "3 of 12 pairing(s) are in Canvas" in out
    assert "not tried: 9" in out and "not done" not in out and "did not read back" not in out


def test_the_report_counts_what_read_back_not_what_canvas_answered(monkeypatch, capsys):
    canvas = _AssignCanvas(post_result=(False, pra.NO_ANSWER + " (the reply was lost)"))
    canvas.landed_every = 2  # every other lost pairing did land
    rc, out = _assign(monkeypatch, capsys, canvas)
    assert "of 12 pairing(s) are in Canvas" in out and "not done:" in out
    lines = [ln for ln in out.splitlines() if "are in Canvas" in ln or "not done:" in ln]
    landed = int(lines[0].split("✓ ")[1].split(" of")[0])
    not_done = int(lines[1].split("not done: ")[1].split(" ")[0])
    assert landed + not_done == len(canvas.posts)


def test_a_readback_that_fails_says_the_result_is_unknown(monkeypatch, capsys):
    canvas = _AssignCanvas(readback=False)
    rc, out = _assign(monkeypatch, capsys, canvas)
    assert rc == 1 and len(canvas.posts) == 12
    assert "Couldn't read the pairings back" in out and "did not read back" not in out


def test_an_assignment_id_that_cant_be_read_doesnt_claim_it_isnt_there(monkeypatch, capsys):
    monkeypatch.setattr(pra, "CANVAS_API_TOKEN", "t")
    monkeypatch.setattr(pra, "CANVAS_BASE_URL", "https://x")
    monkeypatch.setattr(pra.guard, "enforce", lambda **k: None)
    monkeypatch.setattr(pra, "_get_all", lambda *a, **k: None)
    monkeypatch.setattr(sys, "argv", ["peer_review_assign.py", "--course-id", "1",
                                      "--assignment-id", "5", "--group-set-id", "3", "--apply"])
    assert pra.main() == 2
    out = capsys.readouterr().out
    assert "check the id" in out and "Nothing was changed" in out


def test_an_assignment_search_that_fails_is_not_not_found(monkeypatch, capsys):
    monkeypatch.setattr(pra, "CANVAS_API_TOKEN", "t")
    monkeypatch.setattr(pra, "CANVAS_BASE_URL", "https://x")
    monkeypatch.setattr(pra.guard, "enforce", lambda **k: None)
    monkeypatch.setattr(pra, "_get_all", lambda *a, **k: None)
    monkeypatch.setattr(sys, "argv", ["peer_review_assign.py", "--course-id", "1",
                                      "--title", "Prep", "--group-set-id", "3", "--apply"])
    assert pra.main() == 1
    out = capsys.readouterr().out
    assert "couldn't read" in out and "Nothing was changed" in out

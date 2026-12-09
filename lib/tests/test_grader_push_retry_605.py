"""Tests — updating grades in Canvas survives a dropped connection (#605, #445).

A grade-and-comment write is sent once: a comment sent twice is added twice (L50).
After no answer or a server error, the submission is read back (the grade, and one
more copy of this comment than before). Busy and never-connected calls are retried
by the shared rules. The run ends with Done / Not done / Unsure / Not tried, and
stops after 3 calls in a row with no answer or busy; a refusal doesn't count.
"""
import sys
from pathlib import Path

import pytest
import requests

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import _canvas_retry as cr  # noqa: E402
import grader_push as gp  # noqa: E402

TEXT = "Nice work (fake).\n\n— AI drafted, instructor reviewed"
DATA = {"submission[posted_grade]": "3", "comment[text_comment]": TEXT}


@pytest.fixture(autouse=True)
def _no_pauses(monkeypatch):
    monkeypatch.setattr(cr.time, "sleep", lambda s: None)


class _R:
    def __init__(self, status, body=None):
        self.status_code, self._b, self.text, self.headers = status, body or {}, "x", {}

    def json(self):
        return self._b

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code))


def _canvas(monkeypatch, put_answers, reads=()):
    """put_answers: what each PUT gets (a status code or an exception).
    reads: the submission each read-back returns (a dict, or an exception)."""
    calls = {"put": 0, "get": 0}
    puts, gets = list(put_answers), list(reads)

    def put(url, **k):
        calls["put"] += 1
        a = puts.pop(0)
        if isinstance(a, Exception):
            raise a
        return _R(a, {"submission_comments": [{"id": 55, "comment": TEXT}]})

    def get(url, **k):
        calls["get"] += 1
        a = gets.pop(0) if gets else gets_last[0]
        if isinstance(a, Exception):
            raise a
        return _R(200, a)
    gets_last = [reads[-1]] if reads else [{}]
    monkeypatch.setattr(gp.requests, "put", put)
    monkeypatch.setattr(gp.requests, "get", get)
    return calls


def _send(before=0):
    outcome, info, _answered = gp.send_once("https://c.test", "42", {}, "7", 900001, DATA,
                                            before=before)
    return outcome, info


LANDED = {"entered_score": 3.0, "score": 3.0, "entered_grade": "3",
          "submission_comments": [{"id": 54, "comment": "older"}, {"id": 61, "comment": TEXT}]}
MISSING = {"entered_score": 1.0, "score": 1.0, "submission_comments": []}


def test_an_answered_write_is_sent(monkeypatch):
    calls = _canvas(monkeypatch, [200])
    outcome, info = _send()
    assert outcome == "sent" and calls["put"] == 1 and info.status_code == 200


def test_a_refusal_is_refused_and_not_read_back(monkeypatch):
    calls = _canvas(monkeypatch, [403])
    assert _send()[0] == "refused" and calls["get"] == 0


def test_still_busy_after_retries_is_busy(monkeypatch):
    calls = _canvas(monkeypatch, [503, 503, 503, 503])
    assert _send()[0] == "busy" and calls["put"] == 4 and calls["get"] == 0


def test_never_connected_is_no_answer_and_not_read_back(monkeypatch):
    never = requests.ConnectionError("Failed to establish a new connection")
    calls = _canvas(monkeypatch, [never] * 4)
    assert _send()[0] == "no answer" and calls["put"] == 4 and calls["get"] == 0


@pytest.mark.parametrize("lost", [502, requests.ReadTimeout("reply lost")])
def test_a_lost_reply_that_landed_is_confirmed_by_reading_it_back(monkeypatch, lost):
    calls = _canvas(monkeypatch, [lost], reads=[LANDED])
    outcome, comment_id = _send()
    assert outcome == "confirmed" and comment_id == 61
    assert calls["put"] == 1                      # never sent again (L50)


def test_a_500_is_read_back_too(monkeypatch):
    calls = _canvas(monkeypatch, [500], reads=[LANDED])
    assert _send()[0] == "confirmed" and calls["put"] == 1


def test_a_lost_reply_not_found_is_unsure(monkeypatch):
    calls = _canvas(monkeypatch, [502], reads=[MISSING, MISSING])
    assert _send()[0] == "unsure" and calls["put"] == 1 and calls["get"] == 2


def test_a_read_back_canvas_doesnt_answer_is_unsure(monkeypatch):
    down = requests.ConnectionError("Failed to establish a new connection")
    _canvas(monkeypatch, [502], reads=[down])
    assert _send()[0] == "unsure"


def test_the_comment_must_be_one_more_copy_than_before(monkeypatch):
    """The same words were already there once: one copy is not this run's."""
    one_copy = dict(LANDED, submission_comments=[{"id": 61, "comment": TEXT}])
    _canvas(monkeypatch, [502], reads=[one_copy, one_copy])
    assert _send(before=1)[0] == "unsure"


def test_without_a_before_count_a_lost_comment_is_unsure(monkeypatch):
    _canvas(monkeypatch, [502], reads=[LANDED, LANDED])
    assert _send(before=None)[0] == "unsure"


def test_a_grade_is_read_back_before_any_late_deduction():
    late = {"score": 2.7, "entered_score": 3.0, "grade": "2.7", "entered_grade": "3"}
    assert gp.grade_landed(late, "3") is True
    assert gp.grade_landed({"entered_grade": "B+", "grade": "B"}, "B+") is True
    assert gp.grade_landed({"entered_score": 2.0, "score": 2.0}, "3") is False


# --- the run's outcomes and the stop rule ------------------------------------------

def test_three_in_a_row_with_no_answer_stops_the_run():
    o = gp.RunOutcomes()
    for k, out in (("A", "sent"), ("B", "unsure"), ("C", "busy"), ("D", "no answer")):
        o.record(k, out, answered=False)
    assert o.stopped


def test_a_server_error_that_answered_or_a_confirmed_write_starts_the_count_again():
    """Only no answer and busy count (#606's rule); a confirmed write is done, as in
    the accommodation tools."""
    o = gp.RunOutcomes()
    o.record("A", "no answer", answered=False)
    o.record("B", "busy", answered=False)
    o.record("C", "unsure", answered=True)        # Canvas answered 500
    o.record("D", "no answer", answered=False)
    o.record("E", "confirmed", answered=False)
    o.record("F", "no answer", answered=False)
    assert not o.stopped


def test_a_refusal_breaks_the_streak():
    o = gp.RunOutcomes()
    for k, out in (("A", "unsure"), ("B", "busy"), ("C", "refused"), ("D", "no answer")):
        o.record(k, out, answered=out == "refused")
    assert not o.stopped


def test_the_report_names_every_outcome(capsys):
    o = gp.RunOutcomes()
    o.record("A", "sent")
    o.record("B", "confirmed")
    o.record("C", "refused", "HTTP 403")
    o.record("D", "unsure")
    o.not_tried.append("E")
    assert o.report() is True                     # something wasn't done
    out = capsys.readouterr().out
    assert "Done: 2" in out and "1 confirmed by reading it back" in out
    assert "Not done" in out and "C (HTTP 403)" in out
    assert "Unsure" in out and "D" in out and "SpeedGrader" in out
    assert "Not tried" in out and "E" in out


def test_a_clean_run_reports_done_only(capsys):
    o = gp.RunOutcomes()
    o.record("A", "sent")
    assert o.report() is False
    out = capsys.readouterr().out
    assert "Done: 1" in out and "Unsure" not in out and "Not tried" not in out


def test_the_answer_is_reported_with_the_outcome(monkeypatch):
    _canvas(monkeypatch, [502], reads=[LANDED])
    assert gp.send_once("https://c.test", "42", {}, "7", 1, DATA, before=0)[2] is False
    _canvas(monkeypatch, [500], reads=[LANDED])
    assert gp.send_once("https://c.test", "42", {}, "7", 1, DATA, before=0)[2] is True


def test_two_grades_it_cant_classify_never_match():
    assert gp.grade_landed({"entered_grade": "Building", "grade": "Building"}, "Solid") is False
    assert gp.grade_landed({"entered_grade": "Solid"}, "Solid") is False


def test_the_not_done_message_says_it_plainly_first(capsys):
    gp.say_outcome("A-1", "busy", "HTTP 503")
    gp.say_outcome("A-2", "no answer", "ConnectionError")
    gp.say_outcome("A-3", "unsure", "not found by reading it back")
    out = capsys.readouterr().out
    assert "Not done A-1: Canvas was still busy after several tries (HTTP 503)" in out
    assert "Not done A-2: Canvas didn't answer after several tries (ConnectionError)" in out
    assert "Unsure A-3:" in out and "UNSURE" not in out and "NOT DONE" not in out


def test_before_count_is_none_for_a_student_missing_from_the_read():
    assert gp.copies_before({1: ["x"]}, 2, "x") is None
    assert gp.copies_before(None, 1, "x") is None
    assert gp.copies_before({1: ["x", "y", "x"]}, 1, "x") == 2


# --- taking back a comment -----------------------------------------------------

def _retract(monkeypatch, tmp_path, answers):
    """Fake grading folder: two keys whose comments were logged (fake data)."""
    log = tmp_path / ".push_log.md"
    log.write_text("- K-1: comment 11 updated on assignment 7\n"
                   "- K-2: comment 12 updated on assignment 7\n")
    import json
    (tmp_path / ".keymap.json").write_text(json.dumps({"map": {"K-1": "f1", "K-2": "f2"}}))
    monkeypatch.setattr(gp, "resolve_challenge_dir", lambda *a, **k: tmp_path)
    monkeypatch.setattr(gp, "fetch_submissions", lambda *a, **k: [])
    monkeypatch.setattr(gp, "resolve_user_id", lambda fname, subs: {"f1": 1, "f2": 2}[fname])
    monkeypatch.setattr(gp, "guard_enforce", lambda *a, **k: None)
    seq = list(answers)

    def delete(url, **k):
        a = seq.pop(0)
        if isinstance(a, Exception):
            raise a
        return _R(a)
    monkeypatch.setattr(gp.requests, "delete", delete)
    args = type("A", (), dict(assignment_id="7", retract_keys=None, update=True, yes=True,
                              challenge_dir=str(tmp_path), allow_enrolled=False))()
    rc = gp._retract_main("https://c.test", "42", {}, args, log, "K")
    return rc, log.read_text()


def test_take_back_counts_not_found_as_already_gone(monkeypatch, tmp_path, capsys):
    rc, log = _retract(monkeypatch, tmp_path, [404, 200])
    assert rc == 0
    assert "K-1: comment 11 retracted" in log and "K-2: comment 12 retracted" in log


def test_take_back_survives_canvas_not_answering(monkeypatch, tmp_path, capsys):
    down = requests.ConnectionError("Failed to establish a new connection")
    rc, log = _retract(monkeypatch, tmp_path, [down] * 4 + [200])
    out = capsys.readouterr().out
    assert rc != 0 and "K-2: comment 12 retracted" in log and "K-1: comment 11 retracted" not in log
    assert "Not done" in out

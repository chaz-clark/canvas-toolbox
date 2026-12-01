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
    return gp.send_once("https://c.test", "42", {}, "7", 900001, DATA, before=before)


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
        o.record(k, out)
    assert o.stopped


def test_a_refusal_breaks_the_streak():
    o = gp.RunOutcomes()
    for k, out in (("A", "unsure"), ("B", "busy"), ("C", "refused"), ("D", "no answer")):
        o.record(k, out)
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

"""Tests — fixing a grade stuck at "submitted" never changes the grade (#627, L43).

grader_audit_workflow --fix (and grader_push --auto-fix-workflow) sent the
submission's `grade` again to make Canvas mark it graded. For a late submission
that's the score after the late deduction, and Canvas applies the late policy to
what it receives, so the deduction was taken twice. Now:
  - the score as entered (before any deduction) is sent, never the letter or the
    shown grade;
  - before writing, the grade the CURRENT late policy would give the latest attempt
    is worked out, as grader_quiz_clear_pending does; if it isn't the grade shown now
    (the policy changed, or the resubmission is later), the student is left alone;
  - after writing, the score is read back; a change is reported as Not done.
"""
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import grader_audit_workflow as gaw  # noqa: E402

DAY = 86400
POLICY = {"late_submission_deduction_enabled": True, "late_submission_deduction": 10,
          "late_submission_interval": "day"}
# 10 points, 4 days late at 10%/day: 8 entered, 4 shown.
LATE = {"user_id": 5, "workflow_state": "submitted", "grade": "4", "score": 4.0,
        "entered_grade": "8", "entered_score": 8.0, "late": True, "seconds_late": 4 * DAY - 60}
ON_TIME = {"user_id": 6, "workflow_state": "submitted", "grade": "9", "score": 9.0,
           "entered_score": 9.0, "late": False, "seconds_late": 0}


def test_the_score_as_entered_is_sent_never_the_letter():
    assert gaw.grade_to_resend(LATE) == "8"
    assert gaw.grade_to_resend({"grade": "C", "entered_grade": "B", "entered_score": 85.0}) == "85"
    assert gaw.grade_to_resend({"grade": "7.5", "entered_score": 7.5}) == "7.5"


def test_with_no_score_as_entered_there_is_nothing_to_send():
    assert gaw.grade_to_resend({"grade": "5", "score": 5.0}) is None


@pytest.fixture
def canvas(monkeypatch):
    state = {"subs": [LATE, ON_TIME], "policy": POLICY, "sent": [], "after": {}}
    monkeypatch.setattr(gaw, "_canvas_env", lambda c: ("t", "42", "https://c.test"))
    monkeypatch.setattr(gaw, "guard_enforce", lambda *a, **k: None)
    monkeypatch.setattr(gaw, "fetch_submissions", lambda *a: state["subs"])
    monkeypatch.setattr(gaw, "fetch_assignment_meta",
                        lambda *a: {"points_possible": 10, "grading_type": "points"})
    monkeypatch.setattr(gaw, "fetch_late_policy", lambda *a: state["policy"])
    monkeypatch.setattr(gaw, "repost_grade",
                        lambda b, c, h, aid, uid, g: state["sent"].append((uid, g)) or SimpleNamespace(status_code=200))
    monkeypatch.setattr(gaw, "read_score",
                        lambda b, c, h, aid, uid: state["after"].get(uid, {5: 4.0, 6: 9.0}[uid]))

    def run():
        monkeypatch.setattr(sys, "argv", ["grader_audit_workflow.py", "--assignment-id", "7",
                                          "--fix", "--yes"])
        return gaw.main()
    state["run"] = run
    return state


def test_the_fix_sends_the_entered_scores(canvas):
    assert canvas["run"]() == 0
    assert canvas["sent"] == [(5, "8"), (6, "9")]


def test_a_changed_late_policy_leaves_the_late_student_alone(canvas, capsys):
    canvas["policy"] = dict(POLICY, late_submission_deduction=25)  # would now give 0, not 4
    assert canvas["run"]() == 0
    assert canvas["sent"] == [(6, "9")]
    assert "left alone" in capsys.readouterr().out


def test_an_unreadable_late_policy_leaves_late_students_alone(canvas, capsys):
    canvas["policy"] = None
    assert canvas["run"]() == 2  # someone was left out because Canvas couldn't be read
    assert canvas["sent"] == [(6, "9")]


def test_a_grade_that_changed_anyway_is_not_done(canvas, capsys):
    canvas["after"] = {5: 2.0}
    assert canvas["run"]() == 2
    assert "changed from 4" in capsys.readouterr().err

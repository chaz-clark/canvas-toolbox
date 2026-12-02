"""Tests — fixing a grade stuck at "submitted" sends the grade as entered (#627, L43).

grader_audit_workflow --fix (and grader_push --auto-fix-workflow) sent the
submission's `grade` again to make Canvas mark it graded. For a late submission
that's the score after the late deduction, and Canvas applies the late policy to
what it receives, so the deduction was taken twice. Now the grade as entered
(before any deduction) is sent, as grader_quiz_clear_pending does.
"""
import sys
from pathlib import Path

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import grader_audit_workflow as gaw  # noqa: E402

LATE = {"user_id": 5, "workflow_state": "submitted", "grade": "5", "score": 5.0,
        "entered_grade": "8", "entered_score": 8.0}


def test_a_late_grade_is_sent_as_entered():
    assert gaw.grade_to_resend(LATE) == "8"


def test_without_entered_grade_the_entered_score_is_used():
    sub = {k: v for k, v in LATE.items() if k != "entered_grade"}
    assert gaw.grade_to_resend(sub) == "8"


def test_a_letter_grade_is_sent_as_entered():
    assert gaw.grade_to_resend({"grade": "C", "entered_grade": "B", "entered_score": 85.0}) == "B"


def test_with_nothing_entered_it_falls_back_to_the_shown_grade():
    assert gaw.grade_to_resend({"grade": "5", "score": 5.0}) == "5"


def test_the_fix_sends_the_entered_grade(monkeypatch, capsys):
    sent = []
    monkeypatch.setattr(gaw, "_canvas_env", lambda c: ("t", "42", "https://c.test"))
    monkeypatch.setattr(gaw, "guard_enforce", None, raising=False)
    monkeypatch.setattr(gaw, "fetch_submissions", lambda *a: [LATE])
    monkeypatch.setattr(gaw, "repost_grade", lambda b, c, h, aid, uid, g: sent.append(g) or True)
    monkeypatch.setattr(sys, "argv", ["grader_audit_workflow.py", "--assignment-id", "7",
                                      "--fix", "--yes"])
    assert gaw.main() == 0
    assert sent == ["8"]

"""Tests — a grade correction on a late submission is held against the grade as
entered (#630, L43).

grader_correct compared what it sent with Canvas's `score`, the score after the late
deduction. On a late submission, sending 8 shows as 4 under a 10%-a-day policy, so the
read-back said MISMATCH though Canvas held exactly 8 as entered; and the plan compared
a new grade with the deducted score. Now a number is held against `entered_score` and
anything else against `entered_grade`, falling back to score/grade.
"""
import sys
from pathlib import Path

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import grader_correct as gc  # noqa: E402

LATE = {"grade": "4", "score": 4.0, "entered_grade": "8", "entered_score": 8.0}


def test_a_late_correction_that_landed_counts_as_landed():
    assert gc.landed(LATE, "8") is True
    assert gc.landed(LATE, "4") is False


def test_the_plan_compares_with_the_grade_as_entered():
    assert gc.comparable_current(LATE, "8") == 8.0
    assert gc.classify_change(gc.comparable_current(LATE, "8"), "8") == "same"


def test_a_letter_is_held_against_the_letter_as_entered():
    sub = {"grade": "C", "score": 75.0, "entered_grade": "B", "entered_score": 85.0}
    assert gc.landed(sub, "B") is True


def test_without_entered_values_it_falls_back_as_before():
    assert gc.landed({"grade": "Strong", "score": 3.0}, "3") is True
    assert gc.landed({"grade": "B+"}, "B+") is True

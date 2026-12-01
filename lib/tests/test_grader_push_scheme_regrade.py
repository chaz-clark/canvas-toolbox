"""Tests — a regrade on a grading-scheme or letter assignment compares points (#588, #596).

Canvas returns a scheme's tier ("Building") or a letter ("Solid") as `grade` and
the points as `score`. The regression check compared that `grade` with the new
points, couldn't classify it, and refused every row, so `--regrade` updated
nothing. When the current grade is a tier or a letter and the new value is
points, Canvas's score is what's compared.
"""
import sys
from pathlib import Path

import pytest

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

from grader_push import direction_check, keys_pushed_in_log  # noqa: E402


def test_a_scheme_tier_compares_on_points():
    """#588's tests."""
    assert direction_check("Building", 2.0, "3.5") == ("ok", 2.0)
    assert direction_check("Building", 2.0, "1.0") == ("regression", 2.0)


def test_the_points_before_a_late_deduction_are_compared():
    """Review of #588: entered 3.5, score 3.15 after a 10% late deduction. A new
    3.25 lowers the grade; compared with the score it would pass."""
    assert direction_check("Strong", 3.15, "3.25", entered_score=3.5) == ("regression", 3.5)
    assert direction_check("Strong", 3.15, "3.5", entered_score=3.5)[0] == "ok"


def test_a_held_score_is_ok():
    assert direction_check("Building", 2.0, "2")[0] == "ok"


def test_a_letter_compares_on_points():
    """#596 part 2: a letter_grade assignment showing "Solid"."""
    assert direction_check("Solid", 3.0, "3.25")[0] == "ok"
    assert direction_check("B", 3.0, "2.5")[0] == "regression"


def test_canvas_score_as_text_is_read():
    assert direction_check("Building", "2.0", "3.5")[0] == "ok"


@pytest.mark.parametrize("score", [None, "", "n/a"])
def test_no_score_still_refuses(score):
    assert direction_check("Building", score, "3.5") == ("unknown", None)


@pytest.mark.parametrize("new", ["nan", "inf"])
def test_a_number_that_isnt_finite_is_never_a_raise(new):
    assert direction_check("Building", 2.0, new)[0] == "unknown"


def test_a_percent_isnt_points():
    assert direction_check("Building", 2.0, "90%")[0] == "unknown"


def test_a_tier_as_the_new_value_still_refuses():
    assert direction_check("Building", 2.0, "Strong")[0] == "unknown"


def test_complete_incomplete_keeps_its_own_scale():
    assert direction_check("complete", 1.0, "0.5")[0] == "mismatch"


def test_the_usual_cases_are_unchanged():
    assert direction_check(None, None, "3") == ("first_fill", None)
    assert direction_check("3.5", 3.5, "3") == ("regression", None)
    assert direction_check("B+", 3.3, "A") == ("ok", None)


def test_a_regrade_of_a_tier_is_still_read_from_the_grading_log():
    """Review of #588: the log keeps one word for the grade before; the points
    shown in the run's output don't go into it."""
    log = "- K-1: grade Building → 3.5 updated on assignment 77\n"
    assert keys_pushed_in_log(log, 77) == {"K-1"}

"""Tests for grading_load_audit — pure logic helpers."""
from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))

from grading_load_audit import (
    _parse_due_at,
    estimate_minutes_per_submission,
    audit_grading_load,
)

# Shared time defaults matching the module's defaults
_DEFAULTS = {
    "online_upload": 10,
    "online_text_entry": 5,
    "discussion_topic": 5,
    "online_quiz": 1,
    "none": 0,
}


# ---------------------------------------------------------------------------
# _parse_due_at
# ---------------------------------------------------------------------------

def test_parse_due_at_iso_z():
    dt = _parse_due_at("2025-03-15T23:59:00Z")
    assert dt is not None
    assert dt.year == 2025
    assert dt.month == 3
    assert dt.tzinfo is not None


def test_parse_due_at_none():
    assert _parse_due_at(None) is None


def test_parse_due_at_empty():
    assert _parse_due_at("") is None


def test_parse_due_at_bad_string():
    assert _parse_due_at("not-a-date") is None


def test_parse_due_at_naive_coerced_to_utc():
    dt = _parse_due_at("2025-06-01T12:00:00")
    assert dt is not None
    assert dt.tzinfo == timezone.utc


# ---------------------------------------------------------------------------
# estimate_minutes_per_submission
# ---------------------------------------------------------------------------

def test_estimate_minutes_online_upload():
    # Use a non-prose name to avoid the 1.5× prose bump
    a = {"submission_types": ["online_upload"], "name": "Quiz 3"}
    assert estimate_minutes_per_submission(a, _DEFAULTS) == 10


def test_estimate_minutes_rubric_bump():
    a = {
        "submission_types": ["online_upload"],
        "use_rubric_for_grading": True,
        "name": "Quiz 3",  # non-prose name avoids the separate prose bump
    }
    assert estimate_minutes_per_submission(a, _DEFAULTS) == 15  # 10 + 5


def test_estimate_minutes_peer_review_bump():
    a = {
        "submission_types": ["online_text_entry"],
        "peer_review_count": 2,
        "name": "Reflection",
    }
    assert estimate_minutes_per_submission(a, _DEFAULTS) == 10  # 5 + 5


def test_estimate_minutes_prose_name_bump():
    # Prose-name bump: 1.5× for online_upload if name contains "essay" / "paper"
    a = {"submission_types": ["online_upload"], "name": "Final Essay"}
    base = estimate_minutes_per_submission({"submission_types": ["online_upload"], "name": "Quiz 1"}, _DEFAULTS)
    prose = estimate_minutes_per_submission(a, _DEFAULTS)
    assert prose >= base


def test_estimate_minutes_no_submission():
    a = {"submission_types": ["none"], "name": "Attendance"}
    assert estimate_minutes_per_submission(a, _DEFAULTS) == 0


def test_estimate_minutes_picks_max_type():
    # Multiple types: pick the highest-cost one
    a = {"submission_types": ["online_quiz", "online_upload"], "name": "Mixed"}
    mins = estimate_minutes_per_submission(a, _DEFAULTS)
    assert mins >= _DEFAULTS["online_upload"]


# ---------------------------------------------------------------------------
# audit_grading_load
# ---------------------------------------------------------------------------

def _make_assignment(name: str, due_at: str | None, pts: float,
                     sub_types: list | None = None) -> dict:
    return {
        "id": name,
        "name": name,
        "due_at": due_at,
        "points_possible": pts,
        "workflow_state": "published",
        "submission_types": sub_types or ["online_upload"],
    }


def test_audit_grading_load_under_cap():
    course = {"name": "Test Course", "id": 1}
    assignments = [
        _make_assignment("A1", "2025-02-10T23:59:00Z", 100),
    ]
    res = audit_grading_load(course, assignments,
                              students=20, submission_rate=0.9,
                              credits=3, time_defaults=_DEFAULTS)
    assert res["verdict"] == "under_cap"
    assert res["graded_assignment_count"] == 1
    assert res["credits_used"] == 3


def test_audit_grading_load_over_cap():
    course = {"name": "Heavy Course", "id": 2}
    # Many high-load assignments in the same week
    assignments = [
        _make_assignment(f"A{i}", "2025-02-10T23:59:00Z", 100)
        for i in range(30)
    ]
    res = audit_grading_load(course, assignments,
                              students=100, submission_rate=1.0,
                              credits=3, time_defaults=_DEFAULTS)
    # 30 assignments × 10 min × 100 students = 30000 min = 500 h in one week → over cap
    assert res["verdict"] == "over_cap"
    assert len(res["over_cap_weeks"]) > 0


def test_audit_grading_load_skips_unpublished():
    course = {"name": "C", "id": 3}
    assignments = [
        {**_make_assignment("Draft", "2025-02-10T23:59:00Z", 50),
         "workflow_state": "unpublished"},
    ]
    res = audit_grading_load(course, assignments,
                              students=20, submission_rate=1.0,
                              credits=3, time_defaults=_DEFAULTS)
    assert res["graded_assignment_count"] == 0


def test_audit_grading_load_skips_zero_points():
    course = {"name": "C", "id": 4}
    assignments = [
        _make_assignment("No pts", "2025-02-10T23:59:00Z", 0),
    ]
    res = audit_grading_load(course, assignments,
                              students=20, submission_rate=1.0,
                              credits=3, time_defaults=_DEFAULTS)
    assert res["graded_assignment_count"] == 0


def test_audit_grading_load_undated_assignments():
    course = {"name": "C", "id": 5}
    assignments = [
        _make_assignment("No date", None, 100),
    ]
    res = audit_grading_load(course, assignments,
                              students=20, submission_rate=1.0,
                              credits=3, time_defaults=_DEFAULTS)
    assert res["graded_assignment_count"] == 1
    assert res["undated_minutes"] > 0
    assert len(res["undated_assignments"]) == 1


def test_audit_grading_load_cap_uses_credits():
    # 1-credit course has lower cap than 3-credit
    course = {"name": "C", "id": 6}
    assignments = [
        _make_assignment("A1", "2025-02-10T23:59:00Z", 100),
    ]
    res1 = audit_grading_load(course, assignments, 20, 1.0, 1, _DEFAULTS)
    res3 = audit_grading_load(course, assignments, 20, 1.0, 3, _DEFAULTS)
    assert res1["cap_per_week_hours"] < res3["cap_per_week_hours"]

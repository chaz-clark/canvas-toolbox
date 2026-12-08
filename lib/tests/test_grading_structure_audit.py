"""Tests for grading_structure_audit — pure arithmetic checks."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))

from grading_structure_audit import _parse_due_at, audit_structure


# ---------------------------------------------------------------------------
# _parse_due_at
# ---------------------------------------------------------------------------

def test_parse_due_at_valid():
    dt = _parse_due_at("2025-04-20T23:59:00Z")
    assert dt is not None
    assert dt.year == 2025


def test_parse_due_at_none():
    assert _parse_due_at(None) is None


def test_parse_due_at_bad():
    assert _parse_due_at("bad-date") is None


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _grp(id_, name, weight, assignments):
    return {"id": id_, "name": name, "group_weight": weight, "assignments": assignments}


def _a(id_, name, pts, due_at=None, state="published"):
    return {
        "id": id_, "name": name, "points_possible": pts,
        "workflow_state": state, "due_at": due_at,
    }


_THRESHOLDS = dict(
    over_influence_pct=40.0,
    too_small_pct=1.0,
    category_carry_pct=80.0,
    temporal_stack_pct=40.0,
)


# ---------------------------------------------------------------------------
# audit_structure — no-flags baseline
# ---------------------------------------------------------------------------

def test_audit_no_flags():
    # 4 equal 25-pt assignments: each is 25% of grade (<40% over_influence threshold),
    # none tiny (<1%), no category carry (all equal), no temporal stack (no dates)
    course = {"name": "C", "id": 1, "apply_assignment_group_weights": False,
              "start_at": None, "end_at": None}
    groups = [
        _grp(1, "Exams", 0, [_a(1, "Midterm", 25), _a(2, "Final", 25)]),
        _grp(2, "HW", 0, [_a(3, "HW1", 25), _a(4, "HW2", 25)]),
    ]
    res = audit_structure(course, groups, **_THRESHOLDS)
    assert res["verdict"] == "no_flags"
    assert res["flag_count"] == 0


# ---------------------------------------------------------------------------
# Flag: SUM_NOT_100 (weights-on course)
# ---------------------------------------------------------------------------

def test_sum_not_100_flag():
    course = {"name": "C", "id": 2, "apply_assignment_group_weights": True,
              "start_at": None, "end_at": None}
    groups = [
        _grp(1, "Exams", 60, [_a(1, "Midterm", 100)]),
        _grp(2, "HW", 50, [_a(2, "HW", 50)]),  # 60+50 = 110, not 100
    ]
    res = audit_structure(course, groups, **_THRESHOLDS)
    assert res["sum_not_100"]["flag"] is True


def test_sum_100_no_flag():
    course = {"name": "C", "id": 3, "apply_assignment_group_weights": True,
              "start_at": None, "end_at": None}
    groups = [
        _grp(1, "Exams", 60, [_a(1, "Midterm", 100)]),
        _grp(2, "HW", 40, [_a(2, "HW", 50)]),
    ]
    res = audit_structure(course, groups, **_THRESHOLDS)
    assert res["sum_not_100"]["flag"] is False


# ---------------------------------------------------------------------------
# Flag: OVER_INFLUENCE
# ---------------------------------------------------------------------------

def test_over_influence_flag():
    course = {"name": "C", "id": 4, "apply_assignment_group_weights": False,
              "start_at": None, "end_at": None}
    # Single 90-pt assignment out of 100 total = 90% → triggers over_influence at 40%
    groups = [
        _grp(1, "Finals", 0, [_a(1, "Final Exam", 90)]),
        _grp(2, "HW", 0, [_a(2, "HW1", 10)]),
    ]
    res = audit_structure(course, groups, **_THRESHOLDS)
    assert len(res["over_influence"]) > 0
    assert res["flag_count"] >= 1


# ---------------------------------------------------------------------------
# Flag: TOO_SMALL
# ---------------------------------------------------------------------------

def test_too_small_flag():
    course = {"name": "C", "id": 5, "apply_assignment_group_weights": False,
              "start_at": None, "end_at": None}
    # 1-pt assignment out of 1000 total = 0.1% → too small at 1%
    assignments = [_a(i, f"A{i}", 100) for i in range(10)]
    assignments.append(_a(100, "Tiny", 1))
    groups = [_grp(1, "Main", 0, assignments)]
    res = audit_structure(course, groups, **_THRESHOLDS)
    too_small_names = [x["name"] for x in res["too_small"]]
    assert "Tiny" in too_small_names


# ---------------------------------------------------------------------------
# Flag: CATEGORY_CARRY
# ---------------------------------------------------------------------------

def test_category_carry_flag():
    course = {"name": "C", "id": 6, "apply_assignment_group_weights": False,
              "start_at": None, "end_at": None}
    # One assignment has 90% of its category's points
    groups = [
        _grp(1, "Exams", 0, [_a(1, "Big", 90), _a(2, "Small", 10)]),
    ]
    res = audit_structure(course, groups, **_THRESHOLDS)
    # 90% of category >= 80% threshold
    assert len(res["category_carry"]) > 0


def test_category_carry_singleton_skipped():
    # Singleton categories are excluded from category_carry check
    course = {"name": "C", "id": 7, "apply_assignment_group_weights": False,
              "start_at": None, "end_at": None}
    groups = [
        _grp(1, "Finals", 0, [_a(1, "Final", 100)]),
    ]
    res = audit_structure(course, groups, **_THRESHOLDS)
    assert res["category_carry"] == []


# ---------------------------------------------------------------------------
# Flag: TEMPORAL_STACK
# ---------------------------------------------------------------------------

def test_temporal_stack_flag():
    course = {
        "name": "C", "id": 8, "apply_assignment_group_weights": False,
        "start_at": "2025-01-10T00:00:00Z",
        "end_at": "2025-04-30T00:00:00Z",
    }
    # All points due in last 2 weeks → temporal stack flag
    groups = [
        _grp(1, "Finals", 0, [_a(1, "Final", 100, "2025-04-25T23:59:00Z")]),
    ]
    res = audit_structure(course, groups, **_THRESHOLDS)
    assert res["temporal_stack"] is not None
    assert res["temporal_stack"]["flag"] is True


# ---------------------------------------------------------------------------
# Skips unpublished assignments
# ---------------------------------------------------------------------------

def test_unpublished_excluded():
    course = {"name": "C", "id": 9, "apply_assignment_group_weights": False,
              "start_at": None, "end_at": None}
    groups = [
        _grp(1, "HW", 0, [_a(1, "Draft", 100, state="unpublished")]),
    ]
    res = audit_structure(course, groups, **_THRESHOLDS)
    assert res["published_assignment_count"] == 0
    assert res["total_points"] == 1.0  # defaults to 1 when no points

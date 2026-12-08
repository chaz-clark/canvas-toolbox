"""Tests for validate_blueprint_sync — pure drift/duplicate/locked-item checks."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))

from validate_blueprint_sync import (
    check_section_drift,
    check_blueprint_drift,
    check_duplicates,
    check_locked_items,
)


# ---------------------------------------------------------------------------
# check_section_drift
# ---------------------------------------------------------------------------

def _sections(*assignments_lists):
    """Build sections_data from assignment name lists."""
    return {
        f"Section{i}": {
            "assignments": set(names),
            "quizzes": set(),
            "pages": set(),
        }
        for i, names in enumerate(assignments_lists, 1)
    }


def test_check_section_drift_no_drift():
    sections = _sections(["HW1", "HW2"], ["HW1", "HW2"])
    assert check_section_drift(sections) == []


def test_check_section_drift_found():
    # HW2 is in Section1 but not Section2
    sections = _sections(["HW1", "HW2"], ["HW1"])
    findings = check_section_drift(sections)
    assert len(findings) > 0
    assert any("HW2" in f for f in findings)


def test_check_section_drift_single_section():
    # Only one section — no drift possible
    sections = _sections(["HW1"])
    assert check_section_drift(sections) == []


def test_check_section_drift_empty():
    assert check_section_drift({}) == []


# ---------------------------------------------------------------------------
# check_blueprint_drift
# ---------------------------------------------------------------------------

def _bp_data(assignments, quizzes=None):
    return {
        "assignments": assignments,
        "quizzes": quizzes or {},
    }


def _sec_data(assignments, quizzes=None):
    return {
        "Section1": {
            "assignments": assignments,
            "quizzes": quizzes or {},
        }
    }


def test_check_blueprint_drift_no_drift():
    # _DRIFT_FIELDS for assignments: ("allowed_extensions", "submission_types", "lock_at")
    bp = _bp_data({"HW1": {"allowed_extensions": [], "submission_types": ["online_upload"], "lock_at": None}})
    sec = _sec_data({"HW1": {"allowed_extensions": [], "submission_types": ["online_upload"], "lock_at": None}})
    assert check_blueprint_drift(bp, sec) == []


def test_check_blueprint_drift_field_mismatch():
    bp = _bp_data({"HW1": {"allowed_extensions": [], "submission_types": ["online_upload"], "lock_at": "2025-03-01"}})
    sec = _sec_data({"HW1": {"allowed_extensions": [], "submission_types": ["online_upload"], "lock_at": "2025-03-08"}})
    findings = check_blueprint_drift(bp, sec)
    assert len(findings) > 0
    assert any("HW1" in f for f in findings)


def test_check_blueprint_drift_missing_in_section_skipped():
    # Items in BP but not in section are handled by check_section_drift, not drift
    bp = _bp_data({"HW1": {"allowed_extensions": [], "submission_types": [], "lock_at": None}})
    sec = _sec_data({})
    findings = check_blueprint_drift(bp, sec)
    assert findings == []


# ---------------------------------------------------------------------------
# check_duplicates
# ---------------------------------------------------------------------------

def _data_with_assignments(assignment_list, quiz_list=None):
    return {
        "assignments_list": assignment_list,
        "quizzes_list": quiz_list or [],
    }


def test_check_duplicates_none():
    data = _data_with_assignments([
        {"name": "HW1", "id": 1},
        {"name": "HW2", "id": 2},
    ])
    assert check_duplicates("Section1", data) == []


def test_check_duplicates_found():
    data = _data_with_assignments([
        {"name": "HW1", "id": 1},
        {"name": "HW1", "id": 2},  # duplicate
    ])
    findings = check_duplicates("Section1", data)
    assert len(findings) > 0
    assert any("HW1" in f for f in findings)


def test_check_duplicates_quiz_duplicate():
    data = _data_with_assignments([], [
        {"title": "Quiz 1", "id": 10},
        {"title": "Quiz 1", "id": 11},
    ])
    findings = check_duplicates("Section1", data)
    assert any("Quiz 1" in f for f in findings)


def test_check_duplicates_empty():
    data = _data_with_assignments([])
    assert check_duplicates("Section1", data) == []


# ---------------------------------------------------------------------------
# check_locked_items — requires assignments_by_id, quizzes_by_id, modules
# ---------------------------------------------------------------------------

def _locked_data(assignments_by_id, modules):
    return {
        "assignments_list": list(assignments_by_id.values()),
        "quizzes_list": [],
        "assignments_by_id": assignments_by_id,
        "quizzes_by_id": {},
        "modules": modules,
    }


def test_check_locked_items_no_lock():
    assignments_by_id = {1: {"name": "HW1", "id": 1, "lock_at": None}}
    modules = [{
        "name": "Week 1", "id": 10,
        "items": [{"content_id": 1, "title": "HW1",
                   "completion_requirement": {"type": "must_submit"}}],
    }]
    data = _locked_data(assignments_by_id, modules)
    assert check_locked_items("Section1", data) == []


def test_check_locked_items_past_lock():
    assignments_by_id = {1: {"name": "HW1", "id": 1, "lock_at": "2020-01-01T00:00:00Z"}}
    modules = [{
        "name": "Week 1", "id": 10,
        "items": [{"content_id": 1, "title": "HW1",
                   "completion_requirement": {"type": "must_submit"}}],
    }]
    data = _locked_data(assignments_by_id, modules)
    findings = check_locked_items("Section1", data)
    assert len(findings) > 0
    assert any("HW1" in f for f in findings)


def test_check_locked_items_future_lock_ok():
    assignments_by_id = {2: {"name": "Final", "id": 2, "lock_at": "2099-12-31T23:59:00Z"}}
    modules = [{
        "name": "Finals", "id": 20,
        "items": [{"content_id": 2, "title": "Final",
                   "completion_requirement": {"type": "must_submit"}}],
    }]
    data = _locked_data(assignments_by_id, modules)
    assert check_locked_items("Section1", data) == []


def test_check_locked_items_no_completion_req():
    assignments_by_id = {3: {"name": "Optional", "id": 3, "lock_at": "2020-01-01T00:00:00Z"}}
    modules = [{
        "name": "Week 2", "id": 30,
        "items": [{"content_id": 3, "title": "Optional",
                   "completion_requirement": None}],  # no requirement → not flagged
    }]
    data = _locked_data(assignments_by_id, modules)
    assert check_locked_items("Section1", data) == []

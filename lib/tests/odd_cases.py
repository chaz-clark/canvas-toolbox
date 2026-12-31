"""Unusual but real situations (made up), shared by the tests of grading and dates tools.

Each was missed once and found in a review. When a review finds another, add it here:
test_grading_previews.py runs every grading tool on SUBMISSIONS, and test_odd_cases.py runs
the dates tools on ASSIGNMENTS.
"""
_DAY = "2026-12-05T00:00:00Z"
_GRADED = {"workflow_state": "graded", "graded_at": _DAY}

SUBMISSIONS = {
    "a late penalty took it to 0": {**_GRADED, "grade": "0", "score": 0.0, "entered_grade": "8",
                                    "entered_score": 8.0, "late": True, "points_deducted": 8.0},
    "complete, worth 0 points": {**_GRADED, "grade": "complete", "score": 0.0, "entered_grade": "complete",
                                 "entered_score": 0.0},
    "excused": {**_GRADED, "excused": True, "grade": None, "score": None},
    "turned in, marked missing": {"missing": True, "late_policy_status": "missing"},
    "turned in again after its grade": {**_GRADED, "grade": "7", "score": 7.0, "entered_grade": "7",
                                        "entered_score": 7.0, "attempt": 2, "submitted_at": "2026-12-09T00:00:00Z",
                                        "grade_matches_current_submission": False},
}

_UNTIL = "2026-12-18T06:59:00Z"
_BASE = {"id": 1, "name": "Fake lab", "published": True, "submission_types": ["online_upload"], "due_at": None,
         "unlock_at": None, "lock_at": _UNTIL, "only_visible_to_overrides": False, "overrides": []}
# (assignment, who can still submit after the term: "class", "some" or None)
ASSIGNMENTS = {
    "closes for all": (_BASE, None),
    "never closes": ({**_BASE, "lock_at": None}, "class"),
    "a section never closes": ({**_BASE, "overrides": [{"id": 1, "course_section_id": 7, "lock_at": None}]}, "class"),
    "a group never closes": ({**_BASE, "overrides": [{"id": 1, "group_id": 4, "lock_at": None}]}, "some"),
    "one student, assigned only to them": ({**_BASE, "lock_at": None, "only_visible_to_overrides": True, "overrides": [
        {"id": 1, "student_ids": [900003], "lock_at": None}]}, "some"),
    "an override that sets only a due date": ({**_BASE, "overrides": [
        {"id": 1, "group_id": 4, "due_at": _DAY}]}, None),
}

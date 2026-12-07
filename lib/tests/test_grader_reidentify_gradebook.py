"""Tests for grader_reidentify_gradebook — pure reidentify logic."""
from __future__ import annotations

import sys
from pathlib import Path
from dataclasses import dataclass, field

sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))

from grader_reidentify_gradebook import reidentify


# ---------------------------------------------------------------------------
# Minimal stub for the gradebook object required by reidentify()
# ---------------------------------------------------------------------------

@dataclass
class _StudentRow:
    raw: list[str]

    @property
    def student(self):
        return self.raw[0] if self.raw else ""


@dataclass
class _Gradebook:
    header: list[str]
    students: list[_StudentRow] = field(default_factory=list)


# ---------------------------------------------------------------------------
# reidentify
# ---------------------------------------------------------------------------

def test_reidentify_restores_student_name():
    # Gradebook has code in Student column; map restores "Jane Smith"
    header = ["Student", "ID", "SIS User ID", "SIS Login ID", "Score"]
    gb = _Gradebook(header=header, students=[
        _StudentRow(raw=["S-abc123", "", "", "", "90"]),
    ])
    by_code = {
        "S-abc123": {
            "student": "Jane Smith",
            "user_id": 42,
            "sis_user_id": "jsmith",
            "sis_login_id": "jsmith@uni.edu",
        }
    }
    restored, unmatched = reidentify(gb, by_code)
    assert restored == 1
    assert unmatched == []
    assert gb.students[0].raw[0] == "Jane Smith"
    assert gb.students[0].raw[1] == "42"
    assert gb.students[0].raw[2] == "jsmith"


def test_reidentify_unmatched_code():
    header = ["Student", "ID"]
    gb = _Gradebook(header=header, students=[
        _StudentRow(raw=["S-unknown", ""]),
    ])
    by_code = {}  # no mapping
    restored, unmatched = reidentify(gb, by_code)
    assert restored == 0
    assert "S-unknown" in unmatched


def test_reidentify_multiple_students():
    header = ["Student", "ID"]
    gb = _Gradebook(header=header, students=[
        _StudentRow(raw=["S-aaa", ""]),
        _StudentRow(raw=["S-bbb", ""]),
    ])
    by_code = {
        "S-aaa": {"student": "Alice", "user_id": 1, "sis_user_id": "", "sis_login_id": ""},
        "S-bbb": {"student": "Bob", "user_id": 2, "sis_user_id": "", "sis_login_id": ""},
    }
    restored, unmatched = reidentify(gb, by_code)
    assert restored == 2
    assert unmatched == []
    assert gb.students[0].raw[0] == "Alice"
    assert gb.students[1].raw[0] == "Bob"


def test_reidentify_mixed_match():
    header = ["Student", "ID"]
    gb = _Gradebook(header=header, students=[
        _StudentRow(raw=["S-known", ""]),
        _StudentRow(raw=["S-ghost", ""]),
    ])
    by_code = {
        "S-known": {"student": "Carol", "user_id": 3, "sis_user_id": "", "sis_login_id": ""},
    }
    restored, unmatched = reidentify(gb, by_code)
    assert restored == 1
    assert "S-ghost" in unmatched


def test_reidentify_empty():
    header = ["Student"]
    gb = _Gradebook(header=header, students=[])
    restored, unmatched = reidentify(gb, {})
    assert restored == 0
    assert unmatched == []

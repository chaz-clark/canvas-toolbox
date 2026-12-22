"""Reserve Classic Quiz Assign To scope and form construction (#1018)."""
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
import quiz_assign_to as qat  # noqa: E402


def test_student_and_section_ids_are_positive_and_unique():
    assert qat._positive_ids(["101", "102"], "student ID") == [101, 102]
    with pytest.raises(ValueError, match="positive"):
        qat._positive_ids(["0"], "student ID")
    with pytest.raises(ValueError, match="repeated"):
        qat._positive_ids(["101", "101"], "student ID")
    with pytest.raises(ValueError, match="positive Canvas ID"):
        qat._positive_ids(["one"], "section ID")


def test_target_form_preserves_requested_student_and_section_scope():
    assert qat._target_form(77, [101, 102], [9, 10]) == [
        ("assignment_overrides[][assignment_id]", 77),
        ("assignment_overrides[][course_section_id]", 9),
        ("assignment_overrides[][assignment_id]", 77),
        ("assignment_overrides[][course_section_id]", 10),
        ("assignment_overrides[][assignment_id]", 77),
        ("assignment_overrides[][student_ids][]", 101),
        ("assignment_overrides[][student_ids][]", 102),
        ("assignment_overrides[][title]", "Instructor-selected students"),
    ]


def test_empty_add_request_has_no_override_payload():
    assert qat._target_form(77, [], []) == []

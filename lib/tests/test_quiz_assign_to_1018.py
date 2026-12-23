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


# --- Differentiated Assignments: an absent feature flag is not an off switch ---------
# Canvas removed the flag in 2016 (canvas-lms 0777cba, f701525), so it is listed nowhere.

DA = {"feature": "differentiated_assignments", "display_name": "Differentiated Assignments"}


def test_da_is_off_only_when_listed_and_not_enabled():
    assert qat._differentiated_assignments_off([], []) is False
    assert qat._differentiated_assignments_off([{"feature": "other"}], ["other"]) is False
    assert qat._differentiated_assignments_off([DA], []) is True
    assert qat._differentiated_assignments_off([DA], ["differentiated_assignments"]) is False


class _Resp:
    links: dict = {}

    def __init__(self, body, status=200):
        self.body, self.status_code = body, status

    def json(self):
        return self.body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise qat.requests.HTTPError(str(self.status_code))


@pytest.fixture
def quiz_course(monkeypatch):
    api = "https://canvas.test/api/v1/courses/42"
    state = {"features": [], "enabled": [], "restricted": False, "overrides": [], "writes": []}

    def fake(method, url, *, params=None, data=None):
        path = url[len(api) + 1:]
        if method != "GET":
            state["writes"].append((method, path))
            if path == "quizzes/5":
                state["restricted"] = True
            elif path == "assignments/overrides":
                state["overrides"].append({"id": 1, "student_ids": [101]})
            return _Resp({})
        return _Resp({
            "features/enabled": state["enabled"],
            "features": state["features"],
            "quizzes": [{"id": 5, "title": "Fake Reserve 1"}],
            "quizzes/5": {"id": 5, "title": "Fake Reserve 1", "assignment_id": 77,
                          "published": True, "only_visible_to_overrides": state["restricted"]},
            "assignments/77": {"id": 77, "overrides": list(state["overrides"])},
        }[path])

    monkeypatch.setattr(qat, "BASE_URL", "https://canvas.test")
    monkeypatch.setattr(qat, "TOKEN", "fake-token")
    monkeypatch.setenv("CANVAS_COURSE_ID", "42")
    monkeypatch.setattr(qat, "_request", fake)
    monkeypatch.setattr(qat.guard, "enforce", lambda **k: None)
    return state


APPLY = ["--title", "Fake Reserve 1", "--student-id", "101", "--apply"]


def test_apply_proceeds_when_canvas_lists_no_da_flag(quiz_course, capsys):
    assert qat.main(APPLY) == 0
    assert quiz_course["writes"] == [("PUT", "quizzes/5"), ("POST", "assignments/overrides")]
    out = capsys.readouterr().out
    assert "Differentiated Assignments" not in out and "Done." in out


def test_apply_refuses_when_da_is_listed_and_off(quiz_course, capsys):
    quiz_course["features"] = [DA]
    assert qat.main(APPLY) == 2
    assert quiz_course["writes"] == []
    assert "turned off" in capsys.readouterr().out


def test_apply_proceeds_when_da_is_listed_and_on(quiz_course):
    quiz_course["features"] = [DA]
    quiz_course["enabled"] = ["differentiated_assignments"]
    assert qat.main(APPLY) == 0
    assert len(quiz_course["writes"]) == 2

"""Tests — every other tool that changes Canvas gets a plain prompt (#610, after the
grading tools in #623).

The fallback names the course (from the mirror) and no tool, flag or issue number.
A tool family gets its own sentence: accommodations first. A student is "one
student", never a name; the student's id from the command isn't repeated.
"""
import json
import re
import sys
from pathlib import Path

import pytest

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import grade_guardian as gg  # noqa: E402

T = "uv run python lib/tools/"


@pytest.fixture
def course(tmp_path, monkeypatch):
    (tmp_path / ".canvas").mkdir()
    (tmp_path / ".env").write_text("CANVAS_COURSE_ID=4242\n")
    (tmp_path / ".canvas" / "index.json").write_text(json.dumps({
        "course": {"canvas_id": 4242, "name": "Fake Course", "course_code": "ABC 101"},
        "files": {"m/lab.json": {"canvas_id": 77, "type": "Assignment", "title": "Lab 3 (fake)"}}}))
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
    return tmp_path


def _ask(cmd):
    return gg.ask_reason("Bash", {"command": T + cmd})


def test_the_fallback_names_the_course_and_no_tool(course):
    r = _ask("canvas_sync.py --update")
    assert r.startswith("This changes ABC 101 in Canvas. Students may see it right away.")
    assert "canvas_sync" not in r and "--update" not in r and not re.search(r"#\d+", r)


ACCOMMODATIONS = {
    "student_quiz_time_extension.py --user-id 900001 --multiplier 1.5 --all-timed --apply":
        "Give one student a time extension on timed quizzes in ABC 101.",
    "student_quiz_time_extension.py --user-id 900001 --quiz-id 5 --extra-attempts 1 --apply":
        "Give one student 1 more attempt in ABC 101.",
    "student_late_accommodation.py --user-id 900001 --apply":
        "Let one student submit late in ABC 101.",
    "student_late_accommodation.py --user-id 900001 --assignment-id 77 --apply":
        "Let one student submit late on 'Lab 3 (fake)' in ABC 101.",
    "student_late_accommodation.py --user-id 900001 --shift-by-days 3 --apply":
        "Reschedule one student's dates (available from, due and until) 3 days later in ABC 101.",
    "student_late_accommodation.py --user-id 900001 --shift 3 --apply":
        "Reschedule one student's dates (available from, due and until) 3 days later in ABC 101.",
    "student_late_accommodation.py --user-id 900001 --shift-by-days 0 --apply":
        "Let one student submit late in ABC 101.",
    "student_late_accommodation.py --user-id 900001 --remove --apply":
        "Take away one student's late grace or rescheduled dates in ABC 101.",
    "student_late_accommodation.py --user-id 900001 --rem --apply":
        "Take away one student's late grace or rescheduled dates in ABC 101.",
    "exempt_by_date.py --user-id 900001 --apply":
        "Excuse one student from the chosen assignments in ABC 101.",
    "exempt_by_date.py --user-id 900001 --undo --apply":
        "Take back all of one student's excused assignments in ABC 101.",
    "exempt_by_date.py --user-id 900001 --und --apply":
        "Take back all of one student's excused assignments in ABC 101.",
    "submit_on_behalf.py --user-id 900001 --assignment-id 77 --file x.pdf --apply":
        "Submit work for one student on 'Lab 3 (fake)' in ABC 101.",
    "submit_on_behalf.py --user-id 900001 --assignment-id 77 --file x.pdf --comment hi --apply":
        "Submit work for one student on 'Lab 3 (fake)' in ABC 101, with a comment they'll see.",
    "apply_sas_accommodations.py --file h.yaml --apply":
        "Apply the accommodation letters in this file, for each student it lists, in ABC 101.",
}


@pytest.mark.parametrize("cmd,opening", ACCOMMODATIONS.items())
def test_accommodations_say_what_changes_for_one_student(course, cmd, opening):
    r = _ask(cmd)
    assert r.startswith(opening), r
    assert "Allow" in r and "Deny" in r
    assert "900001" not in r and ".py" not in r and "/" not in r and not re.search(r"#\d+", r)


def test_a_preview_still_asks_nothing(course):
    assert _ask("student_quiz_time_extension.py --user-id 900001") is None


@pytest.mark.parametrize("bad", ["[]", '{"course": [1], "files": {"x": "y"}}', "not json", '{"files": [1]}'])
def test_a_broken_mirror_never_costs_the_prompt(course, bad):
    (course / ".canvas" / "index.json").write_text(bad)
    for cmd in ("canvas_sync.py --update", "exempt_by_date.py --user-id 9 --apply",
                "grader_push.py --challenge-dir g --assignment-id 77 --update"):
        r = _ask(cmd)
        assert r and "Allow" in r and "Deny" in r, cmd

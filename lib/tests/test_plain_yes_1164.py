"""Tests: a course with students gets a plain question, before anyone approves (#1164).

The stop came after the click, read as if Canvas refused, and asked for an option by name.
Now the preview prints the question to ask, a plain yes to it is enough, and the stop says
the toolkit stopped it.
"""
import re
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parent.parent / "tools"
sys.path.insert(0, str(TOOLS))
import canvas_course_guard as guard  # noqa: E402

STUDENTS = "ABC 101 has 2 students in it, so they'll see this right away."
UPDATES = "gets updates from the Blueprint, so a later update could replace this change."


@pytest.fixture
def course(monkeypatch):
    for k in list(guard.os.environ):
        if k.endswith("COURSE_ID") or k in ("CB_COURSE_SWITCH", "COURSE_AUDIENCE"):
            monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(guard, "opened_above_courses", lambda: False)
    monkeypatch.setattr(guard, "_read_only_reference_marker", lambda: None)

    def holds(verdict, *reasons):
        monkeypatch.setattr(guard, "check_course_safety", lambda *a: (verdict, list(reasons), "ABC 101"))
    return holds


def _run(capsys, mode, allow_override=False, **kw):
    code = 0
    try:
        guard.enforce("https://x", {}, "1", mode, allow_override, **kw)
    except SystemExit as stop:
        code = stop.code
    return code, capsys.readouterr().err


def _question(err):
    (line,) = [x.strip() for x in err.splitlines() if x.strip().endswith("anyway?")]
    return line


@pytest.mark.parametrize("mode, code", [("preview", 0), ("write", 2)])
@pytest.mark.parametrize("verdict, reasons, question", [
    (guard.ENROLLED, ["2 enrolled students"], f"{STUDENTS} <the change> anyway?"),
    (guard.BLUEPRINT_CHILD, ["Blueprint child — 1"], f"ABC 101 {UPDATES} <the change> here anyway?"),
    (guard.ENROLLED_AND_BLUEPRINT_CHILD, ["2 enrolled students", "Blueprint child — 1"],
     f"{STUDENTS} It also {UPDATES} <the change> anyway?"),
])
def test_the_question_is_in_the_preview_and_the_stop(course, capsys, mode, code, verdict, reasons, question):
    course(verdict, *reasons)
    got, err = _run(capsys, mode)
    assert got == code and _question(err) == question
    assert "--" not in question


def test_the_stop_says_the_toolkit_stopped_it(course, capsys):
    course(guard.ENROLLED, "2 enrolled students")
    _, err = _run(capsys, "write")
    assert err.startswith("🔴 The toolkit stopped this, not Canvas. Nothing was changed. "
                          "ABC 101 has 2 students in it, so they'd see the change right away.")


def test_with_the_yes_it_goes_ahead(course, capsys):
    course(guard.ENROLLED, "2 enrolled students")
    assert _run(capsys, "write", True)[0] == 0


@pytest.mark.parametrize("mode, code", [("preview", 0), ("write", 2)])
def test_a_tool_without_the_option_doesnt_offer_a_yes(course, capsys, mode, code):
    course(guard.ENROLLED, "2 enrolled students")
    got, err = _run(capsys, mode, None)
    assert got == code and "anyway?" not in err and "--allow-enrolled" not in err


def test_when_nobody_could_check_a_plain_yes_isnt_enough(course, capsys):
    course(guard.ERROR, "GET /courses/1 returned 500: busy")
    code, err = _run(capsys, "write")
    assert code == 2 and "a plain yes isn't enough" in err and "anyway?" not in err
    assert _run(capsys, "preview")[0] == 0


@pytest.mark.parametrize("kind", ["per_student", "grading"])
def test_where_students_are_the_point_nothing_is_asked(course, capsys, kind):
    course(guard.ENROLLED, "2 enrolled students")
    for mode in ("preview", "write"):
        code, err = _run(capsys, mode, **{kind: True})
        assert code == 0 and "anyway?" not in err


def test_nothing_is_asked_when_no_one_sees_it(course, capsys):
    course(guard.SAFE)
    assert _run(capsys, "preview") == (0, "")
    course(guard.ENROLLED_UNPUBLISHED, "2 enrolled students")
    assert "anyway?" not in _run(capsys, "preview")[1]


def test_reading_a_course_asks_nothing(course, capsys):
    course(guard.ENROLLED, "2 enrolled students")
    assert "anyway?" not in _run(capsys, "read")[1]


# A write tool that can only be run for real: no preview to put the question in
NO_PREVIEW = {"canvas_quiz_questions.py", "course_homepage_build.py", "new_quiz_crud_probe.py",
              "sandbox_new_quiz_fixtures.py"}
CALL = re.compile(r"(?:guard_enforce|_course_guard|guard\.enforce)\((?:[^()]|\((?:[^()]|\([^()]*\))*\))*\)")


def test_every_write_tool_says_it_in_its_preview():
    """A new write tool that checks the course only when it writes fails here."""
    silent = set()
    for path in sorted(TOOLS.glob("*.py")):
        calls = [c for c in CALL.findall(path.read_text(encoding="utf-8")) if '"write"' in c
                 and not re.search(r"per_student=True|grading=True|hide_only=True", c)]
        if calls and not all('"preview"' in c for c in calls) and not re.search(
                r'mode="preview"', path.read_text(encoding="utf-8")):
            silent.add(path.name)
    assert silent - NO_PREVIEW == set()

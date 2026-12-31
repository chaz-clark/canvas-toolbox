"""Grading writers get an advisory, not a refusal, for a course with students (#967).

Every grading write goes to a course with students, so for the grading writers
an enrolled course is the expected target. `enforce(..., grading=True)` names the
course and its student count and goes ahead. By the instructor's decision that
includes a Course Section that gets updates from the Blueprint: grades and comments
stay in that course. A course outside this folder's .env and a course the check
can't reach still refuse. Content writers (canvas_sync, blueprint_sync) keep
refusing an enrolled course or a Blueprint child without --allow-enrolled.

No network: requests.get is monkeypatched.
"""
import ast
import sys
from pathlib import Path

import pytest

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import canvas_course_guard as guard  # noqa: E402
from canvas_course_guard import enforce  # noqa: E402

_BASE = "https://x.instructure.com"
_HEADERS = {"Authorization": "Bearer t"}
_CID = "423164"

GRADING_WRITERS = (
    "grader_push.py", "grader_standing.py", "grader_correct.py",
    "grader_push_comments.py", "grader_letter_comments.py",
    "grader_post_policy.py", "grader_quiz_clear_pending.py",
    "grader_quiz_scores.py",
)
CONTENT_WRITERS = ("canvas_sync.py", "blueprint_sync.py")


class _Resp:
    def __init__(self, payload, status=200):
        self._payload = payload
        self.status_code = status
        self.text = str(payload)

    @property
    def content(self):
        return b"x" if self._payload is not None else b""

    def json(self):
        return self._payload


def _mock(monkeypatch, *, total_students=0, subs=None, course_status=200):
    def fake_get(url, **kw):
        if url.endswith("/blueprint_subscriptions"):
            return _Resp(subs if subs is not None else [])
        return _Resp({"name": "Fake Section 01", "total_students": total_students,
                      "workflow_state": "available"}, status=course_status)
    monkeypatch.setattr(guard.requests, "get", fake_get)


@pytest.fixture(autouse=True)
def _in_scope(monkeypatch):
    for k in list(guard.os.environ):
        if k.endswith("COURSE_ID") or k in ("CB_COURSE_SWITCH", "COURSE_AUDIENCE"):
            monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("CANVAS_COURSE_ID", _CID)
    monkeypatch.setattr(guard, "opened_above_courses", lambda: False)
    monkeypatch.setattr(guard, "_read_only_reference_marker", lambda: None)


# ── the guard itself ─────────────────────────────────────────────────────────


def test_grading_write_to_an_enrolled_course_goes_ahead_with_an_advisory(monkeypatch, capsys):
    _mock(monkeypatch, total_students=7)
    enforce(_BASE, _HEADERS, _CID, mode="write", grading=True)  # no exit
    err = capsys.readouterr().err
    assert _CID in err and "Fake Section 01" in err and "7 enrolled students" in err
    assert "REFUSING" not in err
    assert "S#_COURSE_ID" not in err


def test_allow_enrolled_still_accepted_on_a_grading_write(monkeypatch, capsys):
    _mock(monkeypatch, total_students=7)
    enforce(_BASE, _HEADERS, _CID, mode="write", allow_override=True, grading=True)
    assert "REFUSING" not in capsys.readouterr().err


@pytest.mark.parametrize("students", [0, 7])
def test_grading_write_to_a_blueprint_child_goes_ahead_with_an_advisory(
        monkeypatch, capsys, students):
    _mock(monkeypatch, total_students=students, subs=[{"id": 1}])
    enforce(_BASE, _HEADERS, _CID, mode="write", grading=True)  # no exit
    err = capsys.readouterr().err
    assert _CID in err and "Fake Section 01" in err
    assert "Course Section that gets updates from the Blueprint" in err
    assert "don't spread to other courses" in err
    if students:
        assert "7 enrolled students" in err
    assert "REFUSING" not in err and "S#_COURSE_ID" not in err


@pytest.mark.parametrize("students", [0, 7])
def test_content_write_to_a_blueprint_child_still_refuses(monkeypatch, students):
    _mock(monkeypatch, total_students=students, subs=[{"id": 1}])
    with pytest.raises(SystemExit) as exc:
        enforce(_BASE, _HEADERS, _CID, mode="write")
    assert exc.value.code == 2


def test_grading_write_the_guard_cannot_check_still_refuses(monkeypatch, capsys):
    _mock(monkeypatch, course_status=500)
    with pytest.raises(SystemExit) as exc:
        enforce(_BASE, _HEADERS, _CID, mode="write", grading=True)
    assert exc.value.code == 2
    assert "nothing was changed" in capsys.readouterr().err


def test_allow_enrolled_overrides_only_the_cant_check_refusal(monkeypatch, capsys):
    _mock(monkeypatch, course_status=500)
    enforce(_BASE, _HEADERS, _CID, mode="write", allow_override=True, grading=True)
    assert "--allow-enrolled passed" in capsys.readouterr().err
    with pytest.raises(SystemExit):   # never the folder's course scope
        enforce(_BASE, _HEADERS, "999999", mode="write", allow_override=True, grading=True)


def test_grading_write_from_a_parent_folder_still_refuses(monkeypatch):
    _mock(monkeypatch, total_students=7)
    monkeypatch.setattr(guard, "opened_above_courses", lambda: True)
    with pytest.raises(SystemExit) as exc:
        enforce(_BASE, _HEADERS, _CID, mode="write", allow_override=True, grading=True)
    assert exc.value.code == 2


def test_grading_write_from_a_reference_folder_still_refuses(monkeypatch, tmp_path):
    _mock(monkeypatch, total_students=7)
    monkeypatch.setattr(guard, "_read_only_reference_marker", lambda: tmp_path)
    with pytest.raises(SystemExit) as exc:
        enforce(_BASE, _HEADERS, _CID, mode="write", allow_override=True, grading=True)
    assert exc.value.code == 2


@pytest.mark.parametrize("subs", [None, [{"id": 1}]])
def test_faculty_only_grading_advisory_does_not_call_them_students(monkeypatch, capsys, subs):
    monkeypatch.setenv("COURSE_AUDIENCE", "faculty")
    _mock(monkeypatch, total_students=7, subs=subs)
    enforce(_BASE, _HEADERS, _CID, mode="write", grading=True)
    err = capsys.readouterr().err
    assert "7 faculty" in err
    assert "student" not in err.lower()


def test_grading_write_to_a_course_outside_this_folder_still_refuses(monkeypatch):
    _mock(monkeypatch, total_students=7)
    with pytest.raises(SystemExit) as exc:
        enforce(_BASE, _HEADERS, "999999", mode="write", grading=True)
    assert exc.value.code == 2


def test_content_write_to_an_enrolled_course_still_refuses(monkeypatch, capsys):
    _mock(monkeypatch, total_students=7)
    with pytest.raises(SystemExit) as exc:
        enforce(_BASE, _HEADERS, _CID, mode="write", allow_override=False)
    assert exc.value.code == 2
    assert "--allow-enrolled" in capsys.readouterr().err


# ── which tools ask for the grading mode ─────────────────────────────────────


def _write_guard_calls(path: Path) -> list[ast.Call]:
    """Calls to the course check that can pass mode "write"."""
    calls = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if not isinstance(node, ast.Call):
            continue
        f = node.func
        name = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")
        if "enforce" not in name.lower() and "guard" not in name.lower():
            continue
        args = [*node.args, *(k.value for k in node.keywords)]
        if any(isinstance(n, ast.Constant) and n.value == "write"
               for a in args for n in ast.walk(a)):
            calls.append(node)
    return calls


def _passes_grading(call: ast.Call) -> bool:
    return any(k.arg == "grading" and isinstance(k.value, ast.Constant)
               and k.value.value is True for k in call.keywords)


@pytest.mark.parametrize("tool", GRADING_WRITERS)
def test_every_grading_writer_checks_the_course_in_grading_mode(tool):
    calls = _write_guard_calls(_TOOLS_DIR / tool)
    assert calls, f"{tool} has no write-mode course check"
    assert all(_passes_grading(c) for c in calls), tool


@pytest.mark.parametrize("tool", GRADING_WRITERS)
def test_every_grading_writer_still_takes_allow_enrolled(tool):
    assert '"--allow-enrolled"' in (_TOOLS_DIR / tool).read_text(encoding="utf-8"), tool


@pytest.mark.parametrize("tool", CONTENT_WRITERS)
def test_content_writers_still_check_the_course(tool):
    assert _write_guard_calls(_TOOLS_DIR / tool), f"{tool} has no write-mode course check"


def test_only_the_grading_writers_use_grading_mode():
    users = set()
    for path in sorted(_TOOLS_DIR.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        if any(isinstance(n, ast.keyword) and n.arg == "grading"
               for n in ast.walk(tree)):
            users.add(path.name)
    assert users == set(GRADING_WRITERS)


def test_grading_preview_of_an_enrolled_course_is_a_plain_advisory(monkeypatch, capsys):
    _mock(monkeypatch, total_students=7)
    enforce(_BASE, _HEADERS, _CID, mode="read", grading=True)
    err = capsys.readouterr().err
    assert "7 enrolled students" in err
    assert "Blueprint" not in err and "S#_COURSE_ID" not in err

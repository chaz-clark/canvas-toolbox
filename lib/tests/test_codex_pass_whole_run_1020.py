"""Tests: a yes in Codex's automatic mode covers the whole run it was given for (#1020).

A tool loads the course's .env as it starts, and so does each toolkit file it imports.
Every load checked for the hook's one-use pass, so the first used it up and the second
stopped the change the instructor had said yes to. The real tools are started here, with
a flag that doesn't exist: they stop reading their flags, after every load, before Canvas.
A tool that starts another tool: test_one_yes_finishes_1159.py.
"""
import os
import subprocess
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).parent.parent / "tools"
sys.path.insert(0, str(TOOLS))
import _env_loader  # noqa: E402
import automatic_codex as ac  # noqa: E402
import automatic_mode as am  # noqa: E402

STOPPED = "Stopped before changing Canvas"
RUNS = {
    "grader_correct.py": ["--csv", "c.csv", "--assignment-id", "3", "--allow-change", "--update", "--yes"],
    "grader_completion.py": ["--assignment-id", "3", "--update"],
    "grader_quiz_scores.py": ["--csv", "c.csv", "--assignment-id", "3", "--update"],
    "apply_sas_accommodations.py": ["--apply"],
}


@pytest.fixture
def course(tmp_path):
    root = tmp_path / "course"
    (root / ".git").mkdir(parents=True)
    (root / ".codex").mkdir()
    (root / ".codex" / "config.toml").write_text('approvals_reviewer = "user"\n')
    (root / ".env").write_text("CANVAS_COURSE_ID=1\n")
    am.turn_on(root)
    ac.handle({"hook_event_name": "UserPromptSubmit", "session_id": "s1", "turn_id": "t1"}, root)
    return root


def _path(root, tool):
    """From the course folder, as Codex runs it: the hook refuses an absolute path."""
    return Path(os.path.relpath((TOOLS / tool).resolve(), root.resolve())).as_posix()


def _allow(root, argv, turn="t1"):
    """The hook lets this run through and leaves its pass."""
    assert not ac.handle({"hook_event_name": "PreToolUse", "tool_name": "Bash", "turn_id": turn,
                          "session_id": "s1",
                          "tool_input": {"command": "uv run python " + " ".join(argv)}}, root)


def _start(root, argv):
    env = {**os.environ, "CODEX_THREAD_ID": "th1", "CANVAS_API_TOKEN": "fake",
           "CANVAS_BASE_URL": "http://127.0.0.1:9", "PYTHONUTF8": "1", "CB_UPDATE_PINGS_OFF": "1"}
    return subprocess.run([sys.executable, *argv], cwd=root, env=env, timeout=60,
                          capture_output=True, text=True, encoding="utf-8")


@pytest.mark.parametrize("tool", RUNS)
def test_a_change_the_instructor_said_yes_to_isnt_stopped_by_its_own_imports(course, tool):
    argv = [_path(course, tool), *RUNS[tool], "--no-such-flag"]
    _allow(course, argv)
    first = _start(course, argv)
    assert STOPPED not in first.stderr
    assert "--no-such-flag" in first.stderr  # it got as far as reading its flags
    assert STOPPED in _start(course, argv).stderr  # a second run needs its own yes


def test_without_the_hooks_pass_the_run_is_still_stopped(course):
    argv = [_path(course, "grader_correct.py"), *RUNS["grader_correct.py"], "--no-such-flag"]
    assert STOPPED in _start(course, argv).stderr


def test_other_arguments_in_the_same_run_need_their_own_pass(course, monkeypatch):
    monkeypatch.chdir(course)
    monkeypatch.setenv("CODEX_THREAD_ID", "th1")
    argv = ["lib/tools/canvas_sync.py", "--update"]
    _allow(course, argv)
    monkeypatch.setattr(sys, "argv", argv)
    _env_loader.load_env()
    _env_loader.load_env()
    monkeypatch.setattr(sys, "argv", [*argv, "--course-id", "2"])
    with pytest.raises(SystemExit):
        _env_loader.load_env()


def test_automatic_mode_is_said_once_a_run(course):
    out = _start(course, [_path(course, "grader_correct.py"), "--help"])
    assert out.stderr.count("automatic mode is on for this course") == 1

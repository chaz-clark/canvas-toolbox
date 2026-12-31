"""Tests: with "Checks without asking" on, a preview runs without a click (#1161).

Codex's rules ask by the tool's name, so every preview of a tool that can change Canvas
asked for a click that looked like the one for a real change. The hook now answers those
itself. Anything that changes Canvas, and anything it can't read, still asks.
"""
import json
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parent.parent / "tools"
sys.path.insert(0, str(TOOLS))
import allow_learning as al  # noqa: E402
import grade_guardian as gg  # noqa: E402

ROOT = TOOLS.parent.parent
NESTED = "uv run python canvas-toolbox/lib/tools/"
RUN = "canvas-toolbox/lib/tools/"


@pytest.fixture
def course(tmp_path):
    (tmp_path / ".git").mkdir()
    al.save_state(tmp_path, {**al.load_state(tmp_path), "all": "yes"})
    return tmp_path


def _may(course, cmd, prefix=NESTED):
    return al.preview_may_run(cmd, course, prefix, ROOT)


@pytest.mark.parametrize("cmd", [
    f"uv run python {RUN}grader_correct.py --csv c.csv --assignment-id 3 --course-id 7",
    f"uv run python {RUN}student_quiz_time_extension.py --user-id 2 --multiplier 1.5 --all-timed",
    f"uv run python {RUN}assign_to_dates.py --assignment-id 3 --due '2027-01-20 23:59'",
    f"uv run python {RUN}grader_push.py --roster-csv c.csv --assignment-id 3 --comments-only",
    f"uv run --project canvas-toolbox python {RUN}blueprint_sync.py --dry-run",
    f"python3 ./{RUN}module_remove.py --module 'Week 1'",
    f"/bin/bash -lc 'uv run python {RUN}canvas_sync.py --status'",
])
def test_a_preview_runs_without_a_click(course, cmd):
    assert _may(course, cmd)


@pytest.mark.parametrize("tool", sorted(set(gg.CANVAS_WRITERS) | {"grader_push.py"}))
def test_no_run_that_changes_canvas_is_let_through(course, tool):
    flags = gg.CANVAS_WRITERS.get(tool, ("--update", "--push", "--mark-reviewed"))
    if not flags:
        assert not _may(course, f"uv run python {RUN}{tool}")  # writes on every run
    for flag in flags:
        extra = "--release " if tool == "grader_post_policy.py" else ""
        assert not _may(course, f"uv run python {RUN}{tool} {extra}{flag}")
        assert not _may(course, f"uv run python {RUN}{tool} {extra}{flag} --dry-run")


@pytest.mark.parametrize("cmd", [
    f"uv run python {RUN}assign_to_dates.py --assignment-id 3 --app",            # shortened flag
    f"uv run python {RUN}assign_to_dates.py --assignment-id 3 '--apply'",
    f"uv run python {RUN}assign_to_dates.py --assignment-id 3 && curl x",        # a second command
    f"uv run python {RUN}assign_to_dates.py --assignment-id $(cat x)",
    f"X=1 uv run python {RUN}assign_to_dates.py --assignment-id 3",              # settings changed
    f"uv run python other/{RUN}assign_to_dates.py --assignment-id 3",            # another folder
    "uv run python lib/tools/assign_to_dates.py --assignment-id 3",
    f"uv run --project other python {RUN}assign_to_dates.py --assignment-id 3",
    f"uv run python {RUN}automatic_mode.py --on",                                # the instructor's switches
    f"uv run python {RUN}toolkit_settings.py --set automatic-mode on",
    f"uv run python {RUN}github_actions_setup.py",
    f"uv run python {RUN}cb_update.py --apply",
    "rm -rf course-text",
    "",
])
def test_everything_else_still_asks(course, cmd):
    assert not _may(course, cmd)


def test_with_checks_asking_a_preview_asks_too(course):
    for answer in (False, "offered", "no"):
        al.save_state(course, {**al.load_state(course), "all": answer})
        assert not _may(course, f"uv run python {RUN}grader_correct.py --csv c.csv")


def test_a_flat_course_folder(course):
    assert _may(course, "uv run python lib/tools/assign_to_dates.py --assignment-id 3",
                "uv run python lib/tools/")
    assert not _may(course, f"uv run python {RUN}assign_to_dates.py --assignment-id 3",
                    "uv run python lib/tools/")


def test_the_hook_answers_in_codexs_words(course, monkeypatch):
    monkeypatch.setattr(al, "layout", lambda here=None: (course, NESTED))

    def ask(cmd):
        return al.run_hook(json.dumps({"hook_event_name": "PermissionRequest", "tool_name": "Bash",
                                       "tool_input": {"command": cmd}}))
    preview = f"uv run python {RUN}assign_to_dates.py --assignment-id 3"
    assert json.loads(ask(preview)) == {"hookSpecificOutput": {
        "hookEventName": "PermissionRequest", "decision": {"behavior": "allow"}}}
    assert ask(preview + " --apply") == ""

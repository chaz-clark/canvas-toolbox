"""Tests — every run that changes Canvas asks the instructor (#413).

Updates no longer wait for the instructor to approve a new capability; instead
grade_guardian asks for a click each time a Canvas-writing tool runs with the flag
that makes it write, so nothing changes a course without the instructor seeing it.
The list in grade_guardian must match the agent packages and each tool's flags.
"""
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

TOOLS = Path(__file__).parent.parent / "tools"
sys.path.insert(0, str(TOOLS))
import grade_guardian as gg  # noqa: E402

ROOT = TOOLS.parent.parent


def _always_tools():
    out = set()
    for f in (ROOT / "agent-packages").glob("*/manifest.yaml"):
        out |= {Path(t["command"]).name for t in yaml.safe_load(f.read_text())["tools"]
                if t["approval"] == "always" and t["effect"].startswith("canvas_")}
    return out


def test_the_list_covers_every_canvas_writer_in_the_packages():
    # grader_push has its own checkpoints; canvas_pages is a module, not a command.
    assert set(gg.CANVAS_WRITERS) == _always_tools() - {"grader_push.py", "canvas_pages.py"}


@pytest.mark.parametrize("name", sorted(gg.CANVAS_WRITERS))
def test_every_listed_flag_is_one_the_tool_really_has(name):
    src = (TOOLS / name).read_text()
    defined = set(re.findall(r"""add_argument\(\s*['"](--[\w-]+)""", src))
    defined |= set(re.findall(r"""add_write_flag\(\s*[\w.]+\s*,\s*['"](--[\w-]+)""", src))  # #585
    if "add_update_flag" in src:
        defined |= {"--update", "--push"}
    assert set(gg.CANVAS_WRITERS[name]) <= defined, name


@pytest.mark.parametrize("cmd", [
    "uv run python lib/tools/student_late_accommodation.py --user-id 5 --assignment-id 7 --shift-by-days 2 --apply",
    "uv run python lib/tools/canvas_sync.py --update",
    "uv run python lib/tools/rubric_clone_without_criterion.py --rubric-id 9 --drop x --move 1 --app",
    "uv run python lib/tools/grader_post_policy.py --assignment-id 7 --apply",
    "uv run python lib/tools/rubric_grading_off.py --assignment-id 7 --apply",
    "uv run python lib/tools/assign_to_dates.py --title-prefix '2 --' --until 2026-12-17 --apply",
    "uv run python lib/tools/question_bank_update.py --bank-id 9 --find a --replace-with b --apply",
    "uv run python lib/tools/clo_catalog_import.py --write=yes",
    "uv run python lib/tools/export_imscc.py --output /tmp/x.imscc",
    "uv run python lib/tools/cb_snapshot.py",
    "git status && uv run python lib/tools/exempt_by_date.py --user-id 5 --undo --apply",
    # Write flags that slipped past this list (found by auditing each listed tool's
    # flags, #445 follow-up): each changes Canvas on its own.
    "uv run python lib/tools/grader_quiz_mirror.py --spec s.json --rebuild",
    "uv run python lib/tools/canvas_quiz_questions.py --clear quiz.json",
    "uv run python lib/tools/canvas_sync.py --upload syllabus.pdf",
    "uv run python lib/tools/canvas_sync.py --set-todo-dates dates.json",
    # It re-saves overrides on every run except a preview (--dry-run).
    "uv run python lib/tools/fix_group_override_recalc.py --course-id 1 --student-id 5",
])
def test_a_write_run_asks(cmd):
    reason = gg.ask_reason("Bash", {"command": cmd})
    assert reason and "Allow" in reason and "Deny" in reason  # a plain prompt (#610)


@pytest.mark.parametrize("cmd", [
    "uv run python lib/tools/student_late_accommodation.py --user-id 5 --assignment-id 7 --shift-by-days 2",
    "uv run python lib/tools/canvas_sync.py --pull",
    "uv run python lib/tools/course_audit.py --course-id 1",
    "uv run python lib/tools/rubric_clone_without_criterion.py --rubric-id 9 --drop x --move 1",
    "uv run python lib/tools/rubric_grading_off.py --assignment-id 7",
    "uv run python lib/tools/assign_to_dates.py --title-prefix '2 --' --until 2026-12-17",
    "uv run python lib/tools/question_bank_update.py --bank-id 9 --find a --replace-with b",
    "git status",
    "uv run python lib/tools/exempt_by_date.py --user-id 5 --undo",
    "uv run python lib/tools/grader_post_policy.py --assignment-id 7 --release",
    "uv run python lib/tools/grader_quiz_mirror.py --spec s.json",
    "uv run python lib/tools/canvas_sync.py --pull-files",
    "uv run python lib/tools/fix_group_override_recalc.py --course-id 1 --student-id 5 --dry-run",
    "uv run python lib/tools/fix_group_override_recalc.py --course-id 1 --student-id 5 --dry",
    "uv run python lib/tools/github_actions_setup.py --repo o/c",
])
def test_a_preview_or_a_read_doesnt_ask(cmd):
    assert gg.ask_reason("Bash", {"command": cmd}) is None


def test_grader_push_keeps_its_own_review_checkpoints():
    reason = gg.ask_reason("Bash", {"command": "uv run python lib/tools/grader_push.py --challenge-dir g --update"})
    assert reason and reason.startswith("Send grades and comments to")  # plain prompt (#610)


def test_the_hook_emits_an_ask_for_a_write_run():
    payload = json.dumps({"tool_name": "Bash", "tool_input": {
        "command": "uv run python lib/tools/submit_on_behalf.py --user-id 5 --apply"}})
    r = subprocess.run([sys.executable, str(TOOLS / "grade_guardian.py")], input=payload,
                       capture_output=True, text=True, timeout=30)
    out = json.loads(r.stdout)["hookSpecificOutput"]
    assert r.returncode == 0 and out["permissionDecision"] == "ask"


@pytest.mark.parametrize("cmd", [
    "uv run python lib/tools/github_actions_setup.py --repo o/c --apply --yes",
    "uv run python lib/tools/github_actions_setup.py --repo o/c --app --yes",
    "uv run python lib/tools/github_actions_setup.py --repo o/c --a --y",
])
def test_copying_settings_to_github_asks(cmd):
    reason = gg.ask_reason("Bash", {"command": cmd})
    assert reason and "GitHub" in reason and "token" in reason
    assert "Allow" in reason and "Deny" in reason


def test_every_outside_service_writer_in_the_packages_asks():
    out = set()
    for f in (ROOT / "agent-packages").glob("*/manifest.yaml"):
        out |= {Path(t["command"]).name for t in yaml.safe_load(f.read_text())["tools"]
                if t["effect"] == "external_write"}
    assert out and out == set(gg.OUTSIDE_WRITERS)


@pytest.mark.parametrize("cmd", [
    # The shell drops the comment / runs the tool before the &: no preview reaches it.
    "uv run python lib/tools/fix_group_override_recalc.py --course-id 1 --student-id 5 # --dry-run",
    "uv run python lib/tools/fix_group_override_recalc.py --course-id 1 --student-id 5 & echo --dry-run",
    "uv run python lib/tools/fix_group_override_recalc.py --course-id 1 --student-id 5 $(echo --dry-run)",
])
def test_a_preview_flag_the_tool_may_not_get_still_asks(cmd):
    assert gg.ask_reason("Bash", {"command": cmd})


def test_a_chained_canvas_and_github_change_names_both():
    reason = gg.ask_reason("Bash", {"command":
        "uv run python lib/tools/canvas_sync.py --update && "
        "uv run python lib/tools/github_actions_setup.py --repo o/c --apply --yes"})
    assert "GitHub" in reason and "Canvas" in reason.split("\n\n")[0]

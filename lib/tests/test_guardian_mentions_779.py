"""Tests — text that only mentions a grading step isn't that step (#779).

The safety hook matched `grader_push` and its flags anywhere in a command, so a commit
message or PR description that explained them counted as the review or the update:
it asked the instructor, or stopped with "read the comments first", though no grade
was involved. Now the quoted text of a git commit or a gh issue/PR command, and a
heredoc written as text, don't count, unless the shell would run something in them.
"""
import sys
from pathlib import Path

import pytest

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import grade_guardian as gg  # noqa: E402

RUN = "uv run python lib/tools/grader_push.py --assignment 1"


@pytest.mark.parametrize("cmd", [
    "gh pr create --title x --body-file - <<EOF\n"
    "they pipe reviewed into grader_push with --mark-reviewed --push\nEOF",
    "git commit -F - <<'EOF'\nfix: grader_push --mark-reviewed then --push, `in code`\nEOF",
    'git commit -m "pipe reviewed into grader_push --mark-reviewed"',
    "git commit -m 'grader_push.py --push sends grades'",
    'gh issue comment 5 --body "grader_push.py --push sends grades"',
    'gh pr edit 7 --body "run lib/tools/grader_push.py --push after review"',
    "git commit -m 'run lib/tools/canvas_sync.py --update for week 3'",
    'gh pr create --title "grader_push_comments --update" --body x',
    "cat > notes.md <<'EOF'\nuv run python lib/tools/grader_push.py --push\nEOF",
])
def test_a_mention_is_not_a_grading_step(cmd):
    assert gg._grader_push_checkpoint(cmd) is None
    assert gg.ask_reason("Bash", {"command": cmd}) is None
    assert gg.sequence_refusal("Bash", {"command": cmd}, None) is None


@pytest.mark.parametrize("cmd, kind", [
    (f"{RUN} --push", "push"),
    (f"{RUN} --mark-reviewed", "review"),
    (f"bash -lc '{RUN} --push'", "push"),
    (f'git commit -m "$({RUN} --push)"', "push"),
    (f'git commit -m x -m "`{RUN} --push`"', "push"),
    (f"git commit -m x && {RUN} --mark-reviewed", "review"),
    (f"gh pr create --body-file - <<EOF\n$({RUN} --push)\nEOF", "push"),
    (f"bash <<EOF\n{RUN} --push\nEOF", "push"),
    (f"git commit -m 'note' ; {RUN} --push", "push"),
    (f"sh -c \"{RUN} --push\"", "push"),
])
def test_a_real_run_is_still_a_grading_step(cmd, kind):
    assert gg._grader_push_checkpoint(cmd) == kind
    assert gg.ask_reason("Bash", {"command": cmd})


def test_a_real_canvas_change_still_asks_next_to_a_commit():
    cmd = "git commit -m 'week 3' && uv run python lib/tools/canvas_sync.py --update"
    assert gg.ask_reason("Bash", {"command": cmd})

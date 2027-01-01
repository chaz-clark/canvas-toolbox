"""Codex refuses every command Claude Code refuses. Twice a safeguard was added for Claude Code
only, and nobody noticed. Every command in the safeguards' tests that Claude Code's hook refuses
is given to Codex's hook here, so a new refusal with a test of its own is covered by itself."""
import ast
import sys
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS.parent / "tools"))
import automatic_codex as ac  # noqa: E402
import grade_guardian as gg  # noqa: E402

PUSH = "uv run python lib/tools/grader_push.py --challenge-dir grading/kc1"
SHOW, CONFIRM, SEND = "cat grading/kc1/_all_comments.md", f"{PUSH} --mark-reviewed --yes", f"{PUSH} --update --yes"


def _claude_refuses(command):
    return gg.evaluate("Bash", {"command": command}) or gg.sequence_refusal("Bash", {"command": command}, None)


def _written_in_tests():
    """Every text in a test that uses grade_guardian, and could be a command."""
    found = set()
    for path in TESTS.glob("test_*.py"):
        source = path.read_text(encoding="utf-8")
        if "grade_guardian" in source and path != Path(__file__):
            found |= {n.value for n in ast.walk(ast.parse(source))
                      if isinstance(n, ast.Constant) and isinstance(n.value, str) and " " in n.value}
    return sorted(found)


@pytest.fixture
def root(tmp_path):
    (tmp_path / ".git").mkdir()
    return tmp_path


def _codex(root, command, turn="t1"):
    return ac.handle({"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": command},
                      "session_id": "s", "turn_id": turn}, root)


def test_codex_refuses_every_command_claude_code_refuses(root):
    refused = [c for c in _written_in_tests() if _claude_refuses(c)]
    assert len(refused) > 150  # the tests' commands are still being found
    assert not [c for n, c in enumerate(refused) if '"deny"' not in _codex(root, c, f"t{n}")]


@pytest.mark.parametrize("first, second", [(SHOW, CONFIRM), (PUSH, CONFIRM), (CONFIRM, SEND),
                                           ("uv run python lib/tools/grader_correct.py --user-id 900003 --score 3",
                                            "uv run python lib/tools/grader_correct.py --user-id 900003 --score 3 --update")])
def test_a_grading_step_waits_for_the_instructors_next_message(root, first, second):
    assert gg._READ_FIRST not in _codex(root, first) and gg._READ_CHANGES_FIRST not in _codex(root, first)
    said = _codex(root, second)
    assert gg._READ_FIRST in said or gg._READ_CHANGES_FIRST in said
    said = _codex(root, second, turn="t2")
    assert gg._READ_FIRST not in said and gg._READ_CHANGES_FIRST not in said


def test_the_notes_hold_no_command(root):
    _codex(root, "uv run python lib/tools/grader_correct.py --user-id 900003 --comment 'Fake words'")
    notes = "".join(p.read_text(encoding="utf-8") for p in (root / ".git").iterdir())
    assert "changes" in notes and "900003" not in notes and "Fake words" not in notes


def test_notes_that_cant_be_kept_refuse_the_step(root, monkeypatch):
    monkeypatch.setattr(ac, "_save", lambda *a: (_ for _ in ()).throw(OSError("full")))
    assert '"deny"' in _codex(root, CONFIRM)

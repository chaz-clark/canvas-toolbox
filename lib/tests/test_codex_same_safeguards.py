"""Codex refuses what Claude Code refuses. Twice a safeguard was added for Claude Code only, and
nobody noticed. Every command written whole in the safeguards' tests that Claude Code's hook
refuses is given to Codex's hook here, and so is every order of the grading steps in GRADING: a
new kind of grading step goes in that list."""
import ast
import itertools
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS.parent / "tools"))
import automatic_codex as ac  # noqa: E402
import grade_guardian as gg  # noqa: E402
import unusual_commands as unusual  # noqa: E402

PUSH = "uv run python lib/tools/grader_push.py --challenge-dir grading/kc1"
SHOW, CONFIRM, SEND = "cat grading/kc1/_all_comments.md", f"{PUSH} --mark-reviewed --yes", f"{PUSH} --update --yes"


def _claude_refuses(command):
    return gg.evaluate("Bash", {"command": command})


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


CORRECT = "uv run python lib/tools/grader_correct.py --user-id 900003 --score 3"
COMMENTS = "uv run python lib/tools/grader_push_comments.py --challenge-dir grading/kc1"
GRADING = [SHOW, PUSH, CONFIRM, SEND, f"{PUSH} --update --grade-only", CORRECT, f"{CORRECT} --update", COMMENTS,
           f"{COMMENTS} --update", "ls grading/kc1"]
TOO_SOON = (gg._READ_FIRST, gg._READ_CHANGES_FIRST)


def _too_soon(said):
    return next((why for why in TOO_SOON if why in (said or "")), None)


def _message(root, session="s"):
    ac.handle({"hook_event_name": "UserPromptSubmit", "session_id": session, "turn_id": "t"}, root)


@pytest.mark.parametrize("earlier", [*((a,) for a in GRADING), *itertools.permutations(GRADING[:4], 2)], ids=str)
def test_every_order_of_the_grading_steps_gets_claude_codes_answer(root, earlier):
    transcript = root / "claude.jsonl"
    transcript.write_text("\n".join(json.dumps({"type": "assistant", "message": {"content": [
        {"type": "tool_use", "name": "Bash", "input": {"command": c}}]}}) for c in earlier), encoding="utf-8")
    for command in GRADING:
        _message(root)
        for c in earlier:
            # A step Codex refuses wasn't taken, so note it as Claude Code's transcript would
            ac._step_too_soon(c, {"session_id": "s"}, root)
        claude = gg.sequence_refusal("Bash", {"command": command}, str(transcript))
        codex = _too_soon(_codex(root, command))
        # After a refused step the two can differ: the transcript holds the refused call too.
        if not any(gg.sequence_refusal("Bash", {"command": c}, None, gg.grading_steps("; ".join(earlier[:n])))
                   for n, c in enumerate(earlier)):
            assert codex == claude, command


@pytest.mark.parametrize("confirm", [f"{PUSH} {way}" for way in unusual.option("--mark-reviewed").values()])
def test_the_confirm_waits_however_its_written(root, confirm):
    _codex(root, SHOW)
    assert _too_soon(_codex(root, confirm)) == gg._READ_FIRST
    _message(root)
    assert not _too_soon(_codex(root, confirm))
    assert _too_soon(_codex(root, SEND)) == gg._READ_FIRST


def test_another_session_neither_clears_nor_hides_a_step(root):
    _codex(root, SHOW)
    ac.handle({"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": PUSH},
               "session_id": "other", "turn_id": "t9"}, root)
    _message(root, "other")
    assert _too_soon(_codex(root, CONFIRM, turn="")) == gg._READ_FIRST


def test_two_commands_at_once_both_count(root):
    with ThreadPoolExecutor(2) as pool:
        for _ in range(20):
            _message(root)
            list(pool.map(lambda c: ac._step_too_soon(c, {"session_id": "s"}, root), [SHOW, CORRECT]))
            assert set(json.loads(ac._path(root).read_text(encoding="utf-8"))["steps"]["s"]) == {"shown", "changes"}


def test_the_notes_hold_no_command(root):
    _codex(root, f"{CORRECT} --comment 'Fake words'")
    notes = ac._path(root).read_text(encoding="utf-8")
    assert "changes" in notes and "900003" not in notes and "Fake words" not in notes


def test_broken_notes_stop_the_step_until_the_next_message(root):
    ac._path(root).write_text("{bad", encoding="utf-8")
    for command in (CONFIRM, SEND):
        assert "couldn't be read, so nothing was run" in _codex(root, command)
    _message(root)
    assert "couldn't be read" not in _codex(root, CONFIRM)


def test_a_folder_without_git_can_still_be_graded(tmp_path):
    assert ac._step_too_soon(CONFIRM, {"session_id": "s"}, tmp_path) is None
    assert ac._step_too_soon(f"{CONFIRM} && {SEND}", {"session_id": "s"}, tmp_path) == gg._READ_FIRST

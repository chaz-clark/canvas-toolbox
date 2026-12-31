"""Tests: an option with a quote or a backslash inside its name is still that option to the
shell, so a change written that way asks like any other."""
import sys
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parent.parent / "tools")]
import automatic_codex as ac  # noqa: E402
import grade_guardian as gg  # noqa: E402

TOOLS = "uv run python lib/tools/"
SYNC = TOOLS + "canvas_sync.py"


def _ask(cmd):
    return gg.ask_reason("Bash", {"command": cmd})


@pytest.mark.parametrize("flag", ['--u"pdate"', "--up'date'", '"--up"date', '-"-update"', "--up\\date", '--""update'])
@pytest.mark.parametrize("before", [SYNC, f'{SYNC} --summary "Q; A"', f"{TOOLS}course_audit.py\n{SYNC}",
                                    f'cd /x && {SYNC} --summary "Q; A"', f"{TOOLS}grader_push.py --challenge-dir x"])
def test_it_asks_in_the_same_words(before, flag):
    assert _ask(f"{before} --update") and _ask(f"{before} {flag}") == _ask(f"{before} --update")


@pytest.mark.parametrize("rest", ["--status", '--stat"us"', '--status --json', '--stat"us" && echo "all done; ok"'])
def test_a_preview_still_changes_nothing(rest):
    assert _ask(f"{SYNC} {rest}") is None


@pytest.mark.parametrize("cmd, plain", [
    ("x --a\"b\" 'it''s' \"a; b\"", "x --ab its \"a; b\""),
    ('x --com"ment"="a --up\'date\' b"', "x --comment='a --up'\"'\"'date'\"'\"' b'"),
    ('git commit -m "use --u\'pdate\' here"', 'git commit -m "use --u\'pdate\' here"'),
    ('x "--update is the option"', 'x "--update is the option"'), ("x --a 'b", "x --a 'b")])
def test_words_are_rewritten_and_texts_kept(cmd, plain):
    assert gg.plain_options(cmd) == plain


def test_own_words_are_seen_in_automatic_mode(tmp_path, monkeypatch):
    """Only the instructor can say they wrote the words, so this never runs without the click."""
    run = f"{TOOLS}grader_correct.py --csv c.csv --assignment-id 3 --update --disc\"losure\" instructor"
    seen = []
    monkeypatch.setattr(gg, "own_words", lambda cmd: seen.append(cmd) or True)
    assert gg.automatic_allow("Bash", {"command": run}, "t", tmp_path) is None
    (tmp_path / ".git").mkdir()
    monkeypatch.setattr(ac.automatic_mode, "is_on", lambda root: True)
    out = ac._pre_tool({"tool_input": {"command": run}, "session_id": "s", "turn_id": "t"}, tmp_path)
    assert "deny" in out and len(seen) == 2 and all("--disclosure instructor" in c for c in seen)

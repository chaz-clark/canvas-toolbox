"""Tests: a comment that goes out with no label always needs the instructor's click, in
automatic mode too: only they can say they wrote it (#1163, #1175). Every tool that can send
a comment is checked, so a new one can't break this unnoticed."""
import re
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parent.parent / "tools"
sys.path[:0] = [str(Path(__file__).resolve().parent), str(TOOLS)]
import automatic_codex as ac  # noqa: E402
import automatic_mode  # noqa: E402
import grade_guardian as gg  # noqa: E402
from test_automatic_mode_783 import _allow, _course, _transcript  # noqa: E402

SENDS = re.compile(r"""["']comment\[text_comment\]["']|createSubmissionComment""")
RUN = "uv run python lib/tools/"
# Tools automatic mode covers, with the run that sends a comment with no label.
UNLABELED = {
    "grader_correct.py": "--csv c.csv --assignment-id 3 --comment-column note --disclosure instructor --update",
    "submit_on_behalf.py": "--user-id 5 --assignment-id 3 --file a.pdf --comment 'Fake note, got it' --apply",
}
LABEL = {"grader_correct.py": "--disclosure instructor ", "submit_on_behalf.py": "--comment 'Fake note, got it' "}


def test_every_tool_that_sends_a_comment_is_accounted_for():
    sends = {p.name for p in TOOLS.glob("*.py") if SENDS.search(p.read_text(encoding="utf-8"))}
    assert {"grader_push.py", "grader_letter_comments.py"} <= sends  # the search still finds them
    assert sends - gg._NEVER_AUTOMATIC == set(UNLABELED)


@pytest.mark.parametrize("tool", UNLABELED)
def test_no_label_means_a_click(tool, tmp_path, monkeypatch):
    cmd = f"{RUN}{tool} {UNLABELED[tool]}"
    assert gg.own_words(cmd) and gg.ask_reason("Bash", {"command": cmd})
    root, said_yes = _course(tmp_path), _transcript(tmp_path)
    assert _allow(cmd, said_yes, root) is None
    assert _allow(cmd.replace(LABEL[tool], ""), said_yes, root)  # the same change without it runs
    monkeypatch.setattr(automatic_mode, "is_on", lambda root: True)
    out = ac._pre_tool({"tool_input": {"command": cmd}, "session_id": "s", "turn_id": "t"}, root)
    assert "deny" in out and "own words" in out


@pytest.mark.parametrize("cmd", [
    f"{RUN}submit_on_behalf.py --user-id 5 --assignment-id 3 --file a.pdf --apply {{--comment,hi}}",
    f"{RUN}submit_on_behalf.py --user-id 5 --assignment-id 3 --file a.pdf --apply --com[m]ent hi",
    f'{RUN}submit_on_"behalf".py --user-id 5 --assignment-id 3 --file a.pdf --apply --comment hi',
    f"{RUN}grader_correct.py --csv c.csv --assignment-id 3 --update {{--disclosure,instructor}}",
])
def test_unusual_shell_writing_asks_too(cmd, tmp_path):
    assert gg.ask_reason("Bash", {"command": cmd})
    assert _allow(cmd, _transcript(tmp_path), _course(tmp_path)) is None


def test_a_wildcard_inside_quotes_is_only_text(tmp_path):
    cmd = f"{RUN}assign_to_dates.py --title-prefix 'Quiz? [fake]*' --due 2027-01-20 --apply"
    assert _allow(cmd, _transcript(tmp_path), _course(tmp_path))


def test_without_a_comment_nothing_changes():
    assert not gg.own_words(f"{RUN}submit_on_behalf.py --user-id 5 --assignment-id 3 --file a.pdf --apply")

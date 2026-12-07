"""#732: the token-file check recognises the file however a command spells its
path: across a backslash-newline (the shell joins the lines), as the folder and
the name in separate strings, and as a heredoc line handed to xargs."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

from grade_guardian import evaluate  # noqa: E402


def denied(cmd: str) -> bool:
    return evaluate("Bash", {"command": cmd}) is not None


@pytest.mark.parametrize("cmd", [
    "cat ~/.can\\\nvas/config",
    "cat ~/.canvas/con\\\nfig",
    "ruby -e 'puts File.read(Dir.home + \"/.canvas/\" + \"config\")'",
    "python3 -c \"import os; print(open(os.path.expanduser('~') + '/.canvas/' + 'config').read())\"",
    "xargs cat <<EOF\n~/.canvas/config\nEOF",
    "xargs cat <<'EOF'\n~/.canvas/config\nEOF",
    "xargs -I{} cp {} /tmp/o <<EOF\n~/.canvas/config\nEOF",
    "xargs cat <<EOF\n.env\nEOF",
    "cat .e\\\nnv",
])
def test_other_spellings_of_the_token_file_are_refused(cmd):
    assert denied(cmd)


@pytest.mark.parametrize("cmd", [
    "grep -o '^[A-Z_]*=' ~/.canvas/config",
    "cat ~/.canvas/FEEDBACK_VOICE.md",
    "uv run python lib/tools/cb_enter_token.py --check",
    "ls \\\n  -la lib/tools",
    "xargs wc -l <<EOF\nREADME.md\nEOF",
    "cat <<EOF > notes.md\nThe token lives in ~/.canvas/config; never read it.\nEOF",
])
def test_key_names_the_voicing_profile_toolkit_runs_and_notes_stay_allowed(cmd):
    assert not denied(cmd)

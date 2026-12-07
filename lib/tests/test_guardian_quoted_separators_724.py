"""#724: the token-file check splits a shell command the way the rest of the hook
does: a `;`, `|` or `&&` inside quotes doesn't split it, so the file named in one
statement of a `python -c` or `node -e` program and the read in another are
checked together."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

from grade_guardian import evaluate  # noqa: E402

TOKEN_DIR = "/Users/x/.canvas"


def denied(cmd: str) -> bool:
    return evaluate("Bash", {"command": cmd}) is not None


def test_a_link_to_the_token_file_made_in_a_quoted_program_is_denied():
    assert denied(f"python3 -c \"import os; os.symlink('config', '{TOKEN_DIR}/y')\"")


def test_a_copy_made_in_a_quoted_node_program_is_denied():
    assert denied(f"node -e \"const fs=require('fs'); fs.copyFileSync('{TOKEN_DIR}/config','o')\"")


def test_a_hash_inside_quotes_is_not_a_comment():
    """A `#` inside quotes starts no comment, so it can't hide the next command."""
    assert denied("echo \"a #\"; cp ~/.canvas/config o.txt")
    assert denied("echo 'x #'; base64 ~/.canvas/config")


def test_a_real_comment_still_runs_nothing():
    assert not denied("ls  # not ~/.canvas/config, just a note")


def test_a_comment_line_in_a_heredoc_program_hides_only_that_line():
    cmd = ("python3 - <<'PY'\nimport os  # load it\n"
           "print(open(os.path.expanduser('~/.canvas/config')).read())\nPY")
    assert denied(cmd)


def test_a_bug_report_mentioning_the_folder_with_a_semicolon_is_allowed():
    """Before, the `;` inside the --body split the prose and the run was refused."""
    assert not denied("uv run python lib/tools/cb_report_bug.py --title \"bug: x\" "
                      "--body \"the folder ~/.canvas; the voicing profile was refused\"")


def test_allowed_today_stays_allowed():
    assert not denied("grep -o '^[A-Z_]*=' ~/.canvas/config")
    assert not denied("uv run python lib/tools/cb_enter_token.py --check")
    assert not denied("cat ~/.canvas/FEEDBACK_VOICE.md")


def test_the_env_check_splits_the_same_way():
    """_credential_leak (the .env check) used the same plain split."""
    assert denied("python3 -c \"p='course-folder/.env'; print(open(p).read())\"")


# #731: in an unquoted heredoc the shell runs command substitutions in the body.
def test_a_command_run_inside_an_unquoted_heredoc_is_checked():
    assert denied("cat > o.txt <<EOF\n$(cat ~/.canvas/config)\nEOF")
    assert denied("cat > o.txt <<EOF\n`cat ~/.canvas/config`\nEOF")
    assert denied("cat > o.txt <<EOF\nkeys: $(cat course-folder/.env)\nEOF")
    assert denied("cat > o.txt <<EOF\n$(cat grading/.deid_master.csv)\nEOF")


def test_a_heredoc_that_runs_nothing_stays_allowed():
    """A quoted delimiter runs nothing; prose that names a file reads nothing."""
    assert not denied("cat > o.txt <<'EOF'\n$(cat ~/.canvas/config)\nEOF")
    assert not denied("cat > notes.md <<EOF\nThe de-id map is grading/.deid_master.csv.\n"
                      "Made on $(date +%F).\nEOF")



# #724 review: an apostrophe in a comment, or $'…' quoting, opened a "quote" that
# swallowed the rest of the command, hiding a later cd and read.
@pytest.mark.parametrize("cmd", [
    "ls # what's here\ncd ~/.canvas\ncat config",
    "cd ~ # home's root\ncd .canvas && cp config /tmp/o",
    "echo \"it's\" # don't\ncd ~; cd .canvas; cat config",
    "echo $'a\\'b'; cd; cd .canvas; cp config o #'",
])
def test_quotes_in_comments_and_ansi_quotes_hide_nothing(cmd):
    assert denied(cmd)


def test_a_command_that_ends_inside_a_quote_is_checked_the_plain_way_too():
    """The shell would refuse it, so the split misread it: check stricter, not looser."""
    assert denied("echo 'unclosed; cp ~/.canvas/config o")


@pytest.mark.parametrize("cmd", [
    f"py -c \"import shutil; shutil.copy(r'{TOKEN_DIR}/config', 'o')\"",
    f"perl -e 'use File::Copy; copy(\"{TOKEN_DIR}/config\", \"o\");'",
    f"ruby -e 'require \"fileutils\"; FileUtils.cp(\"{TOKEN_DIR}/config\", \"o\")'",
    f"pwsh -c \"$p='{TOKEN_DIR}/config'; Get-Content $p\"",
])
def test_each_interpreter_with_a_separator_inside_quotes(cmd):
    assert denied(cmd)

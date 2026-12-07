"""#724: the token-file check splits a shell command the way the rest of the hook
does: a `;`, `|` or `&&` inside quotes doesn't split it, so the file named in one
statement of a `python -c` or `node -e` program and the read in another are
checked together."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

from grade_guardian import evaluate  # noqa: E402

H = "/Users/x/.canvas"


def denied(cmd: str) -> bool:
    return evaluate("Bash", {"command": cmd}) is not None


def test_a_link_to_the_token_file_made_in_a_quoted_program_is_denied():
    assert denied(f"python3 -c \"import os; os.symlink('config', '{H}/y')\"")


def test_a_copy_made_in_a_quoted_node_program_is_denied():
    assert denied(f"node -e \"const fs=require('fs'); fs.copyFileSync('{H}/config','o')\"")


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
    assert denied("python3 -c \"p='ds460-master/.env'; print(open(p).read())\"")

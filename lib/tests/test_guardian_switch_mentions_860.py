"""#860: text that only names the automatic-mode switch isn't a switch write.

The switch guard refused a PR description that listed the rules, because the heredoc
named `automatic_mode.py --on`. A commit message, tag, note, or an issue or PR title,
body or comment is now read as text, using the same strict test as #779: the whole
command is git commit/tag/notes or gh pr/issue create/edit/comment/review, with nothing
the shell runs. Anything else that names the switch is still refused.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "lib" / "tools"))
import grade_guardian as gg  # noqa: E402

RULES = ("Automatic mode: only on the instructor's request, run automatic_mode.py --on "
         "(its prompt is their yes); it keeps .git/canvas-toolbox-automatic.json. "
         "\"turn off automatic mode\" -> automatic_mode.py --off. Codex: automatic_codex.py.")


@pytest.mark.parametrize("cmd", [
    f"gh pr create --title 'docs: rules' --body-file - <<'EOF'\n{RULES}\nEOF",
    f"gh pr create --title x --body-file - <<EOF\n{RULES.replace('\"', '')}\nEOF",
    f"git commit -F - <<'EOF'\nfix: rules\n\n{RULES}\nEOF",
    "git commit -m 'document automatic_mode.py --on'",
    'gh issue comment 860 --body "automatic_mode.py --on is the instructor\'s click"',
    "cd canvas-toolbox && git commit -m 'automatic_codex.py asks in Codex'",
    "gh pr edit 9 --title 'automatic_mode.py --off note'",
])
def test_text_that_only_names_the_switch_is_allowed(cmd):
    assert gg.evaluate("Bash", {"command": cmd}) != gg._AUTOMATIC_SWITCH_DENIAL
    assert not gg._touches_switch(cmd, "Bash")


@pytest.mark.parametrize("cmd", [
    "git commit -m x && uv run python lib/tools/automatic_mode.py --on",
    'gh pr create --title x --body "$(python3 lib/tools/automatic_mode.py --on)"',
    "gh pr create --title x --body-file - <<EOF\n$(python3 lib/tools/automatic_mode.py --on)\nEOF",
    "git commit -F - <<'EOF'\nx\nEOF\npython3 lib/tools/automatic_mode.py --on",
    "git -c alias.x='!python3 lib/tools/automatic_mode.py --on' x",
    "gh alias set x '!python3 lib/tools/automatic_mode.py --on'",
    "git commit -m 'automatic_mode.py' | bash",
    "cat > x.py <<'EOF'\nimport automatic_mode\nautomatic_mode.turn_on('.')\nEOF",
    "gh pr create --body-file - <<'EOF' > .git/canvas-toolbox-automatic.json\nx\nEOF",
    # found in review (#860): a # before the heredoc starts a comment, so there is no
    # heredoc and the shell runs the lines after the first
    "git commit -m x # <<'EOF'\necho '{\"on\": true}' > .git/canvas-toolbox-automatic.json\nEOF",
    "git commit -m x # <<EOF\necho on > .git/canvas-toolbox-automatic.json\nEOF",
    "git commit -m x # <<'EOF'\npython3 -c 'import automatic_mode as a; a.turn_on(a.Path(\".\"))'\nEOF",
    "gh pr comment 1 --body x # <<'EOF'\nsed -i '' 's/is True/x/' lib/tools/automatic_mode.py\nEOF",
    "git tag v #<<'EOF'\nprintf '' > lib/tools/automatic_codex.py\nEOF",
    "git commit -m x # <<'EOF'\npython3 -c \"open('.git/canvas-toolbox-'+'automatic.json','w')\"\nEOF",
    "cd x && #<<'EOF'\necho on > .git/canvas-toolbox-automatic.json\nEOF",
])
def test_a_command_that_runs_something_is_still_refused(cmd):
    assert gg._touches_switch(cmd, "Bash"), cmd
    assert not gg._only_records_text(cmd), cmd


def test_a_hidden_line_doesnt_skip_the_grading_checkpoint():
    """The same comment trick skipped the review before updating grades (#779's test)."""
    cmd = ("git commit -m x # <<'EOF'\n"
           "uv run python lib/tools/grader_push.py --assignment-id 1 --update\nEOF")
    assert gg._grader_push_checkpoint(cmd) is not None


@pytest.mark.parametrize("cmd", [
    "git commit -m 'fix #860' -m 'see issue#5'",
    "gh issue comment 860 --body 'fixed in #861'",
    "git commit -m x#y",
])
def test_a_hash_inside_text_or_a_word_is_still_text(cmd):
    assert gg._only_records_text(cmd), cmd

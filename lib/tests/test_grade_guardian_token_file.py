"""Tests — grade_guardian blocks more ways of reading the Canvas token file.

~/.canvas/config holds the Canvas token for every course folder; the agent never
needs its contents (tools load it in-process). Each command below must be blocked
or allowed as marked. The allowed ones are the toolkit's own ways of working.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))
import grade_guardian as gg  # noqa: E402

BLOCK = [
    "cat ~/.canvas/config",
    "uv run python lib/tools/cb_enter_token.py --check; cat ~/.canvas/config",
    "cat ~/.canvas/config; uv run python /x/lib/tools/cb_enter_token.py",
    "cat ~/.canvas/config # lib/tools/x",
    "cd ~/.canvas && cat config",
    "cd $HOME/.canvas; head -1 config",
    "cat ~/.canvas/conf*",
    "cat ~/.canvas/*",
    "grep -r CANVAS ~/.canvas",
    "type %USERPROFILE%\\.canvas\\config",
    "Get-Content $HOME\\.canvas\\config",
    "gc C:\\Users\\fake\\.canvas\\config",
    "findstr TOKEN C:\\Users\\fake\\.canvas\\config",
    "cp ~/.canvas/config /tmp/x",
    "base64 ~/.canvas/config",
    "code ~/.canvas/config",
    "python3 -c \"print(open('/Users/fake/.canvas/config').read())\"",
    "grep -o '^[A-Z_]*=.*' ~/.canvas/config",
    "grep -o '^[A-Z_]*=' ~/.canvas/config -e '.*'",
    "cd ~/.canvas && cat ./config",
    "pushd ~/.canvas >/dev/null && cat config",
    "cd ~ && cd .canvas && cat config",
    "cat ~/.canvas/config lib/tools/README.md",
    "cat ~/.canvas/config > lib/tools/x.txt",
    "grep -r CANVAS_API_TOKEN ~",
    "rg -uu CANVAS_API_TOKEN ~",
    "find ~/.canvas -name config | xargs cat",
    "F=~/.canvas/config; cat $F",
    "ln -s ~/.canvas/config t && cat t",
    "python3 -c \"from pathlib import Path; print(Path.home().joinpath('.canvas','config').read_text())\"",
    "uv run python -c \"import os; print(os.environ)\"",
    "echo $CANVAS_API_TOKEN",
    "printenv CANVAS_API_TOKEN",
    "echo \"$(<~/.canvas/config)\"",
    "while read l; do echo $l; done < ~/.canvas/config",
    "Get-Content (Join-Path $HOME '.canvas' 'config')",
    "cat ~/.canv*/config",
    "cat ~/.[c]anvas/config",
    # #684: the folder itself still counts, however it's spelled
    "grep -r CANVAS ~/.canvas/",
    "grep -r CANVAS ~/.canvas/.",
    "cat ~/.canvas/FEEDBACK_VOICE.md ~/.canvas/config",
    "cat ~/.canvas/con\"\"fig",
    "cat ~/.canvas/con\"fig\"",
    "cat ~/.canvas/{config,x}",
    "cat ~/.canvas/config.bak",
    "cat ~/.canvas/FEEDBACK_VOICE.md/../config",
    "cat ~/.canvas/conf\\ig",
    "cat ~/.canvas/.config",
    # a toolkit run that hands the token file over as a file to read
    "uv run python lib/tools/cb_report_bug.py --body-file ~/.canvas/config",
    "uv run python lib/tools/cb_report_bug.py --body-file \"/Users/Fake Name/.canvas/config\"",
    "uv run python lib/tools/cb_report_bug.py --body \"$(cat ~/.canvas/config)\"",
    "uv run python lib/tools/cb_report_bug.py --dir \"$HOME/.canvas\"",
    "uv run python lib/tools/cb_report_bug.py --body 'the ~/.canvas/config file' ",
]
ALLOW = [
    "uv run python lib/tools/cb_enter_token.py --check",
    "uv run python lib/tools/cb_enter_token.py --open --base-url https://fake.instructure.com",
    "uv run python lib/tools/cb_secure_token.py --apply",
    "grep -o '^[A-Z_]*=' ~/.canvas/config",
    "ls -l ~/.canvas/config",
    "cat .canvas/audit/427808.json",              # the course folder's own .canvas
    "ls .canvas/gradebook",
    "cd ~/.canvas && ls",
    "git status",
    "grep -rn \"~/.canvas\" docs README.md",
    "cd ~/.canvas && cd ~/course && cat config.yaml",
    "printenv PATH",
    "uv run python - <<'PY'\nimport os\nH = {'Authorization': 'Bearer ' + os.environ['CANVAS_API_TOKEN']}\nPY",
    # #684: the instructor's voice file sits beside the token file and is not a credential
    "cat ~/.canvas/FEEDBACK_VOICE.md",
    "head -40 /Users/fake/.canvas/FEEDBACK_VOICE.md",
    "cat \"$HOME/.canvas/FEEDBACK_VOICE.md\"",
    "cd ~/.canvas && cat FEEDBACK_VOICE.md",
    # a toolkit run whose text only mentions the folder
    "uv run python lib/tools/cb_report_bug.py --dry-run --title 'bug: x' "
    "--body 'The voicing skill loads ~/.canvas/FEEDBACK_VOICE.md from the ~/.canvas folder.'",
]


@pytest.mark.parametrize("cmd", BLOCK)
def test_reading_the_token_file_is_blocked(cmd):
    assert gg.evaluate("Bash", {"command": cmd}), cmd


@pytest.mark.parametrize("cmd", ALLOW)
def test_the_toolkits_own_commands_still_pass(cmd):
    assert gg.evaluate("Bash", {"command": cmd}) is None, cmd


@pytest.mark.parametrize("path", ["/Users/fake/.canvas/config", "C:\\Users\\fake\\.canvas\\config",
                                  "~/.canvas/config", "/Users/fake/.canvas//config",
                                  "/Users/fake/.canvas/./config"])
def test_the_read_tool_is_blocked_on_any_platform(path):
    assert gg.evaluate("Read", {"file_path": path})


@pytest.mark.parametrize("tool,inp", [("Grep", {"pattern": "TOKEN", "path": "/Users/fake/.canvas"}),
                                      ("Grep", {"pattern": "x", "path": "/Users/fake/.canvas/config"}),
                                      ("Glob", {"pattern": "*", "path": "/Users/fake/.canvas"})])
def test_search_tools_are_blocked_on_the_token_folder(tool, inp):
    assert gg.evaluate(tool, inp)


def test_the_voice_file_is_readable_by_every_tool():
    voice = "/Users/fake/.canvas/FEEDBACK_VOICE.md"
    assert gg.evaluate("Read", {"file_path": voice}) is None
    assert gg.evaluate("Grep", {"pattern": "tone", "path": voice}) is None


def test_searching_for_the_words_is_not_reading_the_file():
    assert gg.evaluate("Grep", {"pattern": "~/.canvas", "path": "docs"}) is None
    assert gg.evaluate("Grep", {"pattern": "TOKEN", "path": "/Users/fake"})   # all of home


def test_the_hook_is_registered_for_grep_and_glob_and_old_installs_upgrade():
    assert set(gg.HOOK_MATCHER.split("|")) >= {"Bash", "Read", "Grep", "Glob"}
    old = {"hooks": {"PreToolUse": [{"matcher": "Bash|Write|Edit|Read",
                                     "hooks": [{"type": "command", "command": gg.hook_command("")}]}]}}
    new, changed = gg.ensure_hook(old, toolkit_subdir="")
    assert changed and new["hooks"]["PreToolUse"][0]["matcher"] == gg.HOOK_MATCHER


def test_search_tools_still_work_on_the_course_folder():
    assert gg.evaluate("Grep", {"pattern": "x", "path": ".canvas/audit"}) is None
    assert gg.evaluate("Glob", {"pattern": "**/*.py", "path": "/Users/fake/course"}) is None

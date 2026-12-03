"""Tests: ask first, then offer to remember, one tool at a time (#559).

A tool that never changes Canvas asks the first times; after OFFER_AT allows in a
course the agent is told to ask the instructor once whether to remember it; a yes
adds only that tool's rule, in this course folder, for Claude Code and (when the
course has .codex/) Codex. Tools that change Canvas are never offered.
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parent.parent / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import allow_learning as al  # noqa: E402

ROOT = TOOLS.parent.parent
PREFIX = "uv run python lib/tools/"
RUN = "uv run python lib/tools/grader_fetch.py --assignment-id 7"


@pytest.fixture
def course(tmp_path):
    (tmp_path / ".git").mkdir()
    return tmp_path


def _run(course, cmd=RUN):
    return al.on_command(cmd, course, PREFIX, ROOT)


def test_the_tools_counted_are_exactly_the_recommended_allow_rules():
    import _allow_rules as ar
    rules = ar.recommended_rules(ROOT, PREFIX)
    assert al.eligible(ROOT) == {r[len("Bash(" + PREFIX):].split()[0] for r in rules}


def test_the_third_allow_offers_once(course):
    assert _run(course) is None and _run(course) is None
    text = _run(course)
    assert text and "allowed grader_fetch.py 3 times" in text
    assert "--remember grader_fetch.py" in text and "--decline grader_fetch.py" in text
    assert "No answer means no" in text
    assert _run(course) is None  # never offered again
    state = json.loads((course / ".git" / al.STATE_FILE).read_text())
    assert state["offered"] == ["grader_fetch.py"] and state["counts"]["grader_fetch.py"] == 3


@pytest.mark.parametrize("cmd", [
    "uv run python lib/tools/grader_push.py --update",          # changes Canvas
    "uv run python lib/tools/canvas_sync.py --pull",            # a Canvas writer, even reading
    "uv run python lib/tools/cb_update.py --pull --apply",      # the update always asks
    "uv run python lib/tools/sync_grading_protocol.py",         # writes into other folders
    "git status",
])
def test_tools_that_always_ask_are_never_counted(course, cmd):
    for _ in range(5):
        assert _run(course, cmd) is None
    assert not (course / ".git" / al.STATE_FILE).exists() or \
        json.loads((course / ".git" / al.STATE_FILE).read_text())["counts"] == {}


def test_a_tool_already_allowed_here_isnt_counted(course):
    (course / ".claude").mkdir()
    (course / ".claude" / "settings.json").write_text(json.dumps(
        {"permissions": {"allow": [al.claude_rule(PREFIX, "grader_fetch.py")]}}))
    for _ in range(4):
        assert _run(course) is None


def test_a_declined_tool_isnt_offered_again(course):
    al.decline("grader_fetch.py", course)
    for _ in range(4):
        assert _run(course) is None


def test_without_a_git_folder_nothing_is_counted_or_offered(tmp_path):
    for _ in range(4):
        assert al.on_command(RUN, tmp_path, PREFIX, ROOT) is None
    assert not any(tmp_path.iterdir())


def test_remember_adds_only_that_rule_for_this_course(course):
    (course / ".claude").mkdir()
    (course / ".claude" / "settings.json").write_text(json.dumps(
        {"permissions": {"allow": ["Bash(git status)"]}, "hooks": {"PreToolUse": []}}))
    where = al.remember("grader_fetch.py", course, PREFIX, ROOT)
    s = json.loads((course / ".claude" / "settings.json").read_text())
    assert s["permissions"]["allow"] == ["Bash(git status)",
                                         "Bash(uv run python lib/tools/grader_fetch.py *)"]
    assert s["hooks"] == {"PreToolUse": []}
    assert where == ["Claude Code"] and not (course / ".codex").exists()
    al.remember("grader_fetch.py", course, PREFIX, ROOT)  # twice adds nothing
    assert len(json.loads((course / ".claude" / "settings.json").read_text())
               ["permissions"]["allow"]) == 2


def test_remember_refuses_a_tool_that_changes_canvas(course):
    with pytest.raises(ValueError):
        al.remember("grader_push.py", course, PREFIX, ROOT)


def test_remember_writes_a_codex_rule_when_the_course_uses_codex(course):
    (course / ".codex").mkdir()
    where = al.remember("grader_fetch.py", course, PREFIX, ROOT)
    rules = (course / al.CODEX_RULES).read_text()
    assert 'pattern = ["uv", "run", "python", "lib/tools/grader_fetch.py"]' in rules
    assert 'decision = "allow"' in rules and "Codex (after Codex restarts)" in where


@pytest.mark.skipif(shutil.which("codex") is None, reason="Codex isn't installed")
def test_codex_itself_reads_the_rule_as_allow_for_that_tool_only(course):
    (course / ".codex").mkdir()
    al.remember("grader_fetch.py", course, PREFIX, ROOT)
    rules = str(course / al.CODEX_RULES)

    def decision(*cmd):
        out = subprocess.run(["codex", "execpolicy", "check", "--rules", rules, "--", *cmd],
                             capture_output=True, text=True, timeout=60)
        return out.stdout
    assert '"allow"' in decision("uv", "run", "python", "lib/tools/grader_fetch.py", "--x", "1")
    assert '"allow"' not in decision("uv", "run", "python", "lib/tools/grader_push.py", "--update")


def test_installing_adds_the_hook_for_both_and_never_twice(course):
    assert al.ensure_hooks(course, "", apply=True) == "added for Claude Code and Codex"
    claude = json.loads((course / ".claude" / "settings.json").read_text())
    codex = json.loads((course / ".codex" / "hooks.json").read_text())
    for data in (claude, codex):
        (entry,) = data["hooks"]["PostToolUse"]
        assert entry["matcher"] == "Bash" and "allow_learning.py" in entry["hooks"][0]["command"]
    assert "$CLAUDE_PROJECT_DIR/lib/tools/allow_learning.py" in json.dumps(claude)
    assert "git rev-parse --show-toplevel" in json.dumps(codex)
    assert al.ensure_hooks(course, "", apply=True) == "present"


def test_installing_leaves_an_unreadable_settings_file_alone(course):
    (course / ".claude").mkdir()
    (course / ".claude" / "settings.json").write_text("{not json")
    assert al.ensure_hooks(course, "", apply=True) == "added for Codex"
    assert (course / ".claude" / "settings.json").read_text() == "{not json"


def test_a_preview_writes_nothing(course):
    assert al.ensure_hooks(course, "", apply=False).startswith("would add")
    assert not (course / ".claude").exists() and not (course / ".codex").exists()


def _install_copy(course):
    (course / "lib" / "tools").mkdir(parents=True)
    shutil.copy(TOOLS / "allow_learning.py", course / "lib" / "tools")
    shutil.copytree(ROOT / "agent-packages", course / "agent-packages")
    al.ensure_hooks(course, "", apply=True)


@pytest.mark.parametrize("harness", ["claude", "codex"])
def test_the_installed_hook_command_offers_on_the_third_run(course, harness):
    """The way each harness runs it: its hook command, the event on stdin."""
    _install_copy(course)
    if harness == "codex":
        subprocess.run(["git", "init", "-q"], cwd=course, check=True)
        cmd = json.loads((course / ".codex" / "hooks.json").read_text())
    else:
        cmd = json.loads((course / ".claude" / "settings.json").read_text())
    command = cmd["hooks"]["PostToolUse"][0]["hooks"][0]["command"]
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(course)}
    event = json.dumps({"hook_event_name": "PostToolUse", "tool_name": "Bash",
                        "tool_input": {"command": RUN}, "cwd": str(course)})
    outs = [subprocess.run(command, shell=True, input=event, capture_output=True,
                           text=True, cwd=course, env=env, timeout=60) for _ in range(3)]
    assert all(o.returncode == 0 for o in outs)
    assert outs[0].stdout == "" and outs[1].stdout == ""
    ctx = json.loads(outs[2].stdout)["hookSpecificOutput"]
    assert ctx["hookEventName"] == "PostToolUse" and "--remember grader_fetch.py" in ctx["additionalContext"]


@pytest.mark.parametrize("stdin", ["not json", "[1]", json.dumps({"tool_name": "Read"})])
def test_the_hook_never_fails_or_speaks_on_odd_input(stdin):
    assert al.run_hook(stdin) == ""


def test_the_update_no_longer_offers_the_bundle():
    import _allow_rules as ar
    (line,) = ar.explain("offer", 67, "--allow-rules")
    assert "Ask the instructor" not in line and "Don't offer these as a bundle" in line


@pytest.mark.parametrize("tool", ["cb_init.py", "cb_flatten.py", "cb_update.py"])
def test_every_install_and_update_path_installs_the_hook(tool):
    assert "ensure_hooks(" in (TOOLS / tool).read_text(encoding="utf-8")


def test_the_module_needs_only_the_standard_library():
    src = (TOOLS / "allow_learning.py").read_text(encoding="utf-8")
    mods = {ln.split()[1] for ln in src.splitlines() if ln.startswith(("import ", "from "))}
    assert mods <= {"__future__", "argparse", "json", "re", "sys", "pathlib"}

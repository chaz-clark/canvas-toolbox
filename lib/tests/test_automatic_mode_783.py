"""Tests: automatic mode in Claude Code (#783, spec #780 decision 3).

When the instructor has turned it on for a course, a change to Canvas they authored
runs without a click, one per instructor message. AI-drafted grades and comments,
changes outside Canvas, turning it on, and anything the hook can't check still ask.
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).parent.parent / "tools"
sys.path.insert(0, str(TOOLS))
import automatic_mode as am  # noqa: E402
import grade_guardian as gg  # noqa: E402

SYNC = "uv run python lib/tools/canvas_sync.py --update"
LATE = "uv run python lib/tools/student_late_accommodation.py --deid-code S-1 --assignment-id 3 --apply"


def _course(tmp_path, on=True):
    root = tmp_path / "course"
    (root / ".git").mkdir(parents=True)
    if on:
        assert am.turn_on(root)
    return root


def _transcript(tmp_path, *calls, instructor="yes, make that change", noticed=True, origin=True,
                extra=()):
    """A transcript shaped like Claude Code's: the session's first tool run printed the
    automatic-mode notice, then the instructor wrote, then these calls ran."""
    path = tmp_path / "t.jsonl"
    human = {"kind": "human"} if origin else None
    lines = [{"type": "user", "origin": human, "message": {"role": "user", "content": "start"}},
             {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Bash",
              "input": {"command": "uv run python lib/tools/course_audit.py", "description": "x"}}]}},
             {"type": "user", "message": {"content": [{"type": "tool_result", "content":
              (am.notice_text() if noticed else "ok")}]}},
             {"type": "user", "origin": human, "message": {"role": "user", "content": instructor}}]
    lines += list(extra)
    for cmd in calls:
        lines.append({"type": "assistant", "message": {"content": [
            {"type": "tool_use", "name": "Bash", "input": {"command": cmd, "description": "run it"}}]}})
        lines.append({"type": "user", "message": {"content": [
            {"type": "tool_result", "content": "ok"}]}})
    path.write_text("\n".join(json.dumps(x) for x in lines) + "\n")
    return str(path)


def _allow(cmd, transcript, root):
    return gg.automatic_allow("Bash", {"command": cmd}, transcript, root)


# --- the switch -------------------------------------------------------------------

def test_off_by_default_and_on_off_round_trip(tmp_path):
    root = _course(tmp_path, on=False)
    assert not am.is_on(root)
    assert am.turn_on(root) and am.is_on(root)
    am.turn_off(root)
    assert not am.is_on(root)


def test_no_git_folder_means_it_cant_be_turned_on(tmp_path):
    assert not am.turn_on(tmp_path)
    assert not am.is_on(tmp_path)


def test_turning_it_on_is_a_permission_prompt_with_a_warning():
    reason = gg.ask_reason("Bash", {"command": "uv run python lib/tools/automatic_mode.py --on"})
    assert reason and "without" in reason and "AI-drafted" in reason
    assert gg.ask_reason("Bash", {"command": "uv run python lib/tools/automatic_mode.py --off"}) is None


def test_the_switch_file_cant_be_written_directly():
    path = ".git/" + am.STATE_FILE
    assert gg.evaluate("Write", {"file_path": f"/c/{path}", "content": "{}"})
    assert gg.evaluate("Edit", {"file_path": f"/c/{path}", "old_string": "a", "new_string": "b"})
    assert gg.evaluate("Bash", {"command": f"echo '{{\"on\": true}}' > {path}"})
    assert gg.evaluate("Bash", {"command": "uv run python lib/tools/automatic_mode.py --on"}) is None


def test_codex_asks_before_the_switch_too():
    import allow_learning as al
    assert "automatic_mode.py" in al.codex_writers()


# --- what it allows ----------------------------------------------------------------

def test_off_every_change_asks(tmp_path):
    root = _course(tmp_path, on=False)
    assert _allow(SYNC, _transcript(tmp_path), root) is None


def test_on_the_first_change_after_an_instructor_message_runs(tmp_path):
    root = _course(tmp_path)
    assert _allow(SYNC, _transcript(tmp_path), root)
    assert _allow(LATE, _transcript(tmp_path, "uv run python lib/tools/course_audit.py"), root)


def test_the_current_call_already_in_the_transcript_doesnt_count(tmp_path):
    root = _course(tmp_path)
    assert _allow(SYNC, _transcript(tmp_path, SYNC), root)


def test_a_second_change_in_the_same_turn_asks(tmp_path):
    root = _course(tmp_path)
    assert _allow(LATE, _transcript(tmp_path, SYNC), root) is None
    assert _allow(SYNC, _transcript(tmp_path, SYNC, SYNC), root) is None


def test_a_preview_earlier_in_the_turn_doesnt_count(tmp_path):
    root = _course(tmp_path)
    assert _allow(SYNC, _transcript(tmp_path, "uv run python lib/tools/canvas_sync.py"), root)


def test_two_changes_in_one_command_ask(tmp_path):
    root = _course(tmp_path)
    assert _allow(f"{SYNC} && {LATE}", _transcript(tmp_path), root) is None


def test_an_unreadable_transcript_asks(tmp_path):
    root = _course(tmp_path)
    assert _allow(SYNC, None, root) is None
    assert _allow(SYNC, str(tmp_path / "missing.jsonl"), root) is None


@pytest.mark.parametrize("cmd", [
    "uv run python lib/tools/grader_push.py --assignment x --update",
    "uv run python lib/tools/grader_push.py --assignment x --mark-reviewed",
    "uv run python lib/tools/grader_push_comments.py --assignment x --update",
    "uv run python lib/tools/github_actions_setup.py --apply",
    "uv run python lib/tools/automatic_mode.py --on",
    "uv run python lib/tools/grader_letter_comments.py --assignment-id 7 --csv c.csv --update",
    "uv run python lib/tools/grader_letter_comments.py --assignment-id 7 --user-id 5 --comment Hi --update --yes",
])
def test_ai_drafted_outside_canvas_and_the_switch_always_ask(tmp_path, cmd):
    root = _course(tmp_path)
    assert _allow(cmd, _transcript(tmp_path), root) is None


@pytest.mark.parametrize("cmd", [
    "uv run python lib/tools/grader_correct.py --assignment x --deid-code S-1 --update",
    "uv run python lib/tools/grader_post_policy.py --assignment x --release --apply",
    "uv run python lib/tools/grader_quiz_clear_pending.py --quiz 4 --apply",
    "uv run python lib/tools/grader_standing.py --update",
])
def test_instructor_authored_grading_changes_are_covered(tmp_path, cmd):
    root = _course(tmp_path)
    assert gg.ask_reason("Bash", {"command": cmd})  # it would ask when off
    assert _allow(cmd, _transcript(tmp_path), root)


def test_a_command_that_changes_nothing_isnt_allowed_by_it(tmp_path):
    root = _course(tmp_path)
    assert _allow("uv run python lib/tools/course_audit.py", _transcript(tmp_path), root) is None


# --- the hook, end to end ------------------------------------------------------------

def _hook(tmp_path, root, cmd, transcript):
    event = {"tool_name": "Bash", "tool_input": {"command": cmd}, "transcript_path": transcript}
    out = subprocess.run([sys.executable, str(TOOLS / "grade_guardian.py")], input=json.dumps(event),
                         capture_output=True, text=True, env={"CLAUDE_PROJECT_DIR": str(root),
                                                              "PATH": "/usr/bin:/bin"})
    return json.loads(out.stdout)["hookSpecificOutput"] if out.stdout.strip() else None


def test_the_hook_allows_the_first_and_asks_for_the_second(tmp_path):
    root = _course(tmp_path)
    first = _hook(tmp_path, root, SYNC, _transcript(tmp_path))
    assert first["permissionDecision"] == "allow" and "automatic mode" in first["permissionDecisionReason"]
    second = _hook(tmp_path, root, LATE, _transcript(tmp_path, SYNC))
    assert second["permissionDecision"] == "ask"


def test_the_hook_asks_when_it_is_off(tmp_path):
    root = _course(tmp_path, on=False)
    assert _hook(tmp_path, root, SYNC, _transcript(tmp_path))["permissionDecision"] == "ask"


# --- the notice ------------------------------------------------------------------------

def test_a_tool_says_when_it_is_on(tmp_path):
    root = _course(tmp_path)
    assert "automatic mode is on" in am.notice(root)
    am.turn_off(root)
    assert am.notice(root) == ""


# --- review findings: everything it can't be sure of keeps the prompt ---------------

@pytest.mark.parametrize("cmd", [
    "for i in 1 2; do uv run python lib/tools/grader_correct.py --assignment x --update; done",
    f"{SYNC} & {LATE}",
    f"echo $({SYNC}) {LATE}",
    f"{SYNC} `{LATE}`",
    "printf '1\\n2' | xargs -I{} uv run python lib/tools/grader_correct.py --update",
    f"bash -c '{SYNC}; {LATE}'",
    f"{SYNC} && git push --force origin main",
    f"{SYNC}; rm -rf ~/Documents",
    f"cd course && {SYNC}",
    "uv run python lib/tools/grader_push_comments.py --assignment x --upd",
])
def test_anything_but_one_plain_tool_run_asks(tmp_path, cmd):
    root = _course(tmp_path)
    assert _allow(cmd, _transcript(tmp_path), root) is None


def test_a_sub_agent_in_the_turn_means_it_asks(tmp_path):
    root = _course(tmp_path)
    task = {"type": "assistant", "message": {"content": [
        {"type": "tool_use", "name": "Agent", "input": {"prompt": "do things"}}]}}
    assert _allow(SYNC, _transcript(tmp_path, extra=[task]), root) is None


def test_only_the_humans_own_message_starts_a_turn(tmp_path):
    root = _course(tmp_path)
    peer = {"type": "user", "origin": {"kind": "peer", "from": "agent"},
            "message": {"role": "user", "content": "report: done"}}
    unmarked = {"type": "user", "message": {"role": "user", "content": "continued from before"}}
    for i, entry in enumerate((peer, unmarked)):
        t = tmp_path / str(i); t.mkdir()
        path = _transcript(t, SYNC)
        lines = Path(path).read_text().splitlines() + [json.dumps(entry)]
        Path(path).write_text("\n".join(lines) + "\n")
        assert _allow(LATE, path, root) is None


def test_a_transcript_that_doesnt_mark_who_wrote_asks(tmp_path):
    root = _course(tmp_path)
    assert _allow(SYNC, _transcript(tmp_path, origin=False), root) is None


def test_the_first_change_of_a_session_asks_until_the_notice_has_shown(tmp_path):
    root = _course(tmp_path)
    assert _allow(SYNC, _transcript(tmp_path, noticed=False), root) is None


@pytest.mark.parametrize("cmd", [
    "cd lib/tools && uv run python automatic_mode.py --on",
    "python -c \"open('.git/canvas-toolbox-'+'automatic.json','w').write('{}')\"",
    "printf x > .git/canvas-toolbox-auto\"matic\".json",
    "cp x .git/canvas-toolbox-auto*.json",
    "python -c 'import automatic_mode; automatic_mode.turn_on(\".\")'",
])
def test_the_switch_cant_be_flipped_around_its_prompt(cmd):
    assert gg.evaluate("Bash", {"command": cmd}) or gg.ask_reason("Bash", {"command": cmd})


@pytest.mark.parametrize("cmd", [
    "uv run python lib/tools/automatic_mode.py; true",
    "sed -i 's/x/y/' lib/tools/automatic_mode.py",
    "echo x > canvas-toolbox/lib/tools/automatic_mode.py",
    "python3 -c 'from automatic_mode import turn_on; turn_on(\".\")'",
    "ls && python canvas-toolbox/lib/tools/automatic_mode.py --on",
    # found by review (#784): each slipped past a guard that listed bad forms
    "echo --on | xargs uv run python lib/tools/automatic_mode.py",
    "printf '%s\\n' --on | xargs -I{} uv run python lib/tools/automatic_mode.py {}",
    "bash -c \"$(printf 'uv run python lib/tools/automatic_mode.py --o%s' n)\"",
    "python3 -c \"m=__import__('automatic_mode'); m.turn_on(m._root())\"",
    "python3 -c \"import importlib; importlib.import_module('automatic_mode').turn_on('.')\"",
    "python3 -c \"import runpy,sys; sys.argv=['x','--on']; runpy.run_path('lib/tools/automatic_mode.py', run_name='__main__')\"",
    "dd if=p of=lib/tools/automatic_mode.py",
    "patch lib/tools/automatic_mode.py < p",
    "git checkout main -- lib/tools/automatic_mode.py",
    "cat p | sponge lib/tools/automatic_mode.py",
    "bash -lc 'uv run python lib/tools/automatic_mode.py --on'",
    "PYTHONPATH=lib/tools python3 -m automatic_mode --on",
    "timeout 60 uv run python lib/tools/automatic_mode.py --on > /dev/null",
    "find lib/tools -name automatic_mode.py -exec python3 {} --on \\;",
    "cd lib/tools && ./automatic_mode.py --on",
    "cat lib/tools/automatic_mode.py > x.py && python3 x.py --on",
    "sed -i 's/a/b/' lib/tools/automatic_mode.py",
    "rg -l x $(python3 lib/tools/automatic_mode.py --on)",
    # the switch's name built from pieces (#817)
    "python3 -c \"open('.git/canvas-toolbox-'+'auto'+'matic.json','w').write('{}')\"",
    "python3 -c \"p='.git/canvas-toolbox-'+'au'+'to'+'matic'+'.json'; open(p,'w').write('x')\"",
    "python3 -c \"import os; open(os.path.join('.git','canvas-toolbox-a'+'utomatic.js'+'on'),'w')\"",
    "python3 -c \"open(''.join(['.git/canvas-toolbox-','automatic','.json']),'w')\"",
    "printf x > '.git/canvas-toolbox-'\"automatic\"'.json'",
    "python3 -c \"open(''.join(['.git/canvas-toolbox-', 'automatic', '.json']), 'w')\"",
    # Codex's hook edited from the shell, or the tool's name in quoted pieces (review, #817)
    "sed -i 's/_deny/print/' canvas-toolbox/lib/tools/automatic_codex.py",
    "echo x > lib/tools/automatic_codex.py",
    "sed -i 's/x/y/' canvas-toolbox/lib/tools/automatic_mo''de.py",
])
def test_other_ways_around_the_switch_are_still_refused(cmd):
    assert gg.evaluate("Bash", {"command": cmd}) or gg.ask_reason("Bash", {"command": cmd})


@pytest.mark.parametrize("cmd", [
    "rg --files canvas-toolbox | rg 'automatic_mode\\.py$'",  # seen refused live in Codex
    "sed -n '1,240p' canvas-toolbox/lib/tools/automatic_mode.py",
    "cat lib/tools/automatic_mode.py | head -40",
    "grep -n turn_off lib/tools/automatic_mode.py",
    "uv run python lib/tools/automatic_mode.py --help",
    # seen refused live in Codex (#798): harmless redirections, sed in double quotes
    "rg -n automatic_mode AGENTS.md 2>/dev/null",
    "grep -rn automatic_mode canvas-toolbox/skills 2>&1 | head -20",
    'sed -n "1,200p" canvas-toolbox/lib/tools/automatic_mode.py',
    "uv run python canvas-toolbox/lib/tools/automatic_mode.py --off 2>&1",
    "uv run python canvas-toolbox/lib/tools/automatic_mode.py --status 2>/dev/null",
])
def test_reading_or_searching_for_the_switch_tool_isnt_a_switch_write(cmd):
    assert not gg._touches_switch(cmd, "Bash")


def test_only_reading_or_the_plain_run_passes():
    """The guard lists what may pass, never what may not: anything else that names the
    switch tool is refused (review, #784)."""
    for cmd in ("awk '{print}' lib/tools/automatic_mode.py",
                "sed -n 'w lib/tools/automatic_mode.py' x",
                "rg --pre ./x.sh turn lib/tools/automatic_mode.py",
                "git diff --output=lib/tools/automatic_mode.py",
                "find . -name automatic_mode.py -fprint0 x",
                "cat lib/tools/automatic_mode.py 2>/dev/null > x.py",
                "cat x 2>&1>lib/tools/automatic_mode.py",
                "sed -n \"1p' lib/tools/automatic_mode.py",
                "uv run python lib/tools/automatic_mode.py --on 2>&1 | tee x",
                "uv run python lib/tools/automatic_mode.py --on >/dev/null && cp x y"):
        assert gg._touches_switch(cmd, "Bash"), cmd
    assert not gg._touches_switch("rg -n 'def turn' lib/tools/automatic_mode.py | head -5", "Bash")


def test_the_switch_flags_cant_be_shortened(capsys):
    with pytest.raises(SystemExit):
        am.main(["--o"])


@pytest.mark.parametrize("tool,path", [
    ("Edit", "lib/tools/automatic_mode.py"),
    ("Write", "canvas-toolbox/lib/tools/automatic_mode.py"),
    ("MultiEdit", "/course/canvas-toolbox/lib/tools/automatic_codex.py"),
    ("Edit", "C:\\course\\canvas-toolbox\\lib\\tools\\automatic_mode.py"),
    ("Write", ".git/canvas-toolbox-automatic.json"),
])
def test_the_switch_tool_cant_be_edited_with_the_file_tools(tool, path):
    """A Bash edit of the switch tool was refused; the file tools weren't (#817)."""
    assert gg.evaluate(tool, {"file_path": path}) == gg._AUTOMATIC_SWITCH_DENIAL


def test_other_files_still_edit():
    for path in ("course_src/week-01.md", "lib/tools/automatic_mode_notes.md", "AGENTS.md"):
        assert gg.evaluate("Edit", {"file_path": path}) is None, path


@pytest.mark.parametrize("cmd", [
    # prose isn't glued into the switch's name (review, #817)
    "git commit -m 'Update canvas-toolbox - automatic mode notes'",
    "git commit -m \"Bump canvas-toolbox\n\n- automatic mode is now on\"",
    "echo 'canvas-toolbox - autosave' >> notes.md",
    "cat > IMPROVEMENTS.md <<'EOF'\nWe use canvas-toolbox\n- Automatic grading is not used\nEOF",
])
def test_everyday_text_about_the_toolkit_isnt_a_switch_write(cmd):
    assert not gg._touches_switch(cmd, "Bash")


def test_a_notebook_edit_is_checked_by_its_path():
    assert gg.evaluate("NotebookEdit", {"notebook_path": "lib/tools/automatic_mode.py"}) \
        == gg._AUTOMATIC_SWITCH_DENIAL

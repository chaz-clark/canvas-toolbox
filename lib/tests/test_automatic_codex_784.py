"""Tests: automatic mode in Codex (#784, spec #780 decision 3, Codex half).

Codex hooks can't ask, only deny. So when automatic mode is on, the course's Codex
rules stop asking for the changes it covers, and a hook allows one change to Canvas
per instructor message: it notes the instructor's turn when they send a message and
denies a second change in that turn, a change in any other turn, and a change it can't
place. Codex reads its rules only when it starts, so after automatic mode is turned off
the hook blocks changes until Codex restarts and asks again.
"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).parent.parent / "tools"
sys.path.insert(0, str(TOOLS))
import allow_learning as al  # noqa: E402
import automatic_codex as ac  # noqa: E402
import automatic_mode as am  # noqa: E402

SYNC = "uv run python lib/tools/canvas_sync.py --update"
LATE = "uv run python lib/tools/student_late_accommodation.py --deid-code S-1 --assignment-id 3 --apply"
PREVIEW = "uv run python lib/tools/canvas_sync.py --dry-run"


@pytest.fixture
def course(tmp_path):
    root = tmp_path / "course"
    (root / ".git").mkdir(parents=True)
    (root / ".codex").mkdir()
    # Approval requests go to the instructor, as the update sets it (#1049)
    (root / ".codex" / "config.toml").write_text('approvals_reviewer = "user"\n')
    return root


def _event(name, **kw):
    return {"hook_event_name": name, "session_id": "s1", "cwd": ".", **kw}


def _run(root, name, **kw):
    """The hook's stdout for one event, parsed when it's JSON."""
    out = ac.handle(_event(name, **kw), root)
    try:
        return json.loads(out) if out else None
    except ValueError:
        return out


def _bash(root, cmd, turn="t1"):
    return _run(root, "PreToolUse", tool_name="Bash", tool_input={"command": cmd}, turn_id=turn)


def _denied(out):
    return isinstance(out, dict) and out["hookSpecificOutput"]["permissionDecision"] == "deny"


def _live(root):
    """Codex runs the hook here: the course's hooks name it, and it has run since."""
    (root / ".codex" / "hooks.json").write_text('{"hooks": {"x": "automatic_codex.py"}}')
    _run(root, "SessionStart", source="startup")


def _on(root):
    assert am.turn_on(root)
    _live(root)
    _run(root, "UserPromptSubmit", turn_id="t1", prompt="yes, do it")


# --- the rules -----------------------------------------------------------------------

def _rules(course, decision):
    path = course / al.CODEX_ASKS
    text = path.read_text() if path.is_file() else ""
    return [ln for ln in text.splitlines() if f'decision = "{decision}"' in ln]


def _asks(course, tool):
    return any(f"lib/tools/{tool}" in ln for ln in _rules(course, "prompt"))


def _allows(course, tool):
    return any(f"lib/tools/{tool}" in ln for ln in _rules(course, "allow"))


def test_with_automatic_mode_on_the_covered_tools_stop_asking_and_the_rest_keep_asking(course):
    al.ensure_codex_asks(course, apply=True)
    assert _asks(course, "canvas_sync.py")
    am.turn_on(course)
    _live(course)
    al.ensure_codex_asks(course, apply=True)
    text = (course / al.CODEX_ASKS).read_text()
    assert not _asks(course, "canvas_sync.py") and not _asks(course, "student_late_accommodation.py")
    # Allowed, not left out: an allow rule runs it outside Codex's sandbox, where the
    # toolkit can reach its package cache and Canvas (found live on a sandbox course).
    assert _allows(course, "canvas_sync.py") and _allows(course, "student_late_accommodation.py")
    for kept in ("grader_push.py", "grader_push_comments.py", "grader_letter_comments.py", "github_actions_setup.py"):
        assert _asks(course, kept) and not _allows(course, kept)
    # Its switch: turning it on asks, turning it off doesn't (#1165)
    assert _asks(course, "automatic_mode.py") and _allows(course, "automatic_mode.py")
    assert all('"--on"' in ln for ln in _rules(course, "prompt") if "automatic_mode.py" in ln)
    assert not any('"--on"' in ln for ln in _rules(course, "allow") if "automatic_mode.py" in ln)
    assert "automatic mode is on" in text.lower()


def test_turning_it_on_and_off_rewrites_the_codex_rules_at_once(course, monkeypatch, capsys):
    monkeypatch.setattr(am, "_root", lambda: course)
    monkeypatch.setattr(am, "_toolkit_subdir", lambda: "")
    _live(course)
    assert am.main(["--on"]) == 0
    assert not _asks(course, "canvas_sync.py")
    assert "restart" in capsys.readouterr().out.lower()  # Codex reads its rules at start
    assert am.main(["--off"]) == 0
    assert _asks(course, "canvas_sync.py")


def test_a_course_without_codex_gets_no_rules_file_from_the_switch(tmp_path, monkeypatch):
    root = tmp_path / "course"; (root / ".git").mkdir(parents=True)
    monkeypatch.setattr(al, "uses_codex", lambda r: False)
    monkeypatch.setattr(am, "_root", lambda: root)
    monkeypatch.setattr(am, "_toolkit_subdir", lambda: "")
    assert am.main(["--on"]) == 0
    assert not (root / al.CODEX_ASKS).exists()


@pytest.mark.skipif(not shutil.which("codex"), reason="needs the codex CLI")
def test_codex_itself_reads_the_rules_that_way(course):  # Genchi Gembutsu: Codex's own parser
    am.turn_on(course)
    _live(course)
    rules = str(course / al.CODEX_ASKS)

    def decision(*cmd):
        return subprocess.run(["codex", "execpolicy", "check", "--rules", rules, "--", *cmd],
                              capture_output=True, text=True, timeout=60).stdout
    assert '"prompt"' not in decision(*SYNC.split())
    assert '"allow"' in decision(*SYNC.split())  # runs outside the sandbox, no prompt
    assert '"prompt"' in decision("uv", "run", "python", "lib/tools/grader_push.py", "--update")


# --- the hook --------------------------------------------------------------------------

def test_off_and_never_turned_off_the_hook_stays_out_of_the_way(course):
    _run(course, "SessionStart", source="startup")
    _run(course, "UserPromptSubmit", turn_id="t1", prompt="hi")
    assert _bash(course, SYNC) is None
    assert _bash(course, SYNC) is None


def test_the_first_change_of_the_instructors_turn_runs_and_a_second_is_denied(course):
    _on(course)
    assert _bash(course, SYNC) is None
    out = _bash(course, LATE)
    assert _denied(out)
    reason = out["hookSpecificOutput"]["permissionDecisionReason"]
    assert "yes" in reason and "plain words" in reason


def test_a_new_message_from_the_instructor_allows_the_next_change(course):
    _on(course)
    assert _bash(course, SYNC) is None
    _run(course, "UserPromptSubmit", turn_id="t2", prompt="yes, that one too")
    assert _bash(course, LATE, turn="t2") is None


def test_previews_and_other_commands_never_count(course):
    _on(course)
    assert _bash(course, PREVIEW) is None
    assert _bash(course, "ls grading") is None
    assert _bash(course, SYNC) is None


@pytest.mark.parametrize("turn", [None, "", "t-other"])
def test_a_change_outside_the_instructors_turn_is_denied(course, turn):
    _on(course)
    assert _denied(_bash(course, SYNC, turn=turn))  # a sub-agent's turn, or no turn id


def test_before_any_instructor_message_a_change_is_denied(course):
    am.turn_on(course)
    _live(course)
    assert _denied(_bash(course, SYNC))


@pytest.mark.parametrize("cmd", [
    f"{SYNC} && {LATE}",
    f"{SYNC}; rm -rf ~/Documents",
    f"for i in 1 2; do {SYNC}; done",
    f"echo $({SYNC})",
    f"bash -c '{SYNC}; {LATE}'",
    f"cd course && {SYNC}",
    f"{PREVIEW} && {SYNC}",
])
def test_anything_but_one_plain_tool_run_is_denied(course, cmd):
    _on(course)
    assert _denied(_bash(course, cmd))


def test_a_shell_wrapper_around_one_plain_run_is_read_through(course):
    _on(course)
    assert _bash(course, f"bash -lc '{SYNC}'") is None


def test_bug_report_prose_that_names_a_writer_is_not_a_canvas_change(course):
    _on(course)
    report = ('uv run python canvas-toolbox/lib/tools/cb_report_bug.py '
              '--title "bug: approval prompt" '
              '--body "Canvas sync command canvas-toolbox/lib/tools/canvas_sync.py --update was blocked"')
    assert _bash(course, report) is None
    assert _bash(course, SYNC) is None  # reporting the bug did not use the one-change pass


def test_a_change_that_still_asks_doesnt_use_up_the_turn(course):  # #784 review
    _on(course)
    assert _bash(course, "uv run python lib/tools/grader_push.py --assignment 5 --update") is None
    assert _bash(course, SYNC) is None  # the AI-drafted update asked the instructor itself
    assert _denied(_bash(course, LATE))


def test_after_turning_it_off_changes_are_blocked_until_codex_restarts(course):
    _on(course)
    am.turn_off(course)
    out = _bash(course, SYNC)
    assert _denied(out) and "restart" in out["hookSpecificOutput"]["permissionDecisionReason"].lower()
    assert _bash(course, PREVIEW) is None
    _run(course, "SessionStart", source="startup")  # Codex restarted: rules ask again
    assert _bash(course, SYNC) is None


def test_a_broken_state_file_with_automatic_mode_on_denies(course):
    _on(course)
    (course / ".git" / ac.STATE_FILE).write_text("{not json")
    assert _denied(_bash(course, SYNC))


def _context(course):
    return _run(course, "SessionStart", source="startup")["hookSpecificOutput"]["additionalContext"]


def test_session_start_tells_the_agent_when_it_is_on(course):
    assert "automatic mode is on" not in _context(course).lower()
    am.turn_on(course)
    assert "automatic mode is on" in _context(course).lower()


def test_session_start_says_to_run_the_toolkit_outside_the_sandbox(course):
    """Found live: an instructor-approved run of automatic_mode.py --off ran inside
    Codex's sandbox, where uv can't open its cache; it failed and the mode stayed on.
    Every session is told to ask for the toolkit's runs outside the sandbox up front."""
    for on in (False, True):
        if on:
            am.turn_on(course)
        text = _context(course)
        assert "outside the sandbox" in text and "escalat" in text and "uv" in text


def test_the_hook_entry_point_end_to_end(course, monkeypatch):
    _on(course)
    monkeypatch.setattr(ac, "_root", lambda: course)
    event = json.dumps(_event("PreToolUse", tool_name="Bash", tool_input={"command": SYNC},
                              turn_id="t1"))
    assert ac.run_hook(event) == ""
    assert _denied(json.loads(ac.run_hook(event)))
    assert _denied(json.loads(ac.run_hook("{not json")))  # on: what it can't read is denied
    am.turn_off(course)
    _run(course, "SessionStart", source="startup")
    assert ac.run_hook("{not json") == ""


# --- installing --------------------------------------------------------------------------

def test_the_codex_hooks_are_installed_with_the_allow_learning_hook(course, monkeypatch):
    monkeypatch.setattr(al, "uses_codex", lambda root: True)
    al.ensure_hooks(course, "", apply=True)
    hooks = json.loads((course / ".codex" / "hooks.json").read_text())["hooks"]
    for event in ("SessionStart", "UserPromptSubmit", "PreToolUse"):
        assert any("automatic_codex.py" in h["command"]
                   for e in hooks[event] for h in e["hooks"]), event
    (pre,) = [e for e in hooks["PreToolUse"] if "automatic_codex.py" in json.dumps(e)]
    assert pre["matcher"] == "Bash|apply_patch"
    claude = json.loads((course / ".claude" / "settings.json").read_text())
    assert "automatic_codex.py" not in json.dumps(claude)
    assert al.ensure_hooks(course, "", apply=True) == "present"


def test_an_older_course_gets_the_new_codex_hooks_on_its_next_update(course, monkeypatch):
    monkeypatch.setattr(al, "uses_codex", lambda root: True)
    al.ensure_hooks(course, "", apply=True)
    path = course / ".codex" / "hooks.json"
    data = json.loads(path.read_text())
    for event in ("SessionStart", "UserPromptSubmit", "PreToolUse"):
        data["hooks"].pop(event)
    path.write_text(json.dumps(data))
    assert al.ensure_hooks(course, "", apply=True) == "added for Codex"


@pytest.mark.parametrize("tool,given", [
    ("Bash", {"command": "echo '{\"on\": true}' > .git/canvas-toolbox-automatic.json"}),
    ("Bash", {"command": "echo '{}' > .git/canvas-toolbox-automatic-codex.json"}),
    ("Bash", {"command": "python -c 'import automatic_mode; automatic_mode.turn_on(\".\")'"}),
    ("apply_patch", {"command": "*** Add File: .git/canvas-toolbox-automatic.json\n+{}"}),
    # the switch tool or this hook edited by a patch (#817)
    ("apply_patch", {"command": "*** Begin Patch\n*** Update File: canvas-toolbox/lib/tools/"
                                "automatic_mode.py\n@@\n-x\n+y\n*** End Patch"}),
    ("apply_patch", {"command": "*** Begin Patch\n*** Update File: lib/tools/automatic_codex.py"
                                "\n@@\n-x\n+y\n*** End Patch"}),
    ("apply_patch", {"command": "*** Begin Patch\n*** Update File: notes.md\n*** Move to: "
                                "lib/tools/automatic_mode.py\n*** End Patch"}),
    ("Bash", {"command": "python3 -c \"open('.git/canvas-toolbox-'+'auto'+'matic.json','w')"
                         ".write('{}')\""}),
    # headers Codex reads though they're padded or end in \r (review, #817)
    ("apply_patch", {"command": "*** Begin Patch\r\n*** Update File: lib/tools/automatic_mode.py"
                                "\r\n@@\r\n-x\r\n+y\r\n*** End Patch\r\n"}),
    ("apply_patch", {"command": "*** Begin Patch\n  *** Update File: lib/tools/automatic_mode.py"
                                "\t\n*** End Patch"}),
    ("Bash", {"command": "sed -i 's/_deny/print/' canvas-toolbox/lib/tools/automatic_codex.py"}),
])
def test_codex_cant_flip_the_switch_or_forge_a_turn(course, tool, given):
    """Codex has no grade_guardian, so this hook refuses those writes itself, on or off."""
    out = _run(course, "PreToolUse", tool_name=tool, tool_input=given, turn_id="t1")
    assert _denied(out)


def test_a_patch_that_only_mentions_the_switch_tool_passes(course):
    """A course's notes may say "automatic_mode.py --on"; editing them isn't a switch write."""
    patch = ("*** Begin Patch\n*** Update File: AGENTS.md\n@@\n run `automatic_mode.py --on`\n"
             "-old\n+new\n*** End Patch")
    out = _run(course, "PreToolUse", tool_name="apply_patch", tool_input={"command": patch},
               turn_id="t1")
    assert not _denied(out)


def test_a_patch_to_notes_about_the_toolkit_passes(course):
    patch = ("*** Begin Patch\n*** Update File: IMPROVEMENTS.md\n@@\n We use canvas-toolbox\n"
             " - Automatic mode: off\n-old\n+new\n*** End Patch")
    out = _run(course, "PreToolUse", tool_name="apply_patch", tool_input={"command": patch},
               turn_id="t1")
    assert not _denied(out)


def test_the_switch_itself_still_runs_through_its_prompt(course):
    assert _bash(course, "uv run python lib/tools/automatic_mode.py --on") is None


# --- review findings -------------------------------------------------------------------

def test_until_codex_runs_the_hook_the_rules_keep_asking(course):
    """Turning it on before the hook is installed or trusted must not open the door."""
    am.turn_on(course)
    al.ensure_codex_asks(course, apply=True)
    assert _asks(course, "canvas_sync.py")  # no hook in hooks.json
    (course / ".codex" / "hooks.json").write_text('{"hooks": {"x": "automatic_codex.py"}}')
    al.ensure_codex_asks(course, apply=True)
    assert _asks(course, "canvas_sync.py")  # named, never run


def test_a_changed_hooks_file_waits_for_the_hook_to_run_again(course):
    import os
    am.turn_on(course)
    _live(course)
    assert not _asks(course, "canvas_sync.py")
    hooks = course / ".codex" / "hooks.json"
    later = ac._load(course)["hook_seen"] + 5
    os.utime(hooks, (later, later))  # the update changed the hooks: trust them again
    al.ensure_codex_asks(course, apply=True)
    assert _asks(course, "canvas_sync.py")


def test_side_by_side_checks_allow_only_one_change(course):
    from concurrent.futures import ThreadPoolExecutor
    _on(course)
    with ThreadPoolExecutor(8) as pool:
        outs = list(pool.map(lambda _: _bash(course, SYNC), range(8)))
    assert sum(o is None for o in outs) == 1


def test_off_a_broken_notes_file_or_reading_a_tools_code_never_blocks(course):
    (course / ".git" / ac.STATE_FILE).write_text("{not js")
    assert _bash(course, SYNC) is None
    assert _bash(course, "sed -n 1,5p lib/tools/canvas_sync.py") is None
    _on(course)
    am.turn_off(course)
    assert _bash(course, "sed -n 1,5p lib/tools/canvas_sync.py") is None
    assert _bash(course, "grep -n update lib/tools/canvas_sync.py | head") is None


def test_on_reading_a_tools_code_is_fine_but_running_it_in_a_chain_is_not(course):
    _on(course)
    assert _bash(course, "grep -n update lib/tools/canvas_sync.py | head") is None
    assert _denied(_bash(course, "cd x && python lib/tools/canvas_sync.py --dry-run"))


def test_a_sub_agent_is_denied_and_never_starts_the_instructors_turn(course):
    _on(course)
    out = _run(course, "PreToolUse", tool_name="Bash", tool_input={"command": SYNC},
               turn_id="t1", agent_id="a1", agent_type="worker")
    assert _denied(out)
    _run(course, "UserPromptSubmit", turn_id="t9", prompt="task", agent_id="a1")
    assert _denied(_bash(course, SYNC, turn="t9"))


def test_a_copy_made_while_on_stops_before_changing_canvas(course, capsys):
    """A TA's clone: the rules left out the covered tools, but the switch is off here."""
    am.turn_on(course)
    _live(course)
    (course / ".git" / am.STATE_FILE).unlink()  # the switch never travels with a copy
    assert am.stale_codex_rules(course)
    with pytest.raises(SystemExit):
        am.refuse_if_stale(course, ["lib/tools/canvas_sync.py", "--update"])
    assert _asks(course, "canvas_sync.py")  # put right
    assert not am.stale_codex_rules(course)
    am.refuse_if_stale(course, ["lib/tools/canvas_sync.py", "--update"])  # now it just runs


def test_a_stale_copy_lets_a_preview_run_while_putting_the_rules_right(course):
    am.turn_on(course)
    _live(course)
    (course / ".git" / am.STATE_FILE).unlink()
    am.refuse_if_stale(course, ["lib/tools/canvas_sync.py", "--dry-run"])
    assert not am.stale_codex_rules(course)


# --- the pass: no change unless the hook allowed it (review, #784) ---------------------
# With allow rules, a covered tool runs outside Codex's sandbox without asking. If the
# hook isn't running (untrusted later, its file moved, no Python), nothing would limit
# it. So each allowed change leaves a one-use pass, and the tool itself refuses a change
# from Codex without one: if the hook doesn't run, nothing reaches Canvas.

CODEX_ENV = {"CODEX_THREAD_ID": "th1", "CODEX_TOOL_CALL_ID": "call-1"}
SYNC_ARGV = ["lib/tools/canvas_sync.py", "--update"]


def _refused(course, argv=SYNC_ARGV, env=CODEX_ENV):
    try:
        am.refuse_without_codex_pass(course, argv, env)
    except SystemExit as e:
        return e.code == 2
    return False


def test_an_allowed_change_leaves_a_pass_the_tool_uses_once(course):
    _on(course)
    assert _bash_call(course, SYNC, call="call-1") is None
    assert not _refused(course)          # the pass is there: the change goes ahead
    assert _refused(course)              # used up: a second run is refused


def test_without_the_hook_a_change_from_codex_is_refused(course):
    _on(course)                          # allow rules in place, but the hook never ran for it
    assert _refused(course)


def test_a_pass_is_for_one_invocation_and_doesnt_keep(course, monkeypatch):
    _on(course)
    _bash_call(course, SYNC, call="call-1")
    # Codex does not expose a stable tool call id to the child process environment.
    # The pass is bound to the exact tool arguments and consumed exactly once.
    assert not _refused(course, env={**CODEX_ENV, "CODEX_TOOL_CALL_ID": "call-2"})
    _bash_call(course, SYNC, call="call-1")
    assert _refused(course, [*SYNC_ARGV, "--course-id", "different"])
    _bash_call(course, SYNC, call="call-1")
    assert _refused(course, ["lib/tools/student_late_accommodation.py", "--apply"])
    _bash_call(course, SYNC, call="call-1", turn="t2")
    import time
    later = time.time() + am.PASS_SECONDS + 1
    monkeypatch.setattr(am.time, "time", lambda: later)
    assert _refused(course)


def test_no_pass_needed_outside_codex_for_previews_or_with_it_off(course):
    assert not _refused(course)          # automatic mode off: Codex's prompt asks instead
    _on(course)
    assert not _refused(course, env={})  # not run by Codex (Claude Code has its own guard)
    assert not _refused(course, ["lib/tools/canvas_sync.py", "--status"])  # a preview


def _bash_call(root, cmd, call, turn="t1"):
    if turn != "t1":
        _run(root, "UserPromptSubmit", turn_id=turn, prompt="yes")
    return _run(root, "PreToolUse", tool_name="Bash", tool_input={"command": cmd},
                turn_id=turn, tool_use_id=call)


def test_a_pass_does_not_allow_a_different_course_switch(course):
    _on(course)
    command = "CB_COURSE_SWITCH=123 uv run python lib/tools/canvas_sync.py --update"
    _bash_call(course, command, call="call-1")
    assert _refused(course, env={**CODEX_ENV, "CB_COURSE_SWITCH": "456"})


def test_a_pass_without_course_switch_rejects_a_scoped_retry(course):
    _on(course)
    _bash_call(course, SYNC, call="call-1")
    assert _refused(course, env={**CODEX_ENV, "CB_COURSE_SWITCH": "456"})


def test_every_covered_tool_runs_the_startup_check_that_wants_the_pass():
    """The pass is checked in the settings loader every tool runs at start; a covered tool
    that skipped it would change Canvas from Codex with no limit."""
    tools = Path(__file__).resolve().parents[1] / "tools"
    via = ("load_env", "_env_loader", "new_quiz_crud_probe")  # the probe loads it on import
    for tool in sorted(al.automatic_covered()):
        assert any(v in (tools / tool).read_text(encoding="utf-8") for v in via), tool


def test_a_session_from_before_own_comments_always_asked_has_to_restart(course):
    """#1175: its rules would still let them through without the click."""
    import os
    import time
    own = "uv run python lib/tools/grader_letter_comments.py --assignment-id 7 --user-id 5 --comment Hi"
    _on(course)
    al.ensure_codex_asks(course, apply=True)
    rules = course / al.CODEX_ASKS
    os.utime(rules, (time.time() + 60, time.time() + 60))  # rewritten after this session started
    assert _denied(_bash(course, f"{own} --update --yes"))
    assert not _denied(_bash(course, own))  # a preview changes nothing
    os.utime(rules, (time.time() - 60, time.time() - 60))
    assert not _denied(_bash(course, f"{own} --update --yes"))  # the rule asks the instructor

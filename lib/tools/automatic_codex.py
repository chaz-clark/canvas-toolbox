#!/usr/bin/env python3
"""automatic_codex.py: automatic mode's one-change-per-message rule, in Codex (#784).

Codex hooks can deny a command but can't ask the instructor. So when automatic mode
is on, the course's Codex rules stop asking for the changes it covers (see
allow_learning.ensure_codex_asks), and this hook allows one change to Canvas per
instructor message:

- UserPromptSubmit: notes the turn the instructor's message started.
- PreToolUse (Bash): a command that changes Canvas runs only if it is one plain run
  of one tool, in the instructor's latest turn, and the first change of that turn.
  Anything else is denied, with a reason telling the agent to describe the change in
  plain words and wait for the instructor's yes. A sub-agent's turn, a missing turn
  id, or a state file it can't read: denied.
- SessionStart: tells the agent automatic mode is on, and notes when the session
  started. Codex reads its rules only when it starts, so after automatic mode is
  turned off, a session older than that is denied changes until Codex restarts and
  asks again.

With automatic mode off (and not turned off during this session) the hook decides
nothing: the rules make every change ask. Codex runs this from .codex/hooks.json,
installed by the toolkit's update next to the allow-learning hook. Standard library
only. Decision record: docs/architecture/adr-002-automatic-mode.md.
"""
from __future__ import annotations

import json
import shlex
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import automatic_mode  # noqa: E402
import grade_guardian as gg  # noqa: E402

STATE_FILE = "canvas-toolbox-automatic-codex.json"
_KEEP_SESSIONS = 50
_WRITERS = set(gg.CANVAS_WRITERS) | set(gg.OUTSIDE_WRITERS) | {"grader_push.py"}


def _path(root: Path) -> Path:
    return Path(root, ".git", STATE_FILE)


def _load(root: Path) -> dict:
    """The hook's notes. A missing file is empty; a broken one raises (caller denies)."""
    path = _path(root)
    if not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("not a JSON object")
    return data


def _save(root: Path, data: dict) -> None:
    if Path(root, ".git").is_dir():
        _path(root).write_text(json.dumps(data) + "\n", encoding="utf-8")


def note_turned_off(root: Path) -> None:
    """automatic_mode --off calls this: sessions started before now keep Codex rules
    that don't ask, so the hook blocks their changes until Codex restarts."""
    try:
        data = _load(root)
    except (OSError, ValueError):
        data = {}
    data["off_at"] = time.time()
    _save(root, data)


def _deny(reason: str) -> str:
    return json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                              "permissionDecision": "deny",
                                              "permissionDecisionReason": reason}})


_ASK_FIRST = ("Tell the instructor in plain words what this will change in Canvas, then wait "
              "for their plain yes in a new message before running it.")


def _unwrap(cmd: str) -> str:
    """`bash -lc '<one command>'` is how Codex may run a command: read through it."""
    try:
        words = shlex.split(cmd)
    except ValueError:
        return cmd
    if len(words) == 3 and words[0] in ("sh", "bash", "zsh") and words[1] in ("-c", "-lc"):
        return words[2]
    return cmd


def _mentions_writer(cmd: str) -> bool:
    return any(w in cmd for w in _WRITERS)


def _pre_tool(event: dict, root: Path) -> str:
    cmd = _unwrap(((event.get("tool_input") or {}).get("command") or "").strip())
    if not _mentions_writer(cmd):
        return ""
    on = automatic_mode.is_on(root)
    data = _load(root)
    changes = gg._single_tool_run(cmd) is None or gg._canvas_changes(cmd) > 0
    if not on:
        started = (data.get("sessions") or {}).get(event.get("session_id") or "")
        off_at = data.get("off_at")
        if off_at and changes and (not started or started < off_at):
            return _deny("Automatic mode was turned off after this Codex session started, and "
                         "Codex reads its rules only when it starts. Ask the instructor to "
                         "restart Codex so every change to Canvas asks again; nothing was run.")
        return ""
    if gg._single_tool_run(cmd) is None:
        return _deny("Automatic mode allows one plain run of one tool at a time: no other "
                     "commands, loops or substitutions alongside it. Run the tool on its own. "
                     + _ASK_FIRST)
    if gg._canvas_changes(cmd) == 0:
        return ""  # a preview changes nothing
    turn = event.get("turn_id") or ""
    if not turn or turn != data.get("human_turn"):
        return _deny("Automatic mode allows a change to Canvas only in reply to the "
                     "instructor's own message, and this one couldn't be matched to it. "
                     + _ASK_FIRST)
    if turn in (data.get("changed_turns") or []):
        return _deny("This would be a second change to Canvas since the instructor's last "
                     "message; automatic mode allows one. " + _ASK_FIRST)
    data["changed_turns"] = ((data.get("changed_turns") or []) + [turn])[-_KEEP_SESSIONS:]
    _save(root, data)
    return ""


def handle(event: dict, root: Path) -> str:
    """One hook event's output ("" for no decision)."""
    name = event.get("hook_event_name")
    if name == "PreToolUse":
        given = event.get("tool_input") or {}
        tool = event.get("tool_name") or ""
        text = given.get("command") if tool == "Bash" else json.dumps(given)
        if gg._touches_switch(str(text or ""), "Bash" if tool == "Bash" else "Write"):
            return _deny("The automatic-mode switch and its notes are changed only by "
                         "automatic_mode.py, on the instructor's request; nothing was run.")
        if tool != "Bash":
            return ""
        try:
            return _pre_tool(event, root)
        except Exception:  # noqa: BLE001 — when on, anything it can't check is denied
            if automatic_mode.is_on(root) or _mentions_writer(
                    str((event.get("tool_input") or {}).get("command") or "")):
                return _deny("The automatic-mode check couldn't run, so this change to Canvas "
                             "wasn't allowed. " + _ASK_FIRST)
            return ""
    try:
        data = _load(root)
    except (OSError, ValueError):
        data = {}
    if name == "UserPromptSubmit" and event.get("turn_id"):
        data["human_turn"] = event["turn_id"]
        _save(root, data)
        return ""
    if name == "SessionStart":
        sessions = dict(data.get("sessions") or {})
        sessions[event.get("session_id") or ""] = time.time()
        data["sessions"] = dict(list(sessions.items())[-_KEEP_SESSIONS:])
        _save(root, data)
        text = automatic_mode.notice(root)
        if text:
            return json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart",
                                                      "additionalContext": text}})
    return ""


def _root() -> Path:
    return automatic_mode._root()


def run_hook(stdin_text: str) -> str:
    root = _root()
    try:
        event = json.loads(stdin_text or "{}")
    except ValueError:
        event = None
    if not isinstance(event, dict):  # can't tell what it is: denied only while on
        return _deny("The automatic-mode check couldn't read this command. " + _ASK_FIRST) \
            if automatic_mode.is_on(root) else ""
    return handle(event, root)


if __name__ == "__main__":
    out = run_hook(sys.stdin.read())
    if out:
        print(out)

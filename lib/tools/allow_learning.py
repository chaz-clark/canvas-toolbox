#!/usr/bin/env python3
"""allow_learning.py: ask first, then one yes for every check that never changes Canvas
(#559, #1097).

A toolkit tool that never changes Canvas asks permission the first times. After the
instructor has allowed OFFER_AT such runs in a course, the agent is told to ask them,
once, in plain words, whether checks, refreshes and previews may run here without asking. The
yes covers all of them, later versions' included, and they can take it back by asking.

A run counts as allowed only when the instructor was asked and it then ran: a
PermissionRequest hook (both Claude Code and Codex fire it only when a prompt is
about to be shown) notes the command, and the PostToolUse hook counts it when it
completes. A run nobody was asked about (an existing rule, auto mode, a `cat` of
the file) isn't counted; a note left by a denied prompt expires. On a yes the rules
are added to this course folder only: Claude Code's `.claude/settings.json`, and
Codex's `.codex/rules/canvas-toolbox-checks.rules` when the course has a `.codex/`
folder. On a no, or no answer, it isn't offered again here.

Only the tools the recommended allow rules cover are included (package manifests:
`approval: none`, effect read or local_write; never the update tools,
sync_grading_protocol or printing). A tool that can change Canvas gets no rule: a refresh
is `canvas_refresh.py`, which can't change Canvas. Its plain previews, and the few other runs
that never change Canvas, are let through one by one, when a prompt is about to be shown
(_preview_flags.py, #1161, #1193); every other run asks.

The counts are kept in the course's `.git/` folder (never committed), and hold tool
names and numbers only, no student data. Standard library only: this runs as a hook
after every shell command, in course folders whose Python may lack pyyaml.

USAGE
  (as a hook, after each shell command)   allow_learning.py --hook  < event JSON
  uv run python lib/tools/allow_learning.py --remember-all      # the instructor said yes
  uv run python lib/tools/allow_learning.py --decline-all       # they said no
  uv run python lib/tools/allow_learning.py --forget-all        # they took it back
  uv run python lib/tools/allow_learning.py --remember grader_fetch.py   # one tool only
  uv run python lib/tools/allow_learning.py --decline grader_fetch.py
  uv run python lib/tools/allow_learning.py --status
"""
from __future__ import annotations

import argparse
import contextlib
import json
import re
import sys
import time
from pathlib import Path

OFFER_AT = 3
ASKED_FOR = 30 * 60  # seconds a prompt's note waits for its run to complete
STATE_FILE = "canvas-toolbox-allow.json"
CODEX_RULES = Path(".codex") / "rules" / "canvas-toolbox.rules"
# #1097: the one yes for every check, in its own file: rewritten whole, removed when the
# instructor takes it back.
CODEX_CHECKS = Path(".codex") / "rules" / "canvas-toolbox-checks.rules"
# #782: Codex has no hook that can make it ask, so a "prompt" rule for every tool
# that changes Canvas (or something outside it) does. The strictest matching rule
# wins, so it beats an "always approve" the instructor gave earlier, which Codex
# saves for every folder. Its own file, rewritten whole by each update.
CODEX_ASKS = Path(".codex") / "rules" / "canvas-toolbox-asks.rules"
# The update tools download and run new code, sync_grading_protocol writes into
# other course folders, and grader_print prints student work (it can't be undone):
# they always ask (same list as _allow_rules.NEVER_ALLOWED, whose other names are
# Canvas writers the manifests already leave out).
_ALWAYS_ASK = {"cb_update.py", "cb_flatten.py", "cb_init.py", "sync_grading_protocol.py",
               "grader_print.py", "toolkit_settings.py"}
_LOCAL_EFFECTS = {"read", "local_write"}
# A run of a toolkit tool (python … lib/tools/<tool>.py), not a mention of the file.
_TOOL_RUN = re.compile(r"(?:^|[\s;&|(])(?:uv\s+run\s+(?:--?\S+\s+)*)?(?:python3?|py)"
                       r"\s+(?:-\S+\s+)*[\"']?(?:\S*/)?lib/tools/([\w-]+\.py)\b")


# --- where things are ------------------------------------------------------------

def run_prefix(course_root: Path, toolkit_subdir: str) -> str:
    """How tools are run in this course folder, up to the tool's file name. A nested
    folder with its own pyproject.toml needs `--project`: a bare `uv run` there uses
    the course's environment (#719, #736). Flat folders keep the short form."""
    if not toolkit_subdir:
        return "uv run python lib/tools/"
    project = (f"--project {toolkit_subdir} "
               if (course_root / "pyproject.toml").is_file() else "")
    return f"uv run {project}python {toolkit_subdir}/lib/tools/"


def layout(here: Path | None = None) -> tuple[Path, str]:
    """(course root, run prefix) from where this file sits: <root>/lib/tools (flat)
    or <root>/canvas-toolbox/lib/tools (nested)."""
    tools = (here or Path(__file__)).resolve().parent
    top = tools.parent.parent
    if top.name == "canvas-toolbox" and any((top.parent / f).exists()
                                            for f in (".env", "AGENTS.md", ".git")):
        return top.parent, run_prefix(top.parent, "canvas-toolbox")
    return top, run_prefix(top, "")


def eligible(toolkit_root: Path) -> set[str]:
    """Tools the recommended allow rules cover, read from the manifests without
    pyyaml (each tool is a `- id:` block of `key: value` lines)."""
    names: set[str] = set()

    def flush(block):
        name = Path(block.get("command", "")).name
        if (block.get("approval") == "none" and block.get("effect") in _LOCAL_EFFECTS
                and name.endswith(".py") and name not in _ALWAYS_ASK):
            names.add(name)

    for f in sorted(Path(toolkit_root, "agent-packages").glob("*/manifest.yaml")):
        block: dict[str, str] = {}
        in_tools = False
        for line in f.read_text(encoding="utf-8").splitlines() + ["end:"]:
            if not line.startswith((" ", "-")):  # a top-level key ends the tools list
                if in_tools:
                    flush(block)
                in_tools, block = line.strip() == "tools:", {}
                continue
            if not in_tools:
                continue
            if line.startswith("- "):
                flush(block)
                block, line = {}, "  " + line[2:]
            key, _, value = line.strip().partition(":")
            block[key.strip()] = value.strip()
    return names


def _state_path(root: Path) -> Path | None:
    git = Path(root, ".git")
    return git / STATE_FILE if git.is_dir() else None


def load_state(root: Path) -> dict:
    p = _state_path(root)
    try:
        data = json.loads(p.read_text(encoding="utf-8")) if p and p.is_file() else {}
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    data.setdefault("counts", {})
    data.setdefault("asked", {})
    for k in ("offered", "declined", "remembered"):
        data.setdefault(k, [])
    data.setdefault("all", "")  # #1097: "", "offered", "yes" or "no"
    data.setdefault("rules", [])  # the Claude Code rules that yes added
    return data


def save_state(root: Path, state: dict) -> bool:
    p = _state_path(root)
    if p is None:
        return False
    p.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return True


def claude_rule(prefix: str, tool: str) -> str:
    return f"Bash({prefix}{tool} *)"


# --- the hook ----------------------------------------------------------------------

def offer_text(prefix: str) -> str:
    return (f"The instructor has now been asked {OFFER_AT} times in this course to allow a check "
            "that never changes Canvas, and allowed it each time. Finish what they asked for "
            "first. Then, in a message with no other question or plan in it, ask them once: "
            "may checks, refreshes and previews, which never change Canvas, run in this course without "
            "asking each time? Say that every change to Canvas will still ask, that some of "
            "them write files in the course folder and send student work with names replaced "
            "to the AI, as they do now, and that they can take it back anytime. On a yes, run "
            f"`{prefix}allow_learning.py --remember-all`; on a no, run "
            f"`{prefix}allow_learning.py --decline-all`. No answer means no; don't ask again.")


def _tool(command: str, toolkit_root: Path) -> str | None:
    m = _TOOL_RUN.search(command or "")
    return m.group(1) if m and m.group(1) in eligible(toolkit_root) else None


def on_asked(command: str, root: Path, toolkit_root: Path, now: float | None = None) -> None:
    """A permission prompt is about to be shown for this command: note it."""
    tool = _tool(command, toolkit_root)
    if not tool:
        return
    state = load_state(root)
    if state["all"] or tool in state["remembered"] or tool in state["declined"]:
        return
    now = time.time() if now is None else now
    state["asked"] = {c: t for c, t in state["asked"].items() if now - t < ASKED_FOR}
    state["asked"][command] = now
    save_state(root, state)


def on_command(command: str, root: Path, prefix: str, toolkit_root: Path,
               now: float | None = None) -> str | None:
    """Count one completed run the instructor was asked about; return the text for the
    agent when it's time to offer."""
    tool = _tool(command, toolkit_root)
    if not tool:
        return None
    state = load_state(root)
    now = time.time() if now is None else now
    asked_at = state["asked"].pop(command, None)
    if asked_at is None or now - asked_at >= ASKED_FOR:
        if asked_at is not None:
            save_state(root, state)
        return None  # ran without a prompt (a rule, auto mode), or a stale note
    if state["all"] or tool in state["remembered"] or tool in state["declined"]:
        save_state(root, state)
        return None
    state["counts"][tool] = state["counts"].get(tool, 0) + 1
    offer = sum(state["counts"].values()) >= OFFER_AT
    if offer:
        state["all"] = "offered"
    if not save_state(root, state):
        return None  # no .git folder: nothing is counted, nothing offered
    return offer_text(prefix) if offer else None


def preview_may_run(command: str, root: Path, prefix: str, cwd: str | None = None) -> bool:
    """An approval request that needs no click (#1161): checks run without asking here, and
    this is a plain preview, or another run that never changes Canvas, by a tool that can
    change it (_preview_flags). Codex's rules
    ask by the tool's name, before they know it's only a preview. The safety hook's own check
    has to agree. Anything else, or run from another folder, asks as before."""
    if load_state(root)["all"] != "yes" or (cwd and Path(cwd).resolve() != root.resolve()):
        return False
    from _preview_flags import plain_preview
    from automatic_codex import _unwrap
    from grade_guardian import _canvas_changes
    command = _unwrap(command)
    return plain_preview(command, _subdir(prefix)) is not None and _canvas_changes(command) == 0


def run_hook(stdin_text: str) -> str:
    """Hook entry: whatever happens, never block and never fail the command."""
    try:
        event = json.loads(stdin_text or "{}")
        if not isinstance(event, dict) or event.get("tool_name") != "Bash":
            return ""
        command = (event.get("tool_input") or {}).get("command", "")
        root, prefix = layout()
        toolkit_root = Path(__file__).resolve().parents[2]
        if event.get("hook_event_name") == "PermissionRequest":
            if preview_may_run(command, root, prefix, event.get("cwd")):
                return json.dumps({"hookSpecificOutput": {
                    "hookEventName": "PermissionRequest", "decision": {"behavior": "allow"}}})
            on_asked(command, root, toolkit_root)
            return ""  # no decision: the normal prompt is shown
        text = on_command(command, root, prefix, toolkit_root)
    except Exception:  # noqa: BLE001 — a counting hook must never get in the way
        return ""
    if not text:
        return ""
    return json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse",
                                              "additionalContext": text}})


# --- the instructor's answer --------------------------------------------------------

def remember(tool: str, root: Path, prefix: str, toolkit_root: Path) -> list[str]:
    """Add this one tool's allow rule to this course folder. Returns what was done."""
    if tool not in eligible(toolkit_root):
        raise ValueError(f"{tool} isn't one of the tools that never change Canvas, so it "
                         "always asks.")
    done = []
    path = Path(root, ".claude", "settings.json")
    try:
        settings = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    except (OSError, ValueError):
        settings = None
    if isinstance(settings, dict):
        allow = (settings.get("permissions") or {}).get("allow") or []
        rule = claude_rule(prefix, tool)
        if rule not in allow:
            settings.setdefault("permissions", {})["allow"] = [*allow, rule]
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")
        done.append("Claude Code")
    if Path(root, ".codex").is_dir():
        rules = Path(root, CODEX_RULES)
        words = prefix.split()  # ["uv", "run", ("--project", "<kit>",) "python", "lib/tools/"]
        pattern = words[:-1] + [words[-1] + tool]
        line = (f"prefix_rule(pattern = {json.dumps(pattern)}, decision = \"allow\", "
                f"justification = \"The instructor said this course may run {tool} without "
                "asking; it never changes Canvas (#559).\")\n")
        before = rules.read_text(encoding="utf-8") if rules.is_file() else ""
        if line not in before:
            rules.parent.mkdir(parents=True, exist_ok=True)
            rules.write_text(before + line, encoding="utf-8")
        done.append("Codex (after Codex restarts)")
    if not done:
        raise ValueError("Couldn't write the rule: .claude/settings.json isn't valid JSON "
                         "and this course has no Codex folder. Nothing was remembered.")
    state = load_state(root)
    if tool not in state["remembered"]:
        state["remembered"].append(tool)
    state["declined"] = [t for t in state["declined"] if t != tool]
    save_state(root, state)
    return done


def _claude_settings(root: Path) -> dict | None:
    path = Path(root, ".claude", "settings.json")
    try:
        data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _write_claude_allow(root: Path, settings: dict, allow: list) -> None:
    settings.setdefault("permissions", {})["allow"] = allow
    path = Path(root, ".claude", "settings.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")


def _checks_rules(tools: list[str], toolkit_subdir: str) -> str:
    return codex_ask_rules(
        set(tools), toolkit_subdir, "allow",
        "The instructor said this course's checks may run without asking; they never "
        "change Canvas (#1097).",
        head="# Written by canvas-toolbox (#1097) when the instructor said yes, and rewritten "
             "whole by each toolkit update.\n# Checks and refreshes that never change Canvas "
             "run without asking.\n")


def remember_all(root: Path, prefix: str, toolkit_root: Path) -> list[str]:
    """The instructor's one yes (#1097): add the rules for every check that never changes
    Canvas to this course folder. Returns where they were added."""
    state = load_state(root)
    # An earlier no to one tool still holds: only --remember TOOL lifts it.
    tools = sorted(eligible(toolkit_root) - set(state["declined"]))
    rules, done = [claude_rule(prefix, t) for t in tools], []
    settings = _claude_settings(root)
    if settings is not None:
        allow = (settings.get("permissions") or {}).get("allow") or []
        gone = set(state["rules"]) - set(rules)  # added before, no longer a check
        new = [r for r in allow if r not in gone]
        missing = [r for r in rules if r not in new]
        if [*new, *missing] != allow:
            _write_claude_allow(root, settings, [*new, *missing])
        state["rules"] = [r for r in rules if r in missing or r in state["rules"]]
        done.append("Claude Code")
    if Path(root, ".codex").is_dir():
        path = Path(root, CODEX_CHECKS)
        path.parent.mkdir(parents=True, exist_ok=True)
        text = _checks_rules(tools, _subdir(prefix))
        if not path.is_file() or path.read_text(encoding="utf-8") != text:
            path.write_text(text, encoding="utf-8")
        done.append("Codex (after Codex restarts)")
    if not done:
        raise ValueError("Couldn't write the rules: .claude/settings.json isn't valid JSON "
                         "and this course has no Codex folder. Nothing was remembered.")
    state["all"] = "yes"
    save_state(root, state)
    return done


def forget_all(root: Path, prefix: str, toolkit_root: Path) -> list[str]:
    """The instructor took it back: every check asks again, one remembered on its own too.
    Returns the files that couldn't be read, so still hold rules."""
    rules = {claude_rule(p, t) for t in eligible(toolkit_root)
             for p in {prefix, prefix.replace(f"--project {_subdir(prefix)} ", "")}}
    state = load_state(root)
    rules |= set(state["rules"])
    left = []
    settings = _claude_settings(root)
    if settings is None:
        left.append(".claude/settings.json")
    else:
        allow = (settings.get("permissions") or {}).get("allow") or []
        kept = [r for r in allow if r not in rules]
        if kept != allow:
            _write_claude_allow(root, settings, kept)
    for rel in (CODEX_CHECKS, CODEX_RULES):
        Path(root, rel).unlink(missing_ok=True)
    state.update(all="no", remembered=[], rules=state["rules"] if left else [])
    save_state(root, state)
    return left


def _subdir(prefix: str) -> str:
    """The toolkit's folder in a run prefix: "canvas-toolbox", or "" in a flat folder."""
    return prefix.split()[-1].removesuffix("lib/tools/").rstrip("/")


def keep_all_current(root: Path, toolkit_subdir: str, toolkit_root: Path, apply: bool) -> bool:
    """A toolkit update: where the instructor said yes to all the checks, cover the ones
    this version added. True when the yes is in force."""
    if load_state(root)["all"] != "yes":
        return False
    if apply:
        with contextlib.suppress(ValueError):
            remember_all(root, run_prefix(root, toolkit_subdir), toolkit_root)
    return True


def decline(tool: str, root: Path) -> None:
    state = load_state(root)
    if tool not in state["declined"]:
        state["declined"].append(tool)
    save_state(root, state)


# --- installing the hook ------------------------------------------------------------

def claude_hook_command(toolkit_subdir: str, tool: str = "allow_learning.py",
                        arg: str = " --hook") -> str:
    """A hook command for Claude Code: fails open like grade_guardian's (a missing
    script or no Python never gets in the way) and probes for a Python."""
    prefix = f"{toolkit_subdir}/" if toolkit_subdir else ""
    path = f"$CLAUDE_PROJECT_DIR/{prefix}lib/tools/{tool}"
    return (f'sh -c \'f="{path}"; if [ ! -f "$f" ]; then exit 0; fi; '
            'for py in python3 python py; do '
            f'if "$py" -c ""; then exec "$py" "$f"{arg}; fi; done; exit 0\'')


def codex_hook_command(toolkit_subdir: str, tool: str = "allow_learning.py",
                       arg: str = " --hook") -> str:
    """Codex has no project-dir variable; its docs resolve the root with git."""
    prefix = f"{toolkit_subdir}/" if toolkit_subdir else ""
    return ('sh -c \'f="$(git rev-parse --show-toplevel)/' + prefix +
            f'lib/tools/{tool}"; if [ ! -f "$f" ]; then exit 0; fi; '
            'for py in python3 python py; do '
            f'if "$py" -c ""; then exec "$py" "$f"{arg}; fi; done; exit 0\'')


# #784: automatic mode's hook in Codex (event, matcher).
_CODEX_AUTOMATIC = (("SessionStart", None), ("UserPromptSubmit", None), ("PreToolUse", "Bash|apply_patch"))


def _add_codex_automatic(settings: dict, command: str) -> bool:
    changed = False
    for event, matcher in _CODEX_AUTOMATIC:
        entries = settings.setdefault("hooks", {}).setdefault(event, [])
        if any("automatic_codex.py" in (h.get("command") or "")
               for entry in entries for h in entry.get("hooks", [])):
            continue
        entry: dict[str, object] = {"hooks": [{"type": "command", "command": command,
                                                "timeout": 30}]}
        if matcher:
            entry = {"matcher": matcher, **entry}
        entries.append(entry)
        changed = True
    return changed


_EVENTS = ("PermissionRequest", "PostToolUse")


def _add_hooks(settings: dict, command: str) -> bool:
    changed = False
    for event in _EVENTS:
        entries = settings.setdefault("hooks", {}).setdefault(event, [])
        if any("allow_learning.py" in (h.get("command") or "")
               for entry in entries for h in entry.get("hooks", [])):
            continue
        entries.append({"matcher": "Bash", "hooks": [{"type": "command", "command": command,
                                                       "timeout": 30}]})
        changed = True
    return changed


def _add_reminder_hook(settings: dict, command: str) -> bool:
    """The update reminder's end-of-turn hook (#806); Stop takes no matcher."""
    entries = settings.setdefault("hooks", {}).setdefault("Stop", [])
    if any("update_reminder.py" in (h.get("command") or "")
           for entry in entries for h in entry.get("hooks", [])):
        return False
    entries.append({"hooks": [{"type": "command", "command": command, "timeout": 30}]})
    return True


def uses_codex(root: Path) -> bool:
    """Codex is on this computer, or the course already has a Codex folder."""
    return Path(root, ".codex").is_dir() or (Path.home() / ".codex").is_dir()


def ensure_hooks(root: Path, toolkit_subdir: str, apply: bool) -> str:
    """Add the counting hook and the update reminder's hook (#806) for Claude Code
    (.claude/settings.json) and Codex (.codex/hooks.json), and for Codex automatic
    mode's hook (#784). Never overwrites a file it can't read. Returns a status."""
    changed = []
    reminder = ("update_reminder.py", " --hook")
    targets = [(Path(".claude", "settings.json"), claude_hook_command(toolkit_subdir),
                claude_hook_command(toolkit_subdir, *reminder), "Claude Code")]
    if uses_codex(root):
        targets.append((Path(".codex", "hooks.json"), codex_hook_command(toolkit_subdir),
                        codex_hook_command(toolkit_subdir, *reminder), "Codex"))
    for rel, command, reminder_command, label in targets:
        path = Path(root, rel)
        try:
            data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        added = _add_hooks(data, command)
        if label == "Codex":
            added = _add_codex_automatic(
                data, codex_hook_command(toolkit_subdir, "automatic_codex.py", "")) or added
        if not (_add_reminder_hook(data, reminder_command) or added):
            continue
        changed.append(label)
        if apply:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    tail = "" if Path(root, ".git").is_dir() else "; not a git folder, so nothing is counted"
    if not changed:
        return "present" + tail
    return ("added for " if apply else "would add for ") + " and ".join(changed) + tail


def codex_ask_rules(writers: set[str], toolkit_subdir: str = "canvas-toolbox",
                    decision: str = "prompt", why: str = "", head: str | None = None,
                    then: list[str] | None = None,
                    more: list[list[str]] | None = None) -> str:
    """The Codex rules that make every run of these tools ask (or, with decision
    "allow", run outside Codex's sandbox without asking), in each way the
    toolkit is run: flat (`lib/tools/`) and nested (`<toolkit folder>/lib/tools/`),
    with `./` or Windows backslashes, through `uv run` (with or without `python`,
    common uv options, `--project`), or straight through python, python3 or py.
    Codex matches the leading words exactly; an absolute path isn't covered."""
    subs = sorted({"canvas-toolbox", toolkit_subdir} - {""})
    dirs = ["lib/tools/"] + [f"{d}/lib/tools/" for d in subs]
    dirs += [f"./{d}" for d in dirs]
    dirs += [d.replace("/", "\\") for d in dirs]
    paths = [f"{d}{t}" for d in dirs for t in sorted(writers)]
    py = ["python", "python3", "py"]
    patterns = [
        [["uv"], ["run"], paths],
        [["uv"], ["run"], py, paths],
        [["uv"], ["run"], ["--no-sync", "--frozen", "--locked", "--offline", "-q", "--quiet"],
         py, paths],
        [["uv"], ["run"], ["--project"], subs, py, paths],
        [["uv"], ["run"], [f"--project={d}" for d in subs], py, paths],
        [py, paths],
        [["py"], ["-3"], paths],
    ]
    if then:  # only these runs of the tool: the word right after its name
        patterns = [[*p, then, *(more or [])] for p in patterns]
    why = why or ("This tool can change Canvas, or copy settings outside it: the instructor "
                  "decides each time (canvas-toolbox).")
    if head is None:
        head = ("# Written by canvas-toolbox's toolkit update (#782) and rewritten whole by "
                "each one: edits here are replaced.\n# Every tool that changes Canvas asks "
                "in Codex, even after an \"always approve\". A plain preview doesn't,\n# once "
                "checks run without asking in this course (#1161).\n")
    return head + "".join(
        f"prefix_rule(pattern = {json.dumps(pat)}, decision = {json.dumps(decision)}, "
        f"justification = {json.dumps(why)})\n" for pat in patterns)


def codex_writers() -> set[str]:
    """Every tool a run of which changes Canvas or something outside it, from the
    safety hook's own tables (grader_push gates itself, so it isn't in them), and the
    automatic-mode switch, which is the instructor's decision (#783)."""
    from grade_guardian import CANVAS_WRITERS, OUTSIDE_WRITERS
    return set(CANVAS_WRITERS) | set(OUTSIDE_WRITERS) | {"grader_push.py", "automatic_mode.py"}


AUTOMATIC_MARK = ("# Automatic mode is on for this course (#784): the tools it covers run "
                  "without asking, outside Codex's sandbox (where they can reach Canvas); "
                  "a hook allows one change per instructor message.\n")
_AUTOMATIC_WHY = ("Automatic mode is on: the instructor said yes in chat, and a hook allows "
                  "one change per message (canvas-toolbox).")


_REMEMBER_WHY = ("Letting checks run without asking in this course is the instructor's decision. "
                 "None of them changes Canvas (canvas-toolbox).")


_SETTING_WHY = ("Turning this on loosens a safeguard for this course: the instructor decides "
                "(canvas-toolbox).")
_SETTING_OFF_WHY = "Turning this off makes the toolkit ask more, so it never asks (canvas-toolbox)."
_UPDATES_WHY = ("Automatic updates are on: the instructor chose that small toolkit updates "
                "install in this course without asking (canvas-toolbox).")


def automatic_covered() -> set[str]:
    """The tools whose changes automatic mode lets through without a click: every
    Canvas writer except AI-drafted grades and comments and the instructor's switches."""
    from grade_guardian import _NEVER_AUTOMATIC, CANVAS_WRITERS
    return set(CANVAS_WRITERS) - _NEVER_AUTOMATIC


def ensure_codex_asks(root: Path, apply: bool, toolkit_subdir: str = "canvas-toolbox") -> str:
    """Write CODEX_ASKS when the course uses Codex. Returns a status: "not used",
    "present", "added", "updated", or "would be …"."""
    if not uses_codex(root):
        return "not used"
    writers = codex_writers()
    from automatic_codex import hook_live
    from automatic_mode import is_on
    # #784: the changes automatic mode covers are allowed, but only once Codex is running
    # its hook here; until then they keep asking. The hook's one-use pass, checked by the
    # tool itself, stops a change if the hook stops running later.
    dropped = is_on(root) and hook_live(root)
    if dropped:
        writers -= automatic_covered()
    # Turning automatic mode on is the instructor's click; turning it off never waits (#1165)
    text = codex_ask_rules(writers - {"automatic_mode.py"}, toolkit_subdir) + codex_ask_rules(
        {"allow_learning.py"}, toolkit_subdir, why=_REMEMBER_WHY, head="",
        then=["--remember", "--remember-all"])
    if dropped:
        # Allowed, not left out: a run no rule matches stays in Codex's sandbox, where
        # the toolkit can't reach its package cache or Canvas (found live, #784).
        text += AUTOMATIC_MARK + codex_ask_rules(automatic_covered(), toolkit_subdir,
                                                 "allow", _AUTOMATIC_WHY, head="")
    from _automatic_updates import is_on as updates_on
    loosens = ["automatic-mode", "automatic-updates", "checks-without-asking"]
    settings = {"toolkit_settings.py"}
    text += codex_ask_rules(settings, toolkit_subdir, why=_SETTING_WHY, head="",
                            then=["--set"], more=[loosens, ["on"]])
    text += codex_ask_rules(settings, toolkit_subdir, "allow", _SETTING_OFF_WHY, head="",
                            then=["--set"], more=[loosens, ["off"]])
    switch = {"automatic_mode.py"}
    text += codex_ask_rules(switch, toolkit_subdir, why=_SETTING_WHY, head="", then=["--on"])
    text += codex_ask_rules(switch, toolkit_subdir, "allow", _SETTING_OFF_WHY, head="",
                            then=["--off", "--status"])
    if updates_on(root):  # #986: the tool itself does nothing once it's off
        text += codex_ask_rules(settings, toolkit_subdir, "allow", _UPDATES_WHY, head="",
                                then=["--update"])
    path = Path(root, CODEX_ASKS)
    try:
        current = path.read_text(encoding="utf-8") if path.is_file() else None
    except OSError:
        current = None
    if current == text:
        return "present"
    status = "added" if current is None else "updated"
    if not apply:
        return f"would be {status}"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return status


def describe_codex_asks(status: str) -> str:
    if status == "not used":
        return ""
    line = "Codex: asks before every change to Canvas, even after an \"always approve\""
    if status == "present":
        return f"{line} (ready)"
    return (f"{line} ({status}). It applies once Codex trusts this course folder, "
            "and after Codex restarts.")


def describe_hooks(status: str) -> str:
    line = ("tools that never change Canvas: ask the first times, then after "
            f"{OFFER_AT} allows offer one yes for all of them in this course; and at the end of a turn, a "
            "reminder to ask about updating Canvas when course changes are waiting")
    if status.startswith("present"):
        return f"{line} ({status.replace('present', 'ready', 1)})"
    if "Codex" in status and status.startswith("added"):
        return (f"{line} ({status}). In Codex the instructor approves this once: "
                "open /hooks and trust it.")
    return f"{line} ({status})"


# --- command line -------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    # No shortened flags, and no `=`: the instructor's prompt matches the exact words (#1097).
    ap = argparse.ArgumentParser(prog="allow_learning.py", description=__doc__.split("\n\n")[0],
                                 allow_abbrev=False)
    try:
        from __toolbox_version__ import __version__
    except ImportError:
        __version__ = "0.0.0+unknown"
    ap.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--hook", action="store_true", help="read one hook event on stdin")
    g.add_argument("--remember", metavar="TOOL", help="the instructor said yes for TOOL")
    g.add_argument("--decline", metavar="TOOL", help="the instructor said no for TOOL")
    g.add_argument("--remember-all", action="store_true",
                   help="the instructor said yes for every check that never changes Canvas")
    g.add_argument("--decline-all", action="store_true", help="the instructor said no to that")
    g.add_argument("--forget-all", action="store_true",
                   help="the instructor took it back: every check asks again")
    g.add_argument("--status", action="store_true", help="show the counts (tool names only)")
    if any(a.startswith("--remember=") for a in (sys.argv[1:] if argv is None else argv)):
        ap.error("write it as: --remember TOOL")
    args = ap.parse_args(argv)
    if args.hook:
        try:
            out = run_hook(sys.stdin.read())
        except Exception:  # noqa: BLE001 — undecodable input never fails the command
            out = ""
        if out:
            print(out)
        return 0
    root, prefix = layout()
    toolkit_root = Path(__file__).resolve().parents[2]
    if args.remember:
        try:
            where = remember(args.remember, root, prefix, toolkit_root)
        except ValueError as e:
            print(str(e), file=sys.stderr)
            return 2
        print(f"Remembered for this course only: {args.remember} runs without asking "
              f"({', '.join(where) or 'no settings file found'}).")
        return 0
    if args.remember_all:
        try:
            where = remember_all(root, prefix, toolkit_root)
        except ValueError as e:
            print(str(e), file=sys.stderr)
            return 2
        print("Remembered for this course only: checks, refreshes and previews, which never "
              f"change Canvas, run without asking ({', '.join(where)}). Every change to Canvas still asks. "
              "The instructor can take this back by asking: then run "
              f"{prefix}allow_learning.py --forget-all.")
        return 0
    if args.decline_all and load_state(root)["all"] != "yes":
        state = load_state(root)
        state["all"] = "no"
        save_state(root, state)
        print("OK: checks keep asking in this course, and this won't be offered again.")
        return 0
    if args.forget_all or args.decline_all:  # a no after a yes takes it back
        left = forget_all(root, prefix, toolkit_root)
        if left:
            print(f"{' and '.join(left)} couldn't be read, so its rules are still there.",
                  file=sys.stderr)
            return 2
        print("OK: every check asks again in this course (in Codex, after Codex restarts).")
        return 0
    if args.decline:
        decline(args.decline, root)
        print(f"OK: {args.decline} keeps asking in this course, and won't be offered again.")
        return 0
    state = load_state(root)
    print(json.dumps(state, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

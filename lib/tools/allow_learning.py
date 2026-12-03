#!/usr/bin/env python3
"""allow_learning.py: ask first, then offer to remember, one tool at a time (#559).

A toolkit tool that never changes Canvas asks permission the first times it runs in
a course. After the instructor has allowed it OFFER_AT times here, the agent is told
to ask them, once, in plain words, whether this course should remember that. On a
yes only that tool's allow rule is added, to this course folder only: Claude Code's
`.claude/settings.json`, and Codex's `.codex/rules/canvas-toolbox.rules` when the
course has a `.codex/` folder. On a no, or no answer, it isn't offered again here.

Only the tools the recommended allow rules cover are counted (package manifests:
`approval: none`, effect read or local_write; never the update tools or
sync_grading_protocol). A tool that changes Canvas is never offered and always asks.

The counts are kept in the course's `.git/` folder (never committed), and hold tool
names and numbers only, no student data. Standard library only: this runs as a hook
after every shell command, in course folders whose Python may lack pyyaml.

USAGE
  (as a hook, after each shell command)   allow_learning.py --hook  < event JSON
  uv run python lib/tools/allow_learning.py --remember grader_fetch.py
  uv run python lib/tools/allow_learning.py --decline grader_fetch.py
  uv run python lib/tools/allow_learning.py --status
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

OFFER_AT = 3
STATE_FILE = "canvas-toolbox-allow.json"
CODEX_RULES = Path(".codex") / "rules" / "canvas-toolbox.rules"
# The update tools download and run new code, and sync_grading_protocol writes into
# other course folders: they always ask (same list as _allow_rules.NEVER_ALLOWED,
# whose other names are Canvas writers the manifests already leave out).
_ALWAYS_ASK = {"cb_update.py", "cb_flatten.py", "cb_init.py", "sync_grading_protocol.py"}
_LOCAL_EFFECTS = {"read", "local_write"}
_TOOL_RUN = re.compile(r"(?:^|[\s\"'/])lib/tools/([\w-]+\.py)\b")


# --- where things are ------------------------------------------------------------

def layout(here: Path | None = None) -> tuple[Path, str]:
    """(course root, run prefix) from where this file sits: <root>/lib/tools (flat)
    or <root>/canvas-toolbox/lib/tools (nested)."""
    tools = (here or Path(__file__)).resolve().parent
    top = tools.parent.parent
    if top.name == "canvas-toolbox" and any((top.parent / f).exists()
                                            for f in (".env", "AGENTS.md", ".git")):
        return top.parent, "uv run python canvas-toolbox/lib/tools/"
    return top, "uv run python lib/tools/"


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
    for k in ("offered", "declined", "remembered"):
        data.setdefault(k, [])
    return data


def save_state(root: Path, state: dict) -> bool:
    p = _state_path(root)
    if p is None:
        return False
    p.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return True


def claude_rule(prefix: str, tool: str) -> str:
    return f"Bash({prefix}{tool} *)"


def _claude_allow(root: Path) -> list:
    try:
        s = json.loads(Path(root, ".claude", "settings.json").read_text(encoding="utf-8"))
        return list((s.get("permissions") or {}).get("allow") or [])
    except (OSError, ValueError, AttributeError):
        return []


# --- the hook ----------------------------------------------------------------------

def offer_text(tool: str, prefix: str) -> str:
    here = prefix.replace("uv run python ", "")
    return (f"The instructor has now allowed {tool} {OFFER_AT} times in this course. Ask "
            "them once, in plain words about what it does for their course (not the tool "
            "name): should this course remember that, so it doesn't ask again? It never "
            "changes Canvas. On a yes, run `uv run python "
            f"{here}allow_learning.py --remember {tool}`; on a no, run `uv run python "
            f"{here}allow_learning.py --decline {tool}`. No answer means no; don't ask again.")


def on_command(command: str, root: Path, prefix: str, toolkit_root: Path) -> str | None:
    """Count one completed run; return the text for the agent when it's time to offer."""
    m = _TOOL_RUN.search(command or "")
    if not m:
        return None
    tool = m.group(1)
    if tool not in eligible(toolkit_root) or claude_rule(prefix, tool) in _claude_allow(root):
        return None
    state = load_state(root)
    if tool in state["offered"] or tool in state["declined"] or tool in state["remembered"]:
        return None
    state["counts"][tool] = state["counts"].get(tool, 0) + 1
    offer = state["counts"][tool] >= OFFER_AT
    if offer:
        state["offered"].append(tool)
    if not save_state(root, state):
        return None  # no .git folder: nothing is counted, nothing offered
    return offer_text(tool, prefix) if offer else None


def run_hook(stdin_text: str) -> str:
    """Hook entry: whatever happens, never block and never fail the command."""
    try:
        event = json.loads(stdin_text or "{}")
        if not isinstance(event, dict) or event.get("tool_name") not in ("Bash", None):
            return ""
        command = (event.get("tool_input") or {}).get("command", "")
        root, prefix = layout()
        text = on_command(command, root, prefix, Path(__file__).resolve().parents[2])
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
        words = prefix.split()  # ["uv", "run", "python", "lib/tools/"]
        pattern = words[:-1] + [words[-1] + tool]
        line = (f"prefix_rule(pattern = {json.dumps(pattern)}, decision = \"allow\", "
                f"justification = \"The instructor said this course may run {tool} without "
                "asking; it never changes Canvas (#559).\")\n")
        before = rules.read_text(encoding="utf-8") if rules.is_file() else ""
        if line not in before:
            rules.parent.mkdir(parents=True, exist_ok=True)
            rules.write_text(before + line, encoding="utf-8")
        done.append("Codex (after Codex restarts)")
    state = load_state(root)
    if tool not in state["remembered"]:
        state["remembered"].append(tool)
    save_state(root, state)
    return done


def decline(tool: str, root: Path) -> None:
    state = load_state(root)
    if tool not in state["declined"]:
        state["declined"].append(tool)
    save_state(root, state)


# --- installing the hook ------------------------------------------------------------

def claude_hook_command(toolkit_subdir: str) -> str:
    """The PostToolUse command for Claude Code: fails open like grade_guardian's (a
    missing script or no Python never gets in the way) and probes for a Python."""
    prefix = f"{toolkit_subdir}/" if toolkit_subdir else ""
    path = f"$CLAUDE_PROJECT_DIR/{prefix}lib/tools/allow_learning.py"
    return (f'sh -c \'f="{path}"; if [ ! -f "$f" ]; then exit 0; fi; '
            'for py in python3 python py; do '
            'if "$py" -c ""; then exec "$py" "$f" --hook; fi; done; exit 0\'')


def codex_hook_command(toolkit_subdir: str) -> str:
    """Codex has no project-dir variable; its docs resolve the root with git."""
    prefix = f"{toolkit_subdir}/" if toolkit_subdir else ""
    return ('sh -c \'f="$(git rev-parse --show-toplevel)/' + prefix +
            'lib/tools/allow_learning.py"; if [ ! -f "$f" ]; then exit 0; fi; '
            'for py in python3 python py; do '
            'if "$py" -c ""; then exec "$py" "$f" --hook; fi; done; exit 0\'')


def _add_post_hook(settings: dict, command: str) -> bool:
    post = settings.setdefault("hooks", {}).setdefault("PostToolUse", [])
    for entry in post:
        for h in entry.get("hooks", []):
            if "allow_learning.py" in (h.get("command") or ""):
                return False
    post.append({"matcher": "Bash", "hooks": [{"type": "command", "command": command,
                                                "timeout": 30}]})
    return True


def ensure_hooks(root: Path, toolkit_subdir: str, apply: bool) -> str:
    """Add the counting hook for Claude Code (.claude/settings.json) and Codex
    (.codex/hooks.json). Never overwrites a file it can't read. Returns a status."""
    changed = []
    for rel, command, label in (
            (Path(".claude", "settings.json"), claude_hook_command(toolkit_subdir), "Claude Code"),
            (Path(".codex", "hooks.json"), codex_hook_command(toolkit_subdir), "Codex")):
        path = Path(root, rel)
        try:
            data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict) or not _add_post_hook(data, command):
            continue
        changed.append(label)
        if apply:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    if not changed:
        return "present"
    return ("added for " if apply else "would add for ") + " and ".join(changed)


def describe_hooks(status: str) -> str:
    line = ("tools that never change Canvas: ask the first times, then offer to remember "
            f"each one for this course after {OFFER_AT} allows")
    if status == "present":
        return f"{line} (ready)"
    if "Codex" in status and status.startswith("added"):
        return (f"{line} ({status}). In Codex the instructor approves this once: "
                "open /hooks and trust it.")
    return f"{line} ({status})"


# --- command line -------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="allow_learning.py", description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--hook", action="store_true", help="read one hook event on stdin")
    g.add_argument("--remember", metavar="TOOL", help="the instructor said yes for TOOL")
    g.add_argument("--decline", metavar="TOOL", help="the instructor said no for TOOL")
    g.add_argument("--status", action="store_true", help="show the counts (tool names only)")
    args = ap.parse_args(argv)
    if args.hook:
        out = run_hook(sys.stdin.read())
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
    if args.decline:
        decline(args.decline, root)
        print(f"OK: {args.decline} keeps asking in this course, and won't be offered again.")
        return 0
    state = load_state(root)
    print(json.dumps(state, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

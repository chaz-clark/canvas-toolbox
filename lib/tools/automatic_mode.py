#!/usr/bin/env python3
"""automatic_mode.py: let a change the instructor said yes to reach Canvas without a click (#783).

Every run that changes Canvas asks the instructor with a permission prompt. In a busy
grading session that is dozens of clicks for changes they have already said yes to in
chat. Automatic mode, turned on for one course folder, lets the safety hook allow one
Canvas-changing run per instructor message without the click. The agent still says in
plain words what will change and waits for a plain yes in chat first.

Never covered: updating AI-drafted grades and comments (the review and update steps,
and sending staged comments), a change outside Canvas, and turning automatic mode on.
A second change in the same message asks. If the hook can't read the conversation, it
asks. Decision record: docs/architecture/adr-002-automatic-mode.md.

Turning it on is a permission prompt only the instructor can click (in Claude Code;
in Codex the course's ask rules make it ask). Turning it off needs no click. The
switch is kept in the course's .git/ folder (never committed); the safety hook
refuses a direct write to it. Standard library only: the hook reads it on every call.

USAGE
  uv run python lib/tools/automatic_mode.py --on       (asks the instructor)
  uv run python lib/tools/automatic_mode.py --off
  uv run python lib/tools/automatic_mode.py --status
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

STATE_FILE = "canvas-toolbox-automatic.json"


def _state(root: Path) -> Path | None:
    git = Path(root, ".git")
    return git / STATE_FILE if git.is_dir() else None


def is_on(root: Path | None) -> bool:
    """On only when the switch file says so; anything unreadable is off."""
    path = _state(root) if root else None
    if path is None or not path.is_file():
        return False
    try:
        return json.loads(path.read_text(encoding="utf-8")).get("on") is True
    except (OSError, ValueError, AttributeError):
        return False


def turn_on(root: Path) -> bool:
    path = _state(root)
    if path is None:
        return False
    path.write_text(json.dumps({"on": True, "since": time.strftime("%Y-%m-%d")}) + "\n",
                    encoding="utf-8")
    return True


def turn_off(root: Path) -> None:
    path = _state(root)
    if path is not None and path.is_file():
        path.unlink()
        try:  # Codex sessions already open keep rules that don't ask (#784)
            import automatic_codex
            automatic_codex.note_turned_off(root)
        except Exception:  # noqa: BLE001
            pass


def _toolkit_subdir() -> str:
    """"" in a flat course folder, else the toolkit's folder name (nested)."""
    toolkit = Path(__file__).resolve().parents[2]
    return "" if _root() == toolkit else toolkit.name


def _codex(root: Path, turned_off: bool) -> str:
    """Rewrite the course's Codex rules for the new setting (#784). Returns a note for
    the instructor, or "" when the course doesn't use Codex."""
    try:
        import allow_learning
        status = allow_learning.ensure_codex_asks(root, True, _toolkit_subdir())
    except Exception:  # noqa: BLE001 — the Claude Code side still works; say so
        return (" Codex's rules for this course couldn't be rewritten; run the toolkit "
                "update before using Codex here.")
    if status == "not used":
        return ""
    return (" In Codex, this takes effect when Codex restarts" +
            (" (until then, Codex won't run changes to Canvas in sessions already open)."
             if turned_off else "."))


def notice_text() -> str:
    return ("canvas-toolbox: automatic mode is on for this course: a change the instructor "
            "says yes to in chat reaches Canvas without a click, one per message. AGENT: "
            "tell the instructor once this session; \"turn off automatic mode\" turns it off.")


def notice(root: Path | None) -> str:
    """The line a tool prints when automatic mode is on, so every session hears it. The
    safety hook keeps asking until it has shown up once in the session (#783)."""
    return notice_text() if is_on(root) else ""


def _root() -> Path:
    """The course folder: flat (<root>/lib/tools) or nested (<root>/<toolkit>/lib/tools)."""
    here = Path(__file__).resolve().parent
    flat = here.parents[1]
    if (flat / ".git").is_dir() and not (flat.parent / ".git").is_dir():
        return flat
    nested = here.parents[2]
    return nested if (nested / ".git").is_dir() else flat


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="automatic_mode.py", description=__doc__.split("\n\n")[0],
                                 allow_abbrev=False)  # the switch's flags are never guessed
    try:
        from __toolbox_version__ import __version__
    except ImportError:
        __version__ = "0.0.0+unknown"
    ap.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--on", action="store_true", help="turn it on (the instructor is asked)")
    g.add_argument("--off", action="store_true", help="turn it off")
    g.add_argument("--status", action="store_true", help="say whether it is on")
    args = ap.parse_args(argv)
    root = _root()
    if args.on:
        if not turn_on(root):
            print("Automatic mode needs a course folder kept with git; this one isn't, so "
                  "every change to Canvas keeps asking.", file=sys.stderr)
            return 2
        print("Automatic mode is on for this course. A change you say yes to in chat now "
              "reaches Canvas without a click, one per message. AI-drafted grades and "
              "comments still ask. Say \"turn off automatic mode\" to stop it." + _codex(root, False))
        return 0
    if args.off:
        turn_off(root)
        print("Automatic mode is off. Every change to Canvas asks you again." + _codex(root, True))
        return 0
    print("Automatic mode is " + ("on" if is_on(root) else "off") + " for this course.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

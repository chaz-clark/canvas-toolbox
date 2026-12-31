#!/usr/bin/env python3
"""automatic_mode.py: let a change the instructor said yes to reach Canvas without a click (#783).

Every run that changes Canvas asks the instructor with a permission prompt. In a busy
grading session that is dozens of clicks for changes they have already said yes to in
chat. Automatic mode, turned on for one course folder, lets the safety hook allow one
Canvas-changing run per instructor message without the click. The agent still says in
plain words what will change and waits for a plain yes in chat first.

Never covered: comments sent as the instructor's own words (#1163, #1175), updating
AI-drafted grades and comments (the review and update steps,
and sending staged comments), a change outside Canvas, and turning automatic mode on.
A second change in the same message asks (in Codex it is blocked, with a note to ask in
chat: automatic_codex.py). If the hook can't read the conversation, it asks. Decision record: docs/architecture/adr-002-automatic-mode.md.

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
import os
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


def since(root: Path) -> str | None:
    """The date it was turned on, or None (off, or not recorded)."""
    path = _state(root)
    try:
        return json.loads(path.read_text(encoding="utf-8")).get("since") if path else None
    except (OSError, ValueError, AttributeError):
        return None


def refresh_codex_rules(root: Path) -> str:
    """Rewrite the course's Codex rules for the settings as they are now. Returns
    allow_learning's status, or "failed"."""
    try:
        import allow_learning
        return allow_learning.ensure_codex_asks(root, True, _toolkit_subdir())
    except Exception:  # noqa: BLE001 - the setting itself is saved; the caller says so
        return "failed"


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
    status = refresh_codex_rules(root)
    if status == "failed":  # the Claude Code side still works; say so
        return (" In Codex, every change keeps asking until the toolkit update runs in "
                "this course.")
    if status == "not used":
        return ""
    if turned_off:
        return (" In Codex, sessions already open won't make changes to Canvas until Codex "
                "restarts.")
    return (" In Codex, it starts after Codex restarts with the toolkit's hooks trusted "
            "(Codex lists them under /hooks); until then every change keeps asking there.")


def stale_codex_rules(root: Path | None) -> bool:
    """The course's Codex rules allow the covered tools but automatic mode is off
    here: a copy of the course folder made while it was on (a TA's, another computer),
    or a switch removed by hand. Those tools would run in Codex without asking."""
    if root is None or is_on(root):
        return False
    try:
        from allow_learning import AUTOMATIC_MARK, CODEX_ASKS
        return AUTOMATIC_MARK in Path(root, CODEX_ASKS).read_text(encoding="utf-8")
    except (OSError, ImportError):
        return False


def refuse_if_stale(root: Path | None, argv: list[str]) -> None:
    """Called as every tool starts (#784): put the Codex rules right, and stop a change
    to Canvas that Codex may have let through unasked because of them."""
    if root is None or not stale_codex_rules(root):
        return
    try:
        import allow_learning
        allow_learning.ensure_codex_asks(root, True, _toolkit_subdir())
        from grade_guardian import canvas_write_ask
        changes = bool(canvas_write_ask("python lib/tools/" + " ".join(
            [Path(argv[0]).name] + argv[1:]))) if argv else False
    except Exception:  # noqa: BLE001
        changes = True
    if changes:
        print("Stopped before changing Canvas: this course's Codex rules were set for "
              "automatic mode, which is off here. They're fixed now; once Codex restarts, "
              "every change asks the instructor again. Nothing was changed.", file=sys.stderr)
        raise SystemExit(2)


PASS_SECONDS = 120  # how long the hook's pass for an allowed change lasts


def refuse_without_codex_pass(root: Path | None, argv: list[str], environ=None) -> None:
    """Called as every tool starts (review, #784). With automatic mode on, a covered tool
    run by Codex goes outside its sandbox without asking (allow rules); only the hook
    limits it to one change per message. So a change from Codex needs the hook's pass for
    this tool, used once: if the hook isn't running,
    nothing reaches Canvas."""
    env = os.environ if environ is None else environ
    if root is None or not env.get("CODEX_THREAD_ID") or not is_on(root) or not argv:
        return
    tool = Path(argv[0]).name
    try:
        from grade_guardian import _NEVER_AUTOMATIC, canvas_write_ask
        if tool in _NEVER_AUTOMATIC or not canvas_write_ask(
                "python lib/tools/" + " ".join([tool] + argv[1:])):
            return  # a preview, or a change whose rule still asks the instructor
        import automatic_codex as ac
        if (secret := env.get(ac.RUN_SECRET)) and ac.started_by_approved_run(root, tool, secret):
            return  # part of the change the instructor said yes to (#1159)
        with ac._locked(root):
            data = ac._load(root)
            ticket = data.pop("pass", None) or {}
            ac._save(root, data)
        ok = (ticket.get("tool") == tool
              and ticket.get("path") == argv[0]
              and ticket.get("args") == argv[1:]
              and all(env.get(key) == value for key, value in ticket.get("env", {}).items())
              and env.get("CB_COURSE_SWITCH") == ticket.get("course_switch")
              and time.time() - float(ticket.get("at") or 0) <= PASS_SECONDS)
        if ok and ticket.get("batch_nonce"):
            env["CANVAS_APPROVED_BATCH_NONCE"] = ticket["batch_nonce"]
        elif not ok and env.get("CANVAS_APPROVED_BATCH_NONCE"):
            ok = ac.consume_approved_batch(
                root, env["CANVAS_APPROVED_BATCH_NONCE"], tool, argv[0], argv[1:],
                env.get("CB_COURSE_SWITCH"))
        if ok:
            ac.note_approved_run(root, tool, env)
    except Exception:  # noqa: BLE001 - when it can't be checked, nothing changes
        ok = False
    if not ok:
        print("Stopped before changing Canvas: automatic mode is on, and its check in Codex "
              "didn't see this change, so nothing was changed. Tell the instructor in plain "
              "words what it would change and wait for their yes in a new message. If this "
              "keeps happening, Codex isn't running the toolkit's hooks: the instructor can "
              "trust them in /hooks and restart Codex, or turn automatic mode off.",
              file=sys.stderr)
        raise SystemExit(2)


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

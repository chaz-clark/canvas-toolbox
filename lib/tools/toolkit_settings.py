#!/usr/bin/env python3
"""toolkit_settings.py: see and change how the toolkit behaves in this course (#990).

One place for every setting an instructor can turn on or off:

  automatic-mode     a change they said yes to in chat reaches Canvas without a click
  automatic-updates  small toolkit updates install at the start of a session (#986)
  checks-without-asking  tools that only read, or only change files in the course folder,
                     and previews, run without asking (they never change Canvas)
  update-reminders   the question whether to update Canvas with waiting changes
  update-pings       an anonymous note to the toolkit's maintainer after an update
                     (one answer for every course folder on this computer)

Turning on one of the first three loosens a safeguard, so it waits on a permission prompt
only the instructor can click. Turning anything off never does. The AI
asks the instructor first, then runs this with their answer. Never answer for them.

This isn't about the course's own settings in Canvas (dates, late policy).

USAGE (from the course folder)
  uv run python lib/tools/toolkit_settings.py --status
  uv run python lib/tools/toolkit_settings.py --set automatic-updates on
  uv run python lib/tools/toolkit_settings.py --set automatic-updates off
  uv run python lib/tools/toolkit_settings.py --update    # at the start of a session, when
                                                          # update_reminder.py says to
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _automatic_updates as updates  # noqa: E402
import _update_ping as pings  # noqa: E402
import automatic_mode  # noqa: E402
import update_reminder  # noqa: E402

NAMES = ("automatic-mode", "automatic-updates", "checks-without-asking", "update-reminders", "update-pings")


def _since(on: bool, since: str | None) -> str:
    return "off" if not on else f"on since {since}" if since else "on"


def status(root: Path) -> list[str]:
    """Every setting in plain words, on or off, and since when."""
    mode = automatic_mode.is_on(root)
    auto = updates.load(root)
    ping = pings.load_choice() or {}
    reminders = update_reminder._state()
    from allow_learning import load_state
    checks = load_state(root).get("all") == "yes"
    lines = [
        f"Automatic mode: {_since(mode, automatic_mode.since(root))}. "
        + ("A change you say yes to in chat reaches Canvas without a click, one per message."
           if mode else "Every change to Canvas asks you for a click."),
        f"Automatic updates: {_since(updates.is_on(root), auto.get('since'))}. "
        + ("Small toolkit updates install at the start of a session; bigger ones ask you."
           if updates.is_on(root) else "You're asked before each toolkit update."),
        f"Update reminders: {_since(not reminders.get('off'), reminders.get('on_since'))}. "
        + ("You're not reminded when course changes are waiting for Canvas."
           if reminders.get("off") else
           "You're asked about course changes that are waiting for Canvas."),
        f"Update pings (every course folder on this computer): "
        f"{_since(ping.get('answer') == 'yes', ping.get('since'))}. "
        + ("Each update sends the maintainer an anonymous note." if ping.get("answer") == "yes"
           else "Nothing is sent."),
        f"Checks without asking: {_since(checks, None)}. Checks, refreshes and previews, "
        "which never change Canvas, " + ("run without asking you." if checks else
                             "ask you, unless you allowed one of them."),
    ]
    if os.environ.get("CB_UPDATE_PINGS_OFF"):
        lines.append("Update pings are held off on this computer (CB_UPDATE_PINGS_OFF is set).")
    if os.environ.get(updates.UPDATE_CHECK_OFF):
        lines.append(f"Toolkit updates aren't checked here ({updates.UPDATE_CHECK_OFF} is set).")
    return lines


def _set_updates(root: Path, on: bool) -> int:
    if not updates.turn(root, on):
        print("Automatic updates need a course folder kept with git; this one isn't, so you're "
              "still asked before each update. Nothing was changed.", file=sys.stderr)
        return 2
    codex = automatic_mode.refresh_codex_rules(root)
    print("Automatic updates are on for this course. Small toolkit updates install at the start "
          "of a session, and you'll hear what's new. Bigger ones, and any that add a tool that "
          "changes Canvas, still ask you. Say \"stop updating automatically\" to turn it off."
          if on else "Automatic updates are off. You're asked before each toolkit update.")
    if codex == "failed":
        print("In Codex, updates keep asking until the next toolkit update in this course.")
    elif on and codex != "not used":
        print("In Codex, this starts after Codex restarts.")
    return 0


def change(root: Path, name: str, on: bool) -> int:
    if name == "automatic-mode":
        return automatic_mode.main(["--on" if on else "--off"])
    if name == "automatic-updates":
        return _set_updates(root, on)
    if name == "checks-without-asking":
        import allow_learning
        return allow_learning.main(["--remember-all" if on else "--forget-all"])
    if name == "update-reminders":
        return update_reminder.main(["--on" if on else "--off"])
    import cb_update_pings
    return cb_update_pings.main(["--yes" if on else "--no"])


def main(argv: list[str] | None = None) -> int:
    from _env_loader import force_utf8_console
    force_utf8_console()
    # No shortened flags: the instructor's prompt matches the exact words (#1097).
    ap = argparse.ArgumentParser(prog="toolkit_settings.py", description=__doc__.split("\n\n")[0],
                                 allow_abbrev=False)
    from __toolbox_version__ import __version__
    ap.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--status", action="store_true", help="every setting, on or off, since when")
    g.add_argument("--set", nargs=2, metavar=("NAME", "on|off"),
                   help=f"turn one on or off: {', '.join(NAMES)}")
    g.add_argument("--update", action="store_true",
                   help="install a small toolkit update, when automatic updates are on")
    args = ap.parse_args(argv)
    root = automatic_mode._root()
    os.chdir(root)  # the reminders' notes are kept relative to the course folder
    if args.set:
        name, value = args.set
        if name not in NAMES or value not in ("on", "off"):
            ap.error(f"write it as: --set NAME on, or --set NAME off. Names: {', '.join(NAMES)}")
        return change(root, name, value == "on")
    if args.update:
        code, text = updates.update(root)
        print(text)
        return code
    print("\n".join(status(root)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

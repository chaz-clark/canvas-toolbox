#!/usr/bin/env python3
"""cb_update_pings.py — record the instructor's answer about update pings (#571).

An update ping tells the toolkit's maintainer, anonymously, that a course folder
moved to a new toolkit version: the old and new version, Mac/Windows/Linux, flat or
nested, and a random computer ID. Never names, courses or students. The answer
covers every course folder on this computer.

The AGENT asks the instructor in plain words first, then runs this with their
answer. Never answer for them.

    uv run python lib/tools/cb_update_pings.py --status
    uv run python lib/tools/cb_update_pings.py --yes     # they said yes
    uv run python lib/tools/cb_update_pings.py --no      # they said no (deletes the ID)
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _update_ping as up  # noqa: E402
try:
    from __toolbox_version__ import __version__  # noqa: E402
except ImportError:
    __version__ = "0.0.0+unknown"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Record the instructor's answer about "
                                 "anonymous update pings.")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--yes", action="store_true", help="the instructor said yes")
    g.add_argument("--no", action="store_true", help="the instructor said no")
    g.add_argument("--status", action="store_true", help="show the current answer")
    g.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    args = ap.parse_args(argv)
    if args.yes or args.no:
        up.save_choice(args.yes)
    choice = up.load_choice()
    if choice is None:
        print("Update pings: not asked yet, so nothing is sent.")
    elif choice["answer"] == "yes":
        print("Update pings: on, for every course folder on this computer. Each update "
              "that changes the toolkit version sends the old and new version, "
              "Mac/Windows/Linux, how the toolkit is installed, and a random number for "
              "this computer; nothing about the instructor, their courses or students. "
              "Turn off any time with --no.")
    else:
        print("Update pings: off. Nothing is sent, and this computer has no ID.")
    if os.environ.get("CB_UPDATE_PINGS_OFF"):
        print("CB_UPDATE_PINGS_OFF is set here, so nothing is sent whatever the answer.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Let the instructor paste their Canvas token into its settings file, not into chat (#462).

The token belongs in ~/.canvas/config: one file in the user's home folder, read by
every course folder, with owner-only permissions, and one the agent is stopped from
reading (grade_guardian). A course's .env holds only that course's settings
(CANVAS_COURSE_ID and the like), and the agent can read it, so the token doesn't go
there.

  uv run python lib/tools/cb_enter_token.py --open [--base-url https://school.instructure.com]
      Makes ~/.canvas/config if needed (an empty CANVAS_API_TOKEN line; anything
      already there is kept: only missing lines are added), sets owner-only
      permissions, and opens it in a plain system editor (TextEdit on a Mac, Notepad
      on Windows, a plain editor such as gedit on Linux), never in VS Code, whose AI
      extension can see open files. The agent then tells the instructor to paste
      the token after CANVAS_API_TOKEN=, save, and say "done".

  uv run python lib/tools/cb_enter_token.py --check
      Asks Canvas whether the token works (GET /api/v1/users/self). Prints only
      whether it worked, never the value.

The agent never asks for the token in chat. If one is pasted there anyway, it says
to revoke that token in Canvas and make a new one.
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _env_loader import GLOBAL_CONFIG, GLOBAL_KEYS, force_utf8_console, global_config_problems  # noqa: E402
from cb_secure_token import HEADER, _values, verify_token  # noqa: E402


# Plain editors only, never VS Code or another editor with an AI assistant in it.
_LINUX_EDITORS = ("gnome-text-editor", "gedit", "kate", "mousepad", "xed", "pluma", "leafpad")


def open_in_plain_editor(path: Path) -> str:
    """Open `path` in the system's plain text editor; return its name, or "" when
    none was found (the caller then gives the file's location instead)."""
    if sys.platform == "darwin":
        subprocess.run(["open", "-e", str(path)], check=False)    # always TextEdit
        return "TextEdit"
    if sys.platform == "win32":
        subprocess.Popen(["notepad.exe", str(path)])
        return "Notepad"
    for name in _LINUX_EDITORS:
        if shutil.which(name):
            subprocess.Popen([name, str(path)])
            return name
    return ""


_LINE = {k: re.compile(rf"^\s*(?:export\s+)?{k}\s*=(?P<v>.*)$", re.M) for k in GLOBAL_KEYS}


def _tighten(path: Path) -> bool:
    """Owner-only permissions. True when that worked."""
    if sys.platform != "win32":
        try:
            os.chmod(path, 0o600)
            return (path.stat().st_mode & 0o077) == 0
        except OSError:
            return False
    try:
        user = os.environ.get("USERNAME", "")
        done = subprocess.run(["icacls", str(path), "/inheritance:r", "/grant:r", f"{user}:F"],
                              capture_output=True, timeout=15)
        return done.returncode == 0 and bool(user)
    except (OSError, subprocess.SubprocessError):
        return False


def prepare_token_file(path: Path, base_url: str | None) -> bool:
    """Make sure the token file has a CANVAS_API_TOKEN line and a CANVAS_BASE_URL
    line, editing only what's missing: every other line, and any value already
    set, is kept as it was. An empty CANVAS_BASE_URL is filled from `base_url`.
    Returns whether the file is now owner-only."""
    path.parent.mkdir(parents=True, exist_ok=True)
    text = path.read_text(encoding="utf-8") if path.is_file() else HEADER
    changed = not path.is_file()
    if base_url:
        m = _LINE["CANVAS_BASE_URL"].search(text)
        if m and not m.group("v").strip():
            text = text[:m.start()] + f"export CANVAS_BASE_URL={base_url.rstrip('/')}" + text[m.end():]
            changed = True
    for key in GLOBAL_KEYS:
        if not _LINE[key].search(text):
            value = base_url.rstrip("/") if (key == "CANVAS_BASE_URL" and base_url) else ""
            text += ("" if text.endswith("\n") else "\n") + f"export {key}={value}\n"
            changed = True
    if changed:
        path.write_text(text, encoding="utf-8")
    return _tighten(path)


def cmd_open(base_url: str | None) -> int:
    path = GLOBAL_CONFIG
    private = prepare_token_file(path, base_url)
    editor = open_in_plain_editor(path)
    where = f"just opened in {editor}" if editor else f"is at {path} (open it in a plain text editor)"
    print(f"The token file {where}.")
    if not private:
        print("⚠ Its permissions couldn't be set to owner-only. Tell the instructor, and "
              "don't continue until that's sorted.")
    print("TELL THE INSTRUCTOR, in plain words:")
    print(f"  The token file {where}. In Canvas, go to Account → Settings → New Access")
    print("  Token, copy the token, paste it right after CANVAS_API_TOKEN= in that file,")
    print('  save, close it, and tell me "done". Please paste it there, not in chat.')
    if private:
        print("  (It lives in your own user folder, only your account can open it, and every")
        print("  course uses it. Each course's .env keeps just that course's settings, and")
        print("  the AI can read a .env, so a token never goes there.)")
    print("THEN: run cb_enter_token.py --check. Never ask for the token itself.")
    return 0


def cmd_check() -> int:
    for problem in global_config_problems():
        print(f"⚠ {problem}")
    values = _values(GLOBAL_CONFIG)
    token, base = values.get("CANVAS_API_TOKEN"), values.get("CANVAS_BASE_URL")
    if not token:
        print(f"The token line in the token file ({GLOBAL_CONFIG}) is still empty. Ask the "
              "instructor to paste it there and save (cb_enter_token.py --open shows it again).")
        return 1
    if not base:
        print("The Canvas address is missing. Ask the instructor for it (it isn't secret) "
              "and run cb_enter_token.py --open --base-url <address>.")
        return 1
    if verify_token(token, base):
        print("The Canvas token works. It was checked with Canvas and not shown.")
        return 0
    print("Canvas didn't accept the token. Ask the instructor to copy it again from "
          "Canvas (Account → Settings), paste it over the old one, and save.")
    return 1


def main(argv: list[str] | None = None) -> int:
    force_utf8_console()
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--open", action="store_true", help="open the token file for pasting")
    mode.add_argument("--check", action="store_true", help="check the token works")
    ap.add_argument("--base-url", default=None, help="Canvas address to fill in (not secret)")
    args = ap.parse_args(argv)
    return cmd_open(args.base_url) if args.open else cmd_check()


if __name__ == "__main__":
    sys.exit(main())

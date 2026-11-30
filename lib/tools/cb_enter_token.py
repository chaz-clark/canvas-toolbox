#!/usr/bin/env python3
"""Let the instructor give their Canvas token in a popup, never in chat (#462).

The token belongs in ~/.canvas/config: one file in the user's home folder, read by
every course folder, with owner-only permissions, and one the agent is stopped from
reading (grade_guardian). A course's .env holds only that course's settings
(CANVAS_COURSE_ID and the like), and the agent can read it, so the token doesn't go
there.

  uv run python lib/tools/cb_enter_token.py --popup [--base-url https://school.instructure.com]
      The way to enter a token. Opens a small password box on the instructor's own
      screen (the system dialog on a Mac, a password window on Windows, zenity or
      kdialog on Linux). The token they paste there is read by this script only:
      never printed, never put on a command line. It is checked with Canvas and,
      only if it works, saved to the token file (owner-only; every other line
      kept). No popup available: it says so, and --open is the fallback.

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


_DIALOG_TEXT = "Paste your Canvas token, then click Save."
_MAC = ('text returned of (display dialog "' + _DIALOG_TEXT + '" default answer "" '
        'with hidden answer with title "Canvas token" buttons {"Cancel", "Save"} '
        'default button "Save" with icon note giving up after 600)')
_WINDOWS = r"""
Add-Type -AssemblyName System.Windows.Forms
$f = New-Object Windows.Forms.Form -Property @{Text='Canvas token'; Width=420; Height=150;
     StartPosition='CenterScreen'; TopMost=$true; FormBorderStyle='FixedDialog'}
$l = New-Object Windows.Forms.Label -Property @{Text='DIALOG_TEXT'; Left=12; Top=12; Width=380}
$t = New-Object Windows.Forms.TextBox -Property @{Left=12; Top=36; Width=380; UseSystemPasswordChar=$true}
$b = New-Object Windows.Forms.Button -Property @{Text='Save'; Left=316; Top=70; DialogResult='OK'}
$f.Controls.AddRange(@($l, $t, $b)); $f.AcceptButton = $b
if ($f.ShowDialog() -eq 'OK') { [Console]::Out.Write($t.Text) }
""".replace("DIALOG_TEXT", _DIALOG_TEXT)


def ask_in_popup() -> tuple[str | None, str]:
    """(token or None, how it was asked). The token is read from the dialog's own
    output and returned, never printed. None when cancelled or no popup exists."""
    def run(cmd):
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=660)
        except (OSError, subprocess.SubprocessError):
            return None
        return r.stdout.strip() if r.returncode == 0 else None

    if sys.platform == "darwin":
        # `activate` brings the window to the front, so it can't open hidden behind others.
        return run(["osascript", "-e", "activate", "-e", _MAC]), "a popup"
    if sys.platform == "win32":
        return run(["powershell", "-NoProfile", "-STA", "-Command", _WINDOWS]), "a popup"
    if shutil.which("zenity"):
        return run(["zenity", "--password", "--title=Canvas token"]), "a popup"
    if shutil.which("kdialog"):
        return run(["kdialog", "--password", _DIALOG_TEXT, "--title", "Canvas token"]), "a popup"
    return None, ""


def save_token(path: Path, token: str, base_url: str | None) -> bool:
    """Put `token` on the token file's CANVAS_API_TOKEN line (every other line kept);
    return whether the file is owner-only."""
    prepare_token_file(path, base_url)
    text = path.read_text(encoding="utf-8")
    m = _LINE["CANVAS_API_TOKEN"].search(text)
    text = text[:m.start()] + f"export CANVAS_API_TOKEN={token}" + text[m.end():]
    path.write_text(text, encoding="utf-8")
    return _tighten(path)


def cmd_popup(base_url: str | None) -> int:
    base = (base_url or _values(GLOBAL_CONFIG).get("CANVAS_BASE_URL") or "").strip()
    if not base:
        print("The Canvas address is needed first. Ask the instructor for it (it isn't "
              "secret) and run cb_enter_token.py --popup --base-url <address>.")
        return 1
    print("TELL THE INSTRUCTOR: a small Canvas token window is opening on your screen. In "
          "Canvas, go to Account → Settings → New Access Token, copy the token, paste it in "
          "that window and click Save. Please paste it there, not in chat.")
    token, how = ask_in_popup()
    if not how:
        print("No popup is available on this computer. Use cb_enter_token.py --open instead.")
        return 1
    token = (token or "").strip()
    if not token:
        print("Nothing was saved: the window was closed or left empty (it closes itself after "
              "10 minutes). Run --popup again when the instructor is ready.")
        return 1
    if any(c.isspace() for c in token) or "=" in token:
        print("Nothing was saved: what was pasted doesn't look like a Canvas token (it has "
              "spaces or '='). Ask the instructor to copy just the token and try again.")
        return 1
    if not verify_token(token, base):
        print("Nothing was saved: Canvas didn't accept that token. Ask the instructor to copy "
              "it again from Canvas (Account → Settings) and run --popup again.")
        return 1
    private = save_token(GLOBAL_CONFIG, token, base)
    print(f"Saved: the Canvas token works and is in the token file ({GLOBAL_CONFIG}). It was "
          "never shown." + ("" if private else
                            " ⚠ Its permissions couldn't be set to owner-only; tell the instructor."))
    return 0


def main(argv: list[str] | None = None) -> int:
    force_utf8_console()
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--popup", action="store_true", help="ask for the token in a popup (the way to enter it)")
    mode.add_argument("--open", action="store_true", help="fallback: open the token file for pasting")
    mode.add_argument("--check", action="store_true", help="check the token works")
    ap.add_argument("--base-url", default=None, help="Canvas address (not secret)")
    args = ap.parse_args(argv)
    if args.popup:
        return cmd_popup(args.base_url)
    return cmd_open(args.base_url) if args.open else cmd_check()


if __name__ == "__main__":
    sys.exit(main())

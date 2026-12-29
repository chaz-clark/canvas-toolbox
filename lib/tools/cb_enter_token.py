#!/usr/bin/env python3
"""Let the instructor give their Canvas token in a popup, never in chat (#462).

The token belongs in ~/.canvas/config: one file in the user's home folder, read by
every course folder, with owner-only permissions, and one the agent is stopped from
reading (grade_guardian). A course's .env holds only that course's settings
(CANVAS_COURSE_ID and the like), and the agent can read it, so the token doesn't go
there.

  uv run python lib/tools/cb_enter_token.py --popup [--base-url https://school.instructure.com]
      The way to enter a token. Opens the token popup on the instructor's own screen
      (a password window: the system dialog on a Mac, a small window on Windows,
      zenity or kdialog on Linux). Tell the instructor first; run it in the
      background or with an 11-minute timeout, because the window waits up to 10
      minutes for them. The token they paste there is read by this script only:
      never printed, never put on a command line. It is checked with Canvas and,
      only if it works, saved to the token file (owner-only; every other line
      kept). With no --base-url and none saved, a first window asks for the Canvas
      address. No popup available: it says so, and --open is the fallback.

  uv run python lib/tools/cb_enter_token.py --open [--base-url https://school.instructure.com]
      Makes ~/.canvas/config if needed (an empty CANVAS_API_TOKEN line; anything
      already there is kept: only missing lines are added), sets owner-only
      permissions, and opens it in a plain system editor (TextEdit on a Mac, Notepad
      on Windows, a plain editor such as gedit on Linux), never in VS Code, whose AI
      extension can see open files. The agent then tells the instructor to paste
      the token after CANVAS_API_TOKEN=, save, and say "done".

  uv run python lib/tools/cb_enter_token.py --check
      Asks Canvas whether the token works (GET /api/v1/users/self). Prints only
      whether it worked and when it expires, never the value.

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
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _env_loader import GLOBAL_CONFIG, GLOBAL_KEYS, force_utf8_console, global_config_problems  # noqa: E402
from cb_secure_token import HEADER, _values, token_expiry, verify_token  # noqa: E402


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


WARN_DAYS = 7


def _day(when: datetime) -> str:
    day = when.astimezone()
    return f"{day:%A, %B} {day.day}"


def expiry_note() -> str | None:
    """At the start of a session: what to say when the saved token expires within a week.
    None otherwise, and when Canvas can't say; it never holds a session up for long."""
    values = _values(GLOBAL_CONFIG)
    token, base = values.get("CANVAS_API_TOKEN"), values.get("CANVAS_BASE_URL")
    # A course can have a token of its own, which the popup wouldn't replace.
    own = os.environ.get("CANVAS_API_TOKEN") or _values(Path(".env")).get("CANVAS_API_TOKEN")
    if not token or not base or (own and own != token):
        return None
    when = token_expiry(token, base, timeout=5)
    if when is None or not timedelta(0) < when - datetime.now(timezone.utc) <= timedelta(days=WARN_DAYS):
        return None
    return (f"The saved Canvas token expires on {_day(when)}. Ask the instructor: \"Your Canvas token "
            f"expires on {_day(when)}. Want to replace it now?\" On a yes, tell them a popup is opening "
            "for the new token (Canvas: Account → Settings → New Access Token), then run "
            f"cb_enter_token.py --popup --base-url {base} in the background. On a no, go on: it's "
            "asked again next session.")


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
        if when := token_expiry(token, base):
            print(f"It expires on {_day(when)}.")
        return 0
    print("Canvas didn't accept the token; it has probably expired. Tell the instructor a "
          f"token popup is about to open, then run cb_enter_token.py --popup --base-url {base} "
          "for them to paste a new one (Canvas: Account → Settings → New Access Token). Never "
          "ask for it in chat. No popup on this computer: --open, then --check.")
    return 1


_DIALOG_TEXT = ("Paste your Canvas token (Canvas: Account > Settings > New Access Token), "
                "then click Save.")
_MAC = ('text returned of (display dialog "' + _DIALOG_TEXT + '" default answer "" '
        'with hidden answer with title "Canvas token" buttons {"Cancel", "Save"} '
        'default button "Save" cancel button "Cancel" with icon note giving up after 600)')
_WINDOWS = r"""
Add-Type -AssemblyName System.Windows.Forms
$f = New-Object Windows.Forms.Form -Property @{Text='Canvas token'; Width=460; Height=160;
     StartPosition='CenterScreen'; TopMost=$true; FormBorderStyle='FixedDialog'}
$l = New-Object Windows.Forms.Label -Property @{Text='DIALOG_TEXT'; Left=12; Top=12; Width=420; Height=36}
$t = New-Object Windows.Forms.TextBox -Property @{Left=12; Top=52; Width=420; UseSystemPasswordChar=$true}
$b = New-Object Windows.Forms.Button -Property @{Text='Save'; Left=356; Top=84; DialogResult='OK'}
$f.Controls.AddRange(@($l, $t, $b)); $f.AcceptButton = $b
if ($f.ShowDialog() -eq 'OK') { [Console]::Out.Write($t.Text) } else { exit 3 }
""".replace("DIALOG_TEXT", _DIALOG_TEXT)
# The Canvas address, asked the same way on a computer that doesn't have it yet (#1111).
_ADDRESS_TEXT = ("Your Canvas address, as it shows in your browser "
                 "(for example https://school.instructure.com). Next you'll paste your token.")
_MAC_ADDRESS = (_MAC.replace(_DIALOG_TEXT, _ADDRESS_TEXT).replace('default answer ""', 'default answer "https://"')
                .replace("with hidden answer ", "").replace("Canvas token", "Canvas address").replace('"Save"', '"Next"'))
_WINDOWS_ADDRESS = (_WINDOWS.replace(_DIALOG_TEXT, _ADDRESS_TEXT.replace("'", "''"))
                    .replace("UseSystemPasswordChar=$true", "Text='https://'")
                    .replace("Canvas token", "Canvas address").replace("Text='Save'", "Text='Next'"))
# Exit codes that mean "the instructor cancelled" rather than "the window couldn't open".
_CANCEL = {"darwin": 1, "win32": 3, "zenity": 1, "kdialog": 1}


def _ask(mac: str, windows: str, linux: dict[str, list[str]]) -> tuple[str | None, str]:
    """(what they typed, status). status is "ok", "cancelled" (closed, timed out or left
    empty), "failed" (the window couldn't open) or "none" (no popup on this computer)."""
    def run(cmd, cancel_code):
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=660)
        except subprocess.TimeoutExpired:
            return None, "cancelled"
        except (OSError, subprocess.SubprocessError):
            return None, "failed"
        if r.returncode == 0:
            return r.stdout.strip(), "ok" if r.stdout.strip() else "cancelled"
        if r.returncode == cancel_code and (cancel_code != 1 or "-128" in r.stderr
                                            or sys.platform != "darwin"):
            return None, "cancelled"
        return None, "failed"

    if os.environ.get("CB_NO_POPUP"):   # for automated checks: no one is there to answer
        return None, "none"
    if sys.platform == "darwin":
        # `activate` brings the window to the front, so it can't open hidden behind others.
        return run(["osascript", "-e", "activate", "-e", mac], _CANCEL["darwin"])
    if sys.platform == "win32":
        return run(["powershell", "-NoProfile", "-STA", "-Command", windows], _CANCEL["win32"])
    for name, args in linux.items():
        if shutil.which(name):
            return run([name, *args], _CANCEL[name])
    return None, "none"


def ask_in_popup() -> tuple[str | None, str]:
    """(token, status), as `_ask`. The token is read from the window's own output, never printed."""
    return _ask(_MAC, _WINDOWS, {"zenity": ["--password", "--title=Canvas token"],
                                 "kdialog": ["--password", _DIALOG_TEXT, "--title", "Canvas token"]})


def ask_address_in_popup() -> tuple[str | None, str]:
    return _ask(_MAC_ADDRESS, _WINDOWS_ADDRESS, {
        "zenity": ["--entry", "--title=Canvas address", f"--text={_ADDRESS_TEXT}", "--entry-text=https://"],
        "kdialog": ["--inputbox", _ADDRESS_TEXT, "https://", "--title", "Canvas address"]})


def canvas_address(text: str) -> str:
    """The address from anything copied out of the browser (a course's link too), or ""."""
    text = text.strip()
    u = urlparse(text if "://" in text else "https://" + text)
    host = u.hostname or ""
    ok = u.scheme in ("http", "https") and "." in host and not re.search(r"[^\w.-]", host)
    if not ok:
        return ""
    # Always https: the token is sent there. (http only to this computer, for trials.)
    scheme = u.scheme if host == "127.0.0.1" else "https"
    return f"{scheme}://{u.netloc.rpartition('@')[2]}"


def save_token(path: Path, token: str, base_url: str | None) -> bool:
    """Put `token` on every CANVAS_API_TOKEN line of the token file (every other
    line kept). Refuses, writing nothing, when the file can't be made owner-only."""
    if not prepare_token_file(path, base_url):
        return False
    text = path.read_text(encoding="utf-8")
    text = _LINE["CANVAS_API_TOKEN"].sub(lambda m: f"export CANVAS_API_TOKEN={token}", text)
    path.write_text(text, encoding="utf-8")
    return _tighten(path)


def cmd_popup(base_url: str | None) -> int:
    saved = (_values(GLOBAL_CONFIG).get("CANVAS_BASE_URL") or "").strip().rstrip("/")
    given = (base_url or "").strip().rstrip("/")
    norm = lambda u: u.removeprefix("https://").removeprefix("http://").lower()  # noqa: E731
    if given and saved and norm(given) != norm(saved):
        print(f"The token file already has a different Canvas address ({saved}). Nothing was "
              "changed. Ask the instructor which is right; to change it, use --open.")
        return 1
    base = given or saved
    if not base:
        base = canvas_address(ask_address_in_popup()[0] or "")
    if not base:
        print("The Canvas address is needed first. Ask the instructor for it (it isn't "
              "secret) and run cb_enter_token.py --popup --base-url <address>.")
        return 1
    token, status = ask_in_popup()
    if status == "none":
        print("This computer has no token popup. Use cb_enter_token.py --open instead.")
        return 1
    if status == "failed":
        print("The token popup couldn't open here (for example over a remote connection). "
              "Nothing was saved. Use cb_enter_token.py --open instead.")
        return 1
    token = (token or "").strip()
    if not token:
        print("Nothing was saved: the token popup was cancelled, left empty, or closed itself "
              "after 10 minutes. Run --popup again when the instructor is ready.")
        return 1
    if any(c.isspace() for c in token) or "=" in token:
        print("Nothing was saved: what was pasted doesn't look like a Canvas token (it has "
              "spaces or '='). Ask the instructor to copy just the token and try again.")
        return 1
    if not verify_token(token, base):
        print("Nothing was saved: Canvas didn't accept that token. Ask the instructor to copy "
              "it again from Canvas (Account → Settings) and run --popup again.")
        return 1
    if not save_token(GLOBAL_CONFIG, token, base):
        print("Nothing was saved: the token file couldn't be made owner-only, so the token "
              "wasn't written to it. Tell the instructor.")
        return 1
    print(f"Saved: the Canvas token works and is in the token file ({GLOBAL_CONFIG}). It was "
          "never shown.")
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

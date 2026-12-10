"""Say in plain words when Canvas refuses the saved token, and how to get a new one in (#803).

Canvas tokens expire (about a month). Each tool used to fail its own way on the 401
that follows, from a traceback to "HTTP 401", and nothing said what to do. Every tool
that loads the course's settings (_env_loader.load_env) installs this watch: it notes a
refusal of the token by the course's Canvas address, and at exit prints one message
saying so and how to replace it: the token popup (cb_enter_token.py --popup), where the
instructor pastes a new token and it is checked and saved. Never the token file, never
the chat.

A refusal of the token is a 401 that carries `WWW-Authenticate` (or says "Invalid access
token"): checked against real Canvas (2026-12-10), a fake token and no token both get
that, while a valid token asking for something it may not see gets a 403 without the
header (some Canvas versions answer that 401, still without the header). A 403, a busy
or offline answer, and a 401 from any other address (GitHub, a catalog) say nothing.
The watch never changes a request's outcome, and the token is never printed.
"""
from __future__ import annotations

import atexit
import os
import sys
from pathlib import Path
from urllib.parse import urlsplit

_refused = False
_registered = False
_course_env_token = False


def _host(url: str) -> str:
    return (urlsplit(url if "://" in url else "https://" + url).hostname or "").lower()


def _token_refused(resp) -> bool:
    if resp.status_code != 401:
        return False
    return "WWW-Authenticate" in resp.headers or b"Invalid access token" in (resp.content or b"")


def _note(url: str, resp) -> None:
    global _refused
    base = os.environ.get("CANVAS_BASE_URL", "")
    if base and _token_refused(resp) and _host(url) == _host(base):
        _refused = True


def install(course_env_token: bool = False) -> None:
    """Watch this process's Canvas answers. course_env_token: the course's .env has
    its own token line, which wins over the token file the popup saves to."""
    global _registered, _course_env_token
    _course_env_token = _course_env_token or course_env_token
    try:
        from requests.adapters import HTTPAdapter
    except ImportError:
        return
    if not getattr(HTTPAdapter.send, "_token_watch", False):
        original = HTTPAdapter.send

        def send(self, request, **kwargs):
            resp = original(self, request, **kwargs)
            try:
                _note(request.url or "", resp)
            except Exception:  # noqa: BLE001 - the watch must never change a request
                pass
            return resp

        send._token_watch = True  # type: ignore[attr-defined]
        setattr(HTTPAdapter, "send", send)  # noqa: B010 (mypy refuses a plain assignment)
    if not _registered:
        atexit.register(report)
        _registered = True


def _popup_command() -> str:
    tool = Path(__file__).resolve().parent / "cb_enter_token.py"
    try:
        tool = tool.relative_to(Path.cwd())
    except ValueError:
        pass
    cmd = f"uv run python {tool.as_posix()} --popup"
    base = os.environ.get("CANVAS_BASE_URL", "").strip()
    return f"{cmd} --base-url {base}" if base else cmd


def report(stream=None) -> None:
    """Print the message if Canvas refused the token during this run."""
    if not _refused:
        return
    out = stream or sys.stderr
    if os.environ.get("CANVAS_API_TOKEN", "").strip():
        first = ("Canvas didn't accept the saved Canvas token; it has probably expired "
                 "(Canvas tokens last about a month).")
    else:
        first = "No Canvas token is saved yet, so Canvas refused the request."
    lines = [first]
    if _course_env_token:
        lines.append("This course's .env has its own CANVAS_API_TOKEN line, which wins "
                     "over the saved token. Delete that line first without showing it (it "
                     "holds the old token), or ask the instructor to, so the new one is used.")
    lines.append("To put a new one in: tell the instructor a token popup is about to open "
                 "for them to paste a new token (Canvas: Account > Settings > New Access Token), "
                 f"then run `{_popup_command()}` in the background or with an 11-minute "
                 "timeout. It checks the token with Canvas and saves it. Never ask for the "
                 "token in chat. Then check what already reached Canvas and try again "
                 "what didn't.")
    print("\n" + "\n".join(lines), file=out)

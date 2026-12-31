"""Opt-in update pings (#571): tell the maintainer, anonymously, that a course folder
moved to a new toolkit version.

Asked once per computer. The answer lives in ~/.canvas/update_pings.json (owner-only)
and covers every course folder on the computer; no answer means no. Only on a yes is
a random computer ID made, and only then is anything sent (never while
CB_UPDATE_PINGS_OFF is set, e.g. in test runs, CI or by an IT policy): one POST per version
change, holding exactly the old version, the new version, Mac/Windows/Linux, the
layout (flat or nested) and that ID. Nothing about the instructor, their courses or
their students. A no deletes the ID.

The last version seen is kept per course folder in `.git/canvas-toolbox-version`
(never tracked, like the update-check marker), so a ping goes out whichever way the
folder was updated, and only when the version actually changed.

Standard library only: cb_update must run under any Python (#560). Never raises:
a ping must never break an update. Best-effort with a short network timeout
(TIMEOUT_S per step); a failed send is retried on the next update.
"""
from __future__ import annotations

import json
import os
import platform
import time
import uuid
from pathlib import Path
from urllib import request

ENDPOINT = "https://canvas-toolbox-updates.tylerchaz5.workers.dev/update"
CHOICE_FILE = Path.home() / ".canvas" / "update_pings.json"
MARKER_NAME = "canvas-toolbox-version"
TIMEOUT_S = 3


def version_of(toolkit_root: Path) -> str:
    """The toolkit version in `toolkit_root/pyproject.toml`, or "" if unreadable."""
    import re
    try:
        text = (Path(toolkit_root) / "pyproject.toml").read_text(encoding="utf-8")
    except OSError:
        return ""
    m = re.search(r'^\s*version\s*=\s*"(\d+\.\d+\.\d+)"', text, re.MULTILINE)
    return m.group(1) if m else ""


def os_name(system: str | None = None) -> str:
    s = (system if system is not None else platform.system()).lower()
    return {"darwin": "mac", "windows": "windows", "linux": "linux"}.get(s, "other")


def load_choice() -> dict | None:
    """The recorded answer, or None if never asked (or the file is unreadable)."""
    try:
        data = json.loads(CHOICE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if data.get("answer") == "yes" and len(str(data.get("computer_id", ""))) == 32:
        return data
    if data.get("answer") == "no":
        return data
    return None


def save_choice(yes: bool) -> None:
    """Record the instructor's answer. A yes keeps (or makes) the random computer ID;
    a no deletes it."""
    CHOICE_FILE.parent.mkdir(parents=True, exist_ok=True)
    data = {"answer": "no"}
    if yes:
        old = load_choice() or {}
        data = {"answer": "yes", "computer_id": old.get("computer_id") or uuid.uuid4().hex,
                "since": old.get("since") or time.strftime("%Y-%m-%d")}
    tmp = CHOICE_FILE.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f)
    os.chmod(tmp, 0o600)
    os.replace(tmp, CHOICE_FILE)


def report_update(course_root: Path, to_version: str, layout: str, opener=None) -> str:
    """Send a ping if the instructor said yes and this folder's version changed.

    Returns: unasked / off / same-version / sent / failed / no-git / no-version."""
    if not to_version:
        return "no-version"
    try:
        git_dir = Path(course_root) / ".git"
        if not git_dir.is_dir():
            return "no-git"
        marker = git_dir / MARKER_NAME
        try:
            previous = marker.read_text(encoding="utf-8").strip()
        except OSError:
            previous = ""
        choice = load_choice()
        if os.environ.get("CB_UPDATE_PINGS_OFF"):
            # Off for this whole computer or run (test suites, CI, an IT policy),
            # whatever the instructor's answer.
            marker.write_text(to_version, encoding="utf-8")
            return "off"
        if choice is None or choice["answer"] == "no":
            marker.write_text(to_version, encoding="utf-8")
            return "unasked" if choice is None else "off"
        if previous == to_version:
            return "same-version"
        body = json.dumps({
            "computer_id": choice["computer_id"],
            "from_version": previous or "unknown",
            "to_version": to_version,
            "os": os_name(),
            "layout": layout,
        }).encode("utf-8")
        req = request.Request(ENDPOINT, data=body, method="POST", headers={
            "Content-Type": "application/json",
            "User-Agent": f"canvas-toolbox-update/{to_version}",
        })
        try:
            with (opener or request.urlopen)(req, timeout=TIMEOUT_S):
                pass
        except Exception:  # noqa: BLE001 — offline, blocked, slow: try next update
            return "failed"
        marker.write_text(to_version, encoding="utf-8")
        return "sent"
    except Exception:  # noqa: BLE001 — a ping must never break an update
        return "failed"


def status_lines(status: str, tools_prefix: str) -> list[str]:
    """What the update prints. `tools_prefix` is how this folder runs tools, e.g.
    'lib/tools/' (flat) or 'canvas-toolbox/lib/tools/' (nested)."""
    if status == "unasked":
        return [
            "update pings: not asked yet",
            "  ↳ AGENT: not now, and never together with another question. Once what "
            "they asked for is done, ask the instructor once, in plain words: \"Would you like to let "
            "the toolkit's maintainer know, anonymously, each time you update? It sends "
            "only the old and new toolkit version, Mac/Windows/Linux, how the toolkit is "
            "installed in the course folder, and a random number for this computer: never "
            "your name, your courses or your students. Your answer covers every course "
            f"folder on this computer, and you can change it any time.\" On a yes, run `uv run python {tools_prefix}cb_update_pings.py --yes`; "
            "on a no, `--no`. No answer means no; don't ask again this session.",
        ]
    labels = {"off": "off (the instructor said no)", "sent": "sent",
              "same-version": "on (no version change to report)",
              "failed": "on, but couldn't send this time (tried again next update)",
              "no-git": "skipped (this folder isn't a git repository)",
              "no-version": "skipped (couldn't read the toolkit version)"}
    return [f"update pings: {labels.get(status, status)}"]

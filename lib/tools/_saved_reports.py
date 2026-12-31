"""Reports about the toolkit that couldn't be sent yet, kept to be sent later (#978).

The instructor said yes to the exact text, and it was cleaned (names, emails, folders, tokens)
before it was saved, so a later session sends it without asking again. These wait for an
answer instead: one that may have arrived (sending it again could file it twice), one the
service refused, and one still unsent after 14 days.

One JSON file each in .canvas/saved_reports/, which git ignores. cb_report_bug.py keeps and
sends them; update_reminder.py --session-start sends what's waiting.
"""
from __future__ import annotations

import json
import time
import uuid
from pathlib import Path

from _canvas_retry import _never_sent as never_arrived

FOLDER = Path(".canvas/saved_reports")
ASK_AFTER = 14 * 86400
# At the start of a session, so nobody waits long for a service that's down.
_QUICK = 8
_HALFWAY = 300  # seconds: a report still being sent after this was left by a session that stopped
MAY_HAVE = "may have arrived already"


def keep(endpoint: str, payload: dict, why: str = "") -> Path:
    """why: empty when it certainly didn't arrive, else what to tell the instructor."""
    FOLDER.mkdir(parents=True, exist_ok=True)
    path = FOLDER / f"{uuid.uuid4().hex[:8]}.json"
    _write(path, {"kept": time.time(), "why": why, "endpoint": endpoint, "payload": payload})
    return path


def _write(path: Path, report: dict) -> None:
    path.write_text(json.dumps(report, indent=1), encoding="utf-8")


def why_unsent(status: int) -> str:
    """For a status that isn't a success: "" when it's certain nothing was filed and it can go
    by itself later, else what to tell the instructor."""
    if status in (429, 503):
        return ""
    return MAY_HAVE if status >= 500 else f"was refused by the report service (status {status})"


def waiting() -> list[tuple[Path, dict]]:
    """Every saved report, oldest first; one that can't be read is left out. One another
    session is sending is left out too, unless that session stopped halfway."""
    out = []
    for path in FOLDER.glob("*.json*"):
        try:
            report = json.loads(path.read_text(encoding="utf-8"))
            report["kept"], report["payload"]["body"], report["endpoint"]
            if path.suffix == ".sending":
                if time.time() - path.stat().st_mtime < _HALFWAY:
                    continue
                report["why"] = MAY_HAVE
        except (OSError, ValueError, KeyError, TypeError):
            continue
        out.append((path, report))
    return sorted(out, key=lambda r: r[1]["kept"])


def name(report: dict) -> str:
    payload = report["payload"]
    return f'"{payload["title"]}"' if payload.get("title") else f"the follow-up to #{payload.get('issue')}"


def reason(report: dict) -> str:
    """Why it waits for an answer; "" when it can go by itself."""
    if report.get("why"):
        return report["why"]
    return "hasn't gone in 14 days" if time.time() - report["kept"] > ASK_AFTER else ""


def send(all_of_them: bool = False, timeout: float = _QUICK) -> list[str]:
    """Send what's waiting and say what happened. Stops when the service can't take any.
    all_of_them: the instructor just said to send those that needed an answer too."""
    import requests
    from cb_report_bug import _post_to_worker
    said: list[str] = []
    why: str | None
    for path, report in waiting():
        if reason(report) and not all_of_them:
            continue
        mine = path.with_name(path.name.removesuffix(".sending") + ".sending")
        try:
            path.rename(mine)  # so another session doesn't send it too
            mine.touch()
        except OSError:
            continue
        try:
            status, answer = _post_to_worker(report["endpoint"], report["payload"], timeout)
        except requests.RequestException as e:
            status, answer, why = 0, {}, "" if never_arrived(e) else MAY_HAVE
        else:
            why = None if 200 <= status < 300 else why_unsent(status)
        if why is None:
            mine.unlink()
            number = (answer or {}).get("number") or report["payload"].get("issue")
            said.append(f"The report saved in an earlier session was sent: {name(report)}"
                        + (f" is #{number}." if number else "."))
            continue
        _write(mine, {**report, "why": why or report.get("why", "")})
        mine.rename(mine.with_name(mine.name.removesuffix(".sending")))
        if not 400 <= status < 500 or status == 429:
            break  # busy or down: the rest wait too
    return said


def question(run: str) -> str:
    """What to ask about the reports that wait for an answer; "" when there are none."""
    these = [r for _, r in waiting() if reason(r)]
    if not these:
        return ""
    return ("report(s) about the toolkit that wait for the instructor:\n"
            + "\n".join(f"  - {name(r)} {reason(r)}" for r in these)
            + "\n  ↳ AGENT: once what they asked for is done, tell the instructor which report and why, and "
              f"ask: send it again, or drop it? Send: `{run}cb_report_bug.py --send-saved`. Drop: "
              f"`{run}cb_report_bug.py --drop-saved`.")


def session_start_note(root: Path) -> str | None:
    if not FOLDER.is_dir():
        return None
    said = send()
    from _automatic_updates import _run_prefix
    if ask := question(_run_prefix(root)):
        said.append(ask)
    return "\n".join(said) or None

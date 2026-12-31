#!/usr/bin/env python3
"""Find turned-in work that still needs a look before final grades, across the course (#980).

It reads every published assignment students submit to, and lists each submission that is:

  - graded before the latest attempt: the student sent it again after the grade
  - not graded: no grade yet, or a quiz question still waits for one
  - scored 0, incomplete or blank, though something was turned in (a late penalty that
    took it to 0 counts)
  - marked missing in Canvas, though something was turned in

One line each, under the first that fits, with the others named: due and submitted dates
(late work marked), the score, the attempt, and a SpeedGrader link. Excused work, the Test
Student and anyone no longer active are left out; it says how many of those there were.

It remembers what it listed, so the next run puts what's new first and marks it. A line is
new again when its attempt, score or reason changes.

READ ONLY: nothing is changed in Canvas. Students are user IDs, never names. The report
goes in grading/end_of_term/, a folder that keeps itself out of git; only counts are printed.

  uv run python lib/tools/grader_end_of_term_check.py
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

try:
    from _env_loader import force_utf8_console, load_env
    load_env()
except ImportError:  # pragma: no cover
    def force_utf8_console() -> None:
        pass

import requests

import _canvas_retry as _cr
from assign_to_report import _get, _when
from canvas_course_guard import enforce as guard_enforce
from grader_comment_scan import _get_all, read_submissions
from grader_push import _env_canvas, classify_submission_state, fetch_active_filter

try:
    from __toolbox_version__ import __version__
except ImportError:  # pragma: no cover
    __version__ = "0.0.0+unknown"

_REPORT_DIR = Path("grading") / "end_of_term"
_NOTHING_TO_SUBMIT = {"none", "on_paper", "not_graded", "wiki_page"}
STALE, UNGRADED, ZERO, MISSING = REASONS = (
    "Graded before the latest attempt", "Not graded", "Scored 0, incomplete or blank", "Marked missing")


def reasons(sub: dict) -> list[str]:
    """Why a submission needs a look, the most telling first; [] when it doesn't."""
    if not sub.get("submitted_at") or sub.get("excused"):
        return []
    state = classify_submission_state(sub)
    waiting = state in ("ungraded", "rubric_filled") or sub.get("workflow_state") == "pending_review"
    # Work worth 0 points is only at zero when it's incomplete.
    blank = not sub.get("grade") or (sub.get("score") == 0 and sub.get("points_possible") != 0)
    return [why for why, true in (
        (STALE, state == "resubmitted"),
        (UNGRADED, waiting and state != "resubmitted"),
        (ZERO, not waiting and sub.get("grade") != "complete" and (blank or sub["grade"] == "incomplete")),
        (MISSING, bool(sub.get("missing")))) if true]


def key(sub: dict) -> str:
    """What makes a line new: another attempt, score or reason."""
    return "|".join(str(x) for x in (sub["assignment_id"], sub["user_id"], sub.get("attempt"),
                                     sub.get("score"), ",".join(reasons(sub))))


def report(found: list[dict], seen: set[str] | None, names: dict[int, dict], base: str, cid: str,
           tz: ZoneInfo | None) -> str:
    today = dt.date.today().isoformat()
    out = [f"# Turned-in work to look at before final grades, {today}", "",
           "Students by Canvas user ID. Kept out of git.", ""]
    again = seen is not None
    for new in ((True, False) if again else (True,)):
        part = [s for s in found if seen is None or (key(s) not in seen) is new]
        if again:
            out += [f"# {'New since the last run' if new else 'Listed before'} ({len(part)})", ""]
        for why in REASONS:
            rows = [s for s in part if reasons(s)[0] == why]
            if not rows:
                continue
            out += [f"## {why} ({len(rows)})", "",
                    "| Assignment | Student | Due | Submitted | Score | Attempt | Also | |",
                    "|---|---|---|---|---|---|---|---|"]
            for s in sorted(rows, key=lambda s: (names[s["assignment_id"]]["name"], s["user_id"])):
                a = names[s["assignment_id"]]
                score = "none" if s.get("score") is None else f"{s['score']:g}"
                name = str(a["name"]).replace("|", "/")
                out.append(
                    f"| {name} | {s['user_id']} | {_when(s.get('cached_due_date'), tz)} | "
                    f"{_when(s['submitted_at'], tz)}{' (late)' if s.get('late') else ''} | "
                    f"{score} of {a.get('points_possible') or 0:g} | {s.get('attempt') or 1} | "
                    f"{', '.join(r.lower() for r in reasons(s)[1:])} | "
                    f"[SpeedGrader]({base}/courses/{cid}/gradebook/speed_grader?assignment_id="
                    f"{s['assignment_id']}&student_id={s['user_id']}) |")
            out.append("")
    if not found:
        out.append("Nothing found.")
    return "\n".join(out) + "\n"


@_cr.stops_plainly
def main(argv: list[str] | None = None) -> int:
    force_utf8_console()
    ap = argparse.ArgumentParser(description="Find turned-in work with no grade, a zero, or a grade "
                                 "older than the latest attempt, across the course (read only).")
    ap.add_argument("--course-id", default=None, help="defaults to $CANVAS_COURSE_ID")
    ap.add_argument("--version", action="version", version=f"canvas-toolbox {__version__}")
    args = ap.parse_args(argv)
    tok, env_cid, base = _env_canvas()
    cid = args.course_id or env_cid
    if not (tok and base and cid):
        print("⛔ set CANVAS_API_TOKEN, CANVAS_BASE_URL, CANVAS_COURSE_ID (or --course-id). "
              "Nothing was checked.", file=sys.stderr)
        return 2
    headers = {"Authorization": f"Bearer {tok}"}
    guard_enforce(base, headers, cid, mode="read")
    api = f"{base}/api/v1/courses/{cid}"
    try:
        zone = _get(api, headers).get("time_zone")
        names = {a["id"]: a for a in _get_all(f"{api}/assignments", headers, {})
                 if a.get("published") and a.get("grading_type") != "not_graded"
                 and not set(a.get("submission_types") or ["none"]) <= _NOTHING_TO_SUBMIT}
        active, _inactive, test_id = fetch_active_filter(base, cid, headers)
        subs = read_submissions(api, headers, sorted(names), "rubric_assessment")
    except requests.RequestException as e:
        print(f"⛔ Canvas couldn't be read ({_cr.why_unread(e)}), so nothing was checked. "
              f"{_cr.next_step(e)}", file=sys.stderr)
        return 2
    try:
        tz: ZoneInfo | None = ZoneInfo(zone) if zone else None
    except Exception:  # noqa: BLE001 - an unknown zone shows dates in UTC
        tz = None
    for s in subs:
        s["points_possible"] = names[s["assignment_id"]].get("points_possible")
    listed = [s for s in subs if s.get("user_id") != test_id and reasons(s)]
    found = [s for s in listed if s["user_id"] in active]
    left_out = len(listed) - len(found)

    _REPORT_DIR.mkdir(parents=True, exist_ok=True)
    (_REPORT_DIR / ".gitignore").write_text("*\n", encoding="utf-8")
    memory = _REPORT_DIR / f".listed-{cid}.json"
    try:
        seen = set(json.loads(memory.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        seen = None  # the first run: everything is new, so nothing is marked
    path = _REPORT_DIR / f"{dt.date.today().isoformat()}.md"
    path.write_text(report(found, seen, names, base, cid, tz), encoding="utf-8")
    memory.write_text(json.dumps(sorted((seen or set()) | {key(s) for s in found})), encoding="utf-8")

    print(f"Read {len(names)} published assignment(s) students submit to. "
          f"{len(found)} submission(s) to look at"
          + (f", {sum(key(s) not in seen for s in found)} new since the last run" if seen is not None else "")
          + ". Nothing was changed in Canvas.")
    for why in REASONS:
        if n := sum(reasons(s)[0] == why for s in found):
            print(f"  {why}: {n}")
    if left_out:
        print(f"  Left out: {left_out} more by students who aren't active in the course now (after the "
              "course ends, Canvas can show everyone that way).")
    print(f"Report (user IDs, no names, kept out of git): {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

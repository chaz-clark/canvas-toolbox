#!/usr/bin/env python3
"""When the course opens and closes to students, and whether that's the course's date or the
term's (#932).

Answers "when does my course close?" with the date, the time and the time zone. Canvas uses
a section's dates when the section limits students to them, else the course's when the course
does, else the term's (L73). After the closing time students can't submit, even work whose
Until is none.

Read-only. A date shift for a new term can start from the term's start date shown here.

  uv run python lib/tools/course_dates.py

Known limit: a school can give students other dates than the term's own; Canvas shows those
only to its admins.

EXIT CODES
  0  dates printed      2  a setting is missing, or Canvas couldn't be read
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import requests

try:
    from _env_loader import force_utf8_console, load_env
    load_env()
except ImportError:  # pragma: no cover
    def force_utf8_console() -> None:
        pass

import _canvas_retry as _cr
import _course_dates as cd
from assign_to_report import _get, _get_all, _when
from canvas_course_guard import enforce as guard_enforce
from grader_push import _env_canvas

try:
    from __toolbox_version__ import __version__
except ImportError:  # pragma: no cover
    __version__ = "0.0.0+unknown"

SOON = timedelta(days=14)


def describe(course: dict, sections: list[dict], tz: ZoneInfo | None, now: datetime) -> str:
    """The answer in plain words."""
    zone = f" ({course.get('time_zone')} time)" if tz else " (UTC)"
    dates = cd.course_wide(course)

    def says(d: dict, who: str) -> str:
        end = cd._dt(d["end"])
        closes = (f"{who} {'closed' if end <= now else 'closes'} to students {_when(d['end'], tz)}{zone}"
                  if end else f"{who} has no closing date, so it stays open")
        return f"{closes}. That comes from {d['from']}."

    lines = [says(dates, f'"{course.get("name")}"'), f"Opens: {_when(dates['start'], tz)}." if dates["start"] else "It has no opening date."]
    term = course.get("term") or {}
    if dates["from"] == "the course's own dates":
        runs = (f"runs {_when(term.get('start_at'), tz)} to {_when(term.get('end_at'), tz)}"
                if term.get("start_at") or term.get("end_at") else "has no dates")
        lines.append(f'The term "{term.get("name")}" {runs}; this course doesn\'t follow it.')
    elif course.get("start_at") or course.get("end_at"):
        lines.append(f"The course also shows its own dates ({_when(course.get('start_at'), tz)} to "
                     f"{_when(course.get('end_at'), tz)}), but it isn't set to limit students to them, so "
                     "the term's dates are the ones that count.")
    for s in cd.own_sections(sections):
        lines.append(says({"start": s.get("start_at"), "end": s.get("end_at"), "from": "the section's own dates"},
                          f'The section "{s.get("name")}"'))
    if course.get("workflow_state") == "unpublished":
        lines.append("The course isn't published, so students can't see it yet.")
    elif course.get("workflow_state") == "completed" or course.get("concluded"):
        lines.append("The course is concluded in Canvas, so students can't submit.")
    else:
        own = cd.own_sections(sections)
        whose = "Students in other sections" if own else "Students"
        can = {True: "can submit now, where the work itself is open.", False: "can't submit now."}
        lines.append(f"{whose} {can[cd.open_now(course, dates, now)]}")
        lines += [f'Students in "{s.get("name")}" {can[cd.open_now(course, {"start": s.get("start_at"), "end": s.get("end_at")}, now)]}'
                  for s in own]
    end = cd._dt(dates["end"])
    if end and end - now < SOON:
        lines.append("Before copying this course to a new term, check it for one student's Assign-to cards "
                     "(assign_to_student_cards.py).")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    force_utf8_console()
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--version", action="version", version=f"canvas-toolbox {__version__}")
    ap.add_argument("--course-id", default=None, help="defaults to $CANVAS_COURSE_ID")
    args = ap.parse_args(argv)
    tok, env_cid, base = _env_canvas()
    cid = args.course_id or env_cid
    if not (tok and base and cid):
        print("⛔ set CANVAS_API_TOKEN, CANVAS_BASE_URL, CANVAS_COURSE_ID (or --course-id).", file=sys.stderr)
        return 2
    headers = {"Authorization": f"Bearer {tok}"}
    api = f"{base}/api/v1/courses/{cid}"
    guard_enforce(base, headers, cid, mode="read")
    try:
        course = _get(api, headers, {"include[]": ["term", "concluded"]})
        sections = _get_all(f"{api}/sections", headers)
    except requests.RequestException as e:
        print(f"⛔ Canvas couldn't be read ({_cr.why_unread(e)}). Try again in a minute.", file=sys.stderr)
        return 2
    try:
        tz: ZoneInfo | None = ZoneInfo(course["time_zone"]) if course.get("time_zone") else None
    except Exception:  # noqa: BLE001 - an unknown zone shows UTC
        tz = None
    print(describe(course, sections, tz, datetime.now(timezone.utc)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

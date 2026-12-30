#!/usr/bin/env python3
"""Who each assignment is assigned to, and the dates each group of students gets (#885).

When a student says they can't see or open an assignment, the assignment's own
dates aren't the whole story: Canvas's "Assign to" can limit it to some students,
and an override (for a section, a group or some students) gives them other dates,
which win over the assignment's own. This report shows, for each chosen assignment:

  - whether it's assigned to everyone, or only to the students in its overrides;
  - its own Due, Available from and Until (read as the assignment's own, never one
    student's: lesson L39);
  - each override: who (a section by name with its student count, a group, a number
    of students, or nobody) and its dates, with a mark on any override that closes
    before the assignment's own Until;
  - for one whose own Until is none, when the course closes, since that's the real
    cutoff (#932; course_dates.py says more);
  - for an assignment from an external tool, a reminder that the tool's own due
    date can still close the work.

Read-only. Never prints a student's name or user ID: students are counted.

Choose assignments by id, by module (title or id) or by title start, any mix:
  uv run python lib/tools/assign_to_report.py --assignment-id 123,456
  uv run python lib/tools/assign_to_report.py --module "Week 3"
  uv run python lib/tools/assign_to_report.py --title-prefix "2 --" --title-prefix "3 --"
  uv run python lib/tools/assign_to_report.py --title-prefix "2 --" --format json

Not shown: dates set on a module's own Assign to (Canvas doesn't return them with
the assignment's overrides).

EXIT CODES
  0  report printed      2  nothing chosen, or Canvas couldn't be read
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

import requests

try:
    from _env_loader import force_utf8_console, load_env
    load_env()
except ImportError:  # pragma: no cover
    def force_utf8_console() -> None:
        pass

import _canvas_retry as _cr
import _course_dates
from _assign_to_cards import override_who
from canvas_course_guard import enforce as guard_enforce
from grader_push import _env_canvas

try:
    from __toolbox_version__ import __version__
except ImportError:  # pragma: no cover
    __version__ = "0.0.0+unknown"

_TIMEOUT = 60
DATES = (("due_at", "Due"), ("unlock_at", "Available from"), ("lock_at", "Until"))


def _get_all(url: str, headers: dict, params: dict | None = None) -> list:
    """Every page of a Canvas list, following the Link header."""
    out: list = []
    params = {**(params or {}), "per_page": 100}
    seen: set[str] = set()
    nxt: str | None = url
    while nxt and nxt not in seen:
        seen.add(nxt)
        r = _read(nxt, headers, params)
        page = r.json()
        out += page if isinstance(page, list) else [page]
        nxt = r.links.get("next", {}).get("url")
        params = None
    return out


def _read(url: str, headers: dict, params: dict | None = None) -> requests.Response:
    """One GET, through the retry rules; the only call this tool sends."""
    r = _cr.request("GET", url, headers=headers, params=params, timeout=_TIMEOUT,
                    client=requests)
    r.raise_for_status()
    return r


def _get(url: str, headers: dict, params: dict | None = None) -> dict:
    return _read(url, headers, params).json()


# --- choosing assignments --------------------------------------------------------

def read_assignments(api: str, headers: dict) -> list[dict]:
    """Every assignment with its overrides, each with its own dates (L39)."""
    return _get_all(f"{api}/assignments", headers,
                    {"include[]": "overrides", "override_assignment_dates": "false"})


def module_assignment_ids(api: str, headers: dict, modules: list[str],
                          assignments: list[dict]) -> tuple[set[int], list[str]]:
    """The assignment ids in the named modules (by title, any case, or id), and the
    names that matched no module."""
    mods = _get_all(f"{api}/modules", headers)
    by_quiz = {a.get("quiz_id"): a["id"] for a in assignments if a.get("quiz_id")}
    by_topic = {(a.get("discussion_topic") or {}).get("id"): a["id"] for a in assignments
                if (a.get("discussion_topic") or {}).get("id")}
    ids: set[int] = set()
    missing = []
    for want in modules:
        hit = [m for m in mods if str(m.get("id")) == want.strip()
               or (m.get("name") or "").strip().casefold() == want.strip().casefold()]
        if not hit:
            missing.append(want)
        for m in hit:
            for item in _get_all(f"{api}/modules/{m['id']}/items", headers):
                cid, kind = item.get("content_id"), item.get("type")
                aid = (cid if kind == "Assignment" else by_quiz.get(cid) if kind == "Quiz"
                       else by_topic.get(cid) if kind == "Discussion" else None)
                if aid:
                    ids.add(int(aid))
    return ids, missing


def choose(assignments: list[dict], ids: set[int], prefixes: list[str]) -> list[dict]:
    """The assignments chosen by id (or module) or title start, in Canvas's order."""
    return [a for a in assignments if int(a["id"]) in ids
            or any((a.get("name") or "").startswith(p) for p in prefixes)]


# --- describing -----------------------------------------------------------------

def sections(api: str, headers: dict) -> dict[int, tuple[str, int | None]]:
    """{section id: (name, how many students)}."""
    return {int(s["id"]): (s.get("name") or f"section {s['id']}", s.get("total_students"))
            for s in _get_all(f"{api}/sections", headers, {"include[]": "total_students"})}


def _when(value: str | None, tz: ZoneInfo | None) -> str:
    if not value:
        return "none"
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return value
    if tz is not None:
        dt = dt.astimezone(tz)
    return dt.strftime("%a %b %-d %Y, %-I:%M %p") if sys.platform != "win32" else \
        dt.strftime("%a %b %d %Y, %I:%M %p")


def _earlier(a: str | None, b: str | None) -> bool:
    """Whether Until `a` closes before Until `b` (none = never closes)."""
    if not a:
        return False
    if not b:
        return True
    return datetime.fromisoformat(a.replace("Z", "+00:00")) < \
        datetime.fromisoformat(b.replace("Z", "+00:00"))


def report(a: dict, secs: dict, tz: ZoneInfo | None = None,
           course_students: int | None = None) -> dict:
    """One assignment's Assign to, as data (the --format json shape)."""
    overrides = []
    for o in a.get("overrides") or []:
        kind, who = override_who(o, secs)
        overrides.append({
            "id": o.get("id"), "kind": kind, "who": who,
            "students": len(o.get("student_ids") or []) if "student_ids" in o else None,
            **{k: o.get(k) for k, _ in DATES if k in o},
            "closes_earlier": "lock_at" in o and _earlier(o.get("lock_at"), a.get("lock_at")),
        })
    only = bool(a.get("only_visible_to_overrides"))
    in_sections = sum(secs.get(int(o["course_section_id"]), ("", 0))[1] or 0
                      for o in {int(o["course_section_id"]): o for o in a.get("overrides") or []
                                if o.get("course_section_id")}.values())
    if only:
        effective = "only the students in its overrides can see it"
    elif any(o.get("course_id") for o in a.get("overrides") or []) or (
            course_students and in_sections >= course_students):
        effective = ("every student is in an override, so the assignment's own dates "
                     "apply to no one")
    else:
        effective = "students not in an override get the assignment's own dates"
    return {
        "id": a["id"], "title": a.get("name"), "published": a.get("published"),
        "assigned_to": "only the students in its overrides" if only else "everyone",
        **{k: a.get(k) for k, _ in DATES},
        "overrides": overrides,
        "effective": effective,
        "external_tool": ("external_tool" in (a.get("submission_types") or [])
                          and not a.get("is_quiz_lti_assignment")),  # a New Quiz isn't
    }


def course_closes(course: dict, own: list[dict], tz: ZoneInfo | None) -> str:
    """When work whose Until is none really closes; `own` is the sections with their own dates."""
    dates = _course_dates.course_wide(course)
    if dates["end"]:
        says = f"it closes with the course, {_when(dates['end'], tz)} (from {dates['from']})"
    else:
        says = "the course has no closing date, so students can keep submitting"
    names = ", ".join(f'"{s.get("name")}"' for s in own)
    return says + (f"; {names} has its own dates (course_dates.py shows them)" if own else "")


def describe(r: dict, tz: ZoneInfo | None = None, closes: str = "") -> str:
    """One assignment's report in plain words."""
    n = len(r["overrides"])
    lines = [f'"{r["title"]}" (assignment {r["id"]}{", unpublished" if not r["published"] else ""}): '
             f"assigned to {r['assigned_to']}"
             + (f", with {n} override{'' if n == 1 else 's'}" if n else ", no overrides")]
    own = ", ".join(f"{label} {_when(r.get(k), tz)}" for k, label in DATES)
    lines.append(f"  Its own dates{' (for everyone not in an override)' if r['assigned_to'] == 'everyone' else ''}: {own}")
    if closes and not r.get("lock_at"):
        lines.append(f"  Its own Until is none: {closes}.")
    for o in r["overrides"]:
        dates = ", ".join(f"{label} {_when(o[k], tz)}" for k, label in DATES if k in o)
        lines.append(f"  Override for {o['who']}: {dates or 'the assignment’s own dates'}"
                     + ("  ⚠ closes before the assignment's own Until" if o["closes_earlier"] else ""))
    lines.append(f"  So: {r['effective']}.")
    if r["external_tool"]:
        lines.append("  This work is in an external tool: its own due date can still close "
                     "it when Canvas shows it open.")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    force_utf8_console()
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--version", action="version", version=f"canvas-toolbox {__version__}")
    ap.add_argument("--assignment-id", default="", help="assignment ids, separated by commas")
    ap.add_argument("--module", action="append", default=[],
                    help="a module's title or id (repeat for more)")
    ap.add_argument("--title-prefix", action="append", default=[],
                    help="assignments whose title starts with this (repeat for more)")
    ap.add_argument("--course-id", default=None, help="defaults to $CANVAS_COURSE_ID")
    ap.add_argument("--format", choices=("text", "json"), default="text")
    args = ap.parse_args(argv)
    try:
        ids = {int(x) for x in args.assignment_id.split(",") if x.strip()}
    except ValueError:
        print("⛔ --assignment-id takes assignment ids, e.g. 123,456.", file=sys.stderr)
        return 2
    if not (ids or args.module or args.title_prefix):
        print("⛔ Choose the assignments: --assignment-id, --module or --title-prefix.",
              file=sys.stderr)
        return 2
    tok, env_cid, base = _env_canvas()
    cid = args.course_id or env_cid
    if not (tok and base and cid):
        print("⛔ set CANVAS_API_TOKEN, CANVAS_BASE_URL, CANVAS_COURSE_ID (or --course-id).",
              file=sys.stderr)
        return 2
    headers = {"Authorization": f"Bearer {tok}"}
    api = f"{base}/api/v1/courses/{cid}"
    guard_enforce(base, headers, cid, mode="read")
    try:
        assignments = read_assignments(api, headers)
        missing: list[str] = []
        if args.module:
            mod_ids, missing = module_assignment_ids(api, headers, args.module, assignments)
            ids |= mod_ids
        chosen = choose(assignments, ids, args.title_prefix)
        secs = sections(api, headers) if any(
            o.get("course_section_id") for a in chosen for o in a.get("overrides") or []) else {}
        course = _get(api, headers, {"include[]": ["total_students", "term"]})
        own = _course_dates.own_sections(_get_all(f"{api}/sections", headers)) if any(
            not a.get("lock_at") for a in chosen) else []
        tz_name, course_students = course.get("time_zone"), course.get("total_students")
    except requests.RequestException as e:
        print(f"⛔ Canvas couldn't be read ({_cr.why_unread(e)}). "
              "Try again in a minute.", file=sys.stderr)
        return 2
    try:
        tz = ZoneInfo(tz_name) if tz_name else None
    except Exception:  # noqa: BLE001 - an unknown zone shows Canvas's own times
        tz = None
    for m in missing:
        print(f'No module is called "{m}".', file=sys.stderr)
    found = {int(a["id"]) for a in chosen}
    if not args.module:
        for aid in sorted(ids - found):
            print(f"No assignment {aid} in this course.", file=sys.stderr)
    reports = [report(a, secs, tz, course_students) for a in chosen]
    if args.format == "json":
        print(json.dumps(reports, indent=2, ensure_ascii=False))
    else:
        closes = course_closes(course, own, tz)
        print("\n\n".join(describe(r, tz, closes) for r in reports) if reports
              else "No assignment matched.")
        flagged = sum(1 for r in reports for o in r["overrides"] if o["closes_earlier"])
        if flagged:
            print(f"\n⚠ {flagged} override(s) close before their assignment's own Until: "
                  "the students in them can't submit after that.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""List every Assign-to card besides the Everyone card, and remove the ones for one or a few
students (#991).

Late grace, extensions and reopened work leave a card on an assignment. Before a course is
used for a new term, those cards are stale: they hold a former student's dates, and a new
date set on the assignment doesn't change them. This lists the cards on every assignment,
quiz and graded discussion (or the ones chosen), and with --apply removes the students'
cards. A section's or a group's card stays unless asked.

Preview by default (read-only): each card, who it's for and its dates, and which would be
removed. --apply removes them, reads each item back and reports Done / Not done / Unsure.

  uv run python lib/tools/assign_to_student_cards.py
  uv run python lib/tools/assign_to_student_cards.py --title-prefix "Week 3" --apply
  uv run python lib/tools/assign_to_student_cards.py --include-groups --apply

A removed card can't be brought back: Canvas doesn't keep it. The students in it get the
Everyone card's dates. Work assigned only through its cards has no Everyone card to fall back
to: a student whose card goes loses the work unless a card that stays covers them, and with the
last card gone it's assigned to no one. A card that takes the work away from a student
(an exemption) gives it back when removed.

Not looked at: practice quizzes and ungraded surveys, ungraded discussions, pages, and a
module's own Assign to. Students are counted, never named.

After --apply in a course folder, refresh the course from Canvas (canvas_refresh.py).

EXIT CODES
  0  list printed, or every card removed
  1  a card not removed, unsure, or not tried
  2  a setting is missing, nothing matched, or Canvas couldn't be read
"""
from __future__ import annotations

import argparse
import sys
import time as _time
from zoneinfo import ZoneInfo

import requests

try:
    from _env_loader import force_utf8_console, load_env
    load_env()
except ImportError:  # pragma: no cover
    def force_utf8_console() -> None:
        pass

import _canvas_retry as _cr
from _write_flag import add_write_flag
from assign_to_dates import LABEL, READ_AGAIN, apply_step, landed, read_back
from assign_to_report import _get, _when, choose, override_who, read_assignments, sections
from canvas_course_guard import enforce as guard_enforce
from grader_push import _env_canvas

try:
    from __toolbox_version__ import __version__
except ImportError:  # pragma: no cover
    __version__ = "0.0.0+unknown"


def kind_of(o: dict) -> str:
    """Whose card it is: "section", "group", "course" or "students" (also one with nobody
    left in it). An unassign card counts as the kind of who it covers."""
    for key, kind in (("course_section_id", "section"), ("group_id", "group"), ("course_id", "course")):
        if o.get(key):
            return kind
    return "students" if "student_ids" in o else "other"


def describe(a: dict, going: set[str], secs: dict, tz: ZoneInfo | None) -> list[str]:
    """One item's cards; what removing them does to the students in them."""
    lines = [f'"{a.get("name")}" (assignment {a["id"]}{"" if a.get("published") else ", unpublished"})']
    cards = a.get("overrides") or []
    for o in cards:
        who = override_who(o, secs)[1]
        if o.get("unassign_item") and "student_ids" in o:
            n = len(o["student_ids"] or [])
            who = f"{n} student{'' if n == 1 else 's'} who don't have this work"
        dates = ", ".join(f"{LABEL[k]} {_when(o[k], tz)}" for k in LABEL if k in o)
        gone = kind_of(o) in going
        note = " → removed" + (", so they get this work" if o.get("unassign_item") else "") if gone else " (stays)"
        lines.append(f"  {who[:1].upper()}{who[1:]}: {dates or 'no dates of its own'}{note}")
    leaving = [o for o in cards if kind_of(o) in going and not o.get("unassign_item")]
    if a.get("only_visible_to_overrides") and leaving:
        lines.append("  ⚠️ It's assigned only through these cards, so " + (
            "afterwards it's assigned to no one." if all(kind_of(o) in going for o in cards)
            else "those students lose this work unless a card that stays covers them."))
    return lines


def main(argv: list[str] | None = None) -> int:
    force_utf8_console()
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--version", action="version", version=f"canvas-toolbox {__version__}")
    ap.add_argument("--assignment-id", default="", help="only these assignment ids, separated by commas")
    ap.add_argument("--title-prefix", action="append", default=[],
                    help="only work whose title starts with this (repeat for more)")
    ap.add_argument("--include-groups", action="store_true", help="remove groups' cards too")
    ap.add_argument("--include-sections", action="store_true", help="remove sections' cards too")
    ap.add_argument("--course-id", default=None, help="defaults to $CANVAS_COURSE_ID")
    add_write_flag(ap, "--apply", action="store_true", help="remove the cards and read back (else list)")
    ap.add_argument("--allow-enrolled", action="store_true",
                    help="change a course with students: after a plain yes to the "
                         "question the preview prints, for this change only")
    args = ap.parse_args(argv)
    try:
        ids = {int(x) for x in args.assignment_id.split(",") if x.strip()}
    except ValueError:
        print("⛔ --assignment-id takes assignment ids, e.g. 123,456. Nothing was changed.", file=sys.stderr)
        return 2
    tok, env_cid, base = _env_canvas()
    cid = args.course_id or env_cid
    if not (tok and base and cid):
        print("⛔ set CANVAS_API_TOKEN, CANVAS_BASE_URL, CANVAS_COURSE_ID (or --course-id).", file=sys.stderr)
        return 2
    headers = {"Authorization": f"Bearer {tok}"}
    api = f"{base}/api/v1/courses/{cid}"
    guard_enforce(base, headers, cid, mode="write" if args.apply else "preview", allow_override=args.allow_enrolled)
    try:
        course = _get(api, headers, {"include[]": "total_students"})
        everything = read_assignments(api, headers)
        chosen = choose(everything, ids, args.title_prefix) if ids or args.title_prefix else everything
        with_cards = [a for a in chosen if a.get("overrides")]
        secs = sections(api, headers) if any(
            o.get("course_section_id") for a in with_cards for o in a["overrides"]) else {}
    except requests.RequestException as e:
        print(f"⛔ Canvas couldn't be read ({_cr.why_unread(e)}). Nothing was changed.", file=sys.stderr)
        return 2
    lost = sorted(ids - {int(a["id"]) for a in chosen})
    if lost or not chosen:
        print(f"No assignment matched{': ' + ', '.join(map(str, lost)) if lost else ''}. Nothing was changed.",
              file=sys.stderr)
        return 2
    try:
        tz: ZoneInfo | None = ZoneInfo(course["time_zone"]) if course.get("time_zone") else None
    except Exception:  # noqa: BLE001 - an unknown zone shows Canvas's own times
        tz = None

    going = {"students"} | ({"group"} if args.include_groups else set()) | (
        {"section"} if args.include_sections else set())
    print(f'Course {cid}, "{course.get("name")}": {len(with_cards)} of {len(chosen)} assignments, quizzes and '
          "graded discussions have Assign-to cards besides the Everyone card.")
    for a in with_cards:
        print("\n" + "\n".join(describe(a, going, secs, tz)))
    todo = [(a, [o for o in a["overrides"] if kind_of(o) in going]) for a in with_cards]
    todo = [(a, cards) for a, cards in todo if cards]
    total = sum(len(cards) for _, cards in todo)
    print("\nNot looked at: practice quizzes and ungraded surveys, ungraded discussions, pages, and modules' "
          "own Assign to.")
    if not todo:
        print("No Assign-to card to remove.")
        return 0
    if not args.apply:
        print(f"Preview only. --apply removes {total} Assign-to card(s). They can't be brought back"
              + (", and the students in them lose these dates right away." if course.get("total_students") else "."))
        return 0

    done, problems, silent = 0, [], 0
    for a, cards in todo:
        if silent == 3:  # Canvas isn't answering: don't keep going
            problems.append(f'Not tried: "{a.get("name")}": {len(cards)} Assign-to card(s)')
            continue
        steps = [{"target": "override", "id": o["id"], "action": "remove", "override": o} for o in cards]
        sent = [apply_step(api, headers, a, s) for s in steps]
        after = read_back(api, headers, a["id"])
        for wait in READ_AGAIN:  # Canvas can show a change a little late
            if all(landed(s, after) for s in steps):
                break
            _time.sleep(wait)
            after = read_back(api, headers, a["id"])
        silent = silent + 1 if after is None else 0
        ok = sum(landed(s, after) for s in steps)
        done += ok
        if after is None:
            problems.append(f'Unsure: "{a.get("name")}": {len(cards)} Assign-to card(s) (couldn\'t read it back)')
        elif ok < len(cards):
            why = "Canvas refused it" if "refused" in sent else "Canvas still shows it"
            problems.append(f'Not done: "{a.get("name")}": {len(cards) - ok} Assign-to card(s) ({why})')
    print(f"\nDone: {done} of {total} Assign-to card(s) removed.")
    for line in problems:
        print(f"  - {line}")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())

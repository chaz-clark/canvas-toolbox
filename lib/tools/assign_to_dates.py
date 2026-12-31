#!/usr/bin/env python3
"""Set the Until, the due date, or both on chosen assignments and on every override (#886).

An override's dates win over the assignment's own: a section override that covers
every student, carried over by a course copy, can keep work closed while the
assignment's own Until says it's open. This sets the new Until (and, with --due,
the due date) on the assignment AND on every override that sets its own, so what
students get is what was asked for.

Preview by default (read-only): what each assignment and override has now, and what
would change. --apply makes the change, reads it back and reports Done / Not done /
Unsure for each.

  uv run python lib/tools/assign_to_dates.py --title-prefix "2 --" --until "2026-12-17 23:59"
  uv run python lib/tools/assign_to_dates.py --module "Week 3" --until 2026-12-17 --only-later
  uv run python lib/tools/assign_to_dates.py --assignment-id 150 --until 2026-12-17 \\
      --due 2026-12-17 --remove-whole-course-override --apply

  uv run python lib/tools/assign_to_dates.py --assignment-id 150 --due 2026-12-17

  uv run python lib/tools/assign_to_dates.py --only-without-until --until 2026-12-17

--only-without-until closes what never closes (#982): every published assignment with no
Until, for the class or a section, or only those among the ones chosen with the options
above. A date already set stays as it is. It lists the assignments it leaves alone, and the
ungraded quizzes with no Until, which it can't change.

Give --until, --due or both; a date not given stays as it is, an Until of none too (#998).
Dates are in the course's time zone; a date alone means 11:59 PM.
  --only-later                    never moves a date earlier (a student's later grace
                                  stays; an Until of none, never closing, stays)
  --remove-whole-course-override  removes an override that covers every student,
                                  instead of editing it, so the assignment's own dates
                                  apply (refused when the assignment is assigned only
                                  to the students in its overrides: removing it would
                                  hide the work)
An override for one student, a group or a section keeps its students; only dates it
already sets are changed. A student's or a group's override (a late grace) never gets
an earlier date: to shorten one, use student_late_accommodation.py. An override that leaves a date to the assignment gets the
assignment's new one. An unassign override is left alone. It stops, changing nothing,
when a new Until would close the work before its due date: give --due too.

Where it writes (#972). Run in the course's own course folder, an assignment's own
dates (its Everyone card) are written into its file there and sent with canvas_sync
--update, so a later update doesn't put the old ones back; its other copies (one per
module) are refreshed from Canvas after, and so is a file whose new dates Canvas doesn't
show. A quiz's dates go directly and its files are refreshed after, since a quiz's
update sends more than its dates, and so do a graded discussion's. Overrides and an item
not in a module go directly. The preview says which way each goes. It stops, changing
nothing, when an item's file has changes not yet in Canvas or its dates were changed in
Canvas since the last refresh. When the update doesn't send an assignment's own dates,
that assignment is left as it was, overrides too (Not tried).

Students are counted, never named. Choosing assignments is as in assign_to_report.py.

EXIT CODES
  0  preview printed, or every change done
  1  a change not done, unsure, or not tried
  2  nothing chosen, a date that can't be read, a conflict, Canvas couldn't be read, or
     an item's file in the course folder must be brought up to date first
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time as _time
from datetime import datetime, time, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

try:
    from _env_loader import force_utf8_console, load_env
    load_env()
except ImportError:  # pragma: no cover
    def force_utf8_console() -> None:
        pass

import _canvas_retry as _cr
import _folders
from _sync_state import _file_hash, newquiz_edited
from _override_recalc_helper import build_touch_payload
from _write_flag import add_write_flag  # #585: flags that change Canvas
from assign_to_report import (_get, _get_all, _when, choose, module_assignment_ids, override_who,
                              read_assignments, sections)
from canvas_course_guard import enforce as guard_enforce
from grader_push import _env_canvas

try:
    from __toolbox_version__ import __version__
except ImportError:  # pragma: no cover
    __version__ = "0.0.0+unknown"

_TIMEOUT = 60
READ_AGAIN = (5, 20)  # seconds before reading back again (P-LL6)
LABEL = {"due_at": "Due", "unlock_at": "Available from", "lock_at": "Until"}


def parse_when(text: str, tz: ZoneInfo | None) -> str:
    """"2026-12-17", "2026-12-17 23:59" (course time zone) or a full ISO time -> UTC ISO.
    A date alone is 11:59 PM. Raises ValueError."""
    text = text.strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        dt = datetime.combine(datetime.fromisoformat(text).date(), time(23, 59))
    elif re.fullmatch(r"\d{4}-\d{2}-\d{2}[T ]\d{1,2}:\d{2}.*", text):
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    else:  # "2026-12-17Z" would read as midnight UTC
        raise ValueError(text)
    if dt.tzinfo is None:
        if tz is None:
            raise ValueError("no time zone")
        dt = dt.replace(tzinfo=tz)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _dt(v: str | None) -> datetime | None:
    return datetime.fromisoformat(v.replace("Z", "+00:00")) if v else None


def _same(a: str | None, b: str | None) -> bool:
    """Same date to the minute (Canvas may keep or drop seconds)."""
    da, db = _dt(a), _dt(b)
    if da is None or db is None:
        return da is db
    return abs((da - db).total_seconds()) < 60


def _new_value(old: str | None, new: str, only_later: bool) -> str | None:
    """The value to set, or None to leave `old` as it is."""
    if _same(old, new):
        return None
    if only_later and (old is None or _dt(old) > _dt(new)):  # type: ignore[operator]
        return None
    return new


def never_closes(a: dict) -> bool:
    """Whether the class or a section can submit forever: no Until on the assignment's own
    dates (when anyone gets those), or on a section's override."""
    overrides = [o for o in a.get("overrides") or [] if not o.get("unassign_item")]
    everyone = not a.get("only_visible_to_overrides")
    return (a.get("lock_at") is None and (everyone or any("lock_at" not in o for o in overrides))) or any(
        "lock_at" in o and o["lock_at"] is None and o.get("course_section_id") for o in overrides)


def open_for_some(a: dict) -> bool:
    """Whether a group's or some students' own dates have no Until: a date they were given,
    so it's never set for them here (the never-earlier rule)."""
    return any("lock_at" in o and o["lock_at"] is None and not o.get("course_section_id")
               and not o.get("unassign_item") for o in a.get("overrides") or [])


def ungraded_without_until(quizzes: list[dict]) -> list[str]:
    """Practice quizzes and surveys that never close: they aren't assignments."""
    return [q.get("title") or f"quiz {q['id']}" for q in quizzes
            if q.get("published") and not q.get("assignment_id") and not q.get("lock_at")]


def _shortens(k: str, old: str | None, new: str | None) -> bool:
    """Whether `new` gives students less time than `old`: an earlier due date or Until
    (none = never), or a later Available from."""
    if _same(old, new):
        return False
    if k == "unlock_at":
        return new is not None and (old is None or _dt(new) > _dt(old))  # type: ignore[operator]
    return new is not None and (old is None or _dt(new) < _dt(old))  # type: ignore[operator]


def _covers_everyone(o: dict, secs: dict, course_students: int | None) -> bool:
    if o.get("course_id"):
        return True
    if o.get("course_section_id") and course_students:
        n = secs.get(int(o["course_section_id"]), ("", None))[1]
        return n is not None and n >= course_students
    return False


def plan(a: dict, until: str | None, due: str | None, only_later: bool, remove_whole: bool,
         secs: dict, course_students: int | None, only_missing: bool = False) -> list[dict]:
    """Every change for one assignment: {"target", "id", "who", "action", "set", "now",
    "note"}; action is "edit", "remove", "keep" or "conflict"."""
    wanted = {**({"due_at": due} if due else {}), **({"lock_at": until} if until else {})}
    def leave(now: str | None) -> bool:  # --only-without-until: a date already set stays
        return only_missing and now is not None

    base_set = {k: v for k, w in wanted.items() if not leave(a.get(k)) and (v := _new_value(a.get(k), w, only_later))}
    base_after = {**{k: a.get(k) for k in LABEL}, **base_set}
    steps = [{"target": "assignment", "id": a["id"], "who": "the assignment's own dates",
              "action": "edit" if base_set else "keep", "set": base_set,
              "now": {k: a.get(k) for k in LABEL}, "note": ""}]
    only = bool(a.get("only_visible_to_overrides"))
    for o in a.get("overrides") or []:
        kind, who = override_who(o, secs)
        now = {k: o[k] for k in LABEL if k in o}
        step = {"target": "override", "id": o["id"], "who": who, "action": "keep", "set": {},
                "now": now, "note": "", "override": o}
        if kind == "unassigned":
            step["note"] = "an unassign override, left alone"
        elif remove_whole and _covers_everyone(o, secs, course_students):
            gets = {k: base_after.get(k) for k in LABEL}
            shorter = [k for k in now if _shortens(k, now[k], gets[k])]
            if only:
                step["note"] = ("covers everyone, but the assignment is assigned only to the "
                                "students in its overrides, so removing it would hide the work: "
                                "its dates are changed instead")
            elif only_later and shorter:
                step["note"] = ("covers everyone, but removing it would give students less "
                                "time, so its dates are changed instead (--only-later)")
            else:
                step.update(action="remove", gets=gets, note="covers everyone: removed, so "
                            "the assignment's own dates apply")
                _check(step, gets, True)
        if step["action"] != "remove" and kind != "unassigned":
            # a student's or group's own dates (a late grace) never get less time
            mine = kind in ("students", "group")
            step["set"] = {k: v for k, w in wanted.items() if k in o and not leave(o[k])
                           and (v := _new_value(o.get(k), w, only_later or mine))}
            if mine and not only_later and any(
                    k in o and not leave(o[k]) and _new_value(o.get(k), w, False) and k not in step["set"]
                    for k, w in wanted.items()):
                step["note"] = "its later date is kept: a student's or group's date never gets earlier"
            if step["set"]:
                step["action"] = "edit"
            after = {k: step["set"].get(k, o[k] if k in o else base_after.get(k))
                     for k in LABEL}
            # its own change, or the assignment's new date it takes on, can conflict
            _check(step, after, bool(step["set"]) or any(k not in o for k in base_set))
        steps.append(step)
    _check(steps[0], base_after, bool(base_set))
    return steps


def _check(step: dict, after: dict, changed: bool) -> None:
    """Mark a step whose dates, after the change, would close the work before it's due
    or before it opens."""
    lock, due, unlock = _dt(after.get("lock_at")), _dt(after.get("due_at")), _dt(after.get("unlock_at"))
    if not changed or lock is None:
        return
    if due and lock < due:
        step.update(action="conflict", note="its Until would close it before it's due (give "
                    "both --until and --due, or --only-later to keep a later date)")
    elif unlock and lock <= unlock:
        step.update(action="conflict", note="its Until would close it before it opens")


def _less(k: str, now: dict, new: str | None) -> str:
    """A mark on a date that gives students less time than they have now."""
    if k not in now or not _shortens(k, now[k], new):
        return ""
    if k == "unlock_at":
        return " (later than it is now)"
    return " (earlier than it is now: none)" if now[k] is None else " (earlier than it is now)"


def describe(a: dict, steps: list[dict], tz: ZoneInfo | None) -> str:
    lines = [f'"{a.get("name")}" (assignment {a["id"]})']
    for s in steps:
        now = ", ".join(f"{LABEL[k]} {_when(v, tz)}" for k, v in s["now"].items()) or \
            "the assignment's own dates"
        head = f"  {s['who'][:1].upper()}{s['who'][1:]}: {now}"
        if s["action"] == "edit":
            head += " → " + ", ".join(
                f"{LABEL[k]} {_when(v, tz)}" + _less(k, s["now"], v) for k, v in s["set"].items())
        elif s["action"] == "remove":
            head += " → removed; students get " + ", ".join(
                f"{LABEL[k]} {_when(v, tz)}" + _less(k, s["now"], v)
                for k, v in s["gets"].items())
        elif s["action"] == "conflict":
            head += "  ⛔"
        else:
            head += " (no change)"
        lines.append(head + (f"  [{s['note']}]" if s["note"] else ""))
    return "\n".join(lines)


# --- the Everyone card through the course folder (#972, #914 item 4) -------------

def course_folder(cid: str) -> tuple[Path | None, dict, str]:
    """(the course folder, its index, "") when this runs in course `cid`'s own course
    folder; else (None, {}, why the assignment's own dates go directly)."""
    root = _folders.course_root()
    if not root:
        return None, {}, "there's no course folder here"
    if os.environ.get("CANVAS_COURSE_ID", "").strip() != str(cid):
        return None, {}, "this course folder is for another course"
    try:
        index = json.loads((root / ".canvas" / "index.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, {}, "the course folder hasn't been refreshed from Canvas"
    return root, index if isinstance(index, dict) else {}, ""


def folder_files(index: dict, a: dict) -> tuple[list[str], str, str]:
    """(the item's files in the course folder, their type, "") or ([], "", why its own
    dates go directly). An assignment or New Quiz by its id; a Classic Quiz by its
    quiz_id; a graded discussion by its topic. An item in two modules has a file in each."""
    topic = (a.get("discussion_topic") or {}).get("id")
    found = [(fp, r["type"]) for fp, r in (index.get("files") or {}).items()
             if isinstance(r, dict) and (
                 (r.get("type") in ("Assignment", "NewQuiz") and not topic and r.get("canvas_id") == a["id"])
                 or (r.get("type") == "Discussion" and topic and r.get("canvas_id") == topic)
                 or (r.get("type") == "Quiz" and a.get("quiz_id")
                     and r.get("canvas_id") == a["quiz_id"]))]
    if not found:
        return [], "", "the course folder has no file for it (it isn't in a module)"
    return [fp for fp, _ in found], found[0][1], ""


def folder_problem(root: Path, index: dict, fp: str, a: dict) -> str:
    """Why the item's file can't take the change now ("" when it can): it (or a New
    Quiz's questions file) has changes not yet in Canvas, or its dates were changed in
    Canvas since the last refresh."""
    path, rec = root / fp, index["files"][fp] or {}
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return f"its file in the course folder ({fp}) couldn't be read"
    unsent = _file_hash(path) != rec.get("hash")
    side = rec.get("settings_path")
    if side and not unsent:
        unsent = not (root / side).is_file() or newquiz_edited(rec, root)
    if unsent:
        return (f"its file in the course folder ({fp}) has changes not yet in Canvas. "
                "Update Canvas with them, or refresh it from Canvas, then run this again")
    if rec.get("type") == "Discussion":  # its due date isn't in its file; the card's record is
        d = (d.get("assign_to") or {}).get("everyone_card_dates") or a
    if any(not _same(d.get(k), a.get(k)) for k in LABEL):
        return (f"its dates were changed in Canvas since the course folder's last refresh. "
                f"Refresh it from Canvas (canvas_sync --pull {fp}), then run this again")
    return ""


_SUMMARY = "Class dates changed with assign_to_dates"


def _run_canvas_sync(root: Path, *args: str) -> None:
    sys.stdout.flush()  # its output after ours, in order (#962)
    # Nothing asked in the terminal: the change log gets this summary (#798).
    subprocess.run([sys.executable, str(Path(__file__).with_name("canvas_sync.py")), *args],
                   cwd=root, check=False, env={**os.environ, "CANVAS_SYNC_NO_PROMPT": _SUMMARY})


def send_through_folder(root: Path, fp: str, step: dict, allow_enrolled: bool) -> str:
    """Write the new dates into an assignment's file and update Canvas from it: "sent"
    when the update took the file, "not sent" when it left it (its reason is printed
    above). Whether Canvas shows the change is the read-back's to say."""
    path = root / fp
    d = json.loads(path.read_text(encoding="utf-8"))
    d.update(step["set"])
    card = (d.get("assign_to") or {}).get("everyone_card_dates")
    if isinstance(card, dict):  # the recorded Everyone card is these same dates (#894)
        card.update(step["set"])
    path.write_text(json.dumps(d, indent=2, default=str), encoding="utf-8")
    _run_canvas_sync(root, "--update", fp, "--summary", _SUMMARY,
          *(["--allow-enrolled"] if allow_enrolled else []))
    try:
        rec = json.loads((root / ".canvas" / "index.json").read_text(encoding="utf-8"))
        return "sent" if _file_hash(path) == rec["files"][fp].get("hash") else "not sent"
    except (OSError, ValueError, KeyError, TypeError):
        return "not sent"


# --- applying -------------------------------------------------------------------

def _body(step: dict, a: dict) -> dict:
    if step["target"] == "assignment":
        # The date trio goes together (L3): each date as it is, the new ones set. JSON,
        # because Canvas keeps the Assign-to limit only when it's sent as a true (L65).
        limit = {"only_visible_to_overrides": True} if a.get("only_visible_to_overrides") else {}
        return {"json": {"assignment": {**{k: step["set"].get(k, a.get(k)) for k in LABEL}, **limit}}}
    return {"data": build_touch_payload({**step["override"], **step["set"]})}


def apply_step(api: str, headers: dict, a: dict, step: dict) -> str:
    """Send one change: "sent", "refused" (Canvas said no), "failed" (Canvas had an
    error) or "unsure" (the connection dropped)."""
    if step["target"] == "assignment":
        method, url = "PUT", f"{api}/assignments/{a['id']}"
    else:
        url = f"{api}/assignments/{a['id']}/overrides/{step['id']}"
        method = "DELETE" if step["action"] == "remove" else "PUT"
    try:
        r = _cr.request(method, url, headers=headers, timeout=_TIMEOUT, safe_to_repeat=True,
                        client=requests,
                        **({} if method == "DELETE" else _body(step, a)))
    except _cr.UnsureWrite:
        return "unsure"
    except requests.RequestException:
        return "unsure"
    if method == "DELETE" and r.status_code == 404:
        return "sent"  # already gone; the read-back confirms
    if r.status_code >= 500:
        return "failed"
    return "refused" if r.status_code >= 400 else "sent"


def landed(step: dict, after: dict | None) -> bool:
    """Whether the read-back assignment shows the step's change."""
    if after is None:
        return False
    if step["target"] == "assignment":
        return all(_same(after.get(k), v) for k, v in step["set"].items())
    o = next((o for o in after.get("overrides") or [] if o.get("id") == step["id"]), None)
    if step["action"] == "remove":
        return o is None
    if o is None:
        return False
    kept = sorted(step["override"].get("student_ids") or []) == sorted(o.get("student_ids") or [])
    return kept and all(_same(o.get(k), v) for k, v in step["set"].items())


def read_back(api: str, headers: dict, aid: int) -> dict | None:
    try:
        return _get(f"{api}/assignments/{aid}", headers,
                    {"include[]": "overrides", "override_assignment_dates": "false"})
    except requests.RequestException:
        return None


def main(argv: list[str] | None = None) -> int:
    force_utf8_console()
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--version", action="version", version=f"canvas-toolbox {__version__}")
    ap.add_argument("--assignment-id", default="", help="assignment ids, separated by commas")
    ap.add_argument("--module", action="append", default=[],
                    help="a module's title or id (repeat for more)")
    ap.add_argument("--title-prefix", action="append", default=[],
                    help="assignments whose title starts with this (repeat for more)")
    ap.add_argument("--only-without-until", action="store_true",
                    help="only published assignments with no Until (every one, or among those chosen "
                         "above); a date already set stays")
    ap.add_argument("--until", default=None,
                    help='the new Until: "2026-12-17 23:59" or 2026-12-17 (11:59 PM), course time zone')
    ap.add_argument("--due", default=None, help="the new due date (same forms); without --until, Until stays as it is")
    ap.add_argument("--only-later", action="store_true", help="never move a date earlier")
    ap.add_argument("--remove-whole-course-override", action="store_true",
                    help="remove an override that covers every student instead of editing it")
    ap.add_argument("--course-id", default=None, help="defaults to $CANVAS_COURSE_ID")
    add_write_flag(ap, "--apply", action="store_true",
                   help="make the change and read it back (else preview)")
    ap.add_argument("--allow-enrolled", action="store_true",
                    help="change a course with students: after a plain yes to the "
                         "question the preview prints, for this change only")
    args = ap.parse_args(argv)
    try:
        ids = {int(x) for x in args.assignment_id.split(",") if x.strip()}
    except ValueError:
        print("⛔ --assignment-id takes assignment ids, e.g. 123,456. Nothing was changed.",
              file=sys.stderr)
        return 2
    if args.only_without_until and (args.due or not args.until or args.only_later
                                    or args.remove_whole_course_override):
        print("⛔ --only-without-until takes --until and no other date option. "
              "Nothing was changed.", file=sys.stderr)
        return 2
    everything = args.only_without_until and not (ids or args.module or args.title_prefix)
    if not (ids or args.module or args.title_prefix or everything):
        print("⛔ Choose the assignments: --assignment-id, --module, --title-prefix or "
              "--only-without-until. "
              "Nothing was changed.", file=sys.stderr)
        return 2
    if not (args.until or args.due):
        print("⛔ Give the new date: --until, --due or both. Nothing was changed.", file=sys.stderr)
        return 2
    if args.remove_whole_course_override and not args.until:
        print("⛔ Removing an override also changes the Until its students have, so "
              "--remove-whole-course-override needs --until. Nothing was changed.", file=sys.stderr)
        return 2
    tok, env_cid, base = _env_canvas()
    cid = args.course_id or env_cid
    if not (tok and base and cid):
        print("⛔ set CANVAS_API_TOKEN, CANVAS_BASE_URL, CANVAS_COURSE_ID (or --course-id).",
              file=sys.stderr)
        return 2
    headers = {"Authorization": f"Bearer {tok}"}
    api = f"{base}/api/v1/courses/{cid}"
    guard_enforce(base, headers, cid, mode="write" if args.apply else "preview",
                  allow_override=args.allow_enrolled)
    try:
        course = _get(api, headers, {"include[]": "total_students"})
        assignments = read_assignments(api, headers)
        missing: list[str] = []
        if args.module:
            mod_ids, missing = module_assignment_ids(api, headers, args.module, assignments)
            ids |= mod_ids
        chosen = assignments if everything else choose(assignments, ids, args.title_prefix)
        has_until: list[dict] = []
        looked_at = 0
        ungraded: list[str] = []
        if args.only_without_until:
            published = [a for a in chosen if a.get("published")]
            chosen = [a for a in published if never_closes(a)]
            has_until = [a for a in published if not never_closes(a)]
            looked_at = len(published)
            if everything:
                ungraded = ungraded_without_until(_get_all(f"{api}/quizzes", headers))
        secs = sections(api, headers) if any(
            o.get("course_section_id") for a in chosen for o in a.get("overrides") or []) else {}
    except requests.RequestException as e:
        print(f"⛔ Canvas couldn't be read ({_cr.why_unread(e)}). "
              "Nothing was changed.", file=sys.stderr)
        return 2
    try:
        tz: ZoneInfo | None = ZoneInfo(course["time_zone"]) if course.get("time_zone") else None
    except Exception:  # noqa: BLE001 - an unknown zone reads dates as UTC
        tz = None
    try:
        until = parse_when(args.until, tz) if args.until else None
        due = parse_when(args.due, tz) if args.due else None
    except ValueError:
        print('⛔ A date couldn\'t be read: use "2026-12-17 23:59" or 2026-12-17'
              + ("" if tz else " (Canvas didn't give the course's time zone, so give the time "
                 'with its offset, e.g. "2026-12-17T23:59-07:00")')
              + ". Nothing was changed.", file=sys.stderr)
        return 2
    for m in missing:
        print(f'No module is called "{m}".', file=sys.stderr)
    if not args.module:
        for aid in sorted(ids - {int(a["id"]) for a in assignments}):
            print(f"No assignment {aid} in this course.", file=sys.stderr)
    if args.only_without_until:
        for says, some in (("they already have an Until", False),
                           ("they have an Until except for a group or some students, whose own dates "
                            "never close: change those in Canvas", True)):
            if these := [a for a in has_until if open_for_some(a) is some]:
                print(f"Left alone, {says} ({len(these)}): "
                      + ", ".join(f'"{a.get("name")}"' for a in these))
        if ungraded:
            print(f"Ungraded quizzes with no Until ({len(ungraded)}), to close in Canvas, since this "
                  "changes only assignments: " + ", ".join(f'"{t}"' for t in ungraded))
        if not chosen and looked_at:
            print(f"None of the {looked_at} published assignment(s) looked at is without an Until "
                  "for the class. Nothing to change.")
            return 0
    if not chosen:
        print("No published assignment matched. Nothing was changed." if args.only_without_until
              else "No assignment matched. Nothing was changed.")
        return 2

    plans = [(a, plan(a, until, due, args.only_later, args.remove_whole_course_override,
                      secs, course.get("total_students"), args.only_without_until)) for a in chosen]
    # #972: each assignment's own dates (the Everyone card) go through the course folder
    # when it holds the item's file; overrides always go directly.
    root, index, no_folder = course_folder(cid)
    # assignment id -> (route, its files): "folder" sends the first through the course
    # folder; "refresh" sends directly and refreshes the files from Canvas after.
    route: dict[int, tuple[str, list[str]]] = {}
    stops: list[str] = []
    for a, steps in plans:
        if steps[0]["action"] != "edit":
            continue
        files, ftype, why = folder_files(index, a) if root else ([], "", no_folder)
        if not (files and root):
            steps[0]["note"] = f"directly: {why}"
            continue
        for fp in files:
            problem = folder_problem(root, index, fp, a)
            if problem:
                stops.append(f'"{a.get("name")}": {problem}.')
        more = len(files) - 1
        others = (f" (and its {more} other cop{'y' if more == 1 else 'ies'}, "
                  "refreshed after)") if more else ""
        if ftype == "Assignment":
            route[a["id"]] = ("folder", files)
            steps[0]["note"] = f"through the course folder: {files[0]}{others}"
        else:  # a quiz's file sends its settings (and a New Quiz's, its questions) too
            route[a["id"]] = ("refresh", files)
            why = ("a graded discussion's due date isn't in its file" if ftype == "Discussion"
                   else "a quiz's update sends more than its dates")
            steps[0]["note"] = (f"directly, since {why}; "
                                f"its file is refreshed from Canvas after: {files[0]}{others}")
    print(", ".join(f"new {label} {_when(v, tz)}" for label, v in (("Until", until), ("Due", due)) if v)
          .replace("new", "New", 1) + ("" if until else "; each Until stays as it is")
          + (" (only where it's later)" if args.only_later else "") + ".\n")
    print("\n\n".join(describe(a, steps, tz) for a, steps in plans))
    if any("external_tool" in (a.get("submission_types") or [])
           and not a.get("is_quiz_lti_assignment") for a, _ in plans):
        print("\nSome of these are in an external tool: its own due date can still close the "
              "work, and this doesn't change it.")
    conflicts = sum(1 for _, steps in plans for s in steps if s["action"] == "conflict")
    if conflicts:
        print(f"\n⛔ {conflicts} date(s) marked ⛔ would close the work before it's due or opens. "
              "Nothing was changed.", file=sys.stderr)
        return 2
    if stops:
        print("\n⛔ The course folder must be brought up to date first, so nothing was "
              "changed:", file=sys.stderr)
        for line in stops:
            print(f"  - {line}", file=sys.stderr)
        return 2
    todo = [(a, s) for a, steps in plans for s in steps if s["action"] in ("edit", "remove")]
    if not todo:
        print("\nNothing to change.")
        return 0
    if not args.apply:
        print(f"\nPreview only. --apply makes these {len(todo)} change(s); students see the new "
              "dates right away.")
        return 0

    results: dict[str, list[str]] = {"done": [], "not done": [], "unsure": [], "not tried": []}
    for a in {id(a): a for a, _ in todo}.values():
        sent: list[tuple[dict, str]] = []
        for s in (s for aa, s in todo if aa is a):
            own = next((how for x, how in sent if x["target"] == "assignment"), "sent")
            # removing an override hands students the assignment's own dates: not
            # unless those are the new ones. When the course folder's update didn't
            # send them, the assignment is left as it was, overrides too (#972).
            if (s["action"] == "remove" and own != "sent") or own == "not sent":
                how = "held"
            elif s["target"] == "assignment" and route.get(a["id"], ("",))[0] == "folder" \
                    and root:
                how = send_through_folder(root, route[a["id"]][1][0], s, args.allow_enrolled)
            else:
                how = apply_step(api, headers, a, s)
            sent.append((s, how))
        after = read_back(api, headers, a["id"])
        for wait in READ_AGAIN:  # Canvas can show a change a little late
            if all(landed(s, after) for s, how in sent if how != "held"):
                break
            _time.sleep(wait)
            after = read_back(api, headers, a["id"])
        own_step, own_how = sent[0] if sent and sent[0][0]["target"] == "assignment" \
            else (None, "")
        if a["id"] in route and root:  # #972: the course folder ends up as Canvas is
            how_route, files = route[a["id"]]
            refresh = files[1:] if how_route == "folder" else files
            if how_route == "folder" and own_step and not landed(own_step, after):
                print(f"Canvas doesn't show the new dates, so {files[0]} gets Canvas's back.")
                refresh = files
            for fp in refresh:
                _run_canvas_sync(root, "--pull", fp)
        for s, how in sent:
            what = f'"{a.get("name")}": {s["who"]}'
            if how == "held":  # never sent (glossary: Not tried)
                results["not tried"].append(what + (
                    " (left as it was: the course folder's update didn't send the "
                    "assignment's own dates; the reason is above)" if own_how == "not sent"
                    else " (left in place: the assignment's own dates weren't changed)"))
            elif landed(s, after):
                results["done"].append(what)
            elif how == "not sent":
                results["not tried"].append(what + " (the course folder's update didn't send "
                                            "it; the reason is above)")
            elif after is None:
                results["unsure"].append(what + " (couldn't read it back)")
            else:
                results["not done"].append(what + {
                    "refused": " (Canvas refused it)",
                    "failed": " (Canvas had an error)"}.get(how, " (Canvas doesn't show it)"))
    print(f"\nDone: {len(results['done'])} change(s).")
    for k in ("not done", "unsure", "not tried"):
        if results[k]:
            print(f"{k.capitalize()}: {len(results[k])}")
            for line in results[k]:
                print(f"  - {line}")
    return 0 if not (results["not done"] or results["unsure"] or results["not tried"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())

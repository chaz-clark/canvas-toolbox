#!/usr/bin/env python3
"""
peer_review_assign.py — make every member of each group a peer reviewer of their
groupmates, on an individual assignment (#331).

WHY THIS EXISTS
  Canvas cannot scope reviewers to a group for an INDIVIDUAL assignment:
  `intra_group_peer_reviews` exists only on group assignments and makes pairing random
  rather than group-limited, and automatic mode pairs across groups by default (D8 in
  canvas_api_knowledge.md). The only way to keep reviewers inside their group is to
  create the pairings explicitly. This does that, from a group set — self-signup or
  teacher-assigned, the API reads both the same way.

WHAT IT DOES
  For each group, for each ordered pair of members (reviewer != reviewee), it creates a
  peer review unless that pair already exists — so it is safe to re-run after students
  submit late or the groups change. Members who are not active students (Test Student,
  dropped) are left out. Reviewees who have not submitted yet are skipped by default
  (Canvas documents that manual pairing happens after submissions exist);
  `--include-unsubmitted` tries them anyway.

WHAT IT DOES NOT DO
  - Delete pairs. Pairs left over from students who changed groups are counted and left
    for you to remove in Canvas.
  - Group ASSIGNMENTS (`group_category_id` on the assignment). There every member shares
    one submission, so "review your groupmates" would mean reviewing your own group's
    work; that case is refused rather than guessed at.

FERPA
  Output is COUNTS ONLY. The group and enrollment endpoints return student names; this
  keeps only numeric ids in memory and prints neither names nor ids. `--json` lists each
  pairing by Canvas user ids, never a name.

LIVE COURSES
  This is meant for courses with students in them. Without `--apply` nothing is written.
  With students enrolled `canvas_course_guard` refuses the write until the instructor
  says yes to the question the preview prints (then `--allow-enrolled`).

Usage:
  # find the --group-set-id (read-only; set names and counts, never students)
  uv run python lib/tools/peer_review_assign.py --list-group-sets

  # dry run (default) — counts only
  uv run python lib/tools/peer_review_assign.py --title "Prep ratings" --group-set-id 123

  # write the pairings
  uv run python lib/tools/peer_review_assign.py --title ... --group-set-id 123 --apply

  # late submitters only: pair just the missing reviews involving these students
  uv run python lib/tools/peer_review_assign.py --title ... --group-set-id 123 \\
    --only-user-ids 111,222 --apply

Requires in .env: CANVAS_API_TOKEN, CANVAS_BASE_URL, and the env var named by
--target (default CANVAS_COURSE_ID).

Exit codes:
  0  dry run, nothing to do, or every pairing created and verified
  1  some pairings failed or did not read back
  2  configuration / validation error
"""

from __future__ import annotations

import argparse
from _write_flag import add_write_flag  # #585: flags that change Canvas
import os
import re
import sys
from collections import Counter

import requests
from dotenv import load_dotenv

try:
    from _env_loader import force_utf8_console
except ImportError:
    def force_utf8_console() -> None:
        pass  # No-op if _env_loader not available

import _json_report as _out  # --json (#1057)
import _canvas_retry as _cr  # retry through a dropped connection (#445)
import canvas_course_guard as guard
from __toolbox_version__ import __version__

try:
    from _env_loader import load_env
    load_env()
except ImportError:
    load_dotenv()

CANVAS_API_TOKEN = os.environ.get("CANVAS_API_TOKEN", "")
_raw_url = os.environ.get("CANVAS_BASE_URL", "").strip().rstrip("/")
if _raw_url and not _raw_url.startswith("http"):
    _raw_url = "https://" + _raw_url
CANVAS_BASE_URL = _raw_url

_TIMEOUT = 30
_REASONS = {  # --json: what each code means, in plain words
    "canvas_refused": "Canvas refused this pairing.",
    # notices: about the whole run
    "not_submitted_yet": "Some students haven't submitted yet, so no one was paired to review them. Run this again later.",
    "left_out": "Some group members aren't active students in the course, so they were left out.",
    "groups_too_small": "Some groups have fewer than two students to pair, so they were skipped.",
    "selected_not_in_groups": "A student named isn't in a group with anyone to pair with.",
    "pairs_outside_groups": "Canvas has peer reviews that don't match the current groups. They were left as they are.",
    "canvas_pairs_too": "This assignment also has automatic peer reviews on, so Canvas may add pairings of its own.",
    # why nothing was sent
    "settings_missing": "The Canvas address, token or course isn't set up in this folder.",
    "course_refused": "The course check refused this course.",
    "assignment_not_found": "That assignment wasn't found in this course.",
    "assignment_unreadable": "Canvas didn't give that assignment. Check its ID, or try again if Canvas wasn't answering.",
    "peer_reviews_off": "Peer reviews aren't turned on for this assignment.",
    "group_assignment": "This is a group assignment, so students would review their own group's work.",
}
NO_ANSWER = "Canvas didn't answer"
_NO_ANSWER_LIMIT = 3  # pairings in a row with no answer before the run stops (#445)


def _headers() -> dict:
    return {"Authorization": f"Bearer {CANVAS_API_TOKEN}"}


def _get_all(endpoint: str, params: dict | None = None) -> list | dict | None:
    """GET, following `Link: rel="next"`. Returns None on any failure so a partial
    read is never mistaken for a complete one (a short member list would silently
    plan too few pairings)."""
    url = f"{CANVAS_BASE_URL}/api/v1{endpoint}"
    query: dict | None = {"per_page": 100, **(params or {})}
    items: list = []
    while url:
        try:
            resp = _cr.request("GET", url, headers=_headers(), params=query, timeout=_TIMEOUT,
                               client=requests)
        except Exception:
            return None
        if resp.status_code >= 400:
            return None
        try:
            body = resp.json()
        except Exception:
            return None
        if not isinstance(body, list):
            return body
        items.extend(body)
        m = re.search(r'<([^>]+)>;\s*rel="next"', resp.headers.get("Link", ""))
        url, query = (m.group(1) if m else None), None
    return items


def _post(endpoint: str, form: dict) -> tuple[bool, str]:
    """Create one pairing. One whose reply was lost isn't sent again here (#445): the
    read-back at the end of the run shows whether it landed. (A later repeat, as in a
    re-run, gives back the same pairing, L45; overlapping repeats weren't tested.)"""
    try:
        resp = _cr.request("POST", f"{CANVAS_BASE_URL}/api/v1{endpoint}", headers=_headers(),
                           data=form, timeout=_TIMEOUT, client=requests)
    except _cr.UnsureWrite:
        return False, f"{NO_ANSWER} (the reply was lost)"
    except Exception as e:
        return False, f"{NO_ANSWER} ({type(e).__name__})"
    if resp.status_code in _cr._RETRY_STATUS:
        return False, f"{NO_ANSWER} (still busy, HTTP {resp.status_code})"
    if resp.status_code >= 400:
        return False, f"HTTP {resp.status_code}"
    return True, ""


# ---------------------------------------------------------------------------
# Planning (PURE) — ids only, never names
# ---------------------------------------------------------------------------

def plan_pairs(groups: dict[int, list[int]], eligible: set[int],
               submissions: dict[int, dict], existing: set[tuple[int, int]],
               include_unsubmitted: bool = False,
               only_users: set[int] | None = None) -> dict:
    """Decide which (reviewer, reviewee) pairs to create.

    groups       group id -> member user ids
    eligible     active student user ids; other members are left out
    submissions  user id -> {"id": submission id, "workflow_state": str}
    existing     (reviewer id, reviewee id) pairs Canvas already has
    only_users   if given, create only pairs where one side is one of these users
                 (late submitters: they review groupmates, groupmates review them)

    Returns {"create": [(reviewer, reviewee, submission_id)], "counts": {...}}."""
    create: list[tuple[int, int, int]] = []
    wanted: set[tuple[int, int]] = set()
    c: Counter = Counter()
    c["groups"] = len(groups)
    found: set[int] = set()

    for members in groups.values():
        kept = sorted({m for m in members if m in eligible})
        c["members_left_out"] += len(set(members)) - len(kept)
        c["members"] += len(kept)
        if len(kept) < 2:
            c["groups_too_small"] += 1
            continue
        if only_users is not None:
            found |= only_users & set(kept)
            if not only_users & set(kept):
                continue          # nobody selected here — leave the group alone
        for reviewee in kept:
            sub = submissions.get(reviewee)
            if not sub or not sub.get("id"):
                c["reviewees_without_submission_record"] += 1
                continue
            if sub.get("workflow_state") == "unsubmitted" and not include_unsubmitted:
                c["reviewees_not_submitted_yet"] += 1
                continue
            for reviewer in kept:
                if reviewer == reviewee:
                    continue
                if only_users is not None and not {reviewer, reviewee} & only_users:
                    continue
                wanted.add((reviewer, reviewee))
                if (reviewer, reviewee) in existing:
                    c["already_paired"] += 1
                else:
                    create.append((reviewer, reviewee, sub["id"]))
    c["to_create"] = len(create)
    if only_users is not None:
        c["selected_not_in_groups"] = len(only_users - found)
    c["existing_outside_groups"] = len(existing - wanted)
    return {"create": create, "counts": dict(c)}


def existing_pairs(reviews: list) -> set[tuple[int, int]]:
    """(reviewer, reviewee) from a peer_reviews listing: assessor_id reviews user_id."""
    return {(r["assessor_id"], r["user_id"]) for r in reviews
            if isinstance(r, dict) and r.get("assessor_id") and r.get("user_id")}


_LABELS = (
    ("groups", "groups in the set"),
    ("members", "eligible members"),
    ("members_left_out", "members left out (not active students)"),
    ("groups_too_small", "groups skipped (fewer than 2 eligible members)"),
    ("reviewees_not_submitted_yet", "reviewees skipped (not submitted yet)"),
    ("reviewees_without_submission_record", "reviewees skipped (no submission record)"),
    ("selected_not_in_groups", "selected students not in any group with a groupmate"),
    ("already_paired", "pairs already in Canvas"),
    ("existing_outside_groups", "existing pairs not in the current groups (left as is)"),
    ("to_create", "pairs to create"),
)


_NOTICES = (("reviewees_not_submitted_yet", "not_submitted_yet"),
            ("reviewees_without_submission_record", "not_submitted_yet"),
            ("groups_too_small", "groups_too_small"),
            ("selected_not_in_groups", "selected_not_in_groups"), ("members_left_out", "left_out"), ("existing_outside_groups", "pairs_outside_groups"))


def _refused(why: str) -> bool:
    """A 4xx. A 5xx may have landed."""
    return why.startswith("HTTP 4")


def _ident(reviewer: int, reviewee: int) -> str:
    return f"{reviewer}-reviews-{reviewee}"


def print_counts(counts: dict) -> None:
    for key, label in _LABELS:
        if key in ("groups", "members", "to_create") or counts.get(key):
            print(f"  {counts.get(key, 0):>5}  {label}")


# ---------------------------------------------------------------------------
# I/O
# ---------------------------------------------------------------------------

class ReadFailed(Exception):
    """A search Canvas didn't answer: not the same as "no such assignment" (#445)."""


def find_assignment(course_id: str, title: str) -> dict | None:
    """The assignment with this exact title, or None if there isn't one. Raises
    ReadFailed if Canvas couldn't be asked."""
    found = _get_all(f"/courses/{course_id}/assignments", {"search_term": title})
    if not isinstance(found, list):
        raise ReadFailed(title)
    for a in found:
        if isinstance(a, dict) and (a.get("name") or "").strip() == title.strip():
            return a
    return None


def format_group_sets(cats: list) -> list[str]:
    """One line per group set: id, name, sign-up style. Set names only — no student data."""
    return [f"  {c['id']}  {c.get('name')}"
            f"  ({'self sign-up' if c.get('self_signup') else 'instructor-assigned'})"
            for c in cats if isinstance(c, dict) and c.get("id")]


def main() -> int:
    force_utf8_console()  # #123

    ap = argparse.ArgumentParser(
        description="Pair every group member as a peer reviewer of their groupmates.")
    ap.add_argument("--version", action="version",
                    version=f"canvas-toolbox {__version__}")
    which = ap.add_mutually_exclusive_group()
    which.add_argument("--assignment-id", type=int, help="The peer-review assignment")
    which.add_argument("--title", help="Its exact title")
    ap.add_argument("--group-set-id", type=int,
                    help="Group set whose groups define who reviews whom")
    ap.add_argument("--list-group-sets", action="store_true",
                    help="Read-only: list this course's group sets (to find --group-set-id) "
                         "and exit")
    ap.add_argument("--include-unsubmitted", action="store_true",
                    help="Also pair reviewees who have not submitted (Canvas documents "
                         "pairing after submission; behavior before that is untested)")
    ap.add_argument("--only-user-ids", metavar="ID,ID",
                    help="Late submissions: create only the missing pairs involving these "
                         "Canvas user ids (they review their groupmates, groupmates "
                         "review them); everyone else is left alone")
    ap.add_argument("--target", default="CANVAS_COURSE_ID",
                    help="Env var holding the course id (default CANVAS_COURSE_ID)")
    ap.add_argument("--course-id", default=None, help="Literal course id; overrides --target")
    add_write_flag(ap, "--apply", action="store_true",
                    help="Write to Canvas. Without this the run is a dry run.")
    ap.add_argument("--allow-enrolled", action="store_true",
                    help="change a course with students: after a plain yes to the "
                         "question the toolkit prints, for this change only")
    ap.add_argument("--json", action="store_true",
                    help="Print the preview, the result or the refusal as JSON, for a program to "
                         "read; the messages go to stderr. Students by Canvas user id.")
    args = ap.parse_args()
    if args.json and args.list_group_sets:
        ap.error("--json doesn't go with --list-group-sets")
    if not args.list_group_sets and not (
            (args.assignment_id or args.title) and args.group_set_id):
        ap.error("--assignment-id/--title and --group-set-id are required "
                 "(or use --list-group-sets)")

    only_users = None
    if args.only_user_ids is not None:
        try:
            only_users = {int(x) for x in args.only_user_ids.split(",") if x.strip()}
        except ValueError:
            only_users = set()
        if not only_users:
            ap.error("--only-user-ids takes comma-separated numeric Canvas user ids")

    _out.start(args.json)
    if not CANVAS_API_TOKEN or not CANVAS_BASE_URL:
        _out.refuse("settings_missing")
        print("ERROR: CANVAS_API_TOKEN and CANVAS_BASE_URL must be set.")
        return 2
    course_id = (args.course_id or os.environ.get(args.target, "")).strip()
    if not course_id:
        _out.refuse("settings_missing")
        source = "--course-id" if args.course_id else f"${args.target}"
        print(f"ERROR: course ID not found via {source}.")
        print("       Set the env var, or pass --course-id <id> directly.")
        return 2

    if args.list_group_sets:
        cats = _get_all(f"/courses/{course_id}/group_categories")
        if not isinstance(cats, list):
            print("ERROR: could not read the course's group sets from Canvas.")
            return 1
        print(f"Group sets in course {course_id}:")
        print("\n".join(format_group_sets(cats)) or "  (none)")
        return 0

    _out.about(course_id=course_id)
    with _out.refusing("course_refused"):
        guard.enforce(base_url=CANVAS_BASE_URL, headers=_headers(), course_id=course_id,
                      mode="write" if args.apply else "preview",
                      allow_override=args.allow_enrolled, label="peer review target")

    if args.assignment_id:
        assignment = _get_all(f"/courses/{course_id}/assignments/{args.assignment_id}")
        if not isinstance(assignment, dict) or not assignment.get("id"):
            _out.refuse("assignment_unreadable")
            # A wrong id and a read Canvas didn't answer look the same here.
            print("ERROR: couldn't get that assignment from Canvas: check the id, or try "
                  "again if Canvas wasn't answering. Nothing was changed.")
            return 2
    else:
        try:
            assignment = find_assignment(course_id, args.title)
        except ReadFailed:
            _out.refuse("canvas_unreachable")
            print("ERROR: couldn't read the course's assignments from Canvas. "
                  "Nothing was changed.")
            return 1
        if not assignment:
            _out.refuse("assignment_not_found")
            print("ERROR: assignment not found in this course.")
            return 2
    aid = assignment["id"]
    _out.about(assignment_id=str(aid))
    if not assignment.get("peer_reviews"):
        _out.refuse("peer_reviews_off")
        print(f"ERROR: {assignment.get('name')!r} does not have peer reviews turned on. "
              "Create it with peer_review_setup.py or turn them on in Canvas.")
        return 2
    if assignment.get("group_category_id"):
        _out.refuse("group_assignment")
        print(f"ERROR: {assignment.get('name')!r} is a GROUP assignment. Its members share "
              "one submission, so 'review your groupmates' would mean reviewing your own "
              "group's work. This tool pairs individual assignments only.")
        return 2

    cat = _get_all(f"/group_categories/{args.group_set_id}")
    group_list = _get_all(f"/group_categories/{args.group_set_id}/groups")
    enrolled = _get_all(f"/courses/{course_id}/enrollments",
                        {"type[]": "StudentEnrollment", "state[]": "active"})
    subs = _get_all(f"/courses/{course_id}/assignments/{aid}/submissions")
    reviews = _get_all(f"/courses/{course_id}/assignments/{aid}/peer_reviews")
    if not isinstance(cat, dict) or any(
            x is None for x in (group_list, enrolled, subs, reviews)):
        _out.refuse("canvas_unreachable")
        print("ERROR: could not read the group set, enrollments, submissions or existing "
              "peer reviews from Canvas. Nothing was changed.")
        return 1

    groups: dict[int, list[int]] = {}
    for g in group_list:
        members = _get_all(f"/groups/{g['id']}/users")
        if members is None:
            _out.refuse("canvas_unreachable")
            print("ERROR: could not read a group's members. Nothing was changed.")
            return 1
        groups[g["id"]] = [m["id"] for m in members if isinstance(m, dict) and m.get("id")]
        del members                      # drop the names with the response

    eligible = {e["user_id"] for e in enrolled if isinstance(e, dict) and e.get("user_id")}
    submissions = {s["user_id"]: {"id": s.get("id"), "workflow_state": s.get("workflow_state")}
                   for s in subs if isinstance(s, dict) and s.get("user_id")}
    plan = plan_pairs(groups, eligible, submissions, existing_pairs(reviews),
                      args.include_unsubmitted, only_users)
    counts = plan["counts"]

    print(f"Peer review pairing: {assignment.get('name')}"
          f"   ({'APPLYING' if args.apply else 'DRY RUN — pass --apply to write'})")
    print(f"  group set: {cat.get('name')}"
          f" ({'self sign-up' if cat.get('self_signup') else 'instructor-assigned'})")
    print_counts(counts)
    if assignment.get("automatic_peer_reviews"):
        print("  note: this assignment also has automatic peer reviews on; Canvas may "
              "add its own pairings on top of these.")

    for reviewer, reviewee, _sid in plan["create"]:
        _out.change(_ident(reviewer, reviewee), "add peer review")
    for key, code in _NOTICES:
        # With --only-user-ids that count is against the selected students' pairs only
        if counts.get(key) and not (only_users and key == "existing_outside_groups"):
            _out.notice(code)
    if assignment.get("automatic_peer_reviews"):
        _out.notice("canvas_pairs_too")
    if args.apply:
        _out.applying()
    else:
        _out.preview_ready()

    if not plan["create"]:
        print("\nNothing to create.")
        return 0
    if not args.apply:
        print("\nRe-run with --apply to create these pairings.")
        return 0

    sent: list[tuple[int, int, str]] = []  # (reviewer, reviewee, why it failed or "")
    no_answer_in_a_row = 0
    for reviewer, reviewee, sid in plan["create"]:
        if no_answer_in_a_row >= _NO_ANSWER_LIMIT:
            break  # Canvas has stopped answering: don't wait out every pairing (#445)
        ident = _ident(reviewer, reviewee)
        _out.sending(ident)
        ok, why = _post(f"/courses/{course_id}/assignments/{aid}/submissions/{sid}"
                        f"/peer_reviews", {"user_id": str(reviewer)})
        sent.append((reviewer, reviewee, "" if ok else why))
        _out.so_far(ident, _out.NOT_DONE if _refused(why) else _out.UNSURE,
                    "canvas_refused" if _refused(why) else "not_confirmed" if ok else "connection_dropped")
        no_answer_in_a_row = no_answer_in_a_row + 1 if why.startswith(NO_ANSWER) else 0
    not_tried = len(plan["create"]) - len(sent)
    stopped = (f"  not tried: {not_tried} (Canvas didn't answer {_NO_ANSWER_LIMIT} pairings "
               f"in a row, so the run stopped)")

    # Done / not done come from what reads back, not from Canvas's answers: a pairing
    # whose reply was lost may well be there (#445).
    back = _get_all(f"/courses/{course_id}/assignments/{aid}/peer_reviews")
    if not isinstance(back, list):
        print(f"\n  sent {len(sent)}, Canvas accepted {sum(1 for *_, w in sent if not w)}")
        if not_tried:
            print(stopped)
        print("  Couldn't read the pairings back from Canvas, so whether they all landed "
              "is unknown. Re-running is safe — pairs that exist are skipped.")
        return 1
    have = existing_pairs(back)
    for reviewer, reviewee, why in sent:
        if (reviewer, reviewee) in have:
            _out.ended(_ident(reviewer, reviewee), _out.DONE, "found_in_canvas" if why else None)
        else:
            _out.ended(_ident(reviewer, reviewee), _out.NOT_DONE,
                       "canvas_refused" if _refused(why) else "not_in_canvas")
    not_done = Counter(why or "Canvas accepted it, but it did not read back"
                       for r, e, why in sent if (r, e) not in have)
    print(f"\n  ✓ {len(sent) - sum(not_done.values())} of {len(plan['create'])} pairing(s) "
          f"are in Canvas")
    if not_done:
        print(f"  not done: {sum(not_done.values())} — "
              + ", ".join(f"{n} × {why}" for why, n in not_done.items()))
    if not_tried:
        print(stopped)
    if not_done or not_tried:
        print("  Re-running is safe — pairs that exist are skipped.")
    return 1 if not_done or not_tried else 0


if __name__ == "__main__":
    with _out.running("peer_review_assign.py", _REASONS):
        sys.exit(main())

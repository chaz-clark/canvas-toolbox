#!/usr/bin/env python3
"""
exempt_by_date.py — Bulk excuse assignments by due date or by assignment id.

PROBLEM
  Need to excuse a student from multiple assignments based on due date. Common
  scenarios: late enrollment (excuse all work before enrollment date), medical
  leave (excuse work during absence period), or administrative adjustments.
  Manually clicking "EX" for 20+ assignments in the gradebook is tedious and
  error-prone.

SOLUTION
  One command excuses the student from all assignments with due dates before
  a cutoff date (or before a specific week). Canvas marks each assignment as
  "EX" (excused) in the gradebook — the assignment doesn't count toward their
  grade, and the maximum total points adjust accordingly.

CANVAS BEHAVIOR
  "Excused" (shown as "EX" in gradebook) means:
    - Assignment doesn't count toward grade calculation
    - Maximum total points reduced by that assignment's point value
    - Canvas treats it like the assignment doesn't exist for that student
    - Student cannot submit to excused assignments

  Note: "Excused" and "exempt" are the same thing in Canvas — just different
  terminology for the same status. There's only one Canvas behavior.

HOW IT WORKS
  1. Fetch all published assignments (assignments, quizzes, discussions) as
     the student sees them, so each Due date is the student's own (#523)
  2. Filter to assignments with due_at before cutoff date
     (or, with --assignment-ids, to exactly the named published, dated ones)
  3. For each assignment, mark the student's submission as excused via Canvas
     Submissions API (PUT submission[excuse]: true; the response's `excused`
     field is checked — Canvas returns 200 even when it ignores the write)
  4. Dry-run by default — shows what would be excused without making changes

PII-FREE LOOKUP
  Resolve target student with EITHER:
    --user-id 123456        Canvas user_id (numeric)
    --deid-code S-68BC40    Code from grading/.deid_master.csv
                            (built by build_deid_master.py)

  The deid_code lookup reads ONLY the user_id column — student's name is
  never read, printed, or sent to the agent.

SCOPE — pick ONE (mutually exclusive)
  --before-date YYYY-MM-DD    Excuse all assignments due before this date
  --before-week N             Excuse all assignments due before week N
                              (calculates date from course start in .env)
  --assignment-ids 123,456    Excuse only these assignments (e.g. a student
                              who earned out of specific milestones)

USAGE — dry-run by default (use --apply to actually write)
  # Preview what would be excused (dry-run)
  uv run python lib/tools/exempt_by_date.py \\
    --user-id 123456 --before-date 2026-02-15

  # Apply: excuse student from assignments before date
  uv run python lib/tools/exempt_by_date.py \\
    --user-id 123456 --before-date 2026-02-15 --apply

  # Excuse by week number (before Week 5 = Weeks 1-4)
  uv run python lib/tools/exempt_by_date.py \\
    --deid-code S-68BC40 --before-week 5 --apply

  # Excuse only specific assignments (e.g. two milestones mid-term)
  uv run python lib/tools/exempt_by_date.py \\
    --user-id 123456 --assignment-ids 17248783,17248787 --apply

  # Undo: remove excused status from ALL of the student's excused assignments
  uv run python lib/tools/exempt_by_date.py \\
    --user-id 123456 --undo --apply

REQUIRES in .env:
  CANVAS_API_TOKEN, CANVAS_BASE_URL, CANVAS_COURSE_ID
  COURSE_START_DATE (for --before-week; format: YYYY-MM-DD)

REQUIRES (only if using --deid-code):
  grading/.deid_master.csv (built by build_deid_master.py)

Implements roadmap Phase 2 #10 — Global student exemption for late enrollment.
"""
from __future__ import annotations

import argparse
from _write_flag import add_write_flag  # #585: flags that change Canvas
import csv
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

try:
    import requests
except ImportError:
    print("ERROR: requests not installed. Run: uv sync", file=sys.stderr)
    raise SystemExit(1) from None

import _canvas_retry as _cr  # retry through a dropped connection (#445)
from canvas_course_guard import enforce as _course_guard  # set for an intervention (#475)
from grader_push import fetch_active_filter  # who is an active student, and the Test Student (#443)

try:
    from _env_loader import force_utf8_console, load_env
except ImportError:
    def force_utf8_console() -> None:
        pass
    def load_env() -> Path | None:
        return None

_TIMEOUT = 60
NO_ANSWER = "Canvas didn't answer"
STILL_BUSY = "Canvas was still busy"
UNCONFIRMED = "it couldn't be read back to confirm it"
_NO_ANSWER_LIMIT = 3  # assignments in a row with no answer before the run stops (#445)


def _req(method: str, url: str, **kwargs):
    """Every Canvas call goes through the retry rules (#445)."""
    return _cr.request(method, url, client=requests, **kwargs)


# ---------------------------------------------------------------------------
# User lookup (FERPA-safe)
# ---------------------------------------------------------------------------

def resolve_user_id_from_deid(deid_code: str, deid_master_path: Path) -> int | None:
    """Look up Canvas user_id from deid-code in .deid_master.csv.

    Reads ONLY the deid_code and user_id columns. Student name is never
    accessed. Returns None if code not found.
    """
    if not deid_master_path.exists():
        print(f"ERROR: {deid_master_path} not found.", file=sys.stderr)
        print("Run: uv run python lib/tools/build_deid_master.py", file=sys.stderr)
        return None

    with deid_master_path.open(encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            if row.get("deid_code") == deid_code:
                return int(row["user_id"])
    return None


# ---------------------------------------------------------------------------
# Date helpers
# ---------------------------------------------------------------------------

def parse_iso_date(date_str: str) -> datetime:
    """Parse YYYY-MM-DD to datetime (naive)."""
    return datetime.fromisoformat(date_str)


def week_number_to_cutoff_date(week: int, course_start_str: str) -> str:
    """Convert week number to cutoff date (first day of that week).

    Example: --before-week 5 with course starting 2026-01-13 returns
    "2026-02-10" (start of week 5). Assignments due before this date
    get excused.
    """
    start = parse_iso_date(course_start_str)
    # Week N starts on day (N-1)*7 after course start
    # Week 1 = days 0-6, Week 2 = days 7-13, Week 5 = days 28-34
    cutoff = start + timedelta(days=(week - 1) * 7)
    return cutoff.strftime("%Y-%m-%d")


# ---------------------------------------------------------------------------
# Canvas API
# ---------------------------------------------------------------------------

def fetch_published_assignments(base_url: str, course_id: str,
                                token: str, user_id: int) -> list[dict]:
    """The published, dated assignments AS THIS STUDENT SEES THEM (#523).

    GET /users/:user_id/courses/:course_id/assignments gives each assignment
    with this student's own dates: their override's Due if they have one, the
    assignment's own otherwise. A course read in the Teacher role applies other
    students' overrides instead (lesson L39), so another student's later or
    earlier Due could decide what this student is excused from. Assignments not
    given to this student aren't listed, and can't be excused anyway. Follows
    the Link header.
    """
    headers = {"Authorization": f"Bearer {token}"}
    out: list[dict] = []
    url: str | None = f"{base_url}/api/v1/users/{user_id}/courses/{course_id}/assignments"
    params: dict | None = {"per_page": 100}
    seen: set = set()
    while url and url not in seen:
        seen.add(url)
        r = _req("GET", url, headers=headers, params=params, timeout=_TIMEOUT)
        r.raise_for_status()
        for a in r.json() or []:
            # Only include published assignments with due dates
            if a.get("published") and a.get("due_at"):
                out.append(a)
        url, params = r.links.get("next", {}).get("url"), None
    return out


def filter_assignments_before_date(assignments: list[dict],
                                   cutoff_date_str: str) -> list[dict]:
    """Return assignments with due_at < cutoff_date_str (YYYY-MM-DD).

    Compares date prefix (first 10 chars) for simplicity — timezone
    precision isn't critical for enrollment-date scoping.
    """
    return [a for a in assignments if a["due_at"][:10] < cutoff_date_str]


def _response_excused(r) -> bool | None:
    """The `excused` flag from a submission response; None if unreadable."""
    try:
        return bool(r.json().get("excused"))
    except (ValueError, AttributeError):
        return None


def couldnt_read(what: str, exc: Exception) -> int:
    """A read failed before anything was changed: say so, plainly (#445)."""
    print(f"ERROR: couldn't read {what} from Canvas. Nothing was changed. "
          f"({type(exc).__name__})", file=sys.stderr)
    return 1


def _set_excused(base_url: str, course_id: str, assignment_id: int, user_id: int,
                 token: str, excuse: bool) -> str:
    """Set the student's submission excused (or not). Returns "" once Canvas shows
    it so, else why not, in plain words.

    PUT /api/v1/courses/:course_id/assignments/:assignment_id/submissions/:user_id
    with submission[excuse]. Write key is `excuse`; `excused` is the read-only
    response field, and Canvas ignores unknown keys with a 200, so the body is
    checked. Form-encoded, not JSON (P-LL1): Canvas answers 200 to a JSON `false`
    and leaves the submission excused, so --undo never undid anything (L46).
    Sending it again changes nothing, so it's retried (#445); one that still gets
    no answer may have landed, so the submission is read back."""
    headers = {"Authorization": f"Bearer {token}"}
    url = (f"{base_url}/api/v1/courses/{course_id}/assignments/"
           f"{assignment_id}/submissions/{user_id}")
    try:
        r = _req("PUT", url, headers=headers,
                 data={"submission[excuse]": "true" if excuse else "false"}, timeout=_TIMEOUT)
    except requests.RequestException as exc:
        why = f"{NO_ANSWER} after several tries ({type(exc).__name__})"
    else:
        if r.status_code in (200, 201):
            if _response_excused(r) is excuse:
                return ""
            return ("Canvas accepted it but did not mark it excused" if excuse
                    else "Canvas accepted it but it is still excused")
        if r.status_code in _cr._RETRY_STATUS:
            why = f"{STILL_BUSY} after several tries (HTTP {r.status_code})"
        elif r.status_code >= 500:
            why = f"Canvas had an error (HTTP {r.status_code})"
        else:
            return f"Canvas refused (HTTP {r.status_code})"
    # No answer, or an error: it may have landed anyway, so read it back.
    try:
        back = _req("GET", url, headers=headers, timeout=_TIMEOUT)
    except requests.RequestException:
        return f"{why}; {UNCONFIRMED}"
    if back.status_code != 200 or _response_excused(back) is None:
        return f"{why}; {UNCONFIRMED}"
    return "" if _response_excused(back) is excuse else why


def excuse_submission(base_url: str, course_id: str, assignment_id: int,
                      user_id: int, token: str) -> str:
    """Mark the submission excused. "" on success, else why not."""
    return _set_excused(base_url, course_id, assignment_id, user_id, token, True)


def unexcuse_submission(base_url: str, course_id: str, assignment_id: int,
                        user_id: int, token: str) -> str:
    """Remove excused status (used by --undo). "" on success, else why not."""
    return _set_excused(base_url, course_id, assignment_id, user_id, token, False)


def apply_all(targets: list[tuple[int, str]], set_one, verb: str
              ) -> tuple[list, list, list, list]:
    """Run set_one(assignment_id) over targets [(id, label)], stopping once Canvas
    has failed to answer 3 in a row (#445). Returns (done, not_done, unsure,
    not_tried); unsure is what got no answer and couldn't be read back."""
    done: list[str] = []
    not_done: list[str] = []
    unsure: list[str] = []
    streak = 0
    for i, (aid, label) in enumerate(targets):
        if streak >= _NO_ANSWER_LIMIT:
            return done, not_done, unsure, [lbl for _, lbl in targets[i:]]
        why = set_one(aid)
        if why:
            print(f"  ✗ {label}: {why}", file=sys.stderr)
            (unsure if UNCONFIRMED in why else not_done).append(f"{label}: {why}")
        else:
            print(f"  ✓ {verb}: {label}")
            done.append(label)
        streak = streak + 1 if why.startswith((NO_ANSWER, STILL_BUSY)) else 0
    return done, not_done, unsure, []


def report(not_done: list[str], unsure: list[str], not_tried: list[str]) -> None:
    """The closing lines: what wasn't done, isn't known and wasn't tried (#445)."""
    if not_done:
        print(f"\nNot done: {len(not_done)}")
        for line in not_done:
            print(f"  - {line}")
    if unsure:
        print(f"\nUnsure: {len(unsure)} (it may have landed; check the gradebook)")
        for line in unsure:
            print(f"  - {line}")
    if not_tried:
        print(f"\nNot tried: {len(not_tried)} (Canvas didn't answer {_NO_ANSWER_LIMIT} "
              f"in a row, so the run stopped)")
        for line in not_tried:
            print(f"  - {line}")
    if not_done or unsure or not_tried:
        print("Running the same command again is safe: setting an assignment that's "
              "already set changes nothing.")


def fetch_excused_assignments(base_url: str, course_id: str, user_id: int,
                              token: str) -> list[int]:
    """Fetch list of assignment IDs that are currently excused for user.

    Used by --undo to know which assignments to unexcuse. This endpoint pages by
    bookmark: it answers page=2 with 400 ("follow `next` links"), so the Link
    header is followed, as fetch_published_assignments does.
    """
    headers = {"Authorization": f"Bearer {token}"}
    excused_ids: list[int] = []
    url: str | None = f"{base_url}/api/v1/courses/{course_id}/students/submissions"
    params: dict | None = {"student_ids[]": user_id, "per_page": 100}
    seen: set = set()
    while url and url not in seen:
        seen.add(url)
        r = _req("GET", url, headers=headers, params=params, timeout=_TIMEOUT)
        r.raise_for_status()
        for sub in r.json() or []:
            if sub.get("excused"):
                excused_ids.append(sub["assignment_id"])
        url, params = r.links.get("next", {}).get("url"), None
    return excused_ids


# ---------------------------------------------------------------------------
# Main logic
# ---------------------------------------------------------------------------

def main() -> int:
    force_utf8_console()

    parser = argparse.ArgumentParser(
        description="Bulk excuse a student's assignments by due date or id.",
    )
    parser.add_argument("--user-id", type=int,
                       help="Canvas user_id (numeric)")
    parser.add_argument("--deid-code",
                       help="Deid code from grading/.deid_master.csv")

    # Scope: mutually exclusive
    scope = parser.add_mutually_exclusive_group(required=True)
    scope.add_argument("--before-date",
                      help="Excuse assignments due before YYYY-MM-DD, by the student's "
                           "own Due date: their override's if they have one, the "
                           "assignment's otherwise (#523)")
    scope.add_argument("--before-week", type=int,
                      help="Excuse assignments due before week N, by the student's "
                           "own Due date (as --before-date)")
    scope.add_argument("--assignment-ids",
                      help="Excuse only these assignments (comma-separated "
                           "Canvas assignment IDs, e.g. 123,456)")
    scope.add_argument("--undo", action="store_true",
                      help="Remove excused status (undo previous exemptions)")

    add_write_flag(parser, "--apply", action="store_true",
                       help="Actually write changes (default is dry-run)")

    args = parser.parse_args()

    # Validate user lookup
    if not args.user_id and not args.deid_code:
        print("ERROR: Must provide --user-id or --deid-code", file=sys.stderr)
        return 1

    if args.user_id and args.deid_code:
        print("ERROR: Provide only ONE of --user-id or --deid-code",
              file=sys.stderr)
        return 1

    # Load environment
    load_env()
    token = os.environ.get("CANVAS_API_TOKEN")
    base_url = os.environ.get("CANVAS_BASE_URL", "").rstrip("/")
    course_id = os.environ.get("CANVAS_COURSE_ID")
    course_start = os.environ.get("COURSE_START_DATE")

    if base_url and not base_url.startswith("http"):
        base_url = "https://" + base_url

    if not token or not base_url or not course_id:
        print("ERROR: Missing required .env: CANVAS_API_TOKEN, "
              "CANVAS_BASE_URL, CANVAS_COURSE_ID", file=sys.stderr)
        return 1

    # The course guard, set for an intervention (#475): a course with students
    # enrolled is the normal target; a folder above several courses still refuses.
    _course_guard(base_url, {"Authorization": f"Bearer {token}"}, course_id,
                  mode="write" if args.apply else "read", per_student=True)

    if args.before_week and not course_start:
        print("ERROR: --before-week requires COURSE_START_DATE in .env",
              file=sys.stderr)
        return 1

    # Resolve user_id
    if args.deid_code:
        deid_master = Path("grading/.deid_master.csv")
        user_id = resolve_user_id_from_deid(args.deid_code, deid_master)
        if not user_id:
            print(f"ERROR: deid_code '{args.deid_code}' not found in "
                  f"{deid_master}", file=sys.stderr)
            return 1
        print(f"Resolved {args.deid_code} → user_id {user_id}")
    else:
        user_id = args.user_id
        print(f"Using user_id {user_id}")

    # Only an active, real student of this course (#443). Excusing work for the Test
    # Student, a withdrawn student or someone who isn't here changes the wrong record.
    try:
        active, inactive, test_student = fetch_active_filter(
            base_url, course_id, {"Authorization": f"Bearer {token}"})
    except requests.RequestException as exc:
        print(f"ERROR: couldn't check that user {user_id} is a student in course {course_id} "
              f"({type(exc).__name__}). Nothing was changed.", file=sys.stderr)
        return 1
    uid = int(user_id)
    if test_student is not None and uid == test_student:
        print(f"ERROR: user {user_id} is the course's Test Student. Nothing was changed.",
              file=sys.stderr)
        return 1
    if uid in inactive and not args.undo:
        print(f"ERROR: user {user_id}'s enrollment in course {course_id} is "
              f"{inactive[uid]}, not active. Nothing was changed. (--undo still works, to "
              f"reverse an earlier excusal.)", file=sys.stderr)
        return 1
    if uid not in active and uid not in inactive:
        print(f"ERROR: user {user_id} isn't a student in course {course_id}. Nothing was "
              f"changed.", file=sys.stderr)
        return 1

    # Handle --undo
    if args.undo:
        print("\n--undo mode: removing excused status from all assignments")
        print("Fetching currently excused assignments...")
        try:
            excused_ids = fetch_excused_assignments(base_url, course_id, user_id, token)
        except requests.RequestException as exc:
            return couldnt_read("this student's excused assignments", exc)

        if not excused_ids:
            print("No excused assignments found for this student.")
            return 0

        print(f"Found {len(excused_ids)} excused assignments")

        if not args.apply:
            print("\nDRY-RUN: Would unexcuse these assignment IDs:")
            for aid in excused_ids:
                print(f"  - {aid}")
            print("\nRe-run with --apply to actually remove excused status.")
            return 0

        print("\nRemoving excused status...")
        done, not_done, unsure, not_tried = apply_all(
            [(aid, f"assignment {aid}") for aid in excused_ids],
            lambda aid: unexcuse_submission(base_url, course_id, aid, user_id, token),
            "Unexcused")
        print(f"\n✓ Unexcused {len(done)}/{len(excused_ids)} assignments")
        report(not_done, unsure, not_tried)
        return 0 if len(done) == len(excused_ids) else 1

    # Determine scope
    if args.assignment_ids is not None:
        try:
            wanted = {int(x) for x in args.assignment_ids.split(",") if x.strip()}
        except ValueError:
            wanted = None
        if not wanted:
            print("ERROR: --assignment-ids must be comma-separated integers",
                  file=sys.stderr)
            return 1
        print(f"Excusing {len(wanted)} specific assignment(s)")
        print("\nFetching published assignments...")
        try:
            all_assignments = fetch_published_assignments(base_url, course_id, token, user_id)
        except requests.RequestException as exc:
            return couldnt_read("the student's assignments", exc)
        target_assignments = [a for a in all_assignments if a["id"] in wanted]
        missing = wanted - {a["id"] for a in target_assignments}
        if missing:
            print(f"ERROR: not a published, dated assignment given to this student in "
                  f"course {course_id}: {sorted(missing)}", file=sys.stderr)
            return 1
        scope_desc = f"assignments {sorted(wanted)}"
    else:
        if args.before_week:
            assert course_start  # --before-week without it returned 1 above
            cutoff_date = week_number_to_cutoff_date(args.before_week, course_start)
            print(f"Excusing assignments before Week {args.before_week} "
                  f"(before {cutoff_date})")
        else:
            cutoff_date = args.before_date
            print(f"Excusing assignments before {cutoff_date}")

        # Fetch and filter assignments
        print("\nFetching published assignments...")
        try:
            all_assignments = fetch_published_assignments(base_url, course_id, token, user_id)
        except requests.RequestException as exc:
            return couldnt_read("the student's assignments", exc)
        print(f"Found {len(all_assignments)} published assignments with due dates, "
              f"by this student's own Due dates")

        target_assignments = filter_assignments_before_date(all_assignments, cutoff_date)
        print(f"Found {len(target_assignments)} assignments due before {cutoff_date}")
        scope_desc = f"assignments before {cutoff_date}"

    if not target_assignments:
        print("\nNo assignments to excuse.")
        return 0

    # Display what will be excused
    print("\nAssignments to excuse:")
    for a in target_assignments:
        due_date = a["due_at"][:10]
        points = a.get("points_possible", 0)
        print(f"  - [{a['id']}] {a['name']} (due {due_date}, {points} pts)")

    if not args.apply:
        print("\nDRY-RUN: No changes made.")
        print("Re-run with --apply to actually excuse these assignments.")
        return 0

    # Apply excused status
    print("\nExcusing assignments...")
    done, not_done, unsure, not_tried = apply_all(
        [(a["id"], f"[{a['id']}] {a['name']}") for a in target_assignments],
        lambda aid: excuse_submission(base_url, course_id, aid, user_id, token),
        "Excused")
    print(f"\n✓ Excused {len(done)}/{len(target_assignments)} assignments")
    if len(done) < len(target_assignments):
        report(not_done, unsure, not_tried)
        return 1
    print(f"Student {user_id} is now exempt from {scope_desc}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

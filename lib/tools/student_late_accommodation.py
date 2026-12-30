#!/usr/bin/env python3
"""
student_late_accommodation.py — Per-student "submit anything late"
accommodation via Canvas assignment overrides.

A routine faculty accommodation: ONE student gets permission to submit
late on some (or all) assignments. The class is unaffected.

HOW THE OVERRIDE IS BUILT
  For each target assignment, write a per-student assignment override that:
    - keeps the assignment's normal `unlock_at` (open date)
    - keeps the assignment's normal `due_at`    (due date)
    - sets `lock_at` explicitly EMPTY (no Until date) → student can submit
      after the due date; submission shows up marked "late" but is still
      accepted. Leaving `lock_at` out does NOT do this: Canvas then keeps the
      assignment's own Until date for the student (#505).

The student STILL sees the original due date in their student-view (no
artificial deadline extension shown); they just don't get locked out
when the due date passes.

PII-FREE LOOKUP
  Resolve the target student with EITHER:
    --user-id 123456        the bare Canvas user_id
    --deid-code S-68BC40    looked up in grading/.deid_master.csv
                            (built by build_deid_master.py)
  The deid_code lookup reads ONLY the user_id column of the master —
  the student's name is never read, printed, or sent to the agent.

CAVEAT WE LEARNED (DS 460 pilot, 2026-06-26)
  Canvas's GET /assignments/:id/overrides endpoint can hang / be very
  slow on some courses. The --apply path therefore POSTs the override
  directly (after fetching ONE assignment's dates) and does NOT pre-list
  existing overrides. It reads them only when Canvas refuses the new one
  (the student already has an override there, #511) and for --remove.

SCOPE — pick ONE of these (mutually exclusive)
  --assignment-id <id>      ONE specific assignment
  --all                     ALL published assignments (whole semester,
                            backdated — students get override on past-due
                            items too)
  --from YYYY-MM-DD         Assignments with due_at >= YYYY-MM-DD (rest
                            of semester from a specific date forward)
  --from-days-ago N         Assignments with due_at >= today - N days
                            (rolling window; e.g. --from-days-ago 14
                            covers the last two weeks through the end
                            of the term — the recommended default for
                            "give them grace from when they hit the
                            wall through the end of the semester")

USAGE — dry-run by default (use --apply to actually write)
  # Preview adding accommodation to ONE assignment
  uv run python lib/tools/student_late_accommodation.py \\
    --deid-code S-68BC40 --assignment-id 123

  # Apply to ONE assignment
  uv run python lib/tools/student_late_accommodation.py \\
    --user-id 900001 --assignment-id 123 --apply

  # Apply across ALL published assignments (whole semester, backdated)
  uv run python lib/tools/student_late_accommodation.py \\
    --deid-code S-68BC40 --all --apply

  # From a specific date forward (rest of semester)
  uv run python lib/tools/student_late_accommodation.py \\
    --deid-code S-68BC40 --from 2026-04-01 --apply

  # Rolling window: last 2 weeks through end of semester
  uv run python lib/tools/student_late_accommodation.py \\
    --deid-code S-68BC40 --from-days-ago 14 --apply

  # SAS test_reschedule: shift dates forward 7 days (vs the default
  # "drop lock_at" mode used for occasional_extensions)
  uv run python lib/tools/student_late_accommodation.py \\
    --deid-code S-68BC40 --assignment-id 123 --shift-by-days 7 --apply

  # Remove the accommodation (cleanly undo) — scope flags work for
  # remove too, so you can undo across the same window you applied.
  # Only overrides this tool made for this student alone are deleted;
  # shared or hand-made ones are skipped with the reason (#510).
  uv run python lib/tools/student_late_accommodation.py \\
    --deid-code S-68BC40 --all --remove --apply

REQUIRES in .env: CANVAS_API_TOKEN, CANVAS_BASE_URL, CANVAS_COURSE_ID
REQUIRES: a deid master built by lib/tools/build_deid_master.py (only
if you use --deid-code; --user-id works without it).

Resolves issue #109 — course-wide de-id master + per-student
accommodation primitives. Lifted from the DS 460 pilot and generalized.
"""
from __future__ import annotations

import argparse
from _write_flag import add_write_flag  # #585: flags that change Canvas

try:
    from _env_loader import force_utf8_console
except ImportError:
    def force_utf8_console() -> None:
        pass

try:
    from _override_recalc_helper import force_recalc_for_student
except ImportError:
    # If helper not available, define a no-op
    def force_recalc_for_student(*args, **kwargs) -> int:
        return 0  # No-op if _env_loader not available
import csv
import os
import re
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import requests

import _canvas_retry as _cr  # retry through a dropped connection; never re-send an unsure create (#445)
from canvas_course_guard import enforce as _course_guard  # set for an intervention (#475)
from _student_here import not_here

try:
    from dotenv import load_dotenv
    # ~/.canvas/config holds the shared, rotating token and ONLY _env_loader
    # reads it (#293). A bare load_dotenv() sees .env alone, so a repo whose
    # .env carries no token resolves to an empty bearer and 401s as though the
    # token were revoked.
    try:
        from _env_loader import load_env
        load_env()
    except ImportError:
        load_dotenv()
except ImportError:
    pass


_DEFAULT_MASTER = Path("grading/.deid_master.csv")
_OVERRIDE_TITLE = "Late-work accommodation (no close date)"
_SHIFT_TITLE = "Test reschedule (date-shifted)"
# The only titles this tool writes; --remove deletes nothing else (#510).
_TOOL_TITLES = (_OVERRIDE_TITLE, _SHIFT_TITLE)
_TIMEOUT = 30
NO_ANSWER = "Canvas didn't answer"
STILL_BUSY = "Canvas was still busy"
_NO_ANSWER_LIMIT = 3  # assignments in a row with no answer before the run stops (#445)


def _req(method: str, url: str, **kwargs):
    """Every Canvas call goes through the retry rules (#445). A create (POST) whose
    reply was lost raises _cr.UnsureWrite and is never sent again."""
    return _cr.request(method, url, client=requests, **kwargs)


# ---------------------------------------------------------------------------
# Pure helpers (no I/O — easy to unit-test)
# ---------------------------------------------------------------------------

def resolve_user_id_from_master(master_path: Path, deid_code: str) -> int:
    """Look up a deid_code in the master CSV and return the user_id.

    Reads ONLY the user_id column (the sortable_name column is never read
    or printed). Raises FileNotFoundError if the master doesn't exist;
    raises KeyError if the deid_code isn't present.
    """
    if not master_path.exists():
        raise FileNotFoundError(
            f"deid master not found at {master_path}. "
            f"Build it first with: "
            f"uv run python lib/tools/build_deid_master.py"
        )
    target = deid_code.strip().upper()
    with master_path.open(encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            if row["deid_code"].strip().upper() == target:
                return int(row["user_id"])
    raise KeyError(
        f"deid_code {deid_code!r} not found in {master_path}. "
        f"Did you rebuild the master after a roster change?"
    )


def build_override_payload(assignment: dict, user_id: int,
                           title: str = _OVERRIDE_TITLE) -> dict:
    """Build the POST body for a late-work accommodation override.

    Keeps `unlock_at` + `due_at` from the assignment and sends `lock_at`
    EMPTY, so the student has no Until date. A missing `lock_at` is not
    overridden: the assignment's own Until date would still apply (#505).
    Returns form-encoded
    field/value pairs (the Canvas API quirk: array fields use [] suffix).
    """
    data: dict[str, str | int] = {
        "assignment_override[student_ids][]": user_id,
        "assignment_override[title]": title,
    }
    if assignment.get("due_at"):
        data["assignment_override[due_at]"] = assignment["due_at"]
    if assignment.get("unlock_at"):
        data["assignment_override[unlock_at]"] = assignment["unlock_at"]
    # Sent EMPTY on purpose: omitting it keeps the assignment's Until date (#505)
    data["assignment_override[lock_at]"] = ""
    return data


def filter_my_overrides(overrides: list[dict], user_id: int) -> list[dict]:
    """From the assignment's overrides list, return only the ones
    targeted at this specific user_id."""
    return [o for o in (overrides or [])
            if user_id in (o.get("student_ids") or [])]


def skip_reason(override: dict, user_id: int) -> str | None:
    """Why the tool must leave this override alone, or None if it may delete it
    (--remove) or repair it (--apply, #511).

    Deleting an override removes it for every student it lists, and an override
    the instructor made in Assign To is theirs, not ours. So --remove deletes
    only an override this tool wrote (by title) for this student alone (#510).
    """
    others = [s for s in (override.get("student_ids") or []) if s != user_id]
    if others:
        return (f"shared with {len(others)} other student(s); changing or deleting it would "
                f"change their dates too")
    if override.get("title") not in _TOOL_TITLES:
        return f"not made by this tool (title {override.get('title')!r})"
    return None


def existing_override_action(override: dict, user_id: int,
                             shifting: bool) -> tuple[str, str | None]:
    """What --apply does when Canvas refuses a new override because the student
    already has one on the assignment (#511): ("repair", None) or ("skip", why).

    Only the tool's own late grace for this student alone is repaired, by late
    grace. A reschedule already made by this tool is left as it is: since #521 a
    second run would compute the same dates, and a different shift means removing
    the old one first (--remove), so the change is deliberate.
    """
    why = skip_reason(override, user_id)
    if why:
        return "skip", why
    title = override.get("title")
    if shifting:
        if title == _SHIFT_TITLE:
            return "done", ("already rescheduled by this tool; to shift it by a different "
                            "number of days, --remove it first")
        return "skip", "already has late grace here; a reschedule would replace it"
    if title == _SHIFT_TITLE:
        return "skip", "already rescheduled here; late grace would replace the reschedule"
    if "lock_at" in override and override["lock_at"] is None:
        # Canvas lists lock_at only when the override sets it: present and null
        # means the Until date is already removed (made by 2.13.4 or later).
        return "done", "already has late grace with no Until date"
    return "repair", None


def build_repair_payload(override: dict, user_id: int) -> dict:
    """PUT body that gives an existing late-grace override no Until date (#511).

    Canvas's docs say every overridden value must be sent again in a PUT to be
    kept, so the override's own Due and Available from dates go back unchanged,
    with lock_at empty.
    """
    data: dict[str, str | int] = {
        "assignment_override[student_ids][]": user_id,
        "assignment_override[title]": override.get("title") or _OVERRIDE_TITLE,
        "assignment_override[lock_at]": "",
    }
    for field in ("due_at", "unlock_at"):
        if override.get(field):
            data[f"assignment_override[{field}]"] = override[field]
    return data


def module_blocks(modules: list[dict], assignment: dict,
                  new_available_from: str | None, now: str) -> list[str]:
    """Why the student's modules will still lock them out of this assignment (#508).

    A module that opens later wins over a student's earlier Available from, and
    a module whose prerequisites the student hasn't finished stays locked
    (lesson L37). Canvas has no per-student dates on a module, so the tool can
    only say so. Flagged: a module that opens after the student's new Available
    from (`new_available_from` is None for late grace, which keeps the
    assignment's own); and a module past its opening that is still locked for
    the student, which means unfinished prerequisites. A module that simply
    hasn't opened yet isn't flagged for late grace: it takes effect then.
    `modules` is GET /modules?student_id=…&include[]=items; a Classic Quiz is
    listed there as type "Quiz" with its quiz id.
    """
    keys = {("Assignment", assignment.get("id"))}
    if assignment.get("quiz_id"):
        keys.add(("Quiz", assignment["quiz_id"]))
    topic = (assignment.get("discussion_topic") or {}).get("id")
    if topic:
        keys.add(("Discussion", topic))
    names = {m.get("id"): m.get("name") for m in modules}
    out = []
    for m in modules:
        if m.get("state") != "locked":
            continue
        if not any((i.get("type"), i.get("content_id")) in keys for i in m.get("items") or []):
            continue
        opens = m.get("unlock_at")
        if opens and opens > now:
            if new_available_from and new_available_from < opens:
                out.append(f"its module {m.get('name')!r} opens {opens}, after the student's "
                           f"new Available from ({new_available_from}); they can't open it before then")
        elif m.get("prerequisite_module_ids"):
            needs = ", ".join(repr(names.get(i, i)) for i in m["prerequisite_module_ids"])
            out.append(f"its module {m.get('name')!r} stays locked until the student finishes {needs}")
    return out


def cutoff_from_days_ago(days: int, today: date | None = None) -> str:
    """Return YYYY-MM-DD for (today - days). The `today` parameter
    exists for testability — defaults to actual today."""
    if today is None:
        today = date.today()
    return (today - timedelta(days=int(days))).isoformat()


def shift_iso_timestamp(ts: str | None, days: int) -> str | None:
    """Shift an ISO 8601 timestamp forward by N days, preserving the
    time-of-day and timezone suffix. Returns None if `ts` is None (so
    callers can pass through null dates).

    Canvas's due_at / unlock_at / lock_at are ISO strings like
    '2026-04-15T23:59:00Z'. We split at 'T', advance the date part by N
    days using date.fromisoformat + timedelta, and re-join. This avoids
    pulling in a full timezone-aware parser for what's a simple offset.
    """
    if not ts:
        return None
    date_part = ts[:10]   # YYYY-MM-DD
    rest = ts[10:]        # T..HH:MM:SSZ (or whatever suffix Canvas sent)
    shifted = (date.fromisoformat(date_part) + timedelta(days=int(days))).isoformat()
    return shifted + rest


def build_shift_payload(assignment: dict, user_id: int, days: int,
                        title: str = _SHIFT_TITLE) -> dict:
    """Build the POST body for a date-shift override (test_reschedule).

    Different from build_override_payload: instead of dropping lock_at,
    this SHIFTS all three dates (unlock_at, due_at, lock_at) forward by
    N days. The student gets a moved availability window — they still
    have a hard close, just N days later.

    Used for SAS `test_reschedule` (catalog key). Different intent from
    `occasional_extensions` (which uses build_override_payload to drop
    lock_at). Faculty picks per accommodation letter.
    """
    data: dict[str, str | int] = {
        "assignment_override[student_ids][]": user_id,
        "assignment_override[title]": title,
    }
    unlock = shift_iso_timestamp(assignment.get("unlock_at"), days)
    due = shift_iso_timestamp(assignment.get("due_at"), days)
    lock = shift_iso_timestamp(assignment.get("lock_at"), days)
    if unlock:
        data["assignment_override[unlock_at]"] = unlock
    if due:
        data["assignment_override[due_at]"] = due
    if lock:
        data["assignment_override[lock_at]"] = lock
    return data


def filter_assignments_by_due_from(assignments: list[dict],
                                   cutoff_date_str: str) -> list[dict]:
    """Return assignments whose due_at >= cutoff_date_str (YYYY-MM-DD).

    Compares the date-prefix of due_at (first 10 chars) against the cutoff,
    which lets us avoid timezone parsing — close enough for accommodation
    scoping (the operator picking "from April 1" doesn't care whether
    an assignment due at 1am UTC on April 1 counts).

    Assignments with null/missing due_at are EXCLUDED — undated
    assignments aren't typically what "from a date" means.
    """
    out = []
    for a in assignments:
        due_at = a.get("due_at")
        if not due_at:
            continue
        if due_at[:10] >= cutoff_date_str:
            out.append(a)
    return out


# ---------------------------------------------------------------------------
# Canvas API
# ---------------------------------------------------------------------------

def fetch_published_assignments(base_url: str, course_id: str,
                                token: str) -> list[dict]:
    """GET /courses/:id/assignments and return ONLY the published ones
    as full dicts (so callers can filter by due_at).

    Paginates over all pages. The assignment's OWN dates: a read in the Teacher
    role applies students' overrides by default, so another student's would leak
    in (#521).
    """
    headers = {"Authorization": f"Bearer {token}"}
    out: list[dict] = []
    page = 1
    while True:
        r = _req("GET", f"{base_url}/api/v1/courses/{course_id}/assignments",
            headers=headers,
            params={"per_page": 100, "page": page, "override_assignment_dates": "false"},
            timeout=_TIMEOUT,
        )
        r.raise_for_status()
        batch = r.json()
        if not batch:
            break
        for a in batch:
            if a.get("published"):
                out.append(a)
        page += 1
    return out


def fetch_assignment(base_url: str, course_id: str, assignment_id: int,
                     token: str) -> dict:
    """The assignment with its OWN dates. A read in the Teacher role applies
    students' overrides by default, so the dates could be another student's, and
    every override built from them would carry that student's dates (#521)."""
    headers = {"Authorization": f"Bearer {token}"}
    r = _req("GET", f"{base_url}/api/v1/courses/{course_id}/assignments/{assignment_id}",
        headers=headers, params={"override_assignment_dates": "false"}, timeout=_TIMEOUT,
    )
    r.raise_for_status()
    return r.json()


def post_override(base_url: str, course_id: str, assignment_id: int,
                  payload: dict, token: str) -> tuple[int, dict]:
    headers = {"Authorization": f"Bearer {token}"}
    r = _req("POST", f"{base_url}/api/v1/courses/{course_id}/assignments/{assignment_id}/overrides",
        headers=headers, data=payload, timeout=_TIMEOUT,
    )
    try:
        body = r.json()
    except ValueError:
        body = {}
    return r.status_code, body


def fetch_student_modules(base_url: str, course_id: str, user_id: int,
                          token: str) -> list[dict]:
    """The course's modules as this student sees them (state, prerequisites), with
    their items. Canvas may leave out a module's items "if it deems them too
    numerous", so those are fetched separately. Follows the Link header."""
    headers = {"Authorization": f"Bearer {token}"}

    def get_all(url: str, params: dict) -> list[dict]:
        out: list[dict] = []
        seen: set = set()
        p: dict | None = {**params, "per_page": 100}
        while url and url not in seen:
            seen.add(url)
            r = _req("GET", url, headers=headers, params=p, timeout=_TIMEOUT)
            r.raise_for_status()
            out += r.json() or []
            url, p = r.links.get("next", {}).get("url"), None
        return out

    base = f"{base_url}/api/v1/courses/{course_id}/modules"
    modules = get_all(base, {"student_id": user_id, "include[]": "items"})
    for m in modules:
        if "items" not in m:
            m["items"] = get_all(f"{base}/{m['id']}/items", {"student_id": user_id})
    return modules


def put_override(base_url: str, course_id: str, assignment_id: int,
                 override_id: int, payload: dict, token: str) -> tuple[int, dict]:
    headers = {"Authorization": f"Bearer {token}"}
    r = _req("PUT", f"{base_url}/api/v1/courses/{course_id}/assignments/{assignment_id}/overrides/{override_id}",
        headers=headers, data=payload, timeout=_TIMEOUT,
    )
    try:
        body = r.json()
    except ValueError:
        body = {}
    return r.status_code, body


def list_overrides(base_url: str, course_id: str, assignment_id: int,
                   token: str) -> list[dict]:
    """SLOW on some courses — used by --remove, and by --apply only after Canvas
    refuses a new override (#511)."""
    headers = {"Authorization": f"Bearer {token}"}
    # Every page, by the Link header: the overrides list ignores ?page= (#506).
    out: list[dict] = []
    url: str | None = f"{base_url}/api/v1/courses/{course_id}/assignments/{assignment_id}/overrides"
    params: dict | None = {"per_page": 100}
    seen: set = set()
    while url and url not in seen:
        seen.add(url)
        r = _req("GET", url, headers=headers, params=params, timeout=_TIMEOUT)
        r.raise_for_status()
        out += r.json() or []
        url = r.links.get("next", {}).get("url")
        params = None
    return out


def delete_override(base_url: str, course_id: str, assignment_id: int,
                    override_id: int, token: str) -> int:
    headers = {"Authorization": f"Bearer {token}"}
    r = _req("DELETE", f"{base_url}/api/v1/courses/{course_id}/assignments/{assignment_id}/overrides/{override_id}",
        headers=headers, timeout=_TIMEOUT,
    )
    return r.status_code


# ---------------------------------------------------------------------------
# One assignment at a time (#445): (state, detail, counts-toward-the-stop)
# ---------------------------------------------------------------------------

def _exc_reason(exc: Exception) -> tuple[str, bool]:
    """A plain reason for a failed call, and whether it was no answer (which
    counts toward the stop). A refusal Canvas did answer (404, 401) isn't."""
    if isinstance(exc, requests.HTTPError):
        code = getattr(getattr(exc, "response", None), "status_code", None)
        if code is None:
            m = re.search(r"\b([45]\d\d)\b", str(exc))
            code = int(m.group(1)) if m else None
        if code in _cr._RETRY_STATUS:
            return f"{STILL_BUSY} after several tries (HTTP {code})", True
        return f"Canvas refused or failed (HTTP {code})", False
    return f"{NO_ANSWER} after several tries ({type(exc).__name__})", True


def _code_reason(code: int) -> tuple[str, bool]:
    if code in _cr._RETRY_STATUS:
        return f"{STILL_BUSY} after several tries (HTTP {code})", True
    if code >= 500:
        return f"Canvas had an error (HTTP {code})", False
    return f"Canvas refused (HTTP {code})", False


def _is_this_runs(o: dict, payload: dict, user_id: int) -> bool:
    """Whether an override read back is the one this payload makes: the tool's own
    title, this student alone, and the same Available from, Due and Until."""
    if (o.get("student_ids") or []) != [user_id]:
        return False
    if o.get("title") != payload.get("assignment_override[title]"):
        return False
    return all((payload.get(f"assignment_override[{f}]") or None) == (o.get(f) or None)
               for f in ("unlock_at", "due_at", "lock_at"))


def add_one(base_url: str, course_id: str, token: str, uid: int, aid: int,
            shift_by_days: int | None) -> tuple[str, str, bool]:
    """Give the student late grace (or a reschedule) on one assignment. States:
    done, already, repaired, skipped, not done, unsure. The override is never sent
    twice: a lost reply or a server error is settled by reading the overrides back
    (P-LL6), and an override that isn't this run's goes to the #511 handling."""
    try:
        assignment = fetch_assignment(base_url, course_id, aid, token)
    except requests.RequestException as exc:
        why, counts = _exc_reason(exc)
        return "not done", f"couldn't read the assignment: {why}", counts
    payload = (build_shift_payload(assignment, uid, shift_by_days) if shift_by_days
               else build_override_payload(assignment, uid))

    def mine() -> list[dict]:
        return filter_my_overrides(list_overrides(base_url, course_id, aid, token), uid)

    try:
        code, body = post_override(base_url, course_id, aid, payload, token)
    except _cr.UnsureWrite:
        code, body = None, {}
    except requests.RequestException as exc:
        return ("not done",) + _exc_reason(exc)
    if code in (200, 201):
        return ("done", f"override id={body.get('id')} due={body.get('due_at')} "
                        f"unlock={body.get('unlock_at')} lock={body.get('lock_at')}", False)
    if code in _cr._RETRY_STATUS:
        return ("not done",) + _code_reason(code)
    if code is None or code >= 500:
        # The reply was lost, or a server error: it may have landed. Never sent
        # again (Canvas refuses a second one anyway, L49): read it back.
        found = _cr.settle(mine)
        if not found:
            return ("unsure", "Canvas's reply was lost, or it answered with a server error, "
                              "and the override couldn't be confirmed: check the student's "
                              "dates in the assignment's Assign To", True)
        o = found[0]
        if _is_this_runs(o, payload, uid):
            return "done", f"override id={o.get('id')} (confirmed by reading it back)", False
    else:
        # Canvas refuses a second override for the same student. Look only now,
        # so the normal path never lists overrides (#511).
        reason = str(body.get("errors") or body.get("message") or "no reason given")[:200]
        try:
            found = mine()
        except requests.RequestException as exc:
            return ("not done", f"HTTP {code}: {reason}; couldn't read the overrides to check "
                                f"({_exc_reason(exc)[0]}), so running it again may help", False)
        if not found:
            return "not done", f"HTTP {code}: {reason}", False
        o = found[0]
    label = (f"override {o['id']} {o.get('title')!r} "
             f"({len(o.get('student_ids') or [])} student(s))")
    action, why = existing_override_action(o, uid, bool(shift_by_days))
    if action == "done":
        return "already", f"{label}: {why}. Nothing sent.", False
    if action == "skip":
        return ("skipped", f"the student already has {label}: {why}. Nothing sent; change it "
                           f"in Canvas's Assign To if needed.", False)
    try:
        code, body = put_override(base_url, course_id, aid, o["id"],
                                  build_repair_payload(o, uid), token)
    except requests.RequestException as exc:
        why, counts = _exc_reason(exc)
        return "not done", f"repairing {label}: {why}", counts
    if code in (200, 201):
        return ("repaired", f"{label} was already there; Until date removed "
                            f"(due={body.get('due_at')})", False)
    why, counts = _code_reason(code)
    return "not done", f"repairing {label}: {why}", counts


def remove_one(base_url: str, course_id: str, token: str, uid: int, aid: int,
               apply: bool) -> list[tuple[str, str, bool]]:
    """Remove the tool's own overrides for this student on one assignment. One
    (state, detail, counts) per override; states: none, skipped, would, done,
    not done. A delete that comes back 404 is already gone (#445)."""
    try:
        overrides = list_overrides(base_url, course_id, aid, token)
    except requests.RequestException as exc:
        why, counts = _exc_reason(exc)
        return [("not done", f"couldn't read its overrides: {why}", counts)]
    mine = filter_my_overrides(overrides, uid)
    if not mine:
        return [("none", "no override for this student", False)]
    out: list[tuple[str, str, bool]] = []
    for o in mine:
        label = (f"override {o['id']} {o.get('title')!r} "
                 f"({len(o.get('student_ids') or [])} student(s))")
        why = skip_reason(o, uid)
        if why:
            out.append(("skipped", f"{label}: {why}. Change it in Canvas's Assign To if it "
                                   f"should go.", False))
            continue
        if not apply:
            out.append(("would", f"would remove {label}", False))
            continue
        try:
            code = delete_override(base_url, course_id, aid, o["id"], token)
        except requests.RequestException as exc:
            why, counts = _exc_reason(exc)
            out.append(("not done", f"removing {label}: {why}", counts))
            continue
        if code in (200, 404):
            out.append(("done", f"removed override {o['id']} "
                                f"({'already gone' if code == 404 else f'HTTP {code}'})", False))
        else:
            why, counts = _code_reason(code)
            out.append(("not done", f"removing {label}: {why}", counts))
    return out


def report(done: int, not_done: list[str], unsure: list[str], not_tried: list[int]) -> None:
    """The closing lines (#445): what was done, wasn't, isn't known, wasn't tried."""
    print(f"\nDone: {done}")
    if not_done:
        print(f"\nNot done: {len(not_done)} (failed; Canvas's reason is on each line, and "
              f"running it again helps only if that reason was temporary):", file=sys.stderr)
        for line in not_done:
            print(f"  - {line}", file=sys.stderr)
    if unsure:
        print(f"\nUnsure: {len(unsure)}. Check the student's dates in each assignment's Assign "
              f"To before running it again (it can't make a second override: Canvas allows "
              f"one per student):", file=sys.stderr)
        for line in unsure:
            print(f"  - {line}", file=sys.stderr)
    if not_tried:
        print(f"\nNot tried: {len(not_tried)} (Canvas didn't answer {_NO_ANSWER_LIMIT} "
              f"assignments in a row, so the run stopped): "
              f"{', '.join(map(str, not_tried))}", file=sys.stderr)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main() -> int:
    force_utf8_console()  # Fix issue #123 — Windows cp1252 console crash

    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    who = ap.add_mutually_exclusive_group(required=True)
    who.add_argument("--user-id", help="bare Canvas user_id (no PII surface)")
    who.add_argument("--deid-code", help="deid_code from grading/.deid_master.csv")
    scope = ap.add_mutually_exclusive_group(required=True)
    scope.add_argument("--assignment-id", type=int, help="ONE assignment id")
    scope.add_argument("--all", action="store_true",
                       help="ALL published assignments (whole semester, "
                            "backdated)")
    scope.add_argument("--from", dest="from_date", metavar="YYYY-MM-DD",
                       help="published assignments with due_at >= this date "
                            "(rest of semester from a specific date forward)")
    scope.add_argument("--from-days-ago", type=int, metavar="N",
                       help="published assignments due in the last N days "
                            "and onward (e.g. --from-days-ago 14 covers "
                            "the last two weeks through end of term)")
    ap.add_argument("--master", type=Path, default=_DEFAULT_MASTER,
                    help=f"deid master path (default {str(_DEFAULT_MASTER)!r})")
    ap.add_argument("--shift-by-days", type=int, metavar="N",
                    help="(SAS test_reschedule) shift unlock_at + due_at + "
                         "lock_at forward by N days for this student, "
                         "instead of dropping lock_at (the default behavior). "
                         "Use for accommodations that say 'reschedule the "
                         "exam' rather than 'allow late submission'.")
    ap.add_argument("--remove", action="store_true",
                    help="undo: delete the overrides this tool made for this student "
                     "alone; shared or hand-made overrides are skipped (#510)")
    add_write_flag(ap, "--apply", action="store_true",
                    help="actually write the change (without this, dry-run)")
    ap.add_argument("--force-recalc", dest="force_recalc", action="store_true",
                    default=False,
                    help="force Canvas to recalculate overrides after applying (slow on large courses)")
    ap.add_argument("--no-force-recalc", dest="force_recalc", action="store_false",
                    help="skip forcing recalculation (default: overrides usually take effect automatically)")
    args = ap.parse_args()

    base_url = os.environ.get("CANVAS_BASE_URL", "").rstrip("/")
    if base_url and not base_url.startswith("http"):
        base_url = "https://" + base_url
    course_id = os.environ.get("CANVAS_COURSE_ID", "")
    token = os.environ.get("CANVAS_API_TOKEN", "")
    if not (base_url and course_id and token):
        print("ERROR: CANVAS_BASE_URL / CANVAS_COURSE_ID / CANVAS_API_TOKEN "
              "must be set in .env or the environment.", file=sys.stderr)
        return 2

    # The course guard, set for an intervention (#475): a course with students
    # enrolled is the normal target; a folder above several courses still refuses.
    _course_guard(base_url, {"Authorization": f"Bearer {token}"}, course_id,
                  mode="write" if args.apply else "read", per_student=True)

    if args.user_id:
        uid = int(args.user_id)
    else:
        try:
            uid = resolve_user_id_from_master(args.master, args.deid_code)
        except (FileNotFoundError, KeyError) as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2

    assignments: list[dict] = []
    try:
        if args.assignment_id:
            assignment_ids = [args.assignment_id]
            scope_label = f"assignment {args.assignment_id}"
        elif args.all:
            assignments = fetch_published_assignments(base_url, course_id, token)
            assignment_ids = [a["id"] for a in assignments]
            scope_label = f"ALL {len(assignment_ids)} published"
        elif args.from_date:
            assignments = fetch_published_assignments(base_url, course_id, token)
            filtered = filter_assignments_by_due_from(assignments, args.from_date)
            assignment_ids = [a["id"] for a in filtered]
            scope_label = f"{len(assignment_ids)} due on/after {args.from_date}"
        else:  # --from-days-ago
            cutoff = cutoff_from_days_ago(args.from_days_ago)
            assignments = fetch_published_assignments(base_url, course_id, token)
            filtered = filter_assignments_by_due_from(assignments, cutoff)
            assignment_ids = [a["id"] for a in filtered]
            scope_label = (f"{len(assignment_ids)} due in the last "
                           f"{args.from_days_ago} days + future (cutoff {cutoff})")

    except requests.RequestException as exc:
        # A read that fails is never "nothing there" (#445).
        print(f"ERROR: couldn't read the course's assignments from Canvas. Nothing was "
              f"changed. ({type(exc).__name__})", file=sys.stderr)
        return 1

    if not args.apply and (missing := not_here(base_url, course_id, uid, token)):
        print(f"⚠️  {missing}")  # before the instructor approves it (#1098)
    mode = "REMOVE" if args.remove else "ADD"
    apply_ = "APPLY" if args.apply else "DRY-RUN"
    print(f"student user_id={uid} | scope: {scope_label} "
          f"| {mode} accommodation | {apply_}")

    if not assignment_ids:
        print("No assignments matched the scope. Nothing to do.")
        return 0

    # The student's modules, once, before anything is written (#508).
    modules: list[dict] = []
    by_id = {a["id"]: a for a in assignments}
    if not args.remove:
        try:
            modules = fetch_student_modules(base_url, course_id, uid, token)
            if args.assignment_id:
                by_id[args.assignment_id] = fetch_assignment(base_url, course_id,
                                                             args.assignment_id, token)
        except requests.RequestException as exc:
            print(f"  [--] couldn't check the student's modules ({exc}); going ahead")
            modules = []
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    # Checked for every assignment first, then one line per reason (a student who
    # is behind can have most of a course locked by one unfinished module).
    blocked: dict[str, list[int]] = {}
    for aid in assignment_ids if modules else []:
        a = by_id.get(aid, {"id": aid})
        new_from = (shift_iso_timestamp(a.get("unlock_at"), args.shift_by_days)
                    if args.shift_by_days else None)
        for why in module_blocks(modules, a, new_from, now):
            blocked.setdefault(why, []).append(aid)
    for why, aids in blocked.items():
        shown = ", ".join(str(x) for x in aids[:5]) + (", …" if len(aids) > 5 else "")
        print(f"  [WARN] {len(aids)} assignment(s) ({shown}): {why}.")
    warned = sum(len(v) for v in blocked.values())
    state = {m.get("id"): m.get("state") for m in modules}
    names = {m.get("id"): m.get("name") for m in modules}
    to_finish = sorted({names.get(pid, str(pid)) for m in modules if m.get("state") == "locked"
                        for pid in m.get("prerequisite_module_ids") or []
                        if state.get(pid) in ("unlocked", "started")}) if blocked else []

    removed = would = skipped = repaired = already = done = 0
    not_done: list[str] = []
    unsure: list[str] = []
    not_tried: list[int] = []
    streak = 0  # assignments in a row Canvas didn't answer (#445)
    tags = {"done": "[OK ]", "already": "[OK ]", "repaired": "[FIXED]", "skipped": "[SKIP]",
            "not done": "[FAIL]", "unsure": "[Unsure]", "none": "[--]", "would": "[DRY]"}
    for n, aid in enumerate(assignment_ids):
        if args.apply and streak >= _NO_ANSWER_LIMIT:
            # Canvas has stopped answering: don't wait out every assignment (#445).
            not_tried = assignment_ids[n:]
            break
        if args.remove:
            results = remove_one(base_url, course_id, token, uid, aid, args.apply)
        elif not args.apply:
            if args.shift_by_days:
                # The same dates the write starts from (#507).
                try:
                    a = by_id.get(aid) or fetch_assignment(base_url, course_id, aid, token)
                except requests.RequestException as exc:
                    results = [("not done", f"couldn't read the assignment: "
                                            f"{_exc_reason(exc)[0]}", False)]
                else:
                    moved = ", ".join(
                        f"{label} {a.get(f) or 'none'} → "
                        f"{shift_iso_timestamp(a.get(f), args.shift_by_days) or 'none'}"
                        for label, f in (("Available from", "unlock_at"), ("Due", "due_at"),
                                         ("Until", "lock_at")))
                    results = [("would", f"would reschedule by {args.shift_by_days:+d} days — "
                                         f"{moved}", False)]
            else:
                results = [("would", "would add late grace — Available from and Due "
                                     "unchanged, no Until date", False)]
        else:
            results = [add_one(base_url, course_id, token, uid, aid, args.shift_by_days)]
        for state, detail, counts in results:
            print(f"  {tags[state]} {aid}: {detail}")
            if state == "not done":
                not_done.append(f"assignment {aid}: {detail[:160]}")
            elif state == "unsure":
                unsure.append(f"assignment {aid}: {detail}")
            done += state == "done"
            removed += args.remove and state == "done"
            would += state == "would"
            skipped += state == "skipped"
            repaired += state == "repaired"
            already += state == "already"
        if args.apply:
            streak = streak + 1 if any(c for *_, c in results) else 0

    # Force recalculation if we applied overrides (not if we removed them)
    if not args.remove and args.apply and args.force_recalc and assignment_ids:
        print(f"\nForcing Canvas override recalculation...")
        try:
            headers = {"Authorization": f"Bearer {token}"}
            touched = 0
            # Only recalc the specific assignments we just modified (not all assignments!)
            for aid in assignment_ids:
                touched += force_recalc_for_student(
                    base=base_url,
                    headers=headers,
                    course_id=int(course_id),
                    student_id=uid,
                    assignment_id=aid,  # ← Pass the specific assignment
                    quiet=True
                )
            if touched > 0:
                print(f"  [recalc] ✓ Recalculated {touched} assignment override(s)")
            else:
                print(f"  [recalc] No overrides found to recalculate (unexpected)")
        except Exception as e:
            print(f"  [recalc] Warning: recalculation failed: {e}", file=sys.stderr)
            print(f"  [recalc] Overrides were created, but may not take effect immediately.",
                  file=sys.stderr)
            print(f"  [recalc] Run: fix_group_override_recalc.py --course-id {course_id} "
                  f"--student-id {uid}", file=sys.stderr)

    if args.remove:
        print(f"\n{'Removed' if args.apply else 'Would remove'} "
              f"{removed if args.apply else would}; skipped {skipped}, left in Canvas.")
    elif repaired or skipped or already:
        print(f"\nRepaired {repaired} existing late grace; {already} already in place; "
              f"{skipped} left for you in Canvas's Assign To.")
    if not args.apply and not args.remove:
        print("\nIf the student already has an override on one of these, --apply repairs "
              "the tool's own late grace or leaves it alone with the reason (#511).")
    if warned:
        print(f"\n{warned} assignment(s) where the student's module will still lock them out "
              f"(see [WARN]). A module can't have dates for one student: change the module's "
              f"Lock until date for everyone, or move the item to another module.")
        if to_finish:
            print(f"Modules unlock in order: the student needs to finish "
                  f"{', '.join(repr(n) for n in to_finish)} first.")
    if args.apply:
        report(done + repaired, not_done, unsure, not_tried)
    elif not_done:
        report(0, not_done, unsure, not_tried)
    if not_done or unsure or not_tried:
        return 1
    if skipped and not args.remove:
        # Not done for the student: callers (apply_sas_accommodations) must not
        # log this as applied.
        print(f"\n{skipped} assignment(s) need a look in Canvas's Assign To "
              f"(see the [SKIP] lines); nothing was sent for them.", file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())

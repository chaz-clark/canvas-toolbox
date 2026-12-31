#!/usr/bin/env python3
"""
student_quiz_time_extension.py — Per-student "extra time on timed quizzes"
accommodation via Canvas quiz extensions.

A routine BYUI Accessibility Services accommodation: ONE student gets a
time multiplier on all timed quizzes/exams (1.5x = 50% extra; 2.0x =
double time). The class is unaffected.

The catalog (handoffs/2026-06-26-accessibility-accommodations-catalog.md)
identifies extra-time as the dominant SAS ask. Two flavors observed:
  extra_time_1.5x — "Please allow 50% extra time on all timed exams
                    and quizzes."
  extra_time_2.0x — "Please allow 100% extra time (double time) on
                    all exams and quizzes."

HOW THE EXTENSION IS BUILT
  For each target timed quiz, POST to
    /api/v1/courses/:cid/quizzes/:qid/extensions
  with `quiz_extensions[][user_id]` + `quiz_extensions[][extra_time]`
  (in MINUTES). extra_time = ceil(quiz.time_limit * (multiplier - 1)).

NEW QUIZZES (#513)
  New Quizzes take time extensions and attempts through a separate API:
    POST /api/quiz/v1/courses/:cid/quizzes/:assignment_id/accommodations
  with a JSON array [{"user_id", "extra_time" (MINUTES), "extra_attempts"}].
  --all-timed covers timed Classic Quizzes AND timed New Quizzes; --new-quiz-id
  targets one New Quiz by its assignment id. The response lists `successful`
  and `failed`, and a 200 can still list the student as failed, so only
  "successful and not failed" counts. Canvas offers no way to read an
  accommodation back: confirm in the quiz's Moderate page or in Student View.
  extra_attempts is the TOTAL of extra attempts, not an addition: sending 1
  again to a student who already had 1 gives them nothing new. Extra time
  shows only to a student with an attempt left.
  --manually-unlock and --extend-from-end-at are Classic Quizzes only.
  Per quiz, not course-level: the multiplier needs each quiz's own time
  limit, the course-level call can't give attempts, and how the two levels
  combine is undocumented, so this tool never uses the course-level call.
  A course without New Quizzes answers the listing with 404: that means none,
  and Classic Quizzes go ahead.

PII-FREE LOOKUP
  --user-id 123456        bare Canvas user_id
  --deid-code S-68BC40    looked up in grading/.deid_master.csv
                          (built by build_deid_master.py; tool reads
                          only the user_id column)

USAGE — dry-run by default (use --apply to actually write)
  # Preview: 1.5x on every timed quiz in the course (Classic Quizzes and New Quizzes)
  uv run python lib/tools/student_quiz_time_extension.py \\
    --deid-code S-68BC40 --multiplier 1.5 --all-timed

  # Apply 2.0x (double time) across all timed quizzes
  uv run python lib/tools/student_quiz_time_extension.py \\
    --deid-code S-68BC40 --multiplier 2.0 --all-timed --apply

  # ONE specific quiz
  uv run python lib/tools/student_quiz_time_extension.py \\
    --deid-code S-68BC40 --multiplier 1.5 --quiz-id 12345 --apply

  # ONE New Quiz (its assignment id), with one extra attempt
  uv run python lib/tools/student_quiz_time_extension.py \\
    --deid-code S-68BC40 --multiplier 1.5 --new-quiz-id 67890 --extra-attempts 1 --apply

  # Custom multiplier (e.g. 1.25x for 25% extra time)
  uv run python lib/tools/student_quiz_time_extension.py \\
    --user-id 900001 --multiplier 1.25 --all-timed --apply

  # The number is the WHOLE time: "time and a half" is 1.5, double time is 2.0. Above 2,
  # --apply sends nothing until the instructor has confirmed that number (#1162):
    ... --multiplier 2.5 --all-timed --apply --confirm-multiplier 2.5

  # ONE extra attempt on ONE quiz (no multiplier needed; works on untimed
  # quizzes too). Canvas cannot delete a classic submission, so this is the
  # only route. The quiz's score-keeping policy (highest vs latest) decides
  # whether the old attempt still counts.
  uv run python lib/tools/student_quiz_time_extension.py \\
    --deid-code S-68BC40 --quiz-id 12345 --extra-attempts 1 --apply

  # What does this student already have? Every quiz; never changes Canvas. Run it before
  # trying an interrupted change again (#1085)
  uv run python lib/tools/student_quiz_time_extension.py --deid-code S-68BC40 --check

REQUIRES in .env: CANVAS_API_TOKEN, CANVAS_BASE_URL, CANVAS_COURSE_ID

Resolves SAS catalog keys: extra_time_1.5x, extra_time_2.0x
(see handoffs/2026-06-26-accessibility-accommodations-catalog.md)
"""
from __future__ import annotations

import argparse
from _write_flag import add_write_flag  # #585: flags that change Canvas

try:
    from _env_loader import force_utf8_console
except ImportError:
    def force_utf8_console() -> None:
        pass  # No-op if _env_loader not available

try:
    from _override_recalc_helper import force_recalc_for_student
except ImportError:
    # If helper not available, define a no-op
    def force_recalc_for_student(base: str, headers: dict, course_id: int, student_id: int,
                                 assignment_id: int | None = None, timeout: int = 30,
                                 quiet: bool = False) -> int:
        return 0

import csv
import math
import os
import sys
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
_TIMEOUT = 30
NO_ANSWER = "Canvas didn't answer"
STILL_BUSY = "Canvas was still busy"
_NO_ANSWER_LIMIT = 3  # quizzes in a row with no answer before the run stops (#445)


def _req(method: str, url: str, **kwargs):
    """Every Canvas call goes through the retry rules (#445). A create (POST) whose
    reply was lost raises _cr.UnsureWrite and is never sent again."""
    return _cr.request(method, url, client=requests, **kwargs)


# ---------------------------------------------------------------------------
# Pure helpers (no I/O — easy to unit-test)
# ---------------------------------------------------------------------------

MOST_WITHOUT_ASKING = 2.0  # double time: the most the accommodation letters usually ask for (#1162)


def _number(multiplier: float) -> str:
    return str(multiplier).removesuffix(".0")  # exactly as given: 2.0000001 isn't 2


def in_words(multiplier: float) -> str:
    return f"{_number(multiplier)} times the usual time ({(multiplier - 1) * 100:.4g}% more)"


def confirm_first(multiplier: float) -> str:
    return (f"{in_words(multiplier)[0].upper()}{in_words(multiplier)[1:]} is more than double time. "
            "Time and a half is 1.5; double time is 2. Ask the instructor whether "
            f"{_number(multiplier)} times is right. Only when they say so, run it with "
            f"--confirm-multiplier {_number(multiplier)}.")


def compute_extra_minutes(time_limit_minutes: int | None,
                          multiplier: float) -> int | None:
    """Compute extra minutes to add for a given multiplier.

    Returns None if the quiz is untimed (no time_limit) — the caller
    should skip the quiz silently (no need for an extension when there's
    no time limit to extend).

    Multiplier semantics:
      1.5 → 50% extra time → extra = ceil(time_limit * 0.5)
      2.0 → 100% extra time (double time) → extra = ceil(time_limit * 1.0)
      1.25 → 25% extra time → extra = ceil(time_limit * 0.25)

    Uses math.ceil so partial minutes round UP (giving the student the
    full benefit of the multiplier — never less time than promised).
    """
    if time_limit_minutes is None or time_limit_minutes <= 0:
        return None
    if multiplier <= 1.0:
        return 0  # 1.0x or less = no extension; caller may skip
    return math.ceil(round(time_limit_minutes * (multiplier - 1.0), 6))  # 1.1 on 30 is 3, not 4


def filter_timed_quizzes(quizzes: list[dict]) -> list[dict]:
    """Return only quizzes that have a non-null, positive time_limit.

    Quizzes without a time limit don't need an extension — the student
    already has unlimited time. Filtering them here means the operator
    doesn't have to think about it.
    """
    out = []
    for q in quizzes:
        tl = q.get("time_limit")
        if tl is None:
            continue
        if isinstance(tl, (int, float)) and tl > 0:
            out.append(q)
    return out


def timed_new_quizzes(quizzes: list[dict]) -> list[dict]:
    """Timed New Quizzes from GET /api/quiz/v1/courses/:id/quizzes, as
    {"id": assignment_id, "title", "time_limit": minutes, "new_quiz": True}."""
    out = []
    for q in quizzes or []:
        st = q.get("quiz_settings") or {}
        secs = st.get("session_time_limit_in_seconds") or 0
        if st.get("has_time_limit") and secs > 0:
            out.append({"id": int(q["id"]), "title": q.get("title", ""),
                        "time_limit": secs / 60, "new_quiz": True})
    return out


def accommodation_result(code: int, body: dict, user_id: int) -> tuple[bool, str]:
    """(done, reason) for a New Quizzes accommodations response. A 200 can still
    list the student under `failed`, so only "successful and not failed" counts."""
    body = body if isinstance(body, dict) else {}
    for f in body.get("failed") or []:
        if f.get("user_id") == user_id:
            return False, str(f.get("error") or "listed as failed")
    if code not in (200, 201):
        return False, str(body.get("message") or body.get("errors") or f"HTTP {code}")
    if any(x.get("user_id") == user_id for x in body.get("successful") or []):
        return True, ""
    return False, "the student isn't listed as successful"


def resolve_user_id_from_master(master_path: Path, deid_code: str) -> int:
    """Look up a deid_code in the master CSV and return the user_id.

    Identical signature + behavior to the helper in
    student_late_accommodation.py — duplicated here so each tool stays
    standalone (no cross-tool import dependency).

    Reads ONLY the user_id column (sortable_name is never read).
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


def build_extension_payload(user_id: int,
                            extra_time_minutes: int | None = None,
                            extra_attempts: int | None = None,
                            manually_unlocked: bool = False,
                            extend_from_end_at: int | None = None) -> dict:
    """Build the POST body for a quiz extension.

    Canvas quirk: extensions are submitted as an array of objects, so
    the form-encoded keys use [] suffix. Only fields that were asked for
    are sent.
    """
    payload: dict = {"quiz_extensions[][user_id]": user_id}
    if extra_time_minutes is not None:
        payload["quiz_extensions[][extra_time]"] = extra_time_minutes
    if extra_attempts is not None:
        payload["quiz_extensions[][extra_attempts]"] = extra_attempts
    if manually_unlocked:
        payload["quiz_extensions[][manually_unlocked]"] = "true"
    if extend_from_end_at is not None:
        payload["quiz_extensions[][extend_from_end_at]"] = extend_from_end_at
    return payload


# ---------------------------------------------------------------------------
# Canvas API
# ---------------------------------------------------------------------------

def fetch_timed_quizzes(base_url: str, course_id: str, token: str) -> list[dict]:
    """The Classic Quizzes with a time limit."""
    return filter_timed_quizzes(fetch_classic_quizzes(base_url, course_id, token))


def fetch_classic_quizzes(base_url: str, course_id: str, token: str) -> list[dict]:
    """GET /courses/:id/quizzes, every page.

    Note: this endpoint returns CLASSIC quizzes only. New Quizzes (LTI)
    aren't returned here.
    """
    headers = {"Authorization": f"Bearer {token}"}
    out: list[dict] = []
    page = 1
    while True:
        r = _req("GET", f"{base_url}/api/v1/courses/{course_id}/quizzes",
            headers=headers,
            params={"per_page": 100, "page": page},
            timeout=_TIMEOUT,
        )
        r.raise_for_status()
        batch = r.json()
        if not batch:
            break
        out.extend(batch)
        page += 1
    return out


def fetch_quiz(base_url: str, course_id: str, quiz_id: int,
               token: str) -> dict:
    headers = {"Authorization": f"Bearer {token}"}
    r = _req("GET", f"{base_url}/api/v1/courses/{course_id}/quizzes/{quiz_id}",
        headers=headers, timeout=_TIMEOUT,
    )
    r.raise_for_status()
    return r.json()


def extension_shows(base_url: str, course_id: str, quiz_id: int, user_id: int,
                    token: str, payload: dict) -> bool:
    """Whether the student's quiz submission shows everything this payload sets (the
    read-back for a lost reply, #445). Extra time, extra attempts and the unlock show
    there; an extension from the quiz's end date doesn't, so with that one it returns
    False (it can't be confirmed). Follows Canvas's `next` links. Raises if Canvas
    can't be asked."""
    if "quiz_extensions[][extend_from_end_at]" in payload:
        return False
    want = {k: payload[f"quiz_extensions[][{k}]"]
            for k in ("extra_time", "extra_attempts", "manually_unlocked")
            if f"quiz_extensions[][{k}]" in payload}
    if not want:
        return False
    mine = quiz_submission(base_url, course_id, quiz_id, user_id, token)
    return mine is not None and all(str(mine.get(k)).lower() == str(v).lower() for k, v in want.items())


def quiz_submission(base_url: str, course_id: str, quiz_id: int, user_id: int,
                    token: str) -> dict | None:
    """The student's record on one Classic Quiz, where their extra time and attempts show;
    None if there is none. Follows Canvas's `next` links. Raises if Canvas can't be asked."""
    headers = {"Authorization": f"Bearer {token}"}
    url: str | None = f"{base_url}/api/v1/courses/{course_id}/quizzes/{quiz_id}/submissions"
    params: dict | None = {"per_page": 100}
    seen: set = set()
    while url and url not in seen:
        seen.add(url)
        r = _req("GET", url, headers=headers, params=params, timeout=_TIMEOUT)
        r.raise_for_status()
        body = r.json()
        for x in body.get("quiz_submissions", []) if isinstance(body, dict) else []:
            if str(x.get("user_id")) == str(user_id):
                return x
        url, params = r.links.get("next", {}).get("url"), None
    return None


NOTHING = "nothing extra"


def extras_shown(mine: dict | None) -> str:
    """What a student already has on a Classic Quiz, in plain words (#1085)."""
    mine = mine or {}
    parts = []
    if mine.get("extra_time"):
        parts.append(f"{mine['extra_time']} extra min")
    if mine.get("extra_attempts"):
        parts.append(f"{mine['extra_attempts']} extra attempt(s)")
    if mine.get("manually_unlocked"):
        parts.append("manually unlocked")
    return ", ".join(parts) or NOTHING


NEW_QUIZ_CHECK = ("Canvas can't be asked: look at the quiz's Moderate page, or open it in "
                  "Student View")
END_AT_NOTE = ("Extra time counted from a quiz's end date doesn't show in Canvas, so it can't be "
               "checked here: it isn't missing.")


def check(base_url: str, course_id: str, uid: int, token: str, quizzes: list[dict],
          listing_failed: str) -> int:
    """List what one student already has on each quiz (#1085). Never changes Canvas."""
    print(f"student user_id={uid} | {len(quizzes)} quiz(zes) | what they have now")
    unread = 0
    streak = 0
    for q in quizzes:
        label = f"{'New Quiz' if q.get('new_quiz') else 'quiz'} {q['id']} ({q.get('title', '')[:40]})"
        if q.get("new_quiz"):
            print(f"  {label}: {NEW_QUIZ_CHECK}.")
            continue
        if streak >= _NO_ANSWER_LIMIT:
            unread += 1
            print(f"  {label}: not checked (Canvas stopped answering).")
            continue
        try:
            print(f"  {label}: {extras_shown(quiz_submission(base_url, course_id, q['id'], uid, token))}")
            streak = 0
        except (requests.RequestException, ValueError) as exc:
            unread, streak = unread + 1, streak + 1
            print(f"  {label}: couldn't be read from Canvas ({type(exc).__name__}).")
    if any(not q.get("new_quiz") for q in quizzes):
        print(f"\n{END_AT_NOTE}")
    if not quizzes and not listing_failed:
        print("  No quizzes in this course.")
    return 1 if unread or listing_failed else 0


def post_extension(base_url: str, course_id: str, quiz_id: int,
                   payload: dict, token: str) -> tuple[int, dict]:
    headers = {"Authorization": f"Bearer {token}"}
    r = _req("POST", f"{base_url}/api/v1/courses/{course_id}/quizzes/{quiz_id}/extensions",
        headers=headers, data=payload, timeout=_TIMEOUT,
    )
    try:
        body = r.json()
    except ValueError:
        body = {}
    return r.status_code, body


def fetch_new_quizzes(base_url: str, course_id: str, token: str) -> list[dict]:
    """GET /api/quiz/v1/courses/:id/quizzes, following the Link header."""
    headers = {"Authorization": f"Bearer {token}"}
    out: list[dict] = []
    url = f"{base_url}/api/quiz/v1/courses/{course_id}/quizzes"
    params: dict | None = {"per_page": 100}
    while url:
        r = _req("GET", url, headers=headers, params=params, timeout=_TIMEOUT)
        if r.status_code == 404 and not out:
            return []  # New Quizzes isn't available in this course: none to extend
        r.raise_for_status()
        out.extend(r.json())
        url, params = r.links.get("next", {}).get("url"), None
    return out


def fetch_new_quiz(base_url: str, course_id: str, assignment_id: int,
                   token: str) -> dict:
    headers = {"Authorization": f"Bearer {token}"}
    r = _req("GET", f"{base_url}/api/quiz/v1/courses/{course_id}/quizzes/{assignment_id}",
        headers=headers, timeout=_TIMEOUT,
    )
    r.raise_for_status()
    return r.json()


def post_new_quiz_accommodation(base_url: str, course_id: str, assignment_id: int,
                                body: list[dict], token: str) -> tuple[int, dict]:
    headers = {"Authorization": f"Bearer {token}"}
    r = _req("POST", f"{base_url}/api/quiz/v1/courses/{course_id}/quizzes/{assignment_id}/accommodations",
        headers=headers, json=body, timeout=_TIMEOUT,
    )
    try:
        out = r.json()
    except ValueError:
        out = {}
    return r.status_code, out


# ---------------------------------------------------------------------------
# One quiz at a time: ("done" | "not done" | "unsure", detail) — #445
# ---------------------------------------------------------------------------

_LOST = "Canvas's reply was lost, or it answered with a server error"


def extend_classic(base_url: str, course_id: str, qid: int, uid: int, token: str,
                   payload: dict) -> tuple[str, str]:
    """Send one Classic Quiz extension, never twice. A reply that's lost (or a server
    error) is settled by reading the student's quiz submission back after 5 and 20 s.
    detail: the HTTP status, "confirmed by reading it back", or why not."""
    try:
        code, _ = post_extension(base_url, course_id, qid, payload, token)
    except _cr.UnsureWrite:
        code = None
    except requests.RequestException as exc:
        return "not done", f"{NO_ANSWER} after several tries ({type(exc).__name__})"
    if code in (200, 201):
        return "done", f"HTTP {code}"
    if code in _cr._RETRY_STATUS:
        return "not done", f"{STILL_BUSY} after several tries (HTTP {code})"
    if code is not None and code < 500:
        return "not done", f"Canvas refused (HTTP {code})"
    if _cr.settle(lambda: extension_shows(base_url, course_id, qid, uid, token, payload)):
        return "done", "confirmed by reading it back"
    return "unsure", (f"{_LOST}, and it couldn't be confirmed: check the student's extension "
                      f"on the quiz's Moderate page")


def extend_new_quiz(base_url: str, course_id: str, qid: int, uid: int, token: str,
                    acc: dict) -> tuple[str, str]:
    """Send one New Quiz accommodation, never twice. Canvas can't be asked whether
    one applied (L38), so a lost reply or a server error is unsure."""
    try:
        code, body = post_new_quiz_accommodation(base_url, course_id, qid, [acc], token)
    except _cr.UnsureWrite:
        code, body = None, {}
    except requests.RequestException as exc:
        return "not done", f"{NO_ANSWER} after several tries ({type(exc).__name__})"
    if code is None or (code >= 500 and code not in _cr._RETRY_STATUS):
        return "unsure", f"{_LOST}: check the quiz's Moderate page, or open it in Student View"
    if code in _cr._RETRY_STATUS:
        return "not done", f"{STILL_BUSY} after several tries (HTTP {code})"
    done, reason = accommodation_result(code, body, uid)
    return ("done", f"HTTP {code}") if done else ("not done", reason)


def report(done: int, not_done: list[str], unsure: list[str], not_tried: list[str]) -> None:
    """The closing lines (#445), on one stream: what was done, wasn't, isn't known,
    and wasn't tried."""
    print(f"\nDone: {done}")
    out = sys.stderr
    if not_done:
        print(f"Not done: {len(not_done)} (running it again helps only if that reason was "
              f"temporary):", file=out)
        for line in not_done:
            print(f"  - {line}", file=out)
    if unsure:
        print(f"Unsure: {len(unsure)}. Check each before running it again:", file=out)
        for line in unsure:
            print(f"  - {line}", file=out)
    if not_tried:
        print(f"Not tried: {len(not_tried)} (Canvas didn't answer {_NO_ANSWER_LIMIT} quizzes "
              f"in a row, so the run stopped):", file=out)
        for line in not_tried:
            print(f"  - {line}", file=out)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main() -> int:
    force_utf8_console()  # Fix issue #123 — Windows cp1252 console crash

    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    who = ap.add_mutually_exclusive_group(required=True)
    who.add_argument("--user-id", help="bare Canvas user_id (no PII surface)")
    who.add_argument("--deid-code", help="deid_code from grading/.deid_master.csv")
    ap.add_argument("--check", action="store_true",
                    help="only list what the student already has on each quiz (all of them, or "
                         "one with --quiz-id / --new-quiz-id); never changes Canvas (#1085)")
    scope = ap.add_mutually_exclusive_group()
    scope.add_argument("--quiz-id", type=int, help="ONE specific Classic Quiz id")
    scope.add_argument("--new-quiz-id", type=int, metavar="ASSIGNMENT_ID",
                       help="ONE specific New Quiz, by its assignment id (#513)")
    scope.add_argument("--all-timed", action="store_true",
                       help="ALL quizzes with a time limit: Classic Quizzes and New Quizzes")
    ap.add_argument("--multiplier", type=float,
                    help="the whole time, as a multiple of the usual: 1.5 for time and a half "
                         "(50%% extra), 2.0 for double time, 1.25 for 25%% extra, etc.")
    ap.add_argument("--confirm-multiplier", type=float, metavar="N",
                    help="above 2 times, --apply needs the same number here, once the "
                         "instructor has said that number is right (#1162)")
    ap.add_argument("--extra-attempts", type=int, metavar="N",
                    help="grant N extra attempts (requires --quiz-id or --new-quiz-id). "
                         "For a New Quiz, N is the TOTAL of extra attempts: it replaces "
                         "an earlier number, it doesn't add to it (#513)")
    ap.add_argument("--manually-unlock", action="store_true",
                    help="manually unlock the quiz for this student "
                         "(requires --quiz-id)")
    ap.add_argument("--extend-from-end-at", type=int, metavar="MINUTES",
                    help="extend the student's time MINUTES past the quiz "
                         "end date (requires --quiz-id)")
    ap.add_argument("--master", type=Path, default=_DEFAULT_MASTER,
                    help=f"deid master path (default {str(_DEFAULT_MASTER)!r})")
    add_write_flag(ap, "--apply", action="store_true",
                    help="actually write the change (without this, dry-run)")
    ap.add_argument("--force-recalc", dest="force_recalc", action="store_true",
                    default=True,
                    help="force Canvas to recalculate overrides after applying (default: True)")
    ap.add_argument("--no-force-recalc", dest="force_recalc", action="store_false",
                    help="skip forcing recalculation (faster, but extensions may not take effect)")
    args = ap.parse_args()

    attempt_opts = (args.extra_attempts is not None or args.manually_unlock
                    or args.extend_from_end_at is not None)
    if args.check and (args.apply or attempt_opts or args.multiplier is not None):
        print("ERROR: --check only looks. Leave out --apply and what to give.", file=sys.stderr)
        return 2
    if not args.check and not (args.quiz_id or args.new_quiz_id or args.all_timed):
        print("ERROR: say which quizzes: --quiz-id, --new-quiz-id or --all-timed.", file=sys.stderr)
        return 2
    if not args.check and args.multiplier is None and not attempt_opts:
        print("ERROR: give --multiplier and/or one of --extra-attempts, "
              "--manually-unlock, --extend-from-end-at.", file=sys.stderr)
        return 2
    if attempt_opts and not (args.quiz_id or args.new_quiz_id):
        print("ERROR: --extra-attempts / --manually-unlock / "
              "--extend-from-end-at need --quiz-id or --new-quiz-id (never course-wide).",
              file=sys.stderr)
        return 2
    if args.new_quiz_id and (args.manually_unlock or args.extend_from_end_at is not None):
        print("ERROR: --manually-unlock and --extend-from-end-at are for Classic Quizzes only; "
              "New Quizzes take a time extension (--multiplier) and --extra-attempts.", file=sys.stderr)
        return 2
    if args.extra_attempts is not None and args.extra_attempts < 1:
        print("ERROR: --extra-attempts must be >= 1.", file=sys.stderr)
        return 2
    if args.multiplier is not None and not (1.0 < args.multiplier < math.inf):
        print(f"ERROR: --multiplier must be > 1.0 (got {args.multiplier}). "
              f"1.0 means no extension; use 1.5 or 2.0 for typical SAS asks.",
              file=sys.stderr)
        return 2
    unconfirmed = (args.multiplier is not None and args.multiplier > MOST_WITHOUT_ASKING
                   and args.confirm_multiplier != args.multiplier)
    if args.apply and unconfirmed:
        print(f"Nothing was sent. {confirm_first(args.multiplier)}", file=sys.stderr)
        return 2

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

    listing_failed = ""
    try:
        every = args.check and not (args.quiz_id or args.new_quiz_id or args.all_timed)
        if args.all_timed or every:
            quizzes = (fetch_classic_quizzes if every else fetch_timed_quizzes)(
                base_url, course_id, token)
            try:
                found = fetch_new_quizzes(base_url, course_id, token)
                quizzes += ([{"id": int(q["id"]), "title": q.get("title", ""), "new_quiz": True}
                             for q in found] if every else timed_new_quizzes(found))
            except (requests.RequestException, ValueError) as exc:
                # Classic Quizzes still go ahead; the run is reported as failed.
                listing_failed = f"couldn't list New Quizzes ({exc})"
                print(f"  [FAIL] {listing_failed}; Classic Quizzes only")
        elif args.new_quiz_id:
            nq = fetch_new_quiz(base_url, course_id, args.new_quiz_id, token)
            timed = timed_new_quizzes([nq])
            # Attempt grants apply to untimed quizzes too.
            quizzes = timed or ([{"id": args.new_quiz_id, "title": nq.get("title", ""),
                                  "time_limit": None, "new_quiz": True}]
                                if attempt_opts or args.check else [])
            if not quizzes:
                print(f"New Quiz {args.new_quiz_id} has no time limit, so extra time changes "
                      f"nothing. Nothing to do.")
                return 0
        else:
            one = fetch_quiz(base_url, course_id, args.quiz_id, token)
            # Attempt grants apply to untimed quizzes too.
            quizzes = [one] if attempt_opts or args.check else filter_timed_quizzes([one])
    except requests.RequestException as exc:
        # A read that fails is never "nothing there" (#445).
        print(f"ERROR: couldn't read the quiz{'zes' if args.all_timed or every else ''} from Canvas. "
              f"Nothing was changed. ({type(exc).__name__})", file=sys.stderr)
        return 1

    if not args.apply and (missing := not_here(base_url, course_id, uid, token)):
        print(f"⚠️  {missing}")  # before the instructor approves it (#1098)
    if args.check:
        return check(base_url, course_id, uid, token, quizzes, listing_failed)

    apply_ = "APPLY" if args.apply else "DRY-RUN"
    mult = in_words(args.multiplier) if args.multiplier else "no time change"
    print(f"student user_id={uid} | {len(quizzes)} quiz(zes) "
          f"| {mult} | {apply_}")
    if unconfirmed:
        print(f"⚠️  {confirm_first(args.multiplier)}")

    if not quizzes and not listing_failed:
        print("No timed quizzes matched. Nothing to do.")
        return 0

    not_done: list[str] = [listing_failed] if listing_failed else []
    unsure: list[str] = []
    not_tried: list[str] = []
    done = 0
    streak = 0                  # quizzes in a row Canvas didn't answer (#445)
    new_quizzes_done = 0
    assignment_ids = []  # Track assignment IDs from graded quizzes

    def label_of(q: dict) -> str:
        kind = "New Quiz" if q.get("new_quiz") else "quiz"
        return f"{kind} {q['id']} ({q.get('title', '')[:40]})"

    unread = 0
    had_some = False

    def has_now(q: dict) -> str:
        """For the preview: what the student already has there (#1085)."""
        nonlocal unread, had_some
        if q.get("new_quiz"):
            return "Canvas can't be asked"
        if unread >= _NO_ANSWER_LIMIT:  # don't wait out every quiz (#445)
            return "not checked"
        try:
            now = extras_shown(quiz_submission(base_url, course_id, q["id"], uid, token))
            unread = 0
            had_some = had_some or now != NOTHING
            return now
        except (requests.RequestException, ValueError):
            unread += 1
            return "couldn't be read from Canvas"

    for n, q in enumerate(quizzes):
        qid = q["id"]
        kind = "New Quiz" if q.get("new_quiz") else "quiz"
        tl = q.get("time_limit")
        extra = None
        if args.multiplier is not None:
            extra = compute_extra_minutes(tl, args.multiplier)
            if (extra is None or extra <= 0) and not attempt_opts:
                print(f"  [SKIP] {kind} {qid}: no time_limit or multiplier <= 1.0")
                continue
            if extra is not None and extra <= 0:
                extra = None
        parts = []
        if extra and tl:
            parts.append(f"{tl:g} minutes becomes {tl + extra:g} (+{extra} min)")
        if args.extra_attempts is not None:
            parts.append(f"+{args.extra_attempts} attempt(s)")
        if args.manually_unlock:
            parts.append("manually unlocked")
        if args.extend_from_end_at is not None:
            parts.append(f"{args.extend_from_end_at} min from end_at")
        what = ", ".join(parts) or "nothing"
        label = label_of(q)
        if not args.apply:
            print(f"  [DRY] {label}: would give: {what}; has now: {has_now(q)}")
            continue
        if streak >= _NO_ANSWER_LIMIT:
            # Canvas has stopped answering: don't wait out every quiz (#445).
            not_tried = [label_of(x) for x in quizzes[n:]]
            break
        if q.get("new_quiz"):
            acc = {"user_id": uid}
            if extra:
                acc["extra_time"] = extra
            if args.extra_attempts is not None:
                acc["extra_attempts"] = args.extra_attempts
            state, detail = extend_new_quiz(base_url, course_id, qid, uid, token, acc)
        else:
            payload = build_extension_payload(
                uid, extra, args.extra_attempts, args.manually_unlock,
                args.extend_from_end_at)
            state, detail = extend_classic(base_url, course_id, qid, uid, token, payload)
        streak = (streak + 1 if state == "unsure" or detail.startswith((NO_ANSWER, STILL_BUSY))
                  else 0)
        if state == "done":
            done += 1
            new_quizzes_done += 1 if q.get("new_quiz") else 0
            print(f"  [OK ] {label}: {what} ({detail})")
            # Track assignment_id for graded quizzes (needed for recalc)
            if not q.get("new_quiz") and q.get("assignment_id"):
                assignment_ids.append(q["assignment_id"])
        elif state == "unsure":
            print(f"  [Unsure] {label}: {what}: {detail}")
            unsure.append(f"{label}: {detail}")
        else:
            print(f"  [FAIL] {label}: {what}: {detail[:200]}")
            not_done.append(f"{label}: {detail[:120]}")

    if args.apply and args.multiplier is not None and done:
        print("\nThis is the student's whole time on each quiz now. Any time extension they already "
              "had there was replaced, not added to.")
    if had_some:
        print("\nWhat you give replaces what the student has on that quiz now; it isn't added to it.")

    # Force recalculation if we applied extensions to graded quizzes
    # (practice quizzes/surveys don't have assignment_ids, so nothing to recalc)
    if args.apply and args.force_recalc and assignment_ids:
        print(f"\nForcing Canvas override recalculation for graded quizzes...")
        try:
            headers = {"Authorization": f"Bearer {token}"}
            touched = 0
            # Only recalc the specific assignments for the quizzes we just modified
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
                print(f"  [recalc] ✓ Recalculated {touched} assignment(s)")
            else:
                print(f"  [recalc] No assignment overrides found (quiz extensions use different mechanism)")
        except Exception as e:
            print(f"  [recalc] Warning: recalculation failed: {e}", file=sys.stderr)
            print(f"  [recalc] Extensions were created, but may not take effect immediately.",
                  file=sys.stderr)
            print(f"  [recalc] Fallback: Run fix_group_override_recalc.py --course-id {course_id} "
                  f"--student-id {uid}", file=sys.stderr)

    if any(q.get("new_quiz") for q in quizzes):
        lead = (f"{new_quizzes_done} New Quiz change(s) accepted. " if args.apply
                else "After --apply: ")
        print(f"\n{lead}Canvas can't be asked whether a New Quiz change applied: "
              f"check the quiz's Moderate page, or open it in Student View, once the "
              f"student has an attempt available.")

    if args.apply:
        report(done, not_done, unsure, not_tried)
    elif not_done:  # a New Quiz listing that failed, in a preview
        report(done, not_done, unsure, not_tried)
    return 1 if (not_done or unsure or not_tried) else 0


if __name__ == "__main__":
    sys.exit(main())

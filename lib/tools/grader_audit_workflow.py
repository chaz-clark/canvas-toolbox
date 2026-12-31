#!/usr/bin/env python3
"""Post-push workflow-state audit + idempotent repair (issue #226).

THE GAP
  After a grade is posted, Canvas usually flips a submission from
  workflow_state "submitted" to "graded". But when a student RESUBMITS after being
  graded, the state resets to "submitted", and re-applying the grade doesn't always
  transition it back — so the grade is posted but the instructor's To-Do still shows
  "needs grading". (2026-07-22: 31 submissions stuck across 6 assignments.)

WHAT THIS DOES
  --check  scan assignment(s) and report submissions that have a grade but are still
           workflow_state "submitted" (FERPA-safe: user_id + assignment, no names).
  --fix    idempotently RE-POST the grade Canvas already has, which forces the
           "submitted" → "graded" transition.

THE HG-5 GUARDRAIL (issue #213)
  --fix ONLY re-posts the grade a submission ALREADY carries — it never sets a new
  or changed grade. So it is a workflow-STATE repair, not a grading path: it stays
  outside the --mark-reviewed review gate (there is no new/AI-drafted grade to
  review) without becoming a backdoor around it. Being a sanctioned lib/tools/ tool,
  its re-post is the path the grade_guardian hook expects — never a custom script.
  Live-course writes still pass canvas_course_guard (--allow-enrolled).

Usage:
    uv run python lib/tools/grader_audit_workflow.py --assignment-id 123 --check
    uv run python lib/tools/grader_audit_workflow.py --all-assignments --fix --allow-enrolled
"""
from __future__ import annotations

import argparse
from _write_flag import add_write_flag  # #585: flags that change Canvas
from _typed_answer import typed_answer
import os
import sys

import requests
import _canvas_retry as _cr  # retry through a dropped connection (#445, #616)
from grader_quiz_clear_pending import _same_grade, regraded_score  # the late-policy check (#627)


def _req(method: str, url: str, **kwargs):
    """Every Canvas call goes through the shared retry rules (#445, #616)."""
    return _cr.request(method, url, client=requests, **kwargs)


try:
    from _env_loader import force_utf8_console, load_env
except ImportError:
    def force_utf8_console() -> None:
        pass

    def load_env() -> None:
        pass

from canvas_course_guard import enforce as guard_enforce

_TIMEOUT = 20


def find_stuck_submissions(submissions: list) -> list:
    """Submissions that carry a grade but are still workflow_state 'submitted' (#226).

    Pure. `pending_review` (moderated) and `unsubmitted` are intentionally NOT stuck —
    a re-post must not disturb a moderation queue or an ungraded submission.
    """
    return [s for s in submissions
            if s.get("grade") not in (None, "")
            and s.get("workflow_state") == "submitted"]


def _canvas_env(course_override: str | None) -> tuple:
    load_env()
    tok = os.environ.get("CANVAS_API_TOKEN", "")
    cid = course_override or os.environ.get("CANVAS_COURSE_ID", "")
    base = os.environ.get("CANVAS_BASE_URL", "").rstrip("/")
    if base and not base.startswith("http"):
        base = "https://" + base
    return tok, cid, base


def _get_paginated(url: str, headers: dict, params: dict | None = None) -> list:
    out: list = []
    while url:
        resp = _req("GET", url, headers=headers, params=params, timeout=_TIMEOUT)
        resp.raise_for_status()
        body = resp.json()
        out.extend(body if isinstance(body, list) else [body])
        url = resp.links.get("next", {}).get("url")
        params = None  # the next link carries its own query
    return out


def fetch_assignment_ids(base: str, cid: str, headers: dict) -> list:
    items = _get_paginated(f"{base}/api/v1/courses/{cid}/assignments",
                           headers, {"per_page": 100})
    return [a["id"] for a in items if "id" in a]


def fetch_submissions(base: str, cid: str, headers: dict, aid) -> list:
    return _get_paginated(f"{base}/api/v1/courses/{cid}/assignments/{aid}/submissions",
                          headers, {"per_page": 100})


def grade_to_resend(sub: dict) -> str | None:
    """The grade to send again: the score as entered, before any late deduction (#627).
    Canvas applies the late policy to the grade it receives, so sending the shown
    (deducted) grade takes the deduction a second time (L43). Never the letter: Canvas
    would store the scheme's score for it, not the points entered. None when there's no
    score as entered: the student is then left alone."""
    entered = sub.get("entered_score")
    return None if entered is None else f"{float(entered):g}"


def fetch_assignment_meta(base: str, cid: str, headers: dict, aid) -> dict:
    r = _req("GET", f"{base}/api/v1/courses/{cid}/assignments/{aid}", headers=headers,
             timeout=_TIMEOUT)
    r.raise_for_status()
    return r.json() or {}


def fetch_late_policy(base: str, cid: str, headers: dict) -> dict | None:
    """The course's late policy; {} when it never had one (Canvas answers 404), None
    when it can't be read."""
    try:
        r = _req("GET", f"{base}/api/v1/courses/{cid}/late_policy", headers=headers,
                 timeout=_TIMEOUT)
    except requests.RequestException:
        return None
    if r.status_code == 404:
        return {}
    if r.status_code >= 400:
        return None
    return (r.json() or {}).get("late_policy") or {}


def read_score(base: str, cid: str, headers: dict, aid, uid):
    """The submission's score after the fix, for the read-back ("no grade" when Canvas
    shows none); None if unreadable."""
    try:
        r = _req("GET", f"{base}/api/v1/courses/{cid}/assignments/{aid}/submissions/{uid}",
                 headers=headers, timeout=_TIMEOUT)
    except requests.RequestException:
        return None
    if r.status_code >= 400:
        return None
    score = (r.json() or {}).get("score")
    return "no grade" if score is None else score


def repost_grade(base: str, cid: str, headers: dict, aid, uid, grade: str):
    """Idempotently re-post the EXISTING grade to force the state transition. Returns
    Canvas's answer, or what stands for one."""
    # The same grade with no comment: sending it twice changes nothing, so it's retried.
    return _cr.answer("PUT", f"{base}/api/v1/courses/{cid}/assignments/{aid}/submissions/{uid}",
                      headers=headers, data={"submission[posted_grade]": grade}, timeout=_TIMEOUT,
                      client=requests)


@_cr.stops_plainly
def main() -> int:
    force_utf8_console()
    ap = argparse.ArgumentParser(
        description="Audit + idempotently repair stuck submission workflow_state (#226).")
    ap.add_argument("--course-id", default=None, help="Override CANVAS_COURSE_ID.")
    ap.add_argument("--assignment-id", action="append", type=int, default=None,
                    help="Assignment id to scan (repeatable).")
    ap.add_argument("--all-assignments", action="store_true",
                    help="Scan every assignment in the course.")
    add_write_flag(ap, "--fix", action="store_true",
                    help="Re-post the EXISTING grade to force 'submitted' -> 'graded'. "
                         "Default is --check (report only).")
    ap.add_argument("--yes", "-y", action="store_true", help="Skip the fix confirmation.")
    ap.add_argument("--allow-enrolled", action="store_true",
                    help="canvas_course_guard override for the live-course re-post.")
    args = ap.parse_args()

    tok, cid, base = _canvas_env(args.course_id)
    for var, val in (("CANVAS_API_TOKEN", tok), ("CANVAS_BASE_URL", base), ("course id", cid)):
        if not val:
            print(f"Missing {var}.", file=sys.stderr)
            return 1
    headers = {"Authorization": f"Bearer {tok}"}

    if not args.assignment_id and not args.all_assignments:
        print("Pass --assignment-id <id> (repeatable) or --all-assignments.", file=sys.stderr)
        return 1

    if args.fix:
        guard_enforce(base, headers, cid, mode="write", allow_override=args.allow_enrolled)

    aids = args.assignment_id or fetch_assignment_ids(base, cid, headers)
    stuck: list = []  # (aid, submission)
    for aid in aids:
        for s in find_stuck_submissions(fetch_submissions(base, cid, headers, aid)):
            stuck.append((aid, s))

    if not stuck:
        print(f"No stuck submissions across {len(aids)} assignment(s) — every graded "
              "submission is workflow_state 'graded'.")
        return 0
    if not args.fix:  # something to fix: say who is in the course before anyone approves (#1164)
        guard_enforce(base, headers, cid, mode="preview", allow_override=args.allow_enrolled)

    print(f"⚠️  {len(stuck)} stuck submission(s) (grade posted but workflow_state "
          f"'submitted') across {len({a for a, _ in stuck})} assignment(s):")
    for aid, s in stuck:
        print(f"    assignment {aid}  user_id {s['user_id']}  grade {s.get('grade')} "
              f"(as entered {grade_to_resend(s)})")

    if not args.fix:
        print("\n--check only. Re-run with --fix (--allow-enrolled) to idempotently re-post "
              "the existing grades and force the transition.")
        return 0

    # #627: send each grade only when the current late policy, applied to the latest
    # attempt, gives back exactly the grade shown now (as grader_quiz_clear_pending).
    policy = fetch_late_policy(base, cid, headers) if any(s.get("late") for _, s in stuck) else {}
    metas: dict = {}
    ready, held, unread = [], 0, 0
    for aid, s in stuck:
        if aid not in metas:
            try:
                metas[aid] = fetch_assignment_meta(base, cid, headers, aid)
            except requests.RequestException:
                metas[aid] = None
        meta, value = metas[aid], grade_to_resend(s)
        after = (None if meta is None or value is None else
                 regraded_score(s, policy, meta.get("points_possible"), meta.get("grading_type")))
        if after is None or not _same_grade(after, s.get("score")):
            held += 1
            unread += value is not None and after is None
            why = ("there's no score as entered to send" if value is None else
                   "the assignment or the late policy couldn't be read" if after is None else
                   f"the late policy now would make the grade {after:g}, not {s.get('score')} "
                   "(it changed since grading, or the latest attempt is later)")
            print(f"    left alone: assignment {aid}, user_id {s['user_id']}, because {why}. "
                  "Mark it graded in SpeedGrader instead.")
        else:
            ready.append((aid, s, value))
    if not ready:
        print("\nNothing to fix without changing a grade. Nothing was changed.")
        return 2 if unread else 0

    if not args.yes:
        print(f"\nThis sends {len(ready)} grade(s) again, unchanged, to the LIVE course {cid}.")
        if typed_answer("Type 'fix' to proceed: ").strip().lower() != "fix":
            print("Aborted.")
            return 1

    fixed = failed = unsure = 0
    for aid, s, value in ready:
        uid = s["user_id"]
        resp = repost_grade(base, cid, headers, aid, uid, value)
        if resp.status_code >= 400:
            if _cr.outcome(resp) == "Unsure":
                unsure += 1
            else:
                failed += 1
            print(f"    {_cr.outcome(resp)}: sending the existing grade again for assignment {aid}, "
                  f"user_id {uid} ({_cr.said(resp)}).", file=sys.stderr)
            continue
        now = read_score(base, cid, headers, aid, uid)
        if now is None:
            unsure += 1
            print(f"    Unsure: assignment {aid}, user_id {uid}: the same grade was sent, but it "
                  "couldn't be read back. Check SpeedGrader.", file=sys.stderr)
            continue
        if now == "no grade" or not _same_grade(now, s.get("score")):
            failed += 1
            print(f"    Not done: assignment {aid}, user_id {uid}: the grade changed from "
                  f"{s.get('score')} to {now}. Check SpeedGrader.",
                  file=sys.stderr)
            continue
        fixed += 1
    print(f"\n✓ Sent {fixed} grade(s) again, unchanged, to force the transition"
          + (f"; {failed} not done" if failed else "")
          + (f"; {unsure} unsure" if unsure else "")
          + (f"; {held} left alone." if held else "."))
    return 2 if failed or unsure or unread else 0


if __name__ == "__main__":
    sys.exit(main())

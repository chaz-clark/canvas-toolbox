#!/usr/bin/env python3
"""grader_letter_comments.py — push INSTRUCTOR-authored, comment-only notes to a
specific Canvas assignment, roster-keyed (the "End Letter" / final-grade-comment step).

WHY THIS EXISTS
  Final-letter grading has two writes: the GRADE (a value → the Course Grade column —
  handled by grader_standing) and a COMMENT-ONLY note → an "End Letter" assignment,
  preserving whatever grade is already there (e.g. a TA's complete/incomplete).
  Courses hand-wrote a fix_push.py for the comment step; grade_guardian correctly
  blocks that. This is the sanctioned replacement — a roster CSV (key, comment) →
  `comment[text_comment]` writes, with NO grade change. One comment for one student
  needs no file: `--user-id 900001 --comment 'Nice work'` (#1175).

SCOPE — INSTRUCTOR-AUTHORED comments only (the HG-5 line)
  The comments here are the instructor's own — a final-grade explanation from their
  script/template — NOT AI-drafted per-student feedback. That's why `--yes` is allowed
  (like grader_standing): the instructor reviews the previews and consents, no terminal
  for non-technical faculty. **AI-drafted feedback does NOT belong here** — it goes
  through grader_push.py, which enforces the HG-5 review gate (#207). Using this tool
  to push AI-written comments would be a false disclosure and an HG-5 breach.

GUARDS
  - Comment-ONLY write (never sends posted_grade) → a grade is never changed.
  - Test Student excluded (#61); unmatched/ambiguous key hard-fails (never comment on
    the wrong student); dry-run by default; --update to write; canvas_course_guard checks the
    course (a course with students is expected, #967).
  - A student who already has the same comment isn't sent it again, so a run the
    connection cut short can be run again (L50).
  - Prints each comment preview so the instructor reviews the actual TEXT before --yes.
"""
from __future__ import annotations

import argparse
import csv
import sys

try:
    from _env_loader import force_utf8_console, load_env
    load_env()
except ImportError:
    def force_utf8_console() -> None:
        pass

import requests

from _update_flag import add_update_flag, note_old_flag  # --update / --push (#493)

try:
    from __toolbox_version__ import __version__
except ImportError:
    __version__ = "0.0.0+unknown"

import _canvas_retry as _cr
from canvas_course_guard import enforce as guard_enforce
from grader_push import RunOutcomes, _copies, read_submission, send_once

# Reuse the sibling standing tool's env, roster resolution, column picker, and the
# --yes/TTY decision — one source of truth for the parts that must not drift.
from grader_standing import (
    _env_canvas,
    fetch_roster_index,
    _pick_column,
    standing_push_decision,
)

_KEY_COLS = ("user_id", "canvas_user_id", "id", "sis_user_id", "sis_id",
             "login_id", "login", "student_id", "email")
_COMMENT_COLS = ("comment", "text", "note", "end_letter", "feedback", "message")


def load_comment_rows(path, key_override, comment_override):
    """Read (raw_key, comment) pairs. Fails loudly if either column is missing."""
    with open(path, newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        key_col = _pick_column(reader.fieldnames, _KEY_COLS, key_override)
        com_col = _pick_column(reader.fieldnames, _COMMENT_COLS, comment_override)
        if not key_col:
            raise SystemExit(f"⛔ no key column. Have {reader.fieldnames}; expected one "
                             f"of {_KEY_COLS} or pass --key-column.")
        if not com_col:
            raise SystemExit(f"⛔ no comment column. Have {reader.fieldnames}; expected "
                             f"one of {_COMMENT_COLS} or pass --comment-column.")
        rows = []
        for line in reader:
            key = (line.get(key_col) or "").strip()
            comment = (line.get(com_col) or "").strip()
            if key and comment:            # skip blank-comment rows — never post empty
                rows.append((key, comment))
    return rows, key_col, com_col


def plan_comments(rows, index):
    """Resolve each row to a user_id. Returns (plan, problems). Hard-fails on any
    unmatched/ambiguous key — never comment on the wrong (or no) student."""
    plan, problems = [], []
    for raw_key, comment in rows:
        k = raw_key.lower()
        if k not in index:
            problems.append(f"key {raw_key!r} matches no enrolled student")
            continue
        uid = index[k]
        if uid is None:
            problems.append(f"key {raw_key!r} matches more than one student")
            continue
        plan.append({"uid": uid, "comment": comment})
    return plan, problems


AUTOMATIC_POSTING_NOTE = (
    "\n⚠️  This assignment shows grades to students automatically, so each comment makes "
    "that student's submission visible now. A grade added to it later shows to them at "
    "once, even if grades are held for review then (#682). To keep later grades hidden, "
    "hold grades on this assignment before sending these comments.")


def note_automatic_posting(base, cid, headers, aid) -> None:
    """On an assignment that posts grades automatically, a comment posts the
    submission, so a grade written later skips the review hold (#682). Says nothing
    when the policy is manual or Canvas didn't answer."""
    from grader_post_policy import get_post_manually
    if get_post_manually(base, cid, headers, aid) is False:
        print(AUTOMATIC_POSTING_NOTE)


@_cr.stops_plainly
def main() -> int:
    force_utf8_console()
    ap = argparse.ArgumentParser(
        description="Send instructor-authored comment-only notes to an assignment in Canvas "
                    "(no grade change). For AI-drafted feedback use grader_push.")
    ap.add_argument("--csv", help="roster CSV: a key column + a comment column")
    ap.add_argument("--user-id", help="with --comment, instead of --csv: the one student it is for")
    ap.add_argument("--comment", help="with --user-id: the comment, exactly as the instructor wrote it")
    ap.add_argument("--assignment-id", required=True, help="the assignment to comment on")
    ap.add_argument("--course-id", default=None, help="defaults to $CANVAS_COURSE_ID")
    ap.add_argument("--key-column", default=None)
    ap.add_argument("--comment-column", default=None)
    add_update_flag(ap, action="store_true", help="actually write (else dry-run)")
    ap.add_argument("--yes", action="store_true",
                    help="send without the interactive prompt. Allowed here (comments "
                         "are instructor-authored, not AI-drafted): use once the "
                         "instructor has reviewed the previews and consents. NO terminal.")
    ap.add_argument("--allow-enrolled", action="store_true",
                    help="Not needed to grade a course with students (#967); overrides a can't-check refusal only on the instructor's explicit say-so.")
    ap.add_argument("--version", action="version", version=f"canvas-toolbox {__version__}")
    args = ap.parse_args()
    note_old_flag()
    one = args.user_id is not None or args.comment is not None
    if one == bool(args.csv) or (one and not ((args.user_id or "").strip().isdigit()
                                              and (args.comment or "").strip())):
        ap.error("give --csv, or --user-id (a number) with --comment and its text")
    if one and (args.key_column or args.comment_column):
        ap.error("--key-column and --comment-column go with --csv")

    tok, env_cid, base = _env_canvas()
    cid = args.course_id or env_cid
    if not (tok and base and cid):
        print("⛔ set CANVAS_API_TOKEN, CANVAS_BASE_URL, CANVAS_COURSE_ID (or --course-id).",
              file=sys.stderr)
        return 1
    headers = {"Authorization": f"Bearer {tok}"}
    aid = args.assignment_id

    print("ⓘ This sends INSTRUCTOR-authored comments (no grade change). AI-drafted "
          "feedback must go through grader_push.py (HG-5 review gate) — not here.\n")

    if one:
        rows = [(args.user_id.strip(), args.comment.strip())]
    else:
        rows, _, _ = load_comment_rows(args.csv, args.key_column, args.comment_column)
    index, active = fetch_roster_index(base, cid, headers)
    plan, problems = plan_comments(rows, index)
    if one and plan and int(plan[0]["uid"]) != int(args.user_id):  # another student's school ID or login
        plan, problems = [], [f"{args.user_id} isn't the Canvas user ID of a student in this course"]

    for p in plan:
        preview = p["comment"] if one else p["comment"].replace("\n", " ")[:70] + "…"
        tag = "  [inactive]" if p["uid"] not in active else ""
        print(f"  user {p['uid']}: \"{preview}\"{tag}")
    for m in problems:
        print(f"  ⛔ {m}", file=sys.stderr)

    print(f"\n{len(plan)} comment(s) to post, {len(problems)} unmatched.")
    if plan:
        note_automatic_posting(base, cid, headers, aid)
    if problems:
        print("⛔ Unmatched keys — nothing written. Check the student's ID and re-run." if one else
              "⛔ Unmatched keys — nothing written. Fix the CSV/roster and re-run.",
              file=sys.stderr)
        return 1
    if not args.update:
        print("\nDry run — nothing written. Once the instructor approves this, run it with --update --yes.")
        return 0
    if not plan:
        print("Nothing to post.")
        return 0

    decision = standing_push_decision(args.yes, sys.stdin.isatty())
    if decision == "needs-yes":
        print(f"\nThis would send {len(plan)} instructor comment(s) to the LIVE course {cid}.")
        print(
            "\nⓘ Non-interactive run. These are INSTRUCTOR-authored comments (not "
            "AI-drafted), so --yes IS allowed. If the instructor has reviewed the "
            "previews above and consents, re-run with --yes. Do NOT send them to a "
            "terminal — our audience is non-technical faculty.",
            file=sys.stderr,
        )
        print("Aborted — re-run with --yes once the instructor confirms the comments.")
        return 1

    guard_enforce(base, headers, cid, mode="write", allow_override=args.allow_enrolled,
                  grading=True)

    if decision == "prompt":
        print(f"\nThis posts {len(plan)} instructor comment(s) to the LIVE course {cid}.")
        if input("Type 'update canvas' to confirm: ").strip().lower() != "update canvas":
            print("Aborted.")
            return 1

    posted, failed, already, no_answer = 0, 0, 0, 0
    for i, p in enumerate(plan):
        uid, text = p["uid"], p["comment"]
        if no_answer >= RunOutcomes.NO_ANSWER_LIMIT:
            left = [str(q["uid"]) for q in plan[i:]]
            print(f"\nCanvas stopped answering. Not tried: user {', '.join(left)}.", file=sys.stderr)
            failed += len(left)
            break
        # A comment sent twice is added twice (L50): one that's already there, from a run the
        # connection cut short, isn't sent again.
        try:
            before = len(_copies(read_submission(base, cid, headers, aid, uid), text))
        except (requests.RequestException, ValueError) as exc:
            print(f"  ⛔ user {uid}: not sent, because the comments already there couldn't be "
                  f"read ({_cr.why_unread(exc)})", file=sys.stderr)
            failed += 1
            refused = getattr(exc, "response", None) is not None  # Canvas answered: go on
            no_answer = 0 if refused else no_answer + 1
            continue
        if before:
            print(f"  user {uid} already has this comment; not sent again")
            already += 1
            continue
        outcome, info, answered = send_once(base, cid, headers, aid, uid,
                                            {"comment[text_comment]": text}, before=before)
        no_answer = 0 if answered or outcome == "confirmed" else no_answer + 1
        if outcome in ("sent", "confirmed"):
            print(f"  commented user {uid}")
            posted += 1
            continue
        failed += 1
        if outcome in ("refused", "busy"):
            print(f"  ⛔ user {uid}: {_cr.said(info)}", file=sys.stderr)
        elif outcome == "no answer":
            print(f"  ⛔ user {uid}: not sent, because Canvas couldn't be reached", file=sys.stderr)
        else:
            print(f"  ⛔ user {uid}: unsure. The comment may be there; look in SpeedGrader before "
                  "sending again", file=sys.stderr)
    print(f"\nSent {posted} comment(s), failed {failed}. Grades unchanged."
          + (f" {already} already had theirs." if already else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

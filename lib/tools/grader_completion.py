#!/usr/bin/env python3
"""Grade an assignment by completion: full points for everyone who submitted (#880).

For credit given for turning work in. It reads the submissions, shows by user_id who would
get full points, who submitted nothing and who already has a grade, and changes nothing
until the instructor says yes. The grades then go through grader_correct.py, with its
checks: the course guard, the Test Student, groups that share one grade, one update prompt,
a log, and a read-back from Canvas.

WHO GETS WHAT
  Submitted, no grade yet      full points. Late work too, marked "late" in the preview;
                               leave someone out with --leave-out.
  Submitted, already graded    left alone. --replace-grades gives full points instead,
                               only when the instructor asks for that.
  Nothing submitted            left alone. --zero-if-not-submitted gives a zero to those
                               with no grade whose due date has passed, only when the
                               instructor asks for that in the same request.
  Excused, or inactive         left alone.

Run it again after a dropped connection: whoever has the grade now is left alone.

On a group assignment that shares one grade, a group where someone is left out or already has
a grade stops the run, in the preview too: ask the instructor whether the whole group gets it
(--whole-group) or each student is graded alone (--grade-individually).

It stops on an assignment with nothing to turn in (on paper, no submission), a quiz (Canvas
grades it by question), one with no points, or one that isn't graded.

USAGE
  uv run python lib/tools/grader_completion.py --assignment-id 101
  uv run python lib/tools/grader_completion.py --assignment-id 101,102 --leave-out 900003
  uv run python lib/tools/grader_completion.py --assignment-id 101 --update --yes
"""
from __future__ import annotations

import argparse
import contextlib
import csv
import io
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

try:
    from _env_loader import force_utf8_console, load_env
    load_env()
except ImportError:
    def force_utf8_console() -> None:
        pass

import requests

import _canvas_retry as _cr
import grader_correct
from _update_flag import add_update_flag, note_old_flag
from grader_push import _env_canvas, fetch_active_filter, fetch_submissions

try:
    from __toolbox_version__ import __version__
except ImportError:
    __version__ = "0.0.0+unknown"

_NOTHING_TO_TURN_IN = {"none", "on_paper", "not_graded", "wiki_page"}


def why_not(assignment: dict) -> str:
    """Why this assignment can't be graded by completion, or ""."""
    types = set(assignment.get("submission_types") or [])
    if not types - _NOTHING_TO_TURN_IN:
        return "students don't turn anything in for it in Canvas, so I can't tell who did the work"
    if assignment.get("quiz_id") or assignment.get("is_quiz_lti_assignment") or "online_quiz" in types:
        return "it's a quiz, and Canvas grades a quiz by its questions"
    if (assignment.get("grading_type") or "") == "not_graded":
        return "it isn't graded"
    if assignment.get("grading_type") != "pass_fail" and not assignment.get("points_possible"):
        return "it has no points"
    if assignment.get("use_rubric_for_grading") and assignment.get("rubric"):
        return "its grade comes from its rubric, so full points there means marking the rubric"
    return ""


def full_and_zero(assignment: dict) -> tuple[str, str]:
    """What to enter for full points and for a zero, in this assignment's kind of grade."""
    kind = assignment.get("grading_type")
    if kind == "pass_fail":
        return "complete", "incomplete"
    if kind == "percent":
        return "100%", "0%"
    return f"{float(assignment['points_possible']):g}", "0"


def _past_due(sub: dict, now: datetime) -> bool:
    due = sub.get("cached_due_date")
    return due is not None and datetime.fromisoformat(due.replace("Z", "+00:00")) <= now


def _has_grade(sub: dict) -> bool:
    return any(sub.get(k) not in (None, "") for k in ("entered_score", "score", "entered_grade", "grade"))


def sort_students(subs: list[dict], active: set, test_id, leave_out: set, replace: bool,
                  zeros: bool, now: datetime) -> dict[str, list[dict]]:
    """Each active student's submission under what happens to it."""
    out: dict[str, list[dict]] = {k: [] for k in
                                  ("full", "zero", "graded", "nothing", "not_due", "excused", "left_out")}
    for sub in sorted(subs, key=lambda s: s["user_id"]):
        uid = sub["user_id"]
        if uid not in active or uid == test_id:
            continue
        if uid in leave_out:
            group = "left_out"
        elif sub.get("excused"):
            group = "excused"
        elif sub.get("submitted_at"):
            group = "full" if replace or not _has_grade(sub) else "graded"
        elif _has_grade(sub):
            group = "graded"
        elif not zeros:
            group = "nothing"
        else:
            group = "zero" if _past_due(sub, now) else "not_due"
        out[group].append(sub)
    return out


def _who(subs: list[dict]) -> str:
    return ", ".join(f"{s['user_id']}{' (late)' if s.get('late') and s.get('submitted_at') else ''}"
                     for s in subs)


def _show(assignment: dict, groups: dict[str, list[dict]], full: str, zero: str) -> None:
    print(f"\n{assignment.get('name')} (assignment {assignment['id']})")
    for key, says in (("full", f"get full points ({full})"),
                      ("zero", f"submitted nothing and get {zero}"),
                      ("graded", "already have a grade, left alone"),
                      ("nothing", "submitted nothing, left alone"),
                      ("not_due", "submitted nothing, but it isn't past due for them, left alone"),
                      ("excused", "are excused, left alone"),
                      ("left_out", "left out, as you asked")):
        if groups[key]:
            print(f"  {len(groups[key])} {says}: {_who(groups[key])}")
    low = [s for s in groups["graded"] if s.get("submitted_at") and s.get("entered_score") == 0]
    if low:
        print(f"  Look at {_who(low)}: work was submitted, but the grade is 0.")
    if any(s.get("late") for s in groups["full"]):
        print("  If the course has a late policy, Canvas takes its deduction off the late ones.")


def _correct(argv: list[str]) -> int:
    old, sys.argv = sys.argv, ["grader_correct.py", *argv]
    try:
        return grader_correct.main()
    finally:
        sys.argv = old


@_cr.stops_plainly
def main() -> int:
    force_utf8_console()
    ap = argparse.ArgumentParser(
        description="Give full points to everyone who submitted an assignment (a preview "
                    "unless --update).", allow_abbrev=False)
    ap.add_argument("--assignment-id", required=True, help="one assignment's id, or several with commas")
    ap.add_argument("--course-id", default=None, help="defaults to $CANVAS_COURSE_ID")
    ap.add_argument("--leave-out", default="", metavar="USER_IDS",
                    help="students to leave alone, with commas between")
    ap.add_argument("--replace-grades", action="store_true",
                    help="give full points to submitted work that already has a grade too (only "
                         "when the instructor asks for that)")
    ap.add_argument("--zero-if-not-submitted", action="store_true",
                    help="give a zero to students who submitted nothing, are past due and have no "
                         "grade (only when the instructor asks for that)")
    add_update_flag(ap, action="store_true", help="enter the grades in Canvas (else a preview)")
    shared = ap.add_mutually_exclusive_group()
    shared.add_argument("--whole-group", action="store_true",
                        help="groups that share one grade: everyone in the group gets it, as the "
                             "instructor asked")
    shared.add_argument("--grade-individually", action="store_true",
                        help="groups that share one grade: with --update, first switch the assignment "
                             "to grading each student individually, as the instructor asked")
    ap.add_argument("--yes", action="store_true",
                    help="skip the terminal prompt once the instructor approved the preview")
    ap.add_argument("--allow-enrolled", action="store_true",
                    help="Not needed to grade a course with students; overrides a can't-check "
                         "refusal only on the instructor's explicit say-so.")
    ap.add_argument("--version", action="version", version=f"canvas-toolbox {__version__}")
    args = ap.parse_args()
    note_old_flag()
    aids = [a.strip() for a in args.assignment_id.split(",") if a.strip()]
    out_ids = [u.strip() for u in args.leave_out.split(",") if u.strip()]
    if not aids or not all(x.isdigit() for x in aids + out_ids):
        ap.error("--assignment-id and --leave-out take Canvas numbers, with commas between")

    tok, env_cid, base = _env_canvas()
    cid = args.course_id or env_cid
    if not (tok and base and cid):
        print("⛔ set CANVAS_API_TOKEN, CANVAS_BASE_URL, CANVAS_COURSE_ID (or --course-id).",
              file=sys.stderr)
        return 1
    headers = {"Authorization": f"Bearer {tok}"}
    active, _inactive, test_id = fetch_active_filter(base, cid, headers)
    leave_out, now = {int(u) for u in out_ids}, datetime.now(timezone.utc)
    if unknown := leave_out - set(active):
        print(f"⛔ Not active students in this course: {', '.join(map(str, sorted(unknown)))}. "
              "Check --leave-out. Nothing was changed.", file=sys.stderr)
        return 1

    plans, stopped = [], []
    for aid in dict.fromkeys(aids):
        r = _cr.request("GET", f"{base}/api/v1/courses/{cid}/assignments/{aid}", headers=headers,
                        timeout=30, client=requests)
        if r.status_code != 200:
            stopped.append(f"assignment {aid}: Canvas couldn't give it (HTTP {r.status_code})")
            continue
        assignment = r.json()
        if why := why_not(assignment):
            stopped.append(f"{assignment.get('name')} (assignment {aid}): {why}")
            continue
        groups = sort_students(fetch_submissions(base, cid, headers, aid), set(active), test_id,
                               leave_out, args.replace_grades, args.zero_if_not_submitted, now)
        full, zero = full_and_zero(assignment)
        _show(assignment, groups, full, zero)
        rows = ([(s["user_id"], full) for s in groups["full"]]
                + [(s["user_id"], zero) for s in groups["zero"]])
        plans.append((aid, assignment, rows))
    if stopped:
        print("\n⛔ Can't be graded by completion, so nothing was changed on any of them:",
              file=sys.stderr)
        for line in stopped:
            print(f"   - {line}", file=sys.stderr)
        return 1

    todo = [(aid, a, rows) for aid, a, rows in plans if rows]
    if not todo:
        print("\nNobody needs a grade. Nothing to change.")
        return 0
    not_tried: list[str] = []
    code = 0
    with tempfile.TemporaryDirectory() as folder:
        runs = []
        for aid, assignment, rows in todo:
            path = Path(folder, f"{aid}.csv")
            with path.open("w", newline="", encoding="utf-8") as f:
                csv.writer(f).writerows([("user_id", "new_grade"), *rows])
            argv = ["--csv", str(path), "--assignment-id", aid, "--course-id", str(cid)]
            argv += [flag for flag, given in (("--whole-group", args.whole_group),
                                              ("--grade-individually", args.grade_individually)) if given]
            runs.append(argv)
            # Its own preview first, for every assignment: it names who sees the grade at once,
            # and stops on a group that shares one grade before anything is sent anywhere.
            said = io.StringIO()
            with contextlib.redirect_stdout(said):
                refused = _correct(argv)
            if refused or not args.update:
                # Its last line names grader_correct's own command; this tool's is said below (#1165)
                shown = "\n".join(ln for ln in said.getvalue().strip().splitlines()
                                  if not ln.startswith("Dry run")).strip()
                print(f"\n{assignment.get('name')}, checked before sending:\n{shown}")
            if refused:
                print("Nothing was changed on any assignment.", file=sys.stderr)
                return refused
        if not args.update:
            print(f"\nPreview: nothing was changed. Once the instructor approves "
                  f"{sum(len(rows) for *_x, rows in todo)} grade(s), run it with --update --yes.")
            return 0
        for i, argv in enumerate(runs):
            argv += [flag for flag, given in (("--update", True), ("--yes", args.yes),
                                              ("--allow-enrolled", args.allow_enrolled),
                                              ("--allow-change", args.replace_grades)) if given]
            print()
            code = _correct(argv)
            if code:
                not_tried = [f"{a.get('name')} (assignment {x})" for x, a, _r in todo[i + 1:]]
                break
    if not_tried:
        print(f"Not tried: {', '.join(not_tried)}.", file=sys.stderr)
    return code


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Instructor-directed grade CORRECTION for already-graded work (#434).

WHY THIS EXISTS
  `grader_push --regrade` is resubmission-only: for a graded submission nobody has
  resubmitted it refuses ("already graded, no new submission"). `grader_standing`
  only fits a No-Submission "your grade" column. So when the instructor (teacher of
  record) finds a grader/TA entered wrong grades, no sanctioned writer could fix
  them and the instructor had to edit every cell by hand. This is that writer.

  It is NOT a way around grader_push's gates: the instructor supplies the EXACT
  per-student value (and optionally the note the student sees). Nothing is inferred,
  there is no "all students" mode, and no AI judgment is in the grade.

INPUT CONTRACT
  A CSV with one row per student to correct:
    key     : user_id / canvas_user_id / id / sis_user_id / login_id / email
    grade   : new_grade (preferred) / corrected_grade / grade   — the NEW value
    comment : (optional) comment / note / text / message — instructor-supplied text
              shown to the student. Rows with no comment change the grade only.
  Other columns (current grade, etc.) are ignored. Name the columns with
  --key-column / --grade-column / --comment-column if the header differs.

RUBRIC MARKS (#668)
  On an assignment that grades from its Canvas rubric, the grade is the sum of the
  rubric marks, so a correction changes the marks and the grade follows. Give the
  new marks in columns named after the rubric's criteria: a rating name, or points
  (any points up to the criterion's on a range criterion). A blank cell keeps the
  mark Canvas holds now. The grade column may then be blank (it becomes the marks'
  sum); a grade given that isn't their sum stops the run. A new grade with no
  marks stops too, showing the sum the marks in Canvas give. The marks are sent
  with the grade, logged before and after, and read back from Canvas. A change to
  the marks alone (the same total) is a change too, and needs --allow-change.

ONE GRADE PER GROUP (#953)
  On a group assignment that gives each group one grade, Canvas gives a grade sent for
  any member to all of them. The preview says whom each row would reach, and the run
  stops unless every member of the group is in the CSV with the same grade, or the
  instructor picked one of these:
    --whole-group         correct the whole group; every member it reaches is listed. A
                          comment still goes only to the student in the CSV row.
    --grade-individually  first switch the assignment to grading each student
                          individually (this applies to EVERY group on it), then correct
                          only the students in the CSV. Afterwards every other grade is
                          compared with what it was.
    --back-to-group-grade switch it back to one grade per group (no CSV). Grades already
                          given stay as they are (L75).

GUARDS, in order
  - Unmatched or ambiguous key, duplicate student, Test Student, inactive
    enrollment, no submission record, or a grade invalid for the assignment's
    grading_type / out of [0, points_possible]  -> HARD FAIL, nothing written.
  - Dry-run by DEFAULT: prints a FERPA-safe old -> new preview (user_id only).
  - Overwriting an existing, different grade (up OR down) needs --allow-change.
    Filling an empty grade does not. Unchanged rows are skipped.
  - canvas_course_guard: a course with students (Blueprint-child Course Sections too)
    gets a note, not a refusal (#967); a course outside this folder is refused.
  - The grade_guardian hook asks the instructor to click before --update runs.
  - Comments are SUPERSEDE-SAFE: the new comment is posted, then this tool's prior
    correction comment for that student (from the ledger) is deleted, so re-runs never
    stack. Only comment ids this tool logged are ever deleted.
  - Every write is logged (old and new value, comment id) to the ledger, so a
    correction is auditable and reversible. The ledger lives under grading/, which is
    gitignored. After the writes, the grades are re-read from Canvas and verified.

--yes is allowed (instructor-supplied values, not AI-drafted); the grade_guardian
click is the approval. Never hand-write these edits as a custom script.
"""
from __future__ import annotations

import argparse
import csv
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

try:
    from _env_loader import force_utf8_console, load_env
    load_env()
except ImportError:
    def force_utf8_console() -> None:
        pass

import requests

from _disclosure_tags import INSTRUCTOR_WROTE, NOT_OWN_WORDS, OWN_WORDS_CHOICES, has_tag, shown
import _group_grade as gg  # one grade per group (#953)
import _json_report as _out  # --json: one JSON answer for programs (#1057)
from _update_flag import add_update_flag, note_old_flag  # --update / --push (#493)

try:
    from __toolbox_version__ import __version__
except ImportError:
    __version__ = "0.0.0+unknown"

from canvas_course_guard import enforce as guard_enforce

# One source of truth for the parts that must not drift: env/auth, roster
# resolution, the --yes/TTY decision, grade classification, the comment ledger,
# disclosure tags, Test-Student/inactive filtering, and manual-post release.
from grader_push import (
    _env_canvas,
    _json_grade,
    _read_comment_ledger,
    append_disclosure_tag,
    assignment_posts_manually,
    comments_to_supersede,
    split_by_attempt,
    fetch_active_filter,
    fetch_submissions,
    normalize_grade,
    note_already_posted,
    post_after_update,
    posted_ids,
    regression_check,
    resolve_disclosure_kind,
    rubric_criteria,
    validate_grade_for_grading_type,
)
from grader_standing import _pick_column, fetch_roster_index, standing_push_decision
from _rubric_marks import canvas_marks, correction_marks, marks_landed, marks_shown, pts
from _rubric_match import _criterion_key
import _canvas_retry as _cr  # a read is tried again; a dropped one stops the run plainly (#445)

# --json: what a program is told, beyond the reasons every tool shares.
_REASONS = {
    "settings_missing": "The Canvas address, token or course isn't set up in this folder.",
    "file_unusable": "The file of corrections can't be used as it is.",
    "rows_refused": "Some rows can't be corrected, so nothing was sent.",
    "unchanged": "Canvas already has this grade, so there is nothing to send.",
    "overwrite_not_allowed": "This replaces a grade or rubric marks already in Canvas, which wasn't allowed for this run.",
    "not_confirmed_by_person": "The update wasn't confirmed.",
    "course_refused": "The course check refused this course.",
    "group_shared_grade": "The group shares one grade, so this correction would reach every member of it.",
    "group_not_read": "The groups couldn't be read from Canvas, so it isn't known whom this would reach.",
    "group_grade_not_shared": "This assignment doesn't give each group one grade.",
    "already_set": "The assignment is already set this way.",
    "setting_not_changed": "The assignment's group grading couldn't be switched, so no grade was sent.",
    "grade_differs": "The grade was sent, but the grade or rubric marks in Canvas aren't the ones sent. Check SpeedGrader.",
    "already_posted": "This submission is already posted, so the student sees the change at once.",
    # notices
    "grades_individually_now": "The assignment now grades each student individually, for every group on it.",
    "other_grades_changed": "A grade that wasn't being corrected changed too. Check the Gradebook.",
}

_BACK_HINT = ("The assignment now grades each student individually, for every group. To give each "
              "group one grade again: --back-to-group-grade (grades already given stay as they are).")
_TIMEOUT = 30
DEFAULT_LOG = Path("grading/.grade_corrections.md")
_KEY_COLS = ("user_id", "canvas_user_id", "id", "sis_user_id", "sis_id",
             "login_id", "login", "student_id", "email")
_GRADE_COLS = ("new_grade", "corrected_grade", "correct_grade", "grade")
_COMMENT_COLS = ("comment", "note", "text", "message", "feedback")


def load_correction_rows(path, key_override, grade_override, comment_override):
    """Read (raw_key, grade, comment) rows. Fails loudly on a missing key/grade
    column. A row with a key but a blank grade is an error (never a silent skip)."""
    with open(path, newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        key_col = _pick_column(reader.fieldnames, _KEY_COLS, key_override)
        grade_col = _pick_column(reader.fieldnames, _GRADE_COLS, grade_override)
        com_col = _pick_column(reader.fieldnames, _COMMENT_COLS, comment_override) \
            if comment_override or any(c.lower() in _COMMENT_COLS
                                       for c in (reader.fieldnames or [])) else None
        if not key_col:
            raise SystemExit(f"⛔ no key column. Have {reader.fieldnames}; expected one "
                             f"of {_KEY_COLS} or pass --key-column.")
        if not grade_col:
            raise SystemExit(f"⛔ no grade column. Have {reader.fieldnames}; expected "
                             f"one of {_GRADE_COLS} or pass --grade-column.")
        rows = []
        for line in reader:
            key = (line.get(key_col) or "").strip()
            grade = (line.get(grade_col) or "").strip()
            comment = (line.get(com_col) or "").strip() if com_col else ""
            if key or grade or comment:
                rows.append((key, grade, comment))
    return rows, key_col, grade_col, com_col


def load_mark_cells(path, canvas_rubric, taken) -> tuple[dict, list[str]]:
    """The rubric marks in the CSV (#668): columns named after a criterion of the
    Canvas rubric (not the key, grade or comment column). Returns ({raw key:
    {criterion key: cell}}, the columns used); blank cells are left out."""
    crits = {_criterion_key(c.get("description")) for c in canvas_rubric}
    with open(path, newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        cols = [c for c in reader.fieldnames or []
                if c not in taken and _criterion_key(c) in crits]
        if not cols:
            return {}, []
        key_col = taken[0]
        cells = {}
        for line in reader:
            got = {_criterion_key(c): (line.get(c) or "").strip() for c in cols}
            got = {k: v for k, v in got.items() if v}
            if got:
                cells[(line.get(key_col) or "").strip()] = got
    return cells, cols


def plan_rubric_marks(rows, index, current_by_uid, canvas_rubric, cells_by_key):
    """On an assignment that grades from its rubric (#668): each row's marks, its
    grade filled from them when blank, and what stops the run. Returns (rows,
    {uid: {"fields", "shown", "before", "changed"}}, fatal). A row whose student
    can't be matched is left for plan_corrections to refuse."""
    out, marks_by_uid, fatal = [], {}, []
    for raw_key, grade, comment in rows:
        uid = index.get(raw_key.lower())
        if uid is None or uid not in current_by_uid:
            out.append((raw_key, grade, comment))
            continue
        assessment = (current_by_uid[uid] or {}).get("rubric_assessment")
        now, missing = correction_marks({}, assessment, canvas_rubric)
        before = marks_shown(now, canvas_rubric) if not missing else ""
        cells = cells_by_key.get(raw_key) or {}
        had = any((assessment or {}).get(str(c.get("id")), {}).get("points") not in (None, "")
                  for c in canvas_rubric)
        if not cells:
            unchanged = grade and _same_grade(comparable_current(current_by_uid[uid], grade), grade)
            if unchanged or (grade and not missing
                             and _same_grade(pts(sum(p for _, p in now.values())), grade)):
                out.append((raw_key, grade, comment))
            elif grade:
                if not had:
                    fatal.append(f"user {uid}: this assignment grades from its rubric, and "
                                 "the student has no rubric marks in Canvas yet. Give a mark "
                                 "for each criterion, one column per criterion.")
                elif missing:
                    fatal.append(f"user {uid}: this assignment grades from its rubric, and its "
                                 f"rubric in Canvas isn't fully marked ({'; '.join(missing)}). "
                                 "Give the marks, one column per criterion.")
                else:
                    fatal.append(f"user {uid}: this assignment grades from its rubric, so a "
                                 f"new grade needs new marks. The marks in Canvas add up to "
                                 f"{pts(sum(p for _, p in now.values()))} ({before}). Give the "
                                 f"marks that make {grade}, one column per criterion. If "
                                 "no marks can make it because the rubric is out of date, "
                                 "rubric_grading_off.py stops the assignment grading from it "
                                 "(on the instructor's yes).")
            else:
                out.append((raw_key, grade, comment))
            continue
        marks, problems = correction_marks(cells, assessment, canvas_rubric)
        fatal += [f"user {uid}: {m}" for m in problems]
        if problems:
            out.append((raw_key, grade, comment))
            continue
        total = pts(sum(p for _, p in marks.values()))
        if not grade:
            grade = total
        elif not _same_grade(grade, total):
            fatal.append(f"user {uid}: the grade is {grade}, but the marks add up to {total}")
        sent, unmatched = canvas_marks({uid: marks}, canvas_rubric)
        fatal += [f"user {uid}: {m.split(': ', 1)[-1]}" for m in unmatched]
        marks_by_uid[uid] = {"fields": sent[uid]["fields"], "shown": sent[uid]["shown"],
                             "before": before or "none", "changed": marks != now,
                             "had": had}
        out.append((raw_key, grade, comment))
    return out, marks_by_uid, fatal


def _same_grade(current, new) -> bool:
    cc, cr = normalize_grade(current)
    nc, nr = normalize_grade(new)
    if cc == "empty" or nc == "empty":
        return cc == nc
    return cc == nc and cr == nr


_PLAIN_NUMBER = re.compile(r"^\s*-?\d+(?:\.\d+)?\s*$")


def comparable_current(sub, new):
    """The Canvas value to hold an entered grade against. Canvas keeps an entered number as
    `score` and shows `grade` in the assignment's own scheme: on a letter or GPA scheme, 3.0
    comes back as grade "Strong" (seen 2026-11-18: a false MISMATCH after a correct write,
    and a raise or lowering shown as "changed"). A plain number is therefore held against
    `score`; anything else (a letter, complete/incomplete, "92%" whose score is in points)
    against `grade`, as before. On a points assignment the two agree. Both as entered,
    before any late deduction, when Canvas says (#630, L43): on a late submission 8 shows
    as 4, and a correction is to the grade as entered."""
    sub = sub or {}
    if _PLAIN_NUMBER.match(str(new)):
        for key in ("entered_score", "score"):
            if sub.get(key) is not None:
                return sub[key]
    if sub.get("entered_grade") not in (None, ""):
        return sub["entered_grade"]
    return sub.get("grade")


def landed(sub, entered) -> bool:
    """True when Canvas now holds the grade that was entered."""
    return _same_grade(comparable_current(sub, entered), entered)


def not_landed(after, writes, pushed_uids) -> list:
    """The pushed users whose grade, read back from Canvas, is not the grade that was entered."""
    return [u for u in sorted(pushed_uids)
            if u in after and not landed(after[u], next(p["grade"] for p in writes if p["uid"] == u))]


def classify_change(current, new) -> str:
    """'same' | 'first' | 'up' | 'down' | 'changed' (cross-type: letter<->number)."""
    if _same_grade(current, new):
        return "same"
    verdict = regression_check(current, new)
    return {"first_fill": "first", "ok": "up", "regression": "down"}.get(verdict, "changed")


def plan_corrections(rows, index, active, test_id, current_by_uid, grading_type,
                     points_possible, allow_test=False):
    """Resolve and classify every row. Returns (plan, fatal) where each plan item is
    {uid, grade, comment, current, change}. Anything in `fatal` aborts the run.
    `allow_test` (operator-explicit --test-user) lifts the Test Student refusal."""
    plan, fatal, seen = [], [], set()
    for raw_key, grade, comment in rows:
        k = raw_key.lower()
        if not raw_key or k not in index:
            fatal.append(f"key {raw_key!r} matches no enrolled student")
            continue
        uid = index[k]
        if uid is None:
            fatal.append(f"key {raw_key!r} matches more than one student")
            continue
        if uid in seen:
            fatal.append(f"user {uid}: appears more than once in the CSV")
            continue
        seen.add(uid)
        if test_id is not None and uid == test_id and not allow_test:
            fatal.append(f"user {uid}: is the Test Student — refused")
            continue
        if uid not in active and not (allow_test and uid == test_id):
            fatal.append(f"user {uid}: enrollment is not active — refused")
            continue
        if uid not in current_by_uid:
            fatal.append(f"user {uid}: no submission record on this assignment")
            continue
        status, why = validate_grade_for_grading_type(grade, grading_type)
        if status in ("sentinel", "invalid", "not_graded"):
            fatal.append(f"user {uid}: grade {grade!r} refused — {why}")
            continue
        kind, val = normalize_grade(grade)
        if (grading_type or "").lower() == "points" and kind == "numeric" \
                and points_possible is not None and not (0 <= val <= points_possible):
            fatal.append(f"user {uid}: grade {grade} outside [0, {points_possible}]")
            continue
        current = comparable_current(current_by_uid[uid], grade)
        plan.append({"uid": uid, "grade": grade, "comment": comment,
                     "current": current, "change": classify_change(current, grade)})
    return plan, fatal


def needs_allow_change(plan) -> list:
    """Rows that overwrite an existing, different grade (any direction)."""
    return [p for p in plan if p["change"] in ("up", "down", "changed", "marks")]


def ledger_key(uid) -> str:
    return f"user-{uid}"


@_cr.stops_plainly
def main() -> int:
    with _out.running("grader_correct.py", _REASONS):
        return _main()


def switch_back(base, cid, headers, aid, meta, args) -> int:
    """--back-to-group-grade: one grade per group again (#953)."""
    if not gg.is_group_assignment(meta) or gg.shares_one_grade(meta):
        _out.refuse("already_set" if gg.is_group_assignment(meta) else "group_grade_not_shared")
        print("Nothing to switch: " + ("each group already shares one grade on this assignment."
              if gg.is_group_assignment(meta) else "this isn't a group assignment."))
        return 0
    _out.change("group-setting", "switch to one grade per group")
    print("  Switches the assignment back to one grade per group, for every group on it. Grades "
          "already given stay as they are; the next grade sent for any member goes to the whole group.")
    if not args.update:
        _out.preview_ready()
        print("\nPreview only — nothing written. Once the instructor approves this, run it with --update --yes.")
        return 0
    with _out.refusing("course_refused"):
        guard_enforce(base, headers, cid, mode="write", allow_override=args.allow_enrolled,
                      grading=True)
    decision = standing_push_decision(args.yes, sys.stdin.isatty())
    if decision == "needs-yes" or (decision == "prompt" and input(
            "Type 'update canvas' to confirm: ").strip().lower() != "update canvas"):
        _out.refuse("not_confirmed_by_person")
        print("Aborted — re-run with --yes once the instructor confirms the preview.")
        return 1
    _out.applying()
    _out.sending("group-setting")
    how = gg.set_individually(base, cid, headers, aid, False)
    _out.ended("group-setting", {"done": _out.DONE, "not done": _out.NOT_DONE}.get(how, _out.UNSURE),
               {"done": None, "not done": "not_in_canvas"}.get(how, "not_confirmed"))
    print({"done": "Done: each group shares one grade on this assignment again.",
           "not done": "Not done: Canvas still grades each student individually."}.get(
               how, "Unsure: check \"Assign grades to each student individually\" on the assignment in Canvas."))
    return 0 if how == "done" else 1


def _main() -> int:
    force_utf8_console()
    ap = argparse.ArgumentParser(
        description="Correct already-graded work to exact instructor-supplied values "
                    "(dry-run by default; overwriting a grade needs --allow-change).",
        # Whole flags only: grade_guardian matches them by name, so `--upd` must not
        # reach Canvas as --update without the instructor's pop-up (#493).
        allow_abbrev=False)
    ap.add_argument("--csv", help="CSV of user_id + new grade (+ optional comment)")
    ap.add_argument("--assignment-id", required=True)
    ap.add_argument("--course-id", default=None, help="defaults to $CANVAS_COURSE_ID")
    ap.add_argument("--key-column", default=None)
    ap.add_argument("--grade-column", default=None)
    ap.add_argument("--comment-column", default=None)
    ap.add_argument("--test-user", type=int, default=None,
                    help="operator-explicit: write to the course's Test Student (must be "
                         "its real id). Refuses any other row — for sandbox validation.")
    ap.add_argument("--disclosure", default=None, choices=OWN_WORDS_CHOICES,
                    help="provenance tag appended to comments (default: "
                         "$CANVAS_DISCLOSURE_DEFAULT, else 'ai'). 'instructor' = the "
                         "instructor wrote the words: no tag (#1163).")
    ap.add_argument("--allow-change", action="store_true",
                    help="permit overwriting an existing, different grade — up OR down")
    add_update_flag(ap, action="store_true", help="actually write (else dry-run)")
    ap.add_argument("--yes", action="store_true",
                    help="skip the terminal prompt once the instructor approved the preview")
    ap.add_argument("--allow-enrolled", action="store_true",
                    help="Not needed to grade a course with students (#967); overrides a can't-check refusal only on the instructor's explicit say-so.")
    ap.add_argument("--post", action="store_true",
                    help="post grades after updating Canvas if the assignment posts manually")
    ap.add_argument("--log", default=str(DEFAULT_LOG),
                    help=f"correction ledger (default {DEFAULT_LOG}; keep it gitignored)")
    ap.add_argument("--json", action="store_true",
                    help="print one JSON report for a program; the messages go to stderr")
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--whole-group", action="store_true",
                       help="one grade per group: the instructor wants the whole group corrected (#953)")
    group.add_argument("--grade-individually", action="store_true",
                       help="one grade per group: first switch the assignment to grading each student "
                            "individually, for every group on it, then correct only these students (#953)")
    group.add_argument("--back-to-group-grade", action="store_true",
                       help="switch the assignment back to one grade per group; takes no --csv (#953)")
    ap.add_argument("--version", action="version", version=f"canvas-toolbox {__version__}")
    args = ap.parse_args()
    note_old_flag()
    if bool(args.csv) == args.back_to_group_grade:
        ap.error("--back-to-group-grade takes no --csv" if args.csv else "--csv is required")
    _out.start(args.json)

    tok, env_cid, base = _env_canvas()
    cid = args.course_id or env_cid
    if not (tok and base and cid):
        _out.refuse("settings_missing")
        print("⛔ set CANVAS_API_TOKEN, CANVAS_BASE_URL, CANVAS_COURSE_ID (or --course-id).",
              file=sys.stderr)
        return 1
    headers = {"Authorization": f"Bearer {tok}"}
    aid = args.assignment_id
    disclosure_kind = resolve_disclosure_kind(args.disclosure)
    _out.about(course_id=str(cid), assignment_id=str(aid))

    rm = _cr.request("GET", f"{base}/api/v1/courses/{cid}/assignments/{aid}",
                      headers=headers, timeout=_TIMEOUT, client=requests)
    rm.raise_for_status()
    meta = rm.json() or {}
    gtype, pposs = meta.get("grading_type"), meta.get("points_possible")
    print(f"Grade correction -> assignment {aid} ({meta.get('name', '?')}; "
          f"grading_type={gtype}; points_possible={pposs}) on course {cid}")
    if args.back_to_group_grade:
        return switch_back(base, cid, headers, aid, meta, args)

    with _out.refusing("file_unusable"):
        rows, key_col, grade_col, com_col = load_correction_rows(
            args.csv, args.key_column, args.grade_column, args.comment_column)
    print(f"  read {len(rows)} row(s) from {args.csv} (key='{key_col}', "
          f"grade='{grade_col}', comment={com_col!r})")
    rubric = rubric_criteria(meta)
    cells, mark_cols = load_mark_cells(args.csv, rubric, [key_col, grade_col, com_col])
    by_rubric = bool(meta.get("use_rubric_for_grading")) and bool(rubric)
    crit_keys = {_criterion_key(c.get("description")) for c in rubric}
    for col, what, given in ((grade_col, "grade", args.grade_column),
                             (com_col, "comment", args.comment_column)):
        if by_rubric and col and not given and _criterion_key(col) in crit_keys:
            _out.refuse("file_unusable")
            print(f"⛔ The column {col!r} is named like a criterion of the rubric, so it can't "
                  f"be told apart from the {what}. Rename it, or name the {what} column with "
                  f"--{what}-column. Nothing written.", file=sys.stderr)
            return 1
    if mark_cols and not by_rubric:
        print(f"  note: {', '.join(mark_cols)} {'matches' if len(mark_cols) == 1 else 'match'} "
              "the rubric's criteria, but this "
              "assignment doesn't grade from its rubric, so only the grade changes.")
    elif mark_cols:
        print(f"  rubric marks from: {', '.join(mark_cols)}")

    if disclosure_kind == INSTRUCTOR_WROTE and any(has_tag(comment) for _key, _grade, comment in rows):
        _out.refuse("options_conflict")
        print(NOT_OWN_WORDS, file=sys.stderr)
        return 1

    index, _ = fetch_roster_index(base, cid, headers)
    active, _inactive, test_id = fetch_active_filter(base, cid, headers)
    current = {s["user_id"]: s for s in fetch_submissions(base, cid, headers, aid)}
    if args.test_user is not None:
        if test_id is None or args.test_user != test_id:
            _out.refuse("rows_refused")
            print(f"⛔ --test-user {args.test_user} is not this course's Test Student.",
                  file=sys.stderr)
            return 1
        index[str(test_id)] = test_id
    marks_by_uid, marks_fatal = {}, []
    if by_rubric:
        rows, marks_by_uid, marks_fatal = plan_rubric_marks(rows, index, current, rubric, cells)
    plan, fatal = plan_corrections(rows, index, active, test_id, current, gtype, pposs,
                                   allow_test=args.test_user is not None)
    fatal = marks_fatal + fatal
    for p in plan:
        m = marks_by_uid.get(p["uid"])
        # Marks already in Canvas count as a grade (#583): replacing them is a change,
        # even where the grade is the same or there was none.
        if m and m["changed"] and (p["change"] == "same" or (p["change"] == "first" and m["had"])):
            p["change"] = "marks"
    if args.test_user is not None:
        fatal += [f"user {p['uid']}: --test-user allows only the Test Student"
                  for p in plan if p["uid"] != test_id]

    # #953: where each group shares one grade, Canvas gives a correction to every member.
    shared = gg.shares_one_grade(meta)
    switching = shared and args.grade_individually
    reached: list[dict] = []
    group_stops: list[str] = []
    groups_on_it = 0
    if args.whole_group and not shared:
        _out.refuse("group_grade_not_shared")
        print("⛔ Each student has their own grade on this assignment, so there is no group grade "
              "to correct. Leave out --whole-group. Nothing written.", file=sys.stderr)
        return 1
    if shared and args.test_user is None:
        try:
            group_map = gg.read_groups(base, headers, meta)
        except (requests.RequestException, ValueError, KeyError):
            _out.refuse("group_not_read")
            print("⛔ Each group shares one grade on this assignment, and Canvas didn't give me the "
                  "groups, so I can't tell whom this would reach. Nothing written.", file=sys.stderr)
            return 1
        groups_on_it = len({g["group_id"] for g in group_map.values()})
        if not switching:
            reached, group_stops = gg.groups_reached(
                plan, group_map, current, _same_grade, comparable_current, args.whole_group,
                marks_by_uid, lambda fields, sub: bool(
                    marks_landed(fields, sub.get("rubric_assessment"), rubric)))
    others = {uid: g["grade"] for g in reached for uid, _now in g["others"]}
    # A groupmate's different grade is replaced too, so it needs --allow-change as well.
    replaced = {uid for g in reached for uid in g["rows"] for _uid, now in g["others"]
                if normalize_grade(now)[0] != "empty" and not _same_grade(now, g["grade"])}
    for g in reached:  # a groupmate's rubric marks count as a grade too (#583)
        sent = next((marks_by_uid[u]["fields"] for u in g["rows"] if u in marks_by_uid), None)
        for uid, _now in g["others"]:
            has = (current[uid] or {}).get("rubric_assessment")
            if sent and has and marks_landed(sent, has, rubric):
                replaced |= set(g["rows"])

    if by_rubric and args.whole_group:  # the others need the marks, not only the grade
        for g in reached:
            if g["others"] and not set(g["rows"]) & set(marks_by_uid):
                fatal.append(f"group {g['group_id']}: this assignment grades from its rubric, so give "
                             "the marks too, one column per criterion. Then the whole group gets them.")

    if switching:
        print(f"  First, the assignment switches to grading each student individually. That applies "
              f"to EVERY group on it ({groups_on_it}), not only this one. Grades already given stay "
              "as they are.")
        _out.change("group-setting", "switch to grading each student individually")
    for p in plan:
        mark = {"same": "same ", "first": "FIRST", "up": "UP   ",
                "down": "DOWN ", "changed": "CHG  ", "marks": "MARKS"}[p["change"]]
        note = "  +comment" if p["comment"] and p["change"] != "same" else ""
        print(f"  [{mark}] user {p['uid']}: {p['current'] or '—'} -> {p['grade']}{note}")
        m = marks_by_uid.get(p["uid"])
        if m and p["change"] != "same":
            print(f"      rubric marks: {m['before']} -> {m['shown']}")
        for g in reached:
            if p["uid"] == g["rows"][0]:
                print(f"      group {g['group_id']} shares one grade: this reaches all "
                      f"{len(g['members'])} members ({', '.join(map(str, g['members']))})")
                if args.whole_group:
                    for uid, now in g["others"]:
                        print(f"      also user {uid}: {now or '—'} -> {g['grade']}")
                    if p["comment"] and g["others"]:
                        print("      the comment goes only to the student in the file")
        _out.change(f"user-{p['uid']}",
                    "grade and comment" if p["comment"] else "grade",
                    before=None if p["current"] in (None, "") else _json_grade(str(p["current"])),
                    expected=_json_grade(p["grade"]),
                    reason="unchanged" if p["change"] == "same" else None)
    for g in reached if args.whole_group else []:
        for uid, now in g["others"]:
            _out.change(f"user-{uid}", "grade", before=None if now in (None, "") else _json_grade(str(now)),
                        expected=_json_grade(g["grade"]))
    if reached:
        _out.about(groups=[{"group_id": g["group_id"], "user_ids": g["members"]} for g in reached])
        for g in reached:
            for uid in g["members"]:
                _out.warn(f"user-{uid}", "group_shared_grade")
    for m in fatal:
        print(f"  ⛔ {m}", file=sys.stderr)

    writes = [p for p in plan if p["change"] != "same"]
    overwrites = [p for p in writes if p in needs_allow_change(plan) or p["uid"] in replaced]
    print(f"\n{len(writes)} to write ({len(overwrites)} overwrite an existing grade), "
          f"{len(plan) - len(writes)} unchanged, {len(fatal)} fatal.")
    if any(p["comment"] for p in writes):
        print(shown(disclosure_kind))
    # #603: where grades are held (manual posting, or unknown), name the students
    # whose submission is already posted: they see this change at once.
    posted_uids: set = set()
    if not args.post and assignment_posts_manually(base, cid, headers, aid) is not False:
        posted_uids = set(posted_ids((uid, current.get(uid))
                                     for uid in [p["uid"] for p in writes] + sorted(others)))
        note_already_posted([f"user_id={u}" for u in sorted(posted_uids)], sent=False)
        for uid in posted_uids:
            _out.warn(f"user-{uid}", "already_posted")

    if fatal:
        _out.refuse("rows_refused")
        print("⛔ Fatal problems above — nothing written. Fix the CSV/roster and re-run.",
              file=sys.stderr)
        return 1
    if group_stops:
        _out.refuse("group_shared_grade")
        print("\n⛔ On this assignment each group shares one grade, and Canvas gives a grade sent "
              "for any member to the whole group. Nothing written:", file=sys.stderr)
        for m in group_stops:
            print(f"   - {m}", file=sys.stderr)
        print("   Ask the instructor which they want:\n"
              "   - the whole group gets this grade: --whole-group (with one grade for the group)\n"
              "   - just the students in the file: --grade-individually. It switches the assignment "
              f"to grading each student individually, for every group on it ({groups_on_it}), then "
              "corrects only them.", file=sys.stderr)
        return 1
    if not args.update:
        _out.preview_ready()
        flag = "" if not overwrites else " --allow-change (it replaces grades already there)"
        print(f"\nDry run — nothing written. Once the instructor approves this, run it with --update --yes{flag}.")
        return 0
    if overwrites and not args.allow_change:
        _out.refuse("overwrite_not_allowed")
        print(f"⛔ {len(overwrites)} row(s) overwrite an existing grade or its rubric marks — "
              "nothing written. "
              "Re-run with --allow-change if the instructor approved these exact "
              "changes.", file=sys.stderr)
        return 1
    if not writes:
        _out.applying()  # nothing was refused: each row says it's unchanged
        print("Nothing to write (all values already current).")
        return 0

    with _out.refusing("course_refused"):
        guard_enforce(base, headers, cid, mode="write", allow_override=args.allow_enrolled,
                      grading=True)

    decision = standing_push_decision(args.yes, sys.stdin.isatty())
    if decision == "needs-yes":
        _out.refuse("not_confirmed_by_person")
        print(f"\nThis would correct {len(writes)} grade(s) on the LIVE course {cid}.")
        print("\nⓘ Non-interactive run. These are instructor-supplied values (not "
              "AI-drafted), so --yes IS allowed once the instructor has approved the "
              "preview above. Do NOT send them to a terminal.", file=sys.stderr)
        print("Aborted — re-run with --yes once the instructor confirms the preview.")
        return 1
    if decision == "prompt":
        print(f"\nThis corrects {len(writes)} grade(s) on the LIVE course {cid}.")
        if input("Type 'update canvas' to confirm: ").strip().lower() != "update canvas":
            _out.refuse("not_confirmed_by_person")
            print("Aborted.")
            return 1

    log = Path(args.log)
    log.parent.mkdir(parents=True, exist_ok=True)
    prior = _read_comment_ledger(log, str(aid))
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    _out.applying()
    if switching:
        _out.sending("group-setting")
        how = gg.set_individually(base, cid, headers, aid, True)
        if how != "done":
            _out.ended("group-setting", _out.NOT_DONE if how == "not done" else _out.UNSURE,
                       "setting_not_changed" if how == "not done" else "not_confirmed")
            print("⛔ " + ("Canvas still gives each group one grade" if how == "not done" else
                          "I couldn't confirm how the assignment grades groups now (check \"Assign "
                          "grades to each student individually\" on it in Canvas)")
                  + ", so no grade was sent.", file=sys.stderr)
            if how == "unsure":
                print("If it did switch, each group can share one grade again: --back-to-group-grade.",
                      file=sys.stderr)
            return 1
        _out.ended("group-setting", _out.DONE)
        _out.notice("grades_individually_now")
        print("  switched: the assignment grades each student individually now")
    pushed, failed, sent_to = 0, 0, 0
    pushed_uids: set = set()
    maybe: dict = {}  # {uid: grade} sent, but Canvas's answer was lost or was an error of its own

    def rest_of_group(uid):
        return [(g, other, now) for g in reached if uid in g["rows"] for other, now in g["others"]]

    def unsure_about(p):
        for who in [p["uid"]] + [other for _g, other, _now in rest_of_group(p["uid"])]:
            maybe[who] = p["grade"]
            _out.so_far(f"user-{who}", _out.UNSURE, "connection_dropped")
    with log.open("a", encoding="utf-8") as lg:
        for p in writes:
            sent_to += 1
            uid = p["uid"]
            key = ledger_key(uid)
            url = f"{base}/api/v1/courses/{cid}/assignments/{aid}/submissions/{uid}"
            data = {"submission[posted_grade]": p["grade"]}
            if uid in marks_by_uid:
                data.update(marks_by_uid[uid]["fields"])
            if p["comment"]:
                data["comment[text_comment]"] = append_disclosure_tag(
                    p["comment"], disclosure_kind)
            _out.sending(f"user-{uid}")
            try:
                resp = requests.put(url, headers=headers, data=data, timeout=_TIMEOUT)
            except requests.RequestException as exc:
                _cr.count(None, exc)
                print(f"  Unsure user {uid}: Canvas didn't answer ({type(exc).__name__}). Look at "
                      "it in SpeedGrader before running this again.", file=sys.stderr)
                unsure_about(p)
                failed += 1
                break
            _cr.count(resp.status_code)
            if resp.status_code >= 500:
                unsure_about(p)
            elif resp.status_code >= 400:
                _out.ended(f"user-{uid}", _out.NOT_DONE, "canvas_refused")
            if resp.status_code >= 400:
                print(f"  ⛔ user {uid}: HTTP {resp.status_code} {resp.text[:120]}",
                      file=sys.stderr)
                failed += 1
                if 400 <= resp.status_code < 500:
                    print("\n⛔ 4xx — STOP (P-003). Investigate before re-running.",
                          file=sys.stderr)
                    break
                continue
            lg.write(f"- {key}: grade correction {p['current'] or '—'} → {p['grade']} "
                     f"({p['change']}) on assignment {aid} at {stamp}\n")
            print(f"  corrected user {uid}: {p['current'] or '—'} -> {p['grade']}")
            if uid in marks_by_uid:
                m = marks_by_uid[uid]
                lg.write(f"- {key}: rubric marks {m['before']} → {m['shown']} on assignment "
                         f"{aid} at {stamp}\n")
            _out.so_far(f"user-{uid}", _out.UNSURE, "not_confirmed")
            for g, other, now in rest_of_group(uid):
                lg.write(f"- {ledger_key(other)}: grade correction {now or '—'} → {p['grade']} "
                         f"(with group {g['group_id']}) on assignment {aid} at {stamp}\n")
                _out.so_far(f"user-{other}", _out.UNSURE, "not_confirmed")
            pushed += 1
            pushed_uids.add(uid)
            if not p["comment"]:
                continue
            try:
                sub_after = resp.json() or {}
                sc = sub_after.get("submission_comments") or []
                new_id = (sc[-1] if sc else {}).get("id")
            except (ValueError, TypeError, AttributeError):
                sub_after, new_id = {}, None
            if new_id is None:
                continue
            lg.write(f"- {key}: comment {new_id} updated on assignment {aid}\n")
            # Supersede: delete this tool's earlier correction comment(s) for the same
            # student only after the new one landed, so a failed post never leaves
            # the student with nothing.
            # Only one on the same attempt (#654): Canvas's answer carries the
            # submission's comments, so a correction note on an earlier attempt is kept.
            earlier_notes = [c for c in comments_to_supersede(prior, {key}) if c[1] != new_id]
            replace, kept = split_by_attempt(earlier_notes, {key: uid}, {int(uid): sub_after})
            for _k, k_id, earlier in kept:
                print(f"    kept the correction note {k_id}: "
                      + ("it's on an earlier attempt" if earlier else "I couldn't tell its attempt"))
            for s_key, s_id in replace:
                try:
                    d = requests.delete(f"{url}/comments/{s_id}", headers=headers,
                                        timeout=_TIMEOUT)
                except requests.RequestException:
                    print(f"    Unsure: the earlier correction comment {s_id} may still be there. "
                          "Look at it in SpeedGrader.", file=sys.stderr)
                    continue
                if d.status_code < 400 or d.status_code == 404:
                    lg.write(f"- {key}: comment {s_id} retracted from assignment {aid} "
                             "(superseded by correction)\n")
                    print(f"    superseded prior correction comment {s_id}")
                else:
                    print(f"    (supersede note: comment {s_id} not deleted — "
                          f"{d.status_code})", file=sys.stderr)
    left = [str(p["uid"]) for p in writes[sent_to:]]
    if left:
        print(f"Not tried: user {', '.join(left)}.", file=sys.stderr)
    print(f"\nCorrected {pushed}, failed {failed}. Ledger: {log}")
    got = {uid for g in reached if pushed_uids & set(g["rows"]) for uid, _now in g["others"]}
    note_already_posted([f"user_id={u}" for u in sorted((pushed_uids | got) & posted_uids)], sent=True)

    # Genchi Gembutsu: re-read from Canvas and confirm each value landed.
    try:
        after = {s["user_id"]: s for s in fetch_submissions(base, cid, headers, aid)}
        for wait in (3, 7) if got else ():  # Canvas can finish the rest of a group later
            if all(uid in after and landed(after[uid], others[uid]) for uid in got):
                break
            time.sleep(wait)
            after = {s["user_id"]: s for s in fetch_submissions(base, cid, headers, aid)}
    except requests.RequestException:
        print("Unsure: the grades couldn't be read back from Canvas. Check them in the Gradebook.",
              file=sys.stderr)
        if switching:
            print(_BACK_HINT)
        return 1
    bad = not_landed(after, writes, pushed_uids)
    for uid in sorted(pushed_uids & set(marks_by_uid)):
        if uid not in after:
            print(f"  Unsure user {uid}: the grade went in, but the rubric marks couldn't be "
                  "read back from Canvas.")
            bad = sorted(set(bad) | {uid})
            continue
        off = marks_landed(marks_by_uid[uid]["fields"],
                           (after.get(uid) or {}).get("rubric_assessment"), rubric)
        if off:
            print(f"  Not done user {uid}: the grade went in, but the rubric marks in Canvas "
                  f"aren't the ones sent: {'; '.join(off)}.")
            bad = sorted(set(bad) | {uid})
    print(f"Verified {len(pushed_uids) - len(bad)}/{pushed} against Canvas"
          + (f"; MISMATCH for user(s) {bad}" if bad else "."))
    missed = [u for u in sorted(got) if u not in after or not landed(after[u], others[u])]
    for g in reached:  # a group's marks are the ones sent for its member
        sent = next((marks_by_uid[u] for u in g["rows"] if u in marks_by_uid), None)
        missed += [u for u, _now in g["others"] if sent and u in got and u not in missed
                   and marks_landed(sent["fields"], after[u].get("rubric_assessment"), rubric)]
    if got:
        print(f"The rest of the group: {len(got) - len(missed)} of {len(got)} have the grade in Canvas"
              + (f"; not user(s) {missed}. Check them in SpeedGrader." if missed else "."))
    for uid in sorted(pushed_uids | got):
        wrong = uid in bad or uid in missed
        _out.ended(f"user-{uid}", _out.UNSURE if wrong else _out.DONE, "grade_differs" if wrong else None)
    maybe = {u: g for u, g in maybe.items() if u not in pushed_uids | got}
    there = [u for u in sorted(maybe) if u in after and landed(after[u], maybe[u])]
    if maybe:
        print(f"Canvas's answer was lost for user(s) {sorted(maybe)}. Read back: "
              + (f"{there} have the new grade" if there else "none has the new grade")
              + ". Check them in SpeedGrader before running this again.")
    if shared and args.test_user is None:
        moved = [u for u in sorted(after) if u in current and u not in pushed_uids | got | set(maybe)
                 and not all(_same_grade(current[u].get(k), after[u].get(k)) for k in ("grade", "score"))]
        if moved:
            _out.notice("other_grades_changed")
            print(f"⚠️  The grade of user(s) {moved} changed too, and wasn't being corrected. Check "
                  "them in the Gradebook.")
        else:
            print("No other grade on this assignment changed.")
        bad = sorted(set(bad) | set(missed) | set(moved))
    if switching:
        print(_BACK_HINT)
        print("Before grading this assignment again from the grading folder, bring its submissions in "
              "again from Canvas.")

    checked = post_after_update(base, cid, headers, aid) if (args.post and pushed) else True

    return 1 if (failed or bad or not checked) else 0


if __name__ == "__main__":
    sys.exit(main())

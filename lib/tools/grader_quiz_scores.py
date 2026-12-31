#!/usr/bin/env python3
"""Score single questions on a Classic Quiz from a CSV (#942).

For scores the instructor decided question by question, so the quiz's breakdown and its
total agree. (grader_correct.py would set a total the questions don't add up to.) Nothing
is inferred: each score is the instructor's own.

THE CSV
  user_id, then one column per question: its number as that student sees it in SpeedGrader
  (1, Q1 or "Question 1"), or its Canvas question id. A blank cell leaves the question as it
  is. A score is from 0 to the question's points, in any step (0.25, 1.5).
    user_id,Q1,Q2,Q4
    900001,0.75,,1
  Questions drawn from a bank differ per student: "Q2" is each student's own second one.

It scores the latest attempt. The preview shows old -> new for each question and the total,
by user_id. Every row is checked first: any that can't be used stops the whole run.

LEFT ALONE, and said why
  - The grade in Canvas isn't the quiz's own score, or it has fudge points: scoring a
    question would replace a grade someone gave.
  - The student is taking the quiz now, or Canvas's saved versions of the attempts don't
    line up (a regrade adds one), so it can't be sure which attempt it would score.

After sending, each question and the grade are read back from Canvas. Run it again after a
dropped connection: a score already there isn't sent again. Each score sent is logged in
grading/.grade_corrections.md, old and new.

USAGE
  uv run python lib/tools/grader_quiz_scores.py --assignment-id 101 --csv scores.csv
  uv run python lib/tools/grader_quiz_scores.py --assignment-id 101 --csv scores.csv --update --yes
"""
from __future__ import annotations

import argparse
import csv
import re
import sys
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
from _update_flag import add_update_flag, note_old_flag
from canvas_course_guard import enforce as guard_enforce
from grader_correct import DEFAULT_LOG
from grader_push import _env_canvas, fetch_active_filter, note_already_posted
from grader_quiz_clear_pending import (_get_all, _get_all_quiz_submissions, _same_grade,
                                       attempt_version, resolve_quiz_id)
from grader_standing import standing_push_decision

try:
    from __toolbox_version__ import __version__
except ImportError:
    __version__ = "0.0.0+unknown"

_QUESTION = re.compile(r"(?:q|question)?\s*#?\s*(\d+)", re.I)


class Problem(Exception):
    """A row, or the file, that can't be used."""


def read_rows(path: str) -> tuple[list[int], dict[int, dict[int, float]]]:
    """(the question columns, {user_id: {column: score}})."""
    try:
        with open(path, newline="", encoding="utf-8-sig") as f:
            table = [row for row in csv.reader(f) if any(c.strip() for c in row)]
    except (OSError, ValueError) as e:
        raise Problem(f"The file couldn't be read ({type(e).__name__}).") from None
    if len(table) < 2 or table[0][0].strip().lower() != "user_id":
        raise Problem("The file needs a first column named user_id, a column per question, and "
                      "at least one student.")
    columns = []
    for name in table[0][1:]:
        m = _QUESTION.fullmatch(name.strip())
        if not m:
            raise Problem(f"The column {name!r} isn't a question number (like Q2) or a question id.")
        columns.append(int(m[1]))
    if not columns or len(set(columns)) < len(columns):
        raise Problem("Each question needs one column of its own.")
    rows: dict[int, dict[int, float]] = {}
    for n, row in enumerate(table[1:], 2):
        uid = row[0].strip()
        if not uid.isdigit():
            raise Problem(f"Line {n}: the first cell isn't a user_id.")
        if int(uid) in rows:
            raise Problem(f"user {uid}: appears more than once in the file.")
        if len(row) > len(columns) + 1:
            raise Problem(f"Line {n} has more cells than there are columns.")
        scores = {}
        for col, cell in zip(columns, row[1:]):
            if not cell.strip():
                continue
            if not re.fullmatch(r"\d+(\.\d+)?|\.\d+", cell.strip()):
                raise Problem(f"user {uid}, question {col}: {cell.strip()!r} isn't a score of 0 or more.")
            scores[col] = float(cell)
        rows[int(uid)] = scores
    return columns, rows


def find_question(column: int, drawn: list[dict]) -> dict | None:
    """The student's own question for a column: its number in their quiz, else its id.
    For one attempt, Canvas's position is the number the student saw, even after a reorder
    (unlike the quiz's own list, L58). A text-only item repeats the number before it."""
    by_number = [q for q in drawn if q.get("position") == column
                 and q.get("question_type") != "text_only_question"]
    by_id = [q for q in drawn if q.get("id") == column]
    found = by_number or by_id
    return found[0] if len(found) == 1 else None


def plan_student(scores: dict[int, float], drawn: list[dict], answers: list[dict]) -> list[dict]:
    """What changes for one student: {id, name, old, new} for each question whose score
    differs, or that still waits for one."""
    held = {a.get("question_id"): a for a in answers}
    out = []
    for column, new in scores.items():
        q = find_question(column, drawn)
        if q is None or q["id"] not in held:
            raise Problem(f"has no question {column} on this quiz")
        most = float(q.get("points_possible") or 0)
        if new > most:
            raise Problem(f"question {column}: {new:g} is more than its {most:g} point(s)")
        now = held[q["id"]]
        waiting = now.get("correct") == "undefined"
        old = float(now.get("points") or 0)
        if waiting or not _same_grade(old, new):
            out.append({"id": q["id"], "name": q.get("question_name") or f"question {column}",
                        "old": None if waiting else old, "new": new})
    if len({c["id"] for c in out}) < len(out):
        raise Problem("two columns name the same question")
    return out


def _latest(history: list[dict], attempt) -> dict:
    return next((h for h in history if h.get("attempt") == attempt), {})


def _shown(change: dict) -> str:
    old = "waiting" if change["old"] is None else f"{change['old']:g}"
    return f"{change['name']}: {old} -> {change['new']:g}"


class Quiz:
    """The quiz in Canvas, and one student's part of it."""

    def __init__(self, base, cid, headers, qid, aid):
        self.course = f"{base}/api/v1/courses/{cid}"
        self.base, self.cid, self.headers, self.qid, self.aid = base, cid, headers, qid, aid

    def submission(self, uid: int, answer=_cr.request) -> dict:
        kw = {"client": requests} if answer is _cr.request else {}
        r = answer("GET", f"{self.course}/assignments/{self.aid}/submissions/{uid}",
                   headers=self.headers, params={"include[]": "submission_history"}, timeout=30, **kw)
        if answer is _cr.request:
            r.raise_for_status()
        return (r.json() or {}) if r.status_code < 400 else {}

    def drawn(self, quiz_sub: dict) -> list[dict]:
        return _get_all(f"{self.course}/quizzes/{self.qid}/questions", self.headers,
                        {"quiz_submission_id": quiz_sub["id"],
                         "quiz_submission_attempt": quiz_sub["attempt"]})


def why_left_alone(quiz_sub: dict, sub: dict, version) -> str:
    if quiz_sub.get("workflow_state") not in ("complete", "pending_review"):
        return "they haven't finished their latest attempt"
    if version is None:
        return ("Canvas's saved versions of the attempts don't line up one to one, so I can't be "
                "sure which attempt I would score")
    entered = sub.get("entered_score") if sub.get("entered_score") is not None else sub.get("score")
    if float(quiz_sub.get("fudge_points") or 0) or not _same_grade(
            quiz_sub.get("kept_score", quiz_sub.get("score")), entered):
        return ("the grade in Canvas isn't the quiz's own score, and scoring a question would "
                "replace it")
    return ""


def send(quiz: Quiz, uid: int, quiz_sub: dict, version: int | None, changes: list[dict], log) -> str:
    """Send one student's scores and read them back: "Done", "Not done" or "Unsure", with why."""
    r = _cr.answer("PUT", f"{quiz.course}/quizzes/{quiz.qid}/submissions/{quiz_sub['id']}",
                   headers=quiz.headers, timeout=30, json={"quiz_submissions": [
                       {"attempt": version,
                        "questions": {str(c["id"]): {"score": c["new"]} for c in changes}}]})
    lost = r.status_code >= 400
    if lost and _cr.outcome(r) != "Unsure":
        return f"{_cr.outcome(r)} ({_cr.said(r)})"
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    for c in changes:
        log.write(f"- user-{uid}: quiz {quiz.qid} attempt {quiz_sub['attempt']}, {_shown(c)} "
                  f"(question {c['id']}) at {stamp}"
                  + (", Canvas's answer was lost: check it in SpeedGrader" if lost else "") + "\n")
    log.flush()
    after = quiz.submission(uid, _cr.answer)
    held = {a.get("question_id"): a for a in
            _latest(after.get("submission_history") or [], quiz_sub["attempt"]).get("submission_data") or []}
    if not held:
        return "Unsure (Canvas couldn't be read back): look at it in SpeedGrader"
    missing = [c["name"] for c in changes if held.get(c["id"], {}).get("correct") == "undefined"
               or not _same_grade(held.get(c["id"], {}).get("points"), c["new"])]
    if missing:
        return ("Unsure (" if lost else "Not done (") + (
            f"{', '.join(missing)} doesn't have the new score): look at it in SpeedGrader")
    return f"Done (the grade is now {after.get('grade')})"


@_cr.stops_plainly
def main() -> int:
    force_utf8_console()
    ap = argparse.ArgumentParser(
        description="Score single questions on a Classic Quiz from a CSV (a preview unless "
                    "--update).", allow_abbrev=False)
    which = ap.add_mutually_exclusive_group(required=True)
    which.add_argument("--assignment-id", help="the quiz's assignment id")
    which.add_argument("--quiz-id", help="the Classic Quiz's own id")
    ap.add_argument("--csv", required=True, help="user_id, then a column per question")
    ap.add_argument("--course-id", default=None, help="defaults to $CANVAS_COURSE_ID")
    add_update_flag(ap, action="store_true", help="send the scores to Canvas (else a preview)")
    ap.add_argument("--yes", action="store_true",
                    help="skip the terminal prompt once the instructor approved the preview")
    ap.add_argument("--allow-enrolled", action="store_true",
                    help="Not needed to grade a course with students; overrides a can't-check "
                         "refusal only on the instructor's explicit say-so.")
    ap.add_argument("--log", default=str(DEFAULT_LOG), help=f"where scores are logged (default {DEFAULT_LOG})")
    ap.add_argument("--version", action="version", version=f"canvas-toolbox {__version__}")
    args = ap.parse_args()
    note_old_flag()

    tok, env_cid, base = _env_canvas()
    cid = args.course_id or env_cid
    if not (tok and base and cid):
        print("⛔ set CANVAS_API_TOKEN, CANVAS_BASE_URL, CANVAS_COURSE_ID (or --course-id).",
              file=sys.stderr)
        return 1
    try:
        _columns, rows = read_rows(args.csv)
    except Problem as p:
        print(f"⛔ {p} Nothing was changed.", file=sys.stderr)
        return 1
    headers = {"Authorization": f"Bearer {tok}"}
    kind, qid = resolve_quiz_id(base, cid, headers, args.assignment_id, args.quiz_id)
    if kind is None:
        return 1
    if kind == "new":
        print("⛔ That's a New Quiz, and Canvas gives no way to score one of its questions from "
              "outside. Score it in SpeedGrader. Nothing was changed.", file=sys.stderr)
        return 1
    r = _cr.request("GET", f"{base}/api/v1/courses/{cid}/quizzes/{qid}", headers=headers, timeout=30,
                    client=requests)
    r.raise_for_status()
    info = r.json() or {}
    if not info.get("assignment_id"):
        print("⛔ That quiz has no grade (a practice quiz or a survey). Nothing was changed.",
              file=sys.stderr)
        return 1
    quiz = Quiz(base, cid, headers, qid, info["assignment_id"])
    active, _inactive, test_id = fetch_active_filter(base, cid, headers)
    by_user = {s.get("user_id"): s for s in _get_all_quiz_submissions(base, cid, qid, headers)}

    print(f"{info.get('title')} (quiz {qid}), course {cid}")
    ready, posted, problems, held = [], [], [], 0
    for uid, scores in rows.items():
        if uid == test_id or uid not in active:
            problems.append(f"user {uid}: is " + ("the Test Student" if uid == test_id else
                                                  "not an active student in this course"))
            continue
        if not scores:
            print(f"  user {uid}: no scores in the file, left alone")
            continue
        quiz_sub = by_user.get(uid)
        if not quiz_sub:
            problems.append(f"user {uid}: hasn't taken this quiz")
            continue
        sub = quiz.submission(uid)
        history = sub.get("submission_history") or []
        version = attempt_version(history, quiz_sub.get("attempt"))
        if why := why_left_alone(quiz_sub, sub, version):
            print(f"  user {uid}: left alone, because {why}. Score it in SpeedGrader.")
            held += 1
            continue
        answers = _latest(history, quiz_sub["attempt"]).get("submission_data") or []
        try:
            changes = plan_student(scores, quiz.drawn(quiz_sub), answers)
        except Problem as p:
            problems.append(f"user {uid}: {p}")
            continue
        if not changes:
            print(f"  user {uid}: already has these scores")
            continue
        old = sum(float(a.get("points") or 0) for a in answers)
        new = old + sum(c["new"] - (c["old"] or 0) for c in changes)
        print(f"  user {uid}, attempt {quiz_sub['attempt']}: {'; '.join(map(_shown, changes))}. "
              f"Attempt total {old:g} -> {new:g}")
        ready.append((uid, quiz_sub, version, changes))
        if sub.get("posted_at"):
            posted.append(f"user_id={uid}")
    if problems:
        print("\n⛔ These can't be used, so nothing was changed for anyone:", file=sys.stderr)
        for line in problems:
            print(f"   - {line}", file=sys.stderr)
        return 1
    if ready and info.get("scoring_policy") in ("keep_highest", "keep_average") \
            and any(s["attempt"] != 1 for _u, s, _v, _c in ready):
        print("  This quiz keeps the "
              + ("highest" if info["scoring_policy"] == "keep_highest" else "average")
              + " of several attempts, so a grade can differ from the attempt's total.")
    if not ready:
        print("\nNothing to change.")
        return 0
    note_already_posted(posted, sent=False)
    if not args.update:
        print(f"\nPreview: nothing was changed. Once the instructor approves the scores for {len(ready)} "
              "student(s), run it with --update --yes.")
        return 0
    guard_enforce(base, headers, cid, mode="write", allow_override=args.allow_enrolled, grading=True)
    decision = standing_push_decision(args.yes, sys.stdin.isatty())
    if decision == "needs-yes":
        print("Nothing was changed. These are the instructor's own scores, so run it again with "
              "--yes once they approve the preview above.", file=sys.stderr)
        return 1
    if decision == "prompt" and input("Type 'update canvas' to confirm: ").strip().lower() != "update canvas":
        print("Nothing was changed.")
        return 1

    log_path = Path(args.log)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    print()
    results = []
    with log_path.open("a", encoding="utf-8") as log:
        for i, (uid, quiz_sub, version, changes) in enumerate(ready):
            result = send(quiz, uid, quiz_sub, version, changes, log)
            results.append(result.split(" (")[0])
            print(f"  user {uid}: {result}", file=sys.stdout if results[-1] == "Done" else sys.stderr)
            if results[-1] != "Done" and ready[i + 1:]:
                results += ["Not tried"] * len(ready[i + 1:])
                print(f"  Not tried: user {', '.join(str(u) for u, *_ in ready[i + 1:])}. Run it again "
                      "once you've looked at the one above.", file=sys.stderr)
                break
    count = ", ".join(f"{results.count(k)} {k.lower()}" for k in ("Done", "Not done", "Unsure", "Not tried")
                      if k in results)
    print(f"\n{count}" + (f", {held} left alone" if held else "") + f". Logged in {log_path}.")
    return 0 if set(results) == {"Done"} else 1


if __name__ == "__main__":
    raise SystemExit(main())

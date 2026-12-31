#!/usr/bin/env python3
"""grader_quiz_clear_pending.py — clear the "needs grading" flag on auto-scored
quizzes (Classic or New) stuck on a ZERO-POINT manual-review question, or (opt-in,
#930) on a named student's BLANK answers.

THE PROBLEM
  A classic quiz with an essay / file-upload question auto-scores on submission
  (workflow_state 'graded', graded_at set), but Canvas still lists it in the
  instructor's To-Do because the manual question is 'pending_review'. When that
  question is worth 0 points there is nothing to actually grade — the instructor
  just needs the flag cleared. grader_push can't help (regrade_gate correctly
  refuses an already-graded submission; this isn't a grade push), and
  grader_audit_workflow deliberately won't touch a moderation queue.

WHAT IT DOES
  Finds classic-quiz submissions in 'pending_review' and posts a score of 0 to the
  ZERO-POINT manual questions holding them there — which marks them graded and clears
  the To-Do. Dry-run by default; --apply to write; a course with students is
  expected (#967).

SAFETY — Classic Quizzes, the 0-point path: it can NEVER change a grade
  It only ever touches a question whose points_possible == 0. Posting 0 to a 0-point
  question cannot alter a student's score; it only clears the needs-grading flag.
  Any question worth > 0 points is real grading and belongs in the review -> push
  flow, not here — this tool refuses to touch it.

NEW QUIZZES (#427) — it holds any grade that would change
  Canvas has no API that scores one New Quiz question. So for a New Quiz it sends
  each waiting submission's own score to the assignment again, which marks it
  graded and clears the To-Do. It does this only when EVERY hand-graded question
  (essay, file upload) in the quiz is worth 0 points, so that score is already
  final. It sends entered_score (the score before any late deduction): Canvas
  applies the late policy again to whatever grade it is sent, so sending the final
  score would take the deduction twice (lesson L43). Canvas applies the CURRENT late
  policy, and it doesn't apply a changed policy to a submission that is waiting,
  so this write CAN change a grade. Before writing, the tool works out the grade
  Canvas would give and leaves a student unchanged when it differs from their grade
  now. It checks the grade Canvas returns for each write and reports any change.
  A quiz that draws from a question bank is refused (the tool can't see whether a
  bank's essay is worth points), and so is a quiz whose grade displays as anything
  but points or percentage. The New Quiz's own grading view still shows the
  0-point essay as not graded; only the Canvas To-Do and gradebook are cleared.

BLANK ANSWERS (#930) — Classic Quizzes, named students only, opt-in
  --blank-answers-zero --user-id N scores 0 each hand-graded question still waiting
  in student N's latest attempt, but only when every one of them is blank: no text
  once tags and spaces are removed, no file, no picture or link. A blank answer
  earns nothing, so its score is 0 whatever the question is worth, and the quiz's
  score can't change. If any waiting answer has anything in it, the whole attempt
  is refused, naming the question: that's grading, in SpeedGrader. Also refused:
  the grade in Canvas isn't the quiz's own score (an instructor's grade would be
  replaced by the quiz's score), and a student whose attempts don't line up one to
  one with Canvas's saved versions of them (see attempt_version). After writing it
  reads the grade back and reports any change. The answers are never printed.
"""
from __future__ import annotations

import argparse
import html
from _write_flag import add_write_flag  # #585: flags that change Canvas
import re
from decimal import ROUND_HALF_UP, Decimal
import sys
from typing import Any

try:
    from _env_loader import force_utf8_console, load_env
    load_env()
except ImportError:
    def force_utf8_console() -> None:
        pass

import requests
import _canvas_retry as _cr  # a dropped connection never ends a run partway (#445)

try:
    from __toolbox_version__ import __version__
except ImportError:
    __version__ = "0.0.0+unknown"

from canvas_course_guard import enforce as guard_enforce

from grader_push import _env_canvas
from _quiz_kind import classify_assignment_shape

_TIMEOUT = 30
# Classic-quiz question types that require MANUAL grading (auto-gradable types never
# cause pending_review). A 0-point one of these is the target.
_MANUAL_TYPES = {"essay_question", "file_upload_question"}


def zero_point_manual_qids(questions: list[dict]) -> list[int]:
    """Question ids that are manual-review AND worth 0 points — the ONLY questions
    this tool may post a score to. A manual question worth > 0 is real grading and is
    intentionally excluded (the safety invariant lives here)."""
    out = []
    for q in questions:
        try:
            pts = float(q.get("points_possible") or 0)
        except (TypeError, ValueError):
            pts = 0.0
        if q.get("question_type") in _MANUAL_TYPES and pts == 0.0 and q.get("id") is not None:
            out.append(int(q["id"]))
    return out


# New Quiz item types a person grades by hand; only these leave a submission
# waiting.
_NQ_MANUAL_SLUGS = {"essay", "file-upload"}
_NQ_PLAIN_ENTRIES = {"Item", "Stimulus"}
_NQ_GRADING_TYPES = {"points", "percent"}


def _pts(value) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def new_quiz_blocker(items: list[dict]) -> str | None:
    """Why a New Quiz's waiting submissions can't be cleared safely, or None when every
    hand-graded question is worth 0 points (so each submission's score is final).
    The safety invariant for New Quizzes lives here."""
    manual = []
    for i in items:
        entry_type = i.get("entry_type")
        if entry_type not in _NQ_PLAIN_ENTRIES:
            return (f"it draws questions from a question bank ({entry_type}), so the "
                    "tool can't tell whether a hand-graded one is worth points")
        if entry_type == "Item" and (i.get("entry") or {}).get("interaction_type_slug") in _NQ_MANUAL_SLUGS:
            manual.append(i)
    if not manual:
        return ("it has no hand-graded (essay or file upload) question, so what's "
                "waiting here isn't from a 0-point one")
    worth_points = [i for i in manual if _pts(i.get("points_possible")) != 0]
    if worth_points:
        return (f"{len(worth_points)} hand-graded question(s) are worth points; that's "
                "real grading, in SpeedGrader")
    return None


def resend_value(submission: dict):
    """The score to send again: entered_score, the score before any late deduction.
    Canvas applies the late policy to whatever grade it is sent, so sending `score`
    would deduct twice (lesson L43). None when there's no score to send."""
    entered = submission.get("entered_score")
    return None if entered is None else entered


_DEDUCTIBLE_TYPES = {"points", "percent", "letter_grade", "gpa_scale"}
_INTERVAL_SECONDS = {"hour": 3600.0, "day": 86400.0}


def regraded_score(submission: dict, policy: dict | None, possible, grading_type):
    """The score Canvas gives a submission when its entered_score is sent again,
    under the course's CURRENT late policy (Canvas's LatePolicy#points_deducted and
    Submission#score_late_or_none). Canvas doesn't re-apply a changed late policy
    to a submission that is waiting, so this can differ from the score it has now;
    when it does, sending it again would change the grade. None when it can't be worked
    out (no score, or the late policy couldn't be read for a late submission)."""
    entered = submission.get("entered_score")
    if entered is None:
        return None
    entered = float(entered)
    late_for = _pts(submission.get("seconds_late"))
    if not submission.get("late") or late_for <= 0:
        return entered
    if policy is None:
        return None
    possible = _pts(possible)
    interval = _INTERVAL_SECONDS.get(policy.get("late_submission_interval"))
    if (not policy.get("late_submission_deduction_enabled") or possible <= 0
            or grading_type not in _DEDUCTIBLE_TYPES):
        return entered
    if not interval:
        return None
    intervals = -(-late_for // interval)  # ceiling
    minimum = (_pts(policy.get("late_submission_minimum_percent"))
               if policy.get("late_submission_minimum_percent_enabled") else 0.0)
    max_deduct = max(entered * 100.0 / possible - minimum, 0.0)
    pct = min(_pts(policy.get("late_submission_deduction")) * intervals, max_deduct)
    deducted = _cents(possible * pct / 100)
    return min(0.0, entered) if deducted > entered else _cents(entered - deducted)


def _cents(value) -> float:
    """Round to 2 places, halves away from zero, as Canvas (Ruby) does."""
    return float(Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def _same_grade(a, b) -> bool:
    return _cents(_pts(a)) == _cents(_pts(b))


_HAS_CONTENT = re.compile(r"<\s*(img|iframe|video|audio|object|embed|a|math)\b", re.I)


def answer_is_blank(answer: dict) -> bool:
    """True only when a quiz answer holds nothing: no file, no picture, link or media,
    and no text once tags, entities and spaces are removed. Anything else counts as
    answered (#930)."""
    if answer.get("attachment_ids"):
        return False
    text = answer.get("text") or ""
    if not isinstance(text, str) or _HAS_CONTENT.search(text):
        return False
    plain = html.unescape(re.sub(r"<[^>]*>", " ", text))
    return not plain.replace("\xa0", " ").strip()


def blank_answer_plan(attempt_answers: list[dict]) -> tuple[list[int], list[int]]:
    """(blank, answered): the question ids of an attempt's answers still waiting for
    a hand score ("correct" is "undefined" in Canvas), split by whether they're
    blank. Only when `answered` is empty may the blank ones be scored 0."""
    blank: list[int] = []
    answered: list[int] = []
    for a in attempt_answers:
        if a.get("correct") != "undefined" or a.get("question_id") is None:
            continue
        (blank if answer_is_blank(a) else answered).append(int(a["question_id"]))
    return blank, answered


def attempt_version(history: list, attempt) -> int | None:
    """The number to send as `attempt` when scoring `attempt`, or None when unsure.

    Canvas's quiz-scoring API looks the attempt up by its saved VERSION number, not
    its attempt number (QuizSubmissionService#update_scores: versions.get(attempt)).
    The two agree only while each attempt has exactly one version; a regrade or an
    end-date fix adds another, and then sending the attempt number would score a
    different attempt. So: every version in `submission_history` (one entry per
    version) must be a distinct attempt numbered 1..N, and `attempt` must be N, the
    latest (#930)."""
    if not history or any(not isinstance(h, dict) for h in history):
        return None
    attempts = [h.get("attempt") for h in history]
    n = len(history)
    if sorted(a for a in attempts if isinstance(a, int)) != list(range(1, n + 1)):
        return None
    return n if attempt == n else None


def pending_submissions(submissions: list[dict]) -> list[dict]:
    """Quiz submissions awaiting manual review (the ones cluttering the To-Do)."""
    return [s for s in submissions
            if (s.get("workflow_state") or "").lower() == "pending_review"]


def _get(base, cid, headers, path, key=None):
    r = _cr.request("GET", f"{base}/api/v1/courses/{cid}{path}", headers=headers,
                     params={"per_page": 100}, timeout=_TIMEOUT, client=requests)
    r.raise_for_status()
    data = r.json()
    return (data or {}).get(key, []) if key else (data or [])


def _get_all_quiz_submissions(base, cid, qid, headers):
    """Every page of a quiz's submissions (the list sits under "quiz_submissions")."""
    url, params, out = (f"{base}/api/v1/courses/{cid}/quizzes/{qid}/submissions",
                        {"per_page": 100}, [])
    while url:
        r = _cr.request("GET", url, headers=headers, params=params, timeout=_TIMEOUT, client=requests)
        r.raise_for_status()
        out.extend((r.json() or {}).get("quiz_submissions") or [])
        m = re.search(r'<([^>]+)>;\s*rel="next"', r.headers.get("Link", ""))
        url, params = (m.group(1) if m else None), None
    return out


def _get_all(url, headers, params=None):
    """Every page of a list, following Canvas's Link header."""
    out, params = [], dict(params or {}, per_page=100)
    while url:
        r = _cr.request("GET", url, headers=headers, params=params, timeout=_TIMEOUT, client=requests)
        r.raise_for_status()
        out.extend(r.json() or [])
        m = re.search(r'<([^>]+)>;\s*rel="next"', r.headers.get("Link", ""))
        url, params = (m.group(1) if m else None), None
    return out


def resolve_quiz_id(base, cid, headers, assignment_id, quiz_id):
    """(kind, id): ("classic", quiz id), ("new", assignment dict) or (None, None)."""
    if quiz_id:
        return "classic", int(quiz_id)
    a = _cr.request("GET", f"{base}/api/v1/courses/{cid}/assignments/{assignment_id}",
                     headers=headers, params={"override_assignment_dates": "false"},
                     timeout=_TIMEOUT, client=requests)
    a.raise_for_status()
    assignment = a.json() or {}
    if assignment.get("quiz_id"):
        return "classic", int(assignment["quiz_id"])
    kind, _ = classify_assignment_shape(assignment)
    if kind == "new_quiz":
        return "new", assignment
    print(f"⛔ assignment {assignment_id} isn't a quiz (Classic or New). Nothing was changed.",
          file=sys.stderr)
    return None, None


def clear_new_quiz(base, cid, headers, assignment, apply, allow_enrolled) -> int:
    """New Quiz path (#427): send each waiting submission's own score again."""
    aid = assignment["id"]
    items = _cr.request("GET", f"{base}/api/quiz/v1/courses/{cid}/quizzes/{aid}/items",
                         headers=headers, timeout=_TIMEOUT, client=requests)
    items.raise_for_status()
    why = new_quiz_blocker(items.json() or [])
    if not why and assignment.get("grading_type") not in _NQ_GRADING_TYPES:
        why = (f"its grade displays as {assignment.get('grading_type')!r}; the tool only "
               "clears quizzes whose grade displays as points or percentage")
    if why:
        print(f"New Quiz {aid}: not cleared, because {why}. Nothing was changed.")
        return 0

    subs = _get_all(f"{base}/api/v1/courses/{cid}/assignments/{aid}/submissions", headers)
    pending = pending_submissions(subs)
    policy = None
    if any(sub.get("late") for sub in pending):
        try:
            lp = _cr.request("GET", f"{base}/api/v1/courses/{cid}/late_policy", headers=headers,
                              timeout=_TIMEOUT, client=requests)
            # 404: the course never had a late policy, so Canvas takes nothing off.
            policy = ((lp.json() or {}).get("late_policy") if lp.status_code == 200
                      else {} if lp.status_code == 404 else None)
        except requests.RequestException:
            policy = None
    print(f"New Quiz {aid}: every hand-graded question is worth 0 points; "
          f"{len(pending)} submission(s) waiting.")
    if not pending:
        print("Nothing waiting — To-Do is clear.")
        return 0
    ready, held, unread = [], [], False
    for s in pending:
        after = regraded_score(s, policy, assignment.get("points_possible"),
                               assignment.get("grading_type"))
        if after is None or not _same_grade(after, s.get("score")):
            held.append(s)
            unread = unread or (after is None and s.get("entered_score") is not None)
            why = ("there's no score to send again" if s.get("entered_score") is None else
                   "the course's late policy couldn't be read" if after is None else
                   f"the course's late policy would now make the grade {after:g}, not "
                   f"{_pts(s.get('score')):g} (the policy may have changed after this "
                   f"quiz was scored). Clear it in SpeedGrader instead")
            print(f"  [hold ] Canvas user ID {s.get('user_id')}: not changed, because {why}.")
        else:
            ready.append(s)
            print(f"  [{'apply' if apply else 'dry '}] Canvas user ID {s.get('user_id')}: send its "
                  f"own score {resend_value(s)} again (grade after any late deduction stays "
                  f"{s.get('score')})")
    if not ready:
        print("\nNothing to clear. Nothing was changed.")
        return 1 if unread and apply else 0
    if not apply:
        print("\nDry run — nothing written. Add --apply to clear the flag.")
        return 0

    guard_enforce(base, headers, cid, mode="write", allow_override=allow_enrolled,
                  grading=True)

    cleared, failed = 0, 0
    for s in ready:
        uid, value = s.get("user_id"), resend_value(s)
        r = _cr.answer("PUT", f"{base}/api/v1/courses/{cid}/assignments/{aid}/submissions/{uid}",
                         headers=headers, json={"submission": {"posted_grade": value}},
                         timeout=_TIMEOUT)
        if r.status_code >= 400:
            print(f"  ⛔ Canvas user ID {uid}: {_cr.said(r)}", file=sys.stderr)
            failed += 1
            continue
        after = r.json() or {}
        if not _same_grade(after.get("score"), s.get("score")):
            print(f"  ⛔ Canvas user ID {uid}: the grade changed from {s.get('score')} to "
                  f"{after.get('score')}. Check SpeedGrader.", file=sys.stderr)
            failed += 1
        elif (after.get("workflow_state") or "") == "pending_review":
            print(f"  ⛔ Canvas user ID {uid}: still waiting after its score was sent again.",
                  file=sys.stderr)
            failed += 1
        else:
            print(f"  cleared Canvas user ID {uid} (grade unchanged at {after.get('score')})")
            cleared += 1
    print(f"\nCleared {cleared}, failed {failed}, not changed {len(held)}. Re-check your Canvas To-Do.")
    return 1 if failed or unread else 0


def clear_blank_answers(base, cid, headers, qid, user_ids, apply, allow_enrolled) -> int:
    """Classic Quiz path for blank attempts (#930): score 0 each waiting answer of the
    named students, only when every waiting answer in the attempt is blank."""
    quiz = _cr.request("GET", f"{base}/api/v1/courses/{cid}/quizzes/{qid}", headers=headers,
                        timeout=_TIMEOUT, client=requests)
    quiz.raise_for_status()
    aid = (quiz.json() or {}).get("assignment_id")
    if not aid:
        print(f"⛔ quiz {qid} has no assignment (a practice quiz or survey). Nothing was changed.",
              file=sys.stderr)
        return 1
    names = {int(q["id"]): q.get("question_name") or f"question {q['id']}"
             for q in _get(base, cid, headers, f"/quizzes/{qid}/questions") if q.get("id")}
    subs = _get_all_quiz_submissions(base, cid, qid, headers)
    by_user = {int(s["user_id"]): s for s in subs if s.get("user_id") is not None}

    ready = []
    for uid in user_ids:
        qs = by_user.get(uid)
        if not qs or (qs.get("workflow_state") or "") != "pending_review":
            print(f"  [skip ] Canvas user ID {uid}: no attempt waiting for grading on this quiz.")
            continue
        resp = _cr.request("GET", f"{base}/api/v1/courses/{cid}/assignments/{aid}/submissions/{uid}",
                            headers=headers, params={"include[]": "submission_history"},
                            timeout=_TIMEOUT, client=requests)
        resp.raise_for_status()
        sub = resp.json() or {}
        history = sub.get("submission_history") or []
        version = attempt_version(history, qs.get("attempt"))
        if version is None:
            print(f"  [hold ] Canvas user ID {uid}: not changed, because Canvas's saved "
                  "versions of this student's attempts don't line up one to one (a regrade "
                  "or date fix adds one), so the tool can't be sure which attempt it would "
                  "score. Clear it in SpeedGrader instead.")
            continue
        attempt = next((h for h in history if h.get("attempt") == qs.get("attempt")), None)
        blank, answered = blank_answer_plan((attempt or {}).get("submission_data") or [])
        if attempt is None or not (blank or answered):
            print(f"  [hold ] Canvas user ID {uid}: Canvas didn't give attempt "
                  f"{qs.get('attempt')}'s answers. Not changed.")
            continue
        if answered:
            listed = ", ".join(names.get(q, f"question {q}") for q in answered)
            print(f"  [hold ] Canvas user ID {uid}: not changed, because {len(answered)} "
                  f"question(s) have an answer ({listed}). That's grading, in SpeedGrader.")
            continue
        if not _same_grade(qs.get("kept_score", qs.get("score")), sub.get("score")):
            print(f"  [hold ] Canvas user ID {uid}: not changed, because the grade in Canvas "
                  f"({sub.get('score')}) isn't the quiz's own score ({qs.get('kept_score')}); "
                  "scoring the quiz would replace it. Clear it in SpeedGrader instead.")
            continue
        listed = ", ".join(names.get(q, f"question {q}") for q in blank)
        print(f"  [{'apply' if apply else 'preview'}] Canvas user ID {uid}, attempt "
              f"{qs.get('attempt')}: score 0 on {len(blank)} blank question(s) ({listed}); "
              f"the grade stays {sub.get('grade')} ({sub.get('score')}).")
        ready.append((uid, qs, blank, sub, version))

    if not ready:
        print("\nNothing to clear. Nothing was changed.")
        return 0
    if not apply:
        print("\nPreview — nothing changed. Add --apply to score the blank answers 0.")
        return 0

    guard_enforce(base, headers, cid, mode="write", allow_override=allow_enrolled,
                  grading=True)

    cleared, failed = 0, 0
    for uid, qs, blank, before, version in ready:
        body: dict[str, Any] = {"quiz_submissions": [{"attempt": version,
                                      "questions": {str(q): {"score": 0} for q in blank}}]}
        r = _cr.answer("PUT", f"{base}/api/v1/courses/{cid}/quizzes/{qid}/submissions/{qs.get('id')}",
                         headers=headers, json=body, timeout=_TIMEOUT)
        if r.status_code >= 400:
            print(f"  ⛔ Canvas user ID {uid}: "
                  + (r.text if isinstance(r, _cr.NoAnswer) else
                     f"Canvas refused the change; not changed (HTTP {r.status_code})."), file=sys.stderr)
            failed += 1
            continue
        back = _cr.answer("GET", f"{base}/api/v1/courses/{cid}/assignments/{aid}/submissions/{uid}",
                            headers=headers, timeout=_TIMEOUT)
        after = (back.json() or {}) if back.ok else {}
        if not after:
            print(f"  ⛔ Canvas user ID {uid}: sent, but the grade couldn't be read back. "
                  "Unsure: check SpeedGrader.", file=sys.stderr)
            failed += 1
        elif (not _same_grade(after.get("score"), before.get("score"))
              or after.get("grade") != before.get("grade")):
            print(f"  ⛔ Canvas user ID {uid}: the grade changed from {before.get('grade')} "
                  f"({before.get('score')}) to {after.get('grade')} ({after.get('score')}). "
                  "Check SpeedGrader.", file=sys.stderr)
            failed += 1
        elif (after.get("workflow_state") or "") != "graded":
            print(f"  ⛔ Canvas user ID {uid}: not marked graded after the scores were sent "
                  f"({after.get('workflow_state')}). Check SpeedGrader.", file=sys.stderr)
            failed += 1
        else:
            print(f"  cleared Canvas user ID {uid} (grade unchanged at {after.get('grade')})")
            cleared += 1
    print(f"\nCleared {cleared}, failed {failed}. Re-check your Canvas To-Do.")
    return 1 if failed else 0


@_cr.stops_plainly
def main() -> int:
    force_utf8_console()
    ap = argparse.ArgumentParser(
        description="Clear the needs-grading flag on a quiz stuck on a 0-point "
                    "hand-graded question (cannot change a grade). Classic Quizzes: "
                    "posts 0 to that question. New Quizzes: sends the student's "
                    "own score again. --blank-answers-zero: score 0 a named student's "
                    "blank answers on a Classic Quiz.")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--assignment-id", help="the quiz's assignment id (Classic or New Quiz)")
    g.add_argument("--quiz-id", help="the classic quiz id directly")
    ap.add_argument("--course-id", default=None, help="defaults to $CANVAS_COURSE_ID")
    add_write_flag(ap, "--apply", action="store_true", help="actually post the 0s (else dry-run)")
    ap.add_argument("--allow-enrolled", action="store_true",
                    help="Not needed to grade a course with students (#967); overrides a can't-check refusal only on the instructor's explicit say-so.")
    ap.add_argument("--blank-answers-zero", action="store_true",
                    help="Classic Quizzes: score 0 the hand-graded questions a named student "
                         "left blank, only when every waiting answer is blank (#930)")
    ap.add_argument("--user-id", type=int, action="append", default=[],
                    help="with --blank-answers-zero: the student's Canvas user ID (repeatable)")
    ap.add_argument("--version", action="version", version=f"canvas-toolbox {__version__}")
    args = ap.parse_args()
    if args.blank_answers_zero != bool(args.user_id):
        ap.error("--blank-answers-zero and --user-id go together: name each student")

    tok, env_cid, base = _env_canvas()
    cid = args.course_id or env_cid
    if not (tok and base and cid):
        print("⛔ This course folder isn't set up to reach Canvas yet, so nothing was "
              "changed. (CANVAS_API_TOKEN and CANVAS_BASE_URL: cb_enter_token.py --popup "
              "saves them; CANVAS_COURSE_ID in .env, or --course-id.)", file=sys.stderr)
        return 1
    headers = {"Authorization": f"Bearer {tok}"}

    kind, qid = resolve_quiz_id(base, cid, headers, args.assignment_id, args.quiz_id)
    if kind is None:
        return 1
    if args.blank_answers_zero:
        if kind != "classic":
            print("⛔ --blank-answers-zero is for Classic Quizzes; a New Quiz question "
                  "can't be scored through the API. Nothing was changed.", file=sys.stderr)
            return 1
        return clear_blank_answers(base, cid, headers, qid, args.user_id, args.apply,
                                   args.allow_enrolled)
    if kind == "new":
        return clear_new_quiz(base, cid, headers, qid, args.apply, args.allow_enrolled)

    questions = _get(base, cid, headers, f"/quizzes/{qid}/questions")
    zero_qids = zero_point_manual_qids(questions)
    if not zero_qids:
        print(f"No 0-point manual questions on quiz {qid}. Any pending review here is "
              "REAL grading — not this tool's job. Nothing to do.")
        return 0

    subs = _get_all_quiz_submissions(base, cid, qid, headers)
    pending = pending_submissions(subs)
    print(f"Quiz {qid}: {len(zero_qids)} zero-point manual question(s) "
          f"{zero_qids}; {len(pending)} submission(s) pending review.")
    for s in pending:
        print(f"  [{'apply' if args.apply else 'dry '}] user {s.get('user_id')}: "
              f"post 0 to question(s) {zero_qids} (attempt {s.get('attempt')})")

    if not pending:
        print("Nothing pending — To-Do is clear.")
        return 0
    if not args.apply:
        print("\nDry run — nothing written. Add --apply to clear the flag.")
        return 0

    guard_enforce(base, headers, cid, mode="write", allow_override=args.allow_enrolled,
                  grading=True)

    quiz = _cr.request("GET", f"{base}/api/v1/courses/{cid}/quizzes/{qid}", headers=headers,
                        timeout=_TIMEOUT, client=requests)
    quiz.raise_for_status()
    aid = (quiz.json() or {}).get("assignment_id")
    cleared, failed, held = 0, 0, 0
    for s in pending:
        version = None
        if aid:
            h = _cr.answer("GET", f"{base}/api/v1/courses/{cid}/assignments/{aid}/submissions/"
                             f"{s.get('user_id')}", headers=headers,
                             params={"include[]": "submission_history"}, timeout=_TIMEOUT)
            if not h.ok:
                print(f"  ⛔ user {s.get('user_id')}: not changed, because the attempts couldn't be "
                      f"read ({_cr.said(h)})", file=sys.stderr)
                failed += 1
                continue
            version = attempt_version((h.json() or {}).get("submission_history") or [],
                                      s.get("attempt"))
        if version is None:  # #930: the API scores a saved version, not an attempt
            print(f"  [hold ] user {s.get('user_id')}: not changed, because Canvas's saved "
                  "versions of the attempts don't line up one to one, so the tool can't be "
                  "sure which attempt it would score. Clear it in SpeedGrader instead.")
            held += 1
            continue
        body: dict[str, Any] = {"quiz_submissions": [{"attempt": version,
                                      "questions": {str(q): {"score": 0} for q in zero_qids}}]}
        r = _cr.answer("PUT", f"{base}/api/v1/courses/{cid}/quizzes/{qid}/submissions/{s.get('id')}",
                         headers=headers, json=body, timeout=_TIMEOUT)
        if r.status_code < 400:
            print(f"  cleared user {s.get('user_id')}")
            cleared += 1
        else:
            print(f"  ⛔ user {s.get('user_id')}: {_cr.said(r)}",
                  file=sys.stderr)
            failed += 1
    print(f"\nCleared {cleared}, failed {failed}, not changed {held}. Re-check your Canvas "
          "To-Do.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

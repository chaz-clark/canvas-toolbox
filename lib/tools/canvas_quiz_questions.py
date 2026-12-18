"""
canvas_quiz_questions.py

Create, replace, or list questions for a classic Canvas quiz from a local JSON file.

Each quiz is defined as a JSON file (e.g. course/.../my-quiz.questions.json).
The tool reads that file and pushes questions to the matching Canvas quiz.

Usage:
    uv run python tools/canvas_quiz_questions.py --update <questions-file.json>
    uv run python tools/canvas_quiz_questions.py --list  <questions-file.json>
    uv run python tools/canvas_quiz_questions.py --clear <questions-file.json>

    --update Delete all existing questions, then create from file (idempotent)
    --list   Show current questions in Canvas for this quiz (no changes)
    --clear  Delete all existing questions (no create)

    # NGAI Integration: Student-view fetch (no answers)
    uv run python tools/canvas_quiz_questions.py --list <file.json> --mode student_view --json

    # NGAI Integration: Instructor-view fetch (with answers)
    uv run python tools/canvas_quiz_questions.py --list <file.json> --mode instructor_view --json

Question file format (.questions.json):
    {
      "canvas_quiz_id": 5911959,
      "course_id": "415322",          // optional — overrides CANVAS_COURSE_ID
      "questions": [
        {
          "question_name": "Short label shown in gradebook",
          "question_text": "Full question text shown to student.",
          "question_type": "multiple_choice_question",
          "points_possible": 1,
          "answers": [
            {"answer_text": "Correct answer", "answer_weight": 100},
            {"answer_text": "Wrong answer A",  "answer_weight": 0},
            {"answer_text": "Wrong answer B",  "answer_weight": 0},
            {"answer_text": "Wrong answer C",  "answer_weight": 0}
          ]
        },
        ...
      ]
    }

Supported question_type values:
    multiple_choice_question   — one correct answer (answer_weight 100 = correct)
    true_false_question        — answers: [{"answer_text":"True",...},{"answer_text":"False",...}]
    short_answer_question      — fill-in-the-blank, answers are accepted values (weight 100 each)
    multiple_answers_question  — "select all that apply", multiple answers with weight 100
    essay_question             — open response, no answers needed

Access modes (--mode):
    instructor_view  (default) — includes answer weights (correct answer indicators)
    student_view               — strips answer weights and correct answer indicators

Notes:
    - --update always clears existing questions first (fully idempotent)
    - Classic quizzes only. NewQuiz questions use the separate `/api/quiz/v1`
      surface and are managed by the New Quiz sync workstream instead.
    - After pushing questions, Canvas recalculates points_possible on the quiz automatically.
    - Formatted feedback: use "incorrect_comments_html" / "correct_comments_html" /
      "neutral_comments_html" (and "answer_comment_html" per answer; the plural
      "answer_comments_html" in Canvas's docs is read too, #999). The plain
      variants render escaped, so HTML in them shows up as literal tags.
    - student_view mode is designed for NGAI peer/QC agent workflows (Feature 2)
    - A questions file the course folder keeps up to date (a refresh writes one beside
      each Classic Quiz, #996) is sent by an update to Canvas, question by question;
      --update and --clear refuse it, since they remove every question first.
"""

import argparse
from _write_flag import add_write_flag  # #585: flags that change Canvas
import json
import os
import sys
from pathlib import Path

import requests

from canvas_course_guard import enforce as guard_enforce
from _update_flag import add_update_flag, note_old_flag  # --update / --push (#493)

try:
    from _env_loader import load_env, force_utf8_console
    load_env()
except ImportError:
    def force_utf8_console() -> None:
        pass  # No-op if _env_loader not available

CANVAS_API_TOKEN = os.environ.get("CANVAS_API_TOKEN", "")
_raw = os.environ.get("CANVAS_BASE_URL", "").strip().rstrip("/")
CANVAS_BASE_URL = ("https://" + _raw) if _raw and not _raw.startswith("http") else _raw
DEFAULT_COURSE_ID = os.environ.get("CANVAS_COURSE_ID", "")


def _h():
    return {"Authorization": f"Bearer {CANVAS_API_TOKEN}", "Content-Type": "application/json"}


def _check_env():
    if not CANVAS_API_TOKEN or not CANVAS_BASE_URL:
        print("ERROR: CANVAS_API_TOKEN and CANVAS_BASE_URL required in .env")
        sys.exit(1)


def _load_file(path: str) -> dict:
    p = Path(path)
    if not p.exists():
        print(f"ERROR: File not found: {path}")
        sys.exit(1)
    return json.loads(p.read_text(encoding="utf-8"))


def _get_questions(course_id: str, quiz_id: int) -> list:
    url: str | None = f"{CANVAS_BASE_URL}/api/v1/courses/{course_id}/quizzes/{quiz_id}/questions"
    results = []
    while url:
        r = requests.get(url, headers=_h(), params={"per_page": 50}, timeout=20)
        if r.status_code >= 400:
            print(f"ERROR fetching questions: {r.status_code} {r.text[:150]}")
            return []
        results.extend(r.json())
        url = None
        for part in r.headers.get("Link", "").split(","):
            if 'rel="next"' in part:
                url = part.split(";")[0].strip().strip("<>")
    return results


def _delete_question(course_id: str, quiz_id: int, question_id: int) -> bool:
    r = requests.delete(
        f"{CANVAS_BASE_URL}/api/v1/courses/{course_id}/quizzes/{quiz_id}/questions/{question_id}",
        headers=_h(), timeout=20
    )
    return r.status_code in (200, 204)


def _filter_student_view(questions: list) -> list:
    """
    Strip answer weights and correct answer indicators for student_view mode.
    Returns a copy of questions with answer weights set to None.
    """
    filtered = []
    for q in questions:
        q_copy = q.copy()
        if "answers" in q_copy and q_copy["answers"]:
            # Strip weight from each answer (keep answer_text but remove correctness indicator)
            q_copy["answers"] = [
                {
                    "id": a.get("id"),
                    "text": a.get("text") or a.get("answer_text", ""),
                    "html": a.get("html", ""),
                    # weight and correct answer comments are omitted in student_view
                }
                for a in q_copy["answers"]
            ]
        # Also strip correct/incorrect/neutral comments
        q_copy.pop("correct_comments", None)
        q_copy.pop("correct_comments_html", None)
        q_copy.pop("incorrect_comments", None)
        q_copy.pop("incorrect_comments_html", None)
        q_copy.pop("neutral_comments", None)
        q_copy.pop("neutral_comments_html", None)
        filtered.append(q_copy)
    return filtered


_COMMENT_FIELDS = (
    "correct_comments", "incorrect_comments", "neutral_comments",
    "correct_comments_html", "incorrect_comments_html", "neutral_comments_html",
)


def _create_question(course_id: str, quiz_id: int, q: dict) -> dict:
    payload = {
        "question": {
            "question_name":  q.get("question_name", "Question"),
            "question_text":  q.get("question_text", ""),
            "question_type":  q.get("question_type", "multiple_choice_question"),
            "points_possible": q.get("points_possible", 1),
        }
    }
    # Include answers for question types that use them
    if "answers" in q and q["question_type"] != "essay_question":
        answers = []
        for a in q["answers"]:
            # Canvas reads answer_comment(_html), singular; the plural its docs give is
            # ignored, so either spelling in the file is sent as the singular (#999).
            ans = {
                "answer_text":   a.get("answer_text", ""),
                "answer_weight": a.get("answer_weight", 0),
                "answer_comment": a.get("answer_comment", a.get("answer_comments", "")),
            }
            html = a.get("answer_comment_html") or a.get("answer_comments_html")
            if html:
                ans["answer_comment_html"] = html
            answers.append(ans)
        payload["question"]["answers"] = answers
    # Plain-text comments render ESCAPED in Canvas (tags show literally), so formatted
    # feedback — bullets, italics, bold — must go in the *_html variant. Both may be
    # sent; Canvas displays the _html one when present.
    for field in _COMMENT_FIELDS:
        if q.get(field):
            payload["question"][field] = q[field]

    r = requests.post(
        f"{CANVAS_BASE_URL}/api/v1/courses/{course_id}/quizzes/{quiz_id}/questions",
        headers=_h(), json=payload, timeout=20
    )
    if r.status_code >= 400:
        return {"error": r.text[:300]}
    return r.json()


def cmd_list(file_path: str, mode: str = "instructor_view", emit_json: bool = False):
    _check_env()
    data = _load_file(file_path)
    quiz_id = data.get("canvas_quiz_id")
    course_id = str(data.get("course_id") or DEFAULT_COURSE_ID)
    if not quiz_id or not course_id:
        print("ERROR: canvas_quiz_id and course_id required in question file.", file=sys.stderr)
        sys.exit(2)

    questions = _get_questions(course_id, quiz_id)

    if not questions:
        if emit_json:
            print(json.dumps({
                "tool": "canvas_quiz_questions",
                "quiz_id": quiz_id,
                "course_id": course_id,
                "mode": mode,
                "question_count": 0,
                "questions": []
            }, indent=2))
        else:
            print(f"Quiz {quiz_id} in course {course_id}: 0 questions")
        sys.exit(1)

    # Apply student_view filter if requested
    if mode == "student_view":
        questions = _filter_student_view(questions)

    # JSON output for n8n integration
    if emit_json:
        output = {
            "tool": "canvas_quiz_questions",
            "quiz_id": quiz_id,
            "course_id": course_id,
            "mode": mode,
            "question_count": len(questions),
            "questions": questions
        }
        print(json.dumps(output, indent=2))
        return

    # Human-readable output (existing behavior)
    print(f"Quiz {quiz_id} in course {course_id}: {len(questions)} question(s) [mode: {mode}]\n")
    for i, q in enumerate(questions, 1):
        print(f"  {i}. [{q['id']}] {q.get('question_name')} ({q.get('question_type')}, {q.get('points_possible')}pt)")
        print(f"     {q.get('question_text', '')[:100]}")
        for a in q.get("answers", []):
            # In instructor_view, show correct answer indicator; in student_view, weight is already stripped
            if mode == "instructor_view":
                correct = "✓" if a.get("weight", 0) == 100 else " "
                answer_text = a.get('text', a.get('answer_text', ''))
            else:
                correct = " "
                answer_text = a.get('text', '')
            print(f"     {correct} {answer_text}")
        print()


def _kept_by_course_folder(file_path: str) -> bool:
    """True when the course folder keeps this questions file up to date (#996): an update
    sends it question by question, so each keeps its id. Says so."""
    import _folders
    root = _folders.course_root()
    try:
        index = json.loads((root / ".canvas" / "index.json").read_text(encoding="utf-8")) if root else {}
    except (OSError, ValueError):
        return False
    want = Path(file_path).resolve()
    try:
        quiz_id = json.loads(want.read_text(encoding="utf-8")).get("canvas_quiz_id")
    except (OSError, ValueError, AttributeError):
        quiz_id = None
    for meta in (index.get("files") or {}).values() if isinstance(index, dict) else []:
        qp = meta.get("questions_path") if isinstance(meta, dict) else None
        # this file, or a copy of it for the same quiz
        if qp and ((root / qp).resolve() == want
                   or (quiz_id is not None and str(meta.get("canvas_id")) == str(quiz_id))):
            print(f"Nothing was sent. The course folder keeps this quiz's questions file up to "
                  f"date, so update Canvas from it instead: that changes only the questions "
                  f"you edited, and each keeps its students' results, where this would remove "
                  f"every question first (canvas_sync --update {qp}).")
            return True
    return False


def cmd_clear(file_path: str, allow_enrolled: bool = False):
    _check_env()
    if _kept_by_course_folder(file_path):
        sys.exit(2)
    data = _load_file(file_path)
    quiz_id = data.get("canvas_quiz_id")
    course_id = str(data.get("course_id") or DEFAULT_COURSE_ID)
    if not quiz_id or not course_id:
        print("ERROR: canvas_quiz_id and course_id required in question file.")
        sys.exit(1)
    guard_enforce(CANVAS_BASE_URL, _h(), course_id, mode="write",
                  allow_override=allow_enrolled, label="quiz questions")

    existing = _get_questions(course_id, quiz_id)
    if not existing:
        print(f"Quiz {quiz_id}: no existing questions to clear.")
        return
    print(f"Clearing {len(existing)} existing question(s) from quiz {quiz_id}...")
    for q in existing:
        ok = _delete_question(course_id, quiz_id, q["id"])
        print(f"  {'OK' if ok else 'FAILED'} delete question {q['id']}: {q.get('question_name')}")
    print("Done.")


def cmd_push(file_path: str, allow_enrolled: bool = False):
    _check_env()
    if _kept_by_course_folder(file_path):
        sys.exit(2)
    data = _load_file(file_path)
    quiz_id = data.get("canvas_quiz_id")
    course_id = str(data.get("course_id") or DEFAULT_COURSE_ID)
    questions = data.get("questions", [])

    if not quiz_id or not course_id:
        print("ERROR: canvas_quiz_id and course_id required in question file.")
        sys.exit(1)
    if not questions:
        print("ERROR: No questions found in file.")
        sys.exit(1)
    guard_enforce(CANVAS_BASE_URL, _h(), course_id, mode="write",
                  allow_override=allow_enrolled, label="quiz questions")

    print(f"Sending {len(questions)} question(s) to quiz {quiz_id} in course {course_id}...\n")

    # Clear existing questions first (idempotent)
    existing = _get_questions(course_id, quiz_id)
    if existing:
        print(f"  Clearing {len(existing)} existing question(s)...")
        for q in existing:
            _delete_question(course_id, quiz_id, q["id"])
        print(f"  Cleared.\n")

    # Create questions in order
    created = 0
    for i, q in enumerate(questions, 1):
        result = _create_question(course_id, quiz_id, q)
        if result.get("error"):
            print(f"  [{i}] FAILED: {q.get('question_name')} — {result['error'][:100]}")
        else:
            pts = q.get("points_possible", 1)
            print(f"  [{i}] OK  {q.get('question_name')} ({q.get('question_type')}, {pts}pt)")
            created += 1

    print(f"\n{created}/{len(questions)} questions created.")
    if created == len(questions):
        print(f"Quiz {quiz_id} is ready. Canvas will recalculate total points automatically.")


def main():
    force_utf8_console()  # Fix issue #123 — Windows cp1252 console crash

    parser = argparse.ArgumentParser(
        description="Manage classic Canvas quiz questions from a local JSON file",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # List quiz questions (instructor view, human-readable)
  uv run python lib/tools/canvas_quiz_questions.py --list quiz.questions.json

  # List quiz questions for NGAI student-view peer agent (no answers, JSON)
  uv run python lib/tools/canvas_quiz_questions.py --list quiz.questions.json --mode student_view --json

  # List quiz questions for NGAI QC agent (with answers, JSON)
  uv run python lib/tools/canvas_quiz_questions.py --list quiz.questions.json --mode instructor_view --json

Exit codes:
  0 = success
  1 = quiz not found or no questions
  2 = configuration error
"""
    )
    add_update_flag(parser, metavar="FILE", help="Clear existing + create from file (idempotent)")
    parser.add_argument("--list",  metavar="FILE", help="List current questions in Canvas")
    add_write_flag(parser, "--clear", metavar="FILE", help="Delete all existing questions")
    parser.add_argument("--allow-enrolled", action="store_true",
                        help="Proceed even if the course has enrolled students")
    parser.add_argument("--mode", choices=["student_view", "instructor_view"],
                       default="instructor_view",
                       help="Access mode: student_view (no answers) or instructor_view (with answers). Default: instructor_view")
    parser.add_argument("--json", action="store_true", dest="emit_json",
                       help="Output structured JSON (for n8n integration)")
    args = parser.parse_args()
    note_old_flag()

    if args.update:
        cmd_push(args.update, allow_enrolled=args.allow_enrolled)
    elif args.list:
        cmd_list(args.list, mode=args.mode, emit_json=args.emit_json)
    elif args.clear:
        cmd_clear(args.clear, allow_enrolled=args.allow_enrolled)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()

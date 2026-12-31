"""
canvas_quiz_questions.py

Create, replace, or list questions for a classic Canvas quiz from a local JSON file.

Each quiz is defined as a JSON file (e.g. course/.../my-quiz.questions.json).
The tool reads that file and pushes questions to the matching Canvas quiz.

Usage:
    uv run python tools/canvas_quiz_questions.py --update <questions-file.json>
    uv run python tools/canvas_quiz_questions.py --list  <questions-file.json>
    uv run python tools/canvas_quiz_questions.py --clear <questions-file.json>
    uv run python tools/canvas_quiz_questions.py --add <questions-file.json> --title "Quiz 1" [--apply]

    --update Delete all existing questions, then create from file (idempotent)
    --list   Show current questions in Canvas for this quiz (no changes)
    --clear  Delete all existing questions (no create)
    --add    Add the file's questions to a new, unpublished quiz found by its exact title
             (#1055). Never deletes one: a question already there isn't added twice, and
             it stops if the quiz has others. A preview unless --apply is given.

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
    - Canvas works out the quiz's points from its questions. A published quiz no student has
      taken is unpublished and published again, so students get the new questions (#905);
      one they've taken must be opened in Canvas and saved, and the tool says so (exit 1).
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

import _canvas_retry as _cr
import _change_result as _result  # tells a plan how this change ended (#1055)
import _quiz_questions as _qq
import _quiz_rebuild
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


class ReadFailed(Exception):
    """Canvas didn't give the quiz's questions; never the same as "it has none" (#905)."""


class LeftUnpublished(Exception):
    """A quiz unpublished to rebuild it couldn't be read back as published."""


def _get_questions(course_id: str, quiz_id: int) -> list:
    url: str | None = f"{CANVAS_BASE_URL}/api/v1/courses/{course_id}/quizzes/{quiz_id}/questions"
    results = []
    while url:
        try:
            r = _cr.request("GET", url, client=requests, headers=_h(), params={"per_page": 50}, timeout=20)
            r.raise_for_status()
        except requests.RequestException as exc:
            raise ReadFailed(f"the quiz's questions couldn't be read ({_cr.why_unread(exc)})") from exc
        results.extend(r.json())
        url = None
        for part in r.headers.get("Link", "").split(","):
            if 'rel="next"' in part:
                url = part.split(";")[0].strip().strip("<>")
    return results


def _delete_question(course_id: str, quiz_id: int, question_id: int) -> bool:
    try:
        r = requests.delete(
            f"{CANVAS_BASE_URL}/api/v1/courses/{course_id}/quizzes/{quiz_id}/questions/{question_id}",
            headers=_h(), timeout=20
        )
    except requests.RequestException:
        return False  # it may have landed; running again reads what's there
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

    try:
        r = requests.post(
            f"{CANVAS_BASE_URL}/api/v1/courses/{course_id}/quizzes/{quiz_id}/questions",
            headers=_h(), json=payload, timeout=20
        )
    except requests.RequestException:
        return {"error": "no answer from Canvas"}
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

    try:
        questions = _get_questions(course_id, quiz_id)
    except ReadFailed as exc:
        print(f"Nothing to show: {exc}.", file=sys.stderr)
        sys.exit(1)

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


def _kept_by_course_folder(file_path: str, quiz_id=None) -> bool:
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
        quiz_id = quiz_id or json.loads(want.read_text(encoding="utf-8")).get("canvas_quiz_id")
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

    try:
        existing = _get_questions(course_id, quiz_id)
    except ReadFailed as exc:
        print(f"Not tried: {exc}, so nothing was changed.")
        sys.exit(1)
    if not existing:
        print(f"Quiz {quiz_id}: no existing questions to clear.")
        return
    print(f"Clearing {len(existing)} existing question(s) from quiz {quiz_id}...")
    left = 0
    for q in existing:
        ok = _delete_question(course_id, quiz_id, q["id"])
        left += not ok
        print(f"  {'OK' if ok else 'FAILED'} delete question {q['id']}: {q.get('question_name')}")
    if left:
        print(f"Not done: Canvas didn't confirm removing {left} question(s). Run it again.")
        sys.exit(1)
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
    try:
        existing = _get_questions(course_id, quiz_id)
    except ReadFailed as exc:
        print(f"Not tried: {exc}, so nothing was changed.")
        sys.exit(1)
    if existing:
        print(f"  Clearing {len(existing)} existing question(s)...")
        kept = [q for q in existing if not _delete_question(course_id, quiz_id, q["id"])]
        if kept:  # adding now would put the new questions beside them
            print(f"Not done: Canvas didn't confirm removing {len(kept)} of the {len(existing)} old question(s), so "
                  "the new ones weren't added. Run it again.")
            sys.exit(1)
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
    if created != len(questions):
        print(f"Not done: Canvas didn't confirm {len(questions) - created} question(s). Run it again; it replaces "
              "them all.")
        sys.exit(1)
    if not _reaches_students(course_id, quiz_id, questions):
        sys.exit(1)


def _reaches_students(course_id: str, quiz_id: int, questions: list) -> bool:
    """Get a published quiz's new questions to students (#905): they're given the copy Canvas
    saved when it was published (L57). True when there's nothing left to do."""
    api = f"{CANVAS_BASE_URL}/api/v1/courses/{course_id}"
    auth = {"Authorization": f"Bearer {CANVAS_API_TOKEN}"}  # form-encoded, so no JSON type (L1)
    save = "Open the quiz in Canvas and click Save, so students get the new questions."
    try:
        got = _cr.request("GET", f"{api}/quizzes/{quiz_id}", client=requests, headers=auth, timeout=20)
        got.raise_for_status()
        quiz = got.json()
    except (requests.RequestException, ValueError):
        print(f"Unsure: the questions are in Canvas, but the quiz couldn't be read. If it's published: {save}")
        return False
    if not quiz.get("published"):
        print("Done. Canvas works out the points when the quiz is published.")
        return True
    rebuilt: bool | None = False
    if quiz.get("can_unpublish"):
        try:
            rebuilt = _quiz_rebuild.rebuild(api, auth, quiz, LeftUnpublished)
        except LeftUnpublished as exc:
            print(f"⛔ {exc}")
            return False
    if rebuilt:
        real = [q for q in questions if q.get("question_type") != "text_only_question"]
        want = (len(real), sum(float(q.get("points_possible", 1)) for q in real))
        try:
            now = _cr.request("GET", f"{api}/quizzes/{quiz_id}", client=requests, headers=auth, timeout=20)
            now.raise_for_status()
            quiz = now.json()
            got_now = (quiz.get("question_count"), float(quiz.get("points_possible") or 0))
        except (requests.RequestException, ValueError):
            print(f"Unsure: the quiz was published again, but couldn't be read back. {save}")
            return False
        if got_now[0] != want[0] or (quiz.get("quiz_type") != "graded_survey" and abs(got_now[1] - want[1]) > 0.01):
            print(f"Unsure: Canvas shows {got_now[0]} question(s) and {got_now[1]:g} points, not {want[0]} and "
                  f"{want[1]:g}. {save}")
            return False
        print("Done. Students get the new questions now: the quiz was unpublished and published again, "
              "since no student has taken it.")
        return True
    print(f"Not done: students still get the old questions. {save}")
    return False


_TYPES = _qq.TYPES


def check_new_questions(data) -> list[str]:
    """Why a file's questions can't be added to a new quiz as written, or []."""
    questions = data.get("questions") if isinstance(data, dict) else None
    if not isinstance(questions, list) or not questions or not all(isinstance(q, dict) for q in questions):
        return ["it has no list of questions"]
    why = []
    if data.get("groups"):
        why.append("it has question groups, which can't be added this way: add the questions, refresh, then add "
                   "the group in the quiz's questions file in the course folder")
    for n, q in enumerate(questions, 1):
        if q.get("id") or q.get("quiz_group_id") or q.get("group"):
            why.append(f"question {n} has an id or a group; take it out")
        if q.get("question_type") not in _TYPES:
            why.append(f"question {n} needs a question_type Canvas has, such as {_TYPES[0]}")
        if not str(q.get("question_text") or "").strip():
            why.append(f"question {n} has no question_text")
    names = [q.get("question_name") for q in questions]
    if len(set(map(str, names))) != len(names) or not all(names):
        why.append("each question needs its own question_name, so none is added twice")
    return why


def _as_shown(value, key: str = ""):
    """A question with its HTML as the words it shows, so Canvas's tidying isn't a change."""
    from _plan_look import shown
    if isinstance(value, dict):
        return {k: _as_shown(v, k) for k, v in value.items()}
    if isinstance(value, list):
        return [_as_shown(v, key) for v in value]
    if not isinstance(value, str):
        return value
    return shown(value, full=False) if key == "question_text" or key.endswith("_html") else value.strip()


def _same_question(mine: dict, canvas: dict) -> bool:
    return _qq._same(_as_shown(_qq.payload(mine)), _as_shown({"answers": [], **canvas}), kept_only=True)


def _missing(wanted: list, have: list) -> tuple[list, list]:
    """(the file's questions the quiz doesn't have, the quiz's that aren't in the file).
    One with the same name but other words, points or answers isn't the same question."""
    left = list(have)
    missing = []
    for q in wanted:
        found = next((h for h in left if h.get("question_name") == q["question_name"]
                      and _same_question(q, h)), None)
        if found is None:
            missing.append(q)
        else:
            left.remove(found)
    return missing, left


def cmd_add(file_path: str, title: str, apply: bool, allow_enrolled: bool = False) -> int:
    """Add a file's questions to one new, unpublished Classic Quiz (#1055)."""
    import canvas_shell_create as sc
    _check_env()
    data = _load_file(file_path)
    problems = check_new_questions(data)
    if problems:
        print(f"Nothing was sent: {'; '.join(problems)}.")
        return 2
    course_id, questions = DEFAULT_COURSE_ID, data["questions"]
    if data.get("course_id") and str(data["course_id"]) != course_id:
        print("Nothing was sent: the file is for another course.")
        return 2
    guard_enforce(CANVAS_BASE_URL, _h(), course_id, mode="write" if apply else "preview",
                  allow_override=allow_enrolled, label="quiz questions")

    def now(quiz_id) -> list:
        return _qq.file_data(quiz_id, sc._get_all(f"/courses/{course_id}/quizzes/{quiz_id}/questions"),
                             [])["questions"]
    try:
        quizzes = sc.find_all_by_title(course_id, "quiz", title)
        if len(quizzes) != 1:
            _result.saw({"quiz": {"item": None, "state": None, "there": False, "problem": "item_not_found"}})
            print(f"Nothing was sent: Canvas has {len(quizzes)} Classic Quizzes titled {title!r}, not one.")
            return 1
        quiz = quizzes[0]
        have = now(quiz["id"])
    except sc.ReadFailed as exc:
        print(f"Nothing was sent: {exc}. Safe to run again.")
        return 3
    missing, others = _missing(questions, have)
    before = len(missing)
    problem = ("other_questions" if others else None if not missing else
               "already_published" if quiz.get("published") else
               "kept_in_folder" if _kept_by_course_folder(file_path, quiz["id"]) else None)
    if _result.looking():
        _result.saw({"quiz": {"item": f"New questions:{quiz['id']}", "there": not missing and not others,
                              "part": len(missing) < len(questions) and not problem, "problem": problem,
                              "state": sc._text_hash(json.dumps(have, sort_keys=True, default=str))}})
    if problem:
        _result.say(_result.NOT_DONE, problem)
        print(f"Nothing was sent. {_result.REASONS[problem]}")
        return 1
    print(f"{quiz['title']}: {len(missing)} question(s) to add, {len(questions) - len(missing)} already there.")
    if not apply:
        print("Preview only. --apply adds them.")
        return 0
    if not missing:
        _result.say(_result.DONE, "already_in_canvas")
        return 0
    url = f"{CANVAS_BASE_URL}/api/v1/courses/{course_id}/quizzes/{quiz['id']}/questions"
    for q in missing:  # in order; stops at the first that fails, so the order holds
        try:
            resp = _cr.request("POST", url, client=requests, headers=_h(),
                               json={"question": _qq.payload(q)}, timeout=20)
            if resp.status_code >= 400:
                print(f"  Not added: {q['question_name']} ({resp.text[:150]})")
                break
        except (_cr.UnsureWrite, requests.RequestException):
            print(f"  No answer from Canvas while adding {q['question_name']}; reading the quiz.")
            break
        print(f"  Added {q['question_name']}")
    try:
        missing, others = _missing(questions, now(quiz["id"]))
    except sc.ReadFailed as exc:
        print(f"Unsure: {exc}. Check the quiz in Canvas.")
        return 1  # what was sent decides, at exit
    if missing or others:
        print(f"Not done: the quiz doesn't have {', '.join(str(q['question_name']) for q in missing)}."
              if missing else "Unsure: the quiz has questions that aren't in the file.")
        _result.say_not_landed()
        if missing and len(missing) == before:  # read back: none of them landed
            _result.say(_result.NOT_DONE, "not_in_canvas")
        _result.say(_result.UNSURE, "partly_landed" if missing else "not_confirmed")
        return 1
    _result.say(_result.DONE)
    print(f"Done. Canvas has all {len(questions)} questions.")
    return 0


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
    parser.add_argument("--add", metavar="FILE",
                        help="Add the file's questions to the new, unpublished quiz named by --title; "
                             "a preview unless --apply is given")
    parser.add_argument("--title", help="With --add: the quiz's exact title")
    add_write_flag(parser, "--apply", action="store_true", help="With --add: add them in Canvas")
    parser.add_argument("--allow-enrolled", action="store_true",
                        help="change a course with students: after a plain yes to the "
                         "question the toolkit prints, for this change only")
    parser.add_argument("--mode", choices=["student_view", "instructor_view"],
                       default="instructor_view",
                       help="Access mode: student_view (no answers) or instructor_view (with answers). Default: instructor_view")
    parser.add_argument("--json", action="store_true", dest="emit_json",
                       help="Output structured JSON (for n8n integration)")
    args = parser.parse_args()
    note_old_flag()

    if args.add:
        if args.update or args.list or args.clear or not (args.title or "").strip():
            parser.error("--add needs --title, and can't be combined with --update, --list or --clear")
        sys.exit(cmd_add(args.add, args.title, args.apply, allow_enrolled=args.allow_enrolled))
    if args.apply or args.title:
        parser.error("--apply and --title are only used with --add")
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

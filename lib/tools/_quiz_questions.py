"""A Classic Quiz's questions file in the course folder (#996, #914 item 7).

A refresh writes `<quiz>.questions.json` beside the quiz's own file, in the format
`canvas_quiz_questions` reads: `canvas_quiz_id`, `questions` and `groups`. Answers use
the names Canvas takes when a question is created (`answer_text`, `answer_weight`, …);
Canvas returns them as `text`, `weight`, … (seen on a local Canvas, 2026-12-18).
Fields that change on their own aren't written, so a refresh with nothing changed
leaves the file as it was.
"""
from pathlib import Path

SUFFIX = ".questions.json"
# Not written: they change on their own, or are Canvas's bookkeeping (L58: position).
_DROP = ("quiz_id", "assessment_question_id", "created_at", "updated_at", "position")
# Canvas's answer field → the name it takes on create (Canvas's Quiz Questions API).
_ANSWER_NAMES = {"text": "answer_text", "html": "answer_html", "weight": "answer_weight",
                 "comments": "answer_comments", "comments_html": "answer_comments_html",
                 "left": "answer_match_left", "right": "answer_match_right"}
_GROUP_FIELDS = ("id", "name", "pick_count", "question_points",
                 "assessment_question_bank_id", "position")


def path_for(quiz_file: Path) -> Path:
    """`week-1/quiz-1.json` → `week-1/quiz-1.questions.json`."""
    return quiz_file.with_name(quiz_file.stem + SUFFIX)


def _answer(a: dict) -> dict:
    return {_ANSWER_NAMES.get(k, k): v for k, v in a.items()}


def question(q: dict) -> dict:
    out = {k: v for k, v in q.items() if k not in _DROP}
    if isinstance(out.get("answers"), list):
        out["answers"] = [_answer(a) if isinstance(a, dict) else a for a in out["answers"]]
    return out


def file_data(quiz_id, questions: list, groups: list) -> dict:
    """The questions file's content, in the order Canvas lists the questions (L58)."""
    return {"canvas_quiz_id": quiz_id,
            "questions": [question(q) for q in questions],
            "groups": [{k: g.get(k) for k in _GROUP_FIELDS} for g in groups]}


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return v


def _key(data: dict) -> list:
    """What makes two files hold the same questions: each question's name, type, text,
    points and answers (text and weight), in order. Ids and formatting don't count, so
    a hand-written file without ids can match Canvas's."""
    out = []
    for q in data.get("questions") or []:
        if not isinstance(q, dict):
            return [object()]  # never equal
        out.append((q.get("question_name"), q.get("question_type"),
                    (q.get("question_text") or "").strip(), _num(q.get("points_possible")),
                    [(a.get("answer_text") or a.get("text"),
                      _num(a.get("answer_weight", a.get("weight"))))
                     for a in q.get("answers") or [] if isinstance(a, dict)]))
    return out


def same_questions(a: dict, b: dict) -> bool:
    return _key(a) == _key(b)

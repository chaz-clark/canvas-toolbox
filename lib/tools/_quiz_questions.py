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


_IDS = ("id", "quiz_group_id")


def _same(mine, canvas) -> bool:
    """Every value `mine` holds equals Canvas's (a number as a number). A dict may leave
    out what Canvas fills in; a list must hold the same number of items, in order."""
    if isinstance(mine, dict):
        return isinstance(canvas, dict) and all(
            _same(v, canvas.get(k)) for k, v in mine.items() if k not in _IDS)
    if isinstance(mine, list):
        return isinstance(canvas, list) and len(mine) == len(canvas) and all(
            _same(m, c) for m, c in zip(mine, canvas))
    if isinstance(mine, (int, float)) and not isinstance(mine, bool) \
            and isinstance(canvas, (int, float)) and not isinstance(canvas, bool):
        return float(mine) == float(canvas)
    return mine == canvas


def same_questions(mine: dict, canvas: dict) -> bool:
    """A questions file written by hand holds Canvas's questions: every field it holds,
    other than ids, equals Canvas's, so writing Canvas's version in its place loses
    nothing the instructor wrote. Its answers may use Canvas's returned names too."""
    if not isinstance(mine, dict) or not isinstance(mine.get("questions"), list):
        return False
    qs = [question(q) if isinstance(q, dict) else q for q in mine["questions"]]
    groups = mine.get("groups")
    return _same(qs, canvas.get("questions")) and (
        groups is None or _same(groups, canvas.get("groups")))

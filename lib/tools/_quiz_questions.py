"""A Classic Quiz's questions file in the course folder (#996, #914 item 7).

A refresh writes `<quiz>.questions.json` beside the quiz's own file, in the format
`canvas_quiz_questions` reads: `canvas_quiz_id`, `questions` and `groups`. Answers use
the names Canvas reads when a question is sent (`answer_text`, `answer_weight`,
`answer_comment`, …); Canvas returns several under other names (`text`, `weight`,
`comments`, …; L64, read in Canvas's answer parsers, 2026-12-18).
Fields that change on their own aren't written, so a refresh with nothing changed
leaves the file as it was.
"""
from pathlib import Path

SUFFIX = ".questions.json"
# Not written: they change on their own, or are Canvas's bookkeeping (L58: position).
_DROP = ("quiz_id", "assessment_question_id", "created_at", "updated_at", "position")
# An answer field as Canvas returns it, or as its API docs spell it → the name Canvas's
# answer parsers read (L64). The documented `answer_comments` is ignored by Canvas (#999).
_ANSWER_NAMES = {"text": "answer_text", "html": "answer_html", "weight": "answer_weight",
                 "comments": "answer_comment", "comments_html": "answer_comment_html",
                 "answer_comments": "answer_comment",
                 "answer_comments_html": "answer_comment_html",
                 "left": "answer_match_left", "right": "answer_match_right",
                 "left_html": "answer_match_left_html",
                 "exact": "answer_exact", "margin": "answer_error_margin",
                 "approximate": "answer_approximate", "precision": "answer_precision",
                 "start": "answer_range_start", "end": "answer_range_end"}
_GROUP_FIELDS = ("id", "name", "pick_count", "question_points",
                 "assessment_question_bank_id", "position")


# The file's format, recorded on the quiz's index entry. 2.42.51 wrote format 1, with
# `answer_comments`, `exact`, `margin`… (Canvas ignores those on send, L64); a record
# without this was made then, so its Canvas version is compared in format 1.
FORMAT = 2
_FORMAT_1 = {"answer_comment": "answer_comments", "answer_comment_html": "answer_comments_html",
             "answer_match_left_html": "left_html", "answer_exact": "exact",
             "answer_error_margin": "margin", "answer_approximate": "approximate",
             "answer_precision": "precision", "answer_range_start": "start",
             "answer_range_end": "end"}


def format_1(data: dict) -> dict:
    """The same questions as 2.42.51 wrote them, to compare with a record made then."""
    def q1(q):
        if not isinstance(q.get("answers"), list):
            return q
        return {**q, "answers": [{_FORMAT_1.get(k, k): v for k, v in a.items()}
                                 if isinstance(a, dict) else a for a in q["answers"]]}
    return {**data, "questions": [q1(q) if isinstance(q, dict) else q
                                  for q in data.get("questions") or []]}


def path_for(quiz_file: Path) -> Path:
    """`week-1/quiz-1.json` → `week-1/quiz-1.questions.json`."""
    return quiz_file.with_name(quiz_file.stem + SUFFIX)


def _answer(a: dict) -> dict:
    """An answer under the names Canvas reads; a name Canvas reads wins over an alias."""
    out: dict = {}
    for k, v in a.items():
        name = _ANSWER_NAMES.get(k, k)
        if name not in out or k == name:
            out[name] = v
    return out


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
# Not compared: ids, and a matching question's `matches`, which Canvas rebuilds from its
# answers and distractors on every update, with new ids for the distractors.
_SKIP = _IDS + ("matches",)


def _number(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        try:
            return float(v)
        except ValueError:
            return None
    return None


def _same(mine, canvas, kept_only: bool = False) -> bool:
    """Every value `mine` holds equals Canvas's (a number as a number, "2" as 2). A dict
    may leave out what Canvas fills in; a list must hold the same number of items.
    `kept_only`: a field Canvas doesn't hold for this question at all (a matching
    answer's weight) isn't compared, since no update could make Canvas keep it."""
    if isinstance(mine, dict):
        return isinstance(canvas, dict) and all(
            _same(v, canvas.get(k), kept_only) for k, v in mine.items()
            if k not in _SKIP and not (kept_only and k not in canvas))
    if isinstance(mine, list):
        return isinstance(canvas, list) and len(mine) == len(canvas) and all(
            _same(m, c, kept_only) for m, c in zip(mine, canvas))
    if (isinstance(mine, (int, float)) or isinstance(canvas, (int, float))) \
            and _number(mine) is not None:
        return _number(mine) == _number(canvas)
    return mine == canvas


def _cleared(mine: dict, canvas: dict) -> dict:
    """`mine` with each feedback text Canvas holds but the file took out sent as empty:
    deleting a question's or an answer's feedback from the file clears it. Only
    feedback: Canvas fills in other fields itself (a matching answer's `answer_text`
    copies its left side), and those mustn't be cleared."""
    out = dict(mine)
    for k, v in canvas.items():
        if k not in out and k.endswith(("_comments", "_comments_html", "answer_comment",
                                        "answer_comment_html")) and isinstance(v, str) and v:
            out[k] = ""
    ma, ca = out.get("answers"), canvas.get("answers")
    if isinstance(ma, list) and isinstance(ca, list) and len(ma) == len(ca):
        out["answers"] = [_cleared(m, c) if isinstance(m, dict) and isinstance(c, dict) else m
                          for m, c in zip(ma, ca)]
    return out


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


# --- What an update sends (#996 ticket 7b) -------------------------------------------

def payload(q: dict, *, with_group: bool = False) -> dict:
    """A question as Canvas takes it on create or update: the file's fields, without
    its id and empty values. Its group only when creating (moving one isn't sent)."""
    out = {k: v for k, v in question(q).items() if k not in _SKIP and v is not None}
    if with_group and q.get("quiz_group_id"):
        out["quiz_group_id"] = q["quiz_group_id"]
    if isinstance(out.get("answers"), list):
        out["answers"] = [{k: v for k, v in a.items() if v is not None}
                          if isinstance(a, dict) else a for a in out["answers"]]
    return out


def _unplaced(groups):
    """Groups without their position, which moves when a question before one is removed."""
    if not isinstance(groups, list):
        return groups
    return [{k: v for k, v in g.items() if k != "position"} if isinstance(g, dict) else g
            for g in groups]


def plan(local: dict, canvas: dict) -> dict:
    """What an update does to make Canvas's questions match the file, question by
    question (decision 1): `update` (edited), `create` (no id; added at the end),
    `delete` (an id taken out of the file). `problems` stop the whole file before
    anything is sent; `not_sent` names what the first version leaves alone: the order
    (L58) and the groups (decision 2)."""
    out: dict = {"update": [], "create": [], "delete": [], "problems": [], "not_sent": []}
    qs = local.get("questions")
    if not isinstance(qs, list) or not all(isinstance(q, dict) for q in qs):
        out["problems"].append("its questions aren't a list of questions.")
        return out
    have = {q.get("id"): q for q in canvas.get("questions") or []}
    groups = {g.get("id") for g in canvas.get("groups") or []}
    seen: set = set()
    for n, q in enumerate(qs, 1):
        qid = q.get("id")
        if qid is None:
            if not q.get("question_type"):
                out["problems"].append(f"new question {n} has no question_type.")
            elif q.get("quiz_group_id") and q["quiz_group_id"] not in groups:
                out["problems"].append(f"new question {n} names a group this quiz doesn't "
                                       f"have (quiz_group_id {q['quiz_group_id']}).")
            else:
                out["create"].append(q)
            continue
        if qid in seen:
            out["problems"].append(f"question id {qid} is in the file twice.")
            continue
        seen.add(qid)
        if qid not in have:
            out["problems"].append(f"question id {qid} isn't in this quiz in Canvas. Take it "
                                   f"out of the file, or remove its id to add it as new.")
            continue
        if q.get("quiz_group_id", have[qid].get("quiz_group_id")) != have[qid].get("quiz_group_id"):
            out["not_sent"].append(f"moving question {n} into or out of a group")
        sent = _cleared(question(q), have[qid])
        if not _same(sent, have[qid], kept_only=True):
            out["update"].append(sent)
    out["delete"] = [i for i in have if i not in seen]
    order = [i for i in (q.get("id") for q in qs) if i in have]
    if order != [i for i in have if i in seen]:
        out["not_sent"].append("a change of order (Canvas's order stays)")
    if local.get("groups") is not None and not _same(_unplaced(local["groups"]),
                                                      _unplaced(canvas.get("groups"))):
        out["not_sent"].append("a change to its groups (add, remove or change a group in "
                               "Canvas; a bank's with the bank tool)")
    return out

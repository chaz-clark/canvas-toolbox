"""A Classic Quiz's questions file in the course folder (#996, #914 item 7).

A refresh writes `<quiz>.questions.json` beside the quiz's own file, in the format
`canvas_quiz_questions` reads: `canvas_quiz_id`, `questions` and `groups`. Answers use
the names Canvas reads when a question is sent (`answer_text`, `answer_weight`,
`answer_comment`, …); Canvas returns several under other names (`text`, `weight`,
`comments`, …; L64, read in Canvas's answer parsers, 2026-12-18).
Fields that change on their own aren't written, so a refresh with nothing changed
leaves the file as it was.

A question group in the file has a `name`, a `pick_count` and `question_points`; a new one
has no `id`. A question goes into a group by naming it: `"group": "<the group's name>"`
(#1115). A new group draws from a question bank instead with `"bank": "<the bank's name>"`.
After an update the file holds Canvas's ids instead.
"""
from __future__ import annotations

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
# A question's `group` is the file's own word, resolved to an id when sent (#1115).
_SKIP = _IDS + ("matches", "group")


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
    names = {g.get("id"): _name(g) for g in canvas.get("groups") or []}
    if any(isinstance(m, dict) and m.get("group") and str(m["group"]).strip() != names.get(c.get("quiz_group_id"))
           for m, c in zip(qs, canvas.get("questions") or [])):
        return False
    return _same(qs, canvas.get("questions")) and (
        groups is None or _same(groups, canvas.get("groups")))


# --- What an update sends (#996 ticket 7b) -------------------------------------------

def payload(q: dict, *, group=None) -> dict:
    """A question as Canvas takes it on create or update: the file's fields, without
    its id and empty values. `group`: the id of the group it goes into."""
    out = {k: v for k, v in question(q).items() if k not in _SKIP and v is not None}
    if group is not None:
        out["quiz_group_id"] = group
    if isinstance(out.get("answers"), list):
        out["answers"] = [{k: v for k, v in a.items() if v is not None}
                          if isinstance(a, dict) else a for a in out["answers"]]
    return out


# --- Its question groups (#1115) -----------------------------------------------------

TYPES = ("multiple_choice_question", "true_false_question", "short_answer_question",
         "multiple_answers_question", "essay_question", "matching_question", "numerical_question",
         "fill_in_multiple_blanks_question", "multiple_dropdowns_question", "calculated_question",
         "file_upload_question", "text_only_question")
GROUP_SETTINGS = ("name", "pick_count", "question_points")


def _name(g: dict) -> str:
    return str(g.get("name") or "").strip()


def group_payload(g: dict) -> dict:
    """A group as Canvas takes it on create or update. A new one picks 1 unless it says
    otherwise: left out, Canvas would make it pick 0."""
    one = {k: g[k] for k in GROUP_SETTINGS if g.get(k) is not None}
    if g.get("id") is None:
        one.setdefault("pick_count", 1)
        if g.get("assessment_question_bank_id"):
            one["assessment_question_bank_id"] = g["assessment_question_bank_id"]
    return {"quiz_groups": [one]}


def _group_problem(g: dict) -> str:
    """Why a new or changed group can't be sent, or ""."""
    named = f"group {_name(g)!r}" if _name(g) else f"group id {g['id']}" if g.get("id") else "a new group"
    pick, points = _number(g.get("pick_count", 1)), _number(g.get("question_points"))
    if not _name(g):
        return f"{named} has no name."
    if pick is None or not 1 <= pick < 1e6 or pick != int(pick):
        return f"{named} needs a pick_count that is a whole number, 1 or more."
    if points is None or not 0 <= points < 1e9:
        return f"{named} needs question_points: the points for each question picked (0 is fine)."
    return ""


def _named_group(name, groups: list) -> tuple:
    """(the group with that name, why there isn't exactly one)."""
    found = [g for g in groups if isinstance(g, dict) and _name(g) == str(name).strip()]
    if len(found) == 1:
        return found[0], ""
    return None, (f"names the group {str(name)!r}, and "
                  + ("there is no group with that name." if not found
                     else f"{len(found)} groups have that name. Give each its own."))


def outline(data: dict) -> dict:
    """What a preview needs to remember of Canvas's questions: each group, and each
    question's id, name and group."""
    return {"groups": [{k: g.get(k) for k in ("id", *GROUP_SETTINGS, "assessment_question_bank_id")}
                       for g in data.get("groups") or []],
            "questions": [{k: q.get(k) for k in ("id", "question_name", "quiz_group_id")}
                          for q in data.get("questions") or []]}


def _dicts(value) -> list:
    return [x for x in value if isinstance(x, dict)] if isinstance(value, list) else []


def group_lines(local: dict, canvas: dict | None, banks: dict | None = None) -> list:
    """What an update does to a quiz's groups, in plain words, before it's sent: what each
    picks, its points and its questions, a warning when it picks more than it holds, and
    every group and question it removes. `canvas`: Canvas's questions, or their `outline`
    from the last refresh; None when the course folder has none yet. `banks`: the
    questions of each bank the course folder keeps (`_question_banks.held`)."""
    was = {g["id"]: g for g in _dicts((canvas or {}).get("groups"))}
    were = {q["id"]: q for q in _dicts((canvas or {}).get("questions"))}
    qs = _dicts(local.get("questions"))
    groups = list(was.values()) if local.get("groups") is None else _dicts(local["groups"])
    out = []
    for g in groups:
        gid = g.get("id")
        g = {**was.get(gid, {}), **{k: v for k, v in g.items() if v is not None}}
        # Left out, or null, a question's group stays the one it has in Canvas.
        held = [str(q.get("question_name") or f"question {q.get('id') or '(new)'}") for q in qs if (
            str(q["group"]).strip() == _name(g) if q.get("group") else gid is not None
            and (q.get("quiz_group_id") or were.get(q.get("id"), {}).get("quiz_group_id")) == gid)]
        pick = g.get("pick_count", 1)
        head = f"group {_name(g)!r}{' (new, at the end of the quiz)' if gid is None else ''}: picks {pick}"
        points = f"{g.get('question_points')} point(s) each"
        if g.get("assessment_question_bank_id") or g.get("bank"):
            bank = str(g["bank"]).strip() if g.get("bank") else g["assessment_question_bank_id"]
            has = (banks or {}).get(bank)
            out.append(f"{head} from {'the question bank ' + repr(bank) if g.get('bank') else 'a question bank'}, "
                       f"{points}" + (f": {', '.join(has)}" if has is not None else ""))
            if has is not None and (_number(pick) or 0) > len(has):
                out.append(f"⚠ group {_name(g)!r} picks more questions than its bank holds, so students "
                           f"get {len(has)}.")
            continue
        out.append(f"{head} of {len(held)}, {points}: {', '.join(held) or 'no questions'}")
        if (_number(pick) or 0) > len(held):
            out.append(f"⚠ group {_name(g)!r} picks more questions than it holds, so students get "
                       f"{len(held)}.")
    kept_groups, kept = {g.get("id") for g in groups}, {q.get("id") for q in qs}
    out += [f"⚠ REMOVES group {_name(g)!r}" for i, g in was.items() if i not in kept_groups]
    gone = [str(q.get("question_name") or f"question {i}") for i, q in were.items() if i not in kept]
    if gone:
        out.append(f"⚠ REMOVES {len(gone)} question(s) from the quiz: {', '.join(gone)}")
    if canvas is None:
        out.append("A question or group taken out of the file isn't named here until the next refresh.")
    return out


def _plan_groups(local: dict, canvas: dict, out: dict) -> None:
    mine, have = local["groups"], {g.get("id"): g for g in canvas.get("groups") or []}
    if not isinstance(mine, list) or not all(isinstance(g, dict) for g in mine):
        out["problems"].append("its groups aren't a list of groups.")
        return
    seen: set = set()
    for g in mine:
        gid = g.get("id")
        if gid is None:
            problem = _group_problem(g) or (_named_group(_name(g), mine)[1] and
                                            f"more than one group is named {_name(g)!r}. Give each its own name.")
            out["problems" if problem else "group_create"].append(problem or g)
        elif gid in seen:
            out["problems"].append(f"group id {gid} is in the file twice.")
        elif gid not in have:
            out["problems"].append(f"group id {gid} isn't in this quiz in Canvas. Take it out of the "
                                   "file, or remove its id to add it as new.")
        else:
            seen.add(gid)
            if "assessment_question_bank_id" in g and \
                    g["assessment_question_bank_id"] != have[gid].get("assessment_question_bank_id"):
                out["not_sent"].append(f"another bank for group {_name(g)!r} (that's done with the bank tool)")
            if not _same({k: g[k] for k in GROUP_SETTINGS if g.get(k) is not None}, have[gid]):
                problem = _group_problem({**have[gid], **{k: v for k, v in g.items() if v is not None}})
                out["problems" if problem else "group_update"].append(problem or g)
    out["group_delete"] = [i for i in have if i not in seen]


def _target(q: dict, now, local: dict, canvas: dict) -> tuple:
    """(the group a question goes in, why it can't): a Canvas id, None for no group, or a
    new group from the file."""
    have = canvas.get("groups") or []
    if q.get("group"):
        listed = local["groups"] if isinstance(local.get("groups"), list) else have
        group, why = _named_group(q["group"], listed)
        if group is None:
            return None, why
        if group.get("assessment_question_bank_id") or group.get("bank"):
            return None, f"names the group {_name(group)!r}, which draws from a question bank."
        return (group["id"] if group.get("id") is not None else group), ""
    gid = q.get("quiz_group_id", now)
    if gid is not None and gid not in {g.get("id") for g in have}:
        return None, f"names a group this quiz doesn't have (quiz_group_id {gid})."
    return gid, ""


def nothing_to_do(plan: dict) -> bool:
    return not any(plan.values())


def plan(local: dict, canvas: dict) -> dict:
    """What an update does to make Canvas's questions match the file, question by
    question (decision 1): `update` (edited, or moved into a group), `create` (no id; added
    at the end), `delete` (an id taken out of the file); and `group_create`,
    `group_update`, `group_delete` the same way (#1115). `into` gives the group each
    question in `create` or `update` goes into, by id(question). `problems` stop the whole
    file before anything is sent; `not_sent` names what is left alone: the order (L58),
    taking a question out of a group, and a group's bank."""
    out: dict = {"update": [], "create": [], "delete": [], "problems": [], "not_sent": [],
                 "group_create": [], "group_update": [], "group_delete": [], "into": {}}
    qs = local.get("questions")
    if not isinstance(qs, list) or not all(isinstance(q, dict) for q in qs):
        out["problems"].append("its questions aren't a list of questions.")
        return out
    have = {q.get("id"): q for q in canvas.get("questions") or []}
    if local.get("groups") is not None:  # left out of a file written by hand: left alone
        _plan_groups(local, canvas, out)
    going = set(out["group_delete"])
    seen: set = set()
    for n, q in enumerate(qs, 1):
        qid = q.get("id")
        current = have[qid].get("quiz_group_id") if qid in have else None
        target, why = _target(q, current, local, canvas)
        if not why and not isinstance(target, dict) and (target in going or (
                target is None and current in going)):
            # Canvas deletes a group's questions with it.
            why = ("is in a group the file no longer has, and Canvas deletes a group's questions with "
                   "it. Put the question in another group, or keep the group.")
        if qid is None:
            if not q.get("question_type"):
                out["problems"].append(f"new question {n} has no question_type.")
            elif why:
                out["problems"].append(f"new question {n} {why}")
            else:
                out["create"].append(q)
                if target is not None:
                    out["into"][id(q)] = target
            continue
        if qid in seen:
            out["problems"].append(f"question id {qid} is in the file twice.")
            continue
        seen.add(qid)
        if qid not in have:
            out["problems"].append(f"question id {qid} isn't in this quiz in Canvas. Take it "
                                   f"out of the file, or remove its id to add it as new.")
            continue
        if why:
            out["problems"].append(f"question {n} {why}")
            continue
        if target is None and current is not None:
            out["not_sent"].append(f"taking question {n} out of its group (do that in Canvas)")
        moving = target is not None and target != current
        sent = _cleared(question(q), have[qid])
        if moving or not _same(sent, have[qid], kept_only=True):
            out["update"].append(sent)
            if moving:
                out["into"][id(sent)] = target
    out["delete"] = [i for i in have if i not in seen]
    order = [i for i in (q.get("id") for q in qs) if i in have]
    if order != [i for i in have if i in seen]:
        out["not_sent"].append("a change of order (Canvas's order stays)")
    return out

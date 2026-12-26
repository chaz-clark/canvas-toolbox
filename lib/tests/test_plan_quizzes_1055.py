"""#1055: one plan builds quizzes and their questions, unpublished. Real programs, a
stand-in for Canvas, fake data."""
import hashlib
import json
import re
import sys
from pathlib import Path

import pytest
from test_plan_results_1053 import C, _apply, _op, _plan, _run, canvas, course  # noqa: F401
from test_plan_resume_1054 import _again, _ended, _refused

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import canvas_quiz_questions as cqq  # noqa: E402


@pytest.fixture
def quizzes(canvas):  # noqa: F811
    """Canvas that creates, fills, places and publishes Classic Quizzes."""
    canvas.quizzes, canvas.questions, canvas.placed = [], {}, []
    answer = canvas.answer

    def more(method, path, body):
        if f"{method} {path}" in canvas.on:
            return answer(method, path, body)
        one, qs = re.fullmatch(rf"{C}/quizzes/(1\d+)", path), re.fullmatch(rf"{C}/quizzes/(\d+)/questions", path)
        mine = path == f"{C}/quizzes" or one or qs or path == f"{C}/modules/5/items"
        if not mine:
            return answer(method, path, body)
        if method != "GET":
            canvas.sent.append(f"{method} {path}")
        if path.endswith("/items"):
            if method == "POST":
                canvas.placed.append({"id": 1, "type": "Quiz", **json.loads(body)["module_item"]})
            return list(canvas.placed)
        if qs:
            have = canvas.questions.setdefault(int(qs[1]), [])
            if method == "GET":
                return list(have)
            q = json.loads(body)["question"]
            have.append({**q, "id": 100 + len(have), "answers": [
                {"id": n, "text": a["answer_text"], "weight": a["answer_weight"]} for n, a in enumerate(q["answers"])]})
            return have[-1]
        if one:
            quiz = next(q for q in canvas.quizzes if q["id"] == int(one[1]))
            if method == "PUT":
                quiz["published"] = b"quiz%5Bpublished%5D=true" in body
            return quiz
        if method == "POST":
            canvas.quizzes.append({"id": 10 + len(canvas.quizzes), "assignment_id": 90,
                                   **json.loads(body)["quiz"]})
            return canvas.quizzes[-1]
        return [canvas.quiz, *canvas.quizzes]
    canvas.answer = more
    return canvas


def _question(n):
    return {"question_name": f"Q{n}", "question_text": f"<p>What is {n}?</p>", "points_possible": 1,
            "question_type": "multiple_choice_question",
            "answers": [{"answer_text": f"It is {n}", "answer_weight": 100},
                        {"answer_text": "Something else", "answer_weight": 0}]}


def _build(root, name, questions=2, draft=None, module=False):
    """The two changes that build one quiz."""
    (root / f"{name}.json").write_text(json.dumps(
        {"kind": "quiz", "title": name, "description": "<p>Read week 1 first.</p>", "allowed_attempts": 2, **(draft or {})}))
    (root / f"{name}-questions.json").write_text(json.dumps({"questions": [_question(n) for n in range(questions)]}))
    sha = {f: hashlib.sha256((root / f).read_bytes()).hexdigest() for f in (f"{name}.json", f"{name}-questions.json")}
    place = ["--module-id", "5"] if module else []
    return [_op(f"make-{name}", "canvas_shell_create.py", ["--draft", f"{name}.json", *place, "--apply"], sha[f"{name}.json"]),
            _op(f"fill-{name}", "canvas_quiz_questions.py", ["--add", f"{name}-questions.json", "--title", name, "--apply"],
                sha[f"{name}-questions.json"], depends_on=[f"make-{name}"])]


def _publish(name):
    return _op(f"publish-{name}", "canvas_shell_create.py", ["--publish", "quiz", "--title", name, "--apply"],
               depends_on=[f"make-{name}", f"fill-{name}"])


def test_three_quizzes_with_questions_take_one_yes_and_stay_unpublished(course, quizzes):  # noqa: F811
    root, _ = course
    plan = [op for name in ("W1", "W2", "W3") for op in _build(root, name, module=name == "W1")]
    _, _, ended = _apply(root, quizzes, plan)
    assert ended == {op["id"]: ("done", None) for op in plan}
    assert [q["title"] for q in quizzes.quizzes] == ["W1", "W2", "W3"]
    assert not any(q["published"] for q in quizzes.quizzes)
    assert {k: len(v) for k, v in quizzes.questions.items()} == {10: 2, 11: 2, 12: 2}
    assert quizzes.placed[0]["content_id"] == 10
    quizzes.sent.clear()
    assert set(_ended(_again(root, quizzes)).values()) == {("done", "already_in_canvas")} and quizzes.sent == []


def test_the_preview_shows_every_question_and_publishing_is_its_own_line(course, quizzes):  # noqa: F811
    root, _ = course
    _plan(root, [*_build(root, "W1"), _publish("W1")])
    make, fill, publish = _run(root, quizzes)[1]["changes"]
    assert "unpublished" in make["action"] and "allowed attempts: 2" in make["contents"]
    assert fill["contents"][1] == "2. What is 1? (multiple choice, 1 pt; correct: It is 1)"
    assert publish["action"] == "PUBLISH the Classic Quiz 'W1', so students can see it."
    assert all(c["ready"] for c in (make, fill, publish)) and quizzes.sent == []
    assert _apply(root, quizzes, [*_build(root, "W1"), _publish("W1")])[2]["publish-W1"] == ("done", None)
    assert quizzes.quizzes[0]["published"]
    quizzes.sent.clear()
    assert set(_ended(_again(root, quizzes)).values()) == {("done", "already_in_canvas")} and quizzes.sent == []


def test_a_question_canvas_refuses_stops_there_and_the_rest_go_later(course, quizzes):  # noqa: F811
    root, _ = course
    plan = [*_build(root, "W1", questions=3), _publish("W1")]
    answer, tries = quizzes.answer, []

    def refusing(method, path, body):
        if method == "POST" and path.endswith("/questions"):
            tries.append(path)
            if len(tries) == 2:
                return (400, {"errors": "no"})
        return answer(method, path, body)
    quizzes.answer = refusing
    ended = _apply(root, quizzes, plan)[2]
    assert ended == {"make-W1": ("done", None), "fill-W1": ("unsure", "partly_landed"), "publish-W1": ("not_done", "not_tried")}
    assert not quizzes.quizzes[0]["published"] and len(quizzes.questions[10]) == 1
    quizzes.answer = answer
    assert _ended(_again(root, quizzes)) == {
        "make-W1": ("done", "already_in_canvas"), "fill-W1": ("done", None), "publish-W1": ("done", None)}
    assert [q["question_name"] for q in quizzes.questions[10]] == ["Q0", "Q1", "Q2"]


@pytest.mark.parametrize("landed", [True, False])
def test_a_quiz_whose_create_went_unanswered_is_never_made_twice(course, quizzes, landed):  # noqa: F811
    root, _ = course
    answer, dropped = quizzes.answer, []

    def dropping(method, path, body):
        if f"{method} {path}" == f"POST {C}/quizzes" and not dropped:
            dropped.append(1)
            if landed:
                answer(method, path, body)
            return "drop"
        return answer(method, path, body)
    quizzes.answer = dropping
    ended = _apply(root, quizzes, _build(root, "W1"))[2]
    if landed:
        assert ended == {"make-W1": ("done", "found_in_canvas"), "fill-W1": ("done", None)}
    else:
        assert ended == {"make-W1": ("not_done", "not_in_canvas"), "fill-W1": ("not_done", "not_tried")}
        assert {v[0] for v in _ended(_again(root, quizzes)).values()} == {"done"}
    assert len(quizzes.quizzes) == 1 and len(quizzes.questions[10]) == 2


def test_a_question_whose_add_went_unanswered_is_never_added_twice(course, quizzes):  # noqa: F811
    root, _ = course
    answer, dropped = quizzes.answer, []

    def dropping(method, path, body):
        got = answer(method, path, body)
        if method == "POST" and path.endswith("/questions") and not dropped:
            dropped.append(1)
            return "drop"  # it landed; the answer didn't come
        return got
    quizzes.answer = dropping
    assert _apply(root, quizzes, _build(root, "W1"))[2]["fill-W1"] == ("unsure", "partly_landed")
    assert {v[0] for v in _ended(_again(root, quizzes)).values()} == {"done"}
    assert [q["question_name"] for q in quizzes.questions[10]] == ["Q0", "Q1"]


def test_another_quiz_with_that_title_refuses_the_plan(course, quizzes):  # noqa: F811
    root, _ = course
    quizzes.quizzes.append({"id": 10, "title": "W1", "description": "Someone's own", "published": True})
    _plan(root, _build(root, "W1"))
    _run(root, quizzes)
    assert _refused(_again(root, quizzes)) == {"make-W1": "title_taken", "fill-W1": "already_published"}
    assert quizzes.sent == []


def test_a_quiz_made_since_the_review_refuses_the_plan(course, quizzes):  # noqa: F811
    root, _ = course
    _plan(root, _build(root, "W1"))
    _run(root, quizzes)
    quizzes.quizzes.append({"id": 10, "title": "W1", "description": "Someone's own", "published": False})
    assert _refused(_again(root, quizzes))["make-W1"] == "title_taken" and quizzes.sent == []


def test_a_quiz_with_other_questions_is_left_alone(course, quizzes):  # noqa: F811
    root, _ = course
    quizzes.quizzes.append({"id": 10, "title": "W1", "published": False})
    quizzes.questions[10] = [{"id": 1, "question_name": "Mine", "question_type": "essay_question"}]
    _plan(root, [{**_build(root, "W1")[1], "depends_on": []}])
    _run(root, quizzes)
    assert _refused(_again(root, quizzes)) == {"fill-W1": "other_questions"} and quizzes.sent == []


def test_updating_a_quiz_and_who_it_is_assigned_to_fit_in_one_plan():
    """Their fingerprints hold different things, so they can't share an item (#1054)."""
    import quiz_assign_to as qa
    assert qa._state({"id": 7}, [], True, [], [])["item"] == "Assign to:7"


@pytest.mark.parametrize("change, why", [
    (lambda ops: ops[0]["args"].insert(0, "--allow-enrolled"), "Unsupported operation argument"),
    (lambda ops: ops[1].update(depends_on=[]), "list make-W1 in depends_on"),
    (lambda ops: ops[0].update(args=["--publish", "assignment", "--title", "X", "--apply"], source_sha256=""), "publish one by its exact title"),
    (lambda ops: ops[1].update(args=["--update", "W1-questions.json"], source_sha256=""), "Unsupported operation argument"),
    (lambda ops: ops[0].update(source_sha256="0" * 64), "changed after review"),
])
def test_what_a_plan_with_a_new_quiz_refuses(course, quizzes, change, why):  # noqa: F811
    root, _ = course
    ops = _build(root, "W1")
    change(ops)
    _plan(root, ops)
    got = _run(root, quizzes)[1]
    assert got["kind"] == "plan_refused" and why in got["reason"]["message"]


@pytest.mark.parametrize("draft", [{"kind": "assignment"}, {"scoring_policy": "keep_latest", "allowed_attempts": 1}])
def test_a_draft_that_cant_be_created_is_refused_in_the_preview(course, quizzes, draft):  # noqa: F811
    root, _ = course
    _plan(root, _build(root, "W1", draft=draft))
    assert _run(root, quizzes)[1]["reason"]["code"] == "invalid_value"


@pytest.mark.parametrize("data", [
    {}, {"questions": []}, {"questions": [_question(1), _question(1)]}, {"questions": [{**_question(1), "id": 5}]},
    {"questions": [{**_question(1), "question_type": "guess"}]}, {"questions": [{**_question(1), "question_text": " "}]},
    {"questions": [_question(1)], "groups": [{"name": "g"}]}])
def test_questions_that_cant_be_added_as_written(data):
    assert cqq.check_new_questions(data)
    assert not cqq.check_new_questions({"questions": [_question(1), _question(2)]})

"""#1178: in a course with students, one yes covers a whole plan, except publishing. Real
programs, a stand-in for Canvas, fake data."""
import hashlib
import json
import sys
from pathlib import Path

import pytest
from test_plan_results_1053 import C, _op, _plan, _run, canvas, course  # noqa: F401

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import _plan_look as pl  # noqa: E402
import canvas_change_plan as cp  # noqa: E402


@pytest.fixture
def taught(course, canvas):  # noqa: F811
    canvas.on[f"GET {C}"] = {"id": 1234, "name": "ABC 101", "total_students": 2, "syllabus_body": "<p>old</p>",
                             "workflow_state": "available"}
    return course


def _apply(root, canvas, *more):  # noqa: F811
    sha = hashlib.sha256((root / "plan.yaml").read_bytes()).hexdigest()
    return _run(root, canvas, "--apply", "--sha256", sha, *more)[1]


def _ended(got):
    assert got["kind"] == "plan_result", got
    return {c["id"]: (c["result"], (c["reason"] or {}).get("code")) for c in got["changes"]}


ASK = ("ABC 101 has 2 students in it. They'll see changes to published work right away, and changes to "
       "unpublished work once it's published. Make {} anyway?")


def test_one_question_and_one_yes_cover_the_plan(taught, canvas):  # noqa: F811
    root, ops = taught
    _plan(root, [ops["page-1"], ops["page-2"], ops["quiz"]])
    assert _run(root, canvas)[1]["question"] == ASK.format("these 3 changes")
    assert set(_ended(_apply(root, canvas, "--allow-enrolled")).values()) == {("done", None)}


def test_without_that_yes_nothing_is_sent(taught, canvas):  # noqa: F811
    root, ops = taught
    _plan(root, [ops["page-1"]])
    _run(root, canvas)
    got = _apply(root, canvas)
    assert got["reason"]["code"] == "course_has_students" and ASK.format("this change") in got["reason"]["message"]
    assert canvas.sent == []


def test_publishing_isnt_part_of_the_yes(taught, canvas):  # noqa: F811
    root, ops = taught
    canvas.pages["p1"]["published"] = False  # the course folder has it published
    after = {**ops["quiz"], "depends_on": ["page-1"]}
    _plan(root, [ops["page-1"], ops["page-2"], after])
    preview = _run(root, canvas)[1]
    assert preview["question"] == ASK.format("this change")
    assert [(c["reason"] or {}).get("code") for c in preview["changes"]] == [
        "asks_on_its_own", None, "waits_for_publishing"]
    assert _ended(_apply(root, canvas, "--allow-enrolled")) == {
        "page-1": ("not_done", "asks_on_its_own"), "page-2": ("done", None), "quiz": ("not_done", "waits_for_publishing")}
    assert not canvas.pages["p1"]["published"] and [s for s in canvas.sent if "p2" not in s] == []


def test_a_publish_line_isnt_part_of_the_yes(taught, canvas):  # noqa: F811
    root, ops = taught
    canvas.quiz["published"] = False
    _plan(root, [ops["page-1"], _op("publish", "canvas_shell_create.py",
                                    ["--publish", "quiz", "--title", "Quiz A", "--apply"])])
    _run(root, canvas)
    got = _ended(_apply(root, canvas, "--allow-enrolled"))
    assert got == {"page-1": ("done", None), "publish": ("not_done", "asks_on_its_own")}
    assert not canvas.quiz["published"]


def test_a_course_nobody_could_check_still_stops(taught, canvas):  # noqa: F811
    root, ops = taught
    _plan(root, [ops["page-1"]])
    _run(root, canvas)
    canvas.on[f"GET {C}"] = (403, {"errors": []})
    _apply(root, canvas, "--allow-enrolled")
    assert canvas.sent == []


def test_a_course_checked_by_the_plan_but_not_by_its_change_still_stops(taught, canvas):  # noqa: F811
    root, ops = taught
    _plan(root, [ops["page-1"]])
    _run(root, canvas)
    fine, asked = canvas.on[f"GET {C}"], []
    real = canvas.answer

    def answer(method, path, body):
        if path == C:
            asked.append(path)
            return fine if len(asked) < 3 else (403, {"errors": []})  # the look, the plan, then the change
        return real(method, path, body)
    canvas.answer = answer
    _apply(root, canvas, "--allow-enrolled")
    assert len(asked) >= 3 and canvas.sent == []


def test_a_course_section_that_gets_updates_is_said(taught, canvas):  # noqa: F811
    root, ops = taught
    canvas.on[f"GET {C}/blueprint_subscriptions"] = [{"id": 1}]
    _plan(root, [ops["page-1"]])
    assert "gets updates from the Blueprint, so a later update could replace what you change. Make this change" in \
        _run(root, canvas)[1]["question"]


def test_a_course_without_students_asks_nothing_more(course, canvas):  # noqa: F811
    root, ops = course
    canvas.pages["p1"]["published"] = False
    _plan(root, [ops["page-1"]])
    assert "question" not in _run(root, canvas)[1]
    assert _ended(_apply(root, canvas)) == {"page-1": ("done", None)}


def test_the_preview_in_words(taught, canvas):  # noqa: F811
    root, ops = taught
    canvas.pages["p1"]["published"] = False
    _plan(root, [ops["page-1"], ops["page-2"]])
    said = _run(root, canvas, words=True)[1]
    assert said.index("has 2 students in it") < said.index("SHA-256")  # once at the top, and in the question
    assert said.count("has 2 students in it") == 2 and "AGENT: end the plan with this question" in said
    assert "Not part of a yes to this plan: page-1 (" in said


def test_a_first_home_page_isnt_part_of_the_yes(taught, canvas):  # noqa: F811
    root, ops = taught
    (root / "canvas-copy" / "homepage.html").write_text("<p>hi</p>")
    canvas.on[f"GET {C}/front_page"] = (404, {"errors": []})
    _plan(root, [ops["page-1"], _op("home", "canvas_sync.py", ["--update", "canvas-copy/homepage.html"],
                                    hashlib.sha256(b"<p>hi</p>").hexdigest())])
    _run(root, canvas)
    got = _ended(_apply(root, canvas, "--allow-enrolled"))
    assert got == {"page-1": ("done", None), "home": ("not_done", "asks_on_its_own")}
    assert not [s for s in canvas.sent if "p1" not in s]


def test_a_quiz_nobody_is_assigned_isnt_given_its_first_students(taught, canvas):  # noqa: F811
    root, ops = taught
    canvas.quiz["only_visible_to_overrides"] = True
    _plan(root, [ops["quiz"]])
    preview = _run(root, canvas)[1]
    assert "question" not in preview and "2 students" in preview["about_the_course"]
    assert _ended(_apply(root, canvas, "--allow-enrolled")) == {"quiz": ("not_done", "asks_on_its_own")}
    assert canvas.sent == []


@pytest.mark.parametrize("kind", ["Assignment", "Discussion", "Quiz", "NewQuiz"])
def test_a_file_that_publishes_is_known(kind):
    now = {True: json.dumps({"published": True}), False: json.dumps({"published": False}), None: "{}"}
    assert pl._publishes(kind, {}, {"published": True}, None, now[False])
    assert pl._publishes(kind, {"publish": True}, {"published": False}, None, now[False])
    assert pl._publishes(kind, {}, {"published": True}, None, now[None])  # Canvas didn't say
    assert not pl._publishes(kind, {}, {"published": True}, None, now[True])
    assert not pl._publishes(kind, {}, {"published": False}, None, now[False])


def test_a_change_nobody_can_tell_asks_on_its_own():
    change = {"id": "a", "tool": "canvas_sync.py", "args": ["--update", "canvas-copy/a.json"], "depends_on": []}
    assert cp._asks_alone([change], {"a": dict(pl.LATER)}, []) == {"a": "asks_on_its_own"}
    assert cp._asks_alone([change], {}, []) == {"a": "asks_on_its_own"}
    bank = {**change, "args": ["--update", "canvas-copy/a.bank.xml"]}
    assert cp._asks_alone([bank], {}, []) == {}


def test_publishing_is_asked_in_its_own_message(taught, canvas):  # noqa: F811
    """In Codex, one yes answered the dates question and the publishing question beside it. An
    assignment's publishing is never a line of the plan, so every plan's question says it."""
    from canvas_course_guard import PUBLISH_APART
    root, ops = taught
    _plan(root, [ops["page-1"]])
    assert PUBLISH_APART in _run(root, canvas, words=True)[1]

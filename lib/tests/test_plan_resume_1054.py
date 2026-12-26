"""#1054: a plan stops when the course changed since it was reviewed, and applied again
continues with only what isn't in Canvas. Real programs, a stand-in for Canvas, fake data."""
import hashlib
import json
import sys
from pathlib import Path

import pytest
from test_plan_results_1053 import C, _apply, _plan, _run, canvas, course  # noqa: F401

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import _plan_look as pl  # noqa: E402


def _again(root, canvas):  # noqa: F811
    """Apply the same reviewed plan, with no new review."""
    sha = hashlib.sha256((root / "plan.yaml").read_bytes()).hexdigest()
    return _run(root, canvas, "--apply", "--sha256", sha)[1]


def _ended(got):
    assert got["kind"] == "plan_result", got
    return {c["id"]: (c["result"], (c["reason"] or {}).get("code")) for c in got["changes"]}


def _refused(got):
    assert got["kind"] == "plan_refused", got
    return {c["id"]: c["reason"]["code"] for c in got["changes"]}


def test_the_preview_says_what_canvas_has_and_sends_nothing(course, canvas):  # noqa: F811
    root, ops = course
    canvas.pages["p2"]["body"] = "<p>new 2</p>"
    _plan(root, list(ops.values()))
    changes = {c["id"]: c for c in _run(root, canvas)[1]["changes"]}
    assert changes["page-1"]["ready"] and changes["page-1"]["reason"] is None
    assert changes["page-2"]["ready"] and changes["page-2"]["reason"]["code"] == "already_in_canvas"
    canvas.pages["p1"]["body"] = "<p>someone's fix</p>"
    page = _run(root, canvas)[1]["changes"][0]
    assert not page["ready"] and page["reason"]["code"] == "changed_in_canvas"
    assert canvas.sent == []


def test_a_plan_is_refused_whole_when_an_item_changed_since(course, canvas):  # noqa: F811
    root, ops = course
    _plan(root, [ops["page-1"], ops["quiz"]])
    _run(root, canvas)
    canvas.overrides.append({"id": 9, "course_section_id": 999})  # someone assigned it to a section
    assert _refused(_again(root, canvas)) == {"quiz": "changed_since_plan"}
    assert canvas.sent == []  # not even page-1, which was fine
    _run(root, canvas)  # previewing the same plan again isn't a new yes
    assert _refused(_again(root, canvas)) == {"quiz": "changed_since_plan"}
    ops["quiz"]["before"] = "One section has it."  # the plan now says what's there
    assert _apply(root, canvas, [ops["page-1"], ops["quiz"]])[2] == {
        "page-1": ("done", None), "quiz": ("done", None)}


def test_a_changed_plan_needs_a_new_yes(course, canvas):  # noqa: F811
    root, ops = course
    _plan(root, [ops["page-1"]])
    _run(root, canvas)
    sha = hashlib.sha256((root / "plan.yaml").read_bytes()).hexdigest()
    _plan(root, [ops["page-1"], ops["page-2"]])
    got = _run(root, canvas, "--apply", "--sha256", sha)[1]
    assert got["reason"]["code"] == "plan_changed" and canvas.sent == []


def test_a_plan_never_previewed_is_refused(course, canvas):  # noqa: F811
    root, ops = course
    _plan(root, [ops["page-1"]])
    assert _refused(_again(root, canvas)) == {"page-1": "not_previewed"} and canvas.sent == []


def test_a_stopped_plan_continues_with_what_isnt_there(course, canvas):  # noqa: F811
    root, ops = course
    canvas.on[f"PUT {C}/pages/p2"] = (403, {"errors": "no"})
    _, _, ended = _apply(root, canvas, [ops["page-1"], ops["syllabus"], ops["page-2"], ops["quiz"]])
    assert ended["page-2"] == ("not_done", "canvas_refused") and ended["quiz"] == ("not_done", "not_tried")
    canvas.on.clear()
    canvas.sent.clear()
    assert _ended(_again(root, canvas)) == {
        "page-1": ("done", "already_in_canvas"), "syllabus": ("done", "already_in_canvas"),
        "page-2": ("done", None), "quiz": ("done", None)}
    assert canvas.sent == [f"PUT {C}/pages/p2", f"PUT {C}/quizzes/7", f"POST {C}/assignments/overrides"]


def test_a_quiz_partly_set_gets_only_the_rest(course, canvas):  # noqa: F811
    root, ops = course
    canvas.on[f"POST {C}/assignments/overrides"] = (403, {"errors": "no"})
    assert _apply(root, canvas, [ops["quiz"]])[2] == {"quiz": ("unsure", "partly_landed")}
    canvas.on.clear()
    assert _ended(_again(root, canvas)) == {"quiz": ("done", None)}
    canvas.sent.clear()
    assert _ended(_again(root, canvas)) == {"quiz": ("done", "already_in_canvas")}
    assert canvas.sent == [] and len(canvas.overrides) == 1


def test_two_changes_to_one_quiz_resume(course, canvas):  # noqa: F811
    """The first change is this plan's own; it doesn't count as the course changing."""
    root, ops = course
    second = {**ops["quiz"], "id": "quiz-2",
              "args": ["--title", "Quiz A", "--section-id", "457", "--apply"]}
    canvas.on[f"PUT {C}/pages/p1"] = (403, {"errors": "no"})
    _apply(root, canvas, [ops["quiz"], ops["page-1"], second])
    canvas.on.clear()
    assert _ended(_again(root, canvas)) == {
        "quiz": ("done", "already_in_canvas"), "page-1": ("done", None), "quiz-2": ("unsure", "not_confirmed")}


def _clear_then_add(ops):
    clear = {**ops["quiz"], "id": "clear", "args": ["--title", "Quiz A", "--clear", "--apply"]}
    return [clear, ops["quiz"]]


def test_narrowing_a_quiz_clears_it_then_adds_the_section_back(course, canvas):  # noqa: F811
    """The section is there before the clear, so it must still be added after it."""
    root, ops = course
    canvas.quiz["only_visible_to_overrides"] = True
    canvas.overrides += [{"id": 5, "course_section_id": 456}, {"id": 6, "course_section_id": 457}]
    answer = canvas.answer

    def deleting(method, path, body):
        if method == "DELETE":
            canvas.sent.append(f"{method} {path}")
            canvas.overrides[:] = [o for o in canvas.overrides if not path.endswith(f"/{o['id']}")]
            return {}
        return answer(method, path, body)
    canvas.answer = deleting
    canvas.on[f"PUT {C}/pages/p1"] = (403, {"errors": "no"})
    plan = [*_clear_then_add(ops), ops["page-1"]]
    assert _apply(root, canvas, plan)[2] == {
        "clear": ("done", None), "quiz": ("done", None), "page-1": ("not_done", "canvas_refused")}
    assert [o["course_section_id"] for o in canvas.overrides] == [456]
    canvas.on.clear()  # the finished clear isn't run again
    assert _ended(_again(root, canvas)) == {
        "clear": ("done", "already_in_canvas"), "quiz": ("done", "already_in_canvas"), "page-1": ("done", None)}
    assert [o["course_section_id"] for o in canvas.overrides] == [456]


def test_someone_elses_change_during_a_run_isnt_taken_for_the_plans(course, canvas):  # noqa: F811
    root, ops = course
    second = {**ops["quiz"], "id": "clear", "args": ["--title", "Quiz A", "--clear", "--apply"]}
    answer = canvas.answer

    def meanwhile(method, path, body):
        if f"{method} {path}" == f"PUT {C}/pages/p1":
            canvas.overrides.append({"id": 9, "course_section_id": 999})
            return (403, {"errors": "no"})
        return answer(method, path, body)
    canvas.answer = meanwhile
    _apply(root, canvas, [ops["quiz"], ops["page-1"], second])
    canvas.answer = answer
    canvas.sent.clear()
    assert _refused(_again(root, canvas))["clear"] == "changed_since_plan" and canvas.sent == []


def test_a_page_unpublished_since_the_review_isnt_published_again(course, canvas):  # noqa: F811
    root, ops = course
    _plan(root, [ops["page-1"]])
    _run(root, canvas)
    canvas.pages["p1"]["published"] = False
    assert _refused(_again(root, canvas)) == {"page-1": "changed_since_plan"} and canvas.sent == []


def test_a_new_due_date_on_an_assign_to_card_counts_as_a_change(course, canvas):  # noqa: F811
    root, ops = course
    canvas.overrides.append({"id": 5, "course_section_id": 1})
    _plan(root, _clear_then_add(ops)[:1])
    _run(root, canvas)
    canvas.overrides[0]["due_at"] = "2027-01-05T00:00:00Z"
    assert _refused(_again(root, canvas)) == {"clear": "changed_since_plan"} and canvas.sent == []


def test_a_file_the_update_rewrote_doesnt_block_the_rest(course, canvas, monkeypatch):  # noqa: F811
    root, ops = course
    _plan(root, [ops["page-1"], ops["page-2"]])
    _run(root, canvas)
    page = root / "canvas-copy" / "p1.html"
    page.write_text("<p>new 1</p>\n")
    assert _again(root, canvas)["reason"]["code"] == "file_changed"  # an edit after the review
    saved = next((root / ".canvas" / "plans").glob("*.json"))
    data = json.loads(saved.read_text())
    data["files"]["page-1"] = hashlib.sha256(page.read_bytes()).hexdigest()  # the update's own
    saved.write_text(json.dumps(data))
    assert _again(root, canvas)["kind"] == "plan_result"


def test_a_quiz_left_unpublished_isnt_done(tmp_path, monkeypatch):
    cs, path = pl.cs, tmp_path / "q.questions.json"
    path.write_text('{"canvas_quiz_id": 7, "questions": [], "groups": []}')
    monkeypatch.setattr(cs, "_pull_quiz_questions", lambda *a: json.loads(path.read_text()))
    assert pl._questions(path, {"canvas_id": 7})["there"]
    assert not pl._questions(path, {"canvas_id": 7, cs._HIDDEN_MARK: "Quiz A is unpublished"})["there"]


@pytest.mark.parametrize("canvas_has, want, sent_again", [
    ('<p data-api-endpoint="x">new 1</p>\n', ("done", "found_in_canvas"), 0),  # it landed
    ("<p>old</p>", ("not_done", "not_in_canvas"), 1),  # it didn't
    ("<p>new 1, tidied</p>", ("unsure", "connection_dropped"), 0),  # can't tell
])
def test_an_unsure_change_is_read_back(course, canvas, canvas_has, want, sent_again):  # noqa: F811
    root, ops = course
    answer = canvas.answer

    def dropping(method, path, body):
        if f"{method} {path}" == f"PUT {C}/pages/p1" and dropped:
            canvas.pages["p1"]["body"] = canvas_has
            canvas.sent.append(f"{method} {path}")
            return ["then", (403, {})] if len(canvas.sent) > 1 else "drop"
        return answer(method, path, body)
    dropped, canvas.answer = [True], dropping
    ended = _apply(root, canvas, [ops["page-1"], ops["page-2"]])[2]
    assert ended["page-1"] == want
    assert ended["page-2"] == (("done", None) if want[0] == "done" else ("not_done", "not_tried"))
    dropped.clear()
    canvas.sent.clear()
    got = _again(root, canvas)
    assert canvas.sent.count(f"PUT {C}/pages/p1") == sent_again
    if want[0] == "unsure":
        assert _refused(got) == {"page-1": "changed_since_plan"}
    else:
        assert {v[0] for v in _ended(got).values()} == {"done"}


def test_canvas_not_readable_sends_nothing(course, canvas):  # noqa: F811
    root, ops = course
    _plan(root, [ops["page-1"], ops["page-2"]])
    _run(root, canvas)
    canvas.on[f"GET {C}/pages/p2"] = (500, {})
    assert _refused(_again(root, canvas)) == {"page-2": "canvas_unreachable"} and canvas.sent == []


def test_what_was_found_in_canvas_is_recorded_so_the_next_update_agrees(course, canvas):  # noqa: F811
    root, ops = course
    canvas.pages["p1"]["body"] = "<p>new 1</p>"
    _apply(root, canvas, [ops["page-1"]])
    entry = json.loads((root / ".canvas" / "index.json").read_text())["files"]["canvas-copy/p1.html"]
    assert entry["hash"] != "refreshed" and canvas.sent == []


@pytest.mark.parametrize("ours, theirs, same", [
    ("<p>a <b>x</b></p>", "<p>a <b>x</b></p>\n", True),
    ('<a href="/c/1">x</a>', '<a href="/c/1" data-api-endpoint="e">x</a>', True),
    ('<a href="/c/1">x</a>', '<a href="/c/2">x</a>', False),
    ("<p>a<b>x</b></p>", "<p>a</p><b>x</b>", False),
    ("<p>a</p><!-- note -->", "<p>a</p>", False),
    ("<pre>if x:\n    y</pre>", "<pre>if x:\n  y</pre>", False),  # a code sample's indentation
    ("see <b>this</b>", "see<b>this</b>", False),
])
def test_same_html(ours, theirs, same):
    assert pl.same_html(ours, theirs) is same


@pytest.mark.parametrize("ours, theirs, same", [
    ({"name": "A", "due_at": "2027-01-05T00:00:00Z"}, {"name": "A", "due_at": "2027-01-05T00:00:00+00:00"}, True),
    ({"points_possible": 0}, {"points_possible": None}, False),
    ({"peer_reviews": False}, {}, True),
    ({"new_setting": 1}, {}, False),
    ({"name": "A", "assign_to": [1]}, {"name": "A", "assign_to": []}, False),
    ({"description": None}, {"description": ""}, True),
])
def test_same_fields(ours, theirs, same):
    assert pl.same_fields(ours, theirs) is same


def test_course_settings_already_there_and_an_edit_that_cant_be_sent(tmp_path, monkeypatch):
    cs, path = pl.cs, tmp_path / "_course.json"
    rec = {"name": "Fake", "start_at": None, "late_policy": {"late_submission_deduction": 0.0}}
    now = {**rec, "late_policy": {"late_submission_deduction": 10.0}}
    monkeypatch.setattr(cs, "_canvas_course_now", lambda: {**now, "grading_standard_id": None})
    path.write_text(json.dumps(now))
    index = {"course": now, "course_hash": cs._course_pushable_hash(path)}
    assert pl._course(path, index)["there"]  # sent by an earlier run
    index = {"course": rec, "course_hash": "refreshed"}
    path.write_text(json.dumps({**now, "name": "Another"}))
    assert not pl._course(path, index)["there"]

"""#1057: rubric_clone_without_criterion --json. A move is done only when Canvas, read
again afterwards, shows the assignment on the copy."""
from __future__ import annotations

import json
import sys

import pytest
from test_rubric_clone_without_criterion import ARGS, RUBRIC, _R, canvas, rc  # noqa: F401

COPY, A, B = "rubric-copy", "assignment-102", "assignment-103"


@pytest.fixture
def run(canvas, capsys):  # noqa: F811
    def go(*extra, args=ARGS):
        code: object = "crashed"
        try:
            with rc._out.running("rubric_clone_without_criterion.py", rc._REASONS):
                code = rc.main([*args, *extra])
        except SystemExit as e:
            code = e.code
        except Exception:  # noqa: BLE001 — a crash still prints its JSON
            pass
        out, err = capsys.readouterr()
        return code, (json.loads(out) if "--json" in extra else out), err
    return go


def _ended(data):
    return {c["id"]: (c["result"], (c["reason"] or {}).get("code")) for c in data["changes"]}


def _fail_checks(monkeypatch, *aids):
    """Canvas can't be read for these assignments once something was sent."""
    real = rc._get
    monkeypatch.setattr(rc, "_get", lambda url, h, p=None: (
        _R(500, {}).raise_for_status() if url.rsplit("/", 1)[1] in aids else real(url, h, p)))


def test_a_preview_and_its_result_list_the_same_changes(run, canvas):  # noqa: F811
    code, seen, err = run("--json")
    assert (code, seen["kind"], canvas["posts"]) == (0, "change_preview", []) and "Preview only" in err
    assert [c["id"] for c in seen["changes"]] == [COPY, A, B]
    assert (seen["changes"][1]["before"], seen["changes"][1]["expected"]) == (
        "Shared", "Shared (without Peer feedback)")
    code, data, _err = run("--apply", "--json")
    assert (code, data["kind"]) == (0, "change_result")
    assert _ended(data) == dict.fromkeys((COPY, A, B), ("done", None))
    code, data, _err = run("--apply", "--json", args=["--rubric-id", "9", "--drop", "Peer feedback",
                                                      "--move", "102,101"])
    assert _ended(data) == {"assignment-101": ("done", None)}
    assert [n["code"] for n in data["notices"]] == ["copy_reused"]


def test_a_refused_move_and_a_refused_copy(run, canvas):  # noqa: F811
    canvas["refuse"] = {103}
    code, data, _err = run("--apply", "--json")
    assert code == 1 and _ended(data) == {COPY: ("done", None), A: ("done", None),
                                          B: ("not_done", "canvas_refused")}
    canvas["shows"], canvas["rubrics"], canvas["refuse"] = {101: 9, 102: 9, 103: 9}, [], {102}
    code, data, _err = run("--apply", "--json")
    assert code == 2 and _ended(data) == {COPY: ("not_done", "canvas_refused"),
                                          A: ("not_done", "canvas_refused"), B: ("not_done", "not_tried")}


def test_a_lost_reply_leaves_the_copy_and_its_first_assignment_unsure(run, monkeypatch):
    def dropped(url, **k):
        raise rc.requests.exceptions.ReadTimeout("dropped")
    monkeypatch.setattr(rc.requests, "post", dropped)
    code, data, _err = run("--apply", "--json")
    lost = ("unsure", "connection_dropped")
    assert code == 1 and _ended(data) == {COPY: lost, A: lost, B: ("not_done", "not_tried")}


def test_an_answer_without_the_copys_id_is_unsure(run, monkeypatch):
    monkeypatch.setattr(rc.requests, "post", lambda url, **k: _R(200, {}))
    _code, data, _err = run("--apply", "--json")
    assert _ended(data)[COPY] == ("unsure", "not_confirmed")


def test_a_move_canvas_accepted_but_doesnt_show(run, canvas, monkeypatch):  # noqa: F811
    real = rc.requests.post

    def ignored(url, **k):
        got = real(url, **k)
        canvas["shows"][103] = 9
        return got
    monkeypatch.setattr(rc.requests, "post", ignored)
    code, data, _err = run("--apply", "--json")
    assert code == 1 and _ended(data)[B] == ("not_done", "not_in_canvas")


def test_a_lost_first_try_isnt_a_refusal(run, canvas, monkeypatch):  # noqa: F811
    real, tries = rc.requests.post, []

    def lands_then_busy(url, **k):
        if not url.endswith("/rubric_associations"):
            return real(url, **k)
        tries.append(url)
        if len(tries) == 1:
            real(url, **k)
            raise rc.requests.exceptions.ReadTimeout("dropped")
        busy = _R(429, {})
        busy.headers = {}
        return busy
    monkeypatch.setattr(rc.requests, "post", lands_then_busy)
    monkeypatch.setattr(rc._cr.time, "sleep", lambda s: None)
    _fail_checks(monkeypatch, "103")
    assert _ended(run("--apply", "--json")[1])[B] == ("unsure", "connection_dropped")


def test_a_busy_canvas_isnt_a_refusal(run, monkeypatch):
    real = rc.requests.post
    busy = _R(429, {})
    busy.headers = {}
    monkeypatch.setattr(rc._cr.time, "sleep", lambda s: None)
    monkeypatch.setattr(rc.requests, "post", lambda url, **k: (
        real(url, **k) if url.endswith("/rubrics") else busy))
    assert _ended(run("--apply", "--json")[1])[B] == ("not_done", "canvas_busy")


@pytest.mark.parametrize("answer", ["busy", "unreachable"])
def test_a_copy_that_never_reached_canvas(run, monkeypatch, answer):
    def post(url, **k):
        if answer == "unreachable":
            raise rc.requests.exceptions.ConnectTimeout("fake")
        busy = _R(429, {})
        busy.headers = {}
        return busy
    monkeypatch.setattr(rc._cr.time, "sleep", lambda s: None)
    monkeypatch.setattr(rc.requests, "post", post)
    data = run("--apply", "--json")[1]
    assert _ended(data) == {COPY: ("not_done", "canvas_busy"), A: ("not_done", "canvas_busy"),
                            B: ("not_done", "not_tried")}


def test_what_cant_be_checked_is_unsure(run, monkeypatch):
    _fail_checks(monkeypatch, "103", "101")
    code, data, _err = run("--apply", "--json")
    assert code == 1 and _ended(data)[B] == ("unsure", "not_confirmed")
    assert "others_not_checked" in [n["code"] for n in data["notices"]]


def test_an_assignment_that_was_to_stay_but_moved_is_a_notice(run, canvas, monkeypatch):  # noqa: F811
    real = rc.requests.post

    def moves_another(url, **k):
        got = real(url, **k)
        canvas["shows"][101] = 77
        return got
    monkeypatch.setattr(rc.requests, "post", moves_another)
    code, data, _err = run("--apply", "--json")
    assert code == 1 and [n["code"] for n in data["notices"]] == ["other_assignment_differs"]


def test_refusals_say_why(run, canvas, monkeypatch):  # noqa: F811
    canvas["scored"] = {103: 4}
    code, data, _err = run("--apply", "--json")
    assert (code, data["kind"], data["reason"]["code"]) == (2, "change_refused", "already_scored")
    assert [c["ready"] for c in data["changes"]] == [True, True, False]
    for args, why in ((["--rubric-id", "9", "--drop", "Nope", "--move", "102"], "criterion_unusable"),
                      (["--rubric-id", "9", "--drop", "Peer feedback", "--move", "555"], "not_on_rubric"),
                      (["--rubric-id", "9", "--drop", "Peer feedback", "--move", "x"], "assignments_unclear")):
        code, data, _err = run("--apply", "--json", args=args)
        assert (code, data["reason"]["code"]) == (2, why)
    monkeypatch.setattr(rc, "guard_enforce", lambda *a, **k: sys.exit(2))
    assert run("--apply", "--json")[1]["reason"]["code"] == "course_refused"
    assert canvas["posts"] == []


def test_the_messages_are_the_same_on_stderr(run):
    assert run()[1] == run("--json")[2]

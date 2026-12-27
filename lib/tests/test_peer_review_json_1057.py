"""#1057: peer_review_assign --json. A pairing is done only when Canvas, read again
afterwards, has it; students are Canvas user ids, never names."""
from __future__ import annotations

import json
import sys

import pytest
from test_peer_review_assign import _IDS, _NAMES, _Canvas, pra


@pytest.fixture
def run(monkeypatch, capsys):
    def go(*extra, canvas=None, guard=lambda **k: None):
        canvas = canvas or _Canvas()
        for name, value in (("CANVAS_API_TOKEN", "t"), ("CANVAS_BASE_URL", "https://x"),
                            ("_get_all", canvas.get_all), ("_post", canvas.post)):
            monkeypatch.setattr(pra, name, value)
        monkeypatch.setattr(pra.guard, "enforce", guard)
        monkeypatch.setattr(sys, "argv", ["peer_review_assign.py", "--course-id", "1",
                                          "--assignment-id", "5", "--group-set-id", "3", *extra])
        code = None
        try:
            with pra._out.running("peer_review_assign.py", pra._REASONS):
                code = pra.main()
        except (SystemExit, KeyboardInterrupt) as e:
            code = getattr(e, "code", "stopped")
        out, err = capsys.readouterr()
        assert not any(n in out for n in _NAMES)
        return code, (json.loads(out) if out and "--json" in extra else out), err, canvas
    return go


def _ended(data):
    return [(c["result"], (c["reason"] or {}).get("code")) for c in data["changes"]]


def test_a_preview_and_its_result_list_the_same_pairings(run):
    code, seen, err, canvas = run("--json")
    assert (code, seen["kind"], canvas.posts) == (0, "change_preview", []) and "DRY RUN" in err
    assert (seen["course_id"], seen["assignment_id"]) == ("1", "5")
    code, data, _err, _c = run("--apply", "--json")
    assert (code, data["kind"], _ended(data)) == (0, "change_result", [("done", None)] * 6)
    assert [c["id"] for c in data["changes"]] == [c["id"] for c in seen["changes"]]
    assert f"{_IDS[0]}-reviews-{_IDS[1]}" in [c["id"] for c in seen["changes"]]


@pytest.mark.parametrize("canvas,ended", [
    (_Canvas(post_ok=False), ("not_done", "canvas_refused")),
    (_Canvas(readback=False), ("not_done", "not_in_canvas"))])
def test_a_pairing_canvas_doesnt_have_isnt_done(run, canvas, ended):
    code, data, _err, _c = run("--apply", "--json", canvas=canvas)
    assert code == 1 and _ended(data) == [ended] * 6


def _no_answer(canvas, lands):
    real = canvas.post

    def post(endpoint, form):
        if lands:
            real(endpoint, form)
        return False, f"{pra.NO_ANSWER} (the reply was lost)"
    canvas.post = post
    return canvas


def test_a_lost_reply_is_settled_by_reading_canvas(run):
    _code, data, _err, _c = run("--apply", "--json", canvas=_no_answer(_Canvas(), lands=True))
    assert _ended(data) == [("done", "found_in_canvas")] * 3 + [("not_done", "not_tried")] * 3
    _code, data, _err, _c = run("--apply", "--json", canvas=_no_answer(_Canvas(), lands=False))
    assert _ended(data) == [("not_done", "not_in_canvas")] * 3 + [("not_done", "not_tried")] * 3


def test_when_the_pairings_cant_be_read_back_nothing_is_called_done(run):
    canvas = _Canvas()
    real = canvas.get_all
    canvas.get_all = lambda ep, p=None: None if canvas.posts and ep.endswith("/peer_reviews") else real(ep, p)
    code, data, _err, _c = run("--apply", "--json", canvas=canvas)
    assert code == 1 and _ended(data) == [("unsure", "not_confirmed")] * 6


def test_a_server_error_isnt_a_refusal(run):
    canvas = _Canvas()
    real, reads = canvas.post, canvas.get_all

    def lands(endpoint, form):
        real(endpoint, form)
        return False, "HTTP 500"
    canvas.post = lands
    canvas.get_all = lambda ep, p=None: None if canvas.posts and ep.endswith("/peer_reviews") else reads(ep, p)
    assert set(_ended(run("--apply", "--json", canvas=canvas)[1])) == {("unsure", "connection_dropped")}
    canvas = _Canvas(readback=False)
    canvas.post = lambda *a: (False, "HTTP 500")
    assert set(_ended(run("--apply", "--json", canvas=canvas)[1])) == {("not_done", "not_in_canvas")}


def test_naming_some_students_only_says_what_is_true_of_them(run):
    canvas = _Canvas()
    run("--apply", "--json", canvas=canvas)
    data = run("--json", "--only-user-ids", str(_IDS[0]), canvas=canvas)[1]
    assert (data["changes"], data["notices"]) == ([], [])      # every pair is in the group
    data = run("--json", "--only-user-ids", "999", canvas=canvas)[1]
    assert [n["code"] for n in data["notices"]] == ["selected_not_in_groups"]


def test_a_group_with_no_one_to_pair_says_so(run):
    canvas = _Canvas()
    real = canvas.get_all
    canvas.get_all = lambda ep, p=None: real(ep, p)[:1] if ep == "/groups/30/users" else real(ep, p)
    data = run("--json", canvas=canvas)[1]
    assert (data["changes"], [n["code"] for n in data["notices"]]) == ([], ["groups_too_small"])


def test_a_run_stopped_by_hand_never_says_a_sent_pairing_wasnt_tried(run):
    canvas = _Canvas()
    real = canvas.post

    def post(endpoint, form):
        if len(canvas.posts) == 2:
            raise KeyboardInterrupt
        return real(endpoint, form)
    canvas.post = post
    _code, data, _err, _c = run("--apply", "--json", canvas=canvas)
    assert _ended(data) == ([("unsure", "not_confirmed")] * 2 + [("unsure", "no_report")]
                            + [("not_done", "not_tried")] * 3)


@pytest.mark.parametrize("changes,why", [
    ({"peer_reviews": False}, "peer_reviews_off"), ({"group_category_id": 4}, "group_assignment")])
def test_refusals_say_why(run, changes, why):
    canvas = _Canvas()
    canvas.assignment = {**canvas.assignment, **changes}
    code, data, _err, _c = run("--apply", "--json", canvas=canvas)
    assert (code, data["kind"], data["reason"]["code"], canvas.posts) == (2, "change_refused", why, [])


def test_a_course_the_check_refuses_and_a_canvas_that_cant_be_read(run):
    code, data, _err, _c = run("--apply", "--json", guard=lambda **k: sys.exit(2))
    assert (code, data["reason"]["code"]) == (2, "course_refused")
    canvas = _Canvas()
    real = canvas.get_all
    canvas.get_all = lambda ep, p=None: None if ep.endswith("/enrollments") else real(ep, p)
    code, data, _err, _c = run("--apply", "--json", canvas=canvas)
    assert (code, data["reason"]["code"]) == (1, "canvas_unreachable")


def test_students_who_havent_submitted_are_a_notice(run):
    canvas = _Canvas()
    real = canvas.get_all
    canvas.get_all = lambda ep, p=None: ([] if ep.endswith("/submissions") else real(ep, p))
    code, data, _err, _c = run("--apply", "--json", canvas=canvas)
    assert (code, data["kind"], data["changes"]) == (0, "change_result", [])
    assert [n["code"] for n in data["notices"]] == ["not_submitted_yet"]


def test_the_messages_are_the_same_and_listing_group_sets_has_no_json(run):
    assert run()[1] == run("--json")[2]
    code, out, _err, _c = run("--json", "--list-group-sets")
    assert (code, out) == (2, "")

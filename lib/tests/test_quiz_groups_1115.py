"""#1115: a Classic Quiz's question groups are created, changed and removed from its
questions file, and a question moves into a group, keeping its id."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import _quiz_questions as qq  # noqa: E402
import _quiz_rebuild  # noqa: E402
import blueprint_sync  # noqa: E402
import canvas_sync as cs  # noqa: E402


class R:
    def __init__(self, code, body=None):
        self.status_code, self.body, self.text = code, body, json.dumps(body) if body else ""

    def json(self):
        return self.body


class FakeCanvas:
    """What the local Canvas did, 2026-12-29: PUT with quiz_group_id moves a question; a
    group's delete takes its questions with it."""

    def __init__(self):
        self.qs = {1: self._q(1, "A (fake)"), 2: self._q(2, "Z (fake)")}
        self.groups: dict = {}
        self.calls: list = []
        self.fail: dict = {}      # (method, "groups"/"questions") -> "refuse" or "drop"
        self.down = False
        self.last = 100

    @staticmethod
    def _q(i, name, group=None):
        return {"id": i, "quiz_group_id": group, "question_name": name, "question_type": "file_upload_question",
                "question_text": "t", "points_possible": 1.0, "answers": []}

    def get(self, path, params=None):
        if self.down and self.calls:
            cs._LAST_GET_ERROR = "down"
            return []
        if path.endswith("/groups"):
            return {"quiz_groups": [dict(g) for g in self.groups.values()]}
        if path.endswith("/questions"):
            return [dict(q) for q in self.qs.values()]
        return {"id": 21, "title": "Quiz (fake)", "published": False}

    def http(self, method, url, headers=None, json=None, timeout=None):
        tail = url.split("/quizzes/21/")[1].split("/")
        kind, ident = tail[0], int(tail[1]) if len(tail) > 1 else None
        self.calls.append((method, kind, ident))
        how = self.fail.get((method, kind))
        if how == "refuse":
            return R(422, {"errors": "no"})
        out = R(204)
        store = self.groups if kind == "groups" else self.qs
        if method == "DELETE":
            store.pop(ident)
            if kind == "groups":
                self.qs = {i: q for i, q in self.qs.items() if q["quiz_group_id"] != ident}
        else:
            body = json["quiz_groups"][0] if kind == "groups" else json["question"]
            if ident is None:
                self.last += 1
                ident = self.last
                store[ident] = ({"assessment_question_bank_id": None, "position": 9} if kind == "groups"
                                else self._q(ident, "")) | {"id": ident}
            store[ident].update(body)
            out = R(200, {"quiz_groups": [store[ident]]} if kind == "groups" else store[ident])
        if how == "drop":
            raise cs._cr.UnsureWrite("dropped")
        return out

    def made(self, kind):
        return [c for c in self.calls if c[:2] == ("POST", kind)]


@pytest.fixture
def quiz(tmp_path, monkeypatch):
    fake = FakeCanvas()
    monkeypatch.setattr(cs, "_get", fake.get)
    monkeypatch.setattr(cs, "_http", fake.http)
    monkeypatch.setattr(cs, "_LAST_GET_ERROR", "")
    monkeypatch.setattr(cs, "CANVAS_COURSE_ID", "29")
    qp = tmp_path / "quiz-1.questions.json"
    entry: dict = {}
    cs._write_questions(tmp_path / "quiz-1.json", entry, {}, cs._pull_quiz_questions("29", 21))
    entry["canvas_id"] = 21
    return fake, qp, entry


def push(entry):
    run = {k: [] for k in ("changed", "not_checked", "unchecked", "frame_only", "failed", "unsure")}
    return cs._push_quiz_questions(entry, [], set(), run), run


def edit(qp, fn):
    d = json.loads(qp.read_text())
    fn(d)
    qp.write_text(json.dumps(d))


GROUP = {"name": "Versions (fake)", "pick_count": 1, "question_points": 1}


def two_versions(d, **group):
    """The issue's example: the quiz's question moves into a group, and a second is added."""
    d["groups"].append({**GROUP, **group})
    d["questions"][0]["group"] = "Versions (fake)"
    d["questions"].append({"question_name": "B (fake)", "question_type": "file_upload_question",
                           "question_text": "b", "group": "Versions (fake)"})


@pytest.fixture
def grouped(quiz):
    fake, qp, entry = quiz
    edit(qp, two_versions)
    assert push(entry)[0] is True
    fake.calls.clear()
    return quiz


@pytest.mark.parametrize("points", [1, 0])
def test_a_new_group_with_a_moved_and_a_new_question(quiz, capsys, points):
    fake, qp, entry = quiz
    edit(qp, lambda d: two_versions(d, question_points=points))
    assert push(entry)[0] is True
    [group] = fake.groups.values()
    assert (group["pick_count"], group["question_points"]) == (1, points)
    assert {q["question_name"] for q in fake.qs.values() if q["quiz_group_id"] == group["id"]} == {"A (fake)", "B (fake)"}
    assert fake.qs[1]["question_text"] == "t"                       # moved, with its id and text
    assert not any("group" in q for q in fake.qs.values())          # the file's own word isn't sent
    saved = json.loads(qp.read_text())
    assert saved["groups"][0]["id"] == group["id"] and not any("group" in q for q in saved["questions"])
    out = capsys.readouterr().out
    assert f"group 'Versions (fake)' (new, at the end of the quiz): picks 1 of 2, {points} point(s) each: A (fake), B (fake)" in out
    assert "groups: 1 added" in out
    n = len(fake.calls)
    assert push(entry)[0] is True and len(fake.calls) == n          # again: nothing sent
    assert entry["questions_hash"] == cs._file_hash(qp)             # and nothing waiting


def test_a_group_is_changed_in_place(grouped):
    fake, qp, entry = grouped
    edit(qp, lambda d: d["groups"][0].update(name="Pick two (fake)", pick_count=2))
    assert push(entry)[0] is True
    assert [c[:2] for c in fake.calls] == [("PUT", "groups")]
    [g] = fake.groups.values()
    assert (g["name"], g["pick_count"], g["question_points"]) == ("Pick two (fake)", 2, 1)


def test_a_group_and_its_questions_are_removed_together(grouped):
    fake, qp, entry = grouped
    edit(qp, lambda d: d.update(groups=[], questions=[q for q in d["questions"] if not q["quiz_group_id"]]))
    assert push(entry)[0] is True
    assert not fake.groups and list(fake.qs) == [2]


@pytest.mark.parametrize("change", [lambda q: None, lambda q: q.update(quiz_group_id=None), lambda q: q.pop("quiz_group_id")])
def test_removing_a_group_never_loses_a_question_the_file_keeps(grouped, capsys, change):
    fake, qp, entry = grouped

    def keep_questions(d):
        d["groups"] = []
        for q in d["questions"]:
            change(q)
    edit(qp, keep_questions)
    ok, run = push(entry)
    assert ok is False and fake.calls == [] and len(fake.qs) == 3
    assert "Canvas deletes a group's questions with it" in capsys.readouterr().out


def test_questions_move_to_another_group_before_theirs_is_removed(grouped):
    fake, qp, entry = grouped

    def swap(d):
        d["groups"] = [{**GROUP, "name": "New (fake)"}]
        for q in d["questions"]:
            if q["quiz_group_id"]:
                q["group"] = "New (fake)"
    edit(qp, swap)
    assert push(entry)[0] is True
    assert [g["name"] for g in fake.groups.values()] == ["New (fake)"] and len(fake.qs) == 3


def test_a_move_that_didnt_land_keeps_the_old_group(grouped, capsys):
    fake, qp, entry = grouped
    old = list(fake.groups)
    fake.fail = {("PUT", "questions"): "refuse"}

    def swap(d):
        d["groups"] = [{**GROUP, "name": "New (fake)"}]
        for q in d["questions"]:
            if q["quiz_group_id"]:
                q["group"] = "New (fake)"
    edit(qp, swap)
    assert push(entry)[0] is False
    assert old[0] in fake.groups and len(fake.qs) == 3
    assert "wasn't removed" in capsys.readouterr().out
    fake.fail = {}
    assert push(entry)[0] is True and len(fake.made("groups")) == 1
    assert [g["name"] for g in fake.groups.values()] == ["New (fake)"] and len(fake.qs) == 3


@pytest.mark.parametrize("fail", [{("POST", "groups"): "drop"}, {("POST", "questions"): "drop"},
                                  {("POST", "groups"): "drop", ("POST", "questions"): "drop"}])
def test_a_dropped_connection_makes_nothing_twice(quiz, fail):
    fake, qp, entry = quiz
    fake.fail = fail
    edit(qp, two_versions)
    assert push(entry)[0] is True
    fake.fail = {}
    assert push(entry)[0] is True
    assert len(fake.groups) == 1 and len(fake.qs) == 3


def test_a_drop_with_canvas_unreachable_after_makes_nothing_twice(quiz):
    fake, qp, entry = quiz
    fake.fail, fake.down = {("POST", "groups"): "drop"}, True
    edit(qp, two_versions)
    ok, run = push(entry)
    assert ok is False and run["unsure"] and not fake.made("questions")   # never put outside the group
    fake.fail, fake.down = {}, False
    assert push(entry)[0] is True
    assert len(fake.groups) == 1 and len(fake.qs) == 3
    assert fake.qs[1]["quiz_group_id"] == next(iter(fake.groups))


def test_a_refused_group_sends_none_of_its_questions(quiz):
    fake, qp, entry = quiz
    fake.fail = {("POST", "groups"): "refuse"}
    edit(qp, two_versions)
    assert push(entry)[0] is False
    assert len(fake.qs) == 2 and all(q["quiz_group_id"] is None for q in fake.qs.values())
    fake.fail = {}
    assert push(entry)[0] is True and len(fake.groups) == 1 and len(fake.qs) == 3


@pytest.mark.parametrize("change, why", [
    (lambda d: two_versions(d, name=""), "has no name"),
    (lambda d: two_versions(d, pick_count=0), "whole number, 1 or more"),
    (lambda d: two_versions(d, question_points=None), "needs question_points"),
    (lambda d: two_versions(d, assessment_question_bank_id=7), "draws from a question bank"),
    (lambda d: d["groups"].extend([dict(GROUP), dict(GROUP)]), "more than one group is named"),
    (lambda d: d["questions"][0].update(group="Nope"), "no group with that name"),
    (lambda d: d["groups"].append({**GROUP, "id": 9}), "isn't in this quiz in Canvas"),
])
def test_what_stops_the_file_before_anything_is_sent(quiz, capsys, change, why):
    fake, qp, entry = quiz
    edit(qp, change)
    ok, run = push(entry)
    assert ok is False and fake.calls == [] and run["invalid"] == [str(qp)]
    assert why in capsys.readouterr().out


def test_picking_more_than_it_holds_is_warned():
    lines = qq.group_lines({"groups": [{**GROUP, "pick_count": 3}], "questions": [{"question_name": "A", "group": GROUP["name"]}]}, {})
    assert any(line.startswith("⚠") and "picks more questions than it holds, so students get 1" in line for line in lines)


def test_the_waiting_changes_name_the_group(quiz, monkeypatch, capsys):
    fake, qp, entry = quiz
    edit(qp, two_versions)
    monkeypatch.setattr(cs, "_load_index", lambda: {"files": {str(qp.with_name("quiz-1.json")): {**entry, "type": "Quiz"}}})
    cs.cmd_status()
    assert "picks 1 of 2, 1 point(s) each: A (fake), B (fake)" in capsys.readouterr().out and fake.calls == []


def test_a_file_without_groups_leaves_canvas_s_alone(grouped):
    fake, qp, entry = grouped
    edit(qp, lambda d: d.pop("groups"))
    assert push(entry)[0] is True and fake.calls == []


def test_a_hand_written_file_whose_group_isnt_canvas_s_is_kept():
    canvas = {"questions": [FakeCanvas._q(1, "A")], "groups": [{"id": 5, "name": "V"}]}
    mine = {"questions": [{"question_name": "A", "group": "V"}], "groups": [{"name": "V"}]}
    assert not qq.same_questions(mine, canvas)
    canvas["questions"][0]["quiz_group_id"] = 5
    assert qq.same_questions(mine, canvas)


def test_the_blueprint_says_questions_arent_sent():
    assert "of 1 Classic Quiz(zes) aren't sent" in blueprint_sync._questions_note({"files": {"a": {"questions_path": "q"}, "b": {}}})
    assert blueprint_sync._questions_note({"files": {"b": {}}}) == ""


@pytest.mark.parametrize("quiz_limited, assignment_limited, sent", [(False, True, True), (True, True, False), (False, False, False)])
def test_a_rebuild_keeps_who_the_quiz_is_assigned_to(monkeypatch, quiz_limited, assignment_limited, sent):
    """Local Canvas, 2026-12-29: republishing assigned a quiz limited on its assignment alone to everyone."""
    puts, state = [], {"published": True}

    def request(method, url, headers=None, timeout=None, client=None, data=None, **kw):
        r = R(200, {"only_visible_to_overrides": assignment_limited} if "/assignments/" in url else state)
        r.raise_for_status = lambda: None
        if method == "PUT":
            puts.append(data)
            state["published"] = data["quiz[published]"] == "true"
        return r
    monkeypatch.setattr(_quiz_rebuild._cr, "request", request)
    quiz = {"id": 21, "title": "Q (fake)", "assignment_id": 9, "only_visible_to_overrides": quiz_limited}
    assert _quiz_rebuild.rebuild("http://c", {}, quiz, RuntimeError) is True
    assert ("quiz[only_visible_to_overrides]" in puts[0]) is sent


def _status(monkeypatch, capsys, qp, entry):
    monkeypatch.setattr(cs, "_load_index", lambda: {"files": {str(qp.with_name("quiz-1.json")): {**entry, "type": "Quiz"}}})
    capsys.readouterr()
    cs.cmd_status()
    return capsys.readouterr().out


def test_a_removal_is_shown_before_it_is_sent(grouped, monkeypatch, capsys):
    """Review: a removed group and its questions were in no preview."""
    fake, qp, entry = grouped
    edit(qp, lambda d: d.update(groups=[], questions=[q for q in d["questions"] if not q["quiz_group_id"]]))
    said = ("REMOVES group 'Versions (fake)'", "REMOVES 2 question(s) from the quiz: A (fake), B (fake)")
    status = _status(monkeypatch, capsys, qp, entry)
    assert all(s in status for s in said) and fake.calls == []
    assert push(entry)[0] is True
    out = capsys.readouterr().out
    assert all(out.index(s) < out.index("OK (") for s in said)


def test_a_course_folder_from_before_says_it_cant_name_removals(grouped, monkeypatch, capsys):
    fake, qp, entry = grouped
    entry.pop("questions_outline")
    edit(qp, lambda d: d.update(groups=[]))
    assert "isn't named here until the next refresh" in _status(monkeypatch, capsys, qp, entry)


@pytest.mark.parametrize("change", [lambda d: d["groups"][0].pop("pick_count"), lambda d: d.pop("groups"),
                                    lambda d: [q.pop("quiz_group_id") for q in d["questions"]],
                                    lambda d: [q.update(quiz_group_id=None) for q in d["questions"]]])
def test_the_preview_fills_in_what_the_file_leaves_out(grouped, change):
    fake, qp, entry = grouped
    d = json.loads(qp.read_text())
    change(d)
    [line] = qq.group_lines(d, entry["questions_outline"])
    assert "picks 1 of 2" in line and "A (fake), B (fake)" in line


def test_odd_groups_stop_the_file_and_not_the_preview(quiz):
    fake, qp, entry = quiz
    for odd in (5, ["x"], [{**GROUP, "pick_count": float("nan")}], [{**GROUP, "question_points": float("inf")}]):
        edit(qp, lambda d, odd=odd: d.update(groups=odd))
        qq.group_lines(json.loads(qp.read_text()), entry["questions_outline"])
        ok, run = push(entry)
        assert ok is False and run["invalid"] and fake.calls == []


def test_a_move_canvas_says_yes_to_but_doesnt_make_is_not_done(quiz, monkeypatch, capsys):
    fake, qp, entry = quiz
    real = fake.http

    def ignores_the_group(method, url, json=None, **kw):
        if method == "PUT" and "/questions/" in url:
            json = {"question": {k: v for k, v in json["question"].items() if k != "quiz_group_id"}}
        return real(method, url, json=json, **kw)
    monkeypatch.setattr(cs, "_http", ignores_the_group)
    edit(qp, two_versions)
    assert push(entry)[0] is False
    assert "Canvas doesn't have A (fake)" in capsys.readouterr().out


def test_when_canvas_cant_say_who_its_assigned_to_the_next_update_tries_again(monkeypatch, capsys):
    sent = []

    def request(method, url, **kw):
        sent.append(method)
        raise _quiz_rebuild.requests.ConnectionError("down")
    monkeypatch.setattr(_quiz_rebuild._cr, "request", request)
    entry: dict = {}
    run = {"failed": []}
    quiz = {"id": 21, "title": "Q (fake)", "assignment_id": 9, "published": True, "can_unpublish": True}
    assert cs._for_students(quiz, "q", run, entry) is False
    assert "PUT" not in sent and entry[cs._REBUILD_MARK] is True and run["failed"] == ["q"]
    out = capsys.readouterr().out
    assert "The next update tries again" in out and "student may have" not in out

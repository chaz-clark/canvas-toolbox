"""Tests: random groups, past groupmates kept apart, and late students added (#1173). A
stand-in for Canvas, fake ids and names."""
import re
import sys
from itertools import combinations
from pathlib import Path

import pytest
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import _canvas_retry as cr  # noqa: E402
import group_set_random as gr  # noqa: E402

C = "/api/v1/courses/7"


class _Resp:
    def __init__(self, body, status=200):
        self._body, self.status_code, self.headers, self.text = body, status, {}, ""

    def json(self):
        return self._body


class Canvas:
    """Course 7: students 1..n, and group sets by id. `broken(method, path)` may return a reply or an error."""

    def __init__(self, n=11):
        self.students, self.sets, self.groups, self.sent = list(range(1, n + 1)), {}, {}, []
        self.broken = lambda method, path: None

    def add_set(self, name, *groups, limit=None):
        set_id = 100 + len(self.sets)
        self.sets[set_id] = {"id": set_id, "name": name}
        for members in groups:
            gid = 1000 + len(self.groups)
            self.groups[gid] = {"id": gid, "set": set_id, "members": list(members), "max_membership": limit}
        return set_id

    def answer(self, method, url, kwargs):
        path = url.removeprefix("https://x")
        if method == "POST":
            self.sent.append(path)
        odd = self.broken(method, path)
        if isinstance(odd, Exception):
            raise odd
        if odd:
            return odd
        form = kwargs.get("data") or {}
        if path == f"{C}/enrollments":
            assert kwargs["params"]["state[]"] == "active"
            return _Resp([{"user_id": s, "type": "StudentEnrollment", "user": {"name": "Fake Name"}}
                          for s in [*self.students, self.students[0]]]  # one student in two sections
                         + [{"user_id": 999, "type": "StudentViewEnrollment"}])
        if path == f"{C}/group_categories":
            if method == "GET":
                return _Resp(list(self.sets.values()))
            return _Resp({"id": self.add_set(form["name"])})
        if m := re.fullmatch(r"/api/v1/group_categories/(\d+)/groups", path):
            if method == "POST":
                gid = 1000 + len(self.groups)
                self.groups[gid] = {"id": gid, "set": int(m[1]), "name": form["name"], "members": [], "max_membership": None}
                return _Resp(self.groups[gid])
            return _Resp([g for g in self.groups.values() if g["set"] == int(m[1])])
        if m := re.fullmatch(r"/api/v1/groups/(\d+)/users", path):
            return _Resp([{"id": s, "name": "Fake Name"} for s in self.groups[int(m[1])]["members"]])
        if m := re.fullmatch(r"/api/v1/groups/(\d+)/memberships", path):
            self.groups[int(m[1])]["members"].append(int(form["user_id"]))
            return _Resp({})
        raise AssertionError(f"{method} {path}")

    def groups_of(self, name):
        ids = [i for i, s in self.sets.items() if s["name"] == name]
        return [g["members"] for g in self.groups.values() if g["set"] in ids]


@pytest.fixture
def canvas(monkeypatch):
    fake = Canvas()
    for method in ("get", "post", "put", "delete"):
        monkeypatch.setattr(requests, method, lambda url, _m=method.upper(), **k: fake.answer(_m, url, k))
    monkeypatch.setattr(cr.time, "sleep", lambda s: None)
    monkeypatch.setattr(gr.pra, "CANVAS_BASE_URL", "https://x")
    monkeypatch.setattr(gr.pra, "CANVAS_API_TOKEN", "fake")
    monkeypatch.setenv("CANVAS_COURSE_ID", "7")
    monkeypatch.setattr(gr.guard, "enforce", lambda **k: fake.__setattr__("guard", k))
    return fake


# --- planning --------------------------------------------------------------------------

@pytest.mark.parametrize("students", range(2, 60))
def test_sizes_are_within_one_and_never_over_the_number_asked(students):
    for size in range(2, 9):
        sizes = gr.group_sizes(students, size, None)
        assert sum(sizes) == students and max(sizes) <= size and max(sizes) - min(sizes) <= 1
    for groups in range(1, students + 1):
        sizes = gr.group_sizes(students, None, groups)
        assert len(sizes) == groups and sum(sizes) == students and max(sizes) - min(sizes) <= 1


def test_23_students_in_groups_of_5():
    assert gr.say_sizes(gr.group_sizes(23, 5, None)) == "3 groups of 5 and 2 groups of 4"


def test_past_groupmates_are_kept_apart_when_they_can_be():
    students, earlier = list(range(1, 26)), []
    for seed in range(3):
        groups = gr.split(students, [5] * 5, gr.past_pairs(earlier), seed)
        assert sorted(s for g in groups for s in g) == students
        assert gr.repeats(groups, gr.past_pairs(earlier)) == 0
        earlier += groups


def test_repeats_are_counted_when_they_cant_be_avoided():
    past = gr.past_pairs([[1, 2, 3, 4]])
    assert gr.repeats(gr.split([1, 2, 3, 4], [2, 2], past, 1), past) == 2


def test_the_same_seed_gives_the_same_groups_and_another_doesnt():
    past = gr.past_pairs([[1, 2, 3], [4, 5, 6]])
    assert gr.split(list(range(30)), [5] * 6, past, 4) == gr.split(list(range(30)), [5] * 6, past, 4)
    assert gr.split(list(range(30)), [5] * 6, gr.Past(), 4) != gr.split(list(range(30)), [5] * 6, gr.Past(), 5)


# --- a new set -------------------------------------------------------------------------

def test_a_preview_changes_nothing_and_shows_no_names(canvas, capsys):
    assert gr.main(["--name", "Review 2", "--size", "4"]) == 0
    out = capsys.readouterr().out
    assert "11 active students" in out and "2 groups of 4 and 1 group of 3" in out and "Fake" not in out
    assert canvas.sent == [] and canvas.guard["mode"] == "preview"


def test_the_seed_makes_the_groups_the_preview_counted(canvas, capsys):
    canvas.add_set("Review 1", [1, 2, 3, 4], [5, 6, 7, 8], [9, 10, 11])
    ask = ["--name", "Review 2", "--size", "4", "--apart-from", "Review 1"]
    assert gr.main(ask) == 0
    said = capsys.readouterr().out
    seed = re.search(r"--seed (\d+)", said)[1]
    assert gr.main([*ask, "--seed", seed, "--apply"]) == 0
    made = canvas.groups_of("Review 2")
    assert sorted(s for g in made for s in g) == canvas.students and sorted(map(len, made)) == [3, 4, 4]
    told = int(re.search(r"(\d+) pair\(s\) of past groupmates", said)[1])
    shared = {p for g in canvas.groups_of("Review 1") for p in combinations(g, 2)}
    assert told == sum(1 for g in made for p in combinations(sorted(g), 2) if p in shared)
    assert canvas.guard["mode"] == "write" and "11 of 11 students" in capsys.readouterr().out


def test_a_second_run_doesnt_make_a_second_set(canvas, capsys):
    canvas.add_set("Review 2", [1, 2])
    assert gr.main(["--name", " review 2 ", "--size", "4", "--apply"]) == 2
    assert canvas.sent == [] and "--add-unplaced" in capsys.readouterr().err


@pytest.mark.parametrize("args, said", [
    (["--name", "New", "--size", "4", "--apart-from", "Nowhere"], "no group set named 'Nowhere'"),
    (["--name", "New", "--groups", "12"], "aren't enough"),
    (["--name", "Nowhere", "--add-unplaced"], "no group set named 'Nowhere'"),
    (["--name", "Twice", "--add-unplaced"], "2 group sets named"),
    (["--name", "Empty", "--add-unplaced"], "no groups"),
])
def test_what_it_cant_do_it_says_and_sends_nothing(canvas, capsys, args, said):
    canvas.add_set("Twice"), canvas.add_set("Twice"), canvas.add_set("Empty")
    assert gr.main([*args, "--apply"]) == 2
    assert said in capsys.readouterr().err and canvas.sent == []


# --- late students -----------------------------------------------------------------------

def test_late_students_go_to_the_smallest_groups_and_nobody_moves(canvas, capsys):
    canvas.add_set("Teams", [1, 2, 3, 4], [5, 6, 7], [8, 50])  # 50 left the course, and stays
    assert gr.main(["--name", "Teams", "--add-unplaced", "--apply"]) == 0
    a, b, c = canvas.groups_of("Teams")
    assert a[:4] == [1, 2, 3, 4] and b[:3] == [5, 6, 7] and c[:2] == [8, 50]
    assert sorted(map(len, (a, b, c))) == [4, 4, 4] and {9, 10, 11} <= {*a, *b, *c}
    assert "3 without a group; 3 to add" in capsys.readouterr().out
    assert gr.main(["--name", "Teams", "--add-unplaced", "--apply"]) == 0 and "Nothing to add" in capsys.readouterr().out


def test_a_full_group_stays_as_it_is(canvas, capsys):
    canvas.add_set("Sign-up", [1, 2, 3, 4, 5], [6, 7, 8, 9], limit=5)
    assert gr.main(["--name", "Sign-up", "--add-unplaced", "--apply"]) == 0
    assert sorted(map(len, canvas.groups_of("Sign-up"))) == [5, 5]
    assert "1 can't be added: every group is full" in capsys.readouterr().out


def test_a_late_student_avoids_past_groupmates_among_equal_groups():
    past = gr.past_pairs([[9, 1]])
    assert all(gr.top_up([9], {10: [1, 2], 20: [3, 4]}, {}, past, seed) == {9: 20} for seed in range(10))


# --- when Canvas doesn't answer -----------------------------------------------------------

DROPPED = requests.exceptions.ReadTimeout("slow")


def test_an_unread_class_is_never_a_small_class(canvas, capsys):
    canvas.broken = lambda m, p: _Resp({}, 500) if p.endswith("/enrollments") else None
    assert gr.main(["--name", "New", "--size", "4", "--apply"]) == 1
    assert canvas.sent == [] and "Nothing was changed" in capsys.readouterr().err


def test_a_set_cut_off_while_being_made_places_nobody_and_says_so(canvas, capsys):
    canvas.broken = lambda m, p: DROPPED if m == "POST" and p.endswith("/groups") and len(canvas.groups) == 1 else None
    assert gr.main(["--name", "New", "--size", "4", "--apply"]) == 1
    assert not [p for p in canvas.sent if "memberships" in p] and "delete it there" in capsys.readouterr().err


def test_done_comes_from_reading_back(canvas, capsys):
    refused = []

    def broken(method, path):
        if path.endswith("/memberships") and len(refused) < 1:
            refused.append(path)
            return _Resp({}, 403)
    canvas.broken = broken
    assert gr.main(["--name", "New", "--size", "4", "--apply"]) == 1
    said = capsys.readouterr().out
    assert "10 of 11 students" in said and "--add-unplaced" in said
    assert gr.main(["--name", "New", "--add-unplaced", "--apply"]) == 0
    assert sorted(s for g in canvas.groups_of("New") for s in g) == canvas.students


def test_it_stops_when_canvas_keeps_refusing(canvas, capsys):
    canvas.broken = lambda m, p: _Resp({}, 403) if p.endswith("/memberships") else None
    assert gr.main(["--name", "New", "--size", "4", "--apply"]) == 1
    assert len([p for p in canvas.sent if "memberships" in p]) == 3 and "0 of 11" in capsys.readouterr().out


def test_when_it_cant_be_read_back_it_isnt_sure(canvas, capsys):
    canvas.broken = lambda m, p: _Resp({}, 500) if m == "GET" and p.endswith("/users") else None
    assert gr.main(["--name", "New", "--size", "4", "--apply"]) == 1
    assert "isn't sure" in capsys.readouterr().err

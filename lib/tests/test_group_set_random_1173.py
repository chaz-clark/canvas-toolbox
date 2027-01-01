"""Tests: random groups, past groupmates kept apart, and late students added (#1173). A
stand-in for Canvas, fake ids and names."""
import contextlib
import io
import re
import sys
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
        self.invited: list[int] = []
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
            assert "active" in kwargs["params"]["state[]"]
            return _Resp([{"user_id": s, "type": "StudentEnrollment", "enrollment_state": "active", "user": {"name": "Fake Name"}}
                          for s in [*self.students, self.students[0]]]  # one student in two sections
                         + [{"user_id": s, "type": "StudentEnrollment", "enrollment_state": "invited"} for s in self.invited]
                         + [{"user_id": 999, "type": "StudentViewEnrollment", "enrollment_state": "active"}])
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


def apply(*args):
    """Preview, then apply with the code it printed (a made-up one when the preview refused)."""
    shown = io.StringIO()
    with contextlib.redirect_stdout(shown):
        gr.main([*args])
    code = re.search(r"--preview-code (\S+)\.", shown.getvalue())
    return gr.main([*args, "--apply", "--preview-code", code[1] if code else "1-0000"])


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


def test_apply_makes_the_very_groups_the_preview_counted(canvas, capsys, monkeypatch):
    canvas.add_set("Review 1", [1, 2, 3, 4], [5, 6, 7, 8], [9, 10, 11])
    ask, planned, real = ["--name", "Review 2", "--size", "4", "--apart-from", "Review 1"], [], gr.split
    monkeypatch.setattr(gr, "split", lambda *a: planned.append(real(*a)) or planned[-1])
    assert apply(*ask) == 0
    assert canvas.groups_of("Review 2") == planned[0] == planned[1]
    assert sorted(s for g in planned[0] for s in g) == canvas.students
    assert canvas.guard["mode"] == "write" and "11 of 11 students" in capsys.readouterr().out


@pytest.mark.parametrize("ask", [["--name", "New", "--size", "4"], ["--name", "Teams", "--add-unplaced"]])
def test_a_class_that_changed_since_the_preview_stops_it(canvas, capsys, ask):
    canvas.add_set("Teams", [1, 2, 3], [4, 5, 6])
    assert gr.main(ask) == 0
    code = re.search(r"--preview-code (\S+)\.", capsys.readouterr().out)[1]
    canvas.students.append(12)
    assert gr.main([*ask, "--apply", "--preview-code", code]) == 2
    assert canvas.sent == [] and "Preview again" in capsys.readouterr().err


def test_apply_needs_a_preview(canvas):
    for more in ([], ["--preview-code", "12"]):
        with pytest.raises(SystemExit):
            gr.main(["--name", "New", "--size", "4", "--apply", *more])
    assert canvas.sent == []


def test_invited_students_are_counted_apart(canvas, capsys):
    canvas.invited = [1, 60, 61]  # 1 is already active in another section
    assert gr.main(["--name", "New", "--size", "4"]) == 0
    out = capsys.readouterr().out
    assert "11 active students" in out and "2 more invited" in out


def test_a_large_class_in_large_groups_is_quick_and_repeatable():
    past = gr.past_pairs([list(range(0, 100)), list(range(100, 200)), list(range(200, 300))])
    a = gr.split(list(range(300)), [100] * 3, past, 1, budget=200_000)
    assert a == gr.split(list(range(300)), [100] * 3, past, 1, budget=200_000)
    assert sorted(s for g in a for s in g) == list(range(300))
    assert -200 <= gr._improve([list(range(100)), list(range(100, 200))], past, 1000) < 0  # it stops there


def test_a_second_run_doesnt_make_a_second_set(canvas, capsys):
    canvas.add_set("Review 2", [1, 2])
    assert apply("--name", " review 2 ", "--size", "4") == 2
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
    assert apply(*args) == 2
    assert said in capsys.readouterr().err and canvas.sent == []


# --- late students -----------------------------------------------------------------------

def test_late_students_go_to_the_smallest_groups_and_nobody_moves(canvas, capsys):
    canvas.add_set("Teams", [1, 2, 3, 4], [5, 6, 7], [8, 50])  # 50 left the course, and stays
    assert apply("--name", "Teams", "--add-unplaced") == 0
    a, b, c = canvas.groups_of("Teams")
    assert a[:4] == [1, 2, 3, 4] and b[:3] == [5, 6, 7] and c[:2] == [8, 50]
    assert sorted(map(len, (a, b, c))) == [4, 4, 4] and {9, 10, 11} <= {*a, *b, *c}
    assert "3 without a group; 3 to add" in capsys.readouterr().out
    assert apply("--name", "Teams", "--add-unplaced") == 0 and "Nothing to add" in capsys.readouterr().out


def test_a_full_group_stays_as_it_is(canvas, capsys):
    canvas.add_set("Sign-up", [1, 2, 3, 4, 5], [6, 7, 8, 9], limit=5)
    assert apply("--name", "Sign-up", "--add-unplaced") == 1  # one student is still without a group
    assert sorted(map(len, canvas.groups_of("Sign-up"))) == [5, 5]
    assert "1 can't be added: every group is full" in capsys.readouterr().out


def test_late_students_with_every_group_full_isnt_done(canvas, capsys):
    canvas.add_set("Full", [1, 2, 3, 4], limit=4)
    assert apply("--name", "Full", "--add-unplaced") == 1
    assert canvas.sent == [] and "Nothing to add" not in capsys.readouterr().out


def test_a_maximum_holds_for_late_students_and_growth_is_said(canvas, capsys):
    canvas.add_set("Teams", [1, 2, 3, 4, 5], [6, 7, 8, 9, 10])
    assert gr.main(["--name", "Teams", "--add-unplaced"]) == 0
    assert "biggest group grows from 5 to 6" in capsys.readouterr().out
    assert apply("--name", "Teams", "--add-unplaced", "--size", "5") == 1 and canvas.sent == []
    assert "1 can't be added: every group is full" in capsys.readouterr().out


@pytest.mark.parametrize("kind", ["enabled", "restricted"])
def test_a_set_students_still_sign_up_for_is_left_alone(canvas, capsys, kind):
    canvas.sets[canvas.add_set("Sign-up", [1, 2], [3])]["self_signup"] = kind
    assert apply("--name", "Sign-up", "--add-unplaced") == 2
    assert canvas.sent == [] and "self sign-up off" in capsys.readouterr().err


def test_past_groupmates_in_an_empty_set_is_said(canvas, capsys):
    canvas.add_set("Empty", [], [])
    assert gr.main(["--name", "New", "--size", "4", "--apart-from", "Empty"]) == 2
    assert "nobody to keep apart" in capsys.readouterr().err


def test_a_late_student_avoids_past_groupmates_among_equal_groups():
    past = gr.past_pairs([[9, 1]])
    assert all(gr.top_up([9], {10: [1, 2], 20: [3, 4]}, {}, past, seed) == {9: 20} for seed in range(10))


# --- when Canvas doesn't answer -----------------------------------------------------------

DROPPED = requests.exceptions.ReadTimeout("slow")


@pytest.mark.parametrize("unread", ["/enrollments", "/group_categories", "/groups", "/users"])
def test_what_couldnt_be_read_is_never_taken_as_empty(canvas, capsys, unread):
    """Taken as empty, a group's members would look unplaced, and adding them would move them."""
    canvas.add_set("Teams", [1, 2, 3], [4, 5, 6])
    assert gr.main(["--name", "Teams", "--add-unplaced"]) == 0
    code = re.search(r"--preview-code (\S+)\.", capsys.readouterr().out)[1]
    canvas.broken = lambda m, p: _Resp({}, 500) if m == "GET" and p.endswith(unread) else None
    for more in ([], ["--apply", "--preview-code", code]):
        assert gr.main(["--name", "Teams", "--add-unplaced", *more]) == 1
        assert canvas.sent == [] and "Nothing was changed" in capsys.readouterr().err


def test_a_set_cut_off_while_being_made_places_nobody_and_says_so(canvas, capsys):
    canvas.broken = lambda m, p: DROPPED if m == "POST" and p.endswith("/groups") and len(canvas.groups) == 1 else None
    assert apply("--name", "New", "--size", "4") == 1
    assert not [p for p in canvas.sent if "memberships" in p] and "delete it there" in capsys.readouterr().err


class _NotJson(_Resp):
    def json(self):
        raise ValueError("a web page, not an answer")


@pytest.mark.parametrize("odd, lands", [
    (_Resp({}, 403), False), (_Resp({}), False), (_NotJson(None), False), (DROPPED, False), (DROPPED, True)])
def test_done_comes_from_reading_back(canvas, capsys, odd, lands):
    """One student's reply is odd: refused, a yes that didn't land, unreadable, or lost (landed or not)."""
    canvas.add_set("Old", [1, 2, 3, 4])
    seen = []

    def broken(method, path):
        if path.endswith("/memberships") and not seen:
            seen.append(path)
            if lands:
                placed = {s for g in canvas.groups_of("New") for s in g}
                group = int(path.split("/")[-2])
                canvas.groups[group]["members"].append(next(s for s in planned[-1][0] if s not in placed))
            return odd
    planned, real = [], gr.split
    with pytest.MonkeyPatch.context() as m:
        m.setattr(gr, "split", lambda *a: planned.append(real(*a)) or planned[-1])
        canvas.broken = broken
        assert apply("--name", "New", "--size", "4", "--apart-from", "Old") == (0 if lands else 1)
    said = capsys.readouterr().out
    assert f"{11 if lands else 10} of 11 students" in said
    assert lands or '--add-unplaced --size 4 --apart-from "Old"' in said
    assert apply("--name", "New", "--add-unplaced", "--size", "4") == 0
    assert sorted(s for g in canvas.groups_of("New") for s in g) == canvas.students


def test_it_stops_when_canvas_keeps_refusing(canvas, capsys):
    canvas.broken = lambda m, p: _Resp({}, 403) if p.endswith("/memberships") else None
    assert apply("--name", "New", "--size", "4") == 1
    assert len([p for p in canvas.sent if "memberships" in p]) == 3 and "0 of 11" in capsys.readouterr().out


def test_when_it_cant_be_read_back_it_isnt_sure(canvas, capsys):
    canvas.broken = lambda m, p: _Resp({}, 500) if m == "GET" and p.endswith("/users") else None
    assert apply("--name", "New", "--size", "4") == 1
    assert "isn't sure" in capsys.readouterr().err

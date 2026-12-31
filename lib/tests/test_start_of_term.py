"""Start of term: course dates (#932), students' Assign-to cards (#991), removing a module
(#1031), and a due date without an Until (#998)."""
from __future__ import annotations

import copy
import datetime as dt
import json
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _course_dates as cd  # noqa: E402
import assign_to_dates as atd  # noqa: E402
import assign_to_report as rep  # noqa: E402
import assign_to_student_cards as asc  # noqa: E402
import canvas_sync  # noqa: E402
import course_dates  # noqa: E402
import module_remove  # noqa: E402
from test_module_item_move import FakeCanvas, Resp, canvas  # noqa: E402,F401
from test_module_settings_folder_956 import folder  # noqa: E402,F401

DEN = ZoneInfo("America/Denver")
NOW = dt.datetime(2026, 12, 10, tzinfo=dt.timezone.utc)
TERM = {"name": "Fake Fall", "start_at": "2026-09-10T06:00:00Z", "end_at": "2026-12-19T06:59:00Z"}


def _course(**kw):
    return {"name": "Fake 101", "time_zone": "America/Denver", "workflow_state": "available", "term": TERM, **kw}


# --- #932 -----------------------------------------------------------------------

def test_a_course_without_its_own_dates_closes_with_the_term():
    out = course_dates.describe(_course(), [], DEN, NOW)
    assert "closes to students Fri Dec 18 2026, 11:59 PM (America/Denver time)" in out
    assert 'from the term "Fake Fall"' in out and "Students can submit now" in out
    assert "assign_to_student_cards.py" in out  # it closes within two weeks (#991)


def test_a_courses_own_dates_count_only_when_they_limit_students():
    own = {"start_at": "2026-09-01T06:00:00Z", "end_at": "2026-12-05T06:59:00Z"}
    shown = course_dates.describe(_course(**own), [], DEN, NOW)
    assert "Dec 18" in shown.splitlines()[0] and "isn't set to limit students" in shown
    limits = course_dates.describe(_course(**own, restrict_enrollments_to_course_dates=True), [], DEN, NOW)
    assert "closed to students Fri Dec 4 2026" in limits and "the course's own dates" in limits
    assert "Students can't submit now" in limits


def test_no_end_anywhere_and_a_section_with_its_own():
    sections = [{"name": "Fake A", "restrict_enrollments_to_section_dates": True, "end_at": "2027-01-05T06:59:00Z"},
                {"name": "Fake B", "end_at": "2026-01-01T00:00:00Z"}]
    out = course_dates.describe(_course(term={"name": "Fake"}), sections, DEN, NOW)
    assert "has no closing date" in out and 'The section "Fake A" closes to students Mon Jan 4 2027' in out
    assert "Fake B" not in out


def test_a_course_that_ended_or_isnt_published_isnt_open():
    for state in ("completed", "unpublished"):
        assert not cd.open_now(_course(workflow_state=state), cd.course_wide(_course()), NOW)
        assert "Students can submit now" not in course_dates.describe(_course(workflow_state=state), [], DEN, NOW)


def test_the_report_gives_the_real_cutoff_when_until_is_none():
    r = rep.report({"id": 1, "name": "Fake", "published": True}, {}, DEN)
    assert "it closes with the course, Fri Dec 18" in rep.describe(r, DEN, rep.course_closes(_course(), [], DEN))
    assert "can keep submitting" in rep.course_closes(_course(term={}), [], DEN)
    r["lock_at"] = "2026-12-01T00:00:00Z"
    assert "closes with the course" not in rep.describe(r, DEN, rep.course_closes(_course(), [], DEN))


# --- #998 -----------------------------------------------------------------------

DUE = "2026-12-12T06:59:00Z"


def test_a_due_date_alone_leaves_every_until():
    a = {"id": 1, "due_at": "2026-12-01T06:59:00Z", "unlock_at": None, "lock_at": None, "overrides": [
        {"id": 2, "course_section_id": 7, "due_at": "2026-12-02T06:59:00Z", "lock_at": "2026-12-20T06:59:00Z"}]}
    base, card = atd.plan(a, None, DUE, False, False, {7: ("Fake", 5)}, 20)
    assert base["set"] == {"due_at": DUE} == card["set"]
    assert atd._body(base, a)["json"]["assignment"] == {"due_at": DUE, "unlock_at": None, "lock_at": None}
    a["lock_at"] = "2026-12-05T06:59:00Z"  # it would close before it's due
    assert atd.plan(a, None, DUE, False, False, {}, 20)[0]["action"] == "conflict"


def test_no_date_at_all_is_refused(capsys):
    assert atd.main(["--assignment-id", "1"]) == 2
    assert "--until, --due or both" in capsys.readouterr().err


def test_a_graded_discussion_is_refreshed_after_and_checked_by_its_card(tmp_path):
    a = {"id": 1, "discussion_topic": {"id": 8}, "submission_types": ["discussion_topic"], "due_at": DUE}
    (tmp_path / "d.json").write_text(json.dumps({"assign_to": {"everyone_card_dates": {"due_at": DUE}}}))
    index = {"files": {"d.json": {"type": "Discussion", "canvas_id": 8,
                                  "hash": atd._file_hash(tmp_path / "d.json")}}}
    assert atd.folder_files(index, a) == (["d.json"], "Discussion", "")
    assert atd.folder_problem(tmp_path, index, "d.json", a) == ""
    assert "changed in Canvas" in atd.folder_problem(tmp_path, index, "d.json", {**a, "due_at": "2026-12-30T00:00:00Z"})


def test_a_graded_discussion_never_sends_a_todo_date(tmp_path, monkeypatch, capsys):
    sent = []
    monkeypatch.setattr(canvas_sync, "_put", lambda path, body, **k: sent.append(body) or {"id": 8})
    f = tmp_path / "d.json"
    f.write_text(json.dumps({"title": "Fake", "assign_to": {}}))
    assert canvas_sync._push_discussion(f, {"canvas_id": 8}) and "todo_date" not in sent.pop()
    f.write_text(json.dumps({"title": "Fake", "assign_to": {}, "todo_date": DUE}))
    assert not canvas_sync._push_discussion(f, {"canvas_id": 8}) and sent == []
    assert "assign_to_dates.py --due" in capsys.readouterr().out
    f.write_text(json.dumps({"title": "Fake", "todo_date": DUE}))  # not graded: as before
    assert canvas_sync._push_discussion(f, {"canvas_id": 8}) and sent[0]["todo_date"] == DUE


# --- #991 -----------------------------------------------------------------------

@pytest.fixture
def cards(monkeypatch):
    class Fake:
        students = 0
        refuse: set = set()
        down = False
        items = [
            {"id": 1, "name": "Fake lab", "published": True, "overrides": [
                {"id": 11, "student_ids": [900003], "lock_at": None},
                {"id": 12, "course_section_id": 7, "due_at": DUE}, {"id": 13, "group_id": 5, "due_at": DUE}]},
            {"id": 2, "name": "Fake retake", "published": True, "only_visible_to_overrides": True, "overrides": [
                {"id": 21, "student_ids": [900004, 900005]}]},
            {"id": 3, "name": "Fake exempt", "published": True, "overrides": [
                {"id": 31, "student_ids": [900006], "unassign_item": True}, {"id": 32, "student_ids": []}]},
            {"id": 4, "name": "Fake plain", "published": True, "overrides": []}]

        def left(self):
            return [o["id"] for a in self.items for o in a["overrides"]]
    f = Fake()
    f.items = copy.deepcopy(Fake.items)
    f.guard = []

    def apply_step(api, headers, a, step):
        if step["id"] in f.refuse:
            return "refused"
        for item in f.items:
            item["overrides"] = [o for o in item["overrides"] if o["id"] != step["id"]]
        return "sent"
    monkeypatch.setattr(asc, "_env_canvas", lambda: ("tok", "5", "https://canvas.example"))
    monkeypatch.setattr(asc, "guard_enforce", lambda *a, **k: f.guard.append(k["mode"]))
    monkeypatch.setattr(asc, "_get", lambda *a: {"name": "Fake 101", "time_zone": "America/Denver",
                                                 "total_students": f.students})
    monkeypatch.setattr(asc, "read_assignments", lambda *a: copy.deepcopy(f.items))
    monkeypatch.setattr(asc, "sections", lambda *a: {7: ("Fake section", 20)})
    monkeypatch.setattr(asc, "apply_step", apply_step)
    monkeypatch.setattr(asc, "read_back", lambda api, h, i: None if f.down else copy.deepcopy(
        next(a for a in f.items if a["id"] == i)))
    monkeypatch.setattr(asc, "READ_AGAIN", (0,))
    return f


def test_the_list_counts_students_and_changes_nothing(cards, capsys):
    before = cards.left()
    assert asc.main([]) == 0
    out = capsys.readouterr().out
    assert cards.left() == before and cards.guard == ["preview"]
    assert "3 of 4 assignments" in out and "removes 4 Assign-to card(s)" in out and "9000" not in out
    assert "1 student: Until none → removed" in out and 'The section "Fake section" (20 students)' in out
    assert "so they get this work" in out and "afterwards it's assigned to no one" in out


def test_only_students_cards_go_unless_asked(cards, capsys):
    assert asc.main(["--apply"]) == 0
    assert cards.left() == [12, 13] and "Done: 4 of 4" in capsys.readouterr().out
    assert asc.main(["--apply", "--include-groups", "--include-sections"]) == 0 and cards.left() == []


def test_a_chosen_item_only(cards, capsys):
    assert asc.main(["--title-prefix", "Fake lab", "--apply"]) == 0 and 21 in cards.left() and 11 not in cards.left()
    assert asc.main(["--assignment-id", "99", "--apply"]) == 2 and "99" in capsys.readouterr().err


def test_a_refused_or_unreadable_removal_is_never_done(cards, capsys):
    cards.refuse = {21}
    assert asc.main(["--apply"]) == 1
    out = capsys.readouterr().out
    assert "Done: 3 of 4" in out and 'Not done: "Fake retake": 1 Assign-to card(s) (Canvas refused it)' in out
    cards.down = True
    assert asc.main(["--apply"]) == 1 and "Unsure" in capsys.readouterr().out


# --- #1031 ----------------------------------------------------------------------

@pytest.fixture
def course(canvas, monkeypatch):  # noqa: F811
    canvas.own, canvas.keep, canvas.modules[1]["prerequisite_module_ids"] = {}, False, [10]

    def call(method, url, **kw):
        path = url.split("/courses/42/", 1)[1]
        if path.endswith("/assignment_overrides"):
            canvas.calls.append((method, url, None))
            return Resp(body=canvas.own.get(int(path.split("/")[1]), []))
        if method == "DELETE" and path.count("/") == 1:
            canvas.calls.append((method, url, None))
            if not canvas.keep:
                canvas.modules = [m for m in canvas.modules if str(m["id"]) != path.split("/")[1]]
                if canvas.lose_content:
                    canvas.content.pop("quizzes/555")
            return Resp(403 if canvas.keep else 200, {})
        return FakeCanvas.__call__(canvas, method, url, **kw)
    monkeypatch.setattr(module_remove.mim, "_request", call)
    return canvas


def _remove(*args):
    return module_remove.main(["--course-id", "42", *args])


def test_the_preview_says_what_stays_and_what_goes(course, capsys):
    assert _remove("--module", "Week 1") == 0
    out = capsys.readouterr().out
    assert course.writes() == [] and "5 item(s)" in out
    assert "Stays in the course, outside this module: 1 quiz, 1 page, 2 assignment" in out
    assert "Deleted with the module: 1 text header" in out and "No longer a prerequisite of: Reserves" in out


def test_it_is_removed_and_its_work_read_back(course, capsys):
    assert _remove("--module", "Week 1", "--apply") == 0
    assert [m["id"] for m in course.modules] == [20, 30, 31] and "Done." in capsys.readouterr().out


@pytest.mark.parametrize("name", ["Week 2", "Nope"])
def test_two_or_no_matches_stop(course, name):
    assert _remove("--module", name, "--apply") == 2 and course.writes() == []


def test_a_module_with_its_own_assign_to_is_refused(course, capsys):
    course.own = {10: [{"id": 1}]}
    assert _remove("--module", "Week 1", "--apply") == 2 and course.writes() == []
    assert "give its work to every student" in capsys.readouterr().out


def test_still_there_is_not_done_and_lost_work_is_unsure(course, capsys):
    course.keep = True
    assert _remove("--module", "Week 1", "--apply") == 1 and "Not done" in capsys.readouterr().err
    course.keep, course.lose_content = False, True
    assert _remove("--module", "Week 1", "--apply") == 1 and "Fake Quiz 1" in capsys.readouterr().err


def test_a_refresh_forgets_a_module_canvas_no_longer_has(folder):  # noqa: F811
    old = Path("canvas-copy/week-2-fake/_module.json")
    assert old.exists()
    del folder.mods[27]
    canvas_sync.cmd_init()
    assert not old.exists() and Path("canvas-copy/week-1-fake/_module.json").exists()


@pytest.mark.parametrize("held, said", [
    ({"published": False}, "it's unpublished"), ({"unlock_at": "2099-01-01T00:00:00Z"}, "locked until"),
    ({"prerequisite_module_ids": [20]}, "it has prerequisites"), ({"unlock_at": "2020-01-01T00:00:00Z"}, "")])
def test_a_module_that_keeps_its_work_closed_says_so(course, capsys, held, said):  # L37
    course.modules[0].update({"published": True, **held})
    assert _remove("--module", "Week 1") == 0
    out = capsys.readouterr().out
    assert ("may be able to open" in out) == bool(said) and said in out


def test_a_student_outside_the_section_that_stays_loses_the_work(cards, capsys):
    cards.items[0]["only_visible_to_overrides"] = True
    assert asc.main(["--title-prefix", "Fake lab"]) == 0
    assert "those students lose this work unless a card that stays covers them" in capsys.readouterr().out


def test_each_section_with_its_own_dates_says_if_its_students_can_submit():
    late = [{"name": "Fake A", "restrict_enrollments_to_section_dates": True, "end_at": "2027-01-05T06:59:00Z"}]
    out = course_dates.describe(_course(), late, DEN, dt.datetime(2026, 12, 30, tzinfo=dt.timezone.utc))
    assert "Students in other sections can't submit now." in out and 'Students in "Fake A" can submit now' in out


def test_a_due_date_alone_never_removes_an_override(capsys):
    assert atd.main(["--assignment-id", "1", "--due", "2026-12-17", "--remove-whole-course-override"]) == 2
    assert "needs --until" in capsys.readouterr().err

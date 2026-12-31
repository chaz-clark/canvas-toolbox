"""#886: set the Until (and due) date on chosen assignments and every override."""
from __future__ import annotations

import sys
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import assign_to_dates as atd  # noqa: E402

DEN = ZoneInfo("America/Denver")
UNTIL = "2026-12-18T06:59:00Z"   # Thu Dec 17 11:59 PM in Denver
SECS = {7: ("Fake Section A", 25)}


def _a(**kw):
    a = {"id": 150, "name": "2 -- Fake Alta 1", "due_at": "2026-12-17T06:59:00Z",
         "unlock_at": None, "lock_at": "2026-12-17T06:59:00Z", "overrides": [
             {"id": 1, "course_section_id": 7, "due_at": "2026-12-10T06:59:00Z",
              "lock_at": "2026-12-10T06:59:00Z"},
             {"id": 2, "student_ids": [900003], "lock_at": "2026-12-20T06:59:00Z"},
             {"id": 3, "student_ids": [900004], "due_at": "2026-12-12T06:59:00Z"},
             {"id": 4, "student_ids": [900005], "unassign_item": True}]}
    a.update(kw)
    return a


def _by(steps):
    return {(s["target"], s["id"]): s for s in steps}


def test_dates_are_read_in_the_course_time_zone_and_a_date_alone_is_1159_pm():
    assert atd.parse_when("2026-12-17", DEN) == UNTIL
    assert atd.parse_when("2026-12-17 17:00", DEN) == "2026-12-18T00:00:00Z"
    assert atd.parse_when("2026-12-18T06:59:00Z", DEN) == UNTIL
    for bad in ("Wednesday", "2026-12-17Z", "2026-12-17+00:00"):
        with pytest.raises(ValueError):
            atd.parse_when(bad, DEN)
    with pytest.raises(ValueError):          # no course time zone: a bare date is unclear
        atd.parse_when("2026-12-17", None)
    assert atd.parse_when("2026-12-17T23:59-07:00", None) == UNTIL


def test_every_override_that_sets_an_until_gets_the_new_one():
    s = _by(atd.plan(_a(), UNTIL, None, False, False, SECS, 25))
    assert s[("assignment", 150)]["set"] == {"lock_at": UNTIL}
    assert s[("override", 1)]["set"] == {"lock_at": UNTIL}
    assert s[("override", 2)]["action"] == "keep"                 # a student's later grace
    assert "never gets earlier" in s[("override", 2)]["note"]
    early = _a(overrides=[{"id": 2, "student_ids": [900003], "lock_at": "2026-12-12T06:59:00Z"}])
    assert _by(atd.plan(early, UNTIL, None, False, False, SECS, 25))[("override", 2)]["set"] == \
        {"lock_at": UNTIL}                                        # but moves later
    assert s[("override", 3)]["action"] == "keep"                 # takes the assignment's
    assert s[("override", 4)]["action"] == "keep"                 # unassign: left alone


def test_only_later_keeps_a_later_grace_and_an_until_of_none():
    s = _by(atd.plan(_a(lock_at=None), UNTIL, None, True, False, SECS, 25))
    assert s[("assignment", 150)]["action"] == "keep"
    assert s[("override", 2)]["action"] == "keep"
    assert s[("override", 1)]["set"] == {"lock_at": UNTIL}


def test_an_until_before_a_due_date_is_a_conflict_even_when_inherited():
    s = _by(atd.plan(_a(), "2026-12-11T06:59:00Z", None, False, False, SECS, 25))
    assert s[("assignment", 150)]["action"] == "conflict"
    assert s[("override", 3)]["action"] == "conflict"            # due Dec 12, inherits Until
    ok = _by(atd.plan(_a(), UNTIL, UNTIL, False, False, SECS, 25))
    assert all(x["action"] != "conflict" for x in ok.values())


def test_an_override_covering_everyone_is_removed_only_when_the_work_stays_visible():
    s = _by(atd.plan(_a(), UNTIL, None, False, True, SECS, 25))
    assert s[("override", 1)]["action"] == "remove"
    assert s[("override", 2)]["action"] == "keep"                 # a student's is kept
    only = _by(atd.plan(_a(only_visible_to_overrides=True), UNTIL, None, False, True, SECS, 25))
    assert only[("override", 1)]["action"] == "edit"
    assert "hide the work" in only[("override", 1)]["note"]
    part = _by(atd.plan(_a(), UNTIL, None, False, True, {7: ("A", 10)}, 25))
    assert part[("override", 1)]["action"] == "edit"              # a section of some students


def test_the_forms_keep_the_date_trio_and_the_students():
    a = _a()
    a["overrides"][1]["lock_at"] = "2026-12-12T06:59:00Z"   # a student's earlier Until
    steps = _by(atd.plan(a, UNTIL, None, False, False, SECS, 25))
    dates = {"due_at": "2026-12-17T06:59:00Z", "unlock_at": None, "lock_at": UNTIL}
    assert atd._body(steps[("assignment", 150)], a) == {"json": {"assignment": dates}}
    hidden = {**a, "only_visible_to_overrides": True}      # else Canvas assigns it to everyone (L65)
    assert atd._body(steps[("assignment", 150)], hidden) == {
        "json": {"assignment": {**dates, "only_visible_to_overrides": True}}}
    form = atd._body(steps[("override", 2)], a)["data"]
    assert ("assignment_override[student_ids][]", 900003) in form
    assert ("assignment_override[lock_at]", UNTIL) in form


def test_landed_reads_the_change_back_to_the_minute():
    a = _a()
    steps = _by(atd.plan(a, UNTIL, None, False, True, SECS, 25))
    after = {**a, "lock_at": "2026-12-18T06:59:59Z",
             "overrides": [{"id": 2, "student_ids": [900003], "lock_at": UNTIL}]}
    assert atd.landed(steps[("assignment", 150)], after)
    assert atd.landed(steps[("override", 1)], after)             # removed
    assert atd.landed(steps[("override", 2)], after)
    assert not atd.landed(steps[("override", 2)], {**after, "overrides": [{"id": 2}]})
    # a PUT that dropped the override's students didn't land (#506)
    assert not atd.landed(steps[("override", 2)],
                          {**after, "overrides": [{"id": 2, "student_ids": [], "lock_at": UNTIL}]})
    assert not atd.landed(steps[("assignment", 150)], None)


class _Resp:
    def __init__(self, code):
        self.status_code = code


@pytest.fixture
def canvas(monkeypatch):
    sent = []
    monkeypatch.setattr(atd, "_env_canvas", lambda: ("tok", "1", "https://canvas.invalid"))
    monkeypatch.setattr(atd, "guard_enforce", lambda *a, **k: None)
    monkeypatch.setattr(atd, "read_assignments", lambda *a: [_a()])
    monkeypatch.setattr(atd, "sections", lambda *a: SECS)
    monkeypatch.setattr(atd, "_get", lambda *a, **k: {"time_zone": "America/Denver",
                                                      "total_students": 25})
    state = {"code": 200}

    def request(method, url, **kw):
        sent.append((method, url))
        return _Resp(state["code"])
    monkeypatch.setattr(atd._cr, "request", request)
    monkeypatch.setattr(atd._time, "sleep", lambda s: None)
    return sent, state


def test_preview_changes_nothing(canvas, capsys):
    sent, _ = canvas
    assert atd.main(["--assignment-id", "150", "--until", "2026-12-17"]) == 0
    out = capsys.readouterr().out
    assert sent == [] and "Preview only" in out and "never gets earlier" in out
    assert "900003" not in out


def test_a_conflict_stops_before_anything_is_sent(canvas, capsys):
    sent, _ = canvas
    assert atd.main(["--assignment-id", "150", "--until", "2026-12-10", "--apply"]) == 2
    assert sent == [] and "Nothing was changed" in capsys.readouterr().err


def test_apply_reports_done_and_not_done_from_the_read_back(canvas, monkeypatch, capsys):
    sent, state = canvas
    a = _a()
    done = {**a, "lock_at": UNTIL, "overrides": [
        {**o, "lock_at": UNTIL} if o["id"] in (1, 2) else o for o in a["overrides"]]}
    monkeypatch.setattr(atd, "read_back", lambda *x: done)
    assert atd.main(["--assignment-id", "150", "--until", "2026-12-17", "--apply"]) == 0
    assert [m for m, _ in sent] == ["PUT", "PUT"]
    assert "Done: 2 change(s)." in capsys.readouterr().out
    sent.clear()
    state["code"] = 400
    monkeypatch.setattr(atd, "read_back", lambda *x: a)
    assert atd.main(["--assignment-id", "150", "--until", "2026-12-17", "--apply"]) == 1
    out = capsys.readouterr().out
    assert "Not done: 2" in out and "Canvas refused it" in out and "900003" not in out
    sent.clear()
    state["code"] = 200                     # accepted, but Canvas doesn't show it: not done
    assert atd.main(["--assignment-id", "150", "--until", "2026-12-17", "--apply"]) == 1
    assert "Canvas doesn't show it" in capsys.readouterr().out
    monkeypatch.setattr(atd, "read_back", lambda *x: None)   # couldn't read back: unsure
    assert atd.main(["--assignment-id", "150", "--until", "2026-12-17", "--apply"]) == 1
    assert "Unsure: 2" in capsys.readouterr().out


def test_removing_an_override_with_later_dates_is_held_back_by_only_later():
    a = _a(due_at="2026-12-15T06:59:00Z", lock_at="2026-12-15T06:59:00Z", overrides=[
        {"id": 1, "course_section_id": 7, "due_at": "2026-12-24T06:59:00Z",
         "lock_at": "2026-12-25T06:59:00Z"}])
    s = _by(atd.plan(a, UNTIL, None, True, True, SECS, 25))
    assert s[("override", 1)]["action"] == "keep" and "less time" in s[("override", 1)]["note"]
    gone = _by(atd.plan(a, UNTIL, None, False, True, SECS, 25))[("override", 1)]
    assert gone["action"] == "remove"
    text = atd.describe(a, [gone], DEN)
    assert "students get Due" in text and "(earlier than it is now)" in text


def test_an_until_of_none_getting_a_date_is_marked():
    a = _a(lock_at=None, overrides=[])
    steps = atd.plan(a, UNTIL, None, False, False, SECS, 25)
    assert "(earlier than it is now: none)" in atd.describe(a, steps, DEN)


def test_no_removal_when_the_assignments_own_dates_were_refused(canvas, monkeypatch, capsys):
    sent, state = canvas
    state["code"] = 400
    monkeypatch.setattr(atd, "read_back", lambda *x: _a())
    assert atd.main(["--assignment-id", "150", "--until", "2026-12-17",
                     "--remove-whole-course-override", "--apply"]) == 1
    assert "DELETE" not in [m for m, _ in sent]
    assert "left in place" in capsys.readouterr().out


def test_a_new_quiz_gets_no_external_tool_reminder(canvas, monkeypatch, capsys):
    monkeypatch.setattr(atd, "read_assignments", lambda *a: [
        _a(submission_types=["external_tool"], is_quiz_lti_assignment=True)])
    atd.main(["--assignment-id", "150", "--until", "2026-12-17"])
    assert "external tool" not in capsys.readouterr().out


# --- #982: only what never closes ---------------------------------------------------

def _open(**kw):
    return {"id": 1, "name": "Fake open", "published": True, "due_at": None, "unlock_at": None,
            "lock_at": None, "overrides": [], **kw}


@pytest.mark.parametrize("a, never", [
    (_open(), True), (_open(lock_at=UNTIL), False),
    (_open(lock_at=UNTIL, overrides=[{"id": 1, "course_section_id": 7, "lock_at": None}]), True),
    (_open(lock_at=UNTIL, overrides=[{"id": 1, "student_ids": [1], "lock_at": None}]), False),
    # assigned only to its overrides: the assignment's own Until reaches no one
    (_open(only_visible_to_overrides=True, overrides=[{"id": 1, "course_section_id": 7, "lock_at": UNTIL}]), False),
    (_open(lock_at=UNTIL, overrides=[{"id": 1, "group_id": 4, "lock_at": None}]), False),
    (_open(only_visible_to_overrides=True, overrides=[{"id": 1, "course_section_id": 7}]), True)])
def test_what_never_closes(a, never):
    assert atd.never_closes(a) is never


def test_a_date_already_set_stays():
    a = _open(overrides=[{"id": 1, "course_section_id": 7, "lock_at": "2026-12-10T06:59:00Z"},
                         {"id": 2, "course_section_id": 8, "lock_at": None},
                         {"id": 3, "student_ids": [900003], "lock_at": None}])
    s = _by(atd.plan(a, UNTIL, None, False, False, {**SECS, 8: ("Fake Section B", 5)}, 30, True))
    assert s[("assignment", 1)]["set"] == {"lock_at": UNTIL} == s[("override", 2)]["set"]
    assert s[("override", 1)]["action"] == "keep" == s[("override", 3)]["action"]
    assert "never gets earlier" in s[("override", 3)]["note"]


def test_only_without_until_lists_what_it_changes_and_what_it_leaves(canvas, monkeypatch, capsys):
    sent, _ = canvas
    monkeypatch.setattr(atd, "read_assignments", lambda *a: [
        _open(), _open(id=2, name="Fake closed", lock_at=UNTIL), _open(id=3, name="Fake hidden", published=False)])
    monkeypatch.setattr(atd, "_get_all", lambda *a: [
        {"id": 9, "title": "Fake practice", "published": True, "assignment_id": None, "lock_at": None},
        {"id": 8, "title": "Fake graded", "published": True, "assignment_id": 2, "lock_at": None}])
    assert atd.main(["--only-without-until", "--until", "2026-12-17"]) == 0
    out = capsys.readouterr().out
    assert sent == [] and "these 1 change(s)" in out and '"Fake open" (assignment 1)' in out
    assert 'already have an Until (1): "Fake closed"' in out and "Fake hidden" not in out
    assert '"Fake practice"' in out and "Fake graded" not in out
    atd.main(["--only-without-until", "--assignment-id", "1,2,77", "--until", "2026-12-17"])
    assert capsys.readouterr().err.strip() == "No assignment 77 in this course."  # 2 is only left alone


def test_a_group_or_student_left_open_is_said_not_called_closed(canvas, monkeypatch, capsys):
    monkeypatch.setattr(atd, "_get_all", lambda *a: [])
    monkeypatch.setattr(atd, "read_assignments", lambda *a: [
        _open(name="Fake group", lock_at=UNTIL, overrides=[{"id": 1, "group_id": 4, "lock_at": None}]),
        _open(id=2, name="Fake one student", only_visible_to_overrides=True,
              overrides=[{"id": 2, "student_ids": [900003], "lock_at": None}])])
    assert atd.main(["--only-without-until", "--until", "2026-12-17"]) == 0
    out = capsys.readouterr().out
    assert "already have an Until" not in out and 'never close: change those in Canvas (2): "Fake group"' in out


@pytest.mark.parametrize("pick", [["--title-prefix", "Lbas"], ["--title-prefix", "Fake hidden"]])
def test_a_choice_that_matches_nothing_isnt_called_closed(canvas, monkeypatch, capsys, pick):
    monkeypatch.setattr(atd, "read_assignments", lambda *a: [_open(), _open(id=3, name="Fake hidden", published=False)])
    assert atd.main(["--only-without-until", *pick, "--until", "2026-12-17"]) == 2
    assert "No published assignment matched" in capsys.readouterr().out


@pytest.mark.parametrize("extra", [["--due", "2026-12-17", "--until", "2026-12-17"], [],
                                   ["--until", "2026-12-17", "--only-later"]])
def test_only_without_until_takes_an_until_and_nothing_else(canvas, extra):
    assert atd.main(["--only-without-until", *extra]) == 2

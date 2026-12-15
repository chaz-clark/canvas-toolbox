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
    with pytest.raises(ValueError):
        atd.parse_when("Wednesday", DEN)


def test_every_override_that_sets_an_until_gets_the_new_one():
    s = _by(atd.plan(_a(), UNTIL, None, False, False, SECS, 25))
    assert s[("assignment", 150)]["set"] == {"lock_at": UNTIL}
    assert s[("override", 1)]["set"] == {"lock_at": UNTIL}
    assert s[("override", 2)]["set"] == {"lock_at": UNTIL}       # earlier than its grace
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
    assert s[("override", 2)]["action"] == "edit"                 # a student's is kept
    only = _by(atd.plan(_a(only_visible_to_overrides=True), UNTIL, None, False, True, SECS, 25))
    assert only[("override", 1)]["action"] == "edit"
    assert "hide the work" in only[("override", 1)]["note"]
    part = _by(atd.plan(_a(), UNTIL, None, False, True, {7: ("A", 10)}, 25))
    assert part[("override", 1)]["action"] == "edit"              # a section of some students


def test_the_forms_keep_the_date_trio_and_the_students():
    a = _a()
    steps = _by(atd.plan(a, UNTIL, None, False, False, SECS, 25))
    assert atd._form(steps[("assignment", 150)], a) == [
        ("assignment[due_at]", "2026-12-17T06:59:00Z"), ("assignment[unlock_at]", ""),
        ("assignment[lock_at]", UNTIL)]
    form = atd._form(steps[("override", 2)], a)
    assert ("assignment_override[student_ids][]", 900003) in form
    assert ("assignment_override[lock_at]", UNTIL) in form


def test_landed_reads_the_change_back_to_the_minute():
    a = _a()
    steps = _by(atd.plan(a, UNTIL, None, False, True, SECS, 25))
    after = {**a, "lock_at": "2026-12-18T06:59:59Z",
             "overrides": [{"id": 2, "lock_at": UNTIL}]}
    assert atd.landed(steps[("assignment", 150)], after)
    assert atd.landed(steps[("override", 1)], after)             # removed
    assert atd.landed(steps[("override", 2)], after)
    assert not atd.landed(steps[("override", 2)], {**after, "overrides": [{"id": 2}]})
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
    return sent, state


def test_preview_changes_nothing(canvas, capsys):
    sent, _ = canvas
    assert atd.main(["--assignment-id", "150", "--until", "2026-12-17"]) == 0
    out = capsys.readouterr().out
    assert sent == [] and "Preview only" in out and "(earlier than now)" in out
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
    assert [m for m, _ in sent] == ["PUT", "PUT", "PUT"]
    assert "Done: 3 change(s)." in capsys.readouterr().out
    sent.clear()
    state["code"] = 400
    monkeypatch.setattr(atd, "read_back", lambda *x: a)
    assert atd.main(["--assignment-id", "150", "--until", "2026-12-17", "--apply"]) == 1
    out = capsys.readouterr().out
    assert "Not done: 3" in out and "Canvas refused it" in out and "900003" not in out

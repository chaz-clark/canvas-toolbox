"""#885: a read-only report of who each assignment is assigned to, with each
override's dates; students are counted, never named or listed by user ID."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import assign_to_report as atr  # noqa: E402

SECS = {7: ("Fake Section A", 20), 8: ("Fake Section B", 5)}
A = {"id": 150, "name": "2 -- Fake Alta 1", "published": True,
     "submission_types": ["external_tool"], "due_at": "2026-12-17T06:59:00Z",
     "lock_at": "2026-12-17T06:59:00Z", "unlock_at": None,
     "overrides": [
         {"id": 1, "course_section_id": 7, "due_at": "2026-12-10T06:59:00Z",
          "lock_at": "2026-12-10T06:59:00Z"},
         {"id": 2, "student_ids": [900003, 900004], "lock_at": "2026-12-20T06:59:00Z"},
         {"id": 3, "student_ids": []},
         {"id": 4, "group_id": 55, "due_at": "2026-12-18T06:59:00Z"},
     ]}


def test_each_override_says_who_by_count_and_marks_an_earlier_until():
    r = atr.report(A, SECS, None, 25)
    kinds = [(o["kind"], o["who"], o["closes_earlier"]) for o in r["overrides"]]
    assert kinds == [("section", 'the section "Fake Section A" (20 students)', True),
                     ("students", "2 students", False),
                     ("empty", "no students (an override with nobody in it)", False),
                     ("group", "a group (Canvas group 55)", False)]
    assert r["effective"] == "students not in an override get the assignment's own dates"


def test_when_sections_cover_every_student_its_own_dates_apply_to_no_one():
    a = {**A, "overrides": [A["overrides"][0], {"id": 9, "course_section_id": 8}]}
    assert "apply to no one" in atr.report(a, SECS, None, 25)["effective"]
    only = {**A, "only_visible_to_overrides": True}
    r = atr.report(only, SECS, None, 25)
    assert r["assigned_to"] == "only the students in its overrides"
    assert r["effective"] == "only the students in its overrides can see it"


def test_an_until_of_none_never_closes():
    a = {**A, "lock_at": None}
    assert atr.report(a, SECS)["overrides"][0]["closes_earlier"] is True
    b = {**A, "overrides": [{"id": 1, "course_section_id": 7, "lock_at": None}]}
    assert atr.report(b, SECS)["overrides"][0]["closes_earlier"] is False


def test_the_words_never_list_a_student_and_remind_about_external_tools():
    text = atr.describe(atr.report(A, SECS, None, 25))
    assert "900003" not in text and "900004" not in text
    assert "closes before the assignment's own Until" in text
    assert "external tool" in text and "So: students not in an override" in text


def test_choose_by_id_or_title_start():
    rows = [{"id": 1, "name": "2 -- a"}, {"id": 2, "name": "3 -- b"}, {"id": 3, "name": "x"}]
    assert [a["id"] for a in atr.choose(rows, {3}, ["2 --"])] == [1, 3]


def test_modules_choose_assignments_quizzes_and_discussions(monkeypatch):
    rows = [{"id": 1, "name": "a"}, {"id": 2, "name": "q", "quiz_id": 70},
            {"id": 3, "name": "d", "discussion_topic": {"id": 80}}]
    pages = {"/modules": [{"id": 5, "name": "Week 3"}],
             "/modules/5/items": [{"type": "Assignment", "content_id": 1},
                                  {"type": "Quiz", "content_id": 70},
                                  {"type": "Discussion", "content_id": 80},
                                  {"type": "Page", "content_id": 1}]}
    monkeypatch.setattr(atr, "_get_all", lambda url, h, p=None: pages[url.split("/1", 1)[1]])
    ids, missing = atr.module_assignment_ids("x/1", {}, ["week 3", "Nope"], rows)
    assert ids == {1, 2, 3} and missing == ["Nope"]


@pytest.fixture
def canvas(monkeypatch):
    monkeypatch.setattr(atr, "_env_canvas", lambda: ("tok", "1", "https://canvas.invalid"))
    monkeypatch.setattr(atr, "guard_enforce", lambda *a, **k: None)
    monkeypatch.setattr(atr, "read_assignments", lambda *a: [A])
    monkeypatch.setattr(atr, "sections", lambda *a: SECS)
    monkeypatch.setattr(atr, "_get", lambda *a, **k: {"time_zone": "America/Denver",
                                                      "total_students": 25})


def test_main_prints_the_report_in_the_course_time_zone(canvas, capsys):
    assert atr.main(["--title-prefix", "2 --"]) == 0
    out = capsys.readouterr().out
    assert "Wed Dec 9 2026, 11:59 PM" in out or "Wed Dec 09 2026, 11:59 PM" in out
    assert "1 override(s) close before" in out and "900003" not in out


def test_main_json_counts_students(canvas, capsys):
    assert atr.main(["--assignment-id", "150", "--format", "json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data[0]["overrides"][1]["students"] == 2
    assert "900003" not in json.dumps(data)


def test_main_needs_a_choice(capsys):
    assert atr.main([]) == 2
    assert "Choose the assignments" in capsys.readouterr().err

"""#894: the course folder records each item's Assign-to cards: the Everyone card,
then every other, students counted and never listed by user ID."""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import _assign_to_cards as atc  # noqa: E402
import canvas_sync as cs  # noqa: E402

SECS = {7: ("Fake Section A", 20)}
A = {"id": 2, "quiz_id": None, "overrides": [
    {"id": 1, "student_ids": [900003], "due_at": "2027-01-10T06:59:00Z", "lock_at": None},
    {"id": 2, "course_section_id": 7, "lock_at": "2026-12-10T06:59:00Z"},
    {"id": 3, "group_id": 55, "due_at": "2026-12-18T06:59:00Z"}]}


def test_each_card_says_who_and_only_the_dates_it_sets():
    c = atc.cards(A, SECS)
    assert c["everyone_card"].startswith("every student not in another card")
    assert c["other_cards"] == [
        {"kind": "students", "who": "1 student", "students": 1,
         "due_at": "2027-01-10T06:59:00Z", "lock_at": None},
        {"kind": "section", "who": 'the section "Fake Section A" (20 students)',
         "lock_at": "2026-12-10T06:59:00Z"},
        {"kind": "group", "who": "a group (Canvas group 55)", "due_at": "2026-12-18T06:59:00Z"}]
    assert "900003" not in json.dumps(c)
    only = atc.cards({**A, "only_visible_to_overrides": True}, SECS)
    assert only["everyone_card"].startswith("only the students in the other cards")


def test_a_module_item_finds_its_assignment():
    rows = [{"id": 1}, {"id": 2, "quiz_id": 70}, {"id": 3, "discussion_topic": {"id": 80}}]
    m = atc.by_item(rows)
    assert m[("Assignment", 1)]["id"] == 1 and m[("Quiz", 70)]["id"] == 2
    assert m[("Discussion", 80)]["id"] == 3


def test_an_updates_check_leaves_the_cards_out():
    """A student's new card isn't a change to the item: the changed-in-Canvas check
    (#646) hashes the item without them, as it was before #894."""
    plain = {"name": "x", "due_at": "2026-12-01T00:00:00Z"}
    assert cs._item_text("Assignment", {**plain, "assign_to": atc.cards(A, SECS)}) == \
        cs._item_text("Assignment", plain)


def test_cards_are_added_only_when_read(monkeypatch):
    assert cs._with_cards({"name": "x"}, None, "Assignment", 2) == {"name": "x"}
    got = cs._with_cards({"name": "x"}, {("Assignment", 2): {"other_cards": []}}, "Assignment", "2")
    assert got["assign_to"] == {"other_cards": []}

    def refused(path, params=None):
        cs._LAST_GET_ERROR = "Unauthorized"
        return []
    monkeypatch.setattr(cs, "_get", refused)
    assert cs._read_assign_to_cards("1") is None       # an error isn't "no other cards"

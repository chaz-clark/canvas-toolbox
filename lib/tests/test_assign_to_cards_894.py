"""#894: the course folder records each item's Assign-to cards: the Everyone card,
then every other, students counted and never listed by user ID."""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import _assign_to_cards as atc  # noqa: E402
import canvas_sync as cs  # noqa: E402

SECS = {7: ("Fake Section A", 20), 8: ("Fake Section B", 5)}  # one card covers A
A = {"id": 2, "quiz_id": None, "overrides": [
    {"id": 1, "student_ids": [900003], "due_at": "2027-01-10T06:59:00Z", "lock_at": None},
    {"id": 2, "course_section_id": 7, "lock_at": "2026-12-10T06:59:00Z"},
    {"id": 3, "group_id": 55, "due_at": "2026-12-18T06:59:00Z"}]}


def test_each_card_says_who_and_only_the_dates_it_sets():
    c = atc.cards(A, SECS)
    assert c["everyone_card"].startswith("every student not in another Assign-to card")
    assert c["other_cards"] == [
        {"kind": "students", "who": "1 student", "students": 1,
         "due_at": "2027-01-10T06:59:00Z", "lock_at": None},
        {"kind": "section", "who": 'the section "Fake Section A" (20 students)', "students": 20,
         "lock_at": "2026-12-10T06:59:00Z"},
        {"kind": "group", "who": "a group", "due_at": "2026-12-18T06:59:00Z"}]
    assert "900003" not in json.dumps(c) and "55" not in json.dumps(c)
    assert c["everyone_card_dates"] == {"due_at": None, "unlock_at": None, "lock_at": None}
    only = atc.cards({**A, "only_visible_to_overrides": True}, SECS)
    assert only["everyone_card"].startswith("only the students in the other Assign-to cards")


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

    monkeypatch.setattr(cs, "_LAST_GET_ERROR", "")      # restored after the test

    def refused(path, params=None):
        cs._LAST_GET_ERROR = "Unauthorized"
        return []
    monkeypatch.setattr(cs, "_get", refused)
    assert cs._read_assign_to_cards("1") is None       # an error isn't "no other cards"


def test_a_group_is_counted_never_named_or_numbered():
    c = atc.cards(A, SECS, groups={55: 1})
    assert c["other_cards"][2] == {"kind": "group", "who": "a group (1 student)", "students": 1,
                                   "due_at": "2026-12-18T06:59:00Z"}


def test_when_every_student_is_in_another_card_the_class_dates_apply_to_no_one():
    no_one = "every student is in another Assign-to card, so these dates apply to no one"
    assert atc.cards({"overrides": [{"course_id": 1, "due_at": "x"}]}, {})["everyone_card"] == no_one
    one = {7: ("Fake Section A", 20)}
    assert atc.cards(A, one)["everyone_card"] == no_one           # its only section is covered
    assert atc.cards(A, SECS)["everyone_card"].startswith("every student not in another")


def test_refreshing_one_item_keeps_its_cards(monkeypatch, tmp_path):
    f = tmp_path / "a1.json"
    f.write_text("{}")
    index = {"files": {str(f): {"type": "Assignment", "canvas_id": 2}}}
    monkeypatch.setattr(cs, "_load_index", lambda: index)
    monkeypatch.setattr(cs, "_save_index", lambda i: None)
    monkeypatch.setattr(cs, "_log_push", lambda *a, **k: None)
    monkeypatch.setattr("builtins.input", lambda *a: "")
    monkeypatch.setattr(cs, "_pull_assignment", lambda c, i: {"canvas_id": 2, "name": "x"})
    monkeypatch.setattr(cs, "_read_assign_to_cards",
                        lambda c: {("Assignment", 2): {"other_cards": [{"kind": "students"}]}})
    cs.cmd_pull("a1.json")
    saved = json.loads(f.read_text())
    assert saved["assign_to"] == {"other_cards": [{"kind": "students"}]}
    # the recorded version is the item without its cards, as a full refresh records it
    assert index["files"][str(f)]["canvas_hash"] == cs._text_hash(
        cs._item_text("Assignment", {"canvas_id": 2, "name": "x"}))

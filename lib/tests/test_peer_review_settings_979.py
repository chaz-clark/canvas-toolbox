"""#979 (#914 item 5): an assignment's peer-review settings are in its file in the
course folder, so an update sends them; an assignment without peer review keeps the
file it had."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import canvas_sync as cs  # noqa: E402

PLAIN = {"id": 2, "name": "Lab (fake)", "description": "", "points_possible": 10,
         "grading_type": "points", "due_at": None, "lock_at": None, "unlock_at": None,
         "submission_types": ["online_text_entry"], "allowed_extensions": [],
         "omit_from_final_grade": False, "published": True, "peer_reviews": False,
         "anonymous_peer_reviews": False, "automatic_peer_reviews": False}
PEER = {**PLAIN, "peer_reviews": True, "anonymous_peer_reviews": True,
        "automatic_peer_reviews": True, "peer_review_count": 2,
        "peer_reviews_assign_at": "2027-01-12T06:59:00Z"}


def _canvas(monkeypatch, data):
    monkeypatch.setattr(cs, "_get", lambda path, params=None: dict(data))


def test_a_peer_reviewed_assignments_file_holds_its_settings(monkeypatch):
    _canvas(monkeypatch, PEER)
    got = cs._pull_assignment("1", 2)
    assert {k: got[k] for k in cs._PEER_REVIEW_FIELDS} == {
        "peer_reviews": True, "automatic_peer_reviews": True, "peer_review_count": 2,
        "anonymous_peer_reviews": True, "peer_reviews_assign_at": "2027-01-12T06:59:00Z"}


def test_an_assignment_without_peer_review_keeps_the_file_it_had(monkeypatch):
    _canvas(monkeypatch, PLAIN)
    assert not set(cs._pull_assignment("1", 2)) & set(cs._PEER_REVIEW_FIELDS)


def _push(monkeypatch, tmp_path, file_data):
    f = tmp_path / "lab.json"
    f.write_text(json.dumps(file_data))
    sent = {}
    monkeypatch.setattr(cs, "_put", lambda path, body: sent.update(body["assignment"]) or {})
    assert cs._push_assignment(f, {"canvas_id": 2})
    return sent


def test_an_update_sends_the_settings_the_file_holds(monkeypatch, tmp_path):
    sent = _push(monkeypatch, tmp_path, {"name": "Lab (fake)", "peer_reviews": True,
                                          "submission_types": ["online_upload"],
                                          "automatic_peer_reviews": True, "peer_review_count": 3})
    assert sent["peer_reviews"] is True and sent["peer_review_count"] == 3
    assert "anonymous_peer_reviews" not in sent  # not in the file, not sent


def test_a_file_without_them_leaves_canvas_peer_review_alone(monkeypatch, tmp_path):
    sent = _push(monkeypatch, tmp_path, {"name": "Lab (fake)"})
    assert not set(sent) & set(cs._PEER_REVIEW_FIELDS)


def _recorded(data):
    return cs._text_hash(cs._item_text("Assignment", data))


def test_a_folder_refreshed_before_979_isnt_told_the_assignment_changed(monkeypatch):
    _canvas(monkeypatch, PEER)
    now = cs._pull_assignment("1", 2)
    before = {k: v for k, v in now.items() if k not in cs._PEER_REVIEW_FIELDS}
    assert cs._canvas_check("Assignment", {"canvas_id": 2, "canvas_hash": _recorded(before)},
                            "canvas_hash", {"name": "Lab (fake)"}) == "same"
    assert cs._canvas_check("Assignment", {"canvas_id": 2, "canvas_hash": _recorded(now)},
                            "canvas_hash") == "same"


def test_a_change_made_in_canvas_is_still_caught(monkeypatch):
    _canvas(monkeypatch, PEER)
    then = cs._pull_assignment("1", 2)
    _canvas(monkeypatch, {**PEER, "peer_review_count": 4})          # peer settings changed
    assert cs._canvas_check("Assignment", {"canvas_id": 2, "canvas_hash": _recorded(then)},
                            "canvas_hash") == "changed"
    old = {k: v for k, v in then.items() if k not in cs._PEER_REVIEW_FIELDS}
    _canvas(monkeypatch, {**PEER, "points_possible": 20})           # another field, old record
    assert cs._canvas_check("Assignment", {"canvas_id": 2, "canvas_hash": _recorded(old)},
                            "canvas_hash", {"name": "Lab (fake)"}) == "changed"


def test_a_record_made_after_979_still_catches_peer_review_turned_on_in_canvas(monkeypatch):
    """Peer review off at a refresh after #979 (no fields recorded), then turned on
    in Canvas: that's a change, not an old record."""
    _canvas(monkeypatch, PLAIN)
    then = cs._pull_assignment("1", 2)
    _canvas(monkeypatch, PEER)
    meta = {"canvas_id": 2, "canvas_hash": _recorded(then), cs._PEER_MARK: True}
    assert cs._canvas_check("Assignment", meta, "canvas_hash", {"name": "x"}) == "changed"


def test_an_old_record_with_peer_settings_in_the_file_is_still_checked(monkeypatch):
    _canvas(monkeypatch, PEER)
    old = {k: v for k, v in cs._pull_assignment("1", 2).items()
           if k not in cs._PEER_REVIEW_FIELDS}
    meta = {"canvas_id": 2, "canvas_hash": _recorded(old)}
    assert cs._canvas_check("Assignment", meta, "canvas_hash", {"peer_reviews": False}) == "changed"
    assert cs._canvas_check("Assignment", meta, "canvas_hash", None) == "changed"


def test_manual_peer_review_writes_no_empty_settings(monkeypatch):
    manual = {**PEER, "automatic_peer_reviews": False, "peer_review_count": None,
              "peer_reviews_assign_at": None}
    _canvas(monkeypatch, manual)
    got = cs._pull_assignment("1", 2)
    assert got["peer_reviews"] is True and "peer_review_count" not in got
    assert "peer_reviews_assign_at" not in got


def test_peer_review_isnt_turned_on_for_a_kind_canvas_doesnt_peer_review(monkeypatch, tmp_path, capsys):
    f = tmp_path / "paper.json"
    f.write_text(json.dumps({"name": "x", "submission_types": ["on_paper"], "peer_reviews": True}))
    monkeypatch.setattr(cs, "_put", lambda *a: pytest.fail("sent"))
    assert cs._push_assignment(f, {"canvas_id": 2}) is False
    assert "only text entry and file upload" in capsys.readouterr().out
    f.write_text(json.dumps({"name": "x", "submission_types": ["on_paper"], "peer_reviews": False}))
    monkeypatch.setattr(cs, "_put", lambda *a: {})
    assert cs._push_assignment(f, {"canvas_id": 2})  # turning it off is fine


def test_each_new_record_is_marked(monkeypatch):
    entry = {"canvas_id": 2}
    monkeypatch.setattr(cs, "_canvas_text", lambda k, m: "{}")
    cs._record_canvas_version("Assignment", entry)
    assert entry[cs._PEER_MARK] is True
    page = {"page_url": "x"}
    cs._record_canvas_version("Page", page)
    assert cs._PEER_MARK not in page

"""An update keeps a quiz or assignment only for the students in its Assign To cards.

Canvas turns `only_visible_to_overrides` off on an assignment update that carries a
due date and doesn't send the setting again, even when the date is unchanged (L65).
Seen 2026-12-23: 15 hidden Classic Quiz reserves were assigned to everyone after an
update that changed only their descriptions.
"""
import importlib.util
import json
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
spec = importlib.util.spec_from_file_location("canvas_sync", TOOLS / "canvas_sync.py")
cs = importlib.util.module_from_spec(spec)
sys.modules["canvas_sync"] = cs
spec.loader.exec_module(cs)

DATES = {"due_at": "2027-01-10T06:59:00Z", "lock_at": None, "unlock_at": "2027-01-04T07:00:00Z"}


class _Canvas:
    """A fake Canvas holding one assignment (17) behind one Classic Quiz (7). With
    `resets`, an assignment update with a due date and no setting turns it off, as
    Canvas does."""

    def __init__(self, hidden, resets=True, keeps=True):
        self.hidden, self.resets, self.keeps = hidden, resets, keeps
        self.puts = []

    def get(self, endpoint, params=None):
        assert endpoint == "/courses/1/assignments/17", endpoint
        return {"id": 17, "only_visible_to_overrides": self.hidden, **DATES}

    def put(self, endpoint, payload):
        self.puts.append((endpoint, payload))
        sent = payload.get("assignment") or {}
        if endpoint.endswith("/assignments/17") and sent.get("due_at"):
            if "only_visible_to_overrides" in sent and self.keeps:
                self.hidden = sent["only_visible_to_overrides"]
            elif self.resets:
                self.hidden = False
        return {"success": True}


def _push_quiz(monkeypatch, tmp_path, canvas):
    monkeypatch.setattr(cs, "CANVAS_COURSE_ID", "1")
    monkeypatch.setattr(cs, "_get", canvas.get)
    monkeypatch.setattr(cs, "_put", canvas.put)
    f = tmp_path / "reserve.json"
    f.write_text(json.dumps({"title": "Reserve (fake)", "assignment_id": 17,
                             "description": "<p>new words</p>", **DATES}))
    return cs._push_quiz(f, {"canvas_id": 7})


def test_hidden_quiz_stays_hidden_after_a_description_change(monkeypatch, tmp_path):
    canvas = _Canvas(hidden=True)
    assert _push_quiz(monkeypatch, tmp_path, canvas) is True
    endpoint, payload = canvas.puts[-1]
    assert endpoint == "/courses/1/assignments/17"
    assert payload["assignment"]["only_visible_to_overrides"] is True
    assert payload["assignment"]["due_at"] == DATES["due_at"]
    assert canvas.hidden is True


def test_quiz_assigned_to_everyone_is_sent_as_before(monkeypatch, tmp_path):
    canvas = _Canvas(hidden=False)
    assert _push_quiz(monkeypatch, tmp_path, canvas) is True
    assert canvas.puts[-1] == ("/courses/1/assignments/17", {"assignment": DATES})
    assert canvas.hidden is False


def test_canvas_assigning_it_to_everyone_anyway_is_not_done(monkeypatch, tmp_path, capsys):
    canvas = _Canvas(hidden=True, keeps=False)
    assert _push_quiz(monkeypatch, tmp_path, canvas) is False
    out = capsys.readouterr().out
    assert "Not done: Canvas now assigns this to everyone" in out


def test_not_done_makes_the_update_exit_1(monkeypatch, tmp_path):
    """The whole update: one hidden quiz Canvas assigns to everyone → exit 1."""
    canvas = _Canvas(hidden=True, keeps=False)
    monkeypatch.setattr(cs, "CANVAS_COURSE_ID", "1")
    monkeypatch.setattr(cs, "_get", canvas.get)
    monkeypatch.setattr(cs, "_put", canvas.put)
    f = tmp_path / "reserve.json"
    f.write_text(json.dumps({"title": "Reserve (fake)", "assignment_id": 17, **DATES}))
    index = {"files": {str(f): {"type": "Quiz", "canvas_id": 7, "hash": "old"}}}
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cs, "_check_env", lambda: None)
    monkeypatch.setattr(cs, "_load_index", lambda: index)
    monkeypatch.setattr(cs, "_save_index", lambda i: None)
    monkeypatch.setattr(cs, "_log_push", lambda *a, **k: None)
    monkeypatch.setattr(cs, "_ok_to_send", lambda *a: "same")
    monkeypatch.setattr(cs, "_record_canvas_version", lambda *a: None)
    monkeypatch.setattr(cs, "_share_canvas_version", lambda *a: None)
    assert cs.cmd_push(summary="test") == 1
    assert index["files"][str(f)]["hash"] == "old"  # sent again next time


def test_unreadable_canvas_sends_nothing(monkeypatch, tmp_path, capsys):
    canvas = _Canvas(hidden=True)
    monkeypatch.setattr(cs, "CANVAS_COURSE_ID", "1")
    monkeypatch.setattr(cs, "_get", lambda *a, **k: [])
    monkeypatch.setattr(cs, "_put", canvas.put)
    assert cs._put_assignment(17, dict(DATES)).get("error", "").startswith("Not tried")
    assert canvas.puts == []


def test_an_update_without_dates_isnt_read_first(monkeypatch):
    canvas = _Canvas(hidden=True)
    monkeypatch.setattr(cs, "CANVAS_COURSE_ID", "1")
    monkeypatch.setattr(cs, "_get", lambda *a, **k: (_ for _ in ()).throw(AssertionError("read")))
    monkeypatch.setattr(cs, "_put", canvas.put)
    cs._put_assignment(17, {"grading_type": "pass_fail"})
    assert canvas.puts == [("/courses/1/assignments/17",
                            {"assignment": {"grading_type": "pass_fail"}})]


def test_hidden_assignment_keeps_its_setting(monkeypatch, tmp_path):
    canvas = _Canvas(hidden=True)
    monkeypatch.setattr(cs, "CANVAS_COURSE_ID", "1")
    monkeypatch.setattr(cs, "_get", canvas.get)
    monkeypatch.setattr(cs, "_put", canvas.put)
    f = tmp_path / "lab.json"
    f.write_text(json.dumps({"name": "Lab (fake)", "description": "x", **DATES}))
    assert cs._push_assignment(f, {"canvas_id": 17}) is True
    assert canvas.puts[-1][1]["assignment"]["only_visible_to_overrides"] is True
    assert canvas.hidden is True


def test_hidden_new_quiz_keeps_its_setting(monkeypatch, tmp_path):
    canvas = _Canvas(hidden=True)
    monkeypatch.setattr(cs, "CANVAS_COURSE_ID", "1")
    monkeypatch.setattr(cs, "_get", canvas.get)
    monkeypatch.setattr(cs, "_put", canvas.put)
    f = tmp_path / "nq.json"
    f.write_text(json.dumps(DATES))
    assert cs._push_newquiz_dates(f, {"canvas_id": 17}) is True
    assert canvas.puts[-1][1]["assignment"]["only_visible_to_overrides"] is True

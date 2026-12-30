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

    def __init__(self, hidden, resets=True, keeps=True, read_back=None):
        self.hidden, self.resets, self.keeps = hidden, resets, keeps
        self.read_back = read_back  # after a send: "empty" or "raise"
        self.puts = []

    def get(self, endpoint, params=None):
        assert endpoint == "/courses/1/assignments/17", endpoint
        sent = any(e.endswith("/assignments/17") for e, _ in self.puts)
        if sent and self.read_back == "empty":
            return []
        if sent and self.read_back == "raise":
            raise cs._cr.requests.ConnectionError("dropped")
        return {"id": 17, "only_visible_to_overrides": self.hidden, **DATES}

    def put(self, endpoint, payload):
        self.puts.append((endpoint, payload))
        sent = payload.get("assignment") or {}
        if endpoint.endswith("/quizzes/7"):  # it copies the quiz's own setting, off here (L67)
            self.hidden = payload["quiz"].get("only_visible_to_overrides", False)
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


def _update(monkeypatch, tmp_path, canvas, entry, data, capsys):
    """The whole update of one file; its exit code, what it said, and its entry."""
    monkeypatch.setattr(cs, "CANVAS_COURSE_ID", "1")
    monkeypatch.setattr(cs, "_get", canvas.get)
    monkeypatch.setattr(cs, "_put", canvas.put)
    f = tmp_path / "item.json"
    f.write_text(json.dumps(data))
    index = {"files": {str(f): {**entry, "hash": "old"}}}
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cs, "_check_env", lambda: None)
    monkeypatch.setattr(cs, "_load_index", lambda: index)
    monkeypatch.setattr(cs, "_save_index", lambda i: None)
    monkeypatch.setattr(cs, "_log_push", lambda *a, **k: None)
    monkeypatch.setattr(cs, "_ok_to_send", lambda *a: "same")
    monkeypatch.setattr(cs, "_record_canvas_version", lambda *a: None)
    monkeypatch.setattr(cs, "_share_canvas_version", lambda *a: None)
    capsys.readouterr()
    code = cs.cmd_push(summary="test")
    return code, capsys.readouterr().out, index["files"][str(f)]


QUIZ = {"type": "Quiz", "canvas_id": 7}
QUIZ_FILE = {"title": "Reserve (fake)", "assignment_id": 17, **DATES}


def test_not_done_makes_the_update_exit_1(monkeypatch, tmp_path, capsys):
    """One hidden quiz Canvas assigns to everyone anyway: Not done, exit 1."""
    code, out, entry = _update(monkeypatch, tmp_path, _Canvas(hidden=True, keeps=False),
                               QUIZ, QUIZ_FILE, capsys)
    assert code == 1
    assert entry["hash"] == "old"  # sent again next time
    assert "Not done: Canvas refused, didn't answer or didn't keep it, for 1 file" in out
    assert "FAILED" not in out and "ERROR" not in out


def test_unsure_when_the_read_back_comes_back_empty(monkeypatch, tmp_path, capsys):
    code, out, entry = _update(monkeypatch, tmp_path,
                               _Canvas(hidden=True, read_back="empty"), QUIZ, QUIZ_FILE, capsys)
    assert code == 1 and entry["hash"] == "old"
    assert "Unsure: sent, but Canvas couldn't be read back" in out
    assert "Check its Assign to in Canvas" in out
    assert "FAILED" not in out and "will retry" not in out


def test_unsure_when_the_read_back_drops(monkeypatch, tmp_path, capsys):
    code, out, _ = _update(monkeypatch, tmp_path,
                           _Canvas(hidden=True, read_back="raise"), QUIZ, QUIZ_FILE, capsys)
    assert code == 1
    assert "Check its Assign to in Canvas" in out
    assert "FAILED" not in out


def test_not_tried_is_listed_as_not_tried(monkeypatch, tmp_path, capsys):
    canvas = _Canvas(hidden=True)
    canvas.get = lambda *a, **k: []
    code, out, _ = _update(monkeypatch, tmp_path, canvas, QUIZ, QUIZ_FILE, capsys)
    assert code == 1
    assert "Not tried because Canvas couldn't be checked: 1 file" in out
    assert "FAILED" not in out and "ERROR" not in out


class _NewQuizCanvas(_Canvas):
    """A New Quiz (17): its settings update carries the dates and, like an assignment
    update, may assign it to everyone."""

    def __init__(self, hidden, patch_resets):
        super().__init__(hidden)
        self.patch_resets = patch_resets
        self.patches = []

    def http(self, method, url, **kw):
        assert method == "PATCH", (method, url)
        self.patches.append(kw.get("data"))
        if self.patch_resets:
            self.hidden = False
        return type("R", (), {"status_code": 200, "text": "{}"})()


def _new_quiz_update(monkeypatch, tmp_path, capsys, patch_resets):
    canvas = _NewQuizCanvas(hidden=True, patch_resets=patch_resets)
    monkeypatch.setattr(cs, "_http", canvas.http)
    monkeypatch.setattr(cs, "_get_new_quiz", lambda *a, **k: [])
    sidecar = tmp_path / "nq.settings.json"
    sidecar.write_text(json.dumps({"settings": {"title": "NQ (fake)", **DATES}, "items": []}))
    entry = {"type": "NewQuiz", "canvas_id": 17, "settings_path": str(sidecar)}
    return canvas, _update(monkeypatch, tmp_path, canvas, entry, DATES, capsys)


def test_new_quiz_settings_that_assign_it_to_everyone_are_not_done(monkeypatch, tmp_path, capsys):
    canvas, (code, out, entry) = _new_quiz_update(monkeypatch, tmp_path, capsys, True)
    assert canvas.patches and canvas.patches[0]["quiz[due_at]"] == DATES["due_at"]
    assert code == 1 and entry["hash"] == "old"
    assert "Not done: Canvas now assigns this to everyone" in out


def test_new_quiz_settings_that_keep_it_are_done(monkeypatch, tmp_path, capsys):
    canvas, (code, out, entry) = _new_quiz_update(monkeypatch, tmp_path, capsys, False)
    assert code == 0 and entry["hash"] != "old"
    assert canvas.hidden is True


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


# --- the Blueprint and copied courses ------------------------------------------------

import _assign_to_limit  # noqa: E402
import pytest  # noqa: E402


def _get_from(items):
    def get(endpoint, params=None):
        found = items.get(endpoint.split("/courses/1/")[1])
        if isinstance(found, Exception):
            raise found
        return found
    return get


LIMIT = {"only_visible_to_overrides": True}
OPEN = {"only_visible_to_overrides": False}
DOWN = _assign_to_limit.requests.ConnectionError("down")


@pytest.mark.parametrize("kind, items, want", [
    ("assignments", {"assignments/9": LIMIT}, LIMIT),
    ("assignments", {"assignments/9": OPEN}, {}),
    ("assignments", {"assignments/9": None}, None),
    ("assignments", {"assignments/9": DOWN}, None),
    ("quizzes", {"quizzes/9": {**OPEN, "assignment_id": 3}, "assignments/3": LIMIT}, LIMIT),
    ("quizzes", {"quizzes/9": {**OPEN, "assignment_id": 3}, "assignments/3": OPEN}, {}),
    ("quizzes", {"quizzes/9": {**OPEN, "assignment_id": 3}, "assignments/3": DOWN}, None),
    ("quizzes", {"quizzes/9": {**LIMIT, "assignment_id": 3}}, LIMIT),
    ("quizzes", {"quizzes/9": {**OPEN, "assignment_id": None}}, {}),
])
def test_what_an_update_must_send_to_keep_the_limit(kind, items, want):
    assert _assign_to_limit.keep(_get_from(items), 1, kind, 9) == want


def test_a_quiz_whose_assign_to_cant_be_read_isnt_sent(monkeypatch, tmp_path, capsys):
    canvas = _Canvas(hidden=True)
    hints = []

    def get(endpoint, params=None):
        cs._LAST_GET_ERROR = "404 (fake)"
        return []
    canvas.get = get
    monkeypatch.setattr(cs, "_hint_rebind", hints.append)
    assert _push_quiz(monkeypatch, tmp_path, canvas) is False
    assert hints == ["404 (fake)"]   # the advice for ids from another course
    assert canvas.puts == [] and "Not tried" in capsys.readouterr().out

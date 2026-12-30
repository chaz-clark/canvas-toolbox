"""#952: an update leaves course settings changed in Canvas since the last refresh
alone, as it does any item (#646): the late policy, the course dates and the grading
scheme in _course.json. --overwrite replaces Canvas's; --pull _course.json brings
Canvas's back; settings Canvas already has are recorded, not sent."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import _sync_state  # noqa: E402
import canvas_sync  # noqa: E402


class _R:
    def __init__(self, status, body=None):
        self.status_code, self.body = status, body
        self.text, self.headers = json.dumps(body if body is not None else {}), {}

    def json(self):
        return self.body


class FakeCanvas:
    """Course 29: its dates, scheme and late policy, and nothing else."""

    def __init__(self):
        self.course = {"id": 29, "name": "Fake 952", "course_code": "FAKE 952",
                       "start_at": "2027-01-05T07:00:00Z", "end_at": "2027-04-20T06:00:00Z",
                       "restrict_enrollments_to_course_dates": True,
                       "grading_standard_id": None}
        self.late = {"late_submission_deduction_enabled": True,
                     "late_submission_deduction": 10.0}
        self.writes: list = []
        self.keep_dates = False   # Canvas ignores a date change (#182's account setting)
        self.no_late_policy = False
        self.clears_end = False

    def __call__(self, method, url, **kw):
        path = url.split("/api/v1", 1)[1].split("?", 1)[0]
        if path == "/courses/29":
            if method == "PUT":
                self.writes.append(("course", kw.get("json")))
                for k, v in (kw.get("json") or {}).get("course", {}).items():
                    if k in self.course and not (self.keep_dates and k.endswith("_at")):
                        self.course[k] = v
                if self.clears_end:  # L63: not limited to its dates, no end date kept
                    self.course["end_at"] = None
            return _R(200, dict(self.course))
        if path == "/courses/29/late_policy":
            if method == "GET" and self.no_late_policy:
                return _R(404, {"errors": [{"message": "The specified resource does not exist."}]})
            if method in ("PATCH", "POST"):
                self.no_late_policy = False
                self.writes.append(("late_policy", kw.get("json")))
                self.late.update(kw["json"]["late_policy"])
            return _R(200, {"late_policy": dict(self.late)})
        if path == "/courses/29/front_page":
            return _R(404, {"errors": [{"message": "no front page"}]})
        if path == "/courses/29/settings":
            return _R(200, {})
        return _R(200, [])


@pytest.fixture
def fake(tmp_path, monkeypatch):
    f = FakeCanvas()
    monkeypatch.chdir(tmp_path)
    Path("canvas-copy").mkdir()
    monkeypatch.setattr(canvas_sync, "_http", f)
    monkeypatch.setattr(canvas_sync, "CANVAS_BASE_URL", "https://c.invalid")
    monkeypatch.setattr(canvas_sync, "CANVAS_COURSE_ID", "29")
    monkeypatch.setattr(canvas_sync, "COURSE_DIR", Path("canvas-copy"))
    monkeypatch.setattr(canvas_sync, "COURSE_SRC_DIR", Path("course-text"))
    monkeypatch.setattr(canvas_sync, "INDEX_PATH", Path(".canvas/index.json"))
    monkeypatch.setattr(canvas_sync, "_check_env", lambda: None)
    monkeypatch.setattr(_sync_state, "INDEX_PATH", Path(".canvas/index.json"))
    monkeypatch.setattr(_sync_state._folders, "folder", lambda kind, root=".": Path(
        {"canvas": "canvas-copy", "text": "course-text"}.get(kind, "instructor-files")))
    monkeypatch.setenv("CANVAS_SYNC_NO_PROMPT", "1")
    canvas_sync.cmd_init()
    f.writes.clear()
    return f


COURSE = Path("canvas-copy/_course.json")


def _edit(**changes):
    d = json.loads(COURSE.read_text())
    for k, v in changes.items():
        if k == "late_policy":
            d["late_policy"].update(v)
        else:
            d[k] = v
    COURSE.write_text(json.dumps(d, indent=2))


def _status(capsys):
    capsys.readouterr()
    canvas_sync.cmd_status()
    return capsys.readouterr().out


def test_a_change_canvas_doesnt_have_is_sent(fake, capsys):
    _edit(end_at="2027-04-27T06:00:00Z")
    canvas_sync.cmd_push()
    assert fake.course["end_at"] == "2027-04-27T06:00:00Z"
    assert "Nothing to update" in _status(capsys)


@pytest.mark.parametrize("change_in_canvas, local", [
    (("course", "end_at", "2027-05-01T06:00:00Z"), {"end_at": "2027-04-27T06:00:00Z"}),
    (("late", "late_submission_deduction", 25.0), {"late_policy": {"late_submission_deduction": 5.0}}),
    (("course", "grading_standard_id", 4), {"grading_standard_id": 7}),
])
def test_a_setting_changed_in_canvas_is_left_alone(fake, capsys, change_in_canvas, local):
    where, key, value = change_in_canvas
    (fake.course if where == "course" else fake.late)[key] = value
    _edit(**local)
    capsys.readouterr()
    canvas_sync.cmd_push()
    out = capsys.readouterr().out
    assert fake.writes == []
    assert "changed in Canvas since your last refresh" in out and "--overwrite" in out
    assert (fake.course if where == "course" else fake.late)[key] == value


def test_overwrite_replaces_canvas_settings(fake, capsys):
    fake.course["end_at"] = "2027-05-01T06:00:00Z"
    _edit(end_at="2027-04-27T06:00:00Z")
    canvas_sync.cmd_push(overwrite=[str(COURSE)])
    out = capsys.readouterr().out
    assert fake.course["end_at"] == "2027-04-27T06:00:00Z" and "as asked (--overwrite)" in out


def test_pull_brings_canvas_settings_back(fake, capsys):
    fake.course["end_at"] = "2027-05-01T06:00:00Z"
    _edit(end_at="2027-04-27T06:00:00Z")
    canvas_sync.cmd_pull(str(COURSE))
    assert json.loads(COURSE.read_text())["end_at"] == "2027-05-01T06:00:00Z"
    assert "Nothing to update" in _status(capsys)


def test_settings_canvas_already_has_are_recorded_not_sent(fake, capsys):
    fake.course["end_at"] = "2027-04-27T06:00:00Z"  # made in Canvas too
    _edit(end_at="2027-04-27T06:00:00Z")
    capsys.readouterr()
    canvas_sync.cmd_push()
    assert fake.writes == [] and "Canvas already has these settings" in capsys.readouterr().out
    assert "Nothing to update" in _status(capsys)


def test_a_date_written_another_way_is_the_same_moment(fake, capsys):
    _edit(end_at="2027-04-19T23:00:00-07:00")  # = 2027-04-20T06:00:00Z
    capsys.readouterr()
    canvas_sync.cmd_push()
    assert fake.writes == []


def test_canvas_unreadable_sends_nothing(fake, capsys, monkeypatch):
    _edit(end_at="2027-04-27T06:00:00Z")
    monkeypatch.setattr(canvas_sync, "_canvas_course_now", lambda: None)
    capsys.readouterr()
    canvas_sync.cmd_push()
    assert fake.writes == [] and "Canvas couldn't be checked" in capsys.readouterr().out


def test_the_next_update_after_one_isnt_blamed_on_canvas(fake, capsys):
    _edit(end_at="2027-04-27T06:00:00Z")
    canvas_sync.cmd_push()
    _edit(late_policy={"late_submission_deduction": 5.0})
    capsys.readouterr()
    canvas_sync.cmd_push()
    out = capsys.readouterr().out
    assert "changed in Canvas" not in out and fake.late["late_submission_deduction"] == 5.0


def test_the_message_names_what_changed_in_canvas(fake, capsys):
    fake.course["end_at"] = "2027-05-01T06:00:00Z"
    _edit(late_policy={"late_submission_deduction": 5.0})  # sent with the dates
    capsys.readouterr()
    canvas_sync.cmd_push()
    out = capsys.readouterr().out
    assert "the course's end date changed in Canvas" in out and fake.writes == []


def test_a_partial_failure_isnt_blamed_on_canvas_next_time(fake, capsys):
    fake.keep_dates = True
    _edit(end_at="2027-04-27T06:00:00Z", late_policy={"late_submission_deduction": 5.0})
    canvas_sync.cmd_push()
    assert fake.late["late_submission_deduction"] == 5.0
    capsys.readouterr()
    canvas_sync.cmd_push()  # the dates are tried again, not called a change in Canvas
    out = capsys.readouterr().out
    assert "changed in Canvas" not in out and "NOT APPLIED" in out


def test_a_course_with_no_late_policy_shows_no_raw_error(fake, capsys):
    fake.no_late_policy = True
    canvas_sync.cmd_init()  # refreshed while the course had none
    _edit(late_policy={"late_submission_deduction_enabled": True,
                       "late_submission_deduction": 5.0})
    capsys.readouterr()
    canvas_sync.cmd_push()
    out = capsys.readouterr().out
    assert "ERROR 404" not in out and fake.late["late_submission_deduction"] == 5.0


def test_overwrite_with_nothing_to_send_says_so(fake, capsys):
    capsys.readouterr()
    canvas_sync.cmd_push(overwrite=[str(COURSE)])
    assert "matched no item changed" in capsys.readouterr().out


def test_overwrite_sends_when_canvas_cant_be_checked(fake, capsys, monkeypatch):
    _edit(end_at="2027-04-27T06:00:00Z")
    real, calls = canvas_sync._canvas_course_now, []

    def first_unreadable():
        calls.append(1)
        return None if len(calls) == 1 else real()
    monkeypatch.setattr(canvas_sync, "_canvas_course_now", first_unreadable)
    canvas_sync.cmd_push(overwrite=[str(COURSE)])
    assert fake.course["end_at"] == "2027-04-27T06:00:00Z"
    assert "as asked (--overwrite)" in capsys.readouterr().out


def test_a_field_with_no_record_is_sent_and_noted(fake, capsys):
    index = json.loads(Path(".canvas/index.json").read_text())
    del index["course"]["end_at"]  # refreshed by an older toolkit
    Path(".canvas/index.json").write_text(json.dumps(index))
    _edit(end_at="2027-04-27T06:00:00Z")
    capsys.readouterr()
    canvas_sync.cmd_push()
    assert fake.course["end_at"] == "2027-04-27T06:00:00Z"
    assert "Sent without checking" in capsys.readouterr().out


def test_overwrite_when_canvas_already_has_it_says_nothing_was_replaced(fake, capsys):
    fake.course["end_at"] = "2027-04-27T06:00:00Z"
    _edit(end_at="2027-04-27T06:00:00Z")
    capsys.readouterr()
    canvas_sync.cmd_push(overwrite=[str(COURSE)])
    out = capsys.readouterr().out
    assert "Canvas already has these settings" in out and "matched no item changed" in out


def test_refreshing_a_broken_course_file_rebuilds_it(fake, capsys):
    COURSE.write_text("{ not json")
    canvas_sync.cmd_pull(str(COURSE))
    d = json.loads(COURSE.read_text())
    assert d["end_at"] == "2027-04-20T06:00:00Z" and d["name"] == "Fake 952"
    assert "Nothing to update" in _status(capsys)


def test_a_value_canvas_changed_because_of_this_update_isnt_blamed_on_canvas(fake, capsys):
    """#992: Canvas cleared the end date this update sent; the next update tries it
    again instead of calling it a change made in Canvas."""
    fake.clears_end = True
    _edit(end_at="2027-04-27T06:00:00Z")
    canvas_sync.cmd_push()
    assert fake.course["end_at"] is None
    capsys.readouterr()
    fake.clears_end = False
    canvas_sync.cmd_push()
    out = capsys.readouterr().out
    assert "changed in Canvas" not in out and fake.course["end_at"] == "2027-04-27T06:00:00Z"


def test_a_settings_refresh_brings_every_field(fake, capsys):
    """#977: the name and published state stayed as they were."""
    fake.course.update(name="New name (fake)", course_code="NEW 101", workflow_state="available")
    canvas_sync.cmd_pull(str(COURSE))
    assert json.loads(COURSE.read_text()) == canvas_sync._canvas_course_now()
    assert "Nothing to update" in _status(capsys)

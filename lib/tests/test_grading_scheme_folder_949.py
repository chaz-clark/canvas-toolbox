"""#949: the course's grading scheme is chosen through the course folder: changed in
_course.json, sent with the course's update and read back."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import _sync_state  # noqa: E402
import canvas_sync  # noqa: E402
import grading_scheme_setup as gss  # noqa: E402


def _course_json(tmp_path, value):
    p = tmp_path / "_course.json"
    p.write_text(json.dumps({"name": "Fake", "grading_standard_id": value}), encoding="utf-8")
    return p


def test_a_changed_scheme_is_a_change(tmp_path):
    p = _course_json(tmp_path, 4)
    assert _sync_state.scheme_changed(p, {"course": {"grading_standard_id": None}})
    assert not _sync_state.scheme_changed(p, {"course": {"grading_standard_id": 4}})


def test_updating_the_toolkit_marks_no_course_folder_changed(tmp_path):
    # A record from an older refresh without the scheme, or none at all: never a change.
    p = _course_json(tmp_path, 4)
    assert not _sync_state.scheme_changed(p, {"course": {"name": "Fake"}})
    assert not _sync_state.scheme_changed(p, {})


def _canvas(monkeypatch, keeps=None):
    sent = []
    monkeypatch.setattr(canvas_sync, "CANVAS_COURSE_ID", "29")
    monkeypatch.setattr(canvas_sync, "_put", lambda ep, payload: sent.append(payload) or {})
    monkeypatch.setattr(canvas_sync, "_get", lambda ep, *a, **k: {
        "id": 29, "grading_standard_id": keeps if keeps is not None
        else sent[-1]["course"]["grading_standard_id"]})
    return sent


def test_the_update_sends_the_scheme_and_reads_it_back(monkeypatch):
    sent = _canvas(monkeypatch)
    assert canvas_sync._push_course_scheme(4) == (True, "grading scheme 4 chosen")
    assert sent == [{"course": {"grading_standard_id": 4}}]
    assert canvas_sync._push_course_scheme(None) == (True, "grading scheme cleared")


def test_a_scheme_canvas_ignores_is_reported_not_applied(monkeypatch):
    _canvas(monkeypatch, keeps=3)
    ok, msg = canvas_sync._push_course_scheme(99999)
    assert not ok and "Canvas kept grading scheme 3 instead of scheme 99999" in msg


def _folder(tmp_path, monkeypatch, recorded=None, pending=False):
    (tmp_path / ".canvas").mkdir()
    (tmp_path / "canvas-copy").mkdir()
    course_json = tmp_path / "canvas-copy" / "_course.json"
    course_json.write_text(json.dumps({"grading_standard_id": recorded,
                                       "end_at": "2027-01-01T00:00:00Z"}), encoding="utf-8")
    h = _sync_state._course_pushable_hash(course_json)
    (tmp_path / ".canvas" / "index.json").write_text(json.dumps(
        {"course_hash": h, "course": {"grading_standard_id": recorded}}), encoding="utf-8")
    if pending:  # a date change not yet in Canvas
        course_json.write_text(json.dumps({"grading_standard_id": recorded,
                                           "end_at": "2027-05-01T00:00:00Z"}), encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CANVAS_COURSE_ID", "29")
    return course_json


def test_set_course_default_in_the_course_folder_goes_through_it(tmp_path, monkeypatch):
    course_json = _folder(tmp_path, monkeypatch)
    assert gss.course_file("29") == (tmp_path.resolve(), tmp_path.resolve() / "canvas-copy" / "_course.json")
    assert gss.course_file("30") is None  # another course: straight to Canvas
    calls = []
    monkeypatch.setattr(gss.subprocess, "run", lambda cmd, cwd, check: calls.append(cmd[2:])
                        or subprocess.CompletedProcess(cmd, 0))
    monkeypatch.setattr(gss, "_get", lambda ep, *a, **k: {"id": 29, "grading_standard_id": 7})
    ok, err = gss.choose_through_course_folder(tmp_path, course_json, "29", 7, True)
    assert ok and err == ""
    assert json.loads(course_json.read_text())["grading_standard_id"] == 7
    assert calls == [["--update", str(Path("canvas-copy") / "_course.json"), "--allow-enrolled"]]


def test_set_course_default_sends_only_the_scheme(tmp_path, monkeypatch):
    # The instructor's yes was for the scheme: a date change waiting in the same file
    # stops it before anything is written or sent.
    course_json = _folder(tmp_path, monkeypatch, pending=True)
    before = course_json.read_text()
    monkeypatch.setattr(gss.subprocess, "run", lambda *a, **k: pytest.fail("sent"))
    ok, err = gss.choose_through_course_folder(tmp_path, course_json, "29", 7, False)
    assert not ok and "other changes not yet in Canvas" in err
    assert course_json.read_text() == before


def test_set_course_default_reads_canvas_not_the_folder(tmp_path, monkeypatch):
    # The folder thinks Canvas has 7, but it was changed to 3 in Canvas since: no
    # "course default set".
    course_json = _folder(tmp_path, monkeypatch, recorded=7)
    monkeypatch.setattr(gss.subprocess, "run",
                        lambda cmd, cwd, check: subprocess.CompletedProcess(cmd, 0))
    monkeypatch.setattr(gss, "_get", lambda ep, *a, **k: {"id": 29, "grading_standard_id": 3})
    ok, err = gss.choose_through_course_folder(tmp_path, course_json, "29", 7, False)
    assert not ok and "chosen in Canvas since the course folder's last refresh" in err


def test_set_course_default_reports_when_the_update_didnt_take_it(tmp_path, monkeypatch):
    course_json = _folder(tmp_path, monkeypatch)
    monkeypatch.setattr(gss.subprocess, "run",
                        lambda cmd, cwd, check: subprocess.CompletedProcess(cmd, 0))
    monkeypatch.setattr(gss, "_get", lambda ep, *a, **k: {"id": 29, "grading_standard_id": None})
    ok, err = gss.choose_through_course_folder(tmp_path, course_json, "29", 7, False)
    assert not ok and "for the next update" in err


@pytest.mark.parametrize("raw,want", [(None, (True, None)), ("", (True, None)),
                                      ("null", (True, None)), (0, (True, 0)),
                                      (4, (True, 4)), (4.0, (True, 4)), ("4", (True, 4)),
                                      ("abc", (False, None)), (4.5, (False, None)),
                                      (-1, (False, None)), (True, (False, None))])
def test_scheme_values_settle(raw, want):
    assert _sync_state.scheme_value(raw) == want


def test_equal_spellings_are_not_a_change(tmp_path):
    p = _course_json(tmp_path, "4")
    assert not _sync_state.scheme_changed(p, {"course": {"grading_standard_id": 4.0}})
    p = _course_json(tmp_path, "")
    assert not _sync_state.scheme_changed(p, {"course": {"grading_standard_id": None}})


def test_clearing_and_canvas_default_send_what_canvas_needs(monkeypatch):
    sent = []
    monkeypatch.setattr(canvas_sync, "CANVAS_COURSE_ID", "29")
    monkeypatch.setattr(canvas_sync, "_put", lambda ep, payload: sent.append(payload) or {})
    state = {"v": 4}
    monkeypatch.setattr(canvas_sync, "_get", lambda ep, *a, **k: {"id": 29, "grading_standard_id": state["v"]})
    state["v"] = None
    assert canvas_sync._push_course_scheme(None)[0] is True
    state["v"] = 0
    assert canvas_sync._push_course_scheme(0) == (True, "Canvas's default grading scheme chosen")
    assert sent == [{"course": {"grading_standard_id": None, "grading_standard_enabled": False}},
                    {"course": {"grading_standard_id": None, "grading_standard_enabled": True}}]
    ok, msg = canvas_sync._push_course_scheme("abc")
    assert ok is False and "nothing was sent" in msg and len(sent) == 2


def test_a_read_back_that_fails_is_unsure_not_not_done(monkeypatch):
    monkeypatch.setattr(canvas_sync, "CANVAS_COURSE_ID", "29")
    monkeypatch.setattr(canvas_sync, "_put", lambda ep, payload: {})
    monkeypatch.setattr(canvas_sync, "_get", lambda ep, *a, **k: [])
    ok, msg = canvas_sync._push_course_scheme(4)
    assert ok is None and "Check Canvas" in msg


def test_a_refresh_over_an_unsent_scheme_choice_stops_instead_of_dropping_it(
        tmp_path, monkeypatch, capsys):
    import io
    course_json = _folder(tmp_path, monkeypatch)
    data = json.loads(course_json.read_text())
    data["grading_standard_id"] = 7
    course_json.write_text(json.dumps(data), encoding="utf-8")
    for name, value in (("COURSE_DIR", Path("canvas-copy")), ("INDEX_PATH", Path(".canvas/index.json")),
                        ("CANVAS_COURSE_ID", "29"), ("CANVAS_BASE_URL", "https://c.invalid")):
        monkeypatch.setattr(canvas_sync, name, value)
    monkeypatch.setattr(canvas_sync, "_check_env", lambda: None)
    monkeypatch.setattr(canvas_sync, "_get", lambda *a, **k: pytest.fail("read Canvas"))
    monkeypatch.delenv("CODEX_THREAD_ID", raising=False)
    monkeypatch.setattr(sys, "stdin", io.StringIO())
    monkeypatch.setattr("builtins.input", lambda *a: pytest.fail("waited for an answer"))
    with pytest.raises(SystemExit) as stopped:
        canvas_sync.cmd_init()
    assert stopped.value.code == 2
    assert str(Path("canvas-copy") / "_course.json") in capsys.readouterr().out

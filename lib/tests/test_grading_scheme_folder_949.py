"""#949: the course's grading scheme is chosen through the course folder: changed in
_course.json, sent with the course's update and read back."""
import json
import subprocess
import sys
from pathlib import Path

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


def test_set_course_default_in_the_course_folder_goes_through_it(tmp_path, monkeypatch):
    (tmp_path / ".canvas").mkdir()
    (tmp_path / "canvas-copy").mkdir()
    course_json = tmp_path / "canvas-copy" / "_course.json"
    course_json.write_text(json.dumps({"grading_standard_id": None}), encoding="utf-8")
    (tmp_path / ".canvas" / "index.json").write_text(
        json.dumps({"course": {"grading_standard_id": None}}), encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CANVAS_COURSE_ID", "29")
    assert gss.course_file("29") == (tmp_path.resolve(), tmp_path.resolve() / "canvas-copy" / "_course.json")
    assert gss.course_file("30") is None  # another course: straight to Canvas
    calls = []

    def update(cmd, cwd, check):
        calls.append(cmd[2:])
        idx = tmp_path / ".canvas" / "index.json"
        idx.write_text(json.dumps({"course": {"grading_standard_id": 7}}), encoding="utf-8")
        return subprocess.CompletedProcess(cmd, 0)
    monkeypatch.setattr(gss.subprocess, "run", update)
    ok, err = gss.choose_through_course_folder(tmp_path, course_json, 7, True)
    assert ok and err == ""
    assert json.loads(course_json.read_text())["grading_standard_id"] == 7
    assert calls == [["--update", str(Path("canvas-copy") / "_course.json"), "--allow-enrolled"]]


def test_set_course_default_reports_when_the_update_didnt_take_it(tmp_path, monkeypatch):
    (tmp_path / ".canvas").mkdir()
    course_json = tmp_path / "_course.json"
    course_json.write_text(json.dumps({"grading_standard_id": None}), encoding="utf-8")
    (tmp_path / ".canvas" / "index.json").write_text(
        json.dumps({"course": {"grading_standard_id": None}}), encoding="utf-8")
    monkeypatch.setattr(gss.subprocess, "run",
                        lambda cmd, cwd, check: subprocess.CompletedProcess(cmd, 0))
    ok, err = gss.choose_through_course_folder(tmp_path, course_json, 7, False)
    assert not ok and "for the next update" in err

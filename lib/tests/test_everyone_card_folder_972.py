"""#972 (#914 item 4): assign_to_dates sends the assignment's own dates (the Everyone
card) through the course folder when it holds the item's file; overrides still go
directly. A folder not up to date stops the run before anything changes."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import assign_to_dates as atd  # noqa: E402
from _sync_state import _file_hash  # noqa: E402
from test_assign_to_dates_886 import UNTIL, _a, canvas  # noqa: E402,F401

LAB = "canvas-copy/week-1-fake/fake-alta-1.json"


@pytest.fixture
def folder(tmp_path, monkeypatch, canvas):
    """A course folder for course 1 holding assignment 150's file, as refreshed."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CANVAS_COURSE_ID", "1")
    a = _a()
    Path(LAB).parent.mkdir(parents=True)
    Path(LAB).write_text(json.dumps({"canvas_id": 150, "name": a["name"],
                                     **{k: a[k] for k in atd.LABEL},
                                     "assign_to": {"everyone_card_dates":
                                                   {k: a[k] for k in atd.LABEL}}}, indent=2))
    Path(".canvas").mkdir()
    index = {"files": {LAB: {"type": "Assignment", "canvas_id": 150, "hash": _file_hash(Path(LAB))}}}
    Path(".canvas/index.json").write_text(json.dumps(index))
    calls: list = []
    state = {"take": True}

    def canvas_sync(root, *args):  # canvas_sync, as far as the folder is concerned
        calls.append(args[:2])
        idx = json.loads(Path(".canvas/index.json").read_text())
        if args[0] == "--update" and state["take"]:
            idx["files"][args[1]]["hash"] = _file_hash(Path(args[1]))
        if args[0] == "--pull":
            d = json.loads(Path(args[1]).read_text())
            d.update({k: a[k] for k in atd.LABEL})
            Path(args[1]).write_text(json.dumps(d, indent=2))
            idx["files"][args[1]]["hash"] = _file_hash(Path(args[1]))
        Path(".canvas/index.json").write_text(json.dumps(idx))
    monkeypatch.setattr(atd, "_run_canvas_sync", canvas_sync)
    sent, _ = canvas
    return calls, sent, state


def _done(monkeypatch):
    a = _a()
    monkeypatch.setattr(atd, "read_back", lambda *x: {**a, "lock_at": UNTIL, "overrides": [
        {**o, "lock_at": UNTIL} if o["id"] in (1, 2) else o for o in a["overrides"]]})


def test_the_preview_says_the_own_dates_go_through_the_course_folder(folder, capsys):
    calls, sent, _ = folder
    assert atd.main(["--assignment-id", "150", "--until", "2026-12-17"]) == 0
    out = capsys.readouterr().out
    assert f"through the course folder: {LAB}" in out and calls == [] and sent == []


def test_apply_writes_the_file_updates_canvas_from_it_and_sends_overrides_directly(
        folder, monkeypatch, capsys):
    calls, sent, _ = folder
    _done(monkeypatch)
    assert atd.main(["--assignment-id", "150", "--until", "2026-12-17", "--apply"]) == 0
    d = json.loads(Path(LAB).read_text())
    assert d["lock_at"] == UNTIL and d["assign_to"]["everyone_card_dates"]["lock_at"] == UNTIL
    assert calls == [("--update", LAB)]
    assert sent == [("PUT", "https://canvas.invalid/api/v1/courses/1/assignments/150/overrides/1")]
    assert "Done: 2 change(s)." in capsys.readouterr().out


def test_a_file_the_update_didnt_send_gets_canvas_dates_back(folder, monkeypatch, capsys):
    calls, sent, state = folder
    state["take"] = False
    monkeypatch.setattr(atd, "read_back", lambda *x: _a())
    assert atd.main(["--assignment-id", "150", "--until", "2026-12-17", "--apply"]) == 1
    assert calls == [("--update", LAB), ("--pull", LAB)]
    assert json.loads(Path(LAB).read_text())["lock_at"] == _a()["lock_at"]
    out = capsys.readouterr().out
    assert "the course folder's update didn't send it" in out


def test_unsent_changes_in_the_file_stop_the_run(folder, capsys):
    calls, sent, _ = folder
    d = json.loads(Path(LAB).read_text())
    d["name"] = "2 -- Fake Alta 1 (edited)"
    Path(LAB).write_text(json.dumps(d, indent=2))
    assert atd.main(["--assignment-id", "150", "--until", "2026-12-17", "--apply"]) == 2
    err = capsys.readouterr().err
    assert "changes not yet in Canvas" in err and calls == [] and sent == []


def test_dates_changed_in_canvas_since_the_refresh_stop_the_run(folder, monkeypatch, capsys):
    calls, sent, _ = folder
    monkeypatch.setattr(atd, "read_assignments",
                        lambda *a: [_a(due_at="2026-12-16T06:59:00Z")])
    assert atd.main(["--assignment-id", "150", "--until", "2026-12-17"]) == 2
    err = capsys.readouterr().err
    assert "changed in Canvas since" in err and f"--pull {LAB}" in err and sent == []


@pytest.mark.parametrize("change, why", [
    ({"submission_types": ["discussion_topic"], "discussion_topic": {"id": 8}}, "has no file for it"),
    ({"id": 150, "_no_file": True}, "has no file for it"),
])
def test_what_the_folder_cant_hold_goes_directly(folder, monkeypatch, capsys, change, why):
    calls, sent, _ = folder
    if change.pop("_no_file", False):
        Path(".canvas/index.json").write_text(json.dumps({"files": {}}))
    monkeypatch.setattr(atd, "read_assignments", lambda *a: [_a(**change)])
    _done(monkeypatch)
    assert atd.main(["--assignment-id", "150", "--until", "2026-12-17", "--apply"]) == 0
    assert why in capsys.readouterr().out and calls == []
    assert ("PUT", "https://canvas.invalid/api/v1/courses/1/assignments/150") in sent


def test_another_courses_folder_goes_directly(folder, monkeypatch, capsys):
    calls, sent, _ = folder
    monkeypatch.setenv("CANVAS_COURSE_ID", "2")
    assert atd.main(["--assignment-id", "150", "--until", "2026-12-17", "--course-id", "1"]) == 0
    assert "directly: this course folder is for another course" in capsys.readouterr().out


def test_a_classic_quiz_is_found_by_its_quiz_id(folder):
    idx = {"files": {"canvas-copy/w/q.json": {"type": "Quiz", "canvas_id": 77}}}
    assert atd.folder_files(idx, _a(quiz_id=77))[0] == ["canvas-copy/w/q.json"]


def test_an_item_in_two_modules_sends_one_copy_and_refreshes_the_other(folder, monkeypatch, capsys):
    calls, sent, _ = folder
    copy = "canvas-copy/week-2-fake/fake-alta-1.json"
    Path(copy).parent.mkdir(parents=True)
    Path(copy).write_text(Path(LAB).read_text())
    idx = json.loads(Path(".canvas/index.json").read_text())
    idx["files"][copy] = dict(idx["files"][LAB])
    Path(".canvas/index.json").write_text(json.dumps(idx))
    _done(monkeypatch)
    assert atd.main(["--assignment-id", "150", "--until", "2026-12-17", "--apply"]) == 0
    assert calls == [("--update", LAB), ("--pull", copy)]
    assert "and its 1 other copy" in capsys.readouterr().out


def test_overrides_are_left_as_they_were_when_the_own_dates_werent_sent(folder, monkeypatch, capsys):
    calls, sent, state = folder
    state["take"] = False
    monkeypatch.setattr(atd, "read_back", lambda *x: _a())
    assert atd.main(["--assignment-id", "150", "--until", "2026-12-17", "--apply"]) == 1
    assert sent == []  # the section override isn't changed on its own
    assert "left as it was" in capsys.readouterr().out


def test_a_file_canvas_took_but_doesnt_show_gets_canvas_dates_back(folder, monkeypatch):
    calls, sent, _ = folder
    monkeypatch.setattr(atd, "read_back", lambda *x: _a())  # taken, but not in Canvas
    assert atd.main(["--assignment-id", "150", "--until", "2026-12-17", "--apply"]) == 1
    assert calls == [("--update", LAB), ("--pull", LAB)]
    assert json.loads(Path(LAB).read_text())["lock_at"] == _a()["lock_at"]


@pytest.mark.parametrize("ftype, extra", [("Quiz", {"quiz_id": 77}), ("NewQuiz", {})])
def test_a_quiz_goes_directly_and_its_file_is_refreshed_after(folder, monkeypatch, capsys,
                                                              ftype, extra):
    calls, sent, _ = folder
    idx = json.loads(Path(".canvas/index.json").read_text())
    idx["files"][LAB].update(type=ftype, canvas_id=extra.get("quiz_id", 150))
    Path(".canvas/index.json").write_text(json.dumps(idx))
    monkeypatch.setattr(atd, "read_assignments", lambda *a: [_a(**extra)])
    _done(monkeypatch)
    assert atd.main(["--assignment-id", "150", "--until", "2026-12-17", "--apply"]) == 0
    assert calls == [("--pull", LAB)]  # nothing sent through the folder
    assert ("PUT", "https://canvas.invalid/api/v1/courses/1/assignments/150") in sent
    assert "a quiz's update sends more than its dates" in capsys.readouterr().out


def test_a_new_quizs_unsent_questions_stop_the_run(folder, capsys):
    calls, sent, _ = folder
    Path("canvas-copy/week-1-fake/fake-alta-1.newquiz.json").write_text('{"items": []}')
    idx = json.loads(Path(".canvas/index.json").read_text())
    idx["files"][LAB].update(type="NewQuiz", sidecar_hash="old",
                             settings_path="canvas-copy/week-1-fake/fake-alta-1.newquiz.json")
    Path(".canvas/index.json").write_text(json.dumps(idx))
    assert atd.main(["--assignment-id", "150", "--until", "2026-12-17", "--apply"]) == 2
    assert "changes not yet in Canvas" in capsys.readouterr().err and sent == [] and calls == []


def test_one_item_to_bring_up_to_date_stops_every_change(folder, monkeypatch, capsys):
    calls, sent, _ = folder
    monkeypatch.setattr(atd, "read_assignments", lambda *a: [
        _a(due_at="2026-12-16T06:59:00Z"), _a(id=151, name="2 -- Fake Alta 2")])
    assert atd.main(["--assignment-id", "150,151", "--until", "2026-12-17", "--apply"]) == 2
    assert sent == [] and calls == []


def test_outside_a_course_folder_it_goes_directly(folder, monkeypatch, tmp_path_factory, capsys):
    monkeypatch.chdir(tmp_path_factory.mktemp("elsewhere"))
    assert atd.main(["--assignment-id", "150", "--until", "2026-12-17"]) == 0
    assert "directly: there's no course folder here" in capsys.readouterr().out


def test_canvas_sync_is_never_left_asking_in_the_terminal(monkeypatch, tmp_path):
    seen = {}
    monkeypatch.setattr(atd.subprocess, "run", lambda cmd, **kw: seen.update(cmd=cmd, **kw))
    atd._run_canvas_sync(tmp_path, "--update", "x.json", "--summary", atd._SUMMARY)
    assert seen["env"]["CANVAS_SYNC_NO_PROMPT"] == atd._SUMMARY and "--summary" in seen["cmd"]

"""#1119: a New Quiz refreshed before 2.0.8 has no record of its content file. That isn't an
edit, and a refresh never loses one that can't be seen."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _sync_state as ss  # noqa: E402
import assign_to_dates as atd  # noqa: E402
import canvas_sync as cs  # noqa: E402
from test_module_settings_folder_956 import folder  # noqa: E402,F401

SHELL, SIDE = "canvas-copy/m/q.json", "canvas-copy/m/q.newquiz.json"


@pytest.fixture
def course(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cs, "_check_env", lambda: None)
    monkeypatch.setattr(cs, "_save_index", lambda i: None)
    Path("canvas-copy/m").mkdir(parents=True)
    Path(SHELL).write_text("{}")
    Path(SIDE).write_text('{"items": ["mine"]}')
    index = {"files": {SHELL: {"type": "NewQuiz", "canvas_id": 7, "title": "Q (fake)", "settings_path": SIDE,
                               "hash": cs._file_hash(Path(SHELL))}}}
    monkeypatch.setattr(cs, "_load_index", lambda: index)
    return index, index["files"][SHELL]


def test_no_record_isnt_an_edit_anywhere(course, capsys):
    index, meta = course
    assert ss.pending_changes(index)["changed"] == []
    assert atd.folder_problem(Path(), index, SHELL, {}) == ""
    cs.cmd_status()
    out = capsys.readouterr().out
    assert "Modified" not in out and out.count("New Quiz(zes) were last refreshed by an older version") == 1
    cs.cmd_push(summary="test")
    out = capsys.readouterr().out
    assert "1 New Quiz(zes)" in out and "Nothing else to update." in out


@pytest.mark.parametrize("writes, recorded", [("true", True), ("false", False)])
def test_a_date_change_says_so_and_records_only_what_was_sent(course, monkeypatch, capsys, writes, recorded):
    index, meta = course
    monkeypatch.setenv("CANVAS_SYNC_ALLOW_NEWQUIZ_WRITE", writes)
    said = []
    monkeypatch.setattr(cs._out, "notice", lambda code, *a, **k: said.append(code))
    monkeypatch.setattr(cs, "_canvas_text", lambda kind, m: "{}")
    monkeypatch.setattr(cs, "_log_push", lambda *a, **k: None)
    monkeypatch.setattr(cs, "_push_newquiz_dates", lambda *a: True)
    monkeypatch.setattr(cs, "_push_newquiz_content", lambda *a: True)
    Path(SHELL).write_text('{"due_at": "2027-01-10"}')
    cs.cmd_push(summary="test")
    out = capsys.readouterr().out
    assert "newquiz_edits_unknown" in said and "sends those too" in out and "Updated 1/1 files" in out
    assert bool(meta.get("sidecar_hash")) is recorded
    said.clear()
    cs.cmd_status()
    assert ("newquiz_edits_unknown" in said) is not recorded


def test_with_content_updates_off_a_missing_record_stays_missing(course, monkeypatch):
    """A dates-only update isn't partly sent, and doesn't record content it didn't send."""
    index, meta = course
    monkeypatch.setenv("CANVAS_SYNC_ALLOW_NEWQUIZ_WRITE", "false")
    monkeypatch.setattr(cs, "_FOR_PLAN", {})
    assert cs._push_newquiz_content(Path(SHELL), meta) is True and "partly" not in cs._FOR_PLAN
    meta["sidecar_hash"] = "older"
    cs._push_newquiz_content(Path(SHELL), meta)
    assert cs._FOR_PLAN["partly"] is True


def test_an_edit_with_a_record_still_counts(course, capsys):
    index, meta = course
    meta["sidecar_hash"] = "older"
    assert [fp for fp, _ in ss.pending_changes(index)["changed"]] == [SHELL]
    assert "not yet in Canvas" in atd.folder_problem(Path(), index, SHELL, {})
    cs.cmd_status()
    out = capsys.readouterr().out
    assert "Modified (1 files)" in out and "older version" not in out


def test_refreshing_one_keeps_a_file_that_differs(course, monkeypatch, capsys):
    index, meta = course
    theirs = json.dumps({"items": ["theirs"]})
    monkeypatch.setattr(cs, "_canvas_text", lambda kind, m: theirs if kind == "newquiz_sidecar" else "{}")
    monkeypatch.setattr(cs, "_CARD_KINDS", ())
    monkeypatch.setattr(cs, "_nobody_to_answer", lambda: True)
    cs.cmd_pull(SHELL)
    kept = cs.REMOVED_DIR / SIDE
    assert json.loads(kept.read_text()) == {"items": ["mine"]} and Path(SIDE).read_text() == theirs
    assert meta["sidecar_hash"] == cs._file_hash(Path(SIDE)) and "they're kept at" in capsys.readouterr().out
    cs.cmd_status()
    assert "older version" not in capsys.readouterr().out                     # checked from now on


@pytest.mark.parametrize("extra, new", [({}, '{ "items": ["mine"] }'), ({"sidecar_hash": "x"}, "{}")])
def test_nothing_is_kept_when_it_matches_or_has_a_record(course, extra, new):
    index, meta = course
    cs._keep_unrecorded_newquiz({**meta, **extra}, Path(SIDE), new)
    assert Path(SIDE).exists() and not cs.REMOVED_DIR.exists()


def test_a_full_refresh_records_it_and_keeps_a_file_that_differs(folder, monkeypatch, capsys):  # noqa: F811
    """What the status list asks for: the whole course, through the real refresh."""
    monkeypatch.setattr(cs, "_pull_new_quiz_sidecar", lambda c, q: {"items": ["theirs"]})
    pull = cs._pull_assignment
    monkeypatch.setattr(cs, "_pull_assignment", lambda c, a: {**pull(c, a), "submission_types": ["external_tool"]})
    monkeypatch.setattr(cs, "_nobody_to_answer", lambda: False)   # nothing may be asked
    cs.cmd_init()
    index = json.loads(ss.INDEX_PATH.read_text())
    [(fp, meta)] = [(f, m) for f, m in index["files"].items() if m["type"] == "NewQuiz"]
    side = Path(meta["settings_path"])
    assert meta.pop("sidecar_hash") and meta.pop("sidecar_canvas_hash")       # as before 2.0.8
    ss.INDEX_PATH.write_text(json.dumps(index))
    side.write_text('{"items": ["mine"]}')
    capsys.readouterr()
    cs.cmd_init()
    assert "they're kept at" in capsys.readouterr().out
    assert json.loads((cs.REMOVED_DIR / side).read_text()) == {"items": ["mine"]}
    assert json.loads(side.read_text()) == {"items": ["theirs"]}
    assert json.loads(ss.INDEX_PATH.read_text())["files"][fp]["sidecar_hash"] == cs._file_hash(side)

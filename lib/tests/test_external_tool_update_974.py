"""#974: an external-tool assignment has no questions file. Its dates update, and one file's
unexpected error never stops the rest of the update or loses the course folder's record."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import canvas_sync as cs  # noqa: E402

TOOL, ESSAY = "canvas-copy/m/a-tool.json", "canvas-copy/m/b-essay.json"


@pytest.fixture
def course(tmp_path, monkeypatch):
    """A changed external-tool assignment, recorded as a refresh records it, before a changed essay."""
    monkeypatch.setattr(cs, "_UNSURE", [])  # what an earlier test left
    monkeypatch.chdir(tmp_path)
    Path("canvas-copy/m").mkdir(parents=True)
    index: dict = {"files": {}}
    for fp, kind, ident in ((TOOL, "NewQuiz", 7), (ESSAY, "Assignment", 8)):
        Path(fp).write_text(json.dumps({"name": fp, "due_at": "2027-01-10T06:59:00Z"}))
        index["files"][fp] = {"type": kind, "canvas_id": ident, "title": fp, "hash": "older"}
    saved: list = []
    sent: list = []
    monkeypatch.setattr(cs, "_check_env", lambda: None)
    monkeypatch.setattr(cs, "_load_index", lambda: index)
    monkeypatch.setattr(cs, "_save_index", lambda i: saved.append(json.loads(json.dumps(i))))
    monkeypatch.setattr(cs, "_ok_to_send", lambda *a: "same")
    monkeypatch.setattr(cs, "_log_push", lambda *a, **k: None)
    monkeypatch.setattr(cs, "_record_canvas_version", lambda *a: {})
    # Canvas's version: the file's, until a test edits the file.
    canvas = {ident: Path(fp).read_text() for fp, ident in ((TOOL, 7), (ESSAY, 8))}
    monkeypatch.setattr(cs, "_canvas_text", lambda kind, meta: canvas[meta["canvas_id"]])
    monkeypatch.setattr(cs, "_put_assignment", lambda ident, fields: sent.append((ident, fields)) or {})
    return index, sent, saved


@pytest.mark.parametrize("writes", ["true", "false"])
def test_its_dates_update_and_nothing_is_left_changed(course, monkeypatch, capsys, writes):
    index, sent, _ = course
    monkeypatch.setenv("CANVAS_SYNC_ALLOW_NEWQUIZ_WRITE", writes)
    assert cs.cmd_push(summary="test") == 0
    out = capsys.readouterr().out
    assert sent[0] == (7, {"due_at": "2027-01-10T06:59:00Z"}) and "Updated 2/2 files" in out
    assert "no questions file" in out
    cs.cmd_status()
    assert "Modified" not in capsys.readouterr().out


@pytest.mark.parametrize("landed, says", [(0, "Not done: 1 file(s)"), (1, "Unsure: sent, but")])
def test_an_unexpected_error_is_that_files_only(course, monkeypatch, capsys, landed, says):
    """Not done when nothing of it reached Canvas, Unsure when part of it did."""
    index, sent, saved = course

    def breaks(*a):
        cs._cr.WRITES["landed"] += landed
        raise IsADirectoryError(21, "Is a directory")
    monkeypatch.setattr(cs, "_push_newquiz_content", breaks)
    assert cs.cmd_push(summary="test") == 1
    out = capsys.readouterr().out
    assert [i for i, _ in sent] == [7, 8] and "Updated 1/2 files" in out
    assert says in out and TOOL in out.split(says)[1]
    assert ("Unsure" in out) is bool(landed) and ("Not done" in out) is not bool(landed)
    assert "IsADirectoryError" in out
    files = saved[-1]["files"]
    assert files[TOOL]["hash"] == "older" and files[ESSAY]["hash"] == cs._file_hash(Path(ESSAY))


@pytest.mark.parametrize("edit, says", [({"points_possible": 20}, "Not sent: its points"),
                                        ({"name": "New title"}, "Not sent: its title")])
def test_an_edit_it_cant_send_is_never_recorded_as_sent(course, capsys, edit, says):
    index, sent, _ = course
    Path(TOOL).write_text(json.dumps({**json.loads(Path(TOOL).read_text()), **edit}))
    assert cs.cmd_push(summary="test") == 1
    out = capsys.readouterr().out
    assert says in out and "Updated 1/2 files" in out and index["files"][TOOL]["hash"] == "older"


def test_an_error_while_checking_a_file_is_that_files_only_too(course, monkeypatch, capsys):
    index, sent, saved = course

    def check(fp, *a):
        if fp == TOOL:
            raise UnicodeDecodeError("utf-8", b"\x92", 0, 1, "invalid start byte")
        return "same"
    monkeypatch.setattr(cs, "_ok_to_send", check)
    assert cs.cmd_push(summary="test") == 1
    assert [i for i, _ in sent] == [8] and "Updated 1/2 files" in capsys.readouterr().out
    assert saved[-1]["files"][ESSAY]["hash"] == cs._file_hash(Path(ESSAY))

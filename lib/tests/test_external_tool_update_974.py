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


def test_an_unexpected_error_is_that_files_only(course, monkeypatch, capsys):
    index, sent, saved = course

    def breaks(*a):
        raise IsADirectoryError(21, "Is a directory")
    monkeypatch.setattr(cs, "_push_newquiz_content", breaks)
    assert cs.cmd_push(summary="test") == 1
    out = capsys.readouterr().out
    assert [i for i, _ in sent] == [7, 8] and "Updated 1/2 files" in out
    assert "Not done: 1 file(s)" in out and TOOL in out.split("Not done: 1 file(s)")[1]
    assert "IsADirectoryError" in out
    files = saved[-1]["files"]
    assert files[TOOL]["hash"] == "older" and files[ESSAY]["hash"] == cs._file_hash(Path(ESSAY))

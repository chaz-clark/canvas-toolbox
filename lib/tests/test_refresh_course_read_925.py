"""#925: when Canvas won't give the course, a refresh stops before writing anything and
says why in plain words, instead of a traceback."""
import json
import sys
from pathlib import Path

import pytest

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import canvas_sync  # noqa: E402


class _Resp:
    def __init__(self, status, text):
        self.status_code, self.text, self.headers = status, text, {}

    def json(self):
        return json.loads(self.text)


def _folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    Path(".canvas").mkdir()
    Path(".canvas/index.json").write_text(json.dumps({"files": {}}), encoding="utf-8")
    for name, value in (("COURSE_DIR", Path("canvas-copy")), ("INDEX_PATH", Path(".canvas/index.json")),
                        ("CANVAS_COURSE_ID", "29"), ("CANVAS_BASE_URL", "https://c.invalid")):
        monkeypatch.setattr(canvas_sync, name, value)
    monkeypatch.setattr(canvas_sync, "_check_env", lambda: None)
    return sorted(str(p) for p in tmp_path.rglob("*"))


@pytest.mark.parametrize("status,text,why", [
    (401, '{"errors":[{"message":"Invalid access token."}]}', "token was refused"),
    (404, '{"errors":[{"message":"The specified resource does not exist."}]}',
     "no course with this number"),
    (500, "oops", "try again in a minute"),
])
def test_a_refused_course_read_stops_cleanly_and_changes_nothing(
        tmp_path, monkeypatch, capsys, status, text, why):
    before = _folder(tmp_path, monkeypatch)
    monkeypatch.setattr(canvas_sync, "_http", lambda *a, **k: _Resp(status, text))
    with pytest.raises(SystemExit) as stopped:
        canvas_sync.cmd_init()
    assert stopped.value.code == 2
    out = capsys.readouterr().out
    assert f"Canvas didn't give me the course (HTTP {status})" in out and why in out
    assert "course folder wasn't changed" in out
    assert sorted(str(p) for p in tmp_path.rglob("*")) == before


def test_an_answer_that_isnt_a_course_stops_too(tmp_path, monkeypatch, capsys):
    before = _folder(tmp_path, monkeypatch)
    monkeypatch.setattr(canvas_sync, "_http", lambda *a, **k: _Resp(200, "[]"))
    with pytest.raises(SystemExit):
        canvas_sync.cmd_init()
    assert "Canvas didn't give me the course, so nothing" in capsys.readouterr().out
    assert sorted(str(p) for p in tmp_path.rglob("*")) == before

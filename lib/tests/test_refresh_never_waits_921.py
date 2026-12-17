"""#921: with nobody to type an answer (an AI tool, a script), the sync tool never waits
for one. A refresh over changes not yet in Canvas stops and says what to ask the
instructor; --discard-local records their "Canvas's version wins"."""
import io
import json
import sys
from pathlib import Path

import pytest

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import canvas_sync  # noqa: E402


class _NotATerminal(io.StringIO):
    def isatty(self):
        return False


class _Reached(Exception):
    """The refresh went on to read Canvas."""


@pytest.fixture
def course(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    page = Path("canvas-copy/week-1/week-3-fake.html")
    page.parent.mkdir(parents=True)
    page.write_text("<p>Fake, edited in the course folder</p>", encoding="utf-8")
    Path(".canvas").mkdir()
    Path(".canvas/index.json").write_text(json.dumps({"files": {str(page): {
        "type": "Page", "hash": "not-this-file"}}}), encoding="utf-8")
    for name, value in (("COURSE_DIR", Path("canvas-copy")), ("INDEX_PATH", Path(".canvas/index.json")),
                        ("CANVAS_COURSE_ID", "29"), ("CANVAS_BASE_URL", "https://c.invalid")):
        monkeypatch.setattr(canvas_sync, name, value)
    monkeypatch.setattr(canvas_sync, "_check_env", lambda: None)
    monkeypatch.setattr(canvas_sync, "_get", lambda *a, **k: (_ for _ in ()).throw(_Reached()))
    monkeypatch.delenv("CODEX_THREAD_ID", raising=False)
    monkeypatch.setattr(sys, "stdin", _NotATerminal())
    monkeypatch.setattr("builtins.input", lambda *a: pytest.fail("waited for a typed answer"))
    return page


def test_a_refresh_over_unsent_changes_stops_instead_of_waiting(course, capsys):
    with pytest.raises(SystemExit) as stopped:
        canvas_sync.cmd_init()
    assert stopped.value.code == 2
    out = capsys.readouterr().out
    assert "Nothing was refreshed" in out and "--discard-local" in out and str(course) in out


def test_discard_local_records_the_instructors_answer(course, capsys):
    with pytest.raises(_Reached):
        canvas_sync.cmd_init(discard_local=True)
    assert "replaces them, as asked" in capsys.readouterr().out


def test_codex_counts_as_nobody_to_answer(monkeypatch):
    class _Terminal(io.StringIO):
        def isatty(self):
            return True
    monkeypatch.setattr(sys, "stdin", _Terminal())
    monkeypatch.delenv("CODEX_THREAD_ID", raising=False)
    assert not canvas_sync._nobody_to_answer()
    monkeypatch.setenv("CODEX_THREAD_ID", "fake")
    assert canvas_sync._nobody_to_answer()


def test_a_big_file_download_isnt_waited_on(monkeypatch, capsys):
    monkeypatch.setattr(sys, "stdin", _NotATerminal())
    monkeypatch.delenv("CANVAS_SYNC_NO_PROMPT", raising=False)
    monkeypatch.setattr("builtins.input", lambda *a: pytest.fail("waited for a typed answer"))
    files = {i: {"display_name": f"fake-{i}.pdf", "size": 60 * 1024 * 1024} for i in range(2)}
    assert canvas_sync._prompt_file_download(files, 120 * 1024 * 1024) is False
    assert "CANVAS_SYNC_NO_PROMPT=1" in capsys.readouterr().out

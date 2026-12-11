"""Tests — an update of Canvas takes its summary as an option (#798).

`canvas_sync --update` asked for a typed "Update summary" in the terminal. In Codex
the AI could answer only by sending text to the running tool, which Codex asks the
instructor to approve, so a change they said yes to in automatic mode still needed a
click. `--summary "<text>"` gives the summary up front and nothing is asked.
"""
import json
import subprocess
import sys
from pathlib import Path

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import canvas_sync as cs  # noqa: E402


def _run(monkeypatch, tmp_path, summary, codex=False):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("CANVAS_SYNC_NO_PROMPT", raising=False)
    if codex:
        monkeypatch.setenv("CODEX_THREAD_ID", "thread-1")
    else:
        monkeypatch.delenv("CODEX_THREAD_ID", raising=False)
    monkeypatch.setattr(cs, "_UNSURE", [])
    page = tmp_path / "week-10"
    page.write_text("<p>Sandbox test edit 6.</p>", encoding="utf-8")
    index = {"files": {str(page): {"type": "Page", "page_url": "week-10", "hash": "old"}}}
    logged = []

    def no_input(prompt=""):
        raise AssertionError(f"asked in the terminal: {prompt!r}")

    monkeypatch.setattr("builtins.input", no_input)
    monkeypatch.setattr(cs, "_canvas_text", lambda kind, meta: None)
    monkeypatch.setattr(cs, "_check_env", lambda: None)
    monkeypatch.setattr(cs, "_load_index", lambda: index)
    monkeypatch.setattr(cs, "_save_index", lambda i: json.dumps(i))
    monkeypatch.setattr(cs, "_log_push", lambda s, c, files, **k: logged.append((s, c, files)))
    monkeypatch.setattr(cs, "_push_page", lambda path, meta: True)
    cs.cmd_push(None, summary=summary)
    return logged


def test_a_summary_given_up_front_is_used_and_nothing_is_asked(monkeypatch, tmp_path):
    logged = _run(monkeypatch, tmp_path, "Week 10 TA page: sandbox test edit 6")
    assert logged and logged[0][0] == "Week 10 TA page: sandbox test edit 6"
    assert logged[0][1] == ""


def test_in_codex_nothing_is_asked_even_without_a_summary(monkeypatch, tmp_path):
    logged = _run(monkeypatch, tmp_path, None, codex=True)
    assert logged and logged[0][0] == "Automated update"


def test_the_option_is_on_the_command_line():
    out = subprocess.run([sys.executable, str(_TOOLS_DIR / "canvas_sync.py"), "--help"],
                         capture_output=True, text=True, timeout=60).stdout
    assert "--summary TEXT" in out

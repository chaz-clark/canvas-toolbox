"""Claude Code's tools: each is one the safeguards check, or one known to need no check."""
import io
import sys
import urllib.request
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parents[1] / "tools")]
import claude_code_tools as cct  # noqa: E402
import grade_guardian as gg  # noqa: E402

PAGE = "# Tools\n\n| Tool | Description |\n| :- | :- |\n| `Bash` | Runs |\n| `Agent` | Starts |\n{}\n| `NotATool` | x |\n"


def _run(monkeypatch, page):
    def answer(*a, **k):
        if page is None:
            raise OSError("no connection")
        return io.BytesIO(page.encode())
    monkeypatch.setattr(urllib.request, "urlopen", answer)
    return cct.main()


def test_a_new_tool_stops_the_release(monkeypatch, capsys):
    assert _run(monkeypatch, PAGE.format("")) == 0
    assert _run(monkeypatch, PAGE.format("| `NewShell` | Runs |\n")) == 1
    out = capsys.readouterr().out
    assert "NewShell" in out and "NotATool" not in out


def test_a_page_it_cant_read_is_said(monkeypatch, capsys):
    assert _run(monkeypatch, "# Tools\nmoved") == 1
    assert _run(monkeypatch, None) == 0
    assert "weren't compared" in capsys.readouterr().out


def test_the_release_check_is_in_ci():
    ci = (Path(__file__).resolve().parents[2] / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    assert "scripts/claude_code_tools.py" in ci


def test_the_safeguards_are_told_about_each_tool_they_check():
    told = set(gg.HOOK_MATCHER.split("|"))
    assert {"Bash", "PowerShell", "Monitor", "NotebookEdit", "SendUserFile", "Artifact"} <= told
    assert not told & cct.NO_CHECK
    released = {"matcher": "Bash|PowerShell|Write|Edit|Read|Grep|Glob",  # 3.2.41
                "hooks": [{"type": "command", "command": gg.hook_command()}]}
    new, changed = gg.ensure_hook({"hooks": {"PreToolUse": [released]}})
    assert changed and new["hooks"]["PreToolUse"][0]["matcher"] == gg.HOOK_MATCHER


def test_a_command_run_in_the_background_is_checked():
    for cmd in ("cat grading/.deid_master.csv", "cat .env"):
        assert gg.evaluate(*gg.as_bash("Monitor", {"command": cmd}))
    change = "uv run python canvas-toolbox/lib/tools/assign_to_dates.py --assignment-id 3 --apply"
    assert gg.ask_reason(*gg.as_bash("Monitor", {"command": change}))
    assert not gg.evaluate(*gg.as_bash("Monitor", {"ws": {"url": "wss://example.com"}}))


def test_a_notebook_cell_that_sends_grades_is_refused():
    send = "requests.put('https://x.instructure.com/api/v1/courses/1/assignments/2/submissions/3')"
    assert gg.evaluate(*gg.as_bash("NotebookEdit", {"notebook_path": "a.ipynb", "new_source": send}))
    assert not gg.evaluate(*gg.as_bash("NotebookEdit", {"notebook_path": "a.ipynb", "new_source": "x = 1"}))


@pytest.mark.parametrize("tool, given", [("SendUserFile", {"files": ["/c/grading/.deid_master.csv"]}),
                                         ("SendUserFile", {"files": ["grading\\kc1\\submissions_raw\\5.txt"]}),
                                         ("SendUserFile", {"files": [".env"]}), ("Artifact", {"file_path": ".env"})])
def test_a_local_only_file_is_never_sent(tool, given):
    assert gg.evaluate(tool, given)
    assert not gg.evaluate(tool, {"files": ["report.pdf"]})

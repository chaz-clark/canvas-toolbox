"""#1052: no tool waits for typed input when a program runs it. Fake data, no network."""
import ast
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "lib" / "tools"
sys.path.insert(0, str(TOOLS))
import _typed_answer  # noqa: E402

CHECKS = {"isatty", "_nobody_to_answer", "someone_there"}


def _run(code, *, feed=None):
    """Run code whose input is left open with nobody at it, or fed by a pipe."""
    read, write = os.pipe()
    if feed:
        os.write(write, feed)
    try:
        return subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {str(TOOLS)!r})\n{code}"],
                              stdin=read, capture_output=True, text=True, timeout=30)
    finally:
        os.close(read)
        os.close(write)


ASK = """
import canvas_api_tool as c
print(c.request_confirmation("change a date", "assignment", "Mon", "Tue"))
"""


@pytest.mark.parametrize("feed", [None, b"yes\n"])
def test_an_unanswered_or_piped_question_ends_as_a_no(feed):
    r = _run(ASK, feed=feed)
    assert "{'approved': False}" in r.stdout
    assert "No one is at a keyboard" in r.stderr


def test_a_problem_report_without_a_title_stops_instead_of_waiting():
    r = _run("import sys, cb_report_bug as c; sys.argv = ['x', '--body', 'b', '--endpoint', 'http://127.0.0.1:9']; "
             "sys.exit(c.main())")
    assert r.returncode == 1 and "--title" in r.stderr and "What will be sent" not in r.stdout


def test_a_person_at_a_terminal_is_asked(monkeypatch):
    monkeypatch.setattr(_typed_answer, "someone_there", lambda: True)
    monkeypatch.setattr("builtins.input", lambda prompt: "yes")
    assert _typed_answer.typed_answer("Sure? ") == "yes"


def test_the_message_never_suggests_skipping_the_question():
    assert "--" not in _typed_answer.NOBODY


@pytest.mark.parametrize("path", sorted(TOOLS.glob("*.py")), ids=lambda p: p.name)
def test_no_tool_asks_without_checking_someone_is_there(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names = lambda node: {getattr(n.func, "attr", getattr(n.func, "id", ""))  # noqa: E731
                          for n in ast.walk(node) if isinstance(n, ast.Call)}
    for f in ast.walk(tree):
        if isinstance(f, ast.FunctionDef) and any(
                isinstance(n, ast.Call) and getattr(n.func, "id", "") == "input" for n in ast.walk(f)):
            assert names(f) & CHECKS or "standing_push_decision" in names(f), (
                f"{f.name} waits for typed input; use _typed_answer.typed_answer")

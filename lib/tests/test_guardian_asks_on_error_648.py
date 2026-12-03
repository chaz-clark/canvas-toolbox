"""Tests — grade_guardian asks instead of letting a run through when its own check
fails (#648).

An uncaught error in `evaluate` or `ask_reason` made the hook exit 1, which Claude
Code treats as a non-blocking error: the tool call ran with no prompt and no block.
Now such an error becomes a permission prompt, so a bug in the safeguard never turns
into a change the instructor wasn't asked about, and the session still isn't bricked.
"""
import io
import json
import subprocess
import sys
from pathlib import Path

import pytest

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import grade_guardian as gg  # noqa: E402

UPDATE = {"tool_name": "Bash",
          "tool_input": {"command": "uv run python lib/tools/canvas_sync.py --update"}}


def _main(monkeypatch, capsys, payload):
    monkeypatch.setattr(sys, "argv", ["grade_guardian.py"])
    monkeypatch.setattr(sys, "stdin", io.StringIO(payload if isinstance(payload, str)
                                                  else json.dumps(payload)))
    rc = gg.main()
    return rc, capsys.readouterr()


def _boom(*a, **k):
    raise RuntimeError("a bug in the check")


def _asked(out):
    hso = json.loads(out)["hookSpecificOutput"]
    assert hso["permissionDecision"] == "ask"
    return hso["permissionDecisionReason"]


def test_an_error_in_the_prompt_check_asks(monkeypatch, capsys):
    monkeypatch.setattr(gg, "ask_reason", _boom)
    rc, cap = _main(monkeypatch, capsys, UPDATE)
    assert rc == 0
    reason = _asked(cap.out)
    assert reason.startswith("Something went wrong while I was checking this step, so I'm "
                             "asking instead.\nAllow only if")
    assert reason.endswith("Deny changes nothing.")  # as every other prompt says


def test_an_error_in_the_block_check_asks(monkeypatch, capsys):
    monkeypatch.setattr(gg, "evaluate", _boom)
    rc, cap = _main(monkeypatch, capsys, UPDATE)
    assert rc == 0
    _asked(cap.out)


def test_an_error_in_the_block_check_asks_for_reads_too(monkeypatch, capsys):
    # evaluate also keeps local-only files from being read; an error there asks too.
    monkeypatch.setattr(gg, "evaluate", _boom)
    rc, cap = _main(monkeypatch, capsys, {"tool_name": "Read",
                                          "tool_input": {"file_path": "grading/x.csv"}})
    assert rc == 0
    _asked(cap.out)


def test_a_normal_read_only_call_is_unchanged(monkeypatch, capsys):
    rc, cap = _main(monkeypatch, capsys, {"tool_name": "Bash",
                                          "tool_input": {"command": "git status"}})
    assert rc == 0 and cap.out == ""


def test_a_normal_write_still_gets_its_own_prompt(monkeypatch, capsys):
    rc, cap = _main(monkeypatch, capsys, UPDATE)
    assert rc == 0
    assert not _asked(cap.out).startswith("Something went wrong while I was checking")


def test_unreadable_input_still_passes(monkeypatch, capsys):
    rc, cap = _main(monkeypatch, capsys, "not json")
    assert rc == 0 and cap.out == ""


@pytest.mark.parametrize("payload", ["[1, 2]", '"text"', "null"])
def test_json_that_isnt_a_tool_call_passes_cleanly(monkeypatch, capsys, payload):
    rc, cap = _main(monkeypatch, capsys, payload)
    assert rc == 0 and cap.out == ""


def test_a_broken_copy_of_the_hook_asks_end_to_end(tmp_path):
    """The way Claude Code runs it: a subprocess fed the tool call on stdin."""
    src = (_TOOLS_DIR / "grade_guardian.py").read_text(encoding="utf-8")
    broken = src.replace('\nif __name__ == "__main__":',
                         '\ndef ask_reason(*a, **k):\n    raise RuntimeError("bug")\n\n\n'
                         'if __name__ == "__main__":')
    assert broken != src
    (tmp_path / "grade_guardian.py").write_text(broken, encoding="utf-8")
    r = subprocess.run([sys.executable, str(tmp_path / "grade_guardian.py")],
                       input=json.dumps(UPDATE), capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    _asked(r.stdout)


def test_the_docstring_no_longer_says_it_fails_open():
    doc = gg.__doc__
    assert "Fails OPEN on any internal error" not in doc
    assert "asks instead" in doc

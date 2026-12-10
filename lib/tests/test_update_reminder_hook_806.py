"""A hook reminds the AI to ask when course changes are waiting at the end of its turn
(#806, spec #804).

The skills' natural breaks are the first line; this is the safety net. In Claude Code
and Codex, the end-of-turn ("Stop") hook sends the AI back with the question when
changes are waiting that this session hasn't been reminded of. It runs on the
computer's own Python, so it needs nothing but the standard library.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "lib" / "tools"
sys.path.insert(0, str(TOOLS))

import _sync_state  # noqa: E402
import allow_learning as al  # noqa: E402
import update_reminder as ur  # noqa: E402


@pytest.fixture
def course(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    page = tmp_path / "course" / "week-3" / "overview.html"
    page.parent.mkdir(parents=True)
    page.write_text("<p>old</p>", encoding="utf-8")
    course_json = tmp_path / "course" / "_course.json"
    course_json.write_text(json.dumps({"name": "FAKE 101"}), encoding="utf-8")
    index = {"files": {"course/week-3/overview.html": {
        "type": "Page", "title": "Week 3 overview (fake)",
        "hash": hashlib.sha256(b"<p>old</p>").hexdigest()[:16]}},
        "course_hash": _sync_state._course_pushable_hash(course_json)}
    (tmp_path / ".canvas").mkdir()
    (tmp_path / ".canvas" / "index.json").write_text(json.dumps(index), encoding="utf-8")
    return tmp_path


def _edit(course, text="<p>new</p>"):
    (course / "course" / "week-3" / "overview.html").write_text(text, encoding="utf-8")


def _stop(course, session="s1", **extra):
    return {"hook_event_name": "Stop", "session_id": session, "cwd": str(course), **extra}


def test_nothing_waiting_lets_the_turn_end(course):
    assert ur.hook(_stop(course)) is None


def test_waiting_changes_send_the_ai_back_to_ask(course):
    _edit(course)
    out = json.loads(ur.hook(_stop(course)))
    assert out["decision"] == "block"
    assert "Week 3 overview (fake)" in out["reason"] and "FAKE 101" in out["reason"]


def _add_page(course, name):
    index_path = course / ".canvas" / "index.json"
    index = json.loads(index_path.read_text())
    fp = f"course/week-3/{name}.html"
    (course / fp).write_text("<p>x</p>", encoding="utf-8")
    index["files"][fp] = {"type": "Page", "title": f"{name} (fake)", "hash": "stale"}
    index_path.write_text(json.dumps(index))


def test_once_per_session_for_the_same_pages(course):
    _edit(course)
    assert ur.hook(_stop(course)) is not None
    assert ur.hook(_stop(course)) is None
    _edit(course, "<p>newer</p>")  # the same page again, several turns: stay quiet
    assert ur.hook(_stop(course)) is None
    _add_page(course, "lab-4")  # a page joins the set: remind again
    assert "lab-4 (fake)" in json.loads(ur.hook(_stop(course)))["reason"]


def test_quiet_right_after_the_ai_asked_at_a_natural_break(course):
    _edit(course)
    r = subprocess.run([sys.executable, str(TOOLS / "update_reminder.py"), "--check"],
                       cwd=course, capture_output=True, text=True, timeout=60)
    assert "Week 3 overview (fake)" in r.stdout
    assert ur.hook(_stop(course)) is None


def test_the_hook_says_ask_now(course):
    _edit(course)
    assert "Ask the instructor now, before ending your turn" in json.loads(ur.hook(_stop(course)))["reason"]


def test_the_update_says_what_the_hook_is_for():
    assert "reminder to ask about updating Canvas" in al.describe_hooks("added for Claude Code")


def test_a_new_session_is_reminded(course):
    _edit(course)
    ur.hook(_stop(course, "s1"))
    assert ur.hook(_stop(course, "s2")) is not None


def test_never_while_the_ai_is_already_continuing_for_a_hook(course):
    _edit(course)
    assert ur.hook(_stop(course, stop_hook_active=True)) is None


def test_not_yet_and_off_keep_it_quiet(course):
    _edit(course)
    ur.not_yet()
    assert ur.hook(_stop(course)) is None
    ur.set_off(True)
    _edit(course, "<p>newer</p>")
    assert ur.hook(_stop(course)) is None


def test_finds_the_course_folder_from_a_subfolder(course, tmp_path, monkeypatch):
    _edit(course)
    monkeypatch.chdir(tmp_path.parent)
    assert ur.hook(_stop(course / "course" / "week-3")) is not None


def test_a_folder_without_course_content_is_silent(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert ur.hook(_stop(tmp_path)) is None


def _run_hook(course, stdin, *pyflags):
    return subprocess.run([sys.executable, *pyflags, str(TOOLS / "update_reminder.py"), "--hook"],
                          input=stdin, capture_output=True, text=True, cwd=course, timeout=60)


def test_runs_without_the_toolkits_packages(course):
    """-S: no site-packages, as on a computer's own Python (no requests, no dotenv)."""
    _edit(course)
    r = _run_hook(course, json.dumps(_stop(course)), "-S")
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout)["decision"] == "block"


@pytest.mark.parametrize("stdin", ["", "not json", "[1, 2]"])
def test_unreadable_input_is_silent(course, stdin):
    _edit(course)
    r = _run_hook(course, stdin, "-S")
    assert r.returncode == 0 and r.stdout == "" and r.stderr == ""


def test_canvas_sync_and_the_reminder_share_one_status():
    import canvas_sync
    assert canvas_sync.pending_changes is _sync_state.pending_changes
    assert canvas_sync._file_hash is _sync_state._file_hash


def test_the_update_installs_the_hook_for_claude_code_and_codex(tmp_path):
    (tmp_path / ".codex").mkdir()
    assert al.ensure_hooks(tmp_path, "canvas-toolbox", apply=True).startswith("added")
    for rel in (".claude/settings.json", ".codex/hooks.json"):
        stop = json.loads((tmp_path / rel).read_text())["hooks"]["Stop"]
        commands = [h["command"] for e in stop for h in e["hooks"]]
        assert len(commands) == 1 and "update_reminder.py" in commands[0]
        assert "--hook" in commands[0]
    al.ensure_hooks(tmp_path, "canvas-toolbox", apply=True)  # idempotent
    stop = json.loads((tmp_path / ".claude/settings.json").read_text())["hooks"]["Stop"]
    assert len(stop) == 1


def test_the_hook_command_fails_open_like_the_others():
    cmd = al.claude_hook_command("canvas-toolbox", tool="update_reminder.py", arg=" --hook")
    assert 'if [ ! -f "$f" ]; then exit 0; fi' in cmd and "update_reminder.py" in cmd

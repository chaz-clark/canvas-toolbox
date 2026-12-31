"""Tests: one yes finishes a change that one toolkit tool hands on to another (#1159).

In Codex's automatic mode the hook's pass is for the run the instructor said yes to. A tool
it started looked for a pass of its own and stopped, with part of the change already made.
"""
import http.server
import json
import os
import re
import subprocess
import sys
import threading
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
TOOLS = HERE.parent / "tools"
sys.path[:0] = [str(HERE), str(TOOLS)]
import automatic_codex as ac  # noqa: E402
import grade_guardian as gg  # noqa: E402
from test_codex_pass_whole_run_1020 import STOPPED, _allow, _path, _start, course  # noqa: E402,F401

PAIRS = [(parent, child) for parent, children in sorted(ac.STARTS.items()) for child in sorted(children)]
# Stands in for the approved tool: it loads the settings as every tool does, then starts another
PARENT = """
import subprocess, sys
sys.path.insert(0, {tools!r})
mine, other = {mine!r}, {other!r}
sys.argv = mine
import _env_loader
_env_loader.load_env()
print("the approved run started")
sys.exit(subprocess.run([sys.executable, *other]).returncode)
"""

SCHEDULE = """
timezone: America/Denver
window: {start_date: 2020-01-01, end_date: 2099-12-31, lock_at: "00:00"}
assignment: {id: 123, group_set_id: 456}
"""


def _write_flag(tool):
    return gg.CANVAS_WRITERS[tool][0]


def _argv(root, tool):
    return [_path(root, tool), _write_flag(tool), "--no-such-flag"]


def _run_parent(root, parent, child_argv):
    mine = [_path(root, parent), _write_flag(parent)]
    return mine, lambda: _start(root, ["-c", PARENT.format(tools=str(TOOLS), mine=mine, other=child_argv)])


@pytest.mark.parametrize("parent, child", PAIRS)
def test_what_an_approved_run_starts_goes_through(course, parent, child):  # noqa: F811
    mine, start = _run_parent(course, parent, _argv(course, child))
    _allow(course, mine)
    out = start()
    assert STOPPED not in out.stderr and f"{child}: error:" in out.stderr  # got as far as reading its flags
    assert STOPPED in start().stderr                                 # a second run needs its own yes
    assert STOPPED in _start(course, _argv(course, child)).stderr    # and so does the other tool alone


def test_a_tool_that_run_doesnt_start_is_stopped(course):  # noqa: F811
    mine, start = _run_parent(course, "assign_to_dates.py", _argv(course, "module_remove.py"))
    _allow(course, mine)
    out = start()
    assert "the approved run started" in out.stdout and STOPPED in out.stderr


def test_a_tool_that_starts_nothing_passes_nothing_on(course):  # noqa: F811
    mine, start = _run_parent(course, "module_remove.py", _argv(course, "canvas_sync.py"))
    _allow(course, mine)
    out = start()
    assert "the approved run started" in out.stdout and STOPPED in out.stderr


@pytest.mark.parametrize("parent", sorted(ac.STARTS))
def test_the_real_tool_takes_up_the_yes(course, parent):  # noqa: F811
    """The stand-in above loads the settings; a tool that doesn't never passes the yes on."""
    argv = _argv(course, parent)
    _allow(course, argv)
    notes = course / ".git" / ac.STATE_FILE
    assert "pass" in json.loads(notes.read_text(encoding="utf-8"))
    assert STOPPED not in _start(course, argv).stderr
    after = json.loads(notes.read_text(encoding="utf-8"))
    assert "pass" not in after and after["runs"] == {}  # used, and nothing left once it ended


def test_the_peer_review_schedule_reaches_its_pairing(course):  # noqa: F811
    """The whole real run, against a Canvas that refuses everything: the pairing tool asks it."""
    asked = []

    class Refuses(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append(self.path)
            self.send_response(401)
            self.end_headers()

        def log_message(self, *a):
            pass
    canvas = http.server.HTTPServer(("127.0.0.1", 0), Refuses)
    threading.Thread(target=canvas.serve_forever, daemon=True).start()
    (course / "s.yml").write_text(SCHEDULE)
    argv = [_path(course, "peer_review_schedule.py"), "--config", "s.yml", "--apply"]
    _allow(course, argv)
    env = {**os.environ, "CODEX_THREAD_ID": "th1", "CANVAS_API_TOKEN": "fake", "CB_UPDATE_PINGS_OFF": "1",
           "CANVAS_BASE_URL": f"http://127.0.0.1:{canvas.server_port}", "PYTHONUTF8": "1"}
    env.pop("CANVAS_COURSE_ID", None)  # from the course's .env, which the tool now reads
    out = subprocess.run([sys.executable, *argv], cwd=course, env=env, timeout=60, capture_output=True,
                         text=True, encoding="utf-8")
    canvas.shutdown()
    assert "delegating to peer_review_assign.py" in out.stdout and STOPPED not in out.stderr
    assert any("/courses/1" in path for path in asked)


def test_the_notes_dont_hold_anything_that_opens_the_door(course, monkeypatch):  # noqa: F811
    env: dict = {}
    ac.note_approved_run(course, "assign_to_dates.py", env)
    secret = env[ac.RUN_SECRET]
    notes = (course / ".git" / ac.STATE_FILE).read_text(encoding="utf-8")
    assert secret not in notes
    (kept,) = json.loads(notes)["runs"]
    me = os.getpid()
    assert ac.started_by_approved_run(course, "canvas_sync.py", secret, me)
    if os.name != "nt":  # the same secret in a process the run didn't start
        assert not ac.started_by_approved_run(course, "canvas_sync.py", secret, me + 1)
    for wrong in (kept, "", "x"):
        assert not ac.started_by_approved_run(course, "canvas_sync.py", wrong, me)
    monkeypatch.setattr(ac.time, "time", lambda now=ac.time.time(): now + ac._RUN_SECONDS + 1)
    assert not ac.started_by_approved_run(course, "canvas_sync.py", secret, me)


def test_when_the_run_ends_the_secret_ends(course):  # noqa: F811
    env: dict = {}
    ac.note_approved_run(course, "assign_to_dates.py", env)
    ac.end_approved_run(course, env[ac.RUN_SECRET])
    assert not ac.started_by_approved_run(course, "canvas_sync.py", env[ac.RUN_SECRET], os.getpid())


def test_inside_an_approved_plan_too(course, monkeypatch):  # noqa: F811
    """A plan's own runs come through its batch pass; what they start goes through as well."""
    import automatic_mode as am
    monkeypatch.setattr(ac, "consume_approved_batch", lambda *a: True)
    env = {"CODEX_THREAD_ID": "th1", "CANVAS_APPROVED_BATCH_NONCE": "n"}
    am.refuse_without_codex_pass(course, ["lib/tools/assign_to_dates.py", "--apply"], env)
    monkeypatch.setattr(ac.os, "getppid", os.getpid)  # as if this run had started it
    child = {"CODEX_THREAD_ID": "th1", ac.RUN_SECRET: env[ac.RUN_SECRET]}
    am.refuse_without_codex_pass(course, ["lib/tools/canvas_sync.py", "--update"], child)


def test_every_tool_that_starts_another_is_listed():
    """A new tool that hands work to another Canvas-changing tool has to be added to STARTS."""
    writers = set(gg.CANVAS_WRITERS) | {"grader_push.py"}
    found = {}
    for name in sorted(writers - {"canvas_change_plan.py"}):  # it has its batch pass
        code = (TOOLS / name).read_text(encoding="utf-8")
        if "sys.executable" not in code:
            continue
        others = set(re.findall(r"(?:with_name|tool)\(\"([a-z_]+\.py)\"\)|_TOOLS_DIR / \"([a-z_]+\.py)\"", code))
        others = {a or b for a, b in others} & writers - {name}
        if others:
            found[name] = others
    assert found == {k: set(v) for k, v in ac.STARTS.items()}

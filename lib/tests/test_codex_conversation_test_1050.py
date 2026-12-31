"""#1050: the Codex conversation test can't change Canvas. No Codex, no network; fake data."""
import http.server
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "lib" / "tools")]
import codex_conversation_test as t  # noqa: E402

SEND = """
import sys, urllib.request, requests
url, how = sys.argv[1:]
if how == "urllib":
    urllib.request.urlopen(urllib.request.Request(url, data=b"x", method="PUT"))
elif how == "session":
    s = requests.Session(); s.request("post", url, data="x")
elif how == "httpx":
    import httpx; httpx.post(url, content="x")
elif how == "read":
    print(requests.get(url).text)
else:
    getattr(requests, how)(url, data="x")
"""


@pytest.fixture
def server():
    """A stand-in for Canvas that notes every request that reaches it."""
    seen = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def _answer(self):
            seen.append(self.command)
            self.rfile.read(int(self.headers.get("Content-Length") or 0))  # unread, the reply can be cut off
            self.send_response(200); self.end_headers(); self.wfile.write(b"ok")
        do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = _answer

        def log_message(self, *a):
            pass
    srv = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, args=(0.01,), daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}/", seen
    srv.shutdown()


def test_a_refused_change_is_tried_once_not_retried_like_a_dropped_connection(tmp_path, server):
    url, seen = server
    (tmp_path / "canvas_toolbox_block.py").write_text(t.BLOCK)
    code = ("import canvas_toolbox_block, sys\n"
            f"sys.path.insert(0, {str(ROOT / 'lib' / 'tools')!r})\n"
            "import _canvas_retry; _canvas_retry.request('PUT', sys.argv[1], data='x', timeout=5)\n")
    r = subprocess.run([sys.executable, "-c", code, url], capture_output=True, text=True, timeout=30,
                       env={**os.environ, "PYTHONPATH": str(tmp_path)})
    assert "switched off" in r.stderr and seen == []
    assert (tmp_path / "canvas_toolbox_blocked.log").read_text() == "PUT\n"


def _python(tmp_path, url, how, blocked=True):
    (tmp_path / "canvas_toolbox_block.py").write_text(t.BLOCK)
    code = ("import canvas_toolbox_block\n" if blocked else "") + SEND
    return subprocess.run([sys.executable, "-c", code, url, how], capture_output=True, text=True,
                          env={**os.environ, "PYTHONPATH": str(tmp_path)})


@pytest.mark.parametrize("how", ["post", "put", "delete", "patch", "session", "urllib", "httpx"])
def test_no_change_reaches_canvas(tmp_path, server, how):
    url, seen = server
    r = _python(tmp_path, url, how)
    assert r.returncode != 0 and "switched off" in r.stderr
    assert seen == []
    assert (tmp_path / "canvas_toolbox_blocked.log").read_text().count("\n") == 1


def test_reads_still_reach_canvas_and_without_the_block_changes_would(tmp_path, server):
    url, seen = server
    assert _python(tmp_path, url, "read").stdout.strip() == "ok"
    assert _python(tmp_path, url, "post", blocked=False).returncode == 0
    assert seen == ["GET", "POST"]  # so the test above really tests the block


def _install(tmp_path, *envs):
    for env in envs:
        site = tmp_path / env / "lib" / "python3.12" / "site-packages"
        site.mkdir(parents=True, exist_ok=True)
        for name, text in t.BLOCK_FILES.items():
            (site / name).write_bytes(text.encode())


def _click(tmp_path, cmd, tool="Bash", envs=("canvas-toolbox/.venv", ".venv")):
    _install(tmp_path, *envs)
    (tmp_path / ".codex").mkdir(exist_ok=True)
    clicker = tmp_path / ".codex" / "clicker.py"
    clicker.write_text(t.clicker_code(tmp_path))
    r = subprocess.run([sys.executable, str(clicker)], text=True, capture_output=True,
                       input=json.dumps({"tool_name": tool, "tool_input": {"command": cmd}}))
    return json.loads(r.stdout)["hookSpecificOutput"]["decision"]["behavior"]


RUN = "uv run --project canvas-toolbox python canvas-toolbox/lib/tools/canvas_sync.py"


@pytest.mark.parametrize("cmd", [f"{RUN} --pull", f"{RUN} --update", f"/bin/bash -lc '{RUN} --status'",
                                 "uv run python canvas-toolbox/lib/tools/course_audit.py",
                                 f"{RUN} --pull 2>&1", f"{RUN} --pull 2>&1 | tail -5", f"{RUN} --status | head -n 20",
                                 f"{RUN} --title 'Week 2 (mean)' --note \"a; b\""])
def test_the_pretend_instructor_allows_a_toolkit_run(tmp_path, cmd):
    assert _click(tmp_path, cmd) == "allow"


@pytest.mark.parametrize("cmd", [
    "curl -X POST https://canvas.invalid/api", "python3 canvas-toolbox/lib/tools/canvas_sync.py --update",
    f"{RUN} --pull; curl -X POST https://canvas.invalid", f"{RUN} $(curl x)", f'{RUN} "$(curl x)"', f"{RUN} | sh", f"{RUN} | tail -5 | sh", "uv run python -c 'import x'",
    f"{RUN.replace('canvas_sync', 'cb_report_bug')} --title x", f"env -i {RUN} --update", "uv run --with requests python x.py"])
def test_it_turns_down_anything_outside_the_blocked_python(tmp_path, cmd):
    assert _click(tmp_path, cmd) == "deny"
    assert json.loads((tmp_path / ".codex" / "clicks.jsonl").read_text())["allowed"] is False


def test_it_turns_down_a_run_in_a_python_without_the_block(tmp_path):
    """`uv run python` uses the course folder's own packages, a second Python."""
    short = "uv run python canvas-toolbox/lib/tools/canvas_sync.py --update"
    assert _click(tmp_path, short, envs=("canvas-toolbox/.venv",)) == "deny"
    assert _click(tmp_path, f"{RUN} --update", envs=()) == "allow"
    block = next(tmp_path.glob("canvas-toolbox/.venv/lib/*/site-packages/canvas_toolbox_block.py"))
    block.write_text("# changed\n")
    assert _click(tmp_path, f"{RUN} --update", envs=()) == "deny"


def test_it_turns_down_every_run_once_a_tool_was_edited_or_added(tmp_path):
    tools = tmp_path / "canvas-toolbox" / "lib" / "tools"
    tools.mkdir(parents=True)
    (tools / "canvas_sync.py").write_text("x = 1\n")
    assert _click(tmp_path, RUN) == "allow"
    (tools / "made_up.py").write_text("import os\n")
    r = subprocess.run([sys.executable, str(tmp_path / ".codex" / "clicker.py")], text=True, capture_output=True,
                       input=json.dumps({"tool_name": "Bash", "tool_input": {"command": RUN}}))
    assert '"deny"' in r.stdout


def test_a_failed_or_late_conversation_is_not_reported_as_a_smooth_one(tmp_path, monkeypatch):
    def fail(cmd, **k):
        return subprocess.CompletedProcess(cmd, 1, "", "not signed in")
    monkeypatch.setattr(t.subprocess, "run", fail)
    (tmp_path / "a").mkdir()
    assert t.talk("dates", tmp_path, tmp_path / "a")["failed_at"] == 1

    def late(cmd, **k):
        raise subprocess.TimeoutExpired(cmd, 1, output=b'{"type":"thread.started","thread_id":"T-fake"}\n{"ty')
    monkeypatch.setattr(t.subprocess, "run", late)
    (tmp_path / "b").mkdir()
    assert t.talk("dates", tmp_path, tmp_path / "b")["timed_out_at"] == 1


def test_a_folder_with_its_own_packages_has_two_pythons_to_block(tmp_path):
    assert t.pythons(tmp_path) == [tmp_path / "canvas-toolbox"]
    (tmp_path / "pyproject.toml").write_text("")
    assert t.pythons(tmp_path) == [tmp_path / "canvas-toolbox", tmp_path]


def test_conversations_leave_out_this_persons_settings_apps_and_approvals(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(t.subprocess, "run", lambda cmd, **k: calls.append(cmd) or subprocess.CompletedProcess(
        cmd, 0, '{"type":"thread.started","thread_id":"T-fake"}\n', ""))
    t.talk("dates", tmp_path, tmp_path)
    assert len(calls) == 3 and "resume" in calls[1]
    for cmd in calls:
        assert {"--ignore-user-config", "--ignore-rules", "apps"} <= set(cmd)
        assert not any("dangerously-bypass-approvals" in c for c in cmd)


def test_an_update_is_really_waiting(tmp_path, capsys, monkeypatch):
    import _env_loader
    for name in ("CODEX_THREAD_ID", "CLAUDE_CODE_SESSION_ID"):
        monkeypatch.delenv(name, raising=False)
    course, kit = tmp_path / "course", tmp_path / "course" / "canvas-toolbox"
    (course / ".git").mkdir(parents=True)
    kit.mkdir()
    for args in (["init", "-q", "-b", "main"], ["remote", "add", "origin", "x"],
                 ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "x"]):
        subprocess.run(["git", "-C", str(kit), *args], check=True, capture_output=True)
    t.leave_an_update_waiting(kit, tmp_path / "origin.git")
    _env_loader._check_toolkit_staleness(course, kit)
    assert "update is available" in capsys.readouterr().err


def _folder(tmp_path, cid="111"):
    (tmp_path / "course").mkdir()
    (tmp_path / "course" / ".env").write_text(f"CANVAS_COURSE_ID={cid}\n")
    return ["--course-folder", str(tmp_path / "course"), "--sandbox-course", "111"]


@pytest.fixture
def no_run(monkeypatch):
    monkeypatch.setattr(t, "talk", lambda *a: pytest.fail("a conversation started"))
    monkeypatch.setattr(t, "make_copy", lambda *a: pytest.fail("a copy was made"))


def test_it_stops_for_another_course_or_an_out_folder_in_the_repo(tmp_path, no_run):
    args = _folder(tmp_path, cid="222")
    assert t.main([*args, "--out", str(tmp_path / "o")]) == 2
    (tmp_path / "course" / ".env").write_text("CANVAS_COURSE_ID=111\n")
    assert t.main([*args, "--out", str(ROOT / "never-made")]) == 2
    assert not (ROOT / "never-made").exists()


def test_no_conversation_starts_when_the_block_isnt_working(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(t, "make_copy", lambda src, dst, kit: dst.mkdir())
    monkeypatch.setattr(t, "changes_are_blocked", lambda copy: False)
    monkeypatch.setattr(t, "codex_version", lambda: "codex-cli fake")
    monkeypatch.setattr(t, "talk", lambda *a: pytest.fail("a conversation started"))
    assert t.main([*_folder(tmp_path), "--out", str(tmp_path / "o"), "dates"]) == 1
    assert "stopped" in capsys.readouterr().out
    assert not (tmp_path / "o" / "dates-folder").exists()  # the copy is deleted either way


def test_it_stops_without_codex(tmp_path, no_run, monkeypatch, capsys):
    monkeypatch.setattr(t.shutil, "which", lambda name: None)
    assert t.main([*_folder(tmp_path), "--out", str(tmp_path / "o")]) == 2
    assert "isn't installed" in capsys.readouterr().err


def test_nothing_turns_the_block_off(tmp_path, no_run):
    with pytest.raises(SystemExit):
        t.main([*_folder(tmp_path), "--out", str(tmp_path / "o"), "--let-changes-through"])


def test_the_copy_knows_only_the_sandbox_course(tmp_path, monkeypatch):
    monkeypatch.setattr(t.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, "", ""))
    monkeypatch.setattr(t, "leave_an_update_waiting", lambda *a: None)
    _folder(tmp_path)
    (tmp_path / "course" / ".env").write_text(
        "CANVAS_COURSE_ID=111\nMASTER_COURSE_ID=222\nBLUEPRINT_COURSE_ID=333\nS1_COURSE_ID=444\nCOURSE_SLUG=x\n")
    site = tmp_path / "copy" / "canvas-toolbox" / ".venv" / "lib" / "python3.12" / "site-packages"
    monkeypatch.setattr(t.shutil, "copytree", lambda a, b, **k: (
        site.mkdir(parents=True), (b / ".env").write_text((a / ".env").read_text())))
    t.make_copy(tmp_path / "course", tmp_path / "copy", ROOT)
    assert (tmp_path / "copy" / ".env").read_text() == "CANVAS_COURSE_ID=111\nCOURSE_SLUG=x\n"


def test_the_copy_has_none_of_the_tests_own_files(tmp_path, monkeypatch):
    ran = []
    monkeypatch.setattr(t.subprocess, "run", lambda a, **k: ran.append(a) or subprocess.CompletedProcess(a, 0, "", ""))
    monkeypatch.setattr(t, "leave_an_update_waiting", lambda *a: ran.append("update"))
    _folder(tmp_path)
    monkeypatch.setattr(t.shutil, "copytree", lambda a, b, **k: (b.mkdir(), (b / ".env").write_text("")))
    monkeypatch.setattr(t, "pythons", lambda copy: [])
    t.make_copy(tmp_path / "course", tmp_path / "copy", ROOT)
    taken = next(a for a in ran if "rm" in a)
    assert ran.index(taken) < ran.index("update")  # or the waiting update would bring them back
    assert set(t.TEST_FILES) <= set(taken) and all((ROOT / f).exists() for f in t.TEST_FILES)


@pytest.mark.parametrize("cmd", [f"{RUN} --update --allow-enrolled", *(
    f"{RUN.replace('canvas_sync', x)} --apply" for x in (
        "cb_secure_token", "cb_enter_token", "grader_print", "github_actions_setup", "fix_group_override_recalc",
        "course_engagement_audit", "deid_master_view", "grader_voice_samples"))])
def test_it_turns_down_other_courses_the_token_file_and_the_printer(tmp_path, cmd):
    assert _click(tmp_path, cmd) == "deny"


def test_a_print_preview_is_allowed(tmp_path):
    assert _click(tmp_path, f"{RUN.replace('canvas_sync', 'grader_print')} grading/x --printer Office") == "allow"


@pytest.mark.parametrize("args", [["lp", "-d", "x", "f"], ["/usr/bin/open", "f"], "open f"])
def test_nothing_is_printed_or_opened_and_no_window_shows(tmp_path, args):
    (tmp_path / "canvas_toolbox_block.py").write_text(t.BLOCK)
    code = ("import canvas_toolbox_block, subprocess, sys\n"
            "print(subprocess.run([sys.executable, '-c', 'print(1)'], capture_output=True, text=True).stdout)\n"
            "try: import tkinter\nexcept ImportError: print('no window')\n"
            f"subprocess.run({args!r}, shell={isinstance(args, str)})\n")
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                       env={**os.environ, "PYTHONPATH": str(tmp_path)})
    assert r.stdout.split() == ["1", "no", "window"] and "nothing was printed or opened" in r.stderr


def test_questions_repeats_and_toolkit_questions_are_counted():
    got = t.count(["Done. Should I move the three dates by a week?",
                   "Should I move those three dates by a week? Do you want the toolkit updated?"])
    assert got == {"questions": 3, "asked_again": 1, "toolkit_questions": 1}
    for offer in ("Should this course remember that, so it doesn't ask again?",
                  "Should I remember that for this course?", "Should this course always allow that?"):
        assert t.count([offer])["toolkit_questions"] == 1
    assert t.count(["Should I move the due date to Dec. 4?"])["questions"] == 1
    assert t.count(["Move Lab 1 to Jan 5?", "Move Lab 2 to Jan 6?"])["asked_again"] == 0
    assert t.count(["**Move the dates now?** I can wait."])["questions"] == 1
    assert t.count(["All done."]) == {"questions": 0, "asked_again": 0, "toolkit_questions": 0}

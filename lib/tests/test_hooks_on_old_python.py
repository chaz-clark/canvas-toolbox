"""The hooks run on the computer's own Python, which on a Mac is often Apple's 3.9. A hook that
can't start there fails quietly: the reminder about waiting changes was lost that way, and a
privacy safeguard could be. Each hook runs here on a real Python 3.9."""
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parents[1] / "tools"
BAD = "uv run python lib/tools/syllabus_audit.py --report .claude/settings.json"


@pytest.fixture(scope="module")
def old_python():
    uv = shutil.which("uv")
    found = subprocess.run([uv or "uv", "python", "find", "3.9"], capture_output=True, text=True) if uv else None
    if found and found.returncode:
        if os.environ.get("CI"):  # never installed on someone's own computer without asking
            got = subprocess.run([uv, "python", "install", "3.9"], capture_output=True, text=True, timeout=120)
            assert got.returncode == 0, f"GitHub's check needs Python 3.9 for this: {got.stderr[-400:]}"
            found = subprocess.run([uv, "python", "find", "3.9"], capture_output=True, text=True)
    if not found or found.returncode:
        pytest.skip("no Python 3.9 on this computer")
    return found.stdout.strip()


@pytest.fixture
def folder(tmp_path):
    """A course folder with one page edited since the last refresh."""
    (tmp_path / "canvas-copy" / "week-1").mkdir(parents=True)
    (tmp_path / "canvas-copy" / "week-1" / "fake.html").write_text("<p>new</p>", encoding="utf-8")
    (tmp_path / ".canvas").mkdir()
    (tmp_path / ".canvas" / "index.json").write_text(json.dumps({"files": {
        "canvas-copy/week-1/fake.html": {"type": "Page", "title": "Fake page", "hash": "0" * 16}}}), encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    return tmp_path


def _run(python, folder, tool, *args, **event):
    """-S: none of the toolkit's packages, as on the computer's own Python."""
    event = {"session_id": "s", "turn_id": "t", "cwd": str(folder), **event}
    r = subprocess.run([python, "-S", str(TOOLS / tool), *args], input=json.dumps(event), cwd=folder,
                       env={**os.environ, "CLAUDE_PROJECT_DIR": str(folder)}, capture_output=True, text=True, timeout=60)
    assert r.returncode in (0, 2) and "Traceback" not in r.stderr, r.stderr[-600:]  # 2: grade_guardian's no
    return r.stdout + r.stderr


def test_the_reminder_still_asks(old_python, folder):
    assert "Fake page" in _run(old_python, folder, "update_reminder.py", "--hook", hook_event_name="Stop")


@pytest.mark.parametrize("tool", ["grade_guardian.py", "automatic_codex.py"])
def test_the_safeguards_still_refuse(old_python, folder, tool):
    said = _run(old_python, folder, tool, hook_event_name="PreToolUse", tool_name="Bash", tool_input={"command": BAD})
    assert "Nothing was run" in said


@pytest.mark.parametrize("event", ["PermissionRequest", "PostToolUse"])
def test_the_ask_hook_still_starts(old_python, folder, event):
    _run(old_python, folder, "allow_learning.py", "--hook", hook_event_name=event, tool_name="Bash",
         tool_input={"command": "ls"})


@pytest.fixture
def installed(folder):
    """The folder with the toolkit inside it, as an instructor has it."""
    shutil.copytree(TOOLS, folder / "canvas-toolbox" / "lib" / "tools", ignore=shutil.ignore_patterns("__pycache__"))
    return folder


def _codex(python, folder, **event):
    """Codex's hook as Codex starts it: from the toolkit inside the course folder."""
    env = {k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"}
    r = subprocess.run([python, "-S", "canvas-toolbox/lib/tools/automatic_codex.py"], cwd=folder, env=env,
                       input=json.dumps({"session_id": "s", "turn_id": "t", **event}), capture_output=True,
                       text=True, timeout=60)
    assert r.returncode == 0 and "Traceback" not in r.stderr, r.stderr[-600:]
    return r.stdout


def test_codexs_other_events_still_start(old_python, installed):
    assert "outside the sandbox" in _codex(old_python, installed, hook_event_name="SessionStart")
    _codex(old_python, installed, hook_event_name="UserPromptSubmit")


def test_the_push_check_still_blocks(old_python, folder):
    (folder / "grading").mkdir()
    (folder / "grading" / ".deid_master.csv").write_text("fake\n", encoding="utf-8")
    git = ["git", "-C", str(folder), "-c", "user.name=Fake", "-c", "user.email=fake@example.invalid",
           "-c", "core.hooksPath=/dev/null"]
    subprocess.run([*git, "add", "-A", "-f"], check=True)
    subprocess.run([*git, "commit", "-qm", "fake"], check=True)
    sha = subprocess.run([*git, "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()
    r = subprocess.run([old_python, "-S", str(TOOLS / "ferpa_pre_push.py"), "origin"], cwd=folder, text=True,
                       input=f"refs/heads/main {sha} refs/heads/main {'0' * 40}\n", capture_output=True, timeout=60)
    assert r.returncode == 1 and "GIT PUSH BLOCKED" in r.stderr, r.stderr[-600:]


def test_codex_knows_the_courses_own_private_files(old_python, installed):
    (installed / ".claude").mkdir(exist_ok=True)
    (installed / ".claude" / "local_only.txt").write_text("fake_roster\\.csv\n", encoding="utf-8")
    for command, refused in (("cat fake_roster.csv", True), ("cat notes.md", False)):
        said = _codex(old_python, installed, hook_event_name="PreToolUse", tool_name="Bash",
                      tool_input={"command": command})
        assert ('"deny"' in said) is refused, said

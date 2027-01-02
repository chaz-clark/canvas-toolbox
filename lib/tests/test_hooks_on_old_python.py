"""The hooks run on the computer's own Python, which on a Mac is often Apple's 3.9. A hook that
can't start there fails quietly: the reminder about waiting changes was lost that way, and a
privacy safeguard could be. Each hook runs here on a real Python 3.9."""
import ast
import json
import os
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parent.parent / "tools")]
import test_script_shows as scripts  # noqa: E402
import unusual_commands as unusual  # noqa: E402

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


_READS_SCRIPTS = """
import json, os, pathlib, sys
sys.path.insert(0, sys.argv[1])
import grade_guardian as gg
given = json.load(sys.stdin)
for file, text in given["files"].items():
    pathlib.Path(file).parent.mkdir(parents=True, exist_ok=True)
    pathlib.Path(file).write_text(text, encoding="utf-8")
wrong = []
for name, code, command, stopped in given["cases"]:
    if code is not None:
        pathlib.Path("z.py").write_text(code, encoding="utf-8")
    if bool(gg.evaluate("Bash", {"command": command})) is not stopped:
        wrong.append(name)
print(json.dumps(wrong))
"""


def test_the_ais_scripts_are_read_the_same(old_python, folder):
    """Every script in test_script_shows.py, and one only a newer Python can read."""
    newer = 'import csv\nfor r in csv.DictReader(open("{}")): print(f"{{r["name"]}}")\n'
    cases = [(k, code, "python z.py", stopped) for table, stopped in ((scripts.SHOWS, True), (scripts.FINE, False)) for k, code in table.items()]
    cases += [(k, code, f"python z.py {given}", stopped) for table, stopped in ((scripts.SHOWS_GIVEN, True), (scripts.FINE_GIVEN, False))
              for k, (code, given) in table.items()]
    cases += [(c, None, c, stopped) for commands, stopped in ((scripts.RUNS, True), (scripts.RUNS_FINE, False)) for c in commands]
    cases += [("newer", newer.format("grading/.deid_master.csv"), "python z.py", True), ("newer, fine", newer.format("scores.csv"), "python z.py", False)]
    files = {**dict.fromkeys(unusual.COURSE_FILES, "made up"), **scripts.SCRIPTS}
    r = subprocess.run([old_python, "-S", "-c", _READS_SCRIPTS, str(TOOLS)], input=json.dumps({"files": files, "cases": cases}), cwd=folder,
                       env={**os.environ, "CLAUDE_PROJECT_DIR": str(folder)}, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-600:]
    assert json.loads(r.stdout) == []


NEWER = """d = "Bob's"
import sys
for r in open(sys.argv[1] if sys.argv[1:] else "grading/.deid_master.csv"):
    print(f"{r.split(",")[0]} {d}")
"""


@pytest.mark.parametrize("newer", [None, "exit 1", "exit 127", "kill -9 $$", "echo sorry", "echo null; exit 1"])
@pytest.mark.parametrize("command", ["python z.py", "python z.py grading/.deid_master.csv"])
def test_a_script_nothing_here_can_read_isnt_run(old_python, tmp_path, folder, newer, command):
    """The toolkit is copied out, so that its own newer Python isn't found."""
    tools = tmp_path / "elsewhere" / "lib" / "tools"
    shutil.copytree(TOOLS, tools, ignore=shutil.ignore_patterns("__pycache__"))
    (folder / "z.py").write_text(NEWER, encoding="utf-8")
    if newer:
        python = folder / ".venv" / "bin" / "python"
        python.parent.mkdir(parents=True)
        python.write_text(f"#!/bin/sh\n{newer}\n", encoding="utf-8")
        python.chmod(0o755)
    event = {"session_id": "s", "hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": command}}
    r = subprocess.run([old_python, "-S", str(tools / "grade_guardian.py")], input=json.dumps(event), cwd=folder,
                       env={**os.environ, "CLAUDE_PROJECT_DIR": str(folder)}, capture_output=True, text=True, timeout=60)
    assert r.returncode == 2 and "couldn't be read here" in r.stderr, r.stdout + r.stderr


_ANSWERS = """
import json, sys
sys.path.insert(0, sys.argv[1])
import automatic_codex, grade_guardian
def answer(check, *given):
    try:
        return repr(check(*given))
    except Exception as crash:
        return f"CRASH {crash!r}"
json.dump([[answer(grade_guardian.evaluate, "Bash", {"command": c}), answer(grade_guardian.evaluate, "PowerShell", {"command": c}),
            answer(automatic_codex.run_hook, json.dumps({"session_id": "s", "turn_id": "t", "hook_event_name": "PreToolUse",
                                                         "tool_name": "Bash", "tool_input": {"command": c}}))]
           for c in json.load(sys.stdin)], sys.stdout)
"""


def test_every_example_gets_the_same_answer(old_python, folder):
    """Every text with a space in the safeguards' tests, most of them commands, on the old Python and on
    this one. Nothing is run: the safeguards only say yes or no to it."""
    texts = set()
    for file in Path(__file__).parent.glob("*.py"):
        code = file.read_text(encoding="utf-8")
        if re.search("grade_guardian|automatic_codex|unusual_commands", code):
            texts |= {n.value for n in ast.walk(ast.parse(code)) if isinstance(n, ast.Constant)
                      and isinstance(n.value, str) and " " in n.value and len(n.value) < 2000}
    commands = sorted(texts)
    assert len(commands) > 2000
    for script in {name for c in commands for name in re.findall(r"(?<![\w/.~$-])\w+\.py\b", c)}:
        (folder / script).write_text("if True:\n    print(1)\n", encoding="utf-8")  # so that it's read too
    runs = [subprocess.Popen([python, "-S", "-c", _ANSWERS, str(TOOLS)], cwd=folder, text=True, encoding="utf-8",
                             env={**os.environ, "CLAUDE_PROJECT_DIR": str(folder), "PYTHONUTF8": "1"},
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE) for python in (old_python, sys.executable)]
    with ThreadPoolExecutor() as both:
        old, new = (json.loads(out) for out, _ in both.map(lambda run: run.communicate(json.dumps(commands), timeout=120), runs))
    assert sum("⛔" in answers[0] for answers in new) > 200
    assert [(c, a, b) for c, a, b in zip(commands, old, new) if a != b or "CRASH" in str(a)] == []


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

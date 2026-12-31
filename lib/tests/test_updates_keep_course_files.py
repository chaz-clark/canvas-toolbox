"""Tests: a real toolkit update, in both folder layouts, leaves the course's own files as they
were. #1184 was a fault in only one of the two, so they're held to the same check here."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "lib" / "tools"))
from merge_cleanup import COURSE_END, COURSE_MARKER, course_constitution  # noqa: E402

SECTION = "## Fake course\n\nLabs are due Saturdays (fake).\n\n---\n  Kept, spacing and all.\n"
OWN = {
    ".env": "CANVAS_COURSE_ID=74\nMASTER_COURSE_ID=74\n",
    "GLOSSARY.md": "# Our words (fake)\n",
    "IMPROVEMENTS.md": "# Our board (fake)\n",
    "course-text/week-1.md": "# Week 1 (fake)\n",
    "canvas-copy/page.json": '{"title": "Fake page"}\n',
    "handouts/lib/notes.md": "A folder of theirs named like ours (fake)\n",
    ".claude/skills/our-own/SKILL.md": "---\nname: our-own\ndescription: fake\n---\n",
    ".claude/local_only.txt": "roster-fake\\.csv\n",
}


def _git(folder, *args):
    return subprocess.run(["git", "-C", str(folder), "-c", "user.email=t@example.invalid", "-c", "user.name=t",
                           *args], check=True, capture_output=True, text=True).stdout


@pytest.fixture(scope="module")
def toolkit(tmp_path_factory):
    """This checkout as the toolkit's repo, with an older version of its rules before it."""
    repo = tmp_path_factory.mktemp("toolkit")
    for name in _git(ROOT, "ls-files", "-co", "--exclude-standard", "-z").split("\0"):
        if name and (ROOT / name).is_file() and not name.startswith(("lib/tests/", "starter/")):
            (repo / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / name, repo / name)
    rules = repo / "AGENTS.md"
    now = rules.read_text(encoding="utf-8")
    rules.write_text(now.replace("## Project Purpose", "## Project Purpose, as it was (fake)"), encoding="utf-8")
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "older")
    rules.write_text(now, encoding="utf-8")
    _git(repo, "commit", "-qam", "newer")
    return repo


@pytest.mark.parametrize("layout", ["canvas-toolbox", ".canvas-toolbox"], ids=["nested", "flat"])
def test_an_update_leaves_the_courses_files_alone(toolkit, tmp_path, layout):
    course = tmp_path / "course"
    course.mkdir()
    _git(course, "init", "-q")
    _git(tmp_path, "clone", "-q", str(toolkit), str(course / layout))
    clone = course / layout
    _git(clone, "reset", "-q", "--hard", "HEAD~1")
    old_rules = course_constitution((clone / "AGENTS.md").read_text(encoding="utf-8"))
    (course / "AGENTS.md").write_text(
        f"{old_rules.rstrip()}\n\n{COURSE_MARKER}\n\n{SECTION}\n{COURSE_END}\n", encoding="utf-8")
    for name, text in OWN.items():
        (course / name).parent.mkdir(parents=True, exist_ok=True)
        (course / name).write_text(text, encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CANVAS_", "CB_"))}
    env.update(HOME=str(tmp_path), USERPROFILE=str(tmp_path), CB_UPDATE_PINGS_OFF="1", CB_TOKEN_FILE_OFF="1",
               CB_NO_POPUP="1", UV_OFFLINE="1")
    toolkit_in = clone
    if layout == ".canvas-toolbox":  # flat: the tools run from the course folder itself
        shutil.copytree(clone / "lib", course / "lib")
        toolkit_in = course
    done = subprocess.run([sys.executable, str(toolkit_in / "lib" / "tools" / "cb_update.py"), "--pull", "--apply"], cwd=course, env=env, capture_output=True, text=True, timeout=100)
    said = done.stdout + done.stderr
    # It may end with 2 (a check needs a look: no token here), never with a crash.
    assert done.returncode in (0, 2) and "Traceback" not in said, said[-3000:]
    rules = (course / "AGENTS.md").read_text(encoding="utf-8")
    assert "as it was (fake)" not in rules and "## Project Purpose" in rules, said[-3000:]
    assert SECTION in rules, said[-3000:]
    changed = [n for n, text in OWN.items() if (course / n).read_text(encoding="utf-8") != text]
    assert not changed, said[-3000:]

"""Builder skills: in this repo for people changing the toolkit, never in a course folder."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "lib" / "tools"))

import builder_skills as b  # noqa: E402
import generate_adapters  # noqa: E402

NAMES = b.names()


def test_the_ten_skills_are_here_unchanged_with_a_pinned_version_and_licence():
    assert b.problems() == []
    assert set(NAMES) == {"grilling", "to-spec", "to-tickets", "code-review", "research", "retro",
                          "writing-for-agents", "record-lesson", "handle-handoff", "delegate"}
    assert all(len(s["commit"]) == 40 and s["version"] for s in b.record()["sources"])


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "work" / "toolkit"
    shutil.copytree(ROOT / b.FOLDER, root / b.FOLDER)
    return root


def test_an_edit_a_new_file_a_lost_licence_or_a_missing_skill_fails(repo):
    at = repo / b.FOLDER
    with open(at / "grilling" / "SKILL.md", "a", encoding="utf-8") as f:
        f.write("\nOne more rule.\n")
    (at / "retro" / "NOTES.md").write_text("x")
    (at / "research" / "LICENSE").unlink()
    shutil.rmtree(at / "to-spec")
    (at / "mine").mkdir()
    found = "\n".join(b.problems(repo))
    for words in ("grilling isn't the copy", "retro isn't the copy", "research has lost its licence",
                  "to-spec is missing", "mine isn't in"):
        assert words in found


def test_linking_offers_them_to_both_tools_and_the_generator_leaves_them(repo):
    assert b.link(repo) == 0 and b.link(repo) == 0
    for runtime in b.RUNTIMES:
        assert all((repo / runtime / n / "SKILL.md").is_file() for n in NAMES)
        generate_adapters.resync(repo / runtime, {}, apply=True)
        assert all((repo / runtime / n / "SKILL.md").is_file() for n in NAMES)
    assert b.problems(repo) == []


def test_linking_never_replaces_something_else(repo):
    mine = repo / ".claude" / "skills" / "retro"
    mine.mkdir(parents=True)
    assert b.link(repo) == 1 and not mine.is_symlink()
    assert not (repo / ".agents").exists()                # and links nothing


def test_linking_is_refused_in_a_course_folders_copy(tmp_path):
    kit = tmp_path / "course" / "canvas-toolbox"
    shutil.copytree(ROOT / b.FOLDER, kit / b.FOLDER)
    (tmp_path / "course" / ".env").write_text("CANVAS_COURSE_ID=1\n")
    assert b.link(kit) == 2
    assert not (kit / ".claude").exists()


def test_the_links_are_ignored_by_git():
    for path in (f"{r}/{n}" for r in b.RUNTIMES for n in NAMES):
        assert subprocess.run(["git", "check-ignore", "-q", path], cwd=ROOT).returncode == 0, path


def test_a_refresh_takes_a_new_version_whole_or_writes_nothing(repo):
    source = b.record(repo)["sources"][1]
    files = {f"skills/{n}/SKILL.md": f"new {n}".encode() for n in source["skills"]}
    files["skills/delegate/evals/evals.json"] = b"{}"
    before = b.folder_hash(repo / b.FOLDER)
    with pytest.raises(SystemExit):
        b.refresh(repo, source["repo"], "v2", "c" * 40, files)          # no licence
    licence = (ROOT / b.FOLDER / "delegate" / "LICENSE").read_bytes()
    with pytest.raises(SystemExit):
        b.refresh(repo, source["repo"], "v2", "c" * 40,
                  {"LICENSE": licence, "skills/delegate/SKILL.md": b"x"})  # two are missing
    assert b.folder_hash(repo / b.FOLDER) == before
    b.refresh(repo, source["repo"], "v2", "c" * 40, {**files, "LICENSE": licence})
    assert b.problems(repo) == [] and b.record(repo)["sources"][1]["version"] == "v2"
    assert (repo / b.FOLDER / "delegate" / "SKILL.md").read_text() == "new delegate"
    assert not (repo / b.FOLDER / "delegate" / "evals").exists()


# --- a course folder, set up for real in both layouts ----------------------------------

def _git(at: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(at), "-c", "user.name=t", "-c", "user.email=t@example.com",
                    "-c", "core.hooksPath=/dev/null", *args], check=True, capture_output=True)


@pytest.fixture(scope="module")
def toolkit(tmp_path_factory):
    """What a course folder clones: every file git would hold, as its own repo."""
    out = tmp_path_factory.mktemp("source") / "toolkit"
    listed = subprocess.run(["git", "ls-files", "-co", "--exclude-standard", "-z"], cwd=ROOT,
                            check=True, capture_output=True, text=True).stdout
    for rel in filter(None, listed.split("\0")):
        if (ROOT / rel).is_file():
            (out / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / rel, out / rel)
    subprocess.run(["git", "init", "-q", "-b", "main", str(out)], check=True)
    _git(out, "add", "-Af")
    _git(out, "commit", "-qm", "toolkit")
    return out


def _offered(course: Path) -> set[str]:
    """Every skill an AI tool opened here could find: the course folder's own, and those of
    any subfolder it reads from (Claude Code loads a subfolder's skills on reading there)."""
    found = set()
    for here, folders, _ in os.walk(course):
        if Path(here).name == "skills" and Path(here).parent.name in (".claude", ".agents"):
            found |= {n for n in folders if (Path(here) / n / "SKILL.md").is_file()}
    return found


def _run(course: Path, tool: Path, *args: str) -> None:
    r = subprocess.run([sys.executable, str(tool), *args], cwd=course, capture_output=True, text=True,
                       env={**os.environ, "CANVAS_COURSE_ID": "12345"})
    assert r.returncode == 0, r.stdout + r.stderr


def _never_offered(course: Path) -> None:
    offered = _offered(course)
    assert "grading" in offered and "planning-interview" in offered      # it was set up
    assert not offered & set(NAMES)
    rules = (course / "AGENTS.md").read_text(encoding="utf-8")
    assert "Canvas writes go through the toolkit" in rules
    assert "builder-skills" not in rules and "builder skill" not in rules.lower()


@pytest.fixture(params=[False, True], ids=["fresh", "linked before setup"])
def linked(request):
    return request.param


def test_a_nested_course_folder_isnt_offered_them(tmp_path, toolkit, linked):
    course = tmp_path / "course"
    subprocess.run(["git", "init", "-q", str(course)], check=True)
    subprocess.run(["git", "clone", "-q", str(toolkit), str(course / "canvas-toolbox")], check=True)
    if linked:
        assert b.link(course / "canvas-toolbox") == 0 and set(NAMES) <= _offered(course)
    _run(course, course / "canvas-toolbox" / "lib" / "tools" / "cb_update.py", "--apply", "--no-token-check")
    _never_offered(course)
    assert (course / "canvas-toolbox" / b.FOLDER).is_dir()    # the files are there, not offered


def test_a_flat_course_folder_isnt_offered_or_sent_them(tmp_path, toolkit, linked):
    course = tmp_path / "course"
    subprocess.run(["git", "init", "-q", str(course)], check=True)
    subprocess.run(["git", "clone", "-q", str(toolkit), str(course / ".canvas-toolbox")], check=True)
    if linked:                                             # e.g. renamed from a linked clone
        for runtime in b.RUNTIMES:
            for n in NAMES:
                (course / ".canvas-toolbox" / runtime / n).symlink_to(f"../../{b.FOLDER}/{n}")
        assert set(NAMES) <= _offered(course)
    _run(course, course / ".canvas-toolbox" / "lib" / "tools" / "cb_flatten.py", "--apply")
    _never_offered(course)
    assert not (course / b.FOLDER).exists()
    assert not {p.name for p in (course / "skills").iterdir()} & set(NAMES)


def test_no_package_lists_them():
    listed = "".join((ROOT / "agent-packages" / n).read_text(encoding="utf-8")
                     for n in ("registry.yaml", "CATALOG.md"))
    assert not [n for n in NAMES if f"skills/{n}" in listed or f"`{n}`" in listed]

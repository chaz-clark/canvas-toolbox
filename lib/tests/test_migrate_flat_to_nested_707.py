"""migrate_flat_to_nested.py: a flat course folder upgraded to the nested layout (#707).

Built on real git: a toolkit clone with history, copied into a fake flat course
folder the way cb_flatten does (files plus the .gitignore block that records them).
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parent.parent / "tools"
sys.path.insert(0, str(TOOLS))
import migrate_flat_to_nested as m  # noqa: E402

HOOK = ('sh -c \'f="$CLAUDE_PROJECT_DIR/lib/tools/grade_guardian.py"; '
        'if [ ! -f "$f" ]; then exit 0; fi; exec python3 "$f"\'')


def _git(repo, *args):
    subprocess.run(["git", "-C", str(repo), "-c", "user.email=t@example.com",
                    "-c", "user.name=t", *args], check=True, capture_output=True)


def _write(path: Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.fixture
def course(tmp_path):
    root = tmp_path / "demo-master"
    clone = root / ".canvas-toolbox"
    clone.mkdir(parents=True)
    _git(clone, "init", "-q")
    _write(clone / "docs/old.md", "first version\n")
    _write(clone / "pyproject.toml", 'version = "9.9.9"\n')
    _git(clone, "add", "-A")
    _git(clone, "commit", "-qm", "v1")
    files = {
        "lib/tools/grade_guardian.py": "# guardian\n",
        "lib/tools/a.py": "print('a')\n",
        "docs/old.md": "second version\n",
        "docs/edited.md": "toolkit text\n",
        "skills/grading/SKILL.md": "# grading\n",
        ".claude/skills/grading/SKILL.md": "# grading\n",
    }
    for rel, text in files.items():
        _write(clone / rel, text)
    _git(clone, "add", "-A")
    _git(clone, "commit", "-qm", "v2")
    # The flat copy: docs/old.md still at the toolkit's first version, docs/edited.md edited.
    for rel, text in files.items():
        _write(root / rel, text)
    _write(root / "docs/old.md", "first version\n")
    _write(root / "docs/edited.md", "the instructor changed this\n")
    _write(root / "lib/tools/__pycache__/a.cpython-312.pyc", "x")
    _write(root / "course/page.md", "course text\n")
    _write(root / "docs/course-own.md", "the course's own doc\n")
    block = "\n".join([m.GI_START, ".venv/", ".canvas-toolbox/",
                       *sorted(f"/{p}" for p in files), m.GI_END])
    _write(root / ".gitignore", f".env\n\n{block}\n")
    _write(root / ".claude/settings.json", json.dumps({
        "hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command",
                                                               "command": HOOK}]}]},
        "permissions": {"allow": ["Bash(uv run python lib/tools/a.py *)"]},
        "model": "keep me",
    }))
    _write(root / "AGENTS.md", f"rules\n\n{m.COURSE_MARKER}\n\nRun `uv run python "
                               f"lib/tools/a.py`.\n\n{m.COURSE_END}\n")
    return root


def test_preview_changes_nothing(course):
    before = sorted(str(p) for p in course.rglob("*"))
    p = m.plan(course)
    assert p["refuse"] == ""
    assert p["edited"] == ["docs/edited.md"]
    assert "docs/old.md" in p["unedited"]   # an earlier toolkit version still counts as unedited
    assert sorted(str(p) for p in course.rglob("*")) == before


def test_apply_moves_the_toolkit_and_removes_only_unedited_copies(course):
    p = m.plan(course)
    m.apply(course, p, update=lambda root: 0)
    assert (course / "canvas-toolbox/.git").is_dir()
    assert not (course / ".canvas-toolbox").exists()
    assert not (course / "lib").exists()          # emptied folders go, caches included
    assert not (course / "skills").exists()
    assert not (course / ".claude/skills").exists()
    assert (course / "docs/edited.md").read_text() == "the instructor changed this\n"
    assert (course / "docs/course-own.md").is_file()
    assert (course / "course/page.md").is_file()
    assert not (course / "docs/old.md").exists()


def test_gitignore_drops_the_block_and_ignores_the_toolkit_folder(course):
    m.apply(course, m.plan(course), update=lambda root: 0)
    text = (course / ".gitignore").read_text()
    assert m.GI_START not in text and "/lib/tools/a.py" not in text
    lines = text.split()
    assert ".env" in lines and "canvas-toolbox/" in lines and ".venv/" in lines


def test_safety_hook_and_allow_rules_point_into_the_toolkit_folder(course):
    m.apply(course, m.plan(course), update=lambda root: 0)
    s = json.loads((course / ".claude/settings.json").read_text())
    cmd = s["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
    assert "$CLAUDE_PROJECT_DIR/canvas-toolbox/lib/tools/grade_guardian.py" in cmd
    assert s["permissions"]["allow"] == ["Bash(uv run python canvas-toolbox/lib/tools/a.py *)"]
    assert s["model"] == "keep me"
    assert m.verify(course)[0][0]   # the hook's script exists at the new path


def test_codex_rules_are_repointed(course):
    _write(course / m.CODEX_RULES,
           'prefix_rule(pattern = ["uv", "run", "python", "lib/tools/a.py"], decision = "allow")\n')
    m.apply(course, m.plan(course), update=lambda root: 0)
    assert '"canvas-toolbox/lib/tools/a.py"' in (course / m.CODEX_RULES).read_text()


def test_nested_command_is_idempotent():
    once = m.nested_command(HOOK + " Bash(uv run python lib/tools/x.py *)")
    assert m.nested_command(once) == once
    assert once.count("canvas-toolbox/lib/tools/") == 2
    for hand in ('"$CLAUDE_PROJECT_DIR"/lib/tools/g.py', "./lib/tools/g.py",
                 "${CLAUDE_PROJECT_DIR}/lib/tools/g.py"):
        moved = m.nested_command(hand)
        assert "canvas-toolbox/lib/tools/g.py" in moved and m.nested_command(moved) == moved
    gitroot = 'f="$(git rev-parse --show-toplevel)/lib/tools/allow_learning.py"'
    assert "show-toplevel)/canvas-toolbox/lib/tools/" in m.nested_command(gitroot)


def test_an_older_visible_copy_is_set_aside_not_deleted(course):
    old = course / "canvas-toolbox"
    _write(old / "README.md", "v1.22 copy\n")
    p = m.plan(course)
    assert p["old_nested"] == "not a toolkit copy"
    m.apply(course, p, update=lambda root: 0)
    assert (course / "canvas-toolbox.before-nested/README.md").read_text() == "v1.22 copy\n"
    assert (course / "canvas-toolbox/.git").is_dir()
    assert "canvas-toolbox.before-nested/" in (course / ".gitignore").read_text().split()


def test_a_failed_rename_changes_nothing(course, monkeypatch):
    _write(course / "canvas-toolbox/README.md", "old copy\n")
    real = m.os.rename

    def rename(src, dst):
        if Path(src).name == ".canvas-toolbox":
            raise PermissionError(13, "in use")
        return real(src, dst)

    monkeypatch.setattr(m.os, "rename", rename)
    with pytest.raises(m.Stopped, match="Nothing was changed"):
        m.apply(course, m.plan(course), update=lambda root: 0)
    assert (course / "canvas-toolbox/README.md").is_file()
    assert (course / ".canvas-toolbox/.git").is_dir()
    assert (course / "lib/tools/a.py").is_file()


@pytest.mark.parametrize("breakit, words", [
    (lambda r: (r / ".gitignore").write_text(".env\n"), "no record"),
    (lambda r: (r / "AGENTS.merge.md").write_text("x"), "merge isn't finished"),
    (lambda r: (r / ".canvas-toolbox/docs/old.md").write_text("edited in the clone"), "has changes"),
])
def test_refuses_when_it_cant_tell_or_isnt_safe(course, breakit, words):
    breakit(course)
    assert words in m.plan(course)["refuse"]


def test_refuses_a_folder_that_isnt_flat(tmp_path):
    assert "isn't a flat course folder" in m.plan(tmp_path)["refuse"]


def test_names_flat_commands_left_in_the_course_section(course):
    m.apply(course, m.plan(course), update=lambda root: 0)
    lines = (course / "AGENTS.md").read_text().splitlines()
    assert [lines[i - 1] for i in m.flat_lines_in_course_section(course)] == [
        "Run `uv run python lib/tools/a.py`."]


def test_main_preview_names_edited_files_and_asks(course, capsys):
    assert m.main(["--course-root", str(course)]) == 0
    out = capsys.readouterr().out
    assert "docs/edited.md" in out and "only after they say yes" in out
    assert (course / ".canvas-toolbox").is_dir()


def test_old_toolkit_copies_setup_didnt_record_are_named_and_kept(course):
    _write(course / ".canvas-toolbox/README.md", "toolkit readme\n")
    _git(course / ".canvas-toolbox", "add", "-A")
    _git(course / ".canvas-toolbox", "commit", "-qm", "v3")
    _write(course / "README.md", "toolkit readme\n")         # an old copy, not in the block
    _write(course / "docs/course-own.md", "the course's own doc\n")
    p = m.plan(course)
    assert p["old_copies"] == ["README.md"]
    m.apply(course, p, update=lambda root: 0)
    assert (course / "README.md").is_file()


def test_old_copies_go_only_on_the_instructors_yes(course):
    _write(course / ".canvas-toolbox/scripts/x.sh", "echo\n")
    _git(course / ".canvas-toolbox", "add", "-A")
    _git(course / ".canvas-toolbox", "commit", "-qm", "v3")
    _write(course / "scripts/x.sh", "echo\n")
    m.apply(course, m.plan(course), update=lambda root: 0, remove_old_copies=True)
    assert not (course / "scripts").exists()
    assert (course / "course/page.md").is_file()


def test_course_owned_files_are_never_old_copies(course):
    # pyproject.toml matches the toolkit's byte for byte, but it is the course's.
    _write(course / "pyproject.toml", 'version = "9.9.9"\n')
    assert "pyproject.toml" not in m.plan(course)["old_copies"]


def test_a_file_the_course_committed_is_never_an_old_copy(course):
    _write(course / ".canvas-toolbox/HANDOFF_x.md", "handoff\n")
    _git(course / ".canvas-toolbox", "add", "-A")
    _git(course / ".canvas-toolbox", "commit", "-qm", "v3")
    _write(course / "HANDOFF_x.md", "handoff\n")
    _git(course, "init", "-q")
    _git(course, "add", "HANDOFF_x.md")
    _git(course, "commit", "-qm", "course")
    assert m.plan(course)["old_copies"] == []


def test_an_already_nested_folder_is_left_alone_without_an_error(course, capsys):
    m.apply(course, m.plan(course), update=lambda root: 0)
    assert m.main(["--course-root", str(course)]) == 0
    assert "already uses the nested layout" in capsys.readouterr().out


def test_hooks_point_into_the_toolkit_folder_before_anything_is_removed(course, monkeypatch):
    # A file that won't go (locked on Windows, say) stops the move partway.
    real = m._remove
    monkeypatch.setattr(m, "_remove", lambda path: False if path.name == "a.py" else real(path))
    with pytest.raises(m.Stopped, match="run this again"):
        m.apply(course, m.plan(course), update=lambda root: 0)
    s = json.loads((course / ".claude/settings.json").read_text())
    assert "canvas-toolbox/lib/tools/grade_guardian.py" in s["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
    assert m.verify(course)[0][0]                    # the guardian is never left doing nothing
    assert m.GI_START in (course / ".gitignore").read_text()   # the record is kept
    monkeypatch.setattr(m, "_remove", real)
    p = m.plan(course)
    assert p["resume"] and p["unedited"] == ["lib/tools/a.py"]
    m.apply(course, p, update=lambda root: 0)
    assert not (course / "lib").exists()
    assert not (course / "canvas-toolbox/.git" / m.MOVE_MARKER).exists()
    assert m.plan(course).get("already")


def test_a_failed_nested_update_is_carried_on_by_a_second_run(course):
    with pytest.raises(m.Stopped, match="didn't finish"):
        m.apply(course, m.plan(course), update=lambda root: 1)
    p = m.plan(course)
    assert p["resume"] and p["unedited"] == []
    ran = []
    m.apply(course, p, update=lambda root: ran.append(root) or 0)
    assert ran == [course] and m.plan(course).get("already")


def test_a_recorded_file_the_course_committed_is_kept(course):
    _git(course, "init", "-q")
    _git(course, "add", "-f", "lib/tools/a.py")
    _git(course, "commit", "-qm", "course keeps its own copy")
    p = m.plan(course)
    assert p["committed"] == ["lib/tools/a.py"] and "lib/tools/a.py" not in p["unedited"]
    m.apply(course, p, update=lambda root: 0)
    assert (course / "lib/tools/a.py").is_file()


def test_an_unreadable_settings_file_stops_before_anything_changes(course):
    (course / ".claude/settings.json").write_text("{not json")
    assert "can't be read" in m.plan(course)["refuse"]


def test_a_file_reached_through_a_linked_folder_is_kept(course, tmp_path):
    outside = tmp_path / "elsewhere"
    _write(outside / "edited.md", "toolkit text\n")
    import shutil
    shutil.rmtree(course / "docs")
    try:
        (course / "docs").symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("no symlink privilege")
    p = m.plan(course)
    assert "docs/edited.md" in p["edited"] and "docs/edited.md" not in p["unedited"]

"""Tests — tools work with the old folder names or the new (#824, ticket #826).

New names: canvas-copy/, course-text/, instructor-files/, blueprint-copy/. Old names:
course/, course_src/, course_ref/, blueprint_course/. A course folder uses one set;
if it has both, a tool stops before changing anything. A folder with neither keeps
the old names until #827 gives new course folders the new ones.
"""
import subprocess
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parent.parent / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import _folders  # noqa: E402


def _dirs(root: Path, *names: str) -> Path:
    for n in names:
        (root / n).mkdir(parents=True)
    return root


def test_a_folder_with_the_old_names_uses_them(tmp_path):
    _dirs(tmp_path, "course", "course_src", "course_ref")
    assert _folders.names(tmp_path) == _folders.OLD


def test_a_folder_with_the_new_names_uses_them(tmp_path):
    _dirs(tmp_path, "canvas-copy", "course-text", "instructor-files")
    assert _folders.names(tmp_path) == _folders.NEW


def test_one_new_folder_is_enough(tmp_path):
    _dirs(tmp_path, "course-text")
    assert _folders.folder("canvas", tmp_path) == Path("canvas-copy")


def test_a_folder_with_neither_keeps_the_old_names_for_now(tmp_path):
    assert _folders.names(tmp_path) == _folders.OLD


def test_a_file_with_a_folder_name_does_not_count(tmp_path):
    (tmp_path / "canvas-copy").write_text("not a folder")
    _dirs(tmp_path, "course")
    assert _folders.names(tmp_path) == _folders.OLD


@pytest.mark.parametrize("old, new", [("course", "canvas-copy"), ("course_ref", "course-text"),
                                      ("blueprint_course", "instructor-files")])
def test_both_sets_stop_and_say_which_folders(tmp_path, old, new):
    _dirs(tmp_path, old, new)
    with pytest.raises(_folders.MixedFolderNames) as stop:
        _folders.names(tmp_path)
    message = str(stop.value)
    assert f"{old}/" in message and f"{new}/" in message
    assert "nothing was changed" in message.lower()
    assert isinstance(stop.value, SystemExit)


def test_the_quiet_lookup_never_stops(tmp_path):
    """Import-time constants use it, so a tool's --help still works in a mixed folder."""
    _dirs(tmp_path, "course", "canvas-copy")
    assert _folders.names_quiet(tmp_path) == _folders.OLD


def _run(root: Path, code: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {str(TOOLS)!r}); {code}"],
                          cwd=root, capture_output=True, text=True, timeout=60,
                          env={"PATH": "/usr/bin:/bin", "CANVAS_COURSE_ID": "", "HOME": str(root)})


@pytest.mark.parametrize("module, attrs, want", [
    ("canvas_sync", ("COURSE_DIR", "COURSE_SRC_DIR", "LINKED_FILES_DIR"),
     ("canvas-copy", "course-text", "canvas-copy/_files")),
    ("blueprint_sync", ("MASTER_DIR", "BLUEPRINT_DIR"), ("canvas-copy", "blueprint-copy")),
    ("course_mirror", ("COURSE_DIR",), ("canvas-copy",)),
    ("_sync_state", ("COURSE_DIR",), ("canvas-copy",)),
])
def test_the_tools_use_the_new_names_in_a_new_folder(tmp_path, module, attrs, want):
    _dirs(tmp_path, "canvas-copy", "course-text")
    out = _run(tmp_path, f"import {module} as m; print([str(getattr(m, a)) for a in {attrs!r}])")
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == str(list(want))


def test_the_tools_keep_the_old_names_in_an_old_folder(tmp_path):
    _dirs(tmp_path, "course", "course_src")
    out = _run(tmp_path, "import canvas_sync as m; print(m.COURSE_DIR, m.COURSE_SRC_DIR)")
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == "course course_src"


def test_the_update_tool_stops_in_a_mixed_folder_before_changing_anything(tmp_path):
    _dirs(tmp_path, "course", "canvas-copy")
    before = sorted(p.name for p in tmp_path.iterdir())
    out = subprocess.run([sys.executable, str(TOOLS / "canvas_sync.py"), "--build"], cwd=tmp_path,
                         capture_output=True, text=True, timeout=60,
                         env={"PATH": "/usr/bin:/bin", "HOME": str(tmp_path)})
    assert out.returncode != 0
    assert "nothing was changed" in (out.stdout + out.stderr).lower()
    assert sorted(p.name for p in tmp_path.iterdir()) == before


def test_the_audits_read_the_new_folder(tmp_path):
    _dirs(tmp_path, "canvas-copy", "course-text")
    out = _run(tmp_path, "import _course_loader as c; print(c.default_course_dir())")
    assert out.stdout.strip() == "canvas-copy", out.stderr


def test_the_audits_stop_in_a_mixed_folder(tmp_path):
    _dirs(tmp_path, "course", "canvas-copy")
    out = _run(tmp_path, "import _course_loader as c; c.default_course_dir()")
    assert out.returncode != 0 and "nothing was changed" in out.stderr.lower()


def test_the_update_tool_builds_pages_into_the_new_folders(tmp_path):
    """An offline step end to end in a new-name course folder: the Markdown in
    course-text/ is built into canvas-copy/, and no old folder appears."""
    import json
    _dirs(tmp_path, "canvas-copy/week-1", "course-text/week-1", ".canvas")
    (tmp_path / "course-text/week-1/welcome.md").write_text("# Welcome\n\nHello.\n")
    (tmp_path / ".canvas/index.json").write_text(json.dumps({"files": {
        "canvas-copy/week-1/welcome.html": {"type": "Page",
                                            "markdown_path": "course-text/week-1/welcome.md"}}}))
    out = subprocess.run([sys.executable, str(TOOLS / "canvas_sync.py"), "--build"], cwd=tmp_path,
                         capture_output=True, text=True, timeout=60,
                         env={"PATH": "/usr/bin:/bin", "HOME": str(tmp_path)})
    assert out.returncode == 0, out.stderr
    assert "<h1" in (tmp_path / "canvas-copy/week-1/welcome.html").read_text()
    assert not any((tmp_path / n).exists() for n in _folders.OLD.values())


def test_the_reminder_finds_the_course_after_moving_to_it(tmp_path, monkeypatch):
    """Review: the end-of-turn reminder imports from wherever the AI started, then
    changes to the course folder; the folder must be looked up after the change."""
    import json
    import _sync_state
    import update_reminder
    _dirs(tmp_path, "canvas-copy", "course-text")
    (tmp_path / "canvas-copy/_course.json").write_text(json.dumps({"name": "FAKE 101"}))
    monkeypatch.chdir(tmp_path)
    assert update_reminder._course_name() == "FAKE 101"
    changes = _sync_state._special_file_changes({"course_hash": "an older hash"})
    assert changes == [("Course", str(Path("canvas-copy") / "_course.json"))]


def test_no_tool_hard_codes_a_new_folder_name():
    """The same rule for the new names: only _folders spells them out as a folder."""
    import re
    pattern = re.compile(r"""["'](canvas-copy|course-text|instructor-files|blueprint-copy)/?["']""")
    offenders = [f"{p.name}:{n}" for p in sorted(TOOLS.glob("*.py")) if p.name != "_folders.py"
                 for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
                 if not line.lstrip().startswith("#") and pattern.search(line)]
    assert offenders == []


def test_no_tool_hard_codes_the_old_folder_names():
    """Every tool asks _folders (or takes a folder it's given); only _folders names them."""
    import re
    pattern = re.compile(r"""Path\(\s*["'](course|course_src|course_ref|blueprint_course)(/[^"']*)?["']"""
                         r"""|course_dir\s+or\s+["']course["']|=\s*["'](course|course_src|course_ref)["']\s*$""",
                         re.M)
    offenders = []
    for path in sorted(TOOLS.glob("*.py")):
        if path.name == "_folders.py":
            continue
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if line.lstrip().startswith("#"):
                continue
            if pattern.search(line):
                offenders.append(f"{path.name}:{n}: {line.strip()}")
    assert offenders == []

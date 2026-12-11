"""Tests — a new course folder gets the new folder names (#824, ticket #827).

Setup makes canvas-copy/, course-text/ and instructor-files/ for a brand-new course
folder: no .gitignore of its own yet, and no folder by an old name. Its starter
.gitignore lists the new names, so none of them is one `git add` from a remote. A
fresh clone of an existing course has its committed .gitignore and keeps its names.
"""
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent.parent / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import _folders  # noqa: E402
import cb_init  # noqa: E402


def _setup(root: Path, check_only: bool = False) -> bool:
    return cb_init.step_10_gitignore(course_root=root, is_subdir=True, mode="adopter",
                                     check_only=check_only)


def _ignored(root: Path) -> list[str]:
    return (root / ".gitignore").read_text().split()


def test_a_brand_new_course_folder_gets_the_new_names(tmp_path):
    assert _setup(tmp_path)
    for name in ("canvas-copy", "course-text", "instructor-files"):
        assert (tmp_path / name).is_dir()
        assert f"{name}/" in _ignored(tmp_path)
    assert not any(f"{n}/" in _ignored(tmp_path) for n in ("course", "course_src", "course_ref"))
    assert _folders.names(tmp_path) == _folders.NEW


def test_setups_own_env_only_gitignore_still_counts_as_new(tmp_path):
    (tmp_path / ".gitignore").write_text(".env\n")
    assert _setup(tmp_path)
    assert "canvas-copy/" in _ignored(tmp_path) and (tmp_path / "canvas-copy").is_dir()


def test_the_new_folders_say_what_they_are_for(tmp_path):
    _setup(tmp_path)
    canvas = (tmp_path / "canvas-copy/README.md").read_text()
    assert "Don't edit" in canvas and "course-text/" in canvas
    mine = (tmp_path / "instructor-files/README.md").read_text()
    assert "answer keys" in mine and "never sends" in mine
    # a Markdown file in course-text/ with no page in Canvas would be reported (#672)
    assert not (tmp_path / "course-text/README.md").exists()


def test_a_fresh_clone_of_an_existing_course_keeps_its_names(tmp_path):
    (tmp_path / ".gitignore").write_text(".env\ncourse/\ncourse_ref/\ncourse_src/\n")
    assert _setup(tmp_path)
    assert (tmp_path / ".gitignore").read_text() == ".env\ncourse/\ncourse_ref/\ncourse_src/\n"
    assert not any((tmp_path / n).exists() for n in _folders.NEW.values())
    assert _folders.names(tmp_path) == _folders.OLD


def test_a_folder_with_an_old_folder_keeps_the_old_names(tmp_path):
    (tmp_path / "course_src").mkdir()
    assert _setup(tmp_path)
    assert "course_src/" in _ignored(tmp_path) and "course/" in _ignored(tmp_path)
    assert not any((tmp_path / n).exists() for n in _folders.NEW.values())


def test_a_check_makes_nothing(tmp_path):
    assert _setup(tmp_path, check_only=True)
    assert not (tmp_path / ".gitignore").exists()
    assert not any((tmp_path / n).exists() for n in _folders.NEW.values())


def test_making_the_folders_again_keeps_an_edited_readme(tmp_path):
    _folders.make_new_folders(tmp_path)
    (tmp_path / "instructor-files/README.md").write_text("my own notes\n")
    assert _folders.make_new_folders(tmp_path) == []
    assert (tmp_path / "instructor-files/README.md").read_text() == "my own notes\n"


def test_a_fresh_clone_of_a_new_name_course_keeps_the_new_names(tmp_path):
    """Review: all three new folders are gitignored, so a clone has none of them. It
    must go by its .gitignore, or its first refresh makes old folders nothing ignores."""
    first, clone = tmp_path / "first", tmp_path / "clone"
    first.mkdir(), clone.mkdir()
    _setup(first)
    (clone / ".gitignore").write_text((first / ".gitignore").read_text())
    (clone / ".git").mkdir()
    assert _setup(clone)
    assert _folders.names(clone) == _folders.NEW
    # a per-course subfolder (master/, s1/) follows the course folder's names
    (clone / "master").mkdir()
    assert _folders.names(clone / "master") == _folders.NEW


def test_an_ignore_file_listing_both_sets_keeps_the_old_names(tmp_path):
    (tmp_path / ".gitignore").write_text("course/\ncanvas-copy/\n")
    assert _folders.names(tmp_path) == _folders.OLD


def test_the_lookup_stops_at_the_top_of_the_repository(tmp_path):
    (tmp_path / ".gitignore").write_text("canvas-copy/\n")
    inner = tmp_path / "course"
    (inner / ".git").mkdir(parents=True)
    assert _folders.names(inner) == _folders.OLD

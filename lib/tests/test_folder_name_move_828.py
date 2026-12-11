"""Tests — move an existing course folder to the new folder names, preview first (#828).

The fixture keeps course_src/ and course_ref/ in git and ignores course/, as one real
course folder does: after the move, canvas-copy/ is ignored and course-text/ and
instructor-files/ are still in git, with their history.
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parent.parent / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import _folders  # noqa: E402
import migrate_folder_names as m  # noqa: E402

GIT = ["git", "-c", "user.email=t@example.invalid", "-c", "user.name=T", "-c", "commit.gpgsign=false"]
INDEX = {"files": {"course/week-1/welcome.html": {"type": "Page",
                                                  "markdown_path": "course_src/week-1/welcome.md"}},
         "homepage": {"filepath": "course/homepage.html"}, "course": {"name": "course/ stays prose"}}
REID = b'{"local only": "never opened"}'


def _git(root: Path, *args: str) -> str:
    return subprocess.run([*GIT, *args], cwd=root, check=True, capture_output=True,
                          text=True).stdout


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.fixture
def course(tmp_path):
    root = tmp_path / "course-folder"
    _write(root / ".gitignore", "# the course's own\n.env\ncanvas-toolbox/\ncourse/\n.canvas/\n"
                                "course_srcx/\n")
    _write(root / "course/week-1/welcome.html", "<h1>Welcome</h1>")
    _write(root / "course_src/week-1/welcome.md", "# Welcome\n")
    _write(root / "course_ref/answer-key.md", "answers\n")
    _write(root / ".canvas/index.json", json.dumps(INDEX))
    (root / ".canvas/gradebook").mkdir(parents=True)
    (root / ".canvas/gradebook/gradebook_reid_map.json").write_bytes(REID)
    _write(root / ".claude/local_only.txt", "^course_ref/answers/\n")
    _write(root / "master/course/week-1/welcome.html", "<h1>Welcome</h1>")
    _write(root / "master/.canvas/index.json", json.dumps(INDEX))
    _git(root, "init", "-q")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "course as it was")
    return root


def _run(root: Path, *args: str) -> int:
    return m.main(["--root", str(root), *args])


def test_the_preview_shows_the_move_and_changes_nothing(course, capsys):
    before = _git(course, "status", "--porcelain")
    assert _run(course) == 0
    out = capsys.readouterr().out
    assert "Would move course_src/ -> course-text/" in out
    assert "Would move master/course/ -> master/canvas-copy/" in out
    assert "course/  ->  canvas-copy/" in out and "--apply" in out
    assert (course / "course").is_dir() and not (course / "canvas-copy").exists()
    assert _git(course, "status", "--porcelain") == before


def test_the_move_carries_each_folders_git_choice_over(course):
    assert _run(course, "--apply") == 0
    for old in ("course", "course_src", "course_ref"):
        assert not (course / old).exists()
    ignored = subprocess.run(["git", "check-ignore", "canvas-copy/x", "master/canvas-copy/x",
                              "course-text/x", "instructor-files/answer-key.md"],
                             cwd=course, capture_output=True, text=True).stdout.split()
    assert ignored == ["canvas-copy/x", "master/canvas-copy/x"]
    assert "course_srcx/" in (course / ".gitignore").read_text()  # not a folder of ours
    assert "# the course's own" in (course / ".gitignore").read_text()


def test_history_follows_the_moved_files(course):
    _run(course, "--apply")
    _git(course, "add", "-A")
    _git(course, "commit", "-q", "-m", "move to the new folder names")
    log = _git(course, "log", "--follow", "--format=%s", "--", "course-text/week-1/welcome.md")
    assert log.split("\n")[:2] == ["move to the new folder names", "course as it was"]


def test_the_sync_state_points_at_the_new_folders(course):
    _run(course, "--apply")
    for place in (course, course / "master"):
        index = json.loads((place / ".canvas/index.json").read_text())
        assert list(index["files"]) == ["canvas-copy/week-1/welcome.html"]
        assert index["files"]["canvas-copy/week-1/welcome.html"]["markdown_path"] == \
            "course-text/week-1/welcome.md"
        assert index["homepage"]["filepath"] == "canvas-copy/homepage.html"
        assert index["course"]["name"] == "course/ stays prose"


def test_the_local_only_gradebook_file_is_never_opened(course, monkeypatch):
    real = Path.read_text
    opened = []
    monkeypatch.setattr(Path, "read_text", lambda self, *a, **k: opened.append(self) or real(self, *a, **k))
    _run(course, "--apply")
    assert opened and not any(p.name == "gradebook_reid_map.json" for p in opened)
    assert (course / ".canvas/gradebook/gradebook_reid_map.json").read_bytes() == REID


def test_local_only_patterns_follow(course):
    _run(course, "--apply")
    assert (course / ".claude/local_only.txt").read_text() == "^instructor-files/answers/\n"


def test_the_moved_folders_read_as_the_new_names_and_say_what_they_are(course):
    _run(course, "--apply")
    assert _folders.names(course) == _folders.NEW
    assert _folders.names(course / "master") == _folders.NEW
    assert "Don't edit" in (course / "canvas-copy/README.md").read_text()
    assert "answer keys" in (course / "instructor-files/README.md").read_text()
    assert not (course / "course-text/README.md").exists()


def test_a_build_after_the_move_finds_every_page(course):
    _run(course, "--apply")
    out = subprocess.run([sys.executable, str(TOOLS / "canvas_sync.py"), "--build"], cwd=course,
                         capture_output=True, text=True, timeout=60,
                         env={"PATH": "/usr/bin:/bin", "HOME": str(course)})
    assert out.returncode == 0, out.stderr
    assert "1 page(s) built" in out.stdout
    assert not (course / "course").exists()


@pytest.mark.parametrize("extra, says", [
    ("canvas-copy", "already has folders by both"),
    ("master/course-text", "master/ already has folders by both"),
])
def test_a_mixed_folder_stops_before_moving_anything(course, capsys, extra, says):
    (course / extra).mkdir(parents=True)
    assert _run(course, "--apply") == 1
    assert says in capsys.readouterr().out
    assert (course / "course_src").is_dir() and (course / "course").is_dir()


def test_a_folder_with_the_new_names_has_nothing_to_move(tmp_path, capsys):
    (tmp_path / "canvas-copy").mkdir()
    assert _run(tmp_path, "--apply") == 1
    assert "nothing to move" in capsys.readouterr().out


def test_a_courses_own_readme_is_kept_and_said_so(course, capsys):
    _write(course / "course_ref/README.md", "# course_ref/\nour own notes\n")
    assert _run(course) == 0
    assert "Will keep the course's own course_ref/README.md" in capsys.readouterr().out
    _run(course, "--apply")
    assert (course / "instructor-files/README.md").read_text() == "# course_ref/\nour own notes\n"

"""#721: when the course has committed toolkit files, the move's preview says how
to stop tracking them without losing them, and warns that pulling after the merge
deletes them from the folder. Text only: the move still never untracks anything."""
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

import migrate_flat_to_nested as m  # noqa: E402
from test_migrate_flat_to_nested_707 import course  # noqa: E402,F401  (fixture)


def _git(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


def test_the_preview_gives_the_safe_steps_for_committed_toolkit_files(course, capsys):  # noqa: F811
    _git(course, "init", "-q")
    _git(course, "add", "-f", "lib/tools/a.py")
    _git(course, "-c", "user.name=t", "-c", "user.email=t@example.invalid",
         "commit", "-qm", "course keeps its own copy")
    assert m.main(["--course-root", str(course)]) == 0
    out = capsys.readouterr().out
    assert "lib/tools/a.py" in out
    assert "git rm --cached" in out
    assert "git checkout -B main origin/main" in out
    assert "deletes" in out                       # the pull-after-merge warning


def test_no_steps_when_nothing_is_committed(course, capsys):  # noqa: F811
    assert m.main(["--course-root", str(course)]) == 0
    assert "git rm --cached" not in capsys.readouterr().out


def test_the_update_guide_has_the_same_steps():
    text = (Path(__file__).resolve().parents[2] / "docs" / "UPGRADING.md").read_text()
    assert "git rm --cached" in text and "git checkout -B main origin/main" in text

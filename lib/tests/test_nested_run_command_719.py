"""#719: in a nested course folder with its own pyproject.toml, a bare `uv run`
uses the course's environment and a tool fails at import. Everything that tells
the agent how to run a tool there gives `uv run --project canvas-toolbox …`, which
works in both kinds of folder. The course's own pyproject.toml is never changed.
Folders without one keep the shorter command, which their allow rules match."""
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "lib" / "tools"))
import course_agents_md as c  # noqa: E402

SOURCE = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
BARE = "uv run python canvas-toolbox/lib/tools/"
PROJECT = "uv run --project canvas-toolbox python canvas-toolbox/lib/tools/"


@pytest.fixture
def course(tmp_path):
    kit = tmp_path / "canvas-toolbox"
    kit.mkdir()
    (kit / "AGENTS.md").write_text(SOURCE, encoding="utf-8")
    return tmp_path, kit


def test_the_rules_copy_uses_the_project_form_when_the_course_has_its_own_project(course):
    root, kit = course
    (root / "pyproject.toml").write_text('[project]\nname = "course"\n')
    c.ensure_nested_agents_md(root, kit, "9.9.9", apply=True)
    text = (root / "AGENTS.md").read_text(encoding="utf-8")
    assert PROJECT in text and BARE not in text
    assert "because this folder\nhas its own `pyproject.toml`" in text
    assert "setup links `.venv`" not in text
    assert (root / "pyproject.toml").read_text() == '[project]\nname = "course"\n'
    assert not (root / "uv.lock").exists()


def test_without_its_own_project_the_copy_keeps_the_short_form(course):
    root, kit = course
    c.ensure_nested_agents_md(root, kit, "9.9.9", apply=True)
    text = (root / "AGENTS.md").read_text(encoding="utf-8")
    assert BARE in text and PROJECT not in text


def test_adding_a_project_refreshes_the_copy_without_a_backup(course):
    """Either form counts as the copy its version wrote, so no false 'edited' backup."""
    root, kit = course
    for cmd in (["init", "-q"], ["add", "AGENTS.md"],
                ["-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "x"],
                ["tag", "v9.9.8"]):
        subprocess.run(["git", "-C", str(kit), *cmd], check=True)
    c.ensure_nested_agents_md(root, kit, "9.9.8", apply=True)
    (root / "pyproject.toml").write_text('[project]\nname = "course"\n')
    assert c.ensure_nested_agents_md(root, kit, "9.9.8", apply=True) == "refreshed"
    assert not (root / c.REFRESH_BACKUP_NAME).exists()


def test_the_update_names_the_command_that_works():
    assert PROJECT in c.describe_venv("skip-course-project")


def test_the_daily_update_notice_names_the_command_that_works(tmp_path):
    import _env_loader as e
    (tmp_path / "pyproject.toml").write_text("[project]\nname = 'c'\n")
    assert "uv run --project canvas-toolbox python canvas-toolbox/lib/tools/cb_update.py" in \
        e.nested_update_notice(tmp_path, "canvas-toolbox")
    (tmp_path / "pyproject.toml").unlink()
    assert "uv run python canvas-toolbox/lib/tools/cb_update.py" in \
        e.nested_update_notice(tmp_path, "canvas-toolbox")


def test_the_docs_give_the_project_form_for_a_folder_with_its_own_project():
    for doc in (".github/CONTRIBUTING.md", "docs/UPGRADING.md"):
        assert "uv run --project canvas-toolbox" in (ROOT / doc).read_text(encoding="utf-8"), doc


def test_the_rules_out_of_date_notice_names_the_command_that_works(tmp_path, capsys):
    import _env_loader as e
    kit = tmp_path / "canvas-toolbox"
    kit.mkdir()
    (tmp_path / "pyproject.toml").write_text("[project]\nname = 'c'\n")
    (tmp_path / "AGENTS.md").write_text("<!-- canvas-toolbox:copy v0.0.1 -->\n")
    e._check_rules_copy(tmp_path, kit)
    assert "uv run --project canvas-toolbox python canvas-toolbox/lib/tools/cb_update.py --apply" \
        in capsys.readouterr().err

"""#849: a docs-only change to the rules ships without a version bump, so a course
copy stamped vX may hold any AGENTS.md the toolkit had while it was at X. A toolkit
update must not take such a copy for an edit (no needless backup), and must still
back up a copy someone really edited. Fake course data only."""
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "lib" / "tools"))
import course_agents_md as c  # noqa: E402

SOURCE = (ROOT / "AGENTS.md").read_text(encoding="utf-8")


@pytest.fixture
def course(tmp_path):
    kit = tmp_path / "canvas-toolbox"
    kit.mkdir()
    return tmp_path, kit



def _git(kit, *cmd):
    subprocess.run(["git", "-C", str(kit), "-c", "user.name=t", "-c", "user.email=t@example.com",
                    *cmd], check=True, capture_output=True)


def _commit(kit, rules, version, tag=False):
    (kit / "AGENTS.md").write_text(rules, encoding="utf-8")
    (kit / "pyproject.toml").write_text(f'[project]\nname = "kit"\nversion = "{version}"\n')
    _git(kit, "add", "-A")
    _git(kit, "commit", "-qm", version)
    if tag:
        _git(kit, "tag", f"v{version}")


def test_a_docs_only_rules_change_is_not_taken_for_an_edit(course):
    """#849: a rules change merged after the tag, with no version bump, reaches a
    course under the old stamp; its next toolkit update must not back it up."""
    root, kit = course
    _git(kit, "init", "-q")
    _commit(kit, SOURCE, "9.9.8", tag=True)
    _commit(kit, SOURCE + "\nA docs-only rule (fake).\n", "9.9.8")  # no bump
    c.ensure_nested_agents_md(root, kit, "9.9.8", apply=True)  # course updated in between
    _commit(kit, SOURCE + "\nA docs-only rule (fake).\nNext version's rule (fake).\n", "9.9.9",
            tag=True)
    assert c.ensure_nested_agents_md(root, kit, "9.9.9", apply=True) == "refreshed"
    assert not (root / c.REFRESH_BACKUP_NAME).exists()


def test_a_really_edited_copy_is_still_backed_up(course):
    root, kit = course
    _git(kit, "init", "-q")
    _commit(kit, SOURCE, "9.9.8", tag=True)
    c.ensure_nested_agents_md(root, kit, "9.9.8", apply=True)
    text = (root / "AGENTS.md").read_text(encoding="utf-8")
    (root / "AGENTS.md").write_text(text.replace("## Domain terms", "## Domain terms (edited)", 1))
    _commit(kit, SOURCE + "\nNext version's rule (fake).\n", "9.9.9", tag=True)
    assert c.ensure_nested_agents_md(root, kit, "9.9.9", apply=True) == "refreshed-backed-up"


def test_rules_after_the_version_moved_on_dont_count_for_the_old_stamp(course):
    root, kit = course
    _git(kit, "init", "-q")
    _commit(kit, SOURCE, "9.9.8", tag=True)
    _commit(kit, SOURCE + "\nLater rule (fake).\n", "9.9.9", tag=True)
    assert c._rules_at_version("9.9.8", kit) == [SOURCE]


def test_a_real_edit_on_top_of_a_docs_only_copy_is_still_backed_up(course):
    root, kit = course
    _git(kit, "init", "-q")
    _commit(kit, SOURCE, "9.9.8", tag=True)
    _commit(kit, SOURCE + "\nA docs-only rule (fake).\n", "9.9.8")
    c.ensure_nested_agents_md(root, kit, "9.9.8", apply=True)
    text = (root / "AGENTS.md").read_text(encoding="utf-8")
    (root / "AGENTS.md").write_text(text.replace("A docs-only rule (fake).", "Edited (fake).", 1))
    _commit(kit, SOURCE + "\nNext version's rule (fake).\n", "9.9.9", tag=True)
    assert c.ensure_nested_agents_md(root, kit, "9.9.9", apply=True) == "refreshed-backed-up"

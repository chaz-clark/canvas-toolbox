"""A nested course folder's AGENTS.md holds the toolkit's rules (#705).

Setup writes the course copy of the constitution (toolkit paths prefixed with
canvas-toolbox/), then the course's own section; updates refresh the copy and keep
the course section byte for byte; an older file without the course marker becomes
the course section after a backup. Also: the `.venv` link. Fake course data only.
"""
import os
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "lib" / "tools"))
import course_agents_md as c  # noqa: E402
import merge_cleanup as m  # noqa: E402

SOURCE = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
COPY = c.nested_copy(SOURCE, "9.9.9")


@pytest.fixture
def course(tmp_path):
    kit = tmp_path / "canvas-toolbox"
    kit.mkdir()
    (kit / "AGENTS.md").write_text(SOURCE, encoding="utf-8")
    return tmp_path, kit


def test_every_toolkit_path_in_the_copy_works_from_the_course_folder():
    assert "uv run python lib/tools/" not in COPY
    bare = re.findall(r"(?<![\w./~-])(?:lib|knowledge|docs|skills|agent-packages|\.github)/", COPY)
    assert bare == []
    assert "uv run python canvas-toolbox/lib/tools/cb_enter_token.py" in COPY
    assert "](canvas-toolbox/knowledge/glossary.md)" in COPY


def test_course_paths_and_urls_are_left_alone():
    text = "`grading/.deid_master.csv` `.claude/skills/` https://code.claude.com/docs/en/x `lib/tools/`"
    assert c.nested_paths(text) == ("`grading/.deid_master.csv` `.claude/skills/` "
                                    "https://code.claude.com/docs/en/x `canvas-toolbox/lib/tools/`")


def test_the_copy_plus_the_starter_section_fits_codexs_32_kib():
    whole = c._join(COPY, m.default_course_content(flat=False))
    assert len(whole.encode("utf-8")) <= m.CODEX_BUDGET_BYTES


def test_fresh_setup_writes_the_rules_then_the_course_section(course):
    root, kit = course
    assert c.ensure_nested_agents_md(root, kit, "9.9.9", apply=False) == "would-fresh"
    assert not (root / "AGENTS.md").exists()
    assert c.ensure_nested_agents_md(root, kit, "9.9.9", apply=True) == "fresh"
    toolkit, course_half = m.split_merged((root / "AGENTS.md").read_text())
    assert toolkit.rstrip() == COPY.rstrip()
    assert "## Course Context" in course_half
    assert c.ensure_nested_agents_md(root, kit, "9.9.9", apply=True) == "up-to-date"


def test_an_update_refreshes_the_rules_and_keeps_the_course_section_byte_for_byte(course):
    root, kit = course
    c.ensure_nested_agents_md(root, kit, "9.9.8", apply=True)
    text = (root / "AGENTS.md").read_text()
    mine = "## Course Context\n\nWe grade labs on Fridays (fake note).\n\n  indented, kept  \n"
    i, j = text.index(m.COURSE_MARKER) + len(m.COURSE_MARKER), text.index(m.COURSE_END)
    (root / "AGENTS.md").write_text(text[:i] + "\n\n" + mine + "\n" + text[j:])
    # Not a git clone here, so the old copy can't be checked against its tag: backed up.
    assert c.ensure_nested_agents_md(root, kit, "9.9.9", apply=True) == "refreshed-backed-up"
    assert (root / c.REFRESH_BACKUP_NAME).read_text() == text[:i] + "\n\n" + mine + "\n" + text[j:]
    new = (root / "AGENTS.md").read_text()
    assert m.split_merged(new)[0].rstrip() == COPY.rstrip()
    assert mine.strip() in new and "indented, kept  \n" in new


def test_the_old_pointer_file_becomes_the_course_section_after_a_backup(course):
    root, kit = course
    old = ("---\nname: ds-fake-context\ndescription: Course-specific context for ds-fake\n---\n\n"
           "# ds-fake\n\nThis course uses canvas-toolbox for Canvas course management.\n\n"
           "## Toolkit Documentation\n\nSee [canvas-toolbox/AGENTS.md](canvas-toolbox/AGENTS.md) for:\n"
           "- Available tools and CLI commands\n- Agent knowledge and workflows\n- Canvas API patterns\n\n"
           "---\n\n## Course Context\n\nLate work: 10% a day (fake).\n")
    (root / "AGENTS.md").write_text(old)
    assert c.ensure_nested_agents_md(root, kit, "9.9.9", apply=True) == "upgraded-backed-up"
    assert (root / c.BACKUP_NAME).read_text() == old
    new = (root / "AGENTS.md").read_text()
    _, course_half = m.split_merged(new)
    assert "Late work: 10% a day (fake)." in course_half and "# ds-fake" in course_half
    assert "See [canvas-toolbox/AGENTS.md]" not in new and "name: ds-fake-context" not in new
    assert new.startswith(COPY.split("\n", 1)[0])  # the constitution's frontmatter comes first


def test_a_hand_written_agents_md_is_kept_whole_as_the_course_section(course):
    root, kit = course
    (root / "AGENTS.md").write_text("# My notes (fake)\n\nAlways cc the TA.\n")
    assert c.ensure_nested_agents_md(root, kit, "9.9.9", apply=True) == "upgraded-backed-up"
    assert "# My notes (fake)\n\nAlways cc the TA." in m.split_merged((root / "AGENTS.md").read_text())[1]


def test_venv_link_points_at_the_toolkits_environment(course):
    root, kit = course
    assert c.ensure_venv_link(root, kit, apply=True) == "skip-no-toolkit-venv"
    (kit / ".venv").mkdir()
    assert c.ensure_venv_link(root, kit, apply=False) == "would-link"
    assert c.ensure_venv_link(root, kit, apply=True) == "linked"
    assert (root / ".venv").resolve() == (kit / ".venv").resolve()
    assert ".venv" in (root / ".gitignore").read_text().split()
    assert c.ensure_venv_link(root, kit, apply=True) == "present"


def test_venv_link_leaves_a_courses_own_project_and_venv_alone(course):
    root, kit = course
    (kit / ".venv").mkdir()
    (root / "pyproject.toml").write_text("[project]\nname = 'mine'\n")
    assert c.ensure_venv_link(root, kit, apply=True) == "skip-course-project"
    (root / "pyproject.toml").unlink()
    (root / ".venv").mkdir()
    assert c.ensure_venv_link(root, kit, apply=True) == "skip-exists"


@pytest.mark.skipif(os.name == "nt", reason="symlink check; Windows makes a junction")
def test_venv_link_is_relative_so_the_course_folder_can_move(course):
    root, kit = course
    (kit / ".venv").mkdir()
    c.ensure_venv_link(root, kit, apply=True)
    assert os.readlink(root / ".venv") == os.path.join("canvas-toolbox", ".venv")


def test_an_upgrade_drops_old_starter_blocks_only_when_unedited(course):
    """The old starter blocks repeat the constitution now in the copy; kept, they
    pushed a real course past Codex's 32 KiB. Dropped only on an exact match."""
    import _legacy_course_blocks as legacy
    quality, tools, run = legacy.LEGACY_NESTED_BLOCKS
    edited = tools.replace("never hand-write", "NEVER hand-write (our rule)")
    root, kit = course
    old = ("# ds-fake\n\n<!-- canvas-toolbox:grading-protocol-pointer -->\nold pointer\n"
           "<!-- /canvas-toolbox:grading-protocol-pointer -->\n\n---\n\n" + quality +
           "\n\n---\n\n" + edited + "\n\n---\n\n" + run +
           "\n\n---\n\n## Course Context\n\nLabs due Fridays (fake).\n")
    (root / "AGENTS.md").write_text(old)
    c.ensure_nested_agents_md(root, kit, "9.9.9", apply=True)
    half = m.split_merged((root / "AGENTS.md").read_text())[1]
    assert "Labs due Fridays (fake)." in half and "# ds-fake" in half
    assert "NEVER hand-write (our rule)" in half          # edited: kept
    assert "Toyota Production System" not in half and "old pointer" not in half
    assert "Run tools from the course root" not in half


def test_text_appended_after_the_end_marker_survives_a_refresh(course):
    """Review of #710: agents append notes at the end of AGENTS.md, after the end
    marker; a refresh must keep them."""
    root, kit = course
    c.ensure_nested_agents_md(root, kit, "9.9.8", apply=True)
    with open(root / "AGENTS.md", "a") as f:
        f.write("\nAppended learning (fake): quizzes reopen Mondays.\n")
    c.ensure_nested_agents_md(root, kit, "9.9.9", apply=True)
    new = (root / "AGENTS.md").read_text()
    assert "Appended learning (fake): quizzes reopen Mondays." in m.split_merged(new)[1]
    assert new.rstrip().endswith(m.COURSE_END)


def test_an_unedited_copy_refreshes_without_a_backup(course):
    """The old copy is checked against its version's tagged AGENTS.md in the clone."""
    import subprocess
    root, kit = course
    for cmd in (["init", "-q"], ["add", "AGENTS.md"],
                ["-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "x"],
                ["tag", "v9.9.8"]):
        subprocess.run(["git", "-C", str(kit), *cmd], check=True)
    c.ensure_nested_agents_md(root, kit, "9.9.8", apply=True)
    assert c.ensure_nested_agents_md(root, kit, "9.9.9", apply=True) == "refreshed"
    assert not (root / c.REFRESH_BACKUP_NAME).exists()
    text = (root / "AGENTS.md").read_text().replace("## Handoff recognition", "## Handoff recognition\n\nOur edit.")
    (root / "AGENTS.md").write_text(text)
    # now 9.9.9's copy isn't tagged and was edited: backed up
    c.ensure_nested_agents_md(root, kit, "9.9.10", apply=True)
    assert "Our edit." in (root / c.REFRESH_BACKUP_NAME).read_text()


def test_a_second_upgrade_never_overwrites_the_first_backup(course):
    root, kit = course
    (root / "AGENTS.md").write_text("ORIGINAL v1 (fake)\n")
    c.ensure_nested_agents_md(root, kit, "9.9.9", apply=True)
    (root / "AGENTS.md").write_text("ORIGINAL v2 (fake)\n")
    c.ensure_nested_agents_md(root, kit, "9.9.9", apply=True)
    assert (root / c.BACKUP_NAME).read_text() == "ORIGINAL v1 (fake)\n"
    assert (root / c.BACKUP_NAME.replace(".md", ".1.md")).read_text() == "ORIGINAL v2 (fake)\n"


def test_an_upgrade_keeps_an_added_bullet_and_blank_lines_in_code(course):
    root, kit = course
    old = ("# ds-fake\n\n## Toolkit Documentation\n\nSee [canvas-toolbox/AGENTS.md](canvas-toolbox/AGENTS.md) for:\n"
           "- Available tools and CLI commands\n- Agent knowledge and workflows\n- Canvas API patterns\n"
           "- MY OWN BULLET: grade lab 3 by hand (fake)\n\n---\n\n```yaml\nb: 2\n\n\nc: 3\n```\n")
    (root / "AGENTS.md").write_text(old)
    c.ensure_nested_agents_md(root, kit, "9.9.9", apply=True)
    half = m.split_merged((root / "AGENTS.md").read_text())[1]
    assert "MY OWN BULLET: grade lab 3 by hand (fake)" in half
    assert "b: 2\n\n\nc: 3" in half


def test_a_mis_marked_toolkit_agents_md_leaves_the_course_file_alone(course):
    root, kit = course
    (kit / "AGENTS.md").write_text(SOURCE + "\n" + m.TOOLKIT_ONLY_START + " oops -->\n")
    (root / "AGENTS.md").write_text("mine (fake)\n")
    assert c.ensure_nested_agents_md(root, kit, "9.9.9", apply=True) == "skip-bad-markers"
    assert (root / "AGENTS.md").read_text() == "mine (fake)\n"


def test_size_warning_only_past_codexs_limit(course):
    root, kit = course
    c.ensure_nested_agents_md(root, kit, "9.9.9", apply=True)
    assert c.size_warning(root) is None
    with open(root / "AGENTS.md", "a") as f:  # just past the limit, however long the rules are
        f.write("x" * (c.CODEX_BUDGET_BYTES + 1 - (root / "AGENTS.md").stat().st_size))
    assert "Codex reads only the first 32,768" in c.size_warning(root)

"""A course folder's copy of the constitution leaves out toolkit-only sections (#704).

Codex loads at most 32 KiB of project instructions; AGENTS.md is over that. The
sections only for changing the toolkit are marked, so the toolkit's own agents
still read everything and a course folder's copy fits with room for its own text.
"""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "lib" / "tools"))
import merge_cleanup as m  # noqa: E402

S, E = m.TOOLKIT_ONLY_START + " (note) -->", m.TOOLKIT_ONLY_END
COPY = m.course_constitution((ROOT / "AGENTS.md").read_text(encoding="utf-8"))


def test_marked_sections_are_left_out_and_the_rest_kept_byte_for_byte():
    text = f"# Rules\n\nkeep 1\n\n{S}\n## Toolkit only\ngone\n{E}\n---\n\nkeep 2\n{S}\nalso gone\n{E}\n"
    assert m.course_constitution(text) == "# Rules\n\nkeep 1\n\n---\n\nkeep 2\n"


def test_text_without_markers_is_unchanged():
    assert m.course_constitution("a\nb\n") == "a\nb\n"


@pytest.mark.parametrize("bad", [f"a\n{S}\nb\n", f"a\n{E}\nb\n", f"{S}\n{S}\nx\n{E}\n"])
def test_unmatched_markers_stop_the_copy(bad):
    with pytest.raises(ValueError):
        m.course_constitution(bad)


def test_the_course_copy_keeps_every_rule_a_course_needs():
    for heading in ("## ⚠️ FERPA discipline", "## ⚠️ Canvas writes go through the toolkit",
                    "## Working style", "## ⚠️ One course per session",
                    "## Toyota Quality Loop", "## Handoff recognition",
                    "## Continuous improvement", "## Domain terms", "## References"):
        assert heading in COPY, heading
    assert "NEW — <package>" in COPY  # an update's new Canvas-writing tool: tell the instructor


def test_the_course_copy_leaves_out_the_toolkit_only_sections():
    for heading in ("## Git & versioning", "## Repo structure & consumer model",
                    "## Active Context", "**Maintainer-only:**", "**Changing the toolkit itself**"):
        assert heading not in COPY, heading
    assert "toolkit-only" not in COPY


def test_the_course_copy_leaves_room_under_codexs_32_kib():
    """At least 4 KiB of Codex's budget stays free for the course's own section.
    If this fails, mark a new toolkit-only section or shorten the constitution;
    don't raise the limit without deciding what courses lose."""
    assert len(COPY.encode("utf-8")) <= m.CODEX_BUDGET_BYTES - 4 * 1024


@pytest.mark.xfail(strict=True, reason="#705 slims the nested course section (6.7 KB today)")
def test_the_course_copy_plus_the_starter_nested_course_section_fits():
    """#704 acceptance: copy + a typical course section within 32 KiB. The starter
    nested section repeats the quality loop and grading rules; #705 trims it. When
    #705 lands this passes, and strict xfail makes that a failure: drop the mark."""
    section = m.default_course_content(flat=False)
    assert len((COPY + section).encode("utf-8")) <= m.CODEX_BUDGET_BYTES

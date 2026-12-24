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
import course_agents_md as cam  # noqa: E402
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
    assert "tell the instructor in plain words what its \"What's new\" list says" in COPY  # #846
    assert "**Always run via `uv run`** (`uv run python lib/tools/…`)" in COPY  # #841
    assert "**Stay inside the glossary.**" in COPY and "A course's own words go in" in COPY


def test_the_course_copy_leaves_out_the_toolkit_only_sections():
    for heading in ("## Git & versioning", "## Repo structure & consumer model",
                    "## Active Context", "**Maintainer-only:**", "**Changing the toolkit itself**"):
        assert heading not in COPY, heading
    for maintainer in ("uv sync --group dev", "uv run pytest lib/tests",
                       "gets its glossary entry in the same PR"):  # #841
        assert maintainer not in COPY, maintainer
    assert "toolkit-only" not in COPY


CAP = m.CODEX_BUDGET_BYTES - 4 * 1024  # 28,672: 4 KiB of Codex's 32 KiB stays for the course


def test_the_course_copy_leaves_room_under_codexs_32_kib():
    """At least 4 KiB of Codex's budget stays free for the course's own section.
    If this fails, mark a new toolkit-only section or shorten the constitution;
    don't raise the limit without deciding what courses lose."""
    assert len(COPY.encode("utf-8")) <= CAP


def test_the_course_copy_keeps_a_margin_under_the_cap():
    """#878: fail early, while 1 KiB is still left under the cap. The nested
    copy (toolkit paths prefixed) is what a course folder actually holds, and is
    longer, so both are checked. If this fails, move detail needed for one kind of
    work into the skill that covers it; never drop a rule."""
    nested = cam.nested_copy((ROOT / "AGENTS.md").read_text(encoding="utf-8"), "9.9.9")
    for text in (COPY, nested):
        assert len(text.encode("utf-8")) <= CAP - 1024


@pytest.mark.parametrize("rule", [
    # FERPA: local-only files
    "**These files are local only (FERPA; the tools call them Zone 2). NEVER READ OR DISPLAY THEM**",
    "**A course adds its own local-only files in `.claude/local_only.txt`**",
    "a hook covering none of the course's files is worse than no hook.",
    "it can never lift",
    "**The git layer is guarded too.**",
    "`cb_update` installs a git push check (a `pre-push` hook)",
    "It checks the whole commit range: deleting a file in a later commit doesn't",
    # FERPA: names
    "makes you allowed to print one**",
    "**Unchanged and unconditional: a name never appears beside a score",
    "Never a licence for",
    "name-bearing prose; a *peer's* name only as a last resort.",
    "an **already-gitignored path**",
    "when the directory is created",
    # Canvas writes
    "**Grades and comments reach Canvas ONLY through a sanctioned `lib/tools/` writer:**",
    "`grader_push.py` (HG-5-gated)",
    "`grader_standing.py`",
    "`grader_push_comments.py`",
    "`grader_letter_comments.py` (instructor-authored only)",
    "`grader_audit_workflow.py --fix`",
    "(updates again, never a new value)",
    "`grader_quiz_clear_pending.py`",
    "**Never** hand-write a Canvas grade/comment write",
    "**Every run that changes Canvas asks the instructor**",
    # no-override principles
    "Five **no-override** principles apply unconditionally: **P-001",
    "Read Before Claiming, P-003 Stop on Defect, P-007 Pull Don't Push, P-010 Respect",
    "Intent, P-011 Toyota Quality Loop**",
    # One course per folder; the token
    "**One course = one folder = one `.env` = one IDE window.**",
    "in a read-only tool that refuses another course code",
    "instructor must choose both the name and the destination folder.",
    "**A Canvas token is never asked for in chat**",
    "**After a connection drop, never blindly re-run a write.**",
])
def test_every_constitutional_rule_is_in_the_course_copy(rule):
    """#878: the copy gets shorter by moving detail into skills, never by dropping a rule."""
    assert rule in COPY, rule


@pytest.mark.parametrize("skill,detail", [
    ("ferpa-deid", "`.claude/ferpa_scan_content`"),
    ("ferpa-deid", "pattern count"),
    ("voicing", "A peer's name is the sharpest case"),
    ("voicing", "per-directory `.gitignore`"),
    ("grading", "you requested an A"),
])
def test_detail_moved_out_of_the_course_copy_is_in_its_skill(skill, detail):
    text = (ROOT / "skills" / skill / "SKILL.md").read_text(encoding="utf-8")
    assert detail in text, (skill, detail)

"""#720: after a move to nested, the lines named in the course's own section of
AGENTS.md include flat-layout leftovers the first check missed: a mention of the
flat layout, and a toolkit path written without the canvas-toolbox/ prefix. The
course's text is never rewritten; lines are only named."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

import migrate_flat_to_nested as m  # noqa: E402


def _folder(tmp_path, course_lines):
    kit = tmp_path / m.NESTED
    for rel in ("lib/tools/canvas_sync.py", "lib/agents/knowledge/learned/x.md",
                "skills/grading/SKILL.md", "knowledge/glossary.md", "docs/UPGRADING.md"):
        (kit / rel).parent.mkdir(parents=True, exist_ok=True)
        (kit / rel).write_text("x\n")
    text = "\n".join(["rules", "", m.COURSE_MARKER, *course_lines, m.COURSE_END, ""])
    (tmp_path / "AGENTS.md").write_text(text, encoding="utf-8")
    original = text
    return tmp_path, original


def _named(root):
    lines = (root / "AGENTS.md").read_text(encoding="utf-8").splitlines()
    return [lines[i - 1] for i in m.flat_lines_in_course_section(root)]


def test_a_mention_of_the_flat_layout_is_named(tmp_path):
    root, _ = _folder(tmp_path, ["## Tools (flat layout — no `canvas-toolbox/` path prefix)"])
    assert _named(root) == ["## Tools (flat layout — no `canvas-toolbox/` path prefix)"]


def test_toolkit_paths_without_the_prefix_are_named(tmp_path):
    lines = ["Lessons: `lib/agents/knowledge/learned/`",
             "Grading skill: skills/grading/SKILL.md",
             "Words: knowledge/glossary.md",
             "Updating: docs/UPGRADING.md"]
    root, _ = _folder(tmp_path, lines)
    assert _named(root) == lines


def test_paths_under_the_toolkit_folder_and_course_paths_are_not_named(tmp_path):
    lines = ["Lessons: `canvas-toolbox/lib/agents/knowledge/learned/`",
             "Run `uv run python canvas-toolbox/lib/tools/canvas_sync.py --pull`",
             "Our own notes: docs/course-notes.md",
             "Links: .claude/skills/grading/",
             "Grading for this course is in grading/.",
             "├── knowledge/          # topic files",
             "| `handoff/` | the convention | `templates/`, `docs/` |"]
    root, _ = _folder(tmp_path, lines)
    assert _named(root) == []


def test_the_course_text_is_never_rewritten(tmp_path):
    root, original = _folder(tmp_path, ["(flat layout)", "see lib/agents/knowledge/learned/"])
    m.flat_lines_in_course_section(root)
    assert (root / "AGENTS.md").read_text(encoding="utf-8") == original


def test_an_odd_path_in_the_course_text_doesnt_stop_the_report(tmp_path):
    root, _ = _folder(tmp_path, ["see docs/" + "x" * 5000])
    assert _named(root) == []

"""Tests — the rules and docs use the new folder names, the old ones only as old (#829).

`course/`, `course_src/`, `course_ref/` and `blueprint_course/` still work (#826), so
they may appear, but only as the old names: on a line that says so ("formerly", "the
old names", "made before 2.38") or within the two lines after it, or on a line (a table row, say)
beside the new name. Like
test_retired_glossary_words.py, for the folder names spec #824 retired.
"""
import ast
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
TOOLS = REPO / "lib" / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import _folders  # noqa: E402

# The three distinctive names with or without a slash; a bare "course/" as the folder or a
# path under it ("course/", "course/<x>", "course/w1/a.html"), not prose such as
# "course/format-specific".
OLD = re.compile(r"(?<![-\w./])(course_src|course_ref|blueprint_course|"
                 r"course(?=/(?:$|[^a-z]|[\w-]*[/.])))\b")
MARKED = re.compile(r"formerly|old (folder )?names|made before 2\.38", re.IGNORECASE)
# Plans and records (ADRs, proposals, research notes, the roadmap, the offline sprint plan,
# docs/implementation/) keep what was true when written, so they are not checked (#837).
DOCS = [REPO / "AGENTS.md", REPO / "README.md", REPO / "docs" / "UPGRADING.md",
        *sorted((REPO / "skills").rglob("*.md")),
        *(REPO / "lib" / "agents" / f"{name}.md" for name in (
            "canvas_schedule_auditor", "canvas_course_expert", "canvas_new_course_setup",
            "canvas_blueprint_sync", "canvas_semester_setup",
            "knowledge/toyota_gap_analysis_knowledge",
            "knowledge/evidence_centered_design_knowledge",
            "knowledge/outcomes_quality_knowledge")),
        *(REPO / "docs" / f"{name}.md" for name in (
            "offline_mode", "offline_readme", "course-design-workflow")),
        TOOLS / "sync_context.sh"]
NEW_FOR = {old: _folders.NEW[k] for k, old in _folders.OLD.items()}


def _unmarked(text: str) -> list[str]:
    out, prev = [], ["", ""]
    for line in text.splitlines():
        if not MARKED.search(" ".join([*prev, line])):
            for m in OLD.finditer(line):
                if NEW_FOR[m.group(1)] + "/" not in line:  # else a row giving old and new
                    out.append(line.strip()[:120])
                    break
        prev = [prev[1], line]
    return out


def test_the_docs_give_the_old_folder_names_only_as_old():
    found = {d.relative_to(REPO).as_posix(): hits for d in DOCS
             if (hits := _unmarked(d.read_text(encoding="utf-8")))}
    assert not found, found


def test_tool_help_gives_the_old_folder_names_only_as_old():
    """help=, description= and epilog= text, the whole of a tool's --help screen."""
    found = []
    for path in sorted(TOOLS.glob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.keyword) and node.arg in ("help", "description", "epilog") \
                    and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                found += [f"{path.name}: {hit}" for hit in _unmarked(node.value.value)]
    assert not found, found


def test_the_check_catches_an_old_name_given_as_current():
    assert _unmarked("Edit the pages in `course_src/`.") == ["Edit the pages in `course_src/`."]
    assert _unmarked("Edit the pages in `course-text/` (formerly `course_src/`).") == []
    assert _unmarked("| `course/` | `canvas-copy/` | Canvas's copy |") == []
    assert _unmarked("| `course/` | Canvas's copy |") == ["| `course/` | Canvas's copy |"]
    assert _unmarked("Read the course/format-specific list.") == []
    assert _unmarked("Edit `course/assignments/hw1.html` first.") != []
    assert _unmarked("Edit the Markdown in course_src before you build.") != []
    assert _unmarked("Old names: `course_ref/`.\nThen\nmore,\nedit `course_src/` as usual.") == \
        ["edit `course_src/` as usual."]


def test_help_descriptions_give_the_old_folder_names_only_as_old():
    """A tool's docstring is its --help description when it passes __doc__."""
    found = []
    for path in sorted(TOOLS.glob("*.py")):
        src = path.read_text(encoding="utf-8")
        if "__doc__" in src and (hits := _unmarked(ast.get_docstring(ast.parse(src)) or "")):
            found.append(f"{path.name}: {hits[0]}")
    assert not found, found

"""Tests — the rules and docs use the new folder names, the old ones only as old (#829).

`course/`, `course_src/`, `course_ref/` and `blueprint_course/` still work (#826), so
they may appear, but only as the old names: in a paragraph that says so ("formerly",
"the old names", "made before 2.38"), or on a line (a table row, say) beside the new name. Like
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

# A bare "course/" counts only as the folder, not prose such as "course/format-specific".
OLD = re.compile(r"(?<![-\w./])(course_src|course_ref|blueprint_course|course(?=/(?![a-z])))/")
MARKED = re.compile(r"formerly|old (folder )?names|made before 2\.38", re.IGNORECASE)
DOCS = [REPO / "AGENTS.md", REPO / "README.md", REPO / "docs" / "UPGRADING.md",
        *sorted((REPO / "skills").rglob("*.md"))]
NEW_FOR = {old: _folders.NEW[k] for k, old in _folders.OLD.items()}


def _unmarked(text: str) -> list[str]:
    out = []
    for para in re.split(r"\n\s*\n", text):
        if MARKED.search(para):
            continue
        for line in para.splitlines():
            for m in OLD.finditer(line):
                if NEW_FOR[m.group(1)] + "/" in line:
                    continue                      # a row or line giving old and new
                out.append(line.strip()[:120])
    return out


def test_the_docs_give_the_old_folder_names_only_as_old():
    found = {d.relative_to(REPO).as_posix(): hits for d in DOCS
             if (hits := _unmarked(d.read_text(encoding="utf-8")))}
    assert not found, found


def test_tool_help_gives_the_old_folder_names_only_as_old():
    found = []
    for path in sorted(TOOLS.glob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.keyword) and node.arg == "help" \
                    and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                text = node.value.value
                if OLD.search(text) and not MARKED.search(text):
                    found.append(f"{path.name}: {text[:100]}")
    assert not found, found


def test_the_check_catches_an_old_name_given_as_current():
    assert _unmarked("Edit the pages in `course_src/`.") == ["Edit the pages in `course_src/`."]
    assert _unmarked("Edit the pages in `course-text/` (formerly `course_src/`).") == []
    assert _unmarked("| `course/` | `canvas-copy/` | Canvas's copy |") == []
    assert _unmarked("| `course/` | Canvas's copy |") == ["| `course/` | Canvas's copy |"]
    assert _unmarked("Read the course/format-specific list.") == []


def test_help_descriptions_give_the_old_folder_names_only_as_old():
    """A tool's docstring is its --help description when it passes __doc__."""
    found = []
    for path in sorted(TOOLS.glob("*.py")):
        src = path.read_text(encoding="utf-8")
        if "__doc__" in src and (hits := _unmarked(ast.get_docstring(ast.parse(src)) or "")):
            found.append(f"{path.name}: {hits[0]}")
    assert not found, found

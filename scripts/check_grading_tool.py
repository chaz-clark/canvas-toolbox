#!/usr/bin/env python3
"""Every place a new tool that sends grades or comments must be listed, and which are missing.

    uv run python scripts/check_grading_tool.py grader_example.py

For maintainers. It takes a second; the full check would say the same one place at a time."""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# (file, the part of it to look in: from this text to that one, what to add)
PLACES = [
    ("lib/tools/grade_guardian.py", "CANVAS_WRITERS", "\n}", "its write flags in CANVAS_WRITERS, so the instructor is asked"),
    ("lib/tools/package_validate.py", "CONSTITUTIONAL_WRITERS", "\n}", "CONSTITUTIONAL_WRITERS"),
    ("agent-packages/grading/manifest.yaml", "", "", "effect canvas_grade_comment_write, approval always"),
    ("AGENTS.md", "**Grades and comments go only through**", "\n\n", "the list of tools grades go through"),
    ("lib/tools/README.md", "", "", "the list of tools that always ask first"),
    ("skills/grading/SKILL.md", "", "", "when to use it"),
    ("lib/tests/test_drop_at_every_step.py", "\nRUNS = ", "\n\n\n", "RUNS: it also tests the preview"),
    ("lib/tests/test_grading_guard_967.py", "GRADING_WRITERS = ", "\n)", "GRADING_WRITERS, if it calls the course check itself"),
]
FLAGS = "lib/tests/data/canvas_writer_other_flags_585.txt"


def missing(name: str, root: Path = ROOT) -> list[str]:
    source = (root / "lib" / "tools" / name).read_text(encoding="utf-8")
    out = []
    for file, start, end, what in PLACES:
        if file.endswith("_967.py") and "grading=True" not in source:
            continue
        text = (root / file).read_text(encoding="utf-8")
        if start:
            at = text.index(start)
            text = text[at:text.index(end, at)]
        if name not in text:
            out.append(f"{file}: {what}")
    listed = (root / FLAGS).read_text(encoding="utf-8").split("\n")
    flags = sorted(set(re.findall(r"""add_argument\(\s*["'](--[\w-]+)""", source)))
    if new := [f for f in flags if f"{name} {f}" not in listed]:
        out.append(f"{FLAGS}: {', '.join(new)} (or declare it with add_write_flag, if it writes)")
    return out


if __name__ == "__main__":
    if len(sys.argv) != 2 or not (ROOT / "lib" / "tools" / sys.argv[1]).is_file():
        sys.exit("Give the name of a tool in lib/tools, like grader_correct.py")
    found = missing(sys.argv[1])
    print("\n".join(["Missing from:", *(f"  {line}" for line in found)]) if found else "Listed everywhere.")
    sys.exit(bool(found))

"""The course folder's grading area (`grading/`), made at install and on every
toolkit update (#653), so an instructor is never asked for a setup step before
grading. (The grading area holds each assignment's grading folder.)

It gets its own `.gitignore` the moment it exists: protection that travels with
the folder survives edits to the root ignore file (AGENTS.md, FERPA). An existing
`grading/.gitignore` is never touched, so nothing is ever loosened; one that lists
files one by one (no `*` line) is reported, not called ready. No roster or name
file is made here: the de-id master is built on first grading use. Standard
library only, so the installer can call it before dependencies exist.
"""
from __future__ import annotations

from pathlib import Path

GRADING_GITIGNORE = (
    "# Written by the canvas-toolbox (FERPA). Every file in this folder stays out of\n"
    "# git EXCEPT this .gitignore and FEEDBACK_VOICE.md (the instructor's own voicing\n"
    "# profile, no student data).\n"
    "*\n!.gitignore\n!FEEDBACK_VOICE.md\n")


def ensure_grading_area(course_root: Path, apply: bool) -> str:
    """'present' | 'selective' | 'created' | 'added .gitignore' (or 'would-…')."""
    folder = Path(course_root) / "grading"
    gi = folder / ".gitignore"
    if gi.is_file():
        lines = {ln.strip() for ln in gi.read_text(encoding="utf-8", errors="replace").splitlines()}
        return "present" if "*" in lines else "selective"
    exists = folder.is_dir()
    if not apply:
        return "would-add .gitignore" if exists else "would-create"
    status = "added .gitignore" if exists else "created"
    folder.mkdir(parents=True, exist_ok=True)
    gi.write_text(GRADING_GITIGNORE, encoding="utf-8")
    return status


# What tightening lets through: the instructor-authored files the older selective
# template says a course commits from grading/ (no student data), at any depth.
TIGHTEN_HEAD = (
    "# Tightened by the canvas-toolbox at the instructor's yes (#659): every file in\n"
    "# this folder stays out of git except the ones let through below. Files already\n"
    "# committed stay committed (git never hides a tracked file).\n"
    "*\n!*/\n!.gitignore\n!FEEDBACK_VOICE.md\n"
    "# Instructor-authored files a course commits (no student data):\n"
    "!RUBRIC.md\n!OUTCOMES.md\n!assignment_spec.md\n!PROCESS.md\n!config.json\n"
    "!grading_readme.md\n!GRADING_PROCESS.md\n!answer_keys/README.md\n"
    "!answer_keys/.gitkeep\n!**/template/**\n"
    "# This course's earlier lines, kept as they were:\n")


def tighten_grading_gitignore(course_root: Path, apply: bool) -> str:
    """Tighten a selective grading/.gitignore, only on the instructor's yes (#659):
    'hide everything' goes first and the course's own lines are kept after it, so
    nothing the course ignored becomes visible. 'tightened' | 'would-tighten' |
    'not-selective' (already has '*', or there's no grading/.gitignore)."""
    gi = Path(course_root) / "grading" / ".gitignore"
    if ensure_grading_area(course_root, apply=False) != "selective":
        return "not-selective"
    if not apply:
        return "would-tighten"
    before = gi.read_text(encoding="utf-8", errors="replace")
    gi.write_text(TIGHTEN_HEAD + before + ("" if before.endswith("\n") else "\n"),
                  encoding="utf-8")
    return "tightened"


SELECTIVE_ASK = ("    ↳ Not now, and never together with another question: once what they asked for is done, ask the instructor, "
                 "in plain words, whether to make sure nothing new in the grading area goes into git (their own rubrics and specs still can). "
                 "On a yes, run this again with --tighten-grading.")


def describe(status: str) -> str:
    """One plain line for the install or update output."""
    kept = "nothing in it goes into git except the voicing profile"
    return {
        "present": "grading area: ready",
        "selective": ("grading area: its .gitignore keeps out only the files it lists, "
                      "so a new file there could go into git; left as it is"),
        "tightened": ("grading area: tightened; nothing new in it goes into git except "
                      "the instructor's own rubrics, specs and voicing profile"),
        "would-tighten": "grading area: would tighten its .gitignore",
        "created": f"grading area: created; {kept}",
        "added .gitignore": f"grading area: now {kept} (added its .gitignore)",
        "would-create": f"grading area: would create it; {kept}",
        "would-add .gitignore": f"grading area: would make sure {kept}",
    }.get(status, f"grading area: {status}")

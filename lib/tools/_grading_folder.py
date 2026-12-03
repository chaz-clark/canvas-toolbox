"""The course folder's grading folder, made at install and on every toolkit update
(#653), so an instructor is never asked for a setup step before grading.

`grading/` gets its own `.gitignore` the moment it exists: protection that travels
with the folder survives edits to the root ignore file (AGENTS.md, FERPA). An
existing `grading/.gitignore` is never touched, so nothing is ever loosened. No
roster or name file is made here: the de-id master is built on first grading use.
Standard library only, so the installer can call it before dependencies exist.
"""
from __future__ import annotations

from pathlib import Path

GRADING_GITIGNORE = (
    "# Written by the canvas-toolbox (FERPA). Every file in this folder stays out of\n"
    "# git EXCEPT this .gitignore and FEEDBACK_VOICE.md (the instructor's own voicing\n"
    "# profile, no student data).\n"
    "*\n!.gitignore\n!FEEDBACK_VOICE.md\n")


def ensure_grading_folder(course_root: Path, apply: bool) -> str:
    """'present' | 'created' | 'added .gitignore' (or 'would-…' on a preview)."""
    folder = Path(course_root) / "grading"
    gi = folder / ".gitignore"
    if gi.is_file():
        return "present"
    exists = folder.is_dir()
    if not apply:
        return "would-add .gitignore" if exists else "would-create"
    status = "added .gitignore" if exists else "created"
    folder.mkdir(parents=True, exist_ok=True)
    gi.write_text(GRADING_GITIGNORE, encoding="utf-8")
    return status


def describe(status: str) -> str:
    """One plain line for the install or update output."""
    return {
        "present": "grading folder: ready",
        "created": "grading folder: created, with its own .gitignore so its files stay out of git",
        "added .gitignore": "grading folder: added its own .gitignore so its files stay out of git",
        "would-create": "grading folder: would create it, with its own .gitignore",
        "would-add .gitignore": "grading folder: would add its own .gitignore",
    }.get(status, f"grading folder: {status}")

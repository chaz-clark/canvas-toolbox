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


def describe(status: str) -> str:
    """One plain line for the install or update output."""
    kept = "nothing in it goes into git except the voicing profile"
    return {
        "present": "grading area: ready",
        "selective": ("grading area: its .gitignore keeps out only the files it lists, "
                      "not everything; left as it is"),
        "created": f"grading area: created; {kept}",
        "added .gitignore": f"grading area: now {kept} (added its .gitignore)",
        "would-create": f"grading area: would create it; {kept}",
        "would-add .gitignore": f"grading area: would make sure {kept}",
    }.get(status, f"grading area: {status}")

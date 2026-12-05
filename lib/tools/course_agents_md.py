"""The nested course folder's AGENTS.md holds the toolkit's rules (#705, #690).

Every AI tool checked loads the AGENTS.md at the folder it opens; none follows a
pointer to another file. So in the nested layout (toolkit in a visible
`canvas-toolbox/` subfolder) the course folder's AGENTS.md carries a copy of the
constitution, then the course's own section:

    <course copy of canvas-toolbox/AGENTS.md, toolkit paths prefixed>
    <!-- canvas-toolbox:copy vX.Y.Z ... -->
    <!-- canvas-toolbox:course-content -->
    <the course's own section: never rewritten>
    <!-- /canvas-toolbox:course-content -->

Setup writes it; every update refreshes the toolkit half when it no longer
matches, and keeps the course half byte for byte. An older AGENTS.md without the
course marker (the short "see canvas-toolbox/AGENTS.md" file setup used to write,
or one the course wrote itself) becomes the course half, after a backup.

Also here: the `.venv` link that lets `uv run python canvas-toolbox/lib/tools/…`
work from the course folder. uv uses a `.venv` in the current folder when there
is no project there, so the link points at the toolkit's own environment.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _legacy_course_blocks import LEGACY_NESTED_BLOCKS  # noqa: E402
from merge_cleanup import (  # noqa: E402
    COURSE_END, COURSE_MARKER, course_constitution, default_course_content, split_merged,
)

COPY_STAMP = "<!-- canvas-toolbox:copy v{version} (updates rewrite everything above the course section; edit the course section) -->"
BACKUP_NAME = "AGENTS.before-nested-copy.md"

# Toolkit folders the constitution names by path. In a nested course folder they
# live under canvas-toolbox/. A path already inside another path (`.claude/skills/`,
# a URL's `/docs/`) or already prefixed is left alone.
_TOOLKIT_DIRS = ("lib", "knowledge", "docs", "skills", "agent-packages", "distribution",
                 "schemas", "scaffold", "bin", r"\.github")
_TOOLKIT_PATH = re.compile(r"(?<![\w./~-])(" + "|".join(_TOOLKIT_DIRS) + r")/")


def nested_paths(text: str, toolkit_subdir: str = "canvas-toolbox") -> str:
    """Prefix toolkit paths with the subfolder, so every path and command in the
    copy works from the course folder (#705, Q2)."""
    return _TOOLKIT_PATH.sub(lambda m: f"{toolkit_subdir}/{m.group(1)}/", text)


def nested_copy(source_text: str, version: str, toolkit_subdir: str = "canvas-toolbox") -> str:
    """The toolkit half of a nested course folder's AGENTS.md. Pure."""
    body = nested_paths(course_constitution(source_text), toolkit_subdir).rstrip()
    return f"{body}\n\n{COPY_STAMP.format(version=version)}\n"


_LEGACY_FRONTMATTER = re.compile(r"\A---\nname: [^\n]*-context\ndescription: [^\n]*\n---\n+")
_LEGACY_POINTER = re.compile(
    r"## Toolkit Documentation\n\nSee \[[^\]]*AGENTS\.md\]\([^)]*AGENTS\.md\) for:\n"
    r"(?:- [^\n]*\n)*\n?(?:---\n+)?")


_GRADING_POINTER = re.compile(r"<!-- canvas-toolbox:grading-protocol-pointer -->.*?"
                              r"<!-- /canvas-toolbox:grading-protocol-pointer -->", re.S)


def legacy_course_half(text: str) -> str:
    """An AGENTS.md without the course marker, as the course half. Dropped, since
    the copy above it now carries them: the generated frontmatter, the old "see
    canvas-toolbox/AGENTS.md" section, the toolkit-owned grading pointer (between
    its markers), and any old starter block that still matches what setup wrote,
    exactly. Everything else, edited blocks included, is kept as written."""
    text = _LEGACY_FRONTMATTER.sub("", text, count=1)
    text = _LEGACY_POINTER.sub("", text, count=1)
    text = _GRADING_POINTER.sub("", text, count=1)
    parts = text.split("\n---\n")
    kept = [p for p in parts if p.strip("\n") not in LEGACY_NESTED_BLOCKS and p.strip()]
    return re.sub(r"\n{3,}", "\n\n", "\n---\n".join(kept)).strip("\n") + "\n"


def _join(toolkit_half: str, course_half: str) -> str:
    return f"{toolkit_half.rstrip()}\n\n{COURSE_MARKER}\n\n{course_half.strip(chr(10))}\n\n{COURSE_END}\n"


def _course_half_of(text: str) -> str:
    _, course = split_merged(text)
    course = course or ""
    end = course.rfind(COURSE_END)
    return course[:end] if end != -1 else course


def ensure_nested_agents_md(course_root: Path, toolkit_dir: Path, version: str,
                            apply: bool) -> str:
    """Write or refresh the course folder's AGENTS.md. Returns one of
    fresh / refreshed / upgraded / up-to-date (with a would- prefix in a dry run),
    or skip-no-toolkit-agents-md.
    `upgraded` backs the old file up to AGENTS.before-nested-copy.md first."""
    if not (toolkit_dir / "AGENTS.md").is_file():
        return "skip-no-toolkit-agents-md"
    source = (toolkit_dir / "AGENTS.md").read_text(encoding="utf-8")
    copy = nested_copy(source, version, toolkit_dir.name)
    target = course_root / "AGENTS.md"
    if not target.is_file():
        status, new = "fresh", _join(copy, default_course_content(flat=False))
    else:
        old = target.read_text(encoding="utf-8")
        if COURSE_MARKER in old:
            toolkit_half, _ = split_merged(old)
            if toolkit_half.rstrip() == copy.rstrip():
                return "up-to-date"
            status, new = "refreshed", _join(copy, _course_half_of(old))
        else:
            status, new = "upgraded", _join(copy, legacy_course_half(old))
    if not apply:
        return f"would-{status}"
    if status == "upgraded":
        # Backup first: a crash between the two writes must never lose the course's only copy.
        (course_root / BACKUP_NAME).write_text(target.read_text(encoding="utf-8"), encoding="utf-8")
    target.write_text(new, encoding="utf-8")
    return status


def ensure_venv_link(course_root: Path, toolkit_dir: Path, apply: bool) -> str:
    """Point `<course>/.venv` at the toolkit's environment. Returns one of
    linked / present / skip-course-project / skip-exists / skip-no-toolkit-venv /
    failed (would-link in a dry run). Never replaces anything already there."""
    link, target = course_root / ".venv", toolkit_dir / ".venv"
    if (course_root / "pyproject.toml").is_file():
        return "skip-course-project"  # uv uses the course's own project there
    if link.is_symlink() or link.exists():
        try:
            same = link.resolve() == target.resolve()
        except OSError:
            same = False
        return "present" if same else "skip-exists"
    if not target.is_dir():
        return "skip-no-toolkit-venv"
    if not apply:
        return "would-link"
    try:
        if os.name == "nt":
            # A junction needs no admin rights or Developer Mode, unlike a symlink.
            r = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)],
                               capture_output=True, text=True)
            if r.returncode:
                return "failed"
        else:
            link.symlink_to(os.path.relpath(target, course_root), target_is_directory=True)
    except OSError:
        return "failed"
    _ignore_line(course_root, ".venv")
    return "linked"


def _ignore_line(course_root: Path, line: str) -> None:
    gi = course_root / ".gitignore"
    text = gi.read_text(encoding="utf-8") if gi.is_file() else ""
    if line not in text.split():
        gi.write_text(text + ("" if not text or text.endswith("\n") else "\n") + line + "\n",
                      encoding="utf-8")


STATUS_WORDS = {
    "fresh": "written: the toolkit's rules, then a starter course section",
    "refreshed": "the toolkit's rules refreshed; the course section kept as it was",
    "upgraded": f"now holds the toolkit's rules above the course's own text (old file kept as {BACKUP_NAME})",
    "up-to-date": "up to date",
    "skip-no-toolkit-agents-md": "left alone: the toolkit folder has no AGENTS.md to copy",
}


def describe(status: str) -> str:
    would = status.startswith("would-")
    words = STATUS_WORDS.get(status.removeprefix("would-"), status)
    return f"would be {words}" if would and status != "would-up-to-date" else words

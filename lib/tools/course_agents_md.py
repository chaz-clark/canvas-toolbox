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

import json
import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _legacy_course_blocks import LEGACY_NESTED_BLOCKS  # noqa: E402
from merge_cleanup import (  # noqa: E402
    CODEX_BUDGET_BYTES, COURSE_END, COURSE_MARKER, course_constitution, default_course_content,
)

COPY_STAMP = ("<!-- canvas-toolbox:copy v{version} (updates rewrite everything above the "
              "course's own section; edit that section) -->")
_STAMP = re.compile(r"<!-- canvas-toolbox:copy v(\S+) ")
# The starter folder's own text (starter/, #1111): setup replaces it, and keeps what follows.
_STARTER = re.compile(r"<!-- canvas-toolbox:starter .*?<!-- canvas-toolbox:starter-end -->\s*", re.S)
_STARTER_FILE = Path("starter") / "my-canvas-course" / "AGENTS.md"
BACKUP_NAME = "AGENTS.before-nested-copy.md"
REFRESH_BACKUP_NAME = "AGENTS.before-update.md"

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


def has_own_project(course_root: Path) -> bool:
    """A course folder with its own pyproject.toml: a bare `uv run` there uses the
    course's environment, not the toolkit's (#719)."""
    return (course_root / "pyproject.toml").is_file()


def project_form(text: str, toolkit_subdir: str = "canvas-toolbox") -> str:
    """Tool commands in the `uv run --project <subfolder>` form, for a course folder
    with its own pyproject.toml (#719). Elsewhere the short form stays: it's the
    one remembered allow rules match."""
    return text.replace(f"uv run python {toolkit_subdir}/lib/tools/",
                        f"uv run --project {toolkit_subdir} python {toolkit_subdir}/lib/tools/")


def nested_copy(source_text: str, version: str, toolkit_subdir: str = "canvas-toolbox",
                own_project: bool = False) -> str:
    """The toolkit half of a nested course folder's AGENTS.md. Pure."""
    body = nested_paths(course_constitution(source_text), toolkit_subdir)
    body = (project_form(body, toolkit_subdir) if own_project else body).rstrip()
    return f"{body}\n\n{COPY_STAMP.format(version=version)}\n"


_LEGACY_FRONTMATTER = re.compile(r"\A---\nname: [^\n]*-context\ndescription: [^\n]*\n---\n+")
# The old pointer section exactly as setup wrote it: an added bullet stops the match.
_LEGACY_POINTER = re.compile(
    r"## Toolkit Documentation\n\nSee \[canvas-toolbox/AGENTS\.md\]\(canvas-toolbox/AGENTS\.md\) for:\n"
    r"- Available tools and CLI commands\n- Agent knowledge and workflows\n- Canvas API patterns\n"
    r"\n(?:---\n\n)?")
_DROPPED = "\x00dropped\x00"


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
    text = _GRADING_POINTER.sub(_DROPPED, text, count=1)
    parts = text.split("\n---\n")
    kept = [p for p in parts
            if p.strip("\n") not in LEGACY_NESTED_BLOCKS and p.strip() != _DROPPED]
    return "\n---\n".join(kept).replace(_DROPPED, "").strip("\n") + "\n"


def _join(toolkit_half: str, course_half: str) -> str:
    return f"{toolkit_half.rstrip()}\n\n{COURSE_MARKER}\n\n{course_half.strip(chr(10))}\n\n{COURSE_END}\n"


def _split(text: str) -> tuple[str, str]:
    """(toolkit half, course half) of a file with the course marker. The course
    half is everything after the marker, minus the last end marker only: text an
    agent appended after the end marker, or a quoted marker, is kept."""
    i = text.index(COURSE_MARKER)
    after = text[i + len(COURSE_MARKER):]
    j = after.rfind(COURSE_END)
    if j != -1:
        after = after[:j] + after[j + len(COURSE_END):]
    return text[:i], after


def _git_show(toolkit_dir: Path, ref: str) -> str | None:
    r = subprocess.run(["git", "-C", str(toolkit_dir), "show", ref], capture_output=True)
    if r.returncode:
        return None
    try:
        return r.stdout.decode("utf-8")
    except UnicodeDecodeError:
        return None


def _rules_at_version(version: str, toolkit_dir: Path) -> list[str]:
    """Every AGENTS.md the toolkit had while its version was `version`: the tag's,
    then each later change made before the version moved on. A docs-only change to
    the rules ships without a version bump (#849), so a course copy stamped `version`
    may hold any of them."""
    tag = f"v{version}"
    first = _git_show(toolkit_dir, f"{tag}:AGENTS.md")
    if first is None:
        return []
    texts = [first]
    r = subprocess.run(["git", "-C", str(toolkit_dir), "log", "--reverse", "--format=%H",
                        f"{tag}..HEAD", "--", "AGENTS.md", "pyproject.toml"],
                       capture_output=True, text=True)
    for sha in (r.stdout.split() if not r.returncode else []):
        project = _git_show(toolkit_dir, f"{sha}:pyproject.toml") or ""
        if f'version = "{version}"' not in project:
            break  # the version moved on: later rules carry a later stamp
        text = _git_show(toolkit_dir, f"{sha}:AGENTS.md")
        if text is not None and text not in texts:
            texts.append(text)
    return texts


def _copy_unedited(toolkit_half: str, toolkit_dir: Path) -> bool:
    """True only when the part above the course marker is exactly a copy its
    stamp's toolkit version wrote (that version's AGENTS.md, read from the clone's
    history). Anything else, including "can't tell", means it may hold someone's edits."""
    m = _STAMP.search(toolkit_half)
    if not m:
        return False
    olds = []
    for source in _rules_at_version(m.group(1), toolkit_dir):
        try:  # either command form: the course may have added or dropped its own project (#719)
            olds += [nested_copy(source, m.group(1), toolkit_dir.name, own) for own in (False, True)]
        except ValueError:
            continue
    return toolkit_half.rstrip() in (old.rstrip() for old in olds)


def _free_name(course_root: Path, name: str) -> Path:
    """A backup path that never overwrites an earlier backup."""
    path, n = course_root / name, 1
    while path.exists():
        path = course_root / name.replace(".md", f".{n}.md")
        n += 1
    return path


def _without_starter(text: str, toolkit_dir: Path) -> tuple[str, bool]:
    """The file without the starter folder's text, and whether that text had been edited:
    then the caller backs the file up, so nothing the instructor wrote in it is lost."""
    if "<!-- canvas-toolbox:starter " not in text:
        return text, False
    shipped = toolkit_dir / _STARTER_FILE
    starter = shipped.read_text(encoding="utf-8") if shipped.is_file() else ""
    if m := _STARTER.search(text):
        return _STARTER.sub("", text), m.group(0).strip() != starter.strip()
    known = {line.strip() for line in starter.splitlines()}  # its end line was deleted
    return "\n".join(line for line in text.splitlines() if line.strip() not in known), True


def ensure_nested_agents_md(course_root: Path, toolkit_dir: Path, version: str,
                            apply: bool) -> str:
    """Write or refresh the course folder's AGENTS.md. Returns one of
    fresh / refreshed / upgraded / up-to-date (with a would- prefix in a dry run),
    or skip-no-toolkit-agents-md.
    `upgraded` backs the old file up to AGENTS.before-nested-copy.md first."""
    if not (toolkit_dir / "AGENTS.md").is_file():
        return "skip-no-toolkit-agents-md"
    source = (toolkit_dir / "AGENTS.md").read_text(encoding="utf-8")
    try:
        own_project = has_own_project(course_root)
        copy = nested_copy(source, version, toolkit_dir.name, own_project)
    except ValueError:  # an unmatched toolkit-only marker: leave the course's file alone
        return "skip-bad-markers"
    target = course_root / "AGENTS.md"
    backup = None
    old, edited = (_without_starter(target.read_text(encoding="utf-8"), toolkit_dir)
                   if target.is_file() else ("", False))
    if not target.is_file() or (not old.strip() and target.stat().st_size):
        backup = BACKUP_NAME if edited else None
        status, new = "fresh", _join(copy, default_course_content(flat=False,
                                                                  own_project=own_project))
    else:
        if COURSE_MARKER in old:
            toolkit_half, course_half = _split(old)
            if toolkit_half.rstrip() == copy.rstrip():
                return "up-to-date"
            status, new = "refreshed", _join(copy, course_half)
            if not _copy_unedited(toolkit_half, toolkit_dir):
                backup = REFRESH_BACKUP_NAME
        else:
            status, new, backup = "upgraded", _join(copy, legacy_course_half(old)), BACKUP_NAME
    if not apply:
        return f"would-{status}"
    if backup:
        # Backup first: a crash between the two writes must never lose the course's text.
        _free_name(course_root, backup).write_text(target.read_text(encoding="utf-8"),
                                                    encoding="utf-8")
        status += "-backed-up"
    target.write_text(new, encoding="utf-8")
    return status


# #847: Codex reads only the first 32 KiB of AGENTS.md by default and cuts the rest,
# which is the course's own section. A folder Codex trusts can raise that in its own
# .codex/config.toml (checked with a real Codex run, codex-cli 0.175.0).
CODEX_CONFIG = Path(".codex") / "config.toml"
CODEX_DOC_LIMIT = 96 * 1024
_DOC_KEY_NAME = "project_doc_max_bytes"
_BOM = b"\xef\xbb\xbf"


def _parse_toml(text: str) -> dict | None:
    """The settings as a dict, or None when they can't be read. Without tomllib
    (Python before 3.11, #560) nothing can be read for sure, so None."""
    try:
        import tomllib
    except ImportError:
        return None
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return None


def _codex_config(course_root: Path) -> tuple[bytes, str] | None:
    """The settings file's BOM (or b"") and its text without it; None when it's
    missing or can't be read."""
    try:
        raw = (course_root / CODEX_CONFIG).read_bytes()
        bom = _BOM if raw.startswith(_BOM) else b""
        return bom, raw[len(bom):].decode("utf-8")
    except (OSError, ValueError):
        return None


def codex_doc_limit(course_root: Path) -> int:
    """How much of AGENTS.md Codex reads in this course folder (when it trusts it)."""
    read = _codex_config(course_root)
    data = _parse_toml(read[1]) if read else None
    value = (data or {}).get(_DOC_KEY_NAME)
    return value if isinstance(value, int) and value > 0 else CODEX_BUDGET_BYTES


def _ensure_codex_setting(course_root: Path, apply: bool, key: str, value: int | str,
                          why: str) -> str:
    """Add `key = value` at the top of the folder's .codex/config.toml when the course
    uses Codex. The rest of the file is kept byte for byte (its BOM and line endings
    too), and a value already there is kept. A file that can't be read for sure is left
    alone, and the result is checked before it's written, so Codex never gets a file it
    can't read. Returns not used / present / added / would be added / unreadable."""
    from allow_learning import uses_codex
    if not uses_codex(course_root):
        return "not used"
    path = course_root / CODEX_CONFIG
    bom, text = b"", ""
    if path.exists():
        read = _codex_config(course_root)
        data = _parse_toml(read[1]) if read else None
        if read is None or data is None:
            return "unreadable"
        if key in data:
            return "present"
        bom, text = read
    nl = "\r\n" if "\r\n" in text else "\n"
    head = f"# canvas-toolbox: {why}{nl}{key} = {json.dumps(value)}{nl}"
    new = head + (nl + text if text else "")
    # Never write what Codex might not read. (Without tomllib only a missing file gets
    # here, and the new one is just the header.)
    if text and _parse_toml(new) != {**(_parse_toml(text) or {}), key: value}:
        return "unreadable"
    if not apply:
        return "would be added"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(bom + new.encode("utf-8"))
    return "added"


def ensure_codex_doc_limit(course_root: Path, apply: bool) -> str:
    """Let Codex read the whole AGENTS.md when the course uses Codex (#847)."""
    return _ensure_codex_setting(
        course_root, apply, _DOC_KEY_NAME, CODEX_DOC_LIMIT,
        "Codex reads the whole AGENTS.md, the course's own section included (#847).")


_REVIEWER_KEY = "approvals_reviewer"


def ensure_codex_reviewer(course_root: Path, apply: bool) -> str:
    """Send this folder's approval requests to the person, not Codex's AI reviewer
    (#1049). A different value already there is kept and returned as "someone else":
    automatic_codex.py then refuses changes to Canvas."""
    status = _ensure_codex_setting(
        course_root, apply, _REVIEWER_KEY, "user",
        "approval requests go to the instructor, not to Codex's AI reviewer (#1049).")
    if status == "present":
        read = _codex_config(course_root)
        if (_parse_toml(read[1]) or {} if read else {}).get(_REVIEWER_KEY) != "user":
            return "someone else"
    return status


def describe_codex_reviewer(status: str) -> str:
    if status == "not used":
        return ""
    if status == "someone else":
        return ("Codex: this course folder's settings send approval requests to someone other "
                "than the instructor, so the toolkit will refuse changes to Canvas in Codex "
                f"(.codex/config.toml, {_REVIEWER_KEY})")
    if status == "unreadable":
        return ("Codex: couldn't make sure approval requests go to the instructor; its settings "
                "file couldn't be read for sure, so it was left alone (.codex/config.toml)")
    state = "set" if status == "present" else status
    return (f"Codex: approval requests go to the instructor ({state}) once Codex trusts this "
            "course folder, after Codex restarts.")


def describe_codex_doc_limit(status: str) -> str:
    if status == "not used":
        return ""
    if status == "unreadable":
        return ("Codex: may still cut the end of AGENTS.md; its settings file couldn't be "
                "read for sure, so it was left alone (.codex/config.toml)")
    line = "Codex: reads the whole AGENTS.md"
    state = "set" if status == "present" else status
    return f"{line} ({state}) once Codex trusts this course folder, after Codex restarts."


def size_warning(course_root: Path, limit: int | None = None) -> str | None:
    """A plain warning when the course folder's AGENTS.md is longer than Codex reads
    there (Codex cuts the end, which is the course's own section). `limit`: the one
    a dry run would set, so a preview doesn't warn about what the update fixes."""
    path = course_root / "AGENTS.md"
    n = len(path.read_bytes()) if path.is_file() else 0
    limit = limit or codex_doc_limit(course_root)
    if n <= limit:
        return None
    return (f"  ⚠ AGENTS.md is {n:,} bytes; Codex reads only the first {limit:,}, "
            "so it would miss the end of the course's own section. Shorten that section.")


def ensure_venv_link(course_root: Path, toolkit_dir: Path, apply: bool) -> str:
    """Point `<course>/.venv` at the toolkit's environment. Returns one of
    linked / present / skip-course-project / skip-exists / skip-no-toolkit-venv /
    failed (would-link in a dry run). Never replaces anything already there."""
    link, target = course_root / ".venv", toolkit_dir / ".venv"
    if has_own_project(course_root):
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
            # Output left as bytes: cmd writes in the console code page, and a
            # non-ASCII user name must not crash setup here.
            r = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)],
                               capture_output=True)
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
    "fresh": "written: the toolkit's rules, then a starter for the course's own section",
    "refreshed": "the toolkit's rules refreshed; the course's own section kept",
    "refreshed-backed-up": ("the toolkit's rules refreshed; the course's own section kept. The part "
                            f"above it had changed, so the old file is kept as {REFRESH_BACKUP_NAME}"),
    "upgraded": "now holds the toolkit's rules above the course's own text",
    "upgraded-backed-up": ("now holds the toolkit's rules above the course's own text "
                           f"(old file kept as {BACKUP_NAME})"),
    "up-to-date": "up to date",
    "skip-no-toolkit-agents-md": "left alone: the toolkit folder has no AGENTS.md to copy",
    "skip-bad-markers": ("left alone: the toolkit's AGENTS.md has an unmatched toolkit-only "
                         "marker. AGENT: report this as a toolkit bug"),
}

VENV_WORDS = {
    "linked": "linked, so the toolkit's tools run from this folder",
    "present": "already linked",
    "skip-course-project": ("this folder has its own pyproject.toml, so a bare `uv run` uses the "
                            "course's environment and the toolkit's tools fail there. Run them "
                            "with `uv run --project canvas-toolbox python "
                            "canvas-toolbox/lib/tools/<tool>.py`; the rules in AGENTS.md say so"),
    "skip-exists": "this folder already has its own .venv, left alone",
    "skip-no-toolkit-venv": "the toolkit's environment isn't installed yet (step 4 makes it)",
    "failed": "couldn't make the link; tools may not run from this folder until it's made",
    "would-link": "would link it to the toolkit's environment",
}


def describe(status: str) -> str:
    if status.startswith("would-"):
        base = status.removeprefix("would-")
        return "up to date" if base == "up-to-date" else f"would be {STATUS_WORDS.get(base, base)}"
    return STATUS_WORDS.get(status, status)


def describe_venv(status: str) -> str:
    return VENV_WORDS.get(status, status)

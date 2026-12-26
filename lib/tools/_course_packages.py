"""The course folder's Python packages older than the toolkit's (#858).

A course folder with its own `pyproject.toml` keeps its own `uv.lock`, separate
from the toolkit's. A toolkit update brings the toolkit's lock forward, but never
the course's, so a folder that only ever gets toolkit updates can keep old
packages with known security problems (one real folder: 48 open alerts, 6 critical,
from pillow, certifi and soupsieve). The update compares the two locks and, for
each Python package both use where the course's version is older, says so. On the
instructor's yes (`--catch-up-packages --apply`) it runs `uv lock --upgrade-package`
for just those packages, in the course folder.

Only packages the toolkit also uses are compared: those are the ones the toolkit
vouches for. A course's own pins on anything else are its business.

Versions are compared by their release numbers (12.3.0 < 12.4.0 < 13.0). A version
with an epoch (`1!2.0`), or a toolkit version that is a pre-release, post-release or
dev release, isn't compared: `uv lock` won't move a course to a pre-release, and the
standard library has no full version parser.

Nothing here prints a path or uv's own words: a path can hold the computer's login
name, and the instructor hears about the course, not the tools (#460).

Standard library only: cb_update must run under any Python (#560). Never raises:
an unreadable lock compares as nothing older.
"""
from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

LOCK = "uv.lock"
FLAG = "--catch-up-packages"
ASK = ("    ↳ Not now, and never together with another question: once what they asked for is done, ask the instructor, in plain "
       "words, whether to bring these up to the toolkit's versions (older ones can miss security fixes). On a yes, run this "
       f"again with {FLAG} --apply.")

_SHOWN = 6  # packages named in the update's line; the rest are counted
_BLOCK = re.compile(r"^\[\[package\]\]\s*$", re.M)
_FIELD = re.compile(r'^(name|version)\s*=\s*"([^"]*)"\s*$', re.M)
_LOCAL = re.compile(r"^source\s*=\s*\{[^}]*\b(virtual|editable|directory|path)\s*=", re.M)
_RELEASE = re.compile(r"^\s*v?(\d+(?:\.\d+)*)")
_FINAL = re.compile(r"^\s*v?\d+(?:\.\d+)*(?:\+[A-Za-z0-9.]+)?\s*$")  # 1.2.3, 2.0+cpu


def _key(version: str) -> tuple[int, ...] | None:
    """The release numbers of a version (12.3.0 → (12, 3, 0)), padded so 1.2 == 1.2.0.

    None for a version with an epoch (1!2.0), which this can't order."""
    if "!" in (version or ""):
        return None
    m = _RELEASE.match(version or "")
    if not m:
        return None
    parts = [int(p) for p in m.group(1).split(".")]
    while len(parts) > 1 and parts[-1] == 0:
        parts.pop()
    return tuple(parts)


def lock_versions(lock: Path) -> dict[str, str]:
    """{package name: newest version} from a uv.lock, leaving out local projects."""
    try:
        text = lock.read_text(encoding="utf-8")
    except (OSError, ValueError):
        return {}
    out: dict[str, str] = {}
    for block in _BLOCK.split(text)[1:]:
        block = block.split("\n[", 1)[0]  # the package's own fields, not its tables
        if _LOCAL.search(block):
            continue
        fields = dict(_FIELD.findall(block))
        name = re.sub(r"[-_.]+", "-", fields.get("name", "")).lower()
        version = fields.get("version", "")
        if not name or _key(version) is None:
            continue
        if name not in out or _key(version) > _key(out[name]):  # type: ignore[operator]
            out[name] = version
    return out


def own_lock(course_root: Path, toolkit_dir: Path) -> bool:
    """Whether the course folder has its own project (a pyproject.toml) and its own
    uv.lock, apart from the toolkit's. A uv.lock alone isn't one: `uv lock` there would
    look upward and change some other folder's project."""
    course_lock, toolkit_lock = course_root / LOCK, toolkit_dir / LOCK
    try:
        return ((course_root / "pyproject.toml").is_file() and course_lock.is_file()
                and course_lock.resolve() != toolkit_lock.resolve())
    except OSError:
        return False


def older(course_root: Path, toolkit_dir: Path) -> list[tuple[str, str, str]]:
    """[(package, course's version, toolkit's version)] where the course's is older.

    Empty when the course folder has no project and lock of its own."""
    if not own_lock(course_root, toolkit_dir):
        return []
    mine = lock_versions(course_root / LOCK)
    theirs = lock_versions(toolkit_dir / LOCK)
    rows = []
    for name in sorted(mine.keys() & theirs.keys()):
        if not _FINAL.match(theirs[name]):
            continue  # a toolkit pre-release: uv won't move the course to it
        a, b = _key(mine[name]), _key(theirs[name])
        if a is not None and b is not None and a < b:
            rows.append((name, mine[name], theirs[name]))
    return rows


def describe(rows: list[tuple[str, str, str]]) -> str:
    """One plain line for the update output."""
    if not rows:
        return "the course folder's Python packages: none older than the toolkit's"
    listed = ", ".join(f"{n} {a} (toolkit has {b})" for n, a, b in rows[:_SHOWN])
    if len(rows) > _SHOWN:
        listed += f", and {len(rows) - _SHOWN} more"
    return (f"the course folder's Python packages: {len(rows)} older than the "
            f"toolkit's: {listed}")


def catch_up(course_root: Path, toolkit_dir: Path, apply: bool) -> str:
    """Run `uv lock --upgrade-package` for each older package, in the course folder.

    Changes only the course folder's uv.lock; its packages are installed on the
    next `uv run`. Returns one plain line, with no path and none of uv's words."""
    head = "the course folder's Python packages: "
    rows = older(course_root, toolkit_dir)
    if not rows:
        return head + "none older than the toolkit's, so nothing to bring up to date"
    names = [n for n, _, _ in rows]
    if not apply:
        return head + f"would try to bring {', '.join(names)} up to the toolkit's versions"
    uv = shutil.which("uv")
    if not uv:
        return head + "not brought up to date, because the uv command wasn't found"
    cmd = [uv, "lock"]
    for n in names:
        cmd += ["--upgrade-package", n]
    try:
        r = subprocess.run(cmd, cwd=course_root, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=300)
    except (OSError, subprocess.SubprocessError, ValueError):
        return head + "not brought up to date, because uv didn't run"
    if r.returncode != 0:
        return head + ("not brought up to date: uv couldn't work out new versions for "
                       "the course folder (its own settings may need a look)")
    kept = [n for n, _, _ in older(course_root, toolkit_dir)]
    done = [n for n in names if n not in kept]
    line = head + "brought " + (", ".join(done) or "none") + " up to the toolkit's versions"
    if kept:
        line += (f"; {', '.join(kept)} couldn't be moved forward (something in the "
                 "course folder's own settings keeps them where they are)")
    return line

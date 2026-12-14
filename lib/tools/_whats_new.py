"""What's new since a course folder's last toolkit update (#845, spec #844).

`docs/WHATS_NEW.md` in the toolkit holds one `## X.Y.Z` entry per version, written
for instructors. After a toolkit update, both layouts print the entries newer than
the version the folder last had, up to the one it has now, and the AI passes them on
in plain words.

The last version: `.git/canvas-toolbox-whats-new`, which `mark_shown` writes after
each list; before a folder's first list, the update ping's marker
(`.git/canvas-toolbox-version`, `_update_ping.py`), read before the ping step rewrites
it; then a nested folder's AGENTS.md copy stamp, read before the refresh rewrites it.
The ping's marker alone isn't enough: a failed ping leaves it behind, to retry, and the
list would repeat. When none is known, only the newest entry is printed.

A flat folder runs its own old copy of the tools during the toolkit update that brings
this in, so its first list comes with the toolkit update after that.

Standard library only: cb_update must run under any Python (#560). Never raises:
a missing or unreadable file prints nothing rather than breaking an update.
"""
from __future__ import annotations

import re
from pathlib import Path

FILE = Path("docs") / "WHATS_NEW.md"
MARKER_NAME = "canvas-toolbox-version"  # the one _update_ping keeps
SHOWN_NAME = "canvas-toolbox-whats-new"  # the version whose list was last printed
_HEAD = re.compile(r"^##\s+(\d+)\.(\d+)\.(\d+)\s*$", re.M)
_STAMP = re.compile(r"<!-- canvas-toolbox:copy v(\d+\.\d+\.\d+) ")
# "Plus 2 fixes." / "Plus 1 behind-the-scenes change.": counted, not listed.
_COUNTED = re.compile(r"^- Plus (\d+) (?:fix|fixes|behind-the-scenes changes?)\.$")


def _v(text: str) -> tuple[int, ...] | None:
    m = re.fullmatch(r"\s*(\d+)\.(\d+)\.(\d+)\s*", text or "")
    return tuple(int(g) for g in m.groups()) if m else None


def entries(text: str) -> list[tuple[tuple[int, ...], str]]:
    """Each `## X.Y.Z` entry as (version, its body), in file order."""
    heads = list(_HEAD.finditer(text))
    out = []
    for i, m in enumerate(heads):
        end = heads[i + 1].start() if i + 1 < len(heads) else len(text)
        out.append((tuple(int(g) for g in m.groups()), text[m.end():end].strip()))
    return out


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, ValueError):  # missing, unreadable, not UTF-8
        return ""


def last_seen(course_root: Path, use_stamp: bool = False) -> str:
    """The toolkit version this course folder last had, or "" if unknown. With
    use_stamp (a nested folder), fall back on its AGENTS.md copy stamp."""
    for name in (SHOWN_NAME, MARKER_NAME):
        seen = _read(Path(course_root) / ".git" / name).strip()
        if _v(seen):
            return seen
    m = _STAMP.search(_read(Path(course_root) / "AGENTS.md")) if use_stamp else None
    return m.group(1) if m else ""


def mark_shown(course_root: Path, version: str) -> None:
    """Record that this folder has heard what's new up to `version`. Needs `.git`;
    never raises."""
    git_dir = Path(course_root) / ".git"
    if _v(version) and git_dir.is_dir():
        try:
            (git_dir / SHOWN_NAME).write_text(version, encoding="utf-8")
        except OSError:
            pass


def lines(toolkit_root: Path, last: str, current: str) -> list[str]:
    """What's new between `last` (exclusive) and `current` (inclusive), ready to
    print; [] when nothing changed or nothing can be read."""
    now = _v(current)
    if not now or _v(last) == now:
        return []
    text = _read(Path(toolkit_root) / FILE)
    known = [(v, body) for v, body in entries(text) if v <= now]
    before = _v(last)
    if before:
        news = [(v, body) for v, body in known if v > before]
    else:
        news = sorted(known, reverse=True)[:1]
    if not news:
        return []
    head = (f"What's new since v{last} (tell the instructor in plain words):" if before
            else f"What's new in v{current} (tell the instructor in plain words):")
    out, counted = [head], 0
    for v, body in sorted(news, reverse=True):
        shown = []
        for ln in (ln.strip() for ln in body.splitlines() if ln.strip()):
            m = _COUNTED.match(ln)
            if m:
                counted += int(m.group(1))
            else:
                shown.append(ln)
        if shown:
            out.append(f"  v{'.'.join(map(str, v))}")
            out += [f"    {ln}" for ln in shown]
    if counted:
        out.append(f"  Plus {counted} smaller {'fix or change' if counted == 1 else 'fixes and changes'}.")
    return out

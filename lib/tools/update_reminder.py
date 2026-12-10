#!/usr/bin/env python3
"""Remind the instructor to update Canvas when course changes are waiting (#805, spec #804).

A handful of local edits can sit in the course folder, forgotten, while students see the
old version in Canvas. At a natural break in the work (a card's work done, a step of the
plan finished, a module's edits done) and at the start of a session, the AI runs
`--check`. If changes are waiting that haven't been offered yet, it prints the question
to ask, naming the items in course words and the course they go to; otherwise nothing.

What is waiting comes from the course sync tool's status check (canvas_sync's
pending_changes, read-only helpers only: the hashes recorded at the last update or refresh, no Canvas call), so
the instructor's own hand edits count too.

  --check           print the question to ask, or nothing
  --session-start   the same at the start of a session, when changes still waiting
                    from an earlier one are asked about again, even after "not yet"
  --not-yet         the instructor said not yet: stay quiet until more changes arrive
  --off/--on  "stop reminding me" for this course, and turning it back on

A reminder, not a gate: a yes runs the update the usual way, with its usual prompt.
State lives in .canvas/update_reminder.json (the course folder's local sync state,
never committed).

Usage (from the course folder):
  uv run python lib/tools/update_reminder.py --check
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from __toolbox_version__ import __version__
from canvas_sync import COURSE_DIR, INDEX_PATH, _file_hash, pending_changes

STATE = Path(".canvas/update_reminder.json")
_NAMED = 5  # items named in the question; the rest are counted
_KIND = {"Page": "page", "Assignment": "assignment", "Discussion": "discussion",
         "Quiz": "quiz", "NewQuiz": "quiz", "File": "file"}
_SPECIAL = {"Homepage": "the course home page", "Syllabus": "the syllabus",
            "Course": "the course's dates and late policy"}


def _state() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save(state: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, indent=2), encoding="utf-8")


def _fingerprint(path: str) -> str:
    try:
        return _file_hash(Path(path))
    except OSError:
        return ""


def waiting() -> list[tuple[str, str, str]]:
    """(file, its current fingerprint, how to name it) for each change waiting."""
    if not INDEX_PATH.exists():
        return []
    pending = pending_changes()
    items = []
    for label, fp in pending["special"]:
        items.append((fp, _fingerprint(fp), _SPECIAL.get(label, f"the {label.lower()}")))
    for fp, meta in pending["changed"]:
        kind = _KIND.get(meta.get("type", ""), "item")
        title = meta.get("title") or Path(fp).stem
        items.append((fp, _fingerprint(fp), f'the {kind} "{title}"'))
    return items


def _course_name() -> str:
    try:
        name = json.loads((COURSE_DIR / "_course.json").read_text(encoding="utf-8"))
        return name.get("name") or "this course"
    except (OSError, ValueError, AttributeError):
        return "this course"


def _list(names: list[str]) -> str:
    shown = names[:_NAMED]
    rest = len(names) - len(shown)
    if rest:
        return ", ".join(shown) + f" and {rest} more"
    return shown[0] if len(shown) == 1 else ", ".join(shown[:-1]) + " and " + shown[-1]


def question(session_start: bool = False) -> str | None:
    """The question to ask the instructor, or None: nothing waiting, turned off for this
    course, or every waiting change already offered (a new session asks again)."""
    state = _state()
    if state.get("off"):
        return None
    items = waiting()
    offered = {} if session_start else state.get("offered", {})
    if not items or all(offered.get(fp) == h for fp, h, _ in items):
        return None
    listed = _list([name for _, _, name in items])
    ask = (f"{listed[0].upper()}{listed[1:]} changed here but "
           f"{'isn' if len(items) == 1 else 'aren'}'t in Canvas yet. "
           f"Update Canvas ({_course_name()}) with "
           f"{'it' if len(items) == 1 else 'them'}?")
    return ("Course changes are waiting for Canvas. At a natural break in the work, ask the "
            f"instructor:\n  {ask}\n"
            'On a yes, update Canvas the usual way. On "not yet", run update_reminder.py '
            '--not-yet (it stays quiet until more changes arrive). On "stop reminding me", '
            "run update_reminder.py --off (this course only).")


def not_yet() -> None:
    state = _state()
    state["offered"] = {fp: h for fp, h, _ in waiting()}
    _save(state)


def set_off(off: bool) -> None:
    state = _state()
    state["off"] = off
    _save(state)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Remind the instructor to update Canvas when "
                                             "course changes are waiting.", allow_abbrev=False)
    ap.add_argument("--version", action="version", version=f"canvas-toolbox {__version__}")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="print the question to ask, or nothing")
    mode.add_argument("--session-start", action="store_true",
                      help="the same at the start of a session, even after an earlier not yet")
    mode.add_argument("--not-yet", action="store_true", help="quiet until more changes arrive")
    mode.add_argument("--off", action="store_true", help="stop reminding for this course")
    mode.add_argument("--on", action="store_true", help="remind again for this course")
    args = ap.parse_args(argv)
    if args.check or args.session_start:
        if q := question(session_start=args.session_start):
            print(q)
    elif args.not_yet:
        not_yet()
        print("Noted: I won't ask again until more course changes are waiting.")
    else:
        set_off(args.off)
        print("Update reminders are off for this course." if args.off
              else "Update reminders are on for this course.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

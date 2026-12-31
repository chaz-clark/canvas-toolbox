#!/usr/bin/env python3
"""Remind the instructor to update Canvas when course changes are waiting (#805, spec #804).

A handful of local edits can sit in the course folder, forgotten, while students see the
old version in Canvas. At a natural break in the work (a card's work done, a step of the
plan finished, a module's edits done) and at the start of a session, the AI runs
`--check`. If changes are waiting that haven't been offered yet, it prints the question
to ask, naming the items in course words and the course they go to; otherwise nothing.

What is waiting comes from the course sync tool's status check (_sync_state.
pending_changes, which canvas_sync's status uses too: the hashes recorded at the last update or refresh, no Canvas call), so
the instructor's own hand edits count too.

  --check           print the question to ask, or nothing
  --session-start   the same at the start of a session, when changes still waiting
                    from an earlier one are asked about again, even after "not yet".
                    In Codex, it also says when Codex hasn't trusted the course folder,
                    so the folder's Codex settings, ask rules and hooks are off, and
                    when the saved Canvas token expires within a week. While automatic
                    toolkit updates are on, it says how to install a small one that's out.
                    A report the instructor agreed to and that couldn't be sent is sent.
  --asked           the AI asked the instructor in its own words about updating Canvas:
                    the end-of-turn hook won't ask again about the changes waiting now
  --not-yet         the instructor said not yet: stay quiet until more changes arrive
  --off/--on  "stop reminding me" for this course, and turning it back on
  --hook      the end-of-turn hook in Claude Code and Codex (#806): if changes are
              waiting that this session hasn't been reminded of, it sends the AI
              back to ask. Standard library only (it runs on the computer's own
              Python); anything unexpected and it stays silent.

A reminder, not a gate: a yes runs the update the usual way, with its usual prompt.
State lives in .canvas/update_reminder.json (the course folder's local sync state,
never committed).

Usage (from the course folder):
  uv run python lib/tools/update_reminder.py --check
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

import _folders  # #826: the course folder's folders, old names or new
from _sync_state import INDEX_PATH, _file_hash, pending_changes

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
        now = _fingerprint(fp)
        if meta.get("type") == "NewQuiz" and meta.get("settings_path"):  # its content file too
            now += _fingerprint(meta["settings_path"])
        items.append((fp, now, f'the {kind} "{title}"'))
    return items


def _course_name() -> str:
    try:
        # Resolved here, after hook() changes to the course folder (#826 review).
        name = json.loads((_folders.folder("canvas") / "_course.json").read_text(encoding="utf-8"))
        return name.get("name") or "this course"
    except (OSError, ValueError, AttributeError):
        return "this course"


def _list(names: list[str]) -> str:
    shown = names[:_NAMED]
    rest = len(names) - len(shown)
    if rest:
        return ", ".join(shown) + f" and {rest} more"
    return shown[0] if len(shown) == 1 else ", ".join(shown[:-1]) + " and " + shown[-1]


def question(session_start: bool = False, now: bool = False,
             items: list | None = None) -> str | None:
    """The question to ask the instructor, or None: nothing waiting, turned off for this
    course, or every waiting change already offered (a new session asks again).
    now: the end-of-turn hook's wording, ask before ending the turn."""
    state = _state()
    if state.get("off"):
        return None
    items = waiting() if items is None else items
    offered = {} if session_start else state.get("offered", {})
    if not items or all(offered.get(fp) == h for fp, h, _ in items):
        return None
    listed = _list([name for _, _, name in items])
    ask = (f"{listed[0].upper()}{listed[1:]} changed here but "
           f"{'isn' if len(items) == 1 else 'aren'}'t in Canvas yet. "
           f"Update Canvas ({_course_name()}) with "
           f"{'it' if len(items) == 1 else 'them'}?")
    when = ("Ask the instructor now, before ending your turn" if now
            else "At a natural break in the work, ask the instructor")
    twice = (" If you already asked them about updating Canvas with these this turn, "
             "don't ask again: end your turn." if now else "")
    return (f"Course changes are waiting for Canvas. {when}:\n  {ask}\n"
            "Ask it in one plain sentence that a plain yes answers: no list of answers "
            f"to choose from or type back.{twice} On a yes, update Canvas the usual way. "
            "If they'd rather wait, run update_reminder.py --not-yet (it stays quiet until "
            "more changes arrive); if they want no more reminders, run update_reminder.py "
            "--off (this course only).")


# Codex ignores a course folder's own .codex/ settings, ask rules and hooks until it
# trusts the folder, and tells only its own screen. How it decides, from real runs of
# codex-cli 0.179 with a throwaway CODEX_HOME: the folder's own entry in Codex's
# settings wins, trusted or untrusted; without one, the entry for its git repository's
# main folder decides; a trusted parent outside the repository never counts.
_CODEX_UNTRUSTED = (
    "Codex hasn't turned on this course folder's safeguards. Tell the instructor, in "
    "these plain words, before anything else:\n"
    "  Codex isn't using this course folder's safeguards yet, so a change to Canvas may run "
    "without stopping to ask you, and part of the course's rules is cut off. To turn them "
    "on, trust this folder in Codex, then restart Codex.\n"
    "Detail, only if they ask: Codex ignores a folder's own settings, ask rules and hooks "
    "until it trusts the folder. Codex asks whether to trust a folder when it's first "
    "opened there; if they said no then, Codex keeps that answer in its own settings "
    "(~/.codex/config.toml, this folder's trust_level) until it's changed to trusted. "
    "Until it's trusted, describe every change to Canvas in chat and wait for their plain "
    "yes before running it.")


def _repo_main_folder(folder: Path) -> Path | None:
    """The main folder of the git repository `folder` is in (a worktree's main checkout)."""
    for d in (folder, *folder.parents):
        git = d / ".git"
        if git.is_dir():
            return d
        if git.is_file():
            text = git.read_text(encoding="utf-8").strip()
            if not text.startswith("gitdir:"):
                return d
            gitdir = (d / text[len("gitdir:"):].strip()).resolve()
            common = gitdir / "commondir"
            if common.is_file():
                gitdir = (gitdir / common.read_text(encoding="utf-8").strip()).resolve()
            return gitdir.parent if gitdir.name == ".git" else d
    return None


def _codex_trusts(folder: Path, env) -> bool | None:
    """Whether Codex trusts `folder`. No settings file: Codex trusts no folder (False).
    A settings file that exists but can't be read or understood: None (can't tell)."""
    try:
        import tomllib
    except ImportError:
        return None
    home = Path(env["CODEX_HOME"]) if env.get("CODEX_HOME") else Path.home() / ".codex"
    try:
        projects = tomllib.loads((home / "config.toml").read_text(encoding="utf-8")).get(
            "projects", {})
    except FileNotFoundError:
        projects = {}
    except (OSError, ValueError):
        return None
    if not isinstance(projects, dict):
        return None
    levels = {os.path.normcase(k): v.get("trust_level") for k, v in projects.items()
              if isinstance(v, dict)}
    folder = folder.resolve()
    own = levels.get(os.path.normcase(str(folder)))
    if own is not None:
        return own == "trusted"
    repo = _repo_main_folder(folder)
    return repo is not None and levels.get(os.path.normcase(str(repo))) == "trusted"


def codex_trust_note(root: Path, env=os.environ) -> str | None:
    """What to tell the instructor when Codex runs in a course folder with toolkit Codex
    files but hasn't trusted it (no Codex settings file at all counts as not trusted);
    None otherwise, and whenever it can't tell (settings it can't read or understand)."""
    if not env.get("CODEX_THREAD_ID") or not Path(root, ".codex").is_dir():
        return None
    return _CODEX_UNTRUSTED if _codex_trusts(Path(root), env) is False else None


def _course_root(start: str) -> Path | None:
    """The nearest folder at or above `start` holding the course's sync state."""
    here = Path(start).resolve()
    for folder in (here, *here.parents):
        if (folder / INDEX_PATH).is_file():
            return folder
    return None


_HOOK_SESSIONS = 20  # sessions remembered for the hook; older ones are dropped


def hook(payload: dict) -> str | None:
    """The end-of-turn hook's answer: a block decision sending the AI back to ask, or
    None. Never twice for the same changes in one session, never when the AI is
    already continuing because of a hook (Claude Code's and Codex's loop guard)."""
    if payload.get("stop_hook_active"):
        return None
    root = _course_root(payload.get("cwd") or os.getcwd())
    if root is None:
        return None
    os.chdir(root)
    items = waiting()
    q = question(now=True, items=items)
    if q is None:
        return None
    # Re-ask only when a file joins the waiting set: not for re-edits of the same page
    # over several turns, and not right after the AI asked at a natural break (--check).
    session = str(payload.get("session_id") or "")
    files = sorted(fp for fp, _, _ in items)
    state = _state()
    asked = state.get("hook_asked", {})
    known = set(asked.get(session, [])) | set(state.get("asked_files", []))
    if set(files) <= known:
        return None
    asked.pop(session, None)
    asked[session] = files
    state["hook_asked"] = dict(list(asked.items())[-_HOOK_SESSIONS:])
    _save(state)
    return json.dumps({"decision": "block", "reason": q})


def _note_asked() -> None:
    """The AI asked, at a natural break (--check) or in its own words (--asked): the hook
    needn't ask about these files again."""
    state = _state()
    state["asked_files"] = sorted(fp for fp, _, _ in waiting())
    _save(state)


def run_hook() -> int:
    try:
        payload = json.load(sys.stdin)
        if isinstance(payload, dict) and (out := hook(payload)):
            print(out)
    except Exception:  # noqa: BLE001 - a reminder never gets in the way
        pass
    return 0


def not_yet() -> None:
    state = _state()
    state["offered"] = {fp: h for fp, h, _ in waiting()}
    _save(state)


def set_off(off: bool) -> None:
    state = _state()
    state["off"] = off
    state.pop("on_since", None)
    if not off:
        state["on_since"] = time.strftime("%Y-%m-%d")
    _save(state)


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv == ["--hook"]:
        return run_hook()
    from __toolbox_version__ import __version__
    from _env_loader import force_utf8_console
    force_utf8_console()
    ap = argparse.ArgumentParser(description="Remind the instructor to update Canvas when "
                                             "course changes are waiting.", allow_abbrev=False)
    ap.add_argument("--version", action="version", version=f"canvas-toolbox {__version__}")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="print the question to ask, or nothing")
    mode.add_argument("--session-start", action="store_true",
                      help="the same at the start of a session, even after an earlier not yet")
    mode.add_argument("--asked", action="store_true",
                      help="you asked the instructor yourself: the hook won't ask again")
    mode.add_argument("--not-yet", action="store_true", help="quiet until more changes arrive")
    mode.add_argument("--off", action="store_true", help="stop reminding for this course")
    mode.add_argument("--on", action="store_true", help="remind again for this course")
    args = ap.parse_args(argv)
    if args.session_start:
        try:
            if note := codex_trust_note(Path.cwd()):
                print(note)
        except Exception:  # noqa: BLE001 - a warning never stops the session-start check
            pass
        try:
            from cb_enter_token import expiry_note
            if note := expiry_note():
                print(note)
        except Exception:  # noqa: BLE001 - a warning never stops the session-start check
            pass
        try:
            from _automatic_updates import session_start_note  # #986
            if note := session_start_note(Path.cwd()):
                print(note)
        except Exception:  # noqa: BLE001 - a warning never stops the session-start check
            pass
        try:
            from _saved_reports import session_start_note as reports_note  # #978
            if note := reports_note(Path.cwd()):
                print(note)
        except Exception:  # noqa: BLE001 - a warning never stops the session-start check
            pass
    if args.check or args.session_start:
        if q := question(session_start=args.session_start):
            _note_asked()
            print(q)
    elif args.asked:
        _note_asked()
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

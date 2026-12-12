#!/usr/bin/env python3
"""migrate_flat_to_nested.py — move a flat course folder to the nested layout
(a layout move, #707, part of #690). The reverse of migrate_nested_to_flat.py, and
an option: flat folders keep working.

FROM (flat)                               TO (nested)
    my-course/                                my-course/
    ├── .canvas-toolbox/  pristine clone      ├── canvas-toolbox/   the same clone, visible
    ├── lib/ skills/ docs/ … copied in        ├── .claude/skills/<s> → canvas-toolbox/…
    ├── AGENTS.md  rules + course section     ├── AGENTS.md  rules copy + course section
    └── .gitignore with a generated block     └── .gitignore: canvas-toolbox/ ignored

IN ORDER (a preview first; nothing changes without --apply)
  1. Check: a flat folder, its clone unedited, no AGENTS.md merge left open, the
     settings files readable, and the .gitignore block that records which files
     flat setup copied in. Without that block there is no way to tell toolkit
     files from the course's, so stop.
  2. Sort the copied-in files: a file that still matches the toolkit (now, or at
     any earlier toolkit version) is removed; an edited one, or one the course has
     committed, is named and left.
  3. An older visible canvas-toolbox/ (left by an earlier move to flat) is kept
     as canvas-toolbox.before-nested/. Nothing is deleted quietly.
  4. .canvas-toolbox/ becomes canvas-toolbox/ (a rename: same history), and a
     marker in its .git says a move is under way.
  5. Re-point the safety hooks and remembered allow rules at canvas-toolbox/lib/tools/
     (.claude/settings.json, .claude/settings.local.json, .codex/hooks.json,
     the Codex rules file), BEFORE anything is removed: the grade_guardian hook
     fails open when its path is missing, so a hook left on the old path after
     its script went would be on but doing nothing.
  6. Remove the unedited copied-in files. If any can't be removed, stop here with
     the block kept; a second run carries on (the marker says where).
  7. Drop the generated .gitignore block. Run the nested update (canvas-toolbox/lib/tools/cb_update.py --apply): skill
     links, the course folder's AGENTS.md (course section kept, old file backed
     up), the CLAUDE.md shim, the glossary map, the git push check.
  8. Clear the marker once the update finished. Check the result, and name lines in the course's own section that still give
     flat-layout commands. The course's text is never rewritten.

Every removed file is the toolkit's own, still in canvas-toolbox/. To go back:
rename canvas-toolbox/ to .canvas-toolbox/ and run cb_flatten.py --apply from it.

USAGE (from the course folder)
  uv run python lib/tools/migrate_flat_to_nested.py            # preview
  uv run python lib/tools/migrate_flat_to_nested.py --apply
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import stat
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from __toolbox_version__ import __version__  # noqa: E402
from merge_cleanup import COURSE_END, COURSE_MARKER  # noqa: E402

try:
    from _env_loader import force_utf8_console
except ImportError:  # pragma: no cover
    def force_utf8_console() -> None:
        pass

CLONE_DIR = ".canvas-toolbox"     # cb_flatten.CLONE_DIR, by name: cb_flatten is removed in step 5
NESTED = "canvas-toolbox"
SET_ASIDE = "canvas-toolbox.before-nested"
GI_START = "# >>> canvas-toolbox flattened files (generated — do not edit) >>>"
GI_END = "# <<< canvas-toolbox flattened files <<<"
# Still needed once the block is gone: the course's own .venv and Python caches.
KEEP_IGNORES = (".venv/", "__pycache__/", "*.pyc")
SETTINGS_FILES = (".claude/settings.json", ".claude/settings.local.json", ".codex/hooks.json")
CODEX_RULES = ".codex/rules/canvas-toolbox.rules"
_JUNK = {"__pycache__", ".DS_Store", "Thumbs.db"}
MOVE_MARKER = "canvas-toolbox-layout-move"   # in canvas-toolbox/.git: a move started here


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True,
                          text=True, encoding="utf-8", errors="replace")


def flattened_paths(gitignore_text: str) -> set[str] | None:
    """What flat setup copied in, from its .gitignore block (None: no block)."""
    if GI_START not in gitignore_text or GI_END not in gitignore_text:
        return None
    inner = gitignore_text[gitignore_text.index(GI_START) + len(GI_START):
                           gitignore_text.index(GI_END)]
    return {ln.strip().lstrip("/") for ln in inner.splitlines() if ln.strip().startswith("/")}


def drop_block(gitignore_text: str) -> str:
    if GI_START not in gitignore_text or GI_END not in gitignore_text:
        return gitignore_text
    head = gitignore_text[:gitignore_text.index(GI_START)].rstrip("\n")
    tail = gitignore_text[gitignore_text.index(GI_END) + len(GI_END):].lstrip("\n")
    return "\n".join(p for p in (head, tail.rstrip("\n")) if p) + "\n"


def _add_ignores(text: str, lines: list[str]) -> str:
    have = set(text.split())
    missing = [ln for ln in lines if ln not in have]
    if not missing:
        return text
    sep = "" if not text or text.endswith("\n") else "\n"
    return f"{text}{sep}# canvas-toolbox (nested layout)\n" + "".join(f"{m}\n" for m in missing)


def _blob_history(clone: Path) -> dict[str, set[str]]:
    """Every blob each path has had in the clone's history."""
    out: dict[str, set[str]] = {}
    r = _git(clone, "log", "--all", "--format=", "--raw", "--no-abbrev", "--no-renames")
    for line in r.stdout.splitlines():
        if not line.startswith(":") or "\t" not in line:
            continue
        meta, path = line.split("\t", 1)
        parts = meta.split()
        out.setdefault(path, set()).update(parts[2:4])
    return out


def _shipped(clone: Path, rel: str, dst: Path, history: dict[str, set[str]]) -> bool:
    """True when `dst` is byte-identical to a version of `rel` the toolkit shipped."""
    src = clone / rel
    if src.is_file() and dst.read_bytes() == src.read_bytes():
        return True
    if rel not in history:
        return False
    r = _git(clone, "hash-object", f"--path={rel}", str(dst))
    return r.returncode == 0 and r.stdout.strip() in history[rel]


def _through_link(root: Path, rel: str) -> bool:
    """A folder on the way to `rel` is a link: removing would reach outside it."""
    parent = root
    for part in Path(rel).parts[:-1]:
        parent = parent / part
        if parent.is_symlink():
            return True
    return False


def committed_files(root: Path) -> set[str]:
    return set(_git(root, "ls-files", "-z").stdout.split("\0")) - {""}


def classify(clone: Path, root: Path, paths: set[str], history: dict[str, set[str]],
             committed: set[str] = frozenset()) -> tuple[list[str], list[str], list[str]]:
    """(unedited, edited, committed) among the copied-in files that are still there.
    Unedited means byte-identical to the clone's copy, or to any version the toolkit
    ever shipped for that path (a folder flattened before its clone was pulled). A
    file the course has committed is the course's, whatever its content."""
    unedited, edited, kept = [], [], []
    for rel in sorted(paths):
        dst = root / rel
        if not (dst.exists() or dst.is_symlink()):
            continue
        if rel in committed:
            kept.append(rel)
        elif dst.is_symlink() or not dst.is_file() or _through_link(root, rel):
            edited.append(rel)           # not a plain file in a plain folder
        else:
            (unedited if _shipped(clone, rel, dst, history) else edited).append(rel)
    return unedited, edited, kept


# Course-owned whatever their content: the files flat setup never copies over.
_NEVER_OLD_COPY = {"AGENTS.md", ".gitignore", "pyproject.toml", "uv.lock", ".env",
                   *SETTINGS_FILES}


def old_copies(clone: Path, root: Path, recorded: set[str],
               history: dict[str, set[str]], committed: set[str] = frozenset()) -> list[str]:
    """Files setup didn't record that are byte-identical to a version the toolkit
    once shipped at the same path: copies left by an older setup (one that copied
    the toolkit's whole file list). A file the course has committed is the course's,
    whatever its content. Named, and removed only with --remove-old-copies."""
    found = []
    for rel in sorted(history):
        if (rel in recorded or rel in committed or rel in _NEVER_OLD_COPY
                or rel.split("/")[0] == "grading"):
            continue
        dst = root / rel
        if (not dst.is_symlink() and dst.is_file() and not _through_link(root, rel)
                and _shipped(clone, rel, dst, history)):
            found.append(rel)
    return found


_HOOK_PATH = re.compile(r"((?:\$\{?CLAUDE_PROJECT_DIR\}?\"?|show-toplevel\)\"?|(?<![\w./~-])\.)/)lib/tools/")
_RUN_PATH = re.compile(r"(?<![\w./~${}-])lib/tools/")


def nested_command(text: str) -> str:
    """A hook command or allow rule, pointed at canvas-toolbox/lib/tools/. Pure;
    a string already pointing there is unchanged."""
    text = _HOOK_PATH.sub(lambda m: f"{m.group(1)}{NESTED}/lib/tools/", text)
    return _RUN_PATH.sub(f"{NESTED}/lib/tools/", text)


def _repoint(value):
    if isinstance(value, str):
        return nested_command(value)
    if isinstance(value, list):
        return [_repoint(v) for v in value]
    if isinstance(value, dict):
        return {k: _repoint(v) for k, v in value.items()}
    return value


def repoint_settings(root: Path, apply: bool) -> list[str]:
    """Settings files whose hooks or permissions changed (or would change)."""
    changed = []
    for rel in SETTINGS_FILES:
        path = root / rel
        if not path.is_file():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue                     # plan() refuses before this can matter
        if not isinstance(data, dict):
            continue
        new = {k: (_repoint(v) if k in ("hooks", "permissions") else v)
               for k, v in data.items()}
        if new != data:
            changed.append(rel)
            if apply:
                path.write_text(json.dumps(new, indent=2) + "\n", encoding="utf-8")
    rules = root / CODEX_RULES
    if rules.is_file():
        text = rules.read_text(encoding="utf-8")
        new_text = text.replace('"lib/tools/', f'"{NESTED}/lib/tools/')
        if new_text != text:
            changed.append(CODEX_RULES)
            if apply:
                rules.write_text(new_text, encoding="utf-8")
    return changed


def unreadable_settings(root: Path) -> list[str]:
    bad = []
    for rel in SETTINGS_FILES:
        path = root / rel
        if path.is_file():
            try:
                if not isinstance(json.loads(path.read_text(encoding="utf-8")), dict):
                    bad.append(rel)
            except (OSError, ValueError):
                bad.append(rel)
    return bad


def _free(root: Path, name: str) -> Path:
    path, n = root / name, 1
    while path.exists() or path.is_symlink():
        path, n = root / f"{name}.{n}", n + 1
    return path


def _writable_retry(func, target, _exc):
    """Windows refuses to delete a read-only file; clear the bit and try once more
    (the same fix as migrate_nested_to_flat._rmtree)."""
    os.chmod(target, stat.S_IWRITE)
    func(target)


def _remove(path: Path) -> bool:
    try:
        try:
            path.unlink()
        except PermissionError:
            _writable_retry(os.unlink, path, None)
        return True
    except OSError:
        return False


def _prune(dirs: set[Path], root: Path) -> None:
    """Remove folders the removal emptied (Python caches and Finder files don't count).
    A folder that won't go is left; it holds nothing of the toolkit's."""
    for d in sorted(dirs, key=lambda p: len(p.parts), reverse=True):
        while d != root and d.is_dir():
            entries = list(d.iterdir())
            if any(e.name not in _JUNK for e in entries):
                break
            try:
                for e in entries:
                    if e.is_dir() and not e.is_symlink():
                        shutil.rmtree(e, onexc=_writable_retry)
                    else:
                        _remove(e)
                d.rmdir()
            except OSError:
                break
            d = d.parent


_FLAT_HINT = re.compile(r"(?<![\w./~-])lib/tools/|\.canvas-toolbox|cb_flatten|\bflat[ -]layout\b",
                        re.IGNORECASE)
# A path into the toolkit written from the course folder's root, without the
# canvas-toolbox/ prefix (#720). Named only if the toolkit ships it, and only when
# it names something inside the folder: a bare `knowledge/` or `docs/` is usually a
# folder diagram or another repo's folder.
_BARE_TOOLKIT_PATH = re.compile(r"(?<![\w./~-])((?:lib|skills|knowledge|docs)/[\w.-]+[\w./-]*)")


def _bare_toolkit_path(root: Path, line: str) -> bool:
    kit = root / NESTED       # os.path.exists: never raises on an odd path (too long, …)
    return any(os.path.exists(kit / m.group(1).rstrip("."))
               for m in _BARE_TOOLKIT_PATH.finditer(line))


def flat_lines_in_course_section(root: Path) -> list[int]:
    """Line numbers in the course's own section of AGENTS.md that still describe
    the flat layout: flat-layout commands or paths, a mention of the flat layout,
    or a path the toolkit ships written without the canvas-toolbox/ prefix (#720).
    Only named; the course's text is never rewritten."""
    path = root / "AGENTS.md"
    if not path.is_file():
        return []
    lines = path.read_text(encoding="utf-8").splitlines()
    try:
        start = lines.index(COURSE_MARKER)
    except ValueError:
        return []
    return [i + 1 for i in range(start + 1, len(lines))
            if lines[i] != COURSE_END
            and (_FLAT_HINT.search(lines[i]) or _bare_toolkit_path(root, lines[i]))]


def plan(root: Path) -> dict:
    """What the move would do. Never writes. `refuse` is a plain reason, or ''.
    `resume`: a move that stopped partway (the marker in canvas-toolbox/.git)."""
    clone, nested = root / CLONE_DIR, root / NESTED
    p = {"refuse": "", "unedited": [], "edited": [], "committed": [], "old_copies": [],
         "old_nested": None, "settings": [], "resume": False}
    if (clone / ".git").is_dir():
        src = clone
    elif (nested / ".git" / MOVE_MARKER).is_file():
        src, p["resume"] = nested, True
    elif (nested / ".git").exists():
        p["already"] = True
        p["refuse"] = f"this course folder already uses the nested layout ({NESTED}/)"
        return p
    else:
        p["refuse"] = ("this isn't a flat course folder (it has no pristine clone of the "
                       f"toolkit, {CLONE_DIR}/), so there's nothing to move")
        return p
    status = _git(src, "status", "--porcelain")
    if status.returncode or status.stdout.strip():
        p["refuse"] = (f"the toolkit's pristine clone ({src.name}/) has changes in it, so it "
                       "isn't safe to move. AGENT: report this; don't reset it yourself")
        return p
    if (root / "AGENTS.merge.md").is_file():
        p["refuse"] = ("an earlier update's AGENTS.md merge isn't finished (AGENTS.merge.md "
                       "is here). Finish that first")
        return p
    bad = unreadable_settings(root)
    if bad:
        p["refuse"] = (f"{', '.join(bad)} can't be read, so the safety hook couldn't be moved "
                       "with the toolkit. AGENT: tell the instructor; don't rewrite it yourself")
        return p
    gi = root / ".gitignore"
    paths = flattened_paths(gi.read_text(encoding="utf-8") if gi.is_file() else "")
    if not paths and not p["resume"]:
        p["refuse"] = ("the .gitignore has no record of which toolkit files setup copied "
                       "in, so the toolkit's files can't be told apart from the course's")
        return p
    paths = paths or set()
    history, committed = _blob_history(src), committed_files(root)
    p["unedited"], p["edited"], p["committed"] = classify(src, root, paths, history, committed)
    p["old_copies"] = old_copies(src, root, paths, history, committed)
    if not p["resume"] and (nested.exists() or nested.is_symlink()):
        tag = _git(nested, "describe", "--tags").stdout.strip() if (nested / ".git").exists() else ""
        p["old_nested"] = tag or "not a toolkit copy"
    p["settings"] = repoint_settings(root, apply=False)
    p["version"] = _version(src)
    return p


def _version(toolkit: Path) -> str:
    m = re.search(r'^version\s*=\s*"([^"]+)"',
                  (toolkit / "pyproject.toml").read_text(encoding="utf-8")
                  if (toolkit / "pyproject.toml").is_file() else "", re.M)
    return m.group(1) if m else "?"


def run_nested_update(root: Path) -> int:
    """The ordinary nested update, run from the moved toolkit. --single-course:
    a layout change never moves the Canvas token."""
    tool = root / NESTED / "lib" / "tools" / "cb_update.py"
    if not tool.is_file():
        print("  ✗ The toolkit's update tool is missing, so the skills and AGENTS.md "
              "weren't refreshed (canvas-toolbox/lib/tools/cb_update.py).")
        return 1
    return subprocess.run([sys.executable, str(tool), "--apply", "--no-token-check",
                           "--single-course"], cwd=root).returncode


class Stopped(Exception):
    """The move stopped partway; the message says what to do next."""


def apply(root: Path, p: dict, update=run_nested_update,
          remove_old_copies: bool = False) -> list[str]:
    """Do the move from a plan. Returns what was done, in plain words; raises
    Stopped when it couldn't finish (a second run carries on)."""
    done = []
    clone, nested = root / CLONE_DIR, root / NESTED
    if not p["resume"]:
        aside = None
        if p["old_nested"] is not None:
            aside = _free(root, SET_ASIDE)
            os.rename(nested, aside)
            done.append(f"the older toolkit copy is kept as {aside.name}/")
        try:
            os.rename(clone, nested)
        except OSError as exc:
            if aside is not None:
                os.rename(aside, nested)
            raise Stopped(
                f"couldn't rename {CLONE_DIR}/ to {NESTED}/ ({exc.strerror or exc}). Nothing "
                "was changed. A program may have a file open in it: close other windows on "
                "this folder and try again") from exc
        (nested / ".git" / MOVE_MARKER).write_text("flat to nested\n", encoding="utf-8")
        done.append(f"the toolkit (v{p.get('version', '?')}) is now in {NESTED}/")
        if aside is not None:
            gi = root / ".gitignore"
            gi.write_text(_add_ignores(gi.read_text(encoding="utf-8") if gi.is_file() else "",
                                       [f"{aside.name}/"]), encoding="utf-8")

    # Before anything is removed: the hook must never point at a script that's gone.
    changed = repoint_settings(root, apply=True)
    if changed:
        done.append(f"safety hooks and allow rules now point into {NESTED}/: "
                    + ", ".join(changed))

    dirs, stuck = set(), []
    targets = p["unedited"] + (p["old_copies"] if remove_old_copies else [])
    for rel in targets:
        (dirs.add((root / rel).parent) if _remove(root / rel) else stuck.append(rel))
    _prune(dirs, root)
    done.append(f"{len(p['unedited'])} copied-in toolkit files removed (the same files are "
                f"in {NESTED}/)" if not stuck else
                f"{len(targets) - len(stuck)} of {len(targets)} toolkit files removed")
    if remove_old_copies and p["old_copies"] and not stuck:
        done.append(f"{len(p['old_copies'])} copies of older toolkit files removed")
    if stuck:
        raise Stopped(
            f"{len(stuck)} toolkit file(s) couldn't be removed, so the move stopped here "
            f"(the safety hook already points into {NESTED}/): {', '.join(stuck[:5])}"
            f"{' …' if len(stuck) > 5 else ''}. A program may have them open: close it, then "
            "run this again; it carries on from here")

    gi = root / ".gitignore"
    text = gi.read_text(encoding="utf-8") if gi.is_file() else ""
    gi.write_text(_add_ignores(drop_block(text), [f"{NESTED}/", *KEEP_IGNORES]),
                  encoding="utf-8")
    done.append(f".gitignore: the list of copied-in files replaced by {NESTED}/")

    print("\nRunning the nested update …\n", flush=True)
    rc = update(root)
    if rc != 0:
        raise Stopped(f"the nested update didn't finish (exit {rc}), so the skills or AGENTS.md "
                      "may not be refreshed. Run this again; it carries on from here")
    (nested / ".git" / MOVE_MARKER).unlink(missing_ok=True)
    done.append("nested update finished")
    return done


def verify(root: Path) -> list[tuple[bool, str]]:
    """Checks on the moved folder: guardian hook resolves, skills load, the rules
    copy is in AGENTS.md, no pristine clone left at .canvas-toolbox/."""
    out = []
    try:
        settings = json.loads((root / ".claude" / "settings.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        settings = {}
    cmds = [h.get("command") or "" for e in settings.get("hooks", {}).get("PreToolUse", [])
            for h in e.get("hooks", []) if "grade_guardian" in (h.get("command") or "")]
    found = [m.group(1) for c in cmds
             for m in [re.search(r'\$\{?CLAUDE_PROJECT_DIR\}?/([^"]*grade_guardian\.py)', c)] if m]
    ok = any((root / rel).is_file() for rel in found)
    out.append((ok, "grade_guardian hook points at a script that exists" if ok
                else "grade_guardian hook missing or pointing at nothing (it would do nothing)"))
    skills = root / NESTED / "skills"
    names = sorted(d.name for d in skills.iterdir() if d.is_dir()) if skills.is_dir() else []
    missing = [n for n in names if not (root / ".claude" / "skills" / n / "SKILL.md").is_file()]
    out.append((not missing, f"all {len(names)} skills load from .claude/skills/" if not missing
                else f"skills not linked: {', '.join(missing)}"))
    agents = root / "AGENTS.md"
    has_copy = agents.is_file() and "<!-- canvas-toolbox:copy v" in agents.read_text(encoding="utf-8")
    out.append((has_copy, "AGENTS.md holds the toolkit's rules, then the course's own section"
                if has_copy else "AGENTS.md doesn't hold the toolkit's rules copy"))
    gone = not (root / CLONE_DIR).exists()
    out.append((gone, f"nothing left at {CLONE_DIR}/" if gone else f"{CLONE_DIR}/ is still here"))
    return out


# #721: the safe way to stop tracking committed toolkit files. In the rollout, the
# usual "switch to main and pull" after merging deleted them from the folder, with
# any edits not yet committed, because the merged commit deletes files that main's
# working tree still tracked. docs/UPGRADING.md gives the same steps.
COMMITTED_STEPS = (
    "    AGENT: if the instructor wants these gone too, they must stop being tracked first,\n"
    "    on a branch: `git rm --cached <those files>`, commit, open a PR and merge it.\n"
    "    Then return to main with `git fetch` and `git checkout -B main origin/main`.\n"
    "    Not `git checkout main` and `git pull`: that pull deletes the files from this\n"
    "    folder, with any edits not yet committed. Then run this move again; unedited\n"
    "    copies are removed, edited ones named and kept.")


def main(argv: list[str] | None = None) -> int:
    force_utf8_console()
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--version", action="version", version=f"canvas-toolbox {__version__}")
    ap.add_argument("--course-root", type=Path, default=Path.cwd())
    ap.add_argument("--apply", action="store_true", help="make the changes (else preview)")
    ap.add_argument("--remove-old-copies", action="store_true",
                    help="also remove the copies of older toolkit files the preview lists. "
                         "Ask the instructor first; this flag records their yes.")
    args = ap.parse_args(argv)
    root = args.course_root.resolve()

    p = plan(root)
    if p["refuse"]:
        print(f"Not moved: {p['refuse']}.")
        return 0 if p.get("already") else 2
    if p["resume"]:
        print(f"Carrying on with this course folder's move to the nested layout (the toolkit "
              f"is already in {NESTED}/).")
    else:
        print("Moving this course folder to the nested layout (the toolkit in "
              f"{NESTED}/, the course's files on their own).")
    print("" if args.apply else "Preview: nothing has changed yet.\n", flush=True)
    if not args.apply:
        if not p["resume"]:
            print(f"  • The toolkit's pristine clone {CLONE_DIR}/ (v{p['version']}) becomes "
                  f"{NESTED}/.")
        if p["old_nested"] is not None:
            print(f"  • An older toolkit copy is already at {NESTED}/ ({p['old_nested']}, "
                  f"unused); it would be kept as {SET_ASIDE}/, not deleted.")
        if p["settings"]:
            print(f"  • The safety hooks and allow rules would point into {NESTED}/ "
                  f"({', '.join(p['settings'])}).")
        print(f"  • {len(p['unedited'])} toolkit files copied into this folder would be "
              f"removed; the same files are in {NESTED}/.")
        print("  • Then the usual update links the skills and refreshes AGENTS.md, keeping "
              "the course's own section (the old file is kept as a backup).")
        print("  • Everything else in the folder (course files, grading, .env) is left alone.")
    for key, why in (("edited", "were edited in this folder"),
                     ("committed", "are committed by the course")):
        if p[key]:
            print(f"  • {len(p[key])} toolkit file(s) {why}, so they stay where they are:")
            for rel in p[key]:
                print(f"      {rel}")
            if key == "committed":
                print(COMMITTED_STEPS)
    if p["old_copies"]:
        if args.remove_old_copies:
            what = "are removed" if args.apply else "would be removed"
        else:
            what = "stay where they are"
        print(f"  • {len(p['old_copies'])} file(s) are copies of older toolkit files that "
              f"setup didn't record. They {what}:")
        for rel in p["old_copies"][:15]:
            print(f"      {rel}")
        if len(p["old_copies"]) > 15:
            print(f"      … and {len(p['old_copies']) - 15} more")
        if not args.remove_old_copies:
            print("    AGENT: an agent could mistake these for the toolkit's tools. Ask the "
                  "instructor whether to remove them too; on a yes, add --remove-old-copies.")
    if not args.apply:
        print("\nAGENT: tell the instructor in plain words what this changes, and run it "
              "with --apply only after they say yes.")
        return 0

    try:
        done = apply(root, p, remove_old_copies=args.remove_old_copies)
    except Stopped as exc:
        print(f"\n✗ Not finished: {exc}.")
        return 2
    except OSError as exc:
        print(f"\n✗ Not finished: the move stopped partway ({exc}). Run this again; it carries "
              "on from where it stopped.")
        return 2
    print("\nDone:")
    for line in done:
        print(f"  • {line}")
    print("\nChecks:")
    results = verify(root)
    for ok, msg in results:
        print(f"  {'✓' if ok else '✗'} {msg}")
    flat = flat_lines_in_course_section(root)
    if flat:
        print(f"\n  ⚠ The course's own section of AGENTS.md still describes the flat layout "
              f"(lines {', '.join(map(str, flat))}): flat-layout commands, a mention of the "
              f"flat layout, or toolkit paths without the {NESTED}/ prefix. AGENT: with the "
              f"instructor's yes, add the {NESTED}/ prefix to those paths and drop the "
              "flat-layout wording; this tool never rewrites the course's text.")
    print("\nStart a new session (or reload the window) so the agent reads the new rules.")
    return 0 if all(ok for ok, _ in results) else 2


if __name__ == "__main__":
    sys.exit(main())

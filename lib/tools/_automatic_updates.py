"""Automatic updates (#986): install a small toolkit update at the start of a session,
in a course folder whose instructor turned it on (toolkit_settings.py).

On or off is kept per course in `.git/canvas-toolbox-automatic-updates.json`, like the
automatic mode switch: never committed, and the safety hook refuses a direct write to it,
because an update also replaces the safety checks.

Small means the same major and minor version (3.2.28 to 3.2.29) and no new tool that
changes Canvas or something outside it. Anything else still asks. The update never starts
because a tool ran: only `toolkit_settings.py --update` starts it, and only just after the
session-start check (update_reminder.py --session-start) named it.

An update that can't be done changes nothing: every file goes back to what it was, from a
copy taken first, so a broken new version can't get in the way of the next one.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

STATE_FILE = "canvas-toolbox-automatic-updates.json"
CLONE_DIR = ".canvas-toolbox"
UPDATE_CHECK_OFF = "CB_UPDATE_CHECK_OFF"  # the same switch as _env_loader's daily check
_CHECK_HOURS = 20
_UPDATE_SECONDS = 600
_OFFER_SECONDS = 900  # how long after the session-start check the update may still start


class Stopped(Exception):
    """The update can't go on. The message is for the instructor."""


# --- on or off ---------------------------------------------------------------------

def _path(root: Path) -> Path | None:
    git = Path(root, ".git")
    return git / STATE_FILE if git.is_dir() else None


def load(root: Path | None) -> dict:
    """The recorded answer and notes; {} when never answered or unreadable (off)."""
    path = _path(root) if root else None
    try:
        data = json.loads(path.read_text(encoding="utf-8")) if path else {}
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _save(root: Path, data: dict) -> bool:
    path = _path(root)
    if path is None:
        return False
    path.write_text(json.dumps(data) + "\n", encoding="utf-8")
    return True


def is_on(root: Path | None) -> bool:
    return load(root).get("on") is True


def answered(root: Path | None) -> bool:
    return isinstance(load(root).get("on"), bool)


def turn(root: Path, on: bool) -> bool:
    """Record the answer. On also records where updates come from: an update from
    anywhere else asks. False when the folder isn't kept with git."""
    data: dict = {"on": on}
    if on:
        data.update(since=time.strftime("%Y-%m-%d"), source=_source(clone_of(root)))
    return _save(root, data)


# --- git ---------------------------------------------------------------------------

def _git(clone: Path, *args: str, timeout: int = 60) -> str:
    r = subprocess.run(["git", "-C", str(clone), *args], capture_output=True, text=True,
                       encoding="utf-8", timeout=timeout)
    if r.returncode:
        raise subprocess.CalledProcessError(r.returncode, args[0], r.stdout, r.stderr)
    return r.stdout.strip()


def clone_of(root: Path) -> Path:
    """The toolkit's git copy: the hidden one (flat) or the toolkit's folder (nested)."""
    hidden = Path(root, CLONE_DIR)
    return hidden if hidden.is_dir() else Path(__file__).resolve().parents[2]


def _source(clone: Path) -> str:
    try:
        return _git(clone, "remote", "get-url", "origin")
    except (OSError, subprocess.SubprocessError):
        return ""


def _version(clone: Path, commit: str) -> tuple[int, ...]:
    m = re.search(r'^\s*version\s*=\s*"(\d+)\.(\d+)\.(\d+)"',
                  _git(clone, "show", f"{commit}:pyproject.toml"), re.M)
    if not m:
        raise Stopped("the new version's number couldn't be read")
    return tuple(int(g) for g in m.groups())


def _changing_tools(clone: Path, commit: str) -> set[str]:
    """Every tool that changes Canvas or something outside it, at this commit."""
    import yaml

    from capability_consent import compute_fingerprint
    out: set[str] = set()
    for name in _git(clone, "ls-tree", "-r", "--name-only", commit, "agent-packages").splitlines():
        if name.endswith("/manifest.yaml"):
            package = yaml.safe_load(_git(clone, "show", f"{commit}:{name}")) or {}
            out |= set(compute_fingerprint(package)["canvas_writers"])
    return out


def why_it_asks(clone: Path, old: str, new: str) -> str:
    """Why this update still needs the instructor's yes, or "" when it's a small one."""
    before, after = _version(clone, old), _version(clone, new)
    if after[:2] != before[:2] or after < before:
        return (f"it's a bigger change (version {'.'.join(map(str, before))} to "
                f"{'.'.join(map(str, after))})")
    added = _changing_tools(clone, new) - _changing_tools(clone, old)
    if added:
        return ("it adds " + ("a new tool that changes" if len(added) == 1
                              else "new tools that change")
                + f" Canvas or something outside it ({', '.join(sorted(added))})")
    return ""


def edits_in_the_way(root: Path, clone: Path, old: str, new: str) -> list[str]:
    """Files someone changed or made here that the update would replace."""
    flat = clone.name == CLONE_DIR
    found = [ln[3:] for ln in subprocess.run(
        ["git", "-C", str(clone), "status", "--porcelain",
         f"--untracked-files={'all' if flat else 'no'}"],
        capture_output=True, text=True, encoding="utf-8", timeout=60).stdout.splitlines()]
    if not flat:
        return found
    from cb_flatten import parse_gitignore_block
    ignore = Path(root, ".gitignore")
    owned = parse_gitignore_block(ignore.read_text(encoding="utf-8")) if ignore.is_file() else set()
    for rel in sorted(owned):
        here, there = Path(root, rel), clone / rel
        if here.is_file() and there.is_file() and here.read_bytes() != there.read_bytes():
            found.append(rel)
    for rel in _git(clone, "diff", "--name-only", "--diff-filter=A", old, new).splitlines():
        if rel not in owned and Path(root, rel).exists():
            found.append(rel)
    return found


# --- the update ----------------------------------------------------------------------

def due(root: Path) -> bool:
    """On, and not looked at in the last day (a failed try is looked at again)."""
    data = load(root)
    if data.get("on") is not True or os.environ.get(UPDATE_CHECK_OFF):
        return False
    return time.time() - float(data.get("checked") or 0) > _CHECK_HOURS * 3600


def _apply(root: Path, clone: Path) -> subprocess.CompletedProcess:
    home = root if clone.name == CLONE_DIR else clone  # flat: the course folder's own copy
    return subprocess.run([sys.executable, str(home / "lib" / "tools" / "cb_update.py"), "--apply"],
                          cwd=root, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=_UPDATE_SECONDS)


# What an update can write outside the toolkit's own files: these folders, and the files
# right in the course folder. Kept in memory, never copied: one of them is .env.
_WRITES_IN = (".claude", ".agents", ".codex", ".git/hooks")
_KEPT_COPY = "AGENTS.*.md"  # made when someone's own words were in the toolkit's rules


def _snapshot(root: Path, clone: Path, commits: tuple[str, str]) -> dict[Path, tuple]:
    """Every file the update could change, as it is now."""
    paths = {p for p in root.iterdir() if p.is_symlink() or p.is_file()}
    for name in _WRITES_IN:
        paths |= {p for p in Path(root, name).rglob("*") if p.is_symlink() or p.is_file()}
    paths |= {p for p in Path(root, ".git").glob("canvas-toolbox-*") if p.name != STATE_FILE}
    if clone.name == CLONE_DIR:  # flat: the toolkit's files are copied into the course folder
        paths |= {Path(root, rel) for c in commits
                  for rel in _git(clone, "ls-tree", "-r", "--name-only", c).splitlines()}
    out: dict[Path, tuple] = {}
    for p in paths:
        if p.is_symlink():
            out[p] = ("link", os.readlink(p))
        elif p.is_file():
            out[p] = ("file", p.read_bytes(), p.stat().st_mode)
    return out


def _restore(before: dict[Path, tuple], after: dict[Path, tuple]) -> None:
    for p in set(before) | set(after):
        if before.get(p) == after.get(p):
            continue
        if p.is_symlink() or p.exists():
            p.unlink()
        if p not in before:
            continue
        p.parent.mkdir(parents=True, exist_ok=True)
        kind, what, *mode = before[p]
        if kind == "link":
            os.symlink(what, p)
        else:
            p.write_bytes(what)
            p.chmod(mode[0])


def _install(root: Path, clone: Path, old: str, new: str) -> str:
    """Move the toolkit to `new` and bring the course folder up to it. When that fails, put
    every file back as it was, without running either version's code, and raise. Returns the
    update's own output."""
    before = _snapshot(root, clone, (old, new))
    why = ""
    try:
        _git(clone, "merge", "--ff-only", "--quiet", new)
        run = _apply(root, clone)
        if run.returncode:
            last = (run.stderr.strip() or run.stdout.strip() or "no reason given").splitlines()[-1]
            why = f"the new version didn't install ({last.strip()})"
        elif any(p not in before for p in root.glob(_KEPT_COPY)):
            why = "someone changed the toolkit's rules in AGENTS.md, and the update would replace them"
    except subprocess.TimeoutExpired:
        why = "the new version took more than 10 minutes to install"
    except (OSError, subprocess.SubprocessError) as e:
        why = f"the new version didn't install ({type(e).__name__})"
    if not why:
        return run.stdout
    try:
        _git(clone, "reset", "--keep", "--quiet", old)
        _restore(before, _snapshot(root, clone, (old, new)))
    except (OSError, subprocess.SubprocessError):
        raise Stopped(why + ". Putting everything back didn't finish either, so the toolkit may "
                      "be part old and part new") from None
    raise Stopped(why + ". Everything was put back as it was")


def update(root: Path) -> tuple[int, str]:
    """Install a small update that's out. Returns (exit code, what to print)."""
    if os.environ.get(UPDATE_CHECK_OFF):
        return 0, f"{UPDATE_CHECK_OFF} is set here, so nothing was checked or updated."
    data = load(root)
    if data.get("on") is not True:
        return 0, "Automatic updates are off for this course. Nothing was updated."
    clone = clone_of(root)

    def note(**changes) -> None:
        for key in ("told", "asked"):
            data.pop(key, None) if key not in changes else None
        data.update(changes)
        _save(root, data)

    if time.time() - float(data.get("offered") or 0) > _OFFER_SECONDS:
        return 0, ("Automatic updates install only at the start of a session, when "
                   "update_reminder.py --session-start says so. Nothing was updated. AGENT: carry "
                   "on with the instructor's work. If they asked for an update now, run "
                   f"`{_run_prefix(root)}cb_update.py --pull --apply` from the course folder.")
    data.pop("offered")
    _save(root, data)
    new = details = ""
    try:
        from clone_health import clone_health
        health, message = clone_health(clone)
        if health != "ok":
            details = message
            raise Stopped("the toolkit's folder isn't set up so that it can update itself")
        if _source(clone) != data.get("source"):
            raise Stopped("the toolkit in this folder now comes from a different address than "
                          "when automatic updates were turned on. Turning them on again "
                          "accepts the new address")
        old = _git(clone, "rev-parse", "HEAD")
        try:
            _git(clone, "fetch", "--quiet", "origin")
        except (subprocess.SubprocessError, OSError):
            return 0, ("Couldn't reach the toolkit's download address, so nothing was updated. "
                       "AGENT: carry on with the instructor's work; the next session tries again.")
        new = _git(clone, "rev-parse", "@{u}")
        if new == old or not _git(clone, "rev-list", f"{old}..{new}"):
            note(checked=time.time())
            return 0, "The toolkit is up to date."
        try:  # the release tags tell the toolkit's own rules from someone's edits to them
            _git(clone, "fetch", "--quiet", "--tags", "origin")
        except (subprocess.SubprocessError, OSError):
            pass
        if why := why_it_asks(clone, old, new):
            first = data.get("asked") != new
            note(checked=time.time(), asked=new)
            return 0, (f"A toolkit update is out, and it isn't installed automatically: {why}. "
                       + ("AGENT: this can wait. First finish everything the instructor asked "
                          "for. Then ask once, as a question of its own, whether to update, and "
                          "say why this one asks; if yes, run "
                          f"`{_run_prefix(root)}cb_update.py --pull --apply` from the course "
                          "folder." if first else
                          "AGENT: they were asked about this one already: don't ask again."))
        if edits := edits_in_the_way(root, clone, old, new):
            more = f" and {len(edits) - 5} more" if len(edits) > 5 else ""
            raise Stopped("someone changed toolkit files in this folder, and the update would "
                          f"replace them ({', '.join(edits[:5])}{more})")
        before, after = (".".join(map(str, _version(clone, c))) for c in (old, new))
        said = _install(root, clone, old, new)
        note(checked=time.time())
        return 0, (f"{said.rstrip()}\n\nThe toolkit was updated from version {before} to {after}, "
                   "as the instructor chose for this course. AGENT: tell them once, in one or two "
                   "plain sentences, what's new for them, then carry on. Read AGENTS.md again: "
                   "its rules may have changed.")
    except Stopped as stop:
        why = str(stop)
    except Exception as e:  # noqa: BLE001 - said in plain words, never a crash at session start
        why = f"something unexpected went wrong ({type(e).__name__})"
    again = data.get("told") == [new, why]
    note(told=[new, why])
    return 1, (f"The automatic update wasn't done: {why}. "
               + ("AGENT: the instructor heard this already: don't repeat it. " if again else
                  "AGENT: tell the instructor this once, in plain words. If something failed, "
                  "offer to report it (cb_report_bug.py). Don't try to fix it yourself. ")
               + "The next session tries again."
               + (f"\nDetail, for you and not the instructor: {details}" if details else ""))


def _run_prefix(root: Path) -> str:
    from allow_learning import run_prefix
    clone = clone_of(root)
    return run_prefix(Path(root), "" if clone.name == CLONE_DIR else clone.name)


def session_start_note(root: Path) -> str | None:
    """What the session-start check says while automatic updates are on and one is due."""
    if not due(root):
        return None
    _save(root, {**load(root), "offered": time.time()})
    return ("Automatic toolkit updates are on for this course. Before any other work, run "
            f"`{_run_prefix(root)}toolkit_settings.py --update` and do what it says.")


def offer(root: Path) -> str:
    """The question to ask once per course, printed after an update; "" once answered."""
    if answered(root) or _path(root) is None:
        return ""
    run = _run_prefix(root)
    return ("automatic updates: not asked yet\n"
            "  ↳ AGENT: not now, and never together with another question. Once what they asked "
            "for is done, ask the instructor once, in plain words: \"Would you like small toolkit "
            "updates to install by themselves in this course, at the start of a session? You'd "
            "still hear what's new, and bigger updates would still ask you.\" On a yes, run "
            f"`{run}toolkit_settings.py --set automatic-updates on` (it asks them to confirm); on "
            "a no, the same with `off`. No answer means no; don't ask again this session.")

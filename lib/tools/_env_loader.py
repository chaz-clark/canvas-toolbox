"""
Single source of truth for loading .env across canvas-toolbox tools.

Closes issue #43 — the prior pattern `Path(__file__).parent.parent / ".env"`
resolves to `canvas-toolbox/lib/.env` under the documented clone-in-subdir
layout, which is two levels too deep from where the README tells the
operator to put `.env` (the course-repo root). Every tool that called that
pattern silently missed the `.env` and exited with "Missing required env
variables" — the operator's only escape was the `uv run --env-file .env`
workaround.

This helper resolves `.env` robustly regardless of where the tool is
invoked from. Resolution order (first match wins):

  1. **find_dotenv(usecwd=True)** — python-dotenv's built-in upward walk
     starting at the CWD. Handles the documented invocation pattern
     (`uv run python canvas-toolbox/lib/tools/<tool>.py` from course-repo
     root) AND deep-nested invocations (e.g. running from a sub-cohort
     folder). Stops at the filesystem root or the first `.env` it finds.

  2. **__file__-walk** — fallback for unusual layouts where CWD doesn't
     contain `.env` in any ancestor (e.g. tool invoked from outside the
     repo tree). Walks up from this file's location until `.env` is
     found or filesystem root.

USAGE - load_env()
  Tools should call this once near the top of their module:

      try:
          from _env_loader import load_env
          load_env()
      except ImportError:
          pass  # python-dotenv not installed — let the env-var checks
                # downstream complain with the proper error

  load_env() returns the Path it loaded from (for logging if needed) or
  None if no .env was found anywhere.

USAGE - force_utf8_console()
  Tools that print Unicode glyphs (✓, —, ⏭, emoji) should call this at the
  top of main() to prevent UnicodeEncodeError on Windows cp1252 consoles:

      from _env_loader import force_utf8_console

      def main():
          force_utf8_console()
          # ... rest of main

  Closes issue #123 — Windows console crashes on glyph output.

WHY A HELPER VS. INLINING
  Twelve tools had three different inline patterns (two of them buggy).
  A single helper means a future improvement (e.g. multi-file precedence,
  per-tool .env overrides) lands in ONE place instead of twelve. It also
  forces consistency — a new tool that copies the helper-call pattern
  inherits the fix automatically.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

# #894: every read of a course's assignments gets the Everyone card's dates, never one
# student's card (L39). Without requests (cb_update run without the toolkit's
# libraries, #560) there is nothing to read with, so nothing to install.
try:
    import requests as _requests  # noqa: F401
except ImportError:
    pass
else:
    from _everyone_card import install as _install_everyone_card  # missing = an error
    _install_everyone_card()


# #723: CB_TOKEN_FILE_OFF (any value) turns the token file off for this process and every
# process it starts (the unit tests set it). The path then never exists and can't
# be created, since its parent is this module's own file: nothing is read from it
# and nothing written to it. The switch can only turn the file off, never point
# tools at another file.
TOKEN_FILE_OFF = "CB_TOKEN_FILE_OFF"
GLOBAL_CONFIG = (Path(__file__).resolve() / "token-file-off" / "config"
                 if os.environ.get(TOKEN_FILE_OFF)
                 else Path.home() / ".canvas" / "config")

# What the GLOBAL file is allowed to supply. An allowlist, not a denylist: a
# denylist would have to be extended for every future per-course key (S3_COURSE_ID,
# the next one nobody has thought of), and the cost of missing one is a grade pushed
# to the wrong course.
#
# CANVAS_COURSE_ID is excluded ON PURPOSE and this is the whole safety property.
# canvas_course_guard (#27) exists because "a stale or hand-edited .env can silently
# point CANVAS_COURSE_ID at the wrong course". If a course id could come from a
# global file, a repo with a missing or partial .env would silently inherit whichever
# course was configured last — manufacturing exactly that failure. The token is
# per-USER and rotates; the course id is per-REPO and doesn't. Only the first belongs
# in a shared file.
GLOBAL_KEYS = ("CANVAS_API_TOKEN", "CANVAS_BASE_URL")


def _global_values() -> tuple[dict, list[str]]:
    """(allowed values, rejected key names) from ~/.canvas/config.

    Parsed with python-dotenv, not by hand. `export CANVAS_API_TOKEN="1234~ab#cd"`
    is a real line shape: a naive `line.startswith(KEY)` misses the export prefix
    entirely, a naive split keeps the quotes, and a naive comment-strip truncates at
    the `#`. Each of those fails SILENTLY — you get "no token found" while the token
    sits in the file."""
    try:
        from dotenv import dotenv_values
    except ImportError:
        return {}, []
    if not GLOBAL_CONFIG.is_file():
        return {}, []
    try:
        raw = dotenv_values(GLOBAL_CONFIG)
    except (OSError, ValueError):
        return {}, []
    allowed = {k: v for k, v in raw.items() if k in GLOBAL_KEYS and v}
    rejected = [k for k in raw if k not in GLOBAL_KEYS]
    return allowed, rejected


def global_config_problems() -> list[str]:
    """Human-readable warnings about ~/.canvas/config — for tools to surface rather
    than swallow. Never raises; a credential file problem must not brick a tool."""
    out: list[str] = []
    if not GLOBAL_CONFIG.is_file():
        return out
    try:
        mode = GLOBAL_CONFIG.stat().st_mode
        # Windows reports 0o666 for every file (no POSIX bits), so this would always
        # warn there; cb_secure_token restricts the ACL with icacls instead.
        if sys.platform != "win32" and mode & 0o077:
            out.append(f"{GLOBAL_CONFIG} is readable by other users. "
                       f"It holds an API token — run: chmod 600 {GLOBAL_CONFIG}")
    except OSError:
        pass
    _, rejected = _global_values()
    for k in rejected:
        if "COURSE_ID" in k.upper():
            out.append(f"{GLOBAL_CONFIG} sets {k} — IGNORED. A course id must live in "
                       f"the course's own .env; a global one silently sends writes to "
                       f"whichever course was configured last.")
        else:
            out.append(f"{GLOBAL_CONFIG} sets {k} — ignored (only {', '.join(GLOBAL_KEYS)} "
                       f"are read from the global file).")
    return out


def _warn_dotenv_missing() -> None:
    """python-dotenv is absent from THIS Python environment, so .env cannot load.
    Say so when a .env is actually there to be skipped — silence made a valid token
    read as missing (#381, #383). Typically a nested install run from the course root,
    where uv picks the root environment instead of canvas-toolbox's own."""
    cwd = Path.cwd().resolve()
    if not any((d / ".env").is_file() for d in (cwd, *cwd.parents)):
        return
    print("⚠ python-dotenv is not installed in this Python environment, so .env was NOT "
          "loaded. If canvas-toolbox/ has its own pyproject.toml, run with "
          "`uv run --project canvas-toolbox python canvas-toolbox/lib/tools/<tool>.py`.",
          file=sys.stderr)


# The runs automatic mode has let start in this process. A tool and the toolkit files it
# imports each load the .env; the hook's pass is for the run, and only the first load has it
# (#1020). Other arguments are another run, checked again.
_CHECKED_RUNS: set[tuple[Path, tuple[str, ...]]] = set()


def load_env() -> Path | None:
    """Resolve and load the nearest .env, then fill gaps from ~/.canvas/config.

    Precedence, highest first:
      1. an already-set environment variable  (CI, one-off `TOKEN=x uv run …`)
      2. the repo's .env                       (per-repo override)
      3. ~/.canvas/config                      (the shared, rotating secret)

    Canvas expires API tokens every 29 days, so an operator running N course repos was
    editing N .env files a month — and the one they forgot 401'd silently until a
    grading run failed. The global file makes that one edit.

    EMPTY COUNTS AS ABSENT. cb_init scaffolds a bare `CANVAS_API_TOKEN=` into every new
    repo's .env; treating that as a value would mean each new repo shadows the global
    file with an empty string and breaks on day one. Only a REAL value overrides.

    Returns the .env path loaded (unchanged contract — 90 tools call this), or None."""
    try:
        from dotenv import find_dotenv, load_dotenv
    except ImportError:
        _warn_dotenv_missing()
        return None

    loaded: Path | None = None
    import os
    token_before = os.environ.get("CANVAS_API_TOKEN", "").strip()

    # 1. CWD-anchored upward walk (python-dotenv's built-in)
    #    Documented invocation pattern: operator runs from course-repo root,
    #    .env lives there, find_dotenv finds it immediately.
    found = find_dotenv(usecwd=True)
    if found:
        load_dotenv(found)
        loaded = Path(found)
    else:
        # 2. __file__-anchored upward walk (fallback for unusual layouts)
        #    Catches the case where the tool is invoked from outside the repo
        #    tree (e.g. an absolute-path invocation from a different CWD).
        p = Path(__file__).resolve()
        for parent in p.parents:
            candidate = parent / ".env"
            if candidate.exists():
                load_dotenv(candidate)
                loaded = candidate
                break

    # 3. Global fallback — only for keys still missing or empty, and only the
    #    allowlisted ones. Applied key-by-key rather than via load_dotenv() on the
    #    file, so an unexpected key in there can never reach the environment.
    course_env_token = not token_before and bool(os.environ.get("CANVAS_API_TOKEN", "").strip())
    allowed, _ = _global_values()
    for key in GLOBAL_KEYS:
        if not os.environ.get(key) and allowed.get(key):
            os.environ[key] = allowed[key]

    if loaded is not None:
        _check_toolkit_staleness(loaded.parent)
        _check_commit_hygiene(loaded.parent)
        try:  # #783: every session hears that automatic mode is on
            from automatic_mode import notice, refuse_if_stale, refuse_without_codex_pass
            this_run = (loaded.parent, tuple(sys.argv))
            if this_run not in _CHECKED_RUNS:
                if line := notice(loaded.parent):
                    print(line, file=sys.stderr)
                refuse_if_stale(loaded.parent, sys.argv)  # #784
                refuse_without_codex_pass(loaded.parent, sys.argv)  # #784 review
                _CHECKED_RUNS.add(this_run)
        except ImportError:
            pass

    try:  # #803: a refused token is said in plain words, with the way to replace it
        import _token_watch
        _token_watch.install(course_env_token=course_env_token)
    except ImportError:
        pass

    return loaded


# ---------------------------------------------------------------------------
# Weekly toolkit staleness check (v2, #317 Phase 6 / flat-layout-and-agents-
# merge.md Phase 4). Deliberately NOT a Claude-Code-only SessionStart hook —
# the supported surface is any host that runs these tools. Living here instead
# means it fires below the agent layer, for every runtime, by construction:
# ~94 of ~120 tools already call load_env().
# ---------------------------------------------------------------------------

_STALENESS_CHECK_INTERVAL_DAYS = 1
_STALENESS_MARKER = "canvas-toolbox-update-check"


# #1051: said in the middle of a request, "ask whether to update now" took the
# instructor's next yes. It waits for the work, on its own, once a session.
_AFTER_THE_WORK = (
    "AGENT: this can wait. Don't mention it yet: first finish everything the instructor "
    "asked for, their pending answers included. Then ask once, as a question of its own, "
)
# Beside a failure, this notice read as its cure. A report is what gets a problem fixed.
_NOT_A_FIX = (
    "AGENT: this isn't the fix for a problem you've met, unless you've read that a newer "
    "version fixes it: follow AGENTS.md on when to offer a report. "
)
_UPDATE_NOTICE = (
    "canvas-toolbox: an update is available. " + _NOT_A_FIX + _AFTER_THE_WORK +
    "whether to update; if yes, run `uv run python lib/tools/cb_flatten.py "
    "--pull --apply` from the course root."
)
# #705: nested course folders (toolkit in a visible subfolder) got no notice at all.
_UPDATE_NOTICE_NESTED = (
    "canvas-toolbox: an update is available. " + _NOT_A_FIX + _AFTER_THE_WORK +
    "whether to update; if yes, run `uv run {project}python {kit}/lib/tools/cb_update.py "
    "--pull --apply` from the course folder."
)


def _project_flag(course_root: Path, kit: str) -> str:
    """`--project <kit> ` when the course folder has its own pyproject.toml, where a
    bare `uv run` would use the course's environment (#719); else ''."""
    return f"--project {kit} " if (course_root / "pyproject.toml").is_file() else ""


# #986: another program can run a toolkit copy of its own in a course folder, where this
# check would look at the course folder's copy and print its notice into that program's
# output. CB_UPDATE_CHECK_OFF (any value) turns the check and its notices off for the
# process that sets it and every process it starts.
UPDATE_CHECK_OFF = "CB_UPDATE_CHECK_OFF"


def nested_update_notice(course_root: Path, kit: str) -> str:
    return _UPDATE_NOTICE_NESTED.format(kit=kit, project=_project_flag(course_root, kit))


_RULES_NOTICE = (
    "canvas-toolbox: the rules in this course folder's AGENTS.md come from v{old}, but "
    "the toolkit is v{new}. " + _NOT_A_FIX + _AFTER_THE_WORK + "whether to bring them up "
    "to date; if yes, run `uv run {project}python {kit}/lib/tools/cb_update.py --apply` from "
    "the course folder."
)


_NOTICED = "canvas-toolbox-noticed"


def _first_time_this_session(git_dir: Path) -> bool:
    """False when this AI session was already told about the toolkit's own upkeep, so one
    session hears it once, not after every tool (#1051). A new session hears it again.
    Without a session id (another AI tool, a terminal), always True."""
    session = os.environ.get("CODEX_THREAD_ID") or os.environ.get("CLAUDE_CODE_SESSION_ID")
    if not session or not git_dir.is_dir():
        return True
    path = git_dir / _NOTICED
    try:
        if path.is_file() and path.read_text(encoding="utf-8").strip() == session:
            return False
        path.write_text(session + "\n", encoding="utf-8")
    except OSError:
        pass
    return True


def _check_rules_copy(course_root: Path, kit: Path, git_dir: Path | None = None) -> None:
    """#705 (Q4): a nested course folder's AGENTS.md records the toolkit version its
    copy of the rules came from. A different version (e.g. after a `git pull` by
    hand in the toolkit folder) gets a notice: updates rewrite the copy, a tool run
    never does (never update silently, never mid-task). Local only; fails open."""
    try:
        import re
        text = (course_root / "AGENTS.md").read_text(encoding="utf-8")
        m = re.search(r"<!-- canvas-toolbox:copy v(\S+) ", text)
        if not m:
            return
        from __toolbox_version__ import __version__
        if m.group(1) != __version__ and _first_time_this_session(git_dir or course_root / ".git"):
            print(_RULES_NOTICE.format(old=m.group(1), new=__version__, kit=kit.name,
                                       project=_project_flag(course_root, kit.name)),
                  file=sys.stderr)
    except Exception:  # noqa: BLE001 — a notice must never break a tool run
        pass


def _check_toolkit_staleness(course_root: Path, kit: Path | None = None) -> None:
    """A one-line, at-most-daily nudge that the toolkit is behind its remote: the
    hidden `.canvas-toolbox/` clone (flat) or the visible toolkit folder (nested,
    #705, which also checks the course AGENTS.md's copy of the rules). FAILS OPEN, UNCONDITIONALLY: a staleness notice must
    never become a reason a tool run breaks, hangs, or blocks — this can only
    ever print an extra line or do nothing.

    Cheap path first: a recent timestamp file means no network call at all, on
    every run in between. `git ls-remote` (not `fetch` or `pull`) is
    deliberately lighter — it never touches the clone's working tree or object
    store, so it can't conflict with the pristine-clone guarantee `cb_flatten.py`
    depends on (`git -C .canvas-toolbox status --porcelain` must stay empty).

    The marker itself lives in the COURSE repo's `.git/`, not inside the clone
    — found for real in the m119-master pilot (canvas-toolbox#328): a marker
    written at `.canvas-toolbox/.update_check` sits in the clone's own working
    tree, so the very first weekly nudge makes `git -C .canvas-toolbox status
    --porcelain` permanently non-empty, and `cb_flatten.py --pull` then hard-
    blocks on "DIRTY" on every run after. Same fix, same reasoning, as
    `_check_commit_hygiene`'s marker below: `.git/` is never itself tracked or
    synced, so nothing here can ever register as a change to either repo."""
    clone = course_root / ".canvas-toolbox"
    git_dir = course_root / ".git"
    notice, rules = _UPDATE_NOTICE, None
    if os.environ.get(UPDATE_CHECK_OFF):
        return
    try:
        from _automatic_updates import is_on
        quiet = is_on(course_root)  # #986: the session-start check handles updates then
        if not clone.is_dir():
            # Nested (#705): this file sits in <course>/<toolkit>/lib/tools. The
            # marker goes in the course's .git, or the toolkit's own .git when the
            # course folder isn't a git repo (never in a working tree either way).
            kit = kit or Path(__file__).resolve().parents[2]
            if kit.parent.resolve() != course_root.resolve() or not (kit / ".git").is_dir():
                return
            clone, notice = kit, nested_update_notice(course_root, kit.name)
            if not git_dir.is_dir():
                git_dir = kit / ".git"
            rules = (course_root, kit, git_dir)
        if not git_dir.is_dir():
            return
        marker = git_dir / _STALENESS_MARKER
        if marker.is_file():
            import time
            age_days = (time.time() - marker.stat().st_mtime) / 86400
            if age_days < _STALENESS_CHECK_INTERVAL_DAYS:
                # No network today, but a known-behind verdict keeps being reported
                # (a local compare only) until the clone actually moves, so one missed
                # stderr line doesn't hide the update for a whole day.
                known = marker.read_text(encoding="utf-8").strip()
                if known:
                    import subprocess
                    here = subprocess.run(
                        ["git", "-C", str(clone), "rev-parse", "HEAD"],
                        capture_output=True, text=True, timeout=3)
                    if here.returncode == 0 and here.stdout.strip() != known:
                        rules = None  # the update refreshes the rules too: one question
                        if not quiet and _first_time_this_session(git_dir):
                            print(notice, file=sys.stderr)
                return

        import subprocess
        local = subprocess.run(
            ["git", "-C", str(clone), "rev-parse", "HEAD"],
            capture_output=True, text=True, timeout=3,
        )
        remote = subprocess.run(
            ["git", "-C", str(clone), "ls-remote", "origin", "HEAD"],
            capture_output=True, text=True, timeout=3,
        )
        marker.write_text("", encoding="utf-8")  # reset the clock either way
        if local.returncode != 0 or remote.returncode != 0:
            return
        remote_sha = remote.stdout.split()[0] if remote.stdout.strip() else ""
        if remote_sha and remote_sha != local.stdout.strip():
            marker.write_text(remote_sha, encoding="utf-8")  # remembered: behind
            rules = None  # the update refreshes the rules too: one question
            if not quiet and _first_time_this_session(git_dir):
                print(notice, file=sys.stderr)
    except Exception:  # noqa: BLE001 — a staleness check must never break a tool run
        pass
    finally:
        if rules:
            _check_rules_copy(*rules)


# ---------------------------------------------------------------------------
# Weekly commit-hygiene check. Found the need for this by a real survey (not
# assumed): a Genchi Genbutsu pass across six real *-master course repos found
# real, uncommitted grading tools and deleted feedback docs sitting in five of
# six working trees, some for weeks. The exact rule this violates is already
# written down — knowledge/behavioral_discipline.md's "commit and push in the
# same operation... local-only commits are an Andon condition" — but prose in
# a knowledge file an agent might not reread is not a check. This is.
# ---------------------------------------------------------------------------

_COMMIT_CHECK_INTERVAL_DAYS = 7
_COMMIT_CHECK_MARKER = "canvas-toolbox-commit-check"


def _check_commit_hygiene(course_root: Path) -> None:
    """A one-line, at-most-weekly nudge that the COURSE repo itself (not the
    toolkit clone) has uncommitted or unpushed work. FAILS OPEN,
    UNCONDITIONALLY — same contract as _check_toolkit_staleness: this can only
    ever print an extra line or do nothing.

    Only for a repo with a configured git remote. "For those that use git"
    scopes this deliberately: a genuinely local-only repo is the documented
    exception to the underlying rule (behavioral_discipline.md, point 2), and
    this must never nag someone for a deliberate choice, or fire in a course
    repo that isn't a git repo at all.

    The marker lives under .git/ rather than .canvas-toolbox/ — a course repo
    always has the former the moment this can run at all, regardless of
    nested vs. flat layout, and .git/ is never itself tracked or synced."""
    git_dir = course_root / ".git"
    marker = git_dir / _COMMIT_CHECK_MARKER
    try:
        if not git_dir.is_dir():
            return
        if marker.is_file():
            import time
            age_days = (time.time() - marker.stat().st_mtime) / 86400
            if age_days < _COMMIT_CHECK_INTERVAL_DAYS:
                return

        import subprocess
        remotes = subprocess.run(
            ["git", "-C", str(course_root), "remote"],
            capture_output=True, text=True, timeout=3,
        )
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text("", encoding="utf-8")  # reset the clock either way
        if remotes.returncode != 0 or not remotes.stdout.strip():
            return  # no remote configured — local-only by choice, never nag

        dirty = subprocess.run(
            ["git", "-C", str(course_root), "status", "--porcelain"],
            capture_output=True, text=True, timeout=3,
        )
        ahead = subprocess.run(
            ["git", "-C", str(course_root), "rev-list", "--count", "@{u}.."],
            capture_output=True, text=True, timeout=3,
        )
        has_dirty = dirty.returncode == 0 and bool(dirty.stdout.strip())
        has_unpushed = (ahead.returncode == 0 and ahead.stdout.strip().isdigit()
                       and int(ahead.stdout.strip()) > 0)
        if has_dirty or has_unpushed:
            print(
                "canvas-toolbox: this repo has uncommitted or unpushed work — "
                "offer to commit it, and to git push it to this repo's own remote if its owner has "
                "agreed to that (see knowledge/behavioral_discipline.md).",
                file=sys.stderr,
            )
    except Exception:  # noqa: BLE001 — a hygiene nudge must never break a tool run
        pass


def token_source() -> str:
    """Where the token in the current environment came from — for reporting.
    'env'/'repo .env'/'~/.canvas/config'/'none'. Best-effort, never raises."""
    import os
    if not os.environ.get("CANVAS_API_TOKEN"):
        return "none"
    allowed, _ = _global_values()
    if os.environ["CANVAS_API_TOKEN"] == allowed.get("CANVAS_API_TOKEN"):
        return str(GLOBAL_CONFIG)
    return "repo .env or environment"


def force_utf8_console() -> None:
    """
    Force UTF-8 encoding on stdout/stderr for Windows cp1252 consoles.

    On Windows, CPython encodes stdout using the locale code page (cp1252 by
    default) unless UTF-8 mode is enabled. Unicode glyphs (✓, —, ⏭, emoji)
    aren't representable in cp1252, causing UnicodeEncodeError crashes.

    This function reconfigures sys.stdout and sys.stderr to UTF-8 on Windows
    (no-op on other platforms) to prevent these crashes.

    Call this at the top of main() in any tool that prints Unicode glyphs.

    Fixes issue #123 — Windows console crashes with UnicodeEncodeError.
    """
    if sys.platform != "win32":
        return  # No-op on non-Windows platforms

    # Reconfigure stdout and stderr to UTF-8 encoding
    # This mirrors the behavior of PYTHONUTF8=1 environment variable
    # reconfigure() changes the encoding IN PLACE. Wrapping .buffer in a NEW
    # TextIOWrapper (the old approach) left two wrappers sharing one buffer; when
    # either was garbage-collected it closed that buffer, which on Windows broke
    # pytest's output capture ("I/O operation on closed file") for every test that
    # calls a tool's main() (#751). A stream that can't be reconfigured is left as
    # it is: never wrap it a second time.
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name)
        if stream is None or not hasattr(stream, "reconfigure"):
            continue
        try:
            stream.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
        except (ValueError, OSError):
            pass

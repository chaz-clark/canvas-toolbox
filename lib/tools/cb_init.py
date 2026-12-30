"""cb_init.py — one-command bootstrap for canvas-toolbox.

Sprint 2 of the productional-alignment work (inspired by kenn-io/roborev's
`roborev init` pattern, 2026-06-18 research). Closes the "what do I do
AFTER I clone?" friction every adopter (and every fresh contributor agent)
currently hits.

v1.6 ARCHITECTURE (course-centric layout)
  Detects subdirectory context automatically. When run from DS460/canvas-toolbox/,
  creates course files at DS460/ (course root), not inside canvas-toolbox/.

  Course root layout:
    DS460/                      # Work from here
    ├── canvas-toolbox/         # Tools only (gitignored)
    │   └── AGENTS.md          # Toolkit knowledge
    ├── .env                   # Course config
    ├── .gitignore             # Course gitignore
    ├── AGENTS.md              # Course context (HERMES learning)
    ├── course/                # Canvas mirror (from canvas-sync)
    ├── grading/               # Grading workflows
    └── handoffs/              # Session notes (opt-in via --with-handoffs)

WHAT IT DOES — 14 idempotent steps

  1. Install uv (Astral's official installer, curl-pipe) if not on PATH
  2. Install Python 3.14 via uv (uv-managed; never touches system Python)
  3. Write a .env stub at course root with required fields; STOP here on
     first run so operator can fill in CANVAS_API_TOKEN / CANVAS_BASE_URL /
     CANVAS_COURSE_ID manually
  4. `uv sync` from canvas-toolbox repo root; maintainer mode adds
     `--group dev` (pytest, ruff, pre-commit), instructors don't need it (#692)
  5. Rust speed-up (optional; opt-in via --with-rust; 10-100x faster on very
     large courses)
  6. `uv run playwright install chromium` (~300 MB; used by
     grader_follow_share_url for ChatGPT/Gemini share URLs). Maintainer only:
     for an instructor it downloads the first time a task needs it (#692)
  7. `scripts/install_hooks.py` (the checks before every commit to the toolkit).
     Maintainer only (#692)
  8. Canvas API smoke test — `GET /api/v1/users/self` (read-only; confirms
     token works + reports authenticated user's name)
  9. Surface AGENTS.md + bug-intake one-liner
 10. Create .gitignore at course root (subdirectory mode only)
 11. Run canvas-sync --pull to populate course/ (subdirectory mode only)
 12. Generate course-specific AGENTS.md stub (subdirectory mode only)
 13. Create handoffs/ directory (opt-in via --with-handoffs; dev feature)
 14. Copy slash commands to .claude/commands/ + wire the grade-guardian
     PreToolUse hook into .claude/settings.json (blocks direct Canvas grade
     writes so grades must go through grader_push.py — #213)

Every step is idempotent: re-running cb-init after the first complete
pass is a fast no-op that prints "✓ already done — skipping" for each
step.

SMART PROMPTS (decision G)
  When a step has work to do, cb-init prompts y/n. When it doesn't
  (already-installed / already-done), it silently skips. Use `--yes`
  to accept all prompts (CI / Codespaces / scripted runs). With no one
  at the keyboard (an agent's shell), it stops at the first prompt and
  tells the agent to get the instructor's yes, then re-run with --yes (#688).

MAINTAINER vs ADOPTER (decision A)
  Default mode is `adopter` (the dominant case). Pass `--mode maintainer`
  to suppress adopter-facing hints (e.g., the `cb-report-bug` reminder).
  Auto-detected when no flag is given: adopter whenever a course folder
  surrounds the toolkit clone (course files there, or nothing but the clone);
  otherwise maintainer iff the toolkit's own origin is
  chaz-clark/canvas-toolbox (#689).

WHERE THE .env LANDS (v1.6+)
  Automatic detection:
    - Subdirectory mode (DS460/canvas-toolbox/) → .env at DS460/
    - Standalone mode (canvas-toolbox/) → .env at canvas-toolbox/
  Both are valid; `_env_loader.py` walks up from script location to find
  the nearest .env.

WHAT IT DOES NOT DO
  - No Canvas WRITES. Step 8 hits `/users/self` (read-only) only.
    Step 11 runs canvas-sync --pull (read-only sync from Canvas).
  - No `gh` / GitHub CLI requirements. Bug intake goes through the
    Cloudflare Worker (cb_report_bug.py).
  - No grader config.json scaffold. Use `grader_scaffold.py` (#54-A)
    when starting a new grading workflow.
  - No system-Python or system-anything install. Everything is
    uv-managed and contained to the project's venv.

USAGE
  uv run python lib/tools/cb_init.py                     # interactive
  uv run python lib/tools/cb_init.py --yes               # non-interactive
  uv run python lib/tools/cb_init.py --check             # dry-run; no writes
  uv run python lib/tools/cb_init.py --mode maintainer   # explicit mode
  uv run python lib/tools/cb_init.py --skip-playwright   # skip the 300 MB
  uv run python lib/tools/cb_init.py --with-handoffs     # create handoffs/ (dev)

EXIT CODES
  0  setup complete (every step that needed to run, ran successfully)
  1  setup stopped (user declined a step, a step failed, or a step asked
     with no one to answer); message above will name the issue. Re-run
     to continue.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import platform
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse

import _folders  # #826: the course folder's folders, old names or new
from clone_health import clone_health
from glossary_map import ensure_glossary_map

try:
    from _env_loader import force_utf8_console
except ImportError:
    # Fallback for pre-sync environments (cb-init runs before uv sync)
    def force_utf8_console() -> None:
        if sys.platform != "win32":
            return
        import io
        if sys.stdout is not None:
            sys.stdout = io.TextIOWrapper(
                sys.stdout.buffer, encoding="utf-8", errors="replace", line_buffering=True
            )
        if sys.stderr is not None:
            sys.stderr = io.TextIOWrapper(
                sys.stderr.buffer, encoding="utf-8", errors="replace", line_buffering=True
            )

try:
    from __toolbox_version__ import __version__
except ImportError:
    __version__ = "0.0.0+unknown"

try:
    # Idempotent installer for the grade-guardian PreToolUse hook (#213), single-
    # sourced in grade_guardian.py so the wiring never drifts from the hook.
    from grade_guardian import ensure_hook as _ensure_guardian_hook
except ImportError:
    _ensure_guardian_hook = None  # type: ignore[assignment]

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# cb_init.py lives in lib/tools/, so the repo root is two parents up.
REPO_ROOT = Path(__file__).resolve().parent.parent.parent
TARGET_PYTHON = "3.14"
UV_INSTALL_URL = "https://astral.sh/uv/install.sh"
UV_INSTALL_URL_WINDOWS = "https://astral.sh/uv/install.ps1"


# ---------------------------------------------------------------------------
# v1.6 Architecture: Course Root Detection
# ---------------------------------------------------------------------------

def detect_course_context() -> tuple[Path, bool]:
    """
    Detect if running from canvas-toolbox subdirectory (v1.6+ architecture).

    Returns: (course_root, is_subdirectory)
    - If in canvas-toolbox/ subdirectory: (parent, True)  # DS460/canvas-toolbox/
    - If standalone: (REPO_ROOT, False)                    # canvas-toolbox/

    v1.6 architecture: all course files (.env, course/, grading/, AGENTS.md,
    handoffs/) live at course root, not inside canvas-toolbox/.
    """
    if REPO_ROOT.name != "canvas-toolbox":
        # Renamed or non-standard layout
        return REPO_ROOT, False

    # Common development folder names where standalone canvas-toolbox lives
    dev_folders = {"GitHub", "github", "repos", "repositories", "projects", "src", "code", "dev", "Documents"}

    parent = REPO_ROOT.parent
    if parent.name in dev_folders:
        # Standalone mode: ~/GitHub/canvas-toolbox or ~/Documents/GitHub/canvas-toolbox
        return REPO_ROOT, False

    # Subdirectory mode: DS460/canvas-toolbox, itm327/canvas-toolbox, etc.
    return parent, True

COURSE_ROOT, IS_SUBDIRECTORY = detect_course_context()

# The canonical .env stub. Two fields are REQUIRED for any tool to run
# (TOKEN + BASE_URL); COURSE_ID + SANDBOX_ID are usually passed via CLI
# flags per-command (e.g. `--course-id 12345`) but adopters who work on
# one course can drop it in env to save typing.
# FALLBACK ONLY. The real stub is read from `.env.example` at write-time — see
# env_stub_content(). This minimum exists so a partial vendored checkout (no
# .env.example on disk) still produces a usable .env instead of crashing.
ENV_STUB = """# Canvas course configuration
# This file lives at the course root (not inside canvas-toolbox/).
# Fill in the REQUIRED values below, then re-run cb-init to continue.
# See canvas-toolbox/AGENTS.md for the full setup guide.

# REQUIRED — your Canvas personal access token.
# Canvas → Account → Settings → New Access Token (set a 90-day expiry).
CANVAS_API_TOKEN=

# REQUIRED — your institution's Canvas base URL (no trailing slash).
# e.g. https://institution.instructure.com
CANVAS_BASE_URL=

# OPTIONAL — the course ID you usually work with. Tools also accept
# `--course-id <id>` so you can leave this blank and pass it per-command.
# CANVAS_COURSE_ID=

# OPTIONAL — a sandbox course ID safe for write operations during testing.
# CANVAS_SANDBOX_ID=

# OPTIONAL — a named, read-only course reference. Refresh it into its own local
# folder with canvas_sync.py --pull-reference INPERSON_MASTER_REFERENCE
# --destination inperson-master. Never used as a Canvas write target.
# INPERSON_MASTER_REFERENCE=
"""


# ---------------------------------------------------------------------------
# Pure-logic helpers (no subprocess / no filesystem — unit-testable)
# ---------------------------------------------------------------------------

def detect_mode_from_remote(remote_url: str) -> str:
    """Return 'maintainer' iff remote_url points at chaz-clark/canvas-toolbox,
    else 'adopter'. Empty/unknown → 'adopter' (the safe default per decision A)."""
    if not remote_url:
        return "adopter"
    return "maintainer" if "chaz-clark/canvas-toolbox" in remote_url else "adopter"


COURSE_MARKERS = (".env", _folders.OLD["canvas"], _folders.OLD["text"], _folders.NEW["canvas"],
                  _folders.NEW["text"], "grading", "AGENTS.md")  # old or new folder names (#826)


def course_folder_around(repo_root: Path) -> bool:
    """#689: is the folder holding the toolkit clone a course folder? Yes if
    setup has been there (course files), or if the clone is the only visible
    thing in it (a fresh install, as the README says). A home or projects
    folder holds other things, so a development clone there isn't a course."""
    parent = repo_root.parent
    if any((parent / m).exists() for m in COURSE_MARKERS):
        return True
    try:
        others = [e for e in parent.iterdir()
                  if e.name != repo_root.name and not e.name.startswith(".")]
    except OSError:
        return False
    return not others


def detect_mode(remote_url: str, repo_root: Path, course_around: bool) -> str:
    """#689: never maintainer with a course folder around the toolkit, however
    setup was started; otherwise maintainer iff the toolkit's origin is the
    toolkit's own repo."""
    if course_around:
        return "adopter"
    return detect_mode_from_remote(remote_url)


def env_stub_content(template: Path | None = None) -> str:
    """Return the .env stub written when no .env exists.

    SOURCED FROM `.env.example`, not a hardcoded copy. cb_init used to carry its
    own `ENV_STUB`, and it had fallen four keys behind the documented template —
    so every operator set up by cb-init got a .env that never mentioned:

      CANVAS_TIMEZONE       DST-correct .imscc date shifting. Without it a
                            Saturday 11:59pm due date can land on Sunday across
                            a daylight-saving boundary.
      CANVAS_MODE           online/offline — the path for faculty with no token.
      MASTER_COURSE_ID      required by blueprint_sync.
      BLUEPRINT_COURSE_ID
      PROTECTED_COURSE_IDS  course ids this toolkit must never write to.

    A key an operator never sees is a key they never set. One template, read at
    write-time, is the only way the two cannot drift again.

    `template` is injectable so tests don't depend on the repo's own file.
    Falls back to the built-in minimum if the template is missing (partial
    vendored checkout) — halting for two required values beats crashing."""
    path = template if template is not None else (REPO_ROOT / ".env.example")
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return ENV_STUB
    return text if text.strip() else ENV_STUB


def parse_canvas_self_name(payload) -> str:  # noqa: ANN001 — accept anything
    """Extract the display name from a /api/v1/users/self response payload.
    Returns '(no name)' for any missing/malformed input; never raises."""
    if not isinstance(payload, dict):
        return "(no name)"
    return str(payload.get("name") or payload.get("short_name") or "(no name)")


def stub_is_filled(env_text: str) -> bool:
    """True iff env_text has the two REQUIRED fields (CANVAS_API_TOKEN +
    CANVAS_BASE_URL) populated with non-empty values. CANVAS_COURSE_ID
    is OPTIONAL — most tools accept `--course-id` so an operator working
    across multiple courses leaves it blank. Comments + blank lines are
    ignored. Surrounding quotes are stripped."""
    required = {"CANVAS_API_TOKEN", "CANVAS_BASE_URL"}
    found_with_value: set[str] = set()
    for line in env_text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        if key not in required:
            continue
        value = value.strip().strip('"').strip("'")
        if value:
            found_with_value.add(key)
    return required.issubset(found_with_value)


# ---------------------------------------------------------------------------
# State detection (filesystem + subprocess; harder to test cleanly — kept
# narrow so the pure helpers above carry the test surface)
# ---------------------------------------------------------------------------

def get_git_remote_origin(repo: Path | None = None) -> str:
    """Return the URL of the 'origin' remote of `repo` (default: the cwd), or
    '' if not a git repo / no origin / git is missing."""
    try:
        r = subprocess.run(
            ["git", *(["-C", str(repo)] if repo else []), "remote", "get-url", "origin"],
            capture_output=True, text=True, timeout=5,
        )
        return r.stdout.strip() if r.returncode == 0 else ""
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return ""


def uv_install_command(system: str | None = None) -> list[str]:
    """Astral's official uv installer for this computer (#687: Windows too)."""
    if (system or platform.system()) == "Windows":
        return ["powershell", "-NoProfile", "-ExecutionPolicy", "ByPass", "-Command",
                f"irm {UV_INSTALL_URL_WINDOWS} | iex"]
    return ["sh", "-c", f"curl -LsSf {UV_INSTALL_URL} | sh"]


def uv_install_command_line(system: str | None = None) -> str:
    """The installer as one line a shell runs as-is (quoting kept)."""
    system = system or platform.system()
    cmd = uv_install_command(system)
    return subprocess.list2cmdline(cmd) if system == "Windows" else shlex.join(cmd)


def is_uv_installed() -> bool:
    return shutil.which("uv") is not None


def uv_has_python(target: str) -> bool:
    """Run `uv python list --only-installed` and check for cpython-<target>.
    Returns False on any error — caller will attempt the install."""
    if not is_uv_installed():
        return False
    try:
        r = subprocess.run(
            ["uv", "python", "list", "--only-installed"],
            capture_output=True, text=True, timeout=10,
        )
        return r.returncode == 0 and f"cpython-{target}" in r.stdout
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return False


def playwright_chromium_cache_dir() -> Path:
    """Per-platform Playwright cache directory. Used for the
    "is Chromium installed" check without invoking Playwright itself."""
    if platform.system() == "Darwin":
        return Path.home() / "Library" / "Caches" / "ms-playwright"
    if platform.system() == "Windows":
        return Path.home() / "AppData" / "Local" / "ms-playwright"
    return Path.home() / ".cache" / "ms-playwright"


def is_playwright_chromium_installed() -> bool:
    cache = playwright_chromium_cache_dir()
    if not cache.exists():
        return False
    try:
        return any(p.name.startswith("chromium") for p in cache.iterdir())
    except OSError:
        return False


def is_uv_synced() -> bool:
    """True if REPO_ROOT/.venv exists. `uv sync` is idempotent, so this
    is only a heuristic to keep the cb-init output honest: when uv has
    already synced (often because `uv run` auto-sync'd on invocation),
    step 4 prints '✓ skipping' instead of 'would run'."""
    return (REPO_ROOT / ".venv").exists()


def is_pre_commit_installed() -> bool:
    """True if REPO_ROOT/.git/hooks/pre-commit exists AND looks like a
    pre-commit-framework hook (contains the framework's marker)."""
    hook = REPO_ROOT / ".git" / "hooks" / "pre-commit"
    if not hook.exists():
        return False
    try:
        return "pre-commit" in hook.read_text(encoding="utf-8").lower()
    except OSError:
        return False


def smoke_test_canvas(token: str, base_url: str) -> tuple[bool, str]:
    """Hit GET /api/v1/users/self. Return (success, name-or-error). The
    `requests` import is lazy because step 4 (uv sync) installs it — and
    step 7 (smoke test) only runs AFTER step 4. Bootstrapping protected."""
    try:
        import requests  # noqa: PLC0415 — intentional lazy import
    except ImportError:
        return False, "requests not installed (uv sync didn't run yet?)"
    try:
        r = requests.get(
            f"{base_url.rstrip('/')}/api/v1/users/self",
            headers={"Authorization": f"Bearer {token}"},
            timeout=10,
        )
        if r.status_code != 200:
            return False, f"HTTP {r.status_code}"
        try:
            return True, parse_canvas_self_name(r.json())
        except json.JSONDecodeError:
            return False, "response not JSON"
    except Exception as e:  # noqa: BLE001 — surface any network error
        return False, f"network error: {e}"


# ---------------------------------------------------------------------------
# Prompting
# ---------------------------------------------------------------------------

class NoOneToAnswer(Exception):
    """A yes/no question with no one at the keyboard to answer it (#688)."""


def prompt_y_n(prompt: str, default_yes: bool = True, auto_yes: bool = False) -> bool:
    if auto_yes:
        print(f"{prompt} [auto-yes]")
        return True
    if not sys.stdin.isatty():
        # #688: an agent's terminal has no one to answer; input() would read
        # nothing and every step would say Skipped. Stop and say what to do.
        print(prompt)
        raise NoOneToAnswer(prompt)
    suffix = "[Y/n]" if default_yes else "[y/N]"
    try:
        answer = input(f"{prompt} {suffix} ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        print()
        return False
    return default_yes if not answer else answer in ("y", "yes")


def print_needs_a_yes() -> None:
    """#688: what the agent does when setup has a question no one can answer.
    It points at --check rather than listing steps, so what the instructor
    hears is what this computer still needs, and the list can't drift."""
    print("    NEXT STEP — FOR THE AGENT, NOT THE INSTRUCTOR:")
    print("      Setup asks before some of its steps, and no one can answer here.")
    print("      1. Run setup again with --check: it lists what it would set up on this")
    print("         computer, and changes nothing.")
    print("      2. Tell the instructor those in plain words (for example: a browser it uses")
    print("         for shared AI chat links, ~300 MB; this course's settings file).")
    print("      3. On their yes, run setup again with --yes.")


def run_subprocess(args: list[str], *, cwd: Path | None = None, timeout: int = 120) -> bool:
    """Run a subprocess inheriting stdout/stderr. Return True on success."""
    try:
        r = subprocess.run(args, cwd=str(cwd) if cwd else None, timeout=timeout)
        return r.returncode == 0
    except (FileNotFoundError, subprocess.TimeoutExpired) as e:
        print(f"  ✗ {' '.join(args)}: {e}", file=sys.stderr)
        return False


# ---------------------------------------------------------------------------
# Step runners — return True if cb-init should continue
# ---------------------------------------------------------------------------

def step_1_install_uv(*, auto_yes: bool, check_only: bool) -> bool:
    if is_uv_installed():
        print("Step 1/14: ✓ uv already installed — skipping.")
        return True
    if check_only:
        print("Step 1/14: would install uv via Astral's official installer.")
        return False
    if not prompt_y_n(
        "Step 1/14: uv not on PATH. Install via Astral's official installer?",
        auto_yes=auto_yes,
    ):
        print("  ⚠ Skipped. cb-init can't proceed without uv.")
        return False
    print("  Installing uv...")
    if not run_subprocess(uv_install_command(), timeout=120):
        # #687: addressed to the agent, who runs it; never hand the instructor a command.
        print("    AGENT: the installer didn't finish. Run it yourself: "
              + uv_install_command_line() + " — then re-run cb-init.")
        return False
    if not is_uv_installed():
        # The installer adds uv to PATH via shell-rc; this process doesn't pick it up.
        print("  ✓ uv installed but not yet on this shell's PATH.")
        print("    AGENT: uv is on disk but not on THIS shell's PATH. Re-invoke "
              "it by absolute path, or start a fresh shell yourself — do not ask "
              "the instructor to open a terminal.")
        return False
    print("  ✓ uv installed.")
    return True


def step_2_install_python(*, auto_yes: bool, check_only: bool) -> bool:
    if uv_has_python(TARGET_PYTHON):
        print(f"Step 2/14: ✓ Python {TARGET_PYTHON} (uv-managed) already installed — skipping.")
        return True
    if check_only:
        print(f"Step 2/14: would run `uv python install {TARGET_PYTHON}`.")
        return False
    if not prompt_y_n(
        f"Step 2/14: Python {TARGET_PYTHON} not managed by uv. Install (uv-only; "
        f"won't touch system Python)?",
        auto_yes=auto_yes,
    ):
        print("  ⚠ Skipped.")
        return False
    print(f"  Installing Python {TARGET_PYTHON}...")
    if not run_subprocess(["uv", "python", "install", TARGET_PYTHON], timeout=180):
        return False
    print(f"  ✓ Python {TARGET_PYTHON} ready.")
    return True


def credentials_already_resolve(course_root: Path) -> tuple[bool, str]:
    """(resolved, where) — do CANVAS_API_TOKEN + CANVAS_BASE_URL resolve from
    ANY sanctioned source: environment, THIS course's .env, or `~/.canvas/config`?

    #288 added the global file so a token is rotated in ONE place across N
    course repos. cb_init never consulted it, so setting up a SECOND course
    halted and demanded a token the machine already had. Checking first is the
    difference between a stop and a no-op.

    Anchored on course_root, not the cwd (#685 review): load_env() walks up from
    the cwd, so a run from another folder answered with THAT folder's .env.
    cb_flatten's resolver already does the course-anchored per-key merge; it
    imports cb_init, hence the import here rather than at the top."""
    from cb_flatten import credentials_resolve
    return credentials_resolve(course_root)


def _resolved_credentials(course_root: Path) -> dict[str, str]:
    """The token and address setup will use, from the same merge as above."""
    from cb_flatten import _resolve_credentials
    return _resolve_credentials(course_root)[0]


def tool(name: str) -> str:
    """A toolkit tool's whole command. During setup the agent hasn't got the toolkit's rules
    yet, and a uv installed minutes ago isn't on its PATH (#1111)."""
    uv = shutil.which("uv") or "uv"
    path = REPO_ROOT / "lib" / "tools" / name
    if " " in uv:  # PowerShell runs a quoted path only after an &
        uv = ("& " if platform.system() == "Windows" else "") + f'"{uv}"'
    return f'{uv} run --project "{REPO_ROOT}" python "{path}"'


def again() -> str:
    """How to continue. Started by the install script, it's that same command, word for word:
    told to re-run cb-init, Codex made up a command of its own (#1111)."""
    command = os.environ.get("CB_SETUP_COMMAND")
    if command:
        return f"Run this again, exactly, from the same folder: {command}"
    return "Re-run cb-init yourself (keep --yes if the instructor already said yes)."


def _print_credential_next_step(course_root: Path) -> None:
    """Tell the AGENT what to do — not a human at a terminal.

    AGENTS.md: "Audience = non-technical faculty. Complete actions for them;
    never hand an instructor a terminal command to copy-paste, `cd` into, or
    type a confirmation at." cb_init is run BY an agent on the instructor's
    behalf, but every halt message here used to be addressed to someone sitting
    at a shell ("edit it — VS Code / vim / nano", "then re-run cb-init"). The
    agent relayed that faithfully and the instructor got sent to a terminal.
    The message was for the wrong reader."""
    print("    NEXT STEP — FOR THE AGENT, NOT THE INSTRUCTOR:")
    print("      1. Ask the instructor for their Canvas address (e.g.")
    print("         https://school.instructure.com). It isn't secret.")
    n = 2
    if not course_id_known(course_root):  # #686: ask only when it isn't set
        _print_course_id_ask(indent="      ", number=str(n))
        n += 1
    print(f"      {n}. Tell them a token popup is about to open, then run")
    print(f"         {tool('cb_enter_token.py')} --popup --base-url <that address>")
    print("         in the background or with an 11-minute timeout. They paste their Canvas token (Canvas →")
    print("         Account → Settings → New Access Token) into it and click Save.")
    print("         The script checks it with Canvas and saves it to the token file")
    print(f"         ({Path.home() / '.canvas' / 'config'}, owner-only, which you never read).")
    print("         No popup on this computer: the same command with --open, then with --check.")
    print(f"      {n + 1}. {again()}")
    print("    NEVER ask for the token itself: it goes in that file, not in chat (#462).")
    print("    If one is pasted in chat anyway, tell them to revoke it in Canvas and")
    print("    make a new one. A course's .env holds only that course's settings.")


def _print_course_id_ask(indent: str = "    ", number: str = "") -> None:
    """#686: setup needs the course this folder is for; ask for it in plain words."""
    lead = f"{number}. " if number else ""
    pad = " " * len(lead)
    print(f"{indent}{lead}Ask which Canvas course this folder is for: their course's link")
    print(f"{indent}{pad}(e.g. https://school.instructure.com/courses/12345). Write the number")
    print(f"{indent}{pad}after /courses/ to this folder's .env as CANVAS_COURSE_ID=<number>.")


def read_env_file(env_path: Path) -> dict[str, str]:
    """KEY=value pairs from a .env (comments and blank lines skipped, quotes stripped)."""
    out: dict[str, str] = {}
    if not env_path.is_file():
        return out
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, _, v = line.partition("=")
        out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def course_id_known(course_root: Path) -> bool:
    """#686: does this folder's own .env say which course it's for?"""
    return bool(read_env_file(course_root / ".env").get("CANVAS_COURSE_ID"))


def env_is_git_ignored(env_path: Path) -> bool | None:
    """True/False from `git check-ignore`; None when the folder isn't a git repo."""
    try:
        r = subprocess.run(["git", "-C", str(env_path.parent), "check-ignore", "-q",
                            env_path.name], capture_output=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode in (0, 1):
        return r.returncode == 0
    return None  # 128: not a repository


def ensure_env_ignored(env_path: Path) -> str:
    """Make sure git won't publish .env before anything is written to it (#462).
    Returns already / added / no-git."""
    state = env_is_git_ignored(env_path)
    if state:
        return "already"
    gi = env_path.parent / ".gitignore"
    text = gi.read_text(encoding="utf-8") if gi.is_file() else ""
    gi.write_text(text + ("" if not text or text.endswith("\n") else "\n") + ".env\n",
                  encoding="utf-8")
    return "added"


def parse_course(text: str) -> tuple[str, str]:
    """(course number, Canvas address) from a course's number or its link. #1111"""
    text = text.strip()
    if re.fullmatch(r"\d+", text):
        return text, ""
    m = re.search(r"/courses/(\d+)", text)
    if not m:
        raise argparse.ArgumentTypeError(
            "give the course's number, or its link (https://school.instructure.com/courses/12345)")
    from cb_enter_token import canvas_address
    return m.group(1), canvas_address(text)


def set_course(env_path: Path, course: str) -> bool:
    """Say in this folder's .env which course it's for. False when it's another one's."""
    now = read_env_file(env_path).get("CANVAS_COURSE_ID", "")
    if now and now != course and not (env_path.parent / ".canvas" / "index.json").exists():
        now = ""   # nothing brought in yet, so it was a mistyped number
    if now and now != course:
        print(f"  ✗ This folder is already for course {now}, not {course}. One folder holds one course.")
        print("    AGENT: ask the instructor which is right. For the new course, set up in a new, empty folder.")
        return False
    if not now:
        text = env_path.read_text(encoding="utf-8")
        line = re.compile(r"^CANVAS_COURSE_ID=.*$", re.M)
        text = (line.sub(f"CANVAS_COURSE_ID={course}", text, count=1) if line.search(text)
                else text.rstrip("\n") + f"\nCANVAS_COURSE_ID={course}\n")
        env_path.write_text(text, encoding="utf-8")
        print(f"  ✓ This folder is for course {course}.")
    return True


def get_credentials(course_root: Path, popup: bool, base_url: str = "") -> bool:
    """No working token yet: open the token popup and wait (--popup), or say what to do."""
    if popup:
        from cb_enter_token import cmd_popup
        print("  A window is opening on this computer for the instructor's Canvas token (Canvas →")
        print("  Account → Settings → New Access Token). AGENT: tell them now; setup goes on when")
        print("  they click Save.", flush=True)
        if cmd_popup(base_url or None) == 0:
            return True
    _print_credential_next_step(course_root)
    return False


def step_3_env_stub(*, course_root: Path, auto_yes: bool, check_only: bool,
                    mode: str = "adopter", course: tuple[str, str] | None = None,
                    popup: bool = False) -> bool:
    env_path = course_root / ".env"
    old_env_path = REPO_ROOT / ".env"  # v1.5 location

    # #288: the token may already resolve globally — don't stop a setup to ask
    # for something the machine already has. A course folder still needs its
    # own .env for the course's settings (#693), so only maintainer mode stops here.
    resolved, where = credentials_already_resolve(course_root)
    if resolved and not env_path.exists() and mode == "maintainer":
        print(f"Step 3/14: ✓ credentials already resolve from {where} — no .env needed.")
        return True

    # v1.6 migration: check for .env in old location (canvas-toolbox/.env)
    if IS_SUBDIRECTORY and not env_path.exists() and old_env_path.exists():
        print(f"Step 3/14: detected .env at old v1.5 location: {old_env_path}")
        print(f"          v1.6 moves .env to course root: {env_path}")
        if check_only:
            print(f"          would offer to migrate .env to {env_path}")
            return False
        if prompt_y_n(
            f"Step 3/14: migrate .env from {old_env_path} to {env_path}?",
            auto_yes=auto_yes,
        ):
            import shutil
            ensure_env_ignored(env_path)   # before a file that may hold a token lands (#462)
            shutil.move(str(old_env_path), str(env_path))
            print(f"  ✓ Migrated .env to {env_path}")
            # Check if migrated .env is filled
            if stub_is_filled(env_path.read_text(encoding="utf-8")):
                print("    .env is filled — continuing setup.")
                return True
            if resolved:  # #693: the token is already in the token file
                print(f"    credentials resolve from {where}; continuing setup.")
                return True
            print("    .env migrated but required fields are blank.")
            _print_credential_next_step(course_root)
            return False
        print("  ⚠ Migration declined — creating new .env stub instead.")

    number, base_url = course or ("", "")
    if resolved and base_url:
        saved = _resolved_credentials(course_root).get("CANVAS_BASE_URL", "")
        if urlparse(base_url).netloc.lower() != saved.split("://")[-1].strip("/ ").lower():
            print(f"Step 3/14: ✗ that course is at {base_url}, but the saved token is for {saved}.")
            print("    AGENT: nothing was changed. Ask the instructor which Canvas this course is in.")
            return False
    if env_path.exists():
        if number and not check_only and not set_course(env_path, number):
            return False
        if stub_is_filled(env_path.read_text(encoding="utf-8")):
            print("Step 3/14: ✓ .env present + required fields filled — skipping.")
            return True
        # #685: the token popup saves the token to the token file, not this .env,
        # so blank fields here are expected once the token resolves from there.
        if resolved:
            print(f"Step 3/14: ✓ credentials resolve from {where}; .env holds only "
                  "this course's settings.")
            return True
        print(f"Step 3/14: ⚠ .env exists at {env_path} but required fields are blank.")
        return get_credentials(course_root, popup and not check_only, base_url)
    if check_only:
        print(f"Step 3/14: would write a .env stub to {env_path}.")
        return False
    if not prompt_y_n(
        f"Step 3/14: .env not found. Write a stub at {env_path}?",
        auto_yes=auto_yes,
    ):
        print("  ⚠ Skipped.")
        return False
    ignored = ensure_env_ignored(env_path)
    if ignored == "added":
        print("  ✓ Added .env to .gitignore first, so git never publishes it.")
    env_path.write_text(env_stub_content(), encoding="utf-8")
    print(f"  ✓ Wrote stub to {env_path}.")
    if number:
        set_course(env_path, number)
    if resolved:
        print(f"  ✓ Credentials resolve from {where}; the token stays there, not in .env.")
        return True
    # halt without them — the two required values still have to come from somewhere
    return get_credentials(course_root, popup, base_url)


def step_4_uv_sync(*, auto_yes: bool, check_only: bool, mode: str = "maintainer") -> bool:
    # Honest message either way — uv sync is idempotent, but a fresh
    # invocation via `uv run` already auto-syncs, so we only PROMPT for a
    # fresh install. When .venv exists we just verify (no prompt).
    # #692: the dev group (pytest, ruff, pre-commit) is for changing the toolkit;
    # pyproject's default-groups = [] keeps it out unless asked for, here.
    cmd = ["uv", "sync"] if mode == "adopter" else ["uv", "sync", "--group", "dev"]
    shown = " ".join(cmd)
    venv_exists = is_uv_synced()
    if check_only:
        if venv_exists:
            print(f"Step 4/14: ✓ .venv exists — would verify with `{shown}`.")
        else:
            print(f"Step 4/14: would run `{shown}` (creates .venv + installs deps).")
        return True
    if venv_exists:
        print(f"Step 4/14: ✓ .venv exists — verifying deps with `{shown}`...")
    else:
        print(f"Step 4/14: running `{shown}` (creates .venv + installs deps)...")
    if not run_subprocess(cmd, cwd=REPO_ROOT, timeout=180):
        return False
    print("  ✓ Deps synced.")
    return True


def step_5_rust_optional(*, check_only: bool, with_rust: bool) -> bool:
    """Rust speed-up: optional, opt-in via --with-rust (#692: current text)."""
    if not with_rust:
        print("Step 5/14: ⏭  Rust speed-up skipped (optional; only for very large courses: "
              "--with-rust).")
        return True

    if check_only:
        print("Step 5/14: Rust speed-up requested via --with-rust (manual install).")
        return True

    print("Step 5/14: Rust speed-up requested via --with-rust")
    print()
    print("  Rust is installed by hand:")
    print("    1. Install Rust via rustup:")
    print("       curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh")
    print()
    print("    2. Activate Rust in your shell:")
    print("       source ~/.cargo/env")
    print()
    print("    3. Build canvas-toolbox Rust binaries:")
    print(f"       cd {REPO_ROOT / 'lib' / 'tools' / 'fix_override_recalc_rs'}")
    print("       cargo build --release")
    print()
    return True


def step_6_playwright(*, auto_yes: bool, check_only: bool, skip: bool,
                      mode: str = "maintainer") -> bool:
    if skip:
        print("Step 6/14: ⏭ skipped via --skip-playwright.")
        return True
    if mode == "adopter":
        # #692: downloaded the first time a task needs it (grader_follow_share_url).
        print("Step 6/14: ⏭ the browser for shared AI chat links (~300 MB) is downloaded "
              "the first time a task needs it.")
        return True
    if is_playwright_chromium_installed():
        print("Step 6/14: ✓ Playwright Chromium already installed — skipping.")
        return True
    if check_only:
        print("Step 6/14: would run `uv run playwright install chromium` (~300 MB).")
        return True
    if not prompt_y_n(
        "Step 6/14: Playwright Chromium not detected. Install (~300 MB)? Required by "
        "grader_follow_share_url for ChatGPT/Gemini share URL parsing.",
        auto_yes=auto_yes,
    ):
        print("  ⚠ Skipped. Share-URL parsing won't work until installed.")
        return True  # non-fatal
    print("  Installing Chromium...")
    if not run_subprocess(["uv", "run", "playwright", "install", "chromium"],
                          cwd=REPO_ROOT, timeout=300):
        return False
    print("  ✓ Chromium installed.")
    return True


def step_7_pre_commit(*, auto_yes: bool, check_only: bool, mode: str = "maintainer") -> bool:
    if mode == "adopter":
        # #692: the commit checks (ruff, actionlint) are for changing the toolkit.
        print("Step 7/14: ⏭ commit checks are for changing the toolkit — skipped.")
        return True
    if is_pre_commit_installed():
        print("Step 7/14: ✓ pre-commit hook already installed — skipping.")
        return True
    if check_only:
        print("Step 7/14: would run `uv run python scripts/install_hooks.py` from the repo root.")
        return True
    if not prompt_y_n(
        "Step 7/14: pre-commit hook not installed. Install it (ruff + actionlint "
        "run on every commit)?",
        auto_yes=auto_yes,
    ):
        print("  ⚠ Skipped.")
        return True  # non-fatal
    if not run_subprocess(["uv", "run", "python", "scripts/install_hooks.py"],
                          cwd=REPO_ROOT, timeout=60):
        return False
    print("  ✓ pre-commit hook installed.")
    return True


def step_8_canvas_smoke(*, cwd: Path, check_only: bool, popup: bool = False) -> bool:
    env_path = cwd / ".env"
    env_vars = read_env_file(env_path)
    token = env_vars.get("CANVAS_API_TOKEN", "")
    base_url = env_vars.get("CANVAS_BASE_URL", "")
    token_in_env_file = bool(token)
    if not token or not base_url:
        # #685: the token usually lives in the token file (the popup saves it there).
        resolved = _resolved_credentials(cwd)
        token = token or resolved.get("CANVAS_API_TOKEN", "")
        base_url = base_url or resolved.get("CANVAS_BASE_URL", "")
    if not token or not base_url:
        print("Step 8/14: ⚠ CANVAS_API_TOKEN or CANVAS_BASE_URL blank — cannot smoke-test.")
        return True
    if not base_url.startswith("http"):
        base_url = "https://" + base_url
    if check_only:
        print("Step 8/14: would hit GET " + base_url.rstrip('/') + "/api/v1/users/self (read-only).")
        return True
    print("Step 8/14: smoke-testing Canvas API...")
    ok, msg = smoke_test_canvas(token, base_url)
    if not ok:
        print("  ✗ Smoke test failed: " + msg)
        if token_in_env_file:
            print("    Check CANVAS_API_TOKEN + CANVAS_BASE_URL in " + str(env_path))
        else:
            # The token came from the token file: enter it again there, never in .env.
            if popup and msg.startswith("HTTP 401") and get_credentials(cwd, True):
                return True
            print("    The saved Canvas token or address didn't work. Enter the token again:")
            print(f"    {tool('cb_enter_token.py')} --popup --base-url <their Canvas address> (never in chat).")
        return False
    print("  ✓ Authenticated as " + msg + ".")
    return True


def step_9_surface_docs(*, mode: str) -> bool:
    print("Step 9/14: setup complete.")
    print()
    print("Next:")
    if mode == "adopter":
        print("  • Read AGENTS.md in the course folder: the toolkit's rules, then the course's own section")
    else:
        print("  • Read " + str(REPO_ROOT) + "/AGENTS.md — the rules for every session, and the skills")
    print("  • What the instructor can ask once setup finishes, in plain words:")
    print('      "Run a course health audit."  "Help me grade <assignment>."')
    print("      More: README → What you can ask your AI agent to do.")
    print("  • For grading workflows, see docs/grading-readme.md + lib/agents/canvas_grader.md")
    if mode == "adopter":
        print("  • Share back, no GitHub account needed: the instructor just says")
        print('      "report a bug: …", "suggest a feature: …" or "share this: …", and you file it')
        print("      (cb_report_bug.py / bin/cb-share). See .github/CONTRIBUTING.md.")
    else:
        print("  • [maintainer mode] share-back hints suppressed; you ARE the maintainer.")
    print()
    return True


def step_10_gitignore(*, course_root: Path, is_subdir: bool, mode: str,
                      check_only: bool) -> bool:
    """Create .gitignore at course root — every ADOPTER course needs this,
    nested or flat. Only the maintainer's own toolkit dev repo doesn't.

    FOUND FOR REAL (#317 follow-up): this used to gate on `is_subdir` alone,
    which meant a v2 FLAT adopter — "not nested" but very much a real course —
    was treated the same as the maintainer's own standalone dev checkout, and
    silently got no course .gitignore, no Canvas sync, no course content at
    all. The signal for "is this the maintainer's own repo" already existed
    (`mode`, from `detect_mode`) — it just wasn't being used here."""
    if mode == "maintainer":
        print("Step 10/14: ⏭  Maintainer mode — .gitignore not needed.")
        return True

    gitignore_path = course_root / ".gitignore"
    # `canvas-toolbox/` only applies in the NESTED layout — flat has no such
    # subfolder; cb_flatten.py already writes its own sentinel-delimited block
    # for the flattened toolkit files (283+ exact paths, never this blanket).
    nested_line = "canvas-toolbox/\n" if is_subdir else ""

    # Step 3 adds `.env` to .gitignore before writing the .env (#462), creating
    # it when missing; a file holding only that line is setup's own, so fill it
    # in (#693). Any other .gitignore is the course's: leave it alone.
    only_env = (gitignore_path.exists() and
                gitignore_path.read_text(encoding="utf-8").split() == [".env"])
    # A brand-new course folder gets the new folder names (#827): no .gitignore of
    # its own yet and no folder by an old name. A fresh clone of an existing course
    # has its committed .gitignore, so it keeps the names it has.
    new_names = ((not gitignore_path.exists() or only_env)
                 and not any((course_root / n).is_dir() for n in _folders.OLD.values()))
    names = _folders.NEW if new_names else _folders.OLD
    gitignore_content = f""".env
{nested_line}handoffs/
{names["canvas"]}/
{names["instructor"]}/
{names["text"]}/
.canvas/
grading/
quality_report.md
"""

    from _grading_area import describe, ensure_grading_area  # #653
    grading_line = describe(ensure_grading_area(course_root, apply=not check_only))

    if gitignore_path.exists() and not only_env:
        print(f"Step 10/14: ✓ .gitignore exists at {gitignore_path} — skipping.")
        print(f"  {grading_line}")
        return True

    if check_only:
        print(f"Step 10/14: would create .gitignore at {gitignore_path}")
        if new_names:
            print("  and the folders " + ", ".join(f"{_folders.NEW[k]}/" for k in
                                                  ("canvas", "text", "instructor")))
        print(f"  {grading_line}")
        return True

    gitignore_path.write_text(gitignore_content, encoding="utf-8")
    print(f"  ✓ Created .gitignore at {gitignore_path}")
    if new_names:
        _folders.make_new_folders(course_root)
        print(f"  ✓ Made {_folders.NEW['canvas']}/ (Canvas's copy, don't edit), "
              f"{_folders.NEW['text']}/ (the pages you edit) and "
              f"{_folders.NEW['instructor']}/ (your own files, never sent by a course update)")
    print(f"  {grading_line}")
    return True


def step_11_canvas_sync(*, course_root: Path, is_subdir: bool, mode: str,
                        check_only: bool) -> bool:
    """Run canvas-sync --pull to populate course/ directory — every ADOPTER
    course needs this, nested or flat (see step_10's docstring for why the
    gate is on `mode`, not `is_subdir`)."""
    if mode == "maintainer":
        print("Step 11/14: ⏭  Maintainer mode — canvas-sync skipped.")
        print("          Run manually: uv run python lib/tools/canvas_sync.py --pull")
        return True

    if not course_id_known(course_root):
        # #686: nothing asked for it before; say what to do rather than fail the pull.
        if check_only:
            print("Step 11/14: would ask which Canvas course this folder is for (none set yet).")
            return True
        print("Step 11/14: ⚠ this folder doesn't say which Canvas course it's for yet.")
        print("    NEXT STEP — FOR THE AGENT, NOT THE INSTRUCTOR:")
        _print_course_id_ask(indent="      ", number="1")
        print(f"      2. {again()}")
        return False

    if check_only:
        print("Step 11/14: would run canvas-sync --pull from course root")
        return True

    print("Step 11/14: Running canvas-sync --pull to fetch course data...")
    sync_tool = REPO_ROOT / "lib" / "tools" / "canvas_sync.py"

    if not run_subprocess(
        ["uv", "run", "--project", str(REPO_ROOT), "python", str(sync_tool), "--pull"],
        cwd=course_root,
        timeout=300
    ):
        print("  ⚠ canvas-sync failed (check .env has CANVAS_COURSE_ID)")
        return False

    print(f"  ✓ Course data synced to {_folders.names_quiet(course_root)['canvas']}/")
    return True


def step_12_generate_agents_md(*, course_root: Path, is_subdir: bool, mode: str,
                               check_only: bool) -> bool:
    """Generate course-specific AGENTS.md content — every ADOPTER course needs
    this, nested or flat, but the SHAPE differs:

    Nested (#705): the course folder's AGENTS.md is a copy of the toolkit's
    constitution (course_agents_md), then the course's own section; an older
    file becomes that section, after a backup. Also links `.venv` to the
    toolkit's environment, so tools run from the course folder.

    Flat: ONE file. cb_flatten.py's own apply_agents_md_step() already writes
    the merged AGENTS.md — constitution + the same shared course-half, via
    default_course_content(flat=True) — as part of ITS apply, before cb_init
    ever runs. There is no separate stub to create; this step only confirms
    that happened, or tells the operator to run cb_flatten.py first if not.

    FOUND FOR REAL (#317 follow-up): the flat case used to be silently skipped
    entirely (gated on `is_subdir`, conflating "not nested" with "maintainer's
    own dev repo" — see step_10's docstring), which combined with the missing
    course-half in cb_flatten's own fresh write (also fixed) meant a fresh flat
    course's AGENTS.md was canvas-toolbox's own constitution, unmodified — its
    OWN sections for changing it, describing the toolkit's
    development, not the course."""
    if mode == "maintainer":
        print("Step 12/14: ⏭  Maintainer mode — AGENTS.md generation skipped.")
        return True

    agents_md_path = course_root / "AGENTS.md"

    if not is_subdir:
        # Flat: cb_flatten.py owns this file. Confirm, don't duplicate.
        if agents_md_path.exists():
            print(f"Step 12/14: ✓ AGENTS.md exists at {agents_md_path} "
                  "(written by cb_flatten.py) — skipping.")
            return True
        print(f"Step 12/14: ✗ AGENTS.md missing at {agents_md_path}.")
        print("    ↳ Run `uv run python lib/tools/cb_flatten.py --apply` first — "
              "it owns AGENTS.md in a flat-layout course, cb-init does not "
              "generate it directly here.")
        return check_only  # advisory in --check; a real failure otherwise

    # #705: the course folder's AGENTS.md holds the toolkit's rules (every AI tool
    # loads the AGENTS.md where it opens; none follows a pointer), then the
    # course's own section. An older file becomes that section, after a backup.
    from course_agents_md import (describe, describe_venv, ensure_nested_agents_md,
                                  ensure_venv_link, size_warning)
    status = ensure_nested_agents_md(course_root, REPO_ROOT, __version__, apply=not check_only)
    print(f"Step 12/14: the course folder's AGENTS.md: {describe(status)}")
    from course_agents_md import (CODEX_DOC_LIMIT, describe_codex_doc_limit,
                                  describe_codex_reviewer, ensure_codex_doc_limit,
                                  ensure_codex_reviewer)
    if line := describe_codex_reviewer(  # #1049
            ensure_codex_reviewer(course_root, apply=not check_only)):
        print(f"  {line}")
    codex_limit = ensure_codex_doc_limit(course_root, apply=not check_only)  # #847
    if line := describe_codex_doc_limit(codex_limit):
        print(f"  {line}")
    warning = size_warning(course_root,
                           CODEX_DOC_LIMIT if codex_limit == "would be added" else None)
    if warning:
        print(warning)
    venv = ensure_venv_link(course_root, REPO_ROOT, apply=not check_only)
    print(f"  Running tools from the course folder: {describe_venv(venv)}")
    if check_only:
        return True

    # Claude Code does NOT read AGENTS.md — it reads CLAUDE.md / .claude/CLAUDE.md.
    # Without this shim the file we just wrote never reaches a session. Imported
    # here rather than at module scope because cb_update imports THIS module.
    from cb_update import (CLAUDE_SHIM, SKILL_RUNTIMES, SKILLS, drop_builder_links, ensure_gitignore,
                           install_claude_shim, install_skill_symlinks, plan_claude_shim,
                           plan_skill_symlinks)
    drop_builder_links(REPO_ROOT)
    # #706: the skills, for every AI tool (.claude/skills and .agents/skills).
    for runtime in SKILL_RUNTIMES:
        plan = plan_skill_symlinks(course_root, REPO_ROOT.name, SKILLS, runtime)
        done = install_skill_symlinks(plan, apply=True)
        ok = sum(st in ("present", "linked", "copied") for _, st in done)
        print(f"  ✓ skills in {runtime}/skills/: {ok} of {len(SKILLS)}")
    ensure_gitignore(course_root, SKILLS, apply=True)
    link, rel = plan_claude_shim(course_root)
    status = install_claude_shim(link, rel, apply=True)
    print(f"  ✓ {CLAUDE_SHIM} → {rel} ({status}) — Claude Code reads CLAUDE.md, "
          f"not AGENTS.md")
    return True


def step_13_handoffs(*, course_root: Path, is_subdir: bool, with_handoffs: bool, check_only: bool) -> bool:
    """Create handoffs/ directory (opt-in via --with-handoffs, dev/power-user feature)."""
    if not with_handoffs:
        print("Step 13/14: ⏭  --with-handoffs not provided — skipping handoffs/ creation.")
        print("          This is a dev/power-user feature for AI session tracking.")
        return True

    if not is_subdir:
        print("Step 13/14: ⚠  --with-handoffs requires subdirectory mode (course root context).")
        return True

    handoffs_dir = course_root / "handoffs"

    if handoffs_dir.exists():
        print(f"Step 13/14: ✓ handoffs/ exists at {handoffs_dir} — skipping.")
        return True

    if check_only:
        print(f"Step 13/14: would create handoffs/ at {handoffs_dir}")
        return True

    handoffs_dir.mkdir(exist_ok=True)
    readme = handoffs_dir / "README.md"
    readme.write_text("""# Handoffs

AI agent session handoff notes (GITIGNORED).

Each session creates a timestamped markdown file documenting:
- What was accomplished
- Decisions made
- Context for next session

These files are for human review and cross-session continuity.
""", encoding="utf-8")

    print(f"  ✓ Created handoffs/ at {handoffs_dir}")
    return True


def step_15_grading(*, course_root: Path, check_only: bool, with_grading: bool) -> bool:
    """Optional (--grading): run grader_setup so the course is ready to grade at
    install time (#440). Imported lazily — grader_setup pulls in cb_flatten, which
    imports this module."""
    if not with_grading:
        return True
    print()
    print("Step 15 (optional, --grading): grading setup")
    from grader_setup import run
    return run(course_root, apply=not check_only) == 0


def step_14_slash_commands(*, course_root: Path, check_only: bool) -> bool:
    """Copy slash commands from scaffold/.claude/commands/ to course .claude/commands/."""
    target_dir = course_root / ".claude" / "commands"
    scaffold_dir = REPO_ROOT / "scaffold" / ".claude" / "commands"

    # Check if target has expected files (idempotent check)
    expected_files = ["sync.md", "audit.md", "quality-check.md", "blueprint-sync.md",
                      "validate-blueprint.md", "module-settings.md", "tools.md"]

    if target_dir.exists() and all((target_dir / f).exists() for f in expected_files):
        print(f"Step 14/14: ✓ Slash commands exist at {target_dir} — skipping.")
        # #653: the guardian hook on every run, not only when commands are copied.
        _install_guardian_hook(course_root=course_root, check_only=check_only)
        _install_allow_learning_hook(course_root=course_root, check_only=check_only)
        return True

    if check_only:
        print(f"Step 14/14: would copy slash commands from {scaffold_dir} to {target_dir}")
        return True

    # Create target directory if needed
    target_dir.mkdir(parents=True, exist_ok=True)

    # Copy all command files from scaffold
    copied_count = 0
    for cmd_file in scaffold_dir.glob("*.md"):
        shutil.copy2(cmd_file, target_dir / cmd_file.name)
        copied_count += 1

    print(f"  ✓ Copied {copied_count} slash commands to {target_dir}")

    _install_guardian_hook(course_root=course_root, check_only=check_only)
    _install_allow_learning_hook(course_root=course_root, check_only=check_only)
    if (course_root / "canvas-toolbox").is_dir():   # nested; flat gets it from cb_flatten
        print(f"  GLOSSARY-MAP.md: "
              f"{ensure_glossary_map(course_root, 'canvas-toolbox', apply=True)}")
    return True


def _install_allow_learning_hook(*, course_root: Path, check_only: bool) -> None:
    """The counting hook that offers to remember one tool at a time (#559), for Claude
    Code and Codex. Nested layout only here; flat gets it from cb_flatten."""
    if not (course_root / "canvas-toolbox" / "lib" / "tools" / "allow_learning.py").is_file():
        return
    from allow_learning import describe_hooks, ensure_hooks
    print(f"  {describe_hooks(ensure_hooks(course_root, 'canvas-toolbox', apply=not check_only))}")
    from allow_learning import describe_codex_asks, ensure_codex_asks  # #782
    if line := describe_codex_asks(ensure_codex_asks(course_root, apply=not check_only, toolkit_subdir='canvas-toolbox')):
        print(f"  {line}")


def _install_guardian_hook(*, course_root: Path, check_only: bool) -> None:
    """Wire the grade-guardian PreToolUse hook into the course repo's
    `.claude/settings.json` (issue #213). Idempotent + non-clobbering: merges into
    an existing settings.json, leaves it alone if the hook is already present, and
    refuses to overwrite a settings.json it can't parse."""
    if _ensure_guardian_hook is None:
        return  # pre-sync / partial vendored env — skip quietly

    # Only wire the hook if the vendored guardian actually exists at the path the
    # hook will use. In standalone canvas-toolbox (the toolkit IS the root, not a
    # `<root>/canvas-toolbox/` subdir) that path doesn't exist — installing there
    # gave a hook that pointed at `<root>/canvas-toolbox/canvas-toolbox/…` and
    # bricked the session. The hook command also fails open now, but not installing
    # a known-broken hook is the cleaner fix.
    guardian = course_root / "canvas-toolbox" / "lib" / "tools" / "grade_guardian.py"
    if not guardian.is_file():
        print("  ⏭  grade-guardian hook skipped — no vendored "
              "canvas-toolbox/lib/tools/grade_guardian.py under this root "
              "(standalone or non-course layout).")
        return

    settings_path = course_root / ".claude" / "settings.json"
    try:
        existing = json.loads(settings_path.read_text(encoding="utf-8")) if settings_path.exists() else {}
    except (OSError, json.JSONDecodeError):
        print(f"  ⚠  {settings_path} exists but isn't valid JSON — not touching it. "
              "Add the grade_guardian PreToolUse hook manually (see docs/grading_enforcement_A3.md).")
        return

    new_settings, changed = _ensure_guardian_hook(existing)
    if not changed:
        print("  ✓ grade-guardian hook already present in .claude/settings.json")
        return
    if check_only:
        print(f"  would wire the grade-guardian PreToolUse hook into {settings_path}")
        return

    settings_path.parent.mkdir(parents=True, exist_ok=True)
    settings_path.write_text(json.dumps(new_settings, indent=2) + "\n", encoding="utf-8")
    print(f"  ✓ Wired grade-guardian PreToolUse hook into {settings_path} (blocks direct "
          "Canvas grade writes; grades must go through grader_push.py — #213)")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

USER_GROUP = ("https://engage.cloud.microsoft/main/org/byui.edu/groups/"
              "eyJfdHlwZSI6Ikdyb3VwIiwiaWQiOiIyMTA0Nzg5NDQ4MzUxNzQ0In0")


def install_command(course: tuple[str, str] | None) -> str:
    scripts = "https://raw.githubusercontent.com/chaz-clark/canvas-toolbox/main/scripts/install."
    given = (f"{course[1]}/courses/{course[0]}" if course[1] else course[0]) if course else ""
    if platform.system() == "Windows":
        first = f"Set-Item env:CB_COURSE '{given}'; " if given else ""
        return f'powershell -NoProfile -ExecutionPolicy Bypass -Command "{first}irm {scripts}ps1 | iex"'
    return f"curl -fsSL {scripts}sh | bash" + (f" -s -- '{given}'" if given else "")


def copied_into_course_folder(repo_root: Path) -> bool:
    """The whole repo in the folder the instructor opened: what an AI tool does with
    `setup <the repo's address>` before it reads anything (#1111). A flat course folder has no
    starter/, and a development worktree's .git is a file."""
    return (repo_root.name != "canvas-toolbox" and (repo_root / "starter").is_dir()
            and not (repo_root / ".git").is_file())


def _has_toolkit_rules(course_root: Path) -> bool:
    rules = course_root / "AGENTS.md"
    from merge_cleanup import COURSE_MARKER
    return rules.is_file() and COURSE_MARKER in rules.read_text(encoding="utf-8", errors="replace")


def is_byui(base_url: str) -> bool:
    """The user group opens only with a BYU-Idaho sign-in, so only they are invited."""
    host = (urlparse(base_url if "//" in base_url else "//" + base_url).hostname or "").lower()
    return host == "byui.instructure.com" or host == "byui.edu" or host.endswith(".byui.edu")


def print_welcome(base_url: str, grading: bool) -> None:
    """What the agent says when a new course folder is ready (#1111)."""
    print("    NEXT STEP — FOR THE AGENT, NOT THE INSTRUCTOR:")
    print("      1. Tell the instructor the course's name, that it's in this folder" +
          (" and ready to grade," if grading else ","))
    print("         and ask if it's the right course. If not, start again in a new, empty folder.")
    n = 2
    if is_byui(base_url):
        print("      2. Ask them to join the Canvas Toolbox user group in Teams, in these words:")
        print('         "Connect directly with Chaz Clark and ask any questions you want."')
        print("         Give them this link, and on a yes open it in their browser:")
        print("         " + USER_GROUP)
        n = 3
    print(f"      {n}. Ask them to close their editor (VS Code, for example) completely and open this")
    print("         same folder again, and to say yes if it asks whether to trust it. The")
    print("         safeguards for grades and student names load then.")
    print(f'      {n + 1}. Give them two things to type next: "Run a course health audit" and "Help me')
    print('         grade <an assignment>".')


def main() -> int:
    force_utf8_console()  # Fix issue #123 — Windows cp1252 console crash on glyph output

    parser = argparse.ArgumentParser(
        description=(
            "One-command bootstrap for canvas-toolbox. Detects state, "
            "installs uv + Python + deps + Playwright + pre-commit hooks, "
            "smoke-tests your Canvas API token, surfaces the docs."
        ),
    )
    parser.add_argument("--version", action="version", version="%(prog)s " + __version__)
    parser.add_argument(
        "--mode", choices=["maintainer", "adopter"], default=None,
        help=("Default: auto-detected (adopter when a course folder surrounds "
              "the toolkit clone; else maintainer iff the toolkit's origin is "
              "chaz-clark/canvas-toolbox). "
              "Pass explicitly to override detection — e.g. force --mode "
              "adopter while testing adopter-facing behavior from a "
              "maintainer checkout."),
    )
    parser.add_argument(
        "--yes", "-y", action="store_true",
        help="Skip all prompts; accept defaults. For CI / Codespaces / scripted runs.",
    )
    parser.add_argument(
        "--check", action="store_true",
        help="Show what each step WOULD do, without writing anything.",
    )
    parser.add_argument(
        "--skip-playwright", action="store_true",
        help="Skip the Playwright Chromium download (~300 MB). Use in CI or "
             "when share-URL parsing isn't needed.",
    )
    parser.add_argument(
        "--with-rust", action="store_true",
        help="Show how to install Rust and build the optional high-performance "
             "binaries (10-100x faster on very large courses).",
    )
    parser.add_argument(
        "--with-handoffs", action="store_true",
        help="Create handoffs/ directory and course-level AGENTS.md for AI session tracking. "
             "Optional: most users don't need this (dev/power-user feature).",
    )
    parser.add_argument(
        "--grading", action="store_true",
        help="Also get the course ready to grade: guardian hook, grading/ folder, "
             "de-id master. Same as running grader_setup.py --apply (#440).",
    )
    parser.add_argument(
        "--course", type=parse_course, metavar="NUMBER_OR_LINK",
        help="The Canvas course this folder is for: its number, or its link (#1111).",
    )
    parser.add_argument(
        "--popup", action="store_true",
        help="When Canvas needs a token, open the token popup and wait for it, "
             "instead of stopping (#1111).",
    )
    args = parser.parse_args()
    if args.popup and copied_into_course_folder(REPO_ROOT):
        print("Setup stopped: the toolkit was copied straight into this folder, " + str(REPO_ROOT) + ".")
        print("A course folder keeps it in a folder of its own inside, canvas-toolbox/.")
        print("AGENT: run this from the same folder; it moves the copy there and sets up: " + install_command(args.course))
        return 1

    cwd = Path.cwd()
    print()
    print("=== canvas-toolbox cb-init v" + __version__ + " ===")
    print("    cwd:       " + str(cwd))
    print("    repo root: " + str(REPO_ROOT))
    health, health_msg = clone_health(REPO_ROOT)
    if health != "ok":
        print("    ⚠ toolkit clone: " + health + " — updates will fail. " + health_msg)

    # Mode resolution — an explicit --mode always wins (e.g. forcing adopter
    # mode while testing from a maintainer checkout); auto-detection is the
    # default when no flag is given, not just a printed hint. FOUND FOR REAL
    # in code review (#345): steps 10-12 now gate real writes on `mode`
    # (fixing the is_subdir conflation bug), but `mode` was still resolving
    # to args.mode's old default ("adopter") whenever no flag was passed —
    # so running cb_init.py with no flags in canvas-toolbox's OWN checkout
    # silently ran adopter steps (Canvas sync, course AGENTS.md, course
    # .gitignore) against the toolkit's own repo. Auto-detection was already
    # computed correctly; it just was never made authoritative.
    # #689: the toolkit's own origin (not the cwd's), and never maintainer
    # with a course folder around it, however setup was started.
    remote = get_git_remote_origin(REPO_ROOT)
    detected = detect_mode(remote, REPO_ROOT, course_folder_around(REPO_ROOT))
    if args.mode is not None:
        mode = args.mode
        if mode != detected:
            print("    mode:      " + mode + " (override — auto-detected: " + detected + ")")
        else:
            print("    mode:      " + mode)
    else:
        mode = detected
        print("    mode:      " + mode + " (auto-detected)")
        if mode == "maintainer":
            print("               AGENT: if " + str(REPO_ROOT.parent) + " is the instructor's "
                  "course folder, run setup again with --mode adopter.")
    if args.check:
        print("    --check:   no writes will occur")
    print()

    step_funcs = [
        lambda: step_1_install_uv(auto_yes=args.yes, check_only=args.check),
        lambda: step_2_install_python(auto_yes=args.yes, check_only=args.check),
        lambda: step_3_env_stub(course_root=COURSE_ROOT, auto_yes=args.yes, check_only=args.check,
                                mode=mode, course=args.course, popup=args.popup),
        lambda: step_4_uv_sync(auto_yes=args.yes, check_only=args.check, mode=mode),
        lambda: step_5_rust_optional(check_only=args.check, with_rust=args.with_rust),
        lambda: step_6_playwright(
            auto_yes=args.yes, check_only=args.check, skip=args.skip_playwright, mode=mode,
        ),
        lambda: step_7_pre_commit(auto_yes=args.yes, check_only=args.check, mode=mode),
        lambda: step_8_canvas_smoke(cwd=COURSE_ROOT, check_only=args.check, popup=args.popup),
        lambda: step_9_surface_docs(mode=mode),
        lambda: step_10_gitignore(course_root=COURSE_ROOT, is_subdir=IS_SUBDIRECTORY, mode=mode, check_only=args.check),
        lambda: step_11_canvas_sync(course_root=COURSE_ROOT, is_subdir=IS_SUBDIRECTORY, mode=mode, check_only=args.check),
        lambda: step_12_generate_agents_md(course_root=COURSE_ROOT, is_subdir=IS_SUBDIRECTORY, mode=mode, check_only=args.check),
        lambda: step_13_handoffs(course_root=COURSE_ROOT, is_subdir=IS_SUBDIRECTORY, with_handoffs=args.with_handoffs, check_only=args.check),
        lambda: step_14_slash_commands(course_root=COURSE_ROOT, check_only=args.check),
        lambda: step_15_grading(course_root=COURSE_ROOT, check_only=args.check, with_grading=args.grading),
    ]

    # Kept until setup finishes, so a run that stops late still ends with the welcome.
    unfinished = REPO_ROOT / ".git" / "cb-setup-unfinished"
    new_folder = mode == "adopter" and (unfinished.exists() or not _has_toolkit_rules(COURSE_ROOT))
    if new_folder and not args.check and unfinished.parent.is_dir():
        with contextlib.suppress(PermissionError):  # a step says so if it's refused too
            unfinished.touch()
    for fn in step_funcs:
        try:
            ok = fn()
        except NoOneToAnswer:
            print_needs_a_yes()
            print()
            print("Setup stopped. Do what the message above says, then: " + again())
            return 1
        except PermissionError as e:
            print(f"  ✗ This computer didn't let setup write {e.filename}.")
            print("    AGENT: this is usually your sandbox. Ask to run setup outside it. " + again())
            return 1
        if not ok and not args.check:
            # Normal-mode failure: stop. In --check mode, continue so the
            # operator sees the full plan.
            print()
            print("Setup stopped. Do what the message above says, then: " + again())
            return 1

    print()
    print("✓ cb-init complete.")
    if new_folder and not args.check:
        unfinished.unlink(missing_ok=True)
        print_welcome(_resolved_credentials(COURSE_ROOT).get("CANVAS_BASE_URL", ""), args.grading)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""cb_update.py — the "cb re-init": bring an OLD course-repo init current.

cb_init bootstraps a NEW course repo. But a `git pull` only refreshes the vendored
toolkit code — it can't update a consumer's own course-root files, and it can't make
new toolkit standards active. So repos initialized months ago drift: the field audit
found the six operating-mode skills active in **0 of 9** consumer repos, and a stale
grading-protocol pointer (to a since-renamed heading) in **6 of 9**.

cb_update closes that gap idempotently and NON-destructively:

  1. Skills — symlink `<course-root>/.claude/skills/<skill>` → the vendored
     `canvas-toolbox/.claude/skills/<skill>` for each toolkit skill, so Claude Code
     discovers them at the course root (it only looks there, not in the vendored
     subdir) AND they auto-track future `git pull`s (a symlink, not a copy that
     drifts). A course's own same-named skill is left untouched.
  2. Pointer — refresh the sentinel-delimited canvas-toolbox pointer block in the
     course AGENTS.md (constitution + skills index), healing a stale block in place
     without touching surrounding course-specific content.
  3. Version — report the vendored toolkit version and nudge `git pull` if it looks
     behind.

Dry-run by default; --apply writes. Run from the course root (or its
canvas-toolbox/ subdir). `--pull` first `git pull`s the vendored toolkit (in the
right repo) then updates — the one-command "update canvas-toolbox" so agents stop
hand-typing `cd` + `git pull` into the wrong repo.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

try:
    from _env_loader import force_utf8_console
except ImportError:
    def force_utf8_console() -> None:
        pass

try:
    from __toolbox_version__ import __version__
except ImportError:
    __version__ = "0.0.0+unknown"

from cb_init import detect_course_context, REPO_ROOT
from clone_health import clone_health
try:
    from _allow_rules import ensure_allow_rules, explain as explain_allow_rules
except ImportError:
    # _allow_rules needs pyyaml + jsonschema. Everything else cb_update does is
    # standard library, so a nested course Python without them must still finish
    # the update rather than crash after --pull moved the toolkit forward (#560).
    ensure_allow_rules = explain_allow_rules = None
from glossary_map import ensure_glossary_map
from _update_ping import report_update, status_lines, version_of
import _own_rules_check
import _whats_new
from sync_grading_protocol import inject_grading_pointer

try:
    from grade_guardian import ensure_hook as _ensure_guardian_hook
    from grade_guardian import zone2_summary as _zone2_summary
    from grade_guardian import load_zone2 as _load_zone2
    from grade_guardian import compile_zone2 as _compile_zone2
    from grade_guardian import load_zone2_exempt as _load_zone2_exempt
    from grade_guardian import _ZONE2_EXTRA_FILE, _ZONE2_LEGACY_FILE
except ImportError:
    _ensure_guardian_hook = None
    _zone2_summary = _load_zone2 = _compile_zone2 = _load_zone2_exempt = None
    _ZONE2_EXTRA_FILE = ".claude/local_only.txt"
    _ZONE2_LEGACY_FILE = ".claude/ferpa_zone2.txt"

try:
    from ferpa_pre_push import ensure_pre_push_hook as _ensure_pre_push
except ImportError:
    _ensure_pre_push = None

try:
    from _env_loader import GLOBAL_CONFIG as _GLOBAL_CONFIG
    from _env_loader import global_config_problems as _global_problems
except ImportError:
    _GLOBAL_CONFIG = Path.home() / ".canvas" / "config"
    _global_problems = None

SKILLS = ["grading", "course-build", "audit", "accommodations", "ferpa-deid",
          "title-iv", "voicing", "improve", "scheduled-peer-review", "printing",
          "planning-interview"]
# #706: Claude Code (and Copilot, Cline) read .claude/skills; Codex, Copilot and
# Antigravity read .agents/skills. The toolkit ships both (generate_adapters.py).
SKILL_RUNTIMES = (".claude", ".agents")


def plan_skill_symlinks(course_root: Path, toolkit_subdir: str,
                        skills: list[str], runtime: str = ".claude") -> list[tuple[Path, str]]:
    """(link_path, relative_target) for each skill — pure, testable."""
    skills_root = course_root / runtime / "skills"
    out = []
    for s in skills:
        link = skills_root / s
        target_abs = course_root / toolkit_subdir / runtime / "skills" / s
        out.append((link, os.path.relpath(target_abs, skills_root)))
    return out


_MARKER = ".cb_managed"  # dropped in a Windows copy so re-runs know it's ours to refresh


def _managed_copy(link: Path) -> bool:
    """True if `link` is a real dir we previously copied (Windows symlink fallback) —
    so a re-run REFRESHES it instead of mistaking it for a course-owned skill."""
    return link.is_dir() and not link.is_symlink() and (link / _MARKER).is_file()


def drop_builder_links(toolkit: Path) -> None:
    """#1058: a course folder's copy of the toolkit never offers the builder skills
    (scripts/builder_skills.py --link), even if they were linked before it became one."""
    for runtime in SKILL_RUNTIMES:
        for link in (toolkit / runtime / "skills").glob("*"):
            if link.is_symlink() and "builder-skills" in Path(os.readlink(link)).parts:
                link.unlink()


def install_skill_symlinks(plan: list[tuple[Path, str]], apply: bool) -> list[tuple[str, str]]:
    """Create/refresh each skill link. Never clobbers a course-OWNED real dir (one
    without our marker). Returns [(skill, status)] where status ∈ present/
    would-install/linked/copied/skip-course-owns/missing-target."""
    results = []
    for link, rel in plan:
        name = link.name
        if link.is_symlink() and os.readlink(link) == rel:
            results.append((name, "present"))
            continue                                   # correct symlink — done
        if link.exists() and not link.is_symlink() and not _managed_copy(link):
            results.append((name, "skip-course-owns"))  # real dir, no marker — theirs
            continue
        # absent, a stale/wrong symlink, or OUR prior copy → (re)install
        if not apply:
            results.append((name, "would-install"))
            continue
        link.parent.mkdir(parents=True, exist_ok=True)
        if link.is_symlink() or (link.exists() and not link.is_dir()):
            link.unlink()
        elif link.is_dir():
            shutil.rmtree(link, ignore_errors=True)   # our stale copy
        try:
            link.symlink_to(rel)
            results.append((name, "linked"))
        except OSError:
            # Windows / no-symlink-permission fallback: copy + mark it ours.
            target = (link.parent / rel).resolve()
            if target.is_dir():
                shutil.copytree(target, link)
                (link / _MARKER).write_text(
                    "Managed by cb_update (Windows copy fallback); refreshed on re-run.\n",
                    encoding="utf-8")
                results.append((name, "copied"))
            else:
                results.append((name, "missing-target"))
    return results


# ---------------------------------------------------------------------------
# The CLAUDE.md shim — without it the constitution never loads
# ---------------------------------------------------------------------------

CLAUDE_SHIM = ".claude/CLAUDE.md"

_SHIM_MARKER = ("<!-- cb_managed: generated copy of AGENTS.md — "
                "edit AGENTS.md, not this file -->")


def plan_claude_shim(course_root: Path) -> tuple[Path, str]:
    """(link_path, relative_target) for the CLAUDE.md shim — pure, testable."""
    link = course_root / ".claude" / "CLAUDE.md"
    target_abs = course_root / "AGENTS.md"
    return link, os.path.relpath(target_abs, link.parent)


def _managed_shim(link: Path) -> bool:
    """True if `link` is a real FILE this tool previously wrote (the Windows
    symlink fallback), so a re-run REFRESHES it instead of mistaking it for a
    course-owned CLAUDE.md.

    Skills mark a copied DIRECTORY with a marker file inside it. A copied *file*
    has nowhere to put one, so the marker rides in its first line — which also
    tells anyone who opens it that edits belong in AGENTS.md."""
    if link.is_symlink() or not link.is_file():
        return False
    try:
        with link.open(encoding="utf-8") as fh:
            return _SHIM_MARKER in fh.readline()
    except OSError:
        return False


def install_claude_shim(link: Path, rel: str, apply: bool) -> str:
    """Point `.claude/CLAUDE.md` at `../AGENTS.md`.

    WHY THIS EXISTS
      Claude Code does not read `AGENTS.md`. It reads `CLAUDE.md` or
      `.claude/CLAUDE.md` — Anthropic's own docs, and measured directly on
      2.0.37 (agent_instruction_files_knowledge.md carries the probe table).
      A repo whose only instruction file is AGENTS.md hands Claude Code
      NOTHING, silently, with no warning. 23 repos here were in that state.

      A symlink keeps one real file: AGENTS.md stays the source of truth and
      keeps its tool-agnostic name for the 20+ tools that read it natively.
      Nothing is duplicated, so nothing can drift.

      NOT an `@AGENTS.md` import — that is widely suggested and does NOT expand
      at project level (only the global ~/.claude/CLAUDE.md does). Measured.

    Returns present/would-install/linked/copied/skip-course-owns/missing-target,
    matching install_skill_symlinks()."""
    if link.is_symlink() and os.readlink(link) == rel:
        return "present"
    if link.exists() and not link.is_symlink() and not _managed_shim(link):
        return "skip-course-owns"          # a real, hand-written CLAUDE.md — theirs
    if not (link.parent.parent / "AGENTS.md").is_file():
        return "missing-target"
    if not apply:
        return "would-install"

    link.parent.mkdir(parents=True, exist_ok=True)
    if link.is_symlink() or link.exists():
        link.unlink()                      # stale/wrong symlink, or our prior copy
    try:
        link.symlink_to(rel)
        return "linked"
    except OSError:
        # Windows / no-symlink-permission fallback: copy, marked so we refresh it.
        src = (link.parent / rel).resolve()
        link.write_text(_SHIM_MARKER + "\n\n" + src.read_text(encoding="utf-8"),
                        encoding="utf-8")
        return "copied"


_BLANKET = ".claude/skills/"   # what we used to write — too broad (see below)
_GI_HEADER = "# canvas-toolbox — what this tool creates (skills + the CLAUDE.md shim)"


def ensure_gitignore(course_root: Path, skills: list[str], apply: bool) -> str:
    """Gitignore the toolkit's OWN skills by name — never the whole directory.

    The symlinks/copies point at the gitignored vendored toolkit and are re-created
    by this tool, so they shouldn't be committed. But `install_skill_symlinks()`
    already knows a course can own a skill of its own in that same folder
    (`skip-course-owns`), and the old blanket `.claude/skills/` line gitignored those
    too. Quietly: .gitignore doesn't affect tracked files, so nothing broke at apply
    time — it bit the NEXT course-owned skill added, which `git add -A` and
    `git status` then silently skipped (#271, #272).

    Ignoring `SKILLS` by name makes the ignore set exactly what this tool creates, so
    a course-owned skill is protected by construction.

    **NO TRAILING SLASH on the emitted lines.** In gitignore a trailing slash matches
    DIRECTORIES ONLY, and what this tool creates is a *symlink* — which git treats as
    a file. 1.14.1 shipped `.claude/skills/<s>/` and so matched nothing it creates:
    every toolkit skill flipped to untracked on migration, and a `git add -A` would
    have committed symlinks pointing into the gitignored vendored toolkit (#277). A
    slashless pattern matches both the symlink AND the real directory of the Windows
    copy fallback, so it stays correct on either path. Tests assert against real git,
    on a real symlink — a pattern-only assertion cannot see this class of bug.

    Returns present/would-add/added/would-migrate/migrated ("migrate" = legacy lines
    were replaced in place: 1.13-and-earlier's blanket `.claude/skills/`, or 1.14.1's
    trailing-slash per-skill lines. Without that, repos already updated by an older
    cb_update would keep the broken lines forever)."""
    gi = course_root / ".gitignore"
    existing = gi.read_text(encoding="utf-8") if gi.is_file() else ""
    lines = existing.splitlines()
    wanted = [f".claude/skills/{s}" for s in skills]        # no trailing slash — see above
    legacy = {_BLANKET, *(f"{w}/" for w in wanted)}         # blanket, and 1.14.1's slashed
    wanted += [f".agents/skills/{s}" for s in skills]       # #706: same links, other runtimes
    # The CLAUDE.md shim is ignored for the same reason: this tool re-creates it, and
    # on Windows it is a COPY of AGENTS.md — committing that would ship a duplicate
    # that drifts from the original. Slashless: it is a symlink, i.e. a file to git.
    wanted = wanted + [CLAUDE_SHIM]

    if any(ln in legacy for ln in lines):
        if not apply:
            return "would-migrate"
        out, replaced = [], False
        for ln in lines:
            if ln not in legacy:
                out.append(ln)
            elif not replaced:                    # first legacy line → the corrected set
                out.extend(w for w in wanted if w not in lines)
                replaced = True                   # any further legacy lines just drop
        gi.write_text("\n".join(out) + "\n", encoding="utf-8")
        return "migrated"

    missing = [w for w in wanted if w not in lines]
    if not missing:
        return "present"
    if not apply:
        return "would-add"
    with gi.open("a", encoding="utf-8") as fh:
        if existing and not existing.endswith("\n"):
            fh.write("\n")
        fh.write(_GI_HEADER + "\n" + "".join(f"{w}\n" for w in missing))
    return "added"


def refresh_pointer(course_root: Path, apply: bool) -> tuple[str, str]:
    """Refresh the constitution+skills pointer block in the course AGENTS.md (or
    CLAUDE.md). Returns (filename, status ∈ missing/present/refreshed/would-refresh)."""
    path = course_root / "AGENTS.md"
    if not path.is_file():
        alt = course_root / "CLAUDE.md"
        path = alt if alt.is_file() else path
    if not path.is_file():
        return (path.name, "missing")
    text = path.read_text(encoding="utf-8")
    new, changed = inject_grading_pointer(text)
    if not changed:
        return (path.name, "present")
    if not apply:
        return (path.name, "would-refresh")
    path.write_text(new, encoding="utf-8")
    return (path.name, "refreshed")


def ensure_guardian_hook(course_root: Path, toolkit_subdir: str, apply: bool) -> str:
    """Install the grade_guardian PreToolUse hook into the course's
    `.claude/settings.json` if missing — THE most important safety piece. A repo
    init'd before the hook feature (and only ever `cb_update`d for skills) has none,
    so its agents can hand-write Canvas writes and route around gates freely — the
    'one repo without the hook does everything differently' situation. Idempotent,
    non-clobbering, guarded on the vendored guardian script existing. Returns
    present/would-install/installed/skipped-no-script/bad-json."""
    if _ensure_guardian_hook is None:
        return "skipped-no-script"
    guardian = course_root / toolkit_subdir / "lib" / "tools" / "grade_guardian.py"
    if not guardian.is_file():
        return "skipped-no-script"
    settings_path = course_root / ".claude" / "settings.json"
    try:
        existing = (json.loads(settings_path.read_text(encoding="utf-8"))
                    if settings_path.exists() else {})
    except (OSError, ValueError):
        return "bad-json"                     # never clobber an unparseable settings file
    new_settings, changed = _ensure_guardian_hook(existing)
    if not changed:
        return "present"
    if not apply:
        return "would-install"
    settings_path.parent.mkdir(parents=True, exist_ok=True)
    settings_path.write_text(json.dumps(new_settings, indent=2) + "\n", encoding="utf-8")
    return "installed"


def print_ignore_coverage(course_root: Path) -> None:
    """Report name-bearing files that git is NOT ignoring (#285).

    The near-miss this catches: a consumer inverted a grading ignore block from
    deny-with-allowlist to source-tracked-by-default, and the blanket line removed
    turned out to have been the SOLE cover for three other name-bearing paths. All
    three were exposed at once, and were caught by checking rather than by design.

    A pre-push hook catches that at the moment of danger; this catches it at update
    time, blocks nothing, and so can't wall anyone off from their own work.

    LEAF FILENAMES ARE WITHHELD — a matched filename may itself carry a student
    name. Pattern, count and directory only."""
    if (_zone2_summary is None or _load_zone2 is None or _compile_zone2 is None
            or _load_zone2_exempt is None):
        return
    if not (course_root / ".git").is_dir():
        return
    entries, _ = _load_zone2(course_root)
    path_re, _ = _compile_zone2(entries, _load_zone2_exempt(course_root))

    # --exclude-standard is load-bearing: without it `--others` lists IGNORED files
    # too, so this fires even on a correctly-covered repo — and a warning that always
    # fires gets tuned out, which is the #278 failure in a new place.
    # `--cached` has no such flag by design: a TRACKED file is already exposed
    # regardless of what .gitignore says, so it belongs in the report.
    r = subprocess.run(["git", "-C", str(course_root), "ls-files",
                        "--cached", "--others", "--exclude-standard", "-z"],
                       capture_output=True, text=True)
    if r.returncode != 0:
        return
    exposed = sorted({str(Path(p).parent) + "/"
                      for p in r.stdout.split("\0") if p and path_re.search(p)})
    if not exposed:
        return
    print(f"\n⚠ {len(exposed)} director(ies) hold name-bearing files git is NOT "
          f"ignoring:")
    for d in exposed:
        print(f"      {d.replace('./', '')}")
    print("  ↳ filenames withheld (they may contain names). These are one `git add "
          "-A` from a remote,")
    print("    and a git push cannot be undone. Add them to .gitignore — ideally a "
          "`.gitignore` containing")
    print("    `*` inside the directory itself, which survives edits to the root "
          "ignore file.")
    print(f"    If these are this course's OWN name-bearing files, add them to "
          f"{_ZONE2_EXTRA_FILE} too, so the guardian and the pre-push hook cover them.")


def count_sibling_course_repos(course_root: Path) -> int:
    """How many course repos sit alongside this one — the multi-course signal (#288).

    Counts DIRECTORIES ONLY. It never reads another repo's `.env`: knowing a sibling
    exists is enough to decide, and reading other repos' secrets to make a
    convenience decision would be a bad trade.

    A repo counts if it vendors the toolkit AND has a `.env` — i.e. it's a configured
    course, not a scaffold. Fails SAFE: if the layout isn't flat (repos elsewhere on
    disk), this undercounts and the operator is treated as single-course, which
    declines to touch $HOME. The surprising action needs positive evidence."""
    try:
        siblings = list(course_root.resolve().parent.iterdir())
    except OSError:
        return 1
    n = 0
    for d in siblings:
        try:
            if d.is_dir() and (d / "canvas-toolbox").is_dir() and (d / ".env").is_file():
                n += 1
        except OSError:
            continue
    return max(n, 1)


def _write_global_config(token: str | None) -> None:
    """Create `~/.canvas/config` at 0600. `token=None` scaffolds it empty for the
    operator to paste into — chmod happens either way, because the file is about to
    hold a secret whether or not it does yet.

    WRITTEN WITH `export`, which matters more than it looks. A plain `KEY=value` line
    creates a SHELL variable that child processes never inherit, so
    `source ~/.canvas/config && python script.py` silently finds nothing — two field
    agents tried exactly that and concluded the token was missing. `export` makes
    sourcing work, and python-dotenv parses the prefix fine, so the one file serves
    both the toolkit and any ad-hoc script or course-local tool that reads os.environ."""
    _GLOBAL_CONFIG.parent.mkdir(parents=True, exist_ok=True)
    _GLOBAL_CONFIG.write_text(
        "# canvas-toolbox global credentials — rotate the token HERE, once, for\n"
        "# every course folder. Canvas expires tokens every 29 days.\n"
        "#\n"
        "# `export` is deliberate: it lets `source ~/.canvas/config` work for ad-hoc\n"
        "# scripts as well as the toolkit's own loader. Keep it.\n"
        "#\n"
        "# Only CANVAS_API_TOKEN and CANVAS_BASE_URL are read from this file.\n"
        "# A CANVAS_COURSE_ID here is IGNORED on purpose: it belongs in each course's\n"
        "# own .env. A global one would silently send writes to whichever course was\n"
        "# configured last.\n"
        f"export CANVAS_API_TOKEN={token or ''}\n", encoding="utf-8")
    _GLOBAL_CONFIG.chmod(0o600)


def normalize_global_config(apply: bool) -> str:
    """Add the missing `export` prefix to an existing `~/.canvas/config` (#288).

    Files written before this change use a plain `KEY=value`, which sources into a
    shell variable that no child process inherits. The toolkit never noticed — it
    parses the file directly — but every ad-hoc `source … && python …` silently got
    nothing. Returns present/would-fix/fixed/absent. Never logs the value."""
    if not _GLOBAL_CONFIG.is_file():
        return "absent"
    try:
        text = _GLOBAL_CONFIG.read_text(encoding="utf-8")
    except (OSError, ValueError):
        return "absent"
    lines = text.splitlines()
    needs = [i for i, ln in enumerate(lines)
             if not ln.lstrip().startswith("#")
             and re.match(r"\s*(CANVAS_API_TOKEN|CANVAS_BASE_URL)\s*=", ln)]
    if not needs:
        return "present"
    if not apply:
        return "would-fix"
    for i in needs:
        lines[i] = "export " + lines[i].lstrip()
    _GLOBAL_CONFIG.write_text("\n".join(lines) + "\n", encoding="utf-8")
    _GLOBAL_CONFIG.chmod(0o600)
    return "fixed"


def migrate_token_to_global(course_root: Path, multi: bool, apply: bool) -> str:
    """Consolidate a rotating token into `~/.canvas/config` (#288).

    Canvas expires tokens every 29 days across all institutions now, so an operator
    with N course repos edits N `.env` files a month and 401s on the one they forget.
    The installed base is the whole problem — `cb_init` gets new repos right for free.

    Only acts for MULTI-course operators: a single-course user gains nothing from a
    second location and shouldn't have a repo tool writing secrets into their home
    directory. Idempotent and self-consolidating — run it in any repo, in any order,
    and re-running is a no-op, so there's no list to keep track of.

    The local token is COMMENTED OUT, never deleted: visible in the diff, recoverable,
    and if it was a deliberate per-repo override you can put it back.

    Returns single-course/no-token/present/would-*/created/consolidated."""
    if not multi:
        return "single-course"
    env_path = course_root / ".env"
    try:
        env_text = env_path.read_text(encoding="utf-8")
    except (OSError, ValueError):
        return "no-token"
    local = ""
    for raw in env_text.splitlines():
        line = raw.strip()
        if line.startswith("#"):
            continue
        if line.replace("export ", "", 1).startswith("CANVAS_API_TOKEN="):
            local = line.split("=", 1)[1].strip().strip("'\"")

    have_global = _GLOBAL_CONFIG.is_file()
    if not local:
        # No usable local token — already migrated, or scaffolded-but-empty. If there
        # is nowhere to put a token yet, still create the FILE. The moment anyone
        # consolidates is the moment their token just expired (that's the reason they
        # are here), so every local copy is stale by definition and there may be
        # nothing worth seeding. An empty, correctly-permissioned file they can paste
        # into beats "no-token" and no further guidance.
        if have_global:
            return "present"
        if not apply:
            return "would-scaffold"
        _write_global_config(None)
        return "scaffolded"
    action = "consolidated" if have_global else "created"
    if not apply:
        return "would-consolidate" if have_global else "would-create"

    if not have_global:
        _write_global_config(local)

    out = []
    for raw in env_text.splitlines():
        s = raw.strip()
        if not s.startswith("#") and \
                s.replace("export ", "", 1).startswith("CANVAS_API_TOKEN="):
            out.append(f"# moved to {_GLOBAL_CONFIG} by cb_update (#288) — "
                       f"rotate it there, once, for every course")
            out.append(f"# {raw}")
        else:
            out.append(raw)
    env_path.write_text("\n".join(out) + "\n", encoding="utf-8")
    return action


def check_token(timeout: float = 8.0) -> str:
    """Ask Canvas whether the resolved token actually works (#288).

    Consolidating rotation into one file fixes N edits a month; it says nothing
    about whether the token in it is CURRENT. Canvas expires them every 29 days, so
    the failure mode is unchanged — you find out during a grading run.

    One read-only GET /users/self turns that into a line of output. Distinguishes
    the cases that look identical from the outside:
      valid           - works
      REJECTED        - Canvas doesn't recognise it (expired, revoked, or the
                        string isn't the one Canvas issued — its UI shows a token's
                        full value only once, so an 'active' entry can look healthy
                        while the copy you hold is unusable)
      no-token        - nothing resolved from any source
      no-dotenv       - python-dotenv missing from this environment, so .env was
                        never read; the token may be fine (#381, #383)
      unreachable     - offline / DNS / timeout. NOT a token problem, and must not
                        be reported as one; cb_update has always worked offline and
                        a network call must not make it look broken.
    RESOLVES CREDENTIALS FIRST. cb_update is not a Canvas tool and never called
    load_env(), so this read a bare os.environ that nothing had populated — it never
    looked at ~/.canvas/config at all. It reported `no-token` on a clean environment,
    or `REJECTED` against whatever stale value happened to be in the process env,
    while the real credential sat unread. Five consumer repos reported a rejected
    token on the same day the operator's `curl` against that file returned 200.
    A check that tests something other than what the tools use is worse than none.

    Never prints or returns the token."""
    import os
    try:
        from _env_loader import load_env
        load_env()                      # env var -> repo .env -> ~/.canvas/config
    except ImportError:
        pass
    token = os.environ.get("CANVAS_API_TOKEN", "")
    base = os.environ.get("CANVAS_BASE_URL", "").strip().rstrip("/")
    if not token:
        try:
            import dotenv  # noqa: F401
        except ImportError:
            return "no-dotenv"      # .env could not be read — not the same as no token
        return "no-token"
    if not base:
        return "no-base-url"
    if not base.startswith("http"):
        base = "https://" + base
    import urllib.error
    import urllib.request
    req = urllib.request.Request(f"{base}/api/v1/users/self",
                                 headers={"Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return "valid" if 200 <= r.status < 300 else f"unexpected-{r.status}"
    except urllib.error.HTTPError as e:
        return "REJECTED" if e.code in (401, 403) else f"unexpected-{e.code}"
    except Exception:                       # noqa: BLE001 — offline is not a failure
        return "unreachable"


def canvas_configured(course_root: Path) -> bool:
    """Whether this repo has a Canvas course wired up. Checks the environment and
    the course `.env` for a non-empty CANVAS_COURSE_ID."""
    if os.environ.get("CANVAS_COURSE_ID", "").strip():
        return True
    try:
        text = (course_root / ".env").read_text(encoding="utf-8")
    except (OSError, ValueError):
        return False
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("CANVAS_COURSE_ID") and "=" in line:
            if line.split("=", 1)[1].strip().strip("'\""):
                return True
    return False


def print_lms_mode(course_root: Path) -> None:
    """Name the third repo shape (#279): vendored into a course with NO Canvas.

    cb_init/cb_update modelled exactly two — vendored-into-Canvas and standalone —
    so a consumer on another LMS ran in an undeclared mode and had to infer, tool by
    tool, which parts applied to them. Most of what the toolkit offers doesn't touch
    the Canvas API at all.

    Deliberately reports what was OBSERVED rather than asserting a mode: absent
    credentials are not proof a course isn't on Canvas (creds live elsewhere, a fresh
    clone hasn't been configured yet), and telling someone their tools are inert when
    they aren't is its own failure."""
    if canvas_configured(course_root):
        return
    print("\nNo Canvas course configured here (no CANVAS_COURSE_ID in the environment "
          "or .env).")
    print("  ↳ If that's expected — a course on another LMS — the Canvas-API tools "
          "(canvas_sync, grader_fetch, grader_push, grader_standing) are inert, but "
          "the constitution, the skills, grade_guardian, the FERPA zone discipline, "
          "and the N-pass consensus grading method don't need Canvas and all apply.")
    print("     Build the de-id master without credentials: "
          "build_deid_master.py --roster-json <path>")
    print("     Add your own name-bearing files to " + _ZONE2_EXTRA_FILE + ".")


def migrate_local_only_file(course_root: Path, apply: bool) -> str:
    """Give the course a `.claude/local_only.txt` from its `.claude/ferpa_zone2.txt`
    (#480). absent / current / would-copy / copied / both-exist / copy-failed /
    not-a-file.

    COPIES, never moves. Each clone of a course folder has its own toolkit copy,
    and a clone on a toolkit older than 2.12.0 reads only the old name: a
    committed rename would silently drop the course's own patterns there. With
    the old file kept, an older toolkit keeps every pattern it had, and this one
    reads both names (each line once). Deleting the old copy is a later release's
    job, once older toolkits are gone. If the two files differ, nothing is
    touched; the guardian reads both, and merging them is the course's call."""
    new, old = course_root / _ZONE2_EXTRA_FILE, course_root / _ZONE2_LEGACY_FILE
    if new.exists() and not new.is_file():
        return "not-a-file"
    if not old.is_file():
        return "current" if new.is_file() else "absent"
    if new.is_file():
        try:
            same = new.read_bytes() == old.read_bytes()
        except OSError:
            same = False
        return "current" if same else "both-exist"
    if not apply:
        return "would-copy"
    try:
        shutil.copyfile(old, new)
    except OSError:
        return "copy-failed"            # the old file is still read; nothing is lost
    return "copied"


def print_local_only_migration(status: str, indent: str = "") -> None:
    """One status line, plus what to do next when there is something to do."""
    print(f"{indent}local-only pattern file ({_ZONE2_EXTRA_FILE}): {status}")
    hint = {
        "copied": f"copied from {_ZONE2_LEGACY_FILE} (the glossary's word is \"local only\"). "
                  f"Commit both files and edit {_ZONE2_EXTRA_FILE} from now on. The old "
                  f"file stays for copies of this course on an older toolkit.",
        "would-copy": f"{_ZONE2_LEGACY_FILE} will be copied to {_ZONE2_EXTRA_FILE} "
                      f"(the old file stays).",
        "both-exist": f"{_ZONE2_EXTRA_FILE} and {_ZONE2_LEGACY_FILE} differ. The guardian "
                      f"reads both, so nothing is unprotected. Keep your patterns in "
                      f"{_ZONE2_EXTRA_FILE}; leave the old file until every copy of this "
                      f"course is on toolkit 2.12.0 or later.",
        "copy-failed": f"could not write {_ZONE2_EXTRA_FILE}. {_ZONE2_LEGACY_FILE} is still "
                       f"read, so nothing is unprotected.",
        "not-a-file": f"{_ZONE2_EXTRA_FILE} is not a file, so it is ignored. "
                      f"{_ZONE2_LEGACY_FILE} is still read if present.",
    }.get(status)
    if hint:
        print(f"{indent}  ↳ {hint}")


def print_zone2_coverage(course_root: Path) -> None:
    """Report WHAT the guardian's FERPA set actually covers, not just that the hook
    is wired. `grade_guardian hook: present` was true and misleading in the same
    breath for a non-Canvas consumer: the hook was installed and enforcing a set of
    Canvas filenames that matched none of their name-bearing files (#278). "Present"
    reads as "covered." Printing the counts — and naming the extension file when a
    repo has none — keeps that from being an inference the operator has to make."""
    if _zone2_summary is None:
        return
    s = _zone2_summary(course_root)
    extra = f" + {s['extra']} course-local" if s["extra"] else ""
    src = f" (from {', '.join(s['sources'])})" if s.get("sources") else ""
    print(f"  FERPA local-only patterns: {s['default']} built-in{extra}{src}")
    if s["exempt"]:
        print(f"  FERPA local-only exemptions: {s['exempt_default']} built-in + "
              f"{s['exempt']} course-local (files only; never lifts the built-ins)")
    if s["invalid"]:
        print(f"  ⚠ {len(s['invalid'])} pattern(s) in {_ZONE2_EXTRA_FILE} are not valid "
              f"regex and are being IGNORED — you are not covered on those:")
        for bad in s["invalid"]:
            print(f"      {bad}")
    elif not s["source"] and not canvas_configured(course_root):
        # The nudge fires ONLY where it's actionable. The built-ins are Canvas
        # filenames and cover a Canvas course completely, so telling every Canvas
        # repo to write this file — on every run, forever — is homework they don't
        # owe. A guardrail that chatters at everyone gets tuned out, which is the
        # failure #278 was filed about; shipping it as a permanent nag reintroduces
        # it one layer up. A Canvas repo that DOES keep its own name-bearing files
        # gets pointed here by `print_ignore_coverage`, which fires on evidence.
        print(f"  ↳ built-ins are Canvas filenames and this repo has no Canvas course "
              f"configured. If it keeps names in files of its own, list them in "
              f"{_ZONE2_EXTRA_FILE} (one regex per line) — otherwise the hook is "
              f"installed but not covering them.")


def main() -> int:
    force_utf8_console()
    ap = argparse.ArgumentParser(
        description="Bring an old canvas-toolbox course init current (skills + pointer).")
    ap.add_argument("--apply", action="store_true", help="write changes (else dry-run)")
    ap.add_argument("--pull", action="store_true",
                    help="first `git pull` the VENDORED toolkit (the right repo), then "
                         "update — the one-command 'update canvas-toolbox'.")
    creds = ap.add_mutually_exclusive_group()
    creds.add_argument("--multi-course", action="store_true",
                       help="you run several course folders: consolidate the Canvas token "
                            f"into {_GLOBAL_CONFIG} so a 29-day rotation is ONE edit. "
                            "Auto-detected from sibling repos; use this to force it.")
    creds.add_argument("--single-course", action="store_true",
                       help="never touch the global credentials file; keep the token "
                            "in this repo's .env.")
    ap.add_argument("--allow-rules", action="store_true",
                    help="add the recommended allow rules to .claude/settings.json, so "
                         "toolkit tools that never change Canvas run without a "
                         "permission prompt (#397). Ask the instructor first.")
    ap.add_argument("--tighten-grading", action="store_true",
                    help="make sure nothing new in the grading area goes into git when "
                         "its .gitignore keeps out only the files it lists (#659). Ask "
                         "the instructor first; this flag records their yes.")
    ap.add_argument("--catch-up-packages", action="store_true",
                    help="bring the course folder's own Python packages that are older "
                         "than the toolkit's up to the toolkit's versions (#858). Ask the "
                         "instructor first; this flag records their yes.")
    ap.add_argument("--no-token-check", action="store_true",
                    help="skip the read-only GET /users/self that verifies the Canvas "
                         "token still works (the only network call cb_update makes).")
    args = ap.parse_args()

    course_root, is_subdir = detect_course_context()
    # Flat-layout consumer (#376): the toolkit is copied directly to course_root
    # (no <course>/canvas-toolbox/ subdir), so REPO_ROOT.name != "canvas-toolbox"
    # for THIS file too, and detect_course_context() reads it as the toolkit's
    # own repo. The hidden pristine clone cb_flatten.py maintains is the tell — a
    # repo that has one is a consumer, whatever its own root happens to be named.
    try:
        import cb_flatten as _cb_flatten
    except ImportError:
        _cb_flatten = None
    is_flat = _cb_flatten is not None and (course_root / _cb_flatten.CLONE_DIR).is_dir()
    if is_flat:
        print(f"Flat-layout course folder ({_cb_flatten.CLONE_DIR}/ present) — this "
              f"layout is maintained by cb_flatten.py, not the nested re-init "
              f"below. Delegating …\n")
        argv = ["--course-root", str(course_root)]
        if args.pull:
            argv.append("--pull")
        if args.apply:
            argv.append("--apply")
        if args.allow_rules:
            argv.append("--allow-rules")
        if args.tighten_grading:
            argv.append("--tighten-grading")
        if args.catch_up_packages:
            argv.append("--catch-up-packages")
        old_argv, sys.argv = sys.argv, [sys.argv[0], *argv]
        try:
            return _cb_flatten.main()
        finally:
            sys.argv = old_argv
    if not is_subdir:
        print("Standalone canvas-toolbox — skills already live at .claude/skills/; "
              "nothing to re-init. cb_update is for course folders.")
        return 0
    toolkit_subdir = REPO_ROOT.name  # e.g. 'canvas-toolbox'

    if args.pull:
        # Pull the VENDORED toolkit in its own dir — never the course repo, never a
        # hand-typed `cd`. Then re-exec the freshly-pulled tool (no --pull) so its
        # updated logic + pointer text apply this run, not next.
        toolkit_dir = course_root / toolkit_subdir
        health, health_msg = clone_health(toolkit_dir)
        if health != "ok":
            print(f"🔴 {toolkit_subdir}/ cannot be updated ({health}): {health_msg}",
                  file=sys.stderr)
            return 2
        print(f"Pulling {toolkit_subdir}/ (the vendored toolkit) …")
        r = subprocess.run(["git", "-C", str(toolkit_dir), "pull", "--ff-only"],
                           capture_output=True, text=True)
        out = (r.stdout + r.stderr).strip()
        print("  " + (out.splitlines()[-1] if out else "pulled"))
        os.execv(sys.executable,
                 [sys.executable, str(Path(__file__).resolve()),
                  *[a for a in sys.argv[1:] if a != "--pull"]])

    print(f"cb_update (re-init) for course folder: {course_root}")
    print(f"  vendored toolkit: {toolkit_subdir}/ @ v{__version__}")
    # Read before the refresh and the ping step rewrite the stamp and the marker (#845).
    last_version = _whats_new.last_seen(course_root, use_stamp=True)
    print(f"  {'APPLYING' if args.apply else 'DRY RUN — pass --apply to write'}\n")

    if args.apply:
        drop_builder_links(course_root / toolkit_subdir)
    for runtime in SKILL_RUNTIMES:
        plan = plan_skill_symlinks(course_root, toolkit_subdir, SKILLS, runtime)
        who = ("Claude Code, Copilot, Cline" if runtime == ".claude"
               else "Codex, Copilot, Antigravity")
        print(f"Skills → {runtime}/skills/ (so {who} find them here):")
        for name, status in install_skill_symlinks(plan, args.apply):
            print(f"  {status:16} {name}")
    gi_status = ensure_gitignore(course_root, SKILLS, args.apply)
    print(f"  gitignore (toolkit skills + CLAUDE.md shim, by name): {gi_status}")
    if gi_status in ("migrated", "would-migrate"):
        print("  ↳ replaced a blanket `.claude/skills/` ignore, which also hid the "
              "course's OWN skills from git (#271). Course-owned skills are now visible.")

    from course_agents_md import describe_codex_reviewer, ensure_codex_reviewer
    if line := describe_codex_reviewer(ensure_codex_reviewer(course_root, args.apply)):  # #1049
        print(line)

    if (course_root / "CLAUDE.md").is_file() and not (course_root / "AGENTS.md").is_file():
        # A course that keeps its context in CLAUDE.md only: unchanged behaviour.
        fname, status = refresh_pointer(course_root, args.apply)
        print(f"Constitution+skills pointer in {fname}: {status}")
    else:
        # #705: the course folder's AGENTS.md holds the toolkit's rules, refreshed here.
        import course_agents_md as cam
        toolkit_dir = course_root / toolkit_subdir
        status = cam.ensure_nested_agents_md(course_root, toolkit_dir, __version__, args.apply)
        print(f"The course folder's AGENTS.md: {cam.describe(status)}")
        codex_limit = cam.ensure_codex_doc_limit(course_root, args.apply)  # #847
        if line := cam.describe_codex_doc_limit(codex_limit):
            print(line)
        warning = cam.size_warning(
            course_root, cam.CODEX_DOC_LIMIT if codex_limit == "would be added" else None)
        if warning:
            print(warning)
        venv = cam.ensure_venv_link(course_root, toolkit_dir, args.apply)
        print(f"Running tools from the course folder: {cam.describe_venv(venv)}")

    shim_link, shim_rel = plan_claude_shim(course_root)
    shim_status = install_claude_shim(shim_link, shim_rel, args.apply)
    print(f"\nCLAUDE.md shim ({CLAUDE_SHIM} → {shim_rel}): {shim_status}")
    if shim_status in ("linked", "copied", "would-install"):
        print("  ↳ Claude Code does NOT read AGENTS.md — it reads CLAUDE.md. Without "
              "this shim this repo's constitution never reaches a session.")
    elif shim_status == "skip-course-owns":
        print(f"  ↳ a hand-written {CLAUDE_SHIM} is already here — left untouched. "
              "Delete it if you want the AGENTS.md shim instead.")
    elif shim_status == "missing-target":
        print("  ↳ no AGENTS.md at the course root, so there is nothing to point at.")

    print(f"GLOSSARY-MAP.md: {ensure_glossary_map(course_root, toolkit_subdir, args.apply)}")

    from _grading_area import (SELECTIVE_ASK, describe, ensure_grading_area,
                               tighten_grading_gitignore)  # #653, #659
    ga = ensure_grading_area(course_root, args.apply)
    if ga == "selective" and args.tighten_grading:
        ga = tighten_grading_gitignore(course_root, args.apply)
    print(describe(ga))
    if ga == "selective":
        print(SELECTIVE_ASK.replace("    ", "  ", 1))

    import _course_packages  # #858
    toolkit_dir = course_root / toolkit_subdir
    if not _course_packages.own_lock(course_root, toolkit_dir):
        pass  # the course folder uses the toolkit's packages
    elif args.catch_up_packages:
        print(_course_packages.catch_up(course_root, toolkit_dir, args.apply))
    else:
        pkgs = _course_packages.older(course_root, toolkit_dir)
        print(_course_packages.describe(pkgs))
        if pkgs:
            print(_course_packages.ASK.replace("    ", "  ", 1))

    import deid_recheck  # #858: copies made before the way names are removed changed
    for line in deid_recheck.for_update(course_root, args.apply):
        print(line.replace("    ", "  ", 1))

    hook_status = ensure_guardian_hook(course_root, toolkit_subdir, args.apply)
    print(f"grade_guardian hook (.claude/settings.json): {hook_status}")
    if hook_status in ("installed", "would-install"):
        print("  ↳ this repo's guardian was missing or out of date (an old launch "
              "line could leave it off on Windows) — agents could hand-write "
              "Canvas writes / bypass gates. Now enforced at create/edit/run.")
    from allow_learning import describe_hooks, ensure_hooks  # #559
    print(describe_hooks(ensure_hooks(course_root, toolkit_subdir, args.apply)))
    from allow_learning import describe_codex_asks, ensure_codex_asks  # #782
    if line := describe_codex_asks(ensure_codex_asks(course_root, args.apply, toolkit_subdir)):
        print(line)
    if ensure_allow_rules is None:
        print("recommended allow rules (.claude/settings.json): skipped"
              f"{' (nothing was added)' if args.allow_rules else ''}")
        print("  ↳ this Python doesn't have the toolkit's libraries. To check them, re-run "
              f"with `uv run --project {toolkit_subdir} python {toolkit_subdir}/lib/tools/"
              "cb_update.py`.")
    else:
        from allow_learning import keep_all_current, run_prefix  # #736: --project where needed
        keep_all_current(course_root, toolkit_subdir, course_root / toolkit_subdir, args.apply)
        rules_status, rules_n = ensure_allow_rules(
            course_root, course_root / toolkit_subdir,
            run_prefix(course_root, toolkit_subdir), args.apply, args.allow_rules)
        from _allow_rules import status_label
        print(f"recommended allow rules (.claude/settings.json): {status_label(rules_status)}")
        for line in explain_allow_rules(rules_status, rules_n, "--allow-rules"):
            print(line)
    print_local_only_migration(migrate_local_only_file(course_root, args.apply))
    print_zone2_coverage(course_root)

    if _ensure_pre_push is not None:
        pp = _ensure_pre_push(course_root, toolkit_subdir, args.apply)
        print(f"FERPA pre-push guard (.git/hooks/pre-push): {pp}")
        if pp in ("installed", "would-install"):
            print("  ↳ the agent-layer guardian can't see `git push`. This checks the "
                  "commit RANGE, since history is what gets published.")
        elif pp == "skip-foreign":
            print("  ↳ a pre-push hook already exists that we didn't write — left "
                  "alone. Chain this in manually if you want both.")

    print_ignore_coverage(course_root)

    # Canvas rotates API tokens every 29 days across all institutions now, so N course
    # repos means N .env edits a month and a silent 401 on the one you forget (#288).
    n_repos = count_sibling_course_repos(course_root)
    multi = args.multi_course or (n_repos > 1 and not args.single_course)
    cred = migrate_token_to_global(course_root, multi, args.apply)
    print(f"\nCanvas credentials: {cred}"
          + (f"  ({n_repos} course folders alongside this one)" if n_repos > 1 else ""))
    if cred.startswith(("created", "would-create")):
        print(f"  ↳ the token moves to {_GLOBAL_CONFIG} (chmod 600) and is commented "
              f"out here. Rotate it THERE from now on — once, for every course.")
        print("    Verify it's current: consolidating doesn't refresh an expired token, "
              "it just gives you one place to fix it.")
    elif cred.startswith(("consolidated", "would-consolidate")):
        print(f"  ↳ this repo's .env shadowed {_GLOBAL_CONFIG}; the local copy is "
              f"commented out so the global one is used.")
    elif cred == "single-course" and n_repos == 1:
        print("  ↳ one course folder here, so the token stays in .env. Running several? "
              "`--multi-course` consolidates them.")
    norm = normalize_global_config(args.apply)
    if norm in ("fixed", "would-fix"):
        print(f"  {'added' if norm == 'fixed' else 'would add'} the missing `export` "
              f"prefix in {_GLOBAL_CONFIG} — without it `source` sets a shell variable "
              f"that child processes never inherit.")
    if _global_problems is not None:
        for problem in _global_problems():
            print(f"  ⚠ {problem}")

    if not args.no_token_check:
        status = check_token()
        print(f"  token check: {status}")
        if status == "no-dotenv":
            print("    ↳ python-dotenv isn't installed in this Python environment, so .env "
                  "was not read — this says nothing about your token. Re-run with "
                  "`uv run --project canvas-toolbox python canvas-toolbox/lib/tools/"
                  "cb_update.py` (nested install).")
        if status == "REJECTED":
            print("    ↳ Canvas returned 'Invalid access token' — it does not have this "
                  "string. Three causes look identical from here:")
            print("      1. NOT YET ACCEPTED. A user-generated token can need approving "
                  "in Canvas → Account →")
            print("         Settings before it works. It is listed as active the whole "
                  "time. Check this FIRST —")
            print("         it costs one click and looks exactly like an expired token "
                  "until you do.")
            print("      2. Expired or revoked (Canvas rotates every 29 days).")
            print("      3. Not the string Canvas issued — the full value is shown ONCE, "
                  "at generation; the entry")
            print("         keeps showing a hint afterwards, so a saved copy can be "
                  "unusable and still look healthy.")
            print("      To put a new one in: tell the instructor a token popup is about to "
                  "open, then run cb_enter_token.py --popup. They paste the token in it;")
            print("      it is checked with Canvas and saved for every course. Never ask "
                  "for it in chat.")
        elif status == "unreachable":
            print("    ↳ couldn't reach Canvas (offline?). This is NOT a token "
                  "problem — nothing else here needs Canvas.")
            print(f"      On Codex for Windows the default sandbox has no network: see "
                  f"{toolkit_subdir}/lib/agents/knowledge/learned/"
                  f"2026-10-27_codex-windows-network-and-uv-cache.md")

    print_lms_mode(course_root)

    if args.apply:
        print()
        new_version = version_of(course_root / toolkit_subdir)
        for line in _whats_new.lines(course_root / toolkit_subdir, last_version, new_version):
            print(line)
        _whats_new.mark_shown(course_root, new_version)
        if new_version != last_version and (line := _own_rules_check.note(course_root)):  # #879
            print(line)
        ping = report_update(course_root, new_version, "nested")
        for line in status_lines(ping, f"{toolkit_subdir}/lib/tools/"):
            print(line)
        from _automatic_updates import offer  # #986
        if ping != "unasked" and (line := offer(course_root)):  # one question at a time
            print(line)

    print("\nReminder: `cd " + toolkit_subdir + " && git pull` keeps the toolkit "
          "(and the symlinked skills) current.")
    if not args.apply:
        print("Re-run with --apply to make the changes.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

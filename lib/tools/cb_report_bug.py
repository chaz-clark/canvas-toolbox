#!/usr/bin/env python3
"""
Report a canvas-toolbox bug WITHOUT needing a GitHub account, the `gh`
CLI, a browser, or a PAT.

The CLI bundles local context (toolkit version, last command run, working
dir SANITIZED, env summary, an optional log / stack trace), opens
`$EDITOR` for the operator to add a description, scrubs PII, and POSTs
the rendered markdown to the canvas-toolbox bug-intake Cloudflare Worker.
The Worker files the GitHub issue using the maintainer's PAT and returns
the issue URL.

Per the canvas-toolbox#54 umbrella + the 2026-06-12 design conversation
(parking lot entry). Pairs with `bug-intake-worker/` in the edge-infra sister repo.

ARCHITECTURE
  faculty machine                    Cloudflare Worker             GitHub
  ┌──────────────────┐  POST /bug   ┌────────────────────┐  Issues  ┌──────────┐
  │ cb_report_bug.py │ ───────────▶ │ canvas-toolbox-bugs│ ───────▶ │ chaz-... │
  │ (scrubs locally) │              │ (rate-limit + scrub│          │ /toolbox │
  └──────────────────┘  issue URL   │  + file via PAT)   │          └──────────┘
                       ◀─────────── └────────────────────┘

  Faculty side: zero auth.
  Maintainer side: one PAT, stored as a Worker secret.
  Cost: $0.

FERPA
  - Body scrubbed CLIENT-SIDE before the network call using the same
    `expand_name_terms` + `name_aware_subn` helpers the deid adapters
    use. The Worker scrubs AGAIN server-side as defense in depth.
  - Console prints the issue URL on success. NO names, NO student data
    in any code path.
  - Working directory is replaced with `~/...` shorthand in the
    rendered body. Stack-trace paths under `/Users/<name>/` or
    `/home/<name>/` are auto-redacted.

CREDENTIALS (#462)
  - Canvas tokens, Authorization / Bearer values, API keys, private keys and
    `…TOKEN=`-style values are replaced with [REDACTED-CREDENTIAL] in the
    title, the body and any --from log (_secret_scan.py). A separate, looser
    check then runs; anything it still finds means nothing is sent.
  - The cleaned report is printed before it is sent; in a terminal it asks
    y/N first. A removed credential is named by kind only, with advice to
    revoke it, and a pointer to .github/SECURITY.md if the report is about one.

USAGE
  # Interactive — opens $EDITOR for the description, prompts for title
  uv run python lib/tools/cb_report_bug.py

  # Auto-bundle a log file
  uv run python lib/tools/cb_report_bug.py \\
      --from grading/<task>/feedback/error.log \\
      --title "bug: grader_grade 4xx on KC1"

  # Headless / scripted
  uv run python lib/tools/cb_report_bug.py \\
      --title "enhancement: <short title>" --body "<markdown body>"

  # Show what would be sent without posting
  uv run python lib/tools/cb_report_bug.py --dry-run

  # Add a follow-up to an issue THIS TOOL already filed (#275) — no --title
  uv run python lib/tools/cb_report_bug.py --issue 271 \\
      --body "Sharper reproduction: ..."

A REPORT THAT CAN'T BE SENT YET (#978)
  When the service is busy or can't be reached, the cleaned text is kept in
  .canvas/saved_reports/ and the next session sends it by itself, then says its
  issue number. One that may have arrived, or is over 14 days old, waits for the
  instructor: --send-saved sends everything kept, --drop-saved deletes it.

COMMENTING ON AN EXISTING ISSUE (--issue N)
  Posts to POST /comment instead of POST /bug. The worker only accepts a
  number it filed itself (recorded when the original POST /bug succeeded)
  — an issue number you file a bug for on the web UI, or one on another
  repo, is refused with a clear error. This keeps the maintainer's PAT
  scoped to "issues this pipe created," never "any issue on the repo."
  --issue and --title are mutually exclusive (a comment has no title).

TITLE-PREFIX CONVENTION
  - `bug: ...`         — toolkit deviated from documented behavior, exit
                         code surprised the agent, output looks wrong.
  - `enhancement: ...` — operator wants something the tool doesn't yet
                         do; or a recurring friction crossed the Hermes
                         promotion threshold (captured twice in
                         `lib/agents/knowledge/learned/`).
  - `share: ...`       — operator BUILT something locally and wants
                         to contribute it back. Body should describe
                         what they built, what use case it solves, +
                         a link to a gist/diff/branch OR a paste of
                         the code/config. Maintainer triages these
                         differently from `enhancement:` (asks for it)
                         vs `share:` (already built it).
  The maintainer triages on these prefixes. The CLI doesn't require
  them, but agents calling this tool SHOULD include one. See
  `AGENTS.md → Continuous improvement` for the DO / DO-NOT calibration.
  The `cb-share` alias in `bin/` invokes this same tool — use it when
  the prefix is `share:` for self-documenting CLI invocations.

EXIT CODES
  0  filed (or printed in --dry-run)
  1  user aborted or empty body
  2  not sent (kept for later when the service was busy or unreachable)
"""
from __future__ import annotations

import argparse

try:
    from _env_loader import force_utf8_console
except ImportError:
    def force_utf8_console() -> None:
        pass  # No-op if _env_loader not available
import getpass
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

import requests

try:
    from __toolbox_version__ import __version__
except ImportError:
    __version__ = "0.0.0+unknown"

from _secret_scan import REVOKE_KINDS, find_secrets, redact_secrets  # credentials never leave (#462)
from _secret_scan import _MARK as CREDENTIAL_MARK  # noqa: E402
import _saved_reports as sr  # noqa: E402
from _typed_answer import typed_answer  # noqa: E402

# Reuse the canonical scrub helpers — single source of truth.
try:
    from grader_deidentify_databricks import (  # noqa: E402
        EMAIL_RE,
        USERPATH_RE,
        expand_name_terms,
        name_aware_subn,
        strip_ansi,  # colour codes hide names from the scrub (BYU-311/BYU-315)
    )
except ImportError:
    EMAIL_RE = None
    USERPATH_RE = None
    strip_ansi = lambda text: text  # noqa: E731  (name matches strip_ansi(text) for mypy)
    expand_name_terms = lambda *_: []  # noqa: E731
    name_aware_subn = lambda t, _: (t, 0)  # noqa: E731

# ----------------------------------------------------------------------------
# CONFIG — bug-intake worker endpoint
# ----------------------------------------------------------------------------
# Production endpoint, deployed 2026-06-15. The worker source + deploy
# notes live in the edge-infra sister repo (workers/bug-intake-worker/).
# Override via --endpoint for
# testing against a preview deployment.
_ENDPOINT: str | None = "https://canvas-toolbox-bugs.tylerchaz5.workers.dev/bug"
# --issue N (#275) posts here instead. Same host, sibling route — the worker
# scopes it to issues IT filed via /bug; see cmd_body / _post_comment_to_worker.
_COMMENT_ENDPOINT: str | None = "https://canvas-toolbox-bugs.tylerchaz5.workers.dev/comment"

_USER_AGENT = f"canvas-toolbox-bug-reporter/{__version__}"
_TIMEOUT = 30


# ----------------------------------------------------------------------------
# Context bundling
# ----------------------------------------------------------------------------

def _local_user() -> str:
    try:
        return getpass.getuser()
    except Exception:
        return ""


_REPORTER_ID_FILE = Path.home() / ".canvas" / "reporter_id"


def _reporter_id() -> str:
    """Anonymous per-install ID so a maintainer can tell reports from the same
    install apart from others. A random UUID is generated once and stored
    locally; only a truncated salted hash of it is sent, so it can't be traced
    to a person or machine. Delete the file to reset it."""
    try:
        if _REPORTER_ID_FILE.is_file():
            raw = _REPORTER_ID_FILE.read_text(encoding="utf-8").strip()
        else:
            raw = ""
        if not raw:
            raw = str(uuid.uuid4())
            _REPORTER_ID_FILE.parent.mkdir(parents=True, exist_ok=True)
            _REPORTER_ID_FILE.write_text(raw + "\n", encoding="utf-8")
        return hashlib.sha256(f"canvas-toolbox-reporter:{raw}".encode()).hexdigest()[:8]
    except OSError:
        return "unavailable"


_WIN_HOME_RE = re.compile(r"^[A-Za-z]:[\\/]+Users[\\/]+[^\\/]+", re.IGNORECASE)


def _sanitize_path(p: str, local_user: str) -> str:
    """Replace `/Users/<u>`, `/home/<u>` or `C:\\Users\\<u>` with `~` shorthand."""
    if not p:
        return p
    # Windows: match any profile dir, not just getpass's user — under a sandbox
    # (e.g. Codex's CodexSandboxOffline) getuser() isn't the profile owner (#429).
    p = _WIN_HOME_RE.sub("~", p, count=1)
    if local_user:
        for prefix in (f"/Users/{local_user}", f"/home/{local_user}"):
            if p.startswith(prefix):
                return "~" + p[len(prefix):]
    return p


def _summarize_cwd(p: str) -> str:
    """Folder names under the home dir can name a course or an institution
    (#429 follow-up), so the report keeps only where cwd sits, not what it's
    called."""
    if p == "~":
        return "~"
    if p.startswith("~"):
        return "~/\u2026"
    return "(outside home directory)"


def _bundle_context(args, local_user: str) -> dict[str, str]:
    """Toolkit version + machine summary + cwd shorthand + optional log."""
    cwd = _summarize_cwd(_sanitize_path(str(Path.cwd().resolve()), local_user))
    py = sys.version.split()[0]
    plat = f"{platform.system()} {platform.release()}"

    log_excerpt = ""
    if args.from_log:
        try:
            text = Path(args.from_log).read_text(encoding="utf-8", errors="replace")
            # Tail — last ~150 lines is usually the actionable part
            lines = text.splitlines()
            log_excerpt = "\n".join(lines[-150:])
        except Exception as e:
            log_excerpt = f"(could not read {args.from_log}: {type(e).__name__}: {e})"

    return {
        "toolkit_version": __version__,
        "python": py,
        "platform": plat,
        "cwd": cwd,
        "reporter": _reporter_id(),
        "log_excerpt": log_excerpt,
    }


def _render_body(description: str, ctx: dict[str, str]) -> str:
    """Compose the markdown issue body. Description first; metadata in a
    collapsible footer block so the issue is human-skimmable at the top."""
    parts: list[str] = []
    parts.append(description.strip() or "(no description provided)")
    parts.append("")
    parts.append("---")
    parts.append("")
    parts.append("<details><summary>Environment</summary>")
    parts.append("")
    parts.append(f"- canvas-toolbox: `{ctx['toolkit_version']}`")
    parts.append(f"- python: `{ctx['python']}`")
    parts.append(f"- platform: `{ctx['platform']}`")
    parts.append(f"- cwd: `{ctx['cwd']}`")
    parts.append(f"- reporter: `{ctx['reporter']}` (anonymous per-install ID)")
    parts.append("")
    parts.append("</details>")
    if ctx.get("log_excerpt"):
        parts.append("")
        parts.append("<details><summary>Log excerpt (last 150 lines)</summary>")
        parts.append("")
        parts.append("```")
        parts.append(ctx["log_excerpt"])
        parts.append("```")
        parts.append("")
        parts.append("</details>")
    return "\n".join(parts)


# ----------------------------------------------------------------------------
# Scrub — defense in depth before the network call
# ----------------------------------------------------------------------------

def _scrub_body(text: str, extra_names: list[str]) -> tuple[str, int]:
    """Apply the canonical deid scrub against the body before posting."""
    if not text:
        return "", 0
    n = 0
    text = strip_ansi(text)  # before the name match: a code's last letter hides a name
    # Roster names (if a .known_names.txt happens to be in cwd)
    for term in expand_name_terms(extra_names):
        text, k = name_aware_subn(text, term)
        n += k
    # Belt-and-suspenders email + path
    if EMAIL_RE is not None:
        text, k1 = EMAIL_RE.subn("[REDACTED-EMAIL]", text)
        n += k1
    if USERPATH_RE is not None:
        text, k2 = USERPATH_RE.subn("[REDACTED-PATH]", text)
        n += k2
    # Local username (covers Windows paths + casual mentions)
    local_user = _local_user()
    if local_user and len(local_user) >= 4:
        text, k3 = name_aware_subn(text, local_user)
        n += k3
    return text, n


def _load_local_roster() -> list[str]:
    """If the operator happens to be inside a challenge dir with a
    .known_names.txt, scrub against THAT roster too. Best-effort —
    silent on absence."""
    nf = Path.cwd() / ".known_names.txt"
    if not nf.exists():
        # Walk up a couple levels — they might be one dir deeper
        for parent in Path.cwd().parents[:3]:
            candidate = parent / ".known_names.txt"
            if candidate.exists():
                nf = candidate
                break
        else:
            return []
    try:
        return [ln.strip() for ln in nf.read_text(encoding="utf-8").splitlines()
                if ln.strip() and not ln.lstrip().startswith("#")]
    except Exception:
        return []


# ----------------------------------------------------------------------------
# Editor — fallback through a chain of options
# ----------------------------------------------------------------------------

_DESCRIPTION_TEMPLATE = """\
# Describe the bug

(Replace this section with what happened, what you expected, and what
the toolkit actually did. Lines starting with `#` are kept as headings —
that's fine. Save and close this editor to submit.)


# How to reproduce (if known)

1.
2.
3.


# Anything else

(Optional — feature ask, related issue, the assignment id you were
working on, etc. Nothing student-identifying. The toolkit scrubs
emails / paths / known names / credentials (tokens, keys) locally before
sending; redact anything else manually before saving.)
"""


def _open_in_editor() -> str:
    editor = (os.environ.get("VISUAL") or os.environ.get("EDITOR")
              or shutil.which("nano") or shutil.which("vim") or "")
    if not editor:
        print("No $EDITOR / $VISUAL / nano / vim found. Pass --body \"...\" or "
              "set $EDITOR.", file=sys.stderr)
        return ""
    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as f:
        f.write(_DESCRIPTION_TEMPLATE)
        tmp = f.name
    try:
        subprocess.run([editor, tmp], check=False)
        return Path(tmp).read_text(encoding="utf-8")
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass


# ----------------------------------------------------------------------------
# Network
# ----------------------------------------------------------------------------

def _post_to_worker(endpoint: str, payload: dict, timeout: float = _TIMEOUT) -> tuple[int, dict]:
    r = requests.post(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "User-Agent": _USER_AGENT,
            "Content-Type": "application/json; charset=utf-8",
        },
        timeout=timeout,
    )
    try:
        return r.status_code, r.json()
    except ValueError:
        return r.status_code, {"raw": r.text}


def _bug_payload(title: str, body: str) -> dict:
    return {"title": title, "body": body, "toolkit_version": __version__,
            "user_agent": _USER_AGENT}


def _comment_payload(issue: int, body: str) -> dict:
    return {"issue": issue, "body": body, "toolkit_version": __version__,
            "user_agent": _USER_AGENT}


# ----------------------------------------------------------------------------
# Main
# ----------------------------------------------------------------------------

def _saved(drop: bool, dry_run: bool) -> int:
    kept = sr.waiting()
    if not kept:
        print("No saved report is waiting.")
        return 0
    if dry_run:
        print("Saved, not sent: " + ", ".join(sr.name(r) for _, r in kept))
        return 0
    if drop:
        for path, _ in kept:
            path.unlink(missing_ok=True)
        print(f"Dropped: {', '.join(sr.name(r) for _, r in kept)}")
        return 0
    for line in sr.send(all_of_them=True, timeout=_TIMEOUT):
        print(line)
    if left := sr.waiting():
        print("Not sent, still saved: " + ", ".join(
            f"{sr.name(r)} ({sr.reason(r) or 'the report service is busy or out of reach'})"
            for _, r in left), file=sys.stderr)
        return 2
    return 0


def main() -> int:
    force_utf8_console()  # Fix issue #123 — Windows cp1252 console crash

    ap = argparse.ArgumentParser(
        description="Report a canvas-toolbox bug without needing a GitHub account "
                    "or the `gh` CLI. Posts to the bug-intake worker; the worker "
                    "files the GitHub issue.")
    ap.add_argument("--version", action="version", version=f"canvas-toolbox {__version__}")
    ap.add_argument("--title", default=None,
                    help="One-line issue title. Prompted if omitted. Mutually "
                         "exclusive with --issue.")
    ap.add_argument("--issue", type=int, default=None, metavar="N",
                    help="Comment on issue N instead of filing a new one (#275). "
                         "N must be an issue THIS TOOL filed — the worker refuses "
                         "any other number. Mutually exclusive with --title.")
    ap.add_argument("--body", default=None,
                    help="Issue/comment body (markdown). Opens $EDITOR if omitted "
                         "(and --from is unused).")
    ap.add_argument("--from", dest="from_log", default=None,
                    help="Path to a log / stack trace to attach. Last 150 lines included.")
    ap.add_argument("--dry-run", action="store_true",
                    help="Show what WOULD be sent (title + scrubbed body). Don't POST.")
    ap.add_argument("--endpoint", default=None,
                    help="Override the worker endpoint URL (advanced; default reads "
                         "the constant in this file — /bug or /comment depending on "
                         "--issue).")
    ap.add_argument("--send-saved", action="store_true",
                    help="Send every report kept from earlier, also those that may have arrived.")
    ap.add_argument("--drop-saved", action="store_true", help="Delete the reports kept from earlier.")
    args = ap.parse_args()
    if args.send_saved or args.drop_saved:
        return _saved(args.drop_saved, args.dry_run)

    if args.issue is not None and args.title:
        print("ERROR: --issue and --title are mutually exclusive — a comment has "
              "no title.", file=sys.stderr)
        return 1
    if args.issue is not None and args.issue <= 0:
        print("ERROR: --issue must be a positive issue number.", file=sys.stderr)
        return 1

    commenting = args.issue is not None
    endpoint = args.endpoint or (_COMMENT_ENDPOINT if commenting else _ENDPOINT)

    # Title (bug mode only — a comment has none)
    title = ""
    if not commenting:
        title = (args.title or "").strip()
        if not title and not args.dry_run:
            try:
                title = typed_answer("Bug title (one line): ").strip()
            except KeyboardInterrupt:
                title = ""
            if not title:
                print("\nAborted: a report needs a title (--title).", file=sys.stderr)
                return 1
        if not title:
            title = "(no title)"

    # Body
    body_src = args.body
    if body_src is None:
        body_src = _open_in_editor()
    if not (body_src or "").strip():
        print("Empty body — nothing to report. Aborted.", file=sys.stderr)
        return 1

    # Bundle context + render
    local_user = _local_user()
    ctx = _bundle_context(args, local_user)
    rendered = _render_body(body_src, ctx)

    # Scrub (defense in depth — worker scrubs again)
    roster = _load_local_roster()
    scrubbed, n_scrubs = _scrub_body(rendered, roster)
    scrubbed_title, _ = _scrub_body(title, roster)
    # Credentials (#462): removed from the title, the body and any attached log,
    # then checked again by a separate, looser test before anything is sent.
    scrubbed, kinds = redact_secrets(scrubbed)
    scrubbed_title, kinds_t = redact_secrets(scrubbed_title)
    kinds = list(dict.fromkeys(kinds + kinds_t))
    n_scrubs += scrubbed.count(CREDENTIAL_MARK) + scrubbed_title.count(CREDENTIAL_MARK)
    left = find_secrets(scrubbed) + find_secrets(scrubbed_title)
    if left:
        print(f"⛔ Something in the report still looks like a credential "
              f"({', '.join(dict.fromkeys(left))}), so nothing was sent. Take it out of "
              "the text or the attached log and try again.", file=sys.stderr)
        return 2
    if kinds:
        print(f"  Removed from the report: {', '.join(kinds)}. The report doesn't "
              "include it.", file=sys.stderr)
        if any(k in REVOKE_KINDS for k in kinds):
            print("  If that was a real credential, revoke it and make a new one (a "
                  "Canvas token: Account → Settings → Approved Integrations). If this "
                  "report is about a credential being exposed, don't send it here: "
                  "see .github/SECURITY.md for the private route.", file=sys.stderr)

    if args.dry_run:
        print("=== DRY RUN — not posting ===")
        if commenting:
            print(f"issue: #{args.issue}")
        else:
            print(f"title: {scrubbed_title}")
        print(f"endpoint: {endpoint or '(unset — see edge-infra/workers/bug-intake-worker/README.md)'}")
        print(f"body length: {len(scrubbed)} chars  (after {n_scrubs} redaction(s))")
        print()
        print(scrubbed)
        return 0

    if not endpoint:
        print("⛔ endpoint not set. The bug-intake worker hasn't been deployed yet, "
              "or the URL hasn't been wired into this file. See "
              "edge-infra/workers/bug-intake-worker/README.md for the one-time setup. "
              "Until then, file the bug at "
              "https://github.com/chaz-clark/canvas-toolbox/issues/new", file=sys.stderr)
        return 2

    verb = "comment" if commenting else "bug"
    # The local preview (#462): what is about to leave, after every scrub.
    print("=== What will be sent ===")
    if not commenting:
        print(f"title: {scrubbed_title}")
    print(scrubbed)
    print("=== end ===")
    if sys.stdin.isatty():
        try:
            go = input(f"Send this {verb}? [y/N] ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            go = ""
        if go not in ("y", "yes"):
            print("Not sent.", file=sys.stderr)
            return 1
    print(f"  scrubbed {n_scrubs} item(s) (names, emails, paths, credentials) from the "
          f"{verb} body. Posting...")
    t0 = time.monotonic()
    payload = (_comment_payload(args.issue, scrubbed) if commenting
               else _bug_payload(scrubbed_title, scrubbed))
    try:
        status, resp = _post_to_worker(endpoint, payload)
    except requests.RequestException as e:
        gone = sr.never_arrived(e)
        sr.keep(endpoint, payload, "" if gone else sr.MAY_HAVE)
        print(f"⛔ Not sent: the report service couldn't be reached ({type(e).__name__}). The report is "
              "saved and goes by itself at the start of a later session." if gone else
              f"⛔ Unsure: the connection dropped ({type(e).__name__}), so the report may have arrived. "
              "It's saved, and you'll be asked at the start of a later session before it's sent again.",
              file=sys.stderr)
        return 2
    dt = time.monotonic() - t0

    if 200 <= status < 300:
        url = (resp or {}).get("url")
        if url:
            if commenting:
                print(f"✓ comment posted: {url}  ({dt:.1f}s)")
            else:
                num = (resp or {}).get("number")
                print(f"✓ filed: {url}  ({dt:.1f}s)")
                if num:
                    print(f"  (issue #{num} on chaz-clark/canvas-toolbox)")
            print("  Thank you. The maintainer will triage shortly.")
            return 0
        print(f"✓ worker accepted (status {status}, no URL returned): {resp}")
        return 0

    if status == 429:
        sr.keep(endpoint, payload)
        print(f"⛔ rate-limited (status 429): {resp}", file=sys.stderr)
        print("   Not sent yet: the report service is busy. The report is saved and goes by itself "
              "at the start of a later session.", file=sys.stderr)
        return 2

    if status == 403 and commenting:
        print(f"⛔ refused (status 403): {resp}", file=sys.stderr)
        print(f"   Issue #{args.issue} was not filed through this tool — the worker "
              "only comments on issues it itself created. File a new issue instead, "
              "or comment manually at "
              f"https://github.com/chaz-clark/canvas-toolbox/issues/{args.issue}",
              file=sys.stderr)
        return 2

    if status == 503 and commenting:
        print(f"⛔ worker not ready to accept comments (status 503): {resp}", file=sys.stderr)
        sr.keep(endpoint, payload)
        print("   It's saved and goes by itself at the start of a later session.", file=sys.stderr)
        return 2

    print(f"⛔ worker rejected (status {status}): {resp}", file=sys.stderr)
    if status >= 500:
        why = sr.why_unsent(status)
        sr.keep(endpoint, payload, why)
        print("   Unsure: it may have been filed. It's saved, and you'll be asked at the start of a later "
              "session before it's sent again." if why else
              "   Not sent. It's saved and goes by itself at the start of a later session.", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())

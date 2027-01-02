#!/usr/bin/env python3
"""PreToolUse guardrail — grades reach Canvas ONLY through grader_push.py (#213).

WHY THIS EXISTS
  Every in-tool safeguard (grader_push.py's HG-5 gate from #207/#214, and
  canvas_course_guard) lives INSIDE the tools, so they share one bypass: not
  calling the tool. In the KC1/KC2 incident an agent hand-wrote a
  `/tmp/push_kc_grades.py` that hit the Canvas API directly and every gate was
  moot. In-tool enforcement cannot catch "the tool was never used" — only a seam
  ABOVE the tools can. Claude Code PreToolUse hooks are that seam: harness-
  enforced, the model cannot disable them.

WHAT IT DENIES
  - Bash: a direct Canvas grade/comment write in the command string (a write verb
    — requests.put/post, curl/wget -X PUT/POST — aimed at a Canvas submissions
    endpoint or grade payload). ALSO the RUN of an existing bypass script: for a
    `python x.py` / `uv run … x.py` command it reads x.py and blocks if the file
    body carries that write signature (the create/edit hooks can't catch a script
    that already exists, and the write is hidden inside the file). Running the
    sanctioned tools under lib/tools/ is exempt from that read. ALSO a raw READ of a FERPA
    Zone-2 file in the shell (`cat`/`head`/`tail`/`less`/python `open()` on
    .keymap.json et al.) — the Read-tool block below doesn't cover `cat`, so an agent
    denied Read reached for the shell to reconstruct the code↔user_id map (#270).
    Metadata (`wc`/`ls`/`stat`) is not a read and still passes; a text filter
    (`grep`, `cut`, `sed`, `awk`) on a local-only file is one (#872). Only the part of a
    command that runs a lib/tools/ script is exempt from the shell checks (#738). That
    part is stopped when it's given the safeguards' own files, where a report could
    replace them (_OWN_FILES).
  - Write/Edit: creating/editing a file (outside lib/tools/) whose contents carry
    that same Canvas-write signature — this catches the bypass SCRIPT at creation,
    which is the only reliable catch (a Bash hook can't see inside `python x.py`).
  - Read: FERPA Zone-2 files (.deid_master.csv et al.) — the AGENTS.md discipline,
    enforced deterministically instead of by instruction (#212).
  - A command that reads a whole folder holding a Zone-2 file or `.env` (whole_folder_read).
  - Running a script that isn't the toolkit's and would show a local-only file or the token in `.env`: it's read
    first (script_shows_local_only). Counts, codes and scores pass.
  - PowerShell and Monitor are read as Bash, and NotebookEdit as Write, so all of this covers
    them (as_bash).
  - SendUserFile and Artifact: sending or publishing a Zone-2 file or `.env`.
  - Grep: a search that would show lines of a Zone-2 file or `.env`.

WHAT IT ASKS (does not deny — forces a human prompt) (#264, #265)
  - Bash: every grader_push.py run that writes (--update; --push, its old spelling, is
    matched the same, #493), --grade-only, --test-user and --retract included (#1074),
    and --mark-reviewed (the review attestation) for AI-drafted comments.
    grader_push honors --yes on that path (no terminal keystroke — that
    dead-ended non-technical faculty at a shell), so an agent could `--mark-reviewed
    --yes` and self-attest review without ever showing the human _all_comments.md,
    then push (#265). The hook returns permissionDecision "ask" at each checkpoint,
    forcing Claude Code to prompt the instructor; their in-chat click is the
    attestation the agent cannot skip or forge. (In full bypass-permissions mode
    nothing prompts — an explicit opt-out, honestly out of scope.)

WHAT IT DOES NOT DO (honest limits)
  Regex on a command / file body is not a semantic firewall. A determined agent
  can obfuscate (eval, base64, variable indirection) past it. This decisively
  raises the bar against the ACTUAL failure mode (pattern-matching a /tmp push
  script), but true closure needs the capability layer (a read-scoped agent token
  + a write-proxy). See docs/grading_enforcement_A3.md.

HOW CLAUDE CODE INVOKES IT (Codex's own hook, automatic_codex.py, uses `shell_refusal`
and `sequence_refusal`)
  Registered as a PreToolUse hook (HOOK_MATCHER). Claude Code
  pipes the tool call as JSON on stdin; exit 2 blocks the call and the stderr text
  is fed back to the agent (so the denial redirects it to grader_push.py). If its
  check of a step (`evaluate` or `ask_reason`) hits an error it asks instead (#648):
  a permission prompt, so a bug there doesn't let the step through unasked, and the
  session isn't bricked either (the instructor can still click Allow). Input that
  isn't a tool call (unreadable, or not a JSON object) still passes: there's no step
  to describe. An error at import (a broken pattern) still exits 1 and isn't caught.
"""
from __future__ import annotations

import fnmatch
import functools
import glob
import itertools
import json
import os
import posixpath
import re
import shlex
import subprocess
import sys
from pathlib import Path

# A write verb: an HTTP mutation, however the script spells it.
_WRITE_VERB = re.compile(
    r"requests\.(put|post)\b"
    r"|httpx?\.(put|post)\b"
    r"|\b(curl|wget)\b[^\n]*(?:-X|--request|--method)[\s=]*[\"']?(PUT|POST)"
    # curl sends data as a POST, unless -G asks for a read
    r"|\bcurl\b(?![^\n]*\s(?:-G|--get)\b)[^\n]*\s(?:-d|-F|--data[\w-]*|--form[\w-]*|--json)\b"
    r"|\.(put|post)\("  # generic client.put(/.post(
    # The method passed as a word: requests.request("PUT", …), and the shared retry
    # wrapper the sanctioned writers use, _cr.request("PUT", …) / _req("PUT", …) (#605).
    # _cr.answer("PUT", …) and send_once(…), which send a grade or comment too.
    r"""|\b(request|_req|answer)\(\s*["'](put|post)["']|\bsend_once\(""",
    re.IGNORECASE,
)

# Canvas grade-write context: the submissions endpoint or a grade/comment payload.
#
# `/assignments/<anything>/submissions` rather than `/assignments/\d+/submissions`
# because real code builds the path with an f-string — `/assignments/{aid}/submissions`
# has no literal digits and the anchored form misses it entirely.
#
# There used to be a `canvas.*submission` catch-all here. It matched any line
# containing both words, including PROSE: a legitimate setup script was blocked
# because its docstring said "the justification comes in as a Canvas submission
# COMMENT instead" — documentation of what the script deliberately does NOT do,
# read as evidence that it does (#297). The endpoint pattern below covers the real
# cases it was there for, without matching English.
#
# `/quizzes/<anything>/submissions` (v2, #317 Phase 9): a Classic Quiz grade can
# be changed WITHOUT ever touching posted_grade or an /assignments/.../submissions
# URL — grader_quiz_clear_pending.py zeroes a pending question's score via
# PUT .../quizzes/{qid}/submissions/{id} with {"quiz_submissions": [{"questions":
# {q: {"score": 0}}}]}. Found by a cross-check that every sanctioned grade/comment
# writer's actual payload matches what this pattern would flag (#317 Phase 9) — a
# hand-written bypass mimicking that exact shape would have gone undetected.
# Its New Quiz path (#427) sends entered_score again via posted_grade on the
# /assignments/.../submissions URL, which the first pattern already covers.
_CANVAS_CTX = re.compile(
    r"/api/v1/courses/\d+/assignments/\d+/submissions"
    r"|/assignments/[^/\s\"']+/submissions"
    r"|/quizzes/[^/\s\"']+/submissions"
    r"|/submissions/\d+"
    r"|posted_grade"
    r"|submission\[submission\]"
    r"|comment\[text_comment\]",
    re.IGNORECASE,
)


def _code_only(body: str) -> str:
    """Strip comments and docstrings from a Python source body (#297).

    The run-catch reads a script's SOURCE looking for grade-write code. A docstring
    describing the script — including one saying it does *not* write grades — is not
    executable and must not be evidence. Real payload strings (`"posted_grade"`) are
    kept: only `#` comments and bare-expression docstrings are removed.

    Fails OPEN: anything unparseable returns the original text, so a syntax error or
    a non-Python file can never quietly disable the check.

    BLANKS the offending spans in place rather than rebuilding from tokens.
    Rebuilding re-joins tokens with whitespace, which turns `requests.put(` into
    `requests . put (` and stops `_WRITE_VERB` matching — silently disabling the
    guard. Caught by running the bypass fixtures; offsets must survive untouched."""
    try:
        import io
        import tokenize
        chars = list(body)
        # absolute offset of the start of each 1-indexed line
        starts, off = {}, 0
        for i, line in enumerate(body.splitlines(keepends=True), 1):
            starts[i] = off
            off += len(line)

        def blank(tok):
            a = starts[tok.start[0]] + tok.start[1]
            b = starts[tok.end[0]] + tok.end[1]
            for i in range(a, min(b, len(chars))):
                if chars[i] != "\n":           # keep line structure intact
                    chars[i] = " "

        at_stmt_start = True
        for tok in tokenize.generate_tokens(io.StringIO(body).readline):
            if tok.type == tokenize.COMMENT:
                blank(tok)
                continue
            if tok.type == tokenize.STRING and at_stmt_start:
                blank(tok)                     # bare string statement == docstring
            if tok.type in (tokenize.NEWLINE, tokenize.NL, tokenize.INDENT,
                            tokenize.DEDENT, tokenize.ENCODING):
                at_stmt_start = True
            else:
                at_stmt_start = False
        return "".join(chars)
    except Exception:                          # noqa: BLE001 — fail open, always
        return body

# The sanctioned tool source. Writing Canvas-write code here is legitimate — this
# IS the reviewed tooling (Write/Edit only; a shell command is checked part by part).
_TOOLS_PATH = re.compile(r"/lib/tools/[^/\\]+\.py$")

# Prose/doc files — a code example inside a design doc is not an executable bypass.
_DOC_PATH = re.compile(r"\.(md|markdown|rst|txt)$", re.IGNORECASE)

# FERPA Zone-2 files — never surface to an LLM (AGENTS.md → FERPA discipline, #212).
#
# ONE source list, two compiled forms. They were two hand-maintained regexes with a
# "kept in sync by hand" comment, and they had already drifted: one was case-sensitive
# and used `.*` where the other used `[^/\\]*`. Deriving both removes the hazard.
#
# `(pattern, anchor)` — anchor=True appends `$` in PATH form (a filename suffix, e.g.
# `.keymap.json`); anchor=False is a path fragment that can appear mid-path (e.g.
# `/submissions_raw/`). FILE form is never anchored: it matches anywhere in a shell
# command string, so the Bash branch catches `cat .keymap.json` (#270).
_ZONE2_DEFAULT: list[tuple[str, bool]] = [
    (r"\.deid_master\.csv", True),
    (r"\.known_names\.txt", True),
    (r"\.keymap\.json", True),
    (r"\.fetch_log\.json", True),
    (r"\.review\.csv", True),
    (r"/submissions_raw/", False),
    (r"feedback/_grader[^/\\]*\.csv", True),   # stricter of the two drifted forms
    # The one non-Canvas default, and it earns its place: a D2L/Brightspace Classlist
    # export is the complete identity join for a section — name, username, email, and
    # institutional id on one row per student. The consumer who reported #278 argued
    # no shipped pattern could anticipate it because the filename carries course code,
    # term and timestamp. True of those parts, but `Classlist_Export` is D2L's own
    # export naming and is invariant across institutions — so this IS anticipatable,
    # and it matters: the complaint is that the hook installs and enforces nothing, and
    # a consumer who never writes the config file below would still be unprotected on
    # the most identifying file they hold. Costs Canvas repos nothing (no Canvas
    # artifact is named this). Also matches it sitting in ~/Downloads, unanchored.
    (r"Classlist_Export[^/\\]*\.csv", True),
]

# Course-local additions (#278). The defaults are Canvas-workflow filenames; a
# consumer on another LMS has entirely different name-bearing files (a Brightspace
# course's are `_all_posts.md`, `_roster.json`, `txt_full/` — zero overlap), and
# before this the hook installed, reported `present`, and enforced an empty set for
# them. One regex per line, `#` comments and blanks ignored. Consumer patterns are
# NEVER anchored: over-matching only blocks more reads, under-matching leaks.
_ZONE2_EXTRA_FILE = ".claude/local_only.txt"
# The name before #480 (glossary: "local only", not "Zone 2"). Still read, so a
# course that hasn't run cb_update since keeps every pattern; cb_update copies it
# to the new name and keeps it for clones on an older toolkit. Both are read
# together: a union never drops a pattern, a pick could.
_ZONE2_LEGACY_FILE = ".claude/ferpa_zone2.txt"


def _course_pattern_text(root: Path) -> str | None:
    """The course's own pattern lines, from the new name and the old one together.
    None when neither file is readable."""
    parts = []
    for name in (_ZONE2_EXTRA_FILE, _ZONE2_LEGACY_FILE):
        try:
            parts.append((root / name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
    return "\n".join(parts) if parts else None

# Exemptions (#374). A course that lists a whole directory as Zone-2 (`grading/kc1/`)
# also swallows the instructor-authored files inside it — the rubric and the assignment
# spec are course DESIGN, not student data, and the agent that maintains the course has
# to be able to edit them. A `!`-prefixed line in the extra file, or a default below,
# exempts matching FILES. Two limits keep an exemption from widening the hole:
#   - it lifts only COURSE-LISTED patterns, never `_ZONE2_DEFAULT` — no `!` line can
#     un-protect `.deid_master.csv` or `submissions_raw/`;
#   - it must match the END of the path/token, so it names a file, and a sibling
#     `roster.csv` named in the same command stays blocked.
_ZONE2_EXEMPT_DEFAULT: list[str] = [
    r"(?:^|/)RUBRIC\.md",
    r"(?:^|/)assignment_spec\.md",
]


def _course_root() -> Path | None:
    """The course root as Claude Code reports it to the hook. None outside a hook run."""
    d = os.environ.get("CLAUDE_PROJECT_DIR")
    return Path(d) if d else None


def load_zone2(course_root: Path | None = None) -> tuple[list[tuple[str, bool]], list[str]]:
    """Resolved Zone-2 entries + any extra lines that failed to compile.

    Invalid patterns are DROPPED rather than raised — a guardrail must never brick a
    session over a typo in a config file. They're returned so `zone2_summary()` can
    surface them, because a silently-ignored pattern is exactly the false sense of
    coverage this issue is about."""
    entries, invalid = list(_ZONE2_DEFAULT), []
    root = course_root if course_root is not None else _course_root()
    if root is None:
        return entries, invalid
    text = _course_pattern_text(root)
    if text is None:
        return entries, invalid
    seen = set()
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or line in seen:
            continue                        # a line in both files counts once
        seen.add(line)
        body = line[1:].strip() if line.startswith("!") else line
        try:
            re.compile(body)
        except re.error:
            invalid.append(line)
            continue
        if line.startswith("!"):
            continue                        # exemption — see load_zone2_exempt()
        entries.append((line, False))       # unanchored — see above
    return entries, invalid


def load_zone2_exempt(course_root: Path | None = None) -> list[str]:
    """Shipped exemptions + the course's `!` lines (invalid ones dropped — fail-safe:
    a dropped exemption blocks MORE, and load_zone2() reports it as invalid)."""
    out = list(_ZONE2_EXEMPT_DEFAULT)
    root = course_root if course_root is not None else _course_root()
    if root is None:
        return out
    text = _course_pattern_text(root)
    if text is None:
        return out
    seen = set()
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("!") and line[1:].strip():
            body = line[1:].strip()
            if body in seen:
                continue                    # a line in both files counts once
            seen.add(body)
            try:
                re.compile(body)
            except re.error:
                continue
            out.append(body)
    return out


_TOKEN_STOP = "\\s\"'`;|&<>()"


class Zone2Matcher:
    """`.search()`-compatible matcher: built-in patterns always block; course-listed
    patterns block unless the path (PATH form) or the shell TOKEN the match sits in
    (FILE form) ends in an exempt file (#374)."""

    def __init__(self, defaults: list[str], extras: list[str], exempt: list[str],
                 whole_string: bool):
        self._default = re.compile("|".join(defaults), re.IGNORECASE) if defaults else None
        # One by one: two lines that are fine alone can fail joined, such as a `(?i)` in the second.
        self._extra = [re.compile(e, re.IGNORECASE) for e in extras]
        self._exempt = [re.compile(f"(?:{e})$", re.IGNORECASE) for e in exempt]
        self._whole = whole_string
        self.pattern = "|".join(defaults + extras)

    def _token(self, s: str, m: re.Match) -> str:
        if self._whole:
            return s
        a, b = m.start(), m.end()
        while a > 0 and s[a - 1] not in _TOKEN_STOP:
            a -= 1
        while b < len(s) and s[b] not in _TOKEN_STOP:
            b += 1
        return s[a:b]

    def search(self, s: str):
        if self._default and (m := self._default.search(s)):
            return m
        for extra in self._extra:
            for m in extra.finditer(s):
                tok = self._token(s, m)
                if not any(e.search(tok) for e in self._exempt):
                    return m
        return None


def compile_zone2(entries: list[tuple[str, bool]],
                  exempt: list[str] | tuple = ()) -> tuple[Zone2Matcher, Zone2Matcher]:
    """(PATH form, FILE form) from one entry list. Both IGNORECASE — the PATH form
    used to be case-sensitive, which on a case-insensitive filesystem (macOS default)
    meant `Read .DEID_MASTER.csv` sailed through a block that `cat` caught.
    `exempt` (from load_zone2_exempt) lifts course-listed patterns only."""
    built_in = set(_ZONE2_DEFAULT)
    dpath = [p + ("$" if a else "") for p, a in entries if (p, a) in built_in]
    dfile = [p for p, a in entries if (p, a) in built_in]
    xpath = [p + ("$" if a else "") for p, a in entries if (p, a) not in built_in]
    xfile = [p for p, a in entries if (p, a) not in built_in]
    ex = list(exempt)
    return (Zone2Matcher(dpath, xpath, ex, whole_string=True),
            Zone2Matcher(dfile, xfile, ex, whole_string=False))


def zone2_summary(course_root: Path | None = None) -> dict:
    """For `cb_update` to report — so `present` can't be read as 'covering your
    files'. {'default': int, 'extra': int, 'invalid': [str], 'source': str|None}."""
    entries, invalid = load_zone2(course_root)
    root = course_root if course_root is not None else _course_root()
    src = next((root / n for n in (_ZONE2_EXTRA_FILE, _ZONE2_LEGACY_FILE)
                if (root / n).is_file()), None) if root else None
    return {
        "default": len(_ZONE2_DEFAULT),
        "extra": len(entries) - len(_ZONE2_DEFAULT),
        "exempt_default": len(_ZONE2_EXEMPT_DEFAULT),
        "exempt": len(load_zone2_exempt(course_root)) - len(_ZONE2_EXEMPT_DEFAULT),
        "invalid": invalid,
        "source": str(src) if src and src.is_file() else None,
        "sources": [n for n in (_ZONE2_EXTRA_FILE, _ZONE2_LEGACY_FILE)
                    if root and (root / n).is_file()],
    }


_FERPA_PATH, _FERPA_FILE = compile_zone2(load_zone2()[0], load_zone2_exempt())


# --------------------------------------------------------------------------
# CREDENTIALS (#288). Zone-2 protects student data; nothing protected the API
# token, and consolidating it into `~/.canvas/config` made that worse: five
# repo-local gitignored files became ONE well-known path holding the single
# credential for every course. More valuable, more predictable, and outside the
# repo where repo-scoped protections don't reach.
#
# A leaked token is worse than a leaked name in one specific way — it is
# immediately usable by anyone who finds it, with no institutional relationship
# required, and revocation is the only remedy.
#
# GRADED ON PURPOSE, and the asymmetry is the point:
#   ~/.canvas/config  holds a credential and nothing else -> block Read AND shell.
#                     Nothing legitimate reads it except load_env(), which is
#                     in-process Python and never a tool call.
#   .env              holds course ids and settings an agent legitimately works
#                     with -> block raw SHELL DISPLAY only, leave Read alone.
#                     Blocking Read would also block Edit (the harness requires a
#                     read first), leaving only blind whole-file overwrite, which
#                     is worse than the leak it prevents.
#
# The escape hatch stays open: `grep -o '^[A-Z_]*=' .env` lists KEY NAMES without
# values and isn't a raw-display verb, so checking what's configured still works.
_CRED_READ = re.compile(r"\.canvas/config$", re.IGNORECASE)

# `(?![\w.])` so `.env` matches but `.env.example` and `.envrc` do not — a
# template and a direnv file carry no secret and blocking them is pure friction.
_CRED_SHELL = re.compile(r"\.canvas/config|\.env(?![\w.])", re.IGNORECASE)

# Shared with the pre-push guard: a credential must not reach a remote either.
CREDENTIAL_PATTERNS = (r"\.canvas/config", r"\.env(?![\w.])")


def credential_path_re() -> re.Pattern:
    """Paths that carry a Canvas credential — for the git layer (#285/#288)."""
    return re.compile("|".join(CREDENTIAL_PATTERNS), re.IGNORECASE)


# Shell segment boundaries. The check must run PER SEGMENT, not across the whole
# command: `grep -o '^[A-Z_]*=' ~/.canvas/config | head` was denied because `head`
# appeared *somewhere*, even though the only thing reaching it was key names. The
# denial message recommends that exact command — so the guard was refusing its own
# documented escape hatch, which is how a guardrail stops being respected.

# The sanctioned key-name inspection: `grep -o` with an ANCHORED pattern ending at
# `=`, which by construction emits key names and never a value. Anything else that
# touches a credential file falls through to the raw-read test and is denied — a
# bare `grep '' file` prints every line, so "it's grep" is not itself safe.
# The pattern may end in `=`, or in `=[0-9]*` for a course ID, and nothing else may
# follow it but the file: `'^[A-Z_]*=.*'` prints the values.
_KEYNAME_GREP = re.compile(
    r"""\bgrep(?:\s+-[hnHsEi]+)*\s+-o\s+(['"])\^(?:(?:\[(?:A-Z|a-z|0-9|_)+\]|\w)[*+]?)+"""
    r"""(?:=(?:\[0-9\][*+]?)?)?\1(?:\s+(?!-)(?:[^\s'"]+|"(?:[^"$`]|\$(?!\())*"|'[^']*'))*\s*['"]?\s*$""")
# The same for the course IDs in PowerShell. Written exactly so: -Context would show the lines around them.
_COURSE_IDS_PS = re.compile(
    r"""\s*Select-String\s+-Path\s+(?:[\w./\\:$-]+|"[\w./\\:$ -]+"|'[^']+')\s+-Pattern\s+(['"])_COURSE_ID=\1\s*""", re.IGNORECASE)

# Metadata verbs the constitution already permits on Zone-2 files. No contents.
_METADATA_ONLY = re.compile(r"^\s*(wc|ls|stat|file|du)\b")

# Tools that emit file CONTENTS even though they aren't "display" verbs. `grep ''
# ~/.canvas/config` prints every line, token included — so "it's only a grep" was
# never safe, and `cut -d= -f2-` is precisely how you'd extract a token. These are
# denied on a credential file unless the segment matched the sanctioned key-name
# form above. On a local-only (Zone-2) file they are reads too (#872): `grep <code>`
# prints the whole row, name included, and `cut -f3` the names; the old filtered
# `grep <code> … | cut -f1,2` check is deid_lookup.py now (#853).
_CONTENT_FILTER = re.compile(r"\b(grep|egrep|fgrep|rg|ag|awk|sed|cut|tr|xargs)\b")


# The token file and its folder in the HOME directory. Not a course folder's own
# `.canvas/` (audit records, gradebook mirrors), which carries no credential.
# _TOKEN_DIR_ANY is the folder and anything in it. _TOKEN_DIR lets one thing
# through: a plain file name other than config, for a command that only displays
# it (_DISPLAY_ONLY), and only when that file isn't the token file under another
# name (_token_alias). The instructor's voicing profile, ~/.canvas/FEEDBACK_VOICE.md,
# sits beside the token file and the voicing skill loads it (#684).
_HOME_DIR = (r"(?:~|\$\{?HOME\}?|%USERPROFILE%|\$env:USERPROFILE|/(?:Users|home)/[^/\s'\"]+"
             r"|[A-Za-z]:/Users/[^/\s'\"]+)")
# A plain file name in the folder other than config, ending the word: the one
# thing _TOKEN_DIR lets through. Anything else after the folder (a quote trick
# like con""fig, braces, a subfolder, `..`) still counts as the folder.
_PLAIN_FILE = r"""/+(?!config\b)[A-Za-z0-9_][\w.-]*(?=['"]?(?:[\s;|&)<>]|$))"""
_TOKEN_DIR_ANY = re.compile(_HOME_DIR + r"/+\.canvas(?=/|[\s'\";|&)<>]|$)", re.IGNORECASE)
_TOKEN_DIR = re.compile(_HOME_DIR + r"/+\.canvas(?!" + _PLAIN_FILE + r")(?=/|[\s'\";|&)<>]|$)",
                        re.IGNORECASE)
# Commands that only show a file. Not cp/ln/mv (a copy or link of the token file
# under a plain name), not sed/awk/rg (they can run commands).
_DISPLAY_ONLY = re.compile(r"^\s*(?:cat|head|tail|less|more|bat|nl|wc|grep|egrep|fgrep|ls|stat|file"
                           r"|type|Get-Content|gc)\b", re.IGNORECASE)
_PLAIN_NAME = re.compile(_HOME_DIR + r"/+\.canvas/+([A-Za-z0-9_][\w.-]*)", re.IGNORECASE)
_HOME = Path.home()


def _token_alias(text: str) -> bool:
    """True if a plain file named in the home .canvas folder is the token file under
    another name: a link to it, or a second name for the same file (#684 review)."""
    real = _HOME / ".canvas" / "config"
    for m in _PLAIN_NAME.finditer(text):
        try:
            if os.path.samefile(_HOME / ".canvas" / m.group(1), real):
                return True
        except OSError:
            continue
    return False
_TOKEN_FILE = re.compile(r"\.canvas/+(?:\./)*(?:config\b|[^\s/'\"]*[*?\[])", re.IGNORECASE)
_HOME_GLOB = re.compile(_HOME_DIR + r"/\.[^/\s'\"]*[*?\[]", re.IGNORECASE)
# The two names as separate pieces: Path.home() / ".canvas" / "config", Join-Path,
# and "/.canvas/" + "config" (#732: the folder string ending in a slash, then the
# name as the very next string, so a course's own .canvas/ folder isn't caught).
_SPLIT_NAME = re.compile(r"""\.canvas['"\s,)]""" + r"""[\s\S]*?['"\s,(/]config['"\s,)]"""
                         r"""|\.canvas/['"]\s*[+.,]?\s*['"]config['"]""", re.IGNORECASE)
_HOME_ROOT = re.compile(r"(?:^|\s)['\"]?" + _HOME_DIR + r"/?['\"]?(?=\s|$)", re.IGNORECASE)
_CD = re.compile(r"^\s*(?:cd|pushd|Set-Location|sl|chdir)\b\s*(?P<to>\S*)", re.IGNORECASE)
# Running a toolkit script with an interpreter (or directly). Only that part of a
# command is exempt: tools load the token in-process and never print it.
_RUNS_TOOL = re.compile(r"(?:\b(?:python3?|py)\b[^;|&]*?|^\s*\.?/?)(?:[\w./\\-]*/)?lib/tools/[\w.-]+\.py\b")
# The documented key-name check, exactly: names only, never values.
_KEYNAMES_EXACT = re.compile(r"""^\s*grep\s+-o\s+(['"])\^\[A-Z_\]\*=\1\s+\S+\s*$""")
# Anything that shows, copies, links, loads or opens a file's contents.
_TOKEN_READ = re.compile(
    r"\b(type|Get-Content|gc|Select-String|sls|findstr|cp|copy|Copy-Item|mv|move|"
    r"Move-Item|rsync|scp|tar|zip|base64|dd|sort|uniq|diff|cmp|paste|tac|rev|vi|vim|"
    r"nano|emacs|code|source|iconv|hexdump|column|fold|pr|tee|envsubst|curl|wget|ln|"
    r"python3?|py|node|perl|ruby|ReadAllText|ReadAllLines|OpenText|while)\b"
    r"|(?:^|\s)\.\s|<", re.IGNORECASE)
# Printing the token after something loaded it into the environment.
_ENV_TOKEN = re.compile(
    r"\becho\b[^;|&\n]*\$\{?CANVAS_API_TOKEN\b|\$env:CANVAS_API_TOKEN"
    r"|\bprintenv\b\s*(?:$|[|;&]|CANVAS_API_TOKEN)|^\s*env\s*(?:$|\|)"
    r"|print\s*\([^)\n]*(?:os\.environ\s*(?:\)|\[\s*['\"]CANVAS_API_TOKEN|\.get\s*\(\s*['\"]CANVAS_API_TOKEN)"
    r"|getenv\s*\(\s*['\"]CANVAS_API_TOKEN|dict\s*\(\s*os\.environ)",
    re.IGNORECASE)
_SEARCH_CMD = re.compile(r"^\s*(?:grep|egrep|fgrep|rg|ag|findstr|Select-String|sls)\b", re.IGNORECASE)


def _strip_search_pattern(seg: str) -> str:
    """For grep and friends, drop the search pattern so a search FOR the words
    "~/.canvas" in docs isn't mistaken for reading the file."""
    if not _SEARCH_CMD.search(seg):
        return seg
    return re.sub(r"""(\s)(['"])(?:(?!\2).)*\2""", r"\1", seg, count=1)


def _is_token_file(path: str) -> bool:
    """True if a path the file reader or search tool was given is the token file,
    whatever it's called (a link to it, or a second name for the same file)."""
    try:
        return bool(path) and os.path.samefile(os.path.expanduser(path),
                                               _HOME / ".canvas" / "config")
    except (OSError, ValueError):
        return False


def _words(seg: str) -> list[str] | None:
    """The segment split the way the shell splits it, quotes removed, so
    `con""fig` reads as config and `"it's"` stays one word; None if it won't parse."""
    try:
        return shlex.split(seg)
    except ValueError:
        return None


# Two string literals side by side, joined or not by + or . ("/.can" + "vas/config",
# '~/.can' 'vas/config'). Closing one and opening the next is removed, so the name
# they spell is seen whole (#743). A path computed at run time (from a variable, an
# environment value, chr() or a decoder) is out of a pattern's reach: the hook is a
# tripwire, and the token file's own permissions are the lock.
_LITERAL_JOIN = re.compile(r"""['"]\s*[+.]?\s*['"]""")


def _join_literals(text: str) -> str:
    return _LITERAL_JOIN.sub("", text)


def _names_token(seg: str, in_dir: bool, display: bool = False) -> bool:
    folder = _TOKEN_DIR if display else _TOKEN_DIR_ANY
    return bool(_TOKEN_FILE.search(seg) or folder.search(seg) or _HOME_GLOB.search(seg)
                or _SPLIT_NAME.search(seg) or (display and _token_alias(seg))
                or (in_dir and re.search(r"(?<![\w-])(?:\./)?config\b|\*", seg)))


def token_file_read(cmd: str) -> bool:
    """True if some part of a shell command reads the Canvas token file
    (~/.canvas/config) or prints the token. Checked one part at a time, before any
    other exemption; only a part that runs a toolkit script is exempt, and only
    when it doesn't itself name the token file."""
    in_dir = at_home = upstream = False
    named_var = None
    # Split where the shell does (#724): a `;` or `|` inside quotes is part of the
    # program text, so a path in one statement and a read in the next stay together.
    for _sep, seg in _segments(cmd):
        # before / for \, so an escaped quote stays one (#743); a search pattern isn't a path
        shell_words = _words(_strip_search_pattern(seg))
        seg = seg.replace("\\", "/")
        if _ENV_TOKEN.search(seg):
            return True
        cd = _CD.search(seg)
        if cd:
            to = cd.group("to").strip("'\"").rstrip("/")
            if _TOKEN_DIR_ANY.search(to) or (at_home and to in (".canvas", "./.canvas")):
                in_dir, at_home = True, False
            else:
                in_dir = False
                at_home = to in ("", "~") or bool(re.fullmatch(_HOME_DIR, to, re.IGNORECASE))
            continue
        body = _strip_search_pattern(seg)
        words = _words(body)
        display = bool(_DISPLAY_ONLY.search(body))
        names = _names_token(body, in_dir, display) or (
            words is not None and _names_token(" ".join(words), in_dir, display)) or (
            _names_token(_join_literals(body), in_dir, display)) or (
            shell_words is not None and _names_token(
                _join_literals(" ".join(shell_words)).replace("\\", "/"), in_dir, display))
        if _RUNS_TOOL.search(body):
            # #684: a toolkit run may mention the folder in prose (a bug report's
            # --body): one shell word with a space in it and nothing that runs. The
            # token file itself counts wherever it's named.
            if words is None:
                mentions = names
            else:
                prose = {w for w in words if re.search(r"\s", w) and not re.search(r"[$`]", w)}
                mentions = (_TOKEN_FILE.search(body) or _SPLIT_NAME.search(body)
                            or any(_TOKEN_FILE.search(w) or _SPLIT_NAME.search(w) for w in words)
                            or _names_token(" ".join(w for w in words if w not in prose), in_dir))
            if not mentions:
                continue
        if _SEARCH_CMD.search(seg) and re.search(r"\s-\w*[rR]\b|--recursive|^\s*(?:rg|ag)\b", seg) \
                and _HOME_ROOT.search(body):
            return True                                       # searching all of home
        m = re.match(r"^\s*(?:export\s+)?([A-Za-z_]\w*)=", seg)
        if m and names:
            named_var = m.group(1)
            continue
        if named_var and re.search(rf"\$\{{?{named_var}\b", seg) and \
                (_RAW_READ.search(seg) or _CONTENT_FILTER.search(seg) or _TOKEN_READ.search(seg)):
            return True
        if upstream and (re.search(r"\bxargs\b", seg) or _sep == "|" and _WINDOWS_READ.search(seg)):
            return True
        if not names:
            continue
        upstream = True
        if _KEYNAMES_EXACT.search(seg) or _METADATA_ONLY.search(seg):
            continue
        if _RAW_READ.search(body) or _CONTENT_FILTER.search(body) or _TOKEN_READ.search(body):
            return True
    return False


# A shell variable given a value: `f=…`, `export`/`local`/`declare`/`readonly f=…`,
# or `for f in …` (#738).
_VAR_BIND = re.compile(
    r"""^\s*(?:(?:export|local|declare|typeset|readonly)(?:\s+-\w+)*\s+)?([A-Za-z_]\w*)=(['"]?)(\S+?)\2\s*$"""
    r"""|^\s*for\s+([A-Za-z_]\w*)\s+in\s+(.+?)\s*$""")
# uv options whose value is the next word (`--project canvas-toolbox`).
_UV_VALUE_OPTS = {"--project", "--directory", "--with", "--with-requirements", "--with-editable",
                  "--python", "-p", "--env-file", "--group", "--extra", "--package",
                  "--index", "--index-url", "--extra-index-url", "--find-links", "-f", "-w"}
_TOOL_SCRIPT = re.compile(r"(?:.*/)?lib/tools/[\w.-]+\.py")


def _is_tool_run(seg: str) -> bool:
    """True if this part runs a toolkit script: the tool's path is the script run,
    after `uv run` and its options and an optional python and its options. A tool
    path only mentioned (`python -c "…" lib/tools/x.py`) doesn't count (#738 review).
    A heredoc fed to the tool is its input, so only the text before `<<` is read."""
    words = _words(re.split(r"<<", seg.replace("\\", "/"), maxsplit=1)[0])
    if not words:
        return False
    i = 0
    while i < len(words) and re.fullmatch(r"[A-Za-z_]\w*=.*", words[i]):
        i += 1                              # CB_X=1 uv run …
    if words[i:i + 2] == ["uv", "run"]:
        i += 2
        while i < len(words) and words[i].startswith("-"):
            i += 2 if words[i] in _UV_VALUE_OPTS else 1
    if i < len(words) and re.fullmatch(r"python[\d.]*|py", words[i].rsplit("/", 1)[-1]):
        i += 1
        while i < len(words) and words[i].startswith("-"):
            if words[i] in ("-c", "-m") or words[i].startswith(("-c", "-m")):
                return False
            i += 2 if words[i] in ("-X", "-W") else 1
    return i < len(words) and bool(_TOOL_SCRIPT.fullmatch(words[i]))


def _credential_leak(cmd: str, cred_re: re.Pattern) -> bool:
    """True if any single pipeline/command segment BOTH names a credential file AND
    reads its contents rawly. Segment-scoped so downstream `| head` on already-safe
    output is fine, while `cat file | head` — where the segment touching the file is
    the raw read — is not. Split where the shell does, quotes respected (#724).
    Copying it out counts as reading it (#729), and so does handing a name piped
    from an earlier part to xargs. Only a part that runs a toolkit script is exempt."""
    upstream = False
    cred_vars: dict[str, str] = {}         # shell variables holding a credential path (#738)
    for _sep, seg in _segments(cmd):
        for name, value in cred_vars.items():
            seg = re.sub(rf"\$\{{?{name}\b\}}?", lambda _m, v=value: v, seg)
        if _is_tool_run(seg):
            continue                       # a toolkit run loads it in-process
        bind = _VAR_BIND.match(seg)
        if bind:
            name, value = bind.group(1) or bind.group(4), bind.group(3) or bind.group(5)
            if cred_re.search(value):
                cred_vars[name] = value
            else:
                cred_vars.pop(name, None)
        if upstream and re.search(r"\bxargs\b", seg) and (
                _RAW_READ.search(seg) or _CONTENT_FILTER.search(seg.split("xargs", 1)[1])
                or _copies_out(seg.split("xargs", 1)[1], re.compile(r"\S"))):
            return True
        if upstream and _sep == "|" and _WINDOWS_READ.search(seg):
            return True                    # PowerShell pipes the file itself: `gci .env | gc`
        if not cred_re.search(seg):
            continue                       # this segment doesn't touch the file
        if _LOOP_INPUT.match(seg) and "<<" in seg:
            return True                    # #743: a reading loop is fed these names
        if _COURSE_IDS_PS.fullmatch(seg):
            continue
        upstream = True
        if _KEYNAME_GREP.search(seg) or _METADATA_ONLY.search(seg):
            continue                       # sanctioned: key names / metadata only
        if _RAW_READ.search(seg) or _CONTENT_FILTER.search(seg) or _copies_out(seg, cred_re):
            return True
    return False


# PowerShell's and cmd's ways to show a file. The short names count only where a command
# starts: `find -type f` and "the type of .env" in a commit message aren't reads.
_WINDOWS_READ = re.compile(
    r"(?i:(?<![\w-])(?:Get-Content|Select-String|findstr|Import-Csv|Format-Hex|certutil)(?![\w-])"
    r"|\b(?:ReadAll(?:Text|Lines|Bytes)|ReadLines|OpenText|OpenRead|StreamReader)\b"
    r"""|(?:^|[({&=;|\n]|\s(?:-c|-Command|/c|/k)\s+['"]?|(?:powershell|pwsh)(?:\.exe)?\s+['"])\s*"""
    r"""(?:(?:type|gc|sls|ipcsv|fhx)(?=\s|$)|find(?:\s+/[a-z])*\s+"[^"]*"\s+(?!-)\S))""")


# Raw display / read of a file's contents. The constitution forbids these on Zone-2
# files ("not with Read, cat, head, tail, or bare grep"). Deliberately EXCLUDES the
# sanctioned filtered verification (`grep <code> .deid_master.csv | cut -d',' -f1,2`,
# and `wc -l`/`ls`/`stat`) — those don't dump raw rows, so they still pass.
_RAW_READ = re.compile(  # case-sensitive: match the `head` command, not git `HEAD`
    r"\b(cat|bat|head|tail|less|more|nl|xxd|od|strings|base64)\b"
    r"|\bopen\s*\(|\.read(?:_text|lines)?\s*\(|\bjson\.load\b|" + _WINDOWS_READ.pattern
)
# On a local-only file, a text filter shows its contents as surely as `cat` (#872).
_LOCAL_ONLY_READ = re.compile(_RAW_READ.pattern + r"|\b(grep|egrep|fgrep|rg|ag|awk|sed|cut)\b"
                              r"|(?:^|[\s(])(?<!git )(sort|uniq|diff|comm|paste|column|tac|jq)\s")


# Stdin-only display filters. After a pipe these read the PREVIOUS command's output,
# never a file operand, so `python make.py out.js | tail -8` reads nothing from the
# path it writes to (#334). Only `head|tail|less|more|nl` — `cat`, `open(`, `json.load`
# stay raw reads wherever they appear.
_STDIN_FILTER = re.compile(r"^\s*(head|tail|less|more|nl)\b")


_HEREDOC = re.compile(r"<<-?\s*(['\"]?)([A-Za-z_]\w*)\1")

# A heredoc body is CODE only when the segment feeds it to an interpreter
# (`python3 - <<PY`, `bash <<EOF`, `cat <<EOF | python3 -` — the body attaches to the
# `python3 -` segment). Fed to `cat`/`tee`/`wc` it is TEXT being written, and a report
# that mentions a Zone-2 file by name is not a read of it (#338).
_INTERPRETER = re.compile(
    r"\b(python3?|node|perl|ruby|php|Rscript|bash|sh|zsh|osascript)\b")
_INTERPRETER_NAMES = {"python", "python3", "node", "perl", "ruby", "php",
                      "Rscript", "bash", "sh", "zsh", "osascript"}


# #729: commands that put a file's contents somewhere else. A copy of .env under
# another name is a file this hook doesn't know, so copying one out counts as
# showing it. Writing TO .env (`cp .env.example .env`) is not a copy out.
# Copy verbs: every operand but the last is a source (all of them after -t).
_COPY_VERBS = {"cp", "copy", "copy-item", "cpi", "mv", "move", "move-item", "mi", "ln",
               "rsync", "scp", "install", "xcopy", "ditto", "rename-item", "rni", "ren"}
# Archive and transfer verbs: any operand is read.
_ARCHIVE_VERBS = {"tar", "zip", "7z", "gzip", "bzip2", "xz", "compress-archive", "robocopy",
                  "mklink", "curl", "wget"}
_OUT_VERBS = _COPY_VERBS | _ARCHIVE_VERBS | {"dd", "new-item", "ni"}
_OUT_VERB_ANY = re.compile(r"(?<![\w-])(?:" + "|".join(sorted(_OUT_VERBS)) + r")(?![\w-])",
                           re.IGNORECASE)
# Options whose value names what is left OUT (`rsync --exclude .env`), or where
# the output goes (`curl -o`): never a source.
_SKIP_VALUE = {"--exclude", "--exclude-from", "-X", "-o", "--output", "-O"}
# PowerShell options whose value is a source.
_PS_SOURCE = {"-path", "-literalpath", "-lp"}
# Program code that copies, moves, links or renames a file: a call whose first
# argument is the file (shutil.copy, os.link, os.symlink), or a method on a Path.
_CODE_ARG_VERBS = r"(?:copy\w*|move|symlink(?:_to)?|(?:hard)?link(?:_to)?|rename|replace)"
_CODE_RECV_VERBS = r"(?:copy\w*|move|rename|replace|link_to)"
_ENV_STR = r"""['"][^'"]*\.env['"]"""
# A .env path as code writes it: a string, os.path.join(…, '.env'), Path(…) / '.env' (#743).
_ENV_PATH = (rf"""(?:{_ENV_STR}|os\.path\.join\([^;\n]*?{_ENV_STR}\s*\)"""
             rf"""|Path[\w.]*\([^;\n]*?\)\s*/\s*{_ENV_STR})""")
_KW_ARG = r"(?:\w+\s*=\s*)?"               # copyfile(src=…): a keyword before the value
_SRC_KW = r"[^;\n]*?\b(?:src|source)\s*=\s*"  # … or a later src= keyword
# ... whose first argument, or Path, is a .env.
_CODE_COPY = re.compile(
    rf"""\b{_CODE_ARG_VERBS}\s*\(\s*{_KW_ARG}{_ENV_PATH}|\b{_CODE_ARG_VERBS}\s*\({_SRC_KW}{_ENV_PATH}"""
    rf"""|Path\(\s*{_ENV_STR}\s*\)\s*\.\s*{_CODE_RECV_VERBS}\s*\(""",
    re.IGNORECASE)
_INTERPRETER_LOWER = {n.lower() for n in _INTERPRETER_NAMES}
# A variable in program code holding a .env path, or a Path to one (#738).
_CODE_ENV_VAR = re.compile(
    rf"""\b([A-Za-z_]\w*)\s*=\s*(?:{_ENV_PATH}|Path\(\s*{_ENV_STR}\s*\))""")


def _code_copies(seg: str) -> bool:
    """Program code copying, moving, linking or renaming a .env, named directly
    or through a variable (`p = '.env'; shutil.copy(p, 'o')`)."""
    if _CODE_COPY.search(seg):
        return True
    for name in {m.group(1) for m in _CODE_ENV_VAR.finditer(seg)}:
        n = re.escape(name)
        if re.search(rf"""\b{_CODE_ARG_VERBS}\s*\(\s*{_KW_ARG}{n}\b|\b{_CODE_ARG_VERBS}\s*\({_SRC_KW}{n}\b"""
                     rf"""|(?:Path\(\s*{n}\s*\)|\b{n})\s*\.\s*{_CODE_RECV_VERBS}\s*\(""", seg):
            return True
    return False
_STDIN_FROM = re.compile(r"""(?<![<\d])\d?<(?![<(&])\s*(['"]?)([^\s;|&<>'"]+)\1""")


def _copies_out(seg: str, cred_re: re.Pattern) -> bool:
    """True if this segment copies, moves, links, uploads or archives a credential
    file, or feeds it to a command on standard input. The copy command may sit
    after a wrapper (sudo, env, git, aws s3). A segment that won't parse counts
    when it names such a command."""
    if any(cred_re.search(m.group(2)) for m in _STDIN_FROM.finditer(seg)):
        return True
    words = _words(seg)
    if words is None:
        return bool(_OUT_VERB_ANY.search(seg) or (_INTERPRETER.search(seg) and _code_copies(seg)))
    names = [re.split(r"[/\\]", w)[-1].lower() for w in words]
    if _code_copies(seg) and any(re.fullmatch(r"python[\d.]*", n) or n in _INTERPRETER_LOWER
                                      for n in names):
        return True
    at = next((i for i, n in enumerate(names) if n in _OUT_VERBS), None)
    if at is None:
        return False
    verb, args = names[at], words[at + 1:]
    if any("{" in w and cred_re.search(w) for w in args):
        return True                          # cp .env{,.bak}: the shell makes the names
    if verb == "dd":
        return any(w.startswith("if=") and cred_re.search(w) for w in args)
    operands, skip, to_dir = [], False, False
    for i, w in enumerate(args):
        if skip:
            skip = False
            continue
        low = w.lower()
        if low in _PS_SOURCE or (low == "-target" and verb in ("new-item", "ni")):
            if i + 1 < len(args) and cred_re.search(args[i + 1]):
                return True
            skip = True
        elif w in _SKIP_VALUE or low == "-destination" or (w == "-x" and verb == "zip"):
            skip = True
        elif w.startswith("--target-directory") or re.fullmatch(r"-[a-z]{0,3}t(?:[a-z]{0,3}|[/.~$].*)", w):
            to_dir = True
        elif not w.startswith("-"):
            operands.append(w)
    if verb in ("new-item", "ni"):
        return False
    if verb in _ARCHIVE_VERBS:
        return any(cred_re.search(w) for w in operands)
    return any(cred_re.search(w) for w in (operands if to_dir else operands[:-1]))


# Commands that turn their input lines into arguments (#732).
_ARGS_FROM_INPUT = re.compile(r"\b(?:xargs|parallel)\b")
# The `done` that closes a shell loop, and the `while`/`until` that opens one. A
# heredoc on `done` is the loop's input; when the loop's body reads, copies or
# filters a variable (`while read f; do cat "$f"`), its lines are file names (#743).
# Out of reach: a heredoc that reaches the loop through a pipe (`done <<EOF | head`)
# or a `{ …; } <<EOF` group, where the body attaches to another part.
_LOOP_INPUT = re.compile(r"\s*done\b")
_LOOP_START = re.compile(r"\s*(?:while|until)\b")


def _loop_reads(segs: list[tuple[str, str]]) -> bool:
    """The loop the next `done` closes reads, copies or filters a variable."""
    for k in range(len(segs) - 1, -1, -1):
        if _LOOP_START.match(segs[k][1]):
            return any("$" in t and (_RAW_READ.search(t) or _OUT_VERB_ANY.search(t)
                                     or _CONTENT_FILTER.search(t)) for _, t in segs[k:])
    return False


# A command-start boundary: `;` `&&` `&` `||` `|` `(` a backtick, or `$(`. Used to
# find the word that actually governs a `<<` heredoc, as opposed to an unrelated
# interpreter name mentioned earlier in the same string (#374 item 4).
_CMD_BOUNDARY = re.compile(r";|&&|&|\|\||\||\(|`|\$\(")


def _heredoc_owner(pre: str) -> str:
    """The command word immediately before a `<<` at the end of `pre` — the first
    word after the LAST command-start boundary in `pre`, or after its own start if
    there is none. `... --body "$(cat <<'BODY'` -> "cat", not "python3" from
    earlier in the line — that's the #374 item-4 bug: an unanchored interpreter
    search credited a heredoc to whichever command merely appeared anywhere
    earlier, not to the one actually consuming it."""
    last_end = 0
    for bm in _CMD_BOUNDARY.finditer(pre):
        last_end = bm.end()
    wm = re.match(r"\s*([^\s;&|()`'\"]+)", pre[last_end:])
    return wm.group(1) if wm else ""


def _mask_quoted_heredocs(text: str) -> str:
    """Heredocs the char-scan in `_segments` never sees, because they sit inside an
    outer quote it hasn't closed yet — `--body "$(cat <<'BODY' ... BODY)"` is real,
    common bash: a heredoc inside `$(...)` is lexed by the INNER command list
    regardless of the quote wrapped around the whole substitution for word-splitting
    (#374 item 4). Left alone, that body's literal text (a bug report mentioning
    Zone-2 filenames in prose, say) sits in the segment same as real code and reads
    as a match. Applies the SAME interpreter-vs-text-verb distinction `_segments`
    already uses for the unquoted shape: `cat`/`tee`/`wc`/… feeding a heredoc are
    building a STRING, so that body is masked before the read/path regexes see it;
    an interpreter is still running CODE that may itself read a real file
    (`$(python3 <<'PY' ... PY)`), so that body is left untouched and still scanned."""
    out, pos = [], 0
    for m in _HEREDOC.finditer(text):
        tag = m.group(2)
        nl = text.find("\n", m.end())
        if nl == -1:
            continue                        # no body on this line — not a real heredoc use
        term = re.search(rf"(?m)^\s*{re.escape(tag)}\s*$", text[nl + 1:])
        if not term:
            continue                        # unterminated in view — fail open, don't guess
        body_end = nl + 1 + term.end()
        owner = _heredoc_owner(text[pos:m.start()]).rsplit("/", 1)[-1]
        out.append(text[pos:m.end()])
        if owner not in _INTERPRETER_NAMES:
            out.append(re.sub(r"[^\n]", "x", text[m.end():body_end]))
        else:
            out.append(text[m.end():body_end])
        pos = body_end
    out.append(text[pos:])
    return "".join(out)


# The plain split, used only as a fallback when a command ends inside a quote: the
# shell would refuse such a command, so the quote-aware split misread it (#724).
_PLAIN_SPLIT = re.compile(r"\|\||&&|[;|\n]")


def _substitutions(body: str) -> list[str]:
    """The commands an unquoted heredoc body runs: each `$(…)` and `…` (#731). An
    unbalanced `$(` counts the rest of the body (fail closed)."""
    found = re.findall(r"`([^`]*)`", body)
    i = body.find("$(")
    while i >= 0:
        depth, j = 1, i + 2
        while j < len(body) and depth:
            depth += {"(": 1, ")": -1}.get(body[j], 0)
            j += 1
        found.append(body[i + 2:j - 1] if depth == 0 else body[i + 2:])
        i = body.find("$(", j)
    return found


def _segments(cmd: str) -> list[tuple[str, str]]:
    """Split a shell command into [(separator_before, text)] at `||` `&&` `;` `|` and
    newlines that sit OUTSIDE quotes. Quoted text stays inside its segment, so
    `python3 -c "f='x'; print(open(f).read())"` is ONE unit — a `;` in it cannot separate
    the path from the read. `$'…'` is a quote in which a backslash escapes.
    A comment (a `#` outside quotes, at the start or after a space or separator) is
    dropped to the end of its line, so an apostrophe in it opens no quote (#724).
    A heredoc body joins the segment of the last command on the line that opened it
    when that segment runs an interpreter. Otherwise it is text being written, and is
    dropped, except that in an unquoted heredoc each command the shell runs in it
    (`$(…)`, backticks) becomes a segment of its own (#731).
    If the command ends inside a quote, the plain split's pieces are added too, so
    a misread can only make the check stricter. A line ending in a backslash is
    joined to the next first, as the shell does (#732; inside single quotes the
    shell wouldn't, which again only makes the check stricter).
    Not a shell parser: a regex-level tripwire like the rest of this hook."""
    cmd = cmd.replace("\\\n", "")   # the shell joins a line ending in a backslash (#732)
    segs: list[tuple[str, str]] = []
    cur: list[str] = []
    sep = ""
    pending: list[tuple[str, bool]] = []          # (delimiter, quoted)
    quote = ""                                    # '"', "'" or "$'"
    i, n = 0, len(cmd)

    def flush(next_sep: str) -> None:
        nonlocal cur, sep
        segs.append((sep, _mask_quoted_heredocs("".join(cur))))
        cur, sep = [], next_sep

    while i < n:
        ch = cmd[i]
        if quote:
            if ch == "\\" and quote in ('"', "$'") and i + 1 < n:
                cur.append(cmd[i:i + 2]); i += 2; continue
            if ch == quote[-1]:
                quote = ""
            cur.append(ch); i += 1; continue
        if cmd.startswith("$'", i):
            quote = "$'"; cur.append("$'"); i += 2; continue
        if ch in "'\"":
            quote = ch; cur.append(ch); i += 1; continue
        if ch == "\\" and i + 1 < n:
            cur.append(cmd[i:i + 2]); i += 2; continue
        if ch == "#" and (i == 0 or cmd[i - 1] in " \t\n;|&("):
            end = cmd.find("\n", i)
            i = n if end < 0 else end
            continue
        if cmd.startswith("<<", i) and not cmd.startswith("<<<", i):
            m = _HEREDOC.match(cmd, i)
            if m:
                pending.append((m.group(2), bool(m.group(1))))
                cur.append(m.group(0)); i = m.end(); continue
        two = cmd[i:i + 2]
        if two in ("||", "&&"):
            flush(two); i += 2; continue
        if ch in ";|":
            flush(ch); i += 1; continue
        if ch == "\n":
            runs: list[str] = []
            if pending:
                delim, quoted = pending[0]
                body_start, body = i + 1, []
                lines = cmd[body_start:].split("\n")
                consumed = 0
                for line in lines:
                    consumed += len(line) + 1
                    if line.strip() == delim:
                        break
                    body.append(line)
                seg_text = "".join(cur)
                # xargs and parallel turn the body's lines into file names (#732).
                # So does a shell loop's `done <<EOF`: `while read f` reads each line (#743).
                if (_INTERPRETER.search(seg_text) or _ARGS_FROM_INPUT.search(seg_text)
                        or (_LOOP_INPUT.match(seg_text) and _loop_reads(segs))):
                    cur.append(" " + "\n".join(body))
                elif not quoted:
                    runs = _substitutions("\n".join(body))
                pending.clear()
                i = body_start + consumed
            else:
                i += 1
            flush("\n")
            for run in runs:
                segs.extend(_segments(run))
            continue
        cur.append(ch); i += 1
    if cur or not segs:
        flush("")
    if quote:
        segs.extend(("", piece) for piece in _PLAIN_SPLIT.split(cmd))
    return segs


# A segment that hands a path to something else: assignment (`f=<path>`), a `for … in`,
# `read`, or an input redirect (`done < <path>`, but not a `<<` heredoc).
_BINDING = re.compile(
    r"(?:^|\s)[A-Za-z_]\w*=\S|\bfor\s+\w+\s+in\b|\bread\s+\w|(?<![<\d])<(?!<)\s*\S")


def zone2_read(cmd: str, raw_re: re.Pattern, zone2_re: re.Pattern):
    """(read_match, path_match) if the command reads a Zone-2 path, else None.

    Per SEGMENT (#338): a read verb and a path in different steps are not one read. Three
    things stop that opening holes:
      - a downstream `head|tail|less|more|nl` that names no Zone-2 path filters stdin and
        is ignored (#334); one that names the path is a read;
      - INDIRECTION — a segment that binds the path (`f=<path>`, `for f in <path>`,
        `done < <path>`) with a read of a `$var` elsewhere in the command;
      - a path piped into `xargs <read verb>`, or into PowerShell's own (`gci <path> | gc`).
    """
    # Only a part that runs a toolkit script is exempt (#738): it reads these files
    # in-process (grader_reidentify) and never shows them.
    segs = [(sep, t) for sep, t in _segments(cmd) if not _is_tool_run(t)]
    bound = next((zone2_re.search(t) for _, t in segs
                  if zone2_re.search(t) and _BINDING.search(t)), None)
    path_upstream: re.Match | None = None
    for sep, text in segs:
        is_stdin_filter = sep == "|" and _STDIN_FILTER.search(text)
        path_m = zone2_re.search(text)
        read_m = raw_re.search(text)
        if is_stdin_filter and not path_m:
            read_m = None
        if read_m and path_m:
            return read_m, path_m
        if read_m and bound and re.search(r"\$", text):
            return read_m, bound
        if read_m and sep == "|" and path_upstream and (
                re.search(r"\bxargs\b", text) or _WINDOWS_READ.search(text)):
            return read_m, path_upstream
        if path_m:
            path_upstream = path_m
    return None


# A `*.py` token in a shell command — `python push.py`, `uv run … x.py`. The `\b`
# after `.py` avoids matching `.python`. Quotes/pipes/parens bound the token.
_SCRIPT_TOKEN = re.compile(r"[^\s;|&'\"()]+\.py\b")
_MAX_SCRIPT_BYTES = 200_000


def _extract_script_paths(cmd: str) -> list:
    """Every `*.py` path token a shell command runs (deduped, order-preserved)."""
    return list(dict.fromkeys(_SCRIPT_TOKEN.findall(cmd)))


def _resolve_script(path: str) -> str | None:
    """The first existing file `path` names — as given, then against
    CLAUDE_PROJECT_DIR and CWD. None if it doesn't resolve."""
    import os
    tried = []
    for base in ("", os.environ.get("CLAUDE_PROJECT_DIR") or "", os.getcwd()):
        c = path if (not base or os.path.isabs(path)) else os.path.join(base, path)
        if c in tried:
            continue
        tried.append(c)
        if os.path.isfile(c):
            return os.path.abspath(c)
    return None


def _read_script(path: str) -> str:
    """Best-effort read of a script the command executes, so the run-catch can see a
    Canvas write hidden INSIDE the file. Returns "" on any failure — fail OPEN, never
    brick a session because a path didn't resolve."""
    c = _resolve_script(path)
    if not c:
        return ""
    try:
        with open(c, "r", encoding="utf-8", errors="ignore") as fh:
            return fh.read(_MAX_SCRIPT_BYTES)
    except (OSError, ValueError):
        return ""


def _redirect(what: str) -> str:
    return (
        f"⛔ Blocked {what}. Grades reach Canvas ONLY through grader_push.py, which "
        "enforces the HG-5 instructor-review gate (issue #213).\n"
        "   Do this instead:\n"
        "     uv run python <toolkit>/lib/tools/grader_push.py --challenge-dir <dir> --mark-reviewed\n"
        "     uv run python <toolkit>/lib/tools/grader_push.py --challenge-dir <dir> --update\n"
        "   If grader_push.py is genuinely blocking you, surface that to the instructor — "
        "do NOT hand-write a Canvas API script to get around it."
    )


_TOKEN_FILE_DENIAL = (
    "⛔ The token file (~/.canvas/config) — never read, copy, search or open it. It "
    "holds the Canvas token for every course folder, and anything shown here stays in "
    "the transcript. "
    "Tools load it in-process (_env_loader.load_env()) and never show the value. To check it works: "
    "uv run python lib/tools/cb_enter_token.py --check. To see which keys are set: "
    "grep -o '^[A-Z_]*=' ~/.canvas/config"
)


_RAW_FOLDER = re.compile(r"""\bsubmissions_raw(?=[\s'";|)]|$)""")
_NEVER_SEARCHED = {".git", ".venv", "node_modules", "canvas-toolbox"}


def _glob_re(glob: str) -> re.Pattern:
    """A search's file pattern as ripgrep reads it: one without a slash matches a file's name anywhere."""
    out = re.escape(re.sub(r"\[[^\]/]+\]", "?", glob.lstrip("/")))    # [0-9] counts as any one character
    for written, means in ((r"\*\*/", "(?:.*/)?"), (r"\*\*", ".*"), (r"\*", "[^/]*"), (r"\?", "[^/]")):
        out = out.replace(written, means)
    out = re.sub(r"\\\{(.*?)\\\}", lambda m: "(?:" + m.group(1).replace(",", "|") + ")", out)
    return re.compile(("" if "/" in glob else "(?:.*/)?") + out, re.IGNORECASE)


def _search_shows_local_only(given: dict) -> bool:
    """Claude Code's search would read a file of names and codes, or `.env`: it's named, or the search
    shows lines and such a file is in the folder. A search of the whole course without a file pattern
    leaves those out, since git ignores them; a folder named, or a pattern, doesn't."""
    path, glob = (str(given.get(k) or "").replace("\\", "/") for k in ("path", "glob"))
    for name in (path, glob, f"{path}/{glob}"):
        if any(_FERPA_PATH.search(n) for n in (name, name + "/")) or _CRED_SHELL.search(name):
            return True
    root = Path(path or ".")
    if given.get("output_mode") != "content" or not root.is_dir() or (
            not glob and root.resolve() in (Path.cwd(), *Path.cwd().parents)):
        return False
    return _holds_local_only(root, [_glob_re(glob)] if glob else [])


_MOST_FILES = 20_000


def _holds_local_only(root: Path, wanted: list, hidden: bool = True, left_out: list | tuple = ()) -> bool:
    """A file of names and codes, or `.env`, is in this folder or one inside it, and is one of the files
    wanted (all, when none is given) and not left out. `hidden`: files whose name starts with a dot are
    read too. A folder with too many files to look through counts as holding one."""
    def named(what: list | tuple, full: Path) -> bool:
        return any(w.fullmatch(name) for w in what for name in (full.relative_to(root).as_posix(), full.as_posix()))

    seen = 0
    for folder, inside, files in os.walk(root):
        inside[:] = [d for d in inside if d not in _NEVER_SEARCHED and (hidden or not d.startswith("."))
                     and not named(left_out, Path(folder, d))]
        seen += len(files) + 1
        if seen > _MOST_FILES:
            return True
        for file in files:
            full = Path(folder, file)
            if (hidden or not file.startswith(".")) and (
                    _FERPA_PATH.search(full.resolve().as_posix()) or _CRED_SHELL.search(file)) and (
                    not wanted or named(wanted, full)) and not named(left_out, full):
                return True
    return False


# A command that reads a whole folder: nothing in it names the files of names and codes it would show.
_GO_TO = re.compile(r"^[\s(]*(?:cd|pushd|chdir|Set-Location|sl)\s+(?:-(?:Path|LiteralPath)\s+)?(.+?)[\s)]*$", re.IGNORECASE)
_WORD = re.compile(r"""(?:"[^"]*"|'[^']*'|[^\s()`{}"'])+""")
_JUST_TEXT = re.compile(r"""'[^']*'|"[^"$`]*"|"(?:[^"$`]|\$(?!\())*\"""")  # quoted, with no command run in it
_SHELL_IN_QUOTES = re.compile(r"""\b(?:(?:ba|z)?sh|powershell|pwsh)(?:\.exe)?\s+(?:-\w+\s+)*(['"])(.*)\1""", re.DOTALL | re.IGNORECASE)
_SEARCHER = re.compile(r"(?:^|[\s(`/])(?<!git )(e?grep|fgrep|rg|ag|diff)\s")
_LISTER = re.compile(r"(?:^|[\s(`=])(find|fd|ls|dir|tree|gci|Get-ChildItem)\s", re.IGNORECASE)
_KEPT = re.compile(r"\w=\s*(?:\$?\(|`|\w)|\bin\s")  # the list is put in a variable, or looped over
_CODE_LISTS = re.compile(r"\b(?:rglob|i?glob|walk|listdir|scandir|iterdir)\s*\(")
_RUNS_EACH = re.compile(r"\s-(?:exec|ok)(?:dir)?\b")
# Options whose next word is a value, not a place to read.
_VALUE_NEXT = {"-A", "-B", "-C", "-m", "-t", "-T", "-g", "-e", "-f", "-d", "--include", "--exclude", "--exclude-dir",
               "--glob", "--type", "--regexp", "-name", "-iname", "-path", "-ipath", "-type", "-maxdepth", "-mindepth",
               "-mtime", "-newer", "-size", "-filter", "-include", "-exclude", "-depth", "-pattern", "-context"}
_FILES_WANTED = {"-g", "--include", "--glob", "-name", "-iname", "-path", "-ipath", "-filter", "-include"}
_FILES_LEFT_OUT = {"--exclude", "--exclude-dir", "-exclude"}


def _operands(words: list[str]) -> tuple[list[str], list, list, list[str]]:
    """(the command's options, the files it's limited to, the files it leaves out, every other word)"""
    options: list[str] = []
    rest: list[str] = []
    wanted: list[re.Pattern] = []
    left_out: list[re.Pattern] = []
    i = 0
    while i < len(words):
        name, eq, value = words[i].partition("=")
        if words[i].startswith("-") and len(words[i]) > 1:
            options.append(name)
            known = name if name in _VALUE_NEXT else name.lower()
            negated = i > 0 and words[i - 1] in ("!", "-not", r"\!")
            if not eq and known in _VALUE_NEXT and i + 1 < len(words):
                i += 1
                value = words[i]
            out = known in _FILES_LEFT_OUT or negated or "-prune" in words[i + 1:i + 2]
            for one in value.strip("'\"").split(",") if out or known in _FILES_WANTED else ():
                one = one.strip("'\"")
                if known in ("-path", "-ipath"):      # its * crosses folders, and it starts where find does
                    one = one.replace("*", "**").removeprefix("./")
                if one:
                    (left_out if out or one.startswith("!") else wanted).append(
                        _glob_re(re.sub(r"(?<=.)/\*\*$", "", one.removeprefix("!")) if out or one.startswith("!") else one))
        elif words[i] not in ("!", r"\!"):
            rest.append(words[i])
        i += 1
    return options, wanted, left_out, rest


def _places(word: str, here: Path) -> list[tuple[Path, list]]:
    """Where a word of a command points: [(folder, the files in it)]. One with a wildcard is the folder
    before it with that pattern, and every folder it finds."""
    bare = word.strip("'\"").replace("\\", "/")
    fixed = re.split(r"[^/]*[*?]", bare)[0]
    start = here / os.path.expanduser(fixed or ".")
    if fixed == bare:
        return [(start, [])]
    try:
        found = [Path(f) for f in itertools.islice(glob.iglob(str(here / os.path.expanduser(bare))), 500)]
    except (OSError, re.error):
        found = []
    return [(start, [_glob_re("/" + bare[len(fixed):])])] + [(f, []) for f in found if f.is_dir()]


def _sweep(text: str, here: Path) -> tuple[list[tuple[Path, list, bool, list]], bool]:
    """([(folder, files wanted, dot files too, files left out)] this part of a command goes through,
    whether it only lists their names)."""
    if _INTERPRETER.search(text) and _CODE_LISTS.search(text):
        dots = "rglob" in text or "glob.glob" not in text
        pieces = [p for p in re.split(r"['\"]", text) if p.strip("/") and len(p) < 300 and not re.search(r"\s", p)]
        places = [place for p in pieces if "*" in p or (here / p).is_dir() for place in _places(p, here)]
        shared = [_glob_re(p) for p in pieces if "*" in p]
        if re.search(r"endswith|suffix", text) and not re.search(r"\bnot\b|!=", text):
            shared += [_glob_re("*" + p) for p in pieces if re.fullmatch(r"\.\w{1,6}", p)]
        # `Path('grading').rglob('*.md')`: the pattern is for that folder, not for this one.
        folders = [folder for folder, wanted in places if not wanted]
        if folders and shared:
            return [(folder, shared, dots, []) for folder in folders], False
        return [(folder, wanted, dots, []) for folder, wanted in places], False
    shown = _JUST_TEXT.sub(lambda q: "_" * len(q.group(0)), text)   # words in a message aren't a command
    if m := _SEARCHER.search(shown):
        tool = m.group(1)
        ripgrep = tool in ("rg", "ag")
        options, wanted, left_out, rest = _operands(_WORD.findall(text[m.end():]))
        given = {*options}
        short = "".join(o[1:] for o in options if re.fullmatch(r"-[A-Za-z.]+", o))
        if ripgrep or {"r", "R"} & {*short} or {"--recursive", "--dereference-recursive"} & given or (
                re.search(r"\s(?:-d\s*|--directories=)recurse\b", text)):
            if tool != "diff" and "--files" not in given and not {"-e", "-f", "--regexp"} & given:
                rest = rest[1:]                       # what is searched for
            names_only = bool(set("lLcq") & {*short}) or bool(given & {
                "--files", "--files-with-matches", "--files-without-match", "--count", "--quiet", "--brief"})
            if ripgrep and here == Path(".") and not [w for w in rest if w.strip("'\"") not in (".", "./")] and (
                    not wanted and not {"--no-ignore", "--hidden"} & given and "u" not in short):
                return [], names_only                 # the whole course: what git ignores is left out
            dots = not ripgrep or bool(wanted) or "--hidden" in given or "." in short or short.count("u") > 1
            return [(folder, limits or wanted, dots, left_out)
                    for w in rest or ["."] for folder, limits in _places(w, here)], names_only
    if m := _LISTER.search(shown):
        given_to = _RUNS_EACH.split(text[m.end():])[0]
        _, wanted, left_out, rest = _operands(_WORD.findall(given_to))
        return [(folder, limits or wanted, True, left_out)
                for w in rest or ["."] for folder, limits in _places(w, here)], True
    return [], False


_LEFT_OUT = re.compile(
    r"""(\bgrep\b[^|;&\n]*?)\s--exclude(?:-dir)?(?:=|\s+)(?:'[^']*'|"[^"]*"|[^\s'"]+)(?=\s|$)""")


def whole_folder_read(cmd: str) -> bool:
    """The command shows lines from a folder, or a wildcard, that holds a file of names and codes or
    `.env`. Commands that only list or count files pass."""
    cmd = re.sub(r"\$\(pwd\)|`pwd`|\$PWD\b|\$\{PWD\}", lambda _: Path.cwd().as_posix(), cmd)
    cmd = re.sub(r"\$HOME\b|\$\{HOME\}", lambda _: Path.home().as_posix(), cmd)
    here, kept, reads_each = Path("."), False, False
    listed: list[tuple[Path, list, bool, list]] = []
    for sep, text in _segments(cmd):
        if m := _GO_TO.match(text):
            here = here / os.path.expanduser(m.group(1).strip("'\"").replace("\\", "/"))
            here = Path(".") if here.resolve() == Path.cwd() else here
            continue
        if _is_tool_run(text):
            continue
        if (m := _SHELL_IN_QUOTES.search(text)) and whole_folder_read(m.group(2)):
            return True
        read = _LOCAL_ONLY_READ.search(text)
        windows = bool(_WINDOWS_READ.search(text))
        a_variable = re.search(r"\$[\w{]", text)
        folders, names_only = _sweep(text, here)
        folders = [f for f in folders if f[0].is_dir()]
        kept = kept or bool(listed and re.search(r"\bread\b", text))
        if names_only:
            listed += folders
            kept = kept or bool(_KEPT.search(text))
        # What this part reads: its own folders, or a list of files handed on to it by xargs, a loop, or
        # PowerShell's pipe. `done < <(find …)` comes after the loop that reads.
        reads: list[tuple[Path, list, bool, list]] = []
        if read and (not names_only or _RUNS_EACH.search(text) or re.match(r"\s*(?:cat|head|tail|less|more|bat)\b", text)):
            reads += folders
        if read and (re.search(r"\bxargs\b", text) or sep == "|" and windows or kept and a_variable) or (
                reads_each and "<(" in text):
            reads += listed
        reads_each = reads_each or bool(read and a_variable)
        for word in _WORD.findall(text) if read else ():
            quoted = word[0] in "'\""
            bare = word.strip("'\"").replace("\\", "/")
            if "*" in bare and (not quoted or windows and not re.search(r"(?i)\b(?:sls|Select-String|findstr)\b", text)):
                folder, wanted = _places(word, here)[0]
                reads.append((folder, wanted, windows or bare.rpartition("/")[2].startswith("."), []))
            elif here != Path(".") and (here / bare).is_file() and (
                    _FERPA_PATH.search((here / bare).resolve().as_posix()) or _CRED_SHELL.search(bare)):
                return True
        if any(_holds_local_only(*f) for f in reads if f[0].is_dir()):
            return True
    return False


_FOLDER_DENIAL = (
    "⛔ Nothing was shown: this reads a whole folder, and a file in it is local only (names and codes), or can "
    "hold the Canvas token, or there are too many files to check. Name the files you need, or a folder without those, such as submissions_deid or "
    "course-text. With grep -r, --include='*.md' limits it to those files. Listing names (ls, find, grep -rl) is fine.")
_SEARCH_DENIAL = (
    "⛔ Nothing was searched: this would show lines of a file that's local only (names and codes), or that can "
    "hold the Canvas token. Search the de-identified folder, or name the files to search. To check a code: deid_lookup.py. To read a folder's course IDs, in a shell: "
    "grep -o '^[A-Z0-9_]*_COURSE_ID=[0-9]*' .env")


# Scripts the AI wrote: the command that runs one names no file, so the script itself is read.
_SCRIPT_END = re.compile(r"\.(?:py|sh|bash|zsh|ps1)$", re.IGNORECASE)
_RUNS_SCRIPTS = re.compile(r"(?:.*/)?(?:python[\d.]*|py|bash|sh|zsh|source|\.|powershell|pwsh)(?:\.exe)?", re.IGNORECASE)
_BEFORE_A_RUN = {"(", "{", "then", "do", "else", "time", "nohup", "env", "command", "exec", "sudo", "nice", "caffeinate", "xargs", "&"}
# `cat > x.py <<'EOF'`: a script made by the same command that runs it.
_MADE_HERE = re.compile(
    r"""^(?=[^\n]*?(?:>\s*|\btee\s+)['"]?(?P<file>[^\s'"<>|;&]+\.(?:py|sh|bash|zsh))\b)[^\n]*?<<-?\s*(['"]?)(?P<end>\w+)\2[^\n]*\n"""
    r"""(?P<body>.*?)^\s*(?P=end)\s*$""", re.MULTILINE | re.DOTALL)


def _scripts_run(cmd: str) -> list[tuple[str, Path, list[str]]]:
    """[(script, the folder it's run from, what it's given)] for each script this command runs. One
    that's only named (`cat x.py`, `git add x.py`) isn't run."""
    here, out, before = Path("."), [], ""
    cmd = re.sub(r"\$\(pwd\)|`pwd`|\$PWD\b|\$\{PWD\}", lambda _: Path.cwd().as_posix(), cmd)
    for sep, text in _segments(cmd):
        if m := _GO_TO.match(text):
            here = here / os.path.expanduser(m.group(1).strip("'\"").replace("\\", "/"))
            continue
        for inner in [*_substitutions(text), *([m.group(2)] if (m := _SHELL_IN_QUOTES.search(text)) else [])]:
            out += [(script, here / folder, given) for script, folder, given in _scripts_run(inner)]
        words = [w.lstrip("(") if i == 0 else w for i, w in enumerate(_words(text.replace("\\", "/").split("<<")[0].rstrip("& ")) or [])]
        i = 0
        while i < len(words) and (words[i] in _BEFORE_A_RUN or re.fullmatch(r"[A-Za-z_]\w*=.*", words[i])):
            own_options = words[i] in ("nice", "xargs", "caffeinate")
            i += 1
            while own_options and i < len(words) and re.match(r"-|\d+$|\{\}$", words[i]):
                i += 1
        if words[i:i + 1] == ["timeout"]:
            i += 2
        if words[i:i + 2] == ["uv", "run"]:
            i += 2
            while i < len(words) and words[i].startswith("-"):
                i += 2 if words[i] in _UV_VALUE_OPTS else 1
        if i < len(words) and _RUNS_SCRIPTS.fullmatch(words[i]):
            i += 1
            while i < len(words) and words[i].startswith("-") and words[i] not in ("-c", "-m"):
                i += 2 if words[i].lower() in ("-x", "-w", "-executionpolicy") else 1
            if i == len(words) and sep == "|" and (m := re.fullmatch(r"\s*cat\s+(\S+\.(?:py|sh))\s*", before)):
                words.append(m.group(1))    # cat x.py | python
            elif words[i:i + 1] == ["<"] or i < len(words) and words[i].startswith("<"):
                words[i:] = [w for w in (words[i].lstrip("<"), *words[i + 1:]) if w]    # python < x.py
            if words[i:i + 1] == ["-m"] and i + 1 < len(words):
                i += 1
                words[i] = words[i].replace(".", "/") + ".py"
        script = words[i].rstrip(")") if i < len(words) else ""
        if _SCRIPT_END.search(script):
            out.append((script, here, [w.lstrip("<").rstrip(")") for w in words[i + 1:] if w != "<"]))
        before = text
    return out


def _filled_in(code: str, given: list[str]) -> str:
    """A shell script with $1 and "$@" replaced by what it's given."""
    code = re.sub(r"\$\{?(\d)\}?", lambda m: given[int(m[1]) - 1] if 0 < int(m[1]) <= len(given) else m[0], code)
    return re.sub(r"\$[@*]", lambda _: " ".join(given), code)


def _lists_local_only(here: Path, root: str, pattern: str, every: bool) -> bool:
    """A script that goes through this folder finds a local-only file or `.env`. `every`: in the folders
    inside it too."""
    for folder, limits in _places((here / root).as_posix(), Path(".")) if root not in ("/", "") else ():
        if folder.is_dir():
            wanted = limits or ([_glob_re(pattern)] if pattern and every else [_glob_re("/" + (pattern or "*"))])
            if _holds_local_only(folder, [] if every and not (limits or pattern) else wanted):
                return True
    return False


_UNREAD = -1                                # the "line" of a script no Python here can read
_ASK_NEWER = ("import json, sys; sys.path.insert(0, sys.argv[1]); import grade_guardian as gg; "
              "print(json.dumps(gg.script_shows_local_only(sys.stdin.read())))")


def _newer_python_says(cmd: str, script: str) -> tuple[str, int] | None:
    """The hook can run on a computer's own, older Python (3.9 on a Mac), which can't read a newer script.
    The course folder's Python checks it then. When none gives an answer, the script isn't run."""
    root = _course_root() or Path.cwd()
    for folder in (root, root / "canvas-toolbox", Path(__file__).resolve().parents[2]):
        for python in (folder / ".venv/bin/python", folder / ".venv/Scripts/python.exe"):
            if not python.is_file() or "CB_NEWER_PYTHON" in os.environ:
                continue
            try:
                done = subprocess.run(
                    [str(python), "-c", _ASK_NEWER, str(Path(__file__).resolve().parent)], input=cmd,
                    capture_output=True, text=True, encoding="utf-8", timeout=20,
                    env={**os.environ, "CB_NEWER_PYTHON": "1", "PYTHONUTF8": "1", "CLAUDE_PROJECT_DIR": str(root)})
                found = json.loads(done.stdout)
            except (OSError, ValueError, subprocess.SubprocessError):
                continue                    # no answer isn't a yes
            if done.returncode == 0 and (found is None or found[1] != _UNREAD):
                return found and (found[0], found[1])
    return script, _UNREAD


def script_shows_local_only(cmd: str, deep: int = 0) -> tuple[str, int] | None:
    """(script, line) when this command runs a script that would show a local-only file."""
    made = {os.path.normpath(m["file"]): m["body"] for m in _MADE_HERE.finditer(cmd)}
    for script, here, given in _scripts_run(cmd):
        file = here / os.path.expanduser(script)
        if "/lib/tools/" in "/" + file.resolve().as_posix() and (Path(__file__).parent / file.name).is_file():
            continue                        # one of the toolkit's own
        code = made.get(os.path.normpath(script))
        if code is None:
            try:
                code = file.read_text(encoding="utf-8", errors="ignore")
            except (OSError, ValueError):
                continue
        if script.lower().endswith(".py"):
            from _script_shows import NeedsNewerPython, line_that_shows
            try:
                line = line_that_shows(
                    code, file.as_posix(), _names_local_only,
                    functools.partial(_lists_local_only, here),
                    lambda run: deep < 3 and _shell_refusal(run, deep + 1) is not None, given)
            except NeedsNewerPython:
                return _newer_python_says(cmd, script)
            if line:
                return script, line
        elif deep < 3:
            code = _filled_in(code, given)
            if _shell_refusal(from_powershell(code) if script.lower().endswith(".ps1") else code, deep + 1):
                return script, 0
    return None


def _names_local_only(path: str) -> bool:
    path = path.replace("\\", "/")
    return bool(_FERPA_FILE.search(path) or re.search(r"(?:^|/)\.env$|\.canvas/config", path))


_SCRIPT_DENIAL = (
    "⛔ The script wasn't run: {where} would show what's in a file that's local only (names and codes), or that "
    "can hold the Canvas token. Change the script, then run it again: print how many rows there are, or only the "
    "code, user ID or score column (row['deid_code']), never a whole row, a line or a name. For the column names: csv.DictReader(file).fieldnames. To check a code: "
    "deid_lookup.py. If the instructor needs the names, deid_master_view.py shows them on their own screen.")
_UNREAD_DENIAL = (
    "⛔ The script wasn't run: {script} couldn't be read here, so it wasn't checked for student names. Look for a "
    "mistake in how it's written. If there is none, it uses something only a newer Python has, such as the same "
    "quotes inside an f-string: write that the older way, then run it again.")


# The files the safeguards live in, the toolkit's own files, the token, and the records of what's
# in step with Canvas. A check that runs without a click saves its report where it's told
# (`--report`, `--out`), so a toolkit run given one of these is stopped, in Claude Code and in
# Codex (automatic_codex.py). `settings.json` and `hooks.json` count only bare (a run from inside
# .claude): a course item can have that name. Files of names and codes aren't here: the
# de-identification tools are given them.
_OWN_FILES = re.compile(
    r"(?:^|/)(?:\.(?:claude|codex|agents|git|githooks|venv)(?:/\S*)?|\.env(?:rc|\.local)?|\.gitignore|pyproject\.toml|uv\.lock|"
    r"agents\.md|claude\.md|skill\.md|(?:lib/(?:tools|agents)|agent-packages)(?:/\S*)?|\.canvas/(?:\w+_)?index\.json)$"
    r"|^(?:settings(?:\.local)?\.json|hooks\.json|local_only\.txt)$")
# Words, not places: a title or comment may end in a file's name.
_TEXT_OPTIONS = {"--title", "--title-prefix", "--body", "--comment", "--summary", "--find", "--replace-with", "--name"}
_OWN_FILES_DENIAL = (
    "⛔ Nothing was run: this gives a toolkit tool one of the course's own safety files (the AI tools' "
    "settings, the toolkit's files, the Canvas token's file, or the record of what matches Canvas). A "
    "report or result saved there would replace it. Save it under another name in the course folder, "
    "such as course_report.md.")


def _names_own_file(cmd: str) -> bool:
    """A toolkit tool is given one of _OWN_FILES, as an option's value or on its own. Unlike
    _is_tool_run, this also sees a run behind another word (`time`, `timeout 60`, `(`, `then`)."""
    for _, seg in _segments(cmd.replace(">|", ">")):
        words = [w.strip("()") for w in _words(seg.replace("\\", "/").split("<<")[0]) or []]
        script = next((i for i, w in enumerate(words) if _TOOL_SCRIPT.fullmatch(w)), None)
        if script is None or not any(re.fullmatch(r"(?:.*/)?(?:uv|py|python[\d.]*)", w) for w in words[:script]):
            continue
        for before, word in zip(words[script:], words[script + 1:]):
            option, _, value = word.partition("=") if word.startswith("-") else (before, "", word.lstrip("0123456789&>|"))
            if option in _TEXT_OPTIONS or not value:
                continue
            path = posixpath.normpath(value).lower()
            if option == "--env" and posixpath.basename(path) == ".env":
                continue  # read for the course's settings, never a place to save
            if _OWN_FILES.search(path):
                return True
    return False


_AUTOMATIC_SWITCH = "canvas-toolbox-automatic"
_AUTOMATIC_SWITCH_DENIAL = (
    "Blocked: automatic mode is turned on or off only through its own tool, and turning "
    "it on is the instructor's click. Nothing was changed. Run one of these on its own line, "
    "with nothing before or after it (no cd, &&, pipe or variable): "
    "`uv run python <toolkit folder>/lib/tools/toolkit_settings.py --set automatic-mode off`, or `on` "
    "once they've said they want it (it asks them). Automatic updates: the same, with "
    "automatic-updates. To see the settings: --status.")


# Commands that only read or search (#784, found live: a search for the switch tool was
# refused as a switch write). The guard lists what may pass, never what may not: a list
# of bad forms was walked around at once in review (xargs, -m, runpy, editing the tool).
_READ_ONLY_VERBS = {"rg", "grep", "egrep", "fgrep", "cat", "head", "tail", "ls", "wc",
                    "file", "stat", "nl", "sed", "find"}


# Output thrown away or merged, never written to a file: what an AI adds to almost any
# command (seen refused live in Codex, #798).
_HARMLESS_REDIRECT = re.compile(r"(?<=\s)(?:[12&]?>\s*/dev/null|2>&1)(?=\s|$)")


def _only_reads(text: str) -> bool:
    """Every piece of the command (split on ; & | and newlines) only reads: a read verb,
    no redirection but to /dev/null, no substitution or in-place edit."""
    text = _HARMLESS_REDIRECT.sub("", text)
    if re.search(r"[<>`]|\$\(", text):
        return False
    for piece in re.split(r"[;&|\n]+", text):
        words = piece.split()
        if not words:
            continue
        verb = words[0]
        if verb not in _READ_ONLY_VERBS:
            return False
        # sed only as a plain line-range print (its w and e commands write and run)
        if verb == "sed" and not (len(words) >= 3 and words[1] == "-n" and
                                  re.fullmatch(r"""(['"]?)\d+(?:,(?:\d+|\$))?p\1""", words[2])):
            return False
        if verb == "find" and any(w.startswith(("-exec", "-ok", "-delete", "-fprint", "-fls"))
                                  for w in words):
            return False
        if verb == "rg" and any(w.startswith("--pre") for w in words):  # runs a program
            return False
    return True


# The switch tool and Codex's hook: editing either is a way around the switch (#817).
_SWITCH_GUARD_FILES = ("automatic_mode.py", "automatic_codex.py", "_automatic_updates.py",
                       "toolkit_settings.py")
# The only runs of the settings tool that pass: its own words, nothing else on the line.
_SETTINGS_RUN = re.compile(
    r"[^;&|<>()$`'\"\\\n]*toolkit_settings\.py\s+--(?:status|update|help|version|"
    r"set\s+[a-z-]+\s+(?:on|off))(?:\s+2>(?:&1|\s*/dev/null))?\s*")
# The files a Codex patch adds, changes, deletes or moves to.
_PATCH_FILE = re.compile(r"^[ \t]*\*\*\* (?:(?:Add|Update|Delete) File|Move to): *(.+?)\s*$",
                         re.M)


def _touches_switch(text: str, tool_name: str) -> bool:
    """A write aimed at the automatic-mode switch other than the tool's own run (#783):
    its file named outright or in pieces, a file in .git/ about it, its functions
    called from improvised code, or the switch tool or Codex's hook edited (#817).
    For a file tool, `text` is the file's path or a Codex patch."""
    # A commit message, or an issue or PR text, that only names the switch (#860),
    # by the same strict test as a grading step that's only named (#779).
    if tool_name == "Bash" and _only_records_text(text):
        return False
    low = text.lower()
    # Glued from pieces ('auto'+'matic', os.path.join, ''.join): read without the glue.
    # Only the glue goes, never plain spaces or line breaks, or prose like
    # "canvas-toolbox - automatic mode" would read as the switch's name (review, #817).
    glued = re.sub(r"['\"`\\]", "", re.sub(r"\s*[+,]\s*", "", low))
    if any(k in low or k in glued
           for k in (_AUTOMATIC_SWITCH, "automatic.json", "canvas-toolbox-auto")):
        return True
    if tool_name != "Bash":
        for path in _PATCH_FILE.findall(text) or [text]:
            path = path.lower().replace("\\", "/")
            if path.rsplit("/", 1)[-1] in _SWITCH_GUARD_FILES or (
                    ".git" in path and "automatic" in path):
                return True
        return False
    if any(f in low or f in glued for f in ("toolkit_settings", "automatic_updates")):
        return not (_SETTINGS_RUN.fullmatch(text) or _only_reads(text))
    if any(f in low or f in glued for f in ("automatic_mode", "automatic_codex")):
        if re.fullmatch(r"[^;&|<>()$`\n]*automatic_mode\.py\s+--(?:on|off|status|help|version)"
                        r"(?:\s+2>(?:&1|\s*/dev/null))?\s*", text):
            return False
        return not _only_reads(text)
    return ".git" in low and "automatic" in low


def evaluate(tool_name: str, tool_input: dict) -> str | None:
    """Return a denial reason if the tool call must be blocked, else None. A shell command
    is checked as written, and as the shell reads it (plain_options)."""
    reason = _evaluate(tool_name, tool_input)
    cmd = (tool_input or {}).get("command") if tool_name == "Bash" else None
    if reason or not isinstance(cmd, str) or (plain := plain_options(cmd)) == cmd:
        return reason
    return _evaluate("Bash", {**tool_input, "command": plain})


def from_powershell(cmd: str) -> str:
    """A PowerShell command written as the checks here read one: a backtick escapes or joins
    lines, a backslash is only ever part of a path, and `$f = 'x'` gives a variable its value."""
    cmd = re.sub(r"`\r?\n", " ", cmd).replace("`", "").replace("\\", "/")
    cmd = re.sub(r"""\bJoin-Path\s+(['"]?)([^\s'"]+)\1\s+(['"]?)([^\s'")]+)\3""", r"\2/\4", cmd, flags=re.IGNORECASE)
    return re.sub(r"(^|[;\n{(])(\s*)\$(\w+)\s*=\s*", r"\1\2\3=", cmd)


def as_bash(tool_name, tool_input) -> tuple:
    """Claude Code's other tools that run a command, read as its Bash tool, so every check here covers
    them: PowerShell, which Windows uses by default, and Monitor, which runs one in the background.
    A notebook cell is read as the file it's written to. Any other call is given back as it is."""
    if not isinstance(tool_input, dict):
        return tool_name, tool_input
    if tool_name == "Monitor":
        return "Bash", tool_input
    if tool_name == "NotebookEdit":
        return "Write", {"file_path": tool_input.get("notebook_path"), "content": tool_input.get("new_source")}
    if tool_name != "PowerShell":
        return tool_name, tool_input
    return "Bash", {**tool_input, "command": from_powershell(str(tool_input.get("command") or ""))}


def shell_refusal(cmd: str) -> str | None:
    """Why this shell command is refused, or None. Codex's hook uses it too (automatic_codex.py),
    and on Windows gives it PowerShell commands."""
    reason = _shell_refusal(cmd)
    if not reason and (_WINDOWS_READ.search(cmd) or "`" in cmd):
        reason = _shell_refusal(from_powershell(cmd))
    return reason


# Outside a repository's own files, or with what git ignores, git searches like grep and diff do.
_GIT_SEARCH = re.compile(r"\bgit\s+(?:-(?!C\b)\S+\s+)*(?:-C\s+(\S+)\s+)?(?:-\S+\s+)*(grep|diff)\b(?=[^|;&\n]*\s--(?:no-index|no-exclude-standard)\b)(?![^|;&\n]*\s--(?:stat|shortstat|name-only|name-status|quiet)\b)")


def _shell_refusal(cmd: str, deep: int = 0) -> str | None:
    # The token file is checked first, part by part.
    if token_file_read(cmd):
        return _TOKEN_FILE_DENIAL
    if _names_own_file(cmd):
        return _OWN_FILES_DENIAL
    if _WRITE_VERB.search(cmd) and _CANVAS_CTX.search(cmd):
        return _redirect("a direct Canvas grade write in a shell command")
    # FERPA Zone-2 (#270): block a RAW read/display of a name-bearing file in a
    # shell (`cat .keymap.json`, `head .deid_master.csv`, python open()) — the
    # AGENTS.md rule enforced for Bash, not just the Read tool. An agent blocked
    # from Read otherwise reaches for `cat`; reading the code↔user_id map into
    # context IS the re-identification the two-zone model prevents. Sanctioned tools
    # that legitimately read these (grader_reidentify) run via lib/tools/ → exempt.
    # Metadata (`wc`/`ls`/`stat`) still passes; a text filter on the file is a
    # read (#872), since deid_lookup.py replaced the `grep | cut` check.
    # Credentials (#288) — same raw-display test, different reason. A token
    # printed into a transcript is exposed even if the transcript is private,
    # and this fires on the python `open()`/`.read_text()` forms too, which is
    # how it actually gets leaked in practice (a script that prints a file).
    # A file that grep is told to leave out isn't read.
    cmd = _GIT_SEARCH.sub(lambda m: (f"cd {m[1]}; " if m[1] else "") + m[2] + " -r", cmd)
    named = cmd
    while named != (fewer := _LEFT_OUT.sub(r"\1", named)):
        named = fewer
    if _credential_leak(named, _CRED_SHELL):
        return (
            "⛔ Canvas credential file — never cat/head/print it. It holds an API "
            "token; anything displayed here is in the transcript for good, and a "
            "leaked token is usable by anyone who finds it. Tools read it in-process "
            "via _env_loader.load_env() and never surface the value. To see WHICH "
            "keys are set without values: grep -o '^[A-Z_]*=' <file>. To read the "
            "course IDs: grep -o '^[A-Z0-9_]*_COURSE_ID=[0-9]*' <file> "
            "(in PowerShell: Select-String -Path <file> -Pattern '_COURSE_ID=')"
        )
    # The folder of raw submissions counts with or without its last slash.
    hit = zone2_read(_RAW_FOLDER.sub("submissions_raw/", named), _LOCAL_ONLY_READ, _FERPA_FILE)
    if hit:
        read_m, file_m = hit
        return (
            "⛔ FERPA local-only file — never cat/head/read it in a shell (AGENTS.md → FERPA "
            "discipline). It maps de-id codes ↔ names/user_ids; reading it into context "
            "IS the re-identification the two-zone model prevents. Verify with `wc -l` / "
            "`ls` only; to check a de-id code or list Canvas user IDs, run "
            "deid_lookup.py (it never prints a name); to find one student's de-identified "
            "copies by user ID, deid_lookup.py --user-id <id> --challenge-dir "
            "grading/<name>; for the instructor to see a name, "
            "deid_master_view.py shows the master in a window on their screen. To re-identify, run grader_reidentify.py (it reads the keymap "
            "internally, never surfacing it) — do NOT reconstruct the map by hand. "
            f"[matched read `{read_m.group(0).strip()}` + local-only path "
            f"`{file_m.group(0)}` in the same step (or via a variable / xargs from "
            "another step) — split the command so the read and the path are apart]"
        )
    if whole_folder_read(cmd):
        return _FOLDER_DENIAL
    if shown := script_shows_local_only(cmd, deep):
        script, line = shown
        if line == _UNREAD:
            return _UNREAD_DENIAL.format(script=script)
        return _SCRIPT_DENIAL.format(where=f"line {line} of {script}" if line else script)
    # Run-catch: executing an EXISTING script whose BODY writes to Canvas. The
    # create (Write) / edit (Edit) hooks can't catch a script that already
    # exists, and the command string alone hides the write inside the file —
    # `python push.py` has no write verb. Read each *.py the command runs (skip
    # the sanctioned lib/tools/, which legitimately contains Canvas writes) and
    # block if its body carries the grade-write signature. This is the same
    # regex-not-a-firewall limit noted above; it decisively stops a plain
    # `python push.py` bypass, the actual field failure mode.
    for script in _extract_script_paths(cmd):
        if "/lib/tools/" in ("/" + script.replace("\\", "/")):
            continue  # the reviewed tooling — running it is the safe path
        # A bare `peer_review_assign.py` (a mention, or a shell sitting in
        # lib/tools/) has no `/lib/tools/` in its TEXT but resolves INTO the
        # reviewed tooling — same exemption, judged by where it resolved (#423).
        resolved = _resolve_script(script)
        if resolved and "/lib/tools/" in resolved.replace("\\", "/"):
            continue
        body = _code_only(_read_script(script))   # prose is not executable (#297)
        if body and _WRITE_VERB.search(body) and _CANVAS_CTX.search(body):
            return _redirect(f"running {script} — it writes grades to Canvas directly")
    return None


def _evaluate(tool_name: str, tool_input: dict) -> str | None:
    """evaluate(), for one way of reading the call.

    Pure function — the whole decision, unit-testable without Claude Code.
    """
    tool_input = tool_input or {}

    # #783: the automatic-mode switch is the instructor's click, never the agent's write.
    touched = (tool_input.get("command") if tool_name == "Bash"
               else (tool_input.get("file_path") or tool_input.get("notebook_path"))
               if tool_name in ("Write", "Edit", "MultiEdit", "NotebookEdit")
               else None)
    if touched and _touches_switch(str(touched), tool_name):
        return _AUTOMATIC_SWITCH_DENIAL

    if tool_name == "Bash":
        return shell_refusal(tool_input.get("command", "") or "")

    if tool_name in ("Write", "Edit"):
        path = tool_input.get("file_path", "") or ""
        if _TOOLS_PATH.search(path):
            return None  # editing the reviewed tooling is allowed
        if _DOC_PATH.search(path):
            return None  # prose/docs — a code example is not an executable bypass
        # Write sends the body as `content` (Claude Code's actual tool param); Edit
        # sends `new_string`. `file_contents` is a legacy/alt key kept for safety.
        # Reading the WRONG key silently blinds this catch — the bug that let a
        # hand-written push script sail through (the guard read `file_contents`
        # while the real payload used `content`). Check every plausible key.
        body = (tool_input.get("content") or tool_input.get("file_contents")
                or tool_input.get("new_string") or "")
        body = _code_only(body)              # prose is not executable (#297); an Edit
        #                                      fragment that won't tokenize falls back
        #                                      to the raw text, so nothing is weakened.
        if _WRITE_VERB.search(body) and _CANVAS_CTX.search(body):
            target = path or "a new file"
            return _redirect(f"Canvas grade-write code being written into {target}")
        return None

    if tool_name in ("Grep", "Glob"):
        where = " ".join(str(tool_input.get(k) or "") for k in ("path", "glob"))
        if tool_name == "Glob":
            where += " " + str(tool_input.get("pattern") or "")
        where = where.replace("\\", "/")
        if (_TOKEN_DIR.search(where) or _TOKEN_FILE.search(where)
                or _is_token_file(str(tool_input.get("path") or ""))
                or (tool_name == "Grep" and _HOME_ROOT.search(" " + where.strip()))):
            return _TOKEN_FILE_DENIAL
        if tool_name == "Grep" and _search_shows_local_only(tool_input):
            return _SEARCH_DENIAL
        return None

    if tool_name in ("SendUserFile", "Artifact"):  # a file leaves this computer
        sent = re.sub(r"\\+", "/", json.dumps(tool_input))
        if _FERPA_FILE.search(sent) or _CRED_SHELL.search(sent):
            return ("⛔ Nothing was sent: this file is local only (names and codes) or can hold the Canvas token, "
                    "and it stays on this computer. Tell the instructor where it is instead.")
        return None

    if tool_name == "Read":
        path = re.sub(r"/(?:\./)+", "/", re.sub(r"/{2,}", "/",
                      (tool_input.get("file_path", "") or "").replace("\\", "/")))
        if _CRED_READ.search(path) or _is_token_file(tool_input.get("file_path", "") or ""):
            return _TOKEN_FILE_DENIAL
        if _FERPA_PATH.search(path):
            return (
                "⛔ FERPA local-only file — do not Read it (AGENTS.md → FERPA discipline). "
                "Trust the tool's summary output; for verification use `wc -l` or `ls`, "
                "never Read/cat/grep on the name-bearing files. To find one student's "
                "de-identified copies by user ID, run deid_lookup.py --user-id <id> "
                "--challenge-dir grading/<name>."
            )
        return None

    return None


# ---------------------------------------------------------------------------
# ASK layer (#264, #265): force a human permission prompt at BOTH AI-drafted
# checkpoints — the review attestation (--mark-reviewed) AND the write (--update,
# or --push, its old spelling: one flag, matched by _WRITE_FLAG, #493).
# grader_push honors --yes there (no terminal keystroke), so an agent could run
# `--mark-reviewed --yes` and self-attest review without ever showing the human
# _all_comments.md, then push (#265). Firing the prompt at --mark-reviewed too
# means the instructor must click to attest review — the agent cannot skip it.
# ---------------------------------------------------------------------------

# What kind of checkpoint a grading command is — the moments a human must consciously
# click. Sending grades alone (--grade-only), a test grade (--test-user) and taking
# comments back (--retract) have no AI-drafted comments to review, but they change
# Canvas, so each asks in its own words (#1074).
_ROLE_LABELS = {"MASTER_COURSE_ID": "the Master course", "BLUEPRINT_COURSE_ID": "the Blueprint course"}


def _target_label(var: str) -> str:
    m = re.fullmatch(r"S(\d+)_COURSE_ID", var)
    return f"Course Section S{m.group(1)}" if m else _ROLE_LABELS.get(var, f"the course in {var}")


def _mirror_names(aid: str | None, cmd: str = "") -> tuple[str, str]:
    """Names for a prompt, never an error: a broken mirror must not cost the prompt
    (#610 review). See _mirror_names_or_raise."""
    try:
        return _mirror_names_or_raise(aid, cmd)
    except Exception:  # noqa: BLE001 — any shape of file; the prompt still asks
        return (f"assignment {aid}" if aid else "this assignment"), "this course"


def _mirror_names_or_raise(aid: str | None, cmd: str = "") -> tuple[str, str]:
    """('Lab 3', 'DS 250') from the course folder's mirror, for a prompt (#610). Never
    calls Canvas: a hook runs before every tool call. The course is named only when the
    mirror is for the course in the folder's .env. Falls back to "assignment <id>" and
    "this course"."""
    a_label = f"assignment {aid}" if aid else "this assignment"
    c_label = "this course"
    root = _course_root()
    if root is None:
        return a_label, c_label
    try:
        idx = json.loads((root / ".canvas" / "index.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        idx = {}
    env_cid = None
    try:
        for ln in (root / ".env").read_text(encoding="utf-8").splitlines():
            if ln.strip().startswith("CANVAS_COURSE_ID="):
                env_cid = ln.split("=", 1)[1].strip().strip("'\"")
    except OSError:
        pass
    # A command aimed at another course than the folder's .env names that course, not
    # the mirror's (#610 review): --course-id <id> or --target <ENV VAR>.
    other = re.search(r"--course-id[= ]+(\d+)", cmd)
    if other and other.group(1) != env_cid:
        return a_label, f"course {other.group(1)}"
    target = re.search(r"--target[= ]+(\w+)", cmd)
    if not other and target and target.group(1) != "CANVAS_COURSE_ID":
        return a_label, _target_label(target.group(1))
    course = idx.get("course") or {}
    if env_cid and str(course.get("canvas_id")) != env_cid:
        return a_label, c_label  # a mirror of another course: name nothing from it
    c_label = course.get("course_code") or course.get("name") or c_label
    if aid:
        titles = [f.get("title") for f in (idx.get("files") or {}).values()
                  if str(f.get("canvas_id")) == aid and f.get("type") in ("Assignment", "NewQuiz")]
        titles += [a.get("name") for g in idx.get("assignment_groups") or []
                   for a in g.get("assignments") or [] if str(a.get("canvas_id")) == aid]
        title = next((t for t in titles if t), None)
        if title:
            q = '"' if "'" in title else "'"  # a title with its own ' gets "…"
            a_label = f"{q}{title}{q}"
    return a_label, c_label


def _course_setting(name: str) -> str | None:
    """A setting from the course folder's .env, for a prompt (#656); None if absent."""
    root = _course_root()
    if root is None:
        return None
    try:
        for ln in (root / ".env").read_text(encoding="utf-8").splitlines():
            if ln.strip().startswith(f"{name}="):
                return ln.split("=", 1)[1].split("#", 1)[0].strip().strip("'\"") or None
    except OSError:
        pass
    return None


_AID = re.compile(r"--assignment-id[= ]+(\d+)")


_TAG_GIVEN = re.compile(r"--discl[a-z]*[=\s]+[\"']?([\w-]+)")
_TAG_SETTING = re.compile(r"(?m)^\s*(?:export\s+)?CANVAS_DISCLOSURE_DEFAULT\s*=\s*[\"']?\s*([\w-]+)")


def own_words(cmd: str) -> bool:
    """The run sends comments without a disclosure tag, as the instructor's own words
    (#1163). Only they can say that's true, so it always asks, in automatic mode too."""
    return (any(kind == "instructor" for kind in _TAG_GIVEN.findall(cmd))
            or ("submit_on_behalf.py" in cmd and _flag(cmd, "--comment")[0]))


def _tag_sentence(cmd: str, which: str = "Each comment") -> str:
    """Which disclosure tag the students will see, for the approval of a comment (#1163).
    Read as the tool reads it: the flag, else the setting on the command, else the
    course's .env, else the usual one. Several runs in one command: the previews say."""
    from _disclosure_tags import DEFAULT_DISCLOSURE, DISCLOSURE_TAGS, INSTRUCTOR_WROTE
    given = _TAG_GIVEN.findall(cmd)
    if len(re.findall(r"grader_\w+\.py", cmd)) > 1:
        return ("Some comments may go without a disclosure tag, as words you wrote yourself. "
                "Deny if the AI drafted any of those." if own_words(cmd) else
                "The preview shows which disclosure tag the comments end with.")
    if given and given[-1] == INSTRUCTOR_WROTE:
        return (f"{which} goes without a disclosure tag, as words you wrote yourself. "
                "Deny if the AI drafted any of it.")
    setting = re.findall(r"CANVAS_DISCLOSURE_DEFAULT=[\"']?([\w-]+)", cmd)
    if not given and not setting:
        try:
            setting = _TAG_SETTING.findall(((_course_root() or Path()) / ".env").read_text(encoding="utf-8"))
        except OSError:
            setting = []
    kind = (given or setting or [DEFAULT_DISCLOSURE])[-1].lower()
    if re.search(r"--default-comment\b", cmd):
        which = "Each comment from the feedback files"
    return f"{which} ends with: \"{DISCLOSURE_TAGS.get(kind, DISCLOSURE_TAGS[DEFAULT_DISCLOSURE])}\"."


def _checkpoint_reason(kind: str, cmd: str) -> str:
    """The plain prompt for a grading checkpoint (#610): one sentence about the course,
    then what each button does. No issue numbers, rule labels, paths or tool names."""
    m = _AID.search(cmd)
    a, c = _mirror_names(m.group(1) if m else None, cmd)
    if kind == "review":
        return (f"Confirm you've read the comments for {a} in {c}. Nothing is sent yet; "
                "sending them is a separate step.\n"
                "Allow confirms you've read them; Deny if you haven't.")
    if kind == "correct" and re.search(r"--back-to-group-grade(?![\w-])", cmd):
        return (f"Switch {a} in {c} back to one grade per group, for every group on it. Grades "
                "already given stay as they are.\n"
                "Allow switches it; Deny changes nothing.")
    if kind == "correct" and re.search(r"--grade-individually(?![\w-])", cmd):
        return (f"Switch {a} in {c} to grading each student individually, for every group on it, "
                "then change the grades of only the students you gave. Students whose grades are "
                f"already posted see the change right away. {_tag_sentence(cmd, 'Any comment')}\n"
                "Allow does both; Deny changes nothing.")
    if kind == "correct" and re.search(r"--whole-group(?![\w-])", cmd):
        return (f"Change grades on {a} in {c} to the values you gave, up or down, for every member "
                "of those students' groups. Students whose grades are already posted see the change "
                f"right away. {_tag_sentence(cmd, 'Any comment')}\n"
                "Allow changes them; Deny changes nothing.")
    if kind == "correct":
        return (f"Change grades on {a} in {c} to the values you gave, up or down. Students "
                f"whose grades are already posted see the change right away. {_tag_sentence(cmd, 'Any comment')}\n"
                "Allow changes them; Deny changes nothing.")
    if kind == "hold":
        return (f"Hold grades on {a} in {c}: grades and comments sent from now on stay hidden "
                "until you post them, except on submissions already posted.\n"
                "Allow holds them; Deny changes nothing.")
    if kind == "drop":
        return (f"Drop the review hold on {a} in {c}: the posting policy goes back to what it "
                "was. Grades already held stay hidden until you post them.\n"
                "Allow drops the hold; Deny keeps it.")
    if "grader_post_policy" in cmd:  # posting grades
        # #656: what posting leaves the posting policy as: the flag, else the course's
        # CANVAS_AFTER_POSTING, else staying manual (as grader_post_policy decides).
        flag = re.search(r"--after-posting[ =]+(put-back|stay-manual)\b", cmd)
        choice = flag.group(1) if flag else _course_setting("CANVAS_AFTER_POSTING")
        after = ("then the posting policy goes back to what it was before the hold"
                 if (choice or "").strip().lower() == "put-back" else
                 "and the assignment stays on manual posting, so grades sent later are held too")
        return (f"Post grades for {a} in {c}: students see their comments and grades now, "
                f"{after}.\nAllow posts them; Deny keeps them held.")
    if kind == "take back":
        return (f"Take back comments on {a} in {c}: the comments the toolkit sent are deleted "
                "from Canvas. Grades don't change.\n"
                "Allow deletes them; Deny keeps them.")
    if kind == "test":
        what = "" if re.search(r"--grade-only\b", cmd) else " and a test comment"
        return (f"Send a test grade{what} on {a} in {c}, to one user, to check that sending "
                "works. It's meant for Canvas's Test Student: a real student could see it right away.\n"
                "Allow sends it; Deny sends nothing.")
    # the send (the update checkpoint)
    what = ("grades" if kind == "grades" else
            "comments" if re.search(r"--(?:comments-only|roster-csv)\b", cmd) else "grades and comments")
    if re.search(r"--post(?![\w-])", cmd):
        when = "Students see them right away."
    elif re.search(r"--publish-now(?![\w-])", cmd):
        when = ("They're not held for review: students see them right away, unless the "
                "assignment already holds grades until you post them.")
    else:
        when = ("They are hidden until you post them. Note: students whose grades were "
                "already posted will see theirs right away.")
    tag = "" if kind == "grades" else f" {_tag_sentence(cmd)}"
    return f"Send {what} to {a} in {c}. {when}{tag}\nAllow sends them now; Deny sends nothing."


# The write flag in both spellings: --update, and --push, its old spelling (#493).
# One argparse option in the tools (_update_flag.py), so the gate must see both.
_WRITE_FLAG = re.compile(r"--update\b|--push\b")


# Text that is only written down (#779): a commit message, a tag or note, an issue or
# PR title, body or comment. The test is strict and fails closed: the WHOLE command
# must be git commit/tag/notes or gh pr/issue create/edit/comment/review (after an
# optional `cd <folder> &&`), each word plain or quoted text the shell runs nothing in,
# and at most one heredoc body that ends the command. Anything else (a single `&`, a
# substitution, an escaped quote, `$'…'`, a pipe, a redirect, a line after the heredoc)
# is checked as before. A first version that read what it couldn't parse as text let
# real runs through (review, #779).
_TEXT_TOKEN = re.compile(r"""[ \t]+|&&|'[^']*'|"[^"$`\\]*"|[^\s'"\\;&|<>()$`]+""")
_TEXT_HEREDOC = re.compile(r"""<<(-?)[ \t]*(?:'(\w+)'|"(\w+)"|(\w+))[ \t]*$""")


def _records_only(words: list[str]) -> bool:
    if words[:1] == ["git"]:
        rest = words[1:]
        if rest[:1] == ["-C"]:
            rest = rest[2:]
        return rest[:1] in (["commit"], ["tag"], ["notes"])
    return (len(words) >= 3 and words[0] == "gh" and words[1] in ("pr", "issue")
            and words[2] in ("create", "edit", "comment", "review"))


def _only_records_text(cmd: str) -> bool:
    """Whether this command only writes text down with git or gh, so a grading step or
    a Canvas change it mentions is not one (#779). Strict: see the note above."""
    head, _, rest = cmd.partition("\n")
    heredoc = _TEXT_HEREDOC.search(head)
    if heredoc:
        delim = heredoc.group(2) or heredoc.group(3) or heredoc.group(4)
        lines = [ln.lstrip("\t") if heredoc.group(1) else ln for ln in rest.split("\n")]
        if delim not in lines:
            return False
        end = lines.index(delim)
        if any(ln.strip() for ln in lines[end + 1:]):
            return False                          # something runs after the heredoc
        if heredoc.group(4) and re.search(r"[$`\\]", "\n".join(lines[:end])):
            return False                          # an unquoted heredoc runs $(…) and `…`
        head = head[:heredoc.start()]
    elif rest.strip():
        return False
    pieces: list[list[str]] = [[]]
    word, i = "", 0
    while i < len(head):
        m = _TEXT_TOKEN.match(head, i)
        if not m:
            return False
        tok, i = m.group(0), m.end()
        if tok == "&&" or tok.isspace():
            if word:
                pieces[-1].append(word)
                word = ""
            if tok == "&&":
                pieces.append([])
        else:
            if not word and tok.startswith("#"):
                # A word starting with # starts a comment: the shell drops the rest of
                # the line, a `<<EOF` there included, and runs the lines after it (#860).
                return False
            word += tok
    if word:
        pieces[-1].append(word)
    if not pieces[-1] or not _records_only(pieces[-1]):
        return False
    return all(_records_only(ws) or (len(ws) == 2 and ws[0] == "cd") for ws in pieces[:-1])


def _grader_push_checkpoint(cmd: str) -> str | None:
    """Return 'push', 'grades', 'test', 'take back', 'review', 'correct' or 'release' if this
    command is a human-checkpoint moment, else None. --update (or --push) wins if both flags are present. 'release' is
    grader_post_policy --release --apply (a dry run posts nothing). Text that is only
    written down (a commit message, a PR body) is no checkpoint (#779)."""
    if _only_records_text(cmd):
        return None
    if "grader_post_policy" in cmd:
        if not re.search(r"--apply\b", cmd):
            return None                              # a preview changes nothing
        if re.search(r"--hold\b", cmd):
            return "hold"
        if re.search(r"--restore\b", cmd):
            return "drop"
        if re.search(r"--release\b", cmd):
            return "release"
        return None
    if "grader_correct" in cmd:
        return "correct" if _WRITE_FLAG.search(cmd) else None
    if not re.search(r"grader_push(?![\w])", cmd):  # not grader_push_comments (#610 review)
        return None
    if not (_WRITE_FLAG.search(cmd) and re.search(r"--roster-csv\b", cmd)):
        # In grader_push's own order (--roster-csv comes first there)
        for flag, kind in (("--test-user", "test"), ("--retract", "take back"), ("--grade-only", "grades")):
            if re.search(re.escape(flag) + r"(?![\w-])", cmd):  # not --retract-keys alone
                return kind if _WRITE_FLAG.search(cmd) else None  # no comments to review
    if _WRITE_FLAG.search(cmd):
        return "push"
    if re.search(r"--mark-reviewed\b", cmd):
        return "review"
    return None


# Every tool that changes Canvas (approval: always in the agent packages), with the
# flags that make it write. A run with one asks the instructor for a click (#413):
# updates no longer wait for approval, so each Canvas write is where they decide.
# () means every run writes (the tool says WRITES_ON_EVERY_RUN = True). grader_push has
# its own checkpoints above; canvas_pages is a shared module, not a command. Each tool
# declares its write flags itself, with add_write_flag (_write_flag.py) or
# add_update_flag, next to the code that writes (#585);
# test_tools_declare_write_flags_585.py fails when this table and those declarations
# differ, or when a tool gains a flag that sounds like writing without declaring it.
_U = ("--update", "--push")
CANVAS_WRITERS = {
    "apply_sas_accommodations.py": ("--apply",), "blueprint_orphan_pages.py": ("--apply",),
    "blueprint_copy.py": ("--apply",), "blueprint_publish.py": ("--apply",),
    "blueprint_section_hide.py": ("--apply",), "blueprint_section_assign.py": ("--apply",),
    "blueprint_sync.py": _U, "canvas_quiz_questions.py": _U + ("--clear", "--apply"),
    "canvas_change_plan.py": ("--apply",),
    "canvas_shell_create.py": ("--apply",), "cb_snapshot.py": (),
    "quiz_assign_to.py": ("--apply",), "module_item_move.py": ("--apply",),
    "module_remove.py": ("--apply",), "assign_to_student_cards.py": ("--apply",),
    "assign_to_dates.py": ("--apply",), "question_bank_update.py": ("--apply",),
    "canvas_sync.py": ("--apply",) + _U + ("--upload", "--set-todo-dates"),
    "clo_catalog_import.py": ("--write",), "course_homepage_build.py": ("--apply",),
    "course_mirror.py": _U, "course_quality_check.py": ("--fix",),
    "exempt_by_date.py": ("--apply",), "export_imscc.py": (),
    "fix_group_override_recalc.py": (),
    "grader_audit_workflow.py": ("--fix",), "grader_correct.py": _U, "grader_completion.py": _U,
    "grader_quiz_scores.py": _U,
    "grader_letter_comments.py": _U, "grader_post_policy.py": ("--apply",),
    "grader_push_comments.py": _U, "grader_quiz_clear_pending.py": ("--apply",),
    "grader_quiz_mirror.py": ("--create", "--rebuild"), "grader_standing.py": _U,
    "grading_scheme_setup.py": ("--apply",), "module_settings_sync.py": ("--apply",),
    "new_quiz_crud_probe.py": ("--apply",), "peer_review_assign.py": ("--apply",),
    "group_set_random.py": ("--apply",),
    "peer_review_schedule.py": ("--apply",), "peer_review_setup.py": ("--apply",),
    "rubric_clone_without_criterion.py": ("--apply",), "rubric_recommender.py": ("--apply",),
    "rubric_grading_off.py": ("--apply",),
    "sandbox_new_quiz_fixtures.py": ("--apply",),
    "sandbox_rubric_fixtures.py": ("--apply", "--teardown"),
    "student_late_accommodation.py": ("--apply",), "student_quiz_time_extension.py": ("--apply",),
    "submit_on_behalf.py": ("--apply",), "sync_to_new.py": ("--apply",),
}
# With one of these flags a run only previews, whatever else is on it, so it doesn't ask.
PREVIEW_FLAGS = {"fix_group_override_recalc.py": ("--dry-run",), "sandbox_rubric_fixtures.py": ("--plan",)}

# A preview flag turns the prompt OFF, so it counts only where the shell surely
# passes it to the tool: not after a comment (#), a background & or a substitution.
_NOT_SURELY_PASSED = re.compile(r"[#&`]|\$\(")


def _is_preview(name: str, seg: str) -> bool:
    return (not _NOT_SURELY_PASSED.search(seg)
            and any(_flag(seg, f)[0] for f in PREVIEW_FLAGS.get(name, ())))


# Tools that change something outside Canvas and this computer (effect:
# external_write in the agent packages), with the flags that make them do it.
OUTSIDE_WRITERS = {"github_actions_setup.py": ("--apply",)}
_TOOL_RUN = re.compile(r"(?:^|[\s\"'/])lib/tools/([\w-]+\.py)\b")


def _flag(seg: str, flag: str) -> tuple[bool, str | None]:
    """(given, value) for a flag the way argparse takes it: the full name, any prefix
    (`--und` for `--undo`, `--a` for `--apply`: argparse takes a prefix that names one
    flag and refuses one that could name two), or `--flag=value` (#610 review). A
    quote around a word is the shell's (`bash -c '… --apply'`), not the flag's (#779)."""
    toks = [t.strip("'\"") for t in seg.split()]
    for i, t in enumerate(toks):
        name, _, val = t.partition("=")
        if name.startswith("--") and len(name) >= 3 and flag.startswith(name):
            if not val and i + 1 < len(toks) and not toks[i + 1].startswith("--"):
                val = toks[i + 1]
            return True, val or None
    return False, None


def _on(a: str | None) -> str:
    return f" on {a}" if a else ""


def _accommodation_sentence(name: str, seg: str, a: str | None, c: str) -> tuple[str, str] | None:
    """What an accommodation run changes, for one student, never named, and when they
    see it (#610). Built from the flags the run actually uses."""
    def given(f):
        return _flag(seg, f)[0]

    def value(f):
        return _flag(seg, f)[1]
    if name == "student_quiz_time_extension.py":
        parts = []
        if given("--multiplier"):
            times = value("--multiplier")
            parts.append(f"{times} times the usual time on timed quizzes"
                         if re.fullmatch(r"\d+(\.\d+)?", times or "") and seg.count("--mult") == 1
                         else "a time extension on timed quizzes")
        if given("--extra-attempts"):
            n = value("--extra-attempts") or "1"
            parts.append(f"{n} more attempt{'' if n == '1' else 's'}")
        if given("--extend-from-end-at"):
            parts.append(f"{value('--extend-from-end-at') or 'more'} more minutes on a quiz "
                         "they've started")
        if given("--manually-unlock"):
            parts.append("an unlocked quiz")
        what = ", ".join(parts) or "a time extension on timed quizzes"
        return (f"Give one student {what} in {c}.", "It applies the next time they open the quiz.")
    if name == "student_late_accommodation.py":
        if given("--remove"):
            return (f"Take away one student's late grace or rescheduled dates{_on(a)} in {c}.",
                    "Their dates go back to the class's dates right away.")
        try:
            n = int(value("--shift-by-days") or 0)
        except ValueError:
            n = 0
        if n:
            return (f"Reschedule one student's dates (available from, due and until) {abs(n)} "
                    f"day{'s' if abs(n) != 1 else ''} {'later' if n > 0 else 'earlier'}{_on(a)} "
                    f"in {c}.", "They see the new dates right away.")
        return (f"Let one student submit late{_on(a)} in {c}.",
                "They can submit after the due date right away; the work still shows as late.")
    if name == "fix_group_override_recalc.py":
        who = "one group's" if given("--group-id") else "one student's"
        return (f"Re-save {who} date overrides in {c} so Canvas applies them.",
                "The dates stay the same; Canvas starts applying them right away.")
    if name == "exempt_by_date.py":
        if given("--undo"):
            return (f"Take back all of one student's excused assignments in {c}.",
                    "Those assignments count toward their grade again right away.")
        return (f"Excuse one student from the chosen assignments in {c}.",
                "Those assignments stop counting toward their grade right away.")
    if name == "submit_on_behalf.py":
        extra = ", with a comment they'll see" if given("--comment") else ""
        return (f"Submit work for one student{_on(a)} in {c}{extra}.",
                "It shows as their submission right away.")
    if name == "apply_sas_accommodations.py":
        return (f"Apply the accommodation letters in this file, for each student it lists, in {c}.",
                "Each student sees their changes right away.")
    return None


_ELSEWHERE = re.compile(r"(?:^|\s)[A-Z][A-Z0-9_]*_COURSE_ID=\S"
                        r"|--(?:target|course|course-id|master|blueprint|all|to|migrate-from)(?![\w-])")


def _aimed_elsewhere(name: str, seg: str) -> bool:
    """Whether the run may write to a course other than the folder's .env one: a course
    id set on the command, a flag choosing the course, or a tool that takes it from its
    own file (#610 review). The prompt then doesn't name the folder's course."""
    return bool(_ELSEWHERE.search(seg)) or name == "course_homepage_build.py"


def _content_sentence(name: str, seg: str, c: str) -> tuple[str, str] | None:
    """What a course-content run changes, and when students see it (#610). Only runs
    whose effect is certain get a sentence; the rest keep the plain fallback."""
    def given(f):
        return _flag(seg, f)[0]
    if name == "canvas_sync.py":
        if given("--migrate-from") or given("--rebind"):
            return None  # runs first in the tool, and its effect depends on its inputs
        if given("--update") or given("--push"):
            named = [Path(v).name for v in re.findall(r"--overwrite(?:=|\s+)(\S+)", seg)]
            kept = (f"It also replaces Canvas's version of {', '.join(named[:3])}"
                    f"{' and more' if len(named) > 3 else ''}, even if changed in Canvas "
                    "since your last refresh." if named else
                    "Items changed in Canvas since your last refresh are left alone.")  # #646
            return (f"Update {c} in Canvas from your course folder: what you changed there "
                    f"(items, dates and settings) replaces what's in Canvas. {kept}",
                    "Students see changes to published items right away.")
        if given("--upload"):
            return (f"Upload files from your course folder to {c}'s Files; a file with the same "
                    "name is replaced.", "Students can see them unless their folder is hidden.")
        if given("--set-todo-dates"):
            return (f"Set to-do dates on pages in {c}.",
                    "Students see them in their to-do list right away.")
        return None
    if name == "blueprint_sync.py":
        return ("Update the Blueprint course from the Master course.",
                "Students in the Course Sections see it only after the Course Sections are "
                "updated from the Blueprint.")
    if name == "blueprint_publish.py":
        word = "Publish" if given("--publish") else "Unpublish"
        return (f"{word} the items in the preview in the Blueprint course.",
                "Students in the Course Sections see the change only after the Course Sections are "
                "updated from the Blueprint.")
    if name == "blueprint_section_assign.py":
        if given("--remove"):
            return ("Take the quizzes in the preview back from the students it lists, in the Course Section.",
                    "Those students stop seeing them within about 5 minutes.")
        return ("Give the quizzes in the preview to the students it lists, in the Course Section, and publish them.",
                "Those students see them within about 5 minutes, and so do any already on the quizzes' Assign-to cards.")
    if name == "blueprint_section_hide.py":
        return ("Assign the items in the preview to no one, in the Course Sections it names.",
                "Students there stop seeing them within about 5 minutes. Assign-to cards stay as they are.")
    if name == "blueprint_copy.py" and given("--rename-module"):
        return ("Rename the modules in the preview in the Blueprint course, to the titles they have in the Master.",
                "Students in the Course Sections see the new titles only after the Course Sections are "
                "updated from the Blueprint.")
    if name == "blueprint_copy.py":
        return ("Copy the items in the preview from the Master course to the Blueprint course. It replaces the "
                "Blueprint's versions, and deletes the quiz questions the preview names.",
                "Students in the Course Sections see it only after the Course Sections are "
                "updated from the Blueprint.")
    if name == "canvas_shell_create.py":
        if given("--publish"):
            return (f"Publish an item in {c}, through the course folder when it has the "
                    "item.", "Students can see it right away.")
        if given("--place"):
            return (f"Place an existing item into modules in {c}.",
                    "Students see it there if it's published.")
        return (f"Create a new item in {c}, unpublished where Canvas allows it.",
                "Students can't see an unpublished item.")
    if name == "question_bank_update.py":
        return (f"Import a corrected copy of a question bank into {c} and move every "
                "Classic Quiz drawing from the old bank to it; a quiz no student has taken "
                "is unpublished and published again.",
                "Students get it in quizzes nobody has taken right away, and in a taken "
                "quiz once you save it in Canvas.")
    if name == "course_homepage_build.py":
        return (f"Replace the home page of {c} with one built from your schedule, through "
                "the course folder when there is one (made the front page if Canvas has "
                "none).", "Students see it right away.")
    if name == "module_settings_sync.py":
        return (f"Change module prerequisites and requirements in {c}.",
                "Students see the new requirements right away.")
    if name == "assign_to_dates.py":
        dates = ("Until date" if not given("--due") else "Until and due dates" if given("--until")
                 else "due date")
        gone = (", and remove overrides that cover every student"
                if given("--remove-whole-course-override") else "")
        later = ", only where the new date is later" if given("--only-later") else ""
        return (f"Change the {dates} of the chosen assignments in {c} and of their "
                f"overrides{later}{gone}; an assignment's own dates go through the course "
                "folder when it has the item.", "Students see the new dates right away.")
    if name == "module_remove.py":
        # The whole title, spaces included: _flag stops at the first one.
        words = _words(seg) or []
        which = next((w.partition("=")[2] or "".join(words[i + 1:i + 2]) for i, w in enumerate(words)
                      if w == "--module" or w.startswith("--module=")), "")
        return (f"Remove {f'the module {which!r}' if which else 'a module'} from {c}. The work in it stays in the "
                "course; its text headers, links and external tools are deleted with it. It can't be "
                "brought back.", "Students stop seeing the module right away, and may be able to open published "
                "work that the module kept closed.")
    if name == "assign_to_student_cards.py":
        more = [w for f, w in (("--include-groups", "groups'"), ("--include-sections", "sections'")) if given(f)]
        whose = " and ".join(["individual students'", *more])
        which = "the chosen work" if given("--assignment-id") or given("--title-prefix") else "all graded work"
        return (f"Remove {whose} Assign-to cards from {which} in {c}. They can't be brought back.",
                "Students in them get the Everyone card's dates right away. Work assigned only "
                "through Assign-to cards is taken from them, and a student exempted by one gets the "
                "work back.")
    if name == "course_quality_check.py":
        return (f"Delete duplicate items in {c}, keeping one of each; a deleted duplicate "
                "assignment takes its submissions and grades with it.",
                "Students stop seeing the extras right away.")
    if name == "clo_catalog_import.py":
        return (f"Add the course's outcomes from the catalog to {c}.",
                "Students don't see outcomes on their own.")
    if name == "export_imscc.py":
        return (f"Export {c} from Canvas as a package file.", "Nothing in the course changes.")
    if name == "cb_snapshot.py":
        out = _flag(seg, "--output-dir")[1]
        where = f"is saved in {out}" if out else "stays in the course folder"
        return (f"Save a snapshot of {c}: Canvas exports the course, and the zip {where}.",
                "Nothing in the course changes.")
    return None


_SANDBOX = "Only the sandbox course changes."
_HELD_WHEN = ("Students see them right away unless the assignment holds grades until you post "
              "them; students whose grades were already posted see them right away either way.")


def _grading_tools_sentence(name: str, seg: str, a: str | None, c: str) -> tuple[str, str] | None:
    """Grading tools besides the grading checkpoints, rubrics, peer review and the
    sandbox fixtures: what changes, and when students see it (#610)."""
    def given(f):
        return _flag(seg, f)[0]
    if name == "grader_standing.py":
        post = given("--post")
        return (f"Update the standing column{_on(a)} in {c} with the grades you computed"
                f"{', then post grades' if post else ''}.",
                "Students see them right away." if post else _HELD_WHEN)
    if name == "grader_letter_comments.py":
        whose = "comment to one student" if given("--comment") else "comments"
        return (f"Send your own {whose}, with no grade change,{_on(a)} in {c}.", f"{_HELD_WHEN} No disclosure tag is added.")
    if name == "grader_push_comments.py":
        return (f"Send the reviewed comments{_on(a)} in {c}.", f"{_HELD_WHEN} {_tag_sentence(seg)}")
    if name == "grader_audit_workflow.py":
        return (f"Send stuck grades again, unchanged, in {c}, so Canvas marks them graded.",
                "Students see no change: one the current late policy would change is left alone.")
    if name == "grader_quiz_clear_pending.py":
        if given("--blank-answers-zero"):  # #930
            return (f"Score 0 on the blank essay answers of the named students on one quiz "
                    f"in {c}, so it leaves your To-Do.",
                    "Grades don't change; any that do are reported.")
        return (f"Clear quizzes left waiting in {c} on a question worth no points.",
                "Scores normally don't change; any that do are reported.")
    if name == "grader_quiz_mirror.py":
        if given("--rebuild"):
            return (f"Delete Classic quizzes with the same titles in {c} and recreate them as "
                    "unpublished copies of New Quizzes.",
                    "Students can't see the new copies until they're published.")
        return (f"Create unpublished Classic copies of New Quizzes in {c}.",
                "Students can't see the new copies until they're published.")
    if name == "grading_scheme_setup.py":
        if given("--set-course-default"):
            return (f"Create a grading scheme in {c} and make it the course's grading scheme "
                    "(through the course folder when it's run in one).",
                    "Students see their course grade shown in it right away.")
        if given("--assignment-ids"):
            return (f"Create a grading scheme in {c} and use it on the chosen assignments.",
                    "Students see those assignments' grades shown in the scheme right away.")
        return (f"Create a grading scheme in {c}.", "Students see no change until it's used.")
    if name == "rubric_grading_off.py":
        return (f"Stop the chosen assignments in {c} grading from their rubric, and add a card "
                "to update it to the course's improvement board.",
                "Students still see the rubric and their marks, and their grades don't change.")
    if name == "rubric_clone_without_criterion.py":
        return (f"Give some assignments in {c} a copy of their shared rubric without one "
                "criterion.", "Students see the new rubric on those assignments right away.")
    if name == "group_set_random.py":
        if given("--add-unplaced"):
            return (f"Put students who have no group yet in the smallest groups of a group set in {c}.",
                    "Nobody already in a group moves. Students see their group right away.")
        return (f"Make a new group set in {c} and put every active student in a random group.",
                "Students see their group right away.")
    if name == "peer_review_assign.py":
        return (f"Make each group's members peer reviewers of their groupmates{_on(a)} in {c}.",
                "Students see their peer reviews to do once the assignment is published, right "
                "away if it already is.")
    if name == "peer_review_setup.py":
        return (f"Create an unpublished peer-review assignment with a peer rubric in {c}.",
                "Students can't see it until it's published.")
    if name == "peer_review_schedule.py":
        return ("Pair students for peer review in the course its schedule names, if it's inside "
                "the scheduled window.", "Students see their peer reviews to do right away.")
    sandbox_tool = name in ("sandbox_rubric_fixtures.py", "sandbox_new_quiz_fixtures.py",
                            "new_quiz_crud_probe.py")
    where, when = "the sandbox course", _SANDBOX
    if sandbox_tool and (course := _flag(seg, "--course-id")[1] or ""):  # not certainly the sandbox
        if not re.fullmatch(r"\d+", course):
            return None
        where, when = f"course {course}", "Students may see it right away."
    elif sandbox_tool and _aimed_elsewhere(name, seg):
        return None
    if name == "sandbox_rubric_fixtures.py":
        if given("--teardown"):
            return (f"Delete the test items from {where}.", when)
        return (f"Add test items to {where}.", when)
    if name == "sandbox_new_quiz_fixtures.py":
        if given("--teardown"):
            return (f"Delete the test quiz from {where}.", when)
        if given("--publish"):
            return (f"Publish the test quiz in {where}.", when)
        return (f"Add a test quiz to {where}.", when)
    if name == "new_quiz_crud_probe.py":
        return (f"Create, change and delete a test quiz in {where}.", when)
    return None


def _write_part(name: str, seg: str) -> tuple[str, str]:
    """(sentence, when) for one Canvas-writing part of a command (#610)."""
    if name == "canvas_change_plan.py":
        return ("Apply the reviewed plan of course-content changes in order, stopping at the first failure.",
                "The plan lists each target and its expected result.")
    if name == "module_settings_sync.py":  # writes to the Master course unless --target
        target = _flag(seg, "--target")[1]
        a, c = None, (f"course {target}" if target else "the Master course")
    elif _aimed_elsewhere(name, seg):
        a, c = None, "the course it's aimed at"
    else:
        aid = _AID.search(seg)
        a, c = _mirror_names(aid.group(1) if aid else None, seg)
        a = a if aid else None
    said = (_accommodation_sentence(name, seg, a, c) or _content_sentence(name, seg, c)
            or _grading_tools_sentence(name, seg, a, c))
    return said or (f"This changes {c} in Canvas.", "Students may see it right away.")


# Any run of it, from any folder, that isn't plainly one of the harmless ones (#1097).
_LEARNING_RUN = re.compile(r"(?:^|[\s;&|(/])(?:python[\d.]*|py|run)\s[^;&|\n]*?allow_learning\.py\b([^;&|\n]*)")
_LEARNING_HARMLESS = re.compile(r"\s*(?:(?:--(?:hook|status|decline-all|forget-all|version|help)|-h"
                                r"|--decline\s+[\w-]+\.py)\s*)?\)?\s*")
_REMEMBER = re.compile(r"\s--remember\s+([\w-]+\.py)")


def remember_ask(cmd: str) -> str | None:
    """#559: remembering a tool for this course is the instructor's decision, so it's a
    permission prompt in Claude Code: their click is the yes, not the agent's word."""
    plain = re.sub(r"\d?>\s*(?:&\d|/dev/null)", " ", _CONTINUED.sub(" ", cmd)).replace("\\", "/").replace('"', "").replace("'", "")
    asked = [a for a in _LEARNING_RUN.findall(plain) if not _LEARNING_HARMLESS.fullmatch(a)]
    if not asked:
        return None
    m = _REMEMBER.search(asked[0]) if len(asked) == 1 else None
    if not m:
        return ("Let checks, refreshes and previews, which never change Canvas, run in this course "
                "without asking from now on. Every change to Canvas still asks.\nAllow remembers it for "
                "this course only, and you can take it back by asking; Deny keeps them asking.")
    return (f"Let this course run {m.group(1)} without asking from now on. It never changes "
            "Canvas.\nAllow remembers it for this course only; Deny keeps it asking.")


_CONTINUED = re.compile(r"\\\r?\n")
_QUOTED = re.compile(r"\"(?:\\.|[^\"\\])*\"|'[^']*'", re.S)


def _splits(cmd: str) -> list[list[str]]:
    """The runs in this command, read two ways: cut at every separator, and cut only at those
    outside quotes, so `--summary "Q; A" --update` keeps its flag (#1097). Each reading also
    holds what is inside `$(...)` and backticks. Callers take the reading that finds more."""
    cmd = _CONTINUED.sub(" ", cmd)
    inner = [a or b for a, b in re.findall(r"\$\(([^)]*)|`([^`]*)`", cmd)]
    outside = _QUOTED.sub(lambda m: re.sub(r"[;&|\n]", " ", m.group(0)), cmd)
    cut = r"\|\||&&|[;|\n]|(?<![>&])&(?![>&])"
    return [[p for whole in (text, *inner) for p in re.split(cut, whole) if p.strip()]
            for text in (cmd, outside)]


def _runs_more(cmd: str) -> bool:
    """Whether the shell would run something besides the first program: a separator outside
    quotes, or a command substitution outside single quotes (#1097)."""
    cmd = _CONTINUED.sub(" ", cmd)
    outside_single = _QUOTED.sub(lambda m: m.group(0) if m.group(0)[0] == '"' else "''", cmd)
    if re.search(r"\$\(|`", outside_single):
        return True
    bare = re.sub(r"\"(?:\\.|[^\"\\])*\"", '""', outside_single)
    return bool(re.search(r"[;|\n]|(?<!>)&(?!>)", bare.strip()))


def _write_parts(segs: list[str]) -> list[tuple[str, str]]:
    """What each run in `segs` would change in Canvas, in the prompt's words."""
    parts = []
    for seg in segs:
        seg = seg.replace("\\", "/")
        m = _TOOL_RUN.search(seg)
        if not m or m.group(1) not in CANVAS_WRITERS:
            continue
        name, flags = m.group(1), CANVAS_WRITERS[m.group(1)]
        # A quote around the flag (`bash -c '… --update'`) is the shell's, not the
        # flag's: without stripping it, that run asked nothing (review, #779).
        used = [t.strip("'\"").split("=", 1)[0] for t in seg.split()
                if t.strip("'\"").startswith("--")]
        hit = next((f for f in flags for t in used
                    if t == f or (len(t) >= 3 and f.startswith(t))), None)
        if flags and not hit:
            continue
        if _is_preview(name, seg):
            continue
        parts.append(_write_part(name, seg))
    return parts


def canvas_write_ask(cmd: str) -> str | None:
    """A permission-prompt reason when a command runs a Canvas-writing tool with a
    flag that makes it write, else None. A shortened flag counts (argparse accepts
    `--app` for `--apply`); so does `--flag=value`. The prompt says in plain words
    what changes, where, and when students see it (#610): a tool family's own
    sentence, else one naming the course. No tool or flag names, no issue numbers.
    A chained command lists every change. Text that is only written down (a commit
    message, a PR body) changes nothing (#779)."""
    if _only_records_text(cmd):
        return None
    # A toolkit CLI may accept prose that mentions a Canvas writer (for example a
    # bug report describing a blocked command). For a single plain toolkit run,
    # classify the executable rather than scanning its arguments as shell commands.
    try:
        words = shlex.split(cmd)
    except ValueError:
        words = []
    leading_tool = next((Path(w).name for w in words
                         if re.fullmatch(r"(?:[\w.-]+/)*lib/tools/[\w-]+\.py", w)), None)
    if leading_tool and leading_tool not in CANVAS_WRITERS and not _runs_more(cmd):
        return None
    parts = max((_write_parts(segs) for segs in _splits(cmd)), key=len)
    if not parts:
        return None
    fallback = parts[0][0].startswith("This changes ")
    if len(parts) == 1:
        sentence, when = parts[0]
        if fallback:
            return (f"{sentence} {when}\nAllow only if you've been told what it will change "
                    "and want it now; Deny changes nothing.")
        return f"{sentence} {when}\nAllow makes the change; Deny changes nothing."
    lines = "\n".join(f"- {sentence} {when}" for sentence, when in parts)
    return (f"This makes {len(parts)} changes in Canvas:\n{lines}\n"
            "Allow makes them all; Deny changes nothing.")


def outside_write_ask(cmd: str) -> str | None:
    """A permission-prompt reason when a command runs a tool that changes something
    outside Canvas and this computer (OUTSIDE_WRITERS) with the flag that does it."""
    for seg in re.split(r"\|\||&&|[;|\n]", cmd.replace("\\", "/")):
        m = _TOOL_RUN.search(seg)
        if not m or m.group(1) not in OUTSIDE_WRITERS:
            continue
        if any(_flag(seg, f)[0] for f in OUTSIDE_WRITERS[m.group(1)]):
            return ("Copy this course's Canvas connection settings, including your Canvas "
                    "token, into the course's GitHub repository settings, so scheduled "
                    "peer-review pairing can run there.\nAllow saves them in GitHub; "
                    "Deny changes nothing.")
    return None


_AUTOMATIC_ON = re.compile(r"automatic_mode(?:\.py)?\b.*--on\b"
                           r"|toolkit_settings(?:\.py)?\b.*--set\s+automatic-mode\s+on\b")
_UPDATES_ON = re.compile(r"toolkit_settings(?:\.py)?\b.*--set\s+automatic-updates\s+on\b")


_CHECKS_ON = re.compile(r"toolkit_settings(?:\.py)?\b.*--set\s+checks-without-asking\s+on\b")


def automatic_on_ask(cmd: str) -> str | None:
    """#783: turning automatic mode on is the instructor's click, with what it means.
    So is turning on automatic updates (#986): an update replaces the safety checks too."""
    if _CHECKS_ON.search(cmd.replace("\\", "/")):
        return remember_ask("python lib/tools/allow_learning.py --remember-all")
    if _UPDATES_ON.search(cmd.replace("\\", "/")):
        return ("Turn on automatic toolkit updates for this course. Small updates then install "
                "at the start of a session without asking, and you hear what's new. An update "
                "also replaces the toolkit's safety checks. Bigger updates, and any that add a "
                "tool that changes Canvas, still ask.\nAllow turns it on; Deny keeps every "
                "update asking.")
    if not _AUTOMATIC_ON.search(cmd.replace("\\", "/")):
        return None
    return ("Turn on automatic mode for this course. Once you say yes in chat to a change "
            "the AI describes, it reaches Canvas without this click, one change per "
            "message. AI-drafted grades and comments still ask, and so does anything "
            "outside Canvas.\nAllow turns it on; Deny keeps every change asking.")


_SHELL_WORD = re.compile(
    r"""(?<![^\s;&|()`])(?:\\.|\$'(?:\\.|[^'\\])*'|\$?"[^"\\]*"|'[^']*'|\$\w+|\$\{\w+\}|[^\s"'\\;&|()<>`$])+""")
_SAFE_WORD = re.compile(r"[\w./~:,@%+=-]+")
_SET_HERE = re.compile(r"""(?:^|[\s;&|(])([A-Za-z_]\w*)=("[^"$`\\]*"|'[^']*'|[\w./~:,@%+=-]+)(?=[\s;&|)]|$)""")
_VARIABLE = re.compile(r"""('[^']*')|\$(?:(\w+)|\{(\w+)\})""")
_BRACES = re.compile(r"""^((?:[^{"'\\]|"[^"]*"|'[^']*'|\\.)*)\{([^{}\s]*,[^{}\s]*)\}(.*)$""", re.S)
# The built-in files no one may read whose names start with a dot, for a wildcard that is
# read before the file is there: `.k*` is .keymap.json. Others are found on the disk.
_HIDDEN_NAMES = (".env", ".deid_master.csv", ".known_names.txt", ".keymap.json", ".fetch_log.json", ".review.csv")


def _expand_braces(word: str) -> list[str]:
    words = [word]
    for _ in range(8):
        cut = [_BRACES.match(w) for w in words]
        if not any(cut) or len(words) > 64:
            break
        more = [f"{m.group(1)}{part}{m.group(3)}" if m else w
                for w, m in zip(words, cut) for part in (m.group(2).split(",") if m else [""])]
        if len(more) > 512:
            break
        words = more
    return words


def _expand_wildcard(word: str) -> str:
    """A wildcard that finds a file no one may read, or a tool, as that file."""
    folder, slash, name = word.rpartition("/")
    if name.startswith(".") and re.search(r"\w", name):
        for hidden in _HIDDEN_NAMES:
            if fnmatch.fnmatchcase(hidden, name):
                return folder + slash + hidden
    try:
        found = sorted(itertools.islice(glob.iglob(os.path.expanduser(word)), 500))
        return next((f for f in found if _FERPA_FILE.search(f) or _CRED_SHELL.search(f)
                     or _TOOL_SCRIPT.fullmatch(f.replace("\\", "/"))), word)
    except (OSError, re.error):
        return word


def plain_options(cmd: str) -> str:
    """The command with its words as the shell reads them, so every check sees what runs:
    `--u"pdate"`, `--up\\date` and `{--update,x}` hold --update, and `X=--update; tool $X`
    too. A text with a space or a sign in it (a title, a message) keeps its words, in quotes."""
    set_here = [(m.start(), m.group(1), m.group(2).strip("'\"")) for m in _SET_HERE.finditer(cmd)]

    def plain(m: re.Match) -> str:
        word = m.group(0)
        if len(word) > 2000 or not re.search(r"[\"'\\{$*?\[]", word):
            return word
        known = {name: value for at, name, value in set_here if at < m.start()}  # the last one before it
        read = _VARIABLE.sub(lambda v: v.group(1) or known.get(v.group(2) or v.group(3), v.group(0)), word)
        read = re.sub(r"\$'((?:\\.|[^'\\])*)'", lambda q: shlex.quote(_unescape(q.group(1))), read)
        read = re.sub(r'\$(?=")', "", read)
        out = []
        for one in _expand_braces(read):
            try:
                parts = shlex.split(one)
            except ValueError:
                return word
            text = " ".join(parts)
            if len(parts) != 1 and not _SAFE_WORD.fullmatch(text.replace(" ", "")):
                return word
            name, eq, value = text.partition("=")
            if one == word and _QUOTED.fullmatch(word) and not re.fullmatch(r"--[\w-]+|[\w./-]*lib/tools/[\w-]+\.py", name):
                return word  # quotes around a whole word: a search for a text, not a path
            if re.search(r"[*?\[]", _QUOTED.sub("", one)) and not re.search(
                    r"[*?\[]", "".join(q.group(0) for q in _QUOTED.finditer(one))):
                out.append(_expand_wildcard(text))
            elif re.fullmatch(r"--[\w-]+", name):
                out.append(name + (eq + shlex.quote(value) if eq else ""))
            elif len(parts) > 1 or _SAFE_WORD.fullmatch(text):
                out.append(text)
            else:
                return word
        return " ".join(out)
    return _SHELL_WORD.sub(plain, _CONTINUED.sub("", cmd) if re.search(r"\S\\\r?\n\S", cmd) else cmd)


def _unescape(text: str) -> str:
    """The inside of $'…'."""
    try:
        return text.encode("latin-1", "backslashreplace").decode("unicode_escape")
    except UnicodeDecodeError:
        return text


def ask_reason(tool_name: str, tool_input: dict) -> str | None:
    """Return a permission-prompt reason if this call is an AI-drafted grade checkpoint
    (review attestation or push) the instructor must click, else None. Pure function —
    unit-testable without Claude Code. main() turns a non-None reason into a
    permissionDecision 'ask'."""
    tool_input = tool_input or {}
    if tool_name != "Bash":
        return None
    cmd = tool_input.get("command", "") or ""
    if (plain := plain_options(cmd)) != cmd and (reason := ask_reason("Bash", {"command": plain})):
        return reason
    # Each command in a plain chain asks in its own words: one's flags don't describe
    # another (#1074). Anything the shell could build a command from, or a chain where no
    # piece asks, is read whole, as before, so this never turns an ask into none.
    chain = cmd.replace("\\\n", " ")
    pieces = _pieces(chain)
    if (len(pieces) > 1 and _grader_push_checkpoint(chain)
            and not re.search(r"[|<>()$`'\"]", chain)):
        kinds = [(p, _grader_push_checkpoint(p)) for p in pieces]
        asks = [_checkpoint_reason(kind, p) for p, kind in kinds if kind]
        rest = " ; ".join(p for p, kind in kinds if not kind)
        asks += [r for r in (canvas_write_ask(rest), outside_write_ask(rest)) if r]
        if asks:
            return "\n\n".join(dict.fromkeys(asks))
    kind = _grader_push_checkpoint(cmd)
    if kind:
        return _checkpoint_reason(kind, cmd)
    asks = [r for r in (canvas_write_ask(cmd), outside_write_ask(cmd)) if r]
    return "\n\n".join(asks) if asks else (remember_ask(cmd) or automatic_on_ask(cmd))


# ---------------------------------------------------------------------------
# Automatic mode (#783, ADR-002). When the instructor has turned it on for this course,
# one change to Canvas they authored runs without a click per instructor message. It
# never covers AI-drafted grades and comments, a change outside Canvas, the switch
# itself, or anything the hook can't check: those keep their prompt.
# ---------------------------------------------------------------------------

_GRADER_PUSH = re.compile(r"grader_push(?![\w])")


def _pieces(cmd: str) -> list[str]:
    return [p for p in re.split(r"\|\||&&|[;|\n]", cmd) if p.strip()]


def _canvas_changes(cmd: str) -> int:
    """How many pieces of this command change Canvas (a preview doesn't, nor text
    that is only written down, #779)."""
    if _only_records_text(cmd):
        return 0
    if (plain := plain_options(cmd)) != cmd:
        return max(_canvas_changes(plain), _canvas_changes_in(cmd))
    return _canvas_changes_in(cmd)


def _canvas_changes_in(cmd: str) -> int:
    return max(sum(1 for p in pieces if _grader_push_checkpoint(p) or canvas_write_ask(p))
               for pieces in _splits(cmd))


# Only one plain run of one tool can be allowed: nothing the shell could turn into a
# second command or a loop, anywhere in it (even inside quotes).
_SHELL_ANYTHING = re.compile(r"[;&|<>()$`\n\r\\]")
# Outside quotes, bash turns these into other words: `{--comment,hi}` is `--comment hi`.
_SHELL_WORDS = re.compile(r"[{}\[\]*?]")


def has_shell_words(cmd: str) -> bool:
    """Braces or a wildcard outside quotes: the shell turns one word into others, so
    automatic mode never covers the run, however it's read elsewhere."""
    return bool(_SHELL_WORDS.search(_QUOTED.sub("''", cmd)))
_LEAD_WORDS = {"uv", "run", "python", "python3", "py", "--no-sync", "--frozen",
               "--locked", "--offline", "-q", "--quiet", "--project"}
# Never allowed without the click: AI-drafted grades and comments, the instructor's own
# comments (only they can say they wrote them, #1175), a change outside Canvas, and the
# switches the instructor decides.
_NEVER_AUTOMATIC = {"grader_push.py", "grader_push_comments.py", "grader_letter_comments.py", "github_actions_setup.py",
                    "automatic_mode.py", "allow_learning.py", "toolkit_settings.py"}


def _single_tool_run(cmd: str) -> str | None:
    """The tool's file name when the command is exactly one plain run of one toolkit
    tool (`[uv run [options]] python <path>/lib/tools/<tool>.py args`), else None."""
    if (_SHELL_ANYTHING.search(cmd) or has_shell_words(cmd)
            or cmd.count("lib/tools/") != 1):
        return None
    try:
        words = shlex.split(cmd)
    except ValueError:
        return None
    for i, w in enumerate(words):
        m = re.fullmatch(r"(?:[\w.-]+/)*lib/tools/([\w-]+\.py)", w)
        if m:
            lead = words[:i]
            if any(x not in _LEAD_WORDS and not x.startswith("--project=")
                   and not (j and lead[j - 1] == "--project") for j, x in enumerate(lead)):
                return None
            return m.group(1)
    return None


def _human_turn(transcript_path: str | None) -> tuple[list, bool] | None:
    """(tool calls since the instructor's last own message, whether the automatic-mode
    notice has shown up in a tool result this session), or None when the transcript
    can't be read or doesn't mark who wrote each message. Only an entry Claude Code
    marks as the human's starts a turn: a sub-agent's report, a reminder or a summary
    never does (#783)."""
    if not transcript_path:
        return None
    calls: list = []
    marked = noticed = False
    try:
        with open(transcript_path, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(entry, dict):
                    continue
                origin = entry.get("origin")
                if isinstance(origin, dict) and origin.get("kind"):
                    marked = True
                if entry.get("type") == "user":
                    if (isinstance(origin, dict) and origin.get("kind") == "human"
                            and _is_instructor_message(entry)):
                        calls = []
                    elif "automatic mode is on for this course" in line:
                        noticed = True
                elif entry.get("type") == "assistant":
                    for b in (entry.get("message") or {}).get("content") or []:
                        if isinstance(b, dict) and b.get("type") == "tool_use":
                            calls.append(as_bash(b.get("name"), b.get("input") or {}))
    except OSError:
        return None
    return (calls, noticed) if marked else None


def settings_allow(tool_name: str, tool_input: dict, root: Path | None) -> str | None:
    """The reason to let the settings tool run without a click, or None: showing the settings,
    turning one off (#990), and the automatic update while the instructor has it on (#986)."""
    cmd = (tool_input or {}).get("command", "") or ""
    if tool_name != "Bash" or _single_tool_run(cmd) != "toolkit_settings.py":
        return None
    if re.search(r"toolkit_settings\.py\s+(?:--status|--set\s+[a-z-]+\s+off)\s*$", cmd):
        return "Showing the toolkit's settings, or turning one off, never needs a click."
    if not re.search(r"toolkit_settings\.py\s+--update\s*$", cmd):
        return None
    from _automatic_updates import is_on
    return ("Automatic updates are on for this course. Say \"stop updating automatically\" to "
            "be asked before each one.") if is_on(root) else None


def automatic_allow(tool_name: str, tool_input: dict, transcript_path: str | None,
                    root: Path | None) -> str | None:
    """The reason to allow this call without a click, or None to keep the prompt.
    Fails closed: anything it can't be sure of keeps the prompt."""
    if tool_name != "Bash":
        return None
    written = (tool_input or {}).get("command", "") or ""
    cmd = plain_options(written)
    tool = _single_tool_run(cmd)
    if has_shell_words(written) or not tool or tool in _NEVER_AUTOMATIC or own_words(cmd) or _canvas_changes(cmd) != 1:
        return None
    try:
        from automatic_mode import is_on
    except ImportError:
        return None
    if not is_on(root):
        return None
    turn = _human_turn(transcript_path)
    if turn is None:
        return None
    calls, noticed = turn
    if not noticed:
        return None  # the session hasn't heard automatic mode is on yet: this one asks
    if calls and calls[-1][0] == "Bash" and (calls[-1][1] or {}).get("command") == cmd:
        calls = calls[:-1]  # this call, if Claude Code wrote it down before asking us
    for name, given in calls:
        if name not in ("Bash", "Read", "Grep", "Glob", "Write", "Edit", "TodoWrite"):
            return None  # a sub-agent or other tool could have changed Canvas: ask
        if name == "Bash" and _canvas_changes((given or {}).get("command", "") or ""):
            return None  # a second change since the instructor's last message: ask
    return ("Allowed by automatic mode: the one change to Canvas since your last message. "
            "Say \"turn off automatic mode\" to have every change ask again.")


# ---------------------------------------------------------------------------
# Never back to back (#610). When reviewing before sending, each step needs its own
# message from the instructor: show the review -> (instructor) -> confirm the review
# -> (instructor) -> update grades in Canvas. Two prompts in one turn get clicked
# through, and the grades are live before anyone reads them. Claude Code gives the
# hook the transcript; the turn is every tool call since the instructor's last
# message. Unreadable or missing: never blocks (the prompt still asks).
# ---------------------------------------------------------------------------

_READ_FIRST = "Read the comments first, then tell me when you're ready."
_READ_CHANGES_FIRST = "Read the changes first, then tell me when you're ready."
_NOT_THE_INSTRUCTOR = ("<task-notification>", "<system-reminder>", "<local-command",
                       "<command-name>", "<bash-")


def _is_instructor_message(entry: dict) -> bool:
    if not isinstance(entry, dict) or entry.get("type") != "user":
        return False
    if entry.get("isMeta") or entry.get("isCompactSummary") or entry.get("isSidechain"):
        return False
    content = (entry.get("message") or {}).get("content")
    if isinstance(content, list):
        blocks = [b for b in content if isinstance(b, dict)]
        if any(b.get("type") == "tool_result" for b in blocks):
            return False
        if any(b.get("type") == "image" for b in blocks):
            return True  # a screenshot the instructor sent is their message
        content = " ".join(str(b.get("text") or "") for b in blocks)
    text = (content or "").lstrip() if isinstance(content, str) else ""
    return bool(text) and not text.startswith(_NOT_THE_INSTRUCTOR)


def _turn_calls(transcript_path: str | None) -> list | None:
    """The tool calls (name, input) since the instructor's last message, or None when
    the transcript can't be read."""
    if not transcript_path:
        return None
    calls: list = []
    try:
        with open(transcript_path, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(entry, dict):
                    continue
                if _is_instructor_message(entry):
                    calls = []
                elif entry.get("type") == "assistant":
                    for b in (entry.get("message") or {}).get("content") or []:
                        if isinstance(b, dict) and b.get("type") == "tool_use":
                            calls.append(as_bash(b.get("name"), b.get("input") or {}))
    except OSError:
        return None
    return calls


def _shows_review(name: str, tool_input: dict) -> bool:
    """Showing the AI-drafted comments: reading the comment sheet, or a grade-update
    preview (no write flag, not the confirm)."""
    if name == "Read":
        return str(tool_input.get("file_path", "")).endswith("_all_comments.md")
    if name != "Bash":
        return False
    cmd = tool_input.get("command", "") or ""
    if "_all_comments.md" in cmd:
        return True
    return (bool(re.search(r"grader_push(?![\w])", cmd)) and not _WRITE_FLAG.search(cmd)
            and not re.search(r"--mark-reviewed\b", cmd))


_COMMENT_SEND = re.compile(r"grader_push_comments(?![\w])")


def _refusal_for(cmd: str, calls: list) -> str | None:
    if _COMMENT_SEND.search(cmd) and _WRITE_FLAG.search(cmd):
        # Staged comments are AI-drafted too: not in the turn of the confirm or the review.
        bash = [(i.get("command", "") or "") for n, i in calls if n == "Bash"]
        if (any(_grader_push_checkpoint(c) == "review" for c in bash)
                or any(_shows_review(n, i) for n, i in calls)):
            return _READ_FIRST
        return None
    kind = _grader_push_checkpoint(cmd)
    if kind is None or "grader_post_policy" in cmd:  # posting grades has no step before it
        return None
    if kind in ("grades", "test", "take back"):  # no AI-drafted comments to read first
        return None
    bash = [(i.get("command", "") or "") for n, i in calls if n == "Bash"]
    if kind == "review" and any(_shows_review(n, i) for n, i in calls):
        return _READ_FIRST
    if kind == "correct":
        if any("grader_correct" in c and not _WRITE_FLAG.search(c) for c in bash):
            return _READ_CHANGES_FIRST
        return None
    if kind != "review" and any(_grader_push_checkpoint(c) == "review" for c in bash):
        return _READ_FIRST  # the send, in the turn of the confirm
    return None


_STEPS = {"shown": "cat _all_comments.md", "review": "uv run python lib/tools/grader_push.py --mark-reviewed",
          "changes": "uv run python lib/tools/grader_correct.py"}


def grading_steps(cmd: str) -> list[str]:
    """Which grading steps a command is: the comments shown ("shown"), marked reviewed ("review"),
    a correction previewed ("changes"). Codex's hook notes these names, never the command."""
    cmd = plain_options(cmd)
    if _only_records_text(cmd):
        return []
    found = []
    for piece in re.split(r"\|\||&&|[;|\n]", cmd):
        if _shows_review("Bash", {"command": piece}):
            found.append("shown")
        if _grader_push_checkpoint(piece) == "review":
            found.append("review")
        if "grader_correct" in piece and not _WRITE_FLAG.search(piece):
            found.append("changes")
    return found


def sequence_refusal(tool_name: str, tool_input: dict, transcript_path: str | None,
                     steps: list[str] | tuple = ()) -> str | None:
    """A plain refusal when a grading step comes in the same turn as the step before it
    (#610), else None. Each piece of a chained command (&&, ;, |) counts as its own call,
    so a confirm and a send in one command are refused too. `steps` are the turn's earlier
    grading_steps, from Codex's hook, which has no transcript to read."""
    if tool_name != "Bash":
        return None
    cmd = plain_options((tool_input or {}).get("command", "") or "")
    pieces = [p for p in re.split(r"\|\||&&|[;|\n]", cmd) if p.strip()]
    if _only_records_text(cmd) or not any(
            _grader_push_checkpoint(p) or _COMMENT_SEND.search(p) for p in pieces):
        return None
    calls = [(name, {**given, "command": plain_options(str(given.get("command") or ""))})
             if name == "Bash" and isinstance(given, dict) else (name, given)
             for name, given in _turn_calls(transcript_path) or []]
    calls += [("Bash", {"command": _STEPS[step]}) for step in steps]
    for piece in pieces:
        refusal = _refusal_for(piece, calls)
        if refusal:
            return refusal
        calls.append(("Bash", {"command": piece}))
    return None


# ---------------------------------------------------------------------------
# Installer helpers — cb_init wires this hook into a course repo's settings.json.
# Single-sourced here so the matcher/command never drift from the hook itself.
# ---------------------------------------------------------------------------

# scripts/claude_code_tools.py compares this with the tools Claude Code's docs list.
HOOK_MATCHER = "Bash|PowerShell|Monitor|Write|Edit|NotebookEdit|Read|Grep|Glob|SendUserFile|Artifact"
# Earlier matchers, upgraded in place by ensure_hook so existing installs get the new tools.
_OLD_MATCHERS = ("Bash|Write|Edit|Read", "Bash|Write|Edit|Read|Grep|Glob",
                 "Bash|PowerShell|Write|Edit|Read|Grep|Glob")


def hook_command(toolkit_subdir: str = "canvas-toolbox") -> str:
    """The PreToolUse `command` for a course repo. ${CLAUDE_PROJECT_DIR} is the
    course root; the toolkit is vendored under it at <toolkit_subdir>/ — the
    nested layout's default. Pass `toolkit_subdir=""` for the flat layout
    (v2, #317 Phase 6), where grade_guardian.py is flattened directly at
    lib/tools/, with no subdirectory: `f"{...}/{''}/lib/..."` would double a
    slash, harmless to `sh`/`[ -f ]` on POSIX but needless, so the empty case
    is joined explicitly instead.

    FAILS OPEN if the guardian script is missing (a wrong path, a rename, an
    uninstalled toolkit): a guardrail must NEVER brick a session because it can't
    find itself. A bare `python3 <missing>` exits non-zero (Python's can't-open is
    exit 2 = the "deny" code), which would block EVERY tool call — including the
    Read/Edit you'd need to fix it. So: if the file is absent, `exit 0` (allow);
    if present, `exec` hands off so the guardian's own exit code (2 = deny)
    propagates unchanged.

    PROBES for a Python that runs (#467) rather than assuming `python3`: on
    Windows that name is often the Microsoft Store stub, which exits 49, a
    non-blocking code, so the guardian was silently off. Tries python3, python,
    py, then uv. No working Python exits 1: visible, still non-blocking. The
    command holds no `< > | &`, because the hook tests run it with shell=True,
    which on Windows is cmd.exe, and cmd parses those as its own operators.
    """
    prefix = f"{toolkit_subdir}/" if toolkit_subdir else ""
    path = f'$CLAUDE_PROJECT_DIR/{prefix}lib/tools/grade_guardian.py'
    return (
        f'sh -c \'f="{path}"; if [ ! -f "$f" ]; then exit 0; fi; '
        'for py in python3 python py; do '
        'if "$py" -c ""; then exec "$py" "$f"; fi; done; '
        # uv is probed too: with no interpreter it exits 2, the deny code,
        # which would block every tool call. A failed probe falls through.
        'if [ -n "$(command -v uv)" ]; then '
        'if uv run --no-project python -c ""; then exec uv run --no-project python "$f"; fi; fi; '
        'echo "grade_guardian: no working Python found (tried python3, python, py, uv)"; '
        "exit 1'"
    )


def _pre_467_hook_commands(toolkit_subdir: str) -> set:
    """The exact launch lines the toolkit wrote before #467, both bare
    `python3`: the fail-open `sh -c` form, and the earlier direct form
    (4d6b4ba, July 2026). ensure_hook() replaces a hook only when it matches
    one of these, so a course's own customization is never touched."""
    prefix = f"{toolkit_subdir}/" if toolkit_subdir else ""
    path = f'$CLAUDE_PROJECT_DIR/{prefix}lib/tools/grade_guardian.py'
    return {
        f'sh -c \'f="{path}"; [ -f "$f" ] || exit 0; exec python3 "$f"\'',
        f'python3 "${{CLAUDE_PROJECT_DIR}}/{prefix}lib/tools/grade_guardian.py"',
    }


def ensure_hook(settings: dict, toolkit_subdir: str = "canvas-toolbox") -> tuple:
    """Idempotently add the grade_guardian PreToolUse hook to a settings dict.

    `toolkit_subdir` is threaded through to `hook_command()` — see there. Default
    unchanged so every existing nested-layout caller is unaffected; flat-layout
    callers (cb_flatten.py) pass `toolkit_subdir=""`.

    Returns (new_settings, changed). If any PreToolUse hook already references
    grade_guardian, returns the settings unchanged (its path is NOT rewritten —
    an existing hook, however it got there, is left alone). One exception: a
    hook that is exactly one of the toolkit's own pre-#467 bare-`python3` lines is
    upgraded in place, so cb_update reaches existing Windows installs. Never
    mutates the input.
    """
    import copy
    settings = copy.deepcopy(settings) if settings else {}
    pre = settings.setdefault("hooks", {}).setdefault("PreToolUse", [])
    for entry in pre:
        for h in entry.get("hooks", []):
            if h.get("command") in _pre_467_hook_commands(toolkit_subdir):
                h["command"] = hook_command(toolkit_subdir)
                return settings, True
            if "grade_guardian" in (h.get("command") or ""):
                if entry.get("matcher") in _OLD_MATCHERS:
                    entry["matcher"] = HOOK_MATCHER
                    return settings, True
                return settings, False
    pre.append({
        "matcher": HOOK_MATCHER,
        "hooks": [{"type": "command", "command": hook_command(toolkit_subdir)}],
    })
    return settings, True


# What the instructor is asked when the guard's own check errors (#648).
_CHECK_FAILED = ("Something went wrong while I was checking this step, so I'm asking "
                 "instead.\nAllow only if you know what this step does; Deny changes nothing.")


def _emit_allow(reason: str) -> None:
    """Automatic mode (#783): allow this call without the prompt, saying why."""
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "allow",
        "permissionDecisionReason": reason,
    }}))


def _emit_ask(reason: str) -> None:
    """Print the PreToolUse JSON that forces Claude Code to prompt the instructor
    (permissionDecision 'ask'). Exit 0 accompanies it — stdout JSON drives the
    decision; exit 2 would instead hard-block (deny)."""
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "ask",
        "permissionDecisionReason": reason,
    }}))


def main() -> int:
    if "--help" in sys.argv[1:]:
        print("PreToolUse hook (issue #213/#264). Reads a tool call as JSON on stdin; "
              "exits 2 to block a direct Canvas grade write, or emits an 'ask' JSON to "
              "prompt the instructor before AI-drafted grades are sent to Canvas. Not an operator CLI.")
        return 0
    try:
        data = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError, OSError):
        return 0  # fail open — never break the session on bad/empty input
    if not isinstance(data, dict):
        return 0  # not a tool call: nothing to describe (#648 review)
    tool_name, tool_input = data.get("tool_name", ""), data.get("tool_input", {})
    # Only a Bash command may run without the prompt: PowerShell's quoting isn't the shell's.
    may_allow = tool_name == "Bash"
    tool_name, tool_input = as_bash(tool_name, tool_input)
    try:
        reason = evaluate(tool_name, tool_input)
    except Exception:  # noqa: BLE001 — a bug in the check asks, never passes (#648)
        _emit_ask(_CHECK_FAILED)
        return 0
    if reason:
        print(reason, file=sys.stderr)
        return 2
    try:
        refusal = sequence_refusal(tool_name, tool_input, data.get("transcript_path"))
    except Exception:  # noqa: BLE001 — the check must never cost the prompt below (#610)
        refusal = None
    if refusal:
        print(refusal, file=sys.stderr)
        return 2
    try:
        ask = ask_reason(tool_name, tool_input)
    except Exception:  # noqa: BLE001 — a bug in the check asks, never passes (#648)
        ask = _CHECK_FAILED
    if ask:
        allow = None
        if ask != _CHECK_FAILED and may_allow:
            try:
                allow = automatic_allow(tool_name, tool_input, data.get("transcript_path"),
                                        _course_root())
            except Exception:  # noqa: BLE001 — a bug here keeps the prompt (#783)
                allow = None
        if allow:
            _emit_allow(allow)
        else:
            _emit_ask(ask)
        return 0
    try:
        allow = settings_allow(tool_name, tool_input, _course_root()) if may_allow else None
    except Exception:  # noqa: BLE001 — a bug here leaves the usual prompt (#986)
        allow = None
    if allow:
        _emit_allow(allow)
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""
FERPA leak self-check on de-identified outputs.

Part of the canvas-toolbox generic grader skill (v1.0). See:
  - grading_readme.md (faculty-facing pipeline + canonical layout)
  - lib/agents/canvas_grader.md (agent-facing pipeline)
  - lib/agents/knowledge/grader_knowledge.md (FERPA architecture, §1)

WHAT IT DOES
  Reads two sources of name tokens:

  1. .known_names.txt — the roster (populated by grader_fetch.py's roster
     pre-fetch + by deid runs accumulating submitter names). Each entry is
     DECOMPOSED into full name + each individual part ≥3 chars (same as the
     deid scrub since #47), so prose mentions of first-name-only or
     last-name-only also get caught.

  2. The original Canvas-download filename (LEGACY path) — when the filename
     follows the old Canvas pattern `<lastnamefirstname>_<subid>_<attid>_<title>.<ext>`
     (4+ underscore-separated parts), the first field is a real name. Tokens
     ≥4 chars from that field are added to the search set.

     For new-style `grader_fetch.py` filenames (`<prefix>_<userid>.<ext>` —
     exactly 2 underscore-separated parts, second part numeric; or 3 parts
     for multi-attachment `_a`/`_b` suffix), the filename carries NO name —
     the roster from .known_names.txt is the only authority. The prefix
     token extraction is SKIPPED for those files (issue #49 fix — pre-fix,
     a prefix like `p1t1-cohesive` would extract "cohesive" as a token and
     match every submission's body, generating uniform false positives).

  Scrubs are checked with WORD-BOUNDARY MATCHING (same regex as #47's
  name_aware_subn) — so "Sam" doesn't match "Samsung", "Sam" doesn't match
  "samurai", etc. Pre-#49 the check used bare `text.count()` substring
  matching, which would re-introduce false positives after #47.

  Prints ONLY keys + counts to stdout — never a name — so it's safe to run
  in a shared terminal / with an AI watching. A "possible hit" means the
  agent should STOP and the operator should review that file locally
  (the operator knows the keymap; the AI does not).

  This is the gate before any cloud step. If any flag fires, STOP (P-003).
  Exit code 2 on any flagged file; 1 on missing-only; 0 on clean.

USAGE
  # Conventional layout
  uv run python lib/tools/grader_name_leak_check.py --challenge-dir grading/<asg>

  # Explicit (for non-conventional layouts)
  uv run python lib/tools/grader_name_leak_check.py \\
    --map <keymap.json> --deid-dir <submissions_deid/> --names <.known_names.txt>

GENERALIZED FROM: ds460-master/grading/check_name_leak.py
(commits 754c966..91a5113 — round-1 KC1 beta).
"""
from __future__ import annotations

import argparse

try:
    from _env_loader import force_utf8_console
except ImportError:
    def force_utf8_console() -> None:
        pass  # No-op if _env_loader not available
import json
import re
from difflib import SequenceMatcher
import sys
from pathlib import Path

from _challenge_dir_guard import resolve_challenge_dir  # issue #44 FERPA guard

try:
    from __toolbox_version__ import __version__
except ImportError:
    __version__ = "0.0.0+unknown"

# Reuse the helpers from the scrub-source-of-truth — keeps name decomposition
# + word-boundary matching consistent across deid AND leak check (issue #49).
from grader_deidentify_databricks import (  # noqa: E402
    HANDLE_URL_RE,
    USERPATH_RE,
    VERIFIER_RE,
    expand_name_terms,
    name_aware_count,
)

# Common boilerplate tokens that aren't names. Adding course-specific extras
# via --stop is OK (legacy filename-token path only — the roster path is
# already an explicit allowlist).
DEFAULT_STOP = {
    "html", "late", "the", "and", "submission", "ipynb", "copy", "final", "key",
    "challenge", "groupby", "partitionby", "pyspark", "databricks", "personal",
    "docx", "review", "midreview", "performance",
}

# Issue #94 (FERPA) — heuristic pass for greeting-position names that aren't
# in the roster. A leak-check that ONLY tests the same roster used to scrub
# structurally cannot catch the roster's own omissions (dropped students,
# off-roster greeters). This pattern is the safety net.
#
# Pattern duplicated from grader_deidentify_comments.py (deliberate; 2nd-
# consumer rule says don't extract to a shared helper until a 3rd consumer
# appears — e.g., if PDF or jupyter scrubbers ever need the same pattern).
# Keep these two in sync if either changes; documented at the deidentify side.
_GREETING_NAME_RE = re.compile(
    r'(?P<greeting>(?i:Hi|Hey|Hello|Dear|Nice work|Great work|Excellent work|Good work|Good job|Well done|Nicely done))'
    r'(?P<sep>[,:!\s]+)'
    r'(?P<name>[A-Z][a-z]+)\b'
)


def heuristic_greeting_hits(text: str) -> list[str]:
    """Return capitalized tokens that appear in greeting position. Issue #94.

    Used as a roster-independent leak check: if a name survived the scrub
    AND it's not in the roster (so the roster-based pass misses it), the
    greeting heuristic catches it here. Returns the captured names so the
    caller can report which specific tokens triggered the heuristic flag.

    Over-flags capitalized non-name words ("There" after "Hi", "Overall"
    after "Nice work"). That's the trade — better to flag for human review
    than to miss a real name leak."""
    return [m.group("name") for m in _GREETING_NAME_RE.finditer(text or "")]


# #875: other spots a name sits in that the roster pass can't see: a short form or a
# name Canvas doesn't list, or a transcript's own spelling. Each hit is a word where
# names go; it's counted and never printed.
_INTRO_RE = re.compile(r"(?i:\bmy\s+name(?:'s|\s+is)\s+)(?:\[REDACTED\]\s+)*"
                       r"(?P<name>[A-Za-z][A-Za-z'-]+)")
_SELF_RE = re.compile(r"(?i:\b(?:i\s+am|i'm|this\s+is)\s+)(?P<name>[A-Za-z][A-Za-z'-]+)")
_BEFORE_REDACTED_RE = re.compile(r"\b(?P<name>[A-Z][a-z]{2,}) (?=\[REDACTED\])")
_AFTER_REDACTED_RE = re.compile(r"(?<=\[REDACTED\] )(?P<name>[A-Z][a-z]{2,})\b")
_LINE_START_RE = re.compile(r"^[ \t>*#_-]*(?P<name>[A-Z][a-z]{2,})[,:]", re.M)
# Capitalized words that sit next to a removed name without being one.
_NOT_A_NAME = frozenset("""
    the this that these those and but for from with not thanks thank hello dear best
    regards sincerely cheers professor prof brother sister elder president bishop mr
    mrs miss team inc llc student students name email phone date course section week
    module lab project assignment submitted author user users documents desktop
    downloads home here there also just very really
    step note answer question result results output input summary conclusion reflection
    overall however yes first second third finally next then total part
""".split())


def _near(word: str, roster_parts: list[str]) -> bool:
    """A word that is a roster name part, a short form of one (its first 3+ letters),
    or a near-spelling of one (a transcript's)."""
    w = word.lower()
    for orig in roster_parts:
        p = orig.lower()
        if len(p) <= 2:
            # A 2-letter name only as written or in capitals, as the scrub matches it:
            # lowercase it is an ordinary word.
            if word in (orig, orig.upper()):
                return True
            continue
        if w == p or (len(w) >= 3 and len(p) >= 5 and p.startswith(w)):
            return True
        if len(w) >= 4 and len(p) >= 5 and SequenceMatcher(None, w, p).ratio() >= 0.8:
            return True
    return False


def heuristic_name_spot_hits(text: str, roster_parts: list[str]) -> int:
    """How many words sit where names go (#875). A count only: the words are never
    returned.

    - After "my name is" / "my name's": a capitalized word, or any word near a name
      on the known-names list (a transcript may not capitalize it).
    - After "I am" / "I'm" / "this is", next to a removed name ("<first> [REDACTED]",
      "[REDACTED] <surname>"), or opening a line before a comma or colon ("<first>,
      my biggest suggestion"): only a word near a name on the list. An email the
      scrub removed is a [REDACTED] too, and those spots hold ordinary words."""
    text = text or ""

    def near(word: str) -> bool:
        return word.lower() not in _NOT_A_NAME and _near(word, roster_parts)

    hits = sum(1 for m in _INTRO_RE.finditer(text)
               if m.group("name").lower() not in _NOT_A_NAME | {"is"}
               and (m.group("name")[0].isupper() or near(m.group("name"))))
    for pat in (_SELF_RE, _BEFORE_REDACTED_RE, _AFTER_REDACTED_RE, _LINE_START_RE):
        hits += sum(1 for m in pat.finditer(text) if near(m.group("name")))
    return hits


# The home-folder part of a USERPATH_RE match, so what's left starts at the login.
_HOME_PREFIX_RE = re.compile(r"^(?:(?i:[A-Z]:(?:\\+|/)users(?:\\+|/))|(?i:/users/)|/home/)")


def leftover_user_paths(text: str) -> int:
    """Count home-folder paths (C:\\Users\\<login>, /Users/<login>, /home/<login>)
    whose login is still there. Issue #854: a copy de-identified before 2.30.1
    widened USERPATH_RE keeps a Windows login name, and a login name is rarely a
    roster entry, so the roster pass can't see it. A path whose login is already
    [REDACTED] doesn't count; one with [REDACTED] later on the line, or only part
    of the login scrubbed, still does."""
    return sum(1 for m in USERPATH_RE.findall(text or "")
               if not _HOME_PREFIX_RE.sub("", m).startswith("[REDACTED]"))


def is_grader_fetch_naming(filename: str) -> bool:
    """True iff the filename matches grader_fetch.py's `<prefix>_<userid>.<ext>`
    shape — no student name in the filename; the roster is the authority.

    Patterns we recognize as grader_fetch shape:
      - <prefix>_<digits>.<ext>      (2 underscore parts; e.g. p1t1_900003.html)
      - <prefix>_<digits>_<a-z>.<ext> (3 parts, single-letter 3rd for multi-attachment)
      - <prefix>_<digits>_q<N>.<ext> (a quiz answer's file, #883) or
        <prefix>_<digits>_c<attachment id>.<ext> (a file attached to a comment, #902)

    Old Canvas downloads have the shape `<name>_<subid>_<attid>_<title>.<ext>`
    (4+ parts), so they're distinguishable and keep the legacy name-extraction
    path.
    """
    stem = Path(filename).stem
    parts = stem.split("_")
    if len(parts) == 2:
        return parts[1].isdigit()
    if len(parts) == 3:
        # multi-attachment suffix: <prefix>_<userid>_a (or _b, _c, …), or a file in
        # a quiz answer: <prefix>_<userid>_q3 (or _q3a, _q3b, …) (#883)
        return parts[1].isdigit() and (
            (len(parts[2]) == 1 and parts[2].isalpha())
            or re.fullmatch(r"q\d+[a-z]?|c\d+", parts[2]) is not None)
    return False  # 4+ parts → old Canvas naming with a real name field


def filename_tokens(filename: str, stop: set[str]) -> list[str]:
    """Extract name-candidate tokens from the original filename's name field.
    Returns [] for grader_fetch-naming-convention files — the roster is the
    authority there. Only fires on legacy Canvas downloads (4+ parts).

    Old Canvas filename shape: `lastnamefirstname_subid_attid_title.html`.
    """
    if is_grader_fetch_naming(filename):
        return []
    name_field = Path(filename).stem.split("_", 1)[0]
    return [t for t in re.split(r"[^A-Za-z]+", name_field)
            if len(t) >= 4 and t.lower() not in stop]


# The part of an old Canvas download's filename before the first underscore (the
# student's name, run together) is removed whole by each format adapter, except the
# words it leaves alone, by file type; None: that format adapter doesn't remove it.
# test_deid_recheck_858 keeps this in step with the format adapters (#858).
_TEXT_SKIP = frozenset({"html", "txt", "md", "qmd", "late", "new"})
_FIELD_SKIPPED: dict[str, frozenset[str] | None] = {
    ".txt": _TEXT_SKIP, ".md": _TEXT_SKIP, ".qmd": _TEXT_SKIP,
    # an .html download goes to the databricks or the text format adapter
    ".html": _TEXT_SKIP | {"notebook"}, ".htm": _TEXT_SKIP | {"notebook"},
    ".ipynb": frozenset({"ipynb", "notebook", "untitled"}),
    ".pdf": frozenset({"pdf", "report", "submission"}),
    ".xlsx": frozenset({"xlsx", "workbook", "submission"}),
    ".docx": None,
}


def _field_removed(filename: str) -> str | None:
    """The filename part a format adapter removes whole from this download's copy,
    lowercased, or None when none is removed."""
    skip = _FIELD_SKIPPED.get(Path(filename).suffix.lower())
    field = Path(filename).stem.split("_", 1)[0].lower()
    return field if skip is not None and len(field) >= 4 and field not in skip else None


def load_known_names(path: Path) -> list[str]:
    """Read .known_names.txt — one name per line, comments (#) skipped."""
    if not path.exists():
        return []
    return [ln.strip() for ln in path.read_text(encoding="utf-8").splitlines()
            if ln.strip() and not ln.lstrip().startswith("#")]


def build_search_terms(fname: str, known_names: list[str], stop: set[str]) -> list[str]:
    """Combine roster terms (decomposed via expand_name_terms — first/last/full,
    parts ≥3 chars) with legacy filename tokens (only for old Canvas naming).
    Returns a deduplicated, length-sorted list (longest-first, so longer
    overlapping matches are found before shorter ones during counting)."""
    terms: set[str] = set()
    # Primary: roster, decomposed into parts (issue #49)
    terms.update(expand_name_terms(known_names))
    # Secondary: legacy Canvas filename tokens (issue #49 — empty for new naming)
    terms.update(filename_tokens(fname, stop))
    # Drop stopwords (mostly redundant — expand_name_terms already filters by
    # length, and filename_tokens filters by stop; this catches edge cases
    # like a single-letter operator-supplied stop)
    terms = {t for t in terms if t and t.lower() not in stop}
    return sorted(terms, key=len, reverse=True)


def scan(keymap: dict, deid_dir: Path, known_names: list[str], stop: set[str],
         say=print, kinds: dict | None = None) -> dict[str, int]:
    """Check every keyed file; say one line per flagged or missing key (keys and
    counts only, never a name). Returns the counts by kind; `kinds`, when given,
    gets each flagged key's kind (#858 reuses this, saying nothing)."""
    kinds = {} if kinds is None else kinds
    clean = flagged = heuristic_flagged = url_flagged = path_flagged = missing = 0
    for key, fname in sorted(keymap.items()):
        md = deid_dir / f"{key}.md"
        if not md.exists():
            say(f"  {key}: no de-id output")
            missing += 1
            continue
        text = md.read_text(encoding="utf-8", errors="replace")
        terms = build_search_terms(fname, known_names, stop)
        # Word-boundary count per term (issue #49 — replaces text.count() which
        # was bare substring matching and would re-introduce false positives
        # after #47 even before #49's other fixes).
        hits = sum(name_aware_count(text, t) for t in terms)
        # What de-identifying again removes: the roster's terms, and the part of an
        # old Canvas download's filename before the first underscore, whole, where
        # its format adapter removes it. A word split out of that part ("reflection"
        # from "reflection-week2_…") isn't removed, so a hit only on such words is
        # said here but not counted as removable (#858).
        roster, field = set(expand_name_terms(known_names)), _field_removed(fname)
        removable = hits and any(name_aware_count(text, t) for t in terms
                                 if t in roster or t.lower() == field)
        # Issue #94 (FERPA): heuristic safety net — flag capitalized tokens
        # in greeting position regardless of roster membership. Reported
        # separately so the operator can distinguish "roster miss" (add to
        # .known_names.txt + re-run deidentify) from "heuristic miss" (likely
        # scrubber bug OR a name pattern not yet covered).
        heuristic = len(heuristic_greeting_hits(text)) + heuristic_name_spot_hits(
            text, expand_name_terms(known_names))
        if hits:
            say(f"  {key}: {hits} possible name hit(s) — review this file locally")
            flagged += 1
            kinds[key] = ("flagged" if removable
                          else "url" if HANDLE_URL_RE.search(text) or VERIFIER_RE.search(text)
                          else "path" if leftover_user_paths(text)
                          else "filename_word")
        elif heuristic:
            # No counts of the names themselves to stdout; just the
            # number-of-hits + a generic warning. FERPA: don't echo names.
            say(f"  {key}: {heuristic} HEURISTIC hit(s) (a word where a name goes: a "
                f"greeting, \"my name is\", or near a name on the known-names list) — "
                f"review locally; if real name, add to .known_names.txt")
            heuristic_flagged += 1
            # A link de-identifying again would clean still makes the copy one to
            # redo; the heuristic hit is said either way.
            kinds[key] = ("url" if HANDLE_URL_RE.search(text) or VERIFIER_RE.search(text)
                          else "heuristic")
        elif HANDLE_URL_RE.search(text):
            # #396: a GitHub/Gist/Colab URL carries the author's handle, which is
            # often a real name and is not a roster entry, so the roster pass above
            # cannot see it. Count only; never echo the URL.
            say(f"  {key}: {len(HANDLE_URL_RE.findall(text))} GitHub/Gist/Colab URL(s) "
                f"remain (handle may be a real name) — re-run the deidentify tool, "
                f"or review locally")
            url_flagged += 1
            kinds[key] = "url"
        elif VERIFIER_RE.search(text):
            # A link to a student's own Canvas file keeps its access code. Count
            # only; never echo the link or the code.
            say(f"  {key}: {len(VERIFIER_RE.findall(text))} file-link access code(s) "
                f"remain — re-run the deidentify tool, or review locally")
            url_flagged += 1
            kinds[key] = "url"
        elif leftover_user_paths(text):
            # #854: a home-folder path keeps the student's login name. Count only;
            # never echo the path.
            say(f"  {key}: {leftover_user_paths(text)} home-folder path(s) still hold a "
                f"login name — re-run the deidentify tool, or review locally")
            path_flagged += 1
            kinds[key] = "path"
        else:
            clean += 1
    return {"clean": clean, "flagged": flagged, "heuristic": heuristic_flagged,
            "url": url_flagged, "path": path_flagged, "missing": missing}


def flagged_keys(cd: Path) -> tuple[set[str], int]:
    """(keys whose copy holds something de-identifying again removes, copies checked)
    for one grading folder, saying nothing (#858).

    The same check as main(), with the folder's own known-names list. Counted: a
    known-names hit, a profile link, a file link's access code, a login name in a file
    path. Not counted: a
    greeting-position hit, or a hit only on a word from an old Canvas download's
    filename that its format adapter doesn't remove; de-identifying again removes
    neither. A folder with no key map or
    de-id output counts as (set(), 0)."""
    mapfile, deid_dir = cd / ".keymap.json", cd / "submissions_deid"
    if not mapfile.is_file() or not deid_dir.is_dir():
        return set(), 0
    try:
        keymap = json.loads(mapfile.read_text(encoding="utf-8")).get("map", {})
    except (OSError, ValueError, AttributeError):
        return set(), 0
    found: dict[str, str] = {}
    c = scan(keymap, deid_dir, load_known_names(cd / ".known_names.txt"),
             set(DEFAULT_STOP), say=lambda *a, **k: None, kinds=found)
    return ({k for k, kind in found.items() if kind not in ("heuristic", "filename_word")},
            len(keymap) - c["missing"])


def main() -> int:
    force_utf8_console()  # Fix issue #123 — Windows cp1252 console crash

    ap = argparse.ArgumentParser(
        description="FERPA leak self-check on de-id'd outputs. Reads "
                    ".known_names.txt (primary roster, decomposed) + filename "
                    "tokens (legacy Canvas naming only). Word-boundary matching. "
                    "Counts only, no names ever printed.")
    ap.add_argument("--version", action="version", version=f"canvas-toolbox {__version__}")
    ap.add_argument("--challenge-dir", dest="challenge_dir", default=None,
                    help="Convention base path (e.g. grading/kc1). Sets defaults for "
                         "--map / --deid-dir / --names.")
    ap.add_argument("--map", dest="mapfile", default=None,
                    help="Path to .keymap.json (default: <challenge-dir>/.keymap.json)")
    ap.add_argument("--deid-dir", dest="deid_dir", default=None,
                    help="Directory of keyed .md files (default: <challenge-dir>/submissions_deid)")
    ap.add_argument("--names", dest="namesfile", default=None,
                    help="Path to .known_names.txt — the roster (default: "
                         "<challenge-dir>/.known_names.txt). If absent, the leak "
                         "check falls back to filename-only tokens (legacy "
                         "Canvas-download path).")
    ap.add_argument("--stop", action="append", default=[],
                    help="Additional stop tokens for the legacy filename-token "
                         "path (course/format-specific). Has no effect on the "
                         "roster path. May be repeated.")
    args = ap.parse_args()

    if args.challenge_dir:
        cd = resolve_challenge_dir(args.challenge_dir, verb="leak-checking")
        args.mapfile = args.mapfile or str(cd / ".keymap.json")
        args.deid_dir = args.deid_dir or str(cd / "submissions_deid")
        args.namesfile = args.namesfile or str(cd / ".known_names.txt")

    if not args.mapfile or not args.deid_dir:
        print("Missing required arguments. Pass --challenge-dir OR both of --map "
              "and --deid-dir.", file=sys.stderr)
        return 1

    mapfile = Path(args.mapfile)
    deid_dir = Path(args.deid_dir)
    if not mapfile.exists():
        print(f"No key map at {mapfile} — run a grader_deidentify_* tool first.")
        return 1

    keymap = json.loads(mapfile.read_text(encoding="utf-8")).get("map", {})

    # Load roster — primary source of search terms (issue #49)
    known_names: list[str] = []
    if args.namesfile:
        known_names = load_known_names(Path(args.namesfile))

    stop = DEFAULT_STOP | {s.lower() for s in args.stop}

    # Report what we're checking against (counts only — names not printed)
    roster_term_count = len(expand_name_terms(known_names))
    print(f"Checking against {len(known_names)} roster name(s) "
          f"({roster_term_count} decomposed terms after first/last split) "
          f"+ filename tokens for legacy-named files.", file=sys.stderr)

    c = scan(keymap, deid_dir, known_names, stop)
    clean, flagged, heuristic_flagged = c["clean"], c["flagged"], c["heuristic"]
    url_flagged, path_flagged, missing = c["url"], c["path"], c["missing"]

    # Counts only — no names ever to stdout
    print(f"\n{clean} clean, {flagged} roster-flagged, {heuristic_flagged} "
          f"heuristic-flagged, {url_flagged} URL-flagged, {path_flagged} path-flagged, "
          f"{missing} missing (of {len(keymap)} keys).")
    # P-003 stop-on-defect: exit 2 if any flag (roster OR heuristic), 1 if
    # missing-only, 0 if clean. Heuristic hits are also leaks until the
    # operator confirms they're false positives.
    if flagged or heuristic_flagged or url_flagged or path_flagged:
        return 2
    if missing:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

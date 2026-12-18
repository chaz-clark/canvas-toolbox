#!/usr/bin/env python3
"""
grader_deidentify_text.py — FERPA de-identification for plain-text submissions.

Part of the canvas-toolbox generic grader skill (v1.0). See:
  - grading_readme.md (faculty-facing pipeline + canonical layout)
  - lib/agents/canvas_grader.md (agent-facing pipeline)
  - lib/agents/knowledge/grader_knowledge.md §1 (FERPA two-zone architecture)

WHAT IT DOES
  Handles three submission flavors that don't fit the docx / Databricks-HTML
  adapters:

  - **online_text_entry** (Canvas's "type your answer in the box" submission
    type). `grader_fetch.py` writes these to submissions_raw/<prefix>_<userid>.html
    as bare HTML body wrapping. This adapter strips the HTML and extracts the
    text body.

  - **.txt** plain-text submissions (lab reports, code listings, transcripts).
    Decodes with encoding fallback: UTF-8 → CP1252 → Latin-1.

  - **.md** Markdown submissions (technical writeups, reflection journals).
    Decoded as UTF-8; Markdown is preserved as-is (the grader reads it
    rendered as MD anyway).

  Reuses the secret/email/userpath regex from grader_deidentify_databricks
  (single source of truth — pattern improvements land in one place).

FERPA BOUNDARY
  Same contract as the other deid adapters:
  - submissions_raw/ has names; submissions_deid/ does not
  - .keymap.json (key↔filename bridge) is local-only, never read by AI
  - Console prints keys + counts only, NEVER a name to stdout/stderr
  - .known_names.txt drives peer-mention scrub (populated by grader_fetch's
    roster pre-fetch; can be appended manually too)

USAGE
  # Conventional layout (challenge-dir)
  uv run python lib/tools/grader_deidentify_text.py \\
    --challenge-dir grading/<asg> --prefix <PREFIX>

  # Explicit paths (when not using the conventional layout)
  uv run python lib/tools/grader_deidentify_text.py \\
    --in <dir> --out <dir> --map <file> --prefix <PREFIX>

GENERALIZED FROM: the online_text_entry adapter gap surfaced in m119's
pause handoff (2026-06-10) + the UniversalGrader docx (2026-06-11) which
documented the UTF-8 → CP1252 → Latin-1 encoding fallback pattern.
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
import sys
from pathlib import Path
from _challenge_dir_guard import resolve_challenge_dir  # issue #44 FERPA guard

try:
    from __toolbox_version__ import __version__
except ImportError:
    __version__ = "0.0.0+unknown"

# Single source of truth for secret/identity patterns — reuse from the
# Databricks adapter so any pattern improvement lands in one place.
from grader_deidentify_databricks import (  # noqa: E402
    known_names_or_stop,  # the known-names list (or the course's), or stop
    strip_ansi,  # BYU-311 — colour codes hide names from the scrub
    EMAIL_RE,
    USERPATH_RE,
    redact_handle_urls,
    SECRET_PREFIX_RE,
    SECRET_ASSIGN_RE,
    key_for,
    check_stale_prefix_files,
    expand_name_terms,  # issue #47 — decompose roster names into parts
    name_aware_subn,    # issue #47 — word-boundary scrub
)

# File extensions this adapter accepts.
#   .html  — Canvas wraps online_text_entry bodies in HTML (grader_fetch writes them as .html)
#   .qmd   — Quarto markdown (issue #47 follow-up; functionally markdown + YAML frontmatter +
#            code chunks; faculty-friendly path so .qmd doesn't need renaming to .md)
_ACCEPT_EXTS = (".txt", ".md", ".qmd", ".html", ".htm")
_ENCODINGS = ("utf-8", "cp1252", "latin-1")


def read_text_with_fallback(path: Path) -> tuple[str, str]:
    """Decode a file trying UTF-8 → CP1252 → Latin-1. Returns (text, encoding_used).
    Latin-1 always succeeds (every byte is a valid Latin-1 codepoint), so this
    function never raises — but earlier successes are preferred."""
    raw = path.read_bytes()
    for enc in _ENCODINGS:
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            continue
    # Latin-1 above will succeed; we won't reach here. Defensive return.
    return raw.decode("latin-1", errors="replace"), "latin-1"


def strip_html(text: str) -> str:
    """Strip HTML tags from an online_text_entry body. Canvas wraps the
    student's typed answer in basic HTML (<p>, <br>, <em>, <strong>, lists).
    Uses BeautifulSoup for robust handling of malformed markup."""
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(text, "html.parser")
    # Replace <br> with newlines, <p>/<li>/<div> with double newlines, before extracting text
    for br in soup.find_all("br"):
        br.replace_with("\n")
    for block in soup.find_all(["p", "li", "div", "h1", "h2", "h3", "h4", "h5", "h6"]):
        block.insert_after("\n\n")
    return soup.get_text(separator="").strip()


# "Author" in the languages Quarto's title block is most often rendered in.
_AUTHOR_HEADING = re.compile(r"^(authors?|autor\S*|autore\S*|autori|auteur\S*|verfasser\S*)$", re.I)


def redact_authors_html(html: str) -> tuple[str, int, list[str]]:
    """Blank the author in a rendered page, whoever it is, before the tags go: the
    author meta tag, an element whose class names an author (Quarto's
    quarto-title-author-name, pandoc's p.author, R Markdown's h4.author), and what
    follows an "Author" heading in Quarto's title block. Returns the page, how many
    were blanked, and the names blanked, so they're scrubbed everywhere else too."""
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html, "html.parser")
    n, names = 0, []
    for m in soup.find_all("meta", attrs={"name": re.compile(r"^(dc\.)?(author|creator)$", re.I)}):
        content = str(m.get("content") or "").strip()
        if content:
            names.append(content)
        m["content"] = "[REDACTED]"
        n += 1
    blanks = [el for el in soup.find_all(class_=re.compile(r"author", re.I))
              if el.get_text(strip=True)]
    for head in soup.find_all(class_="quarto-title-meta-heading"):
        if _AUTHOR_HEADING.fullmatch(head.get_text(strip=True)):
            nxt = head.find_next_sibling()
            if nxt is not None:
                blanks.append(nxt)
    for el in blanks:
        text = el.get_text(" ", strip=True)
        if el.parent is not None and text != "[REDACTED]":
            names.append(text)
            el.clear()
            el.append("[REDACTED]")
            n += 1
    return (str(soup), n, names) if n else (html, 0, [])


_AUTHOR_KEY = re.compile(r"^(\s*(?:-\s*)?authors?\s*:\s*)(.*)$", re.I)
_ENTRY = re.compile(r"^(\s*(?:-\s*)?(?:([\w-]+)\s*:\s*)?)(.*)$")
_BLOCK = {"|", ">", "|-", ">-", "|+", ">+"}
_NAME_KEYS = {"name", "given", "family", "literal", "first", "last"}


def redact_author_lines(text: str) -> tuple[str, int, list[str]]:
    """Blank the author in YAML front matter (Quarto, R Markdown), whoever it is:
    `author: Name`, an indented `author: |` block, and every value in an `author:`
    list (`- name: …`, `email: …`). Only between the opening `---` and the closing
    `---`/`...`: the student's work after it is never touched. Returns the text, how
    many were blanked, and the names blanked."""
    lines = text.split("\n")
    if not lines or lines[0].strip() != "---":
        return text, 0, []
    end = next((i for i in range(1, len(lines)) if lines[i].strip() in ("---", "...")), None)
    if end is None:
        return text, 0, []
    n, names, under = 0, [], None  # under: the author key's indent, inside its value
    for i in range(1, end):
        ln = lines[i]
        indent = len(ln) - len(ln.lstrip())
        if under is not None and ln.strip():
            if indent < under or (indent == under and not ln.lstrip().startswith("-")):
                under = None
        m = _AUTHOR_KEY.match(ln)
        if under is None and m:
            val = m.group(2).strip()
            if val and val not in _BLOCK:
                names.append(val.strip("\"'"))
                lines[i] = m.group(1) + "[REDACTED]"
                n += 1
            else:
                under = indent
            continue
        if under is not None and ln.strip():
            e = _ENTRY.match(ln)
            val = (e.group(3) if e else "").strip()
            if e and val and val not in _BLOCK:
                key = (e.group(2) or "").lower()
                if key in _NAME_KEYS or not key:
                    names.append(val.strip("\"'"))
                lines[i] = e.group(1) + "[REDACTED]"
                n += 1
    return "\n".join(lines), n, names


def build_scrub_terms(stem: str, body: str, extra_names: list[str]) -> list[str]:
    """Terms to redact: operator-supplied names DECOMPOSED into full + parts
    (issue #47), emails harvested from the body, userpaths, and (when filename
    matches Canvas's name-in-filename pattern) name halves split from the
    lastnamefirstname token. Mirrors the Databricks adapter's logic so
    peer-mention scrubbing is consistent across formats."""
    terms = set(expand_name_terms(extra_names))  # issue #47 — decompose roster names
    terms.update(EMAIL_RE.findall(body))
    terms.update(USERPATH_RE.findall(body))
    # If the file came in via the OLD manual-download workflow, the filename
    # has the lastname+firstname token before the first underscore. The new
    # grader_fetch.py uses <prefix>_<userid>.<ext>, so this only fires for
    # operator-renamed files. We still split halves and check for word-boundary
    # matches in the body — defense in depth.
    name_field = stem.split("_", 1)[0].lower()
    body_l = body.lower()
    if len(name_field) >= 4 and name_field not in {"html", "txt", "md", "qmd", "late", "new"}:
        terms.add(name_field)
        for i in range(3, len(name_field) - 2):
            left, right = name_field[:i], name_field[i:]
            if (re.search(rf"\b{re.escape(left)}\b", body_l)
                    and re.search(rf"\b{re.escape(right)}\b", body_l)):
                terms.add(left)
                terms.add(right)
    return sorted((t for t in terms if t), key=len, reverse=True)


def scrub(text: str, terms: list[str]) -> tuple[str, int]:
    """Apply name-term scrub with word-boundary lookarounds (issue #47) + the
    belt-and-suspenders email/userpath/secret sweep."""
    text = strip_ansi(text)  # BYU-311 — before the name match
    n = 0
    for t in terms:
        # issue #47 — word-boundary lookarounds so 'Sam' doesn't match 'Samsung'
        text, k = name_aware_subn(text, t)
        n += k
    text, k1 = EMAIL_RE.subn("[REDACTED]", text)
    text, k2 = USERPATH_RE.subn("[REDACTED]", text)
    text, kU = redact_handle_urls(text)
    text, k3 = SECRET_PREFIX_RE.subn("[REDACTED-SECRET]", text)
    text, k4 = SECRET_ASSIGN_RE.subn(r"\1=[REDACTED-SECRET]", text)
    return text, n + k1 + k2 + k3 + k4 + kU


def main() -> int:
    force_utf8_console()  # Fix issue #123 — Windows cp1252 console crash

    ap = argparse.ArgumentParser(
        description="FERPA de-identify plain-text / Markdown / online_text_entry "
                    "(HTML-wrapped) submissions. Decodes with UTF-8 → CP1252 → "
                    "Latin-1 fallback; strips HTML tags from online_text_entry "
                    "bodies; runs the standard secret/email/name scrub.")
    ap.add_argument("--version", action="version", version=f"canvas-toolbox {__version__}")
    ap.add_argument("--challenge-dir", dest="challenge_dir", default=None,
                    help="Convention base path (e.g. grading/p2t1_ai_log).")
    ap.add_argument("--in", dest="indir", default=None,
                    help="Raw submissions directory (default: <challenge-dir>/submissions_raw)")
    ap.add_argument("--out", dest="outdir", default=None,
                    help="Output directory for keyed .md files (default: <challenge-dir>/submissions_deid)")
    ap.add_argument("--map", dest="mapfile", default=None,
                    help="Path to .keymap.json (default: <challenge-dir>/.keymap.json)")
    ap.add_argument("--names", dest="namesfile", default=None,
                    help="Optional gitignored file of known student names to scrub, one per line "
                         "(default: <challenge-dir>/.known_names.txt)")
    ap.add_argument("--prefix", default=None,
                    help="Key prefix (e.g. P2T1_AI_LOG). Default: uppercased basename of --challenge-dir.")
    ap.add_argument("--cleanup-legacy", action="store_true",
                    help="Issue #54 sub-D: when stale `<OTHER-PREFIX>-HASH.md` files from a prior run "
                         "live in the output dir, remove them instead of refusing to run.")
    args = ap.parse_args()

    if args.challenge_dir:
        cd = resolve_challenge_dir(args.challenge_dir, verb="deidentifying (text) to")
        args.indir = args.indir or str(cd / "submissions_raw")
        args.outdir = args.outdir or str(cd / "submissions_deid")
        args.mapfile = args.mapfile or str(cd / ".keymap.json")
        args.namesfile = args.namesfile or str(cd / ".known_names.txt")
        args.prefix = args.prefix or cd.name.upper().replace("_", "-")

    missing = [a for a in ("indir", "outdir", "mapfile", "prefix") if not getattr(args, a)]
    if missing:
        print(f"Missing required arguments: {missing}. Pass --challenge-dir OR all of "
              f"--in/--out/--map/--prefix.", file=sys.stderr)
        return 1

    indir = Path(args.indir)
    outdir = Path(args.outdir)
    mapfile = Path(args.mapfile)
    # The known-names list first: a stop changes nothing, not even the output folder.
    nf = Path(args.namesfile) if args.namesfile else None
    extra_names = known_names_or_stop(nf, Path(args.indir))
    outdir.mkdir(parents=True, exist_ok=True)

    # Issue #54 sub-D: refuse to write a second prefix family into this dir.
    check_stale_prefix_files(outdir, args.prefix, cleanup=args.cleanup_legacy)


    files = sorted(p for p in indir.iterdir()
                   if p.is_file() and p.suffix.lower() in _ACCEPT_EXTS)
    if not files:
        print(f"No {'/'.join(_ACCEPT_EXTS)} files in {indir}/ — nothing to do.",
              file=sys.stderr)
        return 1

    keymap: dict[str, str] = {}
    if mapfile.exists():
        try:
            keymap = json.loads(mapfile.read_text(encoding="utf-8")).get("map", {})
        except Exception:
            pass  # corrupt map — overwrite

    ok = fail = 0
    for f in files:
        key = key_for(f.name, args.prefix)
        try:
            raw_text, enc = read_text_with_fallback(f)
            # For HTML extensions, strip tags. For .txt / .md, treat as-is.
            n_author, authors = 0, list[str]()
            if f.suffix.lower() in (".html", ".htm"):
                raw_text, n_author, authors = redact_authors_html(raw_text)
                body = strip_html(raw_text)
            else:
                body = raw_text
            body, k, more = redact_author_lines(body)  # the author, on the list or not
            n_author, authors = n_author + k, authors + more
            if not body.strip():
                print(f"  {key}: SKIP — empty body after extraction")
                fail += 1
                continue
            terms = build_scrub_terms(f.stem, body, extra_names + authors)
            scrubbed, redactions = scrub(body, terms)
            redactions += n_author
            out = outdir / f"{key}.md"
            header = f"# Submission {key}\n\n_Source format: {f.suffix.lower()} (decoded as {enc})_\n\n"
            out.write_text(header + scrubbed + "\n", encoding="utf-8")
            keymap[key] = f.name
            ok += 1
            # FERPA: print key + counts ONLY — never the name/email/filename body
            print(f"  {key}: {len(body)} chars, {redactions} redactions -> {out.name}")
        except Exception as e:
            # FERPA: never let a traceback print the filename — report by key only
            print(f"  {key}: SKIP — error ({type(e).__name__})")
            fail += 1

    mapfile.write_text(json.dumps(
        {"_warning": "FERPA — do NOT commit, do NOT let an AI read this. "
                     "Local re-identification only.",
         "map": keymap}, indent=2), encoding="utf-8")
    print(f"\n{ok} de-identified, {fail} skipped. "
          f"Map ({len(keymap)} keys) -> {mapfile} (gitignored, never read by AI).")
    return 0 if fail == 0 else 2


if __name__ == "__main__":
    sys.exit(main())

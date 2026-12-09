#!/usr/bin/env python3
"""
N-grader consensus: majority score + spread + auto-flag for NEEDS-REVIEW.

Part of the canvas-toolbox generic grader skill (v0.1). See:
  - lib/agents/canvas_grader.md (operator-facing pipeline guide)
  - lib/agents/knowledge/grader_knowledge.md §4 (consensus + confidence-driven review queue)

WHAT IT DOES
  Each grader pass writes a CSV of `key,score,one_line_reason` to
  <challenge-dir>/feedback/_grader*.csv (one per pass). This reads them and per
  submission computes scores, consensus, spread (max-min), and flags
  NEEDS-REVIEW when spread ≥ threshold.

  CONSENSUS = MAJORITY: the score ≥2 of N graders agree on wins. If all differ,
  fall back to the median.

  OWNS THE FULL AGGREGATION (single-sourced as of 2026-06-10):
    - _consensus.csv     per-grader scores + consensus + spread + needs_review, plus
                         conflict_needs_review + conflict_reason (#192: tier audited
                         against the NLP evidence priors from _signals.json; never
                         auto-moves a score)
    - _summary.csv       key,score,one_line_reason (new — what reidentify reads)
    - <KEY>.md           copy of the consensus-pass's per-student file (new —
                         what push reads). Source: _pass<winner>/<KEY>.md.
    - _all_comments.md   (new — ds460 lesson, parked then promoted 2026-06-10) the
                         compiled review document: every winner file's
                         "## Comment to student" block, prefixed with
                         `## <KEY>  ·  <score>[/<max>]`. Instructor edits the
                         phrasing in ONE place, then a sync-back tool (parked)
                         propagates the edits to per-student files before push.

  Previously the orchestrator (grader_grade.py) had a parallel `_aggregate_summary`
  implementation. As of 2026-06-10 that's removed and consensus owns the aggregation.

  RUBRIC MARKS (#666): on an assignment that grades from its rubric in Canvas, each
  pass also writes feedback/_pass<N>/_marks.csv (key,criterion,rating,points). This
  combines them per criterion into feedback/_marks.csv (the rating most passes chose,
  else the middle one by points; flagged when more than one rating apart), makes
  each total the sum of the marks, and puts one line per criterion under each
  heading of _all_comments.md. A mark changed in review is never overwritten: a
  later run stops unless --rebuild-marks. After changing a mark, --refresh-marks
  updates _all_comments.md (and nothing else) from feedback/_marks.csv.

  DEFAULT EXPECTS 3 GRADERS. The bulk-mode design is N=3 (the cheapest configuration
  that gives majority rule). The tool REFUSES to run if fewer than --expected
  grader CSVs are present, so a partial pass doesn't silently compute consensus
  over too few graders. Override --expected for calibration (N=1) or rigor (N=5+).

WHY 3
  Holistic scoring varies between graders. Three-grader consensus is the cheapest
  configuration that gives majority rule (two can't break ties; five+ hits
  diminishing returns at 3× token cost). The spread is itself a signal — high-spread
  cases are precisely the borderlines a human should see.

USAGE
  # Default bulk mode (expects exactly 3 grader CSVs, flag threshold 0.5)
  uv run python lib/tools/grader_consensus.py --challenge-dir grading/kc1

  # Single-grader calibration cohort (no consensus, no spread; just summary)
  uv run python lib/tools/grader_consensus.py --challenge-dir grading/kc1 --expected 1

  # Higher-rigor 5-grader pool
  uv run python lib/tools/grader_consensus.py --challenge-dir grading/kc1 --expected 5

  # Tune the spread threshold for a different scale
  uv run python lib/tools/grader_consensus.py --challenge-dir grading/kc1 --flag 1.0

GENERALIZED FROM: ds460-master/grading/consensus.py
(commits 754c966..91a5113 — round-1 KC1 beta).
"""
from __future__ import annotations

import argparse

try:
    from _env_loader import force_utf8_console
except ImportError:
    def force_utf8_console() -> None:
        pass  # No-op if _env_loader not available
import csv
import json
import shutil
import statistics
import sys
from collections import Counter
from collections.abc import Mapping
from pathlib import Path
from _challenge_dir_guard import resolve_challenge_dir  # issue #44 FERPA guard
import _rubric_marks as rmarks  # rubric marks per criterion (#666)
from _comment_block import comment_block, heading_in_code_note, headings_in_code, unclosed_fence, unclosed_note  # one reader for review and update (#681)
from _rubric_match import rubric_ratings  # noqa: E402

try:
    from __toolbox_version__ import __version__
except ImportError:
    __version__ = "0.0.0+unknown"


# Issue #101: calibration anchor detection. Consensus measures inter-grader
# CONSISTENCY, not rubric CORRECTNESS. A systematic rubric error produces
# confident, unanimous, wrong results — the most dangerous false-positive on
# an uncalibrated cohort. The presence of a ground-truth anchor (TA grades or
# an explicit groundtruth file) is what gives consensus its correctness
# semantics; without it, low spread only confirms the (unvalidated) rubric
# was applied consistently.
_CALIBRATION_ANCHOR_PATTERNS: tuple[str, ...] = (
    "ta_grades*.json",
    "ta_grades*.csv",
    "_groundtruth.json",
    "_groundtruth.csv",
)


def detect_calibration_anchor(
    challenge_dir: Path | None, feedback_dir: Path
) -> tuple[bool, str]:
    """Issue #101: detect whether a ground-truth calibration anchor exists.

    Returns (is_calibrated, evidence_str). Looks in BOTH challenge_dir and
    feedback_dir (anchor files commonly live at the challenge-dir top level
    next to the rubric + answer key, but some workflows drop them in
    feedback/ next to the grader CSVs).

    Patterns scanned:
      - ta_grades*.json / ta_grades*.csv  — TA-graded reference set
      - _groundtruth.json / _groundtruth.csv  — explicit ground-truth scores

    Returns False if none found — the operator should produce a ground-truth
    set OR pass --uncalibrated to acknowledge the cohort is being graded
    against a rubric that has not been validated against any anchor.
    """
    candidates: list[Path] = []
    search_dirs = [d for d in (challenge_dir, feedback_dir) if d is not None]
    for d in search_dirs:
        if not d.is_dir():
            continue
        for pattern in _CALIBRATION_ANCHOR_PATTERNS:
            candidates.extend(d.glob(pattern))
    if candidates:
        names = ", ".join(c.name for c in candidates[:3])
        more = f" (+{len(candidates) - 3} more)" if len(candidates) > 3 else ""
        return True, f"calibration anchor(s) found: {names}{more}"
    return False, (
        "no ta_grades*.{json,csv} or _groundtruth.{json,csv} found in "
        "the challenge dir or feedback dir"
    )


def load(path: Path) -> dict[str, float]:
    """Read a single grader's CSV. Expects columns `key,score`. Ignores rows with bad score."""
    out: dict[str, float] = {}
    with path.open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            try:
                out[row["key"]] = float(row["score"])
            except (KeyError, ValueError):
                pass
    return out


def load_with_reasons(path: Path) -> dict[str, dict]:
    """Read a grader's CSV preserving the `one_line_reason` column for `_summary.csv`.

    Tolerant of older CSVs that only have `key,score` (no reason) — returns
    {key: {score, one_line_reason}} with empty reason in that case.
    """
    out: dict[str, dict] = {}
    with path.open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            try:
                out[row["key"]] = {
                    "score": float(row["score"]),
                    "one_line_reason": row.get("one_line_reason", ""),
                }
            except (KeyError, ValueError):
                pass
    return out


def pass_number_for(grader_csv_path: Path) -> int | None:
    """Extract the pass number N from a `_grader<n>.csv` filename. Returns None
    if the file isn't structured that way."""
    stem = grader_csv_path.stem  # e.g. '_grader1'
    if not stem.startswith("_grader"):
        return None
    try:
        return int(stem[len("_grader"):])
    except ValueError:
        return None


def write_summary(out_path: Path, rows: list[dict]) -> None:
    """Write _summary.csv with the schema reidentify reads: key,score,one_line_reason."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["key", "score", "one_line_reason"])
        w.writeheader()
        w.writerows(rows)


# --- Deterministic audit: consensus tier vs evidence priors (issue #192 Sprint 3) ---
# The consensus is LLM judgment; this audits it against the NLP evidence and routes
# CONFLICTS to a human (HG-4). It NEVER moves a score. Two directions:
#   - top-band tier but the evidence is thin (too generous)
#   - bottom-band tier but every criterion has supporting evidence (possible undergrade;
#     the HG-6 direction — a wrong/narrow NLP scope must never silently cost points)

def _criterion_is_weak(crit: dict) -> bool:
    """A checkable (non-judgment) criterion whose every numeric evidence signal is 0
    (term-bank 0 hits, 0 citations, `0/N` coverage). Judgment rows never count."""
    if crit.get("checkability") == "judgment":
        return False
    has_signal = False
    all_zero = True
    for e in crit.get("evidence", []):
        v = e.get("value")
        if isinstance(v, bool):
            continue  # has_references_section etc. — presence, not a strength count
        if isinstance(v, (int, float)):
            has_signal = True
            if v != 0:
                all_zero = False
        elif isinstance(v, str) and "/" in v:  # coverage "k/N"
            has_signal = True
            if v.split("/")[0].strip() not in ("0", ""):
                all_zero = False
    return has_signal and all_zero


def conflict_check(consensus: float, lo: float, hi: float,
                   submission_evidence: dict, weak_floor: int = 2) -> tuple:
    """Return (conflict_needs_review, reason) for one submission. Never moves a score.

    `lo`/`hi` are the cohort's consensus score range (band anchors). Fires only when
    the tier and the evidence disagree at the extremes.
    """
    if not submission_evidence or hi <= lo:
        return False, ""
    crits = submission_evidence.get("criteria", [])
    checkable = [c for c in crits if c.get("checkability") != "judgment"]
    if not checkable:
        return False, ""
    weak = sum(1 for c in checkable if _criterion_is_weak(c))
    band = hi - lo
    top = consensus >= hi - 0.25 * band
    bottom = consensus <= lo + 0.25 * band
    if top and weak >= weak_floor:
        return True, (f"top-band tier ({consensus}) but {weak}/{len(checkable)} checkable "
                      "criteria show NO supporting evidence — verify against the text")
    if bottom and weak == 0:
        return True, (f"bottom-band tier ({consensus}) yet every checkable criterion shows "
                      "supporting evidence — possible undergrade (HG-6); verify against the text")
    return False, ""


def copy_winner_per_student(
    fb: Path, key: str, winner_pass: int,
) -> bool:
    """Copy feedback/_pass<winner>/<KEY>.md to feedback/<KEY>.md (what push reads)."""
    src = fb / f"_pass{winner_pass}" / f"{key}.md"
    dst = fb / f"{key}.md"
    if not src.exists():
        return False
    shutil.copyfile(src, dst)
    return True


def _extract_comment(per_student_md: str) -> str:
    """Extract the '## Comment to student' section body from a per-student file.
    Returns the body (without the heading), trimmed; '' if not found. The same
    reader grader_push uses for what's sent (#681): see _comment_block."""
    return comment_block(per_student_md)


def compile_all_comments(
    fb: Path,
    score_by_key: Mapping[str, object],
    score_max: str | None,
    prefix: str | None,
    marks_rows: list[dict] | None = None,
) -> tuple[int, int]:
    """Compile feedback/_all_comments.md from each winner file's
    '## Comment to student' block. Returns (compiled_count, missing_count).

    The output mirrors the ds460 KC1 round-1 shape (the artifact instructors
    actually edit before push):
        # <prefix> — all student comments (edit phrasing here)

        `Overall:` uses the rubric's named tiers. Coaching Tips: one idea per
        paragraph. Edit here; the sync-back step propagates to per-student files.

        ## <KEY>  ·  <score>[/<max>]

        <comment body>

        ## <KEY>  ·  <score>[/<max>]

        ...
    """
    items: list[tuple[str, str, str]] = []  # (key, score_label, comment_body)
    missing = 0
    for key in sorted(score_by_key):
        ws = fb / f"{key}.md"
        if not ws.exists():
            missing += 1
            continue
        try:
            body = _extract_comment(ws.read_text(encoding="utf-8", errors="replace"))
        except Exception:
            missing += 1
            continue
        if not body:
            # Per-student file exists but has no Comment-to-student section
            # (e.g., grade-only output). Skip rather than emit an empty block.
            # #727: or its code block is never closed; say so, by key.
            swallowed = unclosed_fence(ws.read_text(encoding="utf-8", errors="replace"))
            if swallowed:
                print(f"  {key}: left out of the review: {unclosed_note(swallowed)}")
            missing += 1
            continue
        in_code = headings_in_code(ws.read_text(encoding="utf-8", errors="replace"))
        if in_code:   # #745: sent as written; the reviewer should look
            print(f"  {key}: {heading_in_code_note(in_code)}")
        sc = score_by_key[key]
        label = f"{sc}/{score_max}" if score_max else str(sc)
        # #666: the rubric marks, one line per criterion, under the heading.
        lines = rmarks.review_lines([r for r in marks_rows or [] if r["key"] == key])
        if lines:
            body = "\n".join(lines) + "\n\n" + body
        items.append((key, label, body))

    if not items:
        return 0, missing

    title = f"# {prefix.upper() if prefix else 'Cohort'} — all student comments (edit phrasing here)"
    header = (
        title + "\n\n"
        "`Overall:` uses the rubric's named tiers. Coaching Tips: one idea "
        "per paragraph. Edit phrasing here; the sync-back step propagates "
        "edits to per-student files before grades are sent to Canvas.\n"
    )
    body_blocks = "\n\n".join(
        f"## {k}  ·  {label}\n\n{body}" for k, label, body in items
    )
    out_path = fb / "_all_comments.md"
    out_path.write_text(header + "\n" + body_blocks + "\n", encoding="utf-8")
    return len(items), missing


def combine_pass_marks(fb: Path, challenge: Path, pass_numbers: list[int],
                       keys: list[str]) -> tuple[list[dict] | None, list[str]]:
    """#666: combine each grading pass's rubric marks (feedback/_pass<N>/_marks.csv).
    Returns (combined rows, problems); (None, []) when no pass has marks. Every pass
    must have marks for every student it graded, checked against RUBRIC.md."""
    files = {pn: fb / f"_pass{pn}" / rmarks.MARKS_FILE for pn in pass_numbers}
    have = [pn for pn, f in files.items() if f.is_file()]
    if not have:
        return None, []
    if len(have) < len(files):
        lacking = [f"_pass{pn}" for pn in pass_numbers if pn not in have]
        return None, [f"{', '.join(lacking)} has no {rmarks.MARKS_FILE}, but other passes do"]
    rubric = rubric_ratings(challenge / "RUBRIC.md")
    if not rubric:
        return None, [f"the passes have rubric marks, but {challenge / 'RUBRIC.md'} has no "
                      "criteria with ratings to check them against"]
    per_pass, problems = {}, []
    for pn in pass_numbers:
        marks, found = rmarks.read_marks(files[pn], rubric)
        problems += found
        problems += [f"_pass{pn}/{rmarks.MARKS_FILE}: no marks for {k}" for k in keys if k not in marks]
        per_pass[pn] = marks
    if problems:
        return None, problems
    rows = rmarks.combine(per_pass, rubric)
    return [r for r in rows if r["key"] in set(keys)], []


def apply_marks(fb: Path, challenge: Path, pass_numbers: list[int], keys: list[str],
                score_by_key: dict[str, float], rebuild: bool = False
                ) -> tuple[list[dict] | None, int]:
    """Combine marks, write feedback/_marks.csv and replace each total with the sum
    of the student's marks (in score_by_key). Returns (rows or None, exit code)."""
    rows, problems = combine_pass_marks(fb, challenge, pass_numbers, keys)
    existing = fb / rmarks.MARKS_FILE
    newest_pass = max((f.stat().st_mtime for f in fb.glob(f"_pass*/{rmarks.MARKS_FILE}")),
                      default=0.0)
    # Passes run again since the last consensus: their marks replace the old ones.
    if (rows is not None and not problems and existing.is_file() and not rebuild
            and existing.stat().st_mtime >= newest_pass):
        with existing.open(encoding="utf-8", newline="") as f:
            before = [{k: r.get(k, "") for k in rmarks.COMBINED_COLUMNS} for r in csv.DictReader(f)]
        if before != rows:
            print(f"\n⛔ {existing} was changed after consensus (a mark changed in review), "
                  "so nothing was written: running consensus again would replace those "
                  "changes with the passes' marks. To show the changed marks in "
                  "_all_comments.md, run with --refresh-marks. To discard the changes and "
                  "start again from the passes, run with --rebuild-marks.", file=sys.stderr)
            return None, 1
    if problems:
        print("\n⛔ The rubric marks can't be combined, so nothing was written:", file=sys.stderr)
        for p in problems:
            print(f"   - {p}", file=sys.stderr)
        print("   Fix the grading pass's marks (one row per student per criterion of RUBRIC.md, "
              "with a rating RUBRIC.md lists and its points), then run this again.",
              file=sys.stderr)
        return None, 1
    if rows is None:
        meta = challenge / ".assignment_meta.json"
        try:
            m = json.loads(meta.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            m = {}
        # Only when RUBRIC.md is the assignment's Canvas rubric (another output's isn't).
        assignment = {"use_rubric_for_grading": m.get("use_rubric_for_grading"),
                      "rubric": [{"description": d} for d in m.get("rubric_criteria") or []]}
        if rmarks.marks_required(challenge / "RUBRIC.md", assignment):
            print("\n⚠ This assignment grades from its rubric in Canvas, and no grading pass "
                  f"wrote rubric marks (_pass<N>/{rmarks.MARKS_FILE}). Grades can't go into "
                  "Canvas without them: run the passes again, picking a rating per criterion.")
        return None, 0
    sums = rmarks.totals(rows)
    changed = [k for k in sums if float(score_by_key.get(k, sums[k])) != sums[k]]
    for k, total in sums.items():
        score_by_key[k] = total
    rmarks.write_marks(fb / rmarks.MARKS_FILE, rows)
    flagged = [r for r in rows if r["flagged"]]
    print(f"-> {fb / rmarks.MARKS_FILE}  (rubric marks: {len(sums)} student(s) × "
          f"{len(rows) // max(len(sums), 1)} criteria; each total is the sum of the marks"
          + (f"; {len(changed)} differ from the totals the passes gave)" if changed else ")"))
    if flagged:
        print(f"   ⚑ {len(flagged)} criterion mark(s) where the passes were more than one "
              "rating apart — review these first:")
        for r in flagged:
            print(f"     {r['key']}: {r['criterion']} -> {r['rating']} ({r['passes']})")
    return rows, 0


def refresh_marks(fb: Path, challenge: Path, score_max: str | None, prefix: str | None) -> int:
    """--refresh-marks (#666): after a mark changed in feedback/_marks.csv, rebuild
    _all_comments.md from it (each total the marks' sum, one line per criterion) and
    the feedback files' comments. Changes nothing else."""
    marks_path = fb / rmarks.MARKS_FILE
    rubric = rubric_ratings(challenge / "RUBRIC.md")
    if not marks_path.is_file() or not rubric:
        print(f"Nothing to refresh: {marks_path} or RUBRIC.md's ratings aren't there.",
              file=sys.stderr)
        return 1
    marks, problems = rmarks.read_marks(marks_path, rubric)
    if problems:
        print("\n⛔ feedback/_marks.csv doesn't fit RUBRIC.md, so nothing was changed:",
              file=sys.stderr)
        for p in problems:
            print(f"   - {p}", file=sys.stderr)
        return 1
    with marks_path.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    score_by_key = rmarks.totals(rows)
    compiled, _ = compile_all_comments(fb, score_by_key, score_max, prefix, rows)
    print(f"-> {fb}/_all_comments.md  ({compiled} student(s) with their marks and totals from "
          f"{marks_path.name}; nothing else changed)")
    return 0


def main() -> int:
    force_utf8_console()  # Fix issue #123 — Windows cp1252 console crash

    ap = argparse.ArgumentParser(description="N-grader consensus (majority + spread + NEEDS-REVIEW queue).")
    ap.add_argument("--version", action="version", version=f"canvas-toolbox {__version__}")
    ap.add_argument("--challenge-dir", dest="challenge_dir", default=None,
                    help="Convention base path (e.g. grading/kc1). Sets defaults for --feedback-dir / --out.")
    ap.add_argument("--feedback-dir", dest="feedback_dir", default=None,
                    help="Directory containing _grader*.csv (default: <challenge-dir>/feedback)")
    ap.add_argument("--out", dest="outfile", default=None,
                    help="Path to write consensus CSV (default: <feedback-dir>/_consensus.csv)")
    ap.add_argument("--flag", type=float, default=0.5,
                    help="Spread (max-min) at/above which to flag NEEDS-REVIEW. Default 0.5 (tune per scale).")
    ap.add_argument("--expected", type=int, default=3,
                    help="Required grader count. Default 3 (bulk-mode design). The tool refuses if "
                         "fewer than this many _grader*.csv files are present, so a partial pass "
                         "doesn't silently compute consensus over too few graders. Use --expected 1 "
                         "for single-grader calibration; --expected 5 for a higher-rigor pool.")
    ap.add_argument("--score-max", default=None,
                    help="Optional max-score label (e.g. '4') for the _all_comments.md headers. "
                         "Renders '<KEY>  ·  <score>/<max>'. Omit for '<KEY>  ·  <score>'.")
    ap.add_argument("--uncalibrated", action="store_true",
                    help="Issue #101: acknowledge that this cohort has no ground-truth "
                         "calibration anchor (no ta_grades*.json or _groundtruth.json). "
                         "Without this flag, the tool prints a prominent UNCALIBRATED-COHORT "
                         "warning explaining that unanimous agreement reflects rubric "
                         "CONSISTENCY, not CORRECTNESS. With this flag, the warning becomes "
                         "a softer one-line acknowledgment. Pass when you know the cohort "
                         "is uncalibrated by design (e.g. a fresh assignment with no prior "
                         "TA grades to anchor against).")
    ap.add_argument("--rebuild-marks", action="store_true",
                    help="#666: rebuild feedback/_marks.csv from the passes even though a mark "
                         "was changed in it since the last run (discards those changes).")
    ap.add_argument("--refresh-marks", action="store_true",
                    help="#666: after a mark changed in feedback/_marks.csv, update "
                         "_all_comments.md from it; changes nothing else.")
    args = ap.parse_args()

    if args.challenge_dir:
        cd = resolve_challenge_dir(args.challenge_dir, verb="computing consensus in")
        args.feedback_dir = args.feedback_dir or str(cd / "feedback")

    if not args.feedback_dir:
        print("Missing required arguments. Pass --challenge-dir OR --feedback-dir.", file=sys.stderr)
        return 1

    fb = Path(args.feedback_dir)
    if args.refresh_marks:
        return refresh_marks(fb, Path(args.challenge_dir) if args.challenge_dir else fb.parent,
                             args.score_max,
                             Path(args.challenge_dir).name if args.challenge_dir else None)
    gfiles = sorted(fb.glob("_grader*.csv"))
    if args.expected < 1:
        print(f"--expected must be >= 1; got {args.expected}.", file=sys.stderr)
        return 1
    if len(gfiles) < args.expected:
        # The 3-grader bulk-mode default is the design (grader_knowledge §4).
        # Refuse a partial pass; the operator must either complete the missing pass(es)
        # or explicitly lower --expected (e.g. calibration with N=1).
        print(f"Expected {args.expected} grader file(s) (_grader*.csv) in {fb}; "
              f"found {len(gfiles)}.", file=sys.stderr)
        if args.expected == 3:
            print("Default is 3 (the round-1 bulk-mode design). Either run the missing pass(es), "
                  "or re-run with --expected 1 for a calibration cohort / --expected 2 for a "
                  "two-grader cohort.", file=sys.stderr)
        return 1
    # Sanity: if the operator supplied MORE CSVs than expected, that's also a smell —
    # they may have an old run mixed in. Warn but don't refuse; they may have intentionally
    # accumulated more passes than the default and want all included.
    if len(gfiles) > args.expected:
        print(f"NOTE: found {len(gfiles)} grader files but --expected is {args.expected}; "
              f"using all {len(gfiles)}. Delete stale _grader*.csv files if this is unintended.",
              file=sys.stderr)

    # Load all grader CSVs with reasons (for _summary.csv) keyed by pass number
    per_pass: dict[int, dict[str, dict]] = {}
    for gf in gfiles:
        pn = pass_number_for(gf)
        if pn is None:
            print(f"NOTE: {gf.name} doesn't match _grader<N>.csv naming; skipping.",
                  file=sys.stderr)
            continue
        per_pass[pn] = load_with_reasons(gf)

    # Derive prefix for _all_comments.md heading from challenge-dir basename when present
    cd_prefix = (Path(args.challenge_dir).name if args.challenge_dir else None)

    if args.expected == 1:
        # Single-grader calibration mode — no majority to compute. Still write
        # _summary.csv (copied from the single grader) + copy _pass1/<KEY>.md →
        # <KEY>.md so downstream reidentify + push have the artifacts they expect.
        pn = next(iter(per_pass))  # the only one
        only = per_pass[pn]
        challenge_dir = Path(args.challenge_dir) if args.challenge_dir else fb.parent
        score_by_key = {k: only[k]["score"] for k in sorted(only)}
        marks_rows, rc = apply_marks(fb, challenge_dir, [pn], sorted(only), score_by_key,
                                     args.rebuild_marks)
        if rc:
            return rc
        summary_rows: list[dict] = [{"key": k, "score": score_by_key[k],
                         "one_line_reason": only[k]["one_line_reason"]}
                        for k in sorted(only)]
        summary_path = fb / "_summary.csv"
        write_summary(summary_path, summary_rows)
        copied = sum(1 for k in only if copy_winner_per_student(fb, k, pn))
        missing = len(only) - copied
        # Compile _all_comments.md from winner per-student files (grade-only outputs
        # without per-student .md skip cleanly because compile_all_comments returns 0)
        compiled, ac_missing = compile_all_comments(fb, score_by_key, args.score_max, cd_prefix,
                                                    marks_rows)
        print(f"Single-grader calibration mode (--expected 1): no consensus to compute.")
        print(f"  -> {summary_path}  ({len(summary_rows)} rows, copy of _grader{pn}.csv)")
        if missing == len(only) and copied == 0:
            print(f"  -> {fb}/<KEY>.md   (no per-student files to copy — "
                  f"grade-only output expected)")
        else:
            print(f"  -> {fb}/<KEY>.md   ({copied} per-student files copied from _pass{pn}/"
                  + (f"; ⚠ {missing} missing source — partial)" if missing > 0 else ")"))
        if compiled:
            print(f"  -> {fb}/_all_comments.md  ({compiled} comment block(s) compiled "
                  f"for instructor review/edit)")
        return 0

    # Issue #101: calibration-anchor check on multi-pass runs. Consensus
    # measures inter-grader CONSISTENCY, not rubric CORRECTNESS. A
    # SYSTEMATIC rubric error produces confident, unanimous, wrong results
    # — the most dangerous false-positive when no ground-truth anchor
    # exists. Warn loudly so the human-in-the-middle review re-anchors on
    # the rubric premise, not on the (misleading) spread stats.
    challenge_path = (Path(args.challenge_dir) if args.challenge_dir else None)
    is_calibrated, anchor_evidence = detect_calibration_anchor(challenge_path, fb)
    if is_calibrated:
        print(f"\n✓ Calibration: {anchor_evidence}.")
        print("  (Consensus stats below reflect agreement against an anchored rubric.)\n")
        uncalibrated_run = False
    elif args.uncalibrated:
        print(f"\n⚠️  --uncalibrated: acknowledged. {anchor_evidence}.")
        print("   Unanimity below does NOT confirm rubric correctness. Re-validate")
        print("   the rubric's REQUIRED vs OPTIONAL against the student-facing task")
        print("   page (issue #102) before approving the grades for Canvas.\n")
        uncalibrated_run = True
    else:
        print()
        print("=" * 78)
        print("⚠️  UNCALIBRATED COHORT — no calibration anchor detected.")
        print("=" * 78)
        print(f"  {anchor_evidence}.")
        print()
        print("  Consensus measures inter-grader CONSISTENCY, not rubric CORRECTNESS.")
        print("  A SHARED rubric error yields confident, unanimous, wrong results —")
        print("  on an uncalibrated cohort there is no ground-truth anchor to surface")
        print("  the error. LOW SPREAD IS NOT A GREEN LIGHT — it only confirms the")
        print("  (unvalidated) rubric was applied consistently.")
        print()
        print("  Before the human-in-the-middle review:")
        print("    1. Validate the rubric's REQUIRED vs OPTIONAL against the STUDENT-")
        print("       FACING TASK PAGE (issue #102), not the solution code.")
        print("    2. If TA grades exist for any subset, drop them as ta_grades*.json")
        print("       in the challenge dir; re-run consensus.")
        print("    3. To suppress this banner: pass --uncalibrated (a softer")
        print("       acknowledgment that you know the cohort is uncalibrated by design).")
        print("=" * 78)
        print()
        uncalibrated_run = True

    # Multi-pass: majority + spread + flag
    graders = [per_pass[pn] for pn in sorted(per_pass)]  # ordered by pass number
    pass_numbers = sorted(per_pass)
    names = [f"g{pn}" for pn in pass_numbers]
    keys = sorted(set.intersection(*[set(g) for g in graders]))
    if not keys:
        print("No submissions graded by ALL graders.")
        return 1

    rows: list[dict] = []
    summary_rows = []
    winners: dict[str, int] = {}  # key → which pass was the winner (for per-student copy)
    flagged: list[tuple[str, list[float], float, float]] = []
    exact = within25 = within50 = 0

    print(f"{'key':14} " + " ".join(f"{n:>5}" for n in names) +
          f" {'consensus':>9} {'spread':>7} {'flag':>5}")
    for k in keys:
        sc = [g[k]["score"] for g in graders]
        # MAJORITY RULE: the score ≥2 of N graders agree on wins. Else median.
        val, n_agree = Counter(sc).most_common(1)[0]
        if n_agree >= 2:
            consensus = val
            # Winner = the (first) pass that agreed with the majority value
            winner_pn = next(pn for pn, g in zip(pass_numbers, graders)
                             if g[k]["score"] == consensus)
        else:
            consensus = statistics.median(sc)
            # Winner = the pass closest to the median (for one_line_reason + winner-copy)
            winner_pn = min(pass_numbers,
                            key=lambda pn: abs(per_pass[pn][k]["score"] - consensus))
        spread = max(sc) - min(sc)
        flag = spread >= args.flag
        if spread == 0:
            exact += 1
        if spread <= 0.25:
            within25 += 1
        if spread <= 0.5:
            within50 += 1
        if flag:
            flagged.append((k, sc, consensus, spread))
        rows.append({
            "key": k,
            **{names[i]: sc[i] for i in range(len(sc))},
            "consensus": consensus,
            "spread": spread,
            "needs_review": flag,
        })
        summary_rows.append({
            "key": k,
            "score": consensus,
            "one_line_reason": per_pass[winner_pn][k]["one_line_reason"],
        })
        winners[k] = winner_pn
        print(f"{k:14} " + " ".join(f"{x:>5}" for x in sc) +
              f" {consensus:>9} {spread:>7} {'YES' if flag else '':>5}")

    # #666: on rubric marks, each total is the sum of the combined marks.
    score_by_key = {r["key"]: r["consensus"] for r in rows}
    marks_rows, rc = apply_marks(fb, Path(args.challenge_dir) if args.challenge_dir else fb.parent,
                                 pass_numbers, keys, score_by_key, args.rebuild_marks)
    if rc:
        return rc
    for r, srow in zip(rows, summary_rows):
        r["consensus"] = srow["score"] = score_by_key[r["key"]]
    flagged = [(k, sc, score_by_key[k], sp) for k, sc, _, sp in flagged]

    # #192 Sprint 3: audit each consensus tier against the NLP evidence priors.
    # Loads feedback/_signals.json (written by grader_signals.py --rubric); if absent,
    # the conflict columns stay False and nothing else changes.
    signals_path = fb / "_signals.json"
    signals = (json.loads(signals_path.read_text(encoding="utf-8"))
               if signals_path.exists() else {})
    consensus_scores = [r["consensus"] for r in rows]
    lo, hi = (min(consensus_scores), max(consensus_scores)) if consensus_scores else (0.0, 0.0)
    conflicts: list[tuple[str, str]] = []
    for r in rows:
        cflag, creason = conflict_check(r["consensus"], lo, hi, signals.get(r["key"], {}))
        r["conflict_needs_review"] = cflag
        r["conflict_reason"] = creason
        if cflag:
            conflicts.append((r["key"], creason))

    n = len(keys)
    print(f"\nConsistency over {n} submissions ({len(graders)} graders): "
          f"exact {exact}/{n}, within 0.25 {within25}/{n}, within 0.5 {within50}/{n}; "
          f"mean spread {statistics.mean(r['spread'] for r in rows):.2f}")
    # Issue #101: invert the framing on uncalibrated runs so the operator
    # doesn't read "high consistency = high quality." Low spread on an
    # uncalibrated cohort means the rubric was applied consistently — that
    # property is also what a SHARED rubric ERROR would produce.
    if uncalibrated_run:
        print("  (uncalibrated cohort — these stats measure rubric CONSISTENCY across")
        print("   passes, NOT rubric CORRECTNESS. Re-validate rubric premise against")
        print("   the task page before approving the grades for Canvas.)")
    if flagged:
        print(f"\nNEEDS-REVIEW queue (spread >= {args.flag}) — review these first:")
        for k, sc, con, sp in flagged:
            print(f"  {k}: graders {sc} -> consensus {con} (spread {sp})")

    if conflicts:
        print(f"\nCONFLICT queue (#192 — tier vs evidence priors; never auto-moved): "
              f"{len(conflicts)} case(s) routed to a human:")
        for k, reason in conflicts:
            print(f"  {k}: {reason}")
    elif signals:
        print("\nNo tier/evidence conflicts (#192): every consensus tier is consistent "
              "with the NLP evidence priors.")

    # 1. _consensus.csv — per-grader columns + consensus + spread + needs_review + conflict
    out = Path(args.outfile) if args.outfile else fb / "_consensus.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["key", *names, "consensus", "spread", "needs_review",
                                          "conflict_needs_review", "conflict_reason"])
        w.writeheader()
        w.writerows(rows)
    print(f"\n-> {out}  (consensus = majority score ≥2 graders agree on, else median)")

    # 2. _summary.csv — what reidentify reads (key, score, one_line_reason)
    summary_path = fb / "_summary.csv"
    write_summary(summary_path, summary_rows)
    print(f"-> {summary_path}  ({len(summary_rows)} rows, score+reason from winning pass)")

    # 3. Per-student file copies — what push reads (feedback/<KEY>.md from the winner's pass)
    copied = sum(1 for k in keys if copy_winner_per_student(fb, k, winners[k]))
    missing = len(keys) - copied
    # Grade-only outputs don't produce per-student .md files (no comment to write).
    # If ALL winners are missing their source file, that's the signal — treat as
    # expected (grade-only output) rather than surfacing as a partial-missing error.
    # (Per the ds460 Mid Review ghost-run feedback 2026-06-10.)
    if missing == len(keys) and copied == 0:
        print(f"-> {fb}/<KEY>.md  (no per-student files to copy — "
              f"grade-only output expected; consensus + summary still emitted)")
    elif missing > 0:
        print(f"-> {fb}/<KEY>.md  ({copied} copied from winning pass; "
              f"⚠ {missing} missing _pass<n>/<KEY>.md source — "
              f"partial output, expected if grade-only)")
    else:
        print(f"-> {fb}/<KEY>.md  ({copied} copied from winning pass)")

    # 4. _all_comments.md — compiled review document (ds460 lesson). Reads each
    # winner per-student file's "## Comment to student" section and stitches them
    # with `## <KEY>  ·  <score>[/<max>]` headers. Grade-only outputs (no per-
    # student .md) cleanly produce 0 compiled blocks; tool stays quiet then.
    score_by_key = {r["key"]: r["consensus"] for r in rows}
    compiled, ac_missing = compile_all_comments(fb, score_by_key, args.score_max, cd_prefix,
                                                marks_rows)
    if compiled:
        print(f"-> {fb}/_all_comments.md  ({compiled} comment block(s) compiled "
              f"for instructor review/edit"
              + (f"; ⚠ {ac_missing} per-student file(s) had no Comment block)" if ac_missing else ")"))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Write an assignment's Canvas rubric to grading/<assignment>/RUBRIC.md (#534).

Path A of the grading setup ("the rubric is in Canvas"): instead of copying the
rubric by hand, this reads it from Canvas (GET /courses/:id/assignments/:aid, which
includes the rubric) and writes RUBRIC.md in the shape grader_rubric.py validates:

  - a criteria table (Criterion, Points, Checkability, Evidence hint), and
  - one section per criterion with its ratings (name, points, what it looks like).

Each criterion's Checkability is written as `?`. The tool can't tell whether a
criterion is mechanical, coverage or judgment; the instructor tags it (setup Step
2.5), and grader_rubric.py refuses to freeze the rubric until every row is tagged.

Read-only on Canvas. Writes one local file, only with --apply, and never replaces
an existing RUBRIC.md (it may hold the instructor's tags and edits). The rubric is
instructor-authored and carries no student data.

Usage:
    uv run python lib/tools/grader_rubric_fetch.py --assignment-id <id> \\
        --challenge-dir grading/<assignment>            # preview
    ... --apply                                        # write RUBRIC.md
    ... --check     # does the existing RUBRIC.md match the Canvas rubric? (#665)

--check changes nothing. On an assignment that grades from its Canvas rubric it
runs the check grading runs when submissions are downloaded: every Canvas criterion
in RUBRIC.md with its ratings, and no criterion Canvas doesn't have. Exit 0 when it
matches (or the assignment doesn't grade from its rubric), 1 when there's no
RUBRIC.md yet, 2 when they differ (each difference is named).
"""
from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

import requests

from _rubric_match import rubric_grading_gaps, RUBRIC_GAPS_HEAD, RUBRIC_GAPS_FIX  # #665

try:
    from _env_loader import force_utf8_console, load_env
    load_env()
except ImportError:  # pragma: no cover
    def force_utf8_console() -> None:
        pass

from _challenge_dir_guard import resolve_challenge_dir
from grader_push import _env_canvas

try:
    from __toolbox_version__ import __version__
except ImportError:  # pragma: no cover
    __version__ = "0.0.0+unknown"

_TIMEOUT = 30


def fetch_assignment(base: str, cid: str, headers: dict, aid: str) -> dict:
    r = requests.get(f"{base}/api/v1/courses/{cid}/assignments/{aid}", headers=headers,
                     params={"override_assignment_dates": "false"}, timeout=_TIMEOUT)
    r.raise_for_status()
    return r.json() or {}


def _cell(text) -> str:
    """Canvas text as one table cell: no line breaks, pipes escaped, '—' if empty."""
    flat = " ".join(str(text or "").split()).replace("|", "\\|")
    return flat or "—"


def _pts(value) -> str:
    try:
        return f"{float(value):g}"
    except (TypeError, ValueError):
        return "—"


def rubric_markdown(assignment: dict, fetched: str) -> str:
    settings = assignment.get("rubric_settings") or {}
    criteria = assignment.get("rubric") or []
    lines = [
        f"# Rubric: {assignment.get('name', '')}",
        "",
        f"From Canvas assignment {assignment.get('id')} (rubric \"{settings.get('title', '')}\", "
        f"{_pts(settings.get('points_possible', assignment.get('points_possible')))} points), "
        f"fetched {fetched}. This file is now the rubric the grader reads; edit it freely.",
        "",
        "**Before grading:** replace each `?` in the Checkability column with `mechanical`, "
        "`coverage` or `judgment` (when unsure, `judgment`), then run "
        "`grader_rubric.py --rubric <this file>` to freeze it.",
        "",
        "## Criteria",
        "",
        "| # | Criterion | Points | Checkability | Evidence hint |",
        "|---|---|---|---|---|",
    ]
    for n, c in enumerate(criteria, 1):
        lines.append(f"| {n} | {_cell(c.get('description'))} | {_pts(c.get('points'))} | ? | — |")
    for n, c in enumerate(criteria, 1):
        lines += ["", f"## {n}. {_cell(c.get('description'))} ({_pts(c.get('points'))} points)", ""]
        if (c.get("long_description") or "").strip():
            lines += [_cell(c.get("long_description")), ""]
        if c.get("criterion_use_range"):
            lines += ["Points are a range: each rating runs from its points down to just above "
                      "the next rating's.", ""]
        lines += ["| Rating | Points | What it looks like |", "|---|---|---|"]
        for r in c.get("ratings") or []:
            lines.append(f"| {_cell(r.get('description'))} | {_pts(r.get('points'))} | "
                         f"{_cell(r.get('long_description'))} |")
    return "\n".join(lines) + "\n"


def check(assignment: dict, rubric_md: Path, aid) -> int:
    """--check (#665): 0 matches or nothing to check, 1 no RUBRIC.md yet, 2 differences."""
    if not (assignment.get("use_rubric_for_grading") and assignment.get("rubric")):
        print(f"Assignment {aid} doesn't grade from a rubric in Canvas, so there's nothing "
              "to check.")
        return 0
    if not rubric_md.is_file():
        print(f"Assignment {aid} grades from its rubric in Canvas, and there's no "
              f"{rubric_md} yet. Run this without --check to bring the rubric in.")
        return 1
    gaps = rubric_grading_gaps(rubric_md, assignment["rubric"])
    if gaps:
        print(RUBRIC_GAPS_HEAD.format(done="Grading stops until it does").lstrip("\n"))
        for g in gaps:
            print(f"   - {g}")
        print(RUBRIC_GAPS_FIX)
        return 2
    print(f"RUBRIC.md matches the Canvas rubric of assignment {aid}: every criterion, "
          "with its ratings.")
    return 0


def main() -> int:
    force_utf8_console()
    ap = argparse.ArgumentParser(
        description="Write an assignment's Canvas rubric to RUBRIC.md (#534).")
    ap.add_argument("--version", action="version", version=f"canvas-toolbox {__version__}")
    ap.add_argument("--assignment-id", required=True, help="the Canvas assignment id")
    ap.add_argument("--challenge-dir", required=True, help="grading/<assignment>")
    ap.add_argument("--course-id", default=None, help="defaults to $CANVAS_COURSE_ID")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true", help="write RUBRIC.md (else preview)")
    mode.add_argument("--check", action="store_true",
                      help="change nothing; check the existing RUBRIC.md against the Canvas "
                           "rubric, as grading does on an assignment graded from it (#665)")
    args = ap.parse_args()

    tok, env_cid, base = _env_canvas()
    cid = args.course_id or env_cid
    if not (tok and base and cid):
        print("⛔ set CANVAS_API_TOKEN, CANVAS_BASE_URL, CANVAS_COURSE_ID (or --course-id).",
              file=sys.stderr)
        return 2
    task = Path(resolve_challenge_dir(
        args.challenge_dir, verb="checking the rubric in" if args.check else "writing the rubric into"))
    assignment = fetch_assignment(base, cid, {"Authorization": f"Bearer {tok}"},
                                  args.assignment_id)
    criteria = assignment.get("rubric") or []
    if args.check:
        return check(assignment, task / "RUBRIC.md", args.assignment_id)
    if not criteria:
        print(f"Assignment {args.assignment_id} has no rubric in Canvas. Nothing was written. "
              "Paste the rubric into RUBRIC.md, or build one (setup Path C).")
        return 1
    target = task / "RUBRIC.md"
    print(f"Assignment {args.assignment_id} ({assignment.get('name', '')}): rubric with "
          f"{len(criteria)} criteria.")
    if target.exists():
        print(f"{target} already exists, so it was left alone. Move it aside first to "
              "write the Canvas rubric there.")
        return 1
    if not args.apply:
        print(f"Preview: would write {target}. Add --apply to write it.")
        return 0
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(rubric_markdown(assignment, date.today().isoformat()), encoding="utf-8")
    print(f"Wrote {target}. Next: tag each criterion's Checkability, then run "
          f"grader_rubric.py --rubric {target}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

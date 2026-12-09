#!/usr/bin/env python3
"""
Shift all schedule dates in a Canvas .imscc by N days, for a new semester (Sprint 4).

Identifiers and structure are preserved (dates are edited in place inside the
zip), so re-importing overwrites the SAME course in place instead of
duplicating. Validation runs on the output BEFORE it is kept — a failing
validation blocks the write (Jidoka: stop on defect).

Timezone note: .imscc dates are UTC (Canvas renders them in the course
timezone). A whole-day shift keeps the displayed local time stable EXCEPT across
a daylight-saving boundary, where a due time may drift by one hour. Spot-check
dates that cross a DST change.

USAGE
  uv run python lib/tools/imscc_adjust_dates.py \
    --input ~/Downloads/course_export.imscc --shift-days 365 \
    --out ~/Desktop/course_next_semester.imscc
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

try:
    from _env_loader import force_utf8_console, load_env
except ImportError:
    def force_utf8_console() -> None:
        pass

    def load_env() -> Path | None:
        return None

from _imscc import adjust_dates_in_imscc, validate_imscc
import _file_finder


def main(argv=None) -> int:
    force_utf8_console()
    load_env()  # so CANVAS_TIMEZONE from .env feeds the --timezone default
    ap = argparse.ArgumentParser(description="Shift Canvas .imscc dates by N days.")
    ap.add_argument("--input", type=Path, help=".imscc (default: newest in ~/Downloads)")
    ap.add_argument("--shift-days", type=int, required=True, help="days to shift (+forward / -back)")
    ap.add_argument("--out", type=Path, required=True, help="output .imscc")
    ap.add_argument("--timezone", default=os.environ.get("CANVAS_TIMEZONE", "America/Denver"),
                    help="course timezone for DST-correct shifting (default: CANVAS_TIMEZONE env, "
                         "else America/Denver). Preserves local due time + weekday across DST.")
    ap.add_argument("--utc", action="store_true",
                    help="raw UTC whole-day shift (local time may drift 1h across DST)")
    args = ap.parse_args(argv)

    tz = None if args.utc else ZoneInfo(args.timezone)
    src = args.input or _file_finder.require_imscc()

    pre = validate_imscc(src)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    n = adjust_dates_in_imscc(src, args.out, args.shift_days, tz=tz)

    # Block ONLY on issues the shift introduced — not ones already in the source.
    # A uniform day-shift preserves date ordering, so pre-existing quirks (e.g. a
    # lock_at seconds before due_at that Canvas already accepted) carry through
    # and must not block an otherwise-valid shift.
    post = validate_imscc(args.out)
    pre_set = set(pre)
    new_issues = [i for i in post if i not in pre_set]
    if new_issues:
        args.out.unlink(missing_ok=True)  # Jidoka: don't hand back NEW breakage
        print(f"✗ the shift INTRODUCED {len(new_issues)} validation issue(s) — not written:", file=sys.stderr)
        for i in new_issues:
            print(f"    - {i}", file=sys.stderr)
        return 2
    if pre:
        print(f"⚠ {len(pre)} pre-existing source issue(s) carried through "
              f"(Canvas already tolerates these):", file=sys.stderr)
        for i in pre:
            print(f"    - {i}", file=sys.stderr)

    mode = "raw UTC" if args.utc else f"DST-correct ({args.timezone})"
    print(f"✓ shifted {n} dates by {args.shift_days:+d} days [{mode}]")
    print(f"  validated .imscc: {args.out}")
    print("  Re-import to the SAME course to overwrite in place (identifiers preserved).")
    print("  ⚠ Overwrite is DESTRUCTIVE on a course with student work — prefer a new/empty course.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""
deid_lookup.py — Check a de-id code, or list the course's Canvas user IDs, without a name (#853).

The de-id master (grading/.deid_master.csv) is local only: it pairs each student's
de-id code with their name. An agent often needs to know only whether a code
exists, which Canvas user ID it stands for, and whether that student's enrollment
is inactive. Before this tool, the one sanctioned way was a shell filter on the
file. This tool makes the safe output the only output.

WHAT IT PRINTS (nothing else, whatever the file holds)
  --code S-68BC40   deid_code,user_id,withdrawn for that one student.
  --all-ids         user_id,withdrawn for every student, plus a count.
`withdrawn` is the master's column: 1 when the enrollment is inactive, concluded or
deleted, 0 when active.

It never prints a name, and never prints a value it cannot vouch for:
  - A code is looked up only when it is shaped like a de-id code (S-68BC40, DS-1A2B3C),
    and only rows whose code is shaped like one are read. A file whose code column
    holds something else can't turn a name into a lookup.
  - The code shown is the code you asked about.
  - A user ID is printed only when it is all digits.
  - A withdrawn value is printed only when it is 0 or 1. Otherwise it's "unknown".
  - A row that doesn't fit the file's columns (a name split by a stray comma, say)
    is never shown. It is counted, and you're told to rebuild the master.
  - Two rows with the same code, or a needed column named twice, are refused
    rather than guessed at.
Errors name the file and the column names it expects, never a row.

It reads only the local file: no Canvas, no network.

USAGE
  uv run python lib/tools/deid_lookup.py --code S-68BC40
  uv run python lib/tools/deid_lookup.py --all-ids
  uv run python lib/tools/deid_lookup.py --all-ids --master path/to/.deid_master.csv

EXIT CODES
  0  found (or every ID was listed)
  1  no student has that code
  2  the master is missing or can't be read safely, or the code isn't shaped like
     one (argparse also exits 2 on a usage error)
"""
from __future__ import annotations

import argparse
import csv
import re
import sys
from pathlib import Path

from __toolbox_version__ import __version__

_DEFAULT_MASTER = Path("grading/.deid_master.csv")
_DIGITS = re.compile(r"^\d+$")
# build_deid_master: {prefix}{first N hex chars of sha256(user_id), uppercased}.
_CODE = re.compile(r"^[A-Z0-9]{1,10}-?[0-9A-F]{4,16}$")
_NEEDED = ("deid_code", "user_id")


class MasterError(Exception):
    """The master can't be read safely. The message never holds a row."""


def _rows(master: Path):
    """Each row as (deid_code, user_id, withdrawn), checked; None for a row out of place.

    Only the deid_code, user_id and withdrawn columns are ever read. A name column
    is never looked at, so it can't reach the output.
    """
    if not master.exists():
        raise MasterError(
            f"The course's de-id master isn't there yet ({master}). "
            "Build it with build_deid_master.py.")
    if not master.is_file():
        raise MasterError(f"{master} isn't a file, so it isn't the de-id master.")
    try:
        fh = master.open(encoding="utf-8-sig", newline="")
    except OSError:
        raise MasterError(f"Couldn't open the course's de-id master ({master}).") from None
    with fh:
        try:
            reader = csv.DictReader(fh)
            header = [(h or "").strip() for h in (reader.fieldnames or [])]
            if not all(header.count(col) == 1 for col in _NEEDED) \
                    or header.count("withdrawn") > 1:
                raise MasterError(
                    f"The de-id master ({master}) doesn't have the columns "
                    f"{', '.join(_NEEDED)} once each, so it isn't read. Rebuild it with "
                    "build_deid_master.py --force.")
            reader.fieldnames = header
            has_withdrawn = "withdrawn" in header
            for row in reader:
                if None in row or any(v is None for v in row.values()):
                    yield None  # more or fewer fields than the header: out of place
                    continue
                code = row["deid_code"].strip().upper()
                uid = row["user_id"].strip()
                if not _CODE.match(code) or not _DIGITS.match(uid):
                    yield None
                    continue
                w = row["withdrawn"].strip() if has_withdrawn else ""
                yield code, uid, (w if w in ("0", "1") else "unknown")
        except (csv.Error, UnicodeDecodeError):
            raise MasterError(
                f"The de-id master ({master}) isn't a readable CSV file. "
                "Rebuild it with build_deid_master.py --force.") from None


def lookup(master: Path, code: str):
    """(code, user_id, withdrawn) for `code`, or None. Also the count of rows out of place.

    `code` must already be shaped like a de-id code (see _CODE)."""
    target = code.strip().upper()
    found, bad = [], 0
    for r in _rows(master):
        if r is None:
            bad += 1
        elif r[0] == target:
            found.append((target, r[1], r[2]))
    if len(found) > 1:
        raise MasterError(
            f"{len(found)} students share the code {target} in the de-id master, so "
            "none is shown. Rebuild it with build_deid_master.py --force --hash-bits 8.")
    return (found[0] if found else None), bad


def all_ids(master: Path):
    """[(user_id, withdrawn)] for every student, and the count of rows out of place."""
    out, bad = [], 0
    for r in _rows(master):
        if r is None:
            bad += 1
        else:
            out.append((r[1], r[2]))
    return out, bad


def _warn_bad(bad: int) -> None:
    if bad:
        print(f"{bad} row(s) of the de-id master don't fit its columns and weren't "
              "shown. Rebuild it with build_deid_master.py --force.", file=sys.stderr)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="Check a de-id code, or list every Canvas user ID, from the de-id "
                    "master. Never prints a name.")
    ap.add_argument("--version", action="version", version=f"canvas-toolbox {__version__}")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--code", help="the de-id code to check, e.g. S-68BC40")
    mode.add_argument("--all-ids", action="store_true",
                      help="list every student's Canvas user ID and withdrawn status")
    ap.add_argument("--master", type=Path, default=_DEFAULT_MASTER,
                    help=f"the de-id master (default {_DEFAULT_MASTER})")
    args = ap.parse_args(argv)

    try:
        if args.code is not None:
            code = args.code.strip().upper()
            if not _CODE.match(code):
                print("That isn't shaped like a de-id code (like S-68BC40), so nothing "
                      "was looked up.", file=sys.stderr)
                return 2
            found, bad = lookup(args.master, code)
            _warn_bad(bad)
            if found is None:
                print(f"No student has the code {code} in the course's de-id master. "
                      "If the course's students changed, rebuild it with "
                      "build_deid_master.py --force.", file=sys.stderr)
                return 1
            print("deid_code,user_id,withdrawn")
            print(",".join(found))
            return 0

        rows, bad = all_ids(args.master)
        _warn_bad(bad)
        print("user_id,withdrawn")
        for uid, w in rows:
            print(f"{uid},{w}")
        n_a = sum(1 for _, w in rows if w == "0")
        n_w = sum(1 for _, w in rows if w == "1")
        unknown = len(rows) - n_a - n_w
        print(f"{len(rows)} student(s): {n_a} active, {n_w} inactive"
              + (f", {unknown} unknown" if unknown else "") + ".", file=sys.stderr)
        return 0
    except MasterError as e:
        print(str(e), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())

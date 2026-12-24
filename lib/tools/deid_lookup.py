#!/usr/bin/env python3
"""
deid_lookup.py — Check a de-id code, or list the course's Canvas user IDs, without a name (#853),
and find one student's de-identified copies for an assignment (#1017).

The de-id master (grading/.deid_master.csv) is local only: it pairs each student's
de-id code with their name. An agent often needs to know only whether a code
exists, which Canvas user ID it stands for, and whether that student's enrollment
is inactive. Before this tool, the one sanctioned way was a shell filter on the
file. This tool makes the safe output the only output.

WHAT IT PRINTS (nothing else, whatever the file holds)
  --code S-68BC40   deid_code,user_id,withdrawn for that one student.
  --user-id 900003  the same, found by Canvas user ID.
  --all-ids         user_id,withdrawn for every student, plus a count.
`withdrawn` is the master's column: 1 when the enrollment is inactive, concluded or
deleted, 0 when active.

ONE STUDENT'S DE-IDENTIFIED COPIES (#1017)
  --code or --user-id with --challenge-dir grading/<name> prints key,deid_copy for
  that one student in that assignment's grading folder: each de-id key, and the path
  of its de-identified copy (submissions_deid/<key>.md). A copy waiting in the
  set-aside folder for the instructor's check shows "set aside" and no path, and a key
  whose copy isn't there shows "not found". The tool reads the folder's keymap for
  this; the keymap stays local only, and the output never holds a raw filename or
  another student's key. Before this, an agent grading one student the instructor
  named had to ask the instructor for keys they never see.
  The student is matched by the user ID in grader_fetch's file names (the same rule
  grader_reidentify uses). On a group assignment the group's work is under the
  member who submitted it. The master is needed for --code; with --user-id it's read
  only to say whether the enrollment is inactive, and skipped if it isn't there.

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

It reads only local files: no Canvas, no network.

USAGE
  uv run python lib/tools/deid_lookup.py --code S-68BC40
  uv run python lib/tools/deid_lookup.py --user-id 900003
  uv run python lib/tools/deid_lookup.py --user-id 900003 --challenge-dir grading/kc1
  uv run python lib/tools/deid_lookup.py --all-ids
  uv run python lib/tools/deid_lookup.py --all-ids --master path/to/.deid_master.csv

EXIT CODES
  0  found (or every ID was listed)
  1  no student has that code or user ID, or the folder has no copy for them
  2  the master or the folder's keymap is missing or can't be read safely, or the
     code or user ID isn't shaped like one (argparse also exits 2 on a usage error)
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path

from __toolbox_version__ import __version__
from _challenge_dir_guard import resolve_challenge_dir  # issue #44 FERPA guard

_DEFAULT_MASTER = Path("grading/.deid_master.csv")
_DIGITS = re.compile(r"[0-9]{1,20}")  # ASCII digits only; int() stays small
# build_deid_master: {prefix}{first N hex chars of sha256(user_id), uppercased}.
_CODE = re.compile(r"^[A-Z0-9]{1,10}-?[0-9A-F]{4,16}$")
_NEEDED = ("deid_code", "user_id")
# A de-id key as the de-id adapters write it: key_for() → {PREFIX}-{6 hex, uppercased}.
_KEY = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}-[0-9A-F]{6}")  # used with fullmatch


class MasterError(Exception):
    """The master or a keymap can't be read safely. The message never holds a row."""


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
                if not _CODE.match(code) or not _DIGITS.fullmatch(uid):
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


def lookup_user(master: Path, user_id: str):
    """(code, user_id, withdrawn) for `user_id` (all digits), or None; and the count
    of rows out of place."""
    found, bad = [], 0
    for r in _rows(master):
        if r is None:
            bad += 1
        elif r[1] == user_id:
            found.append(r)
    if len(found) > 1:
        raise MasterError(
            f"User ID {user_id} has {len(found)} rows in the de-id master, so none is "
            "shown. Rebuild it with build_deid_master.py --force.")
    return (found[0] if found else None), bad


def copies_for_user(challenge_dir: Path, user_id: str):
    """[(key, deid_copy)] for one student in one grading folder, and the count of that
    student's entries whose key isn't one the de-id adapters made (never shown).

    A key is shown only when it is shaped like one AND its hash is the hash of its own
    raw filename (key_for, the adapters' one source of keys). The shape alone can't
    tell a real key from a name-shaped one like `ZzfakeAnn-ABC123`; the hash can.

    Reads the folder's keymap (local only). Only keys are returned, and only the ones
    whose raw filename carries this user ID; a raw filename never leaves this function.
    """
    if not challenge_dir.is_dir():
        raise MasterError(f"The grading folder {challenge_dir} isn't there.")
    mapfile = challenge_dir / ".keymap.json"
    if not mapfile.is_file():
        raise MasterError(
            f"{challenge_dir} has no de-identified copies yet (no keymap). Bring the "
            "submissions in with grader_fetch.py first.")
    try:
        data = json.loads(mapfile.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        data = None
    keymap = data.get("map") if isinstance(data, dict) else None
    if not isinstance(keymap, dict):
        raise MasterError(
            f"The keymap in {challenge_dir} isn't readable, so nothing was looked up. "
            "Bring the submissions in again with grader_fetch.py.")
    # The same user ID rule re-identification uses, so the two never disagree.
    from grader_reidentify import build_user_to_keys
    from grader_deidentify_databricks import key_for
    keymap = {k: v for k, v in keymap.items() if isinstance(k, str) and isinstance(v, str)}
    deid = challenge_dir / "submissions_deid"
    out, bad = [], 0
    for key in build_user_to_keys(keymap).get(int(user_id), []):
        if not _KEY.fullmatch(key) or key != key_for(keymap[key], key[:-7]):
            bad += 1
        elif (deid / f"{key}.md").is_file():
            out.append((key, str(deid / f"{key}.md")))
        elif (deid / "_REVIEW" / f"{key}.md").is_file():
            out.append((key, "set aside"))
        else:
            out.append((key, "not found"))
    return out, bad


def _copies(args, code: str | None, uid: str) -> int:
    """--challenge-dir with --code or --user-id: one student's keys and copies."""
    cd = resolve_challenge_dir(str(args.challenge_dir), verb="looking up copies in")
    status = None  # (code, user_id, withdrawn) from the master, when it was read
    if code is not None:
        status, bad = lookup(args.master, code)
        _warn_bad(bad)
        if status is None:
            print(f"No student has the code {code} in the course's de-id master, so no "
                  "copy was looked up. If the course's students changed, rebuild it "
                  "with build_deid_master.py --force.", file=sys.stderr)
            return 1
        uid = status[1]
    elif args.master.exists():
        status, bad = lookup_user(args.master, uid)
        _warn_bad(bad)
    else:
        print("The course's de-id master isn't there, so whether this student's "
              "enrollment is inactive wasn't checked.", file=sys.stderr)

    copies, bad_keys = copies_for_user(cd, uid)
    inactive = status is not None and status[2] == "1"
    note = (" Canvas shows their enrollment is inactive: check with the instructor "
            "before grading.") if inactive else ""
    if bad_keys:
        print(f"{bad_keys} entry(ies) of the keymap for this student aren't de-id keys "
              "the toolkit made, and weren't shown. Bring the submissions in again with "
              "grader_fetch.py.", file=sys.stderr)
    if not copies:
        if status is None and args.master.exists():
            print(f"No student has the user ID {uid} in the course's de-id master, and "
                  f"{cd} has no copy for them.", file=sys.stderr)
        else:
            print(f"No de-identified copy for user ID {uid} in {cd}. They may not have "
                  "submitted, or submitted after the last fetch (bring the submissions "
                  "in again); on a group assignment, the group's work is under the "
                  f"member who submitted it.{note}", file=sys.stderr)
        return 1
    print("key,deid_copy")
    for key, where in copies:
        print(f"{key},{where}")
    n = len(copies)
    print(f"{n} de-identified cop{'y' if n == 1 else 'ies'} for user ID {uid} in {cd}."
          + note, file=sys.stderr)
    if any(where == "set aside" for _, where in copies):
        print("A copy marked \"set aside\" may still hold the student's name: the "
              "instructor checks it before it's graded. Don't open it.", file=sys.stderr)
    if any(where == "not found" for _, where in copies):
        print("A copy marked \"not found\" isn't in the folder: bring the submissions "
              "in again with grader_fetch.py.", file=sys.stderr)
    if status is None and args.master.exists():
        print("That user ID isn't in the course's de-id master. If the course's "
              "students changed, rebuild it with build_deid_master.py --force.",
              file=sys.stderr)
    return 0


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
        description="Check a de-id code or Canvas user ID, list every Canvas user ID, "
                    "or find one student's de-identified copies for an assignment. "
                    "Never prints a name.")
    ap.add_argument("--version", action="version", version=f"canvas-toolbox {__version__}")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--code", help="the de-id code to check, e.g. S-68BC40")
    mode.add_argument("--user-id", help="the Canvas user ID to check, e.g. 900003")
    mode.add_argument("--all-ids", action="store_true",
                      help="list every student's Canvas user ID and withdrawn status")
    ap.add_argument("--challenge-dir", type=Path,
                    help="an assignment's grading folder (e.g. grading/kc1): with --code "
                         "or --user-id, print that student's de-id keys and "
                         "de-identified copies there")
    ap.add_argument("--master", type=Path, default=_DEFAULT_MASTER,
                    help=f"the de-id master (default {_DEFAULT_MASTER})")
    args = ap.parse_args(argv)
    if args.challenge_dir is not None and args.all_ids:
        ap.error("--challenge-dir goes with --code or --user-id, not --all-ids")

    try:
        code = uid = None
        if args.code is not None:
            code = args.code.strip().upper()
            if not _CODE.match(code):
                print("That isn't shaped like a de-id code (like S-68BC40), so nothing "
                      "was looked up.", file=sys.stderr)
                return 2
        if args.user_id is not None:
            uid = args.user_id.strip()
            if not _DIGITS.fullmatch(uid):
                print("That isn't a Canvas user ID (digits only, like 900003), so "
                      "nothing was looked up.", file=sys.stderr)
                return 2
        if args.challenge_dir is not None:
            return _copies(args, code, uid or "")
        if uid is not None or code is not None:
            found, bad = lookup_user(args.master, uid) if uid else lookup(
                args.master, code or "")
            _warn_bad(bad)
            if found is None:
                what = f"the user ID {uid}" if uid else f"the code {code}"
                print(f"No student has {what} in the course's de-id master. "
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

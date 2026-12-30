#!/usr/bin/env python3
"""
deid_recheck.py — Check every grading folder's de-identified copies after the way
names are removed changes, and de-identify the flagged ones again on a yes (#858).

De-identified copies are made once, when work is downloaded for grading. When a
later toolkit removes more (2.30.1 began removing the login name in a home-folder
path, #771), copies made before it keep what it now removes, and nothing looked at
them again. #854 made the name check flag them, but only when a folder is
downloaded. This looks at every grading folder.

WHAT IT DOES
  (no flags)          Runs the name check over every grading folder's de-identified
                      copies (grading/*/submissions_deid/) and prints counts only:
                      how many copies, in how many folders, still hold something
                      de-identifying again removes (a name on the known-names list,
                      a login name in a file path, a profile link, a file
                      link's access code, the name an
                      old Canvas download's filename starts with). A greeting-
                      position hit, or a word split out of a filename, isn't
                      counted: de-identifying again doesn't remove it. Changes
                      nothing.
  --redo              Preview: how many of those copies it could de-identify again.
  --redo --apply      De-identifies just the flagged copies again from their
                      downloads (submissions_raw/), with the same format adapter
                      and key prefix as before, so each de-id key stays the same
                      and grading already done still lines up. Every other copy,
                      including one fixed or reviewed by hand, is kept as it is. A
                      flagged copy is replaced only once its new copy exists.

  A flagged copy is de-identified again when its download is still there and a
  format adapter reads its file type, in a folder whose keys share one prefix; each
  format adapter runs once for the copies it reads. Any other flagged copy is counted as
  needing a fresh download, by reason, and kept as it is.

It prints no name and no path: folders are counted, not named, because a one-off
grading folder's name can be a student's.

The toolkit update (cb_update / cb_flatten) runs the check on its own when the way
names are removed has changed (SCRUB_VERSION) since the course folder's last
check, and asks the instructor before anything is de-identified again.

USAGE
  uv run python lib/tools/deid_recheck.py
  uv run python lib/tools/deid_recheck.py --redo
  uv run python lib/tools/deid_recheck.py --redo --apply

EXIT CODES
  0  nothing flagged (or every flagged copy came back clean)
  2  copies still flagged, or the check couldn't finish
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

try:
    from __toolbox_version__ import __version__
except ImportError:
    __version__ = "0.0.0+unknown"

# The toolkit version that last changed how names are removed from de-identified
# copies (USERPATH_RE, HANDLE_URL_RE, VERIFIER_RE, the name scrub). Maintainers: bump it in the
# same PR as such a change, so every course folder's next toolkit update checks its
# copies once. test_deid_recheck_858.py pins those patterns and fails until you do.
SCRUB_VERSION = "3.2.22"  # 2.42.48's author rule and preferred names, not counted until now (#1005)
# In grading/, the local-only area that holds the copies (its .gitignore is `*`),
# so the record is there whenever there are copies, in every layout.
MARKER = ".canvas-toolbox-deid-checked"
_KEY = re.compile(r"^(?P<prefix>.+)-[0-9A-F]{6}$")
_ADAPTER_TOOL = {
    "databricks": "grader_deidentify_databricks.py",
    "docx": "grader_deidentify_docx.py",
    "text": "grader_deidentify_text.py",
    "pdf": "grader_deidentify_pdf.py",
    "xlsx": "grader_deidentify_xlsx.py",
    "jupyter": "grader_deidentify_jupyter.py",
}
_BY_EXT = {".docx": "docx", ".pdf": "pdf", ".xlsx": "xlsx", ".ipynb": "jupyter",
           ".txt": "text", ".md": "text", ".qmd": "text"}
_TMP = ".deid_recheck_tmp"
_TOOLS = Path(__file__).resolve().parent

ASK = ("    ↳ Not now, and never together with another question: once what they asked for is done, ask the instructor, in plain "
       "words, whether to de-identify those copies again from their downloads (the de-id keys stay the same, and copies fixed "
       "or reviewed by hand are kept). On a yes, run deid_recheck.py --redo --apply.")


def folders(course_root: Path) -> list[Path]:
    """Grading folders holding de-identified copies and their key map."""
    grading = course_root / "grading"
    if not grading.is_dir():
        return []
    return sorted(d for d in grading.iterdir()
                  if d.is_dir() and (d / ".keymap.json").is_file()
                  and (d / "submissions_deid").is_dir())


def check(course_root: Path) -> list[tuple[Path, set[str]]]:
    """[(folder, flagged keys)] for each grading folder with any flagged."""
    from grader_name_leak_check import flagged_keys
    out = []
    for d in folders(course_root):
        keys, _ = flagged_keys(d)
        if keys:
            out.append((d, keys))
    return out


def _copies(n: int) -> str:
    return f"{n} cop{'y' if n == 1 else 'ies'}"


def _their(n: int) -> str:
    return "its" if n == 1 else "their"


def _folders(n: int) -> str:
    return f"{n} grading folder{'' if n == 1 else 's'}"


def summary(flagged: list[tuple[Path, set[str]]]) -> str:
    """One plain line, counts only."""
    if not flagged:
        return "de-identified copies: none hold anything the current toolkit removes"
    n = sum(len(k) for _, k in flagged)
    return (f"de-identified copies: {_copies(n)} in {_folders(len(flagged))} still "
            f"{'holds' if n == 1 else 'hold'} something the current toolkit removes (a name on the known-names "
            "list, a login name in a file path, a profile link, a file link's access "
            "code, or the name an old "
            "Canvas download's filename starts with); grade those "
            "folders only after they're de-identified again")


# --- the marker: when this course folder was last checked -------------------------

def _v(text: str) -> tuple[int, ...]:
    m = re.fullmatch(r"\s*(\d+)\.(\d+)\.(\d+)\s*", text or "")
    return tuple(int(g) for g in m.groups()) if m else ()


def due(course_root: Path) -> bool:
    """Whether the way names are removed changed since this folder's last check."""
    try:
        seen = (course_root / "grading" / MARKER).read_text(encoding="utf-8")
    except (OSError, ValueError):
        seen = ""
    return _v(seen) < _v(SCRUB_VERSION)


def mark(course_root: Path) -> None:
    """Record that this folder's copies were checked against SCRUB_VERSION."""
    try:
        (course_root / "grading" / MARKER).write_text(SCRUB_VERSION + "\n",
                                                      encoding="utf-8")
    except OSError:
        pass


def for_update(course_root: Path, apply: bool) -> list[str]:
    """The update's lines: the check, when due and there are copies to check.
    Records the check only with --apply. Never raises."""
    try:
        if not due(course_root) or not folders(course_root):
            return []
        flagged = check(course_root)
    except Exception:  # noqa: BLE001 - an update must not break on this
        return ["de-identified copies: couldn't check them this time; the next "
                "toolkit update tries again"]
    if apply:
        mark(course_root)
    lines = [summary(flagged)]
    if flagged:
        lines.append(ASK)
    return lines


# --- de-identifying flagged copies again -------------------------------------------

def _adapter(path: Path) -> str | None:
    """The format adapter that reads this download, or None."""
    ext = path.suffix.lower()
    if ext in (".html", ".htm"):
        try:
            head = path.read_text(encoding="utf-8", errors="replace")[:200_000]
        except OSError:
            return None
        return "databricks" if "__DATABRICKS_NOTEBOOK_MODEL" in head else "text"
    return _BY_EXT.get(ext)


class Plan(NamedTuple):
    prefix: str
    groups: dict[str, set[str]]  # adapter -> the flagged keys it de-identifies again
    gone: int                    # flagged copies whose download is gone
    unread: int                  # flagged copies whose file type no format adapter reads


def plan(cd: Path, keys: set[str]) -> Plan | str:
    """How to de-identify `keys` in `cd` again, or the plain reason none can be."""
    raw = cd / "submissions_raw"
    try:
        keymap = json.loads((cd / ".keymap.json").read_text(encoding="utf-8")).get("map", {})
    except (OSError, ValueError, AttributeError):
        return "its key map can't be read"
    matches = [_KEY.match(k) for k in keymap]
    prefixes = {m.group("prefix") if m else None for m in matches}
    if len(prefixes) != 1 or None in prefixes:
        return "its de-id keys don't share one prefix"
    groups: dict[str, set[str]] = {}
    gone = unread = 0
    for k in sorted(keys):
        f = str(keymap.get(k, ""))
        if not f or not (raw / f).is_file():
            gone += 1
            continue
        adapter = _adapter(raw / f)
        if adapter is None:
            unread += 1
        else:
            groups.setdefault(adapter, set()).add(k)
    return Plan(str(prefixes.pop()), groups, gone, unread)


def redo(cd: Path, keys: set[str], adapter: str, prefix: str) -> dict[str, int]:
    """De-identify `keys` in `cd` again; every other copy is kept as it is.

    The adapter writes into a scratch folder inside the grading folder; each flagged
    copy is replaced only by its new copy under the same key and file. Counts:
    remade, set_aside (the adapter put the new copy in the set-aside folder),
    not_made (no new copy; the old one is kept), still (remade but still flagged)."""
    from grader_name_leak_check import flagged_keys
    keymap = json.loads((cd / ".keymap.json").read_text(encoding="utf-8")).get("map", {})
    deid, tmp = cd / "submissions_deid", cd / _TMP
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir()
    counts = {"remade": 0, "set_aside": 0, "not_made": 0, "still": 0}
    try:
        cmd = [sys.executable, str(_TOOLS / _ADAPTER_TOOL[adapter]),
               "--in", str(cd / "submissions_raw"), "--out", str(tmp),
               "--map", str(tmp / ".keymap.json"), "--prefix", prefix]
        if (cd / ".known_names.txt").is_file():
            cmd += ["--names", str(cd / ".known_names.txt")]
        ran = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                             errors="replace", timeout=1800)
        for line in (ran.stderr or "").splitlines():
            if line.startswith("⛔"):  # the tool stopped: say why, not just a count
                print(line, file=sys.stderr)
        try:
            new_map = json.loads((tmp / ".keymap.json").read_text(encoding="utf-8")).get("map", {})
        except (OSError, ValueError, AttributeError):
            new_map = {}
        for key in sorted(keys):
            new = next((p for p in (tmp / f"{key}.md", tmp / "_REVIEW" / f"{key}.md")
                        if p.is_file()), None)
            if new is None or new_map.get(key) != keymap.get(key):
                counts["not_made"] += 1
                continue
            for old in (deid / f"{key}.md", deid / "_REVIEW" / f"{key}.md"):
                old.unlink(missing_ok=True)
            dest = deid / "_REVIEW" if new.parent.name == "_REVIEW" else deid
            dest.mkdir(exist_ok=True)
            shutil.move(str(new), str(dest / f"{key}.md"))
            counts["remade"] += 1
            counts["set_aside"] += dest != deid
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    counts["still"] = len(keys & flagged_keys(cd)[0])
    return counts


def _run(root: Path, redo_flag: bool, apply: bool) -> int:
    flagged = check(root)
    print(summary(flagged))
    if not flagged:
        if redo_flag and apply:
            mark(root)
        return 0
    if not redo_flag:
        print(ASK.strip().lstrip("↳ "))
        return 2

    plans = [(cd, keys, plan(cd, keys)) for cd, keys in flagged]
    can = [(cd, p) for cd, _, p in plans if isinstance(p, Plan)]
    why = {
        "the download is gone": sum(p.gone for _, p in can),
        "no de-id tool reads the file type": sum(p.unread for _, p in can),
        "the folder's de-id keys can't be matched to downloads":
            sum(len(keys) for _, keys, p in plans if not isinstance(p, Plan)),
    }
    cannot = sum(why.values())
    n_can = sum(len(ks) for _, p in can for ks in p.groups.values())
    if not apply:
        print(f"Would de-identify {_copies(n_can)} again from {_their(n_can)} downloads, "
              f"keeping {_their(n_can)} de-id keys; every other copy, including one fixed or reviewed by "
              "hand, is kept.")
        _say_cannot(why, "can't be")
        return 2
    total = {"remade": 0, "set_aside": 0, "not_made": 0, "still": 0}
    for cd, p in can:
        for adapter, keys in sorted(p.groups.items()):
            for k, v in redo(cd, keys, adapter, p.prefix).items():
                total[k] += v
    mark(root)
    print(f"De-identified {_copies(total['remade'])} again, keeping "
          f"{_their(total['remade'])} de-id keys; "
          f"{total['still']} still flagged.")
    if total["set_aside"]:
        print(f"{_copies(total['set_aside'])} now in the set-aside folder: check them "
              "before grading.")
    if total["not_made"]:
        print(f"{_copies(total['not_made'])} not made again, so kept as "
              f"{'it was' if total['not_made'] == 1 else 'they were'}.")
    _say_cannot(why, "couldn't be")
    left = total["still"] + total["not_made"] + cannot
    if left:
        print(f"{_copies(left)} still {'needs' if left == 1 else 'need'} a look before "
              "grading those folders (the name check names them by key).")
    return 2 if left or total["set_aside"] else 0


def _say_cannot(why: dict[str, int], verb: str) -> None:
    """One line per reason a flagged copy can't be de-identified again."""
    for reason, n in why.items():
        if n:
            print(f"{_copies(n)} {verb} de-identified again ({reason}); download "
                  f"{'that one' if n == 1 else 'those'} again for grading.")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="Check every grading folder's de-identified copies with the "
                    "current name check (counts only), and de-identify the flagged ones "
                    "again on a yes.")
    ap.add_argument("--version", action="version", version=f"canvas-toolbox {__version__}")
    ap.add_argument("--redo", action="store_true",
                    help="de-identify the flagged copies again from their downloads, "
                         "keeping their de-id keys; every other copy, including one "
                         "fixed or reviewed by hand, is kept (a preview without --apply)")
    ap.add_argument("--apply", action="store_true", help="with --redo: do it")
    ap.add_argument("--course-root", type=Path, default=Path.cwd(),
                    help="the course folder (default: the current folder)")
    args = ap.parse_args(argv)
    if args.apply and not args.redo:
        print("--apply works only with --redo; nothing was changed.")
        return 2
    try:
        return _run(args.course_root, args.redo, args.apply)
    except Exception:  # noqa: BLE001 - an error report could print a path
        print("Couldn't finish: something in a grading folder couldn't be read or "
              "written. Nothing more is shown, because the details hold file paths.")
        return 2


if __name__ == "__main__":
    sys.exit(main())

"""Move a course folder to the new folder names, preview first (#828, spec #824).

    uv run python canvas-toolbox/lib/tools/migrate_folder_names.py           # preview
    uv run python canvas-toolbox/lib/tools/migrate_folder_names.py --apply   # move

Run from the course folder. Nothing in Canvas changes; this is local only.

  course/            -> canvas-copy/       Canvas's copy (don't edit)
  course_src/        -> course-text/       the pages you edit
  course_ref/        -> instructor-files/  your own files, never sent by a course update
  blueprint_course/  -> blueprint-copy/    the Blueprint's copy

The move, in one step:
  - moves each folder, with `git mv` when git tracks files in it, so their history
    follows (`git log --follow`); a folder git ignores is simply renamed
  - also moves the folders in the per-course subfolders (master/, blueprint/, s1/, ...)
    that keeping each course's copy apart makes (#830)
  - carries the course's own .gitignore lines over to the new names, never resetting
    them to the starter: a folder that was ignored stays ignored, one kept in git stays
    in git. The same for the course's local-only patterns (.claude/local_only.txt and
    the older .claude/ferpa_zone2.txt)
  - rewrites the folder paths the sync state records (.canvas/index.json and the other
    sync files named in STATE_FILES), so the next update still finds every page. It
    never opens anything else in .canvas/ (the gradebook files there are local only)
  - adds the short READMEs the new folders carry
It stops before changing anything if the course folder already mixes old and new
names, or if a new folder already exists. Then commit the move.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import _folders  # #826: the course folder's folders, old names or new

# The sync files that record folder paths. Nothing else in .canvas/ is opened.
STATE_FILES = ("index.json", "update_reminder.json", "master_mirror_index.json",
               "blueprint_index.json")
IGNORE_FILES = (".gitignore", ".claude/local_only.txt", ".claude/ferpa_zone2.txt")
_CONTEXT = re.compile(r"^(master|blueprint|s[1-9][0-9]?)$")
# An old folder name as a whole path part: "course/", "!/course_ref/x", "master/course/".
_SEGMENT = re.compile(r"(?<![\w.-])(" + "|".join(
    sorted((re.escape(n) for n in _folders.OLD.values()), key=len, reverse=True)) + r")(?=/|$)")
_RENAME = {_folders.OLD[k]: _folders.NEW[k] for k in _folders.OLD}


def _places(root: Path) -> list[Path]:
    """The course folder, then each per-course subfolder holding an old folder."""
    subs = [d for d in sorted(root.iterdir()) if d.is_dir() and _CONTEXT.match(d.name)
            and any((d / n).is_dir() for n in _folders.OLD.values())]
    return [root, *subs]


def _rename_line(line: str) -> str:
    if line.lstrip().startswith("#"):
        return line
    return _SEGMENT.sub(lambda m: _RENAME[m.group(1)], line)


def _rename_paths(value):
    """Every string (and key) that starts with an old folder: the new folder."""
    if isinstance(value, dict):
        return {_rename_paths(k): _rename_paths(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_rename_paths(v) for v in value]
    if _is_path(value):
        return _RENAME[value.partition("/")[0]] + "/" + value.partition("/")[2]
    return value


def _is_path(value) -> bool:
    """A recorded path under an old folder ("course/week-1/x.html"), not prose that
    happens to start with one ("course/ stays prose")."""
    if not isinstance(value, str):
        return False
    head, sep, rest = value.partition("/")
    return bool(sep) and head in _RENAME and bool(rest) and not rest[0].isspace()


def _count_paths(value) -> int:
    if isinstance(value, dict):
        return sum(_count_paths(k) + _count_paths(v) for k, v in value.items())
    if isinstance(value, list):
        return sum(_count_paths(v) for v in value)
    return int(_is_path(value))


def plan(root: Path) -> dict:
    """What the move would do, and anything that stops it."""
    out: dict = {"moves": [], "ignore": [], "state": [], "problems": [], "kept": []}
    readmes = {_folders.NEW[k] for k in _folders.READMES}
    for place in _places(root):
        where = "this course folder" if place == root else f"{place.name}/"
        try:
            _folders.check(place)
        except _folders.MixedFolderNames:
            out["problems"].append(f"{where} already has folders by both the old and the "
                                   "new names")
            continue
        for kind, old in _folders.OLD.items():
            src, dst = place / old, place / _folders.NEW[kind]
            if not src.is_dir():
                continue
            if dst.exists():
                out["problems"].append(f"{dst.relative_to(root)}/ already exists")
            out["moves"].append((src, dst))
            if dst.name in readmes and (src / "README.md").exists():
                out["kept"].append(src / "README.md")
        for name in STATE_FILES:
            path = place / ".canvas" / name
            if path.is_file():
                try:
                    n = _count_paths(json.loads(path.read_text(encoding="utf-8")))
                except ValueError:
                    out["problems"].append(f"{path.relative_to(root)} can't be read")
                    continue
                if n:
                    out["state"].append((path, n))
    for name in IGNORE_FILES:
        path = root / name
        if path.is_file():
            for line in path.read_text(encoding="utf-8").splitlines():
                new = _rename_line(line)
                if new != line:
                    out["ignore"].append((path, line, new))
    if not out["moves"] and not out["problems"]:
        out["problems"].append("this course folder has no folders by the old names, so "
                               "there's nothing to move")
    return out


def _tracked(root: Path, folder: Path) -> bool:
    r = subprocess.run(["git", "ls-files", "--", str(folder.relative_to(root))], cwd=root,
                       capture_output=True, text=True)
    return r.returncode == 0 and bool(r.stdout.strip())


def apply(root: Path, p: dict) -> None:
    for src, dst in p["moves"]:
        if _tracked(root, src):
            subprocess.run(["git", "mv", str(src.relative_to(root)), str(dst.relative_to(root))],
                           cwd=root, check=True, capture_output=True, text=True)
        else:
            os.rename(src, dst)
    for path in sorted({path for path, _, _ in p["ignore"]}):
        text = path.read_text(encoding="utf-8")
        path.write_text("".join(_rename_line(line) for line in text.splitlines(keepends=True)),
                        encoding="utf-8")
    for path, _ in p["state"]:
        data = json.loads(path.read_text(encoding="utf-8"))
        path.write_text(json.dumps(_rename_paths(data), indent=2, default=str), encoding="utf-8")
    readmes = {_folders.NEW[k]: text for k, text in _folders.READMES.items()}
    for _, dst in p["moves"]:
        readme = dst / "README.md"
        if dst.name in readmes and not readme.exists():
            readme.write_text(readmes[dst.name], encoding="utf-8")


def _show(root: Path, p: dict, *, done: bool) -> None:
    verb = "Moved" if done else "Would move"
    for src, dst in p["moves"]:
        print(f"  {verb} {src.relative_to(root)}/ -> {dst.relative_to(root)}/")
    for path, line, new in p["ignore"]:
        print(f"  {path.relative_to(root)}: {line.strip()}  ->  {new.strip()}")
    for path, n in p["state"]:
        print(f"  {path.relative_to(root)}: {n} recorded path(s) to the new folders")
    for path in p["kept"]:
        print(f"  {'Kept' if done else 'Will keep'} the course's own {path.relative_to(root)} "
              "as it is; it may still name the old folders")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter,
                                 epilog=__doc__.split("\n\n", 1)[1])
    ap.add_argument("--apply", action="store_true",
                    help="move the folders (without it, only show what would move)")
    ap.add_argument("--root", type=Path, default=Path("."), help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    root = args.root.resolve()
    p = plan(root)
    if p["problems"]:
        print("Nothing was moved: " + "; ".join(p["problems"]) + ".")
        return 1
    if not args.apply:
        print("The course folder's folders would move to the new names "
              "(nothing in Canvas changes):")
        _show(root, p, done=False)
        print("Run again with --apply to move them.")
        return 0
    apply(root, p)
    print("Moved the course folder's folders to the new names (nothing in Canvas changed):")
    _show(root, p, done=True)
    for place in sorted({dst.parent for _, dst in p["moves"]}):
        if _folders.names(place) != _folders.NEW:
            print(f"Check {place}: it doesn't read as the new names.", file=sys.stderr)
            return 1
    print("Commit the move when you're ready, so the course's history records it.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

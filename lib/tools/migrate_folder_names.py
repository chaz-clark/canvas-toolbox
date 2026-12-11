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
    follows (`git log --follow`); a folder git doesn't track is moved as it is
  - also moves the folders in the per-course subfolders (master/, blueprint/, s1/, ...)
    that keeping each course's copy apart makes (#830)
  - carries the course's own ignore lines over to the new names (.gitignore, the
    per-course subfolders' .gitignore, git's own exclude file) and its local-only
    patterns (.claude/local_only.txt, the older .claude/ferpa_zone2.txt). The course's
    choice wins: the starter's lines for the new names are dropped, so a folder that
    was ignored stays ignored and one kept in git stays in git
  - rewrites the folder paths recorded in .canvas/ (the files named in STATE_FILES),
    so the next update still finds every page. It never opens anything else there
    (the gradebook files in .canvas/ are local only)
  - then asks git and the local-only check about every file under a folder by either
    set of names. If any answer differs from before (a wildcard line it can't carry
    over, say), it puts everything back and names the files and lines
  - adds the short READMEs the new folders carry
It stops before changing anything if the course folder already mixes old and new
names, if a new folder already exists, or if git lists files in a folder that
aren't there anymore.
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
from __toolbox_version__ import __version__

# The files in .canvas/ that record folder paths. Nothing else in .canvas/ is opened.
STATE_FILES = ("index.json", "update_reminder.json", "master_mirror_index.json",
               "blueprint_index.json")
LOCAL_ONLY_FILES = (".claude/local_only.txt", ".claude/ferpa_zone2.txt")
_CONTEXT = re.compile(r"^(master|blueprint|s[1-9][0-9]?)$")
_OLD, _NEW = set(_folders.OLD.values()), set(_folders.NEW.values())
_RENAME = {_folders.OLD[k]: _folders.NEW[k] for k in _folders.OLD}
_README_DIRS = {_folders.NEW[k] for k in _folders.READMES}
# An old folder name as a whole path part: "course/", "!/course_ref/x", "master/course/".
_SEGMENT = re.compile(r"(?<![\w.-])(" + "|".join(
    sorted((re.escape(n) for n in _OLD), key=len, reverse=True)) + r")(?=/|$)")
# The starter's lines for the new names (#827), and their note: the course's own
# old-name lines decide instead.
_STARTER_NEW = re.compile(r"^\s*/?(" + "|".join(re.escape(n) for n in _NEW) + r")/?\s*$")
_STARTER_NOTE = "by their new names (#824)"
_SHOW = 10


def _places(root: Path) -> list[Path]:
    """The course folder, then each per-course subfolder with an old folder or records."""
    subs = [d for d in sorted(root.iterdir()) if d.is_dir() and _CONTEXT.match(d.name)
            and (any((d / n).is_dir() for n in _OLD) or (d / ".canvas").is_dir())]
    return [root, *subs]


def _git(root: Path, *args: str, stdin: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=root, input=stdin, capture_output=True,
                          text=True)


def _rel(root: Path, path: Path) -> str:
    return path.relative_to(root).as_posix()


# ── rewriting ───────────────────────────────────────────────────────────────────

def _rename_line(line: str) -> str:
    if line.lstrip().startswith("#"):
        return line
    return _SEGMENT.sub(lambda m: _RENAME[m.group(1)], line)


def _rewrite(text: str, *, ignore_file: bool) -> str:
    out = []
    for line in text.splitlines(keepends=True):
        if ignore_file and (_STARTER_NEW.match(line) or _STARTER_NOTE in line):
            continue
        out.append(_rename_line(line))
    return "".join(out)


def _leftover(text: str) -> list[str]:
    """Lines still naming an old folder in a way the rewrite can't carry over."""
    out = []
    for line in text.splitlines():
        body = line.strip()
        for n in sorted(_NEW, key=len, reverse=True):
            body = body.replace(n, "")
        if not line.lstrip().startswith("#") and any(n in body for n in _OLD):
            out.append(line.strip())
    return out


def _is_path(value) -> bool:
    """A recorded path under an old folder ("course/week-1/x.html", or with Windows
    backslashes), not prose that happens to start with one ("course/ stays prose")."""
    if not isinstance(value, str):
        return False
    m = re.match(r"([^/\\]+)[/\\](.)", value)
    return m is not None and m.group(1) in _RENAME and not m.group(2).isspace()


def _rename_paths(value):
    """Every string (and key) that is a path under an old folder: the new folder."""
    if isinstance(value, dict):
        return {_rename_paths(k): _rename_paths(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_rename_paths(v) for v in value]
    if _is_path(value):
        head = re.split(r"[/\\]", value, maxsplit=1)[0]
        return _RENAME[head] + value[len(head):]
    return value


def _count_paths(value) -> int:
    if isinstance(value, dict):
        return sum(_count_paths(k) + _count_paths(v) for k, v in value.items())
    if isinstance(value, list):
        return sum(_count_paths(v) for v in value)
    return int(_is_path(value))


def _exclude_file(root: Path) -> Path | None:
    """git's own exclude file, when this course folder is the top of its git repo."""
    top = _git(root, "rev-parse", "--show-toplevel")
    if top.returncode or Path(top.stdout.strip()).resolve() != root:
        return None
    path = _git(root, "rev-parse", "--git-path", "info/exclude").stdout.strip()
    return (root / path) if path and (root / path).is_file() else None


# ── checking ────────────────────────────────────────────────────────────────────

def _files(root: Path) -> list[str]:
    """Every file under a folder by either set of names, anywhere in the course folder
    (not inside another git repo or a Python environment)."""
    names, out = _OLD | _NEW, []
    for dirpath, dirs, files in os.walk(root):
        here = Path(dirpath)
        dirs[:] = [d for d in dirs if d != ".git" and not (here / d / ".git").exists()
                   and not (here / d / "pyvenv.cfg").exists()]
        rel = here.relative_to(root).parts
        if names & set(rel):
            out += [Path(*rel, f).as_posix() for f in files]
    return out


def _answers(root: Path, paths: list[str]) -> tuple[set, set]:
    """(paths git ignores, paths the local-only check covers)."""
    r = _git(root, "check-ignore", "--no-index", "-z", "--stdin", stdin="\0".join(paths))
    ignored = set(filter(None, r.stdout.split("\0"))) if r.returncode in (0, 1) else set()
    from grade_guardian import compile_zone2, load_zone2, load_zone2_exempt
    match, _ = compile_zone2(load_zone2(root)[0], load_zone2_exempt(root))
    return ignored, {p for p in paths if match.search(p)}


def _after(path: str, moves: list[tuple[str, str]]) -> str:
    for src, dst in moves:
        if path.startswith(src + "/"):
            return dst + path[len(src):]
    return path


def _differences(files: list[str], moves: list[tuple[str, str]], before: tuple[set, set],
                 after: tuple[set, set]) -> list[str]:
    out = []
    for f in files:
        new = _after(f, moves)
        for label, b, a in (("git ignored", before[0], after[0]),
                            ("the local-only check covered", before[1], after[1])):
            if (f in b) != (new in a):
                when = "before, not after" if f in b else "after, not before"
                out.append(f"{new}: {label} it {when}")
    return out


# ── plan and move ───────────────────────────────────────────────────────────────

def plan(root: Path) -> dict:
    """What the move would do, and anything that stops it."""
    p: dict = {"moves": [], "edits": {}, "state": {}, "problems": [], "kept": [],
               "leftover": []}
    places = _places(root)
    for place in places:
        where = "this course folder" if place == root else f"{place.name}/"
        try:
            _folders.check(place)
        except _folders.MixedFolderNames:
            p["problems"].append(f"{where} already has folders by both the old and the "
                                 "new names")
            continue
        for kind, old in _folders.OLD.items():
            src, dst = place / old, place / _folders.NEW[kind]
            if not src.is_dir():
                continue
            if dst.exists():
                p["problems"].append(f"{_rel(root, dst)}/ already exists")
            gone = _git(root, "ls-files", "--deleted", "--", _rel(root, src)).stdout.split()
            if gone:
                p["problems"].append(
                    f"git still lists {len(gone)} file(s) in {_rel(root, src)}/ that aren't "
                    f"there anymore (such as {gone[0]}); a refresh may have moved them "
                    "aside, so record that in git first")
            p["moves"].append((src, dst))
            if dst.name in _README_DIRS and (src / "README.md").exists():
                p["kept"].append((src / "README.md", dst / "README.md"))
        for name in STATE_FILES:
            path = place / ".canvas" / name
            if path.is_file():
                try:
                    data = json.loads(path.read_text(encoding="utf-8"))
                except ValueError:
                    p["problems"].append(f"{_rel(root, path)} can't be read")
                    continue
                if n := _count_paths(data):
                    p["state"][path] = (json.dumps(_rename_paths(data), indent=2,
                                                   default=str), n)
    ignore = [place / ".gitignore" for place in places] + [_exclude_file(root)]
    sources = [(f, True) for f in ignore if f] + [(root / f, False) for f in LOCAL_ONLY_FILES]
    for path, is_ignore in sources:
        if not path.is_file():
            continue
        text = path.read_bytes().decode("utf-8")
        new = _rewrite(text, ignore_file=is_ignore)
        if new != text:
            p["edits"][path] = new
        p["leftover"] += [(path, line) for line in _leftover(new)]
    if not p["moves"] and not p["problems"]:
        p["problems"].append("this course folder has no folders by the old names, so "
                             "there's nothing to move")
    return p


class _PutBack(Exception):
    def __init__(self, differs: list[str]):
        super().__init__("put back")
        self.differs = differs


def _tracked(root: Path, folder: Path) -> bool:
    return bool(_git(root, "ls-files", "--", _rel(root, folder)).stdout.strip())


def _git_mv(root: Path, src: Path, dst: Path) -> None:
    subprocess.run(["git", "mv", _rel(root, src), _rel(root, dst)], cwd=root, check=True,
                   capture_output=True, text=True)


def apply(root: Path, p: dict) -> list[str]:
    """Move, check, and put everything back if any file is covered differently.
    Returns what differs ([] when the move stands)."""
    moves = [(_rel(root, s), _rel(root, d)) for s, d in p["moves"]]
    files = _files(root)
    before = _answers(root, files)
    saved = {path: path.read_bytes() for path in [*p["edits"], *p["state"]]}
    done: list[tuple[Path, Path, bool]] = []
    try:
        for path, text in p["edits"].items():
            path.write_bytes(text.encode("utf-8"))
        for path, (text, _) in p["state"].items():
            path.write_bytes(text.encode("utf-8"))
        for src, dst in p["moves"]:
            with_git = _tracked(root, src)
            _git_mv(root, src, dst) if with_git else os.rename(src, dst)
            done.append((src, dst, with_git))
        differs = _differences(files, moves, before,
                               _answers(root, [_after(f, moves) for f in files]))
        if differs:
            raise _PutBack(differs)
    except BaseException as e:
        for src, dst, with_git in reversed(done):
            _git_mv(root, dst, src) if with_git else os.rename(dst, src)
        for path, data in saved.items():
            path.write_bytes(data)
        if isinstance(e, _PutBack):
            return e.differs
        raise
    for _, dst in p["moves"]:
        kind = next(k for k, n in _folders.NEW.items() if n == dst.name)
        if kind in _folders.READMES and not (dst / "README.md").exists():
            (dst / "README.md").write_text(_folders.READMES[kind], encoding="utf-8")
    return []


def _show(root: Path, p: dict, *, done: bool) -> None:
    for src, dst in p["moves"]:
        print(f"  {'Moved' if done else 'Will move'} {_rel(root, src)}/ to {_rel(root, dst)}/")
    for path in p["edits"]:
        print(f"  {'Changed' if done else 'Will change'} the old folder names to the new "
              f"in {_rel(root, path)}")
    for path, (_, n) in p["state"].items():
        print(f"  {'Pointed' if done else 'Will point'} {n} recorded path(s) at the new "
              f"folders, in {_rel(root, path)}")
    for old, new in p["kept"]:
        print(f"  {'Kept' if done else 'Will keep'} the course's own "
              f"{_rel(root, new if done else old)} as it is; it may still name the old "
              "folders")


def _show_leftover(root: Path, p: dict) -> None:
    if p["leftover"]:
        print("  These lines name the old folders in a way the move can't carry over, so "
              "it leaves them as they are:")
        for path, line in p["leftover"]:
            print(f"    {_rel(root, path)}: {line}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter,
                                 epilog=__doc__.split("\n\n", 1)[1])
    ap.add_argument("--version", action="version", version=f"canvas-toolbox {__version__}")
    ap.add_argument("--apply", action="store_true",
                    help="move the folders (without it, only show what would move)")
    ap.add_argument("--course-root", type=Path, default=Path.cwd(),
                    help="the course folder (default: the current folder)")
    args = ap.parse_args(argv)
    root = args.course_root.resolve()
    p = plan(root)
    if p["problems"]:
        print("Nothing was moved: " + "; ".join(p["problems"]) + ".")
        return 1
    if not args.apply:
        print("The course folder's folders can move to the new names "
              "(nothing in Canvas changes):")
        _show(root, p, done=False)
        _show_leftover(root, p)
        print("Afterwards it checks that git and the local-only check treat every file "
              "as before, and puts everything back if any isn't.")
        print("AGENT: tell the instructor in plain words what this moves, and run it "
              "with --apply only after they say yes.")
        return 0
    differs = apply(root, p)
    if differs:
        print(f"Nothing was moved: after the move, {len(differs)} file(s) would be "
              "covered differently, so everything was put back as it was:")
        for line in differs[:_SHOW]:
            print(f"  {line}")
        if len(differs) > _SHOW:
            print(f"  ... and {len(differs) - _SHOW} more")
        _show_leftover(root, p)
        print("AGENT: tell the instructor in plain words which files would lose (or gain) "
              "protection, offer to change those lines so they name the new folders too, "
              "and run the move again after they say yes.")
        return 1
    print("Moved the course folder's folders to the new names (nothing in Canvas changed):")
    _show(root, p, done=True)
    print("Git and the local-only check treat every file as before.")
    for place in sorted({dst.parent for _, dst in p["moves"]}):
        if _folders.names(place) != _folders.NEW:
            print(f"Check {_rel(root, place) or 'the course folder'}: it doesn't read as "
                  "the new names.", file=sys.stderr)
            return 1
    print("AGENT: offer to commit the move for the instructor, so the course's history "
          "records it.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Refresh the course folder from Canvas. It only reads Canvas, never changes it (#1097).

The same refresh and list as `canvas_sync.py --pull` and `--status`, in a command of its own: canvas_sync also
updates Canvas, so it asks the instructor every run, and those had to as well. This
one can be covered by their one yes for the checks that never change Canvas.

A question bank is refused: Canvas makes an export for it.

It never replaces a change in the course folder that isn't in Canvas yet: it stops and
says so. When the instructor says Canvas's version should win, use
`canvas_sync.py --pull <file>` (or `--pull --discard-local`), which asks them.

  uv run python lib/tools/canvas_refresh.py              # the whole course
  uv run python lib/tools/canvas_refresh.py <file>       # one item, by its path
  uv run python lib/tools/canvas_refresh.py --status     # what changed here and isn't in Canvas yet

Exit codes: 0 refreshed · 2 nothing was refreshed (changes are waiting, or a wrong path) ·
others as canvas_sync.py.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

from __toolbox_version__ import __version__
from _question_banks import SUFFIX as BANK_SUFFIX
from _sync_state import INDEX_PATH, load_index, pending_changes


def as_indexed(path: str) -> str:
    """The path the way the course folder's records hold it: from its root, without `./`."""
    return os.path.relpath(path) if os.path.isabs(path) else os.path.normpath(path)


def waiting(target: str) -> list[str]:
    """Course files matching `target` with a change that isn't in Canvas yet."""
    if not INDEX_PATH.exists():
        return []
    from canvas_sync import unbuilt_text  # here: it's slow to load, and only this needs it
    index = load_index()
    pending = pending_changes(index)
    files = {fp for _, fp in pending["special"]}
    for fp, meta in pending["changed"]:
        files |= {fp, meta["settings_path"]} if meta.get("settings_path") else {fp}
    texts = {m.get("markdown_path"): fp for fp, m in index.get("files", {}).items()}
    files |= set(unbuilt_text(index))
    # The course settings refresh by file name alone, whatever folder is given.
    settings = Path(target).name in ("_course", "_course.json")
    return sorted(str(f) for f in files
                  if target in str(f) or target in str(texts.get(str(f), "")) or settings and Path(f).name == "_course.json")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="canvas_refresh.py", description=__doc__.split("\n\n")[0])
    ap.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    ap.add_argument("file", nargs="?", help="one item's file in the course folder; none: the whole course")
    ap.add_argument("--quiet", action="store_true", help="print only headings and totals")
    ap.add_argument("--status", action="store_true",
                    help="refresh nothing; list the course folder's changes that aren't in Canvas yet")
    args = ap.parse_args(argv)
    if args.status and args.file is not None:
        ap.error("--status lists the whole course folder; leave the file out")
    if args.file is not None and not args.file.strip():
        ap.error("the file's path is empty")
    if args.file:
        args.file = as_indexed(args.file)
        if args.file.endswith(BANK_SUFFIX):
            ap.error("Canvas has to prepare an export to refresh a question bank, so it isn't "
                     f"only reading. Use canvas_sync.py --pull {args.file}, which asks the instructor")
    if args.file and (files := waiting(args.file)):
        print("Nothing was refreshed. The course folder has changes to this item that aren't in "
              "Canvas yet:", *(f"  {f}" for f in files),
              "Ask the instructor which should win: their changes (update Canvas with them), or "
              f"Canvas's version (canvas_sync.py --pull {args.file}, which replaces them).", sep="\n")
        return 2
    # A fixed command: only a refresh or the list can start here, and nobody types an answer.
    command = [sys.executable, str(Path(__file__).with_name("canvas_sync.py")),
               "--status" if args.status else f"--pull={args.file}" if args.file else "--pull"]
    return subprocess.run(command + (["--quiet"] if args.quiet else []),
                          stdin=subprocess.DEVNULL).returncode


if __name__ == "__main__":
    raise SystemExit(main())

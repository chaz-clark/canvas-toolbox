#!/usr/bin/env python3
"""Save a point-in-time snapshot of the course as ONE local zip.

The zip holds:
  canvas/course.imscc   Canvas's own Common Cartridge export (restorable by Canvas import)
  local/<dir>/...       the local mirror folder (default `course/`), if present
  SNAPSHOT.json         course id, timestamp, toolkit version, file counts

Nothing in the course changes, but asking Canvas for the export creates an export
there (as export_imscc does), so every run asks the instructor first. Local-only
files (the built-in list + `.claude/local_only.txt`) are never added to the zip.

Usage:
    uv run python lib/tools/cb_snapshot.py
    uv run python lib/tools/cb_snapshot.py --no-canvas
"""
from __future__ import annotations

import argparse
import _folders  # #826: the course folder's folders, old names or new
import json
import os
import sys
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path

try:
    from _env_loader import load_env, force_utf8_console
    load_env()
except ImportError:
    force_utf8_console = lambda: None  # noqa: E731

from __toolbox_version__ import __version__
from export_imscc import export_course
from grade_guardian import compile_zone2, load_zone2, load_zone2_exempt

# Asking Canvas for the course export creates an export in Canvas (as export_imscc
# does), so every run asks the instructor first (#413); --no-canvas runs ask too.
WRITES_ON_EVERY_RUN = True

DEFAULT_OUTPUT_DIR = "snapshots"
DEFAULT_LOCAL_DIR = str(_folders.folder("canvas"))


def collect_local_files(local_dir: Path, course_root: Path) -> tuple[list[Path], int]:
    """(files safe to include, count skipped as local only). Paths are checked
    relative to the course root with a leading slash, so a folder pattern anchored
    by one (`/submissions_raw/`) matches at the top level too."""
    entries, _ = load_zone2(course_root)
    path_re, _ = compile_zone2(entries, load_zone2_exempt(course_root))
    keep, skipped = [], 0
    for p in sorted(local_dir.rglob("*")):
        if not p.is_file() or p.is_symlink():
            continue
        if path_re.search("/" + p.relative_to(course_root).as_posix()):
            skipped += 1
        else:
            keep.append(p)
    return keep, skipped


def build_snapshot(course_id: str, imscc: Path | None, local_dir: Path | None,
                   output_dir: Path, course_root: Path, now: datetime | None = None) -> Path:
    """Write the zip and return its path. `imscc` / `local_dir` may each be None."""
    now = now or datetime.now(timezone.utc)
    output_dir.mkdir(parents=True, exist_ok=True)
    # A per-directory `*` ignore ships with the directory, so snapshots can't be
    # committed even if the root .gitignore predates this tool. A folder outside
    # the course folder (one the instructor chose) gets only the zip.
    gi = output_dir / ".gitignore"
    if output_dir.resolve().is_relative_to(course_root.resolve()) and not gi.exists():
        gi.write_text("*\n", encoding="utf-8")

    out = output_dir / f"course-{course_id}-{now.strftime('%Y-%m-%d-%H%M%S')}.zip"
    files, skipped = ([], 0)
    if local_dir is not None:
        files, skipped = collect_local_files(local_dir, course_root)

    meta = {
        "course_id": course_id,
        "created_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "toolkit_version": __version__,
        "canvas_export": bool(imscc),
        "local_dir": local_dir.name if local_dir else None,
        "local_files": len(files),
        "local_files_skipped_local_only": skipped,
    }
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("SNAPSHOT.json", json.dumps(meta, indent=2) + "\n")
        if imscc:
            z.write(imscc, "canvas/course.imscc")
        for f in files:
            z.write(f, f"local/{local_dir.name}/{f.relative_to(local_dir).as_posix()}")
    return out


def main() -> int:
    force_utf8_console()
    ap = argparse.ArgumentParser(description="Save a local zip snapshot of the course.")
    ap.add_argument("--version", action="version", version=f"canvas-toolbox {__version__}")
    ap.add_argument("--output-dir", type=Path, default=Path(DEFAULT_OUTPUT_DIR),
                    help=f"Where to save the zip (default: ./{DEFAULT_OUTPUT_DIR}/, self-ignored by git)")
    ap.add_argument("--no-local", action="store_true", help="Canvas export only")
    ap.add_argument("--no-canvas", action="store_true", help="Local files only (works offline)")
    args = ap.parse_args()
    _folders.check()  # #826: stop before anything if old and new folder names mix

    if args.no_local and args.no_canvas:
        print("Nothing to save: leaving out both the Canvas export and the course files "
              "leaves an empty snapshot.", file=sys.stderr)
        return 1

    course_id = os.environ.get("CANVAS_COURSE_ID", "")
    token = os.environ.get("CANVAS_API_TOKEN", "")
    base_url = os.environ.get("CANVAS_BASE_URL", "").strip().rstrip("/")
    if not course_id:
        print("This course folder doesn't say which course it is (CANVAS_COURSE_ID in "
              "its .env), so I stopped before saving anything.", file=sys.stderr)
        return 1
    if not args.no_canvas and not (token and base_url):
        print("No Canvas token is set up on this computer, so I can't ask Canvas for the "
              "course export. Set up the token first, or save the course files only "
              "(--no-canvas).", file=sys.stderr)
        return 1

    local_dir = None
    if not args.no_local:
        if Path(DEFAULT_LOCAL_DIR).is_dir():
            local_dir = Path(DEFAULT_LOCAL_DIR).resolve()
        elif args.no_canvas:
            print(f"There's no {Path(DEFAULT_LOCAL_DIR)}/ folder here, so there are no course files "
                  "to save.", file=sys.stderr)
            return 1
        else:
            print(f"Note: there's no {Path(DEFAULT_LOCAL_DIR)}/ folder here, so the snapshot will hold "
                  "the Canvas export only.")

    with tempfile.TemporaryDirectory() as tmp:
        imscc = None
        if not args.no_canvas:
            imscc = Path(tmp) / "course.imscc"
            if not export_course(course_id, imscc, base_url, token):
                print("Canvas didn't finish the course export, so no snapshot was saved. "
                      "Try again in a few minutes.", file=sys.stderr)
                return 1
        out = build_snapshot(course_id, imscc, local_dir, args.output_dir, Path.cwd().resolve())

    print(f"\n✓ Snapshot saved: {out}  ({out.stat().st_size:,} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

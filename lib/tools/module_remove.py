#!/usr/bin/env python3
"""Remove one whole module from a course; the work in it stays in the course (#1031).

Finds the module by its exact title (or ID) and stops unless exactly one matches. The
assignments, quizzes, pages, discussions and files in it stay in the course, outside this
module. A text header, link or external tool in it has nothing behind it, so it's deleted
with the module; the preview counts those.

It refuses a module with its own Assign to: without the module, Canvas gives its work to
every student (L74). Set Assign to on each item, clear the module's in Canvas, then run it.

A module can also keep its work closed: while it's unpublished, until its unlock date, or until
its prerequisites are met. Without it, published work in it may open to students (L37), and so
may a later module that required this one. The preview says when that applies.

Preview by default; --apply removes the module and reads the course back: the module is gone
and what was in it is still there.

  uv run python lib/tools/module_remove.py --module "Week 9 (old)"
  uv run python lib/tools/module_remove.py --module "Week 9 (old)" --apply

A removed module can't be brought back with the toolkit. After using it in a course folder,
refresh from Canvas (canvas_refresh.py), then run course_quality_check.py.

EXIT CODES
  0  preview printed, or the module is gone
  1  not done, or unsure
  2  not tried: no single match, the module's own Assign to, or Canvas couldn't be read
"""
from __future__ import annotations

import argparse
import os
import sys
from collections import Counter
from datetime import datetime, timezone

import requests

try:
    from _env_loader import force_utf8_console, load_env
    load_env()
except ImportError:  # pragma: no cover
    def force_utf8_console() -> None:
        pass

import _canvas_retry as _cr
import module_item_move as mim
from _write_flag import add_write_flag

try:
    from __toolbox_version__ import __version__
except ImportError:  # pragma: no cover
    __version__ = "0.0.0+unknown"


def own_assign_to(api: str, module_id: int) -> bool:
    """Whether the module has its own Assign to. A Canvas without that feature answers 404."""
    r = mim._request("GET", f"{api}/modules/{module_id}/assignment_overrides")
    if r.status_code == 404:
        return False
    r.raise_for_status()
    return bool(r.json())


def _ahead(when: str | None) -> bool:
    return when is not None and datetime.fromisoformat(when.replace("Z", "+00:00")) > datetime.now(timezone.utc)


def main(argv: list[str] | None = None) -> int:
    force_utf8_console()
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--version", action="version", version=f"canvas-toolbox {__version__}")
    ap.add_argument("--module", required=True, help="exact title or ID of the module to remove")
    ap.add_argument("--course-id", default=None, help="defaults to $CANVAS_COURSE_ID")
    add_write_flag(ap, "--apply", action="store_true", help="remove the module and read the course back")
    ap.add_argument("--allow-enrolled", action="store_true",
                    help="change a course with students: after a plain yes to the "
                         "question the preview prints, for this change only")
    args = ap.parse_args(argv)
    course_id = (args.course_id or os.environ.get("CANVAS_COURSE_ID", "")).strip()
    if not mim.BASE_URL or not mim.TOKEN or not course_id or not args.module.strip():
        print("⛔ Not tried. The module's title, or Canvas connection or course settings, are missing.",
              file=sys.stderr)
        return 2
    api = f"{mim.BASE_URL}/api/v1/courses/{course_id}"
    mim.guard.enforce(base_url=mim.BASE_URL, headers=mim._headers(), course_id=course_id,
                      mode="write" if args.apply else "preview", allow_override=args.allow_enrolled,
                      label="module removal")
    try:
        modules = mim._all(f"{api}/modules")
        module = mim._one(mim._find_module(modules, args.module), f"module matching {args.module!r}",
                          f"course {course_id}")
        if module is None:
            return 2
        items = mim._all(f"{api}/modules/{module['id']}/items")
        if own_assign_to(api, module["id"]):
            print(f"⛔ Not tried. The module {module.get('name')!r} has its own Assign to. Without the module, "
                  "Canvas would give its work to every student. Set Assign to on each item in it and clear "
                  "the module's in Canvas first. Nothing was changed.")
            return 2
        # What's behind the items now; something already missing isn't this removal's doing.
        behind = {p: i for i in items if (p := mim._content_path(i))}
        there = [p for p in behind if mim._content_exists(api, p)]
    except (requests.RequestException, ValueError, KeyError) as exc:
        print(f"⛔ Not tried. Canvas couldn't confirm the module and what's in it ({type(exc).__name__}). "
              "Nothing was changed.", file=sys.stderr)
        return 2

    print(f"Course: {course_id}\nModule: {module.get('name')} (module {module['id']}"
          f"{'' if module.get('published') else ', unpublished'}), {len(items)} item(s)")
    stay = Counter(mim._type_word(i) for i in items if mim._content_path(i))
    go = Counter(mim._type_word(i) for i in items if not mim._content_path(i))
    if stay:
        print("Stays in the course, outside this module: " + ", ".join(f"{n} {w}" for w, n in stay.items()))
    if go:
        print("Deleted with the module: " + ", ".join(f"{n} {w}" for w, n in go.items()))
    needs = [m.get("name") for m in modules if module["id"] in (m.get("prerequisite_module_ids") or [])]
    if needs:
        print("No longer a prerequisite of: " + ", ".join(map(str, needs)))
    locks = [why for held, why in (
        (not module.get("published"), "it's unpublished"),
        (_ahead(module.get("unlock_at")), f"it's locked until {module.get('unlock_at')}"),
        (module.get("prerequisite_module_ids"), "it has prerequisites"),
        (module.get("require_sequential_progress"), "its items must be done in order")) if held]
    if locks and stay:
        print(f"⚠️ This module may be what keeps its work closed: {', '.join(locks)}. Once it's removed, "
              "students may be able to open any published work in it. Unpublish or lock that work first if "
              "they shouldn't.")
    if not args.apply:
        print("Preview only. --apply removes this module. It can't be brought back.")
        return 0

    try:
        refused = mim._request("DELETE", f"{api}/modules/{module['id']}").status_code
    except (requests.RequestException, _cr.UnsureWrite):
        refused = 0  # it may have landed: the reading below says
    try:
        gone = all(m.get("id") != module["id"] for m in mim._all(f"{api}/modules"))
        missing = [p for p in there if not mim._content_exists(api, p)] if gone else []
    except (requests.RequestException, ValueError, KeyError) as exc:
        print(f"⚠️ Unsure. Canvas couldn't be read back ({type(exc).__name__}). Check the course in Canvas "
              "before trying again.", file=sys.stderr)
        return 1
    if not gone:
        print("⛔ Not done. Canvas still shows the module"
              + (f" (HTTP {refused})." if refused >= 400 else "."), file=sys.stderr)
        return 1
    if missing:
        print(f"⚠️ Unsure. The module is gone, but Canvas no longer shows {len(missing)} thing(s) that were in "
              "it: " + ", ".join(repr(behind[p].get("title")) for p in missing) + ". Check the course in Canvas.",
              file=sys.stderr)
        return 1
    print(f"Done. Canvas no longer shows the module {module.get('name')}"
          + (", and the work it held is still in the course." if there else "."))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())

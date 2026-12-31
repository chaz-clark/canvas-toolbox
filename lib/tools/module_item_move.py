#!/usr/bin/env python3
"""Move a module item within its module or to another one, or remove it from its module.

Finds the item by its exact title inside one module (``--from-module``, a module
title or ID). ``--to-module`` moves that same item to another module in the same
course; ``--position`` places it there, counting from 1 as the module shows. With the
same module in both and ``--position``, the item moves within its module, and the other
items keep their order (#1114). ``--remove`` takes the item out of the
module; the page, assignment, quiz, discussion or file it points to stays in the
course. A text header, link or external tool has nothing behind it, so removing
it deletes it; the preview says so.

Preview by default; ``--apply`` makes the change. It stops, changing nothing, unless
exactly one item has that title in that module. Every change is read back: after a
move the item is in the target module, in its place, and not in the source; after a removal it is
gone from the module and the content it pointed to is still in the course.

After using it in a course folder, refresh from Canvas
(``canvas_sync.py --pull``) so the course folder shows the new module layout, then
run ``course_quality_check.py``.
"""
from __future__ import annotations

import argparse
import os
import sys

import requests

try:
    from _env_loader import force_utf8_console, load_env
    load_env()
except ImportError:  # pragma: no cover
    def force_utf8_console() -> None:
        pass

import _canvas_retry as _cr
import canvas_course_guard as guard
from _write_flag import add_write_flag

try:
    from __toolbox_version__ import __version__
except ImportError:  # pragma: no cover
    __version__ = "0.0.0+unknown"

BASE_URL = os.environ.get("CANVAS_BASE_URL", "").strip().rstrip("/")
if BASE_URL and not BASE_URL.startswith("http"):
    BASE_URL = "https://" + BASE_URL
TOKEN = os.environ.get("CANVAS_API_TOKEN", "")
TIMEOUT = 30

# Module item types whose content lives outside the module, and where to read it.
CONTENT_PATHS = {
    "Assignment": "assignments/{content_id}",
    "Quiz": "quizzes/{content_id}",
    "Discussion": "discussion_topics/{content_id}",
    "File": "files/{content_id}",
    "Page": "pages/{page_url}",
}

# Canvas's module item types in the glossary's words.
TYPE_WORDS = {
    "SubHeader": "text header", "ExternalUrl": "link", "ExternalTool": "external tool",
    "Page": "page", "WikiPage": "page", "Quiz": "quiz", "Assignment": "assignment",
    "Discussion": "discussion", "File": "file",
}


def _headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {TOKEN}"}


def _request(method: str, url: str, *, params=None, data=None):
    return _cr.request(method, url, headers=_headers(), params=params, data=data,
                       timeout=TIMEOUT, client=requests)


def _all(url: str, params: dict | None = None) -> list[dict]:
    found: list[dict] = []
    next_url = url
    next_params: dict | None = {**(params or {}), "per_page": 100}
    seen: set[str] = set()
    while next_url and next_url not in seen:
        seen.add(next_url)
        response = _request("GET", next_url, params=next_params)
        response.raise_for_status()
        page = response.json()
        if not isinstance(page, list):
            raise ValueError("Canvas returned a list in an unexpected format")
        found.extend(page)
        next_url = (response.links or {}).get("next", {}).get("url")
        next_params = None
    return found


def _find_module(modules: list[dict], ref: str) -> list[dict]:
    """Modules matching ``ref``: by ID when it is one, otherwise by exact title."""
    ref = ref.strip()
    if ref.isdigit():
        by_id = [m for m in modules if str(m.get("id")) == ref]
        if by_id:
            return by_id
    return [m for m in modules if (m.get("name") or "").strip() == ref]


def _type_word(item: dict) -> str:
    kind = item.get("type") or ""
    return TYPE_WORDS.get(kind, kind or "item")


def _content_path(item: dict) -> str | None:
    """Course-relative API path of the content an item points to, or None when the
    item has nothing behind it (a text header, a link, an external tool)."""
    template = CONTENT_PATHS.get(item.get("type") or "")
    if not template:
        return None
    if item.get("type") == "Page":
        return template.format(page_url=item["page_url"]) if item.get("page_url") else None
    return template.format(content_id=item["content_id"]) if item.get("content_id") else None


def _content_exists(api: str, path: str) -> bool:
    response = _request("GET", f"{api}/{path}")
    if response.status_code == 404:
        return False
    response.raise_for_status()
    body = response.json()
    return not (isinstance(body, dict) and body.get("workflow_state") == "deleted")


def canvas_position(others: list[dict], place: int) -> int:
    """What to send Canvas so an item lands at `place` among `others`. Canvas's own numbers
    keep gaps where items were deleted, so it's the number of the item now there, not
    `place` itself (#1114; checked against Canvas's insert_at)."""
    if place <= len(others):
        return others[place - 1].get("position") or place
    return (others[-1].get("position") or len(others)) + 1 if others else 1


def place_words(others: list[dict], place: int) -> str:
    """Where `place` is, by the items around it: the instructor's check on a number."""
    after = f"after {others[place - 2].get('title')!r}" if place > 1 else ""
    before = f"before {others[place - 1].get('title')!r}" if place <= len(others) else ""
    return " and ".join(w for w in (after, before) if w) or "the only item"


def _one(found: list[dict], what: str, where: str) -> dict | None:
    if len(found) == 1:
        return found[0]
    print(f"⛔ Not tried. Expected one {what} in {where}; found {len(found)}. "
          "Nothing was changed.")
    return None


def main(argv: list[str] | None = None) -> int:
    force_utf8_console()
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version=f"canvas-toolbox {__version__}")
    ap.add_argument("--title", required=True, help="exact title of the module item")
    ap.add_argument("--from-module", required=True, help="title or ID of the module it is in now")
    where = ap.add_mutually_exclusive_group(required=True)
    where.add_argument("--to-module", help="title or ID of the module to move it to")
    where.add_argument("--remove", action="store_true",
                       help="take the item out of the module; its content stays in the course")
    ap.add_argument("--position", type=int, default=None,
                    help="place in the target module, counting from 1 (with --to-module); with the "
                         "module it is in now, moves it within that module")
    ap.add_argument("--course-id", default=None, help="defaults to $CANVAS_COURSE_ID")
    add_write_flag(ap, "--apply", action="store_true",
                   help="make the previewed change in Canvas and read it back")
    ap.add_argument("--allow-enrolled", action="store_true",
                    help="change a course with students: after a plain yes to the "
                         "question the preview prints, for this change only")
    args = ap.parse_args(argv)
    if not args.title.strip() or not args.from_module.strip() or (
            args.to_module is not None and not args.to_module.strip()):
        print("⛔ Not tried. The item title and module names can't be empty. Nothing was changed.",
              file=sys.stderr)
        return 2
    if args.position is not None and (args.remove or args.position < 1):
        print("⛔ Not tried. --position is a place counting from 1, used with --to-module. "
              "Nothing was changed.", file=sys.stderr)
        return 2
    course_id = (args.course_id or os.environ.get("CANVAS_COURSE_ID", "")).strip()
    if not BASE_URL or not TOKEN or not course_id:
        print("⛔ Not tried. Canvas connection or course settings are missing.", file=sys.stderr)
        return 2
    api = f"{BASE_URL}/api/v1/courses/{course_id}"
    guard.enforce(base_url=BASE_URL, headers=_headers(), course_id=course_id,
                  mode="write" if args.apply else "preview",
                  allow_override=args.allow_enrolled, label="module item move")
    try:
        modules = _all(f"{api}/modules")
        source = _one(_find_module(modules, args.from_module),
                      f"module matching {args.from_module!r}", f"course {course_id}")
        if source is None:
            return 2
        target = None
        if args.to_module is not None:
            target = _one(_find_module(modules, args.to_module),
                          f"module matching {args.to_module!r}", f"course {course_id}")
            if target is None:
                return 2
            if target["id"] == source["id"] and args.position is None:
                print("⛔ Not tried. From and to are the same module. To move the item within "
                      "it, say where with --position. Nothing was changed.")
                return 2
        items = _all(f"{api}/modules/{source['id']}/items")
        item = _one([i for i in items if (i.get("title") or "").strip() == args.title.strip()],
                    f"item titled {args.title!r}", f"module {source.get('name')!r}")
        if item is None:
            return 2
        within = target is not None and target["id"] == source["id"]
        others: list[dict] = []
        if target is not None and args.position:
            others = [i for i in (items if within else _all(f"{api}/modules/{target['id']}/items"))
                      if i["id"] != item["id"]]
            if args.position > len(others) + 1:
                print(f"⛔ Not tried. With this item, module {target.get('name')!r} has "
                      f"{len(others) + 1} item(s), so there is no position {args.position}. "
                      "Nothing was changed.")
                return 2
        content_path = _content_path(item)
        if args.remove and content_path and not _content_exists(api, content_path):
            print("⛔ Not tried. Canvas doesn't show the content this item points to, so removing the "
                  "item could leave nothing behind. Nothing was changed.")
            return 2
    except (requests.RequestException, ValueError, KeyError) as exc:
        print(f"⛔ Not tried. Canvas couldn't confirm the modules and the item "
              f"({type(exc).__name__}). "
              "Nothing was changed.", file=sys.stderr)
        return 2

    print(f"Course: {course_id}\nItem: {item.get('title')} ({_type_word(item)}, item {item['id']})")
    print(f"From module: {source.get('name')} (module {source['id']})")
    if within:
        now = items.index(item) + 1
        if now == args.position:
            print(f"It is already at position {now}. Nothing to change.")
            return 0
        print(f"Change: move it within this module, from position {now} to position "
              f"{args.position}, {place_words(others, args.position)}")
    elif target is not None:
        place = (f", at position {args.position}, {place_words(others, args.position)}" if args.position
                 else "; Canvas chooses its place, and the result says where")
        print(f"Change: move it to module {target.get('name')} (module {target['id']}){place}")
    else:
        print("Change: remove it from this module")
        if content_path:
            print(f"The {_type_word(item)} it points to stays in the course.")
        else:
            print(f"A {_type_word(item)} has nothing behind it: removing it deletes it.")
    if not args.apply:
        print("Preview only. --apply makes this change.")
        return 0

    item_url = f"{api}/modules/{source['id']}/items/{item['id']}"
    try:
        if target is not None:
            form = {} if within else {"module_item[module_id]": target["id"]}
            if args.position:
                sent = items if within else others
                form["module_item[position]"] = canvas_position(sent, args.position)
            response = _request("PUT", item_url, data=form)
        else:
            response = _request("DELETE", item_url)
        # A repeated DELETE that had already landed answers 404; the read-back decides.
        if response.status_code >= 400 and not (target is None and response.status_code == 404):
            print(f"⛔ Not done. Canvas refused the change (HTTP {response.status_code}). "
                  "Nothing was changed.", file=sys.stderr)
            return 1
        in_source = [i for i in _all(f"{api}/modules/{source['id']}/items")
                     if i.get("id") == item["id"]]
        if target is not None:
            after = [i.get("id") for i in _all(f"{api}/modules/{target['id']}/items")]
            in_target = [i for i in after if i == item["id"]]
            content_kept = True
        else:
            in_target = []
            content_kept = _content_exists(api, content_path) if content_path else True
    except (requests.RequestException, ValueError, KeyError) as exc:
        print(f"⚠️ Unsure. Canvas did not confirm the change ({type(exc).__name__}). Check the "
              "module in Canvas before trying again.", file=sys.stderr)
        return 1

    if target is not None:
        if (in_source and not within) or len(in_target) != 1:
            print("⚠️ Unsure. Canvas read-back doesn't show the item in only the target module. "
                  "Check both modules in Canvas before trying again.", file=sys.stderr)
            return 1
        position = after.index(item["id"]) + 1
        if args.position and position != args.position:
            print(f"⚠️ Not done as asked. Canvas shows the item at position "
                  f"{position}, not {args.position}. Check its place in the module in Canvas.",
                  file=sys.stderr)
            return 1
        if args.position and [i for i in after if i != item["id"]] != [i["id"] for i in others]:
            print(f"⚠️ The item is at position {position}, but the module's other items aren't "
                  "the same or in the same order as before. Check the module in Canvas.",
                  file=sys.stderr)
            return 1
        if within:
            print(f"Done. Canvas shows the item at position {position} in module "
                  f"{target.get('name')}, and the other items in the same order.")
            return 0
        print(f"Done. Canvas shows the item in module {target.get('name')} at position "
              f"{position}, and no longer in module {source.get('name')}.")
        return 0
    if in_source:
        print("⚠️ Unsure. Canvas still shows the item in the module. Check the module in "
              "Canvas before trying again.", file=sys.stderr)
        return 1
    if not content_kept:
        print("⚠️ Unsure. The item is out of the module, but Canvas no longer shows the "
              "content it pointed to. Check the course in Canvas.", file=sys.stderr)
        return 1
    kept = " The content it pointed to is still in the course." if content_path else ""
    print(f"Done. Canvas shows the item gone from module {source.get('name')}.{kept}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())

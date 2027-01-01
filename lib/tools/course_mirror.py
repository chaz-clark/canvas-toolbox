"""
course_mirror.py  —  ONE-OFF UTILITY

Push content from the local course/ folder (sourced from CANVAS_COURSE_ID)
into a second Canvas course (MASTER_COURSE_ID), making it a mirror.

This is the reverse of what blueprint_sync does for the Blueprint, applied to
a regular course. Same title-based matching, same content push (body, dates,
points, published state), same module structure sync (published, prerequisites).

Usage:
    uv run python tools/course_mirror.py --pull    # map MASTER_COURSE_ID item IDs
    uv run python tools/course_mirror.py --status  # show coverage
    uv run python tools/course_mirror.py --preview # list every change --update would make; sends nothing
    uv run python tools/course_mirror.py --update  # update MASTER_COURSE_ID from course/

The preview runs the update's own steps with the sending left out (`_send`), and follows each new page into its module, so it can't miss
a change. One line each: `UPDATE <type> <title> (<what differs>)`, `CREATE <type> <title>`,
`SAME <type> <title>`, `SKIP <type> <title>: <why>`. It exits 0 with a plan, and 1 when it
couldn't read everything the plan needs. The update never deletes anything.

It can't fill a course from scratch: it creates only pages, in modules the second course already has,
and only once at least one item in those modules has a title from this folder. Until then every step
says there's nothing to match and exits 1.

Env vars required:
    CANVAS_API_TOKEN, CANVAS_BASE_URL, CANVAS_COURSE_ID (source), MASTER_COURSE_ID (target)
"""

import argparse
import contextlib
import functools
import io
import _assign_to_limit
import _folders  # #826: the course folder's folders, old names or new
import _module_state
import _saved_match
from _typed_answer import typed_answer
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import _canvas_retry as _cr  # a dropped connection never ends a run partway (#445)
import requests
from requests import RequestException

from _update_flag import add_update_flag, note_old_flag  # --update / --push (#493)

from canvas_pages import page_in_module, upsert_page
from __toolbox_version__ import __version__
from canvas_course_guard import enforce as _course_guard

try:
    from _env_loader import load_env, force_utf8_console
    load_env()
except ImportError:
    def force_utf8_console() -> None:
        pass  # No-op if _env_loader not available

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

TOKEN = os.environ.get("CANVAS_API_TOKEN", "")
_raw = os.environ.get("CANVAS_BASE_URL", "").strip().rstrip("/")
BASE = ("https://" + _raw) if _raw and not _raw.startswith("http") else _raw
SOURCE_ID = os.environ.get("CANVAS_COURSE_ID", "")
TARGET_ID = os.environ.get("MASTER_COURSE_ID", "")

COURSE_DIR = _folders.folder("canvas")
MASTER_INDEX = Path(".canvas/index.json")
MIRROR_INDEX = Path(".canvas/master_mirror_index.json")

NO_PUSH_TYPES = {"NewQuiz", "ExternalTool", "ExternalUrl", "ContextModuleSubHeader", "SubHeader"}
MODULE_ONLY = {"ExternalTool", "ExternalUrl", "SubHeader", "ContextModuleSubHeader", "File"}  # in the module, never in the index


def _check_env():
    missing = [v for v in ("CANVAS_API_TOKEN", "CANVAS_BASE_URL", "CANVAS_COURSE_ID", "MASTER_COURSE_ID")
               if not os.environ.get(v)]
    if missing:
        print(f"ERROR: Missing env vars: {', '.join(missing)}")
        sys.exit(1)


# ---------------------------------------------------------------------------
# API helpers
# ---------------------------------------------------------------------------

def _h():
    return {"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"}


def _get(endpoint, params=None):
    url = f"{BASE}/api/v1{endpoint}"
    results = []
    while url:
        r = _cr.request("GET", url, headers=_h(), params=params, timeout=20, client=requests)
        if r.status_code >= 400:
            return None
        data = r.json()
        if isinstance(data, list):
            results.extend(data)
        else:
            return data
        url = None
        for part in r.headers.get("Link", "").split(","):
            if 'rel="next"' in part:
                url = part.split(";")[0].strip().strip("<>")
        params = None
    return results


# The preview's lines while one is being made; None in every other run.
_plan: list[str] | None = None
_skipped_modules: list[str] = []

_WORDS = {"body": "text", "description": "text", "message": "text", "syllabus_body": "text",
          "points_possible": "points", "due_at": "due date", "lock_at": "available until",
          "unlock_at": "available from", "delayed_post_at": "available from", "position": "order",
          "grading_standard_id": "grading scheme", "prerequisite_module_ids": "prerequisite",
          "show_announcements_on_home_page": "announcements on the home page: off",
          "only_visible_to_overrides": "Assign to"}


# What the preview has "created" so far: {address: what reading it would now give}. A later step
# sees a new page as the update would: a second page with its title replaces it, and it moves the
# other items of its module down.
_made: dict[str, list[dict]] = {}


class _Unsent:
    """What a preview's step gets instead of Canvas's answer, so the next step goes on."""
    status_code, text = 200, ""
    headers: dict = {}

    def __init__(self, data: dict | list):
        self.data = data

    def json(self):
        return self.data


def _fields(kwargs: dict) -> dict:
    """The fields a request sends: from its JSON (`{"quiz": {...}}`) or its form (`quiz[due_at]`)."""
    sent = kwargs.get("json")
    if sent is not None:
        inner = list(sent.values())
        return inner[0] if len(inner) == 1 and isinstance(inner[0], dict) else sent
    return {k.split("[")[1].rstrip("]"): [v] if k.endswith("[]") else v for k, v in kwargs["data"].items()
            if "skip_content_tags" not in k}


def _same(a, b) -> bool:
    def plain(v):
        if isinstance(v, bool):
            return str(v).lower()
        if isinstance(v, (int, float)):
            return float(v)
        return [str(x) for x in v] if isinstance(v, list) else "" if v is None else str(v).strip()
    return plain(a) == plain(b)


def _send(kind: str, title: str, method: str, url: str, now: dict | None = None, **kwargs):
    """Every change goes through here. In a preview nothing is sent: it's compared with what
    Canvas has (`now`, or read from the same address) and written down as a line."""
    path = url.split("/api/v1", 1)[-1]
    if _plan is None or method == "GET":
        r = _cr.answer(method, url, client=requests, **kwargs)
        return _Unsent(r.json() + _made[path]) if path in _made and r.status_code < 400 else r
    sent = _fields(kwargs)
    if method == "POST":
        _plan.append(f"CREATE {kind} {title}")
        new = {"title": title, "url": f"new-page-{len(_plan)}", **sent}
        _made.setdefault(path, []).append(new)
        if kind == "Page":
            _made[f"{path}/{new['url']}"] = [new]
        return _Unsent(new)
    if now is None and path == f"/courses/{TARGET_ID}":
        course, settings = _get(path, {"include[]": "syllabus_body"}), _get(f"{path}/settings")
        now = {**course, **settings} if course and settings else None
    elif now is None:
        now = _made[path][0] if path in _made else _get(path)
    if not now:
        raise _Unread(f"{kind} {title} couldn't be read. If it was deleted there, run --pull again")
    changed = list(dict.fromkeys(_WORDS.get(k, k) for k, v in sent.items() if not _same(v, now.get(k))))
    _plan.append(f"UPDATE {kind} {title} ({', '.join(changed)})" if changed else f"SAME {kind} {title}")
    if path in _made:
        _made[path][0].update(sent)
    return _Unsent(now)


class _Unread(RequestException):
    """Something a preview needs couldn't be read, so there's no preview."""


def _needs(what: str) -> None:
    """A preview stops at what it couldn't read; the update goes on and counts it as failed."""
    if _plan is not None:
        raise _Unread(f"{what} couldn't be read")


def _with_new_items(modules: list[dict]) -> list[dict]:
    """The target's modules as they'd be with the preview's new pages in them, each first."""
    for module in modules:
        for new in _made.get(f"/courses/{TARGET_ID}/modules/{module['id']}/items", []):
            moved = [{**i, "position": (i.get("position") or 0) + 1} for i in module.get("items", [])]
            page = (_made.get(f"/courses/{TARGET_ID}/pages/{new['page_url']}") or [{"published": True}])[0]
            module["items"] = [{**new, "id": "new", "published": page.get("published")}, *moved]
    return modules


def _skip(kind: str, title: str, why: str) -> None:
    if _plan is not None:
        _plan.append(f"SKIP {'New Quiz' if kind == 'NewQuiz' else kind} {title}: {why}")
    elif kind == "module":
        _skipped_modules.append(f"{title}: {why}")


def _put(kind, title, endpoint, payload):
    r = _send(kind, title, "PUT", f"{BASE}/api/v1{endpoint}", headers=_h(), json=payload, timeout=20)
    if r.status_code >= 400:
        return {"error": r.text[:300]}
    try:
        return r.json() or {"ok": True}
    except Exception:
        return {"ok": True}


def _slug(text):
    text = text.lower()
    text = re.sub(r"[^\w\s-]", "", text)
    text = re.sub(r"[\s_]+", "-", text)
    return re.sub(r"-+", "-", text).strip("-")[:80]


def _load(path):
    return json.loads(path.read_text()) if path.exists() else {}


def _confirm_module_match(master_title: str, candidates: list, context: str = "") -> dict | None:
    """
    Exact-match-first module resolver with user confirmation for ambiguous cases.

    - If exactly one exact slug match: return it silently.
    - If duplicate exact matches (same slug, multiple modules): print warning, require user to pick.
    - If no exact match: print candidates (if any), SKIP — never auto-apply fuzzy match.
    - Returns the matched module dict or None (skip).
    """
    master_slug = _slug(master_title)
    exact = [m for m in candidates if _slug(m.get("name", "")) == master_slug]

    if len(exact) == 1:
        return exact[0]

    if len(exact) > 1 and _plan is not None:  # a preview never asks
        _skip("module", master_title, f"{len(exact)} modules in the target share this title")
        return None
    if len(exact) > 1:
        print(f"\n  WARNING: {len(exact)} modules in target share the same slug for '{master_title}':")
        for i, m in enumerate(exact):
            print(f"    [{i}] id={m['id']}  name={repr(m['name'])}")
        print(f"  {context}")
        try:
            choice = typed_answer(f"  Enter index to use (or ENTER to skip): ").strip()
        except (EOFError, KeyboardInterrupt):
            choice = ""
        if choice.isdigit() and int(choice) < len(exact):
            return exact[int(choice)]
        print(f"  SKIPPED: '{master_title}' (ambiguous, no selection made)")
        _skip("module", master_title, f"{len(exact)} modules in the target share this title")
        return None

    # No exact match — never silently fuzzy-match
    print(f"  SKIP module '{master_title}': no exact match in target (slug='{master_slug}')")
    _skip("module", master_title, "no module in the target has this title")
    return None


def _save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2))


# ---------------------------------------------------------------------------
# Pull: map MASTER_COURSE_ID item IDs by title-matching against course/
# ---------------------------------------------------------------------------

def _nothing_matches(why: str):
    """Canvas answered and there's nothing to match: not a failed read."""
    print(f"Nothing to match: {why}. This tool needs at least one item with the same title in a module of both "
          "courses. It can't fill a course from scratch.")
    sys.exit(1)


NO_TITLES = "no item in the modules of course {} has the same title as one in this course folder"


def cmd_pull():
    _check_env()
    master_index = _load(MASTER_INDEX)
    if not master_index.get("files"):
        print("ERROR: Master index empty. Run 'canvas_sync.py --pull' first.")
        sys.exit(1)

    print(f"Pulling target course {TARGET_ID} from {BASE}...\n")

    # title → (filepath, meta) from local index
    local_by_title = {}
    for fp, meta in master_index.get("files", {}).items():
        t = (meta.get("title") or "").strip().lower()
        if t:
            local_by_title[t] = (fp, meta)

    mirror = {
        "source_course_id": SOURCE_ID,
        "target_course_id": TARGET_ID,
        "pulled_at": datetime.now(timezone.utc).isoformat(),
        "homepage": None,
        "mappings": {},
        "unmapped_local": [],
        "unmapped_target": [],
    }

    # Homepage
    hp = _get(f"/courses/{TARGET_ID}/front_page")
    if hp and not hp.get("errors"):
        mirror["homepage"] = {"page_url": hp.get("url", "front-page"), "title": hp.get("title", "")}
        print(f"  [homepage] {hp.get('url', 'front-page')}")

    # Modules + items
    modules = _get(f"/courses/{TARGET_ID}/modules", params={"per_page": 50, "include[]": "items"})
    if modules is None:
        print("ERROR: Could not fetch target modules. Check MASTER_COURSE_ID.")
        sys.exit(1)
    if not modules:
        _save(MIRROR_INDEX, mirror)  # an earlier match no longer holds
        _nothing_matches(f"course {TARGET_ID} has no modules yet")
    print(f"  {len(modules)} modules, {sum(len(m.get('items',[])) for m in modules)} items")

    # Warn if target has duplicate module names — this will break matching
    from collections import Counter
    mod_name_counts = Counter(_slug(m.get("name", "")) for m in modules)
    dup_mods = [name for name, count in mod_name_counts.items() if count > 1]
    if dup_mods:
        print(f"\n  WARNING: Target course has {len(dup_mods)} duplicate module name(s):")
        for slug in dup_mods:
            names = [m.get("name") for m in modules if _slug(m.get("name", "")) == slug]
            print(f"    '{slug}' appears {len(names)}x")
        print(f"\n  This will cause ambiguous matching. Clean up duplicate modules in Canvas")
        print(f"  before running --update, or --update will skip ambiguous modules.\n")

    matched = 0
    for mod in modules:
        for item in mod.get("items", []):
            title = item.get("title", "")
            key = title.strip().lower()
            local = local_by_title.get(key)
            if local:
                fp, meta = local
                mirror["mappings"][fp] = {
                    "target_canvas_id": item.get("content_id"),
                    "target_page_url": item.get("page_url"),
                    "target_module_id": mod.get("id"),
                    "type": meta.get("type", item.get("type")),
                    "title": title,
                    "module": mod.get("name", ""),
                }
                matched += 1
            else:
                mirror["unmapped_target"].append(title)

    for fp in master_index.get("files", {}):
        if fp not in mirror["mappings"]:
            mirror["unmapped_local"].append(fp)

    _save(MIRROR_INDEX, mirror)
    if not matched:
        _nothing_matches(NO_TITLES.format(TARGET_ID))

    print(f"\nPull complete.")
    print(f"  {matched} local items mapped to target canvas IDs")
    print(f"  {len(mirror['unmapped_local'])} local items not found in target")
    print(f"  {len(mirror['unmapped_target'])} target items not matched to local")
    unmapped_pushable = [fp for fp in mirror["unmapped_local"]
                         if _load(MASTER_INDEX)["files"].get(fp, {}).get("type") not in NO_PUSH_TYPES
                         and _load(MASTER_INDEX)["files"].get(fp, {}).get("type") != "NewQuiz"]
    if unmapped_pushable:
        print(f"\n  Unmapped local items the API can send:")
        for fp in unmapped_pushable:
            t = master_index["files"].get(fp, {}).get("type", "?")
            print(f"    [{t}] {fp}")
    print(f"\n  Mapping → {MIRROR_INDEX}")
    print(f"  Run --status then --update.")


# ---------------------------------------------------------------------------
# Status
# ---------------------------------------------------------------------------

def cmd_status():
    master_index = _load(MASTER_INDEX)
    mirror = _load(MIRROR_INDEX)
    if not master_index.get("files"):
        print("Master index not found. Run 'canvas_sync.py --pull' first.")
        return
    if not mirror.get("mappings"):
        if mirror.get("target_course_id") == TARGET_ID:  # --pull looked there and found none
            _nothing_matches(NO_TITLES.format(TARGET_ID) + " (if either has changed since, run --pull again)")
        print("Mirror mapping not found. Run 'course_mirror.py --pull' first.")
        return
    _saved_match.stop_unless_for(mirror.get("target_course_id"), TARGET_ID, "course_mirror.py")

    mappings = mirror["mappings"]
    total = len(master_index["files"])
    mapped = sum(1 for fp in master_index["files"] if fp in mappings)
    pushable_types = {"Page", "Assignment", "Discussion", "Quiz"}
    pushable = sum(1 for fp, meta in master_index["files"].items()
                   if fp in mappings and meta.get("type") in pushable_types)

    print(f"Course mirror status")
    print(f"  Source: course {mirror.get('source_course_id')} (local course/)")
    print(f"  Target: course {mirror.get('target_course_id')}")
    print(f"  Last pull:  {mirror.get('pulled_at', 'never')}")
    print(f"  Local items:     {total}")
    print(f"  Mapped:          {mapped}")
    print(f"  Will update:     {pushable} (Page/Assignment/Discussion/Quiz)")
    print(f"  Skipped (no API):{mapped - pushable}")
    print(f"  Unmapped:        {total - mapped}")

    if mirror.get("unmapped_local"):
        pushable_unmapped = [fp for fp in mirror["unmapped_local"]
                             if master_index["files"].get(fp, {}).get("type") not in NO_PUSH_TYPES
                             and master_index["files"].get(fp, {}).get("type") != "NewQuiz"]
        if pushable_unmapped:
            print(f"\n  Unmapped items the API can send (will be created new on --update):")
            for fp in pushable_unmapped:
                t = master_index["files"].get(fp, {}).get("type", "?")
                print(f"    [{t}] {fp}")


# ---------------------------------------------------------------------------
# Push
# ---------------------------------------------------------------------------

def cmd_push():
    _check_env()
    _skipped_modules.clear()
    master_index = _load(MASTER_INDEX)
    mirror = _load(MIRROR_INDEX)
    if not master_index.get("files"):
        print("ERROR: Master index empty.")
        sys.exit(1)
    if not mirror.get("mappings"):
        if mirror.get("target_course_id") == TARGET_ID:  # --pull looked there and found none
            _nothing_matches(NO_TITLES.format(TARGET_ID) + " (if either has changed since, run --pull again)")
        print("ERROR: Mirror mapping empty. Run --pull first.")
        sys.exit(1)
    _saved_match.stop_unless_for(mirror.get("target_course_id"), TARGET_ID, "course_mirror.py")

    target = TARGET_ID
    mappings = mirror["mappings"]
    pushed_files = []
    pushed = skipped = failed = 0
    unread_quizzes: set[str] = set()  # not sent, so not published in their module either

    print(f"Mirroring course/ → target course {target}...\n")

    # -----------------------------------------------------------------------
    # 1. Course settings
    # -----------------------------------------------------------------------
    master_course = _load(COURSE_DIR / "_course.json")
    if master_course:
        gs_id = master_course.get("grading_standard_id")
        if gs_id:
            print("  [Settings] grading_standard")
            r = _put("setting", "Grading scheme", f"/courses/{target}", {"course": {"grading_standard_id": gs_id}})
            if r.get("error"):
                print(f"    FAILED: {r['error']}")
                failed += 1
            else:
                print(f"    OK")
                pushed_files.append("settings/grading_standard")

        print("  [Settings] show_announcements_on_home_page → false")
        r2 = _send("setting", "Home page", "PUT", f"{BASE}/api/v1/courses/{target}", headers=_h(),
                   json={"course": {"show_announcements_on_home_page": False}}, timeout=20)
        if r2.status_code < 400:
            print(f"    OK")
        else:
            print(f"    FAILED: {r2.text[:150]}")
            failed += 1

    # -----------------------------------------------------------------------
    # 2. Homepage
    # -----------------------------------------------------------------------
    master_hp = master_index.get("homepage")
    target_hp = mirror.get("homepage")
    if master_hp and not target_hp:
        _skip("home page", "Home page", "the target has none")
    if master_hp and target_hp:
        hp_path = Path(master_hp["filepath"])
        if not hp_path.exists():
            _skip("home page", "Home page", "its file isn't in the course folder")
        if hp_path.exists():
            print(f"  [Homepage] {hp_path.name}")
            body = hp_path.read_text(encoding="utf-8")
            page_url = target_hp.get("page_url", "front-page")
            r = _send("home page", target_hp.get("title") or page_url, "PUT",
                      f"{BASE}/api/v1/courses/{target}/pages/{page_url}",
                      headers=_h(), json={"wiki_page": {"body": body}}, timeout=20)
            if r.status_code < 400:
                print(f"    OK")
                pushed += 1
                pushed_files.append("homepage.html")
            else:
                print(f"    FAILED: {r.text[:200]}")
                failed += 1

    # -----------------------------------------------------------------------
    # 3. Syllabus
    # -----------------------------------------------------------------------
    master_syl = master_index.get("syllabus")
    if master_syl:
        syl_path = Path(master_syl["filepath"])
        if not syl_path.exists():
            _skip("syllabus", "Syllabus", "its file isn't in the course folder")
        if syl_path.exists():
            print(f"  [Syllabus] syllabus.html")
            body = syl_path.read_text(encoding="utf-8")
            r = _send("syllabus", "Syllabus", "PUT", f"{BASE}/api/v1/courses/{target}", headers=_h(),
                      json={"course": {"syllabus_body": body}}, timeout=20)
            if r.status_code < 400:
                print(f"    OK")
                pushed += 1
                pushed_files.append("syllabus.html")
            else:
                print(f"    FAILED: {r.text[:200]}")
                failed += 1

    # -----------------------------------------------------------------------
    # 4. Module items
    # -----------------------------------------------------------------------
    # Fetch target modules for new-page creation
    target_mods = _get(f"/courses/{target}/modules", params={"per_page": 50})
    if target_mods is None:
        _needs("the target's modules")
        print("    Not done: the target's modules couldn't be read, so no new page was added")
        failed += 1
    target_mods = target_mods or []
    target_mods_by_slug = {_slug(m.get("name", "")): m.get("id") for m in target_mods}

    for local_fp, local_meta in master_index.get("files", {}).items():
        bp_meta = mappings.get(local_fp)
        local_path = Path(local_fp)
        item_type = local_meta.get("type")
        item_name = local_meta.get("title") or local_path.stem.replace("-", " ").title()
        if not local_path.exists():
            _skip(item_type, item_name, "its file isn't in the course folder")
            skipped += 1
            continue

        if not bp_meta:
            if item_type in NO_PUSH_TYPES or item_type in ("NewQuiz", "Assignment", "Discussion", "Quiz"):
                _skip(item_type, item_name, "it isn't in the target, and this tool only creates pages there")
                skipped += 1
                continue
            if item_type == "Page":
                title = local_meta.get("title") or local_path.stem.replace("-", " ").title()
                mod_slug = local_meta.get("module_slug", "")
                # Exact match only — no fuzzy
                tgt_mod_id = target_mods_by_slug.get(mod_slug)
                if not tgt_mod_id:
                    print(f"  [Page] NEW {local_fp}")
                    print(f"    SKIP: no exact module match for slug '{mod_slug}'")
                    _skip(item_type, item_name, "no single module in the target matches its module")
                    skipped += 1
                    continue
                print(f"  [Page] NEW {local_fp}")
                body = local_path.read_text(encoding="utf-8")
                published = local_meta.get("published", True)
                # Idempotent upsert (issue #26): reuse an existing same-title
                # target page instead of POSTing a duplicate every run.
                page_url, action = upsert_page(
                    BASE, _h(), target, title, body, published, request=functools.partial(_send, "Page", title)
                )
                if action == "ambiguous":
                    print(f"    SKIP: >1 target page already titled '{title}' — "
                          f"manual review (corrupted state; see #23/#26)")
                    _skip(item_type, item_name, "more than one page in the target has this title")
                    skipped += 1
                    continue
                if action.startswith("error"):
                    print(f"    FAILED upsert: {action[6:]}")
                    failed += 1
                    continue
                # Module-item guard (#26): don't re-link a page already in the module.
                if page_in_module(BASE, _h(), target, tgt_mod_id, page_url,
                                  request=functools.partial(_send, "Page", title)):
                    print(f"    {action.upper()} → {page_url} (already in module; not re-added)")
                    pushed += 1
                    pushed_files.append(local_fp)
                    continue
                r2 = _send("module item", title, "POST", f"{BASE}/api/v1/courses/{target}/modules/{tgt_mod_id}/items",
                           headers=_h(), json={"module_item": {"type": "Page", "page_url": page_url, "position": 1}},
                           timeout=20)
                if r2.status_code < 400:
                    print(f"    {action.upper()} → {page_url} (linked to module)")
                    pushed += 1
                    pushed_files.append(local_fp)
                else:
                    print(f"    {action} page but failed to add to module: {_cr.said(r2, 100)}")
                    failed += 1
            else:
                _skip(item_type, item_name, "it isn't in the target, and this tool only creates pages there")
                skipped += 1
            continue

        tgt_canvas_id = bp_meta.get("target_canvas_id")
        tgt_page_url = bp_meta.get("target_page_url")

        if item_type in NO_PUSH_TYPES:
            _skip(item_type, item_name, "Canvas's API can't send it")
            skipped += 1
            continue

        print(f"  [{item_type}] {local_fp}")
        ok = False

        if item_type == "Page" and tgt_page_url:
            body = local_path.read_text(encoding="utf-8")
            r = _put(item_type, item_name, f"/courses/{target}/pages/{tgt_page_url}", {
                "wiki_page": {"body": body, "published": local_meta.get("published", True)}
            })
            ok = not r.get("error")
            if not ok:
                print(f"    FAILED: {r.get('error')}")

        elif item_type == "Assignment" and tgt_canvas_id:
            data = json.loads(local_path.read_text())
            limit = _assign_to_limit.keep(_get, target, "assignments", tgt_canvas_id)
            if limit is None:
                _needs(f"{item_type} {item_name} (if it was deleted there, run --pull again)")
                print(f"    {_assign_to_limit.CANT_READ}")
                failed += 1
                continue
            r = _put(item_type, item_name, f"/courses/{target}/assignments/{tgt_canvas_id}", {
                "assignment": {
                    "description": data.get("description", ""),
                    "points_possible": data.get("points_possible"),
                    "published": data.get("published", True),
                    "due_at": data.get("due_at"),
                    "lock_at": data.get("lock_at"),
                    "unlock_at": data.get("unlock_at"),
                    **limit,
                }
            })
            ok = not r.get("error")
            if not ok:
                print(f"    FAILED: {r.get('error')}")

        elif item_type == "Discussion" and tgt_canvas_id:
            data = json.loads(local_path.read_text())
            r = _put(item_type, item_name, f"/courses/{target}/discussion_topics/{tgt_canvas_id}", {
                "title": data.get("title", ""),
                "message": data.get("message", data.get("description", "")),
                "published": data.get("published", True),
                "delayed_post_at": data.get("unlock_at"),
                "lock_at": data.get("lock_at"),
            })
            ok = not r.get("error")
            if not ok:
                print(f"    FAILED: {r.get('error')}")

        elif item_type == "Quiz" and tgt_canvas_id:
            data = json.loads(local_path.read_text())
            limit = _assign_to_limit.keep(_get, target, "quizzes", tgt_canvas_id)
            if limit is None:
                _needs(f"{item_type} {item_name} (if it was deleted there, run --pull again)")
                print(f"    {_assign_to_limit.CANT_READ}")
                failed += 1
                unread_quizzes.add(_slug(local_meta.get("title", "")))
                continue
            r = _put(item_type, item_name, f"/courses/{target}/quizzes/{tgt_canvas_id}", {
                "quiz": {
                    "description": data.get("description", ""),
                    "due_at": data.get("due_at"),
                    "lock_at": data.get("lock_at"),
                    "unlock_at": data.get("unlock_at"),
                    **limit,
                }
            })
            ok = not r.get("error")
            if not ok:
                print(f"    FAILED: {r.get('error')}")

        else:
            print(f"    SKIP: {item_type} (no canvas_id or unsupported)")
            _skip(item_type, item_name, "the target's copy can't be found by its ID")
            skipped += 1
            continue

        if ok:
            print(f"    OK")
            pushed += 1
            pushed_files.append(local_fp)
        else:
            failed += 1

    # -----------------------------------------------------------------------
    # 5. Module structure: published state, prerequisites, item published/order
    # -----------------------------------------------------------------------
    print(f"\n  [Modules] syncing structure...")

    master_modules = []
    for mod_dir in sorted(COURSE_DIR.iterdir()):
        mf = mod_dir / "_module.json"
        if mf.exists():
            data = _load(mf)
            master_modules.append(data)
    master_modules.sort(key=lambda m: m.get("position", 999))

    # Map target modules by slug — used by `_confirm_module_match` below.
    target_mods_full = _get(f"/courses/{target}/modules", params={"per_page": 50, "include[]": "items"})
    if target_mods_full is None:
        _needs("the target's modules")
        print("    Not done: the target's modules couldn't be read, so none were changed")
        failed += 1
        master_modules = []
    elif _plan is not None:
        target_mods_full = _with_new_items(target_mods_full)

    sprint_target_mods = []
    for master_mod in master_modules:
        master_title = master_mod.get("title", "")
        master_slug = _slug(master_title)
        if sum(_slug(m.get("title", "")) == master_slug for m in master_modules) > 1:
            print(f"    Not done: {master_title}: this course folder has another module whose title differs only "
                  "in punctuation or capitals. Rename one, then refresh")
            _skip("module", master_title, "another module in this course folder has almost the same title")
            failed += _plan is None
            continue
        tgt_mod = _confirm_module_match(
            master_title, target_mods_full,
            context=f"Syncing published state + item order for this module."
        )
        if not tgt_mod:
            continue

        tgt_mod_id = tgt_mod.get("id")

        # Warn if all master module items are non-pushable — target module will end up empty
        master_items = master_mod.get("items", [])
        pushable_items = [it for it in master_items
                          if it.get("type") not in NO_PUSH_TYPES
                          and it.get("type") != "NewQuiz"]
        if master_items and not pushable_items:
            print(f"    WARNING: '{master_title}' has {len(master_items)} item(s) but none can be sent "
                  f"through the API (all New Quizzes or external tools) — module will be empty in target course")

        publish = bool(master_mod.get("published", True))
        wanted = "published" if publish else "unpublished"
        if tgt_mod.get("published") is publish:
            print(f"    {master_title}: already {wanted}")
        else:
            try:
                r = _send("module", master_title, "PUT",
                    f"{BASE}/api/v1/courses/{target}/modules/{tgt_mod_id}", now=tgt_mod,
                    headers={k: v for k, v in _h().items() if k != "Content-Type"},
                    data=_module_state.form(publish),
                    timeout=20,
                )
                why = ("" if _plan is not None else
                       _module_state.UNSURE if isinstance(r, _cr.NoAnswer) else
                       f"HTTP {r.status_code}" if r.status_code >= 400 else
                       _module_state.problem(_get(f"/courses/{target}/modules/{tgt_mod_id}"), publish))
            except RequestException:
                why = _module_state.UNSURE
            print(f"    {master_title}: {wanted} → "
                  f"{('Unsure: ' if why == _module_state.UNSURE else 'Not done: ') + why if why else 'Done'}")
            failed += bool(why)

        if "sprint" in master_slug or "project" in master_slug:
            sprint_target_mods.append(tgt_mod)

        # Item published state + position
        tgt_items_by_title = {_slug(i.get("title", "")): i for i in tgt_mod.get("items", [])}
        for master_item in master_mod.get("items", []):
            item_title = master_item.get("title", "")
            tgt_item = tgt_items_by_title.get(_slug(item_title))
            if not tgt_item:
                _skip("module item", item_title, "it isn't in the target's module, and only new pages are added")
                continue
            if master_item.get("type") in MODULE_ONLY:
                _skip(master_item["type"], item_title, "only its order and whether it's published are sent")
            tgt_item_id = tgt_item.get("id")
            payload = {}
            # Publishing a quiz's item saves the quiz, which can un-hide it (L67).
            if master_item.get("published") != tgt_item.get("published") and _slug(item_title) not in unread_quizzes:
                payload["module_item[published]"] = str(master_item.get("published", True)).lower()
            if master_item.get("position") and master_item.get("position") != tgt_item.get("position"):
                payload["module_item[position]"] = master_item["position"]
            if payload:
                r = _send("module item", item_title, "PUT",
                    f"{BASE}/api/v1/courses/{target}/modules/{tgt_mod_id}/items/{tgt_item_id}", now=tgt_item,
                    headers={k: v for k, v in _h().items() if k != "Content-Type"},
                    data=payload,
                    timeout=20,
                )
                if r.status_code >= 400:
                    print(f"    {_cr.outcome(r)} {item_title}: published or position ({_cr.said(r)})")
                    failed += 1

    if len(sprint_target_mods) > 1:
        print(f"    Prerequisites: chaining {len(sprint_target_mods)} sprint modules...")
        failed_before = failed
        for i in range(1, len(sprint_target_mods)):
            r = _send("module", sprint_target_mods[i].get("name", ""), "PUT",
                f"{BASE}/api/v1/courses/{target}/modules/{sprint_target_mods[i]['id']}", now=sprint_target_mods[i],
                headers={k: v for k, v in _h().items() if k != "Content-Type"},
                data={"module[prerequisite_module_ids][]": sprint_target_mods[i - 1]["id"]},
                timeout=20,
            )
            if r.status_code >= 400:
                print(f"    {_cr.outcome(r)} a prerequisite: {_cr.said(r)}")
                failed += 1
        if failed == failed_before:
            print(f"    Prerequisites: OK")

    # -----------------------------------------------------------------------
    # Summary
    # -----------------------------------------------------------------------
    print(f"\nMirror complete.")
    print(f"  {pushed} updated, {skipped} skipped, {failed} failed")
    if _skipped_modules:
        print("  Modules not sent:\n" + "\n".join(f"    {line}" for line in _skipped_modules))
    print(f"  NOTE: late_policy and NewQuiz content must be set manually in Canvas.")
    if failed:
        sys.exit(1)


def cmd_preview() -> int:
    """List every change `--update` would make. Sends nothing."""
    global _plan
    _check_env()
    if not _get(f"/courses/{SOURCE_ID}"):
        print(f"No preview: the source course {SOURCE_ID} couldn't be read.")
        return 1
    _plan, said, stopped = [], io.StringIO(), ""
    lines = _plan
    try:
        with contextlib.redirect_stdout(said):  # the update's own messages say what it did
            cmd_push()
    except SystemExit:  # the folder isn't ready, or nothing matches; every other stop is an _Unread
        stopped = said.getvalue()
    except RequestException as exc:
        stopped = str(exc) if isinstance(exc, _Unread) else _cr.why_unread(exc)
    finally:
        _plan = None
        _made.clear()
    if stopped:
        print(f"No preview, and nothing was changed: {stopped.strip()}")
        return 1
    print("\n".join(lines))
    print(f"\nPreview of course {TARGET_ID}: nothing was changed. The update never deletes anything.")
    return 0


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    force_utf8_console()  # Fix issue #123 — Windows cp1252 console crash

    parser = argparse.ArgumentParser(description="One-off: mirror canvas-copy/ (course/ by the old names) → MASTER_COURSE_ID")
    parser.add_argument("--version", action="version", version=f"canvas-toolbox {__version__}")
    parser.add_argument("--pull", action="store_true", help="Map MASTER_COURSE_ID item IDs")
    add_update_flag(parser, action="store_true", help="Update the Master course (MASTER_COURSE_ID) from canvas-copy/ (course/ by the old names)")
    parser.add_argument("--status", action="store_true", help="Show coverage")
    parser.add_argument("--preview", action="store_true",
                        help="List every change --update would make, reading Canvas and sending nothing")
    parser.add_argument("--allow-enrolled", action="store_true",
                        help="bypass the startup safety guard (#27)")
    args = parser.parse_args()
    note_old_flag()
    if args.preview and (args.update or args.pull or args.status):
        parser.error("--preview goes on its own, not with --update, --pull or --status")
    _folders.check()  # #826: stop before anything if old and new folder names mix

    # Startup safety guard (#27): source (CANVAS_COURSE_ID) is read on every
    # mode; target (MASTER_COURSE_ID) is the write target on --update.
    if args.update or args.pull or args.status or args.preview:
        _course_guard(BASE, _h(), SOURCE_ID, "read",
                      allow_override=args.allow_enrolled,
                      label="source (CANVAS_COURSE_ID)")
    if args.update or ((args.status or args.preview) and TARGET_ID):
        _course_guard(BASE, _h(), TARGET_ID, "write" if args.update else "preview",
                      allow_override=args.allow_enrolled,
                      label="target (MASTER_COURSE_ID)")

    try:
        if args.pull:
            cmd_pull()
        elif args.preview:
            sys.exit(cmd_preview())
        elif args.update:
            cmd_push()
        elif args.status:
            cmd_status()
        else:
            parser.print_help()
    except RequestException as exc:
        print(f"\nStopped: Canvas couldn't be read ({_cr.why_unread(exc)}). "
              + ("What's listed above was sent; the rest wasn't tried. Running it again is safe."
                 if args.update else "Try again in a minute."))
        sys.exit(1)


if __name__ == "__main__":
    main()

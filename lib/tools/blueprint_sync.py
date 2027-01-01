"""
blueprint_sync.py

One-way sync: master course (MASTER_COURSE_ID) → Blueprint course (BLUEPRINT_COURSE_ID).
Master course/ is always the source of truth. Blueprint is overwritten — never read for content.
No analysis, no LLM, no context loading. Pure mechanical rclone-style copy + push.

Setup:
    Add BLUEPRINT_COURSE_ID to .env

Commands:
    uv run python tools/blueprint_sync.py --pull        # Full init of blueprint_course/ + build ID mapping
    uv run python tools/blueprint_sync.py --update      # Sync master → blueprint (content + dates)
    uv run python tools/blueprint_sync.py --status      # Show mapping coverage + last sync

Folder layout:
    blueprint_course/       Mirror of blueprint structure (like course/ for master). Never edit.
    .canvas/blueprint_index.json    master_filepath → blueprint canvas_id + date mapping
    .canvas/blueprint_log.md        Append-only audit trail (gitignored)

What --pull does:
    Full init mirroring canvas_sync.py --init:
    - Fetches all modules + items from Blueprint
    - Pulls full content for each item (assignments with dates, pages, quizzes, discussions)
    - Writes to blueprint_course/<module-slug>/<filename>
    - Title-matches blueprint items to master items to build ID mapping
    - Stores blueprint canvas IDs + dates in blueprint_index.json

Before --update sends anything, it checks what it would send from the Master. If any of it
has changes not yet sent to the Master course, it stops: update the Master course first (#864).

What --update syncs:
    - Course settings: grading_standard_id, show_announcements_on_home_page
    - Homepage (front_page)
    - Syllabus body
    - Pages, Assignments, Discussions, classic Quizzes:
        content (description/body) + published state + dates (due_at, lock_at, unlock_at)
    - Whether each module is published, without publishing what's in it (L2); and each item's
      published state and place in its module
    - Unmapped master Pages: created new in Blueprint + added to correct module

Links to the Master are pointed at the Blueprint's own item, matched by title. An item with a
link that has no single match isn't sent or published, and the link is named (#1122).

What is NOT synced (Canvas API limitation or by design):
    - NewQuiz content (LTI-based, no standard API)
    - late_policy (requires Canvas admin token — instructor token returns 403)
    - Module structure / item order
    - A Classic Quiz's questions and question groups (only its settings, text and dates)
"""

import argparse
import _assign_to_limit
import _master_links
import _module_state
import _saved_match
import _folders  # #826: the course folder's folders, old names or new
from _sync_state import pending_changes
from _typed_answer import typed_answer
import hashlib
import json
import os
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import requests

import _canvas_retry as _cr  # retry through a dropped connection; never re-send an unsure create (#445)
from _update_flag import add_update_flag, note_old_flag  # --update / --push (#493)

from canvas_pages import LookupFailed, find_pages_by_title, page_in_module, upsert_page
from __toolbox_version__ import __version__
from canvas_course_guard import enforce as _course_guard

# Load .env via the shared helper (issue #43)
try:
    from _env_loader import load_env, force_utf8_console
    load_env()
except ImportError:
    def force_utf8_console() -> None:
        pass  # No-op if _env_loader not available

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

CANVAS_API_TOKEN = os.environ.get("CANVAS_API_TOKEN", "")
_raw_url = os.environ.get("CANVAS_BASE_URL", "").strip().rstrip("/")
if _raw_url and not _raw_url.startswith("http"):
    _raw_url = "https://" + _raw_url
CANVAS_BASE_URL = _raw_url

MASTER_COURSE_ID = os.environ.get("MASTER_COURSE_ID", "")
BLUEPRINT_COURSE_ID = os.environ.get("BLUEPRINT_COURSE_ID", "")

MASTER_DIR = _folders.folder("canvas")
BLUEPRINT_DIR = _folders.folder("blueprint")
MASTER_INDEX = Path(".canvas/index.json")
BLUEPRINT_INDEX = Path(".canvas/blueprint_index.json")
BLUEPRINT_LOG = Path(".canvas/blueprint_log.md")

# Types that cannot be pushed via the standard REST API
NO_PUSH_TYPES = {"NewQuiz", "ExternalTool", "ExternalUrl", "ContextModuleSubHeader", "SubHeader"}

# Types with no editable body — store as metadata-only JSON (same as canvas_sync.py)
METADATA_ONLY_TYPES = {"ExternalTool", "ExternalUrl", "ContextModuleSubHeader"}


# ---------------------------------------------------------------------------
# Env check
# ---------------------------------------------------------------------------

def _check_env():
    missing = []
    if not CANVAS_BASE_URL or CANVAS_BASE_URL == "https://":
        missing.append("CANVAS_BASE_URL")
    if not CANVAS_API_TOKEN:
        missing.append("CANVAS_API_TOKEN")
    if not MASTER_COURSE_ID:
        missing.append("MASTER_COURSE_ID")
    if not BLUEPRINT_COURSE_ID:
        missing.append("BLUEPRINT_COURSE_ID")
    if missing:
        print(f"ERROR: Missing env vars: {', '.join(missing)}")
        print("Add them to .env and re-run.")
        sys.exit(1)


# ---------------------------------------------------------------------------
# API helpers
# ---------------------------------------------------------------------------

def _headers() -> dict:
    return {"Authorization": f"Bearer {CANVAS_API_TOKEN}", "Content-Type": "application/json"}


# Stopping when Canvas stops answering (#445).
_NO_ANSWER_LIMIT = 3
_no_answer_in_a_row = 0


class _NoAnswer(requests.exceptions.RequestException):
    """Canvas gave no usable answer; the message says why, in plain words."""


def _http(method: str, url: str, **kwargs):
    """Every Canvas call goes through the retry rules (#445), with this module's
    `requests`, so tests' stubs apply. Each call is already tried 4 times, and an
    answer that is still "busy" (429/502/503/504) after that counts as no answer.
    Once Canvas hasn't answered 3 times in a row, the rest aren't sent, so a run
    doesn't wait out every item (#606: one stop rule for every tool). A change
    Canvas answers, done or refused, starts the count again; a refusal never counts
    toward it. A read that answers doesn't: it doesn't show that changes will (seen
    on a local Canvas taking reads but no writes)."""
    global _no_answer_in_a_row
    if _no_answer_in_a_row >= _NO_ANSWER_LIMIT:
        raise _NoAnswer("not tried: Canvas had stopped answering")
    try:
        resp = _cr.request(method, url, client=requests, **kwargs)
    except (_cr.requests.RequestException, _cr.UnsureWrite):
        _no_answer_in_a_row += 1
        raise
    if resp.status_code in _cr._RETRY_STATUS:
        _no_answer_in_a_row += 1
        raise _NoAnswer(f"Canvas was still busy after several tries (HTTP {resp.status_code})")
    if method.upper() != "GET":  # a change Canvas answered, done or refused (#606)
        _no_answer_in_a_row = 0
    return resp


def _no_answer(exc: Exception) -> str:
    if isinstance(exc, (_NoAnswer, LookupFailed)):
        return str(exc)
    return f"Canvas didn't answer after several tries ({type(exc).__name__})"


def _get(endpoint: str, params: dict = None):
    """GET with pagination. Raises a requests exception if Canvas doesn't answer."""
    url = f"{CANVAS_BASE_URL}/api/v1{endpoint}"
    results = []
    while url:
        resp = _http("GET", url, headers=_headers(), params=params, timeout=20)
        if resp.status_code >= 400:
            return None
        data = resp.json()
        if isinstance(data, list):
            results.extend(data)
        else:
            return data
        url = None
        link = resp.headers.get("Link", "")
        for part in link.split(","):
            if 'rel="next"' in part:
                url = part.split(";")[0].strip().strip("<>")
        params = None
    return results


_KINDS = {"Assignment": "assignments", "Quiz": "quizzes", "Discussion": "discussion_topics", "Page": "pages"}


def _read_list(endpoint: str) -> list | None:
    """A whole list from Canvas, or None: a failed read never looks like an empty list."""
    try:
        got = _get(endpoint, params={"per_page": 100})
    except _cr.requests.RequestException:
        return None
    return got if isinstance(got, list) else None


def _put(endpoint: str, payload: dict = None, *, form: dict = None) -> dict:
    """PUT a JSON payload, or form fields (`form`). Never raises: a failure,
    including no answer from Canvas, comes back as {"error": ...}."""
    if form is None:
        send = {"headers": _headers(), "json": payload}
    else:
        send = {"headers": {k: v for k, v in _headers().items() if k != "Content-Type"},
                "data": form}
    try:
        resp = _http("PUT", f"{CANVAS_BASE_URL}/api/v1{endpoint}", timeout=20, **send)
    except _cr.requests.RequestException as exc:
        return {"error": _no_answer(exc)}
    if resp.status_code >= 400:
        return {"error": resp.text[:300]}
    try:
        return resp.json() or {"ok": True}
    except Exception:
        return {"ok": True}


def _file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def _load_json(path: Path) -> dict:
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {}


def _save_json(path: Path, data: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _slug(text: str) -> str:
    text = text.lower()
    text = re.sub(r"[^\w\s-]", "", text)
    text = re.sub(r"[\s_]+", "-", text)
    text = re.sub(r"-+", "-", text).strip("-")
    return text[:80]


def _confirm_module_match(master_title: str, candidates: list, context: str = "") -> Optional[dict]:
    """
    Exact-match-first module resolver with user confirmation for ambiguous cases.

    - Exactly one exact slug match → return silently.
    - Multiple exact matches (duplicate module names) → show options, require user to pick.
    - No exact match → SKIP, never auto-apply fuzzy match.
    """
    master_slug = _slug(master_title)
    exact = [m for m in candidates if _slug(m.get("name", "")) == master_slug]

    if len(exact) == 1:
        return exact[0]

    if len(exact) > 1:
        print(f"\n  WARNING: {len(exact)} modules share the same slug for '{master_title}':")
        for i, m in enumerate(exact):
            print(f"    [{i}] id={m['id']}  name={repr(m['name'])}")
        if context:
            print(f"  {context}")
        try:
            choice = typed_answer(f"  Enter index to use (or ENTER to skip): ").strip()
        except (EOFError, KeyboardInterrupt):
            choice = ""
        if choice.isdigit() and int(choice) < len(exact):
            return exact[int(choice)]
        print(f"  SKIPPED: '{master_title}' (ambiguous, no selection made)")
        return None

    # No exact match — never silently fuzzy-match
    print(f"  SKIP module '{master_title}': no exact match in blueprint (slug='{master_slug}')")
    return None


def _why_not_matched(master_mod: dict, live_modules: list, copied: Optional[dict]) -> str:
    """Why an update finds no Blueprint module with a Master module's title: it has another
    title there, or it isn't there (#1127). `copied` is Canvas's record of which module came
    from which ({the Master's id: the Blueprint's}); None when it couldn't be read."""
    titled = [m for m in live_modules if _slug(m.get("name") or "") == _slug(master_mod.get("title", ""))]
    if titled:
        return "the Blueprint has it, but the Blueprint copy is older: refresh it with --pull"
    if copied is None or not live_modules:
        return "no exact match"
    there = next((m for m in live_modules if str(m.get("id")) == copied.get(str(master_mod.get("canvas_id")))), None)
    if there:
        return (f"the Blueprint calls it {there.get('name')!r}: blueprint_copy.py --rename-module gives it the "
                "Master's title")
    return "it isn't in the Blueprint: blueprint_copy.py --module adds it with its items"


def _copied_modules() -> Optional[dict]:
    """{the Master's module id: the Blueprint's}, from Canvas's record of its course copy."""
    import blueprint_copy
    try:
        copy = blueprint_copy._earlier_copy(MASTER_COURSE_ID, BLUEPRINT_COURSE_ID)
        return blueprint_copy._ids(BLUEPRINT_COURSE_ID, copy).get("modules", {})
    except (blueprint_copy.Stop, blueprint_copy.CantRead, requests.RequestException):
        return None


def _log(message: str, files: list):
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    BLUEPRINT_LOG.parent.mkdir(parents=True, exist_ok=True)
    with BLUEPRINT_LOG.open("a", encoding="utf-8") as f:
        f.write(f"\n## {message}\n_{ts}_\n\n")
        for item in files:
            f.write(f"- {item}\n")
        f.write("\n")


# ---------------------------------------------------------------------------
# Pull: full init of blueprint_course/ + build master → blueprint mapping
# ---------------------------------------------------------------------------

def _pull_assignment(course_id: str, assignment_id: int) -> Optional[dict]:
    data = _get(f"/courses/{course_id}/assignments/{assignment_id}")
    if not data or isinstance(data, list):
        return None
    return {
        "canvas_id": data.get("id"),
        "name": data.get("name"),
        "description": data.get("description", ""),
        "points_possible": data.get("points_possible"),
        "due_at": data.get("due_at"),
        "lock_at": data.get("lock_at"),
        "unlock_at": data.get("unlock_at"),
        "submission_types": data.get("submission_types", []),
        "published": data.get("published", False),
    }


def _pull_discussion(course_id: str, topic_id: int) -> Optional[dict]:
    data = _get(f"/courses/{course_id}/discussion_topics/{topic_id}")
    if not data or isinstance(data, list):
        return None
    assignment = data.get("assignment") or {}
    if data.get("assignment_id"):
        # A discussion's own read gives one student's Assign-to card as its dates,
        # whatever it's asked; the assignment read gives the Everyone card (#894, L39).
        own = _get(f"/courses/{course_id}/assignments/{data['assignment_id']}")
        assignment = own if isinstance(own, dict) else {}
    return {
        "canvas_id": data.get("id"),
        "title": data.get("title"),
        "message": data.get("message", ""),
        "due_at": assignment.get("due_at"),
        "lock_at": assignment.get("lock_at"),
        "unlock_at": assignment.get("unlock_at"),
        "published": data.get("published", False),
    }


def _pull_quiz(course_id: str, quiz_id: int) -> Optional[dict]:
    data = _get(f"/courses/{course_id}/quizzes/{quiz_id}")
    if not data or isinstance(data, list):
        return None
    return {
        "canvas_id": data.get("id"),
        "title": data.get("title"),
        "description": data.get("description", ""),
        "points_possible": data.get("points_possible"),
        "quiz_type": data.get("quiz_type"),
        "due_at": data.get("due_at"),
        "lock_at": data.get("lock_at"),
        "unlock_at": data.get("unlock_at"),
        "published": data.get("published", False),
    }


def _pull_page(course_id: str, page_url: str) -> Optional[str]:
    data = _get(f"/courses/{course_id}/pages/{page_url}")
    if not data or isinstance(data, list):
        return None
    return data.get("body", "")


def cmd_pull():
    """Full init of blueprint_course/ + build master→blueprint ID mapping."""
    _check_env()
    bp_id = BLUEPRINT_COURSE_ID

    master_index = _load_json(MASTER_INDEX)
    if not master_index.get("files"):
        print("ERROR: Master index empty. Run 'canvas_sync.py --pull' first.")
        sys.exit(1)

    print(f"Pulling blueprint course {bp_id} from {CANVAS_BASE_URL}...\n")

    BLUEPRINT_DIR.mkdir(exist_ok=True)

    # Build title → (master_filepath, master_meta) lookup for matching
    master_by_title = {}
    for fp, meta in master_index.get("files", {}).items():
        title = (meta.get("title") or "").strip().lower()
        if title:
            master_by_title[title] = (fp, meta)

    blueprint_index = {
        "blueprint_course_id": bp_id,
        "master_course_id": MASTER_COURSE_ID,
        "pulled_at": datetime.now(timezone.utc).isoformat(),
        "homepage": None,
        "mappings": {},
        "unmapped_master": [],
        "unmapped_blueprint": [],
    }

    # -----------------------------------------------------------------------
    # Homepage
    # -----------------------------------------------------------------------
    homepage = _get(f"/courses/{bp_id}/front_page")
    if homepage and not homepage.get("errors"):
        blueprint_index["homepage"] = {
            "page_url": homepage.get("url", "front-page"),
            "title": homepage.get("title", ""),
        }
        print(f"  [homepage] {homepage.get('url', 'front-page')}")

    # -----------------------------------------------------------------------
    # Modules + items — full init into blueprint_course/
    # -----------------------------------------------------------------------
    modules = _get(f"/courses/{bp_id}/modules", params={"per_page": 50, "include[]": "items"})
    if not modules:
        print("ERROR: Could not fetch blueprint modules. Check BLUEPRINT_COURSE_ID and token.")
        sys.exit(1)

    print(f"  {len(modules)} modules")
    total_items = sum(len(m.get("items", [])) for m in modules)
    print(f"  {total_items} module items\n")

    # Warn if blueprint has duplicate module names — push will skip ambiguous ones
    from collections import Counter
    mod_name_counts = Counter(_slug(m.get("name", "")) for m in modules)
    dup_mods = [slug for slug, count in mod_name_counts.items() if count > 1]
    if dup_mods:
        print(f"  WARNING: Blueprint has {len(dup_mods)} duplicate module name(s):")
        for slug in dup_mods:
            print(f"    '{slug}' appears {mod_name_counts[slug]}x")
        print(f"  Clean up duplicate modules in Canvas before running --update.\n")

    matched = 0
    for mod in modules:
        mod_name = mod.get("name", "")
        mod_slug = _slug(mod_name)
        mod_dir = BLUEPRINT_DIR / mod_slug
        mod_dir.mkdir(exist_ok=True)

        mod_meta = {
            "canvas_id": mod.get("id"),
            "title": mod_name,
            "position": mod.get("position"),
            "published": bool(mod.get("published")),
            "items": [],
        }

        for item in mod.get("items", []):
            item_type = item.get("type")
            item_title = item.get("title", "")
            content_id = item.get("content_id")
            page_url = item.get("page_url")
            item_id = item.get("id")

            # Generate filename (same logic as canvas_sync.py)
            title_slug = _slug(item_title)
            if item_type == "Page":
                filename = f"{title_slug}.html"
            else:
                filename = f"{title_slug}.json"

            filepath = mod_dir / filename
            item_record = {
                "module_item_id": item_id,
                "content_id": content_id,
                "type": item_type,
                "title": item_title,
                "position": item.get("position"),
                "published": item.get("published", False),
                "filename": filename,
            }
            if page_url:
                item_record["page_url"] = page_url

            # Fetch full content and write to blueprint_course/
            content_data = None
            if item_type == "Page" and page_url:
                body = _pull_page(bp_id, page_url)
                if body is not None:
                    filepath.write_text(body, encoding="utf-8")
                    content_data = {"body_hash": _file_hash(filepath)}

            elif item_type == "Assignment" and content_id:
                data = _pull_assignment(bp_id, content_id)
                if data:
                    filepath.write_text(json.dumps(data, indent=2), encoding="utf-8")
                    content_data = data

            elif item_type == "Discussion" and content_id:
                data = _pull_discussion(bp_id, content_id)
                if data:
                    filepath.write_text(json.dumps(data, indent=2), encoding="utf-8")
                    content_data = data

            elif item_type == "Quiz" and content_id:
                data = _pull_quiz(bp_id, content_id)
                if data:
                    filepath.write_text(json.dumps(data, indent=2), encoding="utf-8")
                    content_data = data

            else:
                # Metadata-only (ExternalTool, ExternalUrl, SubHeader, NewQuiz)
                meta_only = {
                    "canvas_id": content_id,
                    "title": item_title,
                    "type": item_type,
                    "module_item_id": item_id,
                }
                filepath.write_text(json.dumps(meta_only, indent=2), encoding="utf-8")

            mod_meta["items"].append(item_record)

            # Title-match to master
            key = item_title.strip().lower()
            master_match = master_by_title.get(key)
            if master_match:
                master_fp, master_meta = master_match
                mapping_entry = {
                    "blueprint_canvas_id": content_id,
                    "blueprint_page_url": page_url,
                    "blueprint_filepath": str(filepath),
                    "blueprint_module_id": mod.get("id"),
                    "type": master_meta.get("type", item_type),
                    "title": item_title,
                    "module": mod_name,
                }
                # Store current blueprint dates for comparison
                if content_data and isinstance(content_data, dict):
                    mapping_entry["blueprint_due_at"] = content_data.get("due_at")
                    mapping_entry["blueprint_lock_at"] = content_data.get("lock_at")
                    mapping_entry["blueprint_unlock_at"] = content_data.get("unlock_at")
                blueprint_index["mappings"][master_fp] = mapping_entry
                matched += 1
            else:
                blueprint_index["unmapped_blueprint"].append(item_title)

        # Write module metadata
        _save_json(mod_dir / "_module.json", mod_meta)

    # Master items with no blueprint counterpart
    for fp in master_index.get("files", {}):
        if fp not in blueprint_index["mappings"]:
            blueprint_index["unmapped_master"].append(fp)

    _save_json(BLUEPRINT_INDEX, blueprint_index)

    print(f"Blueprint pull complete.")
    print(f"  {matched} master items mapped to blueprint canvas IDs")
    if blueprint_index["unmapped_blueprint"]:
        print(f"  {len(blueprint_index['unmapped_blueprint'])} blueprint items not matched to master")
    if blueprint_index["unmapped_master"]:
        unmapped_non_nq = [fp for fp in blueprint_index["unmapped_master"]
                           if master_index["files"].get(fp, {}).get("type") not in NO_PUSH_TYPES
                           and master_index["files"].get(fp, {}).get("type") != "NewQuiz"]
        if unmapped_non_nq:
            unmapped_pages = [fp for fp in unmapped_non_nq
                              if master_index["files"].get(fp, {}).get("type") == "Page"]
            unmapped_manual = [fp for fp in unmapped_non_nq
                               if master_index["files"].get(fp, {}).get("type") in ("Assignment", "Discussion", "Quiz")]
            if unmapped_pages:
                print(f"  {len(unmapped_pages)} new Pages will be created in blueprint on --update:")
                for fp in unmapped_pages[:10]:
                    print(f"    [Page] {fp}")
            if unmapped_manual:
                print(f"  {len(unmapped_manual)} new items must be added manually in Blueprint UI (--update will warn):")
                for fp in unmapped_manual[:10]:
                    t = master_index["files"].get(fp, {}).get("type", "?")
                    print(f"    [{t}] {fp}")
    print(f"\n  Blueprint mirror → {BLUEPRINT_DIR}/")
    print(f"  Mapping saved    → {BLUEPRINT_INDEX}")
    print(f"  Run --status to review coverage, then --update to sync.")


# ---------------------------------------------------------------------------
# Push: overwrite blueprint with master content + dates
# ---------------------------------------------------------------------------

def cmd_push():
    """Sync all master course content (+ dates) to the blueprint course. Full overwrite."""
    _check_env()

    master_index = _load_json(MASTER_INDEX)
    blueprint_index = _load_json(BLUEPRINT_INDEX)

    if not master_index.get("files"):
        print("ERROR: Master index empty. Run 'canvas_sync.py --pull' first.")
        sys.exit(1)
    if not blueprint_index.get("mappings"):
        print("ERROR: Blueprint mapping empty. Run 'blueprint_sync.py --pull' first.")
        sys.exit(1)
    _saved_match.stop_unless_for(blueprint_index.get("blueprint_course_id"), BLUEPRINT_COURSE_ID, "blueprint_sync.py")

    waiting = _waiting_in_master(master_index, blueprint_index)
    if waiting:
        _say_waiting(waiting, master_index)
        print("Nothing was sent to the Blueprint.")
        sys.exit(1)

    bp_id = BLUEPRINT_COURSE_ID
    mappings = blueprint_index["mappings"]
    pushed_files = []
    pushed = skipped = 0
    global _no_answer_in_a_row
    _no_answer_in_a_row = 0
    unsent: set[str] = set()  # titles not sent, so not published in their module either
    not_done_list: list[str] = []  # done / not done / unsure for the closing report (#445)
    unsure: list[str] = []

    def not_done(label: str, why: str) -> None:
        print(f"    FAILED: {why}")
        not_done_list.append(label)

    matcher = _master_links.Matcher(_read_list, MASTER_COURSE_ID, bp_id)

    def for_blueprint(label: str, text: str | None) -> str | None:
        """The text with the Master's own links pointed at the Blueprint, or None when one
        has no match there: then the item isn't sent (#1122)."""
        new, why = _master_links.rewrite(text, MASTER_COURSE_ID, bp_id, matcher)
        if not why:
            return new
        print("    Not sent: it links to the Master, which students can't open:")
        for w in why:
            print(f"      {w}")
        not_done_list.append(label)
        unsent.add(_slug(master_index["files"].get(label, {}).get("title", "")))
        return None

    held = _assign_to_limit.Kept(_read_list, _get, bp_id)
    kept: dict[tuple, str] = {}  # left unpublished in the Blueprint (#1128)

    def publish_setting(label: str, title: str, kind: str, ref, wanted: bool) -> dict:
        """The setting to send: as in the Master, but work that's unpublished and assigned to no
        one in the Blueprint stays unpublished. Empty when Canvas can't say: then it isn't changed."""
        answer = held.kept(kind, ref) if wanted else False
        if answer is None:
            print("    Whether it's published wasn't changed: Canvas couldn't be read to check who it's assigned to, "
                  "or it's no longer there. Refresh the Blueprint copy")
            not_done_list.append(f"{label} (published or not)")
            return {}
        if answer:
            kept[(kind, str(ref))] = title
        return {"published": wanted and not answer}

    print(f"Syncing master → blueprint course {bp_id}...\n")

    # -----------------------------------------------------------------------
    # 1. Course-level settings
    # -----------------------------------------------------------------------
    master_course = _load_json(MASTER_DIR / "_course.json")
    if master_course:
        # Grading standard
        gs_id = master_course.get("grading_standard_id")
        if gs_id:
            print("  [Settings] grading_standard")
            r = _put(f"/courses/{bp_id}", {"course": {"grading_standard_id": gs_id}})
            if r.get("error"):
                not_done("grading scheme", r["error"])
            else:
                print(f"    OK")
                pushed_files.append("settings/grading_standard")

        # Disable announcements on home page
        print("  [Settings] show_announcements_on_home_page → false")
        r = _put(f"/courses/{bp_id}", {"course": {"show_announcements_on_home_page": False}})
        if not r.get("error"):
            print(f"    OK")
            pushed_files.append("settings/announcements")
        else:
            not_done("announcements on the home page (off)", r["error"][:200])

        # Note: late_policy requires Canvas admin token (instructor token returns 403)
        # Set late_policy manually in Blueprint Settings or ask Canvas admin.

    # -----------------------------------------------------------------------
    # 2. Homepage
    # -----------------------------------------------------------------------
    master_hp = master_index.get("homepage")
    bp_hp = blueprint_index.get("homepage")
    if master_hp and bp_hp:
        hp_path = Path(master_hp["filepath"])
        if hp_path.exists():
            print(f"  [Homepage] {hp_path.name}")
            body = for_blueprint("home page", hp_path.read_text(encoding="utf-8"))
            page_url = bp_hp.get("page_url", "front-page")
            r = {} if body is None else _put(f"/courses/{bp_id}/pages/{page_url}", {"wiki_page": {"body": body}})
            if body is None:
                pass
            elif not r.get("error"):
                print(f"    OK")
                pushed += 1
                pushed_files.append("homepage.html")
            else:
                not_done("home page", r["error"][:200])

    # -----------------------------------------------------------------------
    # 3. Syllabus
    # -----------------------------------------------------------------------
    master_syl = master_index.get("syllabus")
    if master_syl:
        syl_path = Path(master_syl["filepath"])
        if syl_path.exists():
            print(f"  [Syllabus] syllabus.html")
            body = for_blueprint("syllabus", syl_path.read_text(encoding="utf-8"))
            r = {} if body is None else _put(f"/courses/{bp_id}", {"course": {"syllabus_body": body}})
            if body is None:
                pass
            elif not r.get("error"):
                print(f"    OK")
                pushed += 1
                pushed_files.append("syllabus.html")
            else:
                not_done("syllabus", r["error"][:200])

    # -----------------------------------------------------------------------
    # 4. Module items
    # -----------------------------------------------------------------------
    # Pull blueprint module IDs (for new page creation)
    modules_unread = None  # why the blueprint's modules couldn't be read, if they couldn't
    try:
        bp_modules_resp = _get(f"/courses/{bp_id}/modules", params={"per_page": 50})
    except _cr.requests.RequestException as exc:
        bp_modules_resp, modules_unread = None, _no_answer(exc)
    if bp_modules_resp is None and not modules_unread:
        modules_unread = "Canvas answered with an error"
    bp_modules_by_slug = {}
    if bp_modules_resp:
        for m in bp_modules_resp:
            slug = _slug(m.get("name", ""))
            bp_modules_by_slug[slug] = m.get("id")

    for master_fp, master_meta in master_index.get("files", {}).items():
        bp_meta = mappings.get(master_fp)
        master_path = Path(master_fp)
        if not master_path.exists():
            skipped += 1
            continue

        item_type = master_meta.get("type")

        # Unmapped — create new in blueprint if it's a pushable Page
        if not bp_meta:
            if item_type in NO_PUSH_TYPES or item_type == "NewQuiz":
                skipped += 1
                continue
            if item_type in ("Assignment", "Discussion", "Quiz"):
                title = master_meta.get("title", Path(master_fp).stem)
                print(f"  [{item_type}] NEW — add manually in Blueprint UI, then re-run --pull: {title}")
                skipped += 1
                continue
            if item_type == "Page":
                title = master_meta.get("title") or master_path.stem.replace("-", " ").title()
                mod_slug = master_meta.get("module_slug", "")
                if modules_unread:
                    print(f"  [Page] NEW {master_fp}")
                    not_done(master_fp, f"couldn't read the blueprint's modules: {modules_unread}")
                    continue
                # Exact match only — no fuzzy
                bp_mod_id = bp_modules_by_slug.get(mod_slug)
                if not bp_mod_id:
                    print(f"  [Page] NEW {master_fp}")
                    print(f"    SKIP: no exact blueprint module match for slug '{mod_slug}'")
                    skipped += 1
                    continue
                print(f"  [Page] NEW {master_fp}")
                body = for_blueprint(master_fp, master_path.read_text(encoding="utf-8"))
                if body is None:
                    continue
                published = master_meta.get("published", True)
                same_title = held.pages_titled(title)
                if published and same_title is None:
                    not_done(master_fp, "Canvas couldn't be read to check whether the Blueprint keeps it unpublished")
                    continue
                if published and len(same_title or []) == 1:  # the update below reuses this page
                    setting = publish_setting(master_fp, title, "pages", (same_title or [])[0], True)
                    if not setting:
                        continue
                    published = setting["published"]

                def page_by_title(title=title):
                    found = find_pages_by_title(CANVAS_BASE_URL, _headers(), bp_id, title,
                                                request=_http)
                    return found[0].get("url") if len(found) == 1 else None

                # Idempotent upsert (issue #26): reuse an existing same-title
                # blueprint page instead of POSTing a duplicate every run.
                try:
                    page_url, action = upsert_page(
                        CANVAS_BASE_URL, _headers(), bp_id, title, body, published,
                        request=_http,
                    )
                except _cr.UnsureWrite:
                    # Never sent again (#445): look for it by title instead.
                    page_url, action = _cr.settle(page_by_title), "created"
                    if not page_url:
                        print(f"    Unsure: the page may have been created before the connection dropped")
                        unsure.append(master_fp)
                        continue
                    print(f"    (the connection dropped, but the page is in Canvas: it was created)")
                except _cr.requests.RequestException as exc:
                    not_done(master_fp, _no_answer(exc))
                    continue
                if action == "ambiguous":
                    print(f"    SKIP: >1 blueprint page already titled '{title}' — "
                          f"manual review (corrupted state; see #23/#26)")
                    skipped += 1
                    continue
                if action.startswith("error"):
                    not_done(master_fp, f"upsert: {action[6:]}")
                    continue
                matcher.added()  # the next page can link to it
                pushed += 1
                pushed_files.append(master_fp)
                link = f"{master_fp} (link to module)"

                def in_module(page_url=page_url, bp_mod_id=bp_mod_id):
                    return page_in_module(CANVAS_BASE_URL, _headers(), bp_id, bp_mod_id,
                                          page_url, request=_http)

                # Module-item guard (#26): don't re-link a page already in the module.
                try:
                    linked = in_module()
                except _cr.requests.RequestException as exc:
                    print(f"    {action.upper()} → {page_url}")
                    not_done(link, f"couldn't check the module: {_no_answer(exc)}")
                    continue
                if linked:
                    print(f"    {action.upper()} → {page_url} (already in module; not re-added)")
                    continue
                try:
                    r2 = _http(
                        "POST",
                        f"{CANVAS_BASE_URL}/api/v1/courses/{bp_id}/modules/{bp_mod_id}/items",
                        headers=_headers(),
                        json={"module_item": {"type": "Page", "page_url": page_url, "position": 1}},
                        timeout=20,
                    )
                except _cr.UnsureWrite:
                    # Never sent again (#445): look in the module instead.
                    if _cr.settle(in_module):
                        print(f"    {action.upper()} → {page_url} (linked to module; the "
                              f"connection dropped, but the link is in Canvas)")
                    else:
                        print(f"    {action.upper()} → {page_url}; Unsure whether it was linked to the module")
                        unsure.append(link)
                    continue
                except _cr.requests.RequestException as exc:
                    print(f"    {action.upper()} → {page_url}")
                    not_done(link, _no_answer(exc))
                    continue
                if r2.status_code < 400:
                    print(f"    {action.upper()} → {page_url} (linked to module)")
                else:
                    print(f"    {action.upper()} → {page_url}")
                    not_done(link, f"couldn't add it to the module: {r2.text[:100]}")
            else:
                skipped += 1
            continue

        bp_canvas_id = bp_meta.get("blueprint_canvas_id")
        bp_page_url = bp_meta.get("blueprint_page_url")

        if item_type in NO_PUSH_TYPES:
            skipped += 1
            continue

        print(f"  [{item_type}] {master_fp}")
        ok = False

        if item_type == "Page" and bp_page_url:
            body = for_blueprint(master_fp, master_path.read_text(encoding="utf-8"))
            if body is None:
                continue
            r = _put(f"/courses/{bp_id}/pages/{bp_page_url}", {
                "wiki_page": {
                    "body": body,
                    **publish_setting(master_fp, master_meta.get("title", ""), "pages", bp_page_url,
                                master_meta.get("published", True)),
                }
            })
            ok = not r.get("error")
            if not ok:
                print(f"    FAILED: {r.get('error')}")

        elif item_type == "Assignment" and bp_canvas_id:
            data = json.loads(master_path.read_text(encoding="utf-8"))
            text = for_blueprint(master_fp, data.get("description"))
            if text is None:
                continue
            payload = {
                "assignment": {
                    "description": text,
                    "points_possible": data.get("points_possible"),
                    **publish_setting(master_fp, master_meta.get("title", ""), "assignments", bp_canvas_id,
                                data.get("published", True)),
                    "due_at": data.get("due_at"),
                    "lock_at": data.get("lock_at"),
                    "unlock_at": data.get("unlock_at"),
                }
            }
            limit = _assign_to_limit.keep(_get, bp_id, "assignments", bp_canvas_id)
            if limit is None:
                print(f"    {_assign_to_limit.CANT_READ}")
                not_done_list.append(master_fp)
                continue
            payload["assignment"].update(limit)
            r = _put(f"/courses/{bp_id}/assignments/{bp_canvas_id}", payload)
            ok = not r.get("error")
            if not ok:
                print(f"    FAILED: {r.get('error')}")

        elif item_type == "Discussion" and bp_canvas_id:
            data = json.loads(master_path.read_text(encoding="utf-8"))
            text = for_blueprint(master_fp, data.get("message", data.get("description")))
            if text is None:
                continue
            payload = {
                "title": data.get("title", ""),
                "message": text,
                **publish_setting(master_fp, master_meta.get("title", ""), "discussion_topics", bp_canvas_id,
                            data.get("published", True)),
                "delayed_post_at": data.get("unlock_at"),
                "lock_at": data.get("lock_at"),
            }
            r = _put(f"/courses/{bp_id}/discussion_topics/{bp_canvas_id}", payload)
            ok = not r.get("error")
            if not ok:
                print(f"    FAILED: {r.get('error')}")

        elif item_type == "Quiz" and bp_canvas_id:
            data = json.loads(master_path.read_text(encoding="utf-8"))
            text = for_blueprint(master_fp, data.get("description"))
            if text is None:
                continue
            payload = {
                "quiz": {
                    "description": text,
                    "due_at": data.get("due_at"),
                    "lock_at": data.get("lock_at"),
                    "unlock_at": data.get("unlock_at"),
                }
            }
            limit = _assign_to_limit.keep(_get, bp_id, "quizzes", bp_canvas_id)
            if limit is None:
                print(f"    {_assign_to_limit.CANT_READ}")
                not_done_list.append(master_fp)
                unsent.add(_slug(master_meta.get("title", "")))
                continue
            payload["quiz"].update(limit)
            r = _put(f"/courses/{bp_id}/quizzes/{bp_canvas_id}", payload)
            ok = not r.get("error")
            if not ok:
                print(f"    FAILED: {r.get('error')}")

        else:
            print(f"    SKIP: {item_type} (no canvas_id or unsupported)")
            skipped += 1
            continue

        if ok:
            print(f"    OK")
            pushed += 1
            pushed_files.append(master_fp)
        else:
            not_done_list.append(master_fp)

    # -----------------------------------------------------------------------
    # 5. Module structure: published state, prerequisites, item order + published
    # -----------------------------------------------------------------------
    print(f"\n  [Modules] syncing structure...")

    # Load master module metadata from course/_module.json files
    master_modules = []
    for mod_dir in sorted(MASTER_DIR.iterdir()):
        mf = mod_dir / "_module.json"
        if mf.exists():
            data = _load_json(mf)
            data["_dir_slug"] = mod_dir.name
            master_modules.append(data)
    master_modules.sort(key=lambda m: m.get("position", 999))

    live_modules = _read_list(f"/courses/{bp_id}/modules") or []
    live_slugs = {m.get("id"): _slug(m.get("name") or "") for m in live_modules}

    # Load blueprint module metadata from blueprint_course/_module.json files
    # Build both a slug→data dict AND a flat list for _confirm_module_match
    bp_modules_by_slug = {}
    bp_modules_list = []  # flat list used for duplicate detection
    for mod_dir in sorted(BLUEPRINT_DIR.iterdir()):
        mf = mod_dir / "_module.json"
        if mf.exists():
            data = _load_json(mf)
            slug = _slug(data.get("title", mod_dir.name))
            bp_modules_by_slug[slug] = data
            bp_modules_list.append(data)
    # A renamed module's folder from before stays in the Blueprint copy: its old title mustn't
    # catch another of the Master's modules (#1127).
    folder_ids = [m.get("canvas_id") for m in bp_modules_list]
    for data in bp_modules_list:
        ident, slug = data.get("canvas_id"), _slug(data.get("title", ""))
        if folder_ids.count(ident) > 1 and live_slugs.get(ident, slug) != slug and bp_modules_by_slug.get(slug) is data:
            del bp_modules_by_slug[slug]

    unsure_modules: list[str] = []
    module_states = {m.get("id"): bool(m.get("published")) for m in live_modules if "published" in m}

    copied: list = []  # read once, and only when a module has no match

    def why_no_module(master_mod: dict) -> str:
        if not copied:
            copied.append(_copied_modules())
        return _why_not_matched(master_mod, live_modules, copied[0])

    # Walk master modules in position order, exact match only
    sprint_bp_mod_ids = []  # collect sprint module IDs for prerequisite chaining
    sprint_titles = []
    for master_mod in master_modules:
        master_title = master_mod.get("title", "")
        bp_mod = bp_modules_by_slug.get(_slug(master_title))
        if not bp_mod:
            print(f"    SKIP module ({why_no_module(master_mod)}): {master_title}")
            continue

        if sum(_slug(m.get("title", "")) == _slug(master_title) for m in master_modules) > 1:
            print(f"    Not done: {master_title}: the Master has another module whose title differs only in "
                  "punctuation or capitals. Rename one in the Master, then refresh both copies")
            not_done_list.append(f"{master_title}: another module has nearly the same title")
            continue

        same_title = sum(_slug(m.get("name", "")) == _slug(master_title) for m in live_modules)
        if same_title > 1:
            print(f"    Not done: {master_title}: the Blueprint has {same_title} modules with this title. Rename or "
                  "remove one in Canvas, then refresh the Blueprint copy")
            not_done_list.append(f"{master_title}: {same_title} modules with this title")
            continue

        bp_mod_id = bp_mod.get("canvas_id")
        master_published = master_mod.get("published", True)

        # Warn if all master module items are non-pushable (module will be empty in blueprint)
        master_items = master_mod.get("items", [])
        pushable_items = [it for it in master_items
                          if it.get("type") not in NO_PUSH_TYPES
                          and it.get("type") not in ("NewQuiz",)]
        if master_items and not pushable_items:
            print(f"    WARNING: '{master_title}' has {len(master_items)} item(s) but none can be sent "
                  f"through the API (all New Quizzes or external tools) — module will be empty in blueprint")

        # Set module published state, unless it's already that
        wanted = "published" if master_published else "unpublished"
        if module_states.get(bp_mod_id) == bool(master_published):
            print(f"    {master_title}: already {wanted}")
            why = None
        else:
            why = _put(f"/courses/{bp_id}/modules/{bp_mod_id}", form=_module_state.form(master_published)).get("error")
            if not why:
                try:
                    why = _module_state.problem(_get(f"/courses/{bp_id}/modules/{bp_mod_id}"), master_published)
                except _cr.requests.RequestException:
                    why = _module_state.problem(None, master_published)
            print(f"    {master_title}: {wanted} → "
                  f"{('Unsure: ' if why == _module_state.UNSURE else 'Not done: ') + why[:80] if why else 'Done'}")
        if why is None:
            pass
        elif why == _module_state.UNSURE:
            unsure_modules.append(master_title)
        elif not why:
            pushed_files.append(f"module/{master_title}/published")
        else:
            not_done_list.append(f"{master_title}: published or not")

        # Track sprint modules for prerequisite chaining
        if "sprint" in _slug(master_title) or "project" in _slug(master_title):
            sprint_bp_mod_ids.append(bp_mod_id)
            sprint_titles.append(master_title)

        # Sync module item published state + position by title-matching
        bp_items_by_title = {
            _slug(item.get("title", "")): item
            for item in bp_mod.get("items", [])
        }
        for master_item in master_mod.get("items", []):
            item_title = master_item.get("title", "")
            item_slug = _slug(item_title)
            bp_item = bp_items_by_title.get(item_slug)
            if not bp_item:
                continue
            bp_item_id = bp_item.get("module_item_id")
            master_item_published = master_item.get("published", True)
            master_position = master_item.get("position")
            payload = {}
            # Publishing a quiz's item saves the quiz, which can un-hide it (L67).
            if master_item_published != bp_item.get("published") and item_slug not in unsent:
                kind = _KINDS.get(bp_item.get("type", ""))
                state = {"published": master_item_published} if not kind else publish_setting(
                    f"{master_title}: {item_title}", item_title, kind,
                    bp_item.get("page_url") or bp_item.get("content_id"), master_item_published)
                if state and state["published"] != bp_item.get("published"):
                    payload["module_item[published]"] = str(state["published"]).lower()
            if master_position and master_position != bp_item.get("position"):
                payload["module_item[position]"] = master_position
            if payload:
                r2 = _put(f"/courses/{bp_id}/modules/{bp_mod_id}/items/{bp_item_id}", form=payload)
                if r2.get("error"):
                    print(f"      item '{item_title}': FAILED {r2['error'][:80]}")
                    not_done_list.append(f"{master_title}: {item_title} (published or position)")

    # Wire prerequisite chain for sprint modules (Sprint N requires Sprint N-1)
    if len(sprint_bp_mod_ids) > 1:
        print(f"    Prerequisites: chaining {len(sprint_bp_mod_ids)} sprint modules...")
        for i in range(1, len(sprint_bp_mod_ids)):
            r = _put(f"/courses/{bp_id}/modules/{sprint_bp_mod_ids[i]}",
                     form={"module[prerequisite_module_ids][]": sprint_bp_mod_ids[i - 1]})
            if r.get("error"):
                print(f"      prereq chain {i}: FAILED {r['error'][:80]}")
                not_done_list.append(f"{sprint_titles[i]}: its prerequisite module")
        if not any(label.endswith(": its prerequisite module") for label in not_done_list):
            print(f"    Prerequisites: OK")
            pushed_files.append("modules/prerequisites")

    # -----------------------------------------------------------------------
    # Summary
    # -----------------------------------------------------------------------
    # Done / not done / unsure (#445). Running the update again is safe: it
    # updates in place, and checks by title (and the module) before creating.
    if kept:
        print(f"\n  Left unpublished in the Blueprint, because they're assigned to no one there, or only through Assign-to cards: {', '.join(kept.values())}.\n"
              "  Publish them with blueprint_publish.py once they're assigned to no one in every Course Section.")
    stopped = _no_answer_in_a_row >= _NO_ANSWER_LIMIT
    print(f"\nUpdate stopped: Canvas didn't answer {_NO_ANSWER_LIMIT} times in a row, so "
          f"nothing more was sent." if stopped else f"\nSync complete.")
    print(f"  {pushed} updated, {skipped} skipped (unmapped/no-API), "
          f"{len(not_done_list)} not done, {len(unsure) + len(unsure_modules)} unsure")
    if not_done_list:
        print(f"\nNot done: {len(not_done_list)}. Running the update again is safe; it sends "
              f"everything again:")
        for label in not_done_list[:10]:
            print(f"  - {label}")
        if len(not_done_list) > 10:
            print(f"  … and {len(not_done_list) - 10} more")
    if unsure:
        print(f"\nUnsure: {len(unsure)} new page(s) or module link(s) may have been made "
              f"before the connection dropped. The next update looks for them first (a page "
              f"by its title, a link in its module), so running it again won't duplicate them:")
        for label in unsure[:10]:
            print(f"  - {label}")
    if unsure_modules:
        print(f"\nUnsure: whether these modules are published as in the Master, because they couldn't be read back. "
              f"The next update looks again: {', '.join(unsure_modules)}")
    if not_done_list:
        print(f"  NOTE: late_policy requires Canvas admin token — set manually in Blueprint Settings.")
    note = _questions_note(master_index)
    if note:
        print(note)
    _log(f"[BLUEPRINT UPDATE] {pushed} updated, {skipped} skipped, "
         f"{len(not_done_list)} not done, {len(unsure) + len(unsure_modules)} unsure", pushed_files)
    print(f"  Logged → {BLUEPRINT_LOG}")


# ---------------------------------------------------------------------------
# Status: show mapping coverage
# ---------------------------------------------------------------------------

def _questions_note(master_index: dict) -> str:
    """#1115: said each time, because the quiz itself is updated and looks finished."""
    n = sum(1 for m in master_index.get("files", {}).values()
            if isinstance(m, dict) and m.get("questions_path"))
    return (f"  NOTE: the questions and question groups of {n} Classic Quiz(zes) aren't sent to the "
            "Blueprint, only the quiz's settings, text and dates. Copy the quiz with blueprint_copy.py." if n else "")


def cmd_status():
    """Show what would be synced from master to blueprint."""
    master_index = _load_json(MASTER_INDEX)
    blueprint_index = _load_json(BLUEPRINT_INDEX)

    if not master_index.get("files"):
        print("Master index not found. Run 'canvas_sync.py --pull' first.")
        return
    if not blueprint_index.get("mappings"):
        print("Blueprint mapping not found. Run 'blueprint_sync.py --pull' first.")
        return
    _saved_match.stop_unless_for(blueprint_index.get("blueprint_course_id"), BLUEPRINT_COURSE_ID, "blueprint_sync.py")

    waiting = _waiting_in_master(master_index, blueprint_index)
    if waiting:
        _say_waiting(waiting, master_index)

    mappings = blueprint_index["mappings"]
    total = len(master_index["files"])
    mapped = sum(1 for fp in master_index["files"] if fp in mappings)

    pushable_types = {"Page", "Assignment", "Discussion", "Quiz"}
    pushable = sum(
        1 for fp, meta in master_index["files"].items()
        if fp in mappings and meta.get("type") in pushable_types
    )

    # Date coverage: how many mapped assignments have due_at in master
    dated = sum(
        1 for fp, meta in master_index["files"].items()
        if fp in mappings and meta.get("type") in ("Assignment", "Quiz", "Discussion")
        and Path(fp).exists()
        and json.loads(Path(fp).read_text()).get("due_at")
    )

    print(f"Blueprint sync status")
    print(f"  Blueprint course:  {blueprint_index.get('blueprint_course_id')}")
    print(f"  Blueprint mirror:  {BLUEPRINT_DIR}/")
    print(f"  Last pull:         {blueprint_index.get('pulled_at', 'never')}")
    print(f"  Master items:      {total}")
    print(f"  Mapped:            {mapped}")
    print(f"  Will update:       {pushable} (Page/Assignment/Discussion/Quiz, with dates)")
    print(f"  Skipped (no API):  {mapped - pushable} (New Quizzes, external tools and the like)")
    print(f"  Unmapped:          {total - mapped} (not found in blueprint)")
    print(f"  Items with due_at: {dated}")
    note = _questions_note(master_index)
    if note:
        print(note)

    if blueprint_index.get("unmapped_master"):
        pushable_unmapped = [fp for fp in blueprint_index["unmapped_master"]
                             if master_index["files"].get(fp, {}).get("type") not in NO_PUSH_TYPES
                             and master_index["files"].get(fp, {}).get("type") != "NewQuiz"]
        if pushable_unmapped:
            print(f"\n  Unmapped master items the API can send (will be created as new):")
            for fp in pushable_unmapped:
                t = master_index["files"].get(fp, {}).get("type", "?")
                print(f"    [{t}] {fp}")


def _waiting_in_master(master_index: dict, blueprint_index: dict) -> list[str]:
    """The Master's pages with changes not yet sent to the Master course that this run would
    send to the Blueprint (#864): pages, the home page, the syllabus, and the assignments,
    discussions and Classic Quizzes the Blueprint already has."""
    mappings = blueprint_index.get("mappings", {})
    pending = pending_changes(master_index)
    changed = pending["changed"]
    sends = {"Homepage": master_index.get("homepage") and blueprint_index.get("homepage"),
             "Syllabus": master_index.get("syllabus")}
    special = [fp for label, fp in pending["special"]
               if sends.get(label) and master_index[label.lower()].get("hash")]
    # A page the Blueprint doesn't have yet counts too: this folder can't tell whether the
    # Blueprint has gained its module since the last refresh.
    return special + [fp for fp, meta in changed
                      if (meta.get("type") == "Page" or fp in mappings
                          and meta.get("type") in ("Assignment", "Discussion", "Quiz"))
                      and meta.get("hash") and Path(fp).is_file()]


def _say_waiting(waiting: list[str], master_index: dict) -> None:
    files = master_index.get("files", {})
    syllabus = (master_index.get("syllabus") or {}).get("filepath")
    kinds = Counter(files.get(fp, {}).get("type", "Page").lower() for fp in waiting if fp != syllabus)
    parts = [f"{n} {'quizze' if kind == 'quiz' and n != 1 else kind}{'s' if n != 1 else ''}"
             for kind in ("page", "assignment", "discussion", "quiz") if (n := kinds[kind])]
    parts += ["the syllabus"] if syllabus in waiting else []
    what = " and ".join([", ".join(parts[:-1]), parts[-1]] if len(parts) > 1 else parts)
    print(f"{what[0].upper()}{what[1:]} {'has' if len(waiting) == 1 else 'have'} changes not yet "
          "sent to the Master course; update the Master course first.")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    force_utf8_console()  # Fix issue #123 — Windows cp1252 console crash

    parser = argparse.ArgumentParser(
        description="Sync master Canvas course → Blueprint course (one-way overwrite)"
    )
    parser.add_argument("--version", action="version",
                        version=f"canvas-toolbox {__version__}")
    parser.add_argument("--pull", action="store_true",
                        help="Full init: pull blueprint into blueprint-copy/ (blueprint_course/ by the old names) + build ID mapping")
    add_update_flag(parser, action="store_true",
                        help="Sync master content + dates → blueprint (full overwrite)")
    parser.add_argument("--status", action="store_true",
                        help="Show mapping coverage and what would be synced")
    parser.add_argument("--allow-enrolled", action="store_true",
                        help="bypass the startup safety guard (#27)")
    args = parser.parse_args()
    note_old_flag()
    _folders.check()  # #826: stop before anything if old and new folder names mix

    # Startup safety guard (#27): source = MASTER_COURSE_ID (read on every
    # mode), target = BLUEPRINT_COURSE_ID (write on --update).
    if args.pull or args.update or args.status:
        _course_guard(CANVAS_BASE_URL, _headers(), MASTER_COURSE_ID, "read",
                      allow_override=args.allow_enrolled,
                      label="source (MASTER_COURSE_ID)")
    if args.update or (args.status and BLUEPRINT_COURSE_ID):
        _course_guard(CANVAS_BASE_URL, _headers(), BLUEPRINT_COURSE_ID, "write" if args.update else "preview",
                      allow_override=args.allow_enrolled,
                      label="target (BLUEPRINT_COURSE_ID)")

    if args.pull:
        try:
            cmd_pull()
        except _cr.requests.RequestException as exc:
            # A pull only reads, and the mapping is saved only at the end (#445).
            print(f"\n{_no_answer(exc)}, so the refresh from Canvas stopped partway. Nothing "
                  f"in Canvas was changed and the mapping wasn't saved; running it again is safe.")
            sys.exit(1)
    elif args.update:
        cmd_push()
    elif args.status:
        cmd_status()
    else:
        parser.print_help()


if __name__ == "__main__":
    main()

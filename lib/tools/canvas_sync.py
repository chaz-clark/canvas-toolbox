"""
canvas_sync.py

Local mirror of a Canvas course. Pulls instructor-authored content into a
folder structure, tracks content hashes, and pushes changes back to Canvas.

Source of truth: local files. Canvas is the delivery target.
Conflict rule: an update sends what changed locally, but leaves alone an item changed
in Canvas since the last refresh (#646) unless --overwrite names it. To accept a Canvas
edit, use --pull (no path) to re-sync the full course, or --pull <path> for one file.

Usage:
    uv run python canvas_sync.py --pull               # full course pull (alias for --init)
    uv run python canvas_sync.py --pull <path>        # re-pull one file from Canvas
    uv run python canvas_sync.py --update             # update Canvas with all local changes
    uv run python canvas_sync.py --update course/sprint-1-setup-dag-demo/sprint-1-overview.html  # one item
uv run python canvas_sync.py --update sprint-1-setup-dag-demo  # one module's folder, its whole name
    uv run python canvas_sync.py --status             # show local changes not yet pushed
    uv run python canvas_sync.py --init               # same as --pull (full course pull)

    Add --quiet to any command to suppress per-file output lines.

Folder structure:
    course/
      _course.json
      sprint-1-setup-dag-demo/
        _module.json          # module metadata: position, published, canvas_id, item order;
                              # and the settings an update sends (#956): prerequisites (titles),
                              # require_sequential_progress, requirement_mode, and each item's
                              # completion_requirement; and its title (a new one is sent after
                              # every module's settings; the next refresh moves the module's
                              # folders to the name the new title gives)
        sprint-1-overview.html
        w01-reading-quiz-ch1.json
        w01-standup-report.json
      sprint-2-api-dag/
        _module.json
        ...
    .canvas/index.json        # canvas_ids, slugs, hashes — sync state

Item types pulled:
    Page        → .html  (body only, metadata in _module.json items list)
    Assignment  → .json  (name, description, points, due_at, submission_types, allowed_extensions, omit_from_final_grade)
    Discussion  → .json  (title, message, todo_date, published)
    Quiz        → .json  (title, description, points_possible, time_limit, allowed_attempts, shuffle_answers, due_at via assignment_id)
    ExternalTool, SubHeader, ExternalUrl → .json (metadata only, no editable body)

Items NOT pulled (Canvas-generated, not instructor-authored):
    Gradebook, submissions, enrollments, analytics, student data
"""

import argparse
import _folders  # #826: the course folder's folders, old names or new
import difflib
from _write_flag import add_write_flag  # #585: flags that change Canvas
import hashlib
import contextlib
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any, NoReturn, Optional

import requests

import _assign_to_cards  # #894: each item's Assign-to cards, students counted
import _json_report as _out  # --json: one JSON answer for programs (#1057)
import _change_result as _result  # #1053: tells a plan how this change ended
import _canvas_retry as _cr  # retry through a dropped connection; never re-send an unsure create (#445)
from _update_flag import add_update_flag, note_old_flag  # --update / --push (#493)

import _quiz_questions as _qq  # #996: a Classic Quiz's questions file
import _quiz_rebuild  # #996 7c: students get a published quiz's new questions
import _question_banks as _qb  # #1002: a Classic question bank's file
from _course_rebind import (apply_rebind, index_target, plan_rebind,
                             summarize)

from __toolbox_version__ import __version__
from canvas_course_guard import enforce as _course_guard
# Local sync state, read without Canvas (#806: the update reminder's hook runs it on
# the computer's own Python, without this tool's packages).
from _sync_state import (_COURSE_DATE_FIELDS, _course_pushable_hash, _file_hash,  # noqa: F401
                         scheme_changed, scheme_value,
                         _special_file_changes, newquiz_edited, newquizzes_not_recorded, pending_changes,
                         module_changed, module_file, module_settings,
                         module_settings_changed, module_title, module_title_changed,
                         requirement_value, settings_differ)

# Load .env via the shared helper — finds .env regardless of where the tool
# is invoked from (issue #43). Walks up from CWD, then __file__ as fallback.
try:
    from _env_loader import load_env
    load_env()
except ImportError:
    pass

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

CANVAS_API_TOKEN = os.environ.get("CANVAS_API_TOKEN", "")
_raw_url = os.environ.get("CANVAS_BASE_URL", "").strip().rstrip("/")
if _raw_url and not _raw_url.startswith("http"):
    _raw_url = "https://" + _raw_url
CANVAS_BASE_URL = _raw_url
CANVAS_COURSE_ID = os.environ.get("CANVAS_COURSE_ID", "")

QUIET = False  # set to True via --quiet flag; suppresses per-file output lines
PUSH_LOG = Path(".canvas/push_log.md")


def _vprint(*args, **kwargs):
    """Print only when not in quiet mode."""
    if not QUIET:
        print(*args, **kwargs)


def _log_push(summary: str, comment: str, files_pushed: list[str], direction: str = "update") -> None:
    """Append a commit-style entry to .canvas/push_log.md."""
    from datetime import datetime, timezone
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    PUSH_LOG.parent.mkdir(parents=True, exist_ok=True)
    with PUSH_LOG.open("a", encoding="utf-8") as f:
        f.write(f"\n## [{direction.upper()}] {summary}\n")
        f.write(f"_{ts}_\n\n")
        if comment:
            f.write(f"{comment}\n\n")
        for fp in files_pushed:
            f.write(f"- {fp}\n")
        f.write("\n")

COURSE_DIR = _folders.folder("canvas")
COURSE_SRC_DIR = _folders.folder("text")
INDEX_PATH = Path(".canvas/index.json")
# #672: Markdown pages a refresh moves aside when their item is gone from Canvas
# (kept, not deleted: the instructor may have edited them).
REMOVED_DIR = Path(".canvas/removed")

# Item types with no editable body — store as metadata-only JSON
METADATA_ONLY_TYPES = {"ExternalTool", "ExternalUrl", "ContextModuleSubHeader"}


# ---------------------------------------------------------------------------
# Canvas API helpers
# ---------------------------------------------------------------------------

# Creates this run that may or may not have reached Canvas (#445). Reported at the
# end of the run: check Canvas before running them again, or they may be duplicated.
_UNSURE: list[str] = []


def _report_unsure() -> None:
    if _UNSURE:
        print(f"\nUnsure: {len(_UNSURE)} create(s) may have reached Canvas before the "
              f"connection dropped. Check Canvas before running them again, or they may "
              f"be duplicated:")
        for item in _UNSURE[:10]:
            print(f"  - {item}")


def _http(method: str, url: str, **kwargs):
    """Every Canvas call goes through the retry rules (#445), with this module's
    `requests`, so anything that replaces it (tests) still applies."""
    return _cr.request(method, url, client=requests, **kwargs)


def _headers() -> dict:
    return {"Authorization": f"Bearer {CANVAS_API_TOKEN}", "Content-Type": "application/json"}


_LAST_GET_ERROR = ""  # Canvas's text for the last refused GET (#646)
_LAST_GET_STATUS = 0  # its HTTP status (#925)
# What the check before sending read from Canvas for the item being sent (#856).
_SEEN: dict = {"text": None}
# Every refused GET's status, 0 for no answer, to tell a full refresh (#1039)
_GET_REFUSED: list[int] = []


def _get(endpoint: str, params: Optional[dict] = None) -> list | dict:
    """GET with automatic pagination."""
    url: Optional[str] = f"{CANVAS_BASE_URL}/api/v1{endpoint}"
    results: list = []
    while url:
        resp = _http("GET", url, headers=_headers(), params=params, timeout=20)
        if resp.status_code >= 400:
            global _LAST_GET_ERROR, _LAST_GET_STATUS
            _LAST_GET_ERROR = resp.text[:200]  # #646: "does not exist" → the rebind hint
            _LAST_GET_STATUS = resp.status_code
            _GET_REFUSED.append(resp.status_code)
            print(f"  ERROR {resp.status_code}: {resp.text[:200]}")
            return []
        data = resp.json()
        if isinstance(data, list):
            results.extend(data)
        else:
            return data  # single object
        # Follow Canvas pagination
        url = None
        link = resp.headers.get("Link", "")
        for part in link.split(","):
            if 'rel="next"' in part:
                url = part.split(";")[0].strip().strip("<>")
        params = None  # params already in URL after first page
    return results


def _put(endpoint: str, payload: dict) -> dict:
    url = f"{CANVAS_BASE_URL}/api/v1{endpoint}"
    try:
        resp = _http("PUT", url, headers=_headers(), json=payload, timeout=20)
    except _cr.requests.RequestException as exc:
        return {"error": f"Canvas didn't answer after several tries ({type(exc).__name__}); "
                         f"not done, and safe to run again", "status_code": None}
    if resp.status_code >= 400:
        return {"error": resp.text[:300], "status_code": resp.status_code}
    body = resp.json() if resp.text else {}
    return {"success": True, "status_code": resp.status_code, "id": body.get("id"), "url": body.get("url")}


def _post(endpoint: str, payload: dict) -> dict:
    url = f"{CANVAS_BASE_URL}/api/v1{endpoint}"
    try:
        resp = _http("POST", url, headers=_headers(), json=payload, timeout=20)
    except _cr.UnsureWrite as exc:
        _UNSURE.append(f"POST {endpoint}")
        return {"error": str(exc), "status_code": None, "unsure": True}
    except _cr.requests.RequestException as exc:
        return {"error": f"Canvas didn't answer ({type(exc).__name__}); not done",
                "status_code": None}
    if resp.status_code >= 400:
        return {"error": resp.text[:300], "status_code": resp.status_code}
    body = resp.json() if resp.text else {}
    return {"success": True, "status_code": resp.status_code, "id": body.get("id"), "url": body.get("url")}


# ---------------------------------------------------------------------------
# Index helpers
# ---------------------------------------------------------------------------

def _load_index() -> dict:
    if INDEX_PATH.exists():
        return json.loads(INDEX_PATH.read_text())
    return {"course_id": CANVAS_COURSE_ID, "base_url": CANVAS_BASE_URL, "files": {}, "modules": []}


def _save_index(index: dict) -> None:
    INDEX_PATH.parent.mkdir(parents=True, exist_ok=True)
    INDEX_PATH.write_text(json.dumps(index, indent=2, default=str))


def _utc_now() -> str:
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat()


def _record_full_refresh(index: dict, unread: bool) -> None:
    """When the course folder last held everything Canvas has (#1039). Not after a refresh
    that left something `unread`: the folder may be behind there."""
    if not unread:
        index["last_full_refresh"] = _utc_now()


def _reached_canvas(before: dict) -> bool:
    """Whether a change landed, or may have, since `before` (a copy of _cr.WRITES)."""
    return any(_cr.WRITES[k] > before[k] for k in ("landed", "unsure"))


def _record_update(index: dict, sent: bool) -> None:
    """When an update last sent Canvas something, or may have (#1039)."""
    if sent:
        index["last_update"] = _utc_now()


# --- Did Canvas change since the last refresh? (#646) -------------------------------
# A refresh records each item's text as Canvas held it ("canvas_hash"); an update
# compares Canvas's text now with it before sending, and records it again by reading
# the item back after each send Canvas answered (Canvas tidies HTML and dates, so the
# course folder's file is not what Canvas holds). Hashing the text, not the file,
# keeps Windows line endings out of it. An item with no recorded version (refreshed
# before this check, rebound to another course, or a read-back that failed) is sent
# unchecked, as before #646, and the run says so; it's checked from then on.

def _text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _item_text(kind: str, data) -> str:
    """The text a refresh writes for an item: a page's body, or the fields as JSON."""
    if kind in ("Page", "homepage", "syllabus"):
        return data
    # An item's Assign-to cards are recorded but not part of what an update checks: a
    # student's new Assign-to card isn't a change to the item's own content (#894).
    if isinstance(data, dict) and "assign_to" in data:
        data = {k: v for k, v in data.items() if k != "assign_to"}
    return json.dumps(data, indent=2, default=str)


def _canvas_text(kind: str, meta: dict) -> Optional[str]:
    """What a refresh would write for this item from Canvas now; None if Canvas
    couldn't be read. Raises requests.RequestException when Canvas doesn't answer."""
    cid = CANVAS_COURSE_ID
    if kind == "Page":
        return _pull_page(cid, meta.get("page_url"))
    if kind == "homepage":
        data = _get(f"/courses/{cid}/front_page")
        if not isinstance(data, dict) or data.get("errors"):
            return None
        return data.get("body") or ""
    if kind == "syllabus":
        course = _get(f"/courses/{cid}?include[]=syllabus_body")
        if not isinstance(course, dict) or course.get("errors"):
            return None
        return course.get("syllabus_body") or ""
    if kind == "newquiz_sidecar":
        sidecar = _pull_new_quiz_sidecar(cid, meta.get("canvas_id"))
        return _item_text(kind, sidecar) if sidecar else None
    pull = {"Assignment": _pull_assignment, "NewQuiz": _pull_assignment,
            "Discussion": _pull_discussion, "Quiz": _pull_quiz}.get(kind)
    if not pull or not meta.get("canvas_id"):
        return None
    pulled = pull(cid, meta["canvas_id"])
    return _item_text(kind, pulled) if pulled else None


def _version_checks(kind: str, meta: dict) -> list:
    """(what to read, where its version is recorded). A New Quiz's questions only
    count when this run may send them."""
    checks = [(kind, "canvas_hash")]
    if kind == "NewQuiz" and meta.get("settings_path") and newquiz_write_enabled():
        checks.append(("newquiz_sidecar", "sidecar_canvas_hash"))
    return checks


# An assignment's peer-review settings, in its file only when peer review is on (#979),
# so an assignment without it keeps the file it had. An update sends whichever of them
# the file holds; a file without them leaves Canvas's alone.
_PEER_REVIEW_FIELDS = ("peer_reviews", "automatic_peer_reviews", "peer_review_count",
                       "anonymous_peer_reviews", "peer_reviews_assign_at")
# Canvas peer reviews only these (L22); an update won't turn it on for another kind.
_PEER_REVIEWABLE = {"online_text_entry", "online_upload"}
# On an index entry: its Canvas version was recorded with the peer-review settings.
_PEER_MARK = "peer_review_recorded"


def _mark_recorded(kind: str, entry: dict) -> None:
    if kind == "Assignment":
        entry[_PEER_MARK] = True


def _recorded_before_979(kind: str, meta: dict, text: str, file_data: dict | None) -> bool:
    """An assignment whose Canvas version was recorded before #979, without its
    peer-review settings, and whose file holds none of them. Canvas's other fields
    matching that record means nothing else changed; the update sends no peer-review
    settings, so Canvas's stay as they are. Canvas's settings then were never
    recorded, so a change to them since can't be told apart, only left alone."""
    if kind != "Assignment" or meta.get(_PEER_MARK) or file_data is None \
            or set(file_data) & set(_PEER_REVIEW_FIELDS):
        return False
    try:
        d = json.loads(text)
    except ValueError:
        return False
    if not (isinstance(d, dict) and d.get("peer_reviews")):
        return False
    old = {k: v for k, v in d.items() if k not in _PEER_REVIEW_FIELDS}
    return _text_hash(_item_text(kind, old)) == meta.get("canvas_hash")


def _canvas_check(kind: str, meta: dict, recorded: str, file_data: dict | None = None) -> str:
    """same / changed / unchecked (no recorded version) / unreadable / missing / no_answer."""
    global _LAST_GET_ERROR
    if not meta.get(recorded):
        return "unchecked"
    _LAST_GET_ERROR = ""
    try:
        text = _canvas_text(kind, meta)
    except _cr.requests.RequestException:
        return "no_answer"
    if text is None:
        return "missing" if "does not exist" in _LAST_GET_ERROR.lower() else "unreadable"
    _SEEN["text"] = text
    if _text_hash(text) == meta[recorded] or (
            recorded == "canvas_hash" and _recorded_before_979(kind, meta, text, file_data)):
        return "same"
    return "changed"


_NOT_SENT = {
    "changed": "Not tried: this was changed in Canvas since your last refresh, so I left "
               "Canvas's version alone.",
    "unreadable": "Not tried: I couldn't read Canvas's copy to check whether it changed, "
                  "so I didn't send it.",
    "missing": "Not tried: Canvas says this item doesn't exist in this course, so I "
               "didn't send it.",
    "no_answer": "Not tried: Canvas didn't answer when I checked whether it changed. "
                 "Safe to run again.",
}


def _file_data(label: str) -> dict | None:
    try:
        d = json.loads(Path(label).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return d if isinstance(d, dict) else None


def _ok_to_send(label: str, kind: str, meta: dict, overwrite: list, used: set) -> str:
    """Check one item before it's sent, and print why not. Returns "same" or
    "unchecked" (send it), or the reason it isn't sent."""
    for o in overwrite:
        if Path(o).as_posix() == Path(label).as_posix():
            used.add(o)
            print("    Sending anyway, replacing Canvas's version, as asked (--overwrite).")
            return "same"
    result = "same"
    for k, recorded in _version_checks(kind, meta):
        status = _canvas_check(k, meta, recorded, _file_data(label))
        if status == "unchecked":
            result = "unchecked"
        elif status != "same":
            print(f"    {_NOT_SENT[status]}")
            if status == "missing":
                _hint_rebind(_LAST_GET_ERROR)
            if status == "changed":
                print(f"    Refresh it from Canvas (--pull {label}) and make your change "
                      f"again, or run the update again with --overwrite {label} to "
                      f"replace Canvas's version.")
            return status
    return result


def _record_canvas_version(kind: str, entry: dict) -> dict:
    """After a send Canvas answered, record what Canvas holds now (read back).
    Returns the versions recorded before, for _share_canvas_version."""
    before = {recorded: entry.get(recorded) for _, recorded in _version_checks(kind, entry)}
    for k, recorded in _version_checks(kind, entry):
        try:
            text = _canvas_text(k, entry)
        except _cr.requests.RequestException:
            text = None
        if text is None:
            entry.pop(recorded, None)  # unknown: the next update sends it unchecked
        else:
            entry[recorded] = _text_hash(text)
            if recorded == "canvas_hash":
                _mark_recorded(kind, entry)
    return before


def _share_canvas_version(index: dict, kind: str, entry: dict, before: dict) -> None:
    """One Canvas item tracked twice (a page that's also the home page, or an item in
    two modules) holds one version in Canvas: what was just recorded for one copy
    holds for the others (#646, #673). Pages match by page_url, everything else by
    type and canvas_id. Only a copy that recorded the same version as this one did
    before the send (`before`) takes it: a copy whose recorded version differs, or
    one sent unchecked, keeps its own check, so a change made in Canvas by someone
    else is still caught."""
    if kind == "Page":
        url = entry.get("page_url")
        if not url:
            return
        others = [m for m in index.get("files", {}).values()
                  if m.get("type") == "Page" and m.get("page_url") == url]
        if index.get("homepage", {}).get("page_url") == url:
            others.append(index["homepage"])
    else:
        cid = entry.get("canvas_id")
        if cid is None:
            return
        others = [m for m in index.get("files", {}).values()
                  if m.get("type") == kind and str(m.get("canvas_id")) == str(cid)]
    for _, recorded in _version_checks(kind, entry):
        version, was = entry.get(recorded), before.get(recorded)
        for m in others:
            if m is entry or not was or m.get(recorded) != was:
                continue
            if version:
                m[recorded] = version
                if recorded == "canvas_hash" and entry.get(_PEER_MARK):
                    m[_PEER_MARK] = True
            else:
                m.pop(recorded, None)


def _left_alone(label: str, kind: str, meta: dict, overwrite: list, used: set,
                run: dict) -> bool:
    """For the home page and syllabus: True (and noted) when the item isn't sent."""
    status = _ok_to_send(label, kind, meta, overwrite, used)
    if status in ("same", "unchecked"):
        if status == "unchecked":
            run["unchecked"].append(label)
        return False
    run["changed" if status == "changed" else "not_checked"].append(label)
    return True


_VERSION_CHECKED = ("Page", "Assignment", "Discussion", "Quiz", "NewQuiz")


def _frame_check(path: Path, meta: dict, canvas_text: Optional[str]) -> str:
    """#856: an update doesn't send a page an old build stripped. A build before 2.41.4
    rebuilt every page from its course text, dropping its page frame and any markup the
    course text can't hold. Such a page is known by two exact tests, never by comparing
    HTML: its local copy is exactly what a build makes from its course text (nobody
    edited the HTML), and Canvas's page now gives that same course text (nobody edited
    the course text). Then nothing changed: "nothing to change", not sent, and its local
    copy becomes Canvas's again. If only the second fails (the course text was edited),
    it's sent inside Canvas's page frame ("framed"). Anything else ("send") is sent as
    it is: a hand edit, a new build (which keeps the frame), --overwrite."""
    md_path = meta.get("markdown_path")
    if not canvas_text or not md_path or not Path(md_path).is_file():
        return "send"
    local = path.read_text(encoding="utf-8")
    md_text = Path(md_path).read_text(encoding="utf-8")
    if local.strip() != _md_to_html(md_text).strip():
        return "send"
    if _gives_text(canvas_text, md_text, meta):
        path.write_text(canvas_text, encoding="utf-8")
        return "nothing to change"
    framed = _keep_canvas_frame(canvas_text, local)
    if framed.strip() == local.strip():
        return "send"                        # Canvas's page has no frame to keep
    path.write_text(framed, encoding="utf-8")
    return "framed"


def _report_not_tried(run: dict, overwrite: list, used: set) -> None:
    if run.get("left_unpublished"):
        _out.notice("quiz_unpublished")
    for hidden in run.get("left_unpublished") or []:  # first: students can't see it (#996)
        print(f"⛔ {hidden}")
    if run["changed"]:
        print(f"Not tried because it was changed in Canvas since your last refresh: "
              f"{len(run['changed'])} file(s). Refresh each from Canvas (--pull <file>) and "
              f"make your change again, or run the update again with --overwrite <file> "
              f"for each one to replace Canvas's version:")
        for f in run["changed"][:10]:
            print(f"  - {f}")
    if run.get("invalid"):  # #956: a value checked before sending
        print(f"Not tried because a value in it can't be sent: {len(run['invalid'])} "
              "file(s). The reason is above each:")
        for f in run["invalid"][:10]:
            print(f"  - {f}")
    if run["not_checked"]:
        print(f"Not tried because Canvas couldn't be checked: {len(run['not_checked'])} file(s):")
        for f in run["not_checked"][:10]:
            print(f"  - {f}")
    if run.get("failed"):
        print(f"Not done: Canvas refused, didn't answer or didn't keep it, for "
              f"{len(run['failed'])} file(s):")
        for f in run["failed"][:10]:
            print(f"  - {f}")
    if run.get("unsure"):
        print(f"Unsure: sent, but Canvas couldn't be read back to confirm it, for "
              f"{len(run['unsure'])} file(s). Check Canvas before sending it again:")
        for f in run["unsure"][:10]:
            print(f"  - {f}")
    if run.get("needs_save"):  # #996 7c
        print(f"Open in Canvas and click Save, so students get the new questions "
              f"({len(run['needs_save'])} quiz(zes) students have taken):")
        for f in run["needs_save"][:10]:
            print(f"  - {f}")
    if run.get("frame_only"):
        print(f"Nothing to change: {len(run['frame_only'])} page(s) an earlier build had "
              f"only rebuilt from course text nobody edited, dropping their stylesheet and "
              f"layout. Not sent; their local copies are Canvas's again.")
    if run["unchecked"]:
        print(f"Sent without checking for changes in Canvas: {len(run['unchecked'])} file(s) "
              f"had no recorded Canvas version (refreshed before this check existed, or "
              f"rebound to this course). They're checked from now on.")
    for o in overwrite:
        if o not in used:
            _out.notice("overwrite_unused")
            print(f"--overwrite {o} matched no item changed in the course folder, so "
                  f"nothing was replaced for it.")


# #1053, set while updating the one file a plan names: Canvas was read and already has
# it; or the tool left part of the file out.
_FOR_PLAN = {"already": False, "partly": False}


def _how_it_ended(run: dict, writes: dict, sent: bool, not_done: list,
                  unsure_files: list) -> tuple[str, Optional[str]]:
    """Done, not done or unsure, with the reason, for a plan (the whole run) or the JSON
    (one item's part of it). Once anything reached Canvas, a problem is unsure, never
    plainly not done."""
    stopped = None
    if run["changed"]:
        stopped = "changed_in_canvas"
    elif run["not_checked"]:
        stopped = "canvas_unreachable"
    elif run.get("invalid"):
        stopped = "invalid_value"
    elif run.get("broke"):  # an unexpected error, not Canvas's answer (#974)
        stopped = "stopped_before_sending"
    elif run["failed"] or not_done:
        stopped = "canvas_busy" if writes["busy"] else "canvas_refused"
    if unsure_files or run["unsure"]:
        return _result.UNSURE, "not_confirmed"
    if writes["unsure"]:
        return _result.UNSURE, "connection_dropped"
    if stopped and writes["landed"]:
        return _result.UNSURE, "partly_landed"
    if stopped:
        return _result.NOT_DONE, stopped
    if _FOR_PLAN["partly"]:
        return _result.NOT_DONE, "partly_sent"
    if run.get("needs_save"):
        return _result.DONE, "needs_save"
    if sent and run.get("left_unpublished"):
        return _result.DONE, "left_unpublished"
    if sent:
        return _result.DONE, None
    if _FOR_PLAN["already"] or run["frame_only"]:
        return _result.DONE, "already_in_canvas"
    return _result.NOT_DONE, "nothing_to_send"


def _tell_plan(run: dict, sent: bool, not_done: list, unsure_files: list) -> None:
    """#1053: how this update ended, for the plan that started it."""
    _result.say(*_how_it_ended(run, _cr.WRITES, sent, not_done, unsure_files))


# --json: what a program is told, beyond the reasons every tool shares (#1057).
_REASONS = {
    "canvas_refused": "Canvas refused the change, or the file couldn't be sent.",
    "only_in_canvas": "This kind of item can only be changed in Canvas.",
    "file_missing": "The file isn't in the course folder, so an update leaves the item in Canvas as it is.",
    "no_item_in_canvas": "No item in Canvas goes with this file, so an update doesn't send it.",
    "kept_in_another_file": "The quiz's questions are kept in another file now, so this one isn't sent.",
    # warnings: about a change that is still sent
    "not_compared": "The item was sent without checking whether it changed in Canvas since the last refresh.",
    # notices: about the whole run
    "canvas_not_read": "Canvas wasn't read for this list. An update checks each item there first.",
    "newquiz_edits_unknown": "Some New Quizzes were refreshed by an older version, so edits to them here can't "
                             "be noticed. Refresh the course first.",
    "not_refreshed": "The course folder has no items yet. Refresh it from Canvas first.",
    "quiz_unpublished": "An update left a quiz unpublished, so students can't see it. Publish it in Canvas.",
    "overwrite_unused": "A file named to replace Canvas's version had nothing to replace.",
    # why nothing was sent
    "folder_names_mixed": "The course folder has both old and new folder names.",
    "settings_missing": "The Canvas address, token or course isn't set up in this folder.",
    "course_refused": "The course check refused this course.",
    "target_unclear": "The file or folder named matches nothing, or more than one item.",
}
_ITEM: dict = {}  # --json: the item being sent, and where the run stood when it began


def _item_begins(ident: str, action: str, run: dict, sent: list, not_done: Optional[list] = None,
                 unsure_files: Optional[list] = None, read_back: bool = False) -> None:
    """--json: this item is next, and the one before it is over. `sent` lists what the
    run has updated; `read_back` is for items the run only calls done once Canvas shows
    them, so a dropped send doesn't make one unsure."""
    if not _out.active():
        return
    _items_end()
    not_done = [] if not_done is None else not_done
    unsure_files = [] if unsure_files is None else unsure_files
    if not _out.planned(ident):
        _out.change(ident, action)
    _out.sending(ident)
    lists = {**run, "sent": sent, "not_done": not_done, "unsure_files": unsure_files}
    _ITEM.update(ident=ident, run=run, sent=sent, not_done=not_done, unsure_files=unsure_files,
                 at={k: len(v) for k, v in lists.items()}, writes=dict(_cr.WRITES),
                 flags=dict(_FOR_PLAN), read_back=read_back)
    _FOR_PLAN.update(already=False, partly=False)


def _items_end() -> None:
    """--json: the item being sent is over; say how from what the run noted about it."""
    if not _ITEM:
        return
    at = _ITEM["at"]
    part = {k: v[at.get(k, 0):] for k, v in _ITEM["run"].items()}
    lists = [_ITEM[k][at[k]:] for k in ("sent", "not_done", "unsure_files")]
    writes = {k: n - _ITEM["writes"][k] for k, n in _cr.WRITES.items()}
    if _ITEM["read_back"] and lists[0]:
        writes["unsure"] = 0
    if _FOR_PLAN["partly"] and part.get("needs_save"):  # the edits that went in need it
        _out.warn(_ITEM["ident"], "needs_save")
    if part["unchecked"]:
        _out.warn(_ITEM["ident"], "not_compared")
    _out.ended(_ITEM["ident"], *_how_it_ended(part, writes, bool(lists[0]), lists[1], lists[2]))
    for flag, was in _ITEM["flags"].items():
        _FOR_PLAN[flag] = _FOR_PLAN[flag] or was
    _ITEM.clear()


def _look_for_plan(target: Optional[str], index: dict, run: dict) -> None:
    """#1053: the file a plan names has nothing new to send. Before saying Canvas already
    has it, read Canvas: someone may have changed the item there since."""
    if not (target and _result.asked()):
        return
    items = [(fp, m.get("type"), m) for fp, m in index.get("files", {}).items() if isinstance(m, dict)]
    items += [(m["filepath"], kind, m) for kind in ("homepage", "syllabus")
              for m in [index.get(kind)] if isinstance(m, dict) and m.get("filepath")]
    for fp, kind, meta in items:
        if kind not in (*_VERSION_CHECKED, "homepage", "syllabus"):
            continue
        if not _names(fp, target) or not Path(fp).is_file() or _file_hash(Path(fp)) != meta.get("hash"):
            continue
        try:
            status = _ok_to_send(fp, kind, meta, [], set())
        except _cr.requests.RequestException:
            status = "no_answer"
        if status == "same":
            _FOR_PLAN["already"] = True
        elif status != "unchecked":
            run["changed" if status == "changed" else "not_checked"].append(fp)


def _push_exit_code(run: dict) -> int:
    """Return failure when an update left work incomplete, unverified, or unsafe."""
    return int(any(run.get(key) for key in (
        "changed", "not_checked", "failed", "unsure", "invalid",
        "left_unpublished", "needs_save")))


def _norm_dt(v):
    """Compare Canvas timestamps by instant, not by string. Canvas may echo a date
    back in a different but equivalent format, and a textual compare would read that
    as "the write didn't take"."""
    if v is None or isinstance(v, bool):
        return v
    s = str(v).strip()
    if not s:
        return None
    try:
        from datetime import datetime
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return s


def _course_record(course: dict, late_policy: dict) -> dict:
    """The course's settings as a refresh records them in _course.json and the index,
    from Canvas's course and late policy (#952: also what an update compares)."""
    return {
        "canvas_id": course.get("id"),
        "name": course.get("name"),
        "course_code": course.get("course_code"),
        "workflow_state": course.get("workflow_state"),
        "grading_standard_id": course.get("grading_standard_id"),
        "start_at": course.get("start_at"),
        "end_at": course.get("end_at"),
        # Without this, course dates do not govern anything — the term
        # dates win — so a date push can "succeed" and change nothing.
        "restrict_enrollments_to_course_dates":
            course.get("restrict_enrollments_to_course_dates", False),
        "late_policy": {
            "late_submission_deduction_enabled": late_policy.get("late_submission_deduction_enabled", False),
            "late_submission_deduction": late_policy.get("late_submission_deduction", 0.0),
            "late_submission_interval": late_policy.get("late_submission_interval", "day"),
            "late_submission_minimum_percent_enabled": late_policy.get("late_submission_minimum_percent_enabled", False),
            "late_submission_minimum_percent": late_policy.get("late_submission_minimum_percent", 0.0),
            "missing_submission_deduction_enabled": late_policy.get("missing_submission_deduction_enabled", False),
            "missing_submission_deduction": late_policy.get("missing_submission_deduction", 0.0),
        },
    }


def _canvas_course_now() -> Optional[dict]:
    """The course's settings in Canvas now, as a refresh records them, or None when
    Canvas can't be read (#952). No late policy (404) reads as Canvas's defaults."""
    global _LAST_GET_STATUS
    try:
        _LAST_GET_STATUS = 0
        course = _get(f"/courses/{CANVAS_COURSE_ID}")
        if not isinstance(course, dict) or _LAST_GET_STATUS:
            return None
        # Read directly: a course with no late policy answers 404, which isn't an error.
        r = _http("GET", f"{CANVAS_BASE_URL}/api/v1/courses/{CANVAS_COURSE_ID}/late_policy",
                  headers=_headers(), timeout=20)
        if r.status_code >= 400 and r.status_code != 404:
            return None
        lp = r.json() if r.status_code < 400 else {}
    except (_cr.requests.RequestException, ValueError):
        return None
    return _course_record(course, lp.get("late_policy", {}) if isinstance(lp, dict) else {})


_COURSE_FIELD_WORDS = {"late_policy": "late policy", "start_at": "start date",
                       "end_at": "end date", "grading_standard_id": "grading scheme",
                       "restrict_enrollments_to_course_dates":
                           "setting that limits students to the course dates"}


def _course_fields_sent(data: dict, settings_changed: bool, scheme: bool) -> list:
    """The _course.json fields an update sends: the late policy and dates when they
    changed (they're sent together), and the grading scheme when it changed."""
    keys = []
    if settings_changed:
        if data.get("late_policy"):
            keys.append("late_policy")
        keys += [f for f in _COURSE_DATE_FIELDS if f in data]
    if scheme:
        keys.append("grading_standard_id")
    return keys


def _course_same(key: str, ours, canvas) -> bool:
    """Whether a course setting matches Canvas's: the scheme as an update reads it, the
    late policy by the fields `ours` gives, anything else exactly."""
    if key == "grading_standard_id":
        return scheme_value(ours) == scheme_value(canvas)
    if key == "late_policy":
        return isinstance(ours, dict) and isinstance(canvas, dict) and \
            all(canvas.get(k) == v for k, v in ours.items())
    if key in ("start_at", "end_at"):
        return _norm_dt(ours) == _norm_dt(canvas)  # one moment, however it's written
    return ours == canvas


def _push_course_dates(meta: dict) -> tuple[bool, str]:
    """Push course start/end dates — and VERIFY Canvas actually took them (#182).

    The verification is the whole point. Many institutions enable the account setting
    `prevent_course_availability_editing_by_teachers`, under which Canvas **silently
    ignores** `start_at` / `end_at` / `restrict_enrollments_to_course_dates` from a
    teacher token: the PUT returns 200 and the dates are unchanged. The operator who
    asked for this feature hit exactly that ("dates not updated", no error).

    So a fire-and-forget PUT would report "✓ Course dates updated" while nothing
    happened — which is #182's original bug (push claims success, edit is discarded)
    reproduced one layer out. Read back, compare by instant, and say which it was.

    `restrict_enrollments_to_course_dates` is included because course dates do not
    govern anything without it — the term dates win — so setting dates alone can
    "succeed" and change nothing an instructor can see."""
    payload = {f: meta[f] for f in _COURSE_DATE_FIELDS if f in meta}
    if not payload:
        return True, "no date fields in _course.json"

    _put(f"/courses/{CANVAS_COURSE_ID}", {"course": payload})
    after_raw = _get(f"/courses/{CANVAS_COURSE_ID}")
    after = after_raw if isinstance(after_raw, dict) else {}  # single object; [] on error
    stuck = [f for f in payload if _norm_dt(after.get(f)) != _norm_dt(payload[f])]
    if not stuck:
        s, e = payload.get("start_at"), payload.get("end_at")
        return True, f"course dates updated ({str(s)[:10]} → {str(e)[:10]})"
    if (stuck == ["end_at"] and payload.get("end_at") and after.get("end_at") is None
            and not after.get("restrict_enrollments_to_course_dates")):
        # L63: Canvas cleared the end date, where the account setting would have kept the
        # old one; it keeps an end date only when the course limits students to its dates (#992).
        return False, (
            "Canvas didn't keep the end date, and the course now has none: it keeps one "
            "only when the course limits students to its dates.\n"
            "      In _course.json set \"restrict_enrollments_to_course_dates\": true "
            "(Course Details → \"Students can only\n"
            "      participate in the course between these dates\"), then update again. "
            "The local file is unchanged.")
    return False, (
        f"Canvas did NOT apply {', '.join(stuck)} — it returned success and kept the "
        f"old value.\n"
        f"      This is normally the account setting "
        f"`prevent_course_availability_editing_by_teachers`,\n"
        f"      under which a teacher token cannot set course availability dates. "
        f"Set them in\n"
        f"      Canvas → Settings → Course Details, or ask a Canvas admin. The local "
        f"file is unchanged."
    )


def _push_course_scheme(raw) -> tuple[Optional[bool], str]:
    """Choose the course's grading scheme from _course.json (#949), and READ IT BACK
    (lesson L61): Canvas answers 200 and keeps the old scheme when the id isn't one this
    course can use, and when the account setting `restrict_grading_scheme_editing_to_admins`
    drops it from a teacher's token. null clears the scheme; 0 is Canvas's own default
    scheme. True: Canvas has it. False: not done. None: unsure (sent, not confirmed)."""
    valid, standard_id = scheme_value(raw)
    if not valid:
        return False, (f"grading_standard_id {raw!r} isn't a grading scheme's number (or "
                       f"null for none, 0 for Canvas's default), so nothing was sent")
    if standard_id is None:  # clearing needs enabled=false too, or a default (0) stays
        course: dict = {"grading_standard_id": None, "grading_standard_enabled": False}
    elif standard_id == 0:   # Canvas's default scheme: no scheme, then enabled
        course = {"grading_standard_id": None, "grading_standard_enabled": True}
    else:
        course = {"grading_standard_id": standard_id}
    _put(f"/courses/{CANVAS_COURSE_ID}", {"course": course})
    after = _get(f"/courses/{CANVAS_COURSE_ID}")
    if not isinstance(after, dict) or not after.get("id"):
        return None, ("the course couldn't be read back, so it isn't known whether Canvas "
                      "took the grading scheme. Check Canvas -> Settings -> Course Details "
                      "before sending it again")
    got = scheme_value(after.get("grading_standard_id"))[1]
    if got == standard_id:
        return True, ("grading scheme cleared" if standard_id is None
                      else "Canvas's default grading scheme chosen" if standard_id == 0
                      else f"grading scheme {standard_id} chosen")
    kept = (f"grading scheme {got}" if got else "Canvas's default grading scheme"
            if got == 0 else "no grading scheme")
    want = ("no grading scheme" if standard_id is None
            else "its default scheme" if standard_id == 0 else f"scheme {standard_id}")
    return False, (
        f"Canvas kept {kept} instead of {want}. Either that scheme isn't one this course "
        f"can use (Canvas -> Settings -> Grading Schemes lists them), or the account lets "
        f"only admins change it. The local file is unchanged.")


def _push_late_policy(lp: dict) -> tuple:
    """Create or update the course's Gradebook late policy, picking the verb by
    whether one already exists.

    Canvas only accepts PATCH /courses/:id/late_policy once a late-policy record
    exists; a course that never had one configured 404s on PATCH ("The specified
    resource does not exist."). So GET first, then POST to create when absent
    (non-200) or PATCH to update when present (200). Returns (response, created)
    where `created` is True on the POST path. (#205)
    """
    base = f"{CANVAS_BASE_URL}/api/v1/courses/{CANVAS_COURSE_ID}/late_policy"
    existing = _http("GET", base, headers=_headers(), timeout=20)
    created = existing.status_code != 200
    # A course has at most one late policy: a second create gets HTTP 400 "only
    # one late policy per course is allowed" (checked on a local Canvas, #445), so
    # a retried create can't duplicate it.
    resp = _http("POST" if created else "PATCH", base, headers=_headers(),
                       json={"late_policy": lp}, timeout=20, safe_to_repeat=True)
    return resp, created


def _slug(text: str) -> str:
    """Convert a title to a filesystem-safe slug."""
    text = text.lower()
    text = re.sub(r"[^\w\s-]", "", text)
    text = re.sub(r"[\s_]+", "-", text)
    text = re.sub(r"-+", "-", text).strip("-")
    return text[:80]


# ---------------------------------------------------------------------------
# File reference helpers (issue #16 — file-aware pulling)
# ---------------------------------------------------------------------------

LINKED_FILES_DIR = COURSE_DIR / "_files"
_FILE_REF_PATTERN = re.compile(r"/courses/\d+/files/(\d+)")


def _extract_file_refs(text: Optional[str]) -> set:
    """Find /courses/X/files/N references. Returns set of canvas_file_ids (int)."""
    if not text:
        return set()
    return {int(m) for m in _FILE_REF_PATTERN.findall(text)}


def _format_size(size_bytes: Optional[int]) -> str:
    """Human-readable byte count. Returns '?' if size_bytes is None."""
    if size_bytes is None:
        return "?"
    size: float = size_bytes
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024:
            return f"{size:.1f} {unit}" if unit != "B" else f"{size} B"
        size /= 1024
    return f"{size:.1f} TB"


def _parse_size(size_str: Optional[str]) -> Optional[int]:
    """Parse '50mb', '1.5gb', '500kb' → bytes. Returns None for None/invalid."""
    if not size_str:
        return None
    s = size_str.strip().lower()
    multipliers = {"kb": 1024, "mb": 1024**2, "gb": 1024**3, "tb": 1024**4, "b": 1}
    for suffix, mult in sorted(multipliers.items(), key=lambda x: -len(x[0])):
        if s.endswith(suffix):
            try:
                return int(float(s[: -len(suffix)]) * mult)
            except ValueError:
                return None
    try:
        return int(s)  # bare number = bytes
    except ValueError:
        return None


def _get_file_metadata(course_id: str, file_id: int) -> Optional[dict]:
    """GET /courses/:id/files/:file_id — returns dict or None on error/missing."""
    data = _get(f"/courses/{course_id}/files/{file_id}")
    if isinstance(data, list) or not data or data.get("error"):
        return None
    return data


def _search_files(course_id: str, pattern: str) -> list:
    """GET /courses/:id/files?search_term=<pattern> — fuzzy search by filename/display_name."""
    data = _get(f"/courses/{course_id}/files", params={"search_term": pattern, "per_page": 50})
    return data if isinstance(data, list) else []


def _download_file(file_meta: dict, local_path: Path) -> bool:
    """Download a file via its pre-signed URL. Returns True on success."""
    url = file_meta.get("url")
    if not url:
        return False
    try:
        resp = _http("GET", url, timeout=120, stream=True)
        if resp.status_code >= 400:
            return False
        local_path.parent.mkdir(parents=True, exist_ok=True)
        with local_path.open("wb") as f:
            for chunk in resp.iter_content(chunk_size=65536):
                f.write(chunk)
        return True
    except OSError:  # requests errors subclass OSError
        return False


def _nobody_to_answer() -> bool:
    """No person to type an answer: an AI tool or a script runs this. Claude Code's shell
    leaves stdin open with nobody at it, so a prompt waits forever (#921); Codex gives a
    terminal, but only the AI answers, each answer a click for the instructor (#798)."""
    return not sys.stdin.isatty() or bool(os.getenv("CODEX_THREAD_ID"))


def _prompt_file_download(file_inventory: dict, total_size: int) -> bool:
    """Show summary, prompt user. Returns True to proceed, False to skip.

    Thresholds:
      < 50 MB    → silent (auto-proceed, return True)
      50 MB-1 GB → prompt with summary + top-N largest
      > 1 GB     → prompt with full list before proceeding
    """
    if os.getenv("CANVAS_SYNC_NO_PROMPT"):
        return True

    size_mb = total_size / (1024 * 1024)
    if size_mb < 50:
        return True

    n = len(file_inventory)
    sorted_files = sorted(file_inventory.values(), key=lambda f: -(f.get("size") or 0))
    top_count = n if size_mb > 1024 else min(5, n)

    print(f"\nFound {n} referenced file(s)")
    print(f"  Total: {_format_size(total_size)}")
    if top_count > 0:
        print(f"  {'Full list' if size_mb > 1024 else f'Largest {top_count}'}:")
        for f in sorted_files[:top_count]:
            name = f.get("display_name") or f.get("filename", "?")
            print(f"    - {name:<50} {_format_size(f.get('size'))}")
        if size_mb <= 1024 and n > top_count:
            print(f"    + {n - top_count} smaller files")

    if _nobody_to_answer():
        print(f"\nNot downloaded: {n} file(s) this size need the instructor's yes. On a "
              "yes, run again with CANVAS_SYNC_NO_PROMPT=1 (#921).")
        return False
    try:
        ans = input(f"\nDownload {n} file(s)? [Y/n]: ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        return False
    return ans in ("", "y", "yes")


def _local_path_for_file(file_meta: dict, folder_paths: dict) -> Path:
    """Resolve the local path under course/_files/ for a file based on its Canvas folder."""
    folder_id = file_meta.get("folder_id")
    folder_full_name = folder_paths.get(folder_id, "")
    # Strip leading "course files/" prefix from Canvas folder paths
    rel_folder = folder_full_name.removeprefix("course files/").removeprefix("course files").lstrip("/")
    filename = file_meta.get("filename") or file_meta.get("display_name", f"file_{file_meta['id']}")
    if rel_folder:
        return LINKED_FILES_DIR / rel_folder / filename
    return LINKED_FILES_DIR / filename


# ---------------------------------------------------------------------------
# New Quizzes API helpers (separate base path: /api/quiz/v1/)
# ---------------------------------------------------------------------------

def _get_new_quiz(path: str) -> Any:
    """GET from the New Quizzes engine API (/api/quiz/v1/). Returns parsed JSON or None on error."""
    url = f"{CANVAS_BASE_URL}/api/quiz/v1{path}"
    try:
        resp = _http("GET", url, headers=_headers(), timeout=20)
        if resp.status_code == 404:
            return None
        if resp.status_code >= 400:
            _GET_REFUSED.append(resp.status_code)
            return {"error": resp.text[:200], "status_code": resp.status_code}
        return resp.json()
    except (OSError, ValueError) as e:  # network or bad JSON
        _GET_REFUSED.append(0)
        return {"error": str(e)}


def _pull_new_quiz_sidecar(course_id: str, quiz_id: Optional[int]) -> Optional[dict]:
    """Pull New Quiz settings and items. Returns combined dict or None if inaccessible."""
    settings = _get_new_quiz(f"/courses/{course_id}/quizzes/{quiz_id}")
    if not settings or isinstance(settings, dict) and settings.get("error"):
        return None
    items = _get_new_quiz(f"/courses/{course_id}/quizzes/{quiz_id}/items?per_page=100")
    return {
        "quiz_engine": "new_quiz",
        "settings": settings,
        "items": items if isinstance(items, list) else [],
    }


# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# Markdown conversion helpers
# ---------------------------------------------------------------------------

def _html_to_md(html: str, title: str = "", canvas_id: int = 0, page_url: str = "") -> str:
    """Convert Canvas page HTML to markdown with YAML frontmatter."""
    import markdownify
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "lxml")
    for tag in soup.find_all("script"):
        tag.decompose()
    # The whole page, never one <div> picked by its class: text outside that was lost (#866).
    # The <div>s around it are a theme's, and strip drops their tags.
    md_body = markdownify.markdownify(str(soup.body or soup), heading_style="ATX", strip=["div"]).strip()

    frontmatter = "---\n"
    if title:
        frontmatter += f"title: {title}\n"
    if canvas_id:
        frontmatter += f"canvas_id: {canvas_id}\n"
    if page_url:
        frontmatter += f"page_url: {page_url}\n"
    frontmatter += "---\n\n"
    return frontmatter + md_body


def _first_block(soup):
    return soup.find("div", class_=lambda c: c and "byui" in c.split())


def _gives_text(html: str, md_text: str, meta: dict) -> bool:
    """Whether a page's HTML gives this course text, so nobody edited it. A refresh before
    3.2.32 kept only the first `byui` block's text; a record without `whole_page` may be
    from one, and its course text still counts as unedited (#866)."""
    from bs4 import BeautifulSoup
    if _md_body(_html_to_md(html)) == _md_body(md_text):
        return True
    block = None if meta.get("whole_page") else _first_block(BeautifulSoup(html, "lxml"))
    return block is not None and _md_body(_html_to_md(str(block))) == _md_body(md_text)


def _keep_text_around_block(old_html: str, new_html: str, md_text: str, meta: dict) -> Optional[str]:
    """The page with only its first `byui` block replaced, when the course text comes from a
    refresh that left out the text around that block: a build must not remove it (#866).
    None when there's no such text, or the course text has some of it."""
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(old_html, "html.parser")
    block = None if meta.get("whole_page") else _first_block(soup)
    if block is None:
        return None
    inside = set(_md_body(_html_to_md(str(block))).splitlines())
    around = {line for line in _md_body(_html_to_md(old_html)).splitlines() if line.strip()} - inside
    if not around or around & set(_md_body(md_text).splitlines()):
        return None
    block.clear()
    block.append(BeautifulSoup(new_html, "html.parser"))
    return str(soup)


def _md_body(md_text: str) -> str:
    """The Markdown without its frontmatter: what a build turns into the page."""
    md_text = md_text.replace("\r\n", "\n")
    if md_text.startswith("---"):
        end = md_text.find("---", 3)
        if end != -1:
            return md_text[end + 3:].strip()
    return md_text.strip()


def _md_body_hash(md_text: str) -> str:
    return _text_hash(_md_body(md_text))


# The page frame (#856): what Canvas holds around a page's text that its course text
# can't hold. A stylesheet link at the top (an institution's global stylesheet, say), a
# <style> or <meta> there, and the <div>s wrapping the whole page (a theme's classes).
# A build keeps it around a page whose course text was edited, and an update keeps it
# around a page an older build stripped (_frame_check).
_COMMENT = r"<!--.*?-->"
_FRAME_HEAD = re.compile(r"\A\s*(?:(?:<link\b[^>]*>|<meta\b[^>]*>|<style\b[^>]*>.*?</style>|"
                         + _COMMENT + r")\s*)+", re.I | re.S)
_FRAME_DIV = re.compile(r"\A\s*(?:" + _COMMENT + r"\s*)*(<div\b[^>]*>)", re.I | re.S)


def _only_child_div(html: str):
    """The one <div> holding everything in `html` (comments and space aside), or None."""
    from bs4 import BeautifulSoup, Comment
    top = [n for n in BeautifulSoup(html, "html.parser").contents
           if not isinstance(n, Comment) and (getattr(n, "name", None) or str(n).strip())]
    return top[0] if len(top) == 1 and getattr(top[0], "name", None) == "div" else None


def _keep_canvas_frame(old_html: str, new_html: str) -> str:
    """The built page inside the page frame it had in Canvas (#856)."""
    head_m = _FRAME_HEAD.match(old_html)
    head = head_m.group(0).strip() if head_m else ""
    rest = old_html[head_m.end():] if head_m else old_html
    wrappers: list[str] = []
    while (div := _only_child_div(rest)) is not None:
        opening = _FRAME_DIV.match(rest)
        if not opening:
            break
        wrappers.append(opening.group(1))
        rest = div.decode_contents()
    body = new_html.strip()
    for tag in reversed(wrappers):
        if not body.startswith(tag):
            body = f"{tag}\n{body}\n</div>"
    if head and not body.startswith(head):
        body = f"{head}\n{body}"
    return body + old_html[len(old_html.rstrip()):]


def _md_to_html(md_text: str) -> str:
    """Convert markdown (with optional YAML frontmatter) to Canvas-ready HTML."""
    try:
        import markdown as md_lib
    except ImportError:
        # `markdown` IS a declared dependency, so this means the vendored toolkit's
        # deps were never synced after a pull — a bare ModuleNotFoundError sends
        # people hunting for a missing package instead of running one command.
        raise SystemExit(
            "ERROR: the `markdown` package isn't installed.\n"
            "  It is a declared dependency, so this usually means the vendored\n"
            "  toolkit hasn't been synced since its last update. Run:\n"
            "      cd canvas-toolbox && uv sync\n"
            "  and re-run --build."
        ) from None

    # Strip YAML frontmatter block if present
    body = md_text
    if md_text.startswith("---"):
        end = md_text.find("---", 3)
        if end != -1:
            body = md_text[end + 3:].lstrip("\n")

    return md_lib.markdown(body, extensions=["tables", "fenced_code"])


def _assignment_json_to_md(assignment: dict) -> str:
    """Convert Canvas assignment JSON to markdown with YAML frontmatter."""
    from bs4 import BeautifulSoup
    import markdownify

    # Extract description HTML and convert to markdown
    description_html = assignment.get("description") or ""
    body_md = ""
    if description_html:
        soup = BeautifulSoup(description_html, "lxml")
        # Remove script tags
        for tag in soup.find_all("script"):
            tag.decompose()
        body_md = markdownify.markdownify(
            str(soup),
            heading_style="ATX",
            strip=["div"]
        ).strip()

    # Build YAML frontmatter
    frontmatter = "---\n"
    frontmatter += f"title: {assignment.get('name', 'Untitled')}\n"
    frontmatter += "type: assignment\n"
    frontmatter += f"canvas_id: {assignment.get('canvas_id', 0)}\n"
    if assignment.get("points_possible") is not None:
        frontmatter += f"points: {assignment['points_possible']}\n"
    if assignment.get("due_at"):
        frontmatter += f"due_at: {assignment['due_at']}\n"
    if assignment.get("grading_type"):
        frontmatter += f"grading_type: {assignment['grading_type']}\n"
    if assignment.get("submission_types"):
        frontmatter += f"submission_types: {', '.join(assignment['submission_types'])}\n"
    frontmatter += "---\n\n"

    return frontmatter + body_md


def _quiz_json_to_md(quiz: dict) -> str:
    """Convert Canvas quiz JSON to markdown with YAML frontmatter."""
    from bs4 import BeautifulSoup
    import markdownify

    # Extract description HTML and convert to markdown
    description_html = quiz.get("description") or ""
    body_md = ""
    if description_html:
        soup = BeautifulSoup(description_html, "lxml")
        for tag in soup.find_all("script"):
            tag.decompose()
        body_md = markdownify.markdownify(
            str(soup),
            heading_style="ATX",
            strip=["div"]
        ).strip()

    # Build YAML frontmatter
    frontmatter = "---\n"
    frontmatter += f"title: {quiz.get('title', 'Untitled')}\n"
    frontmatter += "type: quiz\n"
    frontmatter += f"canvas_id: {quiz.get('canvas_id', 0)}\n"
    if quiz.get("points_possible") is not None:
        frontmatter += f"points: {quiz['points_possible']}\n"
    if quiz.get("quiz_type"):
        frontmatter += f"quiz_type: {quiz['quiz_type']}\n"
    if quiz.get("grading_type"):
        frontmatter += f"grading_type: {quiz['grading_type']}\n"
    if quiz.get("time_limit") is not None:
        frontmatter += f"time_limit: {quiz['time_limit']}\n"
    if quiz.get("allowed_attempts") is not None:
        frontmatter += f"allowed_attempts: {quiz['allowed_attempts']}\n"
    if quiz.get("due_at"):
        frontmatter += f"due_at: {quiz['due_at']}\n"
    frontmatter += "---\n\n"

    return frontmatter + body_md


def _discussion_json_to_md(discussion: dict) -> str:
    """Convert Canvas discussion JSON to markdown with YAML frontmatter."""
    from bs4 import BeautifulSoup
    import markdownify

    # Extract message HTML and convert to markdown
    message_html = discussion.get("message") or ""
    body_md = ""
    if message_html:
        soup = BeautifulSoup(message_html, "lxml")
        for tag in soup.find_all("script"):
            tag.decompose()
        body_md = markdownify.markdownify(
            str(soup),
            heading_style="ATX",
            strip=["div"]
        ).strip()

    # Build YAML frontmatter
    frontmatter = "---\n"
    frontmatter += f"title: {discussion.get('title', 'Untitled')}\n"
    frontmatter += "type: discussion\n"
    frontmatter += f"canvas_id: {discussion.get('canvas_id', 0)}\n"
    if discussion.get("todo_date"):
        frontmatter += f"todo_date: {discussion['todo_date']}\n"
    frontmatter += "---\n\n"

    return frontmatter + body_md


# ---------------------------------------------------------------------------
# Pull: Canvas → local files
# ---------------------------------------------------------------------------

def _pull_page(course_id: str, page_url: Optional[str]) -> Optional[str]:
    """Fetch page body HTML. Returns None on error."""
    data = _get(f"/courses/{course_id}/pages/{page_url}")
    if isinstance(data, list) or "body" not in data:
        return None
    return data.get("body") or ""


def _pull_assignment(course_id: str, assignment_id: int) -> Optional[dict]:
    data = _get(f"/courses/{course_id}/assignments/{assignment_id}")
    if isinstance(data, list):
        return None
    return {
        "canvas_id": data.get("id"),
        "name": data.get("name"),
        "description": data.get("description") or "",
        "points_possible": data.get("points_possible"),
        "grading_type": data.get("grading_type"),
        "due_at": data.get("due_at"),
        "lock_at": data.get("lock_at"),
        "unlock_at": data.get("unlock_at"),
        "submission_types": data.get("submission_types", []),
        "allowed_extensions": data.get("allowed_extensions", []),
        "omit_from_final_grade": data.get("omit_from_final_grade", False),
        "published": data.get("published", False),
        **({k: data[k] for k in _PEER_REVIEW_FIELDS if data.get(k) is not None}
           if data.get("peer_reviews") else {}),
    }


def _pull_discussion(course_id: str, topic_id: int) -> Optional[dict]:
    data = _get(f"/courses/{course_id}/discussion_topics/{topic_id}")
    if isinstance(data, list):
        return None
    return {
        "canvas_id": data.get("id"),
        "title": data.get("title"),
        "message": data.get("message") or "",
        "todo_date": data.get("todo_date"),
        "published": data.get("published", False),
    }


def _pull_quiz(course_id: str, quiz_id: int) -> Optional[dict]:
    data = _get(f"/courses/{course_id}/quizzes/{quiz_id}")
    if isinstance(data, list):
        return None
    assignment_id = data.get("assignment_id")
    assignment = (_get(f"/courses/{course_id}/assignments/{assignment_id}")
                  if assignment_id else None)
    if assignment_id and not isinstance(assignment, dict):
        print(f"    Quiz {quiz_id}: linked assignment couldn't be read; keeping its local copy")
        return None
    result = {
        "canvas_id": data.get("id"),
        "assignment_id": assignment_id,
        "title": data.get("title"),
        "description": data.get("description") or "",
        "points_possible": data.get("points_possible"),
        "quiz_type": data.get("quiz_type"),
        "time_limit": data.get("time_limit"),
        "allowed_attempts": data.get("allowed_attempts"),
        "shuffle_answers": data.get("shuffle_answers", False),
        "due_at": data.get("due_at"),
        "lock_at": data.get("lock_at"),
        "unlock_at": data.get("unlock_at"),
        "published": data.get("published", False),
    }
    if isinstance(assignment, dict) and assignment.get("grading_type"):
        result["grading_type"] = assignment["grading_type"]
    return result


def _pull_quiz_questions(course_id: str, quiz_id) -> Optional[dict]:
    """A Classic Quiz's questions and groups, as its questions file holds them (#996);
    None when Canvas couldn't be read, so the file and its record stay as they were."""
    global _LAST_GET_ERROR
    _LAST_GET_ERROR = ""
    questions = _get(f"/courses/{course_id}/quizzes/{quiz_id}/questions", {"per_page": 100})
    if _LAST_GET_ERROR or not isinstance(questions, list):
        return None
    groups = _get(f"/courses/{course_id}/quizzes/{quiz_id}/groups", {"per_page": 100})
    if _LAST_GET_ERROR or not isinstance(groups, dict):
        return None
    return _qq.file_data(quiz_id, questions, groups.get("quiz_groups") or [])


_QUESTIONS_KEYS = ("questions_path", "questions_hash", "questions_canvas_hash",
                   "questions_format", "questions_unsure", "questions_outline")


def _write_questions(quiz_file: Path, entry: dict, prior: dict, data: Optional[dict],
                     take_canvas: bool = False) -> None:
    """Write a Classic Quiz's questions file from Canvas and record it on the quiz's
    entry (#996). A questions file the course folder doesn't track yet was written by
    hand: it's never overwritten unless asked (`take_canvas`). If its questions match
    Canvas's it's tracked, with each question's Canvas id added; if not, it's left."""
    qp = _qq.path_for(quiz_file)
    for k in (_REBUILD_MARK, _HIDDEN_MARK):  # owed to students whatever the file holds (7c)
        if k in prior:
            entry[k] = prior[k]
    if data is None:
        for k in _QUESTIONS_KEYS:  # #964: keep its earlier record, if any
            if k in prior:
                entry[k] = prior[k]
        print(f"      Couldn't read the questions of {quiz_file.name} from Canvas; "
              f"its questions file is unchanged.")
        return
    canvas_text = json.dumps(data, indent=2, default=str)
    out = canvas_text
    if qp.exists() and prior.get("questions_path") != str(qp) and not take_canvas:
        try:
            local = json.loads(qp.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            local = None
        if not (isinstance(local, dict) and _qq.same_questions(local, data)):
            print(f"      Kept the questions file you wrote: its questions differ from "
                  f"Canvas's, so a refresh leaves it as it is. To take Canvas's questions, "
                  f"refresh that file ({qp}; --pull {qp}).")
            return
        out = json.dumps({**{k: v for k, v in local.items() if k not in data}, **data},
                         indent=2, default=str)
        print(f"      The questions file you wrote matches Canvas's questions, so a refresh "
              f"now keeps it up to date; each question's Canvas id was added to it ({qp}).")
    qp.write_text(out, encoding="utf-8")
    entry["questions_path"] = str(qp)
    entry["questions_hash"] = _file_hash(qp)
    entry["questions_canvas_hash"] = _text_hash(canvas_text)
    entry["questions_outline"] = _qq.outline(data)  # what a preview compares with (#1115)
    entry["questions_format"] = _qq.FORMAT


def _stray_questions(index: dict) -> list:
    """(questions file, the file a refresh keeps up to date) for each questions file
    holding a quiz whose questions are now kept elsewhere: left by a quiz renamed or
    moved, or a second copy written by hand (#996)."""
    kept = {str(m.get("canvas_id")): m["questions_path"] for m in index.get("files", {}).values()
            if isinstance(m, dict) and m.get("type") == "Quiz" and m.get("questions_path")}
    out = []
    for f in sorted(COURSE_DIR.rglob("*" + _qq.SUFFIX)) if COURSE_DIR.is_dir() else []:
        try:
            qid = json.loads(f.read_text(encoding="utf-8")).get("canvas_quiz_id")
        except (OSError, ValueError, AttributeError):
            continue
        home = kept.get(str(qid))
        if home and home != str(f):
            out.append((str(f), home))
    return out


def _print_stray_questions(index: dict) -> None:
    stray = _stray_questions(index)
    if stray:
        print(f"\nNot kept up to date ({len(stray)} questions file(s)): its quiz's questions "
              f"are kept in another file now, so changes made here aren't refreshed or sent. "
              f"Move any edits into that file, then remove this one:")
        for f, home in stray:
            print(f"  ?  {f}  (kept in {home})")


def _find_group_banks(local: dict) -> list:
    """Give each group that names its question bank (`bank`) that bank's Canvas id, in
    place (#1115). Returns why one can't be found; nothing is sent then."""
    groups = local.get("groups")
    asking = [g for g in groups if isinstance(g, dict) and (g.get("bank") or (
        g.get("id") is None and g.get("assessment_question_bank_id")))] if isinstance(groups, list) else []
    if not asking:
        return []
    global _LAST_GET_ERROR
    _LAST_GET_ERROR = ""
    try:
        listed = _get("/question_banks", {"context_type": "Course", "context_id": CANVAS_COURSE_ID,
                                          "per_page": 100})
    except _cr.requests.RequestException:
        listed = None
    if _LAST_GET_ERROR or not isinstance(listed, list):
        return ["Canvas couldn't list the course's question banks, so nothing was sent."]
    ids = {b.get("id"): b for b in listed}
    index = _load_index()
    # A bank file that isn't made yet: another bank in Canvas can have its name.
    waiting = {_qb.name(Path(f).read_text(encoding="utf-8", errors="replace"))
               for f in _qb.new_files(COURSE_DIR, index)}
    kept = index.get("question_banks") or {}  # an edited bank's old copy has the same name
    why = []
    for g in asking:
        if g.get("bank"):
            name = str(g["bank"]).strip()
            if name in waiting:
                why.append(f"group {_qq._name(g)!r} draws from the question bank {name!r}, whose file in the "
                           "course folder isn't a bank in Canvas yet. Make that bank first.")
                continue
            found = [m["canvas_bank_id"] for m in kept.values()
                     if m.get("title") == name and m.get("canvas_bank_id") in ids] or [
                         i for i, b in ids.items() if str(b.get("title")).strip() == name]
            if len(found) != 1:
                why.append(f"group {_qq._name(g)!r} draws from the question bank {name!r}, and this course "
                           + (f"has {len(found)} banks with that name. Give the bank's id instead "
                              "(assessment_question_bank_id)." if found else "has no bank with that name. "
                              "Make the bank first, or check the name."))
                continue
            g["assessment_question_bank_id"] = found[0]
        elif g["assessment_question_bank_id"] not in ids:
            why.append(f"group {_qq._name(g)!r} draws from a question bank this course doesn't have "
                       f"(id {g['assessment_question_bank_id']}).")
            continue
    return why


def _push_quiz_questions(entry: dict, overwrite: list, used: set, run: dict) -> bool:
    """Send a Classic Quiz's edited questions file, question by question (#996 7b):
    change the edited questions, add new ones at the end, remove those taken out, and do
    the same for its question groups (#1115).
    Each keeps its id. Checked first: the file is this quiz's, Canvas's questions
    haven't changed since the last refresh (unless --overwrite names the file), and the
    quiz isn't published (rebuilding it for students is 7c). Read back after. True
    when Canvas has everything sent."""
    qp = Path(entry["questions_path"])
    label = str(qp)
    print(f"  [Quiz questions] {label}")
    try:
        local = json.loads(qp.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        local = None
    if not isinstance(local, dict):
        print("    Not tried: the file can't be read as JSON.")
        run.setdefault("invalid", []).append(label)
        return False
    if str(local.get("canvas_quiz_id")) != str(entry.get("canvas_id")):
        print(f"    Not tried: the file is for another quiz (canvas_quiz_id "
              f"{local.get('canvas_quiz_id')}). Refresh it from Canvas (--pull {label}).")
        run.setdefault("invalid", []).append(label)
        return False
    cid, qid = CANVAS_COURSE_ID, entry.get("canvas_id")
    try:
        quiz = _get(f"/courses/{cid}/quizzes/{qid}")
        now = _pull_quiz_questions(cid, qid) if isinstance(quiz, dict) and quiz else None
    except _cr.requests.RequestException:
        now = None
    if now is None:
        print("    Not tried: Canvas couldn't be checked. Safe to run again.")
        run["not_checked"].append(label)
        return False
    now_text = json.dumps(now, indent=2, default=str)
    forced = False
    for o in overwrite:
        if Path(o).as_posix() == qp.as_posix():
            used.add(o)
            forced = True
    unsure_before = entry.get("questions_unsure")
    if unsure_before:
        # The last update couldn't confirm what it sent: a question it added may be in
        # Canvas without its id in the file. Found by name, so it isn't added twice.
        named = {q.get("id") for q in local.get("questions") or [] if isinstance(q, dict)}
        spare = [q for q in now["questions"] if q.get("id") not in named]
        for q in local.get("questions") or []:
            if isinstance(q, dict) and q.get("id") is None:
                found = next((s for s in spare if s.get("question_name") == q.get("question_name")), None)
                if found is not None:
                    spare.remove(found)
                    q["id"] = found["id"]
        named = {g.get("id") for g in local.get("groups") or [] if isinstance(g, dict)}
        for g in local.get("groups") or []:  # and a group it added (#1115)
            if isinstance(g, dict) and g.get("id") is None:
                found = next((c for c in now["groups"] if c.get("id") not in named
                              and _qq._name(c) == _qq._name(g)), None)
                if found is not None:
                    named.add(found["id"])
                    g["id"] = found["id"]
    why = _find_group_banks(local)
    if why:
        for w in why:
            print(f"    Not tried: {w}")
        run.setdefault("invalid", []).append(label)
        return False
    p = _qq.plan(local, now)
    if _qq.nothing_to_do(p):
        entry["questions_hash"] = _file_hash(qp)  # Canvas already has them
        entry["questions_canvas_hash"] = _text_hash(now_text)
        entry["questions_outline"] = _qq.outline(now)
        entry["questions_format"] = _qq.FORMAT
        entry.pop("questions_unsure", None)
        if unsure_before:
            qp.write_text(json.dumps(local, indent=2, default=str), encoding="utf-8")
            entry["questions_hash"] = _file_hash(qp)
        print("    Canvas already has these questions.")
        _FOR_PLAN["already"] = True
        if entry.get(_REBUILD_MARK):  # sent by an earlier update, not yet to students
            return _for_students(quiz, label, run, entry)
        return True
    recorded = entry.get("questions_canvas_hash")
    same_as_recorded = _text_hash(now_text) == recorded or (
        entry.get("questions_format") != _qq.FORMAT  # recorded by 2.42.51
        and _text_hash(json.dumps(_qq.format_1(now), indent=2, default=str)) == recorded)
    if unsure_before and not same_as_recorded:
        print("    The last update couldn't confirm what it sent, so this one checks each "
              "question against Canvas instead.")
    elif not same_as_recorded:
        if not forced:
            print("    Not tried: this quiz's questions were changed in Canvas since your last "
                  f"refresh. Refresh them from Canvas (--pull {label}) and make your change "
                  f"again, or run the update again with --overwrite {label} to replace "
                  "Canvas's questions.")
            run["changed"].append(label)
            return False
        print("    Sending anyway, replacing Canvas's questions, as asked (--overwrite).")
    if p["problems"]:
        for why in p["problems"]:
            print(f"    Not tried: {why}")
        run.setdefault("invalid", []).append(label)
        return False

    grouping = bool(p["group_create"] or p["group_update"] or p["group_delete"] or p["into"])
    if grouping or p["delete"]:
        for line in _qq.group_lines(local, now, _qb.held(COURSE_DIR, _load_index())):
            print(f"    {line}")
    base = f"{CANVAS_BASE_URL}/api/v1/courses/{cid}/quizzes/{qid}/questions"
    groups_url = base.removesuffix("questions") + "groups"
    refused: list = []
    dropped: list = []  # sends the connection dropped during; the read-back decides
    created: list = []  # (the file's question, Canvas's new id)

    def send(method, url, body=None):
        try:
            resp = _http(method, url, headers=_headers(), json=body, timeout=20)
        except _cr.UnsureWrite:  # the read-back below finds what landed
            dropped.append(method)
            return None
        except _cr.requests.RequestException as exc:
            refused.append(f"Canvas didn't answer ({type(exc).__name__})")
            return None
        if resp.status_code >= 400:
            refused.append(f"Canvas refused it: {resp.text[:200]}")
            return None
        return resp

    def save_ids():
        qp.write_text(json.dumps(local, indent=2, default=str), encoding="utf-8")

    def into(q):
        """The id of the group a question goes in; None for no group. A new group that
        isn't confirmed in Canvas gives no id, so its questions aren't sent."""
        group = p["into"].get(id(q))
        return group.get("id") if isinstance(group, dict) else group

    def find_group(g, look):
        known = {x.get("id") for x in now["groups"]} | {x.get("id") for x in p["group_create"]}
        g["id"] = next((x["id"] for x in (look or {}).get("groups") or [] if x.get("id") not in known
                        and _qq._name(x) == _qq._name(g)), None)

    # Groups first, so questions can go into them; gone ones last (#1115).
    for g in p["group_create"]:
        resp = send("POST", groups_url, _qq.group_payload(g))
        try:
            made = _cr.json_of(resp) if resp is not None and resp.text else {}
            g["id"] = made["quiz_groups"][0]["id"]
        except (_cr.requests.RequestException, KeyError, IndexError, TypeError):
            # Found by name among the groups new in Canvas, so it isn't added twice.
            try:
                find_group(g, _pull_quiz_questions(cid, qid))
            except _cr.requests.RequestException:
                find_group(g, None)
        if g["id"] is not None:
            save_ids()  # before its questions: a run cut off here knows the group it made
    for g in p["group_update"]:
        send("PUT", f"{groups_url}/{g['id']}", _qq.group_payload(g))
    waiting = [q for q in p["update"] + p["create"] if id(q) in p["into"] and into(q) is None]
    held_back = {id(q) for q in waiting}
    for q in p["update"]:
        if id(q) not in held_back:
            send("PUT", f"{base}/{q['id']}", {"question": _qq.payload(q, group=into(q))})
    for gone in p["delete"]:
        send("DELETE", f"{base}/{gone}")
    for q in p["create"]:
        if id(q) in held_back:
            continue
        resp = send("POST", base, {"question": _qq.payload(q, group=into(q))})
        try:
            made = _cr.json_of(resp) if resp is not None and resp.text else {}
        except _cr.requests.RequestException:
            made = {}  # its id is found by name in the read-back
        if isinstance(made, dict) and made.get("id"):
            created.append((q, made["id"]))
    if p["group_delete"]:
        # Canvas deletes a group's questions with it, so first check that every question
        # the file keeps has left it.
        kept = {q.get("id") for q in local["questions"]}
        try:
            left = _pull_quiz_questions(cid, qid)
        except _cr.requests.RequestException:
            left = None
        for gone in p["group_delete"]:
            if left is None or any(q.get("quiz_group_id") == gone and q.get("id") in kept
                                   for q in left["questions"]):
                refused.append("A group wasn't removed: a question the file keeps may still be in it, "
                               "and Canvas would delete it too.")
            else:
                send("DELETE", f"{groups_url}/{gone}")
    if isinstance(quiz, dict) and quiz.get("published"):
        entry[_REBUILD_MARK] = True  # until students get it, however this run ends
    for why in refused:
        print(f"    {why}")
    for q, new_id in created:  # recorded even if something else failed: never created twice
        q["id"] = new_id

    try:
        after = _pull_quiz_questions(cid, qid)
    except _cr.requests.RequestException:
        after = None
    if after is None:
        if created:
            save_ids()
        print("    Unsure: sent, but Canvas couldn't be read back to confirm it. Check the "
              "quiz in Canvas before sending it again.")
        entry["questions_unsure"] = True  # the next update checks against Canvas
        run["unsure"].append(label)
        return False
    have = {q.get("id"): q for q in after["questions"]}
    # A question added without its id confirmed (a dropped connection, a reply that
    # wasn't JSON) is found by name among the questions new in Canvas, so the next
    # update doesn't add it twice.
    before = {q.get("id") for q in now["questions"]} | {i for _, i in created}
    new = [q for q in after["questions"] if q.get("id") not in before]
    for q in p["create"]:
        if not q.get("id"):
            found = next((n for n in new if n.get("question_name") == q.get("question_name")), None)
            if found is not None:
                new.remove(found)
                q["id"] = found["id"]
                created.append((q, found["id"]))
    missed = [q.get("question_name") or f"question {q.get('id')}"
              for q in p["update"] + [c for c, _ in created]
              if not _qq._same(_qq.question(q), have.get(q.get("id")), kept_only=True)
              or (id(q) in p["into"] and have[q["id"]].get("quiz_group_id") != into(q))]
    for g in p["group_create"]:
        if g.get("id") is None:
            find_group(g, after)
    groups_now = {g.get("id"): g for g in after["groups"]}
    missed += [f"group {_qq._name(g)!r}" for g in p["group_create"] + p["group_update"]
               if not _qq._same({**_qq.group_payload(g)["quiz_groups"][0],
                                 **({"assessment_question_bank_id": g["assessment_question_bank_id"]}
                                    if g in p["group_create"] and g.get("assessment_question_bank_id") else {})},
                                groups_now.get(g.get("id")))]
    missed += [f"removing group {_qq._name(g)!r}" for g in now["groups"]
               if g.get("id") in p["group_delete"] and g["id"] in groups_now]
    missed += [f"removing question {i}" for i in p["delete"] if i in have]
    missed += [f"adding {q.get('question_name') or 'a new question'}"
               for q in p["create"] if not q.get("id")]
    after_text = json.dumps(after, indent=2, default=str)
    entry["questions_canvas_hash"] = _text_hash(after_text)  # this update's doing (#992)
    entry["questions_outline"] = _qq.outline(after)
    entry["questions_format"] = _qq.FORMAT
    entry.pop("questions_unsure", None)
    if dropped:
        print(f"    The connection dropped during {len(dropped)} send(s); the read-back "
              f"{'found them in Canvas' if not missed else 'shows what Canvas has'}.")
    for why in p["not_sent"]:
        print(f"    Not sent: {why}.")
        _FOR_PLAN["partly"] = True
    counts = (f"{len(p['update'])} changed, {len(created)} added, {len(p['delete'])} removed"
              + (f"; groups: {len(p['group_create'])} added, {len(p['group_update'])} changed, "
                 f"{len(p['group_delete'])} removed" if grouping else ""))
    if missed or refused or p["not_sent"]:
        # The file keeps what wasn't sent, with the new questions' ids, so the next
        # update tries only what's still different.
        qp.write_text(json.dumps(local, indent=2, default=str), encoding="utf-8")
        if missed or refused:
            print(f"    Not done: Canvas doesn't have {', '.join(missed) or 'all of it'} as "
                  f"sent. If Canvas changed it on purpose (it tidies some HTML), take "
                  f"Canvas's version by refreshing that file (--pull {label}).")
            if isinstance(quiz, dict) and quiz.get("published"):
                print("    Students keep the quiz as it was published for now. Once nothing is "
                      "left to send (or you refresh that file), the next update gets the new "
                      "questions to them.")
            run["failed"].append(label)
            return False
        # What wasn't sent was said; the file stops waiting, and the next refresh puts
        # Canvas's version back in it.
        entry["questions_hash"] = _file_hash(qp)
        print(f"    OK ({counts}). What wasn't sent stays in the file until the "
              f"next refresh puts Canvas's back.")
        return _for_students(quiz, label, run, entry)
    qp.write_text(after_text, encoding="utf-8")  # everything landed: Canvas's version
    entry["questions_hash"] = _file_hash(qp)
    print(f"    OK ({counts})")
    return _for_students(quiz, label, run, entry)


# On a quiz's index entry (#996 7c): questions were sent to it while published, and
# students don't have them yet; and a quiz unpublished to rebuild it that wasn't
# published again. Each is acted on, or said, by every update until it's done.
_REBUILD_MARK = "questions_rebuild"
_HIDDEN_MARK = "questions_left_unpublished"


class _LeftUnpublished(Exception):
    """A quiz unpublished to rebuild it couldn't be read back as published."""


def _for_students(quiz, label: str, run: dict, entry: dict) -> bool:
    """After a published quiz's questions landed, get them to students (decision 3,
    L57): unpublish and publish a quiz no student has taken; name one students have
    taken, which the instructor saves in Canvas. Past attempts aren't changed."""
    if not (isinstance(quiz, dict) and quiz.get("published")):
        entry.pop(_REBUILD_MARK, None)
        return True
    entry.pop(_REBUILD_MARK, None)  # rebuilt, named, or said hidden below
    why = "Students have taken this quiz"
    if quiz.get("can_unpublish"):
        try:  # form-encoded, so no JSON content type (L1)
            rebuilt = _quiz_rebuild.rebuild(f"{CANVAS_BASE_URL}/api/v1/courses/{CANVAS_COURSE_ID}",
                                            {"Authorization": f"Bearer {CANVAS_API_TOKEN}"},
                                            quiz, _LeftUnpublished)
        except _LeftUnpublished as exc:
            print(f"    ⛔ {exc}")
            entry[_HIDDEN_MARK] = str(exc)
            run.setdefault("left_unpublished", []).append(str(exc))
            run["failed"].append(label)
            return False
        if rebuilt:
            print("    Students get the new questions now: the quiz was unpublished and "
                  "published again, since no student has taken it.")
            return True
        if rebuilt is None:
            entry[_REBUILD_MARK] = True
            print("    Not done: students don't have the new questions yet. Canvas couldn't be read to "
                  "check who the quiz is assigned to, so it wasn't published again. The next update "
                  "tries again.")
            run["failed"].append(label)
            return False
        why = "Canvas wouldn't unpublish this quiz to rebuild it (a student may have just started it)"
    print(f"    {why}, so Canvas keeps giving the questions as they were published until you "
          f"open it in Canvas and click Save. Past attempts aren't changed.")
    run.setdefault("needs_save", []).append(f"{quiz.get('title')} ({label})")
    return True


def _questions_changed(index: dict) -> list:
    """Tracked questions files changed in the course folder since the last refresh."""
    return [m["questions_path"] for m in index.get("files", {}).values()
            if isinstance(m, dict) and m.get("questions_path")
            and Path(m["questions_path"]).exists()
            and _file_hash(Path(m["questions_path"])) != m.get("questions_hash")]


# --- Classic question banks (#1002) --------------------------------------------------

def _bank_file(index: dict, bank_id: int, bank_title: str) -> Path:
    """The bank's file: the one recorded for it, else a new one named for its title."""
    banks = index.get("question_banks") or {}
    for fp, m in banks.items():
        if m.get("canvas_bank_id") == bank_id:
            return Path(fp)
    top = COURSE_DIR / _qb.FOLDER
    base = _slug(bank_title or "") or "bank"
    fp, n = top / f"{base}{_qb.SUFFIX}", 2
    while str(fp) in banks:
        fp, n = top / f"{base}-{n}{_qb.SUFFIX}", n + 1
    return fp


def _write_bank(index: dict, fp: Path, bank: dict, export: bytes,
                take_canvas: bool = False) -> bool:
    """Write a bank's file from Canvas's export and record it (#1002). A file edited
    since the last refresh, or one written by hand that differs from Canvas's, is kept
    (as a questions file is, #996) unless asked (`take_canvas`). True if written."""
    xml = _qb.bank_xml(export)
    banks = index.setdefault("question_banks", {})
    prior = banks.get(str(fp))
    if fp.exists() and not take_canvas:
        mine = fp.read_text(encoding="utf-8")
        if prior and _file_hash(fp) != prior.get("hash"):
            print(f"      Kept your edits: {fp} changed in the course folder since the last "
                  f"refresh, so it isn't replaced. To take Canvas's version, refresh that "
                  f"file (--pull {fp}).")
            return False
        if not prior and not _qb.same_bank(mine, xml):
            print(f"      Kept the bank file you wrote: its questions differ from Canvas's. "
                  f"To take Canvas's version, refresh that file (--pull {fp}).")
            return False
    fp.parent.mkdir(parents=True, exist_ok=True)
    fp.write_text(xml, encoding="utf-8")
    kept = _qb.export_path(fp)
    kept.parent.mkdir(parents=True, exist_ok=True)
    kept.write_bytes(export)
    banks[str(fp)] = {"canvas_bank_id": bank["id"], "title": bank.get("title"),
                      "hash": _file_hash(fp), "canvas_hash": _text_hash(xml)}
    return True


def _banks_drawn_from(course_id: str) -> Optional[dict]:
    """{bank id: [quiz titles]} for the banks the course's Classic Quizzes draw from;
    None when Canvas couldn't be read."""
    global _LAST_GET_ERROR
    _LAST_GET_ERROR = ""
    quizzes = _get(f"/courses/{course_id}/quizzes", {"per_page": 100})
    if _LAST_GET_ERROR or not isinstance(quizzes, list):
        return None
    drawn: dict = {}
    for qz in quizzes:
        groups = _get(f"/courses/{course_id}/quizzes/{qz['id']}/groups", {"per_page": 100})
        if _LAST_GET_ERROR or not isinstance(groups, dict):
            return None
        for g in groups.get("quiz_groups") or []:
            if g.get("assessment_question_bank_id"):
                drawn.setdefault(int(g["assessment_question_bank_id"]), []).append(qz.get("title"))
    return drawn


def cmd_pull_banks(only: Optional[Path] = None) -> int:
    """Refresh the question banks the course's quizzes draw from into the course folder
    (#1002, decision 2: only on request, since each bank is an export job in Canvas).
    A bank owned by another course or the account is named, not fetched (decision 4).
    `only`: refresh that one bank file, taking Canvas's version."""
    import question_bank_update as _qbu  # its export steps (#888)
    index = _load_index()
    drawn = _banks_drawn_from(CANVAS_COURSE_ID)
    own = _get("/question_banks", {"context_type": "Course", "context_id": CANVAS_COURSE_ID,
                                   "per_page": 100})
    if drawn is None or _LAST_GET_ERROR or not isinstance(own, list):
        print("Canvas couldn't be read, so no bank file was refreshed.")
        return 1
    mine = {int(b["id"]): b for b in own}
    outside = sorted(set(drawn) - set(mine))
    todo = [mine[b] for b in sorted(drawn) if b in mine]
    if only is not None:
        rec = (index.get("question_banks") or {}).get(str(only))
        todo = [b for b in own if rec and b["id"] == rec.get("canvas_bank_id")]  # drawn on yet or not
        if not todo:
            print(f"{only} isn't the file of a bank this course has now.")
            return 2
    if not todo and not outside:
        print("No Classic Quiz in this course draws from a question bank, so there's no "
              "bank file to refresh.")
        return 0
    api = f"{CANVAS_BASE_URL}/api/v1/courses/{CANVAS_COURSE_ID}"
    headers = {"Authorization": f"Bearer {CANVAS_API_TOKEN}"}
    written, failed = 0, 0
    for b in todo:
        fp = _bank_file(index, int(b["id"]), b.get("title") or "")
        print(f"  Bank \"{b.get('title')}\" (drawn on by {len(drawn.get(int(b['id']), []))} quiz(zes)): "
              f"Canvas is exporting it, which can take a minute...")
        try:
            export = _qbu.export_bank(api, headers, int(b["id"]))
            before = fp.read_text(encoding="utf-8") if fp.exists() else None
            if _write_bank(index, fp, b, export, take_canvas=only is not None):
                if fp.read_text(encoding="utf-8") == before:
                    print("      Already up to date.")
                else:
                    written += 1
                    print(f"      Written: {fp}")
        except (_qbu.Stop, _qb.NotOneBank, _cr.requests.RequestException, ValueError) as exc:
            failed += 1
            print(f"      Not refreshed: {exc or type(exc).__name__}. Its file is unchanged.")
        _save_index(index)
    for bid in outside:
        quizzes = ", ".join(t or "?" for t in drawn[bid][:3])
        print(f"  Not this course's bank (id {bid}, drawn on by {quizzes}): it's changed in "
              f"the course or account that owns it, so it has no file here.")
    print(f"{written} bank file(s) refreshed" + (f", {failed} not refreshed." if failed else "."))
    if written and only is not None:
        _log_push(f"Canvas-side edit accepted: {only}", "", [str(only)], direction="pull")
    return 1 if failed else 0


def _send_bank(index: dict, fp: str, overwrite: list, used: set, run: dict) -> bool:
    """Send an edited bank file (#1002 "bank b"). No API changes a bank's question
    (L56), so the file is imported as a new bank with the same name, read back question
    by question, and each quiz drawing from the old bank is moved to it and rebuilt or
    named for Save (question_bank_update's steps). The old banks stay, listed to delete
    once their quizzes are saved (decision 3). True when something was sent and every
    step landed."""
    import xml.etree.ElementTree as ET

    import question_bank_find as _qbf
    import question_bank_update as _qbu
    rec = index["question_banks"][fp]
    print(f"  [Question bank] {fp}")
    try:
        mine = Path(fp).read_text(encoding="utf-8")
        ET.fromstring(mine)
        if mine.count("<objectbank") != 1:
            raise ValueError("it doesn't hold exactly one bank")
    except (OSError, ValueError, ET.ParseError) as exc:
        print(f"    Not tried: the file can't be read as a bank ({exc}). Fix it, or take "
              f"Canvas's version by refreshing it (--pull {fp}).")
        run.setdefault("invalid", []).append(fp)
        return False
    cid, base = str(CANVAS_COURSE_ID), CANVAS_BASE_URL
    api, headers = f"{base}/api/v1/courses/{cid}", {"Authorization": f"Bearer {CANVAS_API_TOKEN}"}
    banks_url = f"{base}/api/v1/question_banks"
    try:
        read = _cr.json_of(_qbu._call("GET", f"{banks_url}/{rec['canvas_bank_id']}", headers))
        bank: dict = read if isinstance(read, dict) else {}
        if bank.get("workflow_state") == "deleted" or str(bank.get("context_id")) != cid:
            print("    Not tried: this course no longer has that bank in Canvas. Refresh the "
                  "banks (--pull-banks) to see which ones its quizzes draw from now.")
            run["failed"].append(fp)
            return False
        print("    Canvas is exporting the bank to check it hasn't changed there, which can "
              "take a minute...")
        now_export = _qbu.export_bank(api, headers, int(bank["id"]))
        now = _qb.bank_xml(now_export)
        if _qb.title(mine) != _qb.title(now):  # a new name would import a bank never found again
            print("    Not tried: the bank's name in the file differs from Canvas's, and an "
                  "update doesn't rename a bank. Rename it in Canvas if you want to, then "
                  f"refresh that file (--pull {fp}) and make your change again.")
            run.setdefault("invalid", []).append(fp)
            return False
        if _qb.same_bank(mine, now):
            rec.update(hash=_file_hash(Path(fp)), canvas_hash=_text_hash(now))
            print("    Canvas already has this bank.")
            _FOR_PLAN["already"] = True
            return False  # nothing sent
        if _text_hash(now) != rec.get("canvas_hash"):
            forced = False
            for o in overwrite:
                if _names(fp, o):
                    used.add(o)
                    forced = True
            if not forced:
                print("    Not tried: this bank was changed in Canvas since your last "
                      f"refresh. Refresh it from Canvas (--pull {fp}) and make your change "
                      f"again, or run the update again with --overwrite {fp} to replace "
                      "Canvas's version.")
                run["changed"].append(fp)
                return False
            print("    Sending anyway, replacing Canvas's version, as asked (--overwrite).")
        quizzes, groups_ok = _qbf.read_quizzes(base, headers, cid)
        if not groups_ok:
            print("    Not tried: this Canvas doesn't list a quiz's question groups, so the "
                  "quizzes drawing from the bank can't be found.")
            run["not_checked"].append(fp)
            return False
        earlier = None  # a copy an earlier, stopped update imported
        for b in _qbf._get_all(banks_url, headers, {"context_type": "Course", "context_id": cid}):
            if b["id"] != bank["id"] and b.get("title") == bank.get("title") and _qb.same_bank(
                    mine, _qb.bank_xml(_qbu.export_bank(api, headers, int(b["id"])))):
                earlier = b
                break
    except (_qbu.Stop, _qb.NotOneBank, _cr.requests.RequestException, ValueError) as exc:
        why = (_cr.why_unread(exc) if isinstance(exc, _cr.requests.RequestException)
               else str(exc) or type(exc).__name__)
        print(f"    Not tried: Canvas couldn't be read ({why}), so nothing was sent.")
        run["not_checked"].append(fp)
        return False

    def drawing(bid) -> list:
        return [qz for qz in quizzes if any(g.get("assessment_question_bank_id") == bid
                                            for g in qz.get("groups") or [])]
    moving = drawing(bank["id"])
    p: dict = {"bank": bank, "quizzes": moving, "earlier": earlier,
              "already": [qz for qz in drawing(earlier["id"]) if qz not in moving] if earlier else []}
    got: dict = {}

    def check(nb: dict) -> list:
        got["export"] = _qbu.export_bank(api, headers, int(nb["id"]))
        got["xml"] = _qb.bank_xml(got["export"])
        return _qb.differing(mine, got["xml"])
    rc = _qbu._apply(p, api, base, cid, headers,
                     build=lambda: _qbu.package_with(now_export, mine), check=check)
    for qz in p.get("to_save") or []:  # at the end of the run too, with the quizzes' own
        run.setdefault("needs_save", []).append(f"{qz.get('title')} (bank file {fp})")
    hidden = p.get("left_unpublished")
    if hidden:  # said first on every update until it's published again (as 7c's mark)
        rec[_HIDDEN_MARK] = {"quiz_id": (hidden[0] or {}).get("id"), "message": hidden[1]}
        run.setdefault("left_unpublished", []).append(hidden[1])
    if rc != 0:  # the run said what was done, not done and unsure
        run["unsure" if p.get("unsure") else "failed"].append(fp)
        return False
    nb = p["new_bank"]
    try:
        if "xml" not in got:  # an earlier copy was used: read it as Canvas has it now
            if check(nb):
                raise ValueError("the bank an earlier update imported no longer matches the file")
    except (_qbu.Stop, _qb.NotOneBank, _cr.requests.RequestException, ValueError) as exc:
        print(f"    Unsure: the quizzes were moved, but the new bank couldn't be read back to "
              f"record it ({exc or type(exc).__name__}). The next update finishes it.")
        run["unsure"].append(fp)
        return False
    Path(fp).write_text(got["xml"], encoding="utf-8")  # Canvas's version of the new bank
    _qb.export_path(Path(fp)).write_bytes(got["export"])
    olds = [b for b in rec.get("old_bank_ids") or [] if b != nb["id"]]
    if bank["id"] != nb["id"] and bank["id"] not in olds:
        olds.append(bank["id"])
    still = []
    for b in olds:  # every old bank a taken quiz may still draw from, until it's deleted
        try:
            got_b = _cr.json_of(_qbu._call("GET", f"{banks_url}/{b}", headers))
        except _cr.requests.RequestException:
            got_b = {"id": b}
        if isinstance(got_b, dict) and got_b.get("workflow_state") != "deleted":
            still.append(b)
    if len(still) > 1:
        print("    Old banks from earlier updates of this file, to delete once the quizzes "
              "drawing from them are saved:")
        for b in still:
            print(f"      {base}/courses/{cid}/question_banks/{b}")
    rec.update(canvas_bank_id=nb["id"], title=nb.get("title"), hash=_file_hash(Path(fp)),
               canvas_hash=_text_hash(got["xml"]), old_bank_ids=still)
    return True


_IMPORT_WAIT = 30 * 60  # how long an import Canvas didn't confirm may still finish


def _create_bank(index: dict, fp: str, run: dict) -> bool:
    """Make a new question bank from a file written in the course folder (#1115): it's
    imported, read back question by question, and kept up to date from then on. A bank an
    earlier, cut-off update made from this file is used, not made again."""
    import question_bank_find as _qbf
    import question_bank_update as _qbu
    print(f"  [New question bank] {fp}")
    try:
        mine = Path(fp).read_text(encoding="utf-8")
        why = _qb.problems(mine)
    except (OSError, UnicodeDecodeError):
        mine, why = "", ["it can't be read as UTF-8 text. Save it as UTF-8"]
    if why:
        for w in why:
            print(f"    Not tried: {w}.")
        run.setdefault("invalid", []).append(fp)
        return False
    print(f"    {_qb.describe(mine)}")
    name = _qb.name(mine)
    cid, base = str(CANVAS_COURSE_ID), CANVAS_BASE_URL
    api, headers = f"{base}/api/v1/courses/{cid}", {"Authorization": f"Bearer {CANVAS_API_TOKEN}"}

    def banks() -> list:
        return _qbf._get_all(f"{base}/api/v1/question_banks", headers,
                             {"context_type": "Course", "context_id": cid})

    def record(bank: dict, export: bytes) -> bool:
        index.get("question_banks_sent", {}).pop(fp, None)
        _write_bank(index, Path(fp), bank, export, take_canvas=True)
        return True
    errors = (_qbu.Stop, _qb.NotOneBank, _cr.requests.RequestException, ValueError)
    try:
        before = banks()
        for b in before:
            if str(b.get("title")).strip() != name:
                continue
            export = _qbu.export_bank(api, headers, int(b["id"]))
            if _qb.same_bank(mine, _qb.bank_xml(export)):
                print("    Canvas already has this bank.")
                _FOR_PLAN["already"] = True
                return record(b, export)
            print(f"    Not tried: the course already has another bank named {b.get('title')!r}. Give this "
                  f"one its own name. ({base}/courses/{cid}/question_banks/{b['id']})")
            run.setdefault("invalid", []).append(fp)
            return False
        sent = (index.get("question_banks_sent") or {}).get(fp) or {}
        if sent.get("hash") == _file_hash(Path(fp)) and time.time() - sent.get("at", 0) < _IMPORT_WAIT:
            print("    Not tried: an earlier update sent this bank, and Canvas may still be importing it. "
                  "Update again in half an hour; if the bank is in Canvas by then, it's used.")
            run["not_checked"].append(fp)
            return False
    except errors as exc:
        print(f"    Not tried: Canvas couldn't be read ({exc or type(exc).__name__}), so nothing was sent.")
        run["not_checked"].append(fp)
        return False
    index.setdefault("question_banks_sent", {})[fp] = {"hash": _file_hash(Path(fp)), "at": time.time()}
    _save_index(index)  # before it's sent: a run cut off here never makes the bank twice
    try:
        issues = _qbu.import_package(api, headers, _qb.new_package(mine),
                                     "new-question-bank.imscc")
        known = {b["id"] for b in before}
        made = [b for b in banks() if b["id"] not in known and str(b.get("title")).strip() == name]
        if len(made) != 1:
            raise _qbu.Stop(f"the import finished, but {len(made)} new banks with that name turned up")
        export = _qbu.export_bank(api, headers, int(made[0]["id"]))
        off = _qb.differing(mine, _qb.bank_xml(export))
    except _qbu.Refused as exc:
        index["question_banks_sent"].pop(fp, None)
        print(f"    Not done: {exc}")
        run["failed"].append(fp)
        return False
    except errors as exc:
        print(f"    Unsure: the bank was sent, but Canvas couldn't confirm it ({exc or type(exc).__name__}). "
              "The next update looks for it before making another.")
        run["unsure"].append(fp)
        return False
    for i in issues:
        print(f"    Canvas said about the import: {i}")
    if off:
        index["question_banks_sent"].pop(fp, None)  # it landed: nothing is still importing
        print(f"    Not done: Canvas has the new bank, but these questions don't read as in your file: "
              f"{', '.join(off)}. Look at it, delete it in Canvas, and fix the file before updating again: "
              f"{base}/courses/{cid}/question_banks/{made[0]['id']}")
        run["failed"].append(fp)
        return False
    print(f"    OK (a new bank with {len(_qb.question_titles(mine))} question(s))")
    return record(made[0], export)


def _banks_changed(index: dict) -> list:
    """Bank files changed in the course folder since the last refresh (#1002)."""
    return [fp for fp, m in (index.get("question_banks") or {}).items()
            if Path(fp).exists() and _file_hash(Path(fp)) != m.get("hash")]


def _read_assign_to_cards(course_id: str):
    """{(item type, content id): its Assign-to cards} for every assignment, quiz and
    graded discussion; None when Canvas couldn't be read, so nothing is recorded
    rather than "no other cards" (#894)."""
    global _LAST_GET_ERROR
    _LAST_GET_ERROR = ""
    listing = _get(f"/courses/{course_id}/assignments",
                   {"per_page": 100, "include[]": "overrides"})
    if _LAST_GET_ERROR or not isinstance(listing, list):
        print("  Couldn't read who each assignment is assigned to; its Assign-to cards "
              "aren't recorded this time.")
        return None
    overrides = [o for a in listing for o in a.get("overrides") or []]
    secs = {}
    if any(o.get("course_section_id") for o in overrides):
        sections = _get(f"/courses/{course_id}/sections", {"per_page": 100,
                                                            "include[]": "total_students"})
        secs = {int(s["id"]): (s.get("name") or f"section {s['id']}", s.get("total_students"))
                for s in sections or [] if isinstance(s, dict) and s.get("id")}
    groups = {}
    for gid in {int(o["group_id"]) for o in overrides if o.get("group_id")}:
        g = _get(f"/groups/{gid}")
        if isinstance(g, dict) and g.get("members_count") is not None:
            groups[gid] = g["members_count"]
    return {key: _assign_to_cards.cards(a, secs, groups)
            for key, a in _assign_to_cards.by_item(listing).items()}


def _with_cards(data: Optional[dict], item_cards, kind: str, content_id) -> Optional[dict]:
    """The item's data with its Assign-to cards, when they were read (#894)."""
    if data and item_cards is not None:
        found = item_cards.get((kind, int(content_id)))
        if found is not None:
            data["assign_to"] = found
    return data


_CARD_KINDS = {"Assignment": "Assignment", "NewQuiz": "Assignment", "Quiz": "Quiz",
               "Discussion": "Discussion"}


def cmd_pull_reference(reference: str, destination: str) -> None:
    """Refresh one named, read-only Canvas reference into its own child folder.

    The reference is an environment variable ending in ``_REFERENCE`` whose value is
    a Canvas course ID. It never replaces the session's primary CANVAS_COURSE_ID and
    is used only while the existing full-refresh routine runs in the destination.
    """
    if not re.fullmatch(r"[A-Z][A-Z0-9_]*_REFERENCE", reference or ""):
        raise SystemExit("Choose a named reference variable ending in _REFERENCE, "
                         "such as INPERSON_MASTER_REFERENCE.")
    reference_id = os.environ.get(reference, "").strip()
    if not reference_id.isdigit():
        raise SystemExit(f"{reference} must contain a numeric Canvas course ID.")
    if not CANVAS_COURSE_ID:
        raise SystemExit("CANVAS_COURSE_ID must be set for this course folder first.")

    root = Path.cwd().resolve()
    relative = Path(destination)
    if relative.is_absolute() or len(relative.parts) != 1 or relative.name in (".", ".."):
        raise SystemExit("The reference destination must be one new folder directly "
                         "inside this course folder, such as inperson-master.")
    reserved_dirs = (set(_folders.OLD.values()) | set(_folders.NEW.values())
                     | {"grading", "canvas-toolbox", "blueprint", "handoffs"})
    if relative.name.startswith(".") or relative.name in reserved_dirs:
        raise SystemExit("Choose a separate destination folder that is not used by the "
                         "primary course or toolkit.")
    target = (root / relative).resolve()
    if target.parent != root:
        raise SystemExit("The reference destination must stay directly inside this "
                         "course folder.")
    if target.exists() and not target.is_dir():
        raise SystemExit(f"The reference destination exists and is not a folder: {target}")
    if target.is_dir():
        existing_marker = target / ".canvas" / "reference.json"
        if existing_marker.is_file():
            try:
                previous_ref = json.loads(existing_marker.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                raise SystemExit("The reference marker is unreadable; nothing was refreshed.") from exc
            previous_id = str(previous_ref.get("course_id") or "") if isinstance(previous_ref, dict) else ""
            if previous_id and previous_id != reference_id:
                raise SystemExit(f"The destination is marked for Canvas course {previous_id}; "
                                 f"it cannot be reused for {reference_id}.")
        existing_index = target / ".canvas" / "index.json"
        if existing_index.is_file():
            try:
                previous = json.loads(existing_index.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                raise SystemExit("The reference destination has unreadable sync state; "
                                 "nothing was refreshed.") from exc
            previous_id = str(previous.get("course_id") or "") if isinstance(previous, dict) else ""
            if previous_id and previous_id != reference_id:
                raise SystemExit(f"The destination already tracks Canvas course {previous_id}; "
                                 f"it cannot be reused for {reference_id}.")
        else:
            readme = target / "REFERENCE.md"
            if any(child.name != "REFERENCE.md" for child in target.iterdir()):
                raise SystemExit("The destination already contains files but has no reference "
                                 "sync state; choose an empty folder.")
            if readme.is_file():
                try:
                    marker = readme.read_text(encoding="utf-8")
                except OSError as exc:
                    raise SystemExit("The reference destination description could not be "
                                     "read; nothing was refreshed.") from exc
                if f"`{reference}` (Canvas course {reference_id})" not in marker:
                    raise SystemExit("The destination is marked for a different course "
                                     "reference; choose another folder.")

    _course_guard(CANVAS_BASE_URL, _headers(), reference_id, "read",
                  label=f"read-only reference {reference}")
    target.mkdir(parents=True, exist_ok=True)
    marker_path = target / ".canvas" / "reference.json"
    marker_path.parent.mkdir(parents=True, exist_ok=True)
    marker_path.write_text(json.dumps({"reference": reference, "course_id": reference_id},
                                      indent=2) + "\n", encoding="utf-8")
    original_cwd = Path.cwd()
    original_id = CANVAS_COURSE_ID
    original_env_id = os.environ.get("CANVAS_COURSE_ID")
    print(f"Refreshing read-only reference {reference} (Canvas course {reference_id}) "
          f"into {relative}/. Canvas will not be changed.")
    try:
        os.chdir(target)
        os.environ["CANVAS_COURSE_ID"] = reference_id
        globals()["CANVAS_COURSE_ID"] = reference_id
        _folders.check()
        cmd_init()
        readme = target / "REFERENCE.md"
        if not readme.exists():
            readme.write_text(
                "# Read-only Canvas reference\n\n"
                f"This mirror is for `{reference}` (Canvas course {reference_id}). "
                "Refresh it from the primary course folder with `canvas_sync.py "
                f"--pull-reference {reference} --destination {relative.name}`. "
                "It is not the primary course and is never a Canvas write target.\n",
                encoding="utf-8")
    finally:
        os.chdir(original_cwd)
        globals()["CANVAS_COURSE_ID"] = original_id
        if original_env_id is None:
            os.environ.pop("CANVAS_COURSE_ID", None)
        else:
            os.environ["CANVAS_COURSE_ID"] = original_env_id


def _check_env() -> None:
    """Fail fast if required env vars are missing."""
    missing = [v for v in ("CANVAS_API_TOKEN", "CANVAS_BASE_URL", "CANVAS_COURSE_ID") if not os.environ.get(v)]
    if missing:
        print(f"ERROR: Missing required .env variables: {', '.join(missing)}")
        print("Copy .env.example to .env and fill in all three values.")
        sys.exit(1)


def _refresh_stop(what: str, status: int, why: Optional[dict] = None) -> NoReturn:
    """Stop a refresh before it writes anything, with the reason (#925, #964)."""
    reason = {401: "The Canvas token was refused: enter a new one with "
                   "cb_enter_token.py --popup",
              403: "This Canvas account isn't allowed to read this course",
              **(why or {})}.get(status, "Check the connection and try again in a minute")
    print(f"⛔ Canvas didn't give me {what}{f' (HTTP {status})' if status else ''}, "
          f"so nothing was refreshed and the course folder wasn't changed. {reason}.")
    sys.exit(2)


def _canvas_has_home_page() -> bool:
    """Whether Canvas has a home page now; stops the refresh when Canvas can't say (#1097)."""
    try:
        status = _http("GET", f"{CANVAS_BASE_URL}/api/v1/courses/{CANVAS_COURSE_ID}/front_page",
                       headers=_headers(), timeout=20).status_code
    except _cr.requests.RequestException:
        status = 0
    if status not in (200, 404):
        _refresh_stop("the home page", status)
    return status == 200


def cmd_init(discard_local: bool = False) -> None:
    """Pull the full course down into course/ folder. `discard_local`: the instructor
    said Canvas's version wins for files with local changes not yet in Canvas (#921)."""
    _check_env()

    course_id = CANVAS_COURSE_ID

    # Warn if there are unsaved local changes — pull will overwrite them
    index_check = _load_index()
    _unsaved = []
    _pending = pending_changes(index_check)
    for fp, meta in _pending["changed"]:
        # Only its content file differs, for a New Quiz (#1097).
        side = _file_hash(Path(fp)) == meta.get("hash") and not meta.get("publish")
        _unsaved.append(meta["settings_path"] if side else fp)
    # The home page and the syllabus. A home page built here is kept while Canvas has none
    # (#912), so it's only in the way once Canvas has one (#1097).
    _unsaved += [fp for label, fp in _pending["special"] if label == "Syllabus" or (
        label == "Homepage" and (index_check.get("homepage") or _canvas_has_home_page()))]
    _unsaved += unbuilt_text(index_check)
    # The course settings: late policy, dates, grading scheme not yet sent (#949).
    _course_file = COURSE_DIR / "_course.json"
    try:
        if _course_file.exists() and (
                _course_pushable_hash(_course_file) != index_check.get("course_hash")
                or scheme_changed(_course_file, index_check)):
            _unsaved.append(str(_course_file))
    except (OSError, ValueError):
        pass
    _unsaved += _questions_changed(index_check)  # a quiz's questions file (#996)
    for _m in index_check.get("modules") or []:  # module settings or title not yet sent (#956)
        if isinstance(_m, dict) and module_changed(_m):
            _unsaved.append(str(module_file(_m)))
    if _unsaved:
        print(f"WARNING: {len(_unsaved)} local file(s) have unpushed changes that will be overwritten:")
        for fp in _unsaved:
            print(f"  M  {fp}")
        print("\n  If YOUR local edits should win → abort and run --update first, then --pull.")
        print("  If CANVAS edits should win (you made changes in Canvas UI) → continue.")
        if discard_local:
            confirm = "y"
            print("\nCanvas's version replaces them, as asked (--discard-local).")
        elif _nobody_to_answer():
            print("\nNothing was refreshed. Ask the instructor which should win for these "
                  "files: their changes in the course folder (update Canvas with them "
                  "first), or Canvas's version (run the refresh again with --discard-local, "
                  "which replaces the course folder's changes) (#921).")
            raise SystemExit(2)
        else:
            try:
                confirm = input("\nContinue pull and overwrite local changes? [y/N]: ").strip().lower()
            except (EOFError, KeyboardInterrupt):
                confirm = "n"
        if confirm != "y":
            print("Pull aborted. Run --update first, then re-run --pull.")
            return

    print(f"Initializing course {course_id} from {CANVAS_BASE_URL}...\n")
    refused_before, home_unread = len(_GET_REFUSED), False

    index = _load_index()
    # Snapshot existing hashes before overwriting — used to detect Canvas-side changes
    prior_hashes = {fp: meta.get("hash") for fp, meta in index.get("files", {}).items()}
    # Include homepage and syllabus in prior snapshot
    if index.get("homepage"):
        prior_hashes[index["homepage"]["filepath"]] = index["homepage"].get("hash")
    if index.get("syllabus"):
        prior_hashes[index["syllabus"]["filepath"]] = index["syllabus"].get("hash")
    had_homepage = bool(index.get("homepage"))  # #912: a front page Canvas had before
    # #672: the Markdown pages earlier pulls wrote, to move aside any whose item is gone
    prior_md = _markdown_paths(index.get("files", {}))
    prior_files = dict(index.get("files", {}))  # #964: kept for an item Canvas won't give
    prior_items = {it.get("module_item_id"): it for m in index.get("modules", [])
                   for it in m.get("items", []) if it.get("module_item_id")}
    # Each module's folder name, to move a renamed module's folders to its new one
    prior_slugs = {m.get("canvas_id"): m.get("slug") for m in index.get("modules", [])
                   if isinstance(m, dict) and m.get("slug")}
    index["files"] = {}  # rebuild from scratch — removes stale entries from renames/deletes
    index["modules"] = []  # rebuilt fresh each init
    # METADATA_ONLY_TYPES sidecars written this run. Canvas-backed but not
    # pushable (L8), so they stay out of index["files"] — and must therefore be
    # named here, or the stale sweep deletes what this pull just wrote.
    meta_paths: set = set()

    # Issue #16 — reverse map of canvas_file_id → list of source content files that reference it.
    # Built as a side effect of pulling content; consumed by --pull-files (this script) and
    # course_quality_check.py --files (orphan/broken-reference audit, issue #17).
    index["linked_files"] = {}
    referenced_by: dict = {}  # {canvas_file_id: [content_filepath, ...]}

    # Course metadata + Syllabus
    global _LAST_GET_STATUS
    _LAST_GET_STATUS = 0  # this read's status, not an earlier one's
    try:
        course = _get(f"/courses/{course_id}?include[]=syllabus_body")
    except _cr.requests.RequestException:
        course = None
    if not isinstance(course, dict) or not course.get("id"):
        # Nothing is written before this read, so stopping here leaves the folder as it was (#925).
        _refresh_stop("the course", _LAST_GET_STATUS, {
            404: "Canvas has no course with this number: check CANVAS_COURSE_ID in .env"})
    # Modules, read before anything is written (#964): a module list or a module's items
    # Canvas didn't give would look empty, and the cleanup below would remove their copies.
    _LAST_GET_STATUS = 0
    try:
        modules = _get(f"/courses/{course_id}/modules",
                       params={"per_page": 50, "include[]": "items"})
    except _cr.requests.RequestException:
        modules = None
    if _LAST_GET_STATUS or not isinstance(modules, list):
        _refresh_stop("the course's modules", _LAST_GET_STATUS)
    for mod in modules:
        if "items" not in mod and mod.get("items_count"):
            # #959: Canvas leaves out the items of a module with more than 100.
            _LAST_GET_STATUS = 0
            try:
                mod["items"] = _get(f"/courses/{course_id}/modules/{mod['id']}/items",
                                    params={"per_page": 100})
            except _cr.requests.RequestException:
                mod["items"] = None
            if _LAST_GET_STATUS or not isinstance(mod["items"], list):
                _refresh_stop(f"the items of the module {mod.get('name', mod['id'])!r}",
                              _LAST_GET_STATUS)
    COURSE_DIR.mkdir(exist_ok=True)
    COURSE_SRC_DIR.mkdir(exist_ok=True)
    _folders.folder("instructor").mkdir(exist_ok=True)

    # Late policy
    late_policy_resp = _get(f"/courses/{course_id}/late_policy")
    late_policy = (late_policy_resp.get("late_policy", {})
                   if isinstance(late_policy_resp, dict) else {})

    course_meta = _course_record(course, late_policy)
    course_path = COURSE_DIR / "_course.json"
    course_path.write_text(json.dumps(course_meta, indent=2))
    index["course"] = course_meta  # summary in index for agent lookup
    index["course_hash"] = _course_pushable_hash(course_path)  # late_policy + dates (#182)
    print(f"Course: {course.get('name')}")

    # Homepage (Canvas front_page — not a module item)
    # Read directly, so "no front page" (404) is told apart from a failed read (#912).
    try:
        hp_resp = _http("GET", f"{CANVAS_BASE_URL}/api/v1/courses/{course_id}/front_page",
                        headers=_headers(), timeout=20)
    except _cr.requests.RequestException:
        hp_resp = None
    homepage = (hp_resp.json() or {}) if hp_resp is not None and hp_resp.status_code < 400 \
        else {}
    if homepage and not homepage.get("errors"):
        homepage_body = homepage.get("body") or ""
        homepage_url = homepage.get("url", "front-page")
        homepage_path = COURSE_DIR / "homepage.html"
        homepage_path.write_text(homepage_body, encoding="utf-8")
        h_hp = _file_hash(homepage_path)
        index["homepage"] = {
            "filepath": str(homepage_path),
            "page_url": homepage_url,
            "title": homepage.get("title", ""),
            "hash": h_hp,
            "canvas_hash": _text_hash(homepage_body),  # #646
        }
        for fid in _extract_file_refs(homepage_body):
            referenced_by.setdefault(fid, []).append(str(homepage_path))
        _vprint(f"  [homepage] homepage.html ({len(homepage_body)} chars)")
    elif hp_resp is not None and hp_resp.status_code == 404:
        index.pop("homepage", None)  # #912: removed in Canvas, so no longer recorded
    else:
        home_unread = True
        print("  The home page couldn't be read from Canvas; its local copy is unchanged.")

    # Syllabus (Canvas left-sidebar Syllabus tab — not a module item)
    syllabus_body = course.get("syllabus_body") or ""
    syllabus_path = COURSE_DIR / "syllabus.html"
    syllabus_path.write_text(syllabus_body, encoding="utf-8")
    for fid in _extract_file_refs(syllabus_body):
        referenced_by.setdefault(fid, []).append(str(syllabus_path))
    h = _file_hash(syllabus_path)
    index["syllabus"] = {
        "type": "Syllabus",
        "filepath": str(syllabus_path),
        "hash": h,
        "canvas_hash": _text_hash(syllabus_body),  # #646
        "note": "Updated via PUT /courses/:id with course[syllabus_body]. Not a module item.",
    }
    _vprint(f"  [syllabus] syllabus.html ({len(syllabus_body)} chars)")

    # Outcomes (course-linked) -> course/_outcomes.json. Lets audits that read
    # course/ locally (rubric_quality, clo_quality) use outcomes without
    # re-hitting the API. A .imscc export has NO outcomes (account-level), so a
    # canvas_sync pull is the only local source — offline stays "unverified".
    outcome_links = _get(f"/courses/{course_id}/outcome_group_links",
                         params={"outcome_style": "full", "per_page": 100})
    outcomes = []
    if isinstance(outcome_links, list):
        for ln in outcome_links:
            o = ln.get("outcome") or {}
            if o.get("id"):
                outcomes.append({
                    "id": o.get("id"),
                    "title": o.get("title") or "",
                    "description": o.get("description") or "",
                    "display_name": o.get("display_name") or "",
                })
    if outcomes:
        (COURSE_DIR / "_outcomes.json").write_text(json.dumps(outcomes, indent=2), encoding="utf-8")
        _vprint(f"  [outcomes] _outcomes.json ({len(outcomes)} outcomes)")

    # Modules (read above, #964)
    kept: list = []      # items Canvas didn't give: their earlier copies are kept (#964)
    not_yet: list = []   # ... and ones with no earlier copy to keep

    def _read(pull, *args):
        """An item's read; None when Canvas didn't give it or didn't answer (#964)."""
        try:
            return pull(*args)
        except _cr.requests.RequestException:
            _GET_REFUSED.append(0)
            return None
    item_cards = _read_assign_to_cards(course_id)  # #894
    print(f"Pulling {len(modules)} modules...")
    # #956: a module's prerequisites are kept by title; Canvas gives their ids.
    module_titles = {m.get("id"): m.get("name", f"module-{m['id']}") for m in modules}
    # A renamed module's folders take its new name before anything is written, so its
    # files carry over instead of being left in the old folder.
    folder_of = _module_slugs(modules, prior_slugs)
    moved = _follow_renamed_modules(modules, prior_slugs, folder_of)
    if moved:
        prior_hashes = {_moved_path(fp, moved): h for fp, h in prior_hashes.items()}
        prior_md = {_moved_path(fp, moved) for fp in prior_md}
        renamed_slugs = {Path(a).name: Path(b).name for a, b in moved.items()}
        prior_files = {_moved_path(fp, moved): {
            k: (v if not isinstance(v, str) else _moved_path(v, moved)
                if k in _PATH_FIELDS else renamed_slugs.get(v, v)
                if k == "module_slug" else v)
            for k, v in meta.items()} if isinstance(meta, dict) else meta
            for fp, meta in prior_files.items()}

    for mod in modules:
        mod_title = mod.get("name", f"module-{mod['id']}")
        mod_slug = folder_of[mod["id"]]
        mod_dir = COURSE_DIR / mod_slug
        mod_dir.mkdir(exist_ok=True)

        _vprint(f"  [{'+' if mod.get('published') else ' '}] {mod_title}")

        # Index entry for this module (structured view for agent)
        mod_index_entry = {
            "canvas_id": mod.get("id"),
            "title": mod_title,
            "slug": mod_slug,
            "position": mod.get("position"),
            "published": mod.get("published", False),
            "items": [],
        }

        items_meta = []
        for item in mod.get("items", []):
            item_type = item.get("type", "")
            item_title = item.get("title", "unknown")
            item_canvas_id = item.get("id")  # module item id
            content_id = item.get("content_id")
            page_url = item.get("page_url")
            item_slug = _slug(item_title)
            published = item.get("published", False)

            item_record = {
                "module_item_id": item_canvas_id,
                "content_id": content_id,
                "type": item_type,
                "title": item_title,
                "position": item.get("position"),
                "published": published,
                "filename": None,
                # #956: sent by an update when changed here
                "completion_requirement": requirement_value(item.get("completion_requirement")),
            }

            filepath = None  # resolved below per type
            _item_dates = {}  # due_at, lock_at, unlock_at — populated per type below

            if item_type == "Page" and page_url:
                filename = f"{item_slug}.html"
                filepath = mod_dir / filename
                body = _read(_pull_page, course_id, page_url)
                if body is not None:
                    filepath.write_text(body, encoding="utf-8")
                    for fid in _extract_file_refs(body):
                        referenced_by.setdefault(fid, []).append(str(filepath))
                    item_record["filename"] = filename
                    item_record["page_url"] = page_url
                    h = _file_hash(filepath)

                    # Write markdown mirror to course_src/
                    src_mod_dir = COURSE_SRC_DIR / mod_slug
                    src_mod_dir.mkdir(parents=True, exist_ok=True)
                    md_path = src_mod_dir / f"{item_slug}.md"
                    md_text = _html_to_md(body, title=item_title, canvas_id=content_id,
                                          page_url=page_url)
                    md_path.write_text(md_text, encoding="utf-8")

                    index["files"][str(filepath)] = {
                        "canvas_id": content_id,
                        "type": "Page",
                        "title": item_title,
                        "page_url": page_url,
                        "module_item_id": item_canvas_id,
                        "module_slug": mod_slug,
                        "module_canvas_id": mod.get("id"),
                        "hash": h,
                        "canvas_hash": _text_hash(_item_text("Page", body)),  # #646
                        "published": published,
                        "markdown_path": str(md_path),
                        "markdown_hash": _md_body_hash(md_text),  # #856
                        "whole_page": True,  # #866
                    }
                    _vprint(f"      [page] {filename}")

            elif item_type == "Assignment" and content_id:
                filename = f"{item_slug}.json"
                filepath = mod_dir / filename
                data = _with_cards(_read(_pull_assignment, course_id, content_id), item_cards,
                                   "Assignment", content_id)
                if data:
                    filepath.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")
                    for fid in _extract_file_refs(data.get("description") or ""):
                        referenced_by.setdefault(fid, []).append(str(filepath))
                    item_record["filename"] = filename
                    h = _file_hash(filepath)
                    # Distinguish New Quizzes (external_tool) from plain assignments
                    sub_types = data.get("submission_types", [])
                    entry_type = "NewQuiz" if sub_types == ["external_tool"] else "Assignment"
                    _item_dates = {
                        "due_at": data.get("due_at"),
                        "lock_at": data.get("lock_at"),
                        "unlock_at": data.get("unlock_at"),
                    }
                    index_entry = {
                        "canvas_id": content_id,
                        "type": entry_type,
                        "title": item_title,
                        "module_item_id": item_canvas_id,
                        "module_slug": mod_slug,
                        "module_canvas_id": mod.get("id"),
                        "hash": h,
                        "canvas_hash": _text_hash(_item_text(entry_type, data)),  # #646
                        **({_PEER_MARK: True} if entry_type == "Assignment" else {}),
                        "published": published,
                    }

                    # Write markdown mirror to course_src/ (for LLM consumption)
                    if entry_type == "Assignment":
                        src_mod_dir = COURSE_SRC_DIR / mod_slug
                        src_mod_dir.mkdir(parents=True, exist_ok=True)
                        md_path = src_mod_dir / f"{item_slug}.md"
                        md_path.write_text(
                            _assignment_json_to_md(data),
                            encoding="utf-8",
                        )
                        index_entry["markdown_path"] = str(md_path)

                    # Pull New Quiz sidecar (settings + items) via /api/quiz/v1/
                    if entry_type == "NewQuiz":
                        sidecar = _read(_pull_new_quiz_sidecar, course_id, content_id)
                        if sidecar:
                            sidecar_path = mod_dir / f"{item_slug}.newquiz.json"
                            sidecar_text = json.dumps(sidecar, indent=2, default=str)
                            _keep_unrecorded_newquiz(prior_files.get(str(filepath), {}), sidecar_path, sidecar_text)
                            sidecar_path.write_text(sidecar_text, encoding="utf-8")
                            index_entry["quiz_engine"] = "new_quiz"
                            index_entry["settings_path"] = str(sidecar_path)
                            index_entry["sidecar_hash"] = _file_hash(sidecar_path)
                            index_entry["sidecar_canvas_hash"] = _text_hash(
                                _item_text("newquiz_sidecar", sidecar))  # #646
                            _vprint(f"      [newquiz sidecar] {sidecar_path.name}")
                        else:
                            # #964: keep the questions file's earlier record, if any
                            for k in ("quiz_engine", "settings_path", "sidecar_hash",
                                      "sidecar_canvas_hash"):
                                if k in prior_files.get(str(filepath), {}):
                                    index_entry[k] = prior_files[str(filepath)][k]
                            _vprint(f"      [newquiz sidecar] skipped — API inaccessible for {item_title}")

                    index["files"][str(filepath)] = index_entry
                    _vprint(f"      [{entry_type.lower()}] {filename}")

            elif item_type == "Discussion" and content_id:
                filename = f"{item_slug}.json"
                filepath = mod_dir / filename
                data = _with_cards(_read(_pull_discussion, course_id, content_id), item_cards,
                                   "Discussion", content_id)
                if data:
                    filepath.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")
                    for fid in _extract_file_refs(data.get("message") or ""):
                        referenced_by.setdefault(fid, []).append(str(filepath))
                    item_record["filename"] = filename
                    h = _file_hash(filepath)
                    _item_dates = {
                        "due_at": data.get("assignment", {}).get("due_at") if isinstance(data.get("assignment"), dict) else None,
                        "lock_at": data.get("assignment", {}).get("lock_at") if isinstance(data.get("assignment"), dict) else None,
                        "unlock_at": data.get("assignment", {}).get("unlock_at") if isinstance(data.get("assignment"), dict) else None,
                    }
                    # Write markdown mirror to course_src/ (for LLM consumption)
                    src_mod_dir = COURSE_SRC_DIR / mod_slug
                    src_mod_dir.mkdir(parents=True, exist_ok=True)
                    md_path = src_mod_dir / f"{item_slug}.md"
                    md_path.write_text(
                        _discussion_json_to_md(data),
                        encoding="utf-8",
                    )

                    index["files"][str(filepath)] = {
                        "canvas_id": content_id,
                        "type": "Discussion",
                        "title": item_title,
                        "module_item_id": item_canvas_id,
                        "module_slug": mod_slug,
                        "module_canvas_id": mod.get("id"),
                        "hash": h,
                        "canvas_hash": _text_hash(_item_text("Discussion", data)),  # #646
                        "published": published,
                        "markdown_path": str(md_path),
                    }
                    _vprint(f"      [discussion] {filename}")

            elif item_type == "Quiz" and content_id:
                filename = f"{item_slug}.json"
                filepath = mod_dir / filename
                data = _with_cards(_read(_pull_quiz, course_id, content_id), item_cards,
                                   "Quiz", content_id)
                if data:
                    filepath.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")
                    for fid in _extract_file_refs(data.get("description") or ""):
                        referenced_by.setdefault(fid, []).append(str(filepath))
                    item_record["filename"] = filename
                    h = _file_hash(filepath)
                    _item_dates = {
                        "due_at": data.get("due_at"),
                        "lock_at": data.get("lock_at"),
                        "unlock_at": data.get("unlock_at"),
                    }

                    # Write markdown mirror to course_src/ (for LLM consumption)
                    src_mod_dir = COURSE_SRC_DIR / mod_slug
                    src_mod_dir.mkdir(parents=True, exist_ok=True)
                    md_path = src_mod_dir / f"{item_slug}.md"
                    md_path.write_text(
                        _quiz_json_to_md(data),
                        encoding="utf-8",
                    )

                    quiz_entry = {
                        "canvas_id": content_id,
                        "type": "Quiz",
                        "title": item_title,
                        "module_item_id": item_canvas_id,
                        "module_slug": mod_slug,
                        "module_canvas_id": mod.get("id"),
                        "hash": h,
                        "canvas_hash": _text_hash(_item_text("Quiz", data)),  # #646
                        "published": published,
                        "markdown_path": str(md_path),
                    }
                    _write_questions(filepath, quiz_entry, prior_files.get(str(filepath)) or {},
                                     _read(_pull_quiz_questions, course_id, content_id))
                    index["files"][str(filepath)] = quiz_entry
                    _vprint(f"      [quiz] {filename}")

            elif item_type in METADATA_ONLY_TYPES:
                filename = f"{item_slug}.json"
                filepath = mod_dir / filename
                meta = {
                    "canvas_id": item_canvas_id,
                    "type": item_type,
                    "title": item_title,
                    "external_url": item.get("external_url"),
                    "published": published,
                }
                filepath.write_text(json.dumps(meta, indent=2), encoding="utf-8")
                meta_paths.add(str(filepath))
                item_record["filename"] = filename
                _vprint(f"      [meta] {filename}")

            kept_path = None
            if item_type in ("Page", "Assignment", "Discussion", "Quiz") and filepath \
                    and not item_record["filename"]:
                # #964: Canvas didn't give it. Keep its copy and its record as they were,
                # so the cleanup below doesn't remove what Canvas still has. Found by its
                # module item, in case Canvas renamed it since.
                old = next((fp for fp, r in prior_files.items()
                            if r.get("module_item_id") == item_canvas_id), None)
                if old and any(i != mod["id"] and slug in Path(old).parts for i, slug in folder_of.items()):
                    old = None  # in a folder two modules shared, now the other's: it may be its item (#961)
                if old:
                    index["files"][old] = prior_files[old]
                    kept_path = Path(old)
                    item_record["filename"] = kept_path.name
                    if page_url:
                        item_record["page_url"] = page_url
                    _item_dates = {k: v for k, v in (prior_items.get(item_canvas_id) or {}).items()
                                   if k in ("due_at", "lock_at", "unlock_at")}
                    kept.append(old)
                else:
                    not_yet.append(str(filepath))

            items_meta.append(item_record)

            # Add to structured module index for agent lookup
            mod_index_entry["items"].append({
                "module_item_id": item_canvas_id,
                "canvas_id": content_id,
                "type": item_type,
                "title": item_title,
                "position": item.get("position"),
                "published": published,
                "filepath": str(kept_path) if kept_path else (
                    str(mod_dir / item_record["filename"]) if item_record.get("filename") else None),
                **_item_dates,
            })

        # Write _module.json
        module_json = {
            "canvas_id": mod.get("id"),
            "title": mod_title,
            "position": mod.get("position"),
            "published": mod.get("published", False),
            # #956: the module settings an update sends when they're changed here
            "prerequisites": [module_titles.get(i, f"module-{i}")
                              for i in mod.get("prerequisite_module_ids") or []],
            "requirement_mode": mod.get("requirement_type") or "all",
            "require_sequential_progress": bool(mod.get("require_sequential_progress")),
            "items": items_meta,
        }
        (mod_dir / "_module.json").write_text(json.dumps(module_json, indent=2), encoding="utf-8")
        mod_index_entry["module_file"] = str(mod_dir / "_module.json")
        mod_index_entry["settings"] = module_settings(module_json)  # what Canvas has (#956)
        index["modules"].append(mod_index_entry)

    if kept:
        print(f"  Canvas didn't give {len(kept)} item(s), so their copies in the course "
              "folder were kept as they were. Refresh again once Canvas gives them:")
        for fp in kept[:10]:
            print(f"    {fp}")
    if not_yet:
        print(f"  Canvas didn't give {len(not_yet)} item(s) the course folder has no copy "
              "of yet. Refresh again once Canvas gives them:")
        for fp in not_yet[:10]:
            print(f"    {fp}")
    # Remove local files that no longer exist in Canvas (renames, deletes)
    stale = set(prior_hashes) - set(index["files"]) - {
        index.get("homepage", {}).get("filepath", ""),
        index.get("syllabus", {}).get("filepath", ""),
    }
    stale.discard("")
    for fp in stale:
        p = Path(fp)
        if p.exists():
            p.unlink()
            _vprint(f"  [removed] {fp} (no longer in Canvas)")

    # -----------------------------------------------------------------------
    # Assignment Groups (grading weight structure)
    # -----------------------------------------------------------------------
    print("\nPulling assignment groups...")
    ag_data = _get(f"/courses/{course_id}/assignment_groups", params={"include[]": ["assignments"]})
    index["assignment_groups"] = [
        {
            "canvas_id": ag.get("id"),
            "name": ag.get("name"),
            "group_weight": ag.get("group_weight"),
            "assignments": [
                {
                    "canvas_id": a.get("id"),
                    "name": a.get("name"),
                    "points_possible": a.get("points_possible"),
                    "published": a.get("published"),
                    "due_at": a.get("due_at"),
                }
                for a in ag.get("assignments", [])
            ],
        }
        for ag in ag_data
    ]
    print(f"  {len(index['assignment_groups'])} assignment groups")

    # -----------------------------------------------------------------------
    # Course settings (homepage, nav)
    # -----------------------------------------------------------------------
    print("Pulling course settings...")
    settings = _get(f"/courses/{course_id}/settings")
    nav_tabs = _get(f"/courses/{course_id}/tabs")
    index["course"]["default_view"] = course.get("default_view")
    index["course"]["settings"] = settings if isinstance(settings, dict) else {}
    index["course"]["nav_tabs"] = [
        {"id": t.get("id"), "label": t.get("label"), "hidden": t.get("hidden", False)}
        for t in (nav_tabs if isinstance(nav_tabs, list) else [])
    ]
    print(f"  {len(index['course'].get('nav_tabs', []))} nav tabs")

    # -----------------------------------------------------------------------
    # Orphaned pages (published to course but not in any module)
    # -----------------------------------------------------------------------
    print("Pulling all pages to find orphans...")
    all_pages = _get(f"/courses/{course_id}/pages", params={"per_page": 50})
    linked_page_urls = {
        meta.get("page_url")
        for meta in index["files"].values()
        if meta.get("type") == "Page" and meta.get("page_url")
    }
    homepage_url = index.get("homepage", {}).get("page_url")
    orphans = [
        {
            "canvas_id": p.get("page_id") or p.get("url"),
            "title": p.get("title"),
            "page_url": p.get("url"),
            "published": p.get("published", False),
            "updated_at": p.get("updated_at"),
        }
        for p in (all_pages if isinstance(all_pages, list) else [])
        if p.get("url") not in linked_page_urls
        and p.get("url") != homepage_url
    ]
    index["orphaned_pages"] = orphans
    print(f"  {len(orphans)} orphaned pages (not linked in any module)")

    # -----------------------------------------------------------------------
    # Announcements
    # -----------------------------------------------------------------------
    print("Pulling announcements...")
    announcements = _get(f"/courses/{course_id}/discussion_topics", params={"only_announcements": True, "per_page": 50})
    index["announcements"] = [
        {
            "canvas_id": a.get("id"),
            "title": a.get("title"),
            "posted_at": a.get("posted_at"),
            "published": a.get("published", False),
            "message_preview": (a.get("message") or "")[:200],
        }
        for a in (announcements if isinstance(announcements, list) else [])
    ]
    print(f"  {len(index['announcements'])} announcements")

    # -----------------------------------------------------------------------
    # Gradebook columns (custom columns only — not assignment-based columns)
    # -----------------------------------------------------------------------
    print("Pulling gradebook custom columns...")
    gb_columns = _get(f"/courses/{course_id}/custom_gradebook_columns", params={"per_page": 50})
    index["gradebook_columns"] = [
        {
            "canvas_id": col.get("id"),
            "title": col.get("title"),
            "position": col.get("position"),
            "hidden": col.get("hidden", False),
            "teacher_notes": col.get("teacher_notes", False),
        }
        for col in (gb_columns if isinstance(gb_columns, list) else [])
    ]
    print(f"  {len(index['gradebook_columns'])} custom gradebook columns")

    # -----------------------------------------------------------------------
    # Groups / Group Sets
    # -----------------------------------------------------------------------
    print("Pulling group categories (group sets)...")
    group_categories = _get(f"/courses/{course_id}/group_categories", params={"per_page": 50})
    group_sets = []
    for cat in (group_categories if isinstance(group_categories, list) else []):
        cat_id = cat.get("id")
        groups = _get(f"/group_categories/{cat_id}/groups", params={"per_page": 50})
        group_sets.append({
            "canvas_id": cat_id,
            "name": cat.get("name"),
            "self_signup": cat.get("self_signup"),
            "group_limit": cat.get("group_limit"),
            "groups": [
                {
                    "canvas_id": g.get("id"),
                    "name": g.get("name"),
                    "members_count": g.get("members_count", 0),
                }
                for g in (groups if isinstance(groups, list) else [])
            ],
        })
    index["group_sets"] = group_sets
    print(f"  {len(group_sets)} group sets")

    # -----------------------------------------------------------------------
    # Calendar Events (office hours, TA labs, review sessions, etc.)
    # -----------------------------------------------------------------------
    print("Pulling calendar events...")
    cal_events = _get(f"/calendar_events", params={
        "context_codes[]": f"course_{course_id}",
        "per_page": 50,
        "all_events": True,
    })
    index["calendar_events"] = [
        {
            "canvas_id": e.get("id"),
            "title": e.get("title"),
            "start_at": e.get("start_at"),
            "end_at": e.get("end_at"),
            "location_name": e.get("location_name"),
            "description_preview": (e.get("description") or "")[:200],
            "workflow_state": e.get("workflow_state"),
        }
        for e in (cal_events if isinstance(cal_events, list) else [])
    ]
    print(f"  {len(index['calendar_events'])} calendar events")

    # -----------------------------------------------------------------------
    # Consolidate file-reference scan into index["linked_files"] (issue #16)
    # -----------------------------------------------------------------------
    for fid, sources in referenced_by.items():
        index["linked_files"][str(fid)] = {
            "canvas_file_id": fid,
            "referenced_by": sorted(set(sources)),
            # filename, size, folder, url, local_path are populated only when
            # the user explicitly runs --pull-files (which fetches metadata + downloads).
        }
    if referenced_by:
        print(f"  {len(referenced_by)} file reference(s) discovered across content")

    _save_index(index)
    total = len(index["files"])

    # -----------------------------------------------------------------------
    # Stale index entry pruning — remove index entries whose files don't exist
    # (happens when Canvas items are renamed and get new slugs/filenames)
    # -----------------------------------------------------------------------
    missing_from_disk = [fp for fp in list(index["files"].keys()) if not Path(fp).exists()]
    for fp in missing_from_disk:
        del index["files"][fp]
    if missing_from_disk:
        _vprint(f"  Pruned {len(missing_from_disk)} stale index entries (files renamed/removed)")

    # -----------------------------------------------------------------------
    # Stale file cleanup — delete any tracked-extension files not in new index
    # -----------------------------------------------------------------------
    tracked_paths = set(index["files"].keys())
    # Also protect homepage, syllabus, and _course.json — tracked separately, not in index["files"]
    if index.get("homepage"):
        tracked_paths.add(index["homepage"]["filepath"])
    elif not had_homepage and (COURSE_DIR / "homepage.html").exists():
        # Built in the course folder while Canvas has no home page: kept for the
        # update that makes it the front page (#912).
        tracked_paths.add(str(COURSE_DIR / "homepage.html"))
        print("  homepage.html kept: Canvas has no home page yet; an update makes it the "
              "front page.")
    if index.get("syllabus"):
        tracked_paths.add(index["syllabus"]["filepath"])
    tracked_paths.add(str(COURSE_DIR / "_course.json"))
    deleted = _cleanup_stale_files(COURSE_DIR, tracked_paths, meta_paths)
    _drop_old_module_files(folder_of, prior_slugs)  # a renamed module's, left behind
    _print_stray_questions(index)  # a quiz renamed or moved leaves its old one (#996)
    moved_md = _move_aside_stale_markdown(prior_md, _markdown_paths(index["files"]))
    unindexed_md = _unindexed_markdown(index)

    # -----------------------------------------------------------------------
    # Auto-log: record what changed vs prior index (undocumented Canvas edits)
    # -----------------------------------------------------------------------
    # Build full hash map of new state (files + homepage + syllabus)
    new_hashes = {fp: meta.get("hash") for fp, meta in index["files"].items()}
    if index.get("homepage"):
        new_hashes[index["homepage"]["filepath"]] = index["homepage"].get("hash")
    if index.get("syllabus"):
        new_hashes[index["syllabus"]["filepath"]] = index["syllabus"].get("hash")

    changed_from_canvas = [
        fp for fp, h in new_hashes.items()
        if fp in prior_hashes and prior_hashes[fp] != h
    ]
    new_files = [fp for fp in new_hashes if fp not in prior_hashes]
    log_entries = changed_from_canvas + new_files + deleted + moved_md

    if log_entries:
        summary = f"Full pull — {len(changed_from_canvas)} changed, {len(new_files)} new, {len(deleted)} deleted"
        _log_push(summary, "(automatic — canvas-side changes pulled, no manual summary)", log_entries, direction="pull")
        print(f"  Changes logged to {PUSH_LOG}")

    # 401, 403 and 404: a feature this course doesn't have or this role can't read, every time.
    refused = any(code not in (401, 403, 404) for code in _GET_REFUSED[refused_before:])
    _record_full_refresh(index, bool(kept or not_yet) or home_unread or refused)
    _save_index(index)
    print(f"\nPull complete. {total} files tracked in .canvas/index.json")
    print(f"  {len(index['modules'])} modules, {total} content files")
    if deleted:
        print(f"  {len(deleted)} stale file(s) removed")
    if moved_md:
        print(f"  {len(moved_md)} Markdown page(s) in {COURSE_SRC_DIR}/ moved aside to "
              f"{REMOVED_DIR}/: their items are no longer in Canvas")
    if unindexed_md:
        print(f"  {len(unindexed_md)} Markdown file(s) in {COURSE_SRC_DIR}/ have no item in "
              "Canvas and weren't written by a refresh, so they were left alone:")
        for fp in unindexed_md:
            print(f"    ?  {fp}")
    print(f"Course folder: {COURSE_DIR.resolve()}")


# ---------------------------------------------------------------------------
# Status: diff local vs index
# ---------------------------------------------------------------------------

# An item's record fields that hold a path in the course folder
_PATH_FIELDS = ("markdown_path", "questions_path", "settings_path", "filepath")


def _module_slugs(modules: list, prior_slugs: dict) -> dict:
    """{module id: its folder's name}, each its own (#961). Two titles that differ only in
    punctuation or capitals make the same name, so the second gets "-2". A module keeps the
    folder it had while the clash lasts."""
    base = {m["id"]: _slug(m.get("name") or "") or f"module-{m['id']}" for m in modules}
    wanted = list(base.values())
    out: dict = {}
    for mid, name in base.items():  # the folders already theirs
        was = prior_slugs.get(mid)
        if was and was not in out.values() and (was == name or (
                wanted.count(name) > 1 and was not in wanted
                and re.fullmatch(re.escape(name) + r"-\d+", was))):
            out[mid] = was
    for mid, name in base.items():
        n, slug = 1, name
        while mid not in out and (slug in out.values() or (n > 1 and slug in wanted)):
            n += 1
            slug = f"{name}-{n}"
        out.setdefault(mid, slug)
    return out


def _follow_renamed_modules(modules: list, prior_slugs: dict, slugs: dict) -> dict:
    """Move the folders of each module renamed since the last refresh (in Canvas, or
    by an update) to the name its new title gives, in the Canvas copy and the course
    text, before a refresh writes them. Otherwise its files were written to a new
    folder and the old one kept its _module.json, so the module showed twice to
    every tool that reads the folders. A module's folders move together or not at
    all. One whose old name another module now wants moves first, so a chain of
    renames (Week 2 to Week 3, Week 1 to Week 2) moves every folder. A module whose
    new name stays taken (a folder already there, or two modules swapping names) is
    left where it is. Returns {old: new} for each folder moved."""
    had = list(prior_slugs.values())  # a folder two modules shared before #961 isn't moved
    waiting = [(m, prior_slugs.get(m.get("id")), slugs[m["id"]]) for m in modules
               if prior_slugs.get(m.get("id")) not in (None, slugs[m["id"]])
               and had.count(prior_slugs[m["id"]]) == 1]
    moved: dict = {}
    progress = True
    while waiting and progress:
        progress = False
        for item in list(waiting):
            mod, was, new = item
            assert was is not None  # filtered above: prior slug is known
            pairs = [(root / was, root / new) for root in (COURSE_DIR, COURSE_SRC_DIR)
                     if (root / was).is_dir()]
            if any(dst.exists() for _src, dst in pairs):
                continue  # maybe free once another module moves out
            waiting.remove(item)
            progress = True
            done: list = []
            try:
                for src, dst in pairs:
                    src.rename(dst)
                    done.append((src, dst))
            except OSError as exc:  # a file in it held open, as Windows can
                for src, dst in reversed(done):
                    try:
                        dst.rename(src)
                    except OSError:
                        moved[str(src)] = str(dst)  # stayed moved: its records follow
                print(f'  The module "{mod.get("name")}" was renamed, but its folders '
                      f"couldn't be moved ({type(exc).__name__}), so they were left where "
                      f"they are. The refresh writes the module into {new}/ and removes "
                      f"its old _module.json.")
                continue
            for src, dst in done:
                moved[str(src)] = str(dst)
                print(f'  The module "{mod.get("name")}" was renamed: {src}/ is now {dst}/.')
    for mod, was, new in waiting:
        print(f'  The module "{mod.get("name")}" was renamed, but a folder named {new}/ is '
              f"still there (made by hand, or another module's), so {was}/ was left where "
              f"it is. The refresh writes the module into {new}/, and the module's old "
              f"_module.json in {was}/ is removed, or replaced if another module now has "
              "that folder.")
    return moved


def _moved_path(fp: str, moved: dict) -> str:
    """A path in the course folder after _follow_renamed_modules moved its folder."""
    for src, dst in moved.items():
        try:
            return str(Path(dst) / Path(fp).relative_to(src))
        except ValueError:
            continue
    return fp


def _drop_old_module_files(now: dict, prior_slugs: dict) -> None:
    """After a refresh, remove the _module.json of a module that's no longer in Canvas
    (#1031), or a renamed module's from the folder it was in, when that folder couldn't be
    moved: the refresh wrote the module's own in its new folder. An old folder left empty is
    removed too."""
    for mid, was in prior_slugs.items():
        if now.get(mid) == was or was in now.values():
            continue
        old = COURSE_DIR / was / "_module.json"
        try:
            if json.loads(old.read_text(encoding="utf-8")).get("canvas_id") != mid:
                continue
        except (OSError, ValueError, AttributeError):
            continue
        old.unlink()
        if not any(old.parent.iterdir()):
            old.parent.rmdir()


def _markdown_paths(files: dict) -> set:
    """The course_src/ Markdown pages recorded for the index's items."""
    return {m["markdown_path"] for m in files.values() if (m or {}).get("markdown_path")}


def _move_aside_stale_markdown(prior_md: set, new_md: set) -> list:
    """#672: move each Markdown page an earlier refresh wrote, whose item this refresh
    no longer has, into REMOVED_DIR (same relative path). Moved, not deleted: the
    instructor may have edited it. Returns the paths moved."""
    moved = []
    for fp in sorted(prior_md - new_md):
        src = Path(fp)
        if not src.is_file():
            continue
        dest = REMOVED_DIR / src
        dest.parent.mkdir(parents=True, exist_ok=True)
        src.replace(dest)
        moved.append(fp)
        print(f"  [moved aside] {fp} -> {dest} (no longer in Canvas)")
    return moved


def _unindexed_markdown(index: dict, src_dir: Optional[Path] = None) -> list:
    """#672: Markdown files in course_src/ with no item in the index (made by hand,
    or left by an older refresh). Listed, never touched."""
    src_dir = src_dir or COURSE_SRC_DIR
    if not src_dir.is_dir():
        return []
    known = {str(Path(p)) for p in _markdown_paths(index.get("files", {}))}
    return sorted(str(f) for f in src_dir.rglob("*.md") if str(f) not in known)


def _cleanup_stale_files(course_dir: Path, tracked_paths: set, meta_paths: set) -> list:
    """Delete Canvas-backed files under course_dir that Canvas no longer has.

    meta_paths are the METADATA_ONLY_TYPES sidecars (ExternalUrl / ExternalTool)
    this pull just wrote. They are deliberately kept OUT of index["files"] —
    those item types cannot be content-pushed (canvas_api_lessons_learned L8),
    and an entry in index["files"] would make cmd_push try. But that also meant
    this sweep saw them as untracked and deleted them in the same run that
    created them, so the mirror silently omitted every ExternalUrl/ExternalTool
    item. They are Canvas-backed, not stale: protect them here, and let a pull
    that stops writing one (because Canvas dropped it) legitimately sweep it.

    Any `_*.json` is a metadata sidecar, never a Canvas content mirror (which is
    always <slug>.json / <slug>.html), so the whole class is exempt: _module.json,
    _course.json, the pull's own _outcomes.json (written but not tracked → it
    self-deleted every run), and offline_import's _assignment_groups.json /
    _index.json (the ref->file join map imscc_record needs). A stale such file is
    simply overwritten or left by its writer, not swept.
    """
    deleted = []
    for ext in ("*.json", "*.html"):
        for f in course_dir.rglob(ext):
            if f.name.startswith("_") and f.name.endswith(".json"):
                continue  # metadata sidecar (see docstring) — never Canvas content
            if f.name.endswith(".questions.json"):
                continue  # local-only quiz push source — never Canvas-backed
            if f.relative_to(course_dir).parts[:1] == ("question_banks",):
                continue  # question_bank_find --save writes these; it keeps them current (#888)
            if f.name.endswith(".newquiz.json"):
                continue  # New Quiz sidecar — tracked separately, not in index["files"]
            rel = str(f)
            if rel in meta_paths:
                continue  # metadata-only sidecar written by THIS pull
            if rel not in tracked_paths:
                f.unlink()
                deleted.append(rel)
                print(f"  [deleted] {rel}")
    return deleted


_REBIND_HINTED = False


def _hint_rebind(error_text: str) -> None:
    """Name the fix when a push fails on an id from another course (#294).

    "The specified resource does not exist" is Canvas's answer to
    `PUT /courses/B/assignments/<A's id>`, and it reads like the assignment is gone
    rather than like the ids belong to a different course. Four courses spent real
    time on that. Printed ONCE per run — repeating it 52 times buries it."""
    global _REBIND_HINTED
    if _REBIND_HINTED or "does not exist" not in (error_text or "").lower():
        return
    _REBIND_HINTED = True
    print("    ↳ this usually means the local canvas_ids belong to a DIFFERENT "
          "course.")
    print(f"      If you are migrating into {CANVAS_COURSE_ID}, run:")
    print(f"          canvas_sync.py --rebind {CANVAS_COURSE_ID}          "
          f"# content already there")
    print(f"          canvas_sync.py --migrate-from <OLD_ID> --to {CANVAS_COURSE_ID} "
          f"--apply   # empty course")


def _fetch_course_inventory(course_id: str) -> list[dict]:
    """Everything in `course_id` that local sync state can point at (#294).

    Normalized to the shape `_course_rebind` expects: type/title/canvas_id, plus
    page_url for Pages. New Quizzes surface through the assignments endpoint with a
    quiz_lti flag — they're included so a rebind can re-point them even though
    canvas_sync can't EDIT them (they're Canvas-UI-only).

    Quizzes also carry `assignment_id` — the linked assignment behind a classic quiz,
    which is the endpoint its dates are pushed to (#300)."""
    out: list[dict] = []
    for a in _get(f"/courses/{course_id}/assignments", {"per_page": 100}) or []:
        out.append({"type": "Assignment", "title": a.get("name"),
                    "canvas_id": a.get("id")})
    for q in _get(f"/courses/{course_id}/quizzes", {"per_page": 100}) or []:
        out.append({"type": "Quiz", "title": q.get("title"), "canvas_id": q.get("id"),
                    "assignment_id": q.get("assignment_id")})
    for p in _get(f"/courses/{course_id}/pages", {"per_page": 100}) or []:
        out.append({"type": "Page", "title": p.get("title"),
                    "page_url": p.get("url"), "canvas_id": p.get("page_id")})
    for d in _get(f"/courses/{course_id}/discussion_topics", {"per_page": 100}) or []:
        out.append({"type": "Discussion", "title": d.get("title"),
                    "canvas_id": d.get("id")})
    return out


def _rewrite_frontmatter_ids(index: dict, plan: dict, quiet: bool = False) -> int:
    """Update the `canvas_id:` line in each rebound markdown file.

    The id lives in TWO places — the index and the frontmatter — and leaving the
    frontmatter stale would make the next pull/build disagree with the index."""
    n = 0
    for path, (_old, new, _how) in plan["matched"].items():
        md = (index["files"].get(path) or {}).get("markdown_path")
        if not md:
            continue
        p = Path(md)
        if not p.is_file():
            continue
        text = p.read_text(encoding="utf-8")
        new_text, subs = re.subn(r"(?m)^canvas_id:\s*\d+\s*$", f"canvas_id: {new}", text)
        if subs:
            p.write_text(new_text, encoding="utf-8")
            n += 1
    if not quiet and n:
        print(f"  updated canvas_id in {n} markdown file(s)")
    return n


def _rewrite_quiz_assignment_ids(index: dict, plan: dict, target: dict,
                                 quiet: bool = False) -> int:
    """Re-point the SECOND id a classic quiz carries — its linked assignment (#300).

    A classic quiz is two objects in Canvas: the quiz, and an assignment kept behind
    it. `_push_quiz` sends metadata to the quiz endpoint but DATES to the assignment
    endpoint, and that `assignment_id` lives in the quiz's own JSON file rather than
    in the index — so `apply_rebind()`, which only rewrites index entries, cannot
    reach it. Left alone the quiz rebinds cleanly and then every date PUT 404s
    against the old course, which reads like the assignment was deleted.

    A target quiz with no linked assignment (ungraded surveys, practice quizzes) has
    the stale key REMOVED rather than kept: `_push_quiz` skips the date PUT when it's
    absent, and a stale id that looks valid is worse than none at all."""
    n = 0
    for path, (_old, new, _how) in plan["matched"].items():
        if (index["files"].get(path) or {}).get("type") != "Quiz":
            continue
        p = Path(path)
        if not p.is_file():
            continue
        data = json.loads(p.read_text(encoding="utf-8"))
        new_aid = (target.get("assignment_by_id") or {}).get(new)
        if new_aid:
            if data.get("assignment_id") == new_aid:
                continue
            data["assignment_id"] = new_aid
        elif "assignment_id" in data:
            data.pop("assignment_id")
        else:
            continue
        p.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")
        n += 1
    if not quiet and n:
        print(f"  updated assignment_id in {n} quiz file(s)")
    return n


def cmd_rebind(new_course_id: str, apply: bool = False) -> int:
    """Re-point local sync state at a different Canvas course (#294).

    Requires the content to ALREADY EXIST in the target — this matches and remaps, it
    does not create. For an empty target, run `--migrate-from` instead, which has
    Canvas copy the content first."""
    index = _load_index()
    files = index.get("files") or {}
    if not files:
        print("No .canvas/index.json — run --pull against the source course first.")
        return 2
    old_course = index.get("course_id", "?")
    print(f"Rebind: course {old_course} → {new_course_id}"
          f"  ({'APPLYING' if apply else 'DRY RUN — pass --apply to write'})")

    inventory = _fetch_course_inventory(new_course_id)
    if not inventory:
        print(f"  Target course {new_course_id} returned NO content.")
        print("  If it's a new empty course, use:  --migrate-from "
              f"{old_course} --to {new_course_id}")
        return 2
    print(f"  target course holds {len(inventory)} item(s)")

    target = index_target(inventory)
    plan = plan_rebind(files, target)
    print(summarize(plan))
    for bucket, label in (("ambiguous", "AMBIGUOUS"), ("unmatched", "unmatched")):
        for p in plan[bucket][:10]:
            print(f"    {label}: {p}")
        if len(plan[bucket]) > 10:
            print(f"    … and {len(plan[bucket]) - 10} more")

    if not apply:
        print("\nRe-run with --apply to write the new ids.")
        return 0
    if not plan["matched"]:
        print("\nNothing matched — refusing to rewrite the index.")
        return 2
    _save_index(apply_rebind(index, plan, new_course_id))
    _rewrite_frontmatter_ids(index, plan)
    _rewrite_quiz_assignment_ids(index, plan, target)
    print(f"\n✓ rebound {len(plan['matched'])} item(s) to course {new_course_id}.")
    if plan["unmatched"] or plan["ambiguous"]:
        print("  Items listed above were NOT rebound and will still fail when updating Canvas.")
    return 0


# What a target course holds that a content migration would duplicate (#456).
# Assignment groups aren't counted: every new course has a default one, and a copy
# into a course with only groups is harmless.
_TARGET_KINDS = (("modules", "module(s)"), ("assignments", "assignment(s)"),
                 ("pages", "page(s)"), ("quizzes", "quiz(zes)"),
                 ("discussion_topics", "discussion(s)"), ("files", "file(s)"))


def _read_all(url: str) -> tuple[list, str]:
    """(every item, "") from a Canvas list, or ([], why) when it couldn't be read.
    _get returns [] on an error; this checks each answer, so a failed read is never
    taken for an empty list."""
    items: list = []
    params: Optional[dict] = {"per_page": 100}
    seen: set = set()
    page_url: Optional[str] = url
    while page_url and page_url not in seen:
        seen.add(page_url)
        try:
            resp = _http("GET", page_url, headers=_headers(), params=params, timeout=20)
            if resp.status_code >= 400:
                return [], f"HTTP {resp.status_code}"
            items += resp.json() or []
        except _cr.requests.RequestException as exc:
            return [], f"Canvas didn't answer ({type(exc).__name__})"
        page_url, params = resp.links.get("next", {}).get("url"), None
    return items, ""


def _target_contents(course_id: str) -> tuple[dict, str]:
    """({kind: count}, "") for the target course, or ({}, why) when it couldn't be read."""
    counts: dict = {}
    for kind, _ in _TARGET_KINDS:
        items, why = _read_all(f"{CANVAS_BASE_URL}/api/v1/courses/{course_id}/{kind}")
        if why:
            return {}, f"{kind}: {why}"
        counts[kind] = len(items)
    return counts, ""


def _copy_history(course_id: str) -> tuple[set, bool, str]:
    """(source ids of completed course copies into this course, whether a copy into it
    is still queued or running, "") or (set(), False, why)."""
    items, why = _read_all(f"{CANVAS_BASE_URL}/api/v1/courses/{course_id}/content_migrations")
    if why:
        return set(), False, f"import history: {why}"
    copies = [m for m in items if m.get("migration_type") == "course_copy_importer"]
    done = {str((m.get("settings") or {}).get("source_course_id"))
            for m in copies if m.get("workflow_state") == "completed"}
    running = any(m.get("workflow_state") not in ("completed", "failed") for m in copies)
    return done, running, ""


def _describe(counts: dict) -> str:
    return ", ".join(f"{counts[k]} {label}" for k, label in _TARGET_KINDS if counts.get(k))


def cmd_migrate_from(source_course_id: str, new_course_id: str,
                     apply: bool = False, timeout_s: int = 900) -> int:
    """Copy a course via Canvas, then rebind local state to the copy (#294).

    Canvas's own content migration does the creating. That is deliberate: New Quizzes
    cannot be created through the classic API at all, and a hand-rolled create path
    would also drop rubrics, question banks and file attachments. Both field
    workarounds — `create_content_migration()` and .imscc export/import — are this
    same mechanism, done by hand."""
    # Into a course with its own content, the copy duplicates anything with the same
    # title (checked on a local Canvas). Copying the same course again into its own
    # copy doesn't: Canvas updates what it copied before. So the target must be empty,
    # or hold an earlier copy of this same course (#456).
    counts, why = _target_contents(new_course_id)
    blocked, recopy = "", False
    sources, running, hwhy = _copy_history(new_course_id)
    if why or hwhy:
        blocked = f"couldn't check course {new_course_id} ({why or hwhy})"
    elif running:
        # A queued copy has brought nothing in yet, so the course can look empty:
        # starting another alongside it would copy everything twice.
        blocked = (f"a copy into course {new_course_id} is still queued or running; wait for "
                   f"it to finish (Settings → Import Course Content shows it)")
    elif any(counts.values()):
        if str(source_course_id) in sources:
            recopy = True
        else:
            blocked = f"course {new_course_id} isn't empty: it has {_describe(counts)}"
    if blocked:
        print(f"{'REFUSED' if apply else 'DRY RUN — would refuse'}: {blocked}. Nothing was copied.")
        if not running:
            print("  A course copy into a course with its own content makes a second copy of "
                  "anything with the same title. Copy into an empty course instead.")
            print("  (If new courses in this account come with template content, every one "
                  "will be refused: ask your Canvas admin for a blank course.)")
        return 2 if apply else 0
    if recopy:
        print(f"Course {new_course_id} already holds a copy of course {source_course_id} "
              f"({_describe(counts)}). Copying it again updates what Canvas copied before "
              f"rather than duplicating it, and that REPLACES any edits made to those items in "
              f"{new_course_id}; items deleted there may come back. Items made in "
              f"{new_course_id} by hand aren't touched, but any with the same title as one in "
              f"{source_course_id} will appear twice.")

    if not apply:
        print(f"DRY RUN — would copy course {source_course_id} → {new_course_id} "
              f"via Canvas content migration, then rebind local state to it.")
        if not recopy:
            print(f"  Course {new_course_id} is empty, so the copy can't duplicate anything.")
        print("  Canvas creates the content (including New Quizzes); the rebind "
              "re-points local ids at it.")
        print("  Re-run with --apply to start the copy.")
        return 0

    print(f"Starting Canvas content migration {source_course_id} → {new_course_id} …")
    res = _post(f"/courses/{new_course_id}/content_migrations", {
        "migration_type": "course_copy_importer",
        "settings": {"source_course_id": str(source_course_id)},
    })
    mig_id = (res or {}).get("id")
    if not mig_id:
        if (res or {}).get("unsure"):
            # The costliest duplicate: a second whole-course copy (#445).
            print("  Unsure: the connection dropped while starting the copy. Canvas may "
                  "have started it. Check the target course's import history (Settings "
                  "→ Import Course Content) before running it again.")
            _report_unsure()
            return 2
        print(f"  ERROR: could not start migration: {str(res)[:300]}")
        return 2

    waited = 0
    while waited < timeout_s:
        time.sleep(5)
        waited += 5
        st_raw = _get(f"/courses/{new_course_id}/content_migrations/{mig_id}")
        st = st_raw if isinstance(st_raw, dict) else {}  # single object; [] on error
        state = st.get("workflow_state", "?")
        if state in ("completed", "failed"):
            print(f"  migration {state} after {waited}s")
            if state == "failed":
                print(f"  {str(st.get('migration_issues_url') or st)[:200]}")
                return 2
            break
        print(f"  … {state} ({waited}s)")
    else:
        print(f"  TIMED OUT after {timeout_s}s. The copy may still finish — re-run "
              f"`--rebind {new_course_id}` once Canvas reports it complete.")
        return 2

    print("\nCopy complete. Rebinding local state to the new course …")
    return cmd_rebind(new_course_id, apply=True)


# #956: requirement types. Canvas keeps the first three on any item, and the rest
# only on graded work: on anything else it answers 200, drops them, and clears the
# requirement the item had (L62).
_REQ_ANY = ("must_view", "must_mark_done", "must_contribute")
_REQ_GRADED = ("must_submit", "min_score", "min_percentage")


def _canvas_module(mid) -> tuple[Optional[dict], int]:
    """A module with all its items (and whether each is graded), read from Canvas now:
    (module, 0), or (None, the HTTP status, or -1 when Canvas didn't answer)."""
    global _LAST_GET_STATUS
    _LAST_GET_STATUS = 0
    try:
        mod = _get(f"/courses/{CANVAS_COURSE_ID}/modules/{mid}")
        if not isinstance(mod, dict) or _LAST_GET_STATUS:
            return None, _LAST_GET_STATUS or -1
        items = _get(f"/courses/{CANVAS_COURSE_ID}/modules/{mid}/items",
                     params={"per_page": 100, "include[]": "content_details"})
    except _cr.requests.RequestException:
        return None, -1
    if _LAST_GET_STATUS or not isinstance(items, list):
        return None, _LAST_GET_STATUS or -1
    mod["items"] = items
    return mod, 0


def _canvas_module_settings(mod: dict, titles: dict) -> dict:
    """What Canvas has for a module's settings, in _module.json's terms (#956)."""
    return module_settings({
        "prerequisites": [titles.get(i, f"module-{i}") for i in mod.get("prerequisite_module_ids") or []],
        "requirement_mode": mod.get("requirement_type") or "all",
        "require_sequential_progress": bool(mod.get("require_sequential_progress")),
        "items": [{"module_item_id": i.get("id"),
                   "completion_requirement": i.get("completion_requirement")}
                  for i in mod.get("items") or []],
    })


def _requirement_words(req) -> str:
    """A requirement as the instructor wrote it, in plain words."""
    if isinstance(req, dict):
        kind = req.get("type")
        score = req.get("min_score", req.get("min_percentage"))
        return f"{kind} {score:g}" if isinstance(score, float) else str(kind)
    return str(req)


def _module_settings_problems(local: dict, now: dict, mod: dict, modules: list,
                              local_titles: dict) -> tuple[list, list]:
    """Why a module's settings can't be sent as written, checked before anything is
    sent (#956), and the prerequisite module ids. Only what the file changes is
    checked: a prerequisite or requirement Canvas already has never blocks another
    change."""
    problems: list = []
    ids: list = []
    if local["requirement_mode"] != now["requirement_mode"] and \
            local["requirement_mode"] not in ("all", "one"):
        problems.append(f'requirement_mode is "{local["requirement_mode"]}"; use "all" '
                        '(complete all) or "one" (complete one).')
    if not isinstance(local["require_sequential_progress"], bool):
        problems.append("require_sequential_progress must be true or false.")
    if not isinstance(local["prerequisites"], list):
        problems.append("prerequisites must be a list of module titles.")
    elif local["prerequisites"] != now["prerequisites"]:
        here = mod.get("position") or 0
        for t in local["prerequisites"]:
            same = [m for m in modules if m.get("name") == t]
            if len(same) != 1:
                problems.append(f'prerequisite "{t}" matches {"no" if not same else len(same)} '
                                f'module{"" if len(same) == 1 else "s"} in Canvas; give one '
                                "module's exact title.")
            elif same[0].get("id") == mod.get("id") or (same[0].get("position") or 0) >= here:
                problems.append(f'prerequisite "{t}" isn\'t an earlier module. Canvas keeps '
                                "only earlier modules as prerequisites.")
            else:
                ids.append(same[0]["id"])
    items = {str(i.get("id")): i for i in mod.get("items") or []}
    for iid, req in local["requirements"].items():
        if req == now["requirements"].get(iid):
            continue
        item = items.get(iid)
        name = (item or {}).get("title") or local_titles.get(iid) or f"item {iid}"
        if item is None:
            problems.append(f'"{name}" isn\'t in this module in Canvas any more; refresh '
                            "from Canvas first.")
            continue
        if req is None:
            continue
        kind = req.get("type") if isinstance(req, dict) else None
        graded = "points_possible" in (item.get("content_details") or {})
        if kind not in _REQ_ANY + _REQ_GRADED:
            problems.append(f'"{name}": "{_requirement_words(req)}" isn\'t a requirement Canvas '
                            "has; use must_view, must_mark_done, must_contribute, "
                            "must_submit, min_score or min_percentage, or null for none.")
        elif item.get("type") == "SubHeader":
            problems.append(f'"{name}" is a text header, which can\'t have a requirement.')
        elif kind in _REQ_GRADED and not graded:
            problems.append(f'"{name}" isn\'t graded, so it can\'t have {kind}; use '
                            "must_view, must_mark_done or must_contribute.")
        elif kind in ("min_score", "min_percentage"):
            v = req.get(kind)
            if not isinstance(v, float) or v < 0 or (kind == "min_percentage" and v > 100):
                problems.append(f'"{name}": {kind} needs a number'
                                f'{" from 0 to 100" if kind == "min_percentage" else ""}.')
    return problems, ids


def _module_titles(ctx: dict) -> Optional[dict]:
    """The course's modules by id, read once a run; None when Canvas can't be read."""
    if "modules" not in ctx:
        try:
            got = _get(f"/courses/{CANVAS_COURSE_ID}/modules", params={"per_page": 100})
        except _cr.requests.RequestException:
            got = None
        ctx["modules"] = got if isinstance(got, list) and got else None
    return None if ctx["modules"] is None else {m.get("id"): m.get("name") for m in ctx["modules"]}


def _push_module_settings(entry: dict, overwrite: list, used: set, run: dict,
                          ctx: dict) -> bool:
    """Send one module's changed settings from its _module.json, then read them back
    (#956). True when Canvas has them all. `ctx` keeps the course's module list for
    the run. A module changed in Canvas since the last refresh is left alone unless
    --overwrite names its file."""
    path = module_file(entry)
    label = str(path)
    print(f"  [Module settings] {label}")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        local = module_settings(raw)
    except (OSError, ValueError):
        print("    Not tried: the file can't be read as JSON.")
        run.setdefault("invalid", []).append(label)
        return False
    local_titles = {str(i.get("module_item_id")): i.get("title", "")
                    for i in raw.get("items") or [] if isinstance(i, dict)}
    # A prerequisite may name a module by the new title this update gives it after
    # the settings; until then Canvas knows that module by its title now.
    aliases = ctx.get("renames") or {}
    if aliases and isinstance(local["prerequisites"], list):
        local["prerequisites"] = sorted(aliases.get(t, t) for t in local["prerequisites"])
    titles = _module_titles(ctx)
    mod, status = _canvas_module(entry.get("canvas_id"))
    if titles is None or mod is None:
        if status == 404:
            print("    Not tried: Canvas says this module doesn't exist in this course any "
                  "more. Refresh from Canvas.")
        else:
            print("    Not tried: Canvas couldn't be checked. Safe to run again.")
        run["not_checked"].append(label)
        return False
    now = _canvas_module_settings(mod, titles)
    if not settings_differ(local, now):  # Canvas already has them (made there, or an earlier send)
        entry["settings"] = now
        print("    Canvas already has these settings.")
        _FOR_PLAN["already"] = True
        return True
    forced = False
    for o in overwrite:
        if Path(o).as_posix() == path.as_posix():
            used.add(o)
            forced = True
    if now != entry.get("settings"):
        if not forced:
            print("    Not tried: this module's settings were changed in Canvas since your "
                  f"last refresh. Refresh them from Canvas (--pull {label}) and make your "
                  f"change again, or run the update again with --overwrite {label} to "
                  "replace Canvas's settings.")
            run["changed"].append(label)
            return False
        print("    Sending anyway, replacing Canvas's settings, as asked (--overwrite).")
    problems, prereq_ids = _module_settings_problems(local, now, mod, ctx["modules"], local_titles)
    if problems:
        for why in problems:
            print(f"    Not tried: {why}")
        run.setdefault("invalid", []).append(label)
        return False

    form_headers = {"Authorization": f"Bearer {CANVAS_API_TOKEN}"}
    base = f"{CANVAS_BASE_URL}/api/v1/courses/{CANVAS_COURSE_ID}/modules/{entry.get('canvas_id')}"
    sends: list = []
    data: list = []
    if local["prerequisites"] != now["prerequisites"]:  # form-encoded (L1)
        data += ([("module[prerequisite_module_ids][]", i) for i in prereq_ids]
                 or [("module[prerequisite_module_ids]", "")])
    if local["require_sequential_progress"] != now["require_sequential_progress"]:
        data.append(("module[require_sequential_progress]",
                     "true" if local["require_sequential_progress"] else "false"))
    if local["requirement_mode"] != now["requirement_mode"]:
        data.append(("module[requirement_count]", "1" if local["requirement_mode"] == "one" else ""))
    if data:
        sends.append((base, data))
    for iid, want in local["requirements"].items():
        if want == now["requirements"].get(iid):
            continue
        if want is None:
            item_data = [("module_item[completion_requirement]", "")]  # the whole object (L16)
        else:
            item_data = [("module_item[completion_requirement][type]", want["type"])]
            for k in ("min_score", "min_percentage"):
                if k in want:
                    item_data.append((f"module_item[completion_requirement][{k}]", want[k]))
        sends.append((f"{base}/items/{iid}", item_data))
    for url, form in sends:
        try:
            resp = _http("PUT", url, headers=form_headers, data=form, timeout=20)
            if resp.status_code >= 400:
                print(f"    Canvas refused part of it: {resp.text[:200]}")
        except _cr.requests.RequestException as exc:
            print(f"    Canvas didn't answer part of it ({type(exc).__name__}).")

    # Canvas answers 200 and drops what it won't keep, so read it back (#956, L62).
    after, _ = _canvas_module(entry.get("canvas_id"))
    if after is None:
        print("    Unsure: sent, but Canvas couldn't be read back to confirm it. Check the "
              "module in Canvas before sending it again.")
        run["unsure"].append(label)
        return False
    got = _canvas_module_settings(after, titles)
    entry["settings"] = got  # what Canvas has now
    names = {str(i.get("id")): i.get("title", "") for i in after.get("items") or []}
    missed = []
    if got["prerequisites"] != local["prerequisites"]:
        missed.append("the prerequisites")
    if got["require_sequential_progress"] != local["require_sequential_progress"]:
        missed.append("the sequential order")
    if got["requirement_mode"] != local["requirement_mode"]:
        missed.append('"complete all" or "complete one": in most courses only the module\'s '
                      "settings in Canvas can change this, so change it there")
    for iid, want in local["requirements"].items():
        if got["requirements"].get(iid) != want:
            lost = (" (and it removed the requirement the item had)"
                    if got["requirements"].get(iid) is None and now["requirements"].get(iid)
                    else "")
            missed.append(f'the requirement on "{names.get(iid, iid)}"{lost}')
    if not missed:
        print("    OK")
        return True
    for m in missed:
        print(f"    Not done: Canvas didn't keep {m}.")
    run["failed"].append(label)
    return False


def _module_title_problems(title, mod: dict, modules: list) -> list:
    """Why a module's new title can't be sent, checked before anything is sent. The
    course folder tells modules apart by title (a prerequisite names one) and names
    each module's folder from it."""
    if not isinstance(title, str) or not title.strip():
        return ['"title" must be the module\'s new name, in quotes, not blank.']
    if not _slug(title):
        return [f'"{title}" needs a letter or a number, for its folder\'s name.']
    for m in modules:
        if m.get("id") == mod.get("id"):
            continue
        if m.get("name") == title:
            return [f'another module is already called "{title}". The course folder tells '
                    "modules apart by title, so give this one a title no other module has."]
        if _slug(m.get("name") or "") == _slug(title):
            return [f'"{title}" differs from "{m.get("name")}" only in punctuation or '
                    "capitals, so an update of the Blueprint couldn't tell them apart. "
                    "Give it a title that differs by more."]
    return []


def _push_module_title(entry: dict, overwrite: list, used: set, run: dict,
                       ctx: dict) -> bool:
    """Send a module's new title from its _module.json, then read it back. True when
    Canvas shows it. A module renamed in Canvas since the last refresh is left alone
    unless --overwrite names its file. Sent after every module's settings, since a
    prerequisite names a module by the title Canvas has until then."""
    path = module_file(entry)
    label = str(path)
    was = entry.get("title")
    try:
        want = module_title(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError, AttributeError):
        print(f"  [Module title] {label}")
        print("    Not tried: the file can't be read as JSON.")
        run.setdefault("invalid", []).append(label)
        return False
    print(f'  [Module title] {label}: "{was}" to "{want}"')
    titles = _module_titles(ctx)
    mod, status = _canvas_module(entry.get("canvas_id"))
    if titles is None or mod is None:
        if status == 404:
            print("    Not tried: Canvas says this module doesn't exist in this course any "
                  "more. Refresh from Canvas.")
        else:
            print("    Not tried: Canvas couldn't be checked. Safe to run again.")
        run["not_checked"].append(label)
        return False
    now = mod.get("name")
    if now == want:  # made in Canvas too, or an earlier send
        entry["title"] = now
        print("    Canvas already has this title.")
        _FOR_PLAN["already"] = True
        return True
    forced = False
    for o in overwrite:
        if Path(o).as_posix() == path.as_posix():
            used.add(o)
            forced = True
    if now != was:
        if not forced:
            print(f'    Not tried: this module was renamed in Canvas since your last refresh '
                  f'(to "{now}"). Refresh it from Canvas (--pull {label}) and make your '
                  f"change again, or run the update again with --overwrite {label} to "
                  "replace Canvas's title.")
            run["changed"].append(label)
            return False
        print("    Sending anyway, replacing Canvas's title, as asked (--overwrite).")
    problems = _module_title_problems(want, mod, ctx["modules"])
    if problems:
        for why in problems:
            print(f"    Not tried: {why}")
        run.setdefault("invalid", []).append(label)
        return False
    url = f"{CANVAS_BASE_URL}/api/v1/courses/{CANVAS_COURSE_ID}/modules/{entry.get('canvas_id')}"
    try:  # form-encoded: Canvas silently ignores JSON for nested module[...] fields (L1)
        resp = _http("PUT", url, headers={"Authorization": f"Bearer {CANVAS_API_TOKEN}"},
                     data=[("module[name]", want)], timeout=20)
        if resp.status_code >= 400:
            print(f"    Canvas refused it: {resp.text[:200]}")
    except _cr.requests.RequestException as exc:
        print(f"    Canvas didn't answer ({type(exc).__name__}).")
    after, _ = _canvas_module(entry.get("canvas_id"))
    if after is None:
        print("    Unsure: sent, but Canvas couldn't be read back to confirm it. Check the "
              "module in Canvas before sending it again.")
        run["unsure"].append(label)
        return False
    entry["title"] = after.get("name")  # what Canvas has now
    if after.get("name") != want:
        print(f'    Not done: Canvas still shows the module as "{after.get("name")}".')
        run["failed"].append(label)
        return False
    for m in ctx["modules"]:
        if m.get("id") == entry.get("canvas_id"):
            m["name"] = want
    _follow_prerequisite_rename(ctx.get("entries") or [], was or "", want)
    print(f'    Done: Canvas shows the module as "{want}".')
    return True


def _rename_order(entries: list, wants: dict) -> list:
    """The order to send new titles in: a module whose title now is another's new
    one goes first, so a chain (Week 2 to Week 3, Week 1 to Week 2) never meets a
    title still in use. Modules swapping titles keep their order; the second is then
    refused as another module's title."""
    order: list = []
    left = list(entries)
    while left:
        free = [e for e in left if not any(
            o is not e and wants[id(e)] == o.get("title") for o in left)]
        if not free:
            return order + left
        order += free
        left = [e for e in left if e not in free]
    return order


def _follow_prerequisite_rename(entries: list, old: str, new: str) -> None:
    """After a module is renamed, the record of each module whose prerequisites in
    Canvas name it by its old title, and whose _module.json already names it by the
    new one, takes the new title, as Canvas shows it now. A file still naming the old
    title is left as it is, and the next refresh brings both up to date."""
    for e in entries:
        rec = e.get("settings") if isinstance(e, dict) else None
        if not isinstance(rec, dict) or old not in (rec.get("prerequisites") or []):
            continue
        try:
            d = json.loads(module_file(e).read_text(encoding="utf-8"))
        except (OSError, ValueError, KeyError):
            continue
        listed = d.get("prerequisites") if isinstance(d, dict) else None
        if isinstance(listed, list) and new in listed and old not in listed:
            rec["prerequisites"] = sorted(new if t == old else t for t in rec["prerequisites"])


def _pull_module_settings(entry: dict) -> bool:
    """--pull <module>/_module.json: put Canvas's settings for this module in its file
    (#956), keeping the rest of the file, so "refresh it from Canvas" works for module
    settings as for any item. True when done."""
    path = module_file(entry)
    titles = _module_titles({})
    mod, _ = _canvas_module(entry.get("canvas_id"))
    if titles is None or mod is None:
        print("  Canvas couldn't be read; the file is unchanged.")
        return False
    now = _canvas_module_settings(mod, titles)
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d["title"] = entry["title"] = mod.get("name")
    d["prerequisites"] = [titles.get(i, f"module-{i}") for i in mod.get("prerequisite_module_ids") or []]
    d["requirement_mode"] = now["requirement_mode"]
    d["require_sequential_progress"] = now["require_sequential_progress"]
    reqs = now["requirements"]
    for it in d.get("items") or []:
        if isinstance(it, dict) and str(it.get("module_item_id")) in reqs:
            it["completion_requirement"] = reqs[str(it.get("module_item_id"))]
    path.write_text(json.dumps(d, indent=2), encoding="utf-8")
    entry["settings"] = now
    print("  Module settings refreshed from Canvas.")
    return True


def _push_summary(pushed_course_level: list) -> str:
    """The line cmd_push prints when no index["files"] entry needed pushing.

    "Nothing to push" was printed unconditionally, so a run that DID push the
    syllabus still ended with "Nothing to push — all files match Canvas." — the
    operator had to trust the [Syllabus] OK line over the summary contradicting
    it. Same root cause as the cmd_status gap: the summary only knew about
    index["files"], and the course-level files live outside it.
    """
    if pushed_course_level:
        return f"Updated {len(pushed_course_level)} course-level file(s) in Canvas: " + ", ".join(
            pushed_course_level
        )
    return "Nothing to update — all files match Canvas."


def _item_action(meta: dict) -> str:
    words = {"NewQuiz": "new quiz"}.get(meta.get("type") or "", str(meta.get("type") or "item").lower())
    return f"{'publish' if meta.get('publish') else 'update'} {words}"


def _special_id(label: str, fp: str) -> str:
    """--json: a module's title is a change of its own, in the same file as its settings."""
    return f"{fp} (title)" if label == "Module title" else fp


def _course_sends(path: Path, index: dict) -> bool:
    """--json: whether an update sends anything of a changed _course.json."""
    return bool(_course_fields_sent(json.loads(path.read_text(encoding="utf-8")),
                                    _course_pushable_hash(path) != index.get("course_hash"),
                                    scheme_changed(path, index)))


def cmd_status() -> None:
    """Show which local files differ from what was last synced to Canvas."""
    index = _load_index()
    _out.notice("canvas_not_read")
    files = index.get("files", {})

    pending = pending_changes(index)
    if not files and not pending["special"] and not (
            index.get("homepage") or index.get("syllabus")):
        _out.notice("not_refreshed")
        _out.preview_ready()
        print("No tracked files. Run --init first.")
        return
    changed, missing, special = pending["changed"], pending["missing"], pending["special"]
    unindexed_md = _unindexed_markdown(index)
    for label, fp in special:
        _out.change(_special_id(label, fp), "create question bank" if label == "New question bank"
                    else f"update {label.lower()}",
                    reason="nothing_to_send" if label == "Course" and not _course_sends(Path(fp), index) else None)
    for fp, meta in changed:
        _out.change(fp, _item_action(meta), reason="only_in_canvas" if meta.get("type") in METADATA_ONLY_TYPES
                    else None)
    for fp in missing:
        _out.change(fp, _item_action(files[fp]), reason="file_missing")
    for fp in unindexed_md:
        _out.change(fp, "update page", reason="no_item_in_canvas")
    for fp, _home in _stray_questions(index):
        _out.change(str(fp), "update quiz questions", reason="kept_in_another_file")
    _out.preview_ready()
    _print_stray_questions(index)
    _newquizzes_not_recorded_note(index)

    if not changed and not missing and not special:
        if unindexed_md:
            _print_unindexed_markdown(unindexed_md)
        print("Everything up to date. Nothing to update in Canvas.")
        return

    if special:
        print(f"Modified ({len(special)} course-level):")
        for label, fp in special:
            print(f"  M  {fp}  [{label}]")
            if label == "Quiz questions":
                for line in _questions_file_groups(Path(fp), index):
                    print(f"       {line}")
            if label == "New question bank":
                print(f"       {_qb.describe(Path(fp).read_text(encoding='utf-8', errors='replace'))}")

    if changed:
        print(f"Modified ({len(changed)} files):")
        for fp, meta in changed:
            print(f"  M  {fp}  [{meta['type']}]")

    if missing:
        print(f"\nMissing locally ({len(missing)} files):")
        for fp in missing:
            print(f"  ?  {fp}")

    if unindexed_md:
        _print_unindexed_markdown(unindexed_md)

    print(f"\nRun --update to sync changes to Canvas.")


def _newquizzes_not_recorded_note(index: dict, target: str | None = None) -> int:
    n = len([fp for fp in newquizzes_not_recorded(index) if not target or _names(fp, target)])
    if n:
        _out.notice("newquiz_edits_unknown")
        print(f"{n} New Quiz(zes) were last refreshed by an older version, so an edit to their questions or "
              "settings here can't be noticed, and changing anything else in one sends those too. Refresh the "
              "course first: that records what Canvas gives, and keeps a copy of any file that differs.")
    return n


def _keep_unrecorded_newquiz(meta: dict, side: Path, new: str) -> None:
    """Before a refresh replaces a New Quiz's content file that has no record to compare
    with: it may hold an edit nobody can see, so a file that differs is kept (#1119)."""
    if meta.get("sidecar_hash") or not meta.get("settings_path") or not side.is_file():
        return
    with contextlib.suppress(ValueError):
        if json.loads(side.read_text(encoding="utf-8", errors="replace")) == json.loads(new):
            return
    kept = REMOVED_DIR / side
    kept.parent.mkdir(parents=True, exist_ok=True)
    side.replace(kept)
    print(f"  Its earlier questions and settings differ from Canvas's; they're kept at {kept}")


def _questions_file_groups(path: Path, index: dict) -> list:
    """What a changed questions file does to its quiz's groups, and the questions it
    removes, in plain words (#1115)."""
    try:
        local = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    was = next((m.get("questions_outline") for m in index.get("files", {}).values()
                if isinstance(m, dict) and m.get("questions_path") == str(path)), None)
    return _qq.group_lines(local, was, _qb.held(COURSE_DIR, index)) if isinstance(local, dict) else []


def _print_unindexed_markdown(paths: list) -> None:
    """#672: course_src/ Markdown with no item in Canvas."""
    print(f"\nNo item in Canvas ({len(paths)} Markdown file(s) in {COURSE_SRC_DIR}/; made "
          "by hand, or left from an item removed in Canvas):")
    for fp in paths:
        print(f"  ?  {fp}")


# ---------------------------------------------------------------------------
# Push: local files → Canvas
# ---------------------------------------------------------------------------

def _push_page_todo_date(page_url: str, todo_date: Optional[str]) -> bool:
    """Set (or clear) a Page's student to-do date.

    Canvas silently ignores wiki_page[todo_date] unless student_todo_at is
    sent in the same PUT — confirmed by testing (2026-09-15): sending
    todo_date alone returns 200 but does not persist. Pass todo_date=None
    to clear an existing to-do date — Canvas also ignores an explicit JSON
    null for clearing (the field is simply left unchanged); an empty string
    is what actually clears it, confirmed by testing the same day.
    """
    value = todo_date if todo_date is not None else ""
    result = _put(f"/courses/{CANVAS_COURSE_ID}/pages/{page_url}", {
        "wiki_page": {"todo_date": value, "student_todo_at": value}
    })
    if result.get("error"):
        print(f"    ERROR: {result['error']}")
        return False
    return True


def cmd_set_todo_dates(path: str) -> None:
    """Batch-set Page todo_date from a JSON file of {page_url: iso_date_or_null}."""
    data_path = Path(path)
    if not data_path.exists():
        print(f"ERROR: file not found — {path}")
        sys.exit(1)
    mapping: dict = json.loads(data_path.read_text(encoding="utf-8"))

    ok_count = 0
    fail_count = 0
    for page_url, todo_date in mapping.items():
        _vprint(f"  {page_url} -> {todo_date}")
        if _push_page_todo_date(page_url, todo_date):
            ok_count += 1
        else:
            fail_count += 1

    print(f"\nSet todo_date on {ok_count}/{len(mapping)} pages ({fail_count} failed).")


def _push_page(filepath: Path, meta: dict) -> bool:
    page_url = meta.get("page_url")
    if not page_url:
        print(f"    ERROR: no page_url in index for {filepath}")
        return False
    body = filepath.read_text(encoding="utf-8")
    result = _put(f"/courses/{CANVAS_COURSE_ID}/pages/{page_url}", {
        # A page marked to publish in the course folder (#920) is sent published.
        "wiki_page": {"body": body,
                      "published": True if meta.get("publish") else meta.get("published", True)}
    })
    if result.get("error"):
        print(f"    ERROR: {result['error']}")
        return False
    return True


_VALID_GRADING_TYPES = {"pass_fail", "percent", "letter_grade", "gpa_scale", "points", "not_graded"}


# What the last Assign-to check said, when it stopped an item: "not_checked" (Not
# tried), "unsure" or "failed" (Not done). The update files the item under it (L65).
_ASSIGN_TO: dict = {"outcome": None}


def _assign_to_stop(outcome: str, message: str) -> dict:
    _ASSIGN_TO["outcome"] = outcome
    return {"error": message, "outcome": outcome}


def _say(result: dict, what: str = "ERROR") -> None:
    """Print why an item stopped: an outcome's own words, or Canvas's error."""
    print(f"    {result['error']}" if result.get("outcome") else f"    {what}: {result['error']}")


def _assign_to_cards_only(assignment_id) -> Optional[bool]:
    """Whether Canvas assigns this only to the students in its Assign-to cards; None
    when Canvas can't be read."""
    try:
        got = _get(f"/courses/{CANVAS_COURSE_ID}/assignments/{assignment_id}")
    except _cr.requests.RequestException:
        return None
    if not isinstance(got, dict) or not got:
        return None
    return got.get("only_visible_to_overrides") is True


def _assign_to_kept(assignment_id) -> dict:
    """After a send to work assigned only to its Assign-to cards: {} when Canvas still
    has it that way, else why not."""
    now = _assign_to_cards_only(assignment_id)
    if now is None:
        return _assign_to_stop("unsure", "Unsure: sent, but Canvas couldn't be read back to "
                               "confirm it's still assigned only to the students in its "
                               "Assign-to cards. Check its Assign to in Canvas.")
    if not now:
        return _assign_to_stop("failed", "Not done: Canvas now assigns this to everyone. "
                               "Before this update it was assigned only to the students in "
                               "its Assign-to cards. Set that back under Assign to in Canvas "
                               "before updating it again.")
    return {}


def _put_assignment(assignment_id, fields: dict) -> dict:
    """Update an assignment, keeping it assigned only to the students in its Assign-to
    cards when it is.

    Canvas turns that setting off, assigning the work to everyone, on any update that
    carries a due date and doesn't send the setting again, even when the date is
    unchanged (L65). So when dates are sent, Canvas is read first, the setting goes
    back with the update when it's on, and Canvas is read again to confirm it held."""
    endpoint = f"/courses/{CANVAS_COURSE_ID}/assignments/{assignment_id}"
    if not any(k in fields for k in ("due_at", "lock_at", "unlock_at")):
        return _put(endpoint, {"assignment": fields})
    global _LAST_GET_ERROR
    _LAST_GET_ERROR = ""
    hidden = _assign_to_cards_only(assignment_id)
    if hidden is None:
        _hint_rebind(_LAST_GET_ERROR)  # Canvas's words were printed as it answered
        return _assign_to_stop("not_checked", "Not tried: Canvas couldn't be read to check "
                               "its Assign to, so nothing was sent to the assignment.")
    if hidden:
        fields = {**fields, "only_visible_to_overrides": True}
    result = _put(endpoint, {"assignment": fields})
    if result.get("error") or not hidden:
        return result
    return _assign_to_kept(assignment_id) or result


def _push_assignment(filepath: Path, meta: dict) -> bool:
    canvas_id = meta.get("canvas_id")
    if not canvas_id:
        print(f"    ERROR: no canvas_id in index for {filepath}")
        return False
    data = json.loads(filepath.read_text(encoding="utf-8"))
    payload: dict = {
        "name": data.get("name", ""),
        "description": data.get("description") or "",
        "points_possible": data.get("points_possible"),
        "published": data.get("published", True),
    }
    if "submission_types" in data:
        payload["submission_types"] = data["submission_types"]
    if "allowed_extensions" in data:
        payload["allowed_extensions"] = data["allowed_extensions"]
    if "omit_from_final_grade" in data:
        payload["omit_from_final_grade"] = data["omit_from_final_grade"]
    kinds = set(data.get("submission_types") or [])
    if data.get("peer_reviews") and not (kinds and kinds <= _PEER_REVIEWABLE):
        print(f"    Not tried: Canvas peer reviews only text entry and file upload "
              f"assignments, and this one takes {', '.join(sorted(kinds)) or 'no submissions'}. "
              f"Set \"peer_reviews\" to false in {filepath}, or change its submission type.")
        return False
    for f in _PEER_REVIEW_FIELDS:  # #979
        if f in data:
            payload[f] = data[f]
    if "grading_type" in data:
        gt = data["grading_type"]
        if gt not in _VALID_GRADING_TYPES:
            print(f"    ERROR: unsupported grading_type '{gt}'. Valid values: {sorted(_VALID_GRADING_TYPES)}")
            return False
        payload["grading_type"] = gt
    # Handle date fields - include in payload even if None to allow clearing stale dates
    # Setting due_at/lock_at/unlock_at to null in JSON will clear the date in Canvas
    for date_field in ["due_at", "lock_at", "unlock_at"]:
        if date_field in data:
            payload[date_field] = data[date_field]
    result = _put_assignment(canvas_id, payload)
    if result.get("error"):
        _say(result)
        _hint_rebind(result["error"])
        return False
    return True


def _push_newquiz_dates(filepath: Path, meta: dict) -> bool:
    """Push ONLY due_at/lock_at/unlock_at for a New-Quiz-backed assignment shell
    (issue #318).

    New Quizzes are LTI-delivered (`submission_types == ["external_tool"]`) and
    their content/settings genuinely have no write support via the standard
    Assignment API — Canvas-only, edit in the UI. But due_at/lock_at/unlock_at
    live on the Assignment object itself and ARE writable regardless of quiz
    engine: confirmed empirically against a real course, not assumed — a PUT
    with only these three fields returned a clean 200 for 25/25 dated New-Quiz
    assignments in the course that reported #318 (0/51 pushed before this fix,
    because the old code unconditionally skipped every field for `NewQuiz`).

    Deliberately narrower than `_push_assignment()`: no `description`,
    `submission_types`, or `grading_type` here. Those weren't part of what was
    tested, and touching `submission_types` on a New-Quiz assignment shell
    risks breaking its LTI linkage. If dates alone stop being enough, that is a
    new, separately-tested change — not an assumption to extend on."""
    canvas_id = meta.get("canvas_id")
    if not canvas_id:
        print(f"    ERROR: no canvas_id in index for {filepath}")
        return False
    data = json.loads(filepath.read_text(encoding="utf-8"))
    payload: dict = {}
    for date_field in ["due_at", "lock_at", "unlock_at"]:
        if date_field in data:
            payload[date_field] = data[date_field]
    if not payload:
        return True  # nothing date-related to push
    result = _put_assignment(canvas_id, payload)
    if result.get("error"):
        _say(result)
        _hint_rebind(result["error"])
        return False
    return True


def _newquiz_item_payload(item: dict) -> dict:
    """Return the writable subset of a New Quiz QuestionItem.

    Canvas returns timestamps, IDs, editability flags, and status fields alongside
    the writable interaction model. Sending the response object back wholesale is
    unsafe: those fields are read-only and some Canvas instances reject them.
    """
    entry = item.get("entry") or {}
    writable_entry = {
        key: entry[key]
        for key in (
            "title", "item_body", "calculator_type", "interaction_type_slug",
            "interaction_data", "properties", "scoring_data", "scoring_algorithm",
            "feedback", "answer_feedback",
        )
        if key in entry
    }
    payload = {
        "item": {
            "entry_type": "Item",
            "points_possible": item.get("points_possible", 1),
            "position": item.get("position"),
            "entry": writable_entry,
        }
    }
    if payload["item"]["position"] is None:
        payload["item"].pop("position")
    return payload


def _newquiz_write(method: str, path: str, payload: dict) -> dict:
    """Call the documented `/api/quiz/v1` JSON write surface."""
    url = f"{CANVAS_BASE_URL}/api/quiz/v1{path}"
    try:
        resp = _http(method, url, headers=_headers(), json=payload, timeout=20)
    except _cr.UnsureWrite as exc:
        _UNSURE.append(f"{method} {path}")
        return {"error": str(exc), "unsure": True}
    except OSError as exc:  # requests errors subclass OSError
        return {"error": str(exc)}
    if resp.status_code >= 400:
        return {"error": resp.text[:300], "status_code": resp.status_code}
    try:
        return resp.json() if resp.text else {}
    except ValueError:
        return {}


def _newquiz_settings_payload(settings: dict) -> dict:
    """Form-encoded `quiz[...]` fields for a New Quiz create/update, from a pulled
    sidecar's `settings`. Shared by `_push_newquiz_content` and `sync_to_new.py`."""
    def _form_value(value):
        # requests form-encodes Python True/False as the strings "True"/"False"
        # (capitalized); Canvas treats any non-empty string as truthy, so a pulled
        # `False` silently flips to true on push. Sandbox-confirmed 2026-09-23 —
        # see canvas_api_lessons_learned.md L28.
        if isinstance(value, bool):
            return "true" if value else "false"
        return value

    settings_payload = {}
    for key in ("title", "instructions", "assignment_group_id", "points_possible",
                "due_at", "lock_at", "unlock_at", "grading_type"):
        if key in settings:
            settings_payload[f"quiz[{key}]"] = _form_value(settings[key])
    quiz_settings = settings.get("quiz_settings")
    if isinstance(quiz_settings, dict):
        for key in ("calculator_type", "one_at_a_time_type", "allow_backtracking",
                    "shuffle_answers", "shuffle_questions", "require_student_access_code",
                    "student_access_code", "has_time_limit", "session_time_limit_in_seconds",
                    "filter_ip_address"):
            if key in quiz_settings:
                settings_payload[f"quiz[quiz_settings][{key}]"] = _form_value(quiz_settings[key])
        # multiple_attempts and result_view_settings are nested objects; Canvas only
        # accepts them as individually-expanded form keys (sandbox-confirmed
        # 2026-09-23 — see canvas_api_lessons_learned.md L28).
        for nested_key in ("multiple_attempts", "result_view_settings"):
            nested = quiz_settings.get(nested_key)
            if isinstance(nested, dict):
                for sub_key, sub_value in nested.items():
                    settings_payload[f"quiz[quiz_settings][{nested_key}][{sub_key}]"] = _form_value(sub_value)
        # quiz_settings.filters.ips is documented and readable but writes to it
        # silently no-op on this endpoint regardless of encoding (form bracket-list,
        # JSON array, JSON string all returned 200 with an empty list on readback —
        # sandbox-confirmed 2026-09-23, see canvas_api_lessons_learned.md L28).
        # Intentionally not pushed until Canvas documents or fixes the real shape.
    return settings_payload


def newquiz_write_enabled() -> bool:
    """New Quiz content writes are ON by default; set `CANVAS_SYNC_ALLOW_NEWQUIZ_WRITE`
    to false/0/no/off to turn them off (dates still push)."""
    return os.getenv("CANVAS_SYNC_ALLOW_NEWQUIZ_WRITE", "").strip().lower() not in (
        "false", "0", "no", "off")


def _only_dates_changed(filepath: Path, meta: dict) -> bool:
    """For an item with no questions file, whose dates are all an update sends: False when the
    file holds another edit, so it isn't recorded as sent (#974)."""
    text = _canvas_text("NewQuiz", meta)
    if text is None:
        print("    Its dates were sent, but Canvas couldn't be read to check for other changes in its file.")
        return False
    ours, theirs = json.loads(filepath.read_text(encoding="utf-8")), json.loads(text)
    words = {"name": "title", "description": "text", "points_possible": "points", "grading_type": "grading type",
             "published": "published or not"}
    unsent = [word for k, word in words.items() if k in ours and (ours[k] or None) != (theirs.get(k) or None)]
    if unsent:
        print(f"    Only its dates can be sent. Not sent: its {', '.join(unsent)}. Change that in Canvas, then "
              "refresh this file.")
        return False
    print("    It has no questions file in the course folder, so only its dates are updated.")
    return True


def _push_newquiz_content(filepath: Path, meta: dict) -> bool:
    """Reconcile a pulled New Quiz sidecar's settings and QuestionItems.

    Existing target items match by Canvas ID first and exact question title second,
    which allows a re-bound course to update items whose IDs changed during a copy.
    New items are created. Deletions are opt-in via
    `CANVAS_SYNC_ALLOW_NEWQUIZ_DELETE=true`; the default is additive/update-only.
    Stimulus, Bank, and BankEntry items are preserved locally and reported as
    read-only because Canvas does not document write endpoints for them.

    ON BY DEFAULT; OPT-OUT with `CANVAS_SYNC_ALLOW_NEWQUIZ_WRITE=false`.
    Content writes are sandbox-CRUD-verified (create/read/update/delete) but fixture
    coverage is only true-false/choice/essay/numeric of the 12 writable item types.
    Deletion stays separately opt-in (`CANVAS_SYNC_ALLOW_NEWQUIZ_DELETE=true`).
    """
    if not meta.get("settings_path"):  # an external tool's, or its questions weren't read (#974)
        return _only_dates_changed(filepath, meta)
    if not newquiz_write_enabled():
        if newquiz_edited(meta):
            _FOR_PLAN["partly"] = True
        print("    SKIP: New Quiz content updates disabled by "
              "CANVAS_SYNC_ALLOW_NEWQUIZ_WRITE=false. Dates were still updated above.")
        return True
    sidecar_path = Path(meta.get("settings_path", ""))
    if not sidecar_path.exists():
        print(f"    ERROR: New Quiz sidecar not found: {sidecar_path}")
        return False
    sidecar = json.loads(sidecar_path.read_text(encoding="utf-8"))
    settings = sidecar.get("settings") or {}
    quiz_id = meta.get("canvas_id") or settings.get("id")
    if not quiz_id:
        print(f"    ERROR: no New Quiz assignment/quiz id in {filepath}")
        return False

    settings_payload = _newquiz_settings_payload(settings)
    hidden: Optional[bool] = False
    if any(f"quiz[{k}]" in settings_payload for k in ("due_at", "lock_at", "unlock_at")):
        # Its dates go to Canvas again here: check its Assign to survives (L65).
        hidden = _assign_to_cards_only(quiz_id)
        if hidden is None:
            _say(_assign_to_stop("not_checked", "Not tried: Canvas couldn't be read to check "
                                 "its Assign to, so the New Quiz settings weren't sent."))
            return False
    if settings_payload:
        url = f"{CANVAS_BASE_URL}/api/quiz/v1/courses/{CANVAS_COURSE_ID}/quizzes/{quiz_id}"
        try:
            resp = _http(
                "PATCH",
                url,
                headers={
                    "Authorization": f"Bearer {CANVAS_API_TOKEN}",
                    "Content-Type": "application/x-www-form-urlencoded",
                },
                data=settings_payload,
                timeout=20,
            )
        except OSError as exc:  # requests errors subclass OSError
            print(f"    ERROR updating New Quiz settings: {exc}")
            return False
        if resp.status_code >= 400:
            print(f"    ERROR updating New Quiz settings: {resp.text[:300]}")
            return False
        kept = _assign_to_kept(quiz_id) if hidden else {}
        if kept:
            _say(kept)
            return False

    existing = _get_new_quiz(
        f"/courses/{CANVAS_COURSE_ID}/quizzes/{quiz_id}/items?per_page=100"
    )
    if not isinstance(existing, list):
        print("    ERROR reading current New Quiz items")
        return False
    by_id = {str(item.get("id")): item for item in existing if item.get("id") is not None}
    by_title = {
        str((item.get("entry") or {}).get("title")): item
        for item in existing
        if item.get("entry_type") == "Item" and (item.get("entry") or {}).get("title")
    }
    source_items = sidecar.get("items") or []
    seen_ids = set()
    for source in source_items:
        entry_type = source.get("entry_type", "Item")
        if entry_type != "Item":
            print(f"    SKIP read-only New Quiz item type: {entry_type}")
            if (by_id.get(str(source.get("id"))) or {}).get("entry") != source.get("entry"):
                _FOR_PLAN["partly"] = True  # edited in the file, and it can't be sent
            continue
        source_id = str(source.get("id")) if source.get("id") is not None else None
        title = str((source.get("entry") or {}).get("title", ""))
        target = by_id.get(source_id) if source_id else None
        target = target or by_title.get(title)
        if target:
            target_id = target.get("id")
            result = _newquiz_write(
                "PATCH",
                f"/courses/{CANVAS_COURSE_ID}/quizzes/{quiz_id}/items/{target_id}",
                _newquiz_item_payload(source),
            )
            action = "updated"
        else:
            result = _newquiz_write(
                "POST",
                f"/courses/{CANVAS_COURSE_ID}/quizzes/{quiz_id}/items",
                _newquiz_item_payload(source),
            )
            action = "created"
        if result.get("error"):
            print(f"    ERROR {action} New Quiz item {title!r}: {result['error']}")
            return False
        if result.get("id") is not None:
            seen_ids.add(str(result["id"]))
        elif target and target.get("id") is not None:
            seen_ids.add(str(target["id"]))
        print(f"    New Quiz item {action}: {title or '<untitled>'}")

    if os.getenv("CANVAS_SYNC_ALLOW_NEWQUIZ_DELETE", "").lower() != "true":
        if set(by_id) - seen_ids - {str(item.get("id")) for item in source_items}:
            _FOR_PLAN["partly"] = True  # taken out of the file, still in Canvas
    else:
        source_ids = {str(item.get("id")) for item in source_items if item.get("id") is not None}
        for target in existing:
            if target.get("entry_type") != "Item":
                continue
            target_id = str(target.get("id"))
            title = (target.get("entry") or {}).get("title", "<untitled>")
            if target_id not in seen_ids and target_id not in source_ids:
                result = _newquiz_write(
                    "DELETE",
                    f"/courses/{CANVAS_COURSE_ID}/quizzes/{quiz_id}/items/{target_id}",
                    {},
                )
                if result.get("error"):
                    print(f"    ERROR delete New Quiz item {title!r}: {result['error']}")
                    return False
                print(f"    New Quiz item deleted: {title}")
    return True


def _push_quiz(filepath: Path, meta: dict) -> bool:
    """Push classic quiz metadata via quizzes endpoint; dates via linked assignment endpoint."""
    global _LAST_GET_ERROR
    canvas_id = meta.get("canvas_id")
    if not canvas_id:
        print(f"    ERROR: no canvas_id in index for {filepath}")
        return False
    data = json.loads(filepath.read_text(encoding="utf-8"))
    payload: dict = {"description": data.get("description") or ""}
    if "title" in data:
        payload["title"] = data["title"]
    if "points_possible" in data:
        payload["points_possible"] = data["points_possible"]
    if "time_limit" in data:
        payload["time_limit"] = data["time_limit"]
    if "shuffle_answers" in data:
        payload["shuffle_answers"] = data["shuffle_answers"]
    if "allowed_attempts" in data:
        payload["allowed_attempts"] = data["allowed_attempts"]
    if "published" in data:
        payload["published"] = data["published"]
    if data.get("assignment_id"):
        # Saving a quiz copies its own Assign-to limit over its assignment's, so one held on
        # the assignment alone would be lost (L67).
        _LAST_GET_ERROR = ""
        limited = _assign_to_cards_only(data["assignment_id"])
        if limited is None:
            _hint_rebind(_LAST_GET_ERROR)
            _say(_assign_to_stop("not_checked", "Not tried: Canvas couldn't be read to check "
                                 "its Assign to, so nothing was sent to the quiz."))
            return False
        if limited:
            payload["only_visible_to_overrides"] = True
    # Canvas stores Classic Quiz grading_type on the linked Assignment, not the
    # Quiz resource. Keep quiz metadata and grading-type updates on their own API
    # endpoints so a quiz file can round-trip pass/fail grading correctly.
    result = _put(f"/courses/{CANVAS_COURSE_ID}/quizzes/{canvas_id}", {
        "quiz": payload
    })
    if result.get("error"):
        if data.get("published") is False and "unpublish" in result["error"].lower():
            print("    ERROR (unpublish): Canvas refuses to unpublish a quiz that has "
                  "student submissions — the quiz stays published.")
        print(f"    ERROR: {result['error']}")
        _hint_rebind(result["error"])
        return False
    if "grading_type" in data:
        assignment_id = data.get("assignment_id")
        if not assignment_id:
            print(f"    ERROR: no linked assignment_id in index data for {filepath}; "
                  "grading_type was not updated")
            return False
        grade_result = _put(f"/courses/{CANVAS_COURSE_ID}/assignments/{assignment_id}", {
            "assignment": {"grading_type": data["grading_type"]}
        })
        if grade_result.get("error"):
            print(f"    ERROR (grading type): {grade_result['error']}")
            return False
    # Dates must go to the linked assignment endpoint — quiz endpoint ignores due_at
    assignment_id = data.get("assignment_id")
    if assignment_id and any(k in data for k in ("due_at", "lock_at", "unlock_at")):
        date_result = _put_assignment(assignment_id, {
            "due_at": data.get("due_at"),
            "lock_at": data.get("lock_at"),
            "unlock_at": data.get("unlock_at"),
        })
        if date_result.get("error"):
            _say(date_result, "ERROR (dates)")
            return False
    return True


def _push_discussion(filepath: Path, meta: dict) -> bool:
    canvas_id = meta.get("canvas_id")
    if not canvas_id:
        print(f"    ERROR: no canvas_id in index for {filepath}")
        return False
    data = json.loads(filepath.read_text(encoding="utf-8"))
    graded = isinstance(data.get("assign_to"), dict)  # only graded work has Assign-to cards here
    if graded and data.get("todo_date"):
        print("    Not done: a graded discussion has a due date, not a to-do date, so nothing was sent. Take "
              "todo_date out of its file, and set the due date with assign_to_dates.py --due (#998).")
        return False
    result = _put(f"/courses/{CANVAS_COURSE_ID}/discussion_topics/{canvas_id}", {
        "title": data.get("title", ""),
        "message": data.get("message") or "",
        **({} if graded else {"todo_date": data.get("todo_date")}),
        "published": data.get("published", True),
    })
    if result.get("error"):
        print(f"    ERROR: {result['error']}")
        _hint_rebind(result["error"])
        return False
    return True


def _parts(path: str) -> tuple:
    return tuple(x for x in path.replace("\\", "/").split("/") if x not in ("", "."))


def _names_file(filepath: str, target: str) -> bool:
    """The target names this file: its path, the end of its path or the full path to
    it, with or without its extension, by whole names (#816)."""
    parts, want = _parts(filepath), _parts(target)
    if not want or not parts:
        return False
    n = len(want)
    stem = parts[:-1] + (parts[-1].split(".", 1)[0],)
    if parts[-n:] == want or stem[-n:] == want:
        return True
    return n > len(parts) and want[-len(parts):] == parts


def _names_folder(filepath: str, target: str) -> bool:
    """The target names a folder this file is in, by whole names (#816)."""
    folders, want = _parts(filepath)[:-1], _parts(target)
    n = len(want)
    return bool(want) and any(folders[i:i + n] == want for i in range(len(folders) - n + 1))


def _names(filepath: str, target: str) -> bool:
    """Whether an update's target names this file, or a folder it's in. Never a part of
    a name: `week-1` isn't `week-10` (#816)."""
    return _names_file(filepath, target) or _names_folder(filepath, target)


def _built_homepage() -> Optional[dict]:
    """A home page built in the course folder while Canvas has none (#912)."""
    path = COURSE_DIR / "homepage.html"
    return {"filepath": str(path)} if path.exists() else None


_HOME_VIEWS = {"modules": "Course Modules", "feed": "Course Activity Stream",
               "assignments": "Assignments List", "syllabus": "Syllabus"}


def _home_view_note() -> None:
    """Say so when the course's Home doesn't show the front page."""
    try:
        resp = _http("GET", f"{CANVAS_BASE_URL}/api/v1/courses/{CANVAS_COURSE_ID}",
                     headers=_headers(), timeout=20)
        view = (resp.json() or {}).get("default_view") if resp.status_code < 400 else None
    except (_cr.requests.RequestException, ValueError):
        view = None
    if view and view != "wiki":
        print(f"    Note: the course's Home shows {_HOME_VIEWS.get(view, view)}, not this "
              "page. To show it, choose Pages Front Page under Choose Home Page in Canvas.")


def _create_front_page(path: Path, index: dict, overwrite: list, used: set,
                       run: dict) -> bool:
    """#912: the course folder has a home page and Canvas has no front page, so make
    this one the front page and record it as the course's home page. Canvas is read
    first. A front page holding exactly this page (an earlier update made it and its
    reply was lost) is recorded. Any other front page, made in Canvas since the last
    refresh, is left alone unless named in `overwrite` (#646)."""
    label = str(path)
    url = f"{CANVAS_BASE_URL}/api/v1/courses/{CANVAS_COURSE_ID}/front_page"
    body = path.read_text(encoding="utf-8")

    def record(page: dict) -> None:
        index["homepage"] = {"filepath": label, "page_url": page.get("url") or "home",
                             "title": page.get("title") or "Home", "hash": _file_hash(path)}
        _record_canvas_version("homepage", index["homepage"])
    try:
        now = _http("GET", url, headers=_headers(), timeout=20)
        if now.status_code < 400:
            page = now.json() or {}
            if _text_hash(page.get("body") or "") == _text_hash(body):
                record(page)
                _FOR_PLAN["already"] = True
                print("    Already Canvas's front page (an earlier update made it); "
                      "recorded.")
                return True
            if not any(Path(o).as_posix() == Path(label).as_posix() for o in overwrite):
                print("    LEFT ALONE: Canvas has a home page now, made since the last "
                      f"refresh. Refresh it from Canvas (--pull {label}) to keep Canvas's, "
                      f"or run the update again with --overwrite {label} to replace it.")
                run["changed"].append(label)
                return False
            used.update(o for o in overwrite
                        if Path(o).as_posix() == Path(label).as_posix())
            print("    Sending anyway, replacing Canvas's version, as asked (--overwrite).")
            sent: dict = {"wiki_page": {"body": body}}
        elif now.status_code == 404:
            # Canvas needs a title to make a front page (#471); "Home" is what it shows.
            sent = {"wiki_page": {"title": "Home", "body": body, "published": True,
                                  "front_page": True}}
        else:
            print(f"    Not tried: Canvas couldn't say whether it has a home page "
                  f"(HTTP {now.status_code}).")
            run["not_checked"].append(label)
            return False
    except _cr.requests.RequestException as exc:
        print(f"    Not tried: Canvas didn't answer ({type(exc).__name__}).")
        run["not_checked"].append(label)
        return False
    try:
        resp = _http("PUT", url, headers=_headers(), timeout=20, json=sent)
    except _cr.requests.RequestException:
        print("    Unsure: the connection dropped after the page was sent, so Canvas may "
              "have it. Run the update again: it records the page if Canvas has it.")
        run["failed"].append(label)
        return False
    if resp.status_code >= 400:
        print(f"    FAILED: Canvas refused the home page (HTTP {resp.status_code}) "
              f"{resp.text[:200]}".rstrip())
        run["failed"].append(label)
        return False
    record(resp.json() or {})
    print("    OK (made the course's front page)" if "title" in sent["wiki_page"]
          else "    OK")
    _home_view_note()
    return True


def _target_problem(target: str, index: dict) -> Optional[str]:
    """Why an update's target can't be sent as given, or None (#816): it names nothing,
    or names more than one file (`overview.html` in every module), so the instructor's
    yes for one item can't send others."""
    items = list(index.get("files", {}))
    named = {"homepage": index.get("homepage") or _built_homepage(),
             "syllabus": index.get("syllabus")}
    for meta in named.values():
        if meta and meta.get("filepath"):
            items.append(meta["filepath"])
    course_file = str(COURSE_DIR / "_course.json")
    if (COURSE_DIR / "_course.json").exists():
        items.append(course_file)
    for m in index.get("modules") or []:  # #956: a module's settings file
        if isinstance(m, dict) and m.get("settings") is not None and module_file(m).exists():
            items.append(str(module_file(m)))
    items += [m["questions_path"] for m in index.get("files", {}).values()  # #996
              if isinstance(m, dict) and m.get("questions_path")
              and Path(m["questions_path"]).exists()]
    items += [fp for fp in index.get("question_banks") or {} if Path(fp).exists()]  # #1002
    items += _qb.new_files(COURSE_DIR, index)  # #1115
    files = {f for f in items if _names_file(f, target)}
    meta = named.get(target)
    if meta and meta.get("filepath"):
        files.add(meta["filepath"])
    if target in ("_course", "_course.json") and course_file in items:
        files.add(course_file)
    folder = [f for f in items if _names_folder(f, target)]
    if files and (len(files) > 1 or folder):
        listed = "\n".join(f"  {f}" for f in sorted(files | set(folder))[:20])
        return (f"{target} names more than one item, so nothing was sent. Give the "
                f"path of the one to update:\n{listed}")
    if not files and not folder:
        want = _parts(target)
        needle = want[-1].split(".", 1)[0].lower() if want else ""
        stems = {f: _parts(f)[-1].split(".", 1)[0].lower() for f in items if _parts(f)}
        near = set(difflib.get_close_matches(needle, set(stems.values()), n=5, cutoff=0.75))
        close = sorted(f for f, st in stems.items()
                       if needle and (needle in f.lower() or st in near))[:10]
        text = (f"Nothing in the course folder is named {target}, so nothing was sent. "
                "Give one file's path, or a folder's whole name.")
        return text + "".join(f"\n  Did you mean: {f}" for f in close)
    return None


def cmd_push(target: Optional[str] = None, overwrite: Optional[list] = None,
             summary: Optional[str] = None) -> int:
    """Update Canvas with changed local files: all of them, or only the one file or
    folder `target` names exactly (#816).

    Each item is checked first: one changed in Canvas since the last refresh is left
    alone unless named in `overwrite` (#646)."""
    with _out.refusing("settings_missing"):
        _check_env()
    overwrite = overwrite or []
    used: set = set()  # --overwrite paths that matched an item
    # Not tried: changed in Canvas / Canvas couldn't be checked; and sent unchecked.
    run: dict = {"changed": [], "not_checked": [], "unchecked": [], "frame_only": [],
                 "failed": [], "unsure": []}

    index = _load_index()
    files = index.get("files", {})
    problem = _target_problem(target, index) if target else None
    if problem:
        _out.refuse("target_unclear")
        print(problem)  # before anything is sent
        return 2
    _out.applying()
    _ITEM.clear()

    # Course-level files written this run (homepage / _course.json / syllabus).
    # They live outside index["files"], so the summary below must count them —
    # otherwise push prints "Nothing to push" in the same breath as pushing the
    # syllabus, and the operator cannot tell whether the write landed.
    pushed_course_level: list = []
    sent_before = dict(_cr.WRITES)

    # Check homepage separately — tracked under index["homepage"], not index["files"]
    homepage_meta = index.get("homepage")
    if homepage_meta and (not target or target == "homepage"
                          or _names(homepage_meta["filepath"], target)):
        homepage_path = Path(homepage_meta["filepath"])
        if homepage_path.exists():
            current_hash = _file_hash(homepage_path)
            if current_hash != homepage_meta.get("hash"):
                _item_begins(str(homepage_path), "update homepage", run, pushed_course_level)
                print(f"  [Homepage] {homepage_path}")
            if current_hash != homepage_meta.get("hash") and not _left_alone(
                    str(homepage_path), "homepage", homepage_meta, overwrite, used, run):
                body = homepage_path.read_text(encoding="utf-8")
                page_url = homepage_meta.get("page_url", "front-page")
                try:
                    resp = _http(
                        "PUT",
                        f"{CANVAS_BASE_URL}/api/v1/courses/{CANVAS_COURSE_ID}/pages/{page_url}",
                        headers=_headers(),
                        json={"wiki_page": {"body": body}}, timeout=20)
                except _cr.requests.RequestException as exc:
                    resp = None
                    print(f"    FAILED: Canvas didn't answer ({type(exc).__name__}); not done, "
                          f"safe to run again")
                if resp is None:
                    run["failed"].append(str(homepage_path))
                elif resp.status_code < 400:
                    index["homepage"]["hash"] = current_hash
                    before = _record_canvas_version("homepage", index["homepage"])
                    _share_canvas_version(index, "Page", index["homepage"], before)
                    pushed_course_level.append("Homepage")
                    print(f"    OK")
                else:
                    print(f"    FAILED: {resp.text[:200]}")
                    run["failed"].append(str(homepage_path))
                _save_index(index)
    _items_end()
    built = _built_homepage()
    if not homepage_meta and built and (not target or target == "homepage"
                                        or _names(built["filepath"], target)):
        _item_begins(built["filepath"], "update homepage", run, pushed_course_level)
        print(f"  [Homepage] {built['filepath']} (Canvas has no home page yet)")
        if _create_front_page(Path(built["filepath"]), index, overwrite, used, run):
            pushed_course_level.append("Homepage")
            _save_index(index)

    _items_end()
    # Check _course.json — late_policy and other course-level settings
    course_path = COURSE_DIR / "_course.json"
    if course_path.exists() and (not target or target in ("_course", "_course.json")
                                 or _names(str(course_path), target)):
        course_hash = _course_pushable_hash(course_path)  # what push round-trips (#182)
        stored_hash = index.get("course_hash")
        scheme = scheme_changed(course_path, index)  # the course's grading scheme (#949)
        data = json.loads(course_path.read_text(encoding="utf-8")) \
            if course_hash != stored_hash or scheme else {}
        keys = _course_fields_sent(data, course_hash != stored_hash, scheme)
        rec = index.get("course") or {}
        now = _canvas_course_now() if keys else None
        forcing = [o for o in overwrite if keys and (
            Path(o).as_posix() == course_path.as_posix() or o in ("_course", "_course.json"))]
        forced = bool(forcing)  # marked used only when sent, as for an item (#646)
        # #952: what Canvas changed since the last refresh, among the fields sent
        changed = [k for k in keys if now is not None and k in rec
                   and not _course_same(k, rec[k], now.get(k))]
        if keys:
            _item_begins(str(course_path), "update course", run, pushed_course_level)
            print(f"  [Course] {course_path}")
        if not keys:
            if course_hash != stored_hash:  # nothing in it is sent: just record it
                index["course_hash"] = course_hash
                _save_index(index)
        elif now is None and not forced:
            print("    Not tried: Canvas couldn't be checked. Safe to run again.")
            run["not_checked"].append(str(course_path))
        elif now is not None and all(_course_same(k, data.get(k), now.get(k)) for k in keys):
            # #952: Canvas already has them (made there too, or an earlier send).
            index["course_hash"] = course_hash
            index["course"] = {**rec, **{k: now[k] for k in keys}}
            print("    Canvas already has these settings.")
            _FOR_PLAN["already"] = True
            _save_index(index)
        elif changed and not forced:
            # #952: changed in Canvas since the last refresh; left alone (#646). The late
            # policy and dates are sent together, so name what changed.
            words = ", ".join(_COURSE_FIELD_WORDS.get(k, k) for k in changed)
            print(f"    Not tried: the course's {words} changed in Canvas since your last "
                  "refresh, and this update would replace it. Refresh the course settings "
                  f"from Canvas (--pull {course_path}) and make your change again, or run the "
                  f"update again with --overwrite {course_path} to replace Canvas's.")
            run["changed"].append(str(course_path))
        else:
            used.update(forcing)
            if forced and (changed or now is None):
                print("    Sending anyway, replacing Canvas's settings, as asked (--overwrite).")
            elif any(k not in rec for k in keys):
                run["unchecked"].append(str(course_path))  # no record to check against
            ok = True
            if course_hash != stored_hash:
                lp = data.get("late_policy", {})
                if lp:
                    try:
                        resp, created = _push_late_policy(lp)
                    except _cr.requests.RequestException as exc:
                        resp, created = None, False
                        ok = False
                        print(f"    FAILED late_policy: Canvas didn't answer ({type(exc).__name__}); "
                              f"not done, safe to run again")
                    if resp is None:
                        pass
                    elif resp.status_code < 400:
                        print(f"    OK (late_policy {'created' if created else 'updated'})")
                    else:
                        ok = False
                        print(f"    FAILED late_policy: {resp.text[:200]}")
                # Course dates (#182). Verified by read-back — see _push_course_dates.
                try:
                    dates_ok, msg = _push_course_dates(data)
                except _cr.requests.RequestException as exc:
                    dates_ok, msg = False, f"Canvas didn't answer ({type(exc).__name__}); not done, safe to run again"
                if msg != "no date fields in _course.json":
                    print(f"    {'OK (' + msg + ')' if dates_ok else 'NOT APPLIED: ' + msg}")
                ok = ok and dates_ok
            if scheme:
                scheme_ok: Optional[bool]
                try:
                    scheme_ok, msg = _push_course_scheme(data.get("grading_standard_id"))
                except _cr.requests.RequestException as exc:
                    scheme_ok, msg = False, (f"Canvas didn't answer ({type(exc).__name__}); "
                                             f"not done, safe to run again")
                print(f"    {'OK (' + msg + ')' if scheme_ok else 'Unsure: ' + msg if scheme_ok is None else 'NOT APPLIED: ' + msg}")
                if scheme_ok is None:
                    run["unsure"].append(str(course_path))
                ok = ok and bool(scheme_ok)
            # #952: record what Canvas holds now for each field this update sent, even
            # after a partial failure: whether it took, kept its old value, or changed to
            # something else because of this send (#992: an end date it clears), it's
            # this update's doing, so the next check doesn't blame a change in Canvas.
            after = _canvas_course_now()
            took = {k: after[k] for k in keys if after and k in after}
            index["course"] = {**(index.get("course") or {}), **took}
            if ok:
                # Only advance the hash when EVERYTHING round-tripped. Advancing it
                # after a partial push is what made a discarded edit look clean (#182).
                index["course_hash"] = course_hash
                # Keep what the refresh recorded beside it (settings, tabs, default view).
                index["course"] = {**index["course"], **data, **took}
                pushed_course_level.append("Course")
            else:
                if str(course_path) not in run["unsure"]:  # not "all files match Canvas"
                    run["failed"].append(str(course_path))
                print("    (course_hash NOT advanced — --status will keep showing "
                      "this as modified until it applies)")
            _save_index(index)

    _items_end()
    # Check syllabus separately — it's tracked under index["syllabus"], not index["files"]
    syllabus_meta = index.get("syllabus")
    if syllabus_meta and (not target or target == "syllabus"
                          or _names(syllabus_meta["filepath"], target)):
        syllabus_path = Path(syllabus_meta["filepath"])
        if syllabus_path.exists():
            current_hash = _file_hash(syllabus_path)
            if current_hash != syllabus_meta.get("hash"):
                _item_begins(str(syllabus_path), "update syllabus", run, pushed_course_level)
                print(f"  [Syllabus] {syllabus_path}")
            if current_hash != syllabus_meta.get("hash") and not _left_alone(
                    str(syllabus_path), "syllabus", syllabus_meta, overwrite, used, run):
                body = syllabus_path.read_text(encoding="utf-8")
                url = f"{CANVAS_BASE_URL}/api/v1/courses/{CANVAS_COURSE_ID}"
                try:
                    resp = _http("PUT", url, headers=_headers(),
                                       json={"course": {"syllabus_body": body}}, timeout=20)
                    result = {"success": resp.status_code < 400, "status_code": resp.status_code,
                              "error": resp.text[:200] if resp.status_code >= 400 else None}
                except _cr.requests.RequestException as exc:
                    result = {"success": False, "status_code": None,
                              "error": f"Canvas didn't answer ({type(exc).__name__}); not done, "
                                       f"safe to run again"}
                if result.get("success"):
                    index["syllabus"]["hash"] = current_hash
                    _record_canvas_version("syllabus", index["syllabus"])
                    pushed_course_level.append("Syllabus")
                    print(f"    OK")
                else:
                    print(f"    FAILED: {result.get('error')}")
                    run["failed"].append(str(syllabus_path))
                _save_index(index)

    _items_end()
    # Module settings: prerequisites, requirements, sequential order (#956); then titles
    retitled = [e for e in index.get("modules") or [] if isinstance(e, dict)
                and module_title_changed(e)
                and not (target and not _names(str(module_file(e)), target))]
    wants = {id(e): module_title(json.loads(module_file(e).read_text(encoding="utf-8")))
             for e in retitled}
    module_ctx: dict = {"entries": index.get("modules") or [],
                        "renames": {wants[id(e)]: e.get("title") for e in retitled
                                    if isinstance(wants[id(e)], str)}}
    for entry in index.get("modules") or []:
        if not (isinstance(entry, dict) and module_settings_changed(entry)):
            continue
        if target and not _names(str(module_file(entry)), target):
            continue
        _item_begins(str(module_file(entry)), "update module settings", run, pushed_course_level,
                     read_back=True)
        if _push_module_settings(entry, overwrite, used, run, module_ctx):
            pushed_course_level.append(f"Module settings ({entry.get('title')})")
        _save_index(index)
    renamed = 0  # a module's new title, sent after every module's settings
    for entry in _rename_order(retitled, wants):
        _item_begins(_special_id("Module title", str(module_file(entry))), "update module title",
                     run, pushed_course_level, read_back=True)
        if _push_module_title(entry, overwrite, used, run, module_ctx):
            pushed_course_level.append(f"Module title ({entry.get('title')})")
            renamed += 1
        _save_index(index)
    if renamed:
        print(f"  {renamed} module(s) now have their new title in Canvas. Next, refresh the "
              "course from Canvas (canvas_sync.py --pull), which moves each renamed "
              "module's folders to its new name, then run course_quality_check.py.")

    # New banks before the questions files, whose groups can draw from them (#1115). An
    # edited bank goes after: it changes the quizzes' groups in Canvas.
    for fp in _qb.new_files(COURSE_DIR, index):
        if target and not _names(fp, target):
            continue
        _item_begins(fp, "create question bank", run, pushed_course_level, read_back=True)
        if _create_bank(index, fp, run):
            pushed_course_level.append(f"New question bank ({Path(fp).name})")
        _save_index(index)
    # A Classic Quiz's questions file (#996): edited, or sent while the quiz was
    # published and students don't have it yet (7c)
    owed = [m["questions_path"] for m in files.values() if isinstance(m, dict)
            and m.get(_REBUILD_MARK) and m.get("questions_path")
            and Path(m["questions_path"]).exists()]
    for fp in dict.fromkeys(_questions_changed(index) + owed):
        if target and not _names(fp, target):
            continue
        entry = next(m for m in files.values() if isinstance(m, dict)
                     and m.get("questions_path") == fp)
        _item_begins(fp, "update quiz questions", run, pushed_course_level, read_back=True)
        if _push_quiz_questions(entry, overwrite, used, run):
            pushed_course_level.append(f"Quiz questions ({entry.get('title')})")
        _save_index(index)
    for fp in _banks_changed(index):  # a Classic question bank's file (#1002)
        if target and not _names(fp, target):
            continue
        _item_begins(fp, "update question bank", run, pushed_course_level, read_back=True)
        if _send_bank(index, fp, overwrite, used, run):
            pushed_course_level.append(f"Question bank ({Path(fp).name})")
        _save_index(index)
    _items_end()
    for rec in [m for m in (index.get("question_banks") or {}).values() if m.get(_HIDDEN_MARK)]:
        try:  # a quiz a bank update left unpublished (#1002)
            quiz_now = _get(f"/courses/{CANVAS_COURSE_ID}/quizzes/{rec[_HIDDEN_MARK].get('quiz_id')}")
        except _cr.requests.RequestException:
            quiz_now = None
        if isinstance(quiz_now, dict) and quiz_now.get("published"):
            rec.pop(_HIDDEN_MARK)
            _save_index(index)
        else:
            run.setdefault("left_unpublished", []).append(rec[_HIDDEN_MARK]["message"])
    for entry in [m for m in files.values() if isinstance(m, dict) and m.get(_HIDDEN_MARK)]:
        try:
            quiz_now = _get(f"/courses/{CANVAS_COURSE_ID}/quizzes/{entry.get('canvas_id')}")
        except _cr.requests.RequestException:
            quiz_now = None
        if isinstance(quiz_now, dict) and quiz_now.get("published"):
            entry.pop(_HIDDEN_MARK)  # published again since
            _save_index(index)
        else:
            run.setdefault("left_unpublished", []).append(entry[_HIDDEN_MARK])

    if pushed_course_level or run["unsure"] or _reached_canvas(sent_before):
        _record_update(index, True)  # here too: the run can end before the files (#1039)
        _save_index(index)
    push_candidates = {}
    for filepath_str, meta in files.items():
        path = Path(filepath_str)
        # Only what the target names, a file or a folder, by whole names (#816)
        if target and not _names(filepath_str, target):
            continue
        if not path.exists():
            continue
        current_hash = _file_hash(path)
        if current_hash != meta.get("hash") or newquiz_edited(meta) or meta.get("publish"):
            push_candidates[filepath_str] = (path, meta)

    for fp, (_path, meta) in push_candidates.items():
        _out.change(fp, _item_action(meta))
    unrecorded = _newquizzes_not_recorded_note(index, target)
    if not push_candidates:
        if pushed_course_level or not (run["changed"] or run["not_checked"]
                                       or run["failed"] or run["unsure"]
                                       or run.get("invalid")):
            print("Nothing else to update." if unrecorded and not pushed_course_level
                  else _push_summary(pushed_course_level))
        _report_not_tried(run, overwrite, used)
        code = _push_exit_code(run)
        if not (code or pushed_course_level or _FOR_PLAN["already"]):
            _look_for_plan(target, index, run)
        _tell_plan(run, bool(pushed_course_level), [], [])
        return code

    # Commit-style log prompt
    print(f"\n{len(push_candidates)} file(s) ready to update in Canvas.")
    if summary:
        # Given up front (--summary): an AI can't answer a prompt in Codex without
        # the instructor approving the text it types (#798).
        comment = ""
    elif os.getenv("CANVAS_SYNC_NO_PROMPT"):
        # CI / automated context — skip interactive prompt
        summary = os.getenv("CANVAS_SYNC_NO_PROMPT", "Automated update")
        comment = ""
    elif _nobody_to_answer():
        # Nobody to type it: an AI tool runs this (#798, #921). --summary says what the
        # update is for; without it the log says "Automated update".
        summary, comment = "Automated update", ""
    else:
        try:
            summary = input("Update summary (required): ").strip()
            if not summary:
                print("Aborted — summary is required.")
                _report_not_tried(run, overwrite, used)  # what already happened this run
                return 1
            comment = input("Additional comments (optional, Enter to skip): ").strip()
        except (EOFError, KeyboardInterrupt):
            summary = "Automated update"
            comment = ""

    print(f"\nUpdating Canvas with {len(push_candidates)} changed file(s)...\n")

    pushed = 0
    updated: list[str] = []
    not_done: list[str] = []
    unsure_files: list[str] = []
    no_answer_in_a_row = 0  # Canvas down: stop instead of waiting out every file (#445)
    items = list(push_candidates.items())
    for i, (filepath_str, (path, meta)) in enumerate(items):
        if no_answer_in_a_row >= 3:
            print(f"\nCanvas hasn't answered for {no_answer_in_a_row} files in a row; "
                  f"stopping. The rest weren't tried.")
            not_done.extend(f for f, _ in items[i:])
            break
        item_type = meta.get("type")
        _item_begins(filepath_str, _item_action(meta), run, updated, not_done, unsure_files)
        print(f"  [{item_type}] {filepath_str}")
        unsure_before = len(_UNSURE)
        no_answer = False
        if item_type not in _VERSION_CHECKED:
            _ITEM.clear()
            _out.ended(filepath_str, _out.NOT_DONE, "only_in_canvas")
        ok = False
        _ASSIGN_TO["outcome"] = None
        writes_before = dict(_cr.WRITES)
        try:
            if item_type in _VERSION_CHECKED:
                _SEEN["text"] = None
                status = _ok_to_send(filepath_str, item_type, meta, overwrite, used)
                if status == "unchecked":
                    run["unchecked"].append(filepath_str)
                elif status != "same":
                    run["changed" if status == "changed" else "not_checked"].append(filepath_str)
                    no_answer_in_a_row = no_answer_in_a_row + 1 if status == "no_answer" else 0
                    continue
                # #856: with what the check read from Canvas (not with --overwrite, which
                # doesn't read it), keep the page frame a build before 2.41.4 dropped.
                # A page sent only to publish it (#920), its file unchanged, goes as it is.
                frame = (_frame_check(path, meta, _SEEN["text"])
                         if item_type == "Page" and _file_hash(path) != meta.get("hash")
                         else "send")
                if frame == "nothing to change":
                    index["files"][filepath_str]["hash"] = _file_hash(path)
                    run["frame_only"].append(filepath_str)
                    print("    Nothing to change in Canvas: an earlier build only rebuilt this "
                          "page from course text nobody edited, dropping its stylesheet and "
                          "layout. Not sent; its local copy is Canvas's again.")
                    continue
                if frame == "framed":
                    print("    Kept the page's stylesheet and layout from Canvas (its page frame).")

            if item_type == "Page":
                ok = _push_page(path, meta)
            elif item_type == "Assignment":
                ok = _push_assignment(path, meta)
            elif item_type == "Discussion":
                ok = _push_discussion(path, meta)
            elif item_type == "Quiz":
                ok = _push_quiz(path, meta)
            elif item_type == "NewQuiz":
                content_enabled = newquiz_write_enabled()
                print("    NewQuiz: updating assignment dates"
                      + (" plus API-backed quiz content" if content_enabled
                         else " (content updates disabled by CANVAS_SYNC_ALLOW_NEWQUIZ_WRITE=false)"))
                ok = _push_newquiz_dates(path, meta) and _push_newquiz_content(path, meta)
            elif item_type in METADATA_ONLY_TYPES:
                print(f"    SKIP: {item_type} is metadata-only (manage in Canvas directly)")
                continue
            else:
                print(f"    SKIP: unknown type {item_type}")
                continue
        except _cr.requests.RequestException as exc:
            # Canvas didn't answer after the retries (#445). An update is safe
            # to repeat, and the hash isn't saved, so the next run sends it again.
            print(f"    Canvas didn't answer ({type(exc).__name__})")
            ok = False
            no_answer = True
        except Exception as exc:  # noqa: BLE001 — one file never stops the rest, or the index save (#974)
            print(f"    Something unexpected went wrong with this file ({type(exc).__name__}: {exc}).")
            if _reached_canvas(writes_before):
                print("    Unsure: part of it was sent.")
                _ASSIGN_TO["outcome"] = "unsure"  # listed at the end with the others to check
            else:
                run.setdefault("broke", []).append(filepath_str)
            ok = False
        no_answer_in_a_row = no_answer_in_a_row + 1 if no_answer else 0

        if ok:
            index["files"][filepath_str]["hash"] = _file_hash(path)
            if index["files"][filepath_str].pop("publish", None):  # #920
                index["files"][filepath_str]["published"] = True
            elif item_type in ("Assignment", "Quiz", "Discussion"):
                # What was just sent, so the index agrees with Canvas until the next
                # refresh (#920).
                sent_state = json.loads(path.read_text(encoding="utf-8")).get("published")
                if isinstance(sent_state, bool):
                    index["files"][filepath_str]["published"] = sent_state
            if item_type == "NewQuiz" and meta.get("settings_path"):
                sidecar = Path(meta["settings_path"])
                if sidecar.exists() and newquiz_write_enabled():  # only what was sent
                    index["files"][filepath_str]["sidecar_hash"] = _file_hash(sidecar)
            before = _record_canvas_version(item_type, index["files"][filepath_str])
            _share_canvas_version(index, item_type, index["files"][filepath_str], before)
            print(f"    OK")
            pushed += 1
            updated.append(filepath_str)
        else:
            if not no_answer and item_type in _VERSION_CHECKED:
                # Part of a send may have landed (a quiz's dates refused after its
                # settings went in): record Canvas's version so it isn't mistaken
                # for a change made in Canvas next time (#646).
                before = _record_canvas_version(item_type, index["files"][filepath_str])
                _share_canvas_version(index, item_type, index["files"][filepath_str], before)
            if _ASSIGN_TO["outcome"] and not no_answer:
                # Not tried / Unsure / Not done, said above; listed at the end (L65).
                run[_ASSIGN_TO["outcome"]].append(filepath_str)
            elif len(_UNSURE) > unsure_before:
                # A create in this file may have landed: never "safe to send again".
                print(f"    Unsure — a create may have reached Canvas; check before updating again")
                unsure_files.append(filepath_str)
            else:
                print(f"    FAILED — hash not updated, will retry on the next update")
                not_done.append(filepath_str)

    _items_end()
    _record_update(index, bool(pushed or unsure_files or run["unsure"]
                                or _reached_canvas(sent_before)))
    _save_index(index)
    left_alone = set(run["changed"]) | set(run["not_checked"]) | set(run["frame_only"])
    _log_push(summary, comment, [f for f in push_candidates if f not in left_alone],
              direction="update")
    print(f"\nUpdated {pushed}/{len(push_candidates)} files in Canvas.")
    if not_done:
        # Done / not done / unsure (#445). An update is safe to repeat: the next run
        # sends only these again.
        print(f"Not done: {len(not_done)} file(s). They stay marked as changed, so the "
              f"next update sends only these again:")
        for f in not_done[:10]:
            print(f"  - {f}")
    if unsure_files:
        print(f"Unsure: {len(unsure_files)} file(s) where a create may have reached Canvas; "
              f"check them in Canvas before updating again:")
        for f in unsure_files[:10]:
            print(f"  - {f}")
    _report_not_tried(run, overwrite, used)
    _report_unsure()
    print(f"Logged to {PUSH_LOG}")
    _tell_plan(run, bool(pushed or pushed_course_level), not_done, unsure_files)
    return int(bool(not_done or unsure_files or _push_exit_code(run)))


# ---------------------------------------------------------------------------
# Upload: local file → Canvas Files
# ---------------------------------------------------------------------------

def _upload_file_to_canvas(local_path: Path, canvas_folder: str, course_id: str) -> dict:
    """Upload a local file to Canvas Files using the two-step upload API.

    Returns dict with canvas_file_id, filename, folder, url, local_source_path,
    or raises RuntimeError on failure.
    """
    import mimetypes

    filename = local_path.name
    file_size = local_path.stat().st_size
    content_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"

    # Step 1: request an upload token
    token_url = f"{CANVAS_BASE_URL}/api/v1/courses/{course_id}/files"

    def start():
        token_resp = _http(
            "POST",
            token_url,
            safe_to_repeat=True,  # asks for an upload slot; creates no file
            headers={"Authorization": f"Bearer {CANVAS_API_TOKEN}"},
            json={
                "name": filename,
                "size": file_size,
                "content_type": content_type,
                "parent_folder_path": canvas_folder,
                "on_duplicate": "overwrite",
            },
            timeout=20,
        )
        if token_resp.status_code >= 400:
            raise RuntimeError(f"Upload token request failed ({token_resp.status_code}): {token_resp.text[:300]}")
        token_data = token_resp.json()
        return token_data["upload_url"], token_data.get("upload_params", {})

    # Step 2: multipart POST to the pre-signed URL; a dropped send starts again
    # from a new slot with the file reopened (#445)
    upload_resp = _cr.send_file(start, local_path, filename, content_type,
                                client=requests, timeout=60)

    if upload_resp.status_code in _cr._RETRY_STATUS:
        raise _cr.requests.RequestException(f"HTTP {upload_resp.status_code} after 4 attempts")
    if upload_resp.status_code not in (200, 201, 301, 302):
        raise RuntimeError(f"Upload POST failed ({upload_resp.status_code}): {upload_resp.text[:300]}")

    # Canvas may return the file object directly or after a redirect
    file_obj = upload_resp.json() if upload_resp.text else {}

    # If Canvas returned a redirect URL instead of a JSON body, follow it
    if "id" not in file_obj and upload_resp.history:
        confirm_resp = _http(
            "GET",
            upload_resp.url,
            headers={"Authorization": f"Bearer {CANVAS_API_TOKEN}"},
            timeout=20,
        )
        file_obj = confirm_resp.json() if confirm_resp.text else {}

    canvas_file_id = file_obj.get("id")
    file_url = file_obj.get("url", "")

    return {
        "canvas_file_id": canvas_file_id,
        "filename": filename,
        "folder": canvas_folder,
        "url": file_url,
        "local_source_path": str(local_path),
    }


def cmd_upload(target: str, folder: str = "course_assets") -> None:
    """Upload a local file (or all files in a folder) to Canvas Files.

    Stores canvas_file_id, filename, folder, url, and local_source_path in
    index["files_uploaded"] keyed by local path string.

    Args:
        target: path to a local file or directory to upload
        folder: Canvas folder path to place files in (default: "course_assets")
    """
    index = _load_index()
    if "files_uploaded" not in index:
        index["files_uploaded"] = {}

    target_path = Path(target)
    if not target_path.exists():
        print(f"ERROR: path not found — {target}")
        sys.exit(1)

    if target_path.is_dir():
        candidates = [p for p in target_path.iterdir() if p.is_file() and not p.name.startswith(".")]
    else:
        candidates = [target_path]

    if not candidates:
        print("No files found to upload.")
        return

    uploaded = 0
    failed = 0
    for local_path in sorted(candidates):
        try:
            _vprint(f"  Uploading: {local_path} → Canvas Files/{folder}/")
            meta = _upload_file_to_canvas(local_path, folder, CANVAS_COURSE_ID)
            index["files_uploaded"][str(local_path)] = meta
            _vprint(f"    ✓ canvas_file_id={meta['canvas_file_id']}  url={meta['url']}")
            uploaded += 1
        except _cr.requests.RequestException as exc:
            print(f"  Not done: {local_path.name}. Canvas didn't answer ({type(exc).__name__}). "
                  f"It may be in Canvas already; uploading it again replaces that copy, "
                  f"so running the upload again is safe.")
            failed += 1
        except RuntimeError as exc:
            print(f"  ERROR uploading {local_path.name}: {exc}")
            failed += 1

    _save_index(index)
    print(f"\nUpload complete. {uploaded} uploaded, {failed} failed.")
    if uploaded:
        print(f"  File metadata stored in {INDEX_PATH} under 'files_uploaded'.")
        print(f"  Use the URL from the index to link files in assignment descriptions or pages.")


# ---------------------------------------------------------------------------
# Build: course_src/*.md → course/*.html
# ---------------------------------------------------------------------------

def unbuilt_text(index: dict) -> list[str]:
    """The pages' course text (Markdown) edited since the last build or refresh: work no
    update has sent, which a refresh would replace (#1097)."""
    edited = []
    for fp, meta in index.get("files", {}).items():
        md = meta.get("markdown_path") if meta.get("type") == "Page" else None
        if not md or not Path(md).is_file():
            continue
        text = Path(md).read_text(encoding="utf-8")
        if meta.get("markdown_hash"):
            same = meta["markdown_hash"] == _md_body_hash(text)
        else:  # an older record: compare with the page, as the build does
            same = not Path(fp).is_file() or _gives_text(
                Path(fp).read_text(encoding="utf-8"), text, meta)
        if not same:
            edited.append(md)
    return edited


def cmd_build() -> None:
    """Convert course_src markdown files to Canvas-ready HTML in course/.

    Reads all pages tracked in the index that have a markdown_path, converts
    the .md file to HTML, and writes it to the corresponding course/ path.
    Run this after editing markdown, then use --update to sync to Canvas.
    """
    index = _load_index()
    built = 0
    skipped = 0
    unchanged = 0
    recorded_any = False

    for filepath_str, meta in index.get("files", {}).items():
        if meta.get("type") != "Page":
            continue
        md_path_str = meta.get("markdown_path")
        if not md_path_str:
            continue
        md_path = Path(md_path_str)
        if not md_path.exists():
            _vprint(f"  SKIP: markdown source missing — {md_path_str}")
            skipped += 1
            continue
        html_path = Path(filepath_str)
        html_path.parent.mkdir(parents=True, exist_ok=True)
        md_content = md_path.read_text(encoding="utf-8")
        old_html = html_path.read_text(encoding="utf-8") if html_path.is_file() else ""
        md_hash = _md_body_hash(md_content)
        # #856: a page whose Markdown nobody edited stays exactly as Canvas has it. A
        # rebuild of every page dropped what Markdown can't hold (the stylesheet link,
        # the page's wrapper), and the next update would have sent that to Canvas.
        recorded = meta.get("markdown_hash")
        if html_path.is_file() and (recorded == md_hash if recorded else
                                    _gives_text(old_html, md_content, meta)):
            if recorded != md_hash:
                meta["markdown_hash"] = md_hash
                recorded_any = True
            unchanged += 1
            continue
        html_content = _md_to_html(md_content)
        if old_html:
            html_content = (_keep_text_around_block(old_html, html_content, md_content, meta)
                            or _keep_canvas_frame(old_html, html_content))
        html_path.write_text(html_content, encoding="utf-8")
        meta["markdown_hash"] = md_hash
        _vprint(f"  [built] {filepath_str}")
        built += 1

    if built or recorded_any:
        _save_index(index)
    print(f"Build complete. {built} page(s) built from the course text.")
    if unchanged:
        print(f"  {unchanged} page(s) left as Canvas has them: their course text wasn't edited.")
    if skipped:
        print(f"  {skipped} page(s) skipped — markdown source missing (run --pull first)")
    if built:
        print(f"  Run --status to review changes, then --update to sync to Canvas.")


# ---------------------------------------------------------------------------
# Pull single resource (re-sync from Canvas → local)
# ---------------------------------------------------------------------------

def cmd_pull(target: str):
    """
    Re-pull a specific file from Canvas, overwriting local.
    Use this when Canvas was edited directly and you want to accept that change.
    Logs the undocumented Canvas change to .canvas/push_log.md.
    Example: --pull course/sprint-1-setup-dag-demo/sprint-1-overview.html
    """
    index = _load_index()
    files = index.get("files", {})

    matches = {k: v for k, v in files.items() if target in k}
    # The home page and syllabus live outside index["files"]; they refresh one at a
    # time too, so "refresh it from Canvas" works for every item an update checks (#646).
    for key in ("homepage", "syllabus"):
        entry = index.get(key)
        if entry and target in entry.get("filepath", ""):
            matches[entry["filepath"]] = dict(entry, type=key, _key=key)
    # A module's settings file refreshes on its own too (#956).
    mod_matches = [m for m in index.get("modules") or []
                   if isinstance(m, dict) and m.get("settings") is not None
                   and target in str(module_file(m))]
    if mod_matches and not matches:
        for m in mod_matches:
            print(f"Pulling {module_file(m)} from Canvas...")
            _pull_module_settings(m)
        _save_index(index)
        return
    course_file = COURSE_DIR / "_course.json"
    if not matches and course_file.exists() and Path(target).name in ("_course", "_course.json"):
        # The course settings file refreshes on its own too (#952).
        print(f"Refreshing {course_file} from Canvas...")
        now = _canvas_course_now()
        if now is None:
            print("  Canvas couldn't be read; the file is unchanged.")
            return
        try:
            d = json.loads(course_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            d = {}  # unreadable: rebuilt from Canvas's settings and the index's record
        if not isinstance(d, dict):
            d = {}
        d = {**{k: v for k, v in (index.get("course") or {}).items()
                if k in _course_record({}, {})}, **d}
        d.update(now)  # every field, its name and published state too (#977)
        course_file.write_text(json.dumps(d, indent=2), encoding="utf-8")
        index["course"] = {**(index.get("course") or {}), **now}
        index["course_hash"] = _course_pushable_hash(course_file)
        _save_index(index)
        print("  Course settings refreshed from Canvas.")
        return
    if not matches and target.endswith(_qb.SUFFIX):
        # A question bank's file refreshes on its own, taking Canvas's version (#1002).
        hits = [fp for fp in (index.get("question_banks") or {}) if target in fp]
        if len(hits) == 1:
            print(f"Refreshing {hits[0]} from Canvas...")
            sys.exit(cmd_pull_banks(Path(hits[0])))
    if not matches and target.endswith(_qq.SUFFIX):
        # A Classic Quiz's questions file refreshes on its own (#996), and replaces one
        # written by hand: naming it is asking for Canvas's questions.
        quizzes = {fp: m for fp, m in files.items() if isinstance(m, dict)
                   and m.get("type") == "Quiz" and target in str(_qq.path_for(Path(fp)))}
        for fp, m in quizzes.items():
            print(f"Refreshing {_qq.path_for(Path(fp))} from Canvas...")
            try:
                data = _pull_quiz_questions(CANVAS_COURSE_ID, m.get("canvas_id"))
            except _cr.requests.RequestException as exc:
                print(f"  Canvas didn't answer ({type(exc).__name__}); local file unchanged")
                continue
            _write_questions(Path(fp), m, dict(m), data, take_canvas=True)
            if data is not None:
                print("  OK — local file updated from Canvas")
        if quizzes:
            _save_index(index)
            _log_push(f"Canvas-side edit accepted: {target}", "",
                      [str(_qq.path_for(Path(fp))) for fp in quizzes], direction="pull")
            return

    if not matches:
        print(f"No tracked file matching: {target}. Nothing was refreshed.")
        sys.exit(2)

    cards = None  # each item's Assign-to cards, read once when needed (#894)
    for filepath_str, meta in matches.items():
        path = Path(filepath_str)
        item_type = meta.get("type")
        entry = index[meta["_key"]] if meta.get("_key") else index["files"][filepath_str]
        print(f"Pulling {filepath_str} from Canvas...")
        if item_type not in _VERSION_CHECKED + ("homepage", "syllabus"):
            print(f"  SKIP: pull not implemented for {item_type}")
            continue
        try:
            text = _canvas_text(item_type, meta)
            sidecar = (_canvas_text("newquiz_sidecar", meta)
                       if item_type == "NewQuiz" and meta.get("settings_path") else None)
        except _cr.requests.RequestException as exc:
            print(f"  Canvas didn't answer ({type(exc).__name__}); local file unchanged")
            continue
        if text is None:
            print(f"  ERROR — could not read it from Canvas; local file unchanged")
            continue
        if item_type in _CARD_KINDS:  # its Assign-to cards too, as a full refresh (#894)
            if cards is None:
                try:
                    cards = _read_assign_to_cards(CANVAS_COURSE_ID) or {}
                except _cr.requests.RequestException:
                    print("  Canvas didn't answer when asked who it's assigned to; its "
                          "Assign-to cards aren't recorded this time.")
                    cards = {}
            data = _with_cards(json.loads(text), cards, _CARD_KINDS[item_type], meta["canvas_id"])
            path.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")
        else:
            path.write_text(text, encoding="utf-8")
        entry["hash"] = _file_hash(path)
        entry["canvas_hash"] = _text_hash(text)  # #646
        _mark_recorded(item_type, entry)
        if item_type == "Page" and entry.get("markdown_path"):
            # #856: the page's course text too, as a full refresh does, so the next
            # build doesn't put the old text back over Canvas's version.
            md_text = _html_to_md(text, title=entry.get("title", ""),
                                  canvas_id=entry.get("canvas_id", 0),
                                  page_url=entry.get("page_url", ""))
            md_file = Path(entry["markdown_path"])
            if md_file.is_file() and _md_body(md_file.read_text(encoding="utf-8")) != _md_body(md_text):
                kept = REMOVED_DIR / md_file      # an edit not sent yet: kept, never lost
                kept.parent.mkdir(parents=True, exist_ok=True)
                md_file.replace(kept)
                print(f"  Its earlier course text is kept at {kept}")
            md_file.parent.mkdir(parents=True, exist_ok=True)
            md_file.write_text(md_text, encoding="utf-8")
            entry["markdown_hash"] = _md_body_hash(md_text)
            entry["whole_page"] = True  # #866
        if sidecar is not None:
            side = Path(meta["settings_path"])
            _keep_unrecorded_newquiz(meta, side, sidecar)
            side.write_text(sidecar, encoding="utf-8")
            entry["sidecar_hash"] = _file_hash(side)
            entry["sidecar_canvas_hash"] = _text_hash(sidecar)
        print(f"  OK — local file updated from Canvas")

    _save_index(index)

    # Log undocumented Canvas-side change
    pulled_files = list(matches.keys())
    comment = ""
    if not _nobody_to_answer():  # #921
        try:
            comment = input("Note about this Canvas-side change (optional, Enter to skip): ").strip()
        except (EOFError, KeyboardInterrupt):
            comment = ""
    _log_push(f"Canvas-side edit accepted: {target}", comment, pulled_files, direction="pull")
    print(f"Logged to {PUSH_LOG}")


# ---------------------------------------------------------------------------
# File-aware pulling commands (issue #16)
# ---------------------------------------------------------------------------

def cmd_pull_files(max_file_size: Optional[int] = None,
                   max_total_size: Optional[int] = None) -> None:
    """Download referenced Canvas files into course/_files/ based on index["linked_files"].

    Run --pull first to populate the linked_files reverse map. This command
    fetches metadata for each referenced file_id, prompts for size confirmation,
    then downloads approved files. Updates each entry with metadata + local_path.

    Args:
        max_file_size: skip individual files larger than this (bytes); None = no limit
        max_total_size: abort if total scanned size exceeds this (bytes); None = no limit
    """
    _check_env()
    index = _load_index()
    linked = index.get("linked_files", {})

    if not linked:
        print("No file references in index. Run --pull first to scan content for /courses/X/files/N references.")
        return

    print(f"Fetching metadata for {len(linked)} referenced file(s)...\n")

    # Fetch folder hierarchy once for path resolution
    folders = _get(f"/courses/{CANVAS_COURSE_ID}/folders", params={"per_page": 100})
    folder_paths = {f["id"]: f.get("full_name", "") for f in (folders if isinstance(folders, list) else [])}

    file_inventory: dict = {}  # {fid: meta_dict}
    missing: list = []
    total_size = 0
    for fid_str in linked.keys():
        fid = int(fid_str)
        meta = _get_file_metadata(CANVAS_COURSE_ID, fid)
        if meta is None:
            missing.append(fid)
            continue
        size = meta.get("size", 0) or 0
        if max_file_size is not None and size > max_file_size:
            _vprint(f"  [skip-large] file {fid} ({_format_size(size)}) exceeds --max-file-size")
            continue
        file_inventory[fid] = meta
        total_size += size

    if missing:
        print(f"  {len(missing)} file(s) referenced from content but no longer exist in Canvas (broken references)")
        for fid in missing[:5]:
            srcs = linked[str(fid)].get("referenced_by", [])
            print(f"    file_id={fid} (referenced by {len(srcs)} content file(s))")

    if not file_inventory:
        print("\nNothing to download.")
        return

    if max_total_size is not None and total_size > max_total_size:
        print(f"\nABORT: total size {_format_size(total_size)} exceeds --max-total-size {_format_size(max_total_size)}.")
        return

    if not _prompt_file_download(file_inventory, total_size):
        print("Skipped — no files downloaded.")
        return

    print(f"\nDownloading {len(file_inventory)} file(s) into {LINKED_FILES_DIR}/...")
    downloaded = 0
    failed = 0
    for fid, meta in file_inventory.items():
        local_path = _local_path_for_file(meta, folder_paths)
        if _download_file(meta, local_path):
            entry = index["linked_files"][str(fid)]
            entry.update({
                "filename": meta.get("filename"),
                "display_name": meta.get("display_name"),
                "size": meta.get("size"),
                "content_type": meta.get("content_type"),
                "url": meta.get("url"),
                "folder": folder_paths.get(meta.get("folder_id"), ""),
                "local_path": str(local_path),
                "updated_at": meta.get("updated_at"),
            })
            _vprint(f"  [ok] {local_path} ({_format_size(meta.get('size'))})")
            downloaded += 1
        else:
            print(f"  [FAILED] file {fid} — could not download")
            failed += 1

    _save_index(index)
    print(f"\nDownloaded {downloaded}/{len(file_inventory)} file(s). {failed} failed.")


def cmd_find_file(pattern: str) -> None:
    """Read-only fuzzy search of Canvas Files for a pattern. Prints matches; modifies nothing."""
    _check_env()
    matches = _search_files(CANVAS_COURSE_ID, pattern)

    if not matches:
        print(f"No files match '{pattern}'.")
        return

    # Cross-reference with linked_files to mark which are linked vs orphan
    index = _load_index()
    linked_ids = {int(fid) for fid in index.get("linked_files", {}).keys()}

    print(f"Found {len(matches)} file(s) matching '{pattern}':\n")
    print(f"  {'STATUS':<8} {'SIZE':<10} {'NAME':<40} ID")
    for m in matches:
        fid = m.get("id")
        is_linked = fid in linked_ids
        status = "linked" if is_linked else "orphan?"
        name = (m.get("display_name") or m.get("filename") or "?")[:40]
        size = _format_size(m.get("size"))
        print(f"  {status:<8} {size:<10} {name:<40} {fid}")

    print(f"\n('orphan?' status is preliminary — run course_quality_check.py --files for the full audit.)")


def cmd_pull_file(pattern: str) -> None:
    """Interactive: search Canvas Files for pattern, prompt user to pick, download selected."""
    _check_env()
    matches = _search_files(CANVAS_COURSE_ID, pattern)

    if not matches:
        print(f"No files match '{pattern}'.")
        return

    print(f"Found {len(matches)} file(s) matching '{pattern}':\n")
    for i, m in enumerate(matches, start=1):
        name = m.get("display_name") or m.get("filename", "?")
        size = _format_size(m.get("size"))
        print(f"  [{i}] {name}  ({size})  id={m.get('id')}")

    if _nobody_to_answer():  # #921
        print("\nNothing downloaded: run it again naming one file exactly.")
        return
    try:
        choice = input(f"\nDownload which? [1-{len(matches)} | 'all' | 'q' to cancel]: ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        return

    if choice in ("q", "", "n"):
        return

    selected = []
    if choice == "all":
        selected = matches
    else:
        try:
            i = int(choice)
            if 1 <= i <= len(matches):
                selected = [matches[i - 1]]
        except ValueError:
            print("Unrecognized input.")
            return

    if not selected:
        print("No selection.")
        return

    folders = _get(f"/courses/{CANVAS_COURSE_ID}/folders", params={"per_page": 100})
    folder_paths = {f["id"]: f.get("full_name", "") for f in (folders if isinstance(folders, list) else [])}

    index = _load_index()
    if "linked_files" not in index:
        index["linked_files"] = {}

    for meta in selected:
        local_path = _local_path_for_file(meta, folder_paths)
        if _download_file(meta, local_path):
            fid = meta.get("id")
            index["linked_files"][str(fid)] = {
                "canvas_file_id": fid,
                "filename": meta.get("filename"),
                "display_name": meta.get("display_name"),
                "size": meta.get("size"),
                "content_type": meta.get("content_type"),
                "url": meta.get("url"),
                "folder": folder_paths.get(meta.get("folder_id"), ""),
                "local_path": str(local_path),
                "updated_at": meta.get("updated_at"),
                "referenced_by": index["linked_files"].get(str(fid), {}).get("referenced_by", []),
            }
            print(f"  [ok] {local_path}")
        else:
            print(f"  [FAILED] {meta.get('display_name', meta.get('id'))}")

    _save_index(index)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(
        description="canvas_sync — local mirror of a Canvas course",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Commands:
  --pull              Full course pull from Canvas (cleans stale local files; Markdown in
                      course-text/ for removed items is moved aside to .canvas/removed/)
  --pull <path>       Re-pull one file from Canvas and log the Canvas-side change
  --update            Update Canvas with all local changes (prompts for summary + comment)
  --update <file>     Update Canvas with one changed item (its path, as --status shows it)
--update <folder>   ... or the changed items in one module's folder (its whole name)
  --build             Convert course-text/*.md → canvas-copy/*.html (run before --update after editing markdown)
  --status            Show local changes not yet in Canvas
  --init              Alias for --pull (full course pull)

Markdown authoring workflow:
  1. --pull           Populates both canvas-copy/ (HTML) and course-text/ (Markdown)
  2. Edit .md files   Edit in course-text/ — human-friendly, agent-friendly
  3. --build          Converts .md back to HTML in canvas-copy/
  4. --status         Review what changed
  5. --update         Update Canvas

Flags:
  --quiet             Suppress per-file lines; show only headers and totals

Safe zones:
  canvas-copy/        Canvas's copy — overwritten on every --pull. Do not place local-only files here.
  course-text/        The pages you edit (Markdown) — edit here, then --build before --update.
  instructor-files/   Your own files (answer keys, drafts, helpers) — never touched by --pull.
  canvas-copy/*.questions.json   Classic quiz question sources — skipped by --pull cleanup.
  A course folder made before 2.38 has the old names (course/, course_src/, course_ref/);
  they work the same.

File upload workflow:
  1. Place template files in instructor-files/ (local-only safe zone)
  2. --upload instructor-files/my-template.docx   Upload to Canvas Files/course_assets/
  3. Index stores canvas_file_id + URL — reference in assignment descriptions

Change log:  .canvas/push_log.md  (appended on every --update and --pull <path>)
        """
    )
    parser.add_argument("--version", action="version",
                        version=f"canvas-toolbox {__version__}")
    parser.add_argument("--init", action="store_true", help="Pull full course into canvas-copy/ (course/ by the old names; same as --pull with no path)")
    parser.add_argument("--status", action="store_true", help="Show changed files")
    add_update_flag(parser, nargs="?", const="", metavar="FILE_OR_FOLDER",
                    help="Update Canvas with changed files; only one file, or one folder's "
                         "files, when named exactly (#816)")
    parser.add_argument("--overwrite", action="append", default=[], metavar="FILE",
                        help="With --update: send this file even though it was changed in Canvas "
                             "since your last refresh, replacing Canvas's version (repeat for each "
                             "file). Only on the instructor's say-so for that file (#646).")
    parser.add_argument("--summary", metavar="TEXT",
                        help="With --update: the change log's summary of this update, so "
                             "nothing is asked in the terminal (#798)")
    parser.add_argument("--pull", nargs="?", const="", metavar="PATH",
                        help="Full course pull (no path) or re-pull one file from Canvas (with path)")
    parser.add_argument("--pull-reference", metavar="NAME",
                        help="Read a named *_REFERENCE course into a separate local folder; "
                             "requires --destination and never changes Canvas")
    parser.add_argument("--destination", metavar="FOLDER",
                        help="With --pull-reference: one separate folder inside this course folder")
    parser.add_argument("--discard-local", action="store_true",
                        help="With a full refresh (--pull): Canvas's version replaces files "
                             "with changes in the course folder not yet in Canvas. Only on "
                             "the instructor's say-so (#921).")
    parser.add_argument("--build", action="store_true", help="Convert course-text/*.md to canvas-copy/*.html (course_src/ to course/ by the old names)")
    parser.add_argument("--rebind", metavar="NEW_COURSE_ID",
                        help="Re-point local sync state at a DIFFERENT course by "
                             "matching titles/slugs (#294). The content must already "
                             "exist there — for an empty course use --migrate-from.")
    parser.add_argument("--migrate-from", metavar="OLD_COURSE_ID",
                        help="Have Canvas copy OLD_COURSE_ID into --to, then rebind "
                             "local state to the copy. Use for an EMPTY new course.")
    parser.add_argument("--to", metavar="NEW_COURSE_ID",
                        help="Target course id for --migrate-from")
    add_write_flag(parser, "--apply", action="store_true",
                        help="Write changes for --rebind / --migrate-from "
                             "(both are dry-run by default)")
    add_write_flag(parser, "--upload", metavar="PATH", help="Upload a local file or folder to Canvas Files")
    add_write_flag(parser, "--set-todo-dates", metavar="FILE",
                         help="Batch-set Page todo_date from a JSON file of "
                              "{page_url: iso_date_or_null} (null clears it)")
    parser.add_argument("--folder", default="course_assets", metavar="FOLDER",
                        help="Canvas folder to upload into (default: course_assets)")
    parser.add_argument("--quiet", action="store_true", help="Suppress per-file output; show only headers and totals")

    # File-aware pulling (issue #16) — separate, opt-in commands
    parser.add_argument("--pull-banks", action="store_true",
                        help="Refresh the Classic question banks this course's quizzes draw "
                             "from into canvas-copy/question_banks/ (#1002). Each bank is an "
                             "export in Canvas, so an everyday refresh leaves them.")
    parser.add_argument("--pull-files", action="store_true",
                        help="Download referenced Canvas files into canvas-copy/_files/ (course/_files/ by the old names) "
                             "(requires --pull to have been run first to populate the linked_files map)")
    parser.add_argument("--find-file", metavar="PATTERN",
                        help="Read-only fuzzy search of Canvas Files by filename/display_name")
    parser.add_argument("--pull-file", metavar="PATTERN",
                        help="Interactive: search Canvas Files, pick, download selected")
    parser.add_argument("--max-file-size", metavar="SIZE",
                        help="Skip individual files larger than this (e.g. 100mb, 1gb)")
    parser.add_argument("--max-total-size", metavar="SIZE",
                        help="Abort --pull-files if total scanned size exceeds this")
    parser.add_argument("--json", action="store_true",
                        help="With --status or --update: print the list or the result as JSON, for a "
                             "program to read; the messages go to stderr")
    parser.add_argument("--allow-enrolled", action="store_true",
                        help="bypass the startup safety guard (allow writes to a "
                             "course flagged as enrolled or a Blueprint child)")

    args = parser.parse_args()
    note_old_flag()
    if args.json and (args.status == (args.update is not None) or args.init or args.pull is not None
                      or args.pull_reference or args.destination is not None or args.build or args.rebind
                      or args.migrate_from or args.to or args.apply or args.upload or args.set_todo_dates
                      or args.pull_banks or args.pull_files or args.find_file or args.pull_file):
        parser.error("--json goes with one of --status or --update, and no other action")
    _out.start(args.json)
    _out.about(course_id=CANVAS_COURSE_ID)
    with _out.refusing("folder_names_mixed"):
        _folders.check()  # #826: stop before anything if old and new folder names mix

    if args.quiet:
        globals()["QUIET"] = True

    if args.pull_reference:
        other_actions = (args.init or args.status or args.update is not None or args.pull is not None
                         or args.build or args.rebind or args.migrate_from or args.to or args.apply
                         or args.upload or args.set_todo_dates or args.pull_banks or args.pull_files
                         or args.find_file or args.pull_file or args.discard_local)
        if other_actions or args.destination is None:
            parser.error("--pull-reference requires --destination and cannot be combined with "
                         "another Canvas sync action")
        cmd_pull_reference(args.pull_reference, args.destination)
        sys.exit(0)
    if args.destination is not None:
        parser.error("--destination is only used with --pull-reference")

    # Migration paths target a DIFFERENT course than CANVAS_COURSE_ID, so the guard
    # (#27) has to check the TARGET — guarding the env var would verify the course we
    # are migrating away from. --migrate-from CREATES content in the target, which is
    # the largest write this tool makes; --rebind only reads it (its writes are local).
    if args.migrate_from and not args.to:
        print("ERROR: --migrate-from requires --to NEW_COURSE_ID", file=sys.stderr)
        sys.exit(2)
    _mig_target = args.to if args.migrate_from else args.rebind
    if _mig_target:
        _course_guard(CANVAS_BASE_URL, _headers(), _mig_target,
                      "read" if not args.migrate_from else "write" if args.apply else "preview",
                      allow_override=args.allow_enrolled, label="target course")
        sys.exit(cmd_migrate_from(args.migrate_from, args.to, apply=args.apply)
                 if args.migrate_from
                 else cmd_rebind(args.rebind, apply=args.apply))

    # Startup safety guard (#27) — never block --build (local-only, no Canvas call).
    if not args.build:
        _write_mode = bool(args.update is not None) or bool(args.upload) or bool(args.set_todo_dates)
        with _out.refusing("course_refused"):
            _course_guard(CANVAS_BASE_URL, _headers(), CANVAS_COURSE_ID,
                          "write" if _write_mode else "preview" if args.status else "read",
                          allow_override=args.allow_enrolled,
                          label="CANVAS_COURSE_ID")

    if args.init or args.pull == "":
        cmd_init(discard_local=args.discard_local)
    elif args.status:
        cmd_status()
    elif args.update is not None:
        sys.exit(cmd_push(args.update if args.update else None, overwrite=args.overwrite,
                          summary=args.summary))
    elif args.pull_banks:
        sys.exit(cmd_pull_banks())
    elif args.pull:
        cmd_pull(args.pull)
    elif args.build:
        cmd_build()
    elif args.upload:
        cmd_upload(args.upload, args.folder)
    elif args.set_todo_dates:
        cmd_set_todo_dates(args.set_todo_dates)
    elif args.pull_files:
        cmd_pull_files(
            max_file_size=_parse_size(args.max_file_size),
            max_total_size=_parse_size(args.max_total_size),
        )
    elif args.find_file:
        cmd_find_file(args.find_file)
    elif args.pull_file:
        cmd_pull_file(args.pull_file)
    else:
        parser.print_help()


if __name__ == "__main__":
    with _out.running("canvas_sync.py", _REASONS):
        main()

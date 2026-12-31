#!/usr/bin/env python3
"""
canvas_shell_create.py — create a Canvas object shell that doesn't exist yet (#349,
#351), place an already-existing one into one or more modules (#355), or publish
one that already exists once the instructor has checked it (--publish).

WHY THIS EXISTS
  canvas_sync.py's --update only ever PUTs: every `_push_*` function requires a
  `canvas_id`/`page_url` already present in `.canvas/index.json` and refuses
  otherwise ("no canvas_id in index"). There was no path to CREATE a new object
  through the toolkit at all — confirmed against a real course (m119-master) where
  the instructor had to create three new per-project reflection quizzes by hand in
  the Canvas UI, and separately keeps an unpublished "Project # (template)"
  assignment specifically so shells can be duplicated in the UI.

  #349/#350 closed this for quiz/assignment shells. A follow-up sweep of the rest of
  `lib/tools/` (documented in `handoffs/parkinglot.md` and `docs/ROADMAP.md`, #351)
  found the identical shape in 4 more object types: read support and
  update-an-existing-object support, but no create path outside `sync_to_new.py`'s
  whole-course clone (a different tool solving a different problem — migrating an
  entire course into a new shell, not adding one object to a course that already
  exists). This file now covers all six: `quiz`, `assignment`, `page`, `discussion`,
  `module`, `assignment_group`.

  New Quiz creation is deliberately out of scope for this Classic/API-v1 shell
  tool, not missed. New Quizzes use the separate `/api/quiz/v1` surface; their
  content path belongs in `canvas_sync.py` / the New Quiz sync workstream, while
  this tool continues to create only Classic Quiz shells.

  #355 closed a follow-on gap: module placement only ever fired inside
  create_shell()'s success path, once, at creation time — so there was no way to
  place an ALREADY-existing item into a module, and no way to place the SAME item
  into a SECOND module at all (real case: an assignment living in both a weekly
  module and a dedicated per-project module simultaneously). `--module-id` is now
  repeatable, and `--place` places an existing item without creating anything.

WHAT THIS DELIBERATELY DOES NOT DO
  Write the local `course/<module>/<slug>.json` file or `.canvas/index.json` entry
  that canvas_sync.py's normal pull/push cycle depends on. That logic already exists,
  is more involved than it looks (module-relative paths, markdown mirrors, hash
  tracking), and duplicating it here risks drifting from the real thing. Instead:
  create the object (and optionally place it in a module, for the kinds that are
  module-item-eligible), then tell the operator to run `canvas_sync.py --pull` — the
  existing, proven path picks up anything sitting in a module and writes the
  matching local file + index entry itself.

  This also means an item created with no --module-id is real in Canvas (visible in
  the Assignments list / SpeedGrader) but invisible to canvas_sync's own tracking
  until it's placed in a module — the same way canvas_sync's pull already works
  (module-walking, not a course-wide assignments scan). Not a new limitation; the
  existing one, surfaced honestly rather than worked around here. `module` and
  `assignment_group` shells are never module items themselves — Canvas has no such
  relationship — so `--module-id` is refused for those two kinds.

WHY UNPUBLISHED BY DEFAULT
  A student never sees an unpublished item. Same reasoning as every other creation
  tool in this project (peer_review_setup.py, grading_scheme_setup.py) — the instructor
  publishes when ready, not this tool on their behalf. When they are, `--publish`
  publishes one existing item by exact title, as its own run with its own write flag,
  and reads it back before saying it's done. Assignment groups have no
  publish state in Canvas (they're a grading category, not visible content) — the
  unpublished-by-default reasoning doesn't apply and read-back skips that check only
  for this one kind.

WHY THE CREATE IS READ BACK
  Same reason course dates and grading schemes are (#182) — a 200 is not proof the
  write landed as asked. Read back the created object before reporting success.

DRAFT FILE SHAPE (--draft PATH, JSON)
  Common:            {"kind": "quiz" | "assignment" | "page" | "discussion" |
                       "module" | "assignment_group", "title": "...",
                       "description": "..."}
  quiz/assignment only: "points_possible", "due_at", "lock_at", "unlock_at",
                       "assignment_group_id"
  Quiz only:         "quiz_type" (default "assignment"), "time_limit", "allowed_attempts",
                       "show_correct_answers" (bool), "shuffle_answers" (bool),
                       "scoring_policy" ("keep_highest" | "keep_latest" | "keep_average")
                       — Canvas defaults show_correct_answers to TRUE on create, so a
                       quiz meant to hide answers must say so; these three are read
                       back and verified after the create.
  Assignment only:   "submission_types" (default ["online_text_entry"]), "grading_type"
  Page/Discussion:   "description" is the page body / discussion message
  Discussion only:   "is_announcement" (bool, default false)
  Module only:       "position" (int), "unlock_at"
  Assignment group only: "position" (int), "group_weight" (number)

Usage:
  # dry run (default) — validates the draft, shows what would be created
  uv run python lib/tools/canvas_shell_create.py --draft prep_quiz.json

  # create it (unpublished), optionally placed in one or more modules
  uv run python lib/tools/canvas_shell_create.py --draft prep_quiz.json --apply \\
      --module-id 456789 --module-id 456790

  # place an ALREADY-EXISTING item into one or more modules, no --draft needed
  uv run python lib/tools/canvas_shell_create.py --place assignment \\
      --title "Project 3 Compiled Report" --module-id 456789 --module-id 456791 \\
      --apply

  # put it in a certain place in the module, not last (one module at a time, #1114);
  # --draft with --module-id takes --position too
  uv run python lib/tools/canvas_shell_create.py --place assignment \\
      --title "Project 3 Compiled Report" --module-id 456789 --position 4 --apply

  # publish an existing item once the instructor has checked it (students see it)
  uv run python lib/tools/canvas_shell_create.py --publish assignment \\
      --title "Project 3 Compiled Report" --apply

  # then, to track it locally like anything else canvas_sync manages:
  uv run python lib/tools/canvas_sync.py --pull

Requires in .env: CANVAS_API_TOKEN, CANVAS_BASE_URL, and the env var named by
--target (default CANVAS_COURSE_ID).

Exit codes:
  0  created (or already exists by exact title) and verified; published, or already
     published; or a preview
  1  Canvas did not apply the write, read-back disagreed, no item or more than one
     item has the title (--publish, --place), it is unsure whether the change landed, or a
     module's items couldn't be read, so placing it there was Not tried (#839)
  2  configuration / validation error
  3  Canvas didn't give a list a title lookup needed (it refused or didn't answer),
     so the run stopped before changing anything: never read as "none found" (#839);
     or a --place preview couldn't check a module, so it isn't complete (#838)
"""
from __future__ import annotations

import argparse
from _write_flag import add_write_flag  # #585: flags that change Canvas
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import requests
from dotenv import load_dotenv

try:
    from _env_loader import force_utf8_console
except ImportError:
    def force_utf8_console() -> None:
        pass  # No-op if _env_loader not available

import _change_result as _result  # tells a plan how this change ended (#1055)
import _json_report as _out  # --json (#1057)
import _canvas_retry as _cr  # retry a busy Canvas or a dropped connection
import _folders
import canvas_course_guard as guard
from _sync_state import _file_hash
from module_item_move import canvas_position, place_words
from __toolbox_version__ import __version__

try:
    from _env_loader import load_env
    load_env()
except ImportError:
    load_dotenv()

CANVAS_API_TOKEN = os.environ.get("CANVAS_API_TOKEN", "")
_raw_url = os.environ.get("CANVAS_BASE_URL", "").strip().rstrip("/")
if _raw_url and not _raw_url.startswith("http"):
    _raw_url = "https://" + _raw_url
CANVAS_BASE_URL = _raw_url

_TIMEOUT = 20
_REASONS = {  # --json: what each code means, in plain words
    "already_exists": "Canvas already has an item with that title. It was left as it is, and wasn't compared with this one.",
    "already_in_module": "The item is already in this module.",
    "position_unusable": "The module doesn't have that position. The messages say how many items it has.",
    "place_unconfirmed": "The item was added to the module, but Canvas doesn't show it at the position asked for.",
    "module_unreadable": "Canvas didn't give this module's items, so nothing was added to it.",
    # notices: about the whole run
    "not_in_a_module": "The item isn't put in a module, so refreshing the course folder won't bring it in until it is.",
    "refresh_afterwards": "Refresh the course from Canvas afterwards, so the course folder has this.",
    # why nothing was sent
    "settings_missing": "The Canvas address, token or course isn't set up in this folder.",
    "options_unclear": "The options don't name one thing to do, or leave something out. The messages say what.",
    "draft_unusable": "The file describing the new item can't be used. The messages say why.",
    "course_refused": "The course check refused this course.",
    "refresh_first": "The course folder doesn't match Canvas for this item. Refresh it from Canvas first.",
    "unsent_changes": "The course folder has changes to this item that Canvas doesn't have yet, and publishing would show students those too.",
}


def _in_module(module_id: str) -> str:
    return f"module-{module_id}"
_VALID_GRADING_TYPES = {"pass_fail", "percent", "letter_grade", "gpa_scale", "points", "not_graded"}
_VALID_QUIZ_TYPES = {"practice_quiz", "assignment", "graded_survey", "survey"}
_VALID_SCORING_POLICIES = {"keep_highest", "keep_latest", "keep_average"}
# Quiz settings that are sent on create AND verified on read-back (a 200 is not
# proof the setting landed — same doctrine as the title/published read-back).
_QUIZ_VERIFIED_SETTINGS = ("show_correct_answers", "shuffle_answers", "scoring_policy")
_DATE_FIELDS = ("due_at", "lock_at", "unlock_at")
_VALID_KINDS = {"quiz", "assignment", "page", "discussion", "module", "assignment_group"}
# Module items in Canvas can only point at these types — module/assignment_group
# shells are never module items themselves (no such relationship exists).
_MODULE_ITEM_KINDS = {"quiz", "assignment", "page", "discussion"}
# endpoint suffix, the field Canvas returns the title/name under
_KIND_ENDPOINT = {
    "quiz": "/quizzes",
    "assignment": "/assignments",
    "page": "/pages",
    "discussion": "/discussion_topics",
    "module": "/modules",
    "assignment_group": "/assignment_groups",
}
_KIND_NAME_FIELD = {
    "quiz": "title",
    "assignment": "name",
    "page": "title",
    "discussion": "title",
    "module": "name",
    "assignment_group": "name",
}
# Canvas Pages are addressed by url slug, not numeric id, in API paths.
_KIND_ID_FIELD = {"page": "url"}
# Assignment groups have no publish state in Canvas — a grading category, not content.
_KINDS_WITHOUT_PUBLISH_STATE = {"assignment_group"}


def _headers() -> dict:
    return {"Authorization": f"Bearer {CANVAS_API_TOKEN}", "Content-Type": "application/json"}


def _get(endpoint: str) -> dict | list | None:
    try:
        resp = requests.get(f"{CANVAS_BASE_URL}/api/v1{endpoint}", headers=_headers(),
                            params={"per_page": 100}, timeout=_TIMEOUT)
    except Exception:
        return None
    if resp.status_code >= 400:
        return None
    try:
        return resp.json()
    except Exception:
        return None


def _plural(kind: str) -> str:
    """'quizzes', 'pages', 'assignment groups': a kind in plain words, plural."""
    return {"quiz": "quizzes", "assignment_group": "assignment groups"}.get(kind, f"{kind}s")


def _list_words(endpoint: str) -> str:
    """The course's words for a list this tool reads (#460)."""
    m = re.search(r"/modules/(\d+)/items$", endpoint)
    if m:
        return f"the items of module {m.group(1)}"
    last = endpoint.rstrip("/").rsplit("/", 1)[-1]
    return "the course's " + {"discussion_topics": "discussions",
                              "assignment_groups": "assignment groups"}.get(last, last)


class ReadFailed(Exception):
    """A list Canvas didn't give. Never the same as "none found" (#839)."""

    def __init__(self, endpoint: str, status: int = 0, why: str = ""):
        self.endpoint, self.status = endpoint, status
        reason = why or (f"HTTP {status}" if status else "no answer")
        super().__init__(f"Canvas didn't give {_list_words(endpoint)} ({reason}; {endpoint})")


def _get_all(endpoint: str) -> list:
    """Every page of a Canvas list, following its `Link: rel="next"` (#839). Raises
    ReadFailed when any page fails, so a lookup never reads a failure as "none"."""
    url: str | None = f"{CANVAS_BASE_URL}/api/v1{endpoint}"
    params: dict | None = {"per_page": 100}
    items: list = []
    while url:
        try:  # retried through a busy Canvas or a dropped connection (P-LL7)
            resp = _cr.request("GET", url, client=requests, headers=_headers(),
                               params=params, timeout=_TIMEOUT)
        except requests.RequestException:
            raise ReadFailed(endpoint) from None
        if resp.status_code >= 400:
            raise ReadFailed(endpoint, resp.status_code)
        try:
            page = resp.json()
        except ValueError:
            raise ReadFailed(endpoint, resp.status_code, "its answer wasn't readable") from None
        if not isinstance(page, list):
            raise ReadFailed(endpoint, resp.status_code, "its answer wasn't a list")
        items.extend(page)
        url = (resp.links or {}).get("next", {}).get("url")
        params = None  # the next link carries them
    return items


def _post(endpoint: str, form: dict) -> tuple[dict | None, str]:
    try:
        resp = requests.post(f"{CANVAS_BASE_URL}/api/v1{endpoint}", headers=_headers(),
                             json=form, timeout=_TIMEOUT)
    except Exception as e:
        _cr.count(None, e)
        return None, str(e)
    _cr.count(resp.status_code)
    if resp.status_code >= 400:
        return None, f"HTTP {resp.status_code}: {resp.text[:300]}"
    try:
        return resp.json(), ""
    except Exception:
        return None, "response was not JSON"


def _put_form(endpoint: str, form: dict) -> tuple[str, str]:
    """A form-encoded PUT (P-LL1: nested `parent[child]` writes go form-encoded).
    Returns (outcome, detail): outcome is "ok", "refused" (Canvas said no, 4xx) or
    "no answer" (a dropped connection, a timeout, or a 5xx: it may have landed)."""
    try:
        resp = requests.put(f"{CANVAS_BASE_URL}/api/v1{endpoint}",
                            headers={"Authorization": f"Bearer {CANVAS_API_TOKEN}"},
                            data=form, timeout=_TIMEOUT)
    except Exception as e:
        _cr.count(None, e)
        return "no answer", type(e).__name__
    _cr.count(resp.status_code)
    if 400 <= resp.status_code < 500:
        return "refused", f"HTTP {resp.status_code}"
    if resp.status_code >= 500:
        return "no answer", f"HTTP {resp.status_code}"
    return "ok", ""


# ---------------------------------------------------------------------------
# Draft parsing + payload building (PURE)
# ---------------------------------------------------------------------------

def load_draft(path: str) -> dict:
    """Read and lightly normalize the draft file. Raises ValueError on bad JSON —
    caller turns that into exit code 2, never a traceback at the operator."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ValueError(f"draft file not found: {path}") from None
    except json.JSONDecodeError as e:
        raise ValueError(f"{path} is not valid JSON: {e}") from None
    if not isinstance(data, dict):
        raise ValueError(f"{path} must contain a JSON object, not a {type(data).__name__}")
    return data


def validate_draft(draft: dict) -> list[str]:
    """What's wrong with this draft, if anything. Empty list = ready to create.
    Refuses a shape Canvas would accept-but-render-wrong, same reasoning as
    grading_scheme_setup.py's validate_tiers — a retype is cheap, a confusing
    shell in front of students is not (mitigated further by unpublished-by-default,
    but the fields should still be sane before any write)."""
    errors = []
    kind = draft.get("kind")
    if kind not in _VALID_KINDS:
        errors.append(f'"kind" must be one of {sorted(_VALID_KINDS)}')
    if not (draft.get("title") or "").strip():
        errors.append('"title" is required and must be non-empty')
    pts = draft.get("points_possible")
    if pts is not None and (not isinstance(pts, (int, float)) or pts < 0):
        errors.append('"points_possible" must be a non-negative number')
    gt = draft.get("grading_type")
    if gt is not None and gt not in _VALID_GRADING_TYPES:
        errors.append(f'"grading_type" {gt!r} is not one of {sorted(_VALID_GRADING_TYPES)}')
    qt = draft.get("quiz_type")
    if qt is not None and qt not in _VALID_QUIZ_TYPES:
        errors.append(f'"quiz_type" {qt!r} is not one of {sorted(_VALID_QUIZ_TYPES)}')
    for flag in ("show_correct_answers", "shuffle_answers"):
        v = draft.get(flag)
        if v is not None and not isinstance(v, bool):
            errors.append(f'"{flag}" must be true or false')
    sp = draft.get("scoring_policy")
    if sp is not None and sp not in _VALID_SCORING_POLICIES:
        errors.append(f'"scoring_policy" {sp!r} is not one of {sorted(_VALID_SCORING_POLICIES)}')
    elif sp is not None and draft.get("allowed_attempts") in (None, 1):
        # Canvas applies a scoring policy only to a quiz with several attempts, so it
        # may not keep one here; refuse before the quiz exists, not after.
        errors.append('"scoring_policy" only applies when students get more than one attempt '
                      '(set "allowed_attempts" above 1, or -1 for unlimited)')
    st = draft.get("submission_types")
    if st is not None and (not isinstance(st, list) or not st):
        errors.append('"submission_types" must be a non-empty list when given')
    for field in _DATE_FIELDS:
        v = draft.get(field)
        if v is not None and not isinstance(v, str):
            errors.append(f'"{field}" must be an ISO 8601 date string, e.g. "2026-10-01T05:59:00Z"')
    ia = draft.get("is_announcement")
    if ia is not None and not isinstance(ia, bool):
        errors.append('"is_announcement" must be true or false')
    pos = draft.get("position")
    if pos is not None and (not isinstance(pos, int) or isinstance(pos, bool) or pos < 1):
        errors.append('"position" must be a positive integer')
    gw = draft.get("group_weight")
    if gw is not None and (not isinstance(gw, (int, float)) or gw < 0):
        errors.append('"group_weight" must be a non-negative number')
    return errors


def build_assignment_payload(draft: dict) -> dict:
    """Canvas's POST /assignments shape — a nested dict, matching canvas_sync.py's
    own _post()/_put() convention (json=payload, not form-encoded bracket keys;
    those are two different wire formats and mixing them sends Canvas a body it
    silently ignores every field of)."""
    assignment: dict = {
        "name": draft["title"],
        "description": draft.get("description") or "",
        "published": False,
        "submission_types": draft.get("submission_types") or ["online_text_entry"],
    }
    if draft.get("points_possible") is not None:
        assignment["points_possible"] = draft["points_possible"]
    if draft.get("grading_type"):
        assignment["grading_type"] = draft["grading_type"]
    if draft.get("assignment_group_id"):
        assignment["assignment_group_id"] = draft["assignment_group_id"]
    for field in _DATE_FIELDS:
        if draft.get(field):
            assignment[field] = draft[field]
    return {"assignment": assignment}


def build_quiz_payload(draft: dict) -> dict:
    """Canvas's POST /quizzes shape. Dates go on the quiz itself at create time —
    unlike an UPDATE, where _push_quiz's own comment notes the quiz endpoint ignores
    due_at and dates must go through the linked assignment instead."""
    quiz: dict = {
        "title": draft["title"],
        "description": draft.get("description") or "",
        "published": False,
        "quiz_type": draft.get("quiz_type") or "assignment",
    }
    if draft.get("points_possible") is not None:
        quiz["points_possible"] = draft["points_possible"]
    if draft.get("time_limit") is not None:
        quiz["time_limit"] = draft["time_limit"]
    if draft.get("allowed_attempts") is not None:
        quiz["allowed_attempts"] = draft["allowed_attempts"]
    for setting in _QUIZ_VERIFIED_SETTINGS:
        if draft.get(setting) is not None:
            quiz[setting] = draft[setting]
    # grading_type is stored on the quiz's linked Assignment, applied and verified
    # by create_shell() after Canvas returns assignment_id.
    if draft.get("assignment_group_id"):
        quiz["assignment_group_id"] = draft["assignment_group_id"]
    for field in _DATE_FIELDS:
        if draft.get(field):
            quiz[field] = draft[field]
    return {"quiz": quiz}


def build_page_payload(draft: dict) -> dict:
    """Canvas's POST /pages shape. Same wrapper-key convention as quiz/assignment —
    the existing canvas_pages.py's upsert_page() already proves this wire format."""
    return {"wiki_page": {
        "title": draft["title"],
        "body": draft.get("description") or "",
        "published": False,
    }}


def build_discussion_payload(draft: dict) -> dict:
    """Canvas's POST /discussion_topics shape — flat, NOT wrapped in a
    "discussion_topic" key. Matches canvas_sync.py's own _push_discussion(), which
    PUTs this same endpoint with a flat body; the Discussion Topics API (unlike
    quizzes/assignments/pages) never uses a wrapper key."""
    return {
        "title": draft["title"],
        "message": draft.get("description") or "",
        "published": False,
        "is_announcement": bool(draft.get("is_announcement", False)),
    }


def build_module_payload(draft: dict) -> dict:
    """Canvas's POST /modules shape — proven wire format, already used by
    sync_to_new.py's create_module() for whole-course clones."""
    module: dict = {"name": draft["title"], "published": False}
    if draft.get("position") is not None:
        module["position"] = draft["position"]
    if draft.get("unlock_at"):
        module["unlock_at"] = draft["unlock_at"]
    return {"module": module}


def build_assignment_group_payload(draft: dict) -> dict:
    """Canvas's POST /assignment_groups shape — FLAT, NOT wrapped in an
    "assignment_group" key, unlike quiz/assignment/page/module. Caught on a sandbox,
    not assumed: sync_to_new.py's create_assignment_group() wraps it (matching the
    other 4 kinds' convention) and that assumption was wrong for this one endpoint —
    a wrapped POST returns 200 but silently creates a group named "Assignments" with
    group_weight 0, ignoring every field sent. No "published" field either —
    assignment groups have no publish state in Canvas."""
    ag: dict = {"name": draft["title"]}
    if draft.get("position") is not None:
        ag["position"] = draft["position"]
    if draft.get("group_weight") is not None:
        ag["group_weight"] = draft["group_weight"]
    return ag


_KIND_BUILDER = {
    "quiz": lambda d: build_quiz_payload(d),
    "assignment": lambda d: build_assignment_payload(d),
    "page": lambda d: build_page_payload(d),
    "discussion": lambda d: build_discussion_payload(d),
    "module": lambda d: build_module_payload(d),
    "assignment_group": lambda d: build_assignment_group_payload(d),
}


# Modules are left out on purpose: publishing a module through the API also
# publishes every item in it (Canvas's module update calls publish_items! unless
# told to skip, L2).
_PUBLISH_KINDS = {"quiz", "assignment", "page", "discussion"}
# The form field Canvas reads `published` from on each kind's update (PUT).
_PUBLISH_FIELD = {"assignment": "assignment[published]", "quiz": "quiz[published]",
                  "page": "wiki_page[published]", "discussion": "published"}


def build_publish_payload(kind: str) -> dict:
    return {_PUBLISH_FIELD[kind]: "true"}


def build_module_item_payload(kind: str, content_id, title: str) -> dict:
    """content_id is the Canvas numeric id for quiz/assignment/discussion, or the
    page's url slug for a Page (Canvas's module-item API takes `page_url` instead
    of `content_id` for that one type)."""
    item_type = {"quiz": "Quiz", "assignment": "Assignment",
                 "page": "Page", "discussion": "Discussion"}[kind]
    item: dict = {"title": title, "type": item_type}
    if kind == "page":
        item["page_url"] = content_id
    else:
        item["content_id"] = content_id
    return {"module_item": item}


def print_plan(draft: dict) -> None:
    kind = draft.get("kind", "?")
    print(f"  kind:            {kind}")
    print(f"  title:           {draft.get('title')}")
    if kind == "quiz":
        if draft.get("points_possible") is not None:
            print(f"  points_possible: {draft['points_possible']}  "
                  "(sent, but Canvas derives a quiz's points from its questions —")
            print("                   this won't take effect until questions are added;")
            print("                   verified for real on a sandbox, #349)")
        print(f"  quiz_type:       {draft.get('quiz_type', 'assignment')}")
        if draft.get("grading_type"):
            print(f"  grading_type:    {draft['grading_type']} (linked assignment)")
        for setting in _QUIZ_VERIFIED_SETTINGS:
            if draft.get(setting) is not None:
                print(f"  {setting}: {draft[setting]}")
        for field in _DATE_FIELDS:
            if draft.get(field):
                print(f"  {field}:          {draft[field]}")
        if draft.get("assignment_group_id"):
            print(f"  assignment_group_id: {draft['assignment_group_id']}")
    elif kind == "assignment":
        print(f"  points_possible: {draft.get('points_possible', '(none)')}")
        print(f"  submission_types:{draft.get('submission_types', ['online_text_entry'])}")
        for field in _DATE_FIELDS:
            if draft.get(field):
                print(f"  {field}:          {draft[field]}")
        if draft.get("assignment_group_id"):
            print(f"  assignment_group_id: {draft['assignment_group_id']}")
    elif kind == "discussion":
        print(f"  is_announcement: {bool(draft.get('is_announcement', False))}")
    elif kind == "module":
        if draft.get("position") is not None:
            print(f"  position:        {draft['position']}")
        if draft.get("unlock_at"):
            print(f"  unlock_at:       {draft['unlock_at']}")
    elif kind == "assignment_group":
        if draft.get("position") is not None:
            print(f"  position:        {draft['position']}")
        if draft.get("group_weight") is not None:
            print(f"  group_weight:    {draft['group_weight']}")


# ---------------------------------------------------------------------------
# Writes (each read back — a 200 is not proof it landed, #182)
# ---------------------------------------------------------------------------

def find_existing(course_id: str, kind: str, title: str) -> dict | None:
    """An object already carrying this exact title, if any — idempotency by title,
    same convention as every other creation tool in this project."""
    endpoint = _KIND_ENDPOINT[kind]
    name_field = _KIND_NAME_FIELD[kind]
    for obj in _get_all(f"/courses/{course_id}{endpoint}"):
        if isinstance(obj, dict) and (obj.get(name_field) or "").strip() == title.strip():
            return obj
    return None


def _setting_not_kept(setting: str, want) -> str:
    """The course-words consequence of Canvas not keeping one quiz setting."""
    if setting == "show_correct_answers":
        return ("students will see the correct answers after submitting" if want is False
                else "students won't see the correct answers after submitting")
    if setting == "shuffle_answers":
        return "answers will be shuffled" if want is False else "answers won't be shuffled"
    return f"the quiz won't {want.replace('_', ' ')} score"


def create_shell(course_id: str, draft: dict) -> tuple[dict | None, str]:
    kind = draft["kind"]
    endpoint = _KIND_ENDPOINT[kind]
    name_field = _KIND_NAME_FIELD[kind]
    id_field = _KIND_ID_FIELD.get(kind, "id")

    created, err = _post(f"/courses/{course_id}{endpoint}", _KIND_BUILDER[kind](draft))
    if not created:
        return None, err
    _out.about(item_id=str(created.get(id_field)))  # said even if a check below fails
    # Classic Quiz's grading_type belongs to its linked Assignment resource, not
    # the Quizzes API payload. Apply it through the assignment endpoint, then read
    # it back; otherwise Canvas silently leaves the default points grading scheme.
    if kind == "quiz" and draft.get("grading_type"):
        assignment_id = created.get("assignment_id")
        if not assignment_id:
            return None, (f"Canvas created the quiz but did not return its linked assignment id; "
                          f"grading type {draft['grading_type']!r} was not applied. Check quiz "
                          f"{created.get('id')} in Canvas before re-running.")
        outcome, detail = _put_form(
            f"/courses/{course_id}/assignments/{assignment_id}",
            {"assignment[grading_type]": draft["grading_type"]},
        )
        if outcome != "ok":
            return None, (f"Canvas created the quiz, but its grading type could not be set "
                          f"({detail}); check quiz {created.get('id')} before re-running.")
        assignment = _get(f"/courses/{course_id}/assignments/{assignment_id}")
        if not isinstance(assignment, dict) or assignment.get("grading_type") != draft["grading_type"]:
            return None, (f"Canvas created the quiz but its grading type did not read back as "
                          f"{draft['grading_type']!r}; check quiz {created.get('id')} before re-running.")
    back = _get(f"/courses/{course_id}{endpoint}/{created[id_field]}")
    if not isinstance(back, dict) or (back.get(name_field) or "").strip() != draft["title"].strip():
        return None, (f"Canvas reported success but the {kind} did not read back intact "
                      f"({id_field} {created.get(id_field)}). Check it in Canvas before re-running.")
    if kind not in _KINDS_WITHOUT_PUBLISH_STATE and back.get("published"):
        return None, f"Canvas created the {kind} but it came back published, not unpublished as asked."
    if kind == "quiz":
        for setting in _QUIZ_VERIFIED_SETTINGS:
            want = draft.get(setting)
            if want is not None and back.get(setting) != want:
                return None, (f"Canvas created the quiz but didn't keep its settings: "
                              f"{_setting_not_kept(setting, want)}. Fix it in the quiz's "
                              "settings in Canvas before students see it "
                              f"(quiz id {created.get(id_field)}; {setting} is "
                              f"{back.get(setting)!r}, asked for {want!r}).")
    return back, ""


def same_quiz(course_id: str, draft: dict, quiz: dict) -> bool:
    """Whether a quiz in Canvas has everything this draft sets. Its points and published
    state aren't compared: its questions and publishing it change those."""
    from _plan_look import same_shown
    from canvas_sync import _norm_dt
    for key, want in build_quiz_payload(draft)["quiz"].items():
        have = quiz.get(key)
        if key in ("published", "points_possible"):
            continue
        if not (same_shown(want, have or "") if key == "description" else
                _norm_dt(want) == _norm_dt(have) if key in _DATE_FIELDS else
                (have or "").strip() == want.strip() if key == "title" else
                str(have) == str(want)):
            return False
    if draft.get("grading_type"):  # kept on the quiz's assignment
        linked = _get(f"/courses/{course_id}/assignments/{quiz.get('assignment_id')}")
        return isinstance(linked, dict) and linked.get("grading_type") == draft["grading_type"]
    return True


def _quiz_state(quiz: dict, *more) -> str:
    """A fingerprint of a quiz's settings, and of `more`."""
    kept = {k: quiz.get(k) for k in ("id", "title", "description", "quiz_type", "time_limit",
                                     "allowed_attempts", "assignment_group_id",
                                     *_QUIZ_VERIFIED_SETTINGS, *_DATE_FIELDS)}
    return _text_hash(json.dumps([kept, *more], sort_keys=True, default=str))


def _look(course_id: str, draft: dict, quizzes: list[dict], module_ids: list[str]) -> dict:
    """What Canvas has now for a quiz a plan creates (#1055)."""
    found = {"item": f"New quiz:{draft['title'].strip()}", "state": "absent", "there": False, "problem": None}
    if len(quizzes) > 1:
        return {**found, "state": None, "problem": "item_not_found"}
    if not quizzes:
        return found
    quiz = quizzes[0]
    placed = [item_in_module(course_id, m, "quiz", quiz["id"]) for m in module_ids]
    same = same_quiz(course_id, draft, quiz)
    # "part": made as this plan makes it, but not in every module yet, so it can go on
    return {**found, "state": _quiz_state(quiz, placed), "there": same and all(placed),
            "part": same and not all(placed) and not quiz.get("published"),
            "problem": None if same else "title_taken"}


def _module_items(course_id: str, module_id: str) -> list[dict]:
    """Raises ReadFailed when Canvas doesn't give the module's items (#839). A caller
    that may run after a change must catch it: main() reads an uncaught ReadFailed
    as a title lookup's, "stopped before changing anything"."""
    return [i for i in _get_all(f"/courses/{course_id}/modules/{module_id}/items") if isinstance(i, dict)]


def _place_of(items: list[dict], kind: str, content_id) -> int:
    """This item's place among a module's items, counting from 1; 0 when it isn't there."""
    item_type = {"quiz": "Quiz", "assignment": "Assignment",
                 "page": "Page", "discussion": "Discussion"}[kind]
    field = "page_url" if kind == "page" else "content_id"
    return next((n for n, it in enumerate(items, 1)
                 if it.get("type") == item_type and it.get(field) == content_id), 0)


def item_in_module(course_id: str, module_id: str, kind: str, content_id) -> bool:
    """True if an item of this type/content already sits in this module — the
    module-item equivalent of find_existing()'s idempotency-by-title, so placing
    the same item into the same module twice is a no-op, not a duplicate row."""
    return bool(_place_of(_module_items(course_id, module_id), kind, content_id))


def position_problem(items: list[dict], position: int | None) -> str:
    """Why a new item can't go at `position` among a module's items, or "". #1114"""
    if position is None or position <= len(items) + 1:
        return ""
    return (f"the module has {len(items)} item(s), so a new one can go at position 1 to "
            f"{len(items) + 1}, not {position}")


def add_to_module(course_id: str, module_id: str, kind: str, content_id,
                  title: str, position: int | None = None) -> tuple[str, str]:
    """Returns (status, error). status is 'added', 'already_in_module', 'not_tried'
    (the module's items couldn't be read, #839), 'no_position' (the module is shorter), 'misplaced'
    (added, but not shown at `position`), or 'error'."""
    try:
        items = _module_items(course_id, module_id) if position else []
        there = (_place_of(items, kind, content_id) if position
                 else item_in_module(course_id, module_id, kind, content_id))
    except ReadFailed as e:  # #839: can't tell, so don't add a possible duplicate
        return "not_tried", f"{e}, so whether it's already there couldn't be checked"
    if there:
        return "already_in_module", ""
    problem = position_problem(items, position)
    if problem:
        return "no_position", problem
    payload = build_module_item_payload(kind, content_id, title)
    if position:
        payload["module_item"]["position"] = canvas_position(items, position)
    created, err = _post(f"/courses/{course_id}/modules/{module_id}/items", payload)
    if not created:
        return "error", err
    if position:
        try:
            place = _place_of(_module_items(course_id, module_id), kind, content_id)
        except ReadFailed as e:
            return "misplaced", f"its place couldn't be checked: {e}"
        if place != position:
            return "misplaced", (f"Canvas shows it at position {place}, not {position}" if place
                                 else "Canvas doesn't show it in the module yet")
    return "added", ""


def place_in_modules(course_id: str, kind: str, content_id, title: str,
                     module_ids: list[str], position: int | None = None) -> bool:
    """Places (idempotently) into every module in module_ids — attempts all of
    them even if one fails (#355: a course-wide-per-module network hiccup
    shouldn't block placement into the OTHER modules), and prints a per-module
    line so a partial failure is never silently swallowed. Returns True iff
    every module succeeded (added or already there)."""
    all_ok = True
    for module_id in module_ids:
        change, before = _in_module(module_id), dict(_cr.WRITES)
        _out.sending(change)
        status, err = add_to_module(course_id, module_id, kind, content_id, title, position)
        _out.ended(change, *((_out.DONE, None) if status == "added" else
                             (_out.DONE, "already_in_module") if status == "already_in_module" else
                             (_out.UNSURE, "place_unconfirmed") if status == "misplaced" else
                             (_out.NOT_DONE, "position_unusable") if status == "no_position" else
                             (_out.NOT_DONE, "module_unreadable") if status == "not_tried" else
                             _out.by_writes(before, "partly_landed")))
        if status == "added":
            print(f"  ✓ added to module {module_id}" + (f" at position {position}" if position else ""))
        elif status == "misplaced":
            print(f"  ⚠ added to module {module_id}, but {err}. Move it with module_item_move.py "
                  "(the same module as from and to, with --position).")
            all_ok = False
        elif status == "already_in_module":
            print(f"  ✓ already in module {module_id} — nothing to do"
                  + (" (module_item_move.py moves it)" if position else ""))
        elif status in ("not_tried", "no_position"):  # #839: nothing sent to this module
            print(f"  – Not tried for module {module_id}: {err}")
            all_ok = False
        else:
            print(f"  ✗ ERROR adding to module {module_id}: {err}")
            all_ok = False
    return all_ok


def main() -> int:
    force_utf8_console()  # #123

    ap = argparse.ArgumentParser(
        description="Create a Canvas object shell (quiz, assignment, page, discussion, "
                    "module, or assignment group), unpublished — or place an "
                    "already-existing one into one or more modules (--place), or "
                    "publish one (--publish).")
    ap.add_argument("--version", action="version", version=f"canvas-toolbox {__version__}")
    ap.add_argument("--draft", default=None, metavar="PATH",
                    help="Local JSON file describing the shell to CREATE — see this "
                         "file's own docstring for the shape. Mutually exclusive "
                         "with --place.")
    ap.add_argument("--place", choices=sorted(_MODULE_ITEM_KINDS), default=None,
                    help="Place an ALREADY-EXISTING item of this kind into one or "
                         "more modules (#355), instead of creating anything. "
                         "Requires --title and at least one --module-id.")
    ap.add_argument("--publish", choices=sorted(_PUBLISH_KINDS), default=None,
                    help="Publish an ALREADY-EXISTING item of this kind, so students "
                         "can see it, instead of creating anything. Requires --title. "
                         "Read back from Canvas before it reports done. A New Quiz "
                         "is listed as an assignment. Modules aren't offered: Canvas "
                         "publishes every item in a module along with it.")
    ap.add_argument("--title", default=None,
                    help="Exact title of the existing item to place or publish — only "
                         "used with --place or --publish.")
    ap.add_argument("--module-id", action="append", default=[],
                    help="Place the item in this module. Repeatable — pass "
                         "--module-id more than once to place into 2+ modules "
                         "(#355). Only valid for kind in "
                         f"{sorted(_MODULE_ITEM_KINDS)} — modules and assignment "
                         "groups are never module items themselves. With --draft "
                         "and omitted, the created item is left unfiled (real in "
                         "Canvas, but invisible to canvas_sync's own tracking "
                         "until placed in a module).")
    ap.add_argument("--position", type=int, default=None,
                    help="Where in the module the item goes, counting from 1 (#1114). With "
                         "exactly one --module-id. Omitted, Canvas puts it last. An item "
                         "already in the module isn't moved: module_item_move.py does that.")
    ap.add_argument("--target", default="CANVAS_COURSE_ID",
                    help="Env var holding the course id (default CANVAS_COURSE_ID)")
    ap.add_argument("--course-id", default=None, help="Literal course id; overrides --target")
    add_write_flag(ap, "--apply", action="store_true",
                    help="Write to Canvas. Without this the run is a dry run.")
    ap.add_argument("--allow-enrolled", action="store_true",
                    help="change a course with students: after a plain yes to the "
                         "question the toolkit prints, for this change only")
    ap.add_argument("--json", action="store_true",
                    help="Print the preview, the result or the refusal as JSON, for a program "
                         "to read; the messages go to stderr.")
    args = ap.parse_args()
    _out.start(args.json)

    if not CANVAS_API_TOKEN or not CANVAS_BASE_URL:
        _out.refuse("settings_missing")
        print("ERROR: CANVAS_API_TOKEN and CANVAS_BASE_URL must be set.")
        return 2
    course_id = (args.course_id or os.environ.get(args.target, "")).strip()
    if not course_id:
        _out.refuse("settings_missing")
        source = "--course-id" if args.course_id else f"${args.target}"
        print(f"ERROR: course ID not found via {source}.")
        print("       Set the env var, or pass --course-id <id> directly.")
        return 2

    _out.about(course_id=course_id)
    modes = [m for m in ("draft", "place", "publish") if getattr(args, m)]
    if len(modes) > 1:
        _out.refuse("options_unclear")
        print("ERROR: --draft (create), --place (place an existing item) and --publish "
              "(publish an existing item) are mutually exclusive.")
        return 2
    if not modes:
        _out.refuse("options_unclear")
        print("ERROR: one of --draft, --place or --publish is required.")
        return 2

    if args.position is not None and (args.position < 1 or args.publish or len(set(args.module_id)) != 1):
        _out.refuse("options_unclear")
        print("ERROR: --position is a place counting from 1, used with exactly one --module-id.")
        return 2

    try:
        if args.publish:
            return _run_publish(course_id=course_id, kind=args.publish, title=args.title,
                                apply=args.apply, allow_enrolled=args.allow_enrolled)
        if args.place:
            return _run_place(course_id=course_id, kind=args.place, title=args.title,
                              module_ids=args.module_id, position=args.position, apply=args.apply,
                              allow_enrolled=args.allow_enrolled)
        return _run_create(course_id=course_id, draft_path=args.draft,
                           module_ids=args.module_id, position=args.position, apply=args.apply,
                           allow_enrolled=args.allow_enrolled)
    except ReadFailed as e:
        _out.refuse("canvas_unreachable")
        # #839: every title lookup comes before the run's first change.
        print(f"\nStopped before changing anything: {e}, so the run can't tell what's "
              "already there. Safe to run again once Canvas answers.")
        return 3


def _run_place(*, course_id: str, kind: str, title: str | None, module_ids: list[str],
               apply: bool, allow_enrolled: bool, position: int | None = None) -> int:
    if not title or not title.strip():
        _out.refuse("options_unclear")
        print("ERROR: --place requires --title (the exact title of the existing item).")
        return 2
    if not module_ids:
        _out.refuse("options_unclear")
        print("ERROR: --place requires at least one --module-id.")
        return 2
    module_ids = list(dict.fromkeys(module_ids))  # a module named twice is placed once

    print(f"Place existing {kind}: {title}"
          f"   ({'MAKING THE CHANGE' if apply else 'PREVIEW — add --apply to make the change'})")
    for module_id in module_ids:
        print(f"  module:          {module_id}")

    with _out.refusing("course_refused"):
        guard.enforce(base_url=CANVAS_BASE_URL, headers=_headers(), course_id=course_id,
                      mode="write" if apply else "preview",
                      allow_override=allow_enrolled, label="shell-create target")

    id_field = _KIND_ID_FIELD.get(kind, "id")
    matches = find_all_by_title(course_id, kind, title)
    if not matches:
        _out.refuse("item_not_found")
        print(f"\nERROR: no existing {kind} titled {title!r} found in course {course_id}.")
        return 1
    if len(matches) > 1:
        _out.refuse("item_not_found")
        # #838: placing changes what students see in a module, so a title two items
        # share stops the run, as --publish does, instead of picking the first.
        print(f"\nStopped: {len(matches)} {_plural(kind)} are titled {title!r} "
              f"({', '.join(str(m.get(id_field)) for m in matches)}). Rename one in "
              "Canvas so the title is unique, then run again. Nothing was placed.")
        return 1
    existing = matches[0]
    ident = existing[id_field]
    print(f"\n  found existing {kind} ({id_field} {ident})")

    if not apply:
        return _preview_placement(course_id, kind, ident, module_ids, position)

    _placing(module_ids, position)
    _out.notice("refresh_afterwards")
    _out.applying()
    ok = place_in_modules(course_id, kind, ident, title, module_ids, position)
    if not ok:
        return 1
    print(f"\nNext: run `uv run python lib/tools/canvas_refresh.py` to track this "
          f"{kind} locally like everything else canvas_sync manages.")
    return 0


def _expected(position: int | None) -> str | None:
    return f"position {position}" if position else None


def _placing(module_ids: list[str], position: int | None = None) -> None:
    for module_id in module_ids:
        _out.change(_in_module(module_id), "add to module", expected=_expected(position))


def _preview_placement(course_id: str, kind: str, content_id, module_ids: list[str],
                       position: int | None = None) -> int:
    """The preview of --place: for each module, whether --apply would add the item or
    it's already there, by the same check --apply uses (#838). Run again after
    --apply, it shows what landed. 0 when every module was checked; 3 when one couldn't
    be, so the preview isn't complete (nothing is changed either way)."""
    print()
    _out.preview_ready()
    to_add, unchecked = 0, []
    for module_id in module_ids:
        try:
            items = _module_items(course_id, module_id) if position else []
            there = (_place_of(items, kind, content_id) if position
                     else item_in_module(course_id, module_id, kind, content_id))
        except ReadFailed as e:  # a preview: nothing has changed, so report and go on
            print(f"  ? couldn't check module {module_id}: {e}")
            unchecked.append(module_id)
            _out.change(_in_module(module_id), "add to module", reason="module_unreadable")
            continue
        problem = "" if there else position_problem(items, position)
        _out.change(_in_module(module_id), "add to module", expected=_expected(position),
                    reason="already_in_module" if there else "position_unusable" if problem else None)
        if there:
            print(f"  already in module {module_id}"
                  + (f", at position {there}. This doesn't move it; module_item_move.py does"
                     if position and position != there else ""))
        elif problem:
            print(f"  can't add to module {module_id}: {problem}. Nothing was changed.")
            return 2
        else:
            print(f"  will add to module {module_id}"
                  + (f" at position {position}, {place_words(items, position)}" if position else ""))
            to_add += 1
    print(f"\n--apply would make {to_add} placement(s)"
          + (f"; {len(unchecked)} module(s) couldn't be checked, so this preview isn't "
             "complete. Nothing was changed. Run it again once Canvas answers."
             if unchecked else "."))
    if unchecked:
        return 3
    if to_add:
        print("Re-run with --apply to place it.")
    return 0


def find_all_by_title(course_id: str, kind: str, title: str) -> list[dict]:
    """Every object of this kind carrying this exact title. Publishing shows an item
    to students, so a title shared by two items must stop the run, not pick one."""
    endpoint = _KIND_ENDPOINT[kind]
    name_field = _KIND_NAME_FIELD[kind]
    return [o for o in _get_all(f"/courses/{course_id}{endpoint}")
            if isinstance(o, dict) and (o.get(name_field) or "").strip() == title.strip()]


# ---------------------------------------------------------------------------
# Publishing through the course folder (#920)
# ---------------------------------------------------------------------------

# The type the course folder's index gives each kind this tool publishes.
_FOLDER_TYPE = {"assignment": "Assignment", "quiz": "Quiz", "discussion": "Discussion",
                "page": "Page"}


def _index(root: Path) -> dict:
    return json.loads((root / ".canvas" / "index.json").read_text(encoding="utf-8"))


def folder_copies(root: Path, kind: str, item: dict) -> list[str]:
    """The course folder's files for this Canvas item (one per module it's in), as the
    index names them. Empty when the course folder doesn't track it: not refreshed
    since it was made, a page in no module, or a New Quiz (its own type there)."""
    key, value = ("page_url", item.get("url")) if kind == "page" else ("canvas_id", item.get("id"))
    return [f for f, m in _index(root).get("files", {}).items()
            if m.get("type") == _FOLDER_TYPE[kind] and value is not None
            and str(m.get(key)) == str(value)]


def _marked_only(path: Path, meta: dict) -> bool:
    """A copy whose only change from what Canvas had is `"published": true`: a mark
    left by a publish run that was stopped before it could take the mark off."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if not isinstance(data, dict) or data.get("published") is not True:
        return False
    for was in (False, None):
        trial = dict(data)
        if was is None:
            trial.pop("published")
        else:
            trial["published"] = was
        text = json.dumps(trial, indent=2, default=str)
        if _text_hash(text) == meta.get("hash"):
            return True
    return False


def _text_hash(text: str) -> str:
    """As `_file_hash` hashes a file that holds `text`."""
    import hashlib
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def unsent(root: Path, kind: str, files: list[str]) -> list[str]:
    """Those with changes in the course folder that Canvas doesn't have yet. A mark
    left by a stopped publish run isn't one of them."""
    files_meta = _index(root).get("files", {})
    return [f for f in files if (root / f).is_file()
            and _file_hash(root / f) != files_meta[f].get("hash")
            and not (kind != "page" and _marked_only(root / f, files_meta[f]))]


def folder_problem(root: Path, kind: str, files: list[str]) -> str | None:
    """Why the course folder can't publish this item, or None. Each would make the
    course's update send something other than the item the instructor checked."""
    files_meta = _index(root).get("files", {})
    missing = [f for f in files if not (root / f).is_file()]
    if missing:
        return ("its file is missing from the course folder (" + ", ".join(missing) +
                "). Refresh from Canvas to bring it back, then publish.")
    unchecked = [f for f in files if not files_meta[f].get("canvas_hash")]
    if unchecked:
        return ("the course folder has no record of Canvas's version of it, so the "
                "update couldn't check it for changes made in Canvas. Refresh it from "
                "Canvas, then publish (" + ", ".join(unchecked) + ").")
    return None


def mark_published(root: Path, kind: str, files: list[str]) -> dict[str, bytes]:
    """Mark the item published in the course folder: `"published": true` in each file,
    or for a page (whose file is its HTML) a mark in its index entry that the update
    sends and clears. Returns what each changed file held before, to put back."""
    before: dict[str, bytes] = {}
    if kind == "page":
        index_path = root / ".canvas" / "index.json"
        before[str(index_path)] = index_path.read_bytes()
        index = _index(root)
        for f in files:
            index["files"][f]["publish"] = True
        index_path.write_text(json.dumps(index, indent=2, default=str), encoding="utf-8")
        return before
    for f in files:
        path = root / f
        before[str(path)] = path.read_bytes()
        data = json.loads(path.read_text(encoding="utf-8"))
        data["published"] = True
        path.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")
    return before


def _unsent_copies(root: Path, kind: str, files: list[str]) -> list[str]:
    files_meta = _index(root).get("files", {})
    if kind == "page":
        return [f for f in files if files_meta.get(f, {}).get("publish")]
    return [f for f in files if _file_hash(root / f) != files_meta.get(f, {}).get("hash")]


def settle_marks(root: Path, kind: str, files: list[str], before: dict[str, bytes],
                 published: bool) -> None:
    """Make every copy the update didn't send agree with Canvas. Canvas published: the
    copy is recorded as published, so a later update of it can't unpublish the item.
    Not published (or unknown): the mark comes off, so a later, unrelated update can't
    publish it by surprise."""
    left = _unsent_copies(root, kind, files)
    if not left:
        return
    index_path = root / ".canvas" / "index.json"
    index = _index(root)
    for f in left:
        meta = index["files"][f]
        if kind == "page":
            meta.pop("publish", None)
            if published:
                meta["published"] = True
        elif published:
            meta["hash"] = _file_hash(root / f)  # the same item Canvas now shows published
            meta["published"] = True
        elif str(root / f) in before:
            (root / f).write_bytes(before[str(root / f)])
    index_path.write_text(json.dumps(index, indent=2, default=str), encoding="utf-8")


def send_through_course_folder(root: Path, kind: str, files: list[str],
                               allow_enrolled: bool, read_back) -> bool | None:
    """Mark the item published in the course folder and send each copy with the
    course's update, which leaves alone an item changed in Canvas since the last
    refresh (#646). Canvas's read-back decides: True published, False not, None
    unknown. Whatever happens, even an interruption, each copy the update didn't send
    is made to agree with Canvas."""
    before = mark_published(root, kind, files)
    published: bool | None = None
    try:
        for f in files:
            cmd = [sys.executable, str(Path(__file__).with_name("canvas_sync.py")),
                   "--update", f, "--summary", f"Published the {kind}"]
            if allow_enrolled:
                cmd.append("--allow-enrolled")
            sys.stdout.flush()  # its output after ours, in order
            subprocess.run(cmd, cwd=root, check=False, **_out.child_output())
        back = read_back()
        published = back.get("published") is True if isinstance(back, dict) else None
    finally:
        settle_marks(root, kind, files, before, published is True)
    return published


def _look_unpublished(course_id: str, kind: str, matches: list[dict]) -> dict:
    """What Canvas has now for an item a plan publishes (#1055)."""
    if len(matches) != 1:
        return {"item": None, "state": None, "there": False, "problem": "item_not_found"}
    item = matches[0]
    ident = item[_KIND_ID_FIELD.get(kind, "id")]
    questions = []
    if kind == "quiz":  # what students would see is part of what was reviewed
        import _quiz_questions as _qq
        questions = _qq.file_data(ident, _get_all(f"/courses/{course_id}/quizzes/{ident}/questions"),
                                  [])["questions"]
    return {"item": f"Publish {kind}:{ident}", "there": bool(item.get("published")), "problem": None,
            "state": _quiz_state(item, bool(item.get("published")), questions)}


def _run_publish(*, course_id: str, kind: str, title: str | None, apply: bool,
                 allow_enrolled: bool) -> int:
    """Publish one existing item, matched by exact title. It is never sent twice in a
    run: whatever Canvas answers, reading it back decides Done / Not done / Unsure."""
    if not title or not title.strip():
        _out.refuse("options_unclear")
        print("ERROR: --publish requires --title (the exact title of the existing item).")
        return 2

    print(f"Publish existing {kind}: {title}"
          f"   ({'MAKING THE CHANGE' if apply else 'PREVIEW — add --apply to make the change'})")

    with _out.refusing("course_refused"):
        guard.enforce(base_url=CANVAS_BASE_URL, headers=_headers(), course_id=course_id,
                      mode="write" if apply else "preview",
                      allow_override=allow_enrolled, label="shell-create target")

    id_field = _KIND_ID_FIELD.get(kind, "id")
    matches = find_all_by_title(course_id, kind, title)
    if _result.looking():
        _result.saw({"quiz": _look_unpublished(course_id, kind, matches)})
    if len(matches) != 1:
        _out.refuse("item_not_found")
    if not matches:
        hint = (" A New Quiz is listed as an assignment: try --publish assignment."
                if kind == "quiz" else "")
        print(f"\nNo {kind} titled {title!r} in course {course_id}.{hint}")
        return 1
    if len(matches) > 1:
        print(f"\nStopped: {len(matches)} {_plural(kind)} are titled {title!r} "
              f"({', '.join(str(m.get(id_field)) for m in matches)}). Rename one in "
              "Canvas so the title is unique, then run again. Nothing was published.")
        return 1
    existing = matches[0]
    ident = existing[id_field]
    published_now = bool(existing.get("published"))
    _out.about(item_id=str(ident))
    _out.change("publish", f"publish {kind}", before="published" if published_now else "unpublished",
                expected="published", reason="already_in_canvas" if published_now and not apply else None)
    if published_now:
        _out.applying() if apply else _out.preview_ready()
        _out.ended("publish", _out.DONE, "already_in_canvas")
        print(f"\n  This {kind} ({id_field} {ident}) is already published. Nothing to do.")
        _result.say(_result.DONE, "already_in_canvas")
        return 0
    print(f"\n  Found the unpublished {kind} ({id_field} {ident}). Publishing it makes "
          "it visible to students.")

    # Through the course folder when it has the item (#920); directly otherwise.
    root = _folders.course_root()
    copies: list[str] = []
    why_direct = "there's no course folder here"
    if root:
        folder_course = str((_index(root).get("course") or {}).get("canvas_id") or "")
        if folder_course and folder_course != str(course_id):
            why_direct = f"the course folder here is for course {folder_course}"
        else:
            copies = folder_copies(root, kind, existing)
            subs = existing.get("submission_types") or []
            why_direct = (
                "a New Quiz is published on its assignment, which the course folder "
                "keeps as quiz settings" if subs == ["external_tool"] else
                "it's a Classic Quiz or graded discussion, which the course folder keeps "
                "as a quiz or discussion (publish it with --publish quiz or --publish "
                "discussion to go through the course folder)"
                if kind == "assignment" and subs in (["online_quiz"], ["discussion_topic"])
                else "the course folder doesn't have it: a refresh keeps the items in "
                     "modules, and this one isn't in a module, or was added after the "
                     "last refresh")
    if copies and root:
        problem = folder_problem(root, kind, copies)
        waiting = [] if problem else unsent(root, kind, copies)
        stale = [f for f in copies if (
            _index(root)["files"][f].get("published") if kind == "page" else
            json.loads((root / f).read_text(encoding="utf-8")).get("published") is True)
            and f not in waiting] if not problem else []
        if problem:
            _out.refuse("refresh_first")
            print(f"\n  Stopped: {problem} Nothing was published.")
            return 1
        if waiting:
            _out.refuse("unsent_changes")
            print(f"\n  Stopped: the course folder has changes to this {kind} that Canvas "
                  "doesn't have yet, and publishing would show students those too, not "
                  "just what you checked in Canvas. Update Canvas with them first (or "
                  "refresh it from Canvas to drop them), then publish. Nothing was "
                  "published.")
            for f in waiting:
                print(f"    - {f}")
            return 1
        if stale and not any(kind != "page" and _marked_only(root / f, _index(root)["files"][f])
                             for f in stale):
            _out.refuse("refresh_first")
            print(f"\n  Stopped: the course folder says this {kind} is published, but "
                  "Canvas says it isn't, so it was unpublished in Canvas since the last "
                  "refresh. Refresh it from Canvas, then publish. Nothing was published.")
            return 1
        print("  It goes through the course folder: marked published there, then sent "
              "with the course's update.")
        for f in copies:
            print(f"    - {f}")
    else:
        print(f"  It's published directly in Canvas: {why_direct}.")

    if not apply:
        _out.preview_ready()
        print("\nAdd --apply to publish it.")
        return 0

    _out.applying()
    _out.sending("publish")
    endpoint = f"/courses/{course_id}{_KIND_ENDPOINT[kind]}/{ident}"
    if copies and root:
        published = send_through_course_folder(root, kind, copies, allow_enrolled,
                                               lambda: _get(endpoint))
        _out.ended("publish", *((_out.DONE, None) if published else
                                (_out.UNSURE, "not_confirmed") if published is None else
                                (_out.NOT_DONE, "not_in_canvas")))
        _result.say(*((_result.DONE,) if published else
                      (_result.UNSURE, "not_confirmed") if published is None else
                      (_result.NOT_DONE, "canvas_refused")))
        if published:
            print(f"  Done: the {kind} is published (confirmed by reading it back), and "
                  "the course folder records it.")
            return 0
        if published is None:
            print("  Unsure: reading it back from Canvas failed. Check in Canvas whether "
                  "it's published, then refresh from Canvas. The course folder's mark was "
                  "taken off, so a later update won't publish it by surprise.")
            return 1
        print(f"  Not done: reading it back shows the {kind} still unpublished; the lines "
              "above say why. The course folder's mark was taken off again, so a later "
              "update won't publish it by surprise.")
        return 1
    before = dict(_cr.WRITES)
    outcome, detail = _put_form(endpoint, build_publish_payload(kind))
    back = _get(endpoint)
    _out.ended("publish", *((_out.DONE, None) if isinstance(back, dict) and back.get("published") else
                            _out.by_writes(before, "not_confirmed") if outcome == "refused" else
                            (_out.NOT_DONE, "not_in_canvas") if isinstance(back, dict) else
                            (_out.UNSURE, "not_confirmed")))
    if isinstance(back, dict) and back.get("published"):
        print(f"  Done: the {kind} is published (confirmed by reading it back).")
        _result.say(_result.DONE)
        return 0
    if isinstance(back, dict) and outcome == "no answer":
        _result.say(_result.NOT_DONE, "not_in_canvas")  # read back: still unpublished
    _result.say_not_landed()
    if outcome == "refused":
        print(f"  Not done: Canvas refused to publish it ({detail}). Nothing changed.")
    elif not isinstance(back, dict):
        print("  Unsure: Canvas " + ("didn't answer" if outcome == "no answer" else "answered")
              + (f" ({detail})" if detail else "") + ", and reading it back failed. Check in "
              "Canvas whether it is published before running again.")
    else:
        print("  Not done: reading it back shows it still unpublished"
              + (f" (Canvas didn't answer: {detail})." if outcome == "no answer" else "."))
    return 1


def _run_create(*, course_id: str, draft_path: str, module_ids: list[str],
                apply: bool, allow_enrolled: bool, position: int | None = None) -> int:
    try:
        draft = load_draft(draft_path)
    except ValueError as e:
        _out.refuse("draft_unusable")
        print(f"ERROR: {e}")
        return 2
    errors = validate_draft(draft)
    if errors:
        _out.refuse("draft_unusable")
        print("ERROR: draft is invalid:")
        for err in errors:
            print(f"  - {err}")
        return 2
    kind = draft["kind"]
    id_field = _KIND_ID_FIELD.get(kind, "id")
    module_eligible = kind in _MODULE_ITEM_KINDS

    if module_ids and not module_eligible:
        _out.refuse("options_unclear")
        print(f"ERROR: --module-id is not valid for kind '{kind}' — modules and "
              "assignment groups are never module items themselves.")
        return 2

    module_ids = list(dict.fromkeys(module_ids))  # a module named twice is placed once
    print(f"{kind.replace('_', ' ').capitalize()} shell: {draft['title']}"
          f"   ({'MAKING THE CHANGE' if apply else 'PREVIEW — add --apply to make the change'})")
    print_plan(draft)
    if module_eligible:
        if module_ids:
            for module_id in module_ids:
                print(f"  module:          {module_id}")
        else:
            print("  module:          (none — will not be picked up by `canvas_sync.py "
                  "--pull` until placed in a module)")

    with _out.refusing("course_refused"):
        guard.enforce(base_url=CANVAS_BASE_URL, headers=_headers(), course_id=course_id,
                      mode="write" if apply else "preview",
                      allow_override=allow_enrolled, label="shell-create target",
                      unpublished=kind not in _KINDS_WITHOUT_PUBLISH_STATE)

    matches = find_all_by_title(course_id, kind, draft["title"])
    if kind == "quiz" and _result.looking():
        _result.saw({"quiz": _look(course_id, draft, matches, module_ids)})
    if len(matches) > 1:
        _out.refuse("item_not_found")
        # #970: which one "already exists" can't be told, so nothing is created or
        # placed, as --place and --publish stop on a shared title.
        print(f"\nStopped: {len(matches)} {_plural(kind)} are titled {draft['title']!r} "
              f"({', '.join(str(m.get(id_field)) for m in matches)}). Rename one in "
              "Canvas so the title is unique, then run again. Nothing was created or placed.")
        return 1
    existing = matches[0] if matches else None
    _out.change("create", f"create {kind.replace('_', ' ')}", expected=draft["title"],
                reason="already_exists" if existing else None)
    if module_eligible and not module_ids and not existing:
        _out.notice("not_in_a_module")
    if existing:
        ident = existing[id_field]
        _out.about(item_id=str(ident))
        if _result.asked() and kind == "quiz" and not same_quiz(course_id, draft, existing):
            _result.say(_result.NOT_DONE, "title_taken")
            print(f"\nNothing was sent. {_result.REASONS['title_taken']}")
            return 1
        print(f"\n  already exists ({id_field} {ident}) — nothing to do. "
              f"This tool never edits an existing {kind}; use canvas_sync.py --update "
              f"for that once it's tracked locally.")
        if module_ids and module_eligible:
            if not apply:
                return _preview_placement(course_id, kind, ident, module_ids, position)  # #970
            _placing(module_ids, position)
            _out.notice("refresh_afterwards")
            _out.applying()
            _out.ended("create", _out.NOT_DONE, "already_exists")
            # #355: hitting "already exists" used to short-circuit before ever
            # reaching module placement, so --module-id silently did nothing on
            # a second run. Place it (idempotently) instead of just returning.
            ok = place_in_modules(course_id, kind, ident, draft["title"], module_ids, position)
            if ok:
                _result.say(_result.DONE)
            else:
                _result.say_not_landed()
            return 0 if ok else 1
        _result.say(_result.DONE, "already_in_canvas")
        _out.applying() if apply else _out.preview_ready()
        _out.ended("create", _out.NOT_DONE, "already_exists")
        return 0

    if position:  # before creating: a new item is never left without its place
        items = _module_items(course_id, module_ids[0])
        problem = position_problem(items, position)
        if problem:
            _out.refuse("position_unusable")
            print(f"\nStopped: {problem}. Nothing was created or placed.")
            return 2
        print(f"  position:        {position}, {place_words(items, position)}")
    _placing(module_ids, position)
    if not apply:
        _out.preview_ready()
        print("\nRe-run with --apply to create it.")
        return 0

    _out.notice("refresh_afterwards")
    _out.applying()
    _out.sending("create")
    before = dict(_cr.WRITES)
    created, err = create_shell(course_id, draft)
    _out.ended("create", *((_out.DONE, None) if created else _out.by_writes(before, "partly_landed")))
    if not created:
        print(f"\nERROR creating {kind}: {err}")
        _result.say_not_landed()
        return 1
    ident = created[id_field]
    status = "no publish state" if kind in _KINDS_WITHOUT_PUBLISH_STATE else "unpublished"
    print(f"\n  ✓ {kind} created and verified ({id_field} {ident}, {status})")

    place_ok = True
    if module_ids:
        place_ok = place_in_modules(course_id, kind, ident, draft["title"], module_ids, position)
        if not place_ok:
            print(f"\n  The {kind} exists ({id_field} {ident}) but wasn't placed as asked "
                  f"in every module; the lines above say what happened. If it "
                  f"isn't in one, re-run with --place --title {draft['title']!r} "
                  f"--module-id <id>.")

    if module_eligible:
        print(f"\nNext: run `uv run python lib/tools/canvas_refresh.py` to track this "
              f"{kind} locally like everything else canvas_sync manages"
              + ("." if module_ids else
                 " — note it won't be picked up until it's placed in a module."))
    else:
        print(f"\nNext: run `uv run python lib/tools/canvas_refresh.py` to track this "
              f"{kind} locally — {kind}s are pulled directly, no module placement needed.")
    if place_ok:
        _result.say(_result.DONE)
    return 0 if place_ok else 1


if __name__ == "__main__":
    with _out.running("canvas_shell_create.py", _REASONS):
        sys.exit(main())

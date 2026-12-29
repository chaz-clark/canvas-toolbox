"""The course folder's sync state, read without Canvas (#806).

What an update would send: the hashes canvas_sync records at each update or refresh
(.canvas/index.json) against the files now. Standard library only, so the update
reminder's hook can run it on the computer's own Python, without the toolkit's
packages; canvas_sync imports these, so its status check and the reminder can't
disagree. Paths are relative to the course folder (the working directory).
"""
from __future__ import annotations

import hashlib
import _question_banks
import _folders  # #826: the course folder's folders, old names or new
import json
from pathlib import Path
from typing import Optional

COURSE_DIR = _folders.folder("canvas")
INDEX_PATH = Path(".canvas/index.json")

_COURSE_DATE_FIELDS = ("start_at", "end_at", "restrict_enrollments_to_course_dates")


def scheme_value(v) -> tuple[bool, Optional[int]]:
    """(True, value) for a grading_standard_id an update can send: None for no scheme
    ("" and "null" read as None), 0 for Canvas's own default scheme, or a scheme's
    number (4.0 and "4" read as 4); (False, None) for anything else (#949)."""
    if v is None or (isinstance(v, str) and v.strip().lower() in ("", "null", "none")):
        return True, None
    if isinstance(v, bool):
        return False, None
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    if isinstance(v, str) and v.strip().isdigit():
        v = int(v.strip())
    if isinstance(v, int) and v >= 0:
        return True, v
    return False, None


def scheme_changed(course_path: Path, index: dict) -> bool:
    """Whether the course's grading scheme in _course.json differs from the one the
    last refresh or update recorded (#949). It's compared with that record rather than
    added to the file's hash, so updating the toolkit doesn't mark every course folder's
    _course.json as changed. With no record (a folder refreshed by a toolkit too old to
    keep one), it's never counted as changed."""
    rec = index.get("course")
    if not isinstance(rec, dict) or "grading_standard_id" not in rec:
        return False
    try:
        d = json.loads(course_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if not isinstance(d, dict) or "grading_standard_id" not in d:
        return False
    return scheme_value(d["grading_standard_id"]) != scheme_value(rec["grading_standard_id"])


def requirement_value(r):
    """An item's completion requirement as an update compares it (#956): None, or
    {"type": ..., plus "min_score" or "min_percentage" for those types}. A bare type
    ("must_view") reads as {"type": "must_view"}; Canvas's per-student "completed" is
    dropped. Anything else is kept as it is, for the update to refuse."""
    if r is None or r == "" or r == {}:
        return None
    if isinstance(r, str):
        return {"type": r}
    if not isinstance(r, dict):
        return r
    out = {"type": r.get("type")}
    for k in ("min_score", "min_percentage"):
        if r.get("type") == k and k in r:
            v = r[k]
            out[k] = float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else v
    return out


def module_settings(d: dict) -> dict:
    """The settings an update sends from a module's _module.json (#956): the
    prerequisites (module titles, order ignored), the requirement mode, sequential
    progress, and each item's completion requirement by module item id."""
    prereqs = d.get("prerequisites") or []
    return {
        "prerequisites": (sorted(str(t) for t in prereqs) if isinstance(prereqs, list)
                          else prereqs),
        "requirement_mode": d.get("requirement_mode", "all"),
        "require_sequential_progress": d.get("require_sequential_progress", False),
        "requirements": {str(i["module_item_id"]): requirement_value(i.get("completion_requirement"))
                         for i in d.get("items") or []
                         if isinstance(i, dict) and i.get("module_item_id") is not None},
    }


def module_file(entry: dict) -> Path:
    """A module's _module.json, from its record in the index."""
    return Path(entry.get("module_file") or _folders.folder("canvas") / entry["slug"] / "_module.json")


def settings_differ(local: dict, other: dict) -> bool:
    """Whether a module's settings from its file differ from `other` (a record, or what
    Canvas has), item by item for the items the file lists: an item the file leaves
    out isn't a change (#956)."""
    if any(local[k] != other.get(k) for k in
           ("prerequisites", "requirement_mode", "require_sequential_progress")):
        return True
    theirs = other.get("requirements") or {}
    return any(k not in theirs or theirs[k] != v for k, v in local["requirements"].items())


def module_settings_changed(entry: dict) -> bool:
    """Whether a module's settings in its _module.json differ from what the last
    refresh or update recorded from Canvas (#956). With no record (a folder refreshed
    by a toolkit too old to keep one, or a module sharing its folder with another),
    it's never counted as changed."""
    rec = entry.get("settings")
    if not isinstance(rec, dict):
        return False
    try:
        d = json.loads(module_file(entry).read_text(encoding="utf-8"))
    except (OSError, ValueError, KeyError):
        return False
    return isinstance(d, dict) and settings_differ(module_settings(d), rec)


def module_title_changed(entry: dict) -> bool:
    """Whether a module's "title" in its _module.json differs from the title the last
    refresh or update recorded from Canvas. Kept apart from its settings, because an
    update sends a new title after every module's settings: a prerequisite names a
    module by the title Canvas has until then. Like the settings, it's never counted
    as changed with no settings record (a folder refreshed by a toolkit too old to keep
    one, or a module sharing its folder with another), nor when the file has no title.
    Spaces at the title's start or end aren't a change."""
    if not isinstance(entry.get("settings"), dict) or "title" not in entry:
        return False
    try:
        d = json.loads(module_file(entry).read_text(encoding="utf-8"))
    except (OSError, ValueError, KeyError):
        return False
    return isinstance(d, dict) and "title" in d and module_title(d) != entry["title"]


def module_title(d: dict):
    """The title in a module's _module.json as an update sends it: without spaces at
    its start or end. Anything that isn't text is kept, for the update to refuse."""
    t = d.get("title")
    return t.strip() if isinstance(t, str) else t


def module_changed(entry: dict) -> bool:
    """Whether a module's _module.json holds anything an update would send: its
    settings or its title."""
    return module_settings_changed(entry) or module_title_changed(entry)


def load_index() -> dict:
    """The recorded sync state, or {} when the folder was never refreshed from Canvas."""
    try:
        return json.loads(INDEX_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]

def _course_pushable_hash(path: Path) -> str:
    """Hash exactly the fields `cmd_push` round-trips: late_policy + course dates.

    Renamed from `_course_late_policy_hash` when date pushing landed (#182). The
    invariant is the one that issue was filed about: the hash must cover what push
    actually writes and nothing else. Cover too much and an unpushable edit (a course
    rename) shows as modified forever; cover too little and a real edit looks clean
    while being silently discarded."""
    d = json.loads(path.read_text(encoding="utf-8"))
    subset = {"late_policy": d.get("late_policy", {})}
    for f in _COURSE_DATE_FIELDS:
        if f in d:
            subset[f] = d[f]
    return hashlib.sha256(
        json.dumps(subset, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()[:16]

def _special_file_changes(index: dict, course_path: Optional[Path] = None) -> list:
    """The files cmd_push writes that do NOT live in index["files"].

    The homepage, the syllabus, and _course.json (late_policy) are tracked under
    their own index keys and pushed by cmd_push BEFORE its "Nothing to push"
    guard. cmd_status must diff them too — a status that under-reports what push
    will do is the dangerous direction to be wrong in on a live course.

    _course.json is diffed by the fields cmd_push writes: the late policy and the
    course dates (_course_pushable_hash), and the grading scheme (scheme_changed,
    #949). An edit to anything else (the name) isn't sent and must not show as a
    pending [Course] change (#182). Each module's _module.json is diffed by its
    settings (module_settings_changed, #956) and its title (module_title_changed).

    Returns a list of (label, filepath) for whatever is dirty.
    """
    # Resolved now, not at import: a hook may change to the course folder after importing.
    course_path = (Path(course_path) if course_path is not None
                   else _folders.folder("canvas") / "_course.json")
    changes = []

    for label, key in (("Homepage", "homepage"), ("Syllabus", "syllabus")):
        meta = index.get(key)
        if not meta:
            continue
        path = Path(meta["filepath"])
        if path.exists() and _file_hash(path) != meta.get("hash"):
            changes.append((label, str(path)))
    # A home page built in the course folder while Canvas has none: an update makes it
    # the front page (#912).
    built = course_path.parent / "homepage.html"
    if not index.get("homepage") and built.exists():
        changes.append(("Homepage", str(built)))

    if course_path.exists() and (_course_pushable_hash(course_path) != index.get("course_hash")
                                 or scheme_changed(course_path, index)):
        changes.append(("Course", str(course_path)))

    for entry in index.get("modules") or []:  # #956: module settings, and its title
        if isinstance(entry, dict) and module_settings_changed(entry):
            changes.append(("Module settings", str(module_file(entry))))
        if isinstance(entry, dict) and module_title_changed(entry):
            changes.append(("Module title", str(module_file(entry))))
    for meta in index.get("files", {}).values():  # #996: a Classic Quiz's questions file
        qp = meta.get("questions_path") if isinstance(meta, dict) else None
        if qp and Path(qp).exists() and (_file_hash(Path(qp)) != meta.get("questions_hash")
                                         or meta.get("questions_rebuild")):  # students don't have it yet
            changes.append(("Quiz questions", qp))
    for fp, meta in (index.get("question_banks") or {}).items():  # #1002: a bank file
        if Path(fp).exists() and _file_hash(Path(fp)) != meta.get("hash"):
            changes.append(("Question bank", fp))
    changes += [("New question bank", fp) for fp in _question_banks.new_files(COURSE_DIR, index)]  # #1115

    return changes

def newquiz_edited(meta: dict, root: Path = Path()) -> bool:
    """A New Quiz's content file differs from the last refresh. One refreshed before 2.0.8
    has no record of it, so nobody can say: that isn't an edit (#1119)."""
    side = root / (meta.get("settings_path") or "")
    return bool(meta.get("type") == "NewQuiz" and meta.get("sidecar_hash") and side.is_file()
                and _file_hash(side) != meta["sidecar_hash"])


def newquizzes_not_recorded(index: dict) -> list:
    """The New Quizzes whose content file has no record to compare with (#1119)."""
    return [fp for fp, m in index.get("files", {}).items()
            if m.get("type") == "NewQuiz" and not m.get("sidecar_hash")
            and Path(m.get("settings_path") or "").is_file()]


def pending_changes(index: Optional[dict] = None) -> dict:
    """What an update would send: {"changed": [(filepath, meta)], "missing": [filepath],
    "special": [(label, filepath)]}, from the hashes recorded at the last update or
    refresh. Local only, no Canvas call. The status check prints it; the update
    reminder (#805) asks about it."""
    index = load_index() if index is None else index
    changed, missing = [], []
    for filepath_str, meta in index.get("files", {}).items():
        path = Path(filepath_str)
        if not path.exists():
            missing.append(filepath_str)
        elif (_file_hash(path) != meta.get("hash") or meta.get("publish")  # #920
              or newquiz_edited(meta)):  # its content file, sent with it (#1057)
            changed.append((filepath_str, meta))
    return {"changed": changed, "missing": missing, "special": _special_file_changes(index)}

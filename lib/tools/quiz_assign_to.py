#!/usr/bin/env python3
"""Set who can see a published Classic Quiz (#1018).

Preview by exact title and course. Existing overrides are kept when adding student
or section targets. ``--clear`` explicitly removes every override and sets
``only_visible_to_overrides`` so the quiz is assigned to nobody, rather than falling
back to Everyone. Every write is read back before it is reported as complete.
"""
from __future__ import annotations

import argparse
import hashlib
import json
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
import _change_result as _result  # #1053: tells a plan how this change ended
import canvas_course_guard as guard
from _write_flag import add_write_flag

BASE_URL = os.environ.get("CANVAS_BASE_URL", "").strip().rstrip("/")
if BASE_URL and not BASE_URL.startswith("http"):
    BASE_URL = "https://" + BASE_URL
TOKEN = os.environ.get("CANVAS_API_TOKEN", "")
TIMEOUT = 30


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


def _read(url: str, params: dict | None = None) -> dict:
    response = _request("GET", url, params=params)
    response.raise_for_status()
    data = response.json()
    if not isinstance(data, dict):
        raise ValueError("Canvas returned an item in an unexpected format")
    return data


def _positive_ids(values: list[str], label: str) -> list[int]:
    parsed = []
    for value in values:
        try:
            ident = int(value)
        except ValueError:
            raise ValueError(f"{label} must be a positive Canvas ID: {value!r}") from None
        if ident < 1:
            raise ValueError(f"{label} must be a positive Canvas ID: {value!r}")
        parsed.append(ident)
    if len(set(parsed)) != len(parsed):
        raise ValueError(f"{label} contains a repeated ID")
    return parsed


DA_FEATURE = "differentiated_assignments"


def _differentiated_assignments_off(features: list[dict], enabled: list[str]) -> bool:
    """True only when Canvas lists Differentiated Assignments as a course feature and
    it is not enabled.

    Canvas removed this feature flag in 2016 (canvas-lms 0777cba, f701525; CNVS-27549):
    Assign to visibility is always on, so the flag is absent from both feature lists.
    An absent flag is not an off switch, and is treated as on."""
    listed = any((f.get("feature") if isinstance(f, dict) else None) == DA_FEATURE
                 for f in features)
    return listed and DA_FEATURE not in set(enabled)


def _target_form(assignment_id: int, student_ids: list[int], section_ids: list[int]):
    """Form keys for Canvas's transactional multi-assignment override endpoint."""
    fields: list[tuple[str, object]] = []
    for section_id in section_ids:
        fields.extend([
            ("assignment_overrides[][assignment_id]", assignment_id),
            ("assignment_overrides[][course_section_id]", section_id),
        ])
    if student_ids:
        fields.append(("assignment_overrides[][assignment_id]", assignment_id))
        fields.extend(("assignment_overrides[][student_ids][]", ident) for ident in student_ids)
        fields.append(("assignment_overrides[][title]", "Instructor-selected students"))
    return fields


def _state(quiz: dict, overrides: list[dict], clear: bool, student_ids: list[int],
           section_ids: list[int]) -> dict:
    """Who can see the quiz now, for a plan (#1054): a fingerprint, and whether that's
    already what this run would set."""
    who = sorted(json.dumps([o.get("id"), o.get("course_section_id"), o.get("group_id"),
                             sorted(o.get("student_ids") or []),
                             *(o.get(k) for k in ("due_at", "unlock_at", "lock_at"))])
                 for o in overrides)
    restricted = quiz.get("only_visible_to_overrides") is True
    has = (not overrides if clear else
           set(section_ids) <= {int(o["course_section_id"]) for o in overrides if o.get("course_section_id")}
           and set(student_ids) <= {int(i) for o in overrides for i in o.get("student_ids") or []})
    return {"item": f"Assign to:{quiz.get('id')}", "there": restricted and has, "problem": None,
            # a quiz nobody is assigned gets its first students (#1178)
            "publishes": not clear and restricted and not overrides,
            "state": hashlib.sha256(json.dumps([restricted, who]).encode()).hexdigest()[:16]}


def main(argv: list[str] | None = None) -> int:
    force_utf8_console()
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--title", required=True, help="exact Classic Quiz title")
    ap.add_argument("--student-id", action="append", default=[], help="opaque Canvas student ID; repeatable")
    ap.add_argument("--section-id", action="append", default=[], help="Canvas section ID; repeatable")
    ap.add_argument("--clear", action="store_true", help="remove every current override; assign the quiz to nobody")
    add_write_flag(ap, "--apply", action="store_true",
                   help="make the previewed change in Canvas")
    ap.add_argument("--allow-enrolled", action="store_true")
    args = ap.parse_args(argv)
    if not args.title.strip():
        print("A non-empty exact quiz title is required.", file=sys.stderr)
        return 2
    if args.clear and (args.student_id or args.section_id):
        print("--clear cannot be combined with student or section IDs.", file=sys.stderr)
        return 2
    if not args.clear and not (args.student_id or args.section_id):
        print("Choose --clear, at least one --student-id, or at least one --section-id.",
              file=sys.stderr)
        return 2
    try:
        student_ids = _positive_ids(args.student_id, "student ID")
        section_ids = _positive_ids(args.section_id, "section ID")
    except ValueError as exc:
        print(f"⛔ {exc}", file=sys.stderr)
        return 2
    course_id = os.environ.get("CANVAS_COURSE_ID", "").strip()
    if not BASE_URL or not TOKEN or not course_id:
        print("⛔ Canvas connection or course settings are missing.", file=sys.stderr)
        return 2
    api = f"{BASE_URL}/api/v1/courses/{course_id}"
    try:
        guard.enforce(base_url=BASE_URL, headers=_headers(), course_id=course_id,
                      mode="write" if args.apply else "preview",
                      allow_override=args.allow_enrolled, label="quiz Assign to target")
        feature_response = _request("GET", f"{api}/features/enabled")
        feature_response.raise_for_status()
        da_off = _differentiated_assignments_off(_all(f"{api}/features"),
                                                 feature_response.json())
        matches = [q for q in _all(f"{api}/quizzes")
                   if (q.get("title") or "").strip() == args.title.strip()]
        if len(matches) != 1:
            _result.saw({"quiz": {"item": None, "state": None, "there": False, "problem": "item_not_found"}})
            print(f"⛔ Expected one quiz titled {args.title!r} in course {course_id}; "
                  f"found {len(matches)}. Nothing was changed.")
            return 2
        quiz = _read(f"{api}/quizzes/{matches[0]['id']}")
        assignment_id = quiz.get("assignment_id")
        if not assignment_id:
            print("⛔ Canvas did not return the quiz's linked assignment. Nothing was changed.")
            return 2
        assignment = _read(f"{api}/assignments/{assignment_id}",
                           {"include[]": "overrides", "override_assignment_dates": "false"})
        overrides = assignment.get("overrides") or []
    except (requests.RequestException, ValueError, KeyError) as exc:
        print(f"⛔ Canvas couldn't confirm the quiz and its current assignments ({type(exc).__name__}). "
              "Nothing was changed.", file=sys.stderr)
        return 2

    _result.saw({"quiz": _state(quiz, overrides, args.clear, student_ids, section_ids)})
    print(f"Quiz: {quiz.get('title')} (quiz {quiz.get('id')})\nCourse: {course_id}")
    if args.clear:
        print(f"Assign to: nobody; remove {len(overrides)} existing override(s)")
    else:
        print(f"Assign to: add student IDs {student_ids or 'none'}; "
              f"add section IDs {section_ids or 'none'}; preserve {len(overrides)} existing override(s)")
    print(f"Visibility: only students in Assign to overrides; published={bool(quiz.get('published'))}")
    if da_off:
        print("Canvas lists Differentiated Assignments as turned off for this course. "
              "Canvas may ignore the no-Everyone visibility setting.")
        if args.apply:
            print("Nothing was changed; ask the Canvas administrator to enable it first.")
            return 2
    if not args.apply:
        print("Preview only. --apply makes this change.")
        return 0

    # Restrict first. This prevents a temporary Everyone assignment while the
    # targeted overrides are being created or removed.
    try:
        _request("PUT", f"{api}/quizzes/{quiz['id']}",
                 data={"quiz[only_visible_to_overrides]": "true"}).raise_for_status()
        if args.clear:
            for override in overrides:
                _request("DELETE", f"{api}/assignments/{assignment_id}/overrides/{override['id']}").raise_for_status()
        else:
            form = _target_form(assignment_id, student_ids, section_ids)
            if form:
                _request("POST", f"{api}/assignments/overrides", data=form).raise_for_status()
        after_quiz = _read(f"{api}/quizzes/{quiz['id']}")
        after_assignment = _read(f"{api}/assignments/{assignment_id}",
                                 {"include[]": "overrides", "override_assignment_dates": "false"})
    except (requests.RequestException, _cr.UnsureWrite) as exc:
        if not (_cr.WRITES["landed"] or _cr.WRITES["unsure"]):
            _result.say(_result.NOT_DONE, "canvas_busy" if _cr.WRITES["busy"] else "canvas_refused")
        print(f"⛔ Canvas did not confirm the change ({type(exc).__name__}). Read the quiz in Canvas "
              "before trying again.", file=sys.stderr)
        return 1
    after_overrides = after_assignment.get("overrides") or []
    restricted = after_quiz.get("only_visible_to_overrides") is True
    cleared = not after_overrides if args.clear else True
    added_students = set(student_ids).issubset({int(i) for o in after_overrides
                                                for i in (o.get("student_ids") or [])})
    added_sections = set(section_ids).issubset({int(o["course_section_id"]) for o in after_overrides
                                                if o.get("course_section_id")})
    publication_preserved = after_quiz.get("published") is bool(quiz.get("published"))
    preserved = (args.clear or {o.get("id") for o in overrides}.issubset(
        {o.get("id") for o in after_overrides}))
    if (not restricted or not cleared or not added_students or not added_sections
            or not preserved or not publication_preserved):
        _result.say(_result.UNSURE, "not_confirmed")
        print("⛔ Canvas read-back did not match the requested Assign to state. Check this quiz in "
              "Canvas before trying again.", file=sys.stderr)
        return 1
    _result.say(_result.DONE)
    print("Done. Canvas confirms the quiz is visible only to its Assign to overrides, and the "
          "requested students/sections are present.")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())

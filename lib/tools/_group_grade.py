"""A grade correction on an assignment where each group shares one grade (#953).

Canvas gives a grade sent for any member to the whole group. This works out whom a
correction would reach, stops one that would reach more than the instructor listed, and
switches the assignment between one grade per group and one per student. Students are
user IDs here; a group is its Canvas ID (students can name their own groups)."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

import requests

import _canvas_retry as _cr
from grader_fetch import (
    build_group_map, fetch_group_category_groups, fetch_group_members, grades_individually,
    is_group_assignment)

_TIMEOUT = 30


def shares_one_grade(meta: dict) -> bool:
    return is_group_assignment(meta) and not grades_individually(meta)


def read_groups(base: str, headers: dict, meta: dict) -> dict[int, dict]:
    """{user_id: {"group_id", "member_user_ids", ...}} for the assignment's groups."""
    groups = fetch_group_category_groups(base, headers, meta["group_category_id"])
    return build_group_map(groups, {int(g["id"]): fetch_group_members(base, headers, int(g["id"]))
                                    for g in groups})


def groups_reached(plan: list[dict], group_map: dict[int, dict], current: dict[int, dict],
                   same: Callable[[Any, Any], bool], held: Callable[[dict, str], Any],
                   whole_group: bool, marks: dict[int, dict] | None = None,
                   marks_differ: Callable[[dict, dict], bool] = lambda fields, sub: False) -> tuple[list[dict], list[str]]:
    """The groups a correction would reach, and what stops the run.

    Each is {"group_id", "members", "rows", "grade", "others": [(uid, grade now)]}: `others`
    are the members with no row of their own. A group of one is left out: its student is
    the whole group. A row that changes nothing reaches nobody, unless the whole group was
    asked for and another member's grade or rubric marks differ. `marks`: the rubric marks
    each row gives ({uid: {"fields": …}}); they reach the whole group too."""
    by_group: dict[int, list[dict]] = {}
    for p in plan:
        ctx = group_map.get(p["uid"])
        if ctx:
            by_group.setdefault(ctx["group_id"], []).append(p)
    reached, stops = [], []
    for gid, rows in by_group.items():
        members = [m for m in group_map[rows[0]["uid"]]["member_user_ids"] if m in current]
        listed = {p["uid"] for p in rows}
        given = [marks[p["uid"]]["fields"] for p in rows if marks and p["uid"] in marks]
        grade = rows[0]["grade"]
        # Canvas leaves an excused member alone when the group is graded (L75).
        others = [(m, held(current[m], grade)) for m in members
                  if m not in listed and not current[m].get("excused")]
        members = sorted(listed | {m for m, _now in others})
        if len(members) < 2:
            continue
        if all(p["change"] == "same" for p in rows):
            if not whole_group or all(same(now, grade) and not (given and marks_differ(given[0], current[m]))
                                      for m, now in others):
                continue
            sender = next((p for p in rows if marks and p["uid"] in marks), rows[0])
            sender["change"] = "changed"  # sent, so that the others get it
        who = ", ".join(str(m) for m in members)
        if any(not same(p["grade"], grade) for p in rows) or any(f != given[0] for f in given):
            stops.append(f"group {gid} ({who}) shares one grade, but the file gives its members "
                         "different ones, or different rubric marks.")
        elif others and not whole_group:
            stops.append(f"group {gid} shares one grade: a correction for user "
                         f"{', '.join(str(p['uid']) for p in rows)} would reach all "
                         f"{len(members)} members ({who}).")
        reached.append({"group_id": gid, "members": members, "rows": sorted(listed),
                        "grade": grade, "others": others})
    return reached, stops


def set_individually(base: str, cid: str, headers: dict, aid: str, on: bool) -> str:
    """Switch the assignment's group grading and read it back: "done", "not done" or
    "unsure". Grades already given stay as they are, both ways (L75)."""
    url = f"{base}/api/v1/courses/{cid}/assignments/{aid}"
    try:
        _cr.request("PUT", url, client=requests, headers=headers, timeout=_TIMEOUT,
                    json={"assignment": {"grade_group_students_individually": on}})
    except requests.RequestException:
        pass  # the read below says how it ended
    try:
        r = _cr.request("GET", url, client=requests, headers=headers, timeout=_TIMEOUT)
        r.raise_for_status()
        return "done" if grades_individually(r.json()) is on else "not done"
    except (requests.RequestException, ValueError):
        return "unsure"

"""Whether one student is in this course, for a preview the instructor approves (#1098).

One read, by user ID; nothing here prints or keeps a name."""
from __future__ import annotations

import requests

import _canvas_retry as _cr

_WHERE = "Is this the right course? Students are usually in a Course Section, not the Master or the Blueprint."


def not_here(base_url: str, course_id: str, uid: int, token: str) -> str:
    """"" when they're an active (or invited) student here, or its Test Student; else what
    to tell the instructor, including when Canvas couldn't say."""
    try:
        r = _cr.request(
            "GET", f"{base_url}/api/v1/courses/{course_id}/enrollments", client=requests,
            headers={"Authorization": f"Bearer {token}"}, timeout=30,
            params={"user_id": uid, "type[]": ["StudentEnrollment", "StudentViewEnrollment"],
                    "state[]": ["active", "invited", "inactive", "completed"], "per_page": 100})
        if r.status_code == 404:  # Canvas has no such user
            rows = []
        else:
            r.raise_for_status()
            rows = r.json()
        states = {e.get("enrollment_state") for e in rows}
    except (requests.RequestException, ValueError, AttributeError, TypeError):
        return f"Couldn't check with Canvas whether user_id {uid} is a student in course {course_id}."
    if states & {"active", "invited"}:
        return ""
    if states:
        return (f"user_id {uid} was a student in course {course_id}, but isn't an active one now "
                f"({', '.join(sorted(str(s) for s in states))}), so this may not reach them. {_WHERE}")
    return f"user_id {uid} isn't a student in course {course_id}, so this can't work here. {_WHERE}"

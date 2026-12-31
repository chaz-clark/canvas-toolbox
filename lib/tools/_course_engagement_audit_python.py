#!/usr/bin/env python3
"""
_course_engagement_audit_python.py: reads each student's Canvas activity for
course_engagement_audit.py. Discussions are read once for the course, submissions
one student at a time.

Not intended to be run directly - use the main tool instead.
"""
from __future__ import annotations

import re
import sys
import time
from collections.abc import Iterator
from typing import Any

try:
    import requests
except ImportError:
    print("ERROR: requests module not installed", file=sys.stderr)
    print("Run: uv sync", file=sys.stderr)
    sys.exit(2)


_TIMEOUT = 30


def _paged_get(base: str, headers: dict, path: str, params: dict) -> list:
    """GET a Canvas collection, following the `Link: rel="next"` header instead of
    blindly incrementing `page`. Several endpoints, including
    `/students/submissions?student_ids[]`, return HTTP 400 (NOT an empty page) when
    asked for a page past the last (issue #67)."""
    out: list = []
    url: str | None = f"{base}{path}"
    p: dict | None = {**params, "per_page": 100}
    while url:
        r = requests.get(url, headers=headers,
                         params=p if "?" not in url else None, timeout=_TIMEOUT)
        r.raise_for_status()
        out += r.json() or []
        m = re.search(r'<([^>]+)>;\s*rel="next"', r.headers.get("Link", ""))
        url = m.group(1) if m else None
        p = None
    return out


def fetch_student_submissions(
    base: str, cid: str, headers: dict, user_id: int | str,
) -> list[dict]:
    """All assignment + quiz submissions for one student (Link-paginated, #67)."""
    return _paged_get(base, headers, f"/api/v1/courses/{cid}/students/submissions",
                      {"student_ids[]": str(user_id)})


def _posts(entries: list) -> Iterator[dict]:
    """Every post in a discussion, replies at any depth included."""
    for entry in entries or []:
        yield entry
        yield from _posts(entry.get("replies") or [])


def fetch_discussion_activity(base: str, cid: str, headers: dict) -> tuple[dict[str, list[str]], int]:
    """When each student posted or replied in the course's discussions and its groups' own
    (#1100), by user ID, and how many discussions couldn't be read. `/entries` leaves replies
    out; `/view` has them all."""
    activity: dict[str, list[str]] = {}

    def topics_of(place: str) -> list[tuple[str, dict]]:  # Canvas leaves announcements out unless asked
        path = f"/api/v1/{place}/discussion_topics"
        return [(path, t) for t in _paged_get(base, headers, path, {})
                + _paged_get(base, headers, path, {"only_announcements": "true"}) if t.get("id")]

    topics, unread = topics_of(f"courses/{cid}"), 0
    # A group's posts, in a group discussion too, are only in the group's own list.
    try:
        groups = _paged_get(base, headers, f"/api/v1/courses/{cid}/groups", {})
    except requests.RequestException:
        groups, unread = [], 1
    for group in groups:
        try:
            topics += topics_of(f"groups/{group['id']}")
        except requests.RequestException:
            unread += 1
    for path, topic in topics:
        view = None
        for wait in (0, 2, 5):  # 503: Canvas is still putting the discussion together
            time.sleep(wait)
            try:
                r = requests.get(f"{base}{path}/{topic['id']}/view",
                                 headers=headers, params={"include_new_entries": 1}, timeout=_TIMEOUT)
            except requests.RequestException:
                continue
            if r.status_code == 503:
                continue
            if r.status_code < 400:
                try:
                    view = r.json() or {}
                except ValueError:  # counted as unread; the other discussions still count
                    pass
            break
        if view is None:
            unread += 1
            continue
        for post in [*_posts(view.get("view") or []), *_posts(view.get("new_entries") or [])]:
            who = str(post.get("user_id"))
            stamps = [post.get("created_at")]
            if str(post.get("editor_id") or who) == who:  # someone else's edit isn't their activity
                stamps.append(post.get("updated_at"))
            activity.setdefault(who, []).extend(t for t in stamps if t)
    return activity, unread


def fetch_engagement(
    *,
    base_url: str,
    course_id: str,
    token: str,
    user_ids: list[int],
) -> tuple[list[dict[str, Any]], int]:
    """What each student did, and how many discussions couldn't be read (-1: none could).

    A student Canvas didn't answer for has `"checked": False`, never an empty record that
    looks like no activity.
    """
    headers = {"Authorization": f"Bearer {token}"}
    results = []
    try:
        activity, unread = fetch_discussion_activity(base_url, course_id, headers)
    except requests.RequestException as e:
        print(f"  [WARN] Couldn't read the course's discussions: {type(e).__name__}", file=sys.stderr)
        activity, unread = {}, -1

    for i, uid in enumerate(user_ids, 1):
        try:
            subs = fetch_student_submissions(base_url, course_id, headers, uid)
            checked = True
        except requests.RequestException as e:
            print(f"  [WARN] Failed to fetch student {uid}: {type(e).__name__}", file=sys.stderr)
            subs, checked = [], False
        results.append({
            "user_id": uid,
            "checked": checked,
            "submission_timestamps": [s["submitted_at"] for s in subs if s.get("submitted_at")],
            "discussion_timestamps": activity.get(str(uid), []),
        })
        if i % 10 == 0:
            print(f"  ...processed {i}/{len(user_ids)}", file=sys.stderr)

    return results, unread

"""Keep work assigned only to its Assign-to cards that way when it's updated.

Canvas assigns it to everyone when an assignment's due date is sent without the setting
(L65), and when a Classic Quiz is saved, or its module item renamed or published, while
its assignment alone holds it (L67). `canvas_sync` has its own, with a read-back."""
from __future__ import annotations

from collections.abc import Callable

import requests

CANT_READ = ("Nothing was sent to it: Canvas couldn't be read to check who it's assigned to, or "
             "it's no longer in that course.")


def keep(get: Callable, course_id, kind: str, item_id) -> dict | None:
    """What to add to the update of an `assignments` or `quizzes` item: the setting when it's
    limited to its Assign-to cards, else {}. None when Canvas can't be read."""
    try:
        item = get(f"/courses/{course_id}/{kind}/{item_id}")
        if isinstance(item, dict) and kind == "quizzes" and item.get("assignment_id") \
                and not item.get("only_visible_to_overrides"):
            item = get(f"/courses/{course_id}/assignments/{item['assignment_id']}")
    except requests.RequestException:
        return None
    if not isinstance(item, dict) or not item or "error" in item:
        return None
    return {"only_visible_to_overrides": True} if item.get("only_visible_to_overrides") else {}


class Kept:
    """Which of a course's items are unpublished and assigned to no one (or only through their
    Assign-to cards), so an update mustn't publish them: Canvas would show them to everyone in
    a Course Section they haven't been hidden in yet (L70, #1128). Each list is read once."""

    def __init__(self, read_list: Callable, get: Callable, course_id):
        self.read_list, self.get, self.base = read_list, get, f"/courses/{course_id}"
        self.lists: dict = {}

    def _find(self, kind: str, ref) -> dict | None:
        if kind not in self.lists:
            self.lists[kind] = self.read_list(f"{self.base}/{kind}")
        rows = self.lists[kind]
        if rows is None:
            return None
        key = "url" if kind == "pages" else "id"
        return next((r for r in rows if key in r and str(r[key]) == str(ref)), None)

    def pages_titled(self, title: str) -> list | None:
        """The addresses of the pages with this title, matched as `canvas_pages` does. None when Canvas couldn't be read."""
        self._find("pages", "")
        rows = self.lists["pages"]
        return None if rows is None else [r.get("url") for r in rows
                                          if (r.get("title") or "").strip().lower() == (title or "").strip().lower()]

    def kept(self, kind: str, ref) -> bool | None:
        """None when Canvas couldn't be read, or doesn't list it (renamed or deleted since)."""
        item = self._find(kind, ref)
        if item is None:
            return None
        if item.get("published") or item.get("only_visible_to_overrides"):
            return not item.get("published")
        if kind == "assignments":
            return False
        if item.get("assignment_id"):
            graded = self._find("assignments", item["assignment_id"])
            return None if graded is None else bool(graded.get("only_visible_to_overrides"))
        if kind == "quizzes":
            return False
        try:  # Canvas's lists don't say it for a page or an ungraded discussion
            more = self.get(f"{self.base}/{kind}/{ref}/date_details")
        except requests.RequestException:
            return None
        return bool(more.get("only_visible_to_overrides")) if isinstance(more, dict) else None

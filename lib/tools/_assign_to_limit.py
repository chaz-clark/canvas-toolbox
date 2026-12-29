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

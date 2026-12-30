"""Rebuilding a published Classic Quiz so students get its changed questions (L57).

Students get the copy Canvas saved when the quiz was published. Through the API the only
rebuild is unpublishing then publishing, which Canvas refuses once a student has taken
it; then the instructor opens it in Canvas and clicks Save. Shared by
`question_bank_update` (#888), `canvas_sync`'s questions update (#996) and
`canvas_quiz_questions` (#905)."""
from __future__ import annotations

import requests

import _canvas_retry as _cr

_TIMEOUT = 60


def _call(method: str, url: str, headers: dict, **kw) -> requests.Response:
    r = _cr.request(method, url, headers=headers, timeout=_TIMEOUT, client=requests, **kw)
    r.raise_for_status()
    return r


def _published(url: str, headers: dict) -> bool | None:
    """The quiz's published state as Canvas reads it now; None if Canvas can't say."""
    try:
        return bool(_call("GET", url, headers).json().get("published"))
    except (requests.RequestException, ValueError):
        return None


def rebuild(api: str, headers: dict, quiz: dict, left_unpublished: type[Exception]) -> bool | None:
    """Unpublish and publish a quiz no student has taken, so students get its changes
    (L57), and keep who it's assigned to (L67). Each step is checked by reading the quiz
    back: the API doesn't report unpublished changes, and a cut reply says nothing. False
    if Canvas wouldn't unpublish it (a student started it meanwhile): it stays published
    and needs saving in Canvas. None if Canvas couldn't say who it's assigned to: nothing
    was sent. Raises `left_unpublished` if it can't be read back as published again."""
    url = f"{api}/quizzes/{quiz['id']}"
    hidden = (f'Quiz "{quiz.get("title")}" was unpublished to rebuild it and may not be '
              "published again, so students may not see it. Check it in Canvas right away "
              f"and publish it: {url.replace('/api/v1', '')}")
    form = {"quiz[published]": "false"}
    if quiz.get("assignment_id") and not quiz.get("only_visible_to_overrides"):
        # Saving a quiz copies its own setting over its assignment's, so a quiz limited to its
        # Assign-to cards on the assignment alone would be assigned to everyone (L67).
        try:
            limited = _call("GET", f"{api}/assignments/{quiz['assignment_id']}", headers).json().get(
                "only_visible_to_overrides")
        except (requests.RequestException, ValueError):
            return None
        if limited:
            form["quiz[only_visible_to_overrides]"] = "true"
    try:
        _call("PUT", url, headers, data=form)
    except requests.RequestException:
        pass  # refused, or it landed and the reply was lost: the reading below says
    state = _published(url, headers)
    if state is None:
        raise left_unpublished(hidden)
    if state:
        return False
    for _attempt in range(2):
        try:
            _call("PUT", url, headers, data={"quiz[published]": "true"})
        except requests.RequestException:
            pass
        if _published(url, headers):
            return True
    raise left_unpublished(hidden)

"""Every read of a course's assignments gets the Everyone card's dates (#894, L39).

Canvas's assignment reads apply students' overrides: after one student's late-grace
card, `GET /courses/:id/assignments/:aid` (and the list, and assignment groups with
their assignments) reports that student's Due and Until as the assignment's own,
even to an instructor. Only `override_assignment_dates=false` returns the Everyone
card's dates. Every other card (a section's, a group's, a student's) is read from
`include[]=overrides` or the overrides endpoint.

`install()` adds `override_assignment_dates=false` to every GET of
/api/v1/courses/<id>/assignments[/<aid>] and /assignment_groups[/<id>] that doesn't
set it itself. `_env_loader` installs it, so every tool gets it. A read for one
student's own dates uses /users/:uid/courses/:cid/assignments (L39), which this
leaves alone.
"""
from __future__ import annotations

import re
import urllib.parse

import requests

PARAM = "override_assignment_dates"
_PATH = re.compile(r"/api/v1/courses/[^/]+/(?:assignments(?:/\d+)?"
                   r"|assignment_groups(?:/\d+(?:/assignments)?)?)/?$")


def wants_everyone_card(method: str, url: str, params) -> bool:
    """Whether this request is an assignment read that doesn't choose for itself."""
    if str(method).upper() != "GET":
        return False
    parts = urllib.parse.urlparse(str(url))
    if not _PATH.search(parts.path) or PARAM in parts.query:
        return False
    if isinstance(params, dict):
        return PARAM not in params
    if isinstance(params, (list, tuple)):
        return all(not (isinstance(p, (list, tuple)) and p and p[0] == PARAM) for p in params)
    if isinstance(params, (str, bytes)):
        return PARAM not in (params.decode() if isinstance(params, bytes) else params)
    return True


def with_everyone_card(params):
    """params with override_assignment_dates=false added, in the same shape."""
    if params is None:
        return {PARAM: "false"}
    if isinstance(params, dict):
        return {**params, PARAM: "false"}
    if isinstance(params, (list, tuple)):
        return [*params, (PARAM, "false")]
    if isinstance(params, bytes):
        return params + f"&{PARAM}=false".encode()
    return f"{params}&{PARAM}=false"


def install() -> None:
    """Wrap requests.Session.request once (requests.get and the retry rules use it)."""
    original = requests.Session.request
    if getattr(original, "_everyone_card", False):
        return

    def request(self, method, url, params=None, *args, **kwargs):
        if wants_everyone_card(method, url, params):
            params = with_everyone_card(params)
        return original(self, method, url, params, *args, **kwargs)

    request._everyone_card = True  # type: ignore[attr-defined]
    requests.Session.request = request  # type: ignore[method-assign]

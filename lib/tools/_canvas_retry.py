"""Canvas calls that survive a dropped connection without duplicating work (#445).

Instructors report the Canvas connection dropping during long tasks. Three rules:

  * A read or an update (every method but POST: GET, PUT, PATCH, DELETE, HEAD)
    gives the same result however
    many times it's sent (a repeated DELETE that had landed comes back
    "not found"), so a dropped connection, a timeout, or a "slow down" /
    "busy" answer (429, 502, 503, 504, or Canvas's throttle 403, below) is
    retried after a pause: up to 4
    attempts, waiting 2, 5 and 15 seconds, or as long as Canvas's Retry-After
    asks (at most 60).

  * A create (POST) may already have happened on Canvas when the connection
    drops or the gateway gives up (502/504). Sending it again is how
    announcements and assignments got duplicated (lesson L34). So it is retried
    only when Canvas certainly never received it: the connection was never made,
    or Canvas refused with 429/503 (Canvas's own "slow down" and "unavailable"
    answers; a proxy that answers 503 after forwarding would be the rare
    exception). Otherwise UnsureWrite is raised: the caller
    reports it as unsure and says to check Canvas before running it again.

    Pass safe_to_repeat=True for a POST that creates nothing new (an upload
    token request, a search).

  * A file upload's file send (send_file) is retried like an update: the slot
    is asked for with on_duplicate=overwrite, so a send that had landed is
    replaced, not doubled. Each retry asks for a new slot and reopens the file.

  * settle(look) is how a caller resolves an UnsureWrite: look for the thing
    again (by title, say) after 5 s and after another 20 s, never send it again.

Each retry prints one plain line to stderr, so a long run shows why it paused.

Canvas's request throttle answers "403 Forbidden (Rate Limit Exceeded)" unless the
school turns on its 429 setting (app/middleware/request_throttle.rb, #574). That 403
is treated as a 429: a "slow down" answer to a request Canvas didn't handle. Still
that after the last attempt, it is returned with status_code 429 (Canvas's 403 kept
as `canvas_status`), so every caller's "still busy" check (429 in _RETRY_STATUS)
treats it as busy, not as a refusal. Canvas gives a blocked token the same answer,
so a blocked token now waits through the retries before failing. Any other 403 is a
real refusal and is returned as it is.
"""
from __future__ import annotations

import sys
import time

import functools
import re

import requests
from urllib.parse import urlparse

_WAITS = (2, 5, 15)            # seconds before attempts 2, 3 and 4
_RETRY_STATUS = {429, 502, 503, 504}
_NOT_RECEIVED_STATUS = {429, 503}  # Canvas refused it: nothing was created
_MAX_RETRY_AFTER = 60
_SETTLE_WAITS = (5, 20)  # seconds before each look for a create that may have landed


# A dropped or cut connection. A reply cut off partway (ChunkedEncodingError,
# ContentDecodingError) means Canvas did receive the request.
_DROPPED = (requests.exceptions.ConnectionError, requests.exceptions.Timeout,
            requests.exceptions.ChunkedEncodingError, requests.exceptions.ContentDecodingError)


def why_unread(exc: BaseException) -> str:
    """Plain words for why a read from Canvas failed, for messages like "Canvas
    couldn't be read (…)". "no connection" only when there was none: a reply that
    isn't data, a slow answer or an unexpected error each say so (#934), with the
    address it came from (course and item ids only)."""
    resp = getattr(exc, "response", None)
    url = getattr(resp, "url", None) or getattr(getattr(exc, "request", None), "url", None)
    where = f" for {urlparse(url).path}" if url else ""
    if isinstance(exc, requests.exceptions.InvalidJSONError):  # includes JSONDecodeError
        return f"Canvas sent a page, not data{where}"
    status = getattr(resp, "status_code", None)
    if status:
        return f"HTTP {status}{where}"
    if isinstance(exc, requests.exceptions.Timeout):
        return f"Canvas took too long to answer{where}"
    if isinstance(exc, requests.exceptions.ConnectionError):
        return "no connection"
    if isinstance(exc, (requests.exceptions.MissingSchema, requests.exceptions.InvalidSchema,
                        requests.exceptions.InvalidURL)):
        # Raised before sending, so there's no request: the address is in the message.
        m = re.search(r"'([^']*)'", str(exc))
        bad = urlparse(m.group(1)).path if m else ""
        return f"an address the tool couldn't use{f' ({bad})' if bad else ''}"
    return f"an unexpected {type(exc).__name__}{where}"


def next_step(exc: BaseException) -> str:
    """What to do after a failed read: try again only when the connection dropped;
    otherwise trying again gives the same answer, so it's a toolkit bug to report."""
    if isinstance(exc, _DROPPED) and not isinstance(exc, requests.exceptions.InvalidJSONError):
        return "Try again in a minute."
    return "Trying again won't change it; this can be reported as a toolkit bug."


def json_of(resp):
    """resp.json(), but a reply that isn't JSON keeps its response, so why_unread can
    say where it came from (#934)."""
    try:
        return resp.json()
    except requests.exceptions.JSONDecodeError as e:
        raise requests.exceptions.InvalidJSONError(str(e), response=resp) from e


def stops_plainly(main):
    """For a tool's main(): a read Canvas never answered ends the run in plain words and
    exit 1, not a crash. Each change is reported where it's sent."""
    @functools.wraps(main)
    def run(*args, **kwargs):
        try:
            return main(*args, **kwargs)
        except _DROPPED as exc:
            sent = WRITES["landed"] or WRITES["unsure"]
            print(f"\nStopped: Canvas couldn't be read ({why_unread(exc)}). "
                  + ("What was sent is listed above. " if sent else "Nothing was changed. ")
                  + next_step(exc), file=sys.stderr)
            return 1
    return run


# How this process's requests that can change Canvas ended, for `_change_result` (#1053):
# answered with success; may have landed (a try went unanswered and no success followed);
# never taken (Canvas was busy or couldn't be reached).
WRITES = {"landed": 0, "unsure": 0, "busy": 0}


class UnsureWrite(Exception):
    """A create may or may not have reached Canvas; it was not sent again."""


def _never_sent(exc: Exception) -> bool:
    """True when the request certainly never reached Canvas."""
    if isinstance(exc, requests.exceptions.ConnectTimeout):
        return True
    if isinstance(exc, requests.exceptions.ConnectionError):
        text = repr(exc)
        return any(s in text for s in ("NewConnectionError", "NameResolutionError",
                                       "Failed to establish a new connection",
                                       "Connection refused"))
    return False


def _throttled(resp) -> bool:
    """Canvas asked to slow down: a 429, or its throttle's 403 (#574)."""
    if resp.status_code == 429:
        return True
    if resp.status_code != 403:
        return False
    return "Rate Limit Exceeded" in (getattr(resp, "text", "") or "")


def _status(resp) -> int:
    """The status the retry rules go by: Canvas's throttle 403 counts as 429."""
    return 429 if _throttled(resp) else resp.status_code


def _as_busy(resp):
    """A slow-down 403 handed back after the last attempt reads as a 429 (#574)."""
    if resp.status_code == 403 and _throttled(resp):
        resp.canvas_status = 403
        resp.status_code = 429
    return resp


def _retry_after(resp) -> float | None:
    try:
        return max(0.0, min(float(resp.headers.get("Retry-After", "")), _MAX_RETRY_AFTER))
    except (TypeError, ValueError):
        return None


def _note(why: str, wait: float, failed: int) -> None:
    """`failed` is the 0-based attempt that just failed; the next is failed + 2 of N."""
    print(f"  Canvas {why}; trying again in {wait:g} s "
          f"(attempt {failed + 2} of {len(_WAITS) + 1}).", file=sys.stderr)


def count(status: int | None, exc: Exception | None = None) -> None:
    """Record in WRITES how a request sent without `request` ended (#1055)."""
    if status is None:
        WRITES["busy" if exc is not None and _never_sent(exc) else "unsure"] += 1
    elif status < 400:
        WRITES["landed"] += 1
    elif status in _NOT_RECEIVED_STATUS:
        WRITES["busy"] += 1
    elif status >= 500:
        WRITES["unsure"] += 1


def request(method: str, url: str, *, safe_to_repeat: bool | None = None,
            sleep=None, client=None, **kwargs):
    """requests.request with the retry rules above. Returns the final response;
    raises the last connection error after the last attempt, or UnsureWrite.
    `client` is the caller's requests module (so the caller's stubs apply)."""
    http = client or requests
    method = method.upper()
    repeatable = (method != "POST") if safe_to_repeat is None else safe_to_repeat
    sleep = sleep or time.sleep
    last = len(_WAITS)
    # An export is a POST that changes nothing in the course
    writes = method not in ("GET", "HEAD", "OPTIONS") and not str(url).endswith("/content_exports")
    maybe = False  # an unanswered try that may have reached Canvas
    for attempt in range(last + 1):
        try:
            # requests.get/put/post/... by name (the same request as requests.request),
            # so callers' and tests' stubs of those functions still apply.
            resp = getattr(http, method.lower())(url, **kwargs)
        except _DROPPED as exc:
            maybe = maybe or not _never_sent(exc)
            if writes and (attempt == last or not (repeatable or _never_sent(exc))):
                WRITES["unsure" if maybe else "busy"] += 1
            if not repeatable and not _never_sent(exc):
                raise UnsureWrite(
                    f"the connection to Canvas dropped during a create ({type(exc).__name__}); "
                    f"Canvas may have done it already, so it was not sent again. Check "
                    f"Canvas before running it again.") from exc
            if attempt == last:
                raise
            _note(f"connection dropped ({type(exc).__name__})", _WAITS[attempt], attempt)
            sleep(_WAITS[attempt])
            continue
        status = _status(resp)
        refused_for_now = status in _NOT_RECEIVED_STATUS
        maybe = maybe or (status in _RETRY_STATUS and not refused_for_now)
        if writes and status < 400:
            WRITES["landed"] += 1
        elif writes and (attempt == last or status not in _RETRY_STATUS
                         or not (repeatable or refused_for_now)):  # the last word
            if maybe:
                WRITES["unsure"] += 1
            elif refused_for_now:
                WRITES["busy"] += 1
        if status in _RETRY_STATUS:
            if not repeatable and status not in _NOT_RECEIVED_STATUS:
                raise UnsureWrite(
                    f"Canvas answered a create with HTTP {resp.status_code}; it may have "
                    f"done it already, so it was not sent again. Check Canvas before "
                    f"running it again.")
            if attempt < last:
                wait = _retry_after(resp) or _WAITS[attempt]
                why = (f"asked to slow down (HTTP {resp.status_code})" if status == 429
                       else f"was busy (HTTP {resp.status_code})")
                _note(why, wait, attempt)
                sleep(wait)
                continue
        return _as_busy(resp)
    return resp  # pragma: no cover - the loop always returns or raises


class NoAnswer:
    """What `answer` returns when Canvas never answered: a stand-in for the response, with
    a status no server sends, so a caller's "refused" path runs instead of a crash."""
    status_code, ok = 599, False

    def __init__(self, text: str, outcome: str = "Unsure"):
        self.text, self.outcome = text, outcome
        self.headers: dict = {}
        self.links: dict = {}

    def json(self):
        raise ValueError(self.text)

    def raise_for_status(self):
        raise requests.exceptions.HTTPError(self.text, response=self)


_GIVE_UP_AFTER = 3  # changes in a row with no answer
_unanswered = {"in_a_row": 0}


def answer(method: str, url: str, **kwargs):
    """`request`, but a connection that stays down gives a NoAnswer instead of raising, so
    one lost reply never ends a run partway without saying what was sent. After
    3 changes in a row with no answer the rest aren't tried, until a read gets through."""
    writes = method.upper() not in ("GET", "HEAD", "OPTIONS")
    if writes and _unanswered["in_a_row"] >= _GIVE_UP_AFTER:
        WRITES["busy"] += 1
        return NoAnswer("not tried, because Canvas stopped answering", "Not tried")
    unsure = WRITES["unsure"]
    try:
        resp = request(method, url, **kwargs)
    except (UnsureWrite, *_DROPPED):
        _unanswered["in_a_row"] += writes
        if not writes:
            return NoAnswer("Canvas didn't answer, so this couldn't be read")
        if WRITES["unsure"] == unsure:  # no try reached Canvas, the first ones included
            return NoAnswer("Canvas couldn't be reached, so nothing was sent", "Not done")
        return NoAnswer("Canvas didn't answer, so this may or may not have gone in; check it in Canvas")
    _unanswered["in_a_row"] = 0
    return resp


def outcome(resp) -> str:
    """How a change that didn't succeed ended, in the glossary's words."""
    if isinstance(resp, NoAnswer):
        return resp.outcome
    return "Unsure" if resp.status_code >= 500 and resp.status_code != 503 else "Not done"


def said(resp, limit: int = 120) -> str:
    """A refused or unanswered change's reason, for a message."""
    return resp.text if isinstance(resp, NoAnswer) else f"HTTP {resp.status_code} {resp.text[:limit]}"


def send_file(start, local_path, filename: str, content_type: str, *,
              sleep=None, client=None, timeout=60):
    """Step 2 of a Canvas file upload (the file itself), retried like an update.

    `start()` asks Canvas for an upload slot and returns (upload_url,
    upload_params); it should ask with on_duplicate=overwrite, so a send that had
    already landed is replaced by the next one, not doubled. A caller that can't
    overwrite (submit_on_behalf: it could replace the student's own file) accepts
    an extra copy instead. Each attempt starts
    again from a new slot and reopens the file, so a retry sends the whole file,
    not whatever a used-up file handle has left. Returns the last send's response."""
    http = client or requests
    sleep = sleep or time.sleep
    last = len(_WAITS)
    for attempt in range(last + 1):
        upload_url, upload_params = start()
        try:
            with open(local_path, "rb") as fh:
                resp = http.post(upload_url, data=upload_params,
                                 files={"file": (filename, fh, content_type)},
                                 allow_redirects=True, timeout=timeout)
        except _DROPPED as exc:
            if attempt == last:
                raise
            _note(f"connection dropped while sending {filename} ({type(exc).__name__})",
                  _WAITS[attempt], attempt)
            sleep(_WAITS[attempt])
            continue
        status = _status(resp)
        if status in _RETRY_STATUS and attempt < last:
            wait = _retry_after(resp) or _WAITS[attempt]
            why = (f"asked to slow down (HTTP {resp.status_code})" if status == 429
                   else f"was busy (HTTP {resp.status_code})")
            _note(f"{why} while receiving {filename}", wait, attempt)
            sleep(wait)
            continue
        return _as_busy(resp)
    return resp  # pragma: no cover - the loop always returns or raises


def settle(look, *, sleep=None):
    """After an UnsureWrite: return what `look()` finds, looking after 5 s and
    again after another 20 s. The create is never sent again. Returns None when
    it isn't found or Canvas can't be asked (any requests exception)."""
    sleep = sleep or time.sleep
    for wait in _SETTLE_WAITS:
        sleep(wait)
        try:
            found = look()
        except requests.exceptions.RequestException:
            return None
        if found:
            return found
    return None

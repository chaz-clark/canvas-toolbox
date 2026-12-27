"""One JSON answer from a tool that changes Canvas, for programs that read it (#1057).

With `--json`, stdout holds only this and the printed messages go to stderr, unchanged.
The shape is the plan's (#1053): each change with a stable id and, once sent, done, not
done or unsure, with a reason as a code plus plain words. docs/json-report.md describes it.

A tool that never calls `start` with --json prints nothing extra. The record can't change
what a tool sends: nothing here is read back by one.
"""
from __future__ import annotations

import contextlib
import json
import sys
from collections.abc import Iterator
from typing import Any

import requests

import _canvas_retry as _cr
import _change_result as _result

DONE, NOT_DONE, UNSURE = _result.DONE, _result.NOT_DONE, _result.UNSURE


_STOPPED = {"stopped_early": "The run stopped on a problem. Changes it hadn't reached may not be listed."}


class _Run:
    def __init__(self, tool: str, reasons: dict[str, str]):
        self.tool, self.reasons = tool, {**_result.REASONS, **_STOPPED, **reasons}
        self.stdout: Any = None  # where the JSON goes; None without --json
        self.about: dict[str, Any] = {}
        self.changes: dict[str, dict[str, Any]] = {}
        self.notices: list[str] = []
        self.refused: str | None = None
        self.ready = False       # a preview that got to its end
        self.applying = False    # past every check: from here each change has a result
        self.current: str | None = None
        self.sent_before = 0     # what had reached Canvas, or may have, when it began
        self.child = False       # a tool it started may have sent something, uncounted here
        self.unsent = False      # the run broke on a file, before sending any of the item

    def reason(self, code: str | None) -> dict[str, str] | None:
        return {"code": code, "message": self.reasons.get(code, code)} if code else None

    def report(self) -> dict[str, Any]:
        kind = ("change_result" if self.applying else
                "change_preview" if self.ready and not self.refused else "change_refused")
        out: dict[str, Any] = {"version": 1, "kind": kind, "tool": self.tool, **self.about}
        rows = []
        for ident, one in self.changes.items():
            row = {k: one[k] for k in ("id", "action", "before", "expected")}
            code = one["reason"]
            if kind == "change_result":
                result = one["result"]
                if result is None and one["so_far"]:
                    result, code = one["so_far"]
                elif result is None and ident == self.current:  # stopped while sending it
                    result, code = ((NOT_DONE, "stopped_before_sending") if self.unsent
                                    else (UNSURE, "no_report"))
                elif result is None:
                    result, code = NOT_DONE, code or "not_tried"
                row["result"] = result
            else:
                row["ready"] = code is None
            row["reason"] = self.reason(code)
            row["warnings"] = [self.reason(w) for w in one["warnings"]]
            rows.append(row)
        if kind == "change_refused":
            out["reason"] = self.reason(self.refused or "stopped_before_sending")
        out["changes"] = rows
        out["notices"] = [self.reason(n) for n in self.notices]
        return out


_run: _Run | None = None


def _sent() -> int:
    return _cr.WRITES["landed"] + _cr.WRITES["unsure"]


def by_writes(before: dict[str, int], landed: str) -> tuple[str, str]:
    """How a change stands from what the requests since `before` (a copy of the retry
    code's WRITES) came to. `landed`: the reason when one got through."""
    new = {k: _cr.WRITES[k] - before[k] for k in before}
    if new["landed"]:
        return UNSURE, landed
    if new["unsure"]:
        return UNSURE, "connection_dropped"
    return NOT_DONE, "canvas_busy" if new["busy"] else "canvas_refused"


@contextlib.contextmanager
def running(tool: str, reasons: dict[str, str]) -> Iterator[None]:
    """Around a tool's main: prints the JSON at the end, however the run ends."""
    global _run
    run = _run = _Run(tool, reasons)
    try:
        yield
    except Exception as exc:
        if isinstance(exc, requests.RequestException):
            run.refused = run.refused or "canvas_unreachable"
        # A file that can't be read, and no send counted: certain that nothing was sent
        run.unsent = (isinstance(exc, (json.JSONDecodeError, UnicodeDecodeError, FileNotFoundError))
                      and _sent() == run.sent_before and not run.child)
        run.notices.append("stopped_early")
        raise
    finally:
        _run = None
        if run.stdout is not None:
            sys.stdout = run.stdout
            print(json.dumps(run.report(), indent=2, ensure_ascii=False))


def start(as_json: bool) -> None:
    """Once the options are read, before anything is printed."""
    if _run and as_json:
        _run.stdout, sys.stdout = sys.stdout, sys.stderr


def active() -> bool:
    return bool(_run and _run.stdout is not None)


def child_output() -> dict[str, Any]:
    """For subprocess.run: a tool started by this one prints with the messages, not in
    the JSON. Changing sys.stdout doesn't reach another process."""
    if _run:
        _run.child = True
    return {"stdout": sys.stderr} if active() else {}


def about(**what: Any) -> None:
    """What is being changed: the course, the assignment."""
    if _run:
        _run.about.update(what)


def change(ident: str, action: str, *, before: str | None = None, expected: str | None = None,
           reason: str | None = None) -> str:
    """One planned change; with a reason, it won't be sent. Returns its id: a second change
    with the same id gets -2, and so on."""
    if _run:
        base, number = ident, 1
        while ident in _run.changes:
            number += 1
            ident = f"{base}-{number}"
        _run.changes[ident] = {"id": ident, "action": action, "before": before, "expected": expected,
                               "reason": reason, "result": None, "so_far": None, "warnings": []}
    return ident


def revise(ident: str, action: str, before: str | None, expected: str | None) -> None:
    """A change as it will really be sent, when the list was made again during the run."""
    if planned(ident) and _run:
        _run.changes[ident].update(action=action, before=before, expected=expected)
    else:
        change(ident, action, before=before, expected=expected)


def planned(ident: str) -> bool:
    return bool(_run and ident in _run.changes)


def warn(ident: str, code: str) -> None:
    """Something to know about a change that will still be sent, or was."""
    if _run and ident in _run.changes and code not in _run.changes[ident]["warnings"]:
        _run.changes[ident]["warnings"].append(code)


def notice(code: str) -> None:
    """Something to know about the whole run."""
    if _run and code not in _run.notices:
        _run.notices.append(code)


def refuse(code: str) -> None:
    if _run:
        _run.refused = code


@contextlib.contextmanager
def refusing(code: str) -> Iterator[None]:
    """For a check that ends the run itself."""
    try:
        yield
    except SystemExit:
        refuse(code)
        raise


def preview_ready() -> None:
    if _run:
        _run.ready = True


def applying() -> None:
    if _run:
        _run.applying = True


def sending(ident: str) -> None:
    if _run:
        _run.current, _run.sent_before = ident, _sent()


def so_far(ident: str, result: str, reason: str | None = None) -> None:
    """How a change ended as far as is known, until Canvas is read again: what is said if
    the run stops before `ended`."""
    if _run and ident in _run.changes:
        _run.changes[ident]["so_far"] = (result, reason)
        _run.current = None


def ended(ident: str, result: str, reason: str | None = None) -> None:
    if _run and ident in _run.changes:
        one = _run.changes[ident]
        if one["result"] in (DONE, UNSURE) and result == NOT_DONE:  # sent twice, one landed
            result, reason = UNSURE, "partly_landed"
        one.update(result=result, reason=reason)
        _run.current = None

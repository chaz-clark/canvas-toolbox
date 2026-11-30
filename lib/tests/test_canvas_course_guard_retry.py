"""Tests — the course guard's reads survive a dropped connection (#445).

The guard runs before every Canvas write and refuses one it can't check (#535).
Its two reads now go through the retry rules, so a single dropped connection no
longer stops a run before it starts; Canvas still not answering after the retries
is still an error, and a write is still refused. Sleeps are skipped.
"""
import json
import sys
from pathlib import Path

import pytest
import requests

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import _canvas_retry as cr  # noqa: E402
import canvas_course_guard as guard  # noqa: E402


class _Resp:
    def __init__(self, status=200, body=None):
        self.status_code, self.headers = status, {}
        self._body = {} if body is None else body
        self.text = json.dumps(self._body)
        self.content = self.text.encode()

    def json(self):
        return self._body


def _canvas(monkeypatch, answers):
    calls = []

    def get(url, **kwargs):
        calls.append(url)
        out = answers.pop(0)
        if isinstance(out, Exception):
            raise out
        return out
    monkeypatch.setattr(requests, "get", get)
    monkeypatch.setattr(cr.time, "sleep", lambda s: None)
    return calls


def test_a_dropped_course_read_is_retried(monkeypatch):
    calls = _canvas(monkeypatch, [
        requests.exceptions.ConnectionError("Connection aborted."),
        _Resp(200, {"name": "C", "total_students": 0, "workflow_state": "available"}),
        _Resp(200, [])])
    verdict, _, name = guard.check_course_safety("https://x", {}, "1")
    assert verdict == guard.SAFE and name == "C" and len(calls) == 3


def test_a_dropped_blueprint_read_is_retried(monkeypatch):
    calls = _canvas(monkeypatch, [
        _Resp(200, {"name": "C", "total_students": 0, "workflow_state": "available"}),
        requests.exceptions.ReadTimeout("read timed out"),
        _Resp(200, [{"id": 9}])])
    verdict, _, _ = guard.check_course_safety("https://x", {}, "1")
    assert verdict == guard.BLUEPRINT_CHILD and len(calls) == 3


def test_canvas_still_not_answering_still_refuses_a_write(monkeypatch, capsys):
    _canvas(monkeypatch, [requests.exceptions.ConnectionError("down")] * 4)
    monkeypatch.setattr(guard, "opened_above_courses", lambda: False)
    with pytest.raises(SystemExit) as e:
        guard.enforce("https://x", {}, "1", "write")
    assert e.value.code == 2 and "Canvas didn't answer" in capsys.readouterr().err


def test_still_busy_after_the_retries_is_an_error_not_a_verdict(monkeypatch):
    _canvas(monkeypatch, [_Resp(503, {})] * 4)
    verdict, reasons, _ = guard.check_course_safety("https://x", {}, "1")
    assert verdict == guard.ERROR and "503" in reasons[0]

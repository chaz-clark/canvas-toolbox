"""BYU-57: write/guard paths narrow their excepts — a bug must surface, not be swallowed."""
import sys
from pathlib import Path

import pytest
import requests

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import canvas_sync  # noqa: E402
import grader_push  # noqa: E402


def test_newquiz_write_reports_network_error(monkeypatch):
    def boom(*a, **k):
        raise requests.ConnectionError("down")
    monkeypatch.setattr(canvas_sync, "_http", boom)
    assert "error" in canvas_sync._newquiz_write("POST", "/x", {})


def test_newquiz_write_does_not_swallow_bugs(monkeypatch):
    def boom(*a, **k):
        raise KeyError("bug")
    monkeypatch.setattr(canvas_sync, "_http", boom)
    with pytest.raises(KeyError):
        canvas_sync._newquiz_write("POST", "/x", {})


def test_posting_policy_read_unknown_on_network_error(monkeypatch):
    def boom(*a, **k):
        raise requests.Timeout("slow")
    monkeypatch.setattr(grader_push, "_req", boom)
    assert grader_push.assignment_posts_manually("b", "1", {}, 2) is None


def test_posting_policy_read_does_not_swallow_bugs(monkeypatch):
    def boom(*a, **k):
        raise AttributeError("bug")
    monkeypatch.setattr(grader_push, "_req", boom)
    with pytest.raises(AttributeError):
        grader_push.assignment_posts_manually("b", "1", {}, 2)

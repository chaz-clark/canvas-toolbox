"""Tests — a unit test can't reach a real Canvas (#578).

#577: two tests read a stray local course folder and sent its dates to the real
Canvas with the maintainer's token; nothing landed only by luck. conftest's
autouse guard now fails any test that sends a request to a Canvas address (the
configured CANVAS_BASE_URL's host, or any *.instructure.com), unless it uses the
sandbox fixtures. Tests that stub requests.get/post never reach it.
"""
import pytest
import requests

import conftest


def test_a_request_to_an_instructure_address_fails_the_test():
    with pytest.raises(pytest.fail.Exception) as e:
        requests.get("https://example.instructure.com/api/v1/courses/1", timeout=5)
    assert "tried to reach Canvas at example.instructure.com" in str(e.value)


def test_the_configured_canvas_host_is_guarded(monkeypatch):
    monkeypatch.setattr(conftest, "_CANVAS_HOSTS", {"canvas.example.edu"})
    with pytest.raises(pytest.fail.Exception) as e:
        requests.post("https://canvas.example.edu/api/v1/courses/1/pages", timeout=5)
    assert "canvas.example.edu" in str(e.value) and "stub the call" in str(e.value)


def test_a_tools_broad_except_cant_swallow_it():
    """Tools wrap calls in `except Exception`; the guard must still end the test."""
    def tool():
        try:
            requests.get("https://school.instructure.com/api/v1/courses/1", timeout=5)
        except Exception:
            return "swallowed"
        return "sent"
    with pytest.raises(pytest.fail.Exception):
        tool()


def test_a_stubbed_call_is_unaffected(monkeypatch):
    class R:
        status_code = 200
    monkeypatch.setattr(requests, "get", lambda *a, **k: R())
    assert requests.get("https://school.instructure.com/api/v1/courses/1").status_code == 200


def test_other_addresses_are_not_canvas():
    assert not conftest._is_canvas("127.0.0.1")
    assert not conftest._is_canvas("canvas.test")
    assert conftest._is_canvas("byu.instructure.com")

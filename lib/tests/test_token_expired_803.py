"""When Canvas refuses the saved token, the instructor hears it in plain words and the
token popup opens for a new one (#803).

Every tool that loads the course's settings watches its Canvas answers; at exit, if
Canvas said 401 (the token was refused), one plain message says so and how to get a new
token in: the token popup, never the token file, never the chat.
"""
import io
import sys
from pathlib import Path

import pytest
import requests

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "lib" / "tools"))
import _token_watch as tw  # noqa: E402

TOKEN = "7~SECRETsecretSECRETsecret"  # visibly fake
BASE = "https://canvas.example.edu"


@pytest.fixture
def canvas(monkeypatch):
    """Canvas answers every request with the status the test sets."""
    answer = {"status": 200}

    def fake_send(self, request, **kwargs):
        r = requests.Response()
        r.status_code = answer["status"]
        r.url = request.url
        r.request = request
        if answer["status"] == 401 and answer.get("token_refused", True):
            r.headers["WWW-Authenticate"] = 'Bearer realm="canvas-lms"'
            r._content = b'{"errors":[{"message":"Invalid access token."}]}'
        else:
            r._content = b'{"status":"unauthorized","errors":[{"message":"user not authorized"}]}'
        return r

    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", fake_send)
    monkeypatch.setenv("CANVAS_BASE_URL", BASE)
    monkeypatch.setenv("CANVAS_API_TOKEN", TOKEN)
    monkeypatch.setattr(tw, "_refused", False)
    monkeypatch.setattr(tw, "_registered", True)  # no real atexit hook from tests
    tw.install()
    return answer


def _report() -> str:
    out = io.StringIO()
    tw.report(out)
    return out.getvalue()


def _get(url=f"{BASE}/api/v1/courses/1"):
    requests.get(url, headers={"Authorization": f"Bearer {TOKEN}"}, timeout=5)


def test_a_refused_token_says_so_in_plain_words_and_opens_the_popup(canvas):
    canvas["status"] = 401
    _get()
    text = _report()
    assert "Canvas didn't accept the saved Canvas token" in text
    assert "expired" in text
    assert "cb_enter_token.py --popup" in text
    assert "never ask for the token in chat" in text.lower()


def test_it_never_sends_the_instructor_to_the_token_file(canvas):
    canvas["status"] = 401
    _get()
    text = _report()
    assert "~/.canvas/config" not in text and "--open" not in text


def test_the_token_never_appears(canvas):
    canvas["status"] = 401
    _get()
    assert TOKEN not in _report()


@pytest.mark.parametrize("status", [200, 403, 404, 429, 500, 503])
def test_busy_offline_or_other_answers_say_nothing(canvas, status):
    canvas["status"] = status
    _get()
    assert _report() == ""


def test_a_401_for_permission_with_a_working_token_says_nothing(canvas):
    canvas.update(status=401, token_refused=False)  # no WWW-Authenticate, not "Invalid"
    _get()
    assert _report() == ""


def test_a_broken_canvas_address_never_breaks_a_request(canvas, monkeypatch):
    monkeypatch.setenv("CANVAS_BASE_URL", "https://[canvas")
    canvas["status"] = 401
    _get("https://api.github.com/repos/x/y")  # must not raise
    assert _report() == ""


def test_the_message_is_plain_ascii_apart_from_the_address(canvas):
    canvas["status"] = 401
    _get()
    assert _report().isascii()


def test_offline_says_nothing(canvas, monkeypatch):
    def offline(self, request, **kwargs):
        raise requests.ConnectionError("no network")
    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", offline)
    tw.install()
    with pytest.raises(requests.ConnectionError):
        _get()
    assert _report() == ""


def test_the_rules_say_the_same_popup_serves_a_refused_token():
    text = " ".join((ROOT / "AGENTS.md").read_text(encoding="utf-8").split())
    assert "Same if a tool says Canvas refused it" in text


def test_a_401_from_another_service_says_nothing(canvas):
    canvas["status"] = 401
    _get("https://api.github.com/repos/x/y")
    assert _report() == ""


def test_no_saved_token_says_none_is_saved_yet(canvas, monkeypatch):
    monkeypatch.setenv("CANVAS_API_TOKEN", "")
    canvas["status"] = 401
    _get()
    text = _report()
    assert "No Canvas token is saved yet" in text
    assert "cb_enter_token.py --popup" in text


def test_installing_twice_watches_once(canvas):
    tw.install()
    canvas["status"] = 401
    _get()
    assert _report().count("Canvas didn't accept") == 1


def test_every_tool_that_loads_settings_is_watched():
    src = (ROOT / "lib" / "tools" / "_env_loader.py").read_text(encoding="utf-8")
    assert "_token_watch" in src


def test_the_token_check_and_the_update_point_to_the_popup_not_the_file():
    check = (ROOT / "lib" / "tools" / "cb_enter_token.py").read_text(encoding="utf-8")
    update = (ROOT / "lib" / "tools" / "cb_update.py").read_text(encoding="utf-8")
    assert "paste it over the old one" not in check
    assert "fine to re-paste into" not in update
    assert "--popup" in update

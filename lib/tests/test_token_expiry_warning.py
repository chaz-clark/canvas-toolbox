"""The saved Canvas token's expiry is said a week ahead, at the start of a session."""
from __future__ import annotations

import io
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import cb_enter_token as cet  # noqa: E402
import cb_secure_token as cst  # noqa: E402
import update_reminder as ur  # noqa: E402

TOKEN = "77~fakeAbcdefgh"
SOON = datetime.now(timezone.utc) + timedelta(days=3)


def _iso(when):
    return when.strftime("%Y-%m-%dT%H:%M:%SZ")


def _canvas(monkeypatch, listed):
    asked = []

    class Opener:
        def open(self, req, timeout=None):
            return urlopen(req)

    def urlopen(req):
        asked.append(req)
        if isinstance(listed, Exception):
            raise listed
        return io.BytesIO(json.dumps(listed).encode())
    monkeypatch.setattr(cst.urllib.request, "build_opener", lambda *a: Opener())
    return asked


@pytest.mark.parametrize("shown", ["77~fa...", "fakeA..."])
def test_the_token_is_found_by_its_first_characters(monkeypatch, shown):
    asked = _canvas(monkeypatch, [{"visible_token": "other...", "expires_at": None}, {"visible_token": None},
                                  {"visible_token": shown, "expires_at": _iso(SOON)}])
    assert abs(cst.token_expiry(TOKEN, "canvas.invalid") - SOON) < timedelta(seconds=2)
    assert asked[0].get_method() == "GET" and "fake" not in asked[0].full_url


@pytest.mark.parametrize("listed", [
    [], {"errors": "no"}, ["x"], OSError("down"),
    [{"visible_token": "fakeA...", "expires_at": None}],
    [{"visible_token": "...", "expires_at": _iso(SOON)}],
    [{"visible_token": "fakeA...", "expires_at": _iso(SOON)}, {"visible_token": "77~fa...", "expires_at": _iso(SOON)}],
])
def test_no_date_when_canvas_cant_say(monkeypatch, listed):
    _canvas(monkeypatch, listed)
    assert cst.token_expiry(TOKEN, "canvas.invalid") is None


@pytest.fixture
def saved(tmp_path, monkeypatch):
    config = tmp_path / "config"
    config.write_text(f"export CANVAS_API_TOKEN={TOKEN}\nexport CANVAS_BASE_URL=https://canvas.invalid\n")
    monkeypatch.setattr(cet, "GLOBAL_CONFIG", config)
    monkeypatch.delenv("CANVAS_API_TOKEN", raising=False)
    monkeypatch.chdir(tmp_path)
    return config


@pytest.mark.parametrize("days, said", [(3, True), (6.9, True), (8, False), (60, False), (-1, False)])
def test_the_note_comes_in_the_last_week(saved, monkeypatch, days, said):
    when = datetime.now(timezone.utc) + timedelta(days=days)
    _canvas(monkeypatch, [{"visible_token": "fakeA...", "expires_at": _iso(when)}])
    note = cet.expiry_note()
    assert bool(note) is said
    if said:
        assert cet._day(when) in note and "Want to replace it now?" in note and "--popup" in note
        assert "fake" not in note


def test_no_saved_token_asks_canvas_nothing(saved, monkeypatch):
    saved.write_text("export CANVAS_API_TOKEN=\n")
    asked = _canvas(monkeypatch, [])
    assert cet.expiry_note() is None and asked == []


def test_a_course_with_its_own_token_isnt_told_about_the_saved_one(saved, monkeypatch):
    asked = _canvas(monkeypatch, [{"visible_token": "fakeA...", "expires_at": _iso(SOON)}])
    Path(".env").write_text("CANVAS_API_TOKEN=another-fake-one\n")
    assert cet.expiry_note() is None and asked == []
    Path(".env").write_text("CANVAS_API_TOKEN=\n")
    assert cet.expiry_note()


def test_the_token_never_follows_a_redirect_elsewhere():
    req = cst.urllib.request.Request("https://canvas.invalid/a", headers={"Authorization": "Bearer x"})
    go = cst._SameHost().redirect_request
    assert go(req, None, 302, "", {}, "https://elsewhere.invalid/a") is None
    assert go(req, None, 302, "", {}, "https://canvas.invalid/b").full_url.endswith("/b")


def test_the_console_is_made_ready_for_the_note(monkeypatch):
    """The note has an arrow, which a Windows console can't print by itself (#123)."""
    import _env_loader
    ready = []
    monkeypatch.setattr(_env_loader, "force_utf8_console", lambda: ready.append(1))
    monkeypatch.setattr(ur, "question", lambda **k: None)
    monkeypatch.setattr(ur, "codex_trust_note", lambda p: None)
    monkeypatch.setattr(cet, "expiry_note", lambda: None)
    ur.main(["--session-start"])
    assert ready


def test_the_session_start_says_it_and_check_doesnt(monkeypatch, capsys):
    monkeypatch.setattr(ur, "question", lambda **k: None)
    monkeypatch.setattr(ur, "codex_trust_note", lambda p: None)
    monkeypatch.setattr(cet, "expiry_note", lambda: "TOKEN NOTE (fake)")
    ur.main(["--session-start"])
    assert "TOKEN NOTE (fake)" in capsys.readouterr().out
    ur.main(["--check"])
    assert "TOKEN NOTE" not in capsys.readouterr().out

    def broken():
        raise RuntimeError("x")
    monkeypatch.setattr(cet, "expiry_note", broken)
    assert ur.main(["--session-start"]) == 0

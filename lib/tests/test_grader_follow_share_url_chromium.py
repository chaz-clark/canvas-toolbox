"""The share-link reader downloads its browser the first time it's needed (#692).

Setup no longer downloads Chromium (~300 MB) for every instructor, so
grader_follow_share_url fetches it on first use, saying so in plain words.
No network: the download and the checks are stubbed.
"""
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))
import grader_follow_share_url as g  # noqa: E402


def _stub(monkeypatch, checks, returncode=0):
    seen = iter(checks)
    monkeypatch.setattr(g, "_playwright_available", lambda: next(seen))
    calls = []
    monkeypatch.setattr(subprocess, "run",
                        lambda cmd, **kw: calls.append(cmd) or SimpleNamespace(returncode=returncode))
    return calls


def test_missing_browser_is_downloaded_once_then_used(monkeypatch, capsys):
    calls = _stub(monkeypatch, [(False, g.NO_CHROMIUM), (True, "")])
    assert g._ensure_chromium() == (True, "")
    assert calls == [[sys.executable, "-m", "playwright", "install", "chromium"]]
    assert "Downloading it now (about 300 MB, once per computer)" in capsys.readouterr().err


def test_a_browser_already_there_downloads_nothing(monkeypatch):
    calls = _stub(monkeypatch, [(True, "")])
    assert g._ensure_chromium() == (True, "")
    assert calls == []


def test_a_failed_download_says_so_plainly_and_tells_the_agent(monkeypatch):
    _stub(monkeypatch, [(False, g.NO_CHROMIUM)], returncode=1)
    ok, msg = g._ensure_chromium()
    assert not ok and msg == g.CHROMIUM_DOWNLOAD_FAILED
    assert "uv run" not in msg and "AGENT:" in msg


def test_a_download_that_hangs_stops(monkeypatch):
    _stub(monkeypatch, [(False, g.NO_CHROMIUM)])

    def hang(cmd, **kw):
        assert kw.get("timeout")
        raise subprocess.TimeoutExpired(cmd, kw["timeout"])
    monkeypatch.setattr(subprocess, "run", hang)
    assert g._ensure_chromium() == (False, g.CHROMIUM_DOWNLOAD_FAILED)


def test_playwright_itself_missing_is_not_downloaded(monkeypatch):
    calls = _stub(monkeypatch, [(False, "Playwright isn't installed")])
    assert g._ensure_chromium() == (False, "Playwright isn't installed")
    assert calls == []

"""Tests for _md_to_pdf — chrome discovery, md->html, render_pair control flow (no real Chrome)."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))

import _md_to_pdf as mp


def test_find_chrome_prefers_platform_path(monkeypatch, tmp_path):
    fake = tmp_path / "chrome"
    fake.write_text("")
    monkeypatch.setattr(mp.sys, "platform", "linux")
    monkeypatch.setattr(mp, "_CHROME_PATHS_LINUX", [str(fake)])
    assert mp.find_chrome() == str(fake)


def test_find_chrome_falls_back_to_path_lookup(monkeypatch):
    monkeypatch.setattr(mp.sys, "platform", "linux")
    monkeypatch.setattr(mp, "_CHROME_PATHS_LINUX", ["/nonexistent/chrome"])
    monkeypatch.setattr(mp.shutil, "which",
                        lambda n: "/opt/bin/chromium" if n == "chromium" else None)
    assert mp.find_chrome() == "/opt/bin/chromium"


def test_find_chrome_none(monkeypatch):
    monkeypatch.setattr(mp.sys, "platform", "darwin")
    monkeypatch.setattr(mp, "_CHROME_PATHS_DARWIN", ["/nonexistent/chrome"])
    monkeypatch.setattr(mp.shutil, "which", lambda n: None)
    assert mp.find_chrome() is None


def test_find_chrome_uses_platform_specific_list(monkeypatch):
    monkeypatch.setattr(mp.sys, "platform", "win32")
    monkeypatch.setattr(mp, "_CHROME_PATHS_WIN32", ["/nonexistent/chrome.exe"])
    monkeypatch.setattr(mp, "_CHROME_PATHS_LINUX", ["/should/not/matter"])
    monkeypatch.setattr(mp.shutil, "which", lambda n: None)
    assert mp.find_chrome() is None


def test_md_to_html_renders_tables_and_title():
    html = mp.md_to_html("# Hi\n\n| a | b |\n|---|---|\n| 1 | 2 |\n", title="T1")
    assert "<title>T1</title>" in html
    assert "<h1>Hi</h1>" in html
    assert "<table>" in html
    assert "font-family" in html  # default CSS embedded


def test_md_to_html_custom_css():
    assert "body{x:y}" in mp.md_to_html("hi", css="body{x:y}")


def test_md_to_html_fallback_escapes(monkeypatch):
    import builtins
    real_import = builtins.__import__

    def fake_import(name, *a, **k):
        if name == "markdown":
            raise ImportError
        return real_import(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    html = mp.md_to_html("<script>x</script> & y", title="T")
    assert "<pre>&lt;script&gt;x&lt;/script&gt; &amp; y</pre>" in html


def test_render_pair_missing_source(tmp_path, capsys):
    assert mp.render_pair(tmp_path / "nope.md") is None
    assert "source MD not found" in capsys.readouterr().err


def test_render_pair_no_chrome(tmp_path, monkeypatch, capsys):
    md = tmp_path / "r.md"
    md.write_text("# x")
    monkeypatch.setattr(mp, "find_chrome", lambda: None)
    assert mp.render_pair(md) is None
    assert "no Chromium-family browser" in capsys.readouterr().err
    assert not md.with_suffix(".html").exists()


def test_render_pair_success_cleans_up_html(tmp_path, monkeypatch):
    md = tmp_path / "r.md"
    md.write_text("# x")
    monkeypatch.setattr(mp, "find_chrome", lambda: "/fake/chrome")
    seen = {}

    def fake_run(cmd, **kw):
        seen["cmd"] = cmd
        assert md.with_suffix(".html").exists()  # intermediate exists during render
        md.with_suffix(".pdf").write_bytes(b"%PDF-1.4 fake pdf")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(mp.subprocess, "run", fake_run)
    out = mp.render_pair(md, title="Rep")
    assert out == md.with_suffix(".pdf")
    assert "--headless" in seen["cmd"]
    assert "--use-mock-keychain" in seen["cmd"]  # else macOS can ask for a keychain
    assert not md.with_suffix(".html").exists()


def test_render_pair_failure_when_no_pdf(tmp_path, monkeypatch, capsys):
    md = tmp_path / "r.md"
    md.write_text("# x")
    monkeypatch.setattr(mp, "find_chrome", lambda: "/fake/chrome")
    monkeypatch.setattr(mp.subprocess, "run",
                        lambda cmd, **k: subprocess.CompletedProcess(cmd, 1, "", "boom"))
    assert mp.render_pair(md) is None
    assert "PDF render failed" in capsys.readouterr().err
    assert not md.with_suffix(".html").exists()


def test_render_pair_rejects_partial_pdf_even_if_chrome_leaves_a_file(tmp_path, monkeypatch, capsys):
    md = tmp_path / "r.md"
    md.write_text("# x")
    monkeypatch.setattr(mp, "find_chrome", lambda: "/fake/chrome")

    def fake_run(cmd, **k):
        md.with_suffix(".pdf").write_bytes(b"not a pdf")
        return subprocess.CompletedProcess(cmd, 1, "", "failed")

    monkeypatch.setattr(mp.subprocess, "run", fake_run)
    assert mp.render_pair(md) is None
    assert not md.with_suffix(".pdf").exists()
    assert "PDF render failed" in capsys.readouterr().err


def test_render_pair_timeout(tmp_path, monkeypatch, capsys):
    md = tmp_path / "r.md"
    md.write_text("# x")
    monkeypatch.setattr(mp, "find_chrome", lambda: "/fake/chrome")

    def fake_run(cmd, **kw):
        raise subprocess.TimeoutExpired(cmd, 60)

    monkeypatch.setattr(mp.subprocess, "run", fake_run)
    assert mp.render_pair(md) is None
    assert "timed out" in capsys.readouterr().err
    assert not md.with_suffix(".html").exists()

"""More kinds of shared AI chat links (#867). What each page looks like was read from the
live sites on 2026-12-31, with made-up ids."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import grader_fetch as gf  # noqa: E402
import grader_follow_share_url as g  # noqa: E402

LINKS = [("https://chatgpt.com/s/cx_0123456789abcdef0123456789abcdef", "chatgpt"),
         ("https://chatgpt.com/s/t_0123456789abcdef", "chatgpt"),
         ("https://chatgpt.com/share/e/00000000-0000-0000-0000-000000000000", "chatgpt"),
         ("https://chatgpt.com/share/00000000-0000-0000-0000-000000000000", "chatgpt"),
         ("https://share.gemini.google/abcdEFGH1234", "gemini"),
         ("https://gemini.google.com/share/abcdef123456", "gemini")]


@pytest.mark.parametrize("url, service", LINKS)
def test_each_kind_of_link_is_found_whole_and_starts_the_step(url, service, tmp_path, monkeypatch):
    found = g.detect_share_urls(f"My log: {url}\nand more")
    assert [(s.service, s.url) for s in found] == [(service, url)]
    (tmp_path / "submissions_raw").mkdir()
    (tmp_path / "submissions_raw" / "FK_501.txt").write_text(url)
    ran = []
    monkeypatch.setattr(gf, "run_chain_step", lambda name, cmd: ran.append(name) or 0)
    gf._maybe_follow_share_urls("auto", tmp_path)
    assert ran == ["follow_share_url"]


@pytest.mark.parametrize("url", ["https://chatgpt.com/", "https://chatgpt.com/s/", "https://gemini.google/about",
                                 "https://chatgpt.com/auth/login"])
def test_other_pages_arent_share_links(url):
    assert g.detect_share_urls(url) == []


@pytest.mark.parametrize("status, url, text, why", [
    (200, "https://chatgpt.com/auth/login?next=%2Fshare%2Fe%2F0", "Log in or sign up", "private"),
    (200, "https://accounts.google.com/v3/signin", "", "private"),
    (200, "https://chatgpt.com/s/cx_0", "ChatGPT Shared chat not found Log in", "gone"),
    (404, "https://share.gemini.google/x", "404.", "gone"),
    # A deleted ChatGPT link fills its page with thousands of characters of sample prompts
    (404, "https://chatgpt.com/share/0", "Help me plan a week of meals " * 200, "gone"),
    # A real chat about a missing page is a chat
    (200, "https://chatgpt.com/share/1", "Why do I get 404 page not found in Flask? " + "It means " * 20, ""),
    (200, "https://chatgpt.com/share/1", "It said shared chat not found. " + "That means " * 90, "")])
def test_what_the_page_is(status, url, text, why):
    assert g.no_chat_here(status, url, text) == why


def test_a_private_link_says_what_the_student_needs_to_do():
    stub = g.emit_private_stub(service="chatgpt", hash_short="00000000")
    assert "share a public link" in stub and "don't judge it" in stub

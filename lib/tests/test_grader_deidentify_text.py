"""Tier 1 unit tests — grader_deidentify_text pure-logic helpers.
Source: lib/tools/grader_deidentify_text.py
"""
import sys
from pathlib import Path

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import grader_deidentify_text as gdt


def test_read_text_fallback_utf8(tmp_path):
    """UTF-8 bytes decoded correctly and reports utf-8."""
    text = "Hello wörld"
    raw = text.encode("utf-8")
    tmp = tmp_path / "utf8.txt"
    tmp.write_bytes(raw)
    result, enc = gdt.read_text_with_fallback(tmp)
    assert result == text
    assert enc == "utf-8"


def test_read_text_fallback_cp1252(tmp_path):
    """Non-UTF-8 byte that is valid CP1252 → decoded via CP1252, not Latin-1."""
    p = tmp_path / "data.txt"
    p.write_bytes("caf\xe9".encode("latin-1"))
    result, enc = gdt.read_text_with_fallback(p)
    assert result == "café"
    assert enc == "cp1252"


def test_read_text_fallback_latin1(tmp_path):
    """Byte undefined in CP1252 (0x81) → falls through to Latin-1."""
    p = tmp_path / "data.txt"
    p.write_bytes(b"a\x81b")
    result, enc = gdt.read_text_with_fallback(p)
    assert result == "a\x81b"
    assert enc == "latin-1"


def test_strip_html_basic():
    html = "<p>Hello <b>world</b></p><br/><em>end</em>"
    out = gdt.strip_html(html)
    assert "<" not in out
    assert "Hello" in out and "world" in out and "end" in out


def test_strip_html_br_becomes_newline():
    html = "<p>Line one</p><br/><p>Line two</p>"
    out = gdt.strip_html(html)
    assert "\n" in out


def test_scrub_replaces_terms():
    text = "John Doe submitted the assignment."
    result, n = gdt.scrub(text, ["John Doe", "Doe"])
    assert "John Doe" not in result
    assert n >= 1


def test_scrub_no_match():
    text = "Generic student wrote this."
    result, n = gdt.scrub(text, ["Specific Name"])
    assert result == text
    assert n == 0


def test_scrub_email_redacted():
    text = "Contact jsmith@byu.edu for info."
    result, _n = gdt.scrub(text, [])
    assert "jsmith@byu.edu" not in result
    assert "[REDACTED]" in result


def test_build_scrub_terms_includes_email_from_body():
    terms = gdt.build_scrub_terms("prefix_123", "see user@example.com", [])
    assert any("@" in t for t in terms)


def test_build_scrub_terms_no_short_names():
    """Name fields shorter than 4 chars are not added."""
    terms = gdt.build_scrub_terms("ab_1", "body", [])
    assert "ab" not in terms

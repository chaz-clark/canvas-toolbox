"""Tests for content_representation_audit — pure HTML/text helpers."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))

from content_representation_audit import _text, _norm, extract_sources, _inventory


# ---------------------------------------------------------------------------
# _text — HTML to plain text
# ---------------------------------------------------------------------------

def test_text_strips_tags():
    result = _text("<p>Hello <b>World</b></p>")
    assert "<" not in result
    assert "Hello" in result
    assert "World" in result


def test_text_strips_script_and_style():
    result = _text("<style>.foo{color:red}</style><p>Keep this.</p>")
    assert ".foo" not in result
    assert "Keep this." in result


def test_text_unescapes_entities():
    result = _text("&lt;tag&gt; &amp; more")
    assert "<tag>" in result
    assert "&" in result


def test_text_empty():
    assert _text("") == ""
    assert _text(None) == ""


def test_text_collapses_whitespace():
    result = _text("<p>Too    many   spaces</p>")
    assert "  " not in result


# ---------------------------------------------------------------------------
# _norm — name normalization
# ---------------------------------------------------------------------------

def test_norm_strips_trailing_punctuation():
    assert _norm("Smith, ") == "Smith"
    assert _norm("Jones.") == "Jones"


def test_norm_collapses_whitespace():
    assert _norm("  John   Doe  ") == "John Doe"


def test_norm_empty():
    assert _norm("") == ""


# ---------------------------------------------------------------------------
# extract_sources — author detection
# ---------------------------------------------------------------------------

def test_extract_sources_author_year():
    text = "According to Sweller (1988), cognitive load matters."
    sources = extract_sources(text)
    assert any("Sweller" in s for s in sources)


def test_extract_sources_multiple_authors():
    text = "Walton & Cohen (2007) and Ambrose et al. (2010) inform this design."
    sources = extract_sources(text)
    assert any("Walton" in s for s in sources)
    assert any("Ambrose" in s for s in sources)


def test_extract_sources_by_name():
    text = "A framework by Grant Wiggins guides our approach."
    sources = extract_sources(text)
    assert any("Grant Wiggins" in s or "Wiggins" in s for s in sources)


def test_extract_sources_no_sources():
    text = "Please complete the assignment by Friday."
    sources = extract_sources(text)
    assert sources == set()


def test_extract_sources_excludes_noise_words():
    text = "Click the following link by default."
    sources = extract_sources(text)
    assert all("default" not in s.lower() for s in sources)


def test_extract_sources_empty():
    assert extract_sources("") == set()


# ---------------------------------------------------------------------------
# _inventory — counts per source
# ---------------------------------------------------------------------------

def test_inventory_aggregates_counts():
    items = [
        ("syllabus", "According to Mayer (2001), multimedia matters."),
        ("assignment:HW1", "Mayer (2001) informs this exercise."),
        ("page:intro", "No citations here."),
    ]
    inv = _inventory(items)
    mayer_key = next((k for k in inv if "Mayer" in k), None)
    assert mayer_key is not None
    assert inv[mayer_key]["count"] == 2
    assert len(inv[mayer_key]["items"]) == 2  # appeared in syllabus + hw1


def test_inventory_empty():
    assert _inventory([]) == {}


def test_inventory_no_sources_in_items():
    items = [("syllabus", "No citations."), ("page:intro", "Welcome!")]
    inv = _inventory(items)
    assert len(inv) == 0

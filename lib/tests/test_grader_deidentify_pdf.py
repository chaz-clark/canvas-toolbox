"""Tests for grader_deidentify_pdf — pure logic helpers (no PDF file I/O)."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))

from grader_deidentify_pdf import build_scrub_terms, scrub, page_count


# ---------------------------------------------------------------------------
# build_scrub_terms
# ---------------------------------------------------------------------------

def test_build_scrub_terms_name_from_extra():
    terms = build_scrub_terms("submission", "Some text", {}, ["Jane Smith"])
    assert any("Jane" in t or "jane" in t.lower() for t in terms)


def test_build_scrub_terms_metadata_name():
    # Metadata Author string should be added as a scrub term
    terms = build_scrub_terms("file", "body text", {"Author": "Alice Brown"}, [])
    assert any("Alice" in t or "alice" in t.lower() for t in terms)


def test_build_scrub_terms_metadata_non_name_skipped():
    # Short or non-name-like metadata values should not be added
    terms = build_scrub_terms("file", "body", {"Creator": "Microsoft Word 365"}, [])
    # "Microsoft Word 365" has a digit so it won't match the name-like regex
    assert not any("Microsoft" in t for t in terms)


def test_build_scrub_terms_email_in_body():
    terms = build_scrub_terms("file", "Contact: student@byu.edu for details.", {}, [])
    assert any("@" in t for t in terms)


def test_build_scrub_terms_stem_decomposition():
    # Canvas filename pattern: firstname_lastname -> decomposed parts
    # "janesmith" should produce "jane" and "smith" if both appear in body
    body = "My name is jane smith and I live in provo."
    terms = build_scrub_terms("janesmith_report", body, {}, [])
    # At minimum, the full stem "janesmith" should appear
    assert any("janesmith" in t.lower() for t in terms)


def test_build_scrub_terms_empty():
    terms = build_scrub_terms("file", "", {}, [])
    assert isinstance(terms, list)


# ---------------------------------------------------------------------------
# scrub
# ---------------------------------------------------------------------------

def test_scrub_basic_name():
    text = "This report was written by Jane Smith."
    result, count = scrub(text, ["Jane Smith"])
    assert "Jane Smith" not in result
    assert count > 0


def test_scrub_email():
    text = "Email me at student@example.com with questions."
    result, count = scrub(text, [])
    assert "student@example.com" not in result
    assert "[REDACTED]" in result


def test_scrub_no_match():
    text = "The quick brown fox."
    result, count = scrub(text, [])
    assert result == text
    assert count == 0


def test_scrub_multiple_terms():
    text = "John Doe submitted this. john@example.com is his email."
    result, count = scrub(text, ["John Doe"])
    assert "John Doe" not in result
    assert "john@example.com" not in result
    assert count >= 2


# ---------------------------------------------------------------------------
# page_count
# ---------------------------------------------------------------------------

def test_page_count_one():
    assert page_count(1) == "1 page"


def test_page_count_plural():
    assert page_count(5) == "5 pages"
    assert page_count(0) == "0 pages"

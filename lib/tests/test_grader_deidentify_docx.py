"""Tests for grader_deidentify_docx — pure text-processing helpers (no .docx file I/O)."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))

from grader_deidentify_docx import (
    _looks_like_name,
    extract_name,
    extract_letterhead_names,
    extract_sign_off_names,
    collect_structural_names,
    scrub,
)


# ---------------------------------------------------------------------------
# _looks_like_name
# ---------------------------------------------------------------------------

def test_looks_like_name_typical():
    assert _looks_like_name("Jane Smith") is True
    assert _looks_like_name("John A. Doe") is True


def test_looks_like_name_too_many_words():
    assert _looks_like_name("This Is Not A Name At All Here") is False


def test_looks_like_name_empty():
    assert _looks_like_name("") is False
    assert _looks_like_name("   ") is False


def test_looks_like_name_number_in_string():
    # Non-alpha characters beyond limited set → rejected
    assert _looks_like_name("Jane123") is False


# ---------------------------------------------------------------------------
# extract_name
# ---------------------------------------------------------------------------

def test_extract_name_colon():
    lines = ["Name: Jane Smith", "Some other content"]
    assert extract_name(lines) == "Jane Smith"


def test_extract_name_dash():
    lines = ["Name - John Doe", "More text"]
    assert extract_name(lines) == "John Doe"


def test_extract_name_case_insensitive():
    lines = ["NAME: Alice Brown"]
    assert extract_name(lines) == "Alice Brown"


def test_extract_name_missing():
    lines = ["Introduction", "This assignment explores..."]
    assert extract_name(lines) is None


def test_extract_name_beyond_top_20():
    # Name: header beyond line 20 → not found
    lines = [f"Line {i}" for i in range(25)]
    lines[22] = "Name: Hidden Person"
    assert extract_name(lines) is None


# ---------------------------------------------------------------------------
# extract_letterhead_names
# ---------------------------------------------------------------------------

def test_extract_letterhead_names_found():
    lines = ["To: Professor Jones", "From: Jane Smith", "Date: March 1"]
    names = extract_letterhead_names(lines)
    assert "Jane Smith" in names


def test_extract_letterhead_names_not_found():
    lines = ["Introduction", "This letter discusses..."]
    assert extract_letterhead_names(lines) == []


def test_extract_letterhead_names_beyond_top_30():
    # From: beyond line 30 → not found
    lines = [f"Para {i}" for i in range(35)]
    lines[31] = "From: Late Person"
    assert extract_letterhead_names(lines) == []


# ---------------------------------------------------------------------------
# extract_sign_off_names
# ---------------------------------------------------------------------------

def test_extract_sign_off_names_sincerely():
    lines = ["This is the conclusion.", "Sincerely,", "Jane Smith"]
    names = extract_sign_off_names(lines)
    assert "Jane Smith" in names


def test_extract_sign_off_names_regards():
    lines = ["My argument is...", "Best regards", "John Doe"]
    names = extract_sign_off_names(lines)
    assert "John Doe" in names


def test_extract_sign_off_names_no_match():
    lines = ["Just text here.", "More text.", "Even more text."]
    assert extract_sign_off_names(lines) == []


def test_extract_sign_off_names_non_name_after_signoff():
    # Next line after sign-off looks like prose, not a name
    lines = ["Conclusion.", "Sincerely,", "Thank you for reading this paper"]
    names = extract_sign_off_names(lines)
    assert names == []


# ---------------------------------------------------------------------------
# collect_structural_names — deduplication
# ---------------------------------------------------------------------------

def test_collect_structural_names_deduplicates():
    # Same name via Name: header and From: letterhead
    lines = ["Name: Jane Smith", "From: Jane Smith", "More text", "Sincerely,", "Jane Smith"]
    names = collect_structural_names(lines)
    # Should be deduplicated (case-insensitive)
    assert names.count("Jane Smith") == 1


def test_collect_structural_names_empty():
    assert collect_structural_names([]) == []


def test_collect_structural_names_header_first():
    lines = ["Name: Alice Brown", "Some text"]
    names = collect_structural_names(lines)
    assert names[0] == "Alice Brown"


# ---------------------------------------------------------------------------
# scrub
# ---------------------------------------------------------------------------

def test_scrub_name_redacted():
    text = "This paper was written by Jane Smith. Jane did a great job."
    result, count = scrub(text, ["Jane Smith"], [])
    assert "Jane Smith" not in result
    assert "[REDACTED]" in result
    assert count > 0


def test_scrub_email_redacted():
    text = "Contact me at jane@example.com for questions."
    result, count = scrub(text, [], [])
    assert "jane@example.com" not in result
    assert "[REDACTED]" in result


def test_scrub_no_match():
    text = "The sky is blue and the sun shines."
    result, count = scrub(text, [], [])
    assert result == text
    assert count == 0


def test_scrub_name_word_boundary():
    # "Sam" should not corrupt "Samsung"
    text = "I use Samsung every day. Sam is my name."
    result, count = scrub(text, ["Sam Smith"], ["Sam"])
    assert "Samsung" in result  # preserved
    assert count > 0

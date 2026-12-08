"""Tests for grader_deidentify_xlsx — pure logic helpers (no .xlsx I/O)."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))

from grader_deidentify_xlsx import _col_letter, _truncate, _summarize_column_runs


# ---------------------------------------------------------------------------
# _col_letter — 1-indexed column index → spreadsheet letter
# ---------------------------------------------------------------------------

def test_col_letter_a():
    assert _col_letter(1) == "A"


def test_col_letter_z():
    assert _col_letter(26) == "Z"


def test_col_letter_aa():
    assert _col_letter(27) == "AA"


def test_col_letter_b():
    assert _col_letter(2) == "B"


def test_col_letter_az():
    assert _col_letter(52) == "AZ"


# ---------------------------------------------------------------------------
# _truncate
# ---------------------------------------------------------------------------

def test_truncate_short_string():
    assert _truncate("hello") == "hello"


def test_truncate_none():
    assert _truncate(None) == ""


def test_truncate_number():
    assert _truncate(42) == "42"


def test_truncate_long_string():
    # Long strings should be truncated with ellipsis
    long = "x" * 1000
    result = _truncate(long)
    assert result.endswith("…")
    assert len(result) < 1000


# ---------------------------------------------------------------------------
# _summarize_column_runs
# ---------------------------------------------------------------------------

def test_summarize_column_runs_empty():
    assert _summarize_column_runs([]) == []


def test_summarize_column_runs_single():
    rows = [("B", 2, "=A2*1.1")]
    result = _summarize_column_runs(rows)
    assert len(result) == 1
    assert "B2" in result[0]
    assert "=A2*1.1" in result[0]


def test_summarize_column_runs_consecutive_same_shape():
    # Rows B2:B4 with the same formula shape should be grouped into a range
    rows = [
        ("B", 2, "=A2*1.1"),
        ("B", 3, "=A3*1.1"),
        ("B", 4, "=A4*1.1"),
    ]
    result = _summarize_column_runs(rows)
    assert len(result) == 1
    assert "B2:B4" in result[0]


def test_summarize_column_runs_different_columns():
    # Different columns → different groups
    rows = [
        ("A", 1, "=B1"),
        ("C", 1, "=D1"),
    ]
    result = _summarize_column_runs(rows)
    assert len(result) == 2


def test_summarize_column_runs_broken_sequence():
    # Non-consecutive rows in same column → split into two groups
    rows = [
        ("B", 2, "=A2*1.1"),
        ("B", 5, "=A5*1.1"),  # gap at rows 3-4
    ]
    result = _summarize_column_runs(rows)
    assert len(result) == 2

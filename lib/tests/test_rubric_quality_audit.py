"""Tier 1 unit tests — rubric_quality_audit typology classifier.
Source: lib/tools/rubric_quality_audit.py
"""
import sys
from pathlib import Path

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import rubric_quality_audit as rqa


def _c(n_ratings=4, desc="A good criterion"):
    return {"description": desc, "ratings": [{"description": f"r{i}"} for i in range(n_ratings)]}


def test_classify_typology_empty():
    assert rqa.classify_typology([]) == "unknown"


def test_classify_typology_single_point():
    rubric = [_c(1), _c(1), _c(1)]
    assert rqa.classify_typology(rubric) == "single_point"


def test_classify_typology_holistic():
    rubric = [_c(4)]  # single criterion, multi-rating
    assert rqa.classify_typology(rubric) == "holistic"


def test_classify_typology_analytic():
    rubric = [_c(4), _c(3), _c(5)]
    assert rqa.classify_typology(rubric) == "analytic"


def test_classify_typology_three_col_single_point():
    """Three columns with concern/advanced/expectation text => single_point."""
    rubric = [
        {"description": "crit1", "ratings": [
            {"description": "Advanced performance exceeds expectations"},
            {"description": "Meets expectations"},
            {"description": "Concerns about quality"},
        ]},
        {"description": "crit2", "ratings": [
            {"description": "Advanced"},
            {"description": "Expectations met"},
            {"description": "Concerns noted"},
        ]},
    ]
    assert rqa.classify_typology(rubric) == "single_point"

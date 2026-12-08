"""Tier 1 unit tests — rubric_coverage_audit pure classifier.
Source: lib/tools/rubric_coverage_audit.py
"""
import sys
from pathlib import Path

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import rubric_coverage_audit as rca


def _a(pts=10, types=("online_upload",), rubric=None, use_for_grading=None):
    base = {
        "points_possible": pts,
        "submission_types": list(types),
        "rubric": rubric or [],
    }
    if use_for_grading is not None:
        base["use_rubric_for_grading"] = use_for_grading
    return base


def test_classify_has_rubric():
    assert rca.classify(_a(rubric=[{"id": "c1", "ratings": [{}]}])) == rca.HAS_RUBRIC


def test_classify_decorative_rubric():
    a = _a(rubric=[{"id": "c1"}], use_for_grading=False)
    assert rca.classify(a) == rca.DECORATIVE_RUBRIC


def test_classify_missing_rubric():
    a = _a(pts=20, types=["online_upload"])
    assert rca.classify(a) == rca.MISSING_RUBRIC


def test_classify_lti_external():
    a = _a(types=["external_tool"])
    assert rca.classify(a) == rca.LTI_EXTERNAL_TOOL


def test_classify_non_submittable():
    a = _a(types=["none"])
    assert rca.classify(a) == rca.NON_SUBMITTABLE


def test_classify_non_gradable_zero_points():
    a = _a(pts=0, types=["online_upload"])
    assert rca.classify(a) == rca.NON_GRADABLE


def test_classify_points_none_submittable_is_missing():
    """Points=None but submittable => real gap."""
    a = _a(pts=None, types=["online_upload"])
    assert rca.classify(a) == rca.MISSING_RUBRIC

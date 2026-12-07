"""Tier 1 unit tests — syllabus_outcomes. Source: lib/tools/syllabus_outcomes.py"""
import sys
from pathlib import Path

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import syllabus_outcomes as so

HTML = """<h2>Course Learning Outcomes</h2>
<ul><li>Analyze financial statements for decisions</li><li>short</li>
<li>Design a data model for a small business</li></ul><h2>Grading</h2><ul><li>Homework is worth 40 percent</li></ul>"""


def test_detect_heading():
    r = so.detect_outcomes_section(HTML)
    assert r["kind"] == "heading" and "Learning Outcomes" in r["anchor_text"]


def test_extract_stops_at_next_heading_and_drops_short_items():
    out = so.extract_outcomes(HTML)
    assert out == ["Analyze financial statements for decisions",
                   "Design a data model for a small business"]


def test_empty_and_none_inputs():
    for v in ("", "   ", None):
        assert so.detect_outcomes_section(v) is None
        assert so.extract_outcomes(v) == []


def test_no_section():
    assert so.detect_outcomes_section("<p>Welcome to class</p>") is None
    assert so.extract_outcomes("<p>Welcome to class</p>") == []


def test_stem_fallback_not_returned_as_outcome():
    html = "<p>Students will be able to:</p><ul><li>Explain how markets clear efficiently</li></ul>"
    assert so.detect_outcomes_section(html)["kind"] == "stem"
    assert so.extract_outcomes(html) == ["Explain how markets clear efficiently"]

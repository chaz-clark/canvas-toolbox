"""Tests for syllabus_outcomes — DOM-aware HTML parser for learning outcomes."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))

from syllabus_outcomes import detect_outcomes_section, extract_outcomes


# ---------------------------------------------------------------------------
# detect_outcomes_section
# ---------------------------------------------------------------------------

def test_detect_heading_h2():
    html = "<h2>Learning Outcomes</h2><ul><li>Apply design principles.</li></ul>"
    result = detect_outcomes_section(html)
    assert result is not None
    assert result["kind"] == "heading"
    assert "Learning Outcomes" in result["anchor_text"]


def test_detect_heading_h3_course_objectives():
    html = "<h3>Course Objectives</h3><ul><li>Analyze data.</li></ul>"
    result = detect_outcomes_section(html)
    assert result is not None
    assert result["kind"] == "heading"


def test_detect_stem():
    html = "<p>By the end of this course you will be able to:</p><ul><li>Design a system.</li></ul>"
    result = detect_outcomes_section(html)
    assert result is not None


def test_detect_no_outcomes():
    html = "<p>Welcome to the course. Please read the syllabus carefully.</p>"
    result = detect_outcomes_section(html)
    assert result is None


def test_detect_empty():
    assert detect_outcomes_section("") is None
    assert detect_outcomes_section(None) is None


# ---------------------------------------------------------------------------
# extract_outcomes — heading anchor with <li> items
# ---------------------------------------------------------------------------

def test_extract_outcomes_basic_list():
    html = """
    <h2>Learning Outcomes</h2>
    <ul>
      <li>Apply the design process to real problems.</li>
      <li>Evaluate trade-offs between competing solutions.</li>
      <li>Create a working prototype.</li>
    </ul>
    """
    outcomes = extract_outcomes(html)
    assert len(outcomes) == 3
    assert any("Apply" in o for o in outcomes)
    assert any("Evaluate" in o for o in outcomes)
    assert any("Create" in o for o in outcomes)


def test_extract_outcomes_heading_not_included():
    # The heading/stem itself should NOT appear in the outcomes list
    html = """
    <h2>Student Learning Outcomes</h2>
    <ul><li>Analyze the case studies provided.</li></ul>
    """
    outcomes = extract_outcomes(html)
    assert not any("Student Learning Outcomes" in o for o in outcomes)


def test_extract_outcomes_stops_at_next_heading():
    html = """
    <h2>Course Objectives</h2>
    <ul><li>Apply concepts from the readings.</li></ul>
    <h2>Schedule</h2>
    <ul><li>Week 1: Introduction</li></ul>
    """
    outcomes = extract_outcomes(html)
    # Should not include "Week 1: Introduction" from the Schedule section
    assert all("Week 1" not in o for o in outcomes)


def test_extract_outcomes_stem_anchor():
    html = """
    <p>Upon completion you will be able to:</p>
    <ul>
      <li>Design a database schema.</li>
      <li>Implement SQL queries.</li>
    </ul>
    """
    outcomes = extract_outcomes(html)
    assert len(outcomes) >= 2


def test_extract_outcomes_empty():
    assert extract_outcomes("") == []
    assert extract_outcomes(None) == []


def test_extract_outcomes_no_section():
    html = "<p>Welcome to the course! No outcomes listed here.</p>"
    assert extract_outcomes(html) == []


def test_extract_outcomes_deduplicates():
    html = """
    <h2>Learning Outcomes</h2>
    <ul>
      <li>Apply the process.</li>
      <li>Apply the process.</li>
    </ul>
    """
    outcomes = extract_outcomes(html)
    assert len(outcomes) == 1


def test_extract_outcomes_fallback_verb_first_lines():
    # No <li> items — falls back to verb-first paragraph lines
    html = """
    <h2>Course Objectives</h2>
    <p>Analyze the data provided in class exercises.</p>
    <p>Design a solution using the frameworks discussed.</p>
    """
    outcomes = extract_outcomes(html)
    assert len(outcomes) >= 1
    assert any("Analyze" in o or "Design" in o for o in outcomes)

"""Tests for learning_model_audit — pure logic helpers."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))

from learning_model_audit import (
    detect_phase_in_text,
    aggregate,
    overall_verdict,
    _strip_html_to_text,
)

# ---------------------------------------------------------------------------
# _strip_html_to_text
# ---------------------------------------------------------------------------

def test_strip_html_to_text_basic():
    result = _strip_html_to_text("<p>Hello <b>World</b></p>")
    assert "hello" in result
    assert "world" in result
    assert "<" not in result


def test_strip_html_to_text_empty():
    assert _strip_html_to_text("") == ""
    assert _strip_html_to_text(None) == ""


# ---------------------------------------------------------------------------
# detect_phase_in_text
# ---------------------------------------------------------------------------

def _phase(name, keywords):
    return {"name": name, "keywords": keywords}


def test_detect_phase_found():
    phase = _phase("Engage", ["question", "hook", "preview"])
    result = detect_phase_in_text("This hook engages students and asks a question.", phase)
    assert result["found"] is True
    assert len(result["matched_keywords"]) > 0


def test_detect_phase_not_found():
    phase = _phase("Engage", ["hook", "preview", "question"])
    result = detect_phase_in_text("Read chapters 1–3 and take notes.", phase)
    assert result["found"] is False
    assert result["matched_keywords"] == []


def test_detect_phase_case_insensitive():
    phase = _phase("Reflect", ["REFLECT", "journal"])
    result = detect_phase_in_text("reflect on your learning this week.", phase)
    assert result["found"] is True


def test_detect_phase_matched_keywords_capped_at_5():
    phase = _phase("Multi", [f"kw{i}" for i in range(10)])
    text = " ".join(f"kw{i}" for i in range(10))
    result = detect_phase_in_text(text, phase)
    assert result["found"] is True
    assert len(result["matched_keywords"]) <= 5


# ---------------------------------------------------------------------------
# aggregate
# ---------------------------------------------------------------------------

def _module(status, phases_present, phase_names):
    phase_results = [{"phase": n, "found": i < phases_present} for i, n in enumerate(phase_names)]
    return {
        "status": status,
        "phases_present": phases_present,
        "phases_total": len(phase_names),
        "phase_results": phase_results,
    }


def test_aggregate_all_complete():
    phases = [{"name": "Engage"}, {"name": "Explore"}]
    modules = [
        _module("complete", 2, ["Engage", "Explore"]),
        _module("complete", 2, ["Engage", "Explore"]),
    ]
    agg = aggregate(modules, phases)
    assert agg["total_modules"] == 2
    assert agg["by_status"]["complete"] == 2
    assert agg["by_status"]["partial"] == 0
    assert agg["by_phase_coverage"]["Engage"] == 2


def test_aggregate_mixed():
    phases = [{"name": "Engage"}, {"name": "Explore"}]
    modules = [
        _module("complete", 2, ["Engage", "Explore"]),
        _module("partial", 1, ["Engage", "Explore"]),
        _module("missing", 0, ["Engage", "Explore"]),
    ]
    agg = aggregate(modules, phases)
    assert agg["by_status"]["complete"] == 1
    assert agg["by_status"]["partial"] == 1
    assert agg["by_status"]["missing"] == 1


def test_aggregate_empty():
    phases = [{"name": "Engage"}]
    agg = aggregate([], phases)
    assert agg["total_modules"] == 0
    assert agg["by_status"]["complete"] == 0


# ---------------------------------------------------------------------------
# overall_verdict
# ---------------------------------------------------------------------------

def test_overall_verdict_complete():
    agg = {"total_modules": 3, "by_status": {"complete": 3, "partial": 0, "missing": 0}}
    assert overall_verdict(agg) == "complete"


def test_overall_verdict_partial():
    agg = {"total_modules": 3, "by_status": {"complete": 2, "partial": 1, "missing": 0}}
    assert overall_verdict(agg) == "partial"


def test_overall_verdict_unverified():
    agg = {"total_modules": 3, "by_status": {"complete": 0, "partial": 0, "missing": 3}}
    assert overall_verdict(agg) == "unverified"


def test_overall_verdict_some_partial():
    agg = {"total_modules": 2, "by_status": {"complete": 1, "partial": 0, "missing": 1}}
    assert overall_verdict(agg) == "partial"

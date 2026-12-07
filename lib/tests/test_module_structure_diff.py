"""Tier 1 unit tests — module_structure_diff pure helpers. Source: lib/tools/module_structure_diff.py"""
import sys
from pathlib import Path

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import module_structure_diff as m


def test_slug():
    assert m._slug("Week 1: Intro & Setup!") == "week-1-intro-setup"
    assert m._slug(None) == ""
    assert len(m._slug("a" * 200)) == 80


def test_requirement_mode():
    assert m._requirement_mode({"requirement_count": 1}) == "one"
    assert m._requirement_mode({"requirement_count": None}) == "all"
    assert m._requirement_mode({}) == "all"


def test_item_req():
    assert m._item_req({}) == "—"
    assert m._item_req({"completion_requirement": {"type": "min_score", "min_score": 8}}) == "min_score>=8"
    assert m._item_req({"completion_requirement": {"type": "must_view"}}) == "must_view"
    assert m._item_req({"completion_requirement": {"x": 1}}) == "?"

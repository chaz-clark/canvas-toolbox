"""Tests for grader_list_assignments — pure render functions (no Canvas API)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))

from grader_list_assignments import render_text, render_json


def _a(id_, name, published=True, due_at=None, pts=10, types=None,
       submitted=None, total=None):
    r = {
        "id": id_, "name": name, "published": published,
        "due_at": due_at, "points_possible": pts,
        "submission_types": types or ["online_upload"],
        "assignment_group_id": 1,
    }
    if submitted is not None:
        r["_submitted"] = submitted
    if total is not None:
        r["_total"] = total
    return r


# ---------------------------------------------------------------------------
# render_text
# ---------------------------------------------------------------------------

def test_render_text_basic():
    rows = [_a(1, "Quiz 1"), _a(2, "Essay")]
    result = render_text(rows, include_counts=False)
    assert "Quiz 1" in result
    assert "Essay" in result
    assert "[draft]" not in result


def test_render_text_draft_marked():
    rows = [_a(99, "Draft Assignment", published=False)]
    result = render_text(rows, include_counts=False)
    assert "[draft]" in result


def test_render_text_with_counts():
    rows = [_a(1, "HW 1", submitted=18, total=25)]
    result = render_text(rows, include_counts=True)
    assert "18/25" in result


def test_render_text_counts_no_total():
    rows = [_a(1, "HW 1")]  # no _total/_submitted
    result = render_text(rows, include_counts=True)
    assert "—" in result


def test_render_text_empty():
    assert render_text([], include_counts=False) == "(no assignments)"


# ---------------------------------------------------------------------------
# render_json
# ---------------------------------------------------------------------------

def test_render_json_basic():
    rows = [_a(1, "Quiz 1")]
    result = render_json(rows, include_counts=False)
    data = json.loads(result)
    assert len(data) == 1
    assert data[0]["id"] == 1
    assert data[0]["name"] == "Quiz 1"


def test_render_json_no_counts_by_default():
    rows = [_a(1, "HW", submitted=10, total=20)]
    result = render_json(rows, include_counts=False)
    data = json.loads(result)
    assert "submitted" not in data[0]
    assert "total" not in data[0]


def test_render_json_with_counts():
    rows = [_a(1, "HW", submitted=10, total=20)]
    result = render_json(rows, include_counts=True)
    data = json.loads(result)
    assert data[0]["submitted"] == 10
    assert data[0]["total"] == 20


def test_render_json_empty():
    result = render_json([], include_counts=False)
    data = json.loads(result)
    assert data == []


def test_render_json_draft_preserved():
    rows = [_a(5, "Draft", published=False)]
    result = render_json(rows, include_counts=False)
    data = json.loads(result)
    assert data[0]["published"] is False

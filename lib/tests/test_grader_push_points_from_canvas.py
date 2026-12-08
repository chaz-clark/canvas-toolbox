"""Tests — points come from the assignment and its rubric in Canvas (maintainer rule).

Whenever grading sends a score, the maximum is the Canvas assignment's points,
each criterion's points are the Canvas rubric's when one is attached, and a grade
that doesn't fit is refused, never taken from config, a template or the AI.
grader_correct and grader_standing already bounded points grades; grader_push did
not. A local RUBRIC.md whose criterion points differ from Canvas is refused too.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))
import grader_push as gp  # noqa: E402


@pytest.mark.parametrize("grade,gtype,pp,bad", [
    ("8", "points", 10, False), ("10", "points", 10, False), ("0", "points", 10, False),
    ("10.5", "points", 10, True), ("-1", "points", 10, True),
    ("95%", "points", 10, False), ("101%", "points", 10, True),
    ("85", "percent", 10, False), ("120", "percent", 10, True),
    ("12", "letter_grade", 10, True), ("B+", "letter_grade", 10, False),
    ("complete", "pass_fail", 10, False), ("7", "points", None, True),
])
def test_a_grade_must_fit_the_assignments_points(grade, gtype, pp, bad):
    assert bool(gp.points_problem(grade, gtype, pp)) is bad


def test_a_rubric_total_that_differs_from_the_assignment_is_a_problem():
    meta = {"use_rubric_for_grading": True, "points_possible": 10, "rubric_points": 12}
    assert "totals 12" in gp.rubric_disagreement(meta)
    assert gp.rubric_disagreement({**meta, "rubric_points": 10}) is None
    assert gp.rubric_disagreement({**meta, "use_rubric_for_grading": False}) is None


CANVAS = [{"description": "Code runs", "points": 6.0}, {"description": "Write-up", "points": 4.0}]


def _rubric(tmp_path, rows, header="| # | Criterion | Points | Checkability | Evidence hint |"):
    p = tmp_path / "RUBRIC.md"
    p.write_text("# Rubric\n\n" + header + "\n|---|---|---|---|---|\n" + "\n".join(rows) + "\n")
    return p


def test_rubric_md_points_that_match_canvas_pass(tmp_path):
    p = _rubric(tmp_path, ["| 1 | Code runs | 6 | judgment | — |", "| 2 | Write-up | 4 | judgment | — |"])
    assert gp.rubric_md_mismatches(p, CANVAS) == []


def test_rubric_md_points_that_differ_are_named(tmp_path):
    p = _rubric(tmp_path, ["| 1 | Code runs | 5 | judgment | — |", "| 2 | Spelling | 4 | judgment | — |"])
    out = gp.rubric_md_mismatches(p, CANVAS)
    assert any("'Code runs' is 5 in RUBRIC.md but 6 in Canvas" in m for m in out)
    assert any("'Spelling' isn't a criterion" in m for m in out)


def test_a_rubric_md_without_points_takes_them_from_canvas(tmp_path):
    p = tmp_path / "RUBRIC.md"
    p.write_text("| Criterion | Checkability |\n|---|---|\n| Code runs | judgment |\n")
    assert gp.rubric_md_mismatches(p, CANVAS) == []
    assert gp.rubric_md_mismatches(tmp_path / "missing.md", CANVAS) == []


def test_the_assignment_read_carries_points_and_rubric(monkeypatch):
    body = {"grading_type": "points", "points_possible": 10, "use_rubric_for_grading": True,
            "rubric_settings": {"points_possible": 10}, "rubric": CANVAS}

    class _R:
        status_code = 200
        def raise_for_status(self): pass
        def json(self): return body
    monkeypatch.setattr(gp.requests, "get", lambda *a, **k: _R())
    meta = gp.fetch_assignment_lock_state("https://canvas.invalid", "1", {}, "77")
    assert meta["points_possible"] == 10 and meta["rubric_points"] == 10
    assert meta["use_rubric_for_grading"] and meta["rubric"][0]["points"] == 6.0


def test_a_rubric_md_from_grader_rubric_fetch_matches_its_own_canvas_rubric(tmp_path):
    import grader_rubric_fetch as grf
    canvas = [
        {"id": "a", "description": "Code\nruns  well", "long_description": "", "points": 6.0, "ratings": []},
        {"id": "b", "description": "Write-up | report", "long_description": "", "points": 4.0, "ratings": []},
        {"id": "c", "description": "", "long_description": "", "points": 0.0, "ratings": []},
    ]
    md = tmp_path / "RUBRIC.md"
    md.write_text(grf.rubric_markdown({"id": 77, "name": "Fake", "rubric": canvas}, "2026-11-29"))
    assert gp.rubric_md_mismatches(md, [{"description": c["description"], "points": c["points"]}
                                        for c in canvas]) == []


def test_total_rows_and_pts_units_are_read(tmp_path):
    p = _rubric(tmp_path, ["| 1 | Code runs | 6 pts | judgment | — |", "| 2 | Write-up | 4 | judgment | — |",
                           "| | **Total** | 10 | | |"])
    assert gp.rubric_md_mismatches(p, CANVAS) == []


def test_a_rubric_md_for_a_different_rubric_is_not_compared(tmp_path):
    # Two outputs of one task: this RUBRIC.md belongs to the other assignment.
    p = _rubric(tmp_path, ["| 1 | Reflection | 3 | judgment | — |"])
    assert gp.rubric_md_mismatches(p, CANVAS) == []


@pytest.mark.parametrize("grade", ["1e5", "inf", "nan", "500 %"])
def test_odd_numbers_are_refused(grade):
    assert gp.points_problem(grade, "points", 10)


def test_gpa_scale_numbers_are_bounded_like_points():
    assert gp.points_problem("12", "gpa_scale", 10) and not gp.points_problem("A", "gpa_scale", 10)


def test_a_rubric_without_settings_is_totalled_from_its_criteria(monkeypatch):
    body = {"grading_type": "points", "points_possible": 10, "use_rubric_for_grading": True,
            "rubric": CANVAS}

    class _R:
        status_code = 200
        def raise_for_status(self): pass
        def json(self): return body
    monkeypatch.setattr(gp.requests, "get", lambda *a, **k: _R())
    meta = gp.fetch_assignment_lock_state("https://canvas.invalid", "1", {}, "77")
    assert meta["rubric_points"] == 10.0 and gp.rubric_disagreement(meta) is None

"""Tests — grader_rubric_fetch writes an assignment's Canvas rubric to RUBRIC.md (#534).

grader_setup_knowledge's Path A ("the rubric is in Canvas") named a
`--rubric-from-canvas` flag that no tool had, so the instructor copied the rubric
by hand. This tool reads it from Canvas and writes RUBRIC.md in the shape
grader_rubric.py validates, with each criterion's Checkability left for the
instructor to tag (Step 2.5): the tool can't know it, and guessing would route
criteria wrongly.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))
import grader_rubric  # noqa: E402
import grader_rubric_fetch as grf  # noqa: E402

ASSIGNMENT = {
    "id": 77, "name": "Fake Task 1", "points_possible": 10,
    "rubric_settings": {"title": "Fake rubric", "points_possible": 10},
    "rubric": [
        {"id": "c1", "description": "Data cleaning", "long_description": "Cleans the | data\nfully",
         "points": 6.0, "criterion_use_range": False, "ratings": [
             {"description": "Full marks", "long_description": "All steps shown", "points": 6.0},
             {"description": "No marks", "long_description": "", "points": 0.0}]},
        {"id": "c2", "description": "Chart", "long_description": "", "points": 4.0,
         "criterion_use_range": True, "ratings": [
             {"description": "Clear", "long_description": "Labeled axes", "points": 4.0},
             {"description": "Unclear", "long_description": "", "points": 1.5}]},
    ],
}


def test_the_rubric_needs_its_checkability_tagged_before_it_can_be_frozen():
    md = grf.rubric_markdown(ASSIGNMENT, "2026-11-29")
    rows, issues = grader_rubric.parse_checkability(md)
    assert rows == [] and len(issues) == 2
    assert all("unknown checkability '?'" in i for i in issues)


def test_once_tagged_every_canvas_criterion_is_a_row():
    md = grf.rubric_markdown(ASSIGNMENT, "2026-11-29").replace("| ? |", "| judgment |")
    rows, issues = grader_rubric.parse_checkability(md)
    assert issues == [] and [r["criterion"] for r in rows] == ["Data cleaning", "Chart"]


def test_ratings_points_and_descriptions_are_kept():
    md = grf.rubric_markdown(ASSIGNMENT, "2026-11-29")
    assert "| Full marks | 6 | All steps shown |" in md
    assert "| Unclear | 1.5 | — |" in md
    assert "Fake Task 1" in md and "Canvas assignment 77" in md and "2026-11-29" in md
    assert "range" in md.split("## 2. Chart")[1]          # a range criterion says so


def test_a_pipe_or_line_break_in_canvas_text_cant_break_the_table():
    md = grf.rubric_markdown(ASSIGNMENT, "2026-11-29")
    assert "Cleans the \\| data fully" in md


# --- the run ----------------------------------------------------------------

@pytest.fixture
def run(monkeypatch, tmp_path):
    task = tmp_path / "grading" / "fake_task"
    task.mkdir(parents=True)
    monkeypatch.setenv("CANVAS_API_TOKEN", "fake")
    monkeypatch.setenv("CANVAS_BASE_URL", "https://canvas.invalid")
    monkeypatch.setenv("CANVAS_COURSE_ID", "1")
    monkeypatch.setattr(grf, "resolve_challenge_dir", lambda p, **k: Path(p))
    state = {"assignment": ASSIGNMENT}
    monkeypatch.setattr(grf, "fetch_assignment", lambda *a: state["assignment"])

    def go(*extra):
        monkeypatch.setattr(sys, "argv", ["grader_rubric_fetch.py", "--assignment-id", "77",
                                          "--challenge-dir", str(task), *extra])
        return grf.main()
    state.update(go=go, task=task)
    return state


def test_a_dry_run_writes_nothing(run, capsys):
    assert run["go"]() == 0
    assert not (run["task"] / "RUBRIC.md").exists()
    assert "2 criteria" in capsys.readouterr().out


def test_apply_writes_rubric_md(run):
    assert run["go"]("--apply") == 0
    text = (run["task"] / "RUBRIC.md").read_text()
    assert "Data cleaning" in text and "| ? |" in text


def test_an_existing_rubric_md_is_left_alone(run, capsys):
    (run["task"] / "RUBRIC.md").write_text("mine\n")
    assert run["go"]("--apply") == 1
    assert (run["task"] / "RUBRIC.md").read_text() == "mine\n"
    assert "left alone" in capsys.readouterr().out


def test_an_assignment_without_a_rubric_writes_nothing(run, capsys):
    run["assignment"] = {"id": 77, "name": "No rubric"}
    assert run["go"]("--apply") == 1
    assert not (run["task"] / "RUBRIC.md").exists()
    assert "no rubric" in capsys.readouterr().out.lower()

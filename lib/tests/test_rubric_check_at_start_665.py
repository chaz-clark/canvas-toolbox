"""Tests — grading checks RUBRIC.md against the Canvas rubric before the graders run (#665).

On an assignment that grades from its Canvas rubric, each criterion gets a rating
(#583), so RUBRIC.md needs every Canvas criterion, with its ratings, and nothing
Canvas doesn't have. The check runs when submissions are downloaded and again
before grades go into Canvas. Other assignments are unchanged. Names are fake.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))
import _rubric_match as rm  # noqa: E402
import grader_fetch as gf  # noqa: E402
import grader_push as gp  # noqa: E402
from grader_rubric_fetch import rubric_markdown  # noqa: E402

CANVAS = [
    {"id": "c1", "description": "Clarity", "points": 4, "ratings": [
        {"id": "r1", "description": "Clear", "points": 4, "long_description": "easy to follow"},
        {"id": "r2", "description": "Unclear", "points": 0, "long_description": ""}]},
    {"id": "c2", "description": "Evidence | sources", "points": 6, "ratings": [
        {"id": "r3", "description": "Strong", "points": 6, "long_description": ""},
        {"id": "r4", "description": "Thin", "points": 2, "long_description": ""}]},
]
ASSIGNMENT = {"id": 77, "name": "Fake Essay (fake)", "points_possible": 10,
              "use_rubric_for_grading": True, "rubric": CANVAS,
              "rubric_settings": {"title": "Fake rubric", "points_possible": 10}}


def _fetched(tmp_path, criteria=CANVAS) -> Path:
    p = tmp_path / "RUBRIC.md"
    p.write_text(rubric_markdown(dict(ASSIGNMENT, rubric=criteria), "2026-12-03"),
                 encoding="utf-8")
    return p


def test_a_rubric_brought_in_from_canvas_matches(tmp_path):
    assert rm.rubric_grading_gaps(_fetched(tmp_path), CANVAS) == []


def test_a_canvas_criterion_missing_from_rubric_md_is_named(tmp_path):
    p = _fetched(tmp_path, CANVAS[:1])
    assert rm.rubric_grading_gaps(p, CANVAS) == [
        "'Evidence | sources' is in the Canvas rubric but not in RUBRIC.md"]


def test_another_outputs_rubric_is_not_compared(tmp_path):
    # A multi-output task: RUBRIC.md is the main output's; the completion assignment
    # grades from its own one-criterion rubric. Same rule as the points check.
    completion = [{"description": "Submitted", "points": 1,
                   "ratings": [{"description": "Yes", "points": 1}]}]
    assert rm.rubric_grading_gaps(_fetched(tmp_path), completion) == []


def test_a_canvas_criterion_named_total_is_left_out(tmp_path):
    with_total = CANVAS + [{"description": "Total", "points": 0, "ratings": []}]
    assert rm.rubric_grading_gaps(_fetched(tmp_path), with_total) == []


def test_a_criterion_canvas_does_not_have_is_named_even_without_points(tmp_path):
    p = tmp_path / "RUBRIC.md"
    p.write_text("| Criterion | Checkability |\n|---|---|\n| Clarity | judgment |\n"
                 "| Evidence \\| sources | coverage |\n| Style | judgment |\n\n"
                 "## Clarity\n\n| Rating | Points |\n|---|---|\n| Clear | 4 |\n\n"
                 "### Evidence | sources (6 points)\n\n| Rating | Points |\n|---|---|\n| Strong | 6 |\n",
                 encoding="utf-8")
    assert rm.rubric_grading_gaps(p, CANVAS) == [
        "'Style' is in RUBRIC.md but isn't a criterion of the Canvas rubric"]


def test_a_criterion_without_ratings_is_named(tmp_path):
    p = tmp_path / "RUBRIC.md"
    p.write_text("| # | Criterion | Points |\n|---|---|---|\n| 1 | Clarity | 4 |\n"
                 "| 2 | Evidence \\| sources | 6 |\n\n"
                 "## 1. Clarity (4 points)\n\n| Rating | Points |\n|---|---|\n\n"
                 "## 2. Evidence \\| sources (6 points)\n\n| Rating | Points |\n|---|---|\n| Strong | 6 |\n",
                 encoding="utf-8")
    assert rm.rubric_grading_gaps(p, CANVAS) == ["'Clarity' has no ratings in RUBRIC.md"]


def test_a_rubric_md_with_no_criteria_table_is_named(tmp_path):
    p = tmp_path / "RUBRIC.md"
    p.write_text("# Rubric\n\nMeets / Developing / Does Not Yet Meet\n", encoding="utf-8")
    assert rm.rubric_grading_gaps(p, CANVAS) == [
        "RUBRIC.md has no criteria table (a table with a Criterion column)"]


def test_nothing_to_check_without_a_file_or_a_canvas_rubric(tmp_path):
    assert rm.rubric_grading_gaps(tmp_path / "missing.md", CANVAS) == []
    assert rm.rubric_grading_gaps(_fetched(tmp_path), []) == []


def test_the_points_check_is_unchanged_and_still_reachable_from_grader_push():
    assert gp.rubric_md_mismatches is rm.rubric_md_mismatches


# ── when submissions are downloaded ──────────────────────────────────────────

@pytest.fixture
def fetch(monkeypatch, tmp_path):
    cd = tmp_path / "grading" / "fake_task"
    monkeypatch.setattr(gf, "_env_canvas", lambda *a: ("fake", "1", "https://canvas.invalid"))
    monkeypatch.setattr(gf, "resolve_challenge_dir", lambda p, **k: cd)
    monkeypatch.setattr(gf, "fetch_roster", lambda *a, **k: [])
    monkeypatch.setattr(gf, "ensure_deid_master", lambda *a, **k: "present")
    later = []

    def spec_reached(*a, **k):
        later.append(1)
        raise SystemExit(99)                 # past the check: stop here
    monkeypatch.setattr(gf, "write_assignment_spec_md", spec_reached)

    def go(meta):
        monkeypatch.setattr(gf, "fetch_assignment_metadata", lambda *a, **k: meta)
        monkeypatch.setattr(sys, "argv", ["grader_fetch.py", "--challenge-dir", str(cd),
                                          "--assignment-id", "77"])
        try:
            return gf.main()
        except SystemExit as e:
            return e.code
    return go, cd, later


def test_a_mismatched_rubric_stops_before_anything_is_downloaded(fetch, capsys):
    go, cd, later = fetch
    cd.mkdir(parents=True)
    _fetched(cd, CANVAS[:1])
    assert go(ASSIGNMENT) == 2
    assert later == [] and list((cd / "submissions_raw").iterdir()) == []
    err = capsys.readouterr().err
    assert "grades from its rubric in Canvas" in err and "Nothing was downloaded" in err
    assert "'Evidence | sources' is in the Canvas rubric but not in RUBRIC.md" in err


def test_a_matching_rubric_goes_on(fetch):
    go, cd, later = fetch
    cd.mkdir(parents=True)
    _fetched(cd)
    assert go(ASSIGNMENT) == 99 and later == [1]


def test_no_rubric_md_yet_is_a_note_not_a_stop(fetch, capsys):
    go, cd, later = fetch
    assert go(ASSIGNMENT) == 99 and later == [1]
    assert "there's no RUBRIC.md yet" in capsys.readouterr().out


def test_an_assignment_not_graded_from_its_rubric_is_unchanged(fetch, capsys):
    go, cd, later = fetch
    cd.mkdir(parents=True)
    _fetched(cd, CANVAS[:1])
    assert go(dict(ASSIGNMENT, use_rubric_for_grading=False)) == 99 and later == [1]
    assert "RUBRIC.md" not in capsys.readouterr().err


# ── again before sending ─────────────────────────────────────────────────────

def test_the_check_runs_again_before_sending(tmp_path):
    _fetched(tmp_path, CANVAS[:1])
    lock = {"use_rubric_for_grading": True,
            "rubric": [{"description": c["description"], "points": c["points"]} for c in CANVAS]}
    assert gp.rubric_gaps_before_sending(tmp_path, lock) == [
        "'Evidence | sources' is in the Canvas rubric but not in RUBRIC.md"]
    assert gp.rubric_gaps_before_sending(tmp_path, dict(lock, use_rubric_for_grading=False)) == []


def test_a_ratings_table_with_only_stray_lines_or_no_points_has_no_ratings(tmp_path):
    p = tmp_path / "RUBRIC.md"
    p.write_text("| # | Criterion | Points |\n|---|---|---|\n| 1 | Clarity | 4 |\n"
                 "| 2 | Evidence \\| sources | 6 |\n\n"
                 "## 1. Clarity (4 points)\n\n| Rating | Points | What it looks like |\n"
                 "|---|---|---|\n — |\n| Clear | ? | — |\n\n"
                 "## 2. Evidence \\| sources (6 points)\n\n| Rating | What it looks like |\n"
                 "|---|---|\n| Strong | lots |\n", encoding="utf-8")
    assert rm.rubric_grading_gaps(p, CANVAS) == [
        "'Clarity' has no ratings in RUBRIC.md",
        "'Evidence | sources' has no ratings in RUBRIC.md"]


# ── a standalone check that changes nothing (grader_rubric_fetch --check) ─────

def test_check_says_whether_rubric_md_matches(tmp_path, capsys):
    import grader_rubric_fetch as grf
    md = tmp_path / "RUBRIC.md"
    assert grf.check(ASSIGNMENT, md, 77) == 1                         # none yet
    _fetched(tmp_path)
    assert grf.check(ASSIGNMENT, md, 77) == 0
    _fetched(tmp_path, CANVAS[:1])
    assert grf.check(ASSIGNMENT, md, 77) == 2
    assert "'Evidence | sources' is in the Canvas rubric" in capsys.readouterr().out
    assert grf.check(dict(ASSIGNMENT, use_rubric_for_grading=False), md, 77) == 0

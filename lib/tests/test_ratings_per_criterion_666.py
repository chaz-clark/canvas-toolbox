"""Tests — grading passes pick a rating per criterion on rubric-graded assignments (#666).

Part of #583. Each pass writes feedback/_pass<N>/_marks.csv (key,criterion,rating,
points); consensus combines them per criterion into feedback/_marks.csv (the rating
most passes chose, else the middle one by points; flagged when more than one rating
apart), each total becomes the sum of the marks, and the review file shows one
line per criterion. Before sending, each grade must be the marks' sum. Keys and
names here are fake.
"""
import csv
import json
import os
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))
import _rubric_marks as rmarks  # noqa: E402
import grader_consensus as gc  # noqa: E402
import grader_push as gp  # noqa: E402
from _rubric_match import rubric_ratings  # noqa: E402
from grader_rubric_fetch import rubric_markdown  # noqa: E402

CANVAS = [
    {"id": "c1", "description": "Clarity", "points": 4, "ratings": [
        {"description": "Clear", "points": 4}, {"description": "Unclear", "points": 0}]},
    {"id": "c2", "description": "Evidence", "points": 6, "ratings": [
        {"description": "Strong", "points": 6}, {"description": "Thin", "points": 2},
        {"description": "None", "points": 0}]},
]
ASSIGNMENT = {"id": 77, "name": "Fake Essay (fake)", "points_possible": 10,
              "use_rubric_for_grading": True, "rubric": CANVAS,
              "rubric_settings": {"title": "Fake rubric", "points_possible": 10}}


def _rubric(folder: Path, criteria=CANVAS) -> dict:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "RUBRIC.md").write_text(
        rubric_markdown(dict(ASSIGNMENT, rubric=criteria), "2026-12-03"), encoding="utf-8")
    return rubric_ratings(folder / "RUBRIC.md")


def _marks_file(path: Path, rows) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(rmarks.PASS_COLUMNS)
        w.writerows(rows)
    return path


# ── reading one pass's marks ─────────────────────────────────────────────────

def test_good_marks_are_read(tmp_path):
    rubric = _rubric(tmp_path)
    p = _marks_file(tmp_path / "m.csv", [("FK-1", "Clarity", "clear", "4"),
                                         ("FK-1", "Evidence", "Thin", "2")])
    marks, problems = rmarks.read_marks(p, rubric)
    assert problems == [] and marks == {"FK-1": {"clarity": ("Clear", 4.0),
                                                 "evidence": ("Thin", 2.0)}}


def test_marks_that_do_not_fit_rubric_md_are_named(tmp_path):
    rubric = _rubric(tmp_path)
    p = _marks_file(tmp_path / "m.csv", [
        ("FK-1", "Style", "Good", "1"),          # not a criterion
        ("FK-1", "Clarity", "Superb", "4"),      # not a rating
        ("FK-1", "Evidence", "Thin", "3"),       # not the rating's points
        ("FK-2", "Clarity", "Clear", "4"), ("FK-2", "Clarity", "Clear", "4"),   # twice
    ])
    _, problems = rmarks.read_marks(p, rubric)
    text = "\n".join(problems)
    assert "'Style' isn't a criterion of RUBRIC.md" in text
    assert "'Superb' worth 4 isn't a rating of 'Clarity'" in text
    assert "'Thin' worth 3 isn't a rating of 'Evidence'" in text
    assert "FK-2 has 'Clarity' twice" in text
    assert "FK-2 has no mark for 'Evidence'" in text


def test_a_range_criterion_takes_points_within_its_rating(tmp_path):
    criteria = [dict(CANVAS[1], criterion_use_range=True)]
    rubric = _rubric(tmp_path, criteria)
    assert rubric["evidence"]["range"] is True
    ok = _marks_file(tmp_path / "ok.csv", [("FK-1", "Evidence", "Thin", "1.5")])
    bad = _marks_file(tmp_path / "bad.csv", [("FK-1", "Evidence", "Thin", "4")])
    assert rmarks.read_marks(ok, rubric)[1] == []
    assert "isn't a rating" in rmarks.read_marks(bad, rubric)[1][0]


# ── combining the passes ─────────────────────────────────────────────────────

def _passes(rubric, picks):
    """picks: {pass: {criterion key: (rating, points)}} for student FK-1."""
    return {pn: {"FK-1": m} for pn, m in picks.items()}


def test_the_rating_most_passes_chose_wins(tmp_path):
    rubric = _rubric(tmp_path)
    rows = rmarks.combine(_passes(rubric, {
        1: {"clarity": ("Clear", 4), "evidence": ("Thin", 2)},
        2: {"clarity": ("Clear", 4), "evidence": ("Strong", 6)},
        3: {"clarity": ("Unclear", 0), "evidence": ("Thin", 2)}}), rubric)
    assert [(r["criterion"], r["rating"], r["points"], r["flagged"]) for r in rows] == [
        ("Clarity", "Clear", "4", ""), ("Evidence", "Thin", "2", "")]
    assert rmarks.totals(rows) == {"FK-1": 6.0}


def test_all_different_takes_the_middle_one_and_flags_a_wide_spread(tmp_path):
    rubric = _rubric(tmp_path)
    rows = rmarks.combine(_passes(rubric, {
        1: {"clarity": ("Clear", 4), "evidence": ("Strong", 6)},
        2: {"clarity": ("Clear", 4), "evidence": ("None", 0)},
        3: {"clarity": ("Clear", 4), "evidence": ("Thin", 2)}}), rubric)
    ev = rows[1]
    assert (ev["rating"], ev["points"], ev["flagged"]) == ("Thin", "2", "yes")
    assert ev["passes"] == "Strong (6) / None (0) / Thin (2)"
    lines = rmarks.review_lines(rows)
    assert lines[0] == "- Clarity: Clear (4)"
    assert lines[1].startswith("- Evidence: Thin (2)  ⚑ the grading passes were more than one")


def test_neighbouring_ratings_are_not_flagged(tmp_path):
    rubric = _rubric(tmp_path)
    rows = rmarks.combine(_passes(rubric, {
        1: {"clarity": ("Clear", 4), "evidence": ("Strong", 6)},
        2: {"clarity": ("Unclear", 0), "evidence": ("Thin", 2)},
        3: {"clarity": ("Clear", 4), "evidence": ("Thin", 2)}}), rubric)
    assert [r["flagged"] for r in rows] == ["", ""]


# ── consensus, end to end ────────────────────────────────────────────────────

def _graded_task(tmp_path, pass_marks: dict, totals=(7, 8, 6)) -> Path:
    cd = tmp_path / "grading" / "fake_task"
    _rubric(cd)
    fb = cd / "feedback"
    for pn, total in zip((1, 2, 3), totals):
        (fb / f"_pass{pn}").mkdir(parents=True, exist_ok=True)
        (fb / f"_grader{pn}.csv").write_text(
            f"key,score,one_line_reason\nFK-1,{total},fake reason {pn}\n", encoding="utf-8")
        (fb / f"_pass{pn}" / "FK-1.md").write_text(
            "# Fake feedback — FK-1\n\n## Comment to student\n\nNice work (fake).\n",
            encoding="utf-8")
        if pn in pass_marks:
            _marks_file(fb / f"_pass{pn}" / "_marks.csv", pass_marks[pn])
    return cd


def _consensus(monkeypatch, cd):
    monkeypatch.setattr(gc, "resolve_challenge_dir", lambda p, **k: Path(p))
    monkeypatch.setattr(sys, "argv", ["grader_consensus.py", "--challenge-dir", str(cd),
                                      "--uncalibrated"])
    return gc.main()


MARKS = {1: [("FK-1", "Clarity", "Clear", "4"), ("FK-1", "Evidence", "Thin", "2")],
         2: [("FK-1", "Clarity", "Clear", "4"), ("FK-1", "Evidence", "Strong", "6")],
         3: [("FK-1", "Clarity", "Unclear", "0"), ("FK-1", "Evidence", "Thin", "2")]}


def test_consensus_writes_the_marks_and_the_total_is_their_sum(monkeypatch, tmp_path):
    cd = _graded_task(tmp_path, MARKS)
    assert _consensus(monkeypatch, cd) == 0
    fb = cd / "feedback"
    combined = list(csv.DictReader((fb / "_marks.csv").open(encoding="utf-8")))
    assert [(r["criterion"], r["rating"], r["points"]) for r in combined] == [
        ("Clarity", "Clear", "4"), ("Evidence", "Thin", "2")]
    summary = list(csv.DictReader((fb / "_summary.csv").open(encoding="utf-8")))
    assert float(summary[0]["score"]) == 6.0               # not the totals' median 7
    cons = list(csv.DictReader((fb / "_consensus.csv").open(encoding="utf-8")))
    assert float(cons[0]["consensus"]) == 6.0 and list(cons[0])[:4] == ["key", "g1", "g2", "g3"]
    review = (fb / "_all_comments.md").read_text(encoding="utf-8")
    assert "## FK-1  ·  6.0\n\n- Clarity: Clear (4)\n- Evidence: Thin (2)\n\nNice work (fake)." in review


def test_no_marks_leaves_consensus_as_it_was(monkeypatch, tmp_path):
    cd = _graded_task(tmp_path, {})
    assert _consensus(monkeypatch, cd) == 0
    fb = cd / "feedback"
    assert not (fb / "_marks.csv").exists()
    assert float(next(csv.DictReader((fb / "_summary.csv").open()))["score"]) == 7.0


def test_no_marks_on_a_rubric_graded_assignment_is_warned(monkeypatch, tmp_path, capsys):
    cd = _graded_task(tmp_path, {})
    (cd / ".assignment_meta.json").write_text(json.dumps(
        {"use_rubric_for_grading": True, "rubric_criteria": ["Clarity", "Evidence"]}))
    assert _consensus(monkeypatch, cd) == 0
    assert "no grading pass wrote rubric marks" in capsys.readouterr().out


def test_no_warning_when_rubric_md_is_another_outputs(monkeypatch, tmp_path, capsys):
    cd = _graded_task(tmp_path, {})
    (cd / ".assignment_meta.json").write_text(json.dumps(
        {"use_rubric_for_grading": True, "rubric_criteria": ["Submitted"]}))
    assert _consensus(monkeypatch, cd) == 0
    assert "no grading pass wrote rubric marks" not in capsys.readouterr().out


def test_single_pass_calibration_uses_the_marks_too(monkeypatch, tmp_path):
    cd = _graded_task(tmp_path, {1: MARKS[1]}, totals=(9, 9, 9))
    for pn in (2, 3):
        (cd / "feedback" / f"_grader{pn}.csv").unlink()
    monkeypatch.setattr(gc, "resolve_challenge_dir", lambda p, **k: Path(p))
    monkeypatch.setattr(sys, "argv", ["grader_consensus.py", "--challenge-dir", str(cd),
                                      "--expected", "1"])
    assert gc.main() == 0
    fb = cd / "feedback"
    assert float(next(csv.DictReader((fb / "_summary.csv").open()))["score"]) == 6.0
    assert "- Evidence: Thin (2)" in (fb / "_all_comments.md").read_text()


def test_a_mark_changed_in_review_is_never_overwritten(monkeypatch, tmp_path, capsys):
    cd = _graded_task(tmp_path, MARKS)
    assert _consensus(monkeypatch, cd) == 0
    marks = cd / "feedback" / "_marks.csv"
    marks.write_text(marks.read_text().replace("Evidence,Thin,2", "Evidence,Strong,6"))
    later = time.time() + 5
    os.utime(marks, (later, later))
    assert _consensus(monkeypatch, cd) == 1
    assert "changed after consensus" in capsys.readouterr().err
    assert "Evidence,Strong,6" in marks.read_text()            # kept
    monkeypatch.setattr(sys, "argv", ["grader_consensus.py", "--challenge-dir", str(cd),
                                      "--uncalibrated", "--rebuild-marks"])
    assert gc.main() == 0 and "Evidence,Thin,2" in marks.read_text()


def test_passes_run_again_replace_the_old_marks(monkeypatch, tmp_path):
    cd = _graded_task(tmp_path, MARKS)
    assert _consensus(monkeypatch, cd) == 0
    later = time.time() + 5
    for pn in (1, 2, 3):                                        # every pass now says Strong
        f = _marks_file(cd / "feedback" / f"_pass{pn}" / "_marks.csv",
                        [("FK-1", "Clarity", "Clear", "4"), ("FK-1", "Evidence", "Strong", "6")])
        os.utime(f, (later, later))
    assert _consensus(monkeypatch, cd) == 0
    assert "Evidence,Strong,6" in (cd / "feedback" / "_marks.csv").read_text()


def test_refresh_marks_updates_all_comments_only(monkeypatch, tmp_path):
    cd = _graded_task(tmp_path, MARKS)
    assert _consensus(monkeypatch, cd) == 0
    fb = cd / "feedback"
    marks = fb / "_marks.csv"
    marks.write_text(marks.read_text().replace("Evidence,Thin,2", "Evidence,Strong,6"))
    summary_before = (fb / "_summary.csv").read_text()
    monkeypatch.setattr(sys, "argv", ["grader_consensus.py", "--challenge-dir", str(cd),
                                      "--refresh-marks"])
    assert gc.main() == 0
    text = (fb / "_all_comments.md").read_text()
    assert "## FK-1  ·  10.0\n\n- Clarity: Clear (4)\n- Evidence: Strong (6)" in text
    assert (fb / "_summary.csv").read_text() == summary_before


def test_a_pass_without_marks_stops_consensus(monkeypatch, tmp_path, capsys):
    cd = _graded_task(tmp_path, {1: MARKS[1], 2: MARKS[2]})
    assert _consensus(monkeypatch, cd) == 1
    assert "_pass3 has no _marks.csv" in capsys.readouterr().err
    assert not (cd / "feedback" / "_summary.csv").exists()


def test_a_student_with_no_marks_in_a_pass_stops_consensus(monkeypatch, tmp_path, capsys):
    cd = _graded_task(tmp_path, {1: MARKS[1], 2: MARKS[2], 3: []})
    assert _consensus(monkeypatch, cd) == 1
    assert "_pass3/_marks.csv: no marks for FK-1" in capsys.readouterr().err


# ── before sending ───────────────────────────────────────────────────────────

def _combined(tmp_path, rows) -> Path:
    p = tmp_path / "_marks.csv"
    rmarks.write_marks(p, [{"key": k, "criterion": c, "rating": r, "points": pt,
                            "passes": "", "flagged": ""} for k, c, r, pt in rows])
    return p


def test_each_grade_sent_is_the_sum_of_the_marks(tmp_path):
    rubric = _rubric(tmp_path)
    marks = _combined(tmp_path, [("FK-1", "Clarity", "Clear", "4"), ("FK-1", "Evidence", "Thin", "2"),
                                 ("FK-2", "Clarity", "Clear", "4"), ("FK-2", "Evidence", "Strong", "6"),
                                 ("FK-3", "Clarity", "Unclear", "0"), ("FK-3", "Evidence", "None", "0")])
    plan = [("FK-1", 1, "6", "c", True),        # matches
            ("FK-2", 2, "8", "c", True),        # consensus 8, a mark was changed to Strong
            ("FK-3", 3, "", "c", False),        # not sent: untouched
            ("FK-4", 4, "5", "c", True),        # no marks
            ]
    out, problems, notes = rmarks.marks_for_sending(plan, set(), marks, rubric)
    assert [g for _, _, g, _, _ in out] == ["6", "10", "", "5"]
    assert notes == ["FK-2: sends 10, the sum of its marks (not 8, the total before a mark "
                     "was changed)"]
    assert problems == ["[rubric_marks_missing] FK-4: no rubric marks for this student in "
                        "feedback/_marks.csv"]


def test_a_held_grade_stays_held(tmp_path):
    rubric = _rubric(tmp_path)
    marks = _combined(tmp_path, [("FK-1", "Clarity", "Clear", "4"), ("FK-1", "Evidence", "Thin", "2"),
                                 ("FK-2", "Clarity", "Clear", "4"), ("FK-2", "Evidence", "Thin", "2")])
    held = lambda g: g.strip().lower() in ("(held)", "held")       # noqa: E731
    plan = [("FK-1", 1, "(held)", "c", True), ("FK-2", 2, "held", "c", True)]
    out, problems, notes = rmarks.marks_for_sending(plan, {"FK-2"}, marks, rubric, held=held)
    assert [g for _, _, g, _, _ in out] == ["(held)", "held"] and problems == [] and notes == []


def test_a_typed_grade_that_is_not_the_marks_sum_stops(tmp_path):
    rubric = _rubric(tmp_path)
    marks = _combined(tmp_path, [("FK-1", "Clarity", "Clear", "4"), ("FK-1", "Evidence", "Thin", "2")])
    _, problems, _ = rmarks.marks_for_sending([("FK-1", 1, "9", "c", True)], {"FK-1"}, marks, rubric)
    assert problems == ["[rubric_marks_differ] FK-1: the grade in the review sheet is 9, but the "
                        "marks add up to 6"]


def test_no_marks_sheet_at_all_stops_every_student(tmp_path):
    rubric = _rubric(tmp_path)
    _, problems, _ = rmarks.marks_for_sending(
        [("FK-1", 1, "6", "c", True), ("FK-2", 2, "7", "c", True)], set(),
        tmp_path / "missing.csv", rubric)
    assert [p.split("]")[0] for p in problems] == ["[rubric_marks_missing"] * 2


def test_marks_are_required_only_where_the_assignment_grades_from_this_rubric(tmp_path):
    _rubric(tmp_path)
    md = tmp_path / "RUBRIC.md"
    assert rmarks.marks_required(md, ASSIGNMENT)
    assert not rmarks.marks_required(md, dict(ASSIGNMENT, use_rubric_for_grading=False))
    other = [{"description": "Submitted", "points": 1}]
    assert not rmarks.marks_required(md, dict(ASSIGNMENT, rubric=other))    # another output's
    assert not rmarks.marks_required(tmp_path / "none.md", ASSIGNMENT)


def test_changing_a_mark_after_the_review_needs_a_new_review(tmp_path):
    cd = tmp_path / "grading" / "fake_task"
    fb = cd / "feedback"
    fb.mkdir(parents=True)
    reviewed = cd / ".reviewed"
    reviewed.write_text("ok")
    marks = fb / "_marks.csv"
    marks.write_text("key,criterion,rating,points,passes,flagged\n")
    later = time.time() + 5
    os.utime(marks, (later, later))
    blockers, _ = gp.push_precheck(cd, fb, "fk", reviewed, str(cd))
    assert any("_marks.csv" in b for b in blockers)


def test_downloading_records_that_the_assignment_grades_from_its_rubric(monkeypatch, tmp_path, capsys):
    import grader_fetch as gf
    cd = tmp_path / "grading" / "fake_task"
    _rubric(cd)
    monkeypatch.setattr(gf, "_env_canvas", lambda *a: ("fake", "1", "https://canvas.invalid"))
    monkeypatch.setattr(gf, "resolve_challenge_dir", lambda p, **k: cd)
    monkeypatch.setattr(gf, "fetch_roster", lambda *a, **k: [])
    monkeypatch.setattr(gf, "ensure_deid_master", lambda *a, **k: "present")
    monkeypatch.setattr(gf, "fetch_assignment_metadata", lambda *a, **k: ASSIGNMENT)

    def stop(*a, **k):
        raise SystemExit(99)
    monkeypatch.setattr(gf, "write_assignment_spec_md", stop)
    monkeypatch.setattr(sys, "argv", ["grader_fetch.py", "--challenge-dir", str(cd),
                                      "--assignment-id", "77"])
    with pytest.raises(SystemExit):
        gf.main()
    assert json.loads((cd / ".assignment_meta.json").read_text())["use_rubric_for_grading"] is True
    assert "each grading pass picks a rating per criterion" in capsys.readouterr().out

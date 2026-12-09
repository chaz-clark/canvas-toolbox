"""Grade corrections carry the rubric marks (#668, part of #583).

On an assignment that grades from its Canvas rubric, a correction changes the marks
and the grade follows; a new grade with no marks stops and shows the sum the marks
in Canvas give. The marks are sent with the grade and read back. Fake data only.
"""
import sys
from pathlib import Path

import pytest

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import grader_correct as gc  # noqa: E402
from _rubric_marks import correction_marks  # noqa: E402

RUBRIC = [
    {"id": "c1", "description": "Clarity", "points": 4, "criterion_use_range": False,
     "ratings": [{"id": "r1", "description": "Clear", "points": 4},
                 {"id": "r2", "description": "Unclear", "points": 0}]},
    {"id": "c2", "description": "Evidence", "points": 2, "criterion_use_range": True,
     "ratings": [{"id": "r3", "description": "Strong", "points": 2},
                 {"id": "r4", "description": "Thin", "points": 1}]},
]
NOW = {"c1": {"points": 4, "rating_id": "r1"}, "c2": {"points": 1, "rating_id": "r4"}}


# --- the marks for one student -------------------------------------------------------

def test_a_blank_cell_keeps_the_mark_in_canvas():
    marks, problems = correction_marks({"evidence": "Strong"}, NOW, RUBRIC)
    assert problems == []
    assert marks == {"clarity": ("Clear", 4.0), "evidence": ("Strong", 2.0)}


def test_points_name_a_rating_and_a_range_takes_any_points_in_it():
    marks, problems = correction_marks({"clarity": "0", "evidence": "1.5"}, NOW, RUBRIC)
    assert problems == []
    assert marks == {"clarity": ("Unclear", 0.0), "evidence": ("Strong", 1.5)}


def test_an_unknown_rating_or_points_is_a_problem():
    _, problems = correction_marks({"clarity": "Sparkly", "evidence": "3"}, NOW, RUBRIC)
    assert problems == ["'Clarity' has no rating 'Sparkly' in the Canvas rubric",
                        "'Evidence' has no rating worth 3 in the Canvas rubric"]
    _, problems = correction_marks({"clarity": "2"}, NOW, RUBRIC)
    assert problems == ["'Clarity' has no rating worth 2 in the Canvas rubric"]


def test_a_blank_cell_with_no_mark_in_canvas_is_a_problem():
    _, problems = correction_marks({"clarity": "Clear"}, {}, RUBRIC)
    assert problems == ["'Evidence' has no mark in Canvas yet, so the CSV needs one"]


# --- planning a correction -----------------------------------------------------------

CUR = {1: {"grade": "5", "score": 5, "rubric_assessment": NOW},
       2: {"grade": None, "score": None, "rubric_assessment": None}}
IDX = {"1": 1, "2": 2}


def test_marks_fill_a_blank_grade():
    rows, marks, fatal = gc.plan_rubric_marks([("1", "", "")], IDX, CUR, RUBRIC,
                                              {"1": {"evidence": "Strong"}})
    assert fatal == [] and rows == [("1", "6", "")]
    assert marks[1]["fields"] == {"rubric_assessment[c1][points]": "4",
                                  "rubric_assessment[c1][rating_id]": "r1",
                                  "rubric_assessment[c2][points]": "2"}
    assert marks[1]["before"] == "Clarity: Clear (4); Evidence: Thin (1)"
    assert marks[1]["shown"] == "Clarity: Clear (4); Evidence: Strong (2)"


def test_a_grade_that_isnt_the_marks_sum_stops():
    _, _, fatal = gc.plan_rubric_marks([("1", "5.5", "")], IDX, CUR, RUBRIC,
                                       {"1": {"evidence": "Strong"}})
    assert fatal == ["user 1: the grade is 5.5, but the marks add up to 6"]


def test_a_new_grade_with_no_marks_stops_and_shows_the_sum():
    _, _, fatal = gc.plan_rubric_marks([("1", "6", "")], IDX, CUR, RUBRIC, {})
    assert len(fatal) == 1
    assert "The marks in Canvas add up to 5 (Clarity: Clear (4); Evidence: Thin (1))" in fatal[0]
    assert "Give the marks that make 6" in fatal[0]


def test_the_same_grade_with_no_marks_goes_through():
    rows, marks, fatal = gc.plan_rubric_marks([("1", "5", "")], IDX, CUR, RUBRIC, {})
    assert fatal == [] and rows == [("1", "5", "")] and marks == {}


def test_no_marks_in_canvas_and_none_given_stops():
    _, _, fatal = gc.plan_rubric_marks([("2", "6", "")], IDX, CUR, RUBRIC, {})
    assert "has no rubric marks in Canvas yet" in fatal[0]


def test_the_mark_columns_are_read_by_criterion_name(tmp_path):
    f = tmp_path / "fix.csv"
    f.write_text("user_id,new_grade,Clarity,evidence ,note\n1,,,Strong,\n2,6,Clear,Strong,x\n")
    cells, cols = gc.load_mark_cells(str(f), RUBRIC, ["user_id", "new_grade", "note"])
    assert cols == ["Clarity", "evidence "]
    assert cells == {"1": {"evidence": "Strong"}, "2": {"clarity": "Clear", "evidence": "Strong"}}


# --- the whole run, against a fake Canvas --------------------------------------------

class _R:
    def __init__(self, status, body):
        self.status_code, self._b, self.text, self.links = status, body, "x", {}

    def json(self):
        return self._b

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


@pytest.fixture
def run(monkeypatch, tmp_path):
    state = {"puts": [], "after": None, "by_rubric": True, "rubric": RUBRIC, "before": NOW}
    for k, v in (("CANVAS_API_TOKEN", "t"), ("CANVAS_BASE_URL", "https://canvas.test"),
                 ("CANVAS_COURSE_ID", "42")):
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(gc.requests, "get", lambda *a, **k: _R(200, {
        "name": "Essay (fake)", "grading_type": "points", "points_possible": 6,
        "use_rubric_for_grading": state["by_rubric"], "rubric": state["rubric"]}))
    monkeypatch.setattr(gc, "fetch_roster_index", lambda *a: ({"1": 1}, None))
    monkeypatch.setattr(gc, "fetch_active_filter", lambda *a: ({1}, {}, None))
    reads = {"n": 0}

    def subs(*a, **k):
        reads["n"] += 1
        if reads["n"] > 1 and state["after"] is not None:
            return [dict(state["after"], user_id=1)]
        total = sum(m["points"] for m in state["before"].values())
        return [{"user_id": 1, "grade": str(total), "score": total, "entered_score": total,
                 "rubric_assessment": state["before"]}]
    monkeypatch.setattr(gc, "fetch_submissions", subs)
    monkeypatch.setattr(gc, "assignment_posts_manually", lambda *a: False)
    monkeypatch.setattr(gc, "guard_enforce", lambda *a, **k: None)
    monkeypatch.setattr(gc, "standing_push_decision", lambda *a: "go")

    def put(url, data=None, **k):
        state["puts"].append(dict(data))
        return _R(200, {"submission_comments": []})
    monkeypatch.setattr(gc.requests, "put", put)

    def go(csv_text, *extra):
        reads["n"] = 0
        f = tmp_path / "fix.csv"
        f.write_text(csv_text)
        monkeypatch.setattr(sys, "argv", ["grader_correct.py", "--csv", str(f),
                                          "--assignment-id", "7", "--log",
                                          str(tmp_path / "log.md"), *extra])
        return gc.main()
    state["go"] = go
    state["log"] = tmp_path / "log.md"
    return state


def test_preview_shows_the_marks_before_and_after(run, capsys):
    assert run["go"]("user_id,new_grade,Evidence\n1,,Strong\n") == 0
    out = capsys.readouterr().out
    assert "[UP   ] user 1: 5 -> 6" in out
    assert "rubric marks: Clarity: Clear (4); Evidence: Thin (1) -> " \
           "Clarity: Clear (4); Evidence: Strong (2)" in out
    assert run["puts"] == []


def test_the_marks_go_with_the_grade_and_are_read_back(run, capsys):
    run["after"] = {"grade": "6", "score": 6, "entered_score": 6,
                    "rubric_assessment": {"c1": {"points": 4, "rating_id": "r1"},
                                          "c2": {"points": 2, "rating_id": "r3"}}}
    assert run["go"]("user_id,new_grade,Evidence\n1,,Strong\n",
                     "--update", "--allow-change", "--yes") == 0
    sent = run["puts"][0]
    assert sent["submission[posted_grade]"] == "6"
    assert sent["rubric_assessment[c2][points]"] == "2"
    assert sent["rubric_assessment[c1][rating_id]"] == "r1"
    out = capsys.readouterr().out
    assert "Verified 1/1 against Canvas." in out
    assert "rubric marks Clarity: Clear (4); Evidence: Thin (1) → Clarity: Clear (4); " \
           "Evidence: Strong (2) on assignment 7" in run["log"].read_text()


def test_marks_that_didnt_land_are_not_done(run, capsys):
    run["after"] = {"grade": "6", "score": 6, "entered_score": 6,
                    "rubric_assessment": NOW}
    assert run["go"]("user_id,new_grade,Evidence\n1,6,Strong\n",
                     "--update", "--allow-change", "--yes") == 1
    out = capsys.readouterr().out
    assert "Not done user 1: the grade went in, but the rubric marks in Canvas aren't " \
           "the ones sent: Evidence is Thin (1), not 2 points." in out
    assert "MISMATCH for user(s) [1]" in out


def test_marks_that_couldnt_be_read_back_are_unsure(run, capsys, monkeypatch):
    calls = {"n": 0}
    real = gc.fetch_submissions

    def subs(*a, **k):
        calls["n"] += 1
        return real(*a, **k) if calls["n"] == 1 else []    # gone from the re-read
    monkeypatch.setattr(gc, "fetch_submissions", subs)
    assert run["go"]("user_id,new_grade,Evidence\n1,,Strong\n",
                     "--update", "--allow-change", "--yes") == 1
    out = capsys.readouterr().out
    assert "Unsure user 1: the grade went in, but the rubric marks couldn't be read " \
           "back from Canvas." in out
    assert "Not done" not in out


def test_a_grade_alone_stops_before_any_write(run, capsys):
    assert run["go"]("user_id,new_grade\n1,6\n", "--update", "--allow-change", "--yes") == 1
    err = capsys.readouterr().err
    assert "The marks in Canvas add up to 5" in err
    assert run["puts"] == []


TWO = [{"id": c, "description": n, "points": 2, "criterion_use_range": False,
        "ratings": [{"id": f"{c}a", "description": "Full", "points": 2},
                    {"id": f"{c}b", "description": "Half", "points": 1},
                    {"id": f"{c}c", "description": "None", "points": 0}]}
       for c, n in (("a", "Setup"), ("b", "Results"))]


def test_marks_moved_with_the_same_total_are_a_change(run, capsys):
    run["rubric"] = TWO
    run["before"] = {"a": {"points": 2, "rating_id": "aa"}, "b": {"points": 1, "rating_id": "bb"}}
    csv = "user_id,new_grade,Setup,Results\n1,,Half,Full\n"
    assert run["go"](csv, "--update", "--yes") == 1          # needs --allow-change
    out = capsys.readouterr().out
    assert "[MARKS] user 1: 3 -> 3" in out
    assert "rubric marks: Setup: Full (2); Results: Half (1) -> " \
           "Setup: Half (1); Results: Full (2)" in out
    assert run["puts"] == []
    run["after"] = {"grade": "3", "score": 3, "entered_score": 3,
                    "rubric_assessment": {"a": {"points": 1, "rating_id": "ab"},
                                          "b": {"points": 2, "rating_id": "ba"}}}
    assert run["go"](csv, "--update", "--allow-change", "--yes") == 0
    assert run["puts"][0]["rubric_assessment[a][rating_id]"] == "ab"


def test_mark_columns_on_an_assignment_not_graded_from_its_rubric_are_noted(run, capsys):
    run["by_rubric"] = False
    assert run["go"]("user_id,new_grade,Evidence\n1,6,Strong\n") == 0
    out = capsys.readouterr().out
    assert "Evidence matches the rubric's criteria, but this assignment doesn't grade " \
           "from its rubric, so only the grade changes." in out


# --- review findings ---------------------------------------------------------------

def test_points_in_canvas_with_no_rating_are_matched_by_points():
    marks, problems = correction_marks({"evidence": "Strong"},
                                       {"c1": {"points": 4, "rating_id": None}}, RUBRIC)
    assert problems == [] and marks["clarity"] == ("Clear", 4.0)
    _, problems = correction_marks({"evidence": "Strong"}, {"c1": {"points": 3}}, RUBRIC)
    assert problems == ["'Clarity' holds 3 points in Canvas, which isn't one of its ratings, "
                        "so the CSV needs a mark for it"]


def test_an_unchanged_grade_with_no_marks_goes_through():
    cur = {7: {"grade": "B", "score": 6, "rubric_assessment": NOW}}
    rows, _, fatal = gc.plan_rubric_marks([("7", "B", "")], {"7": 7}, cur, RUBRIC, {})
    assert fatal == [] and rows == [("7", "B", "")]


def test_a_partly_marked_rubric_says_so():
    cur = {7: {"grade": "4", "score": 4, "rubric_assessment": {"c1": NOW["c1"]}}}
    _, _, fatal = gc.plan_rubric_marks([("7", "6", "")], {"7": 7}, cur, RUBRIC, {})
    assert "rubric in Canvas isn't fully marked ('Evidence' has no mark in Canvas yet" in fatal[0]


def test_replacing_a_filled_rubric_with_no_grade_needs_allow_change(run, capsys):
    run["before"] = NOW
    real_subs = gc.fetch_submissions

    def subs(*a, **k):
        got = real_subs(*a, **k)
        return [dict(s, grade=None, score=None, entered_score=None) for s in got]
    gc.fetch_submissions = subs
    try:
        assert run["go"]("user_id,new_grade,Evidence\n1,,Strong\n", "--update", "--yes") == 1
    finally:
        gc.fetch_submissions = real_subs
    captured = capsys.readouterr()
    assert "[MARKS] user 1: — -> 6" in captured.out
    assert "overwrite an existing grade or its rubric marks" in captured.err
    assert run["puts"] == []


def test_a_comment_column_named_like_a_criterion_stops(run, capsys):
    run["rubric"] = RUBRIC + [{"id": "c3", "description": "Note", "points": 0,
                               "criterion_use_range": False, "ratings": []}]
    assert run["go"]("user_id,new_grade,Evidence,note\n1,,Strong,Good\n") == 1
    assert "The column 'note' is named like a criterion of the rubric" in capsys.readouterr().err
    assert run["puts"] == []

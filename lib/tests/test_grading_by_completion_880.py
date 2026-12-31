"""Full points for everyone who submitted (#880). Fake data only."""
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import grade_guardian as gg  # noqa: E402
import grader_completion as g  # noqa: E402

NOW = datetime(2027, 1, 10, tzinfo=timezone.utc)
SENT, DUE, LATER = "2027-01-05T00:00:00Z", "2027-01-06T00:00:00Z", "2027-02-06T00:00:00Z"
SUBS = [
    {"user_id": 1, "submitted_at": SENT, "cached_due_date": DUE},
    {"user_id": 2, "submitted_at": SENT, "cached_due_date": DUE, "late": True},
    {"user_id": 3, "submitted_at": SENT, "score": 2.0, "entered_score": 2.0, "grade": "2"},
    {"user_id": 4, "submitted_at": None, "cached_due_date": DUE},
    {"user_id": 5, "submitted_at": None, "cached_due_date": LATER},
    {"user_id": 6, "submitted_at": None},  # no due date
    {"user_id": 7, "submitted_at": None, "excused": True, "cached_due_date": DUE},
    {"user_id": 8, "submitted_at": None, "score": 3.0, "grade": "3", "cached_due_date": DUE},
    {"user_id": 9, "submitted_at": SENT},  # the Test Student
    {"user_id": 10, "submitted_at": SENT},  # not active
    {"user_id": 11, "submitted_at": SENT}]  # left out
ACTIVE = {1, 2, 3, 4, 5, 6, 7, 8, 9, 11}


def _sorted(**kw):
    groups = g.sort_students(SUBS, ACTIVE, 9, {11}, kw.get("replace", False), kw.get("zeros", False), NOW)
    return {k: [s["user_id"] for s in v] for k, v in groups.items() if v}


def test_only_submitted_work_without_a_grade_gets_full_points():
    assert _sorted() == {"full": [1, 2], "graded": [3, 8], "nothing": [4, 5, 6], "excused": [7], "left_out": [11]}


def test_zeros_only_when_asked_and_only_past_due():
    assert _sorted(zeros=True) == {"full": [1, 2], "zero": [4], "graded": [3, 8], "not_due": [5, 6],
                                   "excused": [7], "left_out": [11]}


def test_replacing_is_only_for_submitted_work():
    assert _sorted(replace=True)["full"] == [1, 2, 3] and _sorted(replace=True)["graded"] == [8]


@pytest.mark.parametrize("change, why", [
    ({"submission_types": ["on_paper"]}, "don't turn anything in"),
    ({"submission_types": ["none"]}, "don't turn anything in"),
    ({"submission_types": ["online_quiz"], "quiz_id": 7}, "quiz"),
    ({"submission_types": ["external_tool"], "is_quiz_lti_assignment": True}, "quiz"),
    ({"grading_type": "not_graded"}, "isn't graded"),
    ({"points_possible": 0}, "no points"),
    ({"use_rubric_for_grading": True, "rubric": [{"id": "a"}]}, "rubric")])
def test_what_it_cant_grade_this_way(change, why):
    a = {"submission_types": ["online_upload"], "grading_type": "points", "points_possible": 5}
    assert g.why_not(a) == ""
    assert why in g.why_not({**a, **change})


@pytest.mark.parametrize("kind, full, zero", [("points", "12.5", "0"), ("pass_fail", "complete", "incomplete"),
                                              ("percent", "100%", "0%"), ("letter_grade", "12.5", "0")])
def test_full_points_in_each_kind_of_grade(kind, full, zero):
    assert g.full_and_zero({"grading_type": kind, "points_possible": 12.5}) == (full, zero)


@pytest.fixture
def canvas(monkeypatch):
    """Assignments 1-3; 3 is on paper. Records what goes to grader_correct."""
    sent, checked, refuse = [], [], {}
    kinds = {"1": {}, "2": {}, "3": {"submission_types": ["on_paper"]}}

    class R:
        status_code = 200

        def __init__(self, aid):
            self.aid = aid

        def json(self):
            return {"id": int(self.aid), "name": f"Fake {self.aid}", "submission_types": ["online_upload"],
                    "grading_type": "points", "points_possible": 5, **kinds[self.aid]}
    monkeypatch.setattr(g, "_env_canvas", lambda: ("t", "9", "https://canvas.invalid"))
    monkeypatch.setattr(g._cr, "request", lambda m, url, **k: R(url.rsplit("/", 1)[1]))
    monkeypatch.setattr(g, "fetch_active_filter", lambda *a: (ACTIVE, {}, 9))
    monkeypatch.setattr(g, "fetch_submissions", lambda *a: SUBS)

    def correct(argv):
        if "--update" not in argv:
            checked.append(argv)
            return refuse.get(argv[3], 0)
        sent.append((argv, Path(argv[1]).read_text().split()))
        return canvas_code.pop(0) if canvas_code else 0
    canvas_code: list = []
    monkeypatch.setattr(g, "_correct", correct)
    return sent, canvas_code, checked, refuse


def _run(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["grader_completion.py", *args])
    return g.main()


def test_a_preview_changes_nothing_and_names_no_one(canvas, monkeypatch, capsys):
    assert _run(monkeypatch, "--assignment-id", "1", "--leave-out", "11") == 0
    said = capsys.readouterr().out
    assert canvas[0] == [] and "2 get full points (5): 1, 2 (late)" in said and "nothing was changed" in said


def test_it_sends_only_those_through_the_correction_tool(canvas, monkeypatch):
    assert _run(monkeypatch, "--assignment-id", "1", "--leave-out", "11", "--update", "--yes") == 0
    (argv, rows), = canvas[0]
    assert rows == ["user_id,new_grade", "1,5", "2,5"]
    assert "--yes" in argv and "--allow-change" not in argv


def test_one_that_cant_be_graded_stops_them_all(canvas, monkeypatch, capsys):
    assert _run(monkeypatch, "--assignment-id", "1,3", "--update", "--yes") == 1
    assert canvas[0] == [] and "Fake 3" in capsys.readouterr().err


def test_after_one_stops_the_rest_are_named_as_not_tried(canvas, monkeypatch, capsys):
    canvas[1][:] = [1]
    assert _run(monkeypatch, "--assignment-id", "1,2", "--update", "--yes") == 1
    assert len(canvas[0]) == 1 and "Not tried: Fake 2 (assignment 2)" in capsys.readouterr().err


def test_a_shared_group_grade_stops_them_all_before_anything_is_sent(canvas, monkeypatch, capsys):
    canvas[3]["2"] = 1
    for update in ([], ["--update", "--yes"]):
        assert _run(monkeypatch, "--assignment-id", "1,2", *update) == 1
        assert "Nothing was changed on any" in capsys.readouterr().err
    assert canvas[0] == []


@pytest.mark.parametrize("flag", ["--whole-group", "--grade-individually"])
def test_the_instructors_choice_for_a_group_is_passed_on(canvas, monkeypatch, flag):
    assert _run(monkeypatch, "--assignment-id", "1", flag, "--update", "--yes") == 0
    assert flag in canvas[2][0] and flag in canvas[0][0][0]


def test_the_shared_reader_keeps_each_students_due_date(monkeypatch):
    """The zeros need it; the reader dropped it once, and every one read "not past due"."""
    import grader_push as gp
    pages = [[{"id": 1, "user_id": 4, "submitted_at": None, "cached_due_date": DUE}], []]

    class R:
        status_code, links = 200, {}

        def raise_for_status(self):
            pass

        def json(self):
            return pages.pop(0)
    monkeypatch.setattr(gp, "_req", lambda *a, **k: R())
    monkeypatch.setattr(gp.requests, "get", lambda *a, **k: R())
    subs = gp.fetch_submissions("https://canvas.invalid", "9", {}, "1")
    assert [s["user_id"] for s in g.sort_students(subs, {4}, 9, set(), False, True, NOW)["zero"]] == [4]


def test_a_student_to_leave_out_who_isnt_here_stops_it(canvas, monkeypatch):
    assert _run(monkeypatch, "--assignment-id", "1", "--leave-out", "999", "--update", "--yes") == 1
    assert canvas[0] == []


@pytest.mark.parametrize("tool", ["grader_completion.py", "grader_quiz_scores.py"])
def test_the_instructor_is_asked_before_a_change(tool):
    run = f"uv run python lib/tools/{tool} --assignment-id 1"
    assert gg.ask_reason("Bash", {"command": run}) is None
    assert gg.ask_reason("Bash", {"command": run + " --update --yes"})


def test_the_preview_names_only_its_own_command(canvas, monkeypatch, capsys):
    """grader_correct's preview ends with its own command, whose --allow-change isn't an option here (#1165)."""
    code = (Path(g.__file__).with_name("grader_correct.py")).read_text(encoding="utf-8")
    assert 'print(f"\\nDry run — nothing written. ' in code  # the line this tool leaves out

    def correct(argv):
        print("  1: 2 -> 5\n\nDry run — nothing written. Run it with --update --yes --allow-change.")
        return 0
    monkeypatch.setattr(g, "_correct", correct)
    assert _run(monkeypatch, "--assignment-id", "1", "--replace-grades") == 0
    said = capsys.readouterr().out
    assert "1: 2 -> 5" in said and "--allow-change" not in said and "run it with --update --yes." in said

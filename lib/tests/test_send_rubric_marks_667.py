"""Tests — updating grades in Canvas fills in the rubric marks (#667, part of #583).

On an assignment that grades from its Canvas rubric, grader_push sends each
student's rubric marks (feedback/_marks.csv) with the grade: each criterion's
points and its rating (points only on a criterion whose points are a range),
no per-criterion comments. The preview shows them, and they are read back from
Canvas after the update. A rubric already filled in Canvas counts as an
existing grade, so it is skipped unless regrading.
"""
import csv
import sys
from pathlib import Path

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import _canvas_retry as cr  # noqa: E402
import _rubric_marks as rmarks  # noqa: E402
import grader_push as gp  # noqa: E402
from _rubric_match import rubric_ratings  # noqa: E402
from grader_rubric_fetch import rubric_markdown  # noqa: E402

CANVAS = [
    {"id": "_c1", "description": "Clarity", "points": 4, "criterion_use_range": False,
     "ratings": [{"id": "r1a", "description": "Clear", "points": 4},
                 {"id": "r1b", "description": "Unclear", "points": 0}]},
    {"id": "_c2", "description": "Evidence", "points": 6, "criterion_use_range": True,
     "ratings": [{"id": "r2a", "description": "Strong", "points": 6},
                 {"id": "r2b", "description": "Thin", "points": 2},
                 {"id": "r2c", "description": "None", "points": 0}]},
]
ASSIGNMENT = {"id": 77, "name": "Fake Essay (fake)", "points_possible": 10,
              "grading_type": "points", "submission_types": ["online_upload"],
              "use_rubric_for_grading": True, "rubric": CANVAS,
              "rubric_settings": {"title": "Fake rubric", "points_possible": 10}}


def _rubric(folder: Path) -> dict:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "RUBRIC.md").write_text(rubric_markdown(ASSIGNMENT, "2026-12-04"), encoding="utf-8")
    return rubric_ratings(folder / "RUBRIC.md")


def _marks(path: Path, rows) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(rmarks.PASS_COLUMNS)
        w.writerows(rows)
    return path


# ── the marks as Canvas takes them ──────────────────────────────────────────────

def test_each_criterion_sends_points_and_its_rating_but_a_range_sends_points_only(tmp_path):
    rubric = _rubric(tmp_path)
    marks, problems = rmarks.read_marks(_marks(tmp_path / "m.csv", [
        ["FK-1", "Clarity", "Clear", "4"], ["FK-1", "Evidence", "Thin", "1.5"]]), rubric)
    assert problems == []
    out, problems = rmarks.canvas_marks(marks, CANVAS)
    assert problems == []
    assert out["FK-1"]["fields"] == {
        "rubric_assessment[_c1][points]": "4",
        "rubric_assessment[_c1][rating_id]": "r1a",
        "rubric_assessment[_c2][points]": "1.5",
    }
    assert out["FK-1"]["shown"] == "Clarity: Clear (4); Evidence: Thin (1.5)"
    assert not any("comments" in f for f in out["FK-1"]["fields"])  # marks only


def test_a_rating_canvas_doesnt_have_stops_with_its_reason_word():
    canvas = [dict(CANVAS[0], ratings=[{"id": "r1a", "description": "Very clear", "points": 4}])]
    _, problems = rmarks.canvas_marks({"FK-1": {"clarity": ("Clear", 4.0)}}, canvas)
    assert problems and problems[0].startswith("[rubric_marks_unmatched] FK-1")
    assert "'Clear'" in problems[0]


def test_a_criterion_canvas_doesnt_have_stops():
    _, problems = rmarks.canvas_marks({"FK-1": {"style": ("Good", 2.0)}}, CANVAS)
    assert problems == ["[rubric_marks_unmatched] FK-1: 'style' isn't a criterion of the "
                        "Canvas rubric"]


def test_read_back_confirms_marks_that_landed():
    sent = {"rubric_assessment[_c1][points]": "4", "rubric_assessment[_c1][rating_id]": "r1a",
            "rubric_assessment[_c2][points]": "1.5"}
    back = {"_c1": {"points": 4.0, "rating_id": "r1a", "comments": ""},
            "_c2": {"points": 1.5, "rating_id": "r2b", "comments": ""}}
    assert rmarks.marks_landed(sent, back) == []


def test_read_back_names_what_didnt_land():
    sent = {"rubric_assessment[_c1][points]": "4", "rubric_assessment[_c1][rating_id]": "r1a"}
    off = rmarks.marks_landed(sent, {"_c1": {"points": 0.0, "rating_id": "r1b"}})
    assert off == ["criterion _c1 points is 0.0, not 4", "criterion _c1 rating id is r1b, not r1a"]
    assert len(rmarks.marks_landed(sent, None)) == 2


# ── what grader_push reads from Canvas ─────────────────────────────────────────

class _R:
    def __init__(self, status, body):
        self.status_code, self._b, self.text, self.links = status, body, "x", {}

    def json(self):
        return self._b

    def raise_for_status(self):
        if self.status_code >= 400:
            raise gp.requests.HTTPError(str(self.status_code))


def test_the_assignment_read_keeps_criterion_and_rating_ids(monkeypatch):
    monkeypatch.setattr(gp.requests, "get", lambda *a, **k: _R(200, ASSIGNMENT))
    rubric = gp.fetch_assignment_lock_state("b", "c", {}, 77)["rubric"]
    assert rubric[0]["id"] == "_c1" and rubric[1]["criterion_use_range"] is True
    assert rubric[0]["ratings"][0] == {"id": "r1a", "description": "Clear", "points": 4}
    assert rubric[0]["points"] == 4  # the points check still reads these


def test_the_submissions_read_asks_for_the_rubric(monkeypatch):
    seen = []
    pages = [[{"user_id": 1, "id": 10, "rubric_assessment": {"_c1": {"points": 4}}}], []]

    def get(url, params=None, **k):
        seen.append(params["include[]"])
        return _R(200, pages.pop(0))
    monkeypatch.setattr(gp.requests, "get", get)
    subs = gp.fetch_submissions("b", "c", {}, 77)
    assert seen[0] == "rubric_assessment"
    assert subs[0]["rubric_assessment"] == {"_c1": {"points": 4}}


def test_a_filled_rubric_counts_as_an_existing_grade():
    filled = {"graded_at": None, "rubric_assessment": {"_c1": {"points": 4}}}
    assert gp.is_already_graded(filled)
    assert gp.classify_submission_state(filled) == "graded_current"
    assert gp.regrade_gate("graded_current", False)[0] is False
    assert not gp.is_already_graded({"graded_at": None, "rubric_assessment": {}})
    assert not gp.is_already_graded({"graded_at": None})


# ── a whole update, against a fake Canvas ─────────────────────────────────────

def _task(tmp_path: Path, marks_rows) -> Path:
    task = tmp_path / "essay"
    _rubric(task)
    fb = task / "feedback"
    _marks(fb / rmarks.MARKS_FILE, marks_rows)
    (fb / "fk-FK-1.md").write_text("# FK-1 · 7\n\n## Comment to student\n\nGood work (fake).\n",
                                   encoding="utf-8")
    with (task / ".review.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["key", "submission_file", "recommended_score", "final_grade", "feedback_file"])
        w.writerow(["FK-1", "fk1_101_essay.pdf", "7", "", "feedback/fk-FK-1.md"])
    (task / ".reviewed").write_text("ok", encoding="utf-8")
    return task


def _run(monkeypatch, tmp_path, task, *, existing=None, read_back=None, extra=()):
    """grader_push against a fake Canvas: one student (user 101). Returns
    (exit code, the PUT bodies sent)."""
    for k, v in (("CANVAS_API_TOKEN", "t"), ("CANVAS_BASE_URL", "https://canvas.test"),
                 ("CANVAS_COURSE_ID", "42")):
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(cr.time, "sleep", lambda s: None)
    monkeypatch.setattr(gp.time, "sleep", lambda s: None)
    monkeypatch.setattr(gp, "guard_enforce", None, raising=False)
    monkeypatch.setattr(gp, "resolve_challenge_dir", lambda p, **k: Path(p))
    monkeypatch.setattr(gp, "fetch_active_filter", lambda *a: ({101}, {}, None))
    monkeypatch.setattr(gp, "grades_held", lambda *a: False)
    monkeypatch.setattr(gp, "after_update_posting", lambda *a, **k: True)
    import grader_post_policy as gpp
    monkeypatch.setattr(gpp, "ensure_review_hold", lambda *a, **k: (True, "held (fake)"))
    sub = dict({"user_id": 101, "id": 9, "grade": None, "score": None, "graded_at": None,
                "submitted_at": "2026-12-01T10:00:00Z", "workflow_state": "submitted",
                "attempt": 1, "posted_at": None, "submission_comments": [],
                "rubric_assessment": None}, **(existing or {}))
    puts = []

    def get(url, params=None, **k):
        if url.endswith("/assignments/77"):
            return _R(200, ASSIGNMENT)
        if url.endswith("/submissions/101"):
            return _R(200, dict(sub, rubric_assessment=read_back))
        if url.endswith("/submissions"):
            page = (params or {}).get("page", 1)
            return _R(200, [sub] if page == 1 else [])
        return _R(200, {})

    def put(url, data=None, **k):
        puts.append(dict(data or {}))
        return _R(200, {"submission_comments": [{"id": 5}]})
    monkeypatch.setattr(gp.requests, "get", get)
    monkeypatch.setattr(gp.requests, "put", put)
    monkeypatch.setattr(sys, "argv", ["grader_push.py", "--challenge-dir", str(task),
                                      "--assignment-id", "77", "--prefix", "fk",
                                      "--no-collision-check", *extra])
    return gp.main(), puts


GOOD = [["FK-1", "Clarity", "Clear", "4"], ["FK-1", "Evidence", "Thin", "2"]]  # 6 points


def test_the_preview_shows_the_marks_and_sends_nothing(monkeypatch, tmp_path, capsys):
    rc, puts = _run(monkeypatch, tmp_path, _task(tmp_path, GOOD))
    out = capsys.readouterr().out
    assert rc == 0 and puts == []
    assert "[MARKS] FK-1: Clarity: Clear (4); Evidence: Thin (2)" in out
    assert "[MARKS] FK-1: sends 6, the sum of its marks" in out


def test_the_update_sends_the_marks_with_the_grade_and_reads_them_back(monkeypatch, tmp_path,
                                                                       capsys):
    back = {"_c1": {"points": 4.0, "rating_id": "r1a"}, "_c2": {"points": 2.0, "rating_id": "r2b"}}
    rc, puts = _run(monkeypatch, tmp_path, _task(tmp_path, GOOD), read_back=back,
                    extra=("--update", "--yes"))
    out = capsys.readouterr().out
    assert len(puts) == 1, out
    sent = puts[0]
    assert sent["submission[posted_grade]"] == "6"
    assert sent["rubric_assessment[_c1][points]"] == "4"
    assert sent["rubric_assessment[_c1][rating_id]"] == "r1a"
    assert sent["rubric_assessment[_c2][points]"] == "2"
    assert "rubric_assessment[_c2][rating_id]" not in sent  # a range criterion: points only
    assert "rubric marks in Canvas: Clarity: Clear (4); Evidence: Thin (2)" in out
    assert "rubric marks updated on assignment 77" in (tmp_path / "essay" / ".push_log.md").read_text()
    assert rc == 0


def test_marks_that_dont_read_back_are_named_and_the_run_isnt_clean(monkeypatch, tmp_path, capsys):
    rc, puts = _run(monkeypatch, tmp_path, _task(tmp_path, GOOD), read_back={},
                    extra=("--update", "--yes"))
    out = capsys.readouterr().out
    assert len(puts) == 1
    assert "Unsure FK-1: the grade went in, but the rubric marks didn't read back" in out
    assert "Rubric marks not confirmed: FK-1" in out
    assert rc == 2


def test_a_rubric_already_filled_in_canvas_is_skipped(monkeypatch, tmp_path, capsys):
    rc, puts = _run(monkeypatch, tmp_path, _task(tmp_path, GOOD),
                    existing={"rubric_assessment": {"_c1": {"points": 4.0}}},
                    extra=("--update", "--yes"))
    out = capsys.readouterr().out
    assert puts == []
    assert "already graded" in out


def test_a_rating_canvas_doesnt_have_stops_before_anything_is_sent(monkeypatch, tmp_path, capsys):
    task = _task(tmp_path, GOOD)
    real = rmarks.canvas_marks
    monkeypatch.setattr(rmarks, "canvas_marks", lambda marks, canvas: real(
        marks, [dict(CANVAS[0], ratings=[{"id": "x", "description": "Very clear", "points": 4}]),
                CANVAS[1]]))
    rc, puts = _run(monkeypatch, tmp_path, task, extra=("--update", "--yes"))
    err = capsys.readouterr().err
    assert rc == 2 and puts == []
    assert "[rubric_marks_unmatched] FK-1" in err and "Nothing was sent" in err

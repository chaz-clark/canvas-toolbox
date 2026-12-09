"""Tests — updating grades in Canvas fills in the rubric marks (#667, part of #583).

On an assignment that grades from its Canvas rubric, grader_push sends each
student's rubric marks (feedback/_marks.csv) with the grade: each criterion's
points and its rating (points only on a criterion whose points are a range),
no per-criterion comments. The preview shows them, and they are read back from
Canvas after the update. A rubric already filled in Canvas counts as an
existing grade, so it is skipped unless regrading.
"""
import csv
import json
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


def test_a_rating_worth_other_points_in_canvas_stops():
    canvas = [dict(CANVAS[0], ratings=[{"id": "r1a", "description": "Clear", "points": 3},
                                       {"id": "r1b", "description": "Unclear", "points": 0}])]
    _, problems = rmarks.canvas_marks({"FK-1": {"clarity": ("Clear", 4.0)}}, canvas)
    assert problems == ["[rubric_marks_unmatched] FK-1: 'Clarity' rating 'Clear' is worth 3 "
                        "in Canvas, not 4"]


def test_read_back_confirms_marks_that_landed():
    sent = {"rubric_assessment[_c1][points]": "4", "rubric_assessment[_c1][rating_id]": "r1a",
            "rubric_assessment[_c2][points]": "1.5"}
    back = {"_c1": {"points": 4.0, "rating_id": "r1a", "comments": ""},
            "_c2": {"points": 1.5, "rating_id": "r2b", "comments": ""}}
    assert rmarks.marks_landed(sent, back, CANVAS) == []


def test_read_back_names_what_didnt_land_by_criterion_and_rating():
    sent = {"rubric_assessment[_c1][points]": "4", "rubric_assessment[_c1][rating_id]": "r1a",
            "rubric_assessment[_c2][points]": "1.5"}
    off = rmarks.marks_landed(sent, {"_c1": {"points": 0.0, "rating_id": "r1b"}}, CANVAS)
    assert off == ["Clarity is Unclear (0), not Clear (4)", "Evidence is nothing, not 1.5 points"]
    assert len(rmarks.marks_landed(sent, None, CANVAS)) == 2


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
    graded = {"graded_at": "2026-12-02T10:00:00Z", "submitted_at": "2026-12-01T10:00:00Z",
              "rubric_assessment": {"_c1": {"points": 4}}}
    assert gp.classify_submission_state(graded) == "graded_current"
    assert not gp.is_already_graded({"graded_at": None, "rubric_assessment": {}})
    assert not gp.is_already_graded({"graded_at": None})


def test_a_rubric_filled_in_with_no_grade_is_left_alone_unless_regrading():
    filled = {"graded_at": None, "rubric_assessment": {"_c1": {"comments": "see me (fake)"}}}
    assert gp.is_already_graded(filled)
    assert gp.classify_submission_state(filled) == "rubric_filled"
    ok, why = gp.regrade_gate("rubric_filled", False)
    assert ok is False and "rubric is already filled in" in why
    assert gp.regrade_gate("rubric_filled", True) == (True, "")


def test_the_resubmission_report_lists_a_rubric_filled_in_with_no_grade(monkeypatch):
    import grader_fetch_resubmissions as gfr
    seen = {}

    def get(url, params=None, **k):
        seen.update(params or {})
        return _R(200, [{"user_id": 1, "submitted_at": "2026-12-01T10:00:00Z", "graded_at": None,
                         "rubric_assessment": {"_c1": {"points": 4}}}])
    monkeypatch.setattr(gfr.requests, "get", get)
    found = gfr.fetch_resubmissions(42, 77, {}, "b")
    assert seen["include[]"] == "rubric_assessment"
    assert found[0]["reason"] == "Rubric filled in, no grade yet"


# ── a whole update, against a fake Canvas ─────────────────────────────────────

ROW = {"key": "FK-1", "submission_file": "fk1_101_essay.pdf", "recommended_score": "7",
       "final_grade": "", "feedback_file": "feedback/fk-FK-1.md", "group_mirror_of": ""}


def _task(tmp_path: Path, marks_rows, rows=(ROW,), heading="# {key} · 7",
          group_context=None) -> Path:
    task = tmp_path / "essay"
    _rubric(task)
    fb = task / "feedback"
    _marks(fb / rmarks.MARKS_FILE, marks_rows)
    for r in rows:
        (task / r["feedback_file"]).write_text(
            heading.format(key=r["key"]) + "\n\n## Comment to student\n\nGood work (fake).\n",
            encoding="utf-8")
    with (task / ".review.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(ROW))
        w.writeheader()
        w.writerows(rows)
    if group_context is not None:
        (task / ".fetch_log.json").write_text(json.dumps({"group_context": group_context}),
                                              encoding="utf-8")
    (task / ".reviewed").write_text("ok", encoding="utf-8")
    return task


def _run(monkeypatch, tmp_path, task, *, existing=None, read_back=None, extra=(), users=(101,),
         graded_back=None):
    """grader_push against a fake Canvas, one submission per user. Reading a submission
    back gives `read_back` as its rubric and the grade sent (or `graded_back`). Returns
    (exit code, the PUT bodies sent)."""
    for k, v in (("CANVAS_API_TOKEN", "t"), ("CANVAS_BASE_URL", "https://canvas.test"),
                 ("CANVAS_COURSE_ID", "42")):
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(cr.time, "sleep", lambda s: None)
    monkeypatch.setattr(gp.time, "sleep", lambda s: None)
    monkeypatch.setattr(gp, "guard_enforce", lambda *a, **k: None)
    monkeypatch.setattr(gp, "resolve_challenge_dir", lambda p, **k: Path(p))
    monkeypatch.setattr(gp, "fetch_active_filter", lambda *a: (set(users), {}, None))
    monkeypatch.setattr(gp, "grades_held", lambda *a: False)
    monkeypatch.setattr(gp, "after_update_posting", lambda *a, **k: True)
    import grader_post_policy as gpp
    monkeypatch.setattr(gpp, "ensure_review_hold", lambda *a, **k: (True, "held (fake)"))
    subs = [dict({"user_id": u, "id": 9 + n, "grade": None, "score": None, "graded_at": None,
                  "submitted_at": "2026-12-01T10:00:00Z", "workflow_state": "submitted",
                  "attempt": 1, "posted_at": None, "submission_comments": [],
                  "rubric_assessment": None}, **(existing or {})) for n, u in enumerate(users)]
    puts = []
    assignment = dict(ASSIGNMENT)
    log = task / ".fetch_log.json"
    if log.is_file():  # a group assignment: Canvas's setting matches the one brought in
        ctx = json.loads(log.read_text())["group_context"]
        assignment.update(group_category_id=5, grade_group_students_individually=bool(
            ctx.get("grade_group_students_individually")))

    def get(url, params=None, **k):
        if url.endswith("/assignments/77"):
            return _R(200, assignment)
        for sub in subs:
            if url.endswith(f"/submissions/{sub['user_id']}"):
                sent = next((p for p in reversed(puts)
                             if p["_url"].endswith(f"/submissions/{sub['user_id']}")), {})
                score = (graded_back if graded_back is not None
                         else sent.get("submission[posted_grade]"))
                return _R(200, dict(sub, rubric_assessment=read_back,
                                    entered_score=None if score is None else float(score)))
        if url.endswith("/submissions"):
            page = (params or {}).get("page", 1)
            return _R(200, subs if page == 1 else [])
        return _R(200, {})

    def put(url, data=None, **k):
        puts.append(dict(data or {}, _url=url))
        return _R(200, {"submission_comments": [{"id": 5}]})
    monkeypatch.setattr(gp.requests, "get", get)
    monkeypatch.setattr(gp.requests, "put", put)
    monkeypatch.setattr(sys, "argv", ["grader_push.py", "--challenge-dir", str(task),
                                      "--assignment-id", "77", "--prefix", "fk",
                                      "--no-collision-check", *extra])
    return gp.main(), puts


GOOD = [["FK-1", "Clarity", "Clear", "4"], ["FK-1", "Evidence", "Thin", "2"]]  # 6 points
BACK = {"_c1": {"points": 4.0, "rating_id": "r1a"}, "_c2": {"points": 2.0, "rating_id": "r2b"}}


def _marks_sent(put: dict) -> dict:
    return {k: v for k, v in put.items() if k.startswith("rubric_assessment")}


def test_the_preview_shows_the_marks_and_sends_nothing(monkeypatch, tmp_path, capsys):
    rc, puts = _run(monkeypatch, tmp_path, _task(tmp_path, GOOD))
    out = capsys.readouterr().out
    assert rc == 0 and puts == []
    assert "[MARKS] FK-1: Clarity: Clear (4); Evidence: Thin (2)" in out
    assert "[MARKS] FK-1: sends 6, the sum of its marks" in out


def test_the_update_sends_the_marks_with_the_grade_and_reads_them_back(monkeypatch, tmp_path,
                                                                       capsys):
    rc, puts = _run(monkeypatch, tmp_path, _task(tmp_path, GOOD), read_back=BACK,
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


def test_marks_that_read_back_different_are_not_done(monkeypatch, tmp_path, capsys):
    rc, puts = _run(monkeypatch, tmp_path, _task(tmp_path, GOOD), read_back={},
                    extra=("--update", "--yes"))
    out = capsys.readouterr().out
    assert len(puts) == 1
    assert ("Not done FK-1: the grade went in, but the rubric marks in Canvas aren't the ones "
            "sent: Clarity is nothing, not Clear (4)") in out
    assert "Rubric marks not confirmed: FK-1" in out
    assert rc == 2


def test_a_grade_canvas_changed_from_the_rubric_is_not_done(monkeypatch, tmp_path, capsys):
    """Marks that landed partly make Canvas reset the grade to their sum: caught."""
    rc, puts = _run(monkeypatch, tmp_path, _task(tmp_path, GOOD), read_back=BACK, graded_back=4,
                    extra=("--update", "--yes"))
    out = capsys.readouterr().out
    assert len(puts) == 1
    assert ("Not done FK-1: the grade went in, but the rubric marks in Canvas aren't the ones "
            "sent: the grade in Canvas is 4.0, not 6 (Canvas sets it from the rubric).") in out
    assert "Rubric marks not confirmed: FK-1" in out and rc == 2


def test_marks_that_cant_be_read_back_are_unsure(monkeypatch, tmp_path, capsys):
    task = _task(tmp_path, GOOD)

    def no_answer(*a, **k):
        raise gp.requests.ConnectionError("down")
    monkeypatch.setattr(gp, "read_submission", no_answer)
    rc, puts = _run(monkeypatch, tmp_path, task, extra=("--update", "--yes"))
    out = capsys.readouterr().out
    assert len(puts) == 1
    assert ("Unsure FK-1: the grade went in, but the rubric marks couldn't be read back "
            "from Canvas (ConnectionError).") in out
    assert "Rubric marks not confirmed: FK-1" in out
    assert rc == 2


def test_a_rubric_already_filled_in_canvas_is_left_alone(monkeypatch, tmp_path, capsys):
    rc, puts = _run(monkeypatch, tmp_path, _task(tmp_path, GOOD),
                    existing={"rubric_assessment": {"_c1": {"points": 4.0}}},
                    extra=("--update", "--yes"))
    out = capsys.readouterr().out
    assert puts == []
    assert "rubric is already filled in Canvas" in out


def test_regrading_replaces_a_rubric_filled_in_with_no_grade(monkeypatch, tmp_path, capsys):
    rc, puts = _run(monkeypatch, tmp_path, _task(tmp_path, GOOD), read_back=BACK,
                    existing={"rubric_assessment": {"_c1": {"comments": "see me (fake)"}}},
                    extra=("--update", "--yes", "--regrade"))
    capsys.readouterr()
    assert len(puts) == 1 and _marks_sent(puts[0])["rubric_assessment[_c1][rating_id]"] == "r1a"
    assert rc == 0


def test_a_held_grade_sends_its_comment_without_marks(monkeypatch, tmp_path, capsys):
    rc, puts = _run(monkeypatch, tmp_path, _task(tmp_path, GOOD, heading="# {key} · 7 · HOLD_HOURS"),
                    extra=("--update", "--yes"))
    out = capsys.readouterr().out
    assert "[MARKS] FK-1: Clarity" not in out
    assert len(puts) == 1, out
    assert "comment[text_comment]" in puts[0]
    assert "submission[posted_grade]" not in puts[0] and _marks_sent(puts[0]) == {}


def test_a_comments_only_run_sends_no_marks(monkeypatch, tmp_path, capsys):
    rc, puts = _run(monkeypatch, tmp_path, _task(tmp_path, GOOD),
                    extra=("--update", "--yes", "--comments-only"))
    out = capsys.readouterr().out
    assert len(puts) == 1, out
    assert "submission[posted_grade]" not in puts[0] and _marks_sent(puts[0]) == {}


def test_a_shared_group_grade_sends_marks_once_with_the_representative(monkeypatch, tmp_path,
                                                                       capsys):
    mirror = dict(ROW, key="FK-2", submission_file="fk2_102_essay.pdf",
                  feedback_file="feedback/fk-FK-2.md", group_mirror_of="FK-1")
    task = _task(tmp_path, GOOD, rows=(ROW, mirror),
                 group_context={"grade_group_students_individually": False})
    rc, puts = _run(monkeypatch, tmp_path, task, read_back=BACK, users=(101, 102),
                    extra=("--update", "--yes"))
    out = capsys.readouterr().out
    by_user = {p["_url"].rsplit("/", 1)[1]: p for p in puts}
    assert set(by_user) == {"101"}, out                  # the mirror row isn't sent
    assert _marks_sent(by_user["101"])                   # the representative carries the marks


def test_a_members_own_grade_on_a_shared_group_grade_stops_before_sending(monkeypatch, tmp_path,
                                                                          capsys):
    """#677: Canvas gives a grade sent for any member to the whole group."""
    mirror = dict(ROW, key="FK-2", submission_file="fk2_102_essay.pdf",
                  feedback_file="feedback/fk-FK-2.md", group_mirror_of="FK-1")
    own = dict(ROW, key="FK-3", submission_file="fk3_103_essay.pdf", final_grade="5",
               feedback_file="feedback/fk-FK-3.md", group_mirror_of="FK-1")
    marks = GOOD + [["FK-3", "Clarity", "Unclear", "0"], ["FK-3", "Evidence", "Strong", "5"]]
    task = _task(tmp_path, marks, rows=(ROW, mirror, own),
                 group_context={"grade_group_students_individually": False})
    rc, puts = _run(monkeypatch, tmp_path, task, read_back=BACK, users=(101, 102, 103),
                    extra=("--update", "--yes"))
    err = capsys.readouterr().err
    assert rc == 2 and puts == []
    assert "Canvas gives a grade sent for any member to the whole group" in err
    assert "FK-3 (in the group of FK-1): 5" in err
    assert "clear their grade in the review sheet" in err


def test_graded_individually_each_member_sends_their_own_marks(monkeypatch, tmp_path, capsys):
    other = dict(ROW, key="FK-2", submission_file="fk2_102_essay.pdf",
                 feedback_file="feedback/fk-FK-2.md", group_mirror_of="FK-1")
    marks = GOOD + [["FK-2", "Clarity", "Unclear", "0"], ["FK-2", "Evidence", "Thin", "2"]]
    task = _task(tmp_path, marks, rows=(ROW, other),
                 group_context={"grade_group_students_individually": True})
    rc, puts = _run(monkeypatch, tmp_path, task, users=(101, 102), extra=("--update", "--yes"))
    capsys.readouterr()
    by_user = {p["_url"].rsplit("/", 1)[1]: p for p in puts}
    assert by_user["101"]["rubric_assessment[_c1][rating_id]"] == "r1a"
    assert by_user["102"]["rubric_assessment[_c1][rating_id]"] == "r1b"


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


def test_a_group_setting_changed_in_canvas_since_bringing_in_stops(monkeypatch, tmp_path, capsys):
    """#677: brought in graded individually, now one grade per group in Canvas."""
    other = dict(ROW, key="FK-2", submission_file="fk2_102_essay.pdf",
                 feedback_file="feedback/fk-FK-2.md", group_mirror_of="FK-1")
    marks = GOOD + [["FK-2", "Clarity", "Unclear", "0"], ["FK-2", "Evidence", "Thin", "2"]]
    task = _task(tmp_path, marks, rows=(ROW, other),
                 group_context={"grade_group_students_individually": True})
    monkeypatch.setitem(ASSIGNMENT, "group_category_id", 5)   # in Canvas: one grade per group
    log = task / ".fetch_log.json"
    real_is_file = Path.is_file
    monkeypatch.setattr(Path, "is_file", lambda self: False if self == log else real_is_file(self))
    rc, puts = _run(monkeypatch, tmp_path, task, users=(101, 102), extra=("--update", "--yes"))
    err = capsys.readouterr().err
    assert rc == 2 and puts == []
    assert "In Canvas this assignment now gives each group one grade" in err


def test_comments_only_on_a_shared_group_grade_isnt_refused_for_a_members_grade(
        monkeypatch, tmp_path, capsys):
    own = dict(ROW, key="FK-3", submission_file="fk3_103_essay.pdf", final_grade="5",
               feedback_file="feedback/fk-FK-3.md", group_mirror_of="FK-1")
    task = _task(tmp_path, GOOD, rows=(ROW, own),
                 group_context={"grade_group_students_individually": False})
    rc, puts = _run(monkeypatch, tmp_path, task, users=(101, 103),
                    extra=("--update", "--yes", "--comments-only"))
    err = capsys.readouterr().err
    assert "whole group" not in err
    assert all("submission[posted_grade]" not in p for p in puts)

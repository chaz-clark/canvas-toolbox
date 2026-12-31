"""Turned-in work that needs a look before final grades (#980). Fake data only."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import grader_end_of_term_check as g  # noqa: E402

SENT, GRADED, AGAIN = "2026-12-01T00:00:00Z", "2026-12-02T00:00:00Z", "2026-12-03T00:00:00Z"


def _sub(uid=501, **kw):
    return {"assignment_id": 10, "user_id": uid, "submitted_at": SENT, "graded_at": GRADED, "score": 8.0,
            "entered_score": 8.0, "grade": "8", "workflow_state": "graded", "attempt": 1, **kw}


@pytest.mark.parametrize("change, why", [
    ({}, []),
    ({"submitted_at": None, "score": 0.0, "entered_score": 0.0}, []),  # nothing turned in
    ({"graded_at": None, "score": None, "entered_score": None, "grade": None}, [g.UNGRADED]),
    ({"workflow_state": "pending_review", "score": 0.0, "entered_score": 0.0}, [g.UNGRADED]),
    ({"score": 0.0, "entered_score": 0.0, "grade": "0"}, [g.ZERO]),
    ({"score": None, "entered_score": None, "grade": None}, [g.ZERO]),
    ({"score": None, "entered_score": None, "grade": "complete"}, []),
    ({"score": 0.0, "entered_score": 0.0, "grade": "0", "excused": True}, []),
    ({"score": 0.0, "entered_score": 3.0, "grade": "0"}, [g.ZERO]),  # a late penalty took it to 0
    ({"score": 0.0, "entered_score": 0.0, "grade": "complete", "points_possible": 0}, []),
    ({"score": 0.0, "entered_score": 0.0, "grade": "0", "points_possible": 0}, []),  # worth nothing
    ({"score": 0.0, "entered_score": 0.0, "grade": "incomplete", "points_possible": 0}, [g.ZERO]),
    ({"submitted_at": AGAIN, "score": 0.0, "entered_score": 0.0, "grade": "0"}, [g.STALE, g.ZERO]),
    ({"missing": True}, [g.MISSING])])
def test_why_a_submission_needs_a_look(change, why):
    assert g.reasons(_sub(**change)) == why


@pytest.fixture
def course(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    subs = [_sub(501, score=0.0, entered_score=0.0, grade="0", late=True), _sub(502), _sub(599, missing=True),
            _sub(503, missing=True)]
    asked = []
    monkeypatch.setattr(g, "_env_canvas", lambda: ("t", "1", "https://canvas.invalid"))
    monkeypatch.setattr(g, "guard_enforce", lambda *a, **k: None)
    monkeypatch.setattr(g, "_get", lambda *a: {"time_zone": "America/Denver"})
    monkeypatch.setattr(g, "_get_all", lambda *a: [
        {"id": 10, "name": "Fake lab | one", "published": True, "submission_types": ["online_upload"], "points_possible": 10},
        {"id": 11, "name": "Fake paper", "published": True, "submission_types": ["on_paper"]},
        {"id": 12, "name": "Fake draft", "published": False, "submission_types": ["online_upload"]}])
    monkeypatch.setattr(g, "fetch_active_filter", lambda *a: ({501, 502, 599}, {503: "inactive"}, 599))
    monkeypatch.setattr(g, "read_submissions", lambda api, h, ids, inc: asked.append(ids) or subs)
    return subs, asked


def _text():
    return next(Path("grading/end_of_term").glob("*.md")).read_text()


def test_it_lists_active_students_by_id_and_remembers(course, capsys):
    subs, asked = course
    assert g.main([]) == 0
    assert asked == [[10]] and "1 submission(s) to look at. Nothing" in capsys.readouterr().out
    text = _text()
    assert "| Fake lab / one | 501 |" in text and "(late)" in text and "0 of 10" in text and "student_id=501" in text
    assert "502" not in text and "503" not in text and "599" not in text
    subs[1].update(graded_at=None, score=None, entered_score=None, grade=None)
    g.main([])
    assert "2 submission(s) to look at, 1 new since the last run" in capsys.readouterr().out
    new, _, before = _text().partition("# Listed before (1)")
    assert "| 502 |" in new and "| 501 |" in before
    subs[0]["attempt"] = 2  # another attempt is new again
    g.main([])
    assert "1 new since" in capsys.readouterr().out
    assert Path("grading/end_of_term/.gitignore").read_text() == "*\n"


def test_whats_new_after_a_first_run_that_found_nothing(course, capsys):
    subs, _ = course
    subs[0].update(score=9.0, grade="9")
    g.main([])
    subs[0].update(score=0.0, grade="0")
    g.main([])
    assert "1 new since the last run" in capsys.readouterr().out and "# New since the last run (1)" in _text()


def test_it_says_how_many_were_left_out(course, capsys):  # when a course ends, that can be everyone
    g.main([])
    assert "Left out: 1 more by students who aren't active" in capsys.readouterr().out


def test_a_failed_read_checks_nothing_and_forgets_nothing(course, monkeypatch, capsys):
    monkeypatch.setattr(g, "read_submissions", lambda *a: (_ for _ in ()).throw(g.requests.ConnectionError("down")))
    assert g.main([]) == 2
    assert "nothing was checked" in capsys.readouterr().err and not Path("grading/end_of_term").exists()

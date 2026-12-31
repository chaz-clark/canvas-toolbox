"""The course check warns when students can still submit after the term (#983). Fake data only."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import course_quality_check as cqc  # noqa: E402

UNTIL = "2026-12-18T06:59:00Z"


def _work(name, **kw):
    return {"id": 1, "name": name, "published": True, "lock_at": None, "submission_types": ["online_upload"],
            "overrides": [], **kw}


@pytest.fixture
def check(monkeypatch):
    import assign_to_report as r

    def run(course, assignments, quizzes=()):
        def read(url, *a):
            got = quizzes if url.endswith("/quizzes") else assignments if url.endswith("/assignments") else course
            if got is None:
                raise cqc.requests.HTTPError("503")
            return got
        monkeypatch.setattr(r, "_get", read)
        monkeypatch.setattr(r, "_get_all", read)
        return cqc._still_open_after_term("1")
    return run


@pytest.mark.parametrize("course, why", [
    ({"end_at": None}, "after the term, since the course has no end date"),
    ({"end_at": UNTIL, "restrict_enrollments_to_course_dates": False}, "doesn't stop students"),
    ({"end_at": None, "term": {"end_at": UNTIL}}, "until the term ends in Canvas (2026-12-18)")])
def test_it_counts_and_names_what_stays_open(check, course, why):
    found = check(course, [_work("Fake lab"), _work("Fake closed", lock_at=UNTIL), _work("Fake draft", published=False),
                           _work("Fake paper", submission_types=["on_paper"]),
                           _work("Fake team", lock_at=UNTIL, overrides=[{"id": 1, "group_id": 4, "lock_at": None}])],
                  [{"id": 5, "title": "Fake practice", "published": True, "assignment_id": None}])
    assert found["titles"] == ["Fake lab", "Fake practice", "Fake team"]
    assert "2 published item(s) with no Until" in found["note"] and why in found["note"]
    assert "1 published item(s) whose Until doesn't cover a group" in found["note"]


def test_no_warning_when_all_close_or_the_course_does(check):
    assert check({"end_at": None}, [_work("Fake closed", lock_at=UNTIL)]) is None
    assert check({"end_at": UNTIL, "restrict_enrollments_to_course_dates": True}, [_work("Fake lab")]) is None


@pytest.mark.parametrize("course, work, quizzes", [(None, [], []), ({"end_at": None}, None, []),
                                                   ({"end_at": None}, [], None)])
def test_any_failed_read_is_said_never_all_clear(check, course, work, quizzes):
    assert "couldn't be checked" in check(course, work, quizzes)["note"]

"""Tests — posting grades after a standing or correction update says when it
couldn't check (#613).

With --post, grader_standing and grader_correct post grades only if the assignment
posts manually. A policy Canvas didn't answer for was treated like "automatic", so
they skipped posting and said nothing. A failed read is never a "no" (#580): say
so, don't post, and exit non-zero.
"""
import sys
from pathlib import Path

import pytest

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import grader_correct as gc  # noqa: E402
import grader_push as gp  # noqa: E402
import grader_standing as gs  # noqa: E402


class _R:
    def __init__(self, status, body):
        self.status_code, self._b, self.text = status, body, "x"

    def json(self):
        return self._b

    def raise_for_status(self):
        pass


def _common(monkeypatch, mod, state):
    for k, v in (("CANVAS_API_TOKEN", "t"), ("CANVAS_BASE_URL", "https://canvas.test"),
                 ("CANVAS_COURSE_ID", "42")):
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(mod.requests, "get", lambda *a, **k: _R(200, {
        "name": "Fake column", "grading_type": "points", "points_possible": 100}))
    monkeypatch.setattr(mod.requests, "put", lambda *a, **k: _R(200, {}))
    monkeypatch.setattr(mod, "fetch_submissions", lambda *a, **k: [
        {"user_id": 1, "grade": None, "score": None, "posted_at": None}])
    monkeypatch.setattr(mod, "guard_enforce", lambda *a, **k: None)
    monkeypatch.setattr(mod, "standing_push_decision", lambda *a: "go")
    monkeypatch.setattr(gp, "assignment_posts_manually", lambda *a: state["manual"])
    monkeypatch.setattr(gp, "post_assignment_grades",
                        lambda *a: state["posts"].append(a) or (state.get("post_ok", True),
                                                                 "(progress 1)"))


@pytest.fixture
def standing(monkeypatch, tmp_path):
    csv = tmp_path / "s.csv"
    csv.write_text("user_id,grade\n1,88\n")
    state = {"manual": None, "posts": []}
    _common(monkeypatch, gs, state)
    monkeypatch.setattr(gs, "fetch_roster_index", lambda *a: ({"1": 1}, {1}))

    def run():
        monkeypatch.setattr(sys, "argv", ["grader_standing.py", "--csv", str(csv),
                                          "--assignment-id", "7", "--update", "--yes", "--post"])
        return gs.main()
    state["run"] = run
    return state


@pytest.fixture
def correct(monkeypatch, tmp_path):
    csv = tmp_path / "c.csv"
    csv.write_text("user_id,new_grade\n1,88\n")
    state = {"manual": None, "posts": []}
    _common(monkeypatch, gc, state)
    monkeypatch.setattr(gc, "fetch_roster_index", lambda *a: ({"1": 1}, None))
    monkeypatch.setattr(gc, "fetch_active_filter", lambda *a: ({1}, {}, None))
    monkeypatch.setattr(gc, "fetch_submissions", lambda *a, **k: [
        {"user_id": 1, "grade": "88", "score": 88.0, "posted_at": None}]
        if state.get("written") else [{"user_id": 1, "grade": None, "score": None,
                                       "posted_at": None}])

    def put(*a, **k):
        state["written"] = True
        return _R(200, {})
    monkeypatch.setattr(gc.requests, "put", put)

    def run():
        monkeypatch.setattr(sys, "argv", ["grader_correct.py", "--csv", str(csv),
                                          "--assignment-id", "7", "--log",
                                          str(tmp_path / "log.md"), "--update", "--yes", "--post"])
        return gc.main()
    state["run"] = run
    return state


@pytest.fixture(params=["standing", "correct"])
def tool(request):
    return request.getfixturevalue(request.param)


def test_an_unreadable_policy_is_said_and_not_posted(tool, capsys):
    tool["manual"] = None
    rc = tool["run"]()
    err = capsys.readouterr().err
    assert rc != 0 and tool["posts"] == []
    assert "Couldn't read the assignment's posting policy" in err and "weren't posted" in err


def test_manual_posting_still_posts(tool, capsys):
    tool["manual"] = True
    assert tool["run"]() == 0 and len(tool["posts"]) == 1
    assert "posted grades" in capsys.readouterr().out


def test_automatic_posting_needs_nothing(tool):
    tool["manual"] = False
    assert tool["run"]() == 0 and tool["posts"] == []


def test_a_post_canvas_didnt_do_is_said_and_exits_non_zero(tool, capsys):
    """The grades are entered but still held: the run mustn't look done (#613 review)."""
    tool["manual"], tool["post_ok"] = True, False
    rc = tool["run"]()
    err = capsys.readouterr().err
    assert rc != 0 and len(tool["posts"]) == 1
    assert "Canvas didn't post grades" in err and "failed" not in err

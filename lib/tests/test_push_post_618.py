"""Tests — grader_push --post says when it didn't post grades (#618).

With --post, an unreadable posting policy said only "can't tell whether students can
see", and a post Canvas didn't do was a warning; both exited 0. Now grader_push uses
the same post_after_update as grader_standing and grader_correct (#613): it says the
grades weren't posted, and the run exits non-zero.
"""
import sys
from pathlib import Path

import pytest

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import grader_push as gp  # noqa: E402


@pytest.fixture
def canvas(monkeypatch):
    state = {"manual": True, "post_ok": True, "posts": []}
    monkeypatch.setattr(gp, "assignment_posts_manually", lambda *a: state["manual"])
    monkeypatch.setattr(gp, "post_assignment_grades",
                        lambda *a: state["posts"].append(a) or (state["post_ok"], "(p1)"))
    return state


def _args(post):
    return type("A", (), dict(post=post, assignment_id="7"))()


def _run(post, pushed=3, posted=0):
    return gp.after_update_posting(_args(post), "b", "c", {}, pushed, posted)


def test_post_with_an_unreadable_policy_says_it_didnt_post(canvas, capsys):
    canvas["manual"] = None
    assert _run(post=True) is False and canvas["posts"] == []
    assert "weren't posted" in capsys.readouterr().err


def test_post_canvas_didnt_do_is_not_done(canvas, capsys):
    canvas["post_ok"] = False
    assert _run(post=True) is False and len(canvas["posts"]) == 1
    assert "Canvas didn't post grades" in capsys.readouterr().err


def test_post_that_worked_is_done(canvas, capsys):
    assert _run(post=True) is True and len(canvas["posts"]) == 1
    assert "posted grades" in capsys.readouterr().out


def test_post_on_automatic_posting_needs_nothing(canvas):
    canvas["manual"] = False
    assert _run(post=True) is True and canvas["posts"] == []


def test_without_post_it_still_only_reports(canvas, capsys):
    canvas["manual"] = None
    assert _run(post=False) is True and canvas["posts"] == []
    assert "Couldn't read the assignment's posting policy" in capsys.readouterr().out


def test_without_post_already_posted_grades_arent_called_held(canvas, capsys):
    assert _run(post=False, pushed=2, posted=2) is True
    assert "NOT posted" not in capsys.readouterr().out

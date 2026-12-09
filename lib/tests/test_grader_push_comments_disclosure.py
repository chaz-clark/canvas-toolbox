"""Tests — grader_push_comments says who reviewed, and never sends a comment twice (#453).

A TA the instructor authorized can do the review (2.10.0, #463), and the comment's
disclosure tag must say so. grader_push and grader_correct take --disclosure (or the
course's CANVAS_DISCLOSURE_DEFAULT); grader_push_comments always used the default
instructor tag. Its "already sent" check also compared the staged text, without the
tag, to the comment Canvas holds, with the tag, so a re-run sent it again (seen in a
sandbox course: two identical comments on the Test Student).
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))
import grader_push_comments as gpc  # noqa: E402

UID = 501
INSTRUCTOR = "Nice work on the fake task.\n\n— AI drafted, instructor reviewed"


class _R:
    def __init__(self, status, body):
        self.status_code, self._b, self.text = status, body, "x"

    def json(self):
        return self._b


@pytest.fixture
def canvas(monkeypatch, tmp_path):
    task = tmp_path / "grading" / "fake_task"
    (task / "feedback" / "_pass1").mkdir(parents=True)
    (task / "feedback" / "_pass1" / f"uid-{UID}.md").write_text(
        "# fake\n\n## Suggested Canvas Comment\n\n> Nice work on the fake task.\n")
    state = {"existing": [], "puts": []}
    monkeypatch.setenv("CANVAS_API_TOKEN", "fake")
    monkeypatch.setenv("CANVAS_BASE_URL", "https://canvas.invalid")
    monkeypatch.setenv("CANVAS_COURSE_ID", "1")
    monkeypatch.delenv("CANVAS_DISCLOSURE_DEFAULT", raising=False)
    monkeypatch.setattr(gpc, "resolve_challenge_dir", lambda p, **k: Path(p))
    monkeypatch.setattr(gpc, "fetch_active_filter", lambda *a: ({UID}, {}, None))
    monkeypatch.setattr(gpc, "fetch_thread", lambda *a: {UID: {
        "user_id": UID, "submission_comments": [{"comment": c} for c in state["existing"]]}})
    monkeypatch.setattr(gpc, "fetch_assignment_lock_state", lambda *a: {"locked_now": False})
    monkeypatch.setattr(gpc, "assignment_posts_manually", lambda *a: False)  # no Canvas here
    monkeypatch.setattr(gpc.guard, "enforce", lambda *a, **k: None)

    def put(url, data=None, **kw):
        state["puts"].append(data["comment[text_comment]"])
        return _R(200, {"submission_comments": [{"id": 9}]})
    monkeypatch.setattr(gpc.requests, "put", put)

    def run(*extra):
        monkeypatch.setattr(sys, "argv", ["grader_push_comments.py", "--task-dir", str(task),
                                          "--assignment-id", "77", "--update", "--yes",
                                          "--no-collision-check", *extra])
        return gpc.main()
    state["run"] = run
    return state


def test_the_default_tag_is_unchanged(canvas):
    assert canvas["run"]() == 0
    assert canvas["puts"] == [INSTRUCTOR]


def test_disclosure_flag_says_a_ta_reviewed(canvas, capsys):
    assert canvas["run"]("--disclosure", "ai-ta") == 0
    assert canvas["puts"] == ["Nice work on the fake task.\n\n— AI drafted, TA reviewed"]
    assert "— AI drafted, TA reviewed" in capsys.readouterr().out   # shown before sending


def test_the_course_setting_sets_the_tag(canvas, monkeypatch):
    monkeypatch.setenv("CANVAS_DISCLOSURE_DEFAULT", "hybrid-ta")
    assert canvas["run"]() == 0
    assert canvas["puts"][0].endswith("— script graded, AI-drafted comment, TA approved")


def test_a_rerun_does_not_send_the_comment_again(canvas):
    canvas["existing"] = [INSTRUCTOR]          # what the first run left in Canvas
    assert canvas["run"]() == 0
    assert canvas["puts"] == []


def test_switching_to_a_ta_tag_does_not_send_the_comment_again(canvas):
    canvas["existing"] = [INSTRUCTOR]
    assert canvas["run"]("--disclosure", "ai-ta") == 0
    assert canvas["puts"] == []


def test_a_different_comment_is_still_sent(canvas):
    canvas["existing"] = ["Something else.\n\n— AI drafted, instructor reviewed"]
    assert canvas["run"]() == 0
    assert len(canvas["puts"]) == 1


def test_the_chosen_tag_replaces_a_tag_typed_into_the_staged_block(canvas, tmp_path):
    staged = next((tmp_path / "grading").rglob(f"uid-{UID}.md"))
    staged.write_text("## Suggested Canvas Comment\n\n> Nice work on the fake task.\n>\n"
                      "> — AI drafted, instructor reviewed\n")
    assert canvas["run"]("--disclosure", "ai-ta") == 0
    assert canvas["puts"] == ["Nice work on the fake task.\n\n— AI drafted, TA reviewed"]

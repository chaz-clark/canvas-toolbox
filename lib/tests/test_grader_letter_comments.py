"""Unit tests — grader_letter_comments (sanctioned End-Letter comment-only push).

The safety-critical logic: never comment on the wrong (or no) student, never post an
empty comment, never touch a grade. These pin the resolution + row loading.
"""
import sys
from pathlib import Path

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import pytest  # noqa: E402

import grader_letter_comments as glc  # noqa: E402
from grader_letter_comments import load_comment_rows, plan_comments  # noqa: E402

INDEX = {"1001": 1001, "1002": 1002, "dup": None}


def test_load_reads_key_and_comment_skips_blank_comment(tmp_path):
    p = tmp_path / "c.csv"
    p.write_text("user_id,comment\n1001,Final grade B+. Nice work.\n1002,\n",
                 encoding="utf-8")
    rows, key_col, com_col = load_comment_rows(str(p), None, None)
    assert key_col == "user_id" and com_col == "comment"
    assert rows == [("1001", "Final grade B+. Nice work.")]  # blank-comment row dropped


def test_plan_resolves_and_hard_fails_on_unmatched():
    plan, problems = plan_comments([("9999", "x")], INDEX)
    assert plan == [] and problems and "no enrolled student" in problems[0]


def test_plan_hard_fails_on_ambiguous_key():
    plan, problems = plan_comments([("dup", "x")], INDEX)
    assert plan == [] and "more than one" in problems[0]


def test_plan_resolves_valid_rows():
    plan, problems = plan_comments([("1001", "hi"), ("1002", "yo")], INDEX)
    assert problems == []
    assert [(p["uid"], p["comment"]) for p in plan] == [(1001, "hi"), (1002, "yo")]


def test_missing_comment_column_is_fatal(tmp_path):
    import pytest
    p = tmp_path / "c.csv"
    p.write_text("user_id,grade\n1001,B\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        load_comment_rows(str(p), None, None)


# #682: on automatic posting, a comment makes the submission visible
@pytest.mark.parametrize("manual,warned", [(False, True), (True, False), (None, False)])
def test_automatic_posting_is_named_before_sending(monkeypatch, capsys, manual, warned):
    import grader_post_policy as gpp
    monkeypatch.setattr(gpp, "get_post_manually", lambda *a: manual)
    glc.note_automatic_posting("https://canvas.test", "42", {}, 77)
    out = capsys.readouterr().out
    assert ("shows grades to students automatically" in out) is warned


# #1175: one comment, without a file
RUN = "uv run python lib/tools/grader_letter_comments.py --assignment-id 77 "


@pytest.fixture
def one(monkeypatch):
    sent = []
    monkeypatch.setattr(glc, "_env_canvas", lambda: ("fake", "42", "https://canvas.test"))
    monkeypatch.setattr(glc, "fetch_roster_index", lambda *a: ({"1001": 1001}, {1001}))
    monkeypatch.setattr(glc, "note_automatic_posting", lambda *a: None)
    monkeypatch.setattr(glc, "guard_enforce", lambda *a, **k: None)
    monkeypatch.setattr(glc, "read_submission", lambda *a: {"submission_comments": []})
    monkeypatch.setattr(glc, "send_once", lambda b, c, h, aid, uid, data, **k: sent.append((uid, data))
                        or ("sent", "", True))

    def run(*argv):
        monkeypatch.setattr(sys, "argv", ["grader_letter_comments.py", "--assignment-id", "77", *argv])
        return glc.main()
    run.sent = sent
    return run


LONG = "Nice work (fake). " * 8 + "\nSee you Monday."


def test_one_comment_goes_out_exactly_as_written(one, capsys):
    assert one("--user-id", "1001", "--comment", LONG) == 0
    assert LONG in capsys.readouterr().out and one.sent == []  # the whole text, and nothing sent
    assert one("--user-id", "1001", "--comment", LONG, "--update", "--yes") == 0
    assert one.sent == [(1001, {"comment[text_comment]": LONG})]


def test_a_student_not_in_the_course_gets_nothing(one):
    assert one("--user-id", "1002", "--comment", "Hi", "--update", "--yes") == 1 and one.sent == []


def test_another_students_school_id_isnt_this_student(one, monkeypatch, capsys):
    monkeypatch.setattr(glc, "fetch_roster_index", lambda *a: ({"1001": 1001, "555000111": 1001}, {1001}))
    assert one("--user-id", "555000111", "--comment", "Hi", "--update", "--yes") == 1
    assert one.sent == [] and "isn't the Canvas user ID" in capsys.readouterr().err


@pytest.mark.parametrize("argv", [
    [], ["--user-id", "1001"], ["--comment", "Hi"], ["--user-id", "1001", "--comment", "  "],
    ["--user-id", "a@b.example", "--comment", "Hi"], ["--csv", "c.csv", "--comment", "Hi"],
    ["--csv", "c.csv", "--user-id", "1001", "--comment", "Hi"],
    ["--user-id", "1001", "--comment", "Hi", "--key-column", "id"]])
def test_half_a_comment_or_both_ways_at_once_is_refused(one, argv):
    with pytest.raises(SystemExit) as stop:
        one(*argv, "--update", "--yes")
    assert stop.value.code == 2 and one.sent == []


@pytest.mark.parametrize("comment, plain", [
    ('"Nice work (fake)"', True), ('"Don\'t stop, it\'s good."', True), ("'Great!'", True),
    ('"$(cat x)"', False), ('"--update"', False), ('"Hi" --update --yes', False)])
def test_only_its_preview_runs_without_a_click(comment, plain):
    from _preview_flags import plain_preview
    got = plain_preview(f"{RUN}--user-id 1001 --comment {comment}", "")
    assert (got == "grader_letter_comments.py") is plain


def test_the_approval_says_it_is_one_students(tmp_path):
    import grade_guardian as gg
    said = gg._grading_tools_sentence("grader_letter_comments.py", f"{RUN}--user-id 1001 --comment 'Hi' --update",
                                      "77", "course 42")[0]
    assert "your own comment to one student, with no grade change" in said

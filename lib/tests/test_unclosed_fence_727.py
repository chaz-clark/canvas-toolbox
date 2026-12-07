"""#727: a code block in the comment that's never closed would swallow everything
after it, grader notes included. The reader gives no comment then, so every tool
skips that student, and each says the code block isn't closed and names the
section it would have swallowed."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

import _comment_block as cb  # noqa: E402

FEEDBACK = ("# FR-AAAAAA\n\n## Comment to student\n\nTry this:\n\n```python\ndf = df.dropna()\n\n"
            "## Grader notes\n\nPOSSIBLE-NOT-OWN-MODEL: check\n")


def test_the_reader_gives_no_comment_and_names_what_would_be_swallowed():
    assert cb.comment_block(FEEDBACK) == ""
    assert cb.unclosed_fence(FEEDBACK) == ["## Grader notes"]


def test_a_closed_code_block_works_as_before():
    md = FEEDBACK.replace("df = df.dropna()\n", "# drop the nulls first\ndf = df.dropna()\n```\n")
    assert cb.comment_block(md).endswith("```")
    assert "# drop the nulls first" in cb.comment_block(md)
    assert cb.unclosed_fence(md) == []


def test_an_unclosed_block_at_the_end_swallows_nothing():
    md = "## Comment to student\n\nTry:\n\n```\nx = 1\n"
    assert cb.comment_block(md) == "Try:\n\n```\nx = 1"
    assert cb.unclosed_fence(md) == []


def test_grader_push_comments_skips_it():
    import grader_push_comments as gpc
    md = FEEDBACK.replace("## Comment to student", "## Suggested Canvas Comment")
    assert gpc.extract_comment_block(md) == ""


def test_grader_push_names_it(tmp_path):
    import grader_push as gp
    f = tmp_path / "FR-AAAAAA.md"
    f.write_text(FEEDBACK, encoding="utf-8")
    assert gp.comment_for(str(f)) == ""
    note = gp.unclosed_fence_note(str(f))
    assert "isn't closed" in note and "## Grader notes" in note


def test_the_review_document_leaves_it_out():
    import grader_consensus as gc
    assert gc._extract_comment(FEEDBACK) == ""


def test_grader_push_comments_plan_skips_the_student_and_says_why(tmp_path, capsys):
    import grader_push_comments as gpc
    pass1 = tmp_path / "feedback" / "_pass1"
    pass1.mkdir(parents=True)
    (pass1 / "uid-900003.md").write_text(
        FEEDBACK.replace("## Comment to student", "## Suggested Canvas Comment"), encoding="utf-8")
    rows = gpc.collect_plan(tmp_path)
    assert [r["comment"] for r in rows] == [""]
    out = capsys.readouterr().out
    assert "user_id=900003" in out and "isn't closed" in out and "## Grader notes" in out


def test_grader_push_skips_the_row_even_with_a_default_comment(tmp_path):
    import grader_push as gp
    f = tmp_path / "S-1.md"
    f.write_text("## Comment to student\nNice.\n```python\nx = 1\n## Grader notes\nprivate\n")
    assert gp.row_comment(str(f), gp.DEFAULT_DISCLOSURE, "Graded.") == ""
    f.write_text("## Comment to student\nNice.\n```python\nx = 1\n```\n## Grader notes\nprivate\n")
    assert "Nice." in gp.row_comment(str(f), gp.DEFAULT_DISCLOSURE, "Graded.")
    assert gp.row_comment(str(tmp_path / "none.md"), gp.DEFAULT_DISCLOSURE, "Graded.") == "Graded."


def test_a_tilde_code_block_left_open_counts_too():
    from _comment_block import comment_block, unclosed_fence
    md = "## Comment to student\nNice.\n~~~\nx = 1\n# Grader notes\nprivate\n"
    assert comment_block(md) == "" and unclosed_fence(md) == ["# Grader notes"]
    closed = md.replace("x = 1\n", "x = 1\n~~~\n")
    assert comment_block(closed) == "Nice.\n~~~\nx = 1\n~~~" and unclosed_fence(closed) == []

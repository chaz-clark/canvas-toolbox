"""#745: a code block in a comment that crosses a `##` section heading and closes
later sends that section to the student. A `#` code comment and a heading look the
same inside a code block, so the preview warns, naming the `##` line, and the
instructor checks it at the review step. The comment itself is unchanged."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

from _comment_block import comment_block, headings_in_code, heading_in_code_note  # noqa: E402

CROSSED = ("## Comment to student\nTry:\n```python\nx = 1\nGood.\n"
           "## Grader notes\nprivate\n```\nmore\n")
CODE_COMMENTS = ("## Comment to student\nTry:\n```python\n# drop the nulls first\n"
                 "df = df.dropna()\n```\nGood.\n## Grader notes\nprivate\n")


def test_a_section_heading_inside_a_code_block_is_named():
    assert headings_in_code(CROSSED) == ["## Grader notes"]
    assert "private" in comment_block(CROSSED)          # unchanged: the warning is the guard
    note = heading_in_code_note(["## Grader notes"])
    assert "## Grader notes" in note and "student" in note


def test_ordinary_code_comments_raise_no_warning():
    assert headings_in_code(CODE_COMMENTS) == []
    assert comment_block(CODE_COMMENTS).endswith("Good.")


def test_grader_push_preview_note(tmp_path):
    import grader_push as gp
    f = tmp_path / "S-1.md"
    f.write_text(CROSSED, encoding="utf-8")
    assert "## Grader notes" in gp.heading_in_code_warning(str(f))
    f.write_text(CODE_COMMENTS, encoding="utf-8")
    assert gp.heading_in_code_warning(str(f)) == ""


def test_grader_push_comments_plan_warns_by_user_id(tmp_path, capsys):
    import grader_push_comments as gpc
    d = tmp_path / "feedback" / "_pass1"
    d.mkdir(parents=True)
    (d / "uid-900003.md").write_text(CROSSED.replace("## Comment to student", "## Suggested Canvas Comment"),
                                     encoding="utf-8")
    rows = gpc.collect_plan(tmp_path)
    assert rows and rows[0]["comment"]
    out = capsys.readouterr().out
    assert "user_id=900003" in out and "## Grader notes" in out


def test_the_review_document_warns_by_key(tmp_path, capsys):
    import grader_consensus as gc
    (tmp_path / "S-1.md").write_text(CROSSED, encoding="utf-8")
    compiled, _ = gc.compile_all_comments(tmp_path, {"S-1": "4"}, None, None)
    assert compiled == 1
    out = capsys.readouterr().out
    assert "S-1" in out and "## Grader notes" in out

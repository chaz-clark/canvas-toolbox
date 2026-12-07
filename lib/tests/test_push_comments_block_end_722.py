"""#722: grader_push_comments ends its comment block where _comment_block does
(#681): at the next `#` or `##` heading, never at `###`, never inside a code fence."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

import grader_push_comments as gpc  # noqa: E402

HEAD = "# uid-900003\n\n## Suggested Canvas Comment (rubric-grounded)\n\n"


def test_a_level_one_heading_after_the_block_is_not_sent():
    md = HEAD + "Nice work on the joins.\n\n# Grader notes\n\nPOSSIBLE-NOT-OWN-MODEL: check\n"
    assert gpc.extract_comment_block(md) == "Nice work on the joins."


def test_a_level_two_heading_still_ends_it():
    md = HEAD + "Nice work.\n\n## Grader notes\n\nprivate\n"
    assert gpc.extract_comment_block(md) == "Nice work."


def test_a_level_three_heading_stays_in():
    md = HEAD + "Nice work.\n\n### Next time\n\nTry a window function.\n\n# Grader notes\nx\n"
    assert gpc.extract_comment_block(md) == (
        "Nice work.\n\n### Next time\n\nTry a window function.")


def test_heading_lines_inside_a_code_fence_stay_in():
    md = HEAD + "Try this:\n\n```python\n# drop the nulls first\n## not a heading\ndf = df.dropna()\n```\n\nGood luck.\n"
    assert gpc.extract_comment_block(md) == (
        "Try this:\n\n```python\n# drop the nulls first\n## not a heading\n"
        "df = df.dropna()\n```\n\nGood luck.")


def test_blockquote_markers_are_still_stripped():
    md = HEAD + "> First line.\n>\n> Second line.\n\n# Grader notes\nx\n"
    assert gpc.extract_comment_block(md) == "First line.\n\nSecond line."


def test_no_block_gives_empty():
    assert gpc.extract_comment_block("# uid-1\n\n## Comment to student\n\nhi\n") == ""


def test_a_heading_with_a_tab_after_the_hashes_ends_it():
    md = HEAD + "Nice work.\n\n##\tGrader notes\nprivate\n"
    assert gpc.extract_comment_block(md) == "Nice work."


def test_heading_lines_inside_a_tilde_fence_stay_in():
    md = HEAD + "Try:\n\n~~~\n# a code comment\n~~~\n\n# Grader notes\nx\n"
    assert gpc.extract_comment_block(md) == "Try:\n\n~~~\n# a code comment\n~~~"


def test_a_block_heading_inside_a_fence_before_the_block_does_not_start_it():
    md = ("# uid-1\n\n```\n## Suggested Canvas Comment\nnot this\n```\n\n"
          "## Suggested Canvas Comment\n\nThis one.\n")
    assert gpc.extract_comment_block(md) == "This one."


def test_a_repeated_block_heading_is_dropped_and_the_text_kept():
    """The shared reader's rule since #681: the repeated heading line is never
    sent, and the comment carries on to the next other # or ## heading."""
    md = HEAD + "First part.\n\n## Suggested Canvas Comment\n\nSecond part.\n\n# Notes\nx\n"
    assert gpc.extract_comment_block(md) == "First part.\n\n\nSecond part."

"""#740: a code block in a comment closes the way Markdown closes it: on a fence of
the same character, at least as long as the opener, with nothing after it."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

from _comment_block import comment_block, unclosed_fence  # noqa: E402

FOUR = "````"


def test_a_four_backtick_block_keeps_a_three_backtick_line_inside_it():
    md = (f"## Comment to student\nTry this:\n{FOUR}md\n```python\n# drop the nulls first\n"
          f"```\n{FOUR}\nGood work.\n## Grader notes\nprivate\n")
    body = comment_block(md)
    assert "# drop the nulls first" in body and body.endswith("Good work.")
    assert "private" not in body


def test_a_line_with_words_after_the_fence_does_not_close_it():
    md = ("## Comment to student\nTry this:\n```python\nx = 1\n```python\n"
          "# still code\n```\nGood work.\n## Grader notes\nprivate\n")
    body = comment_block(md)
    assert "# still code" in body and body.endswith("Good work.") and "private" not in body


def test_a_shorter_fence_left_open_inside_a_longer_one_is_still_unclosed():
    md = f"## Comment to student\nNice.\n{FOUR}\nx = 1\n```\n# Grader notes\nprivate\n"
    assert comment_block(md) == "" and unclosed_fence(md) == ["# Grader notes"]


def test_a_tilde_block_closes_only_on_tildes():
    md = "## Comment to student\nNice.\n~~~\n```\n# code\n~~~\n## Grader notes\nprivate\n"
    assert comment_block(md) == "Nice.\n~~~\n```\n# code\n~~~"

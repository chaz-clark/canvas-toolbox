"""The `## Comment to student` block of a per-student feedback file: the one
reader for the review document (grader_consensus) and for what's sent to the
student (grader_push), so the instructor reviews exactly what's sent (#681).

The block runs from its heading to the next `#` or `##` heading. `###` and
deeper stay in it, and so does any line inside a fenced code block (``` or ~~~),
where `# drop the nulls first` is a code comment, not a heading.
grader_push_comments reads its `## Suggested Canvas Comment` block by the same
rule (`block_under`, #722)."""
from __future__ import annotations

import re
from collections.abc import Callable

_HEADING = "## comment to student"
# A `#` or `##` heading: a space or a tab after the hashes (#722 review).
_ENDS = re.compile(r"#{1,2}[ \t]")


def _is_comment_heading(s: str) -> bool:
    return s.lower().startswith(_HEADING)


def _split(md: str, is_heading: Callable[[str], bool] = _is_comment_heading
           ) -> tuple[str, list[str]]:
    """(the block's body, the `#`/`##` headings after it). `is_heading` is given
    each stripped line and says whether it's the block's own heading."""
    body: list[str] = []
    after: list[str] = []
    state = "before"            # before -> in -> after
    fence = ""
    for ln in md.splitlines():
        s = ln.strip()
        if fence:
            if s.startswith(fence):
                fence = ""
            if state == "in":
                body.append(ln)
            continue
        if s.startswith("```") or s.startswith("~~~"):
            fence = s[:3]
            if state == "in":
                body.append(ln)
            continue
        if is_heading(s):
            if state == "before":
                state = "in"
            continue            # a repeated heading is never part of the comment
        heading = bool(_ENDS.match(s))
        if state == "in" and heading:
            state = "after"
        if state == "in":
            body.append(ln)
        elif state == "after" and heading:
            after.append(s)
    return "\n".join(body).strip(), after


def comment_block(md: str) -> str:
    """The comment block's body, trimmed; '' if there is none."""
    return _split(md)[0]


def sections_after(md: str) -> list[str]:
    """The `#`/`##` headings after the comment block: sections not sent."""
    return _split(md)[1]


def block_under(md: str, is_heading: Callable[[str], bool]) -> str:
    """The body of the block under another heading (`is_heading` is given each
    stripped line), ended by the same rule as the comment block; '' if none."""
    return _split(md, is_heading)[0]

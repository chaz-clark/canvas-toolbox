"""The `## Comment to student` block of a per-student feedback file: the one
reader for the review document (grader_consensus) and for what's sent to the
student (grader_push), so the instructor reviews exactly what's sent (#681).

The block runs from its heading to the next `#` or `##` heading. `###` and
deeper stay in it, and so does any line inside a fenced code block (``` or ~~~),
where `# drop the nulls first` is a code comment, not a heading. A code block
ends the way Markdown ends one: a fence of the same character, at least as long
as the opening fence, with nothing after it (#740).
grader_push_comments reads its `## Suggested Canvas Comment` block by the same
rule (`block_under`, #722).

A code block opened in the comment and never closed would run to the end of the
file, so a `#`/`##` section after it (grader notes) would reach the student. Then
there's no comment at all, and `unclosed_fence` names those sections (#727)."""
from __future__ import annotations

import re
from collections.abc import Callable

_HEADING = "## comment to student"
# A `#` or `##` heading: a space or a tab after the hashes (#722 review).
_ENDS = re.compile(r"#{1,2}[ \t]")
# A `##` section heading (not `#`, which is usually a code comment), #745.
_SECTION = re.compile(r"##[ \t]")
# A code fence: three or more backticks or tildes (#740).
_FENCE = re.compile(r"`{3,}|~{3,}")


def _is_comment_heading(s: str) -> bool:
    return s.lower().startswith(_HEADING)


def _split(md: str, is_heading: Callable[[str], bool] = _is_comment_heading
           ) -> tuple[str, list[str], list[str], list[str]]:
    """(the block's body, the `#`/`##` headings after it, the headings an unclosed
    code block swallowed). `is_heading` is given each stripped line and says
    whether it's the block's own heading. When a code block opened in the comment
    is never closed and has `#`/`##` headings after it, the body is '' (#727): the
    comment would run into those sections, so nothing is sent. The same when a
    line in the block looked like its closing fence but had words after it (so it
    didn't close it) and a heading follows inside the block (#740 review). Last,
    the `##` lines inside code blocks of a comment that is sent (#745)."""
    body: list[str] = []
    after: list[str] = []
    state = "before"            # before -> in -> after
    fence = ""
    opened = 0                  # where in body the open code block started
    suspect = False             # a line in the block looked like its closing fence
    crossed: list[str] = []     # headings in a suspect block
    in_code: list[str] = []     # `##` lines inside code blocks in the comment
    for ln in md.splitlines():
        s = ln.strip()
        if fence:
            run = _FENCE.match(s)
            same = run is not None and run.group(0)[0] == fence[0] and len(run.group(0)) >= len(fence)
            if run is not None and same and s == run.group(0):
                fence, suspect = "", False
            elif same:
                suspect = True  # ```python where the block's closing fence was meant?
            elif suspect and state == "in" and _ENDS.match(s):
                crossed.append(s)
            if fence and state == "in" and _SECTION.match(s):
                in_code.append(s)
            if state == "in":
                body.append(ln)
            continue
        opener = _FENCE.match(s)
        if opener:
            fence = opener.group(0)
            if state == "in":
                opened = len(body)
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
    unclosed = ([ln.strip() for ln in body[opened + 1:] if _ENDS.match(ln.strip())]
                if fence and state == "in" else [])
    swallowed = list(dict.fromkeys(crossed + unclosed))
    sent = "" if swallowed else "\n".join(body).strip()
    return sent, after, swallowed, (in_code if sent else [])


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


def unclosed_fence(md: str, is_heading: Callable[[str], bool] = _is_comment_heading) -> list[str]:
    """The `#`/`##` headings a never-closed code block in the comment would swallow;
    [] if there's none. When there are, the comment isn't sent (#727)."""
    return _split(md, is_heading)[2]


def unclosed_note(swallowed: list[str]) -> str:
    """The instructor's sentence for a comment whose code block is never closed."""
    return (f"a code block in the comment isn't closed, so it would run into "
            f"{', '.join(swallowed)}. Close the code block and run again.")


def headings_in_code(md: str, is_heading: Callable[[str], bool] = _is_comment_heading) -> list[str]:
    """The `##` lines inside code blocks of a comment that will be sent (#745)."""
    return _split(md, is_heading)[3]


def heading_in_code_note(lines: list[str]) -> str:
    """The instructor's sentence when a code block in the comment holds a line
    that looks like a section heading: sent as written, so check it."""
    return (f"check before sending: a code block in the comment contains {', '.join(lines)}, "
            "which looks like a section heading. If the code block was meant to end before "
            "it, that section would go to the student as part of the comment.")

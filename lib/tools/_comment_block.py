"""The `## Comment to student` block of a per-student feedback file: the one
reader for the review document (grader_consensus) and for what's sent to the
student (grader_push), so the instructor reviews exactly what's sent (#681).

The block runs from its heading to the next `#` or `##` heading. `###` and
deeper stay in it, and so does any line inside a fenced code block (``` or ~~~),
where `# drop the nulls first` is a code comment, not a heading."""
from __future__ import annotations

_HEADING = "## comment to student"


def _split(md: str) -> tuple[str, list[str]]:
    """(the comment block's body, the `#`/`##` headings after it)."""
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
        if s.lower().startswith(_HEADING):
            if state == "before":
                state = "in"
            continue            # a repeated heading is never part of the comment
        heading = s.startswith("# ") or s.startswith("## ")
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

"""_disclosure_tags.py: the disclosure tags students see, in one place (#1163).

grader_push and the other comment tools add them; the safety hook (grade_guardian) says
in the approval which one will be added. Student-facing text. Standard library only: a
hook reads this.
"""
from __future__ import annotations

DISCLOSURE_TAGS = {
    # AI suggested the grade AND drafted the comment; the instructor reviewed both.
    "ai":     "— AI drafted, instructor reviewed",
    # A script computed the grade deterministically; the AI drafted the comment.
    # (The instructor's confirmation at the push gate is the "approved".)
    "hybrid": "— script graded, AI-drafted comment, instructor approved",
    # A script computed the grade; no AI in the comment (text from a template).
    "script": "— script graded, instructor reviewed",
    # The same three when the human who reviewed was a TA the instructor has
    # authorized to review (HG-5). The tag says who ACTUALLY reviewed: a TA's
    # review is never passed off as the instructor's.
    "ai-ta":     "— AI drafted, TA reviewed",
    "hybrid-ta": "— script graded, AI-drafted comment, TA approved",
    "script-ta": "— script graded, TA reviewed",
}
DEFAULT_DISCLOSURE = "ai"

# Not a tag: the instructor wrote these words, so nothing is added. Only for comments sent
# to named students (grader_push --roster-csv, grader_correct), only when asked for on that
# run, and never as a course's default: an AI-drafted comment always carries its tag.
INSTRUCTOR_WROTE = "instructor"
OWN_WORDS_CHOICES = sorted([*DISCLOSURE_TAGS, INSTRUCTOR_WROTE])


def has_tag(comment: str) -> bool:
    """The comment already ends with a tag, so it isn't the instructor's own words."""
    return (comment or "").rstrip().endswith(tuple(DISCLOSURE_TAGS.values()))


NOT_OWN_WORDS = ("⛔ --disclosure instructor is only for words the instructor wrote. At least one comment "
                 "comes from a feedback file or already ends with a disclosure tag, so it keeps its "
                 "tag. Nothing was sent.")


def shown(kind: str) -> str:
    """What the preview says about the tag, so the instructor approves it too."""
    if kind == INSTRUCTOR_WROTE:
        return ("No disclosure tag is added: students read these as the instructor's own words. "
                "That's right only if the instructor wrote them. A comment the AI drafted needs "
                "its tag.")
    return f"Disclosure tag on comments: {DISCLOSURE_TAGS[kind]!r} (--disclosure {kind})."

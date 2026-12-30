"""When a course opens and closes to students, from what Canvas returned (#932).

Canvas's rule (EnrollmentDateBuilder, L73): a section that limits students to its own dates
uses those; else a course that limits students to its dates uses those; else the term's.
A course's dates that don't limit students are shown in Canvas but close nothing. Pure."""
from __future__ import annotations

from datetime import datetime, timezone


def _dt(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value.replace("Z", "+00:00")) if value else None


def course_wide(course: dict) -> dict:
    """{"start", "end", "from"} for students whose section has no dates of its own.
    `course` is read with include[]=term."""
    if course.get("restrict_enrollments_to_course_dates"):
        return {"start": course.get("start_at"), "end": course.get("end_at"), "from": "the course's own dates"}
    term = course.get("term") or {}
    return {"start": term.get("start_at"), "end": term.get("end_at"),
            "from": f'the term "{term.get("name")}"' if term.get("name") else "the term"}


def own_sections(sections: list[dict]) -> list[dict]:
    """The sections that limit students to their own dates."""
    return [s for s in sections if s.get("restrict_enrollments_to_section_dates")]


def open_now(course: dict, dates: dict, now: datetime | None = None) -> bool:
    """Whether students can take part right now."""
    now = now or datetime.now(timezone.utc)
    start, end = _dt(dates["start"]), _dt(dates["end"])
    return (course.get("workflow_state") == "available" and not course.get("concluded")
            and (start is None or start <= now) and (end is None or now < end))

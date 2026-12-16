"""An item's Assign-to cards in plain words: the Everyone card, then every other (#894).

An assignment's own dates are the Everyone card; each override is another
Assign-to card (a section's, a group's, some students'). One card's dates are
never the class's (L39). Students are counted, never named or listed by user ID:
what this returns goes into the course folder, which can be in git.
"""
from __future__ import annotations

DATES = ("due_at", "unlock_at", "lock_at")


def override_who(o: dict, secs: dict) -> tuple[str, str]:
    """(kind, who in plain words) for one override; students are counted, never named.
    secs is {section id: (name, how many students)}."""
    if o.get("unassign_item"):
        return "unassigned", "unassigns the work for the students it covers"
    if o.get("course_section_id"):
        name, n = secs.get(int(o["course_section_id"]), (f"section {o['course_section_id']}", None))
        return "section", f'the section "{name}"' + (f" ({n} students)" if n is not None else "")
    if o.get("group_id"):
        return "group", f"a group (Canvas group {o['group_id']})"
    if o.get("course_id"):
        return "course", "everyone in the course"
    if "student_ids" in o:
        n = len(o.get("student_ids") or [])
        if not n:
            return "empty", "no students (an override with nobody in it)"
        return "students", f"{n} student{'' if n == 1 else 's'}"
    return "other", "students Canvas didn't describe"


def cards(a: dict, secs: dict) -> dict:
    """What the course folder records for one assignment (read with
    include[]=overrides): who the Everyone card is for, then each other card with
    only the dates it sets (a date it leaves out is the Everyone card's)."""
    other = []
    for o in a.get("overrides") or []:
        kind, who = override_who(o, secs)
        card: dict[str, object] = {"kind": kind, "who": who}
        if "student_ids" in o:
            card["students"] = len(o.get("student_ids") or [])
        card.update({k: o[k] for k in DATES if k in o})
        other.append(card)
    return {
        "everyone_card": ("only the students in the other cards get this work"
                          if a.get("only_visible_to_overrides")
                          else "every student not in another card gets the dates above"),
        "other_cards": other,
    }


def by_item(assignments: list[dict]) -> dict[tuple[str, int], dict]:
    """{("Assignment", id) / ("Quiz", quiz id) / ("Discussion", topic id): assignment},
    so a module item finds its assignment."""
    out: dict[tuple[str, int], dict] = {}
    for a in assignments:
        out[("Assignment", int(a["id"]))] = a
        if a.get("quiz_id"):
            out[("Quiz", int(a["quiz_id"]))] = a
        topic = (a.get("discussion_topic") or {}).get("id")
        if topic:
            out[("Discussion", int(topic))] = a
    return out

"""An item's Assign-to cards in plain words: the Everyone card, then every other (#894).

An assignment's own dates are the Everyone card; each override is another
Assign-to card (a section's, a group's, some students'). One card's dates are
never the class's (L39). Students are counted, never named or listed by user ID:
what this returns goes into the course folder, which can be in git.
"""
from __future__ import annotations

DATES = ("due_at", "unlock_at", "lock_at")
ONLY_OTHER_CARDS = "only the students in the other Assign-to cards get this work"


def _n(n) -> str:
    return f" ({n} student{'' if n == 1 else 's'})" if n is not None else ""


def override_who(o: dict, secs: dict, groups: dict | None = None) -> tuple[str, str]:
    """(kind, who in plain words) for one override; students are counted, never named.
    secs is {section id: (name, how many students)}; groups {group id: how many}."""
    if o.get("unassign_item"):
        return "unassigned", "unassigns the work for the students it covers"
    if o.get("course_section_id"):
        name, n = secs.get(int(o["course_section_id"]), (f"section {o['course_section_id']}", None))
        return "section", f'the section "{name}"' + _n(n)
    if o.get("group_id"):
        # no id or name: a one-student group's points to a student
        return "group", "a group" + _n((groups or {}).get(int(o["group_id"])))
    if o.get("course_id"):
        return "course", "everyone in the course"
    if "student_ids" in o:
        n = len(o.get("student_ids") or [])
        if not n:
            return "empty", "no students (an override with nobody in it)"
        return "students", f"{n} student{'' if n == 1 else 's'}"
    return "other", "students Canvas didn't describe"


def count(o: dict, secs: dict, groups: dict | None = None):
    """How many students one override covers; None when not known."""
    if "student_ids" in o:
        return len(o.get("student_ids") or [])
    if o.get("course_section_id"):
        return secs.get(int(o["course_section_id"]), ("", None))[1]
    if o.get("group_id"):
        return (groups or {}).get(int(o["group_id"]))
    return None


def covers_everyone(a: dict, secs: dict) -> bool:
    """True when every student is in another Assign-to card (a whole-course card,
    or a card for every section), so the item's own dates apply to no one."""
    overrides = a.get("overrides") or []
    if any(o.get("course_id") for o in overrides):
        return True
    covered = {int(o["course_section_id"]) for o in overrides if o.get("course_section_id")}
    return bool(secs) and set(secs) <= covered


def cards(a: dict, secs: dict, groups: dict | None = None) -> dict:
    """What the course folder records for one assignment (read with
    include[]=overrides): who the Everyone card is for and its dates, then each
    other Assign-to card with only the dates it sets (a date it leaves out is the
    Everyone card's; a date set to null is none)."""
    other = []
    for o in a.get("overrides") or []:
        kind, who = override_who(o, secs, groups)
        card: dict[str, object] = {"kind": kind, "who": who}
        n = count(o, secs, groups)
        if n is not None:
            card["students"] = n
        card.update({k: o[k] for k in DATES if k in o})
        other.append(card)
    return {
        "everyone_card": (
            ONLY_OTHER_CARDS
            if a.get("only_visible_to_overrides")
            else "every student is in another Assign-to card, so these dates apply to no one"
            if covers_everyone(a, secs)
            else "every student not in another Assign-to card gets these dates"),
        # the item's own dates, read as the Everyone card's (L39); a graded
        # discussion's file has no dates of its own, so they're here too
        "everyone_card_dates": {k: a.get(k) for k in DATES},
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


def hidden(item: dict) -> bool | None:
    """Whether the course folder's file for an item says it's hidden work (assigned only
    through its other Assign-to cards, or to no one); None when it doesn't record that."""
    recorded = item.get("assign_to")
    return recorded.get("everyone_card") == ONLY_OTHER_CARDS if isinstance(recorded, dict) else None

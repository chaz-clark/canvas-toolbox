#!/usr/bin/env python3
"""Assign the Blueprint's hidden work to no one in its Course Sections (#1128, part B).

The first time Canvas updates a Course Section from the Blueprint, it assigns work that's
assigned to no one in the Blueprint to everyone there (L70). This sets it back, in each Course
Section, before the work is published in the Blueprint. Later updates keep it.

    (nothing)                 every item assigned to no one in the Blueprint
    --title "Exact title"     only this one (repeatable)
    --section S1              only this Course Section, by its name or ID in this folder's
                              settings (repeatable). Without it: every S1_COURSE_ID, S2_COURSE_ID…

Preview by default. It prints the --plan code that --apply needs, so what runs is what was
previewed. Each item is read back.

A Blueprint's Course Section is otherwise closed to changes from here. This way through is
narrow: this one setting, on items the Blueprint assigns to no one, in a Course Section named in
this folder's settings and attached to this Blueprint. It never changes an Assign-to card: an
item with one is named (students are counted, never named) and left as it is. So is an item
that's published there and has student work, or is a New Quiz.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import sys

try:
    from _env_loader import force_utf8_console, load_env
    load_env()
except ImportError:  # pragma: no cover
    def force_utf8_console() -> None:
        pass

import _course_items as ci
import blueprint_copy as bc
import blueprint_publish as bp
import canvas_course_guard as guard
from __toolbox_version__ import __version__
from _course_items import CantRead, Course
from _write_flag import add_write_flag


def _sections() -> dict:
    """{"S1": course ID} from this folder's settings."""
    found = ((re.fullmatch(r"(S\d+)_COURSE_ID", k), v.strip()) for k, v in os.environ.items())
    return dict(sorted(((m[1], v) for m, v in found if m and v), key=lambda x: int(x[0][1:])))


def _cards(details: dict) -> str:
    """The item's Assign-to cards in words, a module's included; "" when it has none."""
    cards = details.get("overrides") or []
    students = {s for c in cards for s in c.get("student_ids") or []}
    whole = sum(not c.get("student_ids") for c in cards)
    parts = [f"{len(students)} student{'s' if len(students) != 1 else ''}"] if students else []
    parts += [f"{whole} whole section{'s' if whole != 1 else ''} or group{'s' if whole != 1 else ''}"] if whole else []
    module = ", from its module" if any(c.get("context_module_id") for c in cards) else ""
    return f"Assign-to cards for {' and '.join(parts)}{module}" if cards else ""


def _who(course: Course, kind: str, ident: str) -> tuple:
    """(whether it isn't assigned to Everyone, its cards in words)."""
    item = course.items[kind][ident]
    ref = item["url"] if kind == "pages" else ident
    details = course.read(f"/courses/{course.id}/{kind}/{ref}/date_details")
    limited = bool(details.get("only_visible_to_overrides")) and not details.get("visible_to_everyone")
    if kind == "quizzes":  # held by its assignment alone, saving the quiz assigns it to everyone (L67)
        limited = limited and bool(item.get("only_visible_to_overrides"))
    return limited, _cards(details)


class Plan:
    def __init__(self, blueprint: Course, sections: dict, titles: list):
        """`sections` is {"S1 (Name)": Course}."""
        self.b, self.sections = blueprint, sections
        self.go: list = []       # (section, kind, id there)
        self.lines: list = []    # what each of those is now
        self.already: list = []
        self.carded: list = []   # not assigned to Everyone, but some students have a card
        self.left: list = []     # may still be assigned to Everyone
        wanted = []
        for title in titles:
            found = [(k, i) for k in ci.KINDS for i in bp._twins(blueprint, k, title.strip())]
            if len(found) != 1:
                raise bc.Stop(f"the Blueprint has {len(found) or 'no'} item{'s' if len(found) > 1 else ''} titled {title!r}")
            if not blueprint.hidden(*found[0]):
                raise bc.Stop(f"{title!r} is assigned to everyone in the Blueprint, so it isn't hidden work")
            wanted += found
        for kind, ident in dict.fromkeys(wanted) if titles else [
                (k, i) for k in ci.KINDS for i in blueprint.items[k] if blueprint.hidden(k, i)]:
            title = blueprint.title(kind, ident)
            named = f"{title} ({ci.WORDS[kind]})"
            cards = _who(blueprint, kind, ident)[1]
            for label, there in sections.items():
                self._sort(label, there, kind, title, f"{label}: {named}", len(bp._twins(blueprint, kind, title)), cards)

    def _sort(self, label: str, there: Course, kind: str, title: str, named: str, in_blueprint: int, bp_cards: str) -> None:
        same = bp._twins(there, kind, title)
        found = [i for i in same if there.items[kind][i].get("is_master_course_child_content")]  # not the section's own
        if len(found) != 1 or in_blueprint != 1:
            own = ". The one there with this title didn't come from the Blueprint" if same else ""
            self.left.append(f"{named}: " + (f"it isn't there yet. Update the Course Section first{own}" if not found else
                                             "more than one has this title, so which is which isn't certain"))
            return
        limited, cards = _who(there, kind, found[0])
        published = bp._published(there, kind, found[0])
        if limited:
            self.carded.append(f"{named}: {cards}") if cards else self.already.append(named)
        elif cards:
            self.left.append(f"{named}: it has {cards}. In Canvas, in its Assign to, remove \"Everyone\" and leave the cards")
        elif bp_cards:
            self.left.append(f"{named}: it has {bp_cards} in the Blueprint, so it isn't assigned to no one there. Set who gets it "
                             "in Canvas, in its Assign to")
        elif published and there.new_quiz(kind, found[0]):
            self.left.append(f"{named}: it's a New Quiz published there, and Canvas may not say when a student has started one. "
                             "If no one has, unpublish it there first, or remove \"Everyone\" in its Assign to")
        elif published and (why := bp._cant_unpublish(there, kind, found[0])):
            self.left.append(f"{named}: " + (why if "home page" in why else
                                             "it's published there and has student work, or Canvas can't rule that out"))
        else:
            self.go.append((label, kind, found[0]))
            self.lines.append(f"{named}: " + ("⚠ published, so its students can see it now" if published else "unpublished"))

    def code(self) -> str:
        parts = [self.b.id, *(f"{self.sections[s].id} {k} {i}" for s, k, i in self.go), *self.lines, *self.carded, *self.left]
        return hashlib.sha256("\n".join(parts).encode()).hexdigest()[:8]

    def show(self) -> None:
        def part(head: str, rows: list) -> None:
            if rows:
                print(f"\n{head}")
                for r in rows:
                    print(f"  - {r}")
        print(f"Work the Blueprint (course {self.b.id}) assigns to no one, in: {', '.join(self.sections)}.\n"
              f"{len(self.go)} to assign to no one, {len(self.already)} already are.")
        part("Now assigned to everyone, will be assigned to no one:", self.lines)
        part("Not assigned to Everyone, but these students can see it. Left as it is:", self.carded)
        part("⚠ Left as they are, so students may see them once they're published:", self.left)


def _change(course: Course, kind: str, ident: str) -> str:
    base, setting = f"/courses/{course.id}", {"only_visible_to_overrides": True}
    graded = course.assignment(kind, ident)
    if kind == "quizzes":
        return bc._send("PUT", f"{base}/quizzes/{ident}", {"quiz": setting}).get("error", "")
    if graded:
        return bc._send("PUT", f"{base}/assignments/{graded['id']}", {"assignment": setting}).get("error", "")
    ref = course.items[kind][ident]["url"] if kind == "pages" else ident
    return bc._send("PUT", f"{base}/{kind}/{ref}/date_details", setting).get("error", "")


def _wrong(before: Course, after: Course, kind: str, ident: str) -> str:
    if ident not in after.items[kind]:
        return "it isn't in the Course Section now"
    limited, cards = _who(after, kind, ident)
    out = [] if limited else ["it's still assigned to EVERYONE"]
    out += [f"it has {cards} now"] if cards else []
    if bp._published(before, kind, ident) != bp._published(after, kind, ident):
        out.append("whether it's published changed")
    return "; ".join(out)


def apply(plan: Plan) -> int:
    errors: dict = {}
    in_a_row = 0
    for item in plan.go:
        if in_a_row >= bp.NO_ANSWER_LIMIT:
            errors[item] = "Not tried, because Canvas stopped answering"
            continue
        errors[item] = _change(plan.sections[item[0]], *item[1:])
        in_a_row = in_a_row + 1 if errors[item].startswith("Unsure") else 0
    print("\nRead back from the Course Sections:")
    bad, after = 0, {}  # type: int, dict
    for item in plan.go:
        label, kind, ident = item
        before = plan.sections[label]
        try:
            if label not in after:
                after[label] = Course(bc._read, before.id, modules=False)
            why, word = _wrong(before, after[label], kind, ident), "Not done"
        except CantRead as exc:
            why, word = f"{exc}, so it couldn't be read back", "Unsure"
        bad += bool(why)
        why = "; ".join(x for x in (why, errors[item]) if x) if why else ""
        print(f"  {word if why else 'Done'}: {label}: {before.title(kind, ident)} ({ci.WORDS[kind]})" + (f": {why}" if why else ""))
    print(f"\n{len(plan.go) - bad} of {len(plan.go)} are assigned to no one now.")
    return bad


def _next(plan: Plan, bad: int, others: list, titles: list) -> None:
    if others:
        print(f"\n⚠ Not looked at: {len(others)} more Course Section(s) get updates from this Blueprint: {', '.join(others)}. "
              "Do the same there before this work is published in the Blueprint.")
    if bad or plan.left:
        print("\nDon't publish this work in the Blueprint yet: see what isn't right above.")
    elif not (plan.go or plan.already or plan.carded):
        print("\nThe Blueprint has no hidden work. If you expected some, check in Canvas who it's assigned to in the Blueprint "
              "before anything is published.")
    elif not others:
        if plan.carded:
            print("\n⚠ First check with the instructor that the students on the Assign-to cards above should see that work: "
                  "they will once it's published.")
        which = " ".join(f'--title "{t.strip()}"' for t in titles) or "--assigned-to-no-one"
        print(f"\nNext: publish this work in the Blueprint (blueprint_publish.py --publish {which}), then update the Course "
              "Sections in Canvas.")


def main(argv: list[str] | None = None) -> int:
    force_utf8_console()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
                                 allow_abbrev=False)
    ap.add_argument("--version", action="version", version=f"canvas-toolbox {__version__}")
    ap.add_argument("--title", action="append", default=[], help="an item's exact title in the Blueprint (repeatable)")
    ap.add_argument("--section", action="append", default=[],
                    help="a Course Section in this folder's settings: S1, or its course ID (repeatable)")
    add_write_flag(ap, "--apply", action="store_true", help="change what the preview showed, and read it back")
    ap.add_argument("--plan", default="", help="with --apply: the code the preview printed")
    args = ap.parse_args(argv)
    if args.apply and not args.plan:
        ap.error("--apply needs --plan with the code the preview printed")
    blueprint, named = os.environ.get("BLUEPRINT_COURSE_ID", "").strip(), _sections()
    if not (bc.BASE_URL and bc.TOKEN and blueprint and named):
        print("⛔ Not tried. This folder's settings need a Canvas connection, a Blueprint and at least one Course Section.",
              file=sys.stderr)
        return 2
    picked = {k: v for k, v in named.items() if not args.section or {k, v} & {s.strip().upper() for s in args.section}}
    unknown = [s for s in args.section if s.strip().upper() not in {*named, *named.values()}]
    if unknown:
        print(f"⛔ Not tried: {', '.join(unknown)} isn't a Course Section in this folder's settings.", file=sys.stderr)
        return 2
    head = {"Authorization": f"Bearer {bc.TOKEN}"}
    guard.enforce(base_url=bc.BASE_URL, headers=head, course_id=blueprint, mode="read", label="Blueprint")
    try:
        attached = {str(c["id"]): c.get("name") or "" for c in
                    bc._read(f"/courses/{blueprint}/blueprint_templates/default/associated_courses")}
        if strangers := [f"{k} (course {v})" for k, v in picked.items() if v not in attached]:
            raise bc.Stop(f"{', '.join(strangers)} doesn't get updates from this Blueprint. Choose the others with --section")
        for label, cid in picked.items():
            guard.enforce(base_url=bc.BASE_URL, headers=head, course_id=cid, mode="write" if args.apply else "read",
                          label=f"Course Section {label}", hide_only=True)
        sections = {f"{k} ({attached[v]})": Course(bc._read, v, modules=False) for k, v in picked.items()}
        plan = Plan(Course(bc._read, blueprint, modules=False), sections, args.title)
        plan.show()
    except (bc.Stop, CantRead) as exc:
        print(f"⛔ Not tried: {exc}. Nothing was changed.", file=sys.stderr)
        return 2
    others = [f"{name} (course {cid})" for cid, name in attached.items() if cid not in picked.values()]
    if not plan.go:
        print("\nNothing to change.")
        _next(plan, 0, others, args.title)
        return 0
    if not args.apply:
        print(f"\nPreview only. To do exactly this, run it again with --apply --plan {plan.code()}")
        return 0
    if args.plan != plan.code():
        print("⛔ Not tried: this isn't what was previewed, because a course or the choice changed since. Nothing was "
              "changed. Show the instructor this new list, and ask again.", file=sys.stderr)
        return 2
    bad = apply(plan)
    _next(plan, bad, others, args.title)
    return 1 if bad else 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())

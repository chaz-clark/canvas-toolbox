#!/usr/bin/env python3
"""Unpublish chosen items in the Blueprint, and publish them again later (#1128).

For work assigned to no one, such as a reserve quiz. The first time Canvas updates a Course
Section from the Blueprint, it assigns that work to everyone there, unless it's unpublished
(L70). So: unpublish it here, update the Course Sections, assign it to no one in each Course
Section, publish it here, and update the Course Sections again.

    --unpublish or --publish, with
    --title "Exact title"     (repeatable), or
    --assigned-to-no-one      every item assigned to no one, or only through its Assign-to cards

Preview by default. It prints the --plan code that --apply needs, so what runs is what was
previewed. Each item and its place in the modules is read back, and must still be assigned to
no one. An item with student work, and the home page, can't be unpublished and are left alone.

Only the Blueprint changes (BLUEPRINT_COURSE_ID). The Master, the course folder and the Course
Sections stay as they are. `blueprint_sync.py --update` and `blueprint_copy.py` leave an item
unpublished when it's unpublished and assigned to no one in the Blueprint.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import sys

try:
    from _env_loader import force_utf8_console, load_env
    load_env()
except ImportError:  # pragma: no cover
    def force_utf8_console() -> None:
        pass

import _course_items as ci
import blueprint_copy as bc
import canvas_course_guard as guard
from __toolbox_version__ import __version__
from _course_items import CantRead, Course
from _write_flag import add_write_flag

NO_ANSWER_LIMIT = 3  # changes in a row without an answer, as in the other tools (#606)


def _cant_unpublish(course: Course, kind: str, ident: str) -> str:
    """Why Canvas or this tool won't unpublish it; "" when it can be."""
    item, graded = course.items[kind][ident], course.assignment(kind, ident)
    if item.get("front_page"):
        return "it's the home page"
    if graded.get("has_submitted_submissions"):
        return "it has student work"
    if any(x.get(k) is False for x in (item, graded) for k in ("unpublishable", "can_unpublish")):
        return "Canvas doesn't allow it, usually because it has student work"
    return ""


def _published(course: Course, kind: str, ident: str) -> bool:
    return bool(course.items[kind][ident].get("published"))


def _twins(course: Course, kind: str, title: str) -> list:
    return [i for i in course.items[kind] if course.title(kind, i) == title]


class Plan:
    def __init__(self, blueprint: Course, master: Course, publish: bool, titles: list, every: bool):
        self.b, self.publish = blueprint, publish
        self.go: list = []
        self.already: list = []
        self.left: list = []
        self.back: list = []  # the next Blueprint update publishes these again
        chosen: list = []
        for title in titles:
            found = [(k, i) for k in ci.KINDS for i in _twins(blueprint, k, title.strip())]
            if len(found) != 1:
                raise bc.Stop(f"the Blueprint has {len(found) or 'no'} item{'s' if len(found) > 1 else ''} titled {title!r}")
            chosen += found
        if every:
            chosen += [(k, i) for k in ci.KINDS for i in blueprint.items[k] if blueprint.hidden(k, i)]
        for kind, ident in dict.fromkeys(chosen):
            title = blueprint.title(kind, ident)
            named = f"{title} ({ci.WORDS[kind]})"
            in_master = [_published(master, kind, i) for i in _twins(master, kind, title)]
            if _published(blueprint, kind, ident) == publish:
                self.already.append(named)
            elif not publish and (why := _cant_unpublish(blueprint, kind, ident)):
                self.left.append(f"{named}: {why}")
            elif publish and title not in [t.strip() for t in titles] and in_master != [True]:
                self.left.append(f"{named}: it isn't published in the Master either. Name it with --title to publish it")
            else:
                self.go.append((kind, ident))
                if not publish and not blueprint.hidden(kind, ident) and True in in_master:
                    self.back.append(named)

    def line(self, kind: str, ident: str) -> str:
        who = "assigned to no one, or only through Assign-to cards" if self.b.hidden(kind, ident) else "assigned to everyone"
        where = ", ".join(repr(m.get("name")) for m, _ in self.b.places(kind, ident)) or "no module"
        return f"{self.b.title(kind, ident)} ({ci.WORDS[kind]}, {where}): {who}"

    def code(self) -> str:
        parts = [self.b.id, str(self.publish), *(f"{k} {i} {self.line(k, i)}" for k, i in self.go)]
        return hashlib.sha256("\n".join(parts).encode()).hexdigest()[:8]

    def show(self) -> None:
        def section(head: str, rows: list) -> None:
            if rows:
                print(f"\n{head}")
                for r in rows:
                    print(f"  - {r}")
        word = "publish" if self.publish else "unpublish"
        print(f"Blueprint (course {self.b.id}): {len(self.go)} item(s) to {word}, {len(self.already)} already {word}ed.")
        section(f"Will be {word}ed:", [self.line(*x) for x in self.go])
        section("Left as they are:", self.left)
        section("⚠ Published in the Master and assigned to everyone, so the next Blueprint update from the course folder "
                "publishes these again:", self.back)
        hidden = [self.b.title(*x) for x in self.go if self.b.hidden(*x)]
        if self.publish and hidden:
            print("\n⚠ First make sure these are assigned to no one in EVERY Course Section. In one where they aren't, the "
                  f"next update shows them to everyone: {', '.join(hidden)}.")


def _change(course: Course, kind: str, ident: str, publish: bool) -> str:
    item = course.items[kind][ident]
    ref = item["url"] if kind == "pages" else ident
    body: dict = {"published": publish}
    if kind in ("assignments", "quizzes") and course.hidden(kind, ident):
        body["only_visible_to_overrides"] = True  # saving a quiz can assign it to everyone (L67)
    word = {"assignments": "assignment", "quizzes": "quiz", "pages": "wiki_page"}.get(kind)
    return bc._send("PUT", f"/courses/{course.id}/{kind}/{ref}", {word: body} if word else body).get("error", "")


def _wrong(before: Course, after: Course, kind: str, ident: str, publish: bool) -> list:
    """What isn't as it should be, read back from Canvas."""
    if ident not in after.items[kind]:
        return ["it isn't in the Blueprint now"]
    out = []
    if _published(after, kind, ident) != publish:
        out.append(f"it's still {'un' if publish else ''}published")
    out += [f"it shows as {'un' if publish else ''}published in module {m.get('name')!r}"
            for m, i in after.places(kind, ident) if bool(i.get("published")) != publish]
    if before.hidden(kind, ident) and not after.hidden(kind, ident):
        out.append("it's assigned to EVERYONE now. Set it back in Canvas, in Assign to")
    return out


def apply(plan: Plan) -> int:
    errors: dict = {}
    in_a_row = 0
    for item in plan.go:
        if in_a_row >= NO_ANSWER_LIMIT:
            errors[item] = "Not tried, because Canvas stopped answering"
            continue
        errors[item] = _change(plan.b, item[0], item[1], plan.publish)
        in_a_row = in_a_row + 1 if errors[item].startswith("Unsure") else 0
    try:
        after = Course(bc._read, plan.b.id)
        wrong = {item: _wrong(plan.b, after, item[0], item[1], plan.publish) for item in plan.go}
    except CantRead as exc:
        print(f"\nUnsure: {exc}, so nothing could be read back. Preview again to see how each item is now.", file=sys.stderr)
        return 1
    print("\nRead back from the Blueprint:")
    for item in plan.go:
        why = "; ".join(wrong[item] + ([errors[item]] if wrong[item] and errors[item] else []))
        print(f"  {'Not done' if why else 'Done'}: {plan.b.title(*item)} ({ci.WORDS[item[0]]})" + (f": {why}" if why else ""))
    bad = sum(map(bool, wrong.values()))
    print(f"\n{len(plan.go) - bad} of {len(plan.go)} item(s) are {'' if plan.publish else 'un'}published in the Blueprint.")
    if not plan.publish and not bad:
        print("Next: update the Course Sections in Canvas, assign these items to no one in each Course Section "
              "(blueprint_section_hide.py), then publish them here with --publish and update the Course Sections again.")
    print("Nothing was sent to the Course Sections.")
    return 1 if bad else 0


def main(argv: list[str] | None = None) -> int:
    force_utf8_console()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
                                 allow_abbrev=False)
    ap.add_argument("--version", action="version", version=f"canvas-toolbox {__version__}")
    which = ap.add_mutually_exclusive_group(required=True)
    which.add_argument("--unpublish", action="store_true", help="choose unpublishing; changes only with --apply")
    which.add_argument("--publish", action="store_true", help="choose publishing; changes only with --apply")
    ap.add_argument("--title", action="append", default=[], help="an item's exact title in the Blueprint (repeatable)")
    ap.add_argument("--assigned-to-no-one", action="store_true",
                    help="every item assigned to no one, or only through its Assign-to cards")
    add_write_flag(ap, "--apply", action="store_true", help="change what the preview showed, and read it back")
    ap.add_argument("--plan", default="", help="with --apply: the code the preview printed")
    ap.add_argument("--allow-enrolled", action="store_true",
                    help="change a course with students: after a plain yes to the "
                         "question the preview prints, for this change only")
    args = ap.parse_args(argv)
    if not (args.title or args.assigned_to_no_one):
        ap.error("choose items with --title or --assigned-to-no-one")
    if args.apply and not args.plan:
        ap.error("--apply needs --plan with the code the preview printed")
    master, blueprint = (os.environ.get(k, "").strip() for k in ("MASTER_COURSE_ID", "BLUEPRINT_COURSE_ID"))
    if not (bc.BASE_URL and bc.TOKEN and master and blueprint) or master == blueprint:
        print("⛔ Not tried. This folder's settings need a Canvas connection, a Master and a different Blueprint.",
              file=sys.stderr)
        return 2
    head = {"Authorization": f"Bearer {bc.TOKEN}"}
    guard.enforce(base_url=bc.BASE_URL, headers=head, course_id=master, mode="read", label="Master")
    guard.enforce(base_url=bc.BASE_URL, headers=head, course_id=blueprint, mode="write" if args.apply else "preview",
                  allow_override=args.allow_enrolled, label="Blueprint")
    try:
        plan = Plan(Course(bc._read, blueprint), Course(bc._read, master), args.publish, args.title, args.assigned_to_no_one)
        plan.show()
    except (bc.Stop, CantRead) as exc:
        print(f"⛔ Not tried: {exc}. Nothing was changed.", file=sys.stderr)
        return 2
    if not plan.go:
        print("\nNothing to change.")
        return 0
    if not args.apply:
        print(f"\nPreview only. To do exactly this, run it again with --apply --plan {plan.code()}")
        return 0
    if args.plan != plan.code():
        print("⛔ Not tried: this isn't what was previewed, because the Blueprint or the choice changed since. Nothing was "
              "changed. Show the instructor this new list, and ask again.", file=sys.stderr)
        return 2
    return apply(plan)


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())

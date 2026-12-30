#!/usr/bin/env python3
"""Give hidden retake quizzes to chosen students in a Blueprint's Course Section (#1132).

    --section S1                      the Course Section, by its name or ID in this folder's settings
    --title "Exact title"             one Classic Quiz, with
    --student-id 900001               the students who get it: Canvas user IDs (repeatable)
    --available-from, --due, --until  other dates for them (2027-02-16 or "2027-02-16 17:00", in the
                                      course's time zone). Without these: the quiz's own dates.
    --file plan.csv                   instead of --title: several quizzes in one plan. Columns: title,
                                      student_id, and if needed available_from, due, until. A row
                                      for each student.
    --remove                          take the quiz back from these students instead

Preview by default. It prints the --plan code that --apply needs, so what runs is what was
previewed. If anything in the plan can't be done, nothing in it is.

For each quiz, in this order: add the students' Assign-to card, read back that they're on it and
the quiz isn't assigned to Everyone, and only then publish it and read that back. It stops at the
first quiz that isn't right. Running it again sends only what's missing.

A Blueprint's Course Section is otherwise closed to changes from here. This way through is narrow:
Assign-to cards for named students, and publishing, on a quiz that came from this Blueprint and
isn't assigned to Everyone. Cards already there stay as they are. A quiz a student has started is
never taken back. Students are counted and shown by user ID, never named.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import os
import sys
import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

try:
    from _env_loader import force_utf8_console, load_env
    load_env()
except ImportError:  # pragma: no cover
    def force_utf8_console() -> None:
        pass

import blueprint_copy as bc
import blueprint_section_hide as hide
import canvas_course_guard as guard
from __toolbox_version__ import __version__
from _course_items import CantRead
from _write_flag import add_write_flag
from assign_to_dates import LABEL, READ_AGAIN, _dt, _same, parse_when
from assign_to_report import _when

DATES = {"unlock_at": "available_from", "due_at": "due", "lock_at": "until"}  # Canvas's word: ours
CARD_LOCKS = {"due_dates", "availability_dates"}  # locked in the Blueprint, an update deletes the cards (L71)


def _students(ids) -> str:
    ids = sorted(ids, key=int)
    return f"{len(ids)} student{'s' if len(ids) != 1 else ''} (user_id {', '.join(ids)})"


class Quiz:
    """One quiz in the Course Section, as Canvas has it now, and what the plan does to it."""

    def __init__(self, course: str, row: dict):
        self.base, self.id, self.title = f"/courses/{course}", str(row["id"]), str(row.get("title") or "").strip()
        self.assignment = row.get("assignment_id")
        self.wanted: dict = {}    # student: the dates asked for
        self.steps: list = []     # what will be sent, in words
        self.notes: list = []
        self.read()

    def read(self) -> None:
        self.row = bc._read(f"{self.base}/quizzes/{self.id}")
        details = bc._read(f"{self.base}/quizzes/{self.id}/date_details")
        self.limited = (bool(details.get("only_visible_to_overrides")) and not details.get("visible_to_everyone")
                        and bool(self.row.get("only_visible_to_overrides")))
        self.published = bool(self.row.get("published"))
        cards = details.get("overrides") or []
        self.cards = {c["id"]: c for c in cards if not c.get("context_module_id")}
        self.from_module = [c for c in cards if c.get("context_module_id")]
        self.whole = [c for c in cards if not c.get("student_ids")]

    def read_after(self, said: str, right) -> None:
        """Read it back. After no answer, a change can land late: look again (#445)."""
        self.read()
        for wait in READ_AGAIN if said.startswith("Unsure") else ():
            if right():
                return
            time.sleep(wait)
            self.read()

    def card_of(self, student: str) -> dict | None:
        return next((c for c in self.cards.values() if student in map(str, c.get("student_ids") or [])), None)

    def dates(self, student: str) -> dict:
        return {k: self.wanted[student].get(k) or self.row.get(k) for k in DATES}

    def missing(self) -> list:
        return [s for s in self.wanted if not self.card_of(s)]

    def groups(self, students: list) -> list:
        """[(dates, students)]: one card for those with the same dates."""
        out: list = []
        for s in students:
            same = next((g for g in out if g[0] == self.dates(s)), None)
            same[1].append(s) if same else out.append((self.dates(s), [s]))
        return out

    def who(self) -> str:
        return hide._cards({"overrides": [*self.cards.values(), *self.from_module]}) or "no one"


def _started(quiz: Quiz) -> set:
    """The students who have started it, or have anything recorded for it."""
    out, page = set(), 1
    while rows := bc._read(f"{quiz.base}/quizzes/{quiz.id}/submissions?page={page}").get("quiz_submissions"):
        out |= {str(r["user_id"]) for r in rows if r.get("workflow_state") != "settings_only"}  # that's extra time only
        page += 1
    for s in set(quiz.wanted) - out:
        sub = bc._read(f"{quiz.base}/assignments/{quiz.assignment}/submissions/{s}")
        if sub.get("submitted_at") or sub.get("attempt") or sub.get("score") is not None or sub.get("excused"):
            out.add(s)
    return out


def _say_dates(dates: dict, tz: ZoneInfo | None) -> str:
    return ", ".join(f"{LABEL[k]} {_when(v, tz)}" for k, v in dates.items() if v) or "no dates"


class Plan:
    def __init__(self, section: str, blueprint: str, rows: list, remove: bool, tz: ZoneInfo | None):
        """`rows` are (title, student, {Canvas's date field: value})."""
        self.section, self.remove, self.tz = section, remove, tz
        self.quizzes: list = []
        self.problems: list = []
        there = [q for q in bc._read(f"/courses/{section}/quizzes") if q.get("is_master_course_child_content")]
        above = {str(q.get("title") or "").strip(): q for q in bc._read(f"/courses/{blueprint}/quizzes")}
        enrolled = {str(e["user_id"]) for e in
                    bc._read(f"/courses/{section}/enrollments?type[]=StudentEnrollment&state[]=active&state[]=invited")}
        for title in dict.fromkeys(t for t, _, _ in rows):
            found = [q for q in there if str(q.get("title") or "").strip() == title]
            if len(found) != 1:
                self.problems.append(f"{title}: the Course Section has {len(found) or 'no'} Classic Quiz"
                                     f"{'zes' if len(found) > 1 else ''} from the Blueprint with this title")
                continue
            if not found[0].get("assignment_id"):
                self.problems.append(f"{title}: it's an ungraded quiz, which this can't give to chosen students")
                continue
            quiz = Quiz(section, found[0])
            for _, student, dates in (r for r in rows if r[0] == title):
                if quiz.wanted.setdefault(student, dates) != dates:
                    self.problems.append(f"{title}: user_id {student} is in the plan twice, with different dates")
            if not remove and (out := set(quiz.wanted) - enrolled):
                self.problems.append(f"{title}: not enrolled as students in this Course Section: {_students(out)}")
            self.quizzes.append(quiz)
            (self._take_back if remove else self._give)(quiz)
            locks = {k for q in (found[0], above.get(title) or {}) for k, v in (q.get("master_course_restrictions") or {}).items() if v}
            if not remove and locks & CARD_LOCKS:
                quiz.notes.append("⚠ its dates are locked in the Blueprint. If the quiz is edited there, the next update takes "
                                  "EVERY Assign-to card off it here, these students' too. Unlock its due and availability dates in the Blueprint, or run "
                                  "this again after each update")

    def _give(self, quiz: Quiz) -> None:
        bad = self.problems
        if not quiz.limited:
            bad.append(f"{quiz.title}: it's assigned to everyone here. Hide it first (blueprint_section_hide.py)")
        if quiz.whole and not quiz.published:
            bad.append(f"{quiz.title}: it has {quiz.who()}, so publishing it shows it to more than these students. Take that card "
                       "off in Canvas first")
        for dates, students in quiz.groups(quiz.missing()):
            order = [d for d in map(_dt, dates.values()) if d]
            if order != sorted(order):
                bad.append(f"{quiz.title}: these dates aren't in order: {_say_dates(dates, self.tz)}")
            quiz.steps.append(f"give it to {_students(students)}: {_say_dates(dates, self.tz)}")
            if dates["lock_at"] and order[-1] < datetime.now(timezone.utc):
                quiz.notes.append("⚠ its Until date has passed, so they can't open it. Give other dates")
        for s in quiz.wanted:
            if card := quiz.card_of(s):
                if card.get("unassign_item"):
                    bad.append(f"{quiz.title}: user_id {s} is on a card that takes the quiz away from them. Remove that card in Canvas first")
                same = all(_same(card.get(k), v) for k, v in quiz.dates(s).items())
                quiz.notes.append(f"user_id {s} already has a card ({_say_dates({k: card.get(k) for k in DATES}, self.tz)})"
                                  + ("" if same else ". ⚠ Its dates aren't this plan's, and stay as they are"))
        if not quiz.published:
            quiz.steps.append("publish it, once that's read back")
            others = {str(s) for c in [*quiz.cards.values(), *quiz.from_module] for s in c.get("student_ids") or []} - set(quiz.wanted)
            if others:
                quiz.notes.append(f"⚠ publishing it also shows it to {_students(others)}, already on its Assign-to cards")

    def _take_back(self, quiz: Quiz) -> None:
        shared = {str(s) for c in quiz.from_module for s in c.get("student_ids") or []} & set(quiz.wanted)
        if shared:
            self.problems.append(f"{quiz.title}: {_students(shared)} get it from its module's Assign To. Change that in Canvas")
        if not quiz.limited:
            self.problems.append(f"{quiz.title}: it's assigned to everyone here, so taking a card off doesn't hide it. Hide it first "
                                 "(blueprint_section_hide.py), or change it in Canvas if it has cards")
        if quiz.whole:
            self.problems.append(f"{quiz.title}: it has {quiz.who()}, so these students may still get it through that. Change it in Canvas")
        on = [s for s in quiz.wanted if quiz.card_of(s)]
        if any((quiz.card_of(s) or {}).get("unassign_item") for s in on):
            self.problems.append(f"{quiz.title}: a card there already takes the quiz away from one of these students")
        if on and (begun := _started(quiz) & set(on)):
            self.problems.append(f"{quiz.title}: already started, or with work or a grade: {_students(begun)}")
        if on:
            quiz.steps.append(f"take it back from {_students(on)}")
        if off := set(quiz.wanted) - set(on):
            quiz.notes.append(f"no card of their own: {_students(off)}")

    def go(self) -> list:
        return [q for q in self.quizzes if q.steps]

    def lines(self) -> list:
        out = []
        for q in self.quizzes:
            out += [f"\n{q.title}: {'published' if q.published else 'unpublished'}, now assigned to {q.who() if q.limited else 'EVERYONE'}. "
                    f"Its own dates: {_say_dates({k: q.row.get(k) for k in DATES}, self.tz)}"]
            out += [f"  - Will {s}" for s in q.steps] or ["  - Nothing to change"]
            out += [f"  - {n}" for n in q.notes]
        return out

    def code(self) -> str:
        cards = [repr([q.id, *([c.get(k) for k in ("id", "student_ids", "course_section_id", "group_id", *DATES)]
                               for c in [*q.cards.values(), *q.from_module])]) for q in self.quizzes]
        return hashlib.sha256("\n".join([self.section, *cards, *self.lines()]).encode()).hexdigest()[:8]


def _kept(before: dict, after: dict, but: list) -> bool:
    """Whether every card there before is as it was, apart from the students in `but`."""
    def plain(c: dict) -> tuple:
        return ({str(s) for s in c.get("student_ids") or []} - set(but), c.get("course_section_id"), c.get("group_id"))
    return all((i in after and plain(after[i]) == plain(c) and all(_same(after[i].get(k), c.get(k)) for k in DATES))
               or (not plain(c)[0] and bool(c.get("student_ids"))) for i, c in before.items())


def _give(quiz: Quiz) -> str:
    """"" when it's done, else what isn't right."""
    before, more, new = quiz.cards, len(quiz.whole), quiz.missing()
    want = {s: quiz.dates(s) for s in new}
    said = ""
    for dates, students in quiz.groups(new):
        body = {"student_ids": [int(s) for s in students], **{k: v for k, v in dates.items() if v}}
        said = bc._send("POST", f"{quiz.base}/assignments/{quiz.assignment}/overrides", {"assignment_override": body}).get("error", "") or said
    quiz.read_after(said, lambda: not quiz.missing())
    wrong = ["it's assigned to EVERYONE"] if not quiz.limited else []
    wrong += [f"not on a card: {_students(quiz.missing())}"] if quiz.missing() else []
    wrong += ["the new card's dates aren't right"] if any(
        (c := quiz.card_of(s)) and not all(_same(c.get(k), v) for k, v in d.items()) for s, d in want.items()) else []
    wrong += ["a card that was there has changed"] if not _kept(before, quiz.cards, []) or len(quiz.whole) > more else []
    if wrong:
        return "; ".join([*wrong, *([said] if said else []), "" if quiz.published else "so it wasn't published"]).rstrip("; ")
    if quiz.published:
        return ""
    said = bc._send("PUT", f"{quiz.base}/quizzes/{quiz.id}",
                    {"quiz": {"published": True, "only_visible_to_overrides": True}}).get("error", "")
    quiz.read_after(said, lambda: quiz.published)
    if not quiz.limited:
        return "it's assigned to EVERYONE now. Unpublish it in Canvas right away"
    if quiz.missing():
        return f"not on a card now: {_students(quiz.missing())}"
    return "" if quiz.published else f"the students are on its card, but it isn't published. {said}".strip()


def _take_back(quiz: Quiz) -> str:
    before, off, said = quiz.cards, [s for s in quiz.wanted if quiz.card_of(s)], ""
    if begun := _started(quiz) & set(off):
        return f"started since the preview: {_students(begun)}. Nothing was taken back"
    for ident, card in before.items():
        mine = {str(s) for s in card.get("student_ids") or []}
        if not mine & set(off):
            continue
        path = f"{quiz.base}/assignments/{quiz.assignment}/overrides/{ident}"
        if stay := mine - set(off):  # Canvas clears a date that isn't sent along (L71)
            got = bc._send("PUT", path, {"assignment_override": {"student_ids": [int(s) for s in stay],
                                                                 **{k: card.get(k) for k in DATES if card.get(k)}}})
        else:
            got = bc._send("DELETE", path)
        said = got.get("error", "") or said
    quiz.read_after(said, lambda: not any(map(quiz.card_of, off)))
    wrong = [f"still on a card: {_students(s for s in off if quiz.card_of(s))}"] if any(map(quiz.card_of, off)) else []
    wrong += ["it's assigned to EVERYONE now. Unpublish it in Canvas right away"] if not quiz.limited else []
    wrong += ["another student's card has changed"] if not _kept(before, quiz.cards, off) else []
    return "; ".join([*wrong, *([said] if wrong and said else [])])


def apply(plan: Plan) -> int:
    print("\nRead back from the Course Section:")
    stopped = False
    for quiz in plan.go():
        if stopped:
            print(f"  Not tried: {quiz.title}")
            continue
        try:
            why, word = (_take_back if plan.remove else _give)(quiz), "Not done"
        except CantRead as exc:
            why, word = f"{exc}, so it couldn't be read back. Preview again to see how it is now", "Unsure"
        stopped = bool(why)
        print(f"  {word if why else 'Done'}: {quiz.title}: " + (why or (
            f"assigned to {quiz.who()}, {'published' if quiz.published else 'unpublished'}")))
    if stopped:
        print("\nStopped there. Once that's right, preview the same plan again: it sends only what's missing.")
    elif plan.remove:
        print("\nCanvas can take up to 5 minutes to stop showing it: until then a student who had it can still open and start it.")
    else:
        print("\nCanvas can take up to 5 minutes to show it to them. Only the students on the Assign-to cards can see these. The next Blueprint update keeps that, unless a note "
              "above says the quiz's dates are locked.")
    return 1 if stopped else 0


def _rows(args, tz: ZoneInfo | None) -> list:
    if args.file:
        try:
            with open(args.file, encoding="utf-8-sig", newline="") as f:
                given = [{k and k.strip().lower(): v if k is None else (v or "").strip() for k, v in r.items()} for r in csv.DictReader(f)]
        except (OSError, UnicodeDecodeError) as exc:
            raise bc.Stop(f"the file couldn't be read ({type(exc).__name__})") from exc
        if any(None in r for r in given):
            raise bc.Stop("a row in the file has more cells than there are columns")
        if not given or not {"title", "student_id"} <= set(given[0]) or set(given[0]) - {"title", "student_id", *DATES.values()}:
            raise bc.Stop("the file needs the columns title and student_id, and may have available_from, due and until, no others")
    else:
        given = [{"title": args.title.strip(), "student_id": s.strip(), "available_from": args.available_from,
                  "due": args.due, "until": args.until} for s in args.student_id]
    out = []
    for n, r in enumerate(given, 1):
        if not (r["title"] and r["student_id"].isdigit()):
            raise bc.Stop(f"row {n} needs a title and a Canvas user ID")
        try:
            dates = {k: parse_when(r[w], tz) for k, w in DATES.items() if r.get(w)}
        except ValueError:
            raise bc.Stop(f'row {n} has a date that can\'t be read. Use 2027-02-16 or "2027-02-16 17:00"') from None
        out.append((r["title"], str(int(r["student_id"])), dates))
    return out


def main(argv: list[str] | None = None) -> int:
    force_utf8_console()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
                                 allow_abbrev=False)
    ap.add_argument("--version", action="version", version=f"canvas-toolbox {__version__}")
    ap.add_argument("--section", required=True, help="the Course Section in this folder's settings: S1, or its course ID")
    which = ap.add_mutually_exclusive_group(required=True)
    which.add_argument("--title", default="", help="one Classic Quiz's exact title")
    which.add_argument("--file", default="", help="a CSV with title, student_id, and if needed available_from, due, until")
    ap.add_argument("--student-id", action="append", default=[], help="with --title: a Canvas user ID (repeatable)")
    ap.add_argument("--available-from", default="", help="with --title: when it opens for these students")
    ap.add_argument("--due", default="", help="with --title: when it's due for these students")
    ap.add_argument("--until", default="", help="with --title: when it closes for these students")
    ap.add_argument("--remove", action="store_true", help="choose taking it back from them; changes only with --apply")
    add_write_flag(ap, "--apply", action="store_true", help="change what the preview showed, and read it back")
    ap.add_argument("--plan", default="", help="with --apply: the code the preview printed")
    args = ap.parse_args(argv)
    if bool(args.title) != bool(args.student_id) or (args.file and (args.available_from or args.due or args.until)):
        ap.error("give --title with at least one --student-id (and its dates), or --file alone")
    if args.remove and (args.available_from or args.due or args.until):
        ap.error("--remove takes no dates")
    if args.apply and not args.plan:
        ap.error("--apply needs --plan with the code the preview printed")
    blueprint = os.environ.get("BLUEPRINT_COURSE_ID", "").strip()
    picked = [v for k, v in hide._sections().items() if args.section.strip().upper() in (k, v)]
    if not (bc.BASE_URL and bc.TOKEN and blueprint and picked):
        print("⛔ Not tried. This folder's settings need a Canvas connection, a Blueprint and this Course Section.",
              file=sys.stderr)
        return 2
    section = picked[0]
    try:
        attached = {str(c["id"]): c.get("name") or "" for c in
                    bc._read(f"/courses/{blueprint}/blueprint_templates/default/associated_courses")}
        if section not in attached:
            raise bc.Stop(f"course {section} doesn't get updates from this Blueprint")
        guard.enforce(base_url=bc.BASE_URL, headers={"Authorization": f"Bearer {bc.TOKEN}"}, course_id=section,
                      mode="write" if args.apply else "read", per_student=True, label="Course Section")
        zone = bc._read(f"/courses/{section}").get("time_zone")
        tz = ZoneInfo(zone) if zone else None
        plan = Plan(section, blueprint, _rows(args, tz), args.remove, tz)
    except (bc.Stop, CantRead) as exc:
        print(f"⛔ Not tried: {exc}. Nothing was changed.", file=sys.stderr)
        return 2
    print(f"Course Section {args.section} ({attached[section]}, course {section}):")
    print("\n".join(plan.lines()))
    if plan.problems:
        print("\n⛔ Not tried. Nothing in this plan is changed until these are right:", file=sys.stderr)
        for p in plan.problems:
            print(f"  - {p}", file=sys.stderr)
        return 2
    if not plan.go():
        print("\nNothing to change.")
        return 0
    if not args.apply:
        print(f"\nPreview only. To do exactly this, run it again with --apply --plan {plan.code()}")
        return 0
    if args.plan != plan.code():
        print("⛔ Not tried: this isn't what was previewed, because the course or the plan changed since. Nothing was changed. "
              "Show the instructor this new preview, and ask again.", file=sys.stderr)
        return 2
    return apply(plan)


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())

#!/usr/bin/env python3
"""Copy chosen items from the Master to the Blueprint with Canvas's own course copy (#1122).

The copy brings an item's text, settings, rubric, files and a Classic Quiz's questions and
question groups, and points its links at the Blueprint. An item an earlier copy brought is
replaced in place; one the Blueprint doesn't have is added, in its module. Course settings,
the syllabus and items you didn't choose stay as they are, and no date is shifted.

Choose with --title (exact, repeatable), --module (everything in it) or --all-changed
(everything missing from the Blueprint or different there). The preview names every item and
prints the --plan code that --apply needs, so what runs is what was previewed.

Then it does what Canvas's copy leaves out, and reads everything back:
- work assigned to no one, or only through its Assign-to cards, isn't assigned to everyone
- cleared dates, publishing (not an item unpublished and assigned to no one there), the assignment group, and the place in its module
- questions and groups taken out of a quiz in the Master are deleted from the Blueprint's

--rename-module "<the Master's title>" (repeatable) does one other thing: it gives the
Blueprint's copy of that module the title it has in the Master now, and nothing else (#1127).

The Blueprint must hold an earlier copy of this Master. An item with the same title that no
copy brought is left alone, unless --second-copy names it. New Quizzes, text headers, links
and files in a module are named, not copied.

It never starts the Blueprint's update of the Course Sections, and the course folder stays the
Master's. Reads MASTER_COURSE_ID and BLUEPRINT_COURSE_ID from this folder's settings.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import sys
import time
from collections import Counter

import requests

try:
    from _env_loader import force_utf8_console, load_env
    load_env()
except ImportError:  # pragma: no cover
    def force_utf8_console() -> None:
        pass

import _canvas_retry as _cr
import _course_items as ci
import _master_links as links
import canvas_course_guard as guard
from __toolbox_version__ import __version__
from _course_items import CantRead, Course
from _write_flag import add_write_flag
from module_item_move import canvas_position

BASE_URL = os.environ.get("CANVAS_BASE_URL", "").strip().rstrip("/")
if BASE_URL and not BASE_URL.startswith("http"):
    BASE_URL = "https://" + BASE_URL
TOKEN = os.environ.get("CANVAS_API_TOKEN", "")
WAIT_SECONDS = 1200
Item = tuple  # (kind, the Master's id)


class Stop(Exception):
    """Nothing more is sent; the message says why."""


def _call(method: str, path: str, **kw):
    return _cr.request(method, path if path.startswith("http") else f"{BASE_URL}/api/v1{path}",
                       headers={"Authorization": f"Bearer {TOKEN}"}, timeout=60, client=requests, **kw)


def _read(path: str):
    """A whole list (or a quiz's groups, or one object). A failed read raises CantRead."""
    url: str | None = f"{BASE_URL}/api/v1{path}{'&' if '?' in path else '?'}per_page=100"
    out: list = []
    try:
        while url:
            r = _call("GET", url)
            r.raise_for_status()
            page = _cr.json_of(r)
            if isinstance(page, dict):
                return page["quiz_groups"] if "quiz_groups" in page else page
            out += page
            url = (r.links or {}).get("next", {}).get("url")
    except requests.RequestException as exc:
        raise CantRead(_cr.why_unread(exc)) from exc
    return out


def _send(method: str, path: str, body: dict | None = None) -> dict:
    """One change; {"error": "Not done" or "Unsure", and why} when Canvas didn't confirm it."""
    try:
        r = _call(method, path, json=body)
        if r.status_code >= 400:
            return {"error": f"Not done, Canvas refused it (HTTP {r.status_code})"}
        return r.json() if r.text else {}
    except (_cr.UnsureWrite, requests.RequestException, ValueError) as exc:
        return {"error": f"Unsure, Canvas didn't confirm it ({type(exc).__name__})"}


# --- Earlier copies -------------------------------------------------------------------

def _copies(blueprint: str) -> list:
    """The course copies in the Blueprint's import history, newest first."""
    return sorted((m for m in _read(f"/courses/{blueprint}/content_migrations")
                   if m.get("migration_type") == "course_copy_importer"), key=lambda m: -m["id"])


def _is_from(copy: dict, master: str) -> bool:
    return str((copy.get("settings") or {}).get("source_course_id")) == master


def _earlier_copy(master: str, blueprint: str) -> dict:
    copies = _copies(blueprint)
    # One waiting for someone to choose its content in Canvas isn't running, and may wait forever.
    if any(m.get("workflow_state") not in ("completed", "failed", "waiting_for_select") for m in copies):
        raise Stop("a course copy into the Blueprint is still running. Wait for it to finish, then preview "
                   "again (Canvas shows it in the Blueprint's Settings → Import Course Content)")
    done = [m for m in copies if m.get("workflow_state") == "completed" and _is_from(m, master)]
    if not done:
        raise Stop("the Blueprint doesn't hold an earlier copy of this Master, so every item would be added "
                   "a second time")
    return done[0]


def _ids(blueprint: str, copy: dict) -> dict:
    """{kind: {the Master's id: the Blueprint's}}, from Canvas's own record of its copies."""
    got = _read(f"/courses/{blueprint}/content_migrations/{copy['id']}/asset_id_mapping")
    if not isinstance(got, dict):
        raise CantRead("Canvas didn't say which items came from the Master")
    return {kind: {k: str(v) for k, v in rows.items() if k.isdigit() and isinstance(v, (str, int))}
            for kind, rows in got.items() if isinstance(rows, dict)}


class Pair:
    """The Master, the Blueprint, and which item is a copy of which."""

    def __init__(self, master: Course, blueprint: Course, ids: dict):
        self.m, self.b, self.ids = master, blueprint, ids
        urls = [{i: str(p.get("url")) for i, p in c.items["pages"].items()} for c in (master, blueprint)]
        # A link names a page by its address, not its id.
        self.links = ci.Links(master.id, {**ids, "modules/items": ids.get("module_items", {}), "pages": {urls[0][a]: urls[1][b] for a, b in ids.get("pages", {}).items()
                                          if a in urls[0] and b in urls[1]}})

        # Unpublished and assigned to no one in the Blueprint: left so, whatever the Master's is.
        # Published, Canvas would show it to everyone in a Course Section (L70, #1128).
        self.kept = [(k, a) for k in ci.KINDS for a, b in ids.get(k, {}).items()
                     if a in master.items[k] and b in blueprint.items[k] and master.items[k][a].get("published")
                     and not blueprint.items[k][b].get("published") and blueprint.hidden(k, b)]
        for k, a in self.kept:
            master.items[k][a]["published"] = False

    def copy_of(self, item: Item) -> str | None:
        kind, mid = item
        bid = self.ids.get(kind, {}).get(mid)
        return bid if bid in self.b.items[kind] else None

    def twins(self, item: Item) -> list:
        """The Blueprint's items with its title that are no copy of an item the Master still has."""
        kind, mid = item
        mine = self.m.title(kind, mid).casefold()
        return [b for b in self.b.items[kind] if b != self.copy_of(item) and self.b.title(kind, b).casefold() == mine
                and b not in self.alive(kind)]

    def alive(self, kind: str) -> set:
        """The Blueprint's items that are copies of something the Master still has."""
        return {b for a, b in self.ids.get(kind, {}).items() if a in self.m.items[kind]}

    def partner(self, module: dict, entry: dict, target: dict) -> int | None:
        """Where the Master's module entry is in the Blueprint's module, counted from 1. A text
        header, link or file is known by its earlier copy, or by a title only one of each has."""
        def alike(x):
            return (x.get("type"), (x.get("title") or "").strip())
        there, item = list(enumerate(target["items"], 1)), self.m.find(entry)
        if item:
            bid = self.copy_of(item)
            return next((n for n, i in there if bid and self.b.find(i) == (item[0], bid)), None)
        known = self.ids.get("module_items", {}).get(str(entry["id"]))
        if found := next((n for n, i in there if str(i["id"]) == known), None):
            return found
        same = [n for n, i in there if alike(i) == alike(entry)]
        return same[0] if len(same) == 1 and sum(alike(i) == alike(entry) for i in module["items"]) == 1 else None

    def missing(self, module: dict) -> list:
        """The text headers, links, files and tools the Blueprint's module doesn't have."""
        target = self.module(module) or {"items": []}
        return [f"{i.get('title')} (a {i.get('type')} in module {module.get('name')!r})" for i in module["items"]
                if not self.m.find(i) and self.partner(module, i, target) is None]

    def module(self, module: dict) -> dict | None:
        """The Blueprint's module for one of the Master's: its copy, else the one with its title.
        None when there's none, or more than one (`unclear`)."""
        bid = self.ids.get("modules", {}).get(str(module["id"]))
        found = [m for m in self.b.modules if str(m["id"]) == bid] or [
            m for m in self.b.modules if (m.get("name") or "").strip() == (module.get("name") or "").strip()]
        return found[0] if len(found) == 1 else None

    def unclear(self, module: dict) -> bool:
        """More than one of the Blueprint's modules has its title, so none is chosen."""
        return self.module(module) is None and any(
            (m.get("name") or "").strip() == (module.get("name") or "").strip() for m in self.b.modules)

    def not_in_module(self, item: Item) -> list:
        """The Master's modules it's missing from; a copy puts it there."""
        kind, mid = item
        there = {m["id"] for m, _ in self.b.places(kind, str(self.copy_of(item)))}
        return [f"it isn't in module {m.get('name')!r}" for m, _ in self.m.places(kind, mid)
                if not (t := self.module(m)) or t["id"] not in there]

    def moved(self, item: Item) -> list:
        """Where it's in another place than in the Master. Never changed here."""
        kind, mid = item
        bid, right = self.copy_of(item), set()
        out: list = []
        there = self.b.places(kind, bid) if bid else []
        for module, entry in self.m.places(kind, mid):
            target = self.module(module)
            shown = [i for m, i in there if target and m["id"] == target["id"]]
            if not target or not shown:
                continue
            right.add(target["id"])
            places = [self.partner(module, i, target) for i in module["items"]]
            at = module["items"].index(entry)
            mine = places[at] or 0
            if any(p and p > mine for p in places[:at]) or any(p and p < mine for p in places[at + 1:]):
                out.append(f"its place in module {module.get('name')!r} isn't the same")
        out += [f"it's also in module {m.get('name')!r}" for m, _ in there if m["id"] not in right]
        return out

    def wrong(self, item: Item) -> list:
        """Everything about its copy that isn't the Master's."""
        kind, mid = item
        bid = self.copy_of(item)
        if bid is None:
            return ["it isn't in the Blueprint"]
        return ci.differences(self.m, self.b, kind, mid, bid, self.links) + self.not_in_module(item)


# --- What to copy ---------------------------------------------------------------------

def choose(pair: Pair, titles: list, modules: list, everything: bool) -> tuple:
    """([items], [module entries that can't be copied])."""
    m, chosen, left = pair.m, [], []
    for title in titles:
        found = [(k, i) for k in ci.KINDS for i in m.items[k] if m.title(k, i) == title.strip()]
        if len(found) != 1:
            raise Stop(f"the Master has {len(found)} items titled {title!r}; choose by module instead"
                       if found else f"the Master has no assignment, quiz, discussion or page titled {title!r}")
        chosen += found
    for name in modules:
        hits = [x for x in m.modules if (x.get("name") or "").strip() == name.strip()]
        if len(hits) != 1:
            raise Stop(f"the Master has {len(hits)} modules titled {name!r}")
        for entry in hits[0]["items"]:
            item = m.find(entry)
            if item:
                chosen.append(item)
        left += pair.missing(hits[0])
    if everything:
        chosen += [(k, i) for k in ci.KINDS for i in m.items[k]]
        left = [x for module in m.modules for x in pair.missing(module)]
    return list(dict.fromkeys(chosen)), left


class Plan:
    def __init__(self, pair: Pair, chosen: list, left: list, second: list):
        self.pair, self.go, self.same, self.lines = pair, [], [], []
        self.left = list(left)
        self.twins: list = []
        self.deleted: list = []
        self.moved: list = []
        self.may_delete: dict = {}
        self.started = False  # a copy may have reached the Blueprint
        for item in chosen:
            kind, mid = item
            title, bid = pair.m.title(kind, mid), pair.copy_of(item)
            where = ", ".join(repr(x.get("name")) for x, _ in pair.m.places(kind, mid)) or "no module"
            named = f"{title} ({ci.WORDS[kind]}, {where})"
            if bid and (moved := pair.moved(item)):
                self.moved.append(f"{named}: {'; '.join(moved)}")
            if pair.m.new_quiz(kind, mid):
                self.left.append(f"{named}: a New Quiz, which this can't check afterwards")
            elif bid is None and pair.twins(item) and title not in second:
                self.twins.append(named)
            elif bid is None:
                self.go.append(item)
                self.lines.append(f"  + {named}: will be added")
            elif wrong := pair.wrong(item):
                self.go.append(item)
                self.lines.append(f"  ~ {named}: will replace the Blueprint's version. Different now: {'; '.join(wrong)}")
                if kind == "quizzes":
                    self._deletions(item, named, bid)
            else:
                self.same.append(named)

    def _deletions(self, item: Item, named: str, bid: str) -> None:
        """What the Blueprint's quiz has more of than the Master's, by name: the copy keeps it,
        so it's deleted afterward. Nothing else is."""
        (mq, mg), (bq, bg) = self.pair.m.questions(item[1]), self.pair.b.questions(bid)
        allowed = {}
        for word, a, b, key in (("question", mq, bq, "question_name"), ("question group", mg, bg, "name")):
            gone = Counter(str(x.get(key)) for x in b) - Counter(str(x.get(key)) for x in a)
            allowed[word] = gone
            if gone:
                self.deleted.append(f"{named}: {word}(s) " + ", ".join(
                    name + (f" ({n} of the {sum(str(x.get(key)) == name for x in b)} with this name)"
                            if any(str(x.get(key)) == name for x in a) or n > 1 else "") for name, n in gone.items()))
        self.may_delete[item] = allowed

    def code(self) -> str:
        """Changes with anything the instructor would be saying yes to, in either course."""
        pair = self.pair
        parts = [pair.m.id, pair.b.id, *self.lines, *self.deleted]
        for item in self.go:
            bid = pair.copy_of(item)
            parts += [ci.content(pair.m, *item), ci.content(pair.b, item[0], bid) if bid else "",
                      *(str((x.get("name"), bool(x.get("published")), (pair.module(x) or {}).get("id")))
                        for x, _ in pair.m.places(*item))]
        return hashlib.sha256("\n".join(parts).encode()).hexdigest()[:8]

    def show(self) -> None:
        pair = self.pair

        def section(head: str, rows: list) -> None:
            if rows:
                print(f"\n{head}")
                for r in rows:
                    print(f"  - {r}")
        print(f"From the Master (course {pair.m.id}) to the Blueprint (course {pair.b.id}): "
              f"{len(self.go)} item(s) to copy, {len(self.same)} already the same.")
        for line in self.lines:
            print(line)
        section("⚠ DELETED from the Blueprint's quizzes, because the Master's don't have them:", self.deleted)
        section("Not copied: the Blueprint already has an item with this title that isn't its copy, "
                "so it would appear twice (--second-copy \"<title>\" copies it anyway):", self.twins)
        section("Not copied by this:", self.left)
        mine = {x["id"]: x for item in self.go for x, _ in pair.m.places(*item)}.values()
        new = [x.get("name") for x in mine if not pair.module(x) and not pair.unclear(x)]
        section("Modules the Blueprint doesn't have; they'll be added at the end, without their prerequisites, "
                "unlock dates or who they're assigned to:",
                new)
        section("The Blueprint has more than one module with this title, so nothing is put in it. Rename one in Canvas "
                "first:", [x.get("name") for x in mine if pair.unclear(x)])
        section("Published in the Master but not in the Blueprint, so students won't see what's in it (left that way):",
                [x.get("name") for x in mine if x.get("published") and (t := pair.module(x)) and not t.get("published")])
        wanted = {pair.m.groups.get(g.get("assignment_group_id")) for i in self.go if (g := pair.m.assignment(*i))}
        section("Assignment groups the Blueprint doesn't have. Add them there in Canvas first, or their items land in "
                "another group:", sorted(str(g) for g in wanted if g not in pair.b.groups.values()))
        hidden = [pair.m.title(*i) for i in self.go if pair.m.hidden(*i)]
        section("Assigned to no one, or only through Assign-to cards: it'll be assigned to no one in the Blueprint "
                "(Assign-to cards aren't copied):", hidden)
        section("Published in the Master, but unpublished and assigned to no one in the Blueprint (left that way; "
                "blueprint_publish.py publishes it):", [pair.m.title(*i) for i in pair.kept])
        section("Assigned to no one in the Blueprint, though not in the Master (left that way):",
                [pair.m.title(*i) for i in self.go if (b := pair.copy_of(i)) and pair.b.hidden(i[0], b)
                 and not pair.m.hidden(*i)])
        section("In another place in the Blueprint's modules (left there):", self.moved)
        copied = {k: set(v.values()) for k, v in pair.ids.items()}
        titles = {k: {pair.m.title(k, i).casefold() for i in pair.m.items[k]} for k in ci.KINDS}
        section("In the Blueprint but not in the Master (left as they are):",
                [f"{pair.b.title(k, b)} ({ci.WORDS[k]}{', from an earlier copy' if b in copied.get(k, ()) else ''})"
                 for k in ci.KINDS for b in pair.b.items[k]
                 if b not in pair.alive(k) and pair.b.title(k, b).casefold() not in titles[k]])
        theirs = [t["id"] for x in pair.m.modules if (t := pair.module(x))]
        names = {(x.get("name") or "").strip() for x in pair.m.modules}
        section("Modules in the Blueprint but not in the Master (left as they are):",
                [x.get("name") for x in pair.b.modules if x["id"] not in theirs and (x.get("name") or "").strip() not in names])
        section("Modules with another title in the Blueprint (left as they are; --rename-module \"<the Master's title>\" "
                "gives one the Master's):",
                [f"{x.get('name')!r} is {there.get('name')!r} in the Blueprint" for x in pair.m.modules
                 if (there := pair.module(x)) and (there.get("name") or "").strip() != (x.get("name") or "").strip()])


# --- Copying --------------------------------------------------------------------------

def _copy(pair: Pair, items: list, plan: Plan) -> dict:
    """Canvas's course copy of these items, finished. Never started twice."""
    blueprint, master = pair.b.id, pair.m.id
    before = {m["id"] for m in _copies(blueprint)}
    select: dict[str, list] = {}
    for kind, mid in items:
        select.setdefault(kind, []).append(mid)

    def started() -> dict | None:
        try:
            return next((m for m in _copies(blueprint) if m["id"] not in before and _is_from(m, master)), None)
        except CantRead:
            return None
    try:
        r = _call("POST", f"/courses/{blueprint}/content_migrations", json={
            "migration_type": "course_copy_importer", "settings": {"source_course_id": master}, "select": select})
        if r.status_code >= 400:
            raise Stop(f"Canvas refused the {'second copy, which sets the points of the quizzes it deleted from' if plan.started else 'copy'} "
                       f"(HTTP {r.status_code})")
        plan.started = True
        copy = r.json()
    except (_cr.UnsureWrite, requests.RequestException, ValueError) as exc:
        plan.started = True
        copy = _cr.settle(started)
        if not copy:
            raise Stop("Unsure: the connection dropped while the copy was starting, and Canvas doesn't show it. "
                       "Look in the Blueprint's Settings → Import Course Content before trying again") from exc
    waited = 0
    while copy.get("workflow_state") not in ("completed", "failed"):
        if waited >= WAIT_SECONDS:
            raise Stop("Canvas is still copying. Nothing else was done; preview again once it has finished, and "
                       "the rest is done then")
        time.sleep(3)
        waited += 3
        try:
            copy = _read(f"/courses/{blueprint}/content_migrations/{copy['id']}")
        except CantRead:
            continue  # it goes on without us
    if copy["workflow_state"] == "failed":
        raise Stop("Canvas says the copy failed. Preview again to see what's different now")
    return copy


def _again(pair: Pair, copy: dict) -> Pair:
    return Pair(pair.m, Course(_read, pair.b.id), _ids(pair.b.id, copy))


def _delete_extras(pair: Pair, plan: Plan, problems: dict) -> list:
    """Take out what the Master's quizzes no longer have. Only what the preview named, and only
    when that makes the quiz the same: anything else is left for the next preview to show.
    Returns the quizzes changed."""
    changed = []
    for item in plan.go:
        kind, mid = item
        bid = pair.copy_of(item)
        if kind != "quizzes" or bid is None:
            continue
        questions, groups, missing = ci.extra_questions(pair.m, mid, pair.b, bid, pair.links)
        if missing or not (questions or groups):
            continue
        base = f"/courses/{pair.b.id}/quizzes/{bid}"
        allowed = plan.may_delete.get(item, {})
        gone = [("question", f"questions/{q['id']}", str(q.get("question_name"))) for q in questions] + [
            ("question group", f"groups/{g['id']}", str(g.get("name"))) for g in groups]
        if any(n > allowed.get(word, {}).get(name, 0) for (word, name), n in Counter((w, n) for w, _, n in gone).items()):
            problems.setdefault(item, []).append("it has questions the Master doesn't, which the preview didn't name; "
                                                 "they're still there. Preview again to see them")
            continue
        for _, path, name in gone:
            if "error" in (r := _send("DELETE", f"{base}/{path}")):
                problems.setdefault(item, []).append(f"deleting {name!r}: {r['error']}")
            else:
                print(f"  Deleted from {pair.m.title(*item)}, as the Master doesn't have it: {name}")
        changed.append(item)
    return changed


def _place(pair: Pair, item: Item) -> str:
    """Put a copied item in its module, beside the neighbors it has in the Master."""
    kind, mid = item
    bid = str(pair.copy_of(item))
    problem = ""
    for module, entry in pair.m.places(kind, mid):
        target = pair.module(module)
        if target is None and pair.unclear(module):
            return ""  # the preview and the read-back say so
        if target is None:
            made = _send("POST", f"/courses/{pair.b.id}/modules", {"module": {"name": module.get("name")}})
            if "error" in made:
                return f"adding module {module.get('name')!r}: {made['error']}"
            if module.get("published"):
                done = _send("PUT", f"/courses/{pair.b.id}/modules/{made['id']}", {"module": {"published": True}})
                if not done.get("published"):
                    problem = f"publishing module {module.get('name')!r}: {done.get('error', 'Not done')}"
            target = {**made, "items": []}
            pair.b.modules.append(target)
        if any(pair.b.find(i) == (kind, bid) for i in target["items"]):
            continue
        before = module["items"][:module["items"].index(entry)]
        place = 1 + max((pair.partner(module, i, target) or 0 for i in before), default=0)
        body = {"type": entry["type"], "indent": entry.get("indent") or 0,
                "position": canvas_position(target["items"], place)}
        body.update({"page_url": pair.b.items[kind][bid]["url"]} if kind == "pages" else {"content_id": bid})
        if entry.get("completion_requirement"):
            body["completion_requirement"] = {k: v for k, v in entry["completion_requirement"].items() if k != "completed"}
        made = _send("POST", f"/courses/{pair.b.id}/modules/{target['id']}/items", {"module_item": body})
        if "error" in made:
            return f"putting it in module {module.get('name')!r}: {made['error']}"
        # Canvas counts by its own numbers: keep the list as it now shows it.
        target["items"] = _read(f"/courses/{pair.b.id}/modules/{target['id']}/items")
    return problem


def _repair(pair: Pair, item: Item) -> str:
    """Set what Canvas's copy leaves as it was: hidden work, cleared dates, publishing and
    the assignment group. Sent together, so a date never makes hidden work visible (L65)."""
    kind, mid = item
    bid = str(pair.copy_of(item))
    a, b = pair.m.items[kind][mid], pair.b.items[kind][bid]
    ga, gb = pair.m.assignment(kind, mid), pair.b.assignment(kind, bid)
    graded: dict = {}
    if ga and gb:
        graded = {d: ga.get(d) for d in ci.DATES if ga.get(d) != gb.get(d)}
        name = pair.m.groups.get(ga.get("assignment_group_id"))
        group = [g for g, n in pair.b.groups.items() if n == name]
        if len(group) == 1 and gb.get("assignment_group_id") != group[0]:
            graded["assignment_group_id"] = group[0]
    if kind == "quizzes":
        graded.update({d: a.get(d) for d in ci.DATES if a.get(d) != b.get(d)})
    own: dict = {}
    if bool(a.get("published")) != bool(b.get("published")):
        own["published"] = bool(a.get("published"))
    if kind == "discussion_topics" and not ga:
        own.update({d: a.get(d) for d in ("delayed_post_at", "lock_at") if a.get(d) != b.get(d)})
    base = f"/courses/{pair.b.id}"
    if (pair.m.hidden(kind, mid) or pair.b.hidden(kind, bid)) and (graded or own or not pair.b.hidden(kind, bid)):
        if kind == "pages" or (kind == "discussion_topics" and not gb):
            ref = b["url"] if kind == "pages" else bid
            if "error" in (r := _send("PUT", f"{base}/{kind}/{ref}/date_details", {"only_visible_to_overrides": True})):
                return f"assigning it to no one: {r['error']}"
        else:
            graded["only_visible_to_overrides"] = True
    if kind == "discussion_topics":
        sends = [(f"{base}/assignments/{gb.get('id')}", {"assignment": graded} if graded else {}),
                 (f"{base}/discussion_topics/{bid}", own)]
    elif kind == "pages":
        sends = [(f"{base}/pages/{b['url']}", {"wiki_page": own} if own else {})]
    else:
        both = {**graded, **own}
        word = "quiz" if kind == "quizzes" else "assignment"
        sends = [(f"{base}/{kind}/{bid}", {word: both} if both else {})]
    for path, body in sends:
        if body and "error" in (r := _send("PUT", path, body)):
            return f"its settings: {r['error']}"
    return ""


def apply(plan: Plan) -> int:
    pair, problems = plan.pair, {}  # type: Pair, dict[Item, list]
    groups_before = set(pair.b.groups)
    front = {b for b, p in pair.b.items["pages"].items() if p.get("front_page")}
    print("\nCanvas is copying, which can take a few minutes...")
    copy = _copy(pair, plan.go, plan)
    notes = _read(f"/courses/{pair.b.id}/content_migrations/{copy['id']}/migration_issues")
    pair = _again(pair, copy)

    def fix(step, items: list) -> None:
        for item in items:
            if pair.copy_of(item) and (problem := step(pair, item)):
                problems.setdefault(item, []).append(problem)
    fix(_repair, plan.go)  # first: until then, hidden work is assigned to everyone
    if changed := _delete_extras(pair, plan, problems):
        # Canvas works out a published quiz's points and questions again on a copy.
        pair = _again(pair, _copy(pair, changed, plan))
        fix(_repair, changed)
    fix(_place, plan.go)
    pair = _again(pair, copy)
    used = {a.get("assignment_group_id") for a in pair.b.graded.values()}
    for g, name in pair.b.groups.items():
        if g not in groups_before and g not in used and name == "Imported Assignments":
            if "error" not in _send("DELETE", f"/courses/{pair.b.id}/assignment_groups/{g}"):
                print("  Deleted the empty assignment group \"Imported Assignments\", which this copy had made.")
    result = report(pair, plan, problems, front)
    if notes:
        print("\nWhat Canvas noted about the copy. Tell the instructor:")
        for note in notes:
            print(f"  - {note.get('description')}")
    return result


def report(pair: Pair, plan: Plan, problems: dict, front: set) -> int:
    """Each item, read back from Canvas."""
    bad = 0
    print("\nRead back from the Blueprint:")
    for item in plan.go:
        kind, mid = item
        title, bid = pair.m.title(kind, mid), pair.copy_of(item)
        wrong = pair.wrong(item) + (pair.moved(item) if bid else []) + problems.get(item, [])
        if bid:
            n = sum(links.count(t, pair.m.id) for t in ci.texts(pair.b, kind, bid))
            wrong += [f"{n} link(s) still lead to the Master"] if n else []
        if bid and pair.twins(item):
            wrong.append("the Blueprint has another item with this title")
        bad += bool(wrong)
        print(f"  {'Not done' if wrong else 'Done'}: {title} ({ci.WORDS[kind]})" + (f": {'; '.join(wrong)}" if wrong else ""))
    now = {b for b, p in pair.b.items["pages"].items() if p.get("front_page")}
    if now != front:
        bad += 1
        print("  Not done: the Blueprint's home page is a different page now. Set it in Canvas, in Pages.")
    print(f"\n{len(plan.go) - min(bad, len(plan.go))} of {len(plan.go)} item(s) are in the Blueprint as in the Master.")
    if bad:
        print("Tell the instructor what isn't right. Previewing again shows what's still different.")
    hidden = [pair.b.title(k, b) for k, m in plan.go if (b := pair.copy_of((k, m))) and pair.b.hidden(k, b)
              and pair.b.items[k][b].get("published")]
    if hidden:
        print(f"\n⚠ BEFORE the Course Sections are updated: Canvas assigns these to EVERYONE in a Course Section the "
              f"first time it updates it, though they're assigned to no one here: {', '.join(hidden)}.\n"
              "  The safe order: unpublish them in the Blueprint (blueprint_publish.py --unpublish), update the Course Sections, assign them to no one in "
              "each Course Section (blueprint_section_hide.py), then publish them in the Blueprint and update again.")
    print("\nNothing was sent to the Course Sections: the instructor does that in Canvas. The course folder still "
          "belongs to the Master. Refresh the Blueprint copy next (blueprint_sync.py --pull).")
    return 1 if bad else 0


# --- Renaming a module ----------------------------------------------------------------

def _module_state(blueprint: str, module: dict) -> dict:
    """Everything about a module but its title, with its items in order."""
    items = _read(f"/courses/{blueprint}/modules/{module['id']}/items")
    kept = ("position", "published", "unlock_at", "require_sequential_progress", "prerequisite_module_ids")
    return {**{k: module.get(k) for k in kept},
            "items": [(i.get("id"), i.get("title"), i.get("published"), i.get("completion_requirement")) for i in items]}


def _renames(master: str, blueprint: str, titles: list) -> tuple[list, list]:
    """([(the Blueprint's module, its new title)], [titles it already has]), in the order asked."""
    from blueprint_sync import _slug  # an update from the Master finds a module by this
    ids = _ids(blueprint, _earlier_copy(master, blueprint)).get("modules", {})
    mine, theirs = _read(f"/courses/{master}/modules"), _read(f"/courses/{blueprint}/modules")
    names = {m["id"]: str(m.get("name") or "").strip() for m in theirs}
    out, same = [], []
    for title in dict.fromkeys(t.strip() for t in titles):
        found = [m for m in mine if str(m.get("name") or "").strip() == title]
        if len(found) != 1:
            raise Stop(f"the Master has {len(found) or 'no'} module{'s' if found else ''} titled {title!r}")
        there = next((m for m in theirs if str(m["id"]) == ids.get(str(found[0]["id"]))), None)
        if there is None:
            raise Stop(f"the Blueprint has no module that's a copy of the Master's {title!r}. If it isn't there at "
                       "all, --module adds it with its items")
        if names[there["id"]] == title:
            same.append(title)
            continue
        if any(i != there["id"] and _slug(n) == _slug(title) for i, n in names.items()):
            raise Stop(f"the Blueprint already has another module titled {title!r}, so two would have that title. "
                       "Rename that one first")
        names[there["id"]] = title
        out.append((there, title))
    return out, same


def rename_modules(master: str, blueprint: str, titles: list, code: str | None) -> int:
    """Preview the renames, or do exactly the previewed ones (`code`) and read each back."""
    try:
        todo, same = _renames(master, blueprint, titles)
        before = {m["id"]: _module_state(blueprint, m) for m, _ in todo}
    except (Stop, CantRead) as exc:
        print(f"⛔ Not tried: {exc}. Nothing was renamed.", file=sys.stderr)
        return 2
    print(f"In the Blueprint (course {blueprint}): {len(todo)} module(s) to rename to the Master's title. Only the "
          "title changes.")
    for there, title in todo:
        print(f"  ~ {there.get('name')!r} becomes {title!r}")
    for title in same:
        print(f"  = {title!r} has the Master's title already")
    if not todo:
        return 0
    parts = [master, blueprint, *(repr((m["id"], m.get("name"), title)) for m, title in todo)]
    now = hashlib.sha256("\n".join(parts).encode()).hexdigest()[:8]
    if code is None:
        print(f"\nPreview only. To rename exactly these, run it again with --apply --plan {now}")
        return 0
    if code != now:
        print("⛔ Not tried: this isn't what was previewed, because a course or the choice changed since. Nothing was "
              "renamed. Show the instructor this new list, and ask again.", file=sys.stderr)
        return 2
    print("\nRead back from the Blueprint:")
    for n, (there, title) in enumerate(todo):
        sent = _send("PUT", f"/courses/{blueprint}/modules/{there['id']}", {"module": {"name": title}})
        try:
            back = _read(f"/courses/{blueprint}/modules/{there['id']}")
            after = _module_state(blueprint, back)
        except CantRead as exc:
            result = f"Unsure: {title}: it couldn't be read back ({exc}). Check it in Canvas"
        else:
            changed = [k.replace("_", " ") for k in after if after[k] != before[there["id"]][k]]
            if str(back.get("name") or "").strip() != title:
                result = f"Not done: {title}: it's still {back.get('name')!r} ({sent.get('error', 'Canvas answered OK')})"
            elif changed:
                result = f"Not done: {title}: renamed, but this changed too: {', '.join(changed)}. Check it in Canvas"
            else:
                print(f"  Done: {title}")
                continue
        print(f"  {result}.")
        for _, other in todo[n + 1:]:
            print(f"  Not tried: {other}.")
        return 1
    print("\nRefresh the Blueprint copy next (blueprint_sync.py --pull). Then updating the Blueprint from the Master "
          "finds these modules. The Course Sections get the new titles when the instructor updates them in Canvas.")
    return 0


def main(argv: list[str] | None = None) -> int:
    force_utf8_console()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
                                 allow_abbrev=False)
    ap.add_argument("--version", action="version", version=f"canvas-toolbox {__version__}")
    ap.add_argument("--title", action="append", default=[], help="an item's exact title in the Master (repeatable)")
    ap.add_argument("--module", action="append", default=[], help="everything in the Master's module (repeatable)")
    ap.add_argument("--all-changed", action="store_true",
                    help="everything missing from the Blueprint or different there")
    ap.add_argument("--second-copy", action="append", default=[], metavar="TITLE",
                    help="copy this item though the Blueprint has its own with that title, on the instructor's say-so")
    ap.add_argument("--rename-module", action="append", default=[], metavar="TITLE",
                    help="give the Blueprint's copy of this Master module the Master's title (repeatable; copies nothing)")
    add_write_flag(ap, "--apply", action="store_true", help="copy what the preview showed, and read it back")
    ap.add_argument("--plan", default="", help="with --apply: the code the preview printed")
    ap.add_argument("--allow-enrolled", action="store_true",
                    help="change a course with students: after a plain yes to the "
                         "question the preview prints, for this change only")
    args = ap.parse_args(argv)
    copying = args.title or args.module or args.all_changed
    if args.rename_module and (copying or args.second_copy):
        ap.error("--rename-module goes by itself: rename first, then copy")
    if not (copying or args.rename_module):
        ap.error("choose items with --title, --module or --all-changed")
    if args.apply and not args.plan:
        ap.error("--apply needs --plan with the code the preview printed")
    master, blueprint = (os.environ.get(k, "").strip() for k in ("MASTER_COURSE_ID", "BLUEPRINT_COURSE_ID"))
    if not (BASE_URL and TOKEN and master and blueprint) or master == blueprint:
        print("⛔ Not tried. This folder's settings need a Canvas connection, a Master and a different Blueprint.",
              file=sys.stderr)
        return 2
    head = {"Authorization": f"Bearer {TOKEN}"}
    guard.enforce(base_url=BASE_URL, headers=head, course_id=master, mode="read", label="Master")
    guard.enforce(base_url=BASE_URL, headers=head, course_id=blueprint, mode="write" if args.apply else "preview",
                  allow_override=args.allow_enrolled, label="Blueprint")
    if args.rename_module:
        return rename_modules(master, blueprint, args.rename_module, args.plan if args.apply else None)
    try:
        ids = _ids(blueprint, _earlier_copy(master, blueprint))
        print("Reading both courses...")
        pair = Pair(Course(_read, master), Course(_read, blueprint), ids)
        chosen, left = choose(pair, args.title, args.module, args.all_changed)
        plan = Plan(pair, chosen, left, [t.strip() for t in args.second_copy])
        plan.show()
    except (Stop, CantRead) as exc:
        print(f"⛔ Not tried: {exc}. Nothing was copied.", file=sys.stderr)
        return 2
    if not plan.go:
        print("\nNothing to copy.")
        return 0
    if not args.apply:
        print(f"\nPreview only. To copy exactly this, run it again with --apply --plan {plan.code()}")
        return 0
    if args.plan != plan.code():
        print("⛔ Not tried: this isn't what was previewed, because a course or the choice changed since. Nothing was "
              "copied. Show the instructor this new list, and ask again.", file=sys.stderr)
        return 2
    try:
        return apply(plan)
    except (Stop, CantRead) as exc:
        if not plan.started:
            print(f"\n⛔ Not done: {exc}. Nothing was copied.", file=sys.stderr)
            return 1
        print(f"\n⚠ Stopped partway: {exc}.\nPreview again before anything else: it shows what's still different, "
              "and copying again adds nothing twice.", file=sys.stderr)
        pair = plan.pair
        if hidden := [pair.m.title(*i) for i in plan.go if pair.m.hidden(*i) or i in pair.kept]:
            print(f"⚠ Until then these may be published and assigned to EVERYONE in the Blueprint: {', '.join(hidden)}. "
                  "Don't update the Course Sections.", file=sys.stderr)
        return 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())

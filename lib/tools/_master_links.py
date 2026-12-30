"""Links in the Master's pages that point at the Master itself (#1122, #39).

Sent to the Blueprint as they are, they lead students to a course they can't open. Each is
pointed at the Blueprint's own item when exactly one matches by title (a file: by name and
folder); any other is named, so the item holding it isn't sent."""
from __future__ import annotations

import re
from collections.abc import Callable
from urllib.parse import unquote

# What follows /courses/<id>: the kind, then the item. A course page (its home page, Grades,
# the syllabus, the list of modules) has no item, so only the course changes.
_ITEM = (r"(?P<kind>modules/items|assignments|quizzes|discussion_topics|announcements|pages|wiki|files|modules|"
         r"external_tools)/(?P<ref>[^/?#\"'&\s<>\\]*[^/?#\"'&\s<>\\.,;)])")
_PLAIN = {("assignments", "syllabus"), ("files", "folder"), ("external_tools", "retrieve"),
          ("external_tools", "sessionless_launch")}
_KINDS = {"wiki": "pages", "announcements": "discussion_topics"}
WORDS = {"modules/items": "module item", "assignments": "assignment", "quizzes": "quiz", "pages": "page",
         "discussion_topics": "discussion", "files": "file", "modules": "module",
         "external_tools": "external tool"}


def _pattern(course_id) -> re.Pattern:
    c = re.escape(str(course_id))
    return re.compile(rf"/courses/{c}(?!\d)(?:/{_ITEM}(?P<rest>[^\"'\s<>]*)|"
                      rf"(?:/modules/?)?#(?P<anchor>(?:context_module_|module_)?)(?P<module>\d+)|"
                      rf"(?P<list>/files[^\"'\s<>]*?[?&;]preview=)(?P<preview>\d+)|"
                      rf"/(?P<other>[a-z_]+/\d+))?|(?P<coded>%2Fcourses%2F{c}(?!\d))", re.I)


def count(html: str | None, course_id) -> int:
    """How many links to this course the text holds."""
    return sum(1 for _ in _pattern(course_id).finditer(html or ""))


def rewrite(html: str | None, master, blueprint, match: Callable) -> tuple[str, list]:
    """(the text with every link to the Master pointed at the Blueprint, why some couldn't
    be: then don't send it). `match(kind, ref)` gives (the Blueprint's id, "") or (None, why)."""
    why: list = []

    def one(m: re.Match) -> str:
        course = f"/courses/{blueprint}"

        def found(kind: str, ref: str, link: str) -> str | None:
            new, problem = match(kind, ref)
            if problem:
                why.append(f"{link}: {problem}")
            return new
        if m["coded"] or m["other"]:
            why.append(f"{m[0]}: this kind of link can't be matched")
            return m[0]
        if m["module"]:
            new = found("modules", m["module"], m[0])
            return m[0] if new is None else f"{course}/modules#{m['anchor']}{new}"
        if m["kind"] == "files" and m["ref"] == "folder" and "preview=" in m["rest"]:
            head, ref = re.split(r"(?<=[?&;]preview=)", m["rest"], maxsplit=1)
            digits = re.match(r"\d*", ref)[0]  # type: ignore[index]
            new = found("files", digits, m[0])
            return m[0] if new is None else f"{course}/files/folder{head}{new}{ref[len(digits):]}"
        if m["preview"]:
            new = found("files", m["preview"], m[0])
            return m[0] if new is None else f"{course}{m['list']}{new}"
        if not m["kind"] or (m["kind"], m["ref"]) in _PLAIN:
            return course + m[0].split(f"/courses/{master}", 1)[1]
        new = found(_KINDS.get(m["kind"], m["kind"]), m["ref"], f"/courses/{master}/{m['kind']}/{m['ref']}")
        if new is None:
            return m[0]
        # Only the Master's: the key that opens its file, and the module item it was reached from.
        rest = re.sub(r"(\?|&amp;|&)(?:verifier|module_item_id)=[^&#]*(?:&amp;|&)?",
                      lambda v: "?" if v[1] == "?" else "&amp;", m["rest"])
        return f"{course}/{m['kind']}/{new}{re.sub(r'(?:[?]|&amp;|&)(?=#|$)', '', rest)}"
    return _pattern(master).sub(one, html or ""), list(dict.fromkeys(why))


def _key(title) -> str:
    return " ".join(str(title or "").split()).casefold()


class Matcher:
    """Finds the Blueprint's item with the same title as one of the Master's. Each list is
    read from Canvas once, when a link first needs it. `read(path)` gives a whole list, or
    None when Canvas couldn't be read."""

    def __init__(self, read: Callable, master, blueprint):
        self.read, self.courses = read, (master, blueprint)
        self.lists: dict = {}

    def added(self) -> None:
        """The Blueprint has a new page: read its pages and modules again for the next link."""
        for kind in ("pages", "modules/items"):
            self.lists.pop((self.courses[1], kind), None)

    def _items(self, course, kind: str) -> dict | None:
        """{id, or a page's address: what identifies it in both courses}."""
        if (course, kind) in self.lists:
            return self.lists[course, kind]
        base = f"/courses/{course}"
        out: dict = {}
        if kind in ("modules", "modules/items"):
            modules = self.read(f"{base}/modules")
            for m in modules or []:
                if kind == "modules":
                    out[str(m["id"])] = _key(m.get("name"))
                    continue
                items = self.read(f"{base}/modules/{m['id']}/items")
                if items is None:
                    modules = None
                    break
                out.update({str(i["id"]): (_key(m.get("name")), i.get("type"), _key(i.get("title"))) for i in items})
            rows = modules
        elif kind == "files":
            folders, rows = self.read(f"{base}/folders"), self.read(f"{base}/files")
            where = {f["id"]: f.get("full_name") for f in folders or []}
            rows = None if folders is None else rows
            out = {str(f["id"]): (where.get(f.get("folder_id")), _key(f.get("display_name"))) for f in rows or []}
        else:
            rows = self.read(f"{base}/{kind}")
            if kind == "discussion_topics" and rows is not None:
                more = self.read(f"{base}/{kind}?only_announcements=true")
                rows = None if more is None else rows + more
            for r in rows or []:
                out[str(r.get("url") if kind == "pages" else r["id"])] = _key(
                    r.get("title") or r.get("name"))
                if kind == "pages" and r.get("page_id"):
                    out[f"page_id:{r['page_id']}"] = _key(r.get("title"))
        self.lists[course, kind] = None if rows is None else out
        return self.lists[course, kind]

    def __call__(self, kind: str, ref: str) -> tuple:
        word = WORDS[kind]
        mine, theirs = (self._items(c, kind) for c in self.courses)
        if mine is None or theirs is None:
            return None, "Canvas couldn't be read to find it"
        what = mine.get(unquote(ref))
        if what is None and kind == "external_tools":
            return ref, ""  # not the Master's own, so the account's: every course has it under this id
        if what is None:
            return None, f"the Master has no such {word} now"
        found = [i for i, t in theirs.items() if t == what and not i.startswith("page_id:")]
        if len(found) != 1:
            title = what[-1] if isinstance(what, tuple) else what
            return None, (f"the Blueprint has no {word} titled {title!r}" if not found
                          else f"the Blueprint has {len(found)} of the {word} titled {title!r}")
        return found[0], ""

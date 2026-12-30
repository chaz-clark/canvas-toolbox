"""A course's items as Canvas has them now, and what differs between an item in the Master and
its copy in the Blueprint (#1122). Only reads Canvas."""
from __future__ import annotations

import re
from collections.abc import Callable
from html.parser import HTMLParser

import _quiz_questions as _qq

KINDS = ("assignments", "quizzes", "discussion_topics", "pages")
WORDS = {"assignments": "assignment", "quizzes": "quiz", "discussion_topics": "discussion", "pages": "page"}
_MODULE_KIND = {"Assignment": "assignments", "Quiz": "quizzes", "Discussion": "discussion_topics", "Page": "pages"}
DATES = ("due_at", "unlock_at", "lock_at")
# What must be the same in both courses, by the words a preview uses.
_GRADED = {"points": "points_possible", "how it's graded": "grading_type", "due date": "due_at",
           "available from": "unlock_at", "until": "lock_at", "peer reviews": "peer_reviews",
           "left out of the final grade": "omit_from_final_grade"}
_FIELDS: dict[str, dict] = {
    "assignments": {"title": "name", **_GRADED, "how it's handed in": "submission_types",
                    "attempts": "allowed_attempts", "file types": "allowed_extensions"},
    "quizzes": {"title": "title", "due date": "due_at", "available from": "unlock_at", "until": "lock_at",
                "time limit": "time_limit", "attempts": "allowed_attempts", "kind of quiz": "quiz_type",
                "which attempt counts": "scoring_policy", "shuffled answers": "shuffle_answers",
                "one question at a time": "one_question_at_a_time", "going back": "cant_go_back",
                "access code": "access_code", "allowed computers": "ip_filter",
                "results shown to students": "hide_results", "correct answers shown": "show_correct_answers"},
    "discussion_topics": {"title": "title", "available from": "delayed_post_at", "until": "lock_at",
                          "kind of discussion": "discussion_type", "post before seeing replies": "require_initial_post"},
    "pages": {"title": "title"},
}
_TEXT = {"assignments": "description", "quizzes": "description", "discussion_topics": "message", "pages": "body"}
_LINK = re.compile(r"/courses/(\d+)(?:/([a-z_]+(?:/items)?)(?:/([^/?#\"'&\s]+))?)?")


class CantRead(Exception):
    """Canvas couldn't be read, so nothing is decided from it."""


class _Plain(HTMLParser):
    """HTML as what a student gets: the words, the tags, and where each link leads.
    Canvas rewrites the rest on every copy: spacing, order, keys in file links, and a lone
    paragraph around a question's text, which it drops."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list = []
        self.links: list = []

    def handle_starttag(self, tag, attrs):
        if tag not in ("p", "div", "span", "br"):
            self.parts.append(f"<{tag}>")
        for name, value in attrs:
            if name in ("href", "src") and value:
                m = _LINK.search(value)
                if m:
                    self.links.append((m[1], m[2] or "", m[3] or ""))
                else:
                    self.parts.append(value)
            elif name == "alt" and value:
                self.parts.append(value)

    def handle_data(self, data):
        self.parts.append(data)


def plain(html) -> tuple:
    p = _Plain()
    p.feed(str(html or ""))
    p.close()
    return " ".join(" ".join(p.parts).split()), p.links


class Links:
    """Compares where links lead: the Master's to where its copy's should."""

    def __init__(self, master, ids: dict):
        self.master, self.ids = str(master), ids

    def wanted(self, link: tuple) -> tuple:
        """A Master's link, as the Blueprint should have it. An item no copy brought has no
        known partner yet: then only the kind counts."""
        course, kind, ref = link
        if course != self.master:
            return link
        return ("here", kind, self.ids.get(kind, {}).get(ref, "" if kind in self.ids else ref))

    def found(self, link: tuple) -> tuple:
        """The Blueprint's link, in the same form. One to the Master never matches."""
        course, kind, ref = link
        if course == self.master:
            return ("the Master", kind, ref)
        known = self.ids.get(kind)
        return ("here", kind, ref if known is None or ref in known.values() else "")

    def same(self, mine, theirs) -> bool:
        (a, la), (b, lb) = plain(mine), plain(theirs)
        return a == b and len(la) == len(lb) and all(
            self.wanted(x) == self.found(y) or (x[0] != self.master and x == y) for x, y in zip(la, lb))


def _plain_question(q: dict, groups: dict, link: Callable = lambda x: x) -> tuple:
    """A question without ids, to match one in each course."""
    def tidy(v):
        if isinstance(v, dict):
            kept = {k: tidy(x) for k, x in v.items()
                    if (not k.endswith("id") or k == "blank_id")
                    # Canvas fills in the plain text of an answer that has another form.
                    and not (k == "answer_text" and (v.get("answer_html") or v.get("numerical_answer_type")))}
            return tuple(sorted((k, repr(x)) for k, x in kept.items() if x not in (None, "", (), False)))
        if isinstance(v, list):
            return tuple(tidy(x) for x in v)
        if isinstance(v, str):
            text, links = plain(v)
            number = _qq._number(text)
            return (text, tuple(link(x) for x in links)) if links else text if number is None else number
        return float(v) if isinstance(v, int) and not isinstance(v, bool) else v
    out = {k: v for k, v in _qq.question(q).items() if k not in ("matches", "matching_answer_incorrect_matches")}
    # The choices a student sees: the copy keeps them, but not the field they were typed in.
    choices = sorted(str(m.get("text")) for m in q.get("matches") or [])
    return tidy({**out, "choices": choices, "group": groups.get(q.get("quiz_group_id"), "")})


def _plain_group(g: dict) -> tuple:
    return (str(g.get("name") or "").strip(), float(g.get("pick_count") or 0),
            float(g.get("question_points") or 0), bool(g.get("assessment_question_bank_id")))


def _without(these: list, those: list) -> list:
    """The indexes in `these` with no partner in `those`, each used once."""
    left, out = list(those), []
    for i, x in enumerate(these):
        if x in left:
            left.remove(x)
        else:
            out.append(i)
    return out


class Course:
    """One course, read once: `items[kind][id]`, `modules` (with their items; none with
    modules=False) and `groups`."""

    def __init__(self, read: Callable, course_id, modules: bool = True):
        self.read, self.id = read, str(course_id)
        base = f"/courses/{course_id}"
        self.modules = read(f"{base}/modules") if modules else []
        for m in self.modules:
            m["items"] = read(f"{base}/modules/{m['id']}/items")
        self.groups = {g["id"]: g.get("name") for g in read(f"{base}/assignment_groups")}
        assignments = read(f"{base}/assignments")
        self.graded = {a["id"]: a for a in assignments}
        self.items: dict[str, dict] = {
            "assignments": {str(a["id"]): a for a in assignments
                            if not a.get("quiz_id") and not a.get("discussion_topic")},
            "quizzes": {str(q["id"]): q for q in read(f"{base}/quizzes") if q.get("quiz_type") != "quizzes.next"},
            "discussion_topics": {str(d["id"]): d for d in read(f"{base}/discussion_topics")},
            "pages": {str(p["page_id"]): p for p in read(f"{base}/pages?include[]=body")}}
        for p in self.items["pages"].values():
            if "body" not in p:  # a Canvas that doesn't send the text with the list
                p.update(read(f"{base}/pages/{p['url']}"))
        self._questions: dict = {}

    def title(self, kind: str, ident: str) -> str:
        item = self.items[kind][ident]
        return str(item.get("title") or item.get("name") or "").strip()

    def assignment(self, kind: str, ident: str) -> dict:
        """The item's graded side: itself, or a quiz's or discussion's assignment."""
        item = self.items[kind][ident]
        return item if kind == "assignments" else self.graded.get(item.get("assignment_id"), {})

    def hidden(self, kind: str, ident: str) -> bool:
        """Assigned to no one, or only through its Assign-to cards."""
        item = self.items[kind][ident]
        if kind == "pages" or (kind == "discussion_topics" and not self.assignment(kind, ident)):
            # Canvas's lists don't say it for these: ask for each one, once.
            if "only_visible_to_overrides" not in item:
                ref = item["url"] if kind == "pages" else ident
                item["only_visible_to_overrides"] = self.read(
                    f"/courses/{self.id}/{kind}/{ref}/date_details").get("only_visible_to_overrides")
            return bool(item["only_visible_to_overrides"])
        return any(i.get("only_visible_to_overrides") for i in (item, self.assignment(kind, ident)))

    def new_quiz(self, kind: str, ident: str) -> bool:
        return kind == "assignments" and bool(self.items[kind][ident].get("is_quiz_lti_assignment"))

    def questions(self, ident: str) -> tuple:
        if ident not in self._questions:
            base = f"/courses/{self.id}/quizzes/{ident}"
            self._questions[ident] = (self.read(f"{base}/questions"), self.read(f"{base}/groups"))
        return self._questions[ident]

    def find(self, item: dict) -> tuple | None:
        """(kind, id) of what a module item points to; None for a header, link, file or tool."""
        kind = _MODULE_KIND.get(item.get("type") or "")
        if kind == "pages":
            ident = next((i for i, p in self.items["pages"].items() if p.get("url") == item.get("page_url")), "")
        else:
            ident = str(item.get("content_id") or "")
        return (kind, ident) if kind and ident in self.items[kind] else None

    def places(self, kind: str, ident: str) -> list:
        """The (module, its item) pairs that show it."""
        return [(m, i) for m in self.modules for i in m["items"] if self.find(i) == (kind, ident)]


def extra_questions(master: Course, mid: str, blueprint: Course, bid: str, links: Links) -> tuple:
    """(the Blueprint quiz's questions the Master's doesn't have, its extra groups, and
    whether the Master has some the Blueprint doesn't)."""
    (mq, mg), (bq, bg) = master.questions(mid), blueprint.questions(bid)
    names = [{g["id"]: str(g.get("name") or "").strip() for g in gs} for gs in (mg, bg)]
    a = [_plain_question(q, names[0], links.wanted) for q in mq]
    b = [_plain_question(q, names[1], links.found) for q in bq]
    ga, gb = [_plain_group(g) for g in mg], [_plain_group(g) for g in bg]
    return ([bq[i] for i in _without(b, a)], [bg[i] for i in _without(gb, ga)],
            bool(_without(a, b) or _without(ga, gb)))


def differences(master: Course, blueprint: Course, kind: str, mid: str, bid: str, links: Links) -> list:
    """What isn't the same, in plain words; [] when the copy is right."""
    a, b = master.items[kind][mid], blueprint.items[kind][bid]
    ga, gb = master.assignment(kind, mid), blueprint.assignment(kind, bid)

    def value(item, field):
        v = item.get(field)
        return None if v in ("", [], False, -1) and field != "points_possible" else v
    out = [word for word, f in _FIELDS[kind].items() if value(a, f) != value(b, f)]
    if kind != "assignments" and bool(ga) != bool(gb):
        out.append("graded or not")
    elif kind != "assignments" and ga:
        out += [w for w, f in _GRADED.items() if w not in out and value(ga, f) != value(gb, f)
                and not (kind == "quizzes" and f in (*DATES, "points_possible"))]
    if ga and gb and master.groups.get(ga.get("assignment_group_id")) != blueprint.groups.get(gb.get("assignment_group_id")):
        out.append("assignment group")
    if ga and gb and (_rubric(ga) != _rubric(gb) or
                      bool(ga.get("use_rubric_for_grading")) != bool(gb.get("use_rubric_for_grading"))):
        out.append("rubric")
    if not links.same(a.get(_TEXT[kind]), b.get(_TEXT[kind])):
        out.append("text or links")
    if bool(a.get("published")) != bool(b.get("published")):
        out.append("published or not")
    if master.hidden(kind, mid) and not blueprint.hidden(kind, bid):
        out.append("who it's assigned to")
    if kind == "quizzes":
        questions, groups, missing = extra_questions(master, mid, blueprint, bid, links)
        if questions or groups or missing:
            out.append("questions")
        elif _order(*master.questions(mid)) != _order(*blueprint.questions(bid)):
            out.append("the order of its questions")
        elif b.get("published") and b.get("points_possible") is not None and (
                float(b["points_possible"]) != _worth(*blueprint.questions(bid))):
            out.append("points students see")
    return out


def _order(questions: list, groups: list) -> list:
    """The questions every student gets, in order: Canvas lists them that way, and their
    `position` can be empty or out of date (L58). A group's come at random anyway."""
    return [q.get("question_name") for q in questions if not q.get("quiz_group_id")]


def _worth(questions: list, groups: list) -> float:
    """What a quiz's questions add up to. A published quiz can still show an older total."""
    return sum(float(q.get("points_possible") or 0) for q in questions if not q.get("quiz_group_id")) + sum(
        float(g.get("pick_count") or 0) * float(g.get("question_points") or 0) for g in groups)


def content(course: Course, kind: str, ident: str) -> str:
    """Everything `differences` compares, to tell whether the item changed since a preview."""
    item, graded = course.items[kind][ident], course.assignment(kind, ident)
    parts: list = [[item.get(f) for f in _FIELDS[kind].values()], [graded.get(f) for f in _GRADED.values()],
                   plain(item.get(_TEXT[kind])), bool(item.get("published")), course.hidden(kind, ident), _rubric(graded),
                   course.groups.get(graded.get("assignment_group_id")),
                   [(m.get("name"), i.get("position"), i.get("indent")) for m, i in course.places(kind, ident)]]
    if kind == "quizzes":
        questions, groups = course.questions(ident)
        names = {g["id"]: str(g.get("name") or "") for g in groups}
        parts += [[_plain_question(q, names) for q in questions], [_plain_group(g) for g in groups]]
    return repr(parts)


def _rubric(assignment: dict) -> list:
    return [(c.get("description"), c.get("points"), [(r.get("description"), r.get("points")) for r in c.get("ratings") or []])
            for c in assignment.get("rubric") or []]


def texts(course: Course, kind: str, ident: str) -> list:
    """Every text of an item a link can be in, a quiz's questions and answers included."""
    out = [str(course.items[kind][ident].get(_TEXT[kind]) or "")]
    return out + ([repr(q) for q in course.questions(ident)[0]] if kind == "quizzes" else [])

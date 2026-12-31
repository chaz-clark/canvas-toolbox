"""Copy chosen items from the Master to the Blueprint (blueprint_copy, #1122).

FakeCanvas does what a real one was seen to do on 2026-12-29 (lessons L69, L70): a copy
updates its own earlier copies in place, assigns new hidden work to everyone, leaves out
modules, and keeps questions, dates and publishing the Master no longer has.
"""
from __future__ import annotations

import copy
import re
import sys
from pathlib import Path

import pytest
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import blueprint_copy as bc  # noqa: E402

M, B = 30, 31
KEY = {"pages": "page_id"}
TEXT = {"assignments": "description", "quizzes": "description", "discussion_topics": "message", "pages": "body"}
WORD = {"assignments": "assignment", "quizzes": "quiz", "pages": "wiki_page"}


class Resp:
    links: dict = {}

    def __init__(self, body, status=200):
        self.body, self.status_code, self.text = body, status, "x"

    def json(self):
        return self.body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")


class FakeCanvas:
    def __init__(self):
        self.n = 1000
        self.c = {c: {"assignments": [], "quizzes": [], "discussion_topics": [], "pages": [], "modules": [],
                      "assignment_groups": [{"id": c * 10, "name": "Assignments"}],
                      "questions": {}, "groups": {}} for c in (M, B)}
        self.imports: list = []
        self.map: dict = {}        # (kind, the Master's id): the Blueprint's
        self.sent: list = []
        self.drop = False          # the connection drops after a copy has started
        self.broken: str | None = None
        self.keep_hidden_lost = False
        self.refuse_copy = 0       # refuse the copy with this number
        self.copies = 0
        self.publish_refused = False
        self.notes: list = []

    def new(self) -> int:
        self.n += 1
        return self.n

    # --- building a course
    def add(self, c, kind, title, module=None, **kw):
        ident = self.new()
        item = {KEY.get(kind, "id"): ident, ("name" if kind == "assignments" else "title"): title,
                TEXT[kind]: "", "published": True, "only_visible_to_overrides": False, **kw}
        if kind == "assignments":
            item = {"assignment_group_id": c * 10, "points_possible": 5, "due_at": None, **item}
        if kind == "quizzes":
            item.setdefault("quiz_type", "assignment")
            self.c[c]["questions"][ident], self.c[c]["groups"][ident] = [], []
        if kind == "pages":
            item["url"] = re.sub(r"\W+", "-", title.lower())
        self.c[c][kind].append(item)
        if module:
            self.place(c, module, kind, item)
        return ident

    def place(self, c, module, kind, item, **kw):
        mod = next((m for m in self.c[c]["modules"] if m["name"] == module), None)
        if mod is None:
            mod = {"id": self.new(), "name": module, "published": True, "_items": []}
            self.c[c]["modules"].append(mod)
        ref = {"page_url": item["url"]} if kind == "pages" else {"content_id": item["id"]}
        mod["_items"].append({"id": self.new(), "title": item.get("title") or item.get("name"), "indent": 0,
                              "type": {"assignments": "Assignment", "quizzes": "Quiz", "pages": "Page",
                                       "discussion_topics": "Discussion"}[kind], **ref, **kw})

    def item(self, c, kind, ident):
        return ident and next((i for i in self.c[c][kind] if str(i.get(KEY.get(kind, "id"))) == str(ident)
                     or i.get("url") == ident), None)

    def titled(self, c, kind, title):
        return [i for i in self.c[c][kind] if (i.get("title") or i.get("name")) == title]

    def in_module(self, c, name):
        return [i["title"] for m in self.c[c]["modules"] if m["name"] == name for i in m["_items"]]

    # --- Canvas's course copy
    def run_copy(self, select):
        for kind, idents in select.items():
            for ident in idents:
                src = self.item(M, kind, ident)
                old = self.item(B, kind, self.map.get((kind, str(ident))))
                new = copy.deepcopy(src)
                new[KEY.get(kind, "id")] = old[KEY.get(kind, "id")] if old else self.new()
                if "assignment_group_id" in new:
                    new["assignment_group_id"] = B * 10
                if kind == "quizzes":
                    new["points_possible"] = self.worth(M, int(ident)) + 5 * any(
                        q["question_name"] not in [x["question_name"] for x in self.c[M]["questions"][int(ident)]]
                        for q in self.c[B]["questions"].get(new["id"], []))
                self.map[(kind, str(ident))] = str(new[KEY.get(kind, "id")])
                if old:
                    new["only_visible_to_overrides"] = old["only_visible_to_overrides"]
                    new["published"] = old["published"] or src["published"]
                    if src.get("due_at") is None and old.get("due_at"):
                        new["due_at"] = old["due_at"]
                    old.clear()
                    old.update(new)
                else:
                    new["only_visible_to_overrides"] = False
                    self.c[B][kind].append(new)
                if kind == "quizzes":
                    self.copy_questions(int(ident), new["id"])
        for kind in TEXT:
            for item in self.c[B][kind]:
                item[TEXT[kind]] = self.to_blueprint(item[TEXT[kind]])

    def worth(self, c, ident):
        return sum(q["points_possible"] for q in self.c[c]["questions"][ident] if not q["quiz_group_id"]) + sum(
            g["pick_count"] * g["question_points"] for g in self.c[c]["groups"][ident])

    def copy_questions(self, src, dst):
        ms, bs = self.c[M], self.c[B]
        kept = [q for q in bs["questions"].get(dst, []) if q["question_name"] not in
                [x["question_name"] for x in ms["questions"][src]]]
        groups = [{**g, "id": self.new()} for g in ms["groups"][src]]
        ids = {a["id"]: b["id"] for a, b in zip(ms["groups"][src], groups)}
        bs["groups"][dst] = groups
        bs["questions"][dst] = [{**q, "id": self.new(), "quiz_group_id": ids.get(q.get("quiz_group_id"))}
                                for q in ms["questions"][src]] + kept

    def to_blueprint(self, html):
        def one(m):
            return f"/courses/{B}/{m[1]}/{self.map.get((m[1], m[2]), m[2])}"
        return re.sub(rf"/courses/{M}/([a-z_]+)/([\w-]+)", one, html)

    # --- the API
    def __call__(self, method, url, *, json=None, **kw):
        path = url.split("/api/v1", 1)[1].split("?")[0]
        if self.broken and self.broken in path:
            raise requests.ConnectionError("down")
        parts = path.strip("/").split("/")
        c, rest = int(parts[1]), parts[2:]
        data = self.c[c]
        if method != "GET":
            assert c == B, f"a write to the Master: {method} {path}"
            self.sent.append((method, "/".join(rest), copy.deepcopy(json)))
        if rest[0] == "content_migrations":
            return self.migrations(method, rest, json)
        if rest[0] == "modules":
            return self.modules(method, rest, json, data)
        if rest[0] == "quizzes" and len(rest) > 2:
            rows = data[rest[2]][int(rest[1])]
            if method == "DELETE":
                rows[:] = [r for r in rows if str(r["id"]) != rest[3]]
            return Resp({"quiz_groups": rows} if rest[2] == "groups" else copy.deepcopy(rows))
        if method == "GET" and len(rest) == 1:
            return Resp(copy.deepcopy(data[rest[0]]))
        if method == "DELETE":
            data[rest[0]] = [i for i in data[rest[0]] if str(i["id"]) != rest[1]]
            return Resp({})
        item = self.item(c, rest[0], rest[1])
        if method == "PUT":
            change = dict((json or {}).get(WORD.get(rest[0], ""), json or {}))
            if self.keep_hidden_lost:
                change.pop("only_visible_to_overrides", None)
            item.update(change)
        return Resp(copy.deepcopy(item))

    def migrations(self, method, rest, json):
        if rest[-1] == "migration_issues":
            return Resp([{"description": n} for n in self.notes])
        if method == "POST":
            self.copies += 1
            if self.copies == self.refuse_copy:
                return Resp({}, 400)
            self.run_copy(json["select"])
            self.imports.append({"id": self.new(), "migration_type": "course_copy_importer",
                                 "workflow_state": "completed", "settings": json["settings"]})
            if self.drop:
                self.drop = False
                raise requests.ConnectionError("dropped")
            return Resp(self.imports[-1])
        if rest[-1] == "asset_id_mapping":
            out: dict = {"modules": {str(a["id"]): str(b["id"]) for a in self.c[M]["modules"]
                                     for b in self.c[B]["modules"] if a.get("copied_to") == b["id"]}}
            for (kind, a), b in self.map.items():
                out.setdefault(kind, {})[a] = b
            return Resp(out)
        return Resp(copy.deepcopy(self.imports if len(rest) == 1 else
                                  next(m for m in self.imports if str(m["id"]) == rest[1])))

    def modules(self, method, rest, json, data):
        if len(rest) == 1:
            if method == "POST":
                data["modules"].append({"id": self.new(), "published": False, "_items": [], **json["module"]})
                return Resp({k: v for k, v in data["modules"][-1].items() if k != "_items"})
            return Resp([{k: v for k, v in m.items() if k != "_items"} for m in data["modules"]])
        mod = next(m for m in data["modules"] if str(m["id"]) == rest[1])
        if method == "PUT" and self.publish_refused:
            return Resp({}, 403)
        if method == "PUT":
            mod.update(json["module"])
            return Resp({k: v for k, v in mod.items() if k != "_items"})
        if method == "POST":
            entry = {"id": self.new(), **json["module_item"]}
            kind = {"Quiz": "quizzes", "Page": "pages", "Assignment": "assignments"}.get(entry["type"], "discussion_topics")
            item = self.item(B, kind, entry.get("content_id") or entry.get("page_url"))
            entry["title"] = item.get("title") or item.get("name")
            mod["_items"].insert(int(entry["position"]) - 1, entry)
            return Resp(entry)
        if len(rest) == 2:
            return Resp({k: v for k, v in mod.items() if k != "_items"})
        return Resp([{**i, "position": n} for n, i in enumerate(mod["_items"], 1)])


@pytest.fixture
def canvas(monkeypatch):
    """A Master and a Blueprint that holds a copy of it, both as they were on day one."""
    fake = FakeCanvas()
    fake.add(M, "assignments", "Essay", "Week 1", description=f'<a href="/courses/{M}/assignments/syllabus">s</a>')
    quiz = fake.add(M, "quizzes", "Quiz one", "Week 1")
    question(fake, quiz, "Upload A", group="Versions")
    question(fake, quiz, "Upload B", group="Versions")
    fake.add(M, "pages", "Home", front_page=True, body=f'<a href="/courses/{M}/quizzes/{quiz}">quiz</a>')
    fake.run_copy({k: [i[KEY.get(k, "id")] for i in fake.c[M][k]] for k in TEXT})
    fake.imports.append({"id": 1, "migration_type": "course_copy_importer", "workflow_state": "completed",
                         "settings": {"source_course_id": str(M)}})
    for kind, title in (("assignments", "Essay"), ("quizzes", "Quiz one")):
        fake.place(B, "Week 1", kind, fake.titled(B, kind, title)[0])
    monkeypatch.setattr(bc._cr, "request", lambda method, url, **kw: fake(method, url, **kw))
    monkeypatch.setattr(bc._cr, "settle", lambda check: check())
    monkeypatch.setattr(bc.guard, "enforce", lambda **kw: fake.__dict__.setdefault("guarded", []).append(kw))
    monkeypatch.setattr(bc.time, "sleep", lambda s: None)
    monkeypatch.setattr(bc, "BASE_URL", "https://canvas.test")
    monkeypatch.setattr(bc, "TOKEN", "t")
    monkeypatch.setenv("MASTER_COURSE_ID", str(M))
    monkeypatch.setenv("BLUEPRINT_COURSE_ID", str(B))
    return fake


def question(fake, quiz, name, group=None, text="<p>Q</p>", c=M):
    gid = None
    if group:
        groups = fake.c[c]["groups"][quiz]
        gid = next((g["id"] for g in groups if g["name"] == group), None)
        if gid is None:
            gid = fake.new()
            groups.append({"id": gid, "name": group, "pick_count": 1, "question_points": 3})
    fake.c[c]["questions"][quiz].append({"id": fake.new(), "question_name": name, "question_text": text,
                                        "question_type": "file_upload_question", "points_possible": 3,
                                        "quiz_group_id": gid, "answers": []})


def go(capsys, *args):
    """Preview, then copy exactly that. (exit code, the preview, the report)"""
    assert bc.main(list(args)) == 0
    preview = capsys.readouterr().out
    code = re.search(r"--plan (\w+)", preview)
    if not code:
        return 0, preview, ""
    rc = bc.main([*args, "--apply", "--plan", code[1]])
    out = capsys.readouterr()
    return rc, preview, out.out + out.err


def test_nothing_to_copy_when_the_blueprint_is_the_same(canvas, capsys):
    rc, preview, _ = go(capsys, "--all-changed")
    assert rc == 0 and "0 item(s) to copy, 3 already the same" in preview and not canvas.sent


def test_a_preview_changes_nothing(canvas, capsys):
    canvas.add(M, "assignments", "New", "Week 1")
    assert bc.main(["--all-changed"]) == 0
    assert "+ New (assignment, 'Week 1'): will be added" in capsys.readouterr().out
    assert not canvas.sent and {g["mode"] for g in canvas.guarded} == {"read", "preview"}


def test_a_new_item_is_added_once_in_its_place(canvas, capsys):
    essay = canvas.titled(M, "assignments", "Essay")[0]
    ident = canvas.add(M, "quizzes", "Reserve", only_visible_to_overrides=True,
                       description=f'<a href="/courses/{M}/assignments/{essay["id"]}">e</a>')
    question(canvas, ident, "R")
    week = canvas.c[M]["modules"][0]
    canvas.place(M, "Week 1", "quizzes", canvas.item(M, "quizzes", ident), completion_requirement={"type": "must_submit"})
    week["_items"].insert(1, week["_items"].pop())
    rc, _, report = go(capsys, "--title", "Reserve")
    assert (rc, "Done: Reserve (quiz)" in report) == (0, True), report
    assert canvas.in_module(B, "Week 1") == ["Essay", "Reserve", "Quiz one"]
    made = canvas.titled(B, "quizzes", "Reserve")
    assert len(made) == 1 and made[0]["only_visible_to_overrides"] is True
    assert canvas.c[B]["modules"][0]["_items"][1]["completion_requirement"] == {"type": "must_submit"}
    # Hidden again before anything else is done with it.
    writes = [m + " " + p for m, p, _ in canvas.sent]
    assert writes[1].startswith("PUT quizzes/") and "BEFORE the Course Sections" in report and "Reserve." in report
    canvas.sent.clear()
    assert "0 item(s) to copy" in go(capsys, "--title", "Reserve")[1] and not canvas.sent


def test_a_quiz_is_replaced_in_place_and_loses_the_old_question(canvas, capsys):
    before = canvas.titled(B, "quizzes", "Quiz one")[0]["id"]
    question(canvas, before, "Old one", c=B)
    canvas.titled(M, "quizzes", "Quiz one")[0]["time_limit"] = 30
    rc, preview, report = go(capsys, "--title", "Quiz one")
    assert "time limit; questions" in preview and "DELETED" in preview and "question(s) Old one" in preview
    after = canvas.titled(B, "quizzes", "Quiz one")
    assert rc == 0 and [q["id"] for q in after] == [before] and after[0]["time_limit"] == 30
    assert [q["question_name"] for q in canvas.c[B]["questions"][before]] == ["Upload A", "Upload B"]
    # Copied again after the deletion: that sets the quiz's points right (L69).
    assert [m for m, p, _ in canvas.sent if p == "content_migrations"] == ["POST", "POST"]


def test_what_a_copy_leaves_behind_is_set(canvas, capsys):
    canvas.titled(B, "assignments", "Essay")[0].update(due_at="2027-01-09T06:59:00Z")
    canvas.titled(M, "assignments", "Essay")[0].update(published=False)
    rc, preview, _ = go(capsys, "--title", "Essay")
    assert "due date; published or not" in preview
    essay = canvas.titled(B, "assignments", "Essay")[0]
    assert rc == 0 and essay["due_at"] is None and essay["published"] is False


@pytest.mark.parametrize("kind", ["pages", "discussion_topics"])
def test_a_hidden_page_or_discussion_stays_hidden(canvas, capsys, kind):
    canvas.add(M, kind, "Secret", only_visible_to_overrides=True)
    rc, _, _ = go(capsys, "--title", "Secret")
    assert rc == 0 and canvas.titled(B, kind, "Secret")[0]["only_visible_to_overrides"] is True
    assert canvas.sent[1][1].endswith("/date_details")


def test_work_still_assigned_to_everyone_is_reported(canvas, capsys):
    canvas.keep_hidden_lost = True
    canvas.add(M, "assignments", "Secret", only_visible_to_overrides=True)
    rc, _, report = go(capsys, "--title", "Secret")
    assert rc == 1 and "Not done: Secret (assignment): who it's assigned to" in report and "0 of 1" in report


def test_a_same_title_item_no_copy_brought_is_left_alone(canvas, capsys):
    for c in (M, B):
        canvas.add(c, "assignments", "Twin")
    rc, preview, _ = go(capsys, "--all-changed")
    assert rc == 0 and "would appear twice" in preview and "Twin" in preview and not canvas.sent
    rc, _, report = go(capsys, "--all-changed", "--second-copy", "Twin")
    assert len(canvas.titled(B, "assignments", "Twin")) == 2 and "another item with this title" in report


def test_new_modules_new_quizzes_and_what_only_the_blueprint_has(canvas, capsys):
    canvas.add(M, "discussion_topics", "Talk", "Week 9")
    canvas.add(M, "assignments", "NQ", "Week 9", is_quiz_lti_assignment=True)
    canvas.c[M]["modules"][-1]["_items"].append({"id": 5, "type": "SubHeader", "title": "Head"})
    canvas.add(B, "pages", "Only here")
    rc, preview, _ = go(capsys, "--module", "Week 9")
    assert rc == 0 and canvas.in_module(B, "Week 9") == ["Talk"]
    for text in ("- Week 9", "NQ (assignment, 'Week 9'): a New Quiz", "Head (a SubHeader", "Only here (page)"):
        assert text in preview


def test_a_link_left_to_the_master_is_reported(canvas, capsys, monkeypatch):
    canvas.add(M, "pages", "Linked", body=f'<a href="/courses/{M}/assignments/1">x</a>')
    monkeypatch.setattr(canvas, "to_blueprint", lambda html: html)
    rc, _, report = go(capsys, "--title", "Linked")
    assert rc == 1 and "1 link(s) still lead to the Master" in report


def test_after_a_dropped_connection_the_copy_isnt_started_twice(canvas, capsys):
    canvas.add(M, "assignments", "New")
    canvas.drop = True
    rc, _, report = go(capsys, "--title", "New")
    assert rc == 0, report
    assert "Done: New" in report and len(canvas.titled(B, "assignments", "New")) == 1
    assert [p for m, p, _ in canvas.sent if m == "POST"] == ["content_migrations"]


@pytest.mark.parametrize("change,why", [
    (lambda c: c.imports.clear(), "doesn't hold an earlier copy"),
    (lambda c: c.imports[0]["settings"].update(source_course_id="99"), "doesn't hold an earlier copy"),
    (lambda c: c.imports.append({**c.imports[0], "id": 2, "workflow_state": "running"}), "still running"),
    (lambda c: setattr(c, "broken", "content_migrations"), "Nothing was copied"),
    (lambda c: setattr(c, "broken", "quizzes"), "Nothing was copied"),
])
def test_it_refuses(canvas, capsys, change, why):
    canvas.add(M, "assignments", "New")
    change(canvas)
    assert bc.main(["--all-changed"]) == 2
    assert why in capsys.readouterr().err and not canvas.sent


def test_an_import_nobody_finished_doesnt_block(canvas, capsys):
    canvas.imports.append({**canvas.imports[0], "id": 2, "workflow_state": "waiting_for_select"})
    assert bc.main(["--all-changed"]) == 0


def test_apply_copies_only_what_was_previewed(canvas, capsys):
    canvas.add(M, "assignments", "New")
    assert bc.main(["--all-changed"]) == 0
    code = re.search(r"--plan (\w+)", capsys.readouterr().out)[1]
    canvas.add(M, "assignments", "Newer")
    assert bc.main(["--all-changed", "--apply", "--plan", code]) == 2
    assert "isn't what was previewed" in capsys.readouterr().err and not canvas.sent
    with pytest.raises(SystemExit):
        bc.main(["--all-changed", "--apply"])


def test_apply_checks_the_blueprint_before_writing(canvas, capsys):
    canvas.add(M, "assignments", "New")
    go(capsys, "--title", "New")
    last = canvas.guarded[-1]
    assert (last["course_id"], last["mode"], last["allow_override"]) == (str(B), "write", False)
    assert all(g["mode"] == "read" for g in canvas.guarded if g["course_id"] == str(M))


def test_a_wrong_title_or_module_is_named(canvas, capsys):
    for args in (["--title", "Nope"], ["--module", "Nope"]):
        assert bc.main(args) == 2
        assert "Nope" in capsys.readouterr().err


def test_a_question_the_preview_didnt_name_is_never_deleted(canvas, capsys):
    """Both quizzes have one "Upload A", but the Blueprint's isn't from the Master."""
    ident = canvas.titled(B, "quizzes", "Quiz one")[0]["id"]
    mine = canvas.titled(M, "quizzes", "Quiz one")[0]["id"]
    canvas.c[M]["questions"][mine][0]["question_text"] = "<p>changed</p>"
    question(canvas, ident, "Upload A", text="<p>the Blueprint's own</p>", c=B)
    real = canvas.copy_questions

    def keeps_it(src, dst):
        own = [q for q in canvas.c[B]["questions"][dst] if "own" in q["question_text"]]
        real(src, dst)
        canvas.c[B]["questions"][dst] += own
    canvas.copy_questions = keeps_it
    canvas.c[B]["questions"][ident].pop(0)  # so the counts by name are equal
    rc, preview, report = go(capsys, "--title", "Quiz one")
    assert "DELETED" not in preview and rc == 1 and "the preview didn't name" in report
    assert not [p for m, p, _ in canvas.sent if m == "DELETE"]
    rc, preview, report = go(capsys, "--title", "Quiz one")
    assert "Upload A (1 of the 2 with this name)" in preview and rc == 0, report
    assert "own" not in str(canvas.c[B]["questions"][ident])


def test_a_refused_second_copy_leaves_the_quiz_different(canvas, capsys):
    ident = canvas.titled(B, "quizzes", "Quiz one")[0]["id"]
    question(canvas, ident, "Old one", c=B)
    canvas.refuse_copy = 2
    rc, _, report = go(capsys, "--title", "Quiz one")
    assert rc == 1 and "Stopped partway" in report and "Nothing was copied" not in report
    rc, preview, _ = go(capsys, "--title", "Quiz one")
    assert "points students see" in preview and rc == 0
    assert "0 item(s) to copy" in go(capsys, "--title", "Quiz one")[1]


def test_a_refused_copy_says_nothing_was_copied(canvas, capsys):
    canvas.add(M, "assignments", "New")
    canvas.refuse_copy = 1
    rc, _, report = go(capsys, "--title", "New")
    assert rc == 1 and "Nothing was copied" in report and "partway" not in report


@pytest.mark.parametrize("change", [
    lambda c: c.titled(B, "pages", "Home")[0].update(body="edited in the Blueprint since"),
    lambda c: c.titled(M, "assignments", "New")[0].update(description="edited in the Master since"),
    lambda c: c.titled(M, "assignments", "New")[0].update(only_visible_to_overrides=True),
    lambda c: c.place(B, "Week 9", "pages", c.titled(B, "pages", "Home")[0]),
])
def test_any_change_since_the_preview_stops_it(canvas, capsys, change):
    canvas.add(M, "assignments", "New", "Week 9")
    canvas.titled(M, "pages", "Home")[0]["body"] = "new text"
    canvas.titled(B, "pages", "Home")[0]["body"] = "old text"
    assert bc.main(["--all-changed"]) == 0
    code = re.search(r"--plan (\w+)", capsys.readouterr().out)[1]
    change(canvas)
    assert bc.main(["--all-changed", "--apply", "--plan", code]) == 2 and not canvas.sent


def test_a_new_module_that_stays_unpublished_is_reported(canvas, capsys):
    canvas.add(M, "assignments", "New", "Week 9")
    canvas.publish_refused = True
    rc, _, report = go(capsys, "--title", "New")
    assert rc == 1 and "publishing module 'Week 9': Not done" in report


def test_two_modules_with_the_title_get_no_third(canvas, capsys):
    canvas.add(M, "assignments", "New", "Week 1")
    canvas.c[B]["modules"].append({"id": 77, "name": "Week 1", "published": True, "_items": []})
    rc, preview, report = go(capsys, "--title", "New")
    assert "more than one module with this title" in preview and rc == 1 and "isn't in module 'Week 1'" in report
    assert len(canvas.c[B]["modules"]) == 2


def test_a_stop_after_the_copy_names_hidden_work(canvas, capsys):
    canvas.add(M, "assignments", "Secret", only_visible_to_overrides=True)
    real = canvas.run_copy
    canvas.run_copy = lambda select: (real(select), setattr(canvas, "broken", "asset_id_mapping"))
    rc, _, report = go(capsys, "--title", "Secret")
    assert rc == 1 and "assigned to EVERYONE in the Blueprint: Secret" in report


def test_canvas_notes_about_the_copy_are_passed_on(canvas, capsys):
    canvas.add(M, "assignments", "New")
    canvas.notes = ["Missing links found"]
    assert "Missing links found" in go(capsys, "--title", "New")[2]


def header(fake, c, module, title, at=None):
    items = next(m for m in fake.c[c]["modules"] if m["name"] == module)["_items"]
    items.insert(len(items) if at is None else at, {"id": fake.new(), "type": "SubHeader", "title": title})


def test_an_item_recreated_in_the_master_isnt_copied_beside_its_old_copy(canvas, capsys):
    canvas.c[M]["assignments"].clear()
    canvas.add(M, "assignments", "Essay")
    rc, preview, _ = go(capsys, "--title", "Essay")
    assert "would appear twice" in preview and not canvas.sent


def test_a_new_item_lands_beside_the_text_headers_as_in_the_master(canvas, capsys):
    """Essay, [Part 2], Not copied, New, Quiz one."""
    canvas.add(M, "assignments", "Not copied", "Week 1")
    canvas.add(M, "assignments", "New", "Week 1")
    items = canvas.c[M]["modules"][0]["_items"]
    items.append(items.pop(1))
    header(canvas, M, "Week 1", "Part 2", 1)
    header(canvas, B, "Week 1", "Part 2", 1)
    header(canvas, B, "Week 1", "Only here")
    rc, _, report = go(capsys, "--title", "New")
    assert rc == 0, report
    assert canvas.in_module(B, "Week 1") == ["Essay", "Part 2", "New", "Quiz one", "Only here"]


def test_only_the_item_out_of_place_is_reported(canvas, capsys):
    canvas.add(M, "assignments", "New", "Week 1")
    canvas.c[B]["modules"][0]["_items"].reverse()
    rc, preview, report = go(capsys, "--title", "New")
    assert rc == 0 and "In another place" not in preview, report
    assert "Essay (assignment, 'Week 1'): its place" in go(capsys, "--all-changed")[1]


def test_an_old_link_to_the_master_is_a_difference(canvas, capsys):
    essay = canvas.titled(B, "assignments", "Essay")[0]
    essay["description"] = essay["description"].replace(f"/{B}/", f"/{M}/")
    rc, preview, _ = go(capsys, "--all-changed")
    assert rc == 0 and "~ Essay" in preview and f"/courses/{B}/" in canvas.titled(B, "assignments", "Essay")[0]["description"]


@pytest.mark.parametrize("old,new", [
    ('<img src="/courses/30/files/1" alt="a">', '<img src="/courses/30/files/2" alt="a">'),
    ('<img src="/courses/30/files/1" alt="a">', '<img src="/courses/30/files/1" alt="b">'),
])
def test_a_changed_image_in_a_question_is_a_difference(canvas, capsys, old, new):
    canvas.map.update({("files", "1"): "901", ("files", "2"): "902"})
    mine, theirs = (canvas.titled(c, "quizzes", "Quiz one")[0]["id"] for c in (M, B))
    canvas.c[M]["questions"][mine][0]["question_text"] = old
    canvas.c[B]["questions"][theirs][0]["question_text"] = canvas.to_blueprint(old)
    assert "0 item(s) to copy" in go(capsys, "--title", "Quiz one")[1]
    canvas.c[M]["questions"][mine][0]["question_text"] = new
    assert "Different now: questions" in (bc.main(["--title", "Quiz one"]), capsys.readouterr().out)[1]


def test_everything_names_missing_headers_and_the_blueprints_own_modules(canvas, capsys):
    header(canvas, M, "Week 1", "Part 2")
    canvas.c[B]["modules"].append({"id": 77, "name": "Old week", "published": True, "_items": []})
    preview = go(capsys, "--all-changed")[1]
    assert "Part 2 (a SubHeader in module 'Week 1')" in preview and "- Old week" in preview


@pytest.mark.parametrize("positions", [(1, None, 4), (None, None, None), (3, 1, 2)])
def test_question_order_is_the_order_canvas_lists_them_not_their_position(canvas, capsys, positions):
    """#1126, L58: an empty position moved a question to the front, a false alarm no copy cleared."""
    mine, theirs = (canvas.titled(c, "quizzes", "Quiz one")[0]["id"] for c in (M, B))
    for name, position in zip("abc", positions):
        question(canvas, mine, name)
        question(canvas, theirs, name, c=B)
        canvas.c[M]["questions"][mine][-1]["position"] = position
        canvas.c[B]["questions"][theirs][-1]["position"] = "abc".index(name) + 1
    bc.main(["--title", "Quiz one"])
    assert "the order of its questions" not in capsys.readouterr().out
    canvas.c[B]["questions"][theirs].reverse()  # a real difference, whatever the positions say
    bc.main(["--title", "Quiz one"])
    assert "the order of its questions" in capsys.readouterr().out


# --- Renaming the Blueprint's module (#1127) ----------------------------------------------

@pytest.fixture
def renamed(canvas):
    """Week 1 was copied to the Blueprint, then renamed in the Master."""
    mine, theirs = canvas.c[M]["modules"][0], canvas.c[B]["modules"][0]
    mine["copied_to"], mine["name"] = theirs["id"], "Week 1: Start"
    return canvas


NEW = ("--rename-module", "Week 1: Start")


def test_a_module_gets_the_masters_title_and_only_that_changes(renamed, capsys):
    items = copy.deepcopy(renamed.c[B]["modules"][0]["_items"])
    rc, preview, report = go(capsys, *NEW)
    assert rc == 0 and "'Week 1' becomes 'Week 1: Start'" in preview and "Done: Week 1: Start" in report
    module = renamed.c[B]["modules"][0]
    assert module["name"] == "Week 1: Start" and module["_items"] == items
    assert [(m, j) for m, _, j in renamed.sent] == [("PUT", {"module": {"name": "Week 1: Start"}})]
    renamed.sent.clear()
    rc, preview, _ = go(capsys, *NEW)  # again: nothing to do
    assert rc == 0 and "has the Master's title already" in preview and not renamed.sent


def test_the_copy_preview_says_how_to_rename_it(renamed, capsys):
    bc.main(["--all-changed"])
    assert "'Week 1: Start' is 'Week 1' in the Blueprint" in (out := capsys.readouterr().out) and "--rename-module" in out


@pytest.mark.parametrize("name", ["Week 1: Start", "week 1 start"])  # an update would find both
def test_a_title_the_blueprint_already_has_is_refused(renamed, capsys, name):
    renamed.c[B]["modules"].append({"id": 5, "name": name, "published": True, "_items": []})
    assert bc.main(list(NEW)) == 2
    assert "already has another module titled" in capsys.readouterr().err and not renamed.sent


def test_a_chain_of_renames_goes_in_the_order_asked(renamed, capsys):
    renamed.c[M]["modules"].append({"id": 8, "name": "Week 1", "published": True, "_items": [], "copied_to": 9})
    renamed.c[B]["modules"].append({"id": 9, "name": "Week 0", "published": True, "_items": []})
    assert bc.main(["--rename-module", "Week 1"]) == 2  # the Blueprint's Week 1 still has that title
    capsys.readouterr()
    rc, _, report = go(capsys, *NEW, "--rename-module", "Week 1")
    assert rc == 0, report
    assert [m["name"] for m in renamed.c[B]["modules"]] == ["Week 1: Start", "Week 1"]


@pytest.mark.parametrize("title, why", [("Week 9", "has no module titled"), ("Own", "no module that's a copy")])
def test_a_module_it_cant_place_is_refused(renamed, capsys, title, why):
    renamed.c[M]["modules"].append({"id": 8, "name": "Own", "published": True, "_items": []})
    assert bc.main(["--rename-module", title]) == 2
    assert why in capsys.readouterr().err and not renamed.sent


def test_a_changed_plan_or_a_mix_with_copying_is_refused(renamed, capsys):
    assert bc.main([*NEW, "--apply", "--plan", "stale"]) == 2 and not renamed.sent
    with pytest.raises(SystemExit):
        bc.main([*NEW, "--all-changed"])


def test_a_refused_rename_is_not_done_and_the_rest_arent_tried(renamed, capsys):
    renamed.c[M]["modules"].append({"id": 8, "name": "Week 2 new", "published": True, "_items": [], "copied_to": 9})
    renamed.c[B]["modules"].append({"id": 9, "name": "Week 2", "published": True, "_items": []})
    renamed.publish_refused = True  # every module change
    rc, _, report = go(capsys, *NEW, "--rename-module", "Week 2 new")
    assert rc == 1 and "Not done: Week 1: Start" in report and "Not tried: Week 2 new" in report


def test_something_else_changing_with_the_title_is_not_done(renamed, capsys, monkeypatch):
    real = bc._send

    def also_unpublishes(*a):
        out = real(*a)
        renamed.c[B]["modules"][0]["published"] = False
        return out
    monkeypatch.setattr(bc, "_send", also_unpublishes)
    rc, _, report = go(capsys, *NEW)
    assert rc == 1 and "this changed too: published" in report


def test_the_approval_says_it_renames_and_copies_nothing():
    import grade_guardian as gg
    renames = gg._content_sentence("blueprint_copy.py", 'blueprint_copy.py --rename-module "Week 1" --apply', "ABC 101")
    copies = gg._content_sentence("blueprint_copy.py", "blueprint_copy.py --all-changed --apply", "ABC 101")
    assert renames[0].startswith("Rename the modules") and copies[0].startswith("Copy the items")


@pytest.mark.parametrize("live, copied, says", [
    ([{"id": 7, "name": "Week 1"}], {"3": "7"}, "the Blueprint calls it 'Week 1'"),
    ([{"id": 7, "name": "Week 5"}], {}, "it isn't in the Blueprint"),
    ([{"id": 7, "name": "Week 1"}], None, "no exact match"),            # Canvas's record couldn't be read
    ([], {"3": "7"}, "no exact match"),                                 # nor its modules
    ([{"id": 7, "name": "Week 1: Start"}], None, "the Blueprint copy is older"),
])
def test_an_update_says_why_it_found_no_module(live, copied, says):
    import blueprint_sync as bs
    assert says in bs._why_not_matched({"title": "Week 1: Start", "canvas_id": 3}, live, copied)

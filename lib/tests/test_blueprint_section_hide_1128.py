"""Assign the Blueprint's hidden work to no one in its Course Sections (#1128, part B)."""
from __future__ import annotations

import copy
import re

import pytest
import requests

import blueprint_copy as bc
import blueprint_section_hide as bh
import canvas_course_guard as guard

B, S1, S2 = 31, 41, 42
KINDS = ("assignments", "quizzes", "discussion_topics", "pages")


class Resp:
    links: dict = {}

    def __init__(self, body, status=200):
        self.body, self.status_code, self.content, self.text = body, status, b"x", str(body)

    def json(self):
        return copy.deepcopy(self.body)

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code))


class Canvas:
    def __init__(self):
        self.c = {c: {k: [] for k in KINDS} for c in (B, S1, S2)}
        self.attached = [S1, S2]
        self.sent: list = []
        self.ignores = self.down = False
        n = 0
        for c in self.c:
            for kind in KINDS:
                for name in ("Reserve", "Open"):
                    n += 1
                    item = {"id": n, "title": f"{name} {kind}", "published": c != B and name == "Open",
                            "only_visible_to_overrides": c == B and name == "Reserve", "cards": [],
                            "is_master_course_child_content": c != B}
                    if kind == "assignments":
                        item["name"] = item.pop("title")
                    if kind == "pages":
                        item.update(page_id=n, url=f"{name}-page".lower(), body="")
                    self.c[c][kind].append(item)

    def item(self, c, kind, name="Reserve"):
        return next(i for i in self.c[c][kind] if (i.get("title") or i.get("name")).startswith(name))

    def __call__(self, method, url, *, json=None, **kw):
        c, *rest = url.split("/courses/", 1)[1].split("?")[0].split("/")
        course = self.c[int(c)]
        if rest[0] == "blueprint_templates":
            return Resp([{"id": i, "name": f"Course {i}"} for i in self.attached])
        if rest[0] == "assignment_groups":
            return Resp([])
        if method != "GET":
            self.sent.append((int(c), "/".join(rest), json))
            if self.down:
                raise requests.ConnectionError("down")
        if len(rest) == 1:
            # As Canvas does: the lists don't say who a page or a discussion is assigned to.
            return Resp([{k: v for k, v in i.items() if k != "only_visible_to_overrides" or rest[0] in KINDS[:2]}
                         for i in course[rest[0]]])
        found = next(i for i in course[rest[0]] if rest[1] in (str(i["id"]), i.get("url")))
        if method == "PUT" and not self.ignores:
            found["only_visible_to_overrides"] = next(
                v["only_visible_to_overrides"] if isinstance(v, dict) else v for v in json.values())
        return Resp({"only_visible_to_overrides": found["only_visible_to_overrides"], "overrides": found["cards"],
                     "visible_to_everyone": not found["only_visible_to_overrides"]})


@pytest.fixture
def canvas(monkeypatch):
    fake = Canvas()
    fake.guarded = []
    monkeypatch.setattr(bc._cr, "request", lambda method, url, **kw: fake(method, url, **kw))
    monkeypatch.setattr(bh.guard, "enforce", lambda **kw: fake.guarded.append(kw))
    monkeypatch.setattr(bc, "BASE_URL", "https://canvas.test")
    monkeypatch.setattr(bc, "TOKEN", "t")
    for k in [k for k in bh.os.environ if re.fullmatch(r"S\d+_COURSE_ID", k)]:
        monkeypatch.delenv(k)
    monkeypatch.setenv("BLUEPRINT_COURSE_ID", str(B))
    monkeypatch.setenv("S1_COURSE_ID", str(S1))
    monkeypatch.setenv("S2_COURSE_ID", str(S2))
    return fake


def go(capsys, *args):
    assert bh.main(list(args)) == 0
    preview = capsys.readouterr().out
    code = re.search(r"--plan (\w+)", preview)
    if not code:
        return 0, preview, ""
    rc = bh.main([*args, "--apply", "--plan", code[1]])
    out = capsys.readouterr()
    return rc, preview, out.out + out.err


def test_hidden_work_is_assigned_to_no_one_in_every_section_and_a_rerun_changes_nothing(canvas, capsys):
    rc, preview, report = go(capsys)
    assert rc == 0 and "8 to assign to no one" in preview and "8 of 8 are assigned to no one now" in report
    assert "Next: publish" in report
    for c in (S1, S2):
        for kind in KINDS:
            assert canvas.item(c, kind)["only_visible_to_overrides"] is True
            assert canvas.item(c, kind, "Open")["only_visible_to_overrides"] is False
    assert {c for c, *_ in canvas.sent} == {S1, S2} and len(canvas.sent) == 8
    writes = [g for g in canvas.guarded if g["mode"] == "write"]
    assert [g["course_id"] for g in writes] == [str(S1), str(S2)] and all(g["hide_only"] for g in writes)
    canvas.sent.clear()
    _, again, _ = go(capsys)
    assert not canvas.sent and "Nothing to change" in again and "8 already are" in again and "Next: publish" in again


def test_a_graded_discussion_is_set_on_its_assignment(canvas, capsys):
    for c in (B, S1):
        talk = canvas.item(c, "discussion_topics")
        talk["assignment_id"] = 900 + c
        canvas.c[c]["assignments"].append({"id": 900 + c, "name": "Talk", "discussion_topic": {"id": talk["id"]}, "cards": [],
                                           "published": False, "only_visible_to_overrides": c == B})
    go(capsys, "--section", "S1", "--title", "Reserve discussion_topics")
    assert canvas.sent == [(S1, f"assignments/{900 + S1}", {"assignment": {"only_visible_to_overrides": True}})]


@pytest.mark.parametrize("cards, words", [
    ([{"student_ids": [5, 6], "students": [{"id": 5, "name": "Pat Example (fake)"}]}], "Assign-to cards for 2 students"),
    ([{"course_section_id": 8}], "1 whole section or group"),
    ([{"student_ids": [5], "context_module_id": 3}], "1 student, from its module"),
])
@pytest.mark.parametrize("limited", [False, True])
def test_an_item_with_a_card_is_named_and_left(canvas, capsys, cards, words, limited):
    canvas.item(S1, "quizzes").update(cards=cards, only_visible_to_overrides=limited)
    _, preview, report = go(capsys, "--section", "s1")
    assert len(canvas.sent) == 3 and not any("quizzes" in path for _, path, _ in canvas.sent)
    assert words in preview and "Pat" not in preview + report
    assert ("Don't publish this work" in report) is not limited
    assert ("students on the Assign-to cards above should see" in preview + report) is False  # S2 wasn't looked at
    canvas.attached = [S1]
    bh.main(["--section", "S1"])
    assert ("students on the Assign-to cards above should see" in go(capsys, "--section", "S1")[1]) is limited


@pytest.mark.parametrize("change", [{"unpublishable": False}, {"can_unpublish": False}])
def test_published_there_with_student_work_is_left(canvas, capsys, change):
    canvas.item(S1, "quizzes").update(published=True, **change)
    _, preview, _ = go(capsys, "--title", "Reserve quizzes", "--section", "S1")
    assert not canvas.sent and "has student work" in preview and "Don't publish" in preview


def test_published_there_without_student_work_is_hidden_and_flagged(canvas, capsys):
    canvas.item(S1, "quizzes")["published"] = True
    rc, preview, _ = go(capsys, "--title", "Reserve quizzes", "--section", "S1")
    assert rc == 0 and "students can see it now" in preview and canvas.item(S1, "quizzes")["published"] is True


def test_what_isnt_there_or_isnt_certain_is_left(canvas, capsys):
    canvas.c[S1]["pages"] = []
    canvas.c[S1]["quizzes"].append({**canvas.item(S1, "quizzes"), "id": 999})
    canvas.item(B, "assignments")["cards"] = [{"student_ids": [5]}]
    _, preview, _ = go(capsys, "--section", "S1")
    assert "isn't there yet" in preview and "more than one has this title" in preview
    assert "in the Blueprint, so it isn't assigned to no one there" in preview and len(canvas.sent) == 1
    canvas.attached = [S1]  # once the instructor has set it in Canvas, it isn't in the way
    canvas.item(S1, "assignments")["only_visible_to_overrides"] = True
    preview = go(capsys, "--section", "S1", "--title", "Reserve assignments")[1]
    assert 'Next: publish this work in the Blueprint (blueprint_publish.py --publish --title "Reserve assignments")' in preview


def test_a_published_new_quiz_is_left(canvas, capsys):
    canvas.item(S1, "assignments").update(published=True, is_quiz_lti_assignment=True)
    _, preview, _ = go(capsys, "--section", "S1", "--title", "Reserve assignments")
    assert not canvas.sent and "it's a New Quiz published there" in preview and "Don't publish" in preview


def test_a_section_that_isnt_named_or_attached_is_refused(canvas, capsys):
    assert bh.main(["--section", "77"]) == 2
    canvas.attached = [S1]
    assert bh.main([]) == 2 and not canvas.sent
    assert "S2 (course 42) doesn't get updates from this Blueprint" in capsys.readouterr().err


def test_an_attached_section_outside_the_settings_is_named(canvas, capsys, monkeypatch):
    monkeypatch.delenv("S2_COURSE_ID")
    _, _, report = go(capsys)
    assert "Not looked at: 1 more" in report and "Course 42 (course 42)" in report and "Next: publish" not in report


def test_work_open_to_everyone_in_the_blueprint_is_refused(canvas, capsys):
    assert bh.main(["--title", "Open quizzes"]) == 2 and "isn't hidden work" in capsys.readouterr().err


def test_a_change_since_the_preview_stops_it(canvas, capsys):
    bh.main([])
    code = re.search(r"--plan (\w+)", capsys.readouterr().out)
    canvas.item(S2, "quizzes")["cards"] = [{"student_ids": [5]}]
    assert bh.main(["--apply", "--plan", code[1]]) == 2 and not canvas.sent


def test_an_ignored_change_is_not_done_and_no_answers_stop_it(canvas, capsys):
    canvas.ignores = True
    rc, _, report = go(capsys, "--section", "S1")
    assert rc == 1 and report.count("Not done") == 4 and "still assigned to EVERYONE" in report and "Don't publish" in report
    canvas.sent.clear()
    canvas.down = True
    rc, _, report = go(capsys)
    assert rc == 1 and len(canvas.sent) == 3 and "Not tried, because Canvas stopped answering" in report


@pytest.mark.parametrize("verdict, refused", [
    (guard.BLUEPRINT_CHILD, False), (guard.ENROLLED_AND_BLUEPRINT_CHILD, False), (guard.ENROLLED, True), (guard.ERROR, True)])
def test_the_course_check_lets_only_this_through(monkeypatch, tmp_path, verdict, refused):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("S1_COURSE_ID", str(S1))
    monkeypatch.setattr(guard, "check_course_safety", lambda *a: (verdict, ["why"], "S1"))
    ask = {"base_url": "x", "headers": {}, "mode": "write"}
    if refused:
        with pytest.raises(SystemExit):
            guard.enforce(**ask, course_id=str(S1), hide_only=True)
    else:
        guard.enforce(**ask, course_id=str(S1), hide_only=True)
        with pytest.raises(SystemExit):
            guard.enforce(**ask, course_id=str(S1))
    with pytest.raises(SystemExit):
        guard.enforce(**ask, course_id="9999", hide_only=True)


def test_the_course_sections_own_item_with_that_title_is_never_touched(canvas, capsys):
    own = {**canvas.item(S1, "quizzes"), "id": 999, "is_master_course_child_content": None}
    canvas.c[S1]["quizzes"].append(own)
    go(capsys, "--section", "S1", "--title", "Reserve quizzes")
    assert len(canvas.sent) == 1 and own["only_visible_to_overrides"] is False
    canvas.sent.clear()
    canvas.c[S1]["quizzes"] = [own]
    _, preview, _ = go(capsys, "--section", "S1", "--title", "Reserve quizzes")
    assert not canvas.sent and "didn't come from the Blueprint" in preview and "Next: publish" not in preview


def test_with_no_hidden_work_it_doesnt_say_to_publish(canvas, capsys):
    for kind in KINDS:
        canvas.item(B, kind)["only_visible_to_overrides"] = False
    _, preview, _ = go(capsys)
    assert "has no hidden work" in preview and "Next: publish" not in preview

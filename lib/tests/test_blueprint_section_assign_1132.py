"""Give hidden retake quizzes to chosen students in a Blueprint's Course Section (#1132)."""
from __future__ import annotations

import copy
import re

import pytest
import requests
from test_blueprint_section_hide_1128 import Resp

import blueprint_copy as bc
import blueprint_section_assign as ba

B, S1 = 31, 41
DUE, UNTIL, LATER = "2037-02-20T06:59:00Z", "2037-02-22T06:59:00Z", "2037-03-01T06:59:00Z"


class Canvas:
    """One Course Section, answering as the local Canvas did on 2026-12-30."""

    def __init__(self):
        self.quizzes = [{"id": n, "title": t, "assignment_id": 100 + n, "published": False, "only_visible_to_overrides": True,
                         "due_at": DUE, "lock_at": UNTIL, "unlock_at": None, "is_master_course_child_content": True, "cards": []}
                        for n, t in ((1, "Retake A"), (2, "Retake B"))]
        self.above: list = []
        self.enrolled = [5, 6, 7]
        self.started: dict = {}
        self.sent: list = []
        self.next = 900
        self.attached = [S1]
        self.fail = ""          # a word in the path that gets no answer, though the change lands
        self.card_ignored = self.opens = False

    def quiz(self, n):
        return self.quizzes[n - 1]

    def __call__(self, method, url, *, json=None, **kw):
        c, *rest = url.split("/courses/", 1)[1].split("?")[0].split("/")
        path = "/".join(rest)
        if method != "GET":
            assert int(c) == S1
            self.sent.append((method, path, copy.deepcopy(json)))
        answer = self.answer(method, int(c), rest, json, url)
        if method != "GET" and self.fail and self.fail in path:
            raise requests.ConnectionError("down")
        return Resp(answer)

    def answer(self, method, c, rest, json, url):
        if rest and rest[0] == "blueprint_templates":
            return [{"id": i, "name": f"Course {i}"} for i in self.attached]
        if not rest:
            return {"time_zone": "America/Denver"}
        if rest[0] == "enrollments":
            return [{"user_id": u} for u in self.enrolled]
        if rest == ["quizzes"]:
            return self.above if c == B else [{k: v for k, v in q.items() if k != "cards"} for q in self.quizzes]
        if rest[0] == "quizzes":
            q = self.quiz(int(rest[1]))
            if rest[2:] == ["submissions"]:
                first = "page=1&" in url
                return {"quiz_submissions": [{"user_id": u, "workflow_state": w} for u, w in self.started.items()] if first else []}
            if rest[2:] == ["date_details"]:
                return {"only_visible_to_overrides": q["only_visible_to_overrides"], "overrides": q["cards"],
                        "visible_to_everyone": not q["only_visible_to_overrides"]}
            if method == "PUT":
                q.update(json["quiz"])
                q["only_visible_to_overrides"] = not self.opens
            return {k: v for k, v in q.items() if k != "cards"}
        q = self.quiz(int(rest[1]) - 100)
        if rest[2] == "submissions":
            return {"submitted_at": None, "attempt": None, "score": None}
        if method == "POST" and not self.card_ignored:
            self.next += 1
            q["cards"].append({"id": self.next, **json["assignment_override"]})
        card = next((x for x in q["cards"] if len(rest) > 3 and str(x["id"]) == rest[3]), None)
        if method == "PUT":
            card.update({k: json["assignment_override"].get(k) for k in ("student_ids", "due_at", "unlock_at", "lock_at")})
        if method == "DELETE":
            q["cards"].remove(card)
        return {}


@pytest.fixture
def canvas(monkeypatch):
    fake = Canvas()
    fake.guarded = []
    monkeypatch.setattr(bc._cr, "request", lambda method, url, **kw: fake(method, url, **kw))
    monkeypatch.setattr(ba.guard, "enforce", lambda **kw: fake.guarded.append(kw))
    monkeypatch.setattr(bc, "BASE_URL", "https://canvas.test")
    monkeypatch.setattr(bc, "TOKEN", "t")
    fake.waited = []
    monkeypatch.setattr(ba.time, "sleep", fake.waited.append)
    for k in [k for k in ba.os.environ if re.fullmatch(r"S\d+_COURSE_ID", k)]:
        monkeypatch.delenv(k)
    monkeypatch.setenv("BLUEPRINT_COURSE_ID", str(B))
    monkeypatch.setenv("S1_COURSE_ID", str(S1))
    return fake


def look(capsys, *args):
    rc = ba.main(["--section", "S1", *args])
    out = capsys.readouterr()
    return rc, out.out + out.err


def go(capsys, *args):
    rc, preview = look(capsys, *args)
    assert rc == 0, preview
    code = re.search(r"--plan (\w+)", preview)
    if not code:
        return 0, preview, ""
    rc, report = look(capsys, *args, "--apply", "--plan", code[1])
    return rc, preview, report


A5 = ("--title", "Retake A", "--student-id", "5")


@pytest.fixture
def day(tmp_path):
    f = tmp_path / "plan.csv"
    f.write_text("Title,student_id,due,until\nRetake A,5,,\nRetake A,6,2037-02-27,2037-02-28 23:59\nRetake B,7,,\n", encoding="utf-8-sig")
    return ("--file", str(f))


def test_a_quiz_day_in_one_plan_students_first_then_published(canvas, capsys, day):
    rc, preview, report = go(capsys, *day)
    assert rc == 0 and report.count("Done:") == 2, report
    assert [(m, p) for m, p, _ in canvas.sent] == [
        ("POST", "assignments/101/overrides"), ("POST", "assignments/101/overrides"), ("PUT", "quizzes/1"),
        ("POST", "assignments/102/overrides"), ("PUT", "quizzes/2")]
    own, other = (c for c in canvas.quiz(1)["cards"])
    assert own["student_ids"] == [5] and (own["due_at"], own["lock_at"]) == (DUE, UNTIL)
    assert other["student_ids"] == [6] and other["due_at"] == "2037-02-28T06:59:00Z"
    assert "1 student (user_id 6): Due Fri Feb 27 2037" in preview and "now assigned to no one" in preview
    assert all(q["published"] and q["only_visible_to_overrides"] for q in canvas.quizzes)
    assert canvas.guarded[-1]["per_student"] and canvas.guarded[-1]["course_id"] == str(S1)
    canvas.sent.clear()
    assert "Nothing to change" in go(capsys, *day)[1] and not canvas.sent


def test_it_isnt_published_when_the_card_isnt_there_and_the_rest_isnt_tried(canvas, capsys, day):
    canvas.card_ignored = True
    rc, _, report = go(capsys, *day)
    assert rc == 1 and "Not done: Retake A: not on a card" in report and "Not tried: Retake B" in report
    assert not any(m == "PUT" for m, *_ in canvas.sent)


def test_after_a_dropped_connection_the_read_back_decides(canvas, capsys):
    canvas.fail = "overrides"  # it landed, without an answer
    rc, _, report = go(capsys, *A5)
    assert rc == 0 and "Done" in report and len(canvas.quiz(1)["cards"]) == 1


def test_open_to_everyone_is_refused_before_and_shouted_after(canvas, capsys):
    canvas.quiz(1)["only_visible_to_overrides"] = False
    rc, out = look(capsys, *A5)
    assert rc == 2 and "blueprint_section_hide.py" in out and not canvas.sent
    canvas.quiz(1)["only_visible_to_overrides"], canvas.opens = True, True
    rc, _, report = go(capsys, *A5)
    assert rc == 1 and "EVERYONE now. Unpublish it in Canvas right away" in report


def test_cards_already_there_stay_and_a_published_one_only_gets_the_student(canvas, capsys):
    late = {"id": 1, "student_ids": [6], "due_at": LATER, "lock_at": LATER}
    canvas.quiz(1).update(published=True, cards=[dict(late)])
    rc, preview, _ = go(capsys, *A5, "--student-id", "6")
    assert rc == 0 and "user_id 6 already has a card" in preview
    assert [m for m, *_ in canvas.sent] == ["POST"] and canvas.quiz(1)["cards"][0] == late


def test_a_whole_sections_card_stops_publishing(canvas, capsys):
    canvas.quiz(1)["cards"] = [{"id": 1, "course_section_id": 3}]
    rc, out = look(capsys, *A5)
    assert rc == 2 and "more than these students" in out


@pytest.mark.parametrize("change, args, why", [
    (lambda c: None, ("--title", "Retake A", "--student-id", "99"), "not enrolled"),
    (lambda c: None, ("--title", "Retake Z", "--student-id", "5"), "has no Classic Quiz"),
    (lambda c: c.quiz(1).update(is_master_course_child_content=None), A5, "has no Classic Quiz from the Blueprint"),
    (lambda c: c.quiz(1).update(assignment_id=None), A5, "ungraded"),
    (lambda c: None, (*A5, "--due", "2037-05-01"), "aren't in order"),
    (lambda c: None, (*A5, "--due", "soon"), "can't be read"),
    (lambda c: c.attached.clear(), A5, "doesn't get updates from this Blueprint"),
])
def test_it_refuses_and_changes_nothing(canvas, capsys, change, args, why):
    change(canvas)
    rc, out = look(capsys, *args)
    assert rc == 2 and why in out and not canvas.sent


@pytest.mark.parametrize("where", ["section", "blueprint"])
@pytest.mark.parametrize("lock, warns", [({"due_dates": True}, True), ({"availability_dates": True}, True),
                                         ({"content": True, "points": True, "due_dates": False}, False)])
def test_locked_dates_are_warned_about(canvas, capsys, where, lock, warns):
    if where == "section":
        canvas.quiz(1)["master_course_restrictions"] = lock
    else:
        canvas.above = [{"id": 8, "title": "Retake A", "master_course_restrictions": lock}]
    assert ("locked in the Blueprint" in look(capsys, *A5)[1]) is warns


def test_taking_it_back_keeps_the_others_and_their_dates(canvas, capsys):
    canvas.quiz(1).update(published=True, cards=[{"id": 1, "student_ids": [5, 6], "due_at": LATER, "unlock_at": None, "lock_at": LATER}])
    rc, _, report = go(capsys, *A5, "--remove")
    card = canvas.quiz(1)["cards"][0]
    assert rc == 0 and card["student_ids"] == [6] and card["due_at"] == LATER, report
    rc, _, report = go(capsys, "--title", "Retake A", "--student-id", "6", "--remove")
    assert rc == 0 and canvas.quiz(1)["cards"] == [] and "assigned to no one" in report


@pytest.mark.parametrize("state, refused", [("untaken", True), ("complete", True), ("settings_only", False)])
def test_a_started_quiz_is_never_taken_back(canvas, capsys, state, refused):
    canvas.quiz(1).update(published=True, cards=[{"id": 1, "student_ids": [5]}])
    canvas.started = {5: state}
    rc, out = look(capsys, *A5, "--remove")
    assert (rc == 2 and "already started" in out) is refused and not canvas.sent


def test_a_change_since_the_preview_stops_it(canvas, capsys):
    code = re.search(r"--plan (\w+)", look(capsys, *A5)[1])
    canvas.quiz(1)["cards"] = [{"id": 1, "student_ids": [7]}]
    rc, out = look(capsys, *A5, "--apply", "--plan", code[1])
    assert rc == 2 and "isn't what was previewed" in out and not canvas.sent


def test_students_already_on_a_card_are_named_before_publishing(canvas, capsys):
    canvas.quiz(1)["cards"] = [{"id": 1, "student_ids": [7], "due_at": DUE, "lock_at": UNTIL}]
    assert "publishing it also shows it to 1 student (user_id 7)" in look(capsys, *A5)[1]


def test_a_card_with_other_dates_or_that_takes_it_away_is_said(canvas, capsys):
    canvas.quiz(1)["cards"] = [{"id": 1, "student_ids": [5], "due_at": LATER, "lock_at": LATER}]
    assert "aren't this plan's" in look(capsys, *A5)[1]
    canvas.quiz(1)["cards"][0]["unassign_item"] = True
    rc, out = look(capsys, *A5)
    assert rc == 2 and "takes the quiz away" in out


def test_taking_back_a_quiz_open_to_everyone_is_refused(canvas, capsys):
    canvas.quiz(1).update(only_visible_to_overrides=False, cards=[{"id": 1, "student_ids": [5]}])
    rc, out = look(capsys, *A5, "--remove")
    assert rc == 2 and "assigned to everyone here" in out and not canvas.sent


def test_taking_back_is_refused_when_another_card_still_gives_it(canvas, capsys):
    canvas.quiz(1).update(published=True, cards=[{"id": 1, "student_ids": [5]}, {"id": 2, "course_section_id": 3}])
    rc, out = look(capsys, *A5, "--remove")
    assert rc == 2 and "may still get it" in out


def test_a_student_who_starts_after_the_preview_keeps_it(canvas, capsys, monkeypatch):
    canvas.quiz(1).update(published=True, cards=[{"id": 1, "student_ids": [5]}])
    asked = iter([set(), set(), {"5"}])  # the preview, the plan again, then just before
    monkeypatch.setattr(ba, "_started", lambda q: next(asked))
    rc, _, report = go(capsys, *A5, "--remove")
    assert rc == 1 and "started since the preview" in report and not canvas.sent


def test_no_answer_and_nothing_there_is_looked_for_again(canvas, capsys):
    canvas.fail, canvas.card_ignored = "overrides", True
    rc, _, report = go(capsys, *A5)
    assert rc == 1 and canvas.waited == [5, 20] and "not on a card" in report and len(canvas.sent) == 1


def test_a_swap_on_a_card_since_the_preview_stops_it(canvas, capsys):
    canvas.quiz(1)["cards"] = [{"id": 1, "student_ids": [6]}]
    canvas.quiz(1)["published"] = True
    code = re.search(r"--plan (\w+)", look(capsys, *A5)[1])
    canvas.quiz(1)["cards"][0]["student_ids"] = [7]
    assert look(capsys, *A5, "--apply", "--plan", code[1])[0] == 2 and not canvas.sent


@pytest.mark.parametrize("text", ["title,student_id\nRetake A,5,extra\n", "title,student\nRetake A,5\n", "", "title,student_id\nRetake A,\n"])
def test_a_file_that_isnt_right_is_refused(canvas, capsys, tmp_path, text):
    (tmp_path / "p.csv").write_text(text)
    assert look(capsys, "--file", str(tmp_path / "p.csv"))[0] == 2 and not canvas.sent

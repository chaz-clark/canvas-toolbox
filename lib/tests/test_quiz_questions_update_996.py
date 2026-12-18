"""#996 ticket 7b: an update sends a Classic Quiz's questions file, question by
question; #999: answer feedback goes under the names Canvas reads."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import _quiz_questions as qq  # noqa: E402
import _sync_state  # noqa: E402
import canvas_quiz_questions as cqq  # noqa: E402
import canvas_sync as cs  # noqa: E402


def _q(qid, name, text="t", group=None, **kw):
    return {"id": qid, "quiz_group_id": group, "question_name": name,
            "question_type": "essay_question", "question_text": text,
            "points_possible": 1.0, "answers": [], **kw}


def _canvas(*qs, groups=()):
    return qq.file_data(21, list(qs), list(groups))


# --- the plan -------------------------------------------------------------------------

def test_edited_new_and_removed_questions():
    canvas = _canvas(_q(1, "A (fake)"), _q(2, "B (fake)"), _q(3, "C (fake)"))
    local = json.loads(json.dumps(canvas))
    local["questions"][0]["question_text"] = "edited (fake)"
    del local["questions"][1]
    local["questions"].append({"question_name": "D (fake)", "question_type": "essay_question"})
    p = qq.plan(local, canvas)
    assert [q["id"] for q in p["update"]] == [1] and p["delete"] == [2]
    assert [q["question_name"] for q in p["create"]] == ["D (fake)"]
    assert not p["problems"] and not p["not_sent"]


def test_nothing_changed_plans_nothing():
    canvas = _canvas(_q(1, "A (fake)"))
    p = qq.plan(json.loads(json.dumps(canvas)), canvas)
    assert not any(p.values())


def test_what_stops_the_file():
    canvas = _canvas(_q(1, "A (fake)"), groups=[{"id": 5, "name": "G (fake)"}])
    bad = {"questions": [_q(1, "A (fake)"), _q(1, "A again (fake)"), _q(9, "gone (fake)"),
                         {"question_name": "no type (fake)"},
                         {"question_name": "x", "question_type": "essay_question",
                          "quiz_group_id": 77}]}
    probs = qq.plan(bad, canvas)["problems"]
    assert any("question id 1 is in the file twice" in p for p in probs)
    assert any("question id 9 isn't in this quiz" in p for p in probs)
    assert any("new question 4 has no question_type" in p for p in probs)
    assert any("names a group this quiz doesn't have" in p for p in probs)
    assert "aren't a list" in qq.plan({"questions": "x"}, canvas)["problems"][0]


def test_order_groups_and_moves_arent_sent():
    g = {"id": 5, "name": "G (fake)", "pick_count": 1, "question_points": 1.0,
         "assessment_question_bank_id": None, "position": 2}
    canvas = _canvas(_q(1, "A (fake)"), _q(2, "B (fake)", group=5), groups=[g])
    local = json.loads(json.dumps(canvas))
    local["questions"].reverse()
    local["questions"][0]["quiz_group_id"] = None      # B taken out of its group
    local["groups"][0]["pick_count"] = 2
    p = qq.plan(local, canvas)
    assert not p["update"] and not p["problems"]
    assert any("order" in n for n in p["not_sent"])
    assert any("its groups" in n for n in p["not_sent"])
    assert any("into or out of a group" in n for n in p["not_sent"])
    moved = json.loads(json.dumps(canvas))
    moved["groups"][0]["position"] = 1               # a group's place moves on its own
    assert not qq.plan(moved, canvas)["not_sent"]


def test_the_payload_uses_the_names_canvas_reads():
    q = {"id": 1, "quiz_group_id": 5, "question_name": "A (fake)", "neutral_comments": None,
         "answers": [{"id": 7, "text": "x", "weight": 100, "comments": "c",
                      "answer_comments_html": "<b>h</b>", "exact": 2, "margin": 0.1}]}
    body = qq.payload(q)
    assert "id" not in body and "quiz_group_id" not in body and "neutral_comments" not in body
    assert body["answers"][0] == {"id": 7, "answer_text": "x", "answer_weight": 100,
                                  "answer_comment": "c", "answer_comment_html": "<b>h</b>",
                                  "answer_exact": 2, "answer_error_margin": 0.1}
    assert qq.payload(q, with_group=True)["quiz_group_id"] == 5
    # a name Canvas reads wins over an alias for it
    both = qq.question({"answers": [{"answer_comment": "mine", "comments": "canvas"}]})
    assert both["answers"][0]["answer_comment"] == "mine"


# --- the send, with a fake Canvas ----------------------------------------------------

class FakeCanvas:
    def __init__(self, qs, published=False):
        self.qs = {q["id"]: dict(q) for q in qs}
        self.published = published
        self.next_id = 100
        self.calls: list = []
        self.refuse_put = False
        self.unreadable_after = False
        self.drop_post = False

    def get(self, path, params=None):
        if path.endswith("/groups"):
            return {"quiz_groups": []}
        if path.endswith("/questions"):
            if self.unreadable_after and self.calls:
                cs._LAST_GET_ERROR = "down"
                return []
            return [dict(q) for q in self.qs.values()]
        return {"id": 21, "title": "Quiz (fake)", "published": self.published,
                "can_unpublish": getattr(self, "can_unpublish", True)}

    def http(self, method, url, headers=None, json=None, timeout=None):
        self.calls.append((method, url))
        tail = url.rsplit("/", 1)[-1]
        if method == "PUT":
            if self.refuse_put:
                return _R(400, {"errors": "no"})
            body = json["question"]
            self.qs[int(tail)].update({k: v for k, v in body.items() if k != "answers"})
            return _R(200, self.qs[int(tail)])
        if method == "DELETE":
            self.qs.pop(int(tail))
            return _R(204, {})
        if method == "POST":
            if self.drop_post:  # it lands, but the reply is lost
                self.next_id += 1
                self.qs[self.next_id] = {**json["question"], "id": self.next_id, "answers": []}
                raise cs._cr.UnsureWrite("dropped")
            self.next_id += 1
            self.qs[self.next_id] = {**json["question"], "id": self.next_id,
                                     "quiz_group_id": json["question"].get("quiz_group_id"),
                                     "answers": []}
            return _R(200, self.qs[self.next_id])
        raise AssertionError(method)


class _R:
    def __init__(self, code, body):
        self.status_code, self._b = code, body
        self.text = json.dumps(body)

    def json(self):
        return self._b

    def raise_for_status(self):
        if self.status_code >= 400:
            raise cs._cr.requests.HTTPError(str(self.status_code))


@pytest.fixture
def quiz(tmp_path, monkeypatch):
    fake = FakeCanvas([_q(1, "A (fake)"), _q(2, "B (fake)")])
    monkeypatch.setattr(cs, "_get", fake.get)
    monkeypatch.setattr(cs, "_http", fake.http)
    monkeypatch.setattr(cs, "_LAST_GET_ERROR", "")
    monkeypatch.setattr(cs, "CANVAS_COURSE_ID", "29")
    qp = tmp_path / "quiz-1.questions.json"
    entry: dict = {}
    cs._write_questions(tmp_path / "quiz-1.json", entry, {}, cs._pull_quiz_questions("29", 21))
    entry["canvas_id"] = 21
    return fake, qp, entry


def _run():
    return {"changed": [], "not_checked": [], "unchecked": [], "frame_only": [], "failed": [],
            "unsure": []}


def _edit(qp, fn):
    d = json.loads(qp.read_text())
    fn(d)
    qp.write_text(json.dumps(d, indent=2))


def test_an_update_sends_each_change_and_takes_canvas_s_version(quiz, capsys):
    fake, qp, entry = quiz
    _edit(qp, lambda d: (d["questions"][0].update(question_text="edited (fake)"),
                         d["questions"].pop(1),
                         d["questions"].append({"question_name": "C (fake)",
                                                "question_type": "essay_question"})))
    run = _run()
    assert cs._push_quiz_questions(entry, [], set(), run) is True
    assert "OK (1 changed, 1 added, 1 removed)" in capsys.readouterr().out
    assert [m for m, _ in fake.calls] == ["PUT", "DELETE", "POST"]
    saved = json.loads(qp.read_text())
    assert [q["id"] for q in saved["questions"]] == [1, 101]
    assert entry["questions_hash"] == cs._file_hash(qp)
    assert entry["questions_format"] == qq.FORMAT
    assert cs._push_quiz_questions(entry, [], set(), _run()) is True   # again: nothing sent
    assert len(fake.calls) == 3


def test_changed_in_canvas_is_left_alone_unless_overwritten(quiz, capsys):
    fake, qp, entry = quiz
    fake.qs[2]["question_text"] = "changed in Canvas (fake)"
    _edit(qp, lambda d: d["questions"][0].update(question_text="edited (fake)"))
    run = _run()
    assert cs._push_quiz_questions(entry, [], set(), run) is False
    assert run["changed"] == [str(qp)] and not fake.calls
    used: set = set()
    assert cs._push_quiz_questions(entry, [str(qp)], used, _run()) is True
    assert used == {str(qp)} and "as asked (--overwrite)" in capsys.readouterr().out


def test_a_record_made_by_2_42_51_is_checked_in_its_own_format(quiz):
    fake, qp, entry = quiz
    fake.qs[1]["answers"] = [{"id": 7, "text": "x", "weight": 100, "comments": "c"}]
    now = cs._pull_quiz_questions("29", 21)
    entry["questions_canvas_hash"] = cs._text_hash(json.dumps(qq.format_1(now), indent=2))
    entry.pop("questions_format")
    qp.write_text(json.dumps(qq.format_1(now), indent=2))
    _edit(qp, lambda d: d["questions"][1].update(question_text="edited (fake)"))
    run = _run()
    assert cs._push_quiz_questions(entry, [], set(), run) is True and not run["changed"]


def _publishing(monkeypatch, fake, can_unpublish=True, stuck=False):
    """The quiz's own publish state, as _quiz_rebuild reads and sets it."""
    fake.published, fake.can_unpublish = True, can_unpublish
    states = []

    def request(method, url, headers=None, timeout=None, client=None, data=None, **kw):
        if method == "PUT":
            want = data["quiz[published]"] == "true"
            states.append(want)
            if not (want and stuck):
                fake.published = want
        return _R(200, {"published": fake.published})
    monkeypatch.setattr(cs._quiz_rebuild._cr, "request", request)
    return states


def test_a_published_quiz_no_one_has_taken_is_rebuilt(quiz, monkeypatch, capsys):
    fake, qp, entry = quiz
    states = _publishing(monkeypatch, fake)
    _edit(qp, lambda d: d["questions"][0].update(question_text="edited (fake)"))
    run = _run()
    assert cs._push_quiz_questions(entry, [], set(), run) is True
    assert states == [False, True] and fake.published
    assert "Students get the new questions now" in capsys.readouterr().out


def test_a_published_quiz_students_have_taken_is_named_for_save(quiz, monkeypatch, capsys):
    fake, qp, entry = quiz
    states = _publishing(monkeypatch, fake, can_unpublish=False)
    _edit(qp, lambda d: d["questions"][0].update(question_text="edited (fake)"))
    run = _run()
    assert cs._push_quiz_questions(entry, [], set(), run) is True
    assert not states and fake.calls                       # sent, never unpublished
    assert run["needs_save"] == [f"Quiz (fake) ({qp})"]
    cs._report_not_tried(run, [], set())
    out = capsys.readouterr().out
    assert "click Save" in out and "Past attempts aren't changed" in out


def test_a_quiz_left_unpublished_is_said_loudly(quiz, monkeypatch, capsys):
    fake, qp, entry = quiz
    _publishing(monkeypatch, fake, stuck=True)
    _edit(qp, lambda d: d["questions"][0].update(question_text="edited (fake)"))
    run = _run()
    assert cs._push_quiz_questions(entry, [], set(), run) is False
    assert run["failed"] == [str(qp)]
    assert "Check it in Canvas right away" in capsys.readouterr().out


def test_a_published_quiz_isnt_rebuilt_when_something_didnt_land(quiz, monkeypatch, capsys):
    fake, qp, entry = quiz
    states = _publishing(monkeypatch, fake)
    fake.refuse_put = True
    _edit(qp, lambda d: d["questions"][0].update(question_text="edited (fake)"))
    assert cs._push_quiz_questions(entry, [], set(), _run()) is False
    assert not states and "the next update gets the new questions to them" in capsys.readouterr().out
    assert entry[cs._REBUILD_MARK] is True
    fake.refuse_put = False
    assert cs._push_quiz_questions(entry, [], set(), _run()) is True
    assert states == [False, True] and cs._REBUILD_MARK not in entry


def test_after_an_unsure_send_the_next_update_rebuilds(quiz, monkeypatch, capsys):
    """Review: the edits landed, the read-back failed; nothing is left to send next time."""
    fake, qp, entry = quiz
    states = _publishing(monkeypatch, fake)
    fake.unreadable_after = True
    _edit(qp, lambda d: d["questions"][0].update(question_text="edited (fake)"))
    assert cs._push_quiz_questions(entry, [], set(), _run()) is False and not states
    fake.unreadable_after = False
    assert cs._push_quiz_questions(entry, [], set(), _run()) is True
    out = capsys.readouterr().out
    assert "Canvas already has these questions" in out and "Students get the new questions now" in out
    assert states == [False, True]


def test_a_refresh_keeps_what_students_are_owed(tmp_path):
    prior = {cs._REBUILD_MARK: True, cs._HIDDEN_MARK: "hidden (fake)"}
    entry: dict = {}
    cs._write_questions(tmp_path / "quiz-1.json", entry, prior, _canvas(_q(1, "A (fake)")))
    assert entry[cs._REBUILD_MARK] is True and entry[cs._HIDDEN_MARK] == "hidden (fake)"


def test_a_hidden_quiz_is_marked_and_said_first(quiz, monkeypatch, capsys):
    fake, qp, entry = quiz
    _publishing(monkeypatch, fake, stuck=True)
    _edit(qp, lambda d: d["questions"][0].update(question_text="edited (fake)"))
    run = _run()
    run["changed"].append("other-file.json")
    cs._push_quiz_questions(entry, [], set(), run)
    assert "Check it in Canvas right away" in entry[cs._HIDDEN_MARK]
    capsys.readouterr()
    cs._report_not_tried(run, [], set())
    out = capsys.readouterr().out
    assert out.startswith("⛔") and out.index("⛔") < out.index("Not tried")


def test_another_quiz_s_file_isnt_sent(quiz, capsys):
    fake, qp, entry = quiz
    _edit(qp, lambda d: d.update(canvas_quiz_id=99))
    run = _run()
    assert cs._push_quiz_questions(entry, [], set(), run) is False and not fake.calls
    assert "for another quiz" in capsys.readouterr().out


def test_a_refused_change_keeps_the_file_and_the_new_ids(quiz, capsys):
    fake, qp, entry = quiz
    fake.refuse_put = True
    _edit(qp, lambda d: (d["questions"][0].update(question_text="edited (fake)"),
                         d["questions"].append({"question_name": "C (fake)",
                                                "question_type": "essay_question"})))
    run = _run()
    assert cs._push_quiz_questions(entry, [], set(), run) is False
    assert run["failed"] == [str(qp)] and "Canvas refused it" in capsys.readouterr().out
    saved = json.loads(qp.read_text())
    assert saved["questions"][0]["question_text"] == "edited (fake)"   # kept to try again
    assert saved["questions"][-1]["id"] == 101                         # never added twice
    assert cs._file_hash(qp) != entry["questions_hash"]                # still waiting
    fake.refuse_put = False
    assert cs._push_quiz_questions(entry, [], set(), _run()) is True   # no "changed in Canvas"
    assert [m for m, _ in fake.calls].count("POST") == 1


def test_unreadable_after_sending_is_unsure(quiz, capsys):
    fake, qp, entry = quiz
    fake.unreadable_after = True
    _edit(qp, lambda d: d["questions"].append({"question_name": "C (fake)",
                                               "question_type": "essay_question"}))
    run = _run()
    assert cs._push_quiz_questions(entry, [], set(), run) is False
    assert run["unsure"] == [str(qp)]
    assert json.loads(qp.read_text())["questions"][-1]["id"] == 101


def test_status_and_a_one_file_update_know_the_questions_file(quiz, monkeypatch):
    fake, qp, entry = quiz
    qp.write_text("edited")
    index = {"files": {str(qp.with_name("quiz-1.json")): {**entry, "type": "Quiz"}}}
    monkeypatch.chdir(qp.parent)
    assert ("Quiz questions", str(qp)) in _sync_state._special_file_changes(index)
    assert cs._target_problem(str(qp), index) is None


# --- the question tool on a file the course folder keeps -----------------------------

def test_the_question_tool_points_to_the_update(tmp_path, monkeypatch, capsys):
    (tmp_path / ".canvas").mkdir()
    (tmp_path / ".env").write_text("CANVAS_COURSE_ID=29\n")
    (tmp_path / "canvas-copy" / "w1").mkdir(parents=True)
    qp = tmp_path / "canvas-copy" / "w1" / "quiz-1.questions.json"
    qp.write_text(json.dumps({"canvas_quiz_id": 21, "questions": []}))
    (tmp_path / ".canvas" / "index.json").write_text(json.dumps({"files": {
        "canvas-copy/w1/quiz-1.json": {"type": "Quiz", "canvas_id": 21,
                                       "questions_path": "canvas-copy/w1/quiz-1.questions.json"}}}))
    monkeypatch.chdir(tmp_path)
    assert cqq._kept_by_course_folder(str(qp)) is True
    assert "update Canvas from it instead" in capsys.readouterr().out
    other = tmp_path / "elsewhere.questions.json"
    other.write_text("{}")
    assert cqq._kept_by_course_folder(str(other)) is False


def test_a_dropped_add_is_found_by_name_and_not_added_twice(quiz, capsys):
    """Review: a connection dropped while adding a question."""
    fake, qp, entry = quiz
    fake.drop_post = True
    _edit(qp, lambda d: d["questions"].append({"question_name": "C (fake)",
                                               "question_type": "essay_question"}))
    run = _run()
    assert cs._push_quiz_questions(entry, [], set(), run) is True    # found in the read-back
    assert "the read-back found them in Canvas" in capsys.readouterr().out
    assert json.loads(qp.read_text())["questions"][-1]["id"] == 101
    fake.drop_post = False
    assert cs._push_quiz_questions(entry, [], set(), _run()) is True
    assert [m for m, _ in fake.calls].count("POST") == 1


def test_a_reply_that_isnt_json_doesnt_stop_the_update(quiz, monkeypatch):
    fake, qp, entry = quiz
    real = fake.http

    def garbled(method, url, **kw):
        r = real(method, url, **kw)
        if method == "POST":
            r.text = "<html>"
            r.json = lambda: (_ for _ in ()).throw(cs._cr.requests.exceptions.JSONDecodeError("x", "<html>", 0))
        return r
    monkeypatch.setattr(cs, "_http", garbled)
    _edit(qp, lambda d: d["questions"].append({"question_name": "C (fake)",
                                               "question_type": "essay_question"}))
    assert cs._push_quiz_questions(entry, [], set(), _run()) is True
    assert json.loads(qp.read_text())["questions"][-1]["id"] == 101


# --- spec review fixes ---------------------------------------------------------------

def test_a_matching_question_s_rebuilt_matches_and_a_number_as_text_compare_equal():
    canvas = _canvas(_q(1, "M (fake)", question_type="matching_question",
                        matches=[{"match_id": 5, "text": "x"}, {"match_id": 6, "text": "d"}]))
    local = json.loads(json.dumps(canvas))
    local["questions"][0]["matches"] = [{"match_id": 9, "text": "x"}]   # Canvas's own list
    local["questions"][0]["points_possible"] = "1"
    assert not qq.plan(local, canvas)["update"]
    assert "matches" not in qq.payload(local["questions"][0])


def test_a_field_taken_out_of_the_file_is_cleared():
    canvas = _canvas(_q(1, "A (fake)", correct_comments="old (fake)",
                        answers=[{"id": 7, "text": "x", "weight": 100, "comments": "gone (fake)"}]))
    local = json.loads(json.dumps(canvas))
    del local["questions"][0]["correct_comments"]
    del local["questions"][0]["answers"][0]["answer_comment"]
    [sent] = qq.plan(local, canvas)["update"]
    assert sent["correct_comments"] == "" and sent["answers"][0]["answer_comment"] == ""
    assert qq.payload(sent)["correct_comments"] == ""


def test_after_an_unsure_update_the_next_checks_against_canvas(quiz, capsys):
    fake, qp, entry = quiz
    fake.unreadable_after = True
    fake.drop_post = True
    _edit(qp, lambda d: d["questions"].append({"question_name": "C (fake)",
                                               "question_type": "essay_question"}))
    assert cs._push_quiz_questions(entry, [], set(), _run()) is False
    assert entry["questions_unsure"] is True
    fake.unreadable_after = fake.drop_post = False
    run = _run()
    assert cs._push_quiz_questions(entry, [], set(), run) is True and not run["changed"]
    assert "Canvas already has these questions" in capsys.readouterr().out  # adopted, not resent
    assert [m for m, _ in fake.calls].count("POST") == 1           # adopted by name
    assert json.loads(qp.read_text())["questions"][-1]["id"] == 101
    assert "questions_unsure" not in entry


def test_what_isnt_sent_stops_waiting(quiz, capsys):
    fake, qp, entry = quiz
    _edit(qp, lambda d: d["questions"].reverse())
    assert cs._push_quiz_questions(entry, [], set(), _run()) is True
    out = capsys.readouterr().out
    assert "Not sent: a change of order" in out and "next refresh puts Canvas's back" in out
    assert entry["questions_hash"] == cs._file_hash(qp) and not fake.calls


def test_a_copy_of_a_kept_file_is_refused_too(tmp_path, monkeypatch, capsys):
    (tmp_path / ".canvas").mkdir()
    (tmp_path / ".env").write_text("CANVAS_COURSE_ID=29\n")
    (tmp_path / ".canvas" / "index.json").write_text(json.dumps({"files": {
        "canvas-copy/w1/quiz-1.json": {"type": "Quiz", "canvas_id": 21,
                                       "questions_path": "canvas-copy/w1/quiz-1.questions.json"}}}))
    (tmp_path / "canvas-copy").mkdir()
    copy = tmp_path / "my-copy.questions.json"
    copy.write_text(json.dumps({"canvas_quiz_id": 21, "questions": []}))
    monkeypatch.chdir(tmp_path)
    assert cqq._kept_by_course_folder(str(copy)) is True


def test_a_field_canvas_doesnt_hold_for_the_question_isnt_resent():
    """Live, 2026-12-18: a matching answer has no weight in Canvas."""
    canvas = _canvas(_q(1, "M (fake)", question_type="matching_question",
                        answers=[{"id": 7, "answer_match_left": "a", "answer_match_right": "1"}]))
    local = json.loads(json.dumps(canvas))
    local["questions"][0]["answers"][0]["answer_weight"] = 100
    assert not qq.plan(local, canvas)["update"]
    assert not qq.same_questions(local, canvas)   # a hand-written file still matches strictly
    local["questions"][0]["answers"][0]["answer_match_right"] = "2"
    assert qq.plan(local, canvas)["update"]


def test_a_field_canvas_fills_in_itself_isnt_cleared():
    """Live, 2026-12-18: a matching answer's answer_text is Canvas's copy of its left side."""
    canvas = _canvas(_q(1, "M (fake)", question_type="matching_question",
                        answers=[{"id": 7, "text": "a", "answer_match_left": "a",
                                  "answer_match_right": "1", "comments": ""}]))
    local = json.loads(json.dumps(canvas))
    del local["questions"][0]["answers"][0]["answer_text"]
    assert not qq.plan(local, canvas)["update"]


def test_the_rebuild_is_sent_as_a_form_and_a_refusal_isnt_blamed_on_students(quiz, monkeypatch, capsys):
    """Live, 2026-12-18: a JSON content type made Canvas ignore the form."""
    fake, qp, entry = quiz
    seen = []

    def request(method, url, headers=None, timeout=None, client=None, data=None, **kw):
        seen.append(headers)
        return _R(200, {"published": True})       # Canvas wouldn't unpublish
    fake.published, fake.can_unpublish = True, True
    monkeypatch.setattr(cs._quiz_rebuild._cr, "request", request)
    _edit(qp, lambda d: d["questions"][0].update(question_text="edited (fake)"))
    run = _run()
    assert cs._push_quiz_questions(entry, [], set(), run) is True
    assert all("Content-Type" not in h for h in seen)
    out = capsys.readouterr().out
    assert "Canvas wouldn't unpublish this quiz" in out and "Students have taken" not in out

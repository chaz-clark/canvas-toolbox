"""#996 (#914 item 7a): a refresh writes and tracks a Classic Quiz's questions file.
Nothing is sent. A hand-written questions file is never overwritten unless asked."""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import _course_rebind  # noqa: E402
import _quiz_questions as qq  # noqa: E402
import canvas_sync as cs  # noqa: E402

# As Canvas returns them (local Canvas, 2026-12-18), fake content.
Q1 = {"id": 40, "quiz_id": 21, "quiz_group_id": None, "position": None,
      "assessment_question_id": 9, "created_at": "2026-12-18T00:00:00Z",
      "question_name": "Q1 (fake)", "question_type": "multiple_choice_question",
      "question_text": "<p>Pick the fake answer.</p>", "points_possible": 1.0,
      "answers": [{"id": 1292, "text": "Right (fake)", "html": "", "comments": "",
                   "comments_html": "", "weight": 100.0},
                  {"id": 1293, "text": "Wrong (fake)", "html": "", "comments": "Not this one.",
                   "comments_html": "", "weight": 0.0}]}
Q2 = {"id": 44, "quiz_id": 21, "quiz_group_id": 5, "question_name": "Q5 (fake)",
      "question_type": "essay_question", "question_text": "Explain fake.",
      "points_possible": 1.0, "answers": []}
G = {"id": 5, "name": "Pick one (fake)", "pick_count": 1, "question_points": 1.0,
     "assessment_question_bank_id": None, "position": 2, "quiz_id": 21}
HAND = {"canvas_quiz_id": 21, "course_id": "29", "questions": [
    {"question_name": "Q1 (fake)", "question_text": "<p>Pick the fake answer.</p>",
     "question_type": "multiple_choice_question", "points_possible": 1,
     "answers": [{"answer_text": "Right (fake)", "answer_weight": 100},
                 {"answer_text": "Wrong (fake)", "answer_weight": 0}]},
    {"question_name": "Q5 (fake)", "question_text": "Explain fake.",
     "question_type": "essay_question", "points_possible": 1}]}


def _data():
    return qq.file_data(21, [Q1, Q2], [G])


def test_the_file_uses_the_names_canvas_takes_and_keeps_ids():
    d = _data()
    q = d["questions"][0]
    assert q["id"] == 40 and q["quiz_group_id"] is None
    assert q["answers"][1] == {"id": 1293, "answer_text": "Wrong (fake)", "answer_html": "",
                               "answer_comments": "Not this one.", "answer_comments_html": "",
                               "answer_weight": 0.0}
    for gone in ("quiz_id", "assessment_question_id", "created_at", "position"):
        assert gone not in q
    assert d["groups"] == [{"id": 5, "name": "Pick one (fake)", "pick_count": 1,
                            "question_points": 1.0, "assessment_question_bank_id": None,
                            "position": 2}]
    assert qq.path_for(Path("c/week-1/quiz-1.json")) == Path("c/week-1/quiz-1.questions.json")


def test_a_hand_written_file_matches_canvas_without_ids():
    assert qq.same_questions(HAND, _data())
    edited = json.loads(json.dumps(HAND))
    edited["questions"][0]["answers"][0]["answer_weight"] = 0
    assert not qq.same_questions(edited, _data())


def test_the_read_gives_none_when_canvas_refuses(monkeypatch):
    monkeypatch.setattr(cs, "_LAST_GET_ERROR", "")

    def get(path, params=None):
        if path.endswith("/groups"):
            cs._LAST_GET_ERROR = "Unauthorized"
            return []
        return [Q1]
    monkeypatch.setattr(cs, "_get", get)
    assert cs._pull_quiz_questions("29", 21) is None
    monkeypatch.setattr(cs, "_get", lambda p, params=None:
                        {"quiz_groups": [G]} if p.endswith("/groups") else [Q1, Q2])
    assert cs._pull_quiz_questions("29", 21) == _data()


def test_a_refresh_writes_and_tracks_it(tmp_path):
    quiz = tmp_path / "quiz-1.json"
    entry: dict = {}
    cs._write_questions(quiz, entry, {}, _data())
    qp = tmp_path / "quiz-1.questions.json"
    assert json.loads(qp.read_text()) == _data()
    assert entry["questions_path"] == str(qp) and entry["questions_hash"] == cs._file_hash(qp)
    assert entry["questions_canvas_hash"] == cs._text_hash(json.dumps(_data(), indent=2))
    # tracked: the next refresh replaces it with Canvas's
    qp.write_text("{}")
    again: dict = {}
    cs._write_questions(quiz, again, entry, _data())
    assert json.loads(qp.read_text()) == _data()


def test_a_hand_written_file_that_differs_is_kept_and_not_tracked(tmp_path, capsys):
    qp = tmp_path / "quiz-1.questions.json"
    mine = json.loads(json.dumps(HAND))
    mine["questions"][0]["question_text"] = "My own wording (fake)."
    qp.write_text(json.dumps(mine))
    entry: dict = {}
    cs._write_questions(tmp_path / "quiz-1.json", entry, {}, _data())
    assert json.loads(qp.read_text()) == mine and "questions_path" not in entry
    assert f"refresh that file ({qp}; --pull {qp})" in capsys.readouterr().out


def test_a_hand_written_file_that_matches_is_tracked_with_ids_added(tmp_path, capsys):
    qp = tmp_path / "quiz-1.questions.json"
    qp.write_text(json.dumps(HAND))
    entry: dict = {}
    cs._write_questions(tmp_path / "quiz-1.json", entry, {}, _data())
    saved = json.loads(qp.read_text())
    assert saved["questions"][0]["id"] == 40 and saved["course_id"] == "29"
    assert entry["questions_path"] == str(qp)
    assert "now keeps it up to date" in capsys.readouterr().out


def test_canvas_unreadable_keeps_the_file_and_its_record(tmp_path):
    qp = tmp_path / "quiz-1.questions.json"
    qp.write_text("mine")
    prior = {"questions_path": str(qp), "questions_hash": "h", "questions_canvas_hash": "c"}
    entry: dict = {}
    cs._write_questions(tmp_path / "quiz-1.json", entry, prior, None)
    assert qp.read_text() == "mine" and entry == prior


def test_status_lists_an_edited_questions_file_as_not_sent(tmp_path, capsys, monkeypatch):
    qp = tmp_path / "quiz-1.questions.json"
    qp.write_text("edited")
    quiz = tmp_path / "quiz-1.json"
    quiz.write_text("{}")
    index = {"files": {str(quiz): {"type": "Quiz", "canvas_id": 21, "hash": cs._file_hash(quiz),
                                   "questions_path": str(qp), "questions_hash": "old"}}}
    monkeypatch.setattr(cs, "_load_index", lambda: index)
    monkeypatch.setattr(cs, "_unindexed_markdown", lambda i: [])
    monkeypatch.setattr(cs, "pending_changes", lambda i: {"changed": [], "missing": [],
                                                          "special": []})
    cs.cmd_status()
    out = capsys.readouterr().out
    assert f"M  {qp}  [Quiz questions]" in out and "doesn't send a quiz's questions yet" in out
    assert cs._questions_changed(index) == [str(qp)]


def test_refreshing_the_questions_file_takes_canvas_s(monkeypatch, tmp_path):
    quiz = tmp_path / "quiz-1.json"
    quiz.write_text("{}")
    qp = tmp_path / "quiz-1.questions.json"
    qp.write_text(json.dumps({"questions": [{"question_name": "mine (fake)"}]}))  # hand-written
    index = {"files": {str(quiz): {"type": "Quiz", "canvas_id": 21}}}
    monkeypatch.setattr(cs, "_load_index", lambda: index)
    monkeypatch.setattr(cs, "_save_index", lambda i: None)
    monkeypatch.setattr(cs, "_log_push", lambda *a, **k: None)
    monkeypatch.setattr(cs, "_pull_quiz_questions", lambda c, q: _data())
    cs.cmd_pull("quiz-1.questions.json")
    assert json.loads(qp.read_text()) == _data()
    assert index["files"][str(quiz)]["questions_path"] == str(qp)
    assert quiz.read_text() == "{}"  # the quiz's own file isn't touched


def test_a_course_copy_drops_the_old_courses_questions_version():
    index = {"files": {"q.json": {"type": "Quiz", "canvas_id": 1, "questions_canvas_hash": "x",
                                  "questions_hash": "h"}}}
    out = _course_rebind.apply_rebind(index, {"matched": {"q.json": (1, 2, "title")}}, "30")
    assert "questions_canvas_hash" not in out["files"]["q.json"]


def test_a_hand_written_file_with_its_own_feedback_doesnt_match():
    """Review: a field the instructor wrote that Canvas doesn't hold is never replaced."""
    mine = json.loads(json.dumps(HAND))
    mine["questions"][0]["answers"][1]["answer_comments"] = "my feedback (fake)"
    assert not qq.same_questions(mine, _data())
    mine = json.loads(json.dumps(HAND))
    mine["questions"][0]["neutral_comments"] = "see ch 3 (fake)"
    assert not qq.same_questions(mine, _data())
    mine = json.loads(json.dumps(HAND))
    mine["groups"] = [{"name": "Another group (fake)"}]
    assert not qq.same_questions(mine, _data())
    matching = {"questions": [{"question_type": "matching_question",
                               "answers": [{"answer_match_left": "a", "answer_match_right": "1"}]}]}
    canvas = qq.file_data(1, [{"question_type": "matching_question",
                               "answers": [{"left": "a", "right": "2"}]}], [])
    assert not qq.same_questions(matching, canvas)


def test_canvas_s_returned_names_in_a_hand_written_file_still_match():
    mine = {"questions": [{**Q1}, {**Q2}]}
    assert qq.same_questions(mine, _data())


def test_a_quiz_s_old_questions_file_is_named(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cs, "COURSE_DIR", tmp_path)
    (tmp_path / "week-1").mkdir()
    (tmp_path / "week-2").mkdir()
    old = tmp_path / "week-1" / "quiz-1.questions.json"
    new = tmp_path / "week-2" / "quiz-1.questions.json"
    old.write_text(json.dumps(_data()))
    new.write_text(json.dumps(_data()))
    index = {"files": {str(tmp_path / "week-2" / "quiz-1.json"):
                       {"type": "Quiz", "canvas_id": 21, "questions_path": str(new)}}}
    assert cs._stray_questions(index) == [(str(old), str(new))]
    cs._print_stray_questions(index)
    assert f"?  {old}  (kept in {new})" in capsys.readouterr().out

"""
Unit tests for canvas_quiz_questions.py

Tests the student_view filtering logic (Feature 2 - NGAI Integration).
"""

import sys
from pathlib import Path

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))

from canvas_quiz_questions import _filter_student_view


def test_filter_student_view_strips_weights():
    """Student view should strip answer weights (correct answer indicators)"""
    questions = [
        {
            "id": 1,
            "question_name": "Q1",
            "question_text": "What is 2+2?",
            "question_type": "multiple_choice_question",
            "points_possible": 1,
            "answers": [
                {"id": 101, "text": "4", "weight": 100, "answer_text": "4"},
                {"id": 102, "text": "3", "weight": 0, "answer_text": "3"},
                {"id": 103, "text": "5", "weight": 0, "answer_text": "5"},
            ]
        }
    ]

    filtered = _filter_student_view(questions)

    assert len(filtered) == 1
    assert filtered[0]["id"] == 1
    assert filtered[0]["question_name"] == "Q1"
    assert len(filtered[0]["answers"]) == 3

    # Verify weights are stripped
    for ans in filtered[0]["answers"]:
        assert "weight" not in ans
        assert "answer_weight" not in ans
        assert "text" in ans


def test_filter_student_view_strips_answer_comments():
    """Student view should strip correct/incorrect/neutral comments"""
    questions = [
        {
            "id": 2,
            "question_name": "Q2",
            "question_text": "True or false?",
            "question_type": "true_false_question",
            "points_possible": 1,
            "correct_comments": "Great job!",
            "correct_comments_html": "<p>Great job!</p>",
            "incorrect_comments": "Try again",
            "incorrect_comments_html": "<p>Try again</p>",
            "neutral_comments": "OK",
            "neutral_comments_html": "<p>OK</p>",
            "answers": [
                {"id": 201, "text": "True", "weight": 100},
                {"id": 202, "text": "False", "weight": 0},
            ]
        }
    ]

    filtered = _filter_student_view(questions)

    assert len(filtered) == 1
    assert "correct_comments" not in filtered[0]
    assert "correct_comments_html" not in filtered[0]
    assert "incorrect_comments" not in filtered[0]
    assert "incorrect_comments_html" not in filtered[0]
    assert "neutral_comments" not in filtered[0]
    assert "neutral_comments_html" not in filtered[0]


def test_filter_student_view_preserves_question_structure():
    """Student view should preserve question structure and text"""
    questions = [
        {
            "id": 3,
            "question_name": "Essay Question",
            "question_text": "Explain your reasoning.",
            "question_type": "essay_question",
            "points_possible": 10,
            "answers": []
        }
    ]

    filtered = _filter_student_view(questions)

    assert len(filtered) == 1
    assert filtered[0]["id"] == 3
    assert filtered[0]["question_name"] == "Essay Question"
    assert filtered[0]["question_text"] == "Explain your reasoning."
    assert filtered[0]["question_type"] == "essay_question"
    assert filtered[0]["points_possible"] == 10
    assert filtered[0]["answers"] == []


def test_filter_student_view_handles_multiple_questions():
    """Student view should handle multiple questions correctly"""
    questions = [
        {
            "id": 4,
            "question_name": "Q1",
            "question_text": "First question",
            "answers": [
                {"id": 401, "text": "A", "weight": 100},
                {"id": 402, "text": "B", "weight": 0},
            ]
        },
        {
            "id": 5,
            "question_name": "Q2",
            "question_text": "Second question",
            "answers": [
                {"id": 501, "text": "X", "weight": 0},
                {"id": 502, "text": "Y", "weight": 100},
            ]
        }
    ]

    filtered = _filter_student_view(questions)

    assert len(filtered) == 2
    assert filtered[0]["id"] == 4
    assert filtered[1]["id"] == 5

    # Verify both questions have weights stripped
    for q in filtered:
        for ans in q.get("answers", []):
            assert "weight" not in ans


def test_filter_student_view_empty_list():
    """Student view should handle empty question list"""
    questions = []
    filtered = _filter_student_view(questions)
    assert filtered == []


def test_filter_student_view_no_mutation():
    """Student view filter should not mutate original questions"""
    questions = [
        {
            "id": 6,
            "question_name": "Q6",
            "answers": [
                {"id": 601, "text": "Answer", "weight": 100},
            ]
        }
    ]

    original_weight = questions[0]["answers"][0]["weight"]
    filtered = _filter_student_view(questions)

    # Original should still have weight
    assert questions[0]["answers"][0]["weight"] == original_weight
    # Filtered should not have weight
    assert "weight" not in filtered[0]["answers"][0]


if __name__ == "__main__":
    # Run tests
    test_filter_student_view_strips_weights()
    test_filter_student_view_strips_answer_comments()
    test_filter_student_view_preserves_question_structure()
    test_filter_student_view_handles_multiple_questions()
    test_filter_student_view_empty_list()
    test_filter_student_view_no_mutation()
    print("✅ All Feature 2 unit tests passed")


# --- formatted (HTML) comments -------------------------------------------------
# Canvas renders the plain *_comments fields escaped, so formatted feedback must
# travel in the *_html fields or bullets/italics show as literal tags.

import canvas_quiz_questions as cqq  # noqa: E402


class _Resp:
    status_code = 200

    def json(self):
        return {"id": 1}


def _capture_create(monkeypatch, q):
    sent = {}

    def fake_post(url, headers=None, json=None, timeout=None):
        sent["payload"] = json
        return _Resp()

    monkeypatch.setattr(cqq.requests, "post", fake_post)
    cqq._create_question("1", 2, q)
    return sent["payload"]["question"]


def test_html_comments_are_sent(monkeypatch):
    q = _capture_create(monkeypatch, {
        "question_name": "Q", "question_text": "<p>x</p>",
        "question_type": "multiple_choice_question",
        "answers": [{"answer_text": "A", "answer_weight": 100}],
        "incorrect_comments_html": "<p>Why</p><ul><li><em>b:</em> no</li></ul>",
    })
    assert q["incorrect_comments_html"].startswith("<p>Why</p>")
    assert "incorrect_comments" not in q


def test_essay_neutral_html_comment_sent_without_answers(monkeypatch):
    q = _capture_create(monkeypatch, {
        "question_name": "E", "question_text": "<p>Explain</p>",
        "question_type": "essay_question", "answers": [],
        "neutral_comments_html": "<p>Notes</p>",
    })
    assert q["neutral_comments_html"] == "<p>Notes</p>"
    assert "answers" not in q


def test_plain_comments_still_supported(monkeypatch):
    q = _capture_create(monkeypatch, {
        "question_name": "Q", "question_type": "multiple_choice_question",
        "answers": [{"answer_text": "A", "answer_weight": 100}],
        "correct_comments": "Nice",
    })
    assert q["correct_comments"] == "Nice"


def test_answer_comments_html_passed_per_answer(monkeypatch):
    q = _capture_create(monkeypatch, {
        "question_name": "Q", "question_type": "multiple_choice_question",
        "answers": [{"answer_text": "A", "answer_weight": 0, "answer_comments_html": "<em>no</em>"},
                    {"answer_text": "B", "answer_weight": 100}],
    })
    # Canvas reads the singular; the plural its docs give is ignored (#999)
    assert q["answers"][0]["answer_comment_html"] == "<em>no</em>"
    assert "answer_comment_html" not in q["answers"][1]
    assert "answer_comments_html" not in q["answers"][0]


# --- the course check runs before quiz questions change (slice 1 of the skills work) ---

def _question_file(tmp_path, **extra):
    import json as _json
    p = tmp_path / "quiz.questions.json"
    p.write_text(_json.dumps({"canvas_quiz_id": 7, "course_id": "123",
                              "questions": [{"question_name": "Q1", "question_type": "essay_question"}],
                              **extra}))
    return str(p)


def _stub_canvas(monkeypatch, order):
    monkeypatch.setattr(cqq, "CANVAS_API_TOKEN", "t")
    monkeypatch.setattr(cqq, "CANVAS_BASE_URL", "https://canvas.example")
    monkeypatch.setattr(cqq, "_get_questions", lambda c, q: [{"id": 9, "question_name": "old"}])
    monkeypatch.setattr(cqq, "_delete_question", lambda *a: order.append("delete") or True)
    monkeypatch.setattr(cqq, "_create_question", lambda *a: order.append("create") or {"id": 1})
    monkeypatch.setattr(cqq, "_reaches_students", lambda *a: order.append("students") or True)


def test_clear_runs_the_course_check_before_deleting(monkeypatch, tmp_path):
    order = []
    _stub_canvas(monkeypatch, order)
    monkeypatch.setattr(cqq, "guard_enforce",
                        lambda base, h, cid, **k: order.append(("check", cid, k["mode"], k["allow_override"])))
    cqq.cmd_clear(_question_file(tmp_path))
    assert order[0] == ("check", "123", "write", False) and "delete" in order


def test_update_runs_the_course_check_before_any_change(monkeypatch, tmp_path):
    order = []
    _stub_canvas(monkeypatch, order)
    monkeypatch.setattr(cqq, "guard_enforce",
                        lambda base, h, cid, **k: order.append(("check", cid, k["mode"], k["allow_override"])))
    cqq.cmd_push(_question_file(tmp_path), allow_enrolled=True)
    assert order[0] == ("check", "123", "write", True)


def test_a_refused_course_check_changes_nothing(monkeypatch, tmp_path):
    import pytest as _pytest
    order = []
    _stub_canvas(monkeypatch, order)

    def refuse(*a, **k):
        raise SystemExit(2)
    monkeypatch.setattr(cqq, "guard_enforce", refuse)
    for run in (cqq.cmd_clear, cqq.cmd_push):
        with _pytest.raises(SystemExit):
            run(_question_file(tmp_path))
    assert order == []


# --- #905: students get the new questions, and a failed step never looks done ---

def _exit(run):
    import pytest as _pytest
    with _pytest.raises(SystemExit) as stop:
        run()
    return stop.value.code


def test_questions_that_cant_be_read_are_never_added_beside_the_old(monkeypatch, tmp_path, capsys):
    order = []
    _stub_canvas(monkeypatch, order)
    monkeypatch.setattr(cqq, "guard_enforce", lambda *a, **k: None)

    def unread(*a):
        raise cqq.ReadFailed("fake")
    monkeypatch.setattr(cqq, "_get_questions", unread)
    assert _exit(lambda: cqq.cmd_push(_question_file(tmp_path))) == 1
    assert _exit(lambda: cqq.cmd_clear(_question_file(tmp_path))) == 1
    assert order == [] and "Not tried" in capsys.readouterr().out


def test_an_old_question_canvas_keeps_stops_the_new_ones(monkeypatch, tmp_path):
    order = []
    _stub_canvas(monkeypatch, order)
    monkeypatch.setattr(cqq, "guard_enforce", lambda *a, **k: None)
    monkeypatch.setattr(cqq, "_delete_question", lambda *a: False)
    assert _exit(lambda: cqq.cmd_push(_question_file(tmp_path))) == 1 and order == []


def test_a_question_not_added_is_not_done(monkeypatch, tmp_path, capsys):
    order = []
    _stub_canvas(monkeypatch, order)
    monkeypatch.setattr(cqq, "guard_enforce", lambda *a, **k: None)
    monkeypatch.setattr(cqq, "_create_question", lambda *a: {"error": "fake"})
    assert _exit(lambda: cqq.cmd_push(_question_file(tmp_path))) == 1
    assert "Not done: Canvas didn't confirm 1 question(s)" in capsys.readouterr().out and "students" not in order


def test_a_published_quiz_is_rebuilt_or_named(monkeypatch, capsys):
    quiz, rebuilds = {"id": 7, "question_count": 1, "points_possible": 2.0}, []
    qs = [{"question_type": "essay_question", "points_possible": 2}, {"question_type": "text_only_question"}]

    class Resp:
        def raise_for_status(self): pass
        def json(self): return quiz
    monkeypatch.setattr(cqq._cr, "request", lambda *a, **k: Resp())
    monkeypatch.setattr(cqq._quiz_rebuild, "rebuild", lambda api, h, q, exc: rebuilds.append(q["id"]) or True)
    assert cqq._reaches_students("1", 7, qs) and rebuilds == []  # unpublished: nothing to do
    quiz.update(published=True, can_unpublish=True)
    assert cqq._reaches_students("1", 7, qs) and rebuilds == [7]
    quiz["question_count"] = 0  # it didn't take
    assert not cqq._reaches_students("1", 7, qs) and "Unsure: Canvas shows 0 question(s)" in capsys.readouterr().out
    rebuilds.pop()
    quiz.update(can_unpublish=False)  # students have taken it
    assert not cqq._reaches_students("1", 7, qs) and rebuilds == [7]
    assert "click Save" in capsys.readouterr().out


def test_a_lost_reply_is_never_a_crash_or_done(monkeypatch):
    def lost(*a, **k):
        raise cqq.requests.ConnectionError("fake")
    monkeypatch.setattr(cqq.requests, "delete", lost)
    monkeypatch.setattr(cqq.requests, "post", lost)
    assert cqq._delete_question("1", 7, 9) is False
    assert cqq._create_question("1", 7, {"question_type": "essay_question"})["error"]

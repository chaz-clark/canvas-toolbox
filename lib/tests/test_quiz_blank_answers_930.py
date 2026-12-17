"""#930: a Classic Quiz attempt whose hand-graded answers are all blank can be scored
0 on those questions, clearing the To-Do without changing the grade. Anything in an
answer (text, a file, a picture or link) holds the whole attempt."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import grader_quiz_clear_pending as g  # noqa: E402


def _a(qid, text="", **kw):
    return {"question_id": qid, "correct": "undefined", "points": 0.0, "text": text, **kw}


def test_empty_text_tags_and_spaces_are_blank():
    for text in ("", "   ", "<p></p>", "  <p>&nbsp;</p> ", "<div><br></div>", None):
        assert g.answer_is_blank(_a(1, text)), repr(text)


def test_any_content_is_an_answer():
    assert not g.answer_is_blank(_a(1, "<p>An answer</p>"))
    assert not g.answer_is_blank(_a(1, "x"))
    assert not g.answer_is_blank(_a(1, '<p><img src="/files/9/preview"></p>'))
    assert not g.answer_is_blank(_a(1, '<a href="https://example.com/fake">link</a>'))
    assert not g.answer_is_blank(_a(1, "", attachment_ids=["12"]))


def test_the_plan_takes_only_answers_waiting_for_a_hand_score():
    answers = [_a(1), _a(2, "<p>&nbsp;</p>"),
               {"question_id": 3, "correct": True, "points": 1.0, "text": ""},
               {"question_id": 4, "correct": "defined", "points": 0.0, "text": ""}]
    assert g.blank_answer_plan(answers) == ([1, 2], [])


def test_one_answer_holds_the_attempt():
    blank, answered = g.blank_answer_plan([_a(1), _a(2, "<p>An answer</p>"), _a(3)])
    assert answered == [2] and blank == [1, 3]


def test_the_flag_needs_a_named_student(monkeypatch, capsys):
    import pytest
    monkeypatch.setattr(sys, "argv", ["grader_quiz_clear_pending.py", "--quiz-id", "1",
                                      "--blank-answers-zero"])
    with pytest.raises(SystemExit):
        g.main()
    assert "--user-id" in capsys.readouterr().err


def test_the_version_to_score_is_sent_only_when_attempts_line_up():
    # One saved version per attempt: version N is attempt N.
    assert g.attempt_version([{"attempt": 2}, {"attempt": 1}], 2) == 2
    assert g.attempt_version([{"attempt": 1}], 1) == 1
    # A regrade added a second version of attempt 1: attempt 2 is version 3, so hold.
    assert g.attempt_version([{"attempt": 2}, {"attempt": 1}, {"attempt": 1}], 2) is None
    # Only the latest attempt is scored.
    assert g.attempt_version([{"attempt": 2}, {"attempt": 1}], 1) is None
    # A version Canvas couldn't show (null entry), or no history at all: hold.
    assert g.attempt_version([{"attempt": 2}, None], 2) is None
    assert g.attempt_version([], 1) is None

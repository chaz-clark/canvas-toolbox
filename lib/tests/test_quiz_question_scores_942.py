"""Scores for single Classic Quiz questions, from a CSV (#942). Fake data only.
What it sends, and a lost connection at every request: test_drop_at_every_step.py."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import grader_quiz_scores as g  # noqa: E402

DRAWN = [{"id": 391, "position": 1, "question_name": "Question 1", "points_possible": 1.0},
         {"id": 392, "position": 2, "question_name": "Question 2", "points_possible": 1.0},
         {"id": 395, "position": 3, "question_name": "Question 3", "points_possible": 2.0}]
ANSWERS = [{"question_id": 391, "points": 1.0, "correct": True},
           {"question_id": 392, "points": 0.0, "correct": False},
           {"question_id": 395, "points": 0.0, "correct": "undefined"}]


def _file(tmp_path, text):
    path = tmp_path / "s.csv"
    path.write_text(text)
    return str(path)


def test_the_file_takes_numbers_ids_and_blank_cells(tmp_path):
    columns, rows = g.read_rows(_file(tmp_path, "user_id,Q1,question 2,395\n501,0.75,,1.5\n502,,,\n"))
    assert columns == [1, 2, 395] and rows == {501: {1: 0.75, 395: 1.5}, 502: {}}


@pytest.mark.parametrize("text, why", [
    ("name,Q1\nx,1\n", "user_id"), ("user_id,Q1\n", "at least one"), ("user_id\n501\n", "one column"),
    ("user_id,total\n501,1\n", "isn't a question"), ("user_id,Q1,1\n501,1,1\n", "one column"),
    ("user_id,Q1\nFK-1,1\n", "Line 2: the first cell isn't a user_id"), ("user_id,Q1\n501,-1\n", "isn't a score"),
    ("user_id,Q1\n501,nan\n", "isn't a score"), ("user_id,Q1\n501,1\n501,0\n", "more than once"),
    ("user_id,Q1\n501,1,1\n", "more cells")])
def test_a_file_it_cant_be_sure_of_is_refused(tmp_path, text, why):
    with pytest.raises(g.Problem, match=why):
        g.read_rows(_file(tmp_path, text))


def test_only_what_differs_or_still_waits_is_sent():
    changes = g.plan_student({1: 1.0, 2: 0.25, 3: 0.0}, DRAWN, ANSWERS)
    assert [(c["id"], c["old"], c["new"]) for c in changes] == [(392, 0.0, 0.25), (395, None, 0.0)]
    assert g.plan_student({395: 2.0}, DRAWN, ANSWERS)[0]["name"] == "Question 3"


def test_a_text_only_item_that_repeats_a_number_isnt_the_question():
    # As the practice Canvas gave it after a reorder: the item shares the number before it
    spacer = {"id": 406, "position": 1, "question_name": "Spacer", "points_possible": 0,
              "question_type": "text_only_question"}
    assert g.find_question(1, [spacer, *DRAWN])["id"] == 391


@pytest.mark.parametrize("scores, why", [({1: 1.5}, "more than its 1"), ({4: 1.0}, "no question 4"),
                                         ({1: 0.5, 391: 0.5}, "same question")])
def test_a_score_that_doesnt_fit_is_refused(scores, why):
    with pytest.raises(g.Problem, match=why):
        g.plan_student(scores, DRAWN, ANSWERS)


@pytest.mark.parametrize("quiz_sub, sub, version, why", [
    ({"workflow_state": "untaken", "kept_score": 1}, {"score": 1}, 1, "haven't finished"),
    ({"workflow_state": "complete", "kept_score": 1}, {"score": 1}, None, "versions"),
    ({"workflow_state": "complete", "kept_score": 1}, {"score": 4}, 1, "own score"),
    ({"workflow_state": "complete", "kept_score": 1, "fudge_points": 1}, {"score": 1}, 1, "own score"),
    ({"workflow_state": "complete", "kept_score": 2}, {"score": 1, "entered_score": 2}, 1, "")])
def test_who_is_left_alone(quiz_sub, sub, version, why):
    said = g.why_left_alone(quiz_sub, sub, version)
    assert why in said if why else said == ""

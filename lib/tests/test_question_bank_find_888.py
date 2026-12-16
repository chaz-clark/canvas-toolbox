"""#888: find text in a course's Classic question banks and quizzes, name the quizzes
drawing from each bank, and save the banks to the course folder."""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import question_bank_find as qbf  # noqa: E402

OLD = "https://raw.githubusercontent.com/fivethirtyeight/data/master/old-fake.csv"
BANKS = [
    {"id": 6, "title": "Fake Bank", "questions": [
        {"id": 20, "question_name": "Load data", "question_text": f'<a href="{OLD}">CSV</a>'},
        {"id": 21, "question_name": "Pick", "question_text": "<p>Pick one.</p>",
         "answers": [{"text": "see fivethirtyeight/data too", "comments_html": ""}]}]},
    {"id": 7, "title": "Other Fake Bank", "questions": []},
]
QUIZZES = [
    {"id": 15, "title": "Fake Quiz", "questions": [],
     "groups": [{"id": 1, "name": "From bank", "assessment_question_bank_id": 6}]},
    {"id": 16, "title": "Own Quiz", "questions": [
        {"id": 90, "question_name": "Copied", "question_text": f"<p>{OLD.upper()}</p>"}],
     "groups": []},
]


def test_a_term_is_found_in_banks_answers_and_a_quizs_own_questions():
    r = qbf.find("FiveThirtyEight/Data", BANKS, QUIZZES)
    assert [(b["id"], q["id"], n) for b, q, n, _ in r["banks"]] == [(6, 20, 1), (6, 21, 1)]
    assert [qz["title"] for qz, _g in r["banks"][0][3]] == ["Fake Quiz"]
    assert [(qz["id"], q["id"]) for qz, q, _n in r["quizzes"]] == [(16, 90)]


def test_the_report_links_to_the_bank_and_says_a_quiz_copy_is_separate():
    text = qbf.describe("old-fake.csv", qbf.find("old-fake.csv", BANKS, QUIZZES),
                        "https://canvas.invalid", "1", groups_ok=True)
    assert "https://canvas.invalid/courses/1/question_banks/6" in text
    assert '"Fake Quiz" (group "From bank")' in text
    assert "a copy, so a fix in a bank doesn't change it" in text
    none = qbf.describe("absent", qbf.find("absent", BANKS, QUIZZES), "b", "1", True)
    assert none.endswith("not found in any question bank or quiz.")


def test_a_blank_term_is_refused(capsys):
    assert qbf.main(["--find", "  "]) == 2
    assert "needs some text" in capsys.readouterr().err


def test_save_writes_one_file_per_question_and_removes_what_canvas_dropped(tmp_path):
    (tmp_path / "canvas-copy").mkdir()
    top = qbf.save(BANKS, tmp_path)
    d = top / "fake-bank-6"
    assert sorted(f.name for f in d.iterdir()) == ["20.json", "21.json", "_bank.json"]
    assert json.loads((d / "_bank.json").read_text())["question_count"] == 2
    qbf.save([{**BANKS[0], "questions": BANKS[0]["questions"][:1]}], tmp_path)
    assert sorted(f.name for f in d.iterdir()) == ["20.json", "_bank.json"]
    assert not (top / "other-fake-bank-7").exists()


def test_a_refresh_leaves_the_saved_banks(tmp_path):
    import canvas_sync as cs
    d = tmp_path / "question_banks" / "fake-bank-6"
    d.mkdir(parents=True)
    (d / "20.json").write_text("{}")
    assert cs._cleanup_stale_files(tmp_path, set(), set()) == []

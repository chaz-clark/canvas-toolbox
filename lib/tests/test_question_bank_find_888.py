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


def test_a_link_with_an_ampersand_is_found_as_the_instructor_copies_it():
    q = {"id": 1, "question_text": '<a href="https://x.invalid/d?a=1&amp;b=2">d</a> at&nbsp;fake data'}
    bank = [{"id": 3, "title": "B", "questions": [q]}]
    for term in ("a=1&b=2", "a=1&amp;b=2", "at fake data"):
        assert [n for *_x, n, _d in qbf.find(term, bank, [])["banks"]] == [1], term


def test_an_unfiled_hit_is_called_a_quiz_copy_not_a_place_to_fix():
    unfiled = {"id": 9, "title": "Unfiled Questions",
               "questions": [{"id": 5, "question_text": OLD}]}
    text = qbf.describe("old-fake", qbf.find("old-fake", [unfiled], QUIZZES), "b", "1", True)
    assert "Canvas's copy of a quiz's own question: fix it in the quiz" in text
    assert "question_banks/9" not in text


def test_a_bank_outside_the_course_is_searched_or_named(monkeypatch):
    quizzes = [{"id": 15, "title": "Fake Quiz", "questions": [],
                "groups": [{"name": "G", "assessment_question_bank_id": 777},
                           {"name": "H", "assessment_question_bank_id": 6}]}]

    class R:
        def __init__(self, body, status=200):
            self.body, self.status_code, self.links = body, status, {}

        def json(self):
            return self.body

        def raise_for_status(self):
            if self.status_code >= 400:
                raise qbf.requests.HTTPError(response=self)

    def fake(method, url, **kw):
        if url.endswith("/question_banks/777"):
            return R({"id": 777, "title": "Account Bank", "context_type": "Account",
                      "context_id": 2})
        if url.endswith("/question_banks/777/questions"):
            return R([{"id": 70, "question_text": OLD}])
        raise AssertionError(url)

    monkeypatch.setattr(qbf._cr, "request", fake)
    outside = qbf.read_outside_banks("https://canvas.invalid", {}, BANKS, quizzes)
    text = qbf.describe("old-fake", qbf.find("old-fake", BANKS + outside, quizzes),
                        "https://canvas.invalid", "1", True)
    assert '"Account Bank" (outside this course)' in text
    assert "https://canvas.invalid/accounts/2/question_banks/777" in text

    monkeypatch.setattr(qbf._cr, "request", lambda m, url, **kw: R({}, 403))
    outside = qbf.read_outside_banks("https://canvas.invalid", {}, BANKS, quizzes)
    text = qbf.describe("nowhere", qbf.find("nowhere", BANKS + outside, quizzes), "b", "1", True)
    assert "not found" in text and 'Not searched: "Fake Quiz" draws from a question bank' in text


def test_groups_inside_an_object_are_read_across_pages(monkeypatch):
    pages = {"u1": ({"quiz_groups": [{"id": 1}]}, {"next": {"url": "u2"}}),
             "u2": ({"quiz_groups": [{"id": 2}]}, {})}

    class R:
        def __init__(self, url):
            self.body, self.links = pages[url]
            self.status_code = 200

        def json(self):
            return self.body

        def raise_for_status(self):
            pass

    monkeypatch.setattr(qbf._cr, "request", lambda m, url, **kw: R(url))
    assert qbf._get_all("u1", {}, key="quiz_groups") == [{"id": 1}, {"id": 2}]


def test_save_never_removes_the_instructors_own_files(tmp_path):
    (tmp_path / "canvas-copy").mkdir()
    top = qbf.save(BANKS, tmp_path)
    (top / "fake-bank-6" / "notes.json").write_text("{}")
    mine = top / "my-notes-2024"
    mine.mkdir()
    (mine / "draft.json").write_text("{}")
    qbf.save([], tmp_path)
    assert (top / "fake-bank-6" / "notes.json").exists() and (mine / "draft.json").exists()
    assert not (top / "fake-bank-6" / "20.json").exists()


def test_json_output_is_json_alone(monkeypatch, capsys):
    monkeypatch.setattr(qbf, "_env_canvas", lambda: ("t", "1", "https://canvas.invalid"))
    monkeypatch.setattr(qbf, "guard_enforce", lambda *a, **k: None)
    monkeypatch.setattr(qbf, "read_banks", lambda *a: [dict(b) for b in BANKS])
    monkeypatch.setattr(qbf, "read_quizzes", lambda *a: (QUIZZES, True))
    assert qbf.main(["--find", "old-fake", "--format", "json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["results"]["old-fake"]["banks"][0]["link"].endswith("/question_banks/6")


def test_the_refresh_skip_is_only_the_top_question_banks_folder(tmp_path):
    import canvas_sync as cs
    d = tmp_path / "_files" / "question_banks"
    d.mkdir(parents=True)
    (d / "x.html").write_text("")
    assert cs._cleanup_stale_files(tmp_path, set(), set()) == [str(d / "x.html")]


# --- the guided fix: --replace-with (#888) -----------------------------------------

def test_each_change_shows_where_and_the_text_before_and_after():
    q = {"id": 1, "question_name": "Load", "question_text": f'<p><a href="{OLD}">CSV</a></p>',
         "neutral_comments_html": "See old-fake.csv &amp; more",
         "answers": [{"text": "uses old-fake.csv", "comments": ""}]}
    got = qbf.changes("OLD-fake.csv", "new-fake.csv", q)
    assert [c["where"] for c in got] == ["the question text", "the general comment", "answer 1"]
    assert got[0]["before"].endswith('old-fake.csv">CSV</a></p>')
    assert got[0]["after"].endswith('new-fake.csv">CSV</a></p>')
    assert got[1] == {"where": "the general comment", "before": "See old-fake.csv & more",
                      "after": "See new-fake.csv & more"}


def test_the_guided_fix_links_to_the_question_and_says_no_quiz_needs_saving():
    text = qbf.describe("old-fake", qbf.find("old-fake", BANKS, QUIZZES),
                        "https://canvas.invalid", "1", True, new="new-fake")
    assert "https://canvas.invalid/courses/1/question_banks/6#question_20_question_text" in text
    assert 'to "' in text and "new-fake" in text and "use its HTML view" in text
    assert "no need to save the quizzes" in text
    assert "Quiz \"Own Quiz\": its own question" in text  # a quiz's copy still listed


def test_replace_with_needs_exactly_one_find(capsys):
    assert qbf.main(["--find", "a", "--find", "b", "--replace-with", "c"]) == 2
    assert qbf.main(["--replace-with", "c", "--save"]) == 2
    assert "goes with one --find" in capsys.readouterr().err


def test_a_bank_sharing_its_name_with_another_says_so_with_its_id():
    # Two banks with one name: the instructor needs to know which one they're fixing.
    a = {"id": 701, "title": "Coding Q2 (fake)", "questions": [
        {"id": 1, "question_name": "Q", "question_text": "standard deviation"}]}
    b = {"id": 713, "title": "coding q2 (fake) ", "questions": [
        {"id": 2, "question_name": "Q", "question_text": "standard deviation"}]}
    text = qbf.describe("standard deviation", qbf.find("standard deviation", [a, b], []),
                        "b", "1", True)
    assert "1 other bank here has this name too: this one is bank 701" in text
    assert "this one is bank 713" in text
    solo = qbf.describe("standard deviation", qbf.find("standard deviation", [a], []),
                        "b", "1", True)
    assert "has this name too" not in solo

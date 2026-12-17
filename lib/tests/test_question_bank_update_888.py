"""#888: fix text in a Classic question bank by importing a corrected copy (Canvas's own
export of the bank, text replaced) and moving the quizzes drawing from it."""
from __future__ import annotations

import io
import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import question_bank_update as qbu  # noqa: E402

# Canvas's export shape (from a local Canvas export of a fake bank, 2026-12-17).
BANK_XML = """<?xml version="1.0" encoding="UTF-8"?>
<questestinterop xmlns="http://www.imsglobal.org/xsd/ims_qtiasiv1p2">
  <objectbank ident="gbank">
    <item ident="g1" title="Load old-fake.csv">
      <presentation><material><mattext texttype="text/html">&lt;div&gt;&lt;p&gt;Load &lt;a href="https://x.invalid/old-fake.csv?a=1&amp;amp;b=2"&gt;CSV&lt;/a&gt;&lt;/p&gt;&lt;/div&gt;</mattext></material></presentation>
      <itemfeedback ident="general_fb"><flow_mat><material><mattext texttype="text/html">&lt;p&gt;See OLD-FAKE.csv&lt;/p&gt;</mattext></material></flow_mat></itemfeedback>
    </item>
    <item ident="g2" title="Pick">
      <presentation><material><mattext texttype="text/html">&lt;p&gt;Pick one.&lt;/p&gt;</mattext></material>
        <response_lid ident="response1"><render_choice>
          <response_label ident="5101"><material><mattext texttype="text/plain">old-fake.csv &amp; more</mattext></material></response_label>
          <response_label ident="5102"><material><mattext texttype="text/plain">other</mattext></material></response_label>
        </render_choice></response_lid></presentation>
    </item>
    <item ident="g3" title="Untouched"><presentation><material><mattext texttype="text/html">&lt;p&gt;Same.&lt;/p&gt;</mattext></material></presentation></item>
  </objectbank>
</questestinterop>
"""


def _package(xml=BANK_XML, extra=None):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("imsmanifest.xml", "<manifest/>")
        z.writestr("course_settings/canvas_export.txt", "x")
        z.writestr("non_cc_assessments/gbank.xml.qti", xml)
        for name in extra or []:
            z.writestr(name, "x")
    return out.getvalue()


def _bank_xml(data: bytes) -> str:
    return zipfile.ZipFile(io.BytesIO(data)).read("non_cc_assessments/gbank.xml.qti").decode()


def test_text_is_replaced_in_text_comments_answers_and_names_and_nothing_else():
    fixed, n, items = qbu.edit_bank_xml(BANK_XML, "old-fake.csv", "new-fake.csv")
    assert (n, items) == (4, 2)
    assert 'title="Load new-fake.csv"' in fixed
    assert "new-fake.csv?a=1&amp;amp;b=2" in fixed  # the link's & still escaped twice
    assert "See new-fake.csv" in fixed and "new-fake.csv &amp; more" in fixed
    untouched = BANK_XML.split('<item ident="g3"')[1]
    assert fixed.split('<item ident="g3"')[1] == untouched


def test_a_term_with_an_ampersand_is_found_as_the_instructor_types_it():
    fixed, n, items = qbu.edit_bank_xml(BANK_XML, "a=1&b=2", "a=1&b=3")
    assert (n, items) == (1, 1) and "a=1&amp;amp;b=3" in fixed


def test_the_package_is_refused_when_it_holds_more_than_the_bank_or_misses_a_question():
    out = qbu.corrected_package(_package(), "old-fake.csv", "new-fake.csv", 2)
    assert "new-fake.csv" in _bank_xml(out)
    with pytest.raises(qbu.Stop, match="more than the one bank"):
        qbu.corrected_package(_package(extra=["wiki_content/page.html"]), "old", "new", 2)
    with pytest.raises(qbu.Stop, match="replaced in 2 question"):
        qbu.corrected_package(_package(), "old-fake.csv", "new-fake.csv", 3)


OLD_QS = [
    {"id": 1, "question_type": "essay_question", "question_name": "Load", "points_possible": 5,
     "question_text": '<p>Load <a href="https://x.invalid/old.csv">CSV</a></p>',
     "neutral_comments_html": "<p>See old.csv</p>", "answers": []},
    {"id": 2, "question_type": "multiple_choice_question", "question_name": "Pick",
     "points_possible": 1, "question_text": "<p>Pick.</p>",
     "answers": [{"text": "old.csv", "weight": 100}, {"text": "b", "weight": 0}]},
]


def test_the_new_bank_must_read_as_the_old_one_with_the_text_replaced():
    good = [  # Canvas's import drops a lone wrapping <p> (L56) and writes 5.0 for 5
        {"question_type": "essay_question", "question_name": "Load", "points_possible": 5.0,
         "question_text": 'Load <a href="https://x.invalid/new.csv">CSV</a>',
         "neutral_comments_html": "See new.csv", "answers": []},
        {"question_type": "multiple_choice_question", "question_name": "Pick",
         "points_possible": 1.0, "question_text": "Pick.",
         "answers": [{"text": "new.csv", "weight": 100.0}, {"text": "b", "weight": 0}]}]
    assert qbu.unmatched(OLD_QS, good, "old.csv", "new.csv") == []
    lost_answers = [good[0], {**good[1], "answers": []}]
    assert [q["id"] for q in qbu.unmatched(OLD_QS, lost_answers, "old.csv", "new.csv")] == [2]
    extra = good + [{**good[1], "question_name": "Extra"}]
    assert len(qbu.unmatched(OLD_QS, extra, "old.csv", "new.csv")) == 1


def test_the_order_lists_only_top_level_items_with_no_position_last():
    questions = [{"id": 7, "quiz_group_id": None, "position": None},
                 {"id": 8, "quiz_group_id": 3, "position": 1},  # inside a group: never listed
                 {"id": 9, "quiz_group_id": None, "position": 1}]
    groups = [{"id": 3, "position": 2}, {"id": 4, "position": 3}]
    assert qbu.top_level_order(questions, groups) == [
        ("question", 9), ("group", 3), ("group", 4), ("question", 7)]


class _R:
    def __init__(self, body, status=200):
        self.body, self.status_code, self.headers, self.links = body, status, {}, {}

    def json(self):
        return self.body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise qbu.requests.HTTPError(response=self)


def test_a_quiz_canvas_wont_unpublish_stays_published_and_needs_saving(monkeypatch):
    calls = []

    def fake(method, url, **kw):
        calls.append(kw.get("data"))
        return _R({"errors": "has submissions"}, 400)
    monkeypatch.setattr(qbu._cr, "request", fake)
    assert qbu.rebuild("https://c.invalid/api/v1/courses/1", {}, {"id": 5, "title": "Q"}) is False
    assert calls == [{"quiz[published]": "false"}]  # never sent publish on its own


def test_a_quiz_left_unpublished_is_reported_first(monkeypatch):
    answers = iter([_R({"published": False}), _R({}, 500), _R({}, 500)])
    monkeypatch.setattr(qbu._cr, "request", lambda m, u, **kw: next(answers))
    with pytest.raises(qbu.LeftUnpublished, match="Publish it in Canvas right away"):
        qbu.rebuild("https://c.invalid/api/v1/courses/1", {}, {"id": 5, "title": "Q"})


def test_the_plan_says_what_happens_to_each_quiz():
    bank = {"id": 9, "title": "Fake Bank"}
    quizzes = [
        {"id": 1, "title": "Not taken", "published": True, "can_unpublish": True,
         "groups": [{"assessment_question_bank_id": 9}]},
        {"id": 2, "title": "Taken", "published": True, "can_unpublish": False,
         "groups": [{"assessment_question_bank_id": 9}]},
        {"id": 3, "title": "Other bank", "published": True, "groups": [
            {"assessment_question_bank_id": 8}]}]
    p = qbu.plan(bank, OLD_QS, quizzes, "old.csv", "new.csv")
    text = qbu.describe(p, "https://c.invalid", "1")
    assert [q["id"] for q, _c in p["hits"]] == [1, 2]
    assert "unpublished and published again" in text and "click Save" in text
    assert "Other bank" not in text

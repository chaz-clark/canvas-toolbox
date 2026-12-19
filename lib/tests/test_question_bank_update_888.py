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
    z = zipfile.ZipFile(io.BytesIO(data))
    return z.read(next(n for n in z.namelist() if n.endswith(".qti"))).decode()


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


def test_empty_course_settings_pass_and_real_ones_stop_the_import():
    empty = '<?xml version="1.0"?>\n<assignmentGroups xmlns="x">\n</assignmentGroups>\n'
    full = '<assignmentGroups xmlns="x"><assignmentGroup identifier="g1"/></assignmentGroups>'
    for name, body, ok in [("assignment_groups.xml", empty, True),
                           ("assignment_groups.xml", full, False),
                           ("course_settings.xml", "<course><title>x</title></course>", False)]:
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as z:
            z.writestr("imsmanifest.xml", "<manifest/>")
            z.writestr("non_cc_assessments/gbank.xml.qti", BANK_XML)
            z.writestr(f"course_settings/{name}", body)
        if ok:
            qbu.corrected_package(out.getvalue(), "old-fake.csv", "new-fake.csv", 2)
        else:
            with pytest.raises(qbu.Stop, match="more than the one bank"):
                qbu.corrected_package(out.getvalue(), "old-fake.csv", "new-fake.csv", 2)


def test_the_copy_gets_new_import_keys_everywhere_so_a_second_fix_cant_overwrite_the_first():
    manifest = ('<manifest><resource identifier="gbank" '
                'href="non_cc_assessments/gbank.xml.qti"/></manifest>')
    src = io.BytesIO()
    with zipfile.ZipFile(src, "w") as z:
        z.writestr("imsmanifest.xml", manifest)
        z.writestr("non_cc_assessments/gbank.xml.qti", BANK_XML)
    out = zipfile.ZipFile(io.BytesIO(
        qbu.corrected_package(src.getvalue(), "old-fake.csv", "new-fake.csv", 2)))
    qti = next(n for n in out.namelist() if n.endswith(".qti"))
    xml, man = out.read(qti).decode(), out.read("imsmanifest.xml").decode()
    bank_key = qbu._KEY.findall(xml)[0]
    assert bank_key != "gbank" and qti == f"non_cc_assessments/{bank_key}.xml.qti"
    assert f'identifier="{bank_key}"' in man and qti in man
    assert not {"g1", "g2", "g3"} & set(qbu._KEY.findall(xml))
    assert 'ident="5101"' in xml  # an answer's id stays: the question refers to it


def test_short_answer_answers_are_replaced_and_answer_ids_never_are():
    sa = BANK_XML.replace('<item ident="g3" title="Untouched">', (
        '<item ident="g4" title="SA"><itemmetadata><qtimetadata><qtimetadatafield>'
        '<fieldlabel>question_type</fieldlabel><fieldentry>short_answer_question'
        '</fieldentry></qtimetadatafield></qtimetadata></itemmetadata><resprocessing>'
        '<conditionvar><varequal respident="response1">OLD-FAKE.csv</varequal>'
        '</conditionvar></resprocessing></item>\n    <item ident="g3" title="Untouched">'))
    mc = sa.replace("</render_choice>", "</render_choice><varequal respident=\"r\">"
                    "old-fake.csv</varequal>", 1)
    fixed, _n, items = qbu.edit_bank_xml(mc, "old-fake.csv", "new-fake.csv")
    assert ">new-fake.csv</varequal>" in fixed.split('<item ident="g4"')[1]
    assert '"r">old-fake.csv</varequal>' in fixed  # not a typed-answer question
    assert items == 3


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
    code = [{**OLD_QS[1], "question_text": "<pre>if x:\n    go()</pre>"}]
    flat = [{**code[0], "question_text": "<pre>if x: go()</pre>"}]
    assert qbu.unmatched(code, flat, "zz", "zz")  # lost indentation stops the run
    numeric = [{**OLD_QS[1], "answers": [{"text": "", "weight": 100, "exact": 4, "margin": 0}]}]
    widened = [{**numeric[0], "answers": [{"text": "", "weight": 100, "exact": "4.0",
                                           "margin": "0.5"}]}]
    assert qbu.unmatched(numeric, widened, "zz", "zz")
    lost_answers = [good[0], {**good[1], "answers": []}]
    assert [q["id"] for q in qbu.unmatched(OLD_QS, lost_answers, "old.csv", "new.csv")] == [2]
    extra = good + [{**good[1], "question_name": "Extra"}]
    assert len(qbu.unmatched(OLD_QS, extra, "old.csv", "new.csv")) == 1


QUIZ_QTI = """<?xml version="1.0"?>
<questestinterop xmlns="http://www.imsglobal.org/xsd/ims_qtiasiv1p2"><assessment ident="gq">
<section ident="root_section"><item ident="g1" title="q1"/><section ident="g2" title="A">
<selection_ordering/></section><item ident="g3" title="q2"/></section></assessment>
</questestinterop>"""


def test_the_quiz_order_comes_from_canvas_export(monkeypatch):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("non_cc_assessments/gq.xml.qti", QUIZ_QTI)
    monkeypatch.setattr(qbu, "_export", lambda *a, **k: out.getvalue())
    seq = qbu.quiz_sequence(API, {}, 5)
    assert seq == [("question", "q1"), ("group", "A"), ("question", "q2")]
    questions = [{"id": 9, "question_name": "q2", "quiz_group_id": None, "position": None},
                 {"id": 7, "question_name": "q1", "quiz_group_id": None, "position": None},
                 {"id": 8, "question_name": "in A", "quiz_group_id": 3, "position": 1}]
    questions = [questions[1], questions[0], questions[2]]  # Canvas lists by position
    assert qbu.top_level_order(seq, questions, [{"id": 3, "name": "A", "position": 2}]) == [
        ("question", 7), ("group", 3), ("question", 9)]
    with pytest.raises(qbu.Stop, match="don't agree"):
        qbu.top_level_order(seq, questions[:1], [{"id": 3, "name": "A", "position": 2}])
    with pytest.raises(qbu.Stop, match='lists "q1" where its list has "q2"'):
        qbu.top_level_order(seq, [questions[1], questions[0]], [{"id": 3, "name": "A"}])


class _R:
    def __init__(self, body=None, status=200):
        self.body, self.status_code, self.headers, self.links = body, status, {}, {}

    def json(self):
        return self.body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise qbu.requests.HTTPError(response=self)


API = "https://c.invalid/api/v1/courses/1"


class FakeCanvas:
    """One course's Classic Quizzes: questions, groups, publishing, reorder."""

    def __init__(self, quizzes):
        self.quizzes = quizzes  # id -> {"published", "questions": [...], "groups": [...]}
        self.next_id = 900
        self.fail = None  # (method, url-part) -> exception or status, sent once
        self.refuse_unpublish = False
        self.sent = []

    def __call__(self, method, url, **kw):
        method = method.upper()
        self.sent.append((method, url.replace(API, "")))
        for (m, part), what in list((self.fail or {}).items()):
            if m == method and part in url:
                del self.fail[(m, part)]
                if isinstance(what, Exception):
                    raise what
                return _R({}, what)
        path = url.replace(API, "").strip("/").split("/")
        qz = self.quizzes[int(path[1])]
        if len(path) == 2:
            if method == "PUT":
                want = kw["data"]["quiz[published]"] == "true"
                if not want and self.refuse_unpublish:
                    return _R({"errors": "has submissions"}, 400)
                qz["published"] = want
            return _R({"published": qz["published"]})
        if path[2] == "questions":  # by position; the API's own position is unreliable
            return _R([{**q, "position": None} for q in sorted(
                qz["questions"], key=lambda q: (q["position"], q["id"]))])
        if path[2] == "groups" and len(path) == 3:
            if method == "POST":
                d = kw["data"]
                self.next_id += 1
                g = {"id": self.next_id, "name": d["quiz_groups[][name]"],
                     "pick_count": int(d["quiz_groups[][pick_count]"]),
                     "question_points": float(d["quiz_groups[][question_points]"]),
                     "assessment_question_bank_id": int(
                         d["quiz_groups[][assessment_question_bank_id]"]),
                     "position": len(qz["questions"]) + len(qz["groups"]) + 1}
                qz["groups"].append(g)
                return _R({"quiz_groups": [dict(g)]})
            return _R({"quiz_groups": [dict(g) for g in qz["groups"]]})
        if path[2] == "groups" and method == "DELETE":
            qz["groups"] = [g for g in qz["groups"] if g["id"] != int(path[3])]
            return _R({}, 204)
        if path[2] == "reorder":
            pairs = kw["data"]
            ids = [v for k, v in pairs if k == "order[][id]"]
            kinds = [v for k, v in pairs if k == "order[][type]"]
            for pos, (i, kind) in enumerate(zip(ids, kinds), 1):
                items = qz["groups"] if kind == "group" else qz["questions"]
                for x in items:
                    if str(x["id"]) == i:
                        x["position"] = pos
                        if kind == "question":
                            x["quiz_group_id"] = None
            return _R({}, 204)
        raise AssertionError(url)

    def sequence(self, quiz_id):
        """What Canvas's export of the quiz lists, in order."""
        qz = self.quizzes[quiz_id]
        items = [(q["position"], "question", q["question_name"]) for q in qz["questions"]
                 if not q.get("quiz_group_id")]
        items += [(g["position"], "group", g["name"]) for g in qz["groups"]]
        return [(kind, name) for _p, kind, name in sorted(items)]

    def order(self, quiz_id):
        qz = self.quizzes[quiz_id]
        items = [(q["position"], q["name"]) for q in qz["questions"]
                 if not q.get("quiz_group_id")]
        items += [(g["position"], f'{g["name"]}@{g["assessment_question_bank_id"]}')
                  for g in qz["groups"]]
        return [name for _p, name in sorted(items)]


def _quiz(published=True):
    return {"published": published, "questions": [
        {"id": 1, "name": "q1", "question_name": "q1", "position": 1, "quiz_group_id": None},
        {"id": 2, "name": "q2", "question_name": "q2", "position": 3, "quiz_group_id": None},
        {"id": 3, "name": "q3", "question_name": "q3", "position": 5, "quiz_group_id": None},
        {"id": 4, "name": "in-A", "question_name": "in-A", "position": 1,
         "quiz_group_id": 11}],
        "groups": [{"id": 11, "name": "A", "pick_count": 1, "question_points": 2,
                    "assessment_question_bank_id": 7, "position": 2},
                   {"id": 12, "name": "B", "pick_count": 2, "question_points": 1,
                    "assessment_question_bank_id": 7, "position": 4}]}


@pytest.fixture
def canvas(monkeypatch):
    def make(quizzes):
        fake = FakeCanvas(quizzes)
        monkeypatch.setattr(qbu._cr, "request", lambda m, u, **kw: fake(m, u, **kw))
        monkeypatch.setattr(qbu._cr, "settle", lambda look, **kw: look())
        monkeypatch.setattr(qbu, "quiz_sequence", lambda api, h, quiz_id: fake.sequence(quiz_id))
        return fake
    return make


def test_two_groups_on_the_bank_each_move_into_their_own_place(canvas):
    fake = canvas({5: _quiz()})
    log = []
    qbu.move_quiz(API, {}, {"id": 5, "title": "Quiz"}, 7, 8, log.append)
    assert fake.order(5) == ["q1", "A@8", "q2", "B@8", "q3"]
    assert fake.quizzes[5]["questions"][3]["quiz_group_id"] == 11  # never reordered out
    assert log[-1].startswith('Quiz "Quiz" now draws from the new bank')


def test_a_group_an_earlier_run_added_is_used_not_added_again(canvas):
    quiz = _quiz()
    quiz["groups"].append({"id": 20, "name": "A", "pick_count": 1, "question_points": 2.0,
                           "assessment_question_bank_id": 8, "position": 6})
    fake = canvas({5: quiz})
    qbu.move_quiz(API, {}, {"id": 5, "title": "Quiz"}, 7, 8, lambda s: None)
    assert sum(m == "POST" and u.endswith("/groups") for m, u in fake.sent) == 1  # B only
    assert fake.order(5) == ["q1", "A@8", "q2", "B@8", "q3"]


def test_a_cut_reply_when_adding_a_group_is_settled_by_reading_back(canvas):
    fake = canvas({5: _quiz()})
    real = fake.__call__

    def drop_after_landing(m, u, **kw):
        r = real(m, u, **kw)
        if m == "POST" and u.endswith("/groups") and not fake.sent_drop:
            fake.sent_drop = True
            raise qbu._cr.UnsureWrite("cut")
        return r
    fake.sent_drop = False
    qbu._cr.request = drop_after_landing  # monkeypatched by the fixture; restored after
    qbu.move_quiz(API, {}, {"id": 5, "title": "Quiz"}, 7, 8, lambda s: None)
    assert [g["assessment_question_bank_id"] for g in fake.quizzes[5]["groups"]] == [8, 8]


def test_a_quiz_canvas_wont_unpublish_stays_published_and_needs_saving(canvas):
    fake = canvas({5: _quiz()})
    fake.refuse_unpublish = True
    assert qbu.rebuild(API, {}, {"id": 5, "title": "Q"}) is False
    assert fake.quizzes[5]["published"] is True


def test_an_unpublish_whose_reply_was_lost_is_read_back_and_published_again(canvas):
    fake = canvas({5: _quiz()})
    real = fake.__call__

    def lose_reply(m, u, **kw):
        r = real(m, u, **kw)
        if m == "PUT" and kw["data"]["quiz[published]"] == "false":
            raise qbu.requests.ConnectionError("reply lost")
        return r
    qbu._cr.request = lose_reply
    assert qbu.rebuild(API, {}, {"id": 5, "title": "Q"}) is True
    assert fake.quizzes[5]["published"] is True


def test_a_quiz_left_unpublished_is_reported_first(canvas):
    fake = canvas({5: _quiz()})
    real = fake.__call__

    def never_publish(m, u, **kw):
        if m == "PUT" and kw["data"]["quiz[published]"] == "true":
            raise qbu.requests.ConnectionError("down")
        return real(m, u, **kw)
    qbu._cr.request = never_publish
    with pytest.raises(qbu.LeftUnpublished, match="Check it in Canvas right away"):
        qbu.rebuild(API, {}, {"id": 5, "title": "Q"})


def _p(quizzes, earlier=None):
    bank = {"id": 7, "title": "Fake Bank", "context_type": "Course", "context_id": 1}
    return qbu.plan(bank, OLD_QS, quizzes, "old.csv", "new.csv", earlier)


def test_a_stop_partway_says_what_was_done_what_is_unsure_and_what_was_not(canvas, capsys):
    fake = canvas({5: _quiz(), 6: _quiz()})
    fake.fail = {("DELETE", "/quizzes/5/groups/12"): qbu.requests.ConnectionError("down")}
    quizzes = [{"id": i, "title": f"Quiz {i}", "published": True, "can_unpublish": True,
                "groups": [{"assessment_question_bank_id": 7}]} for i in (5, 6)]
    earlier = {"id": 8, "title": "Fake Bank", "context_type": "Course", "context_id": 1}
    code = qbu._apply(_p(quizzes, earlier), API, "https://c.invalid", "1", {},
                      build=lambda: pytest.fail("imported again"),
                      check=lambda nb: pytest.fail("checked again"))
    out = capsys.readouterr().out
    assert code == 1
    assert 'Removed the old group "A" from quiz "Quiz 5"' in out
    assert 'Unsure: Quiz "Quiz 5" was being moved' in out
    assert 'Not done: quiz "Quiz 6"' in out
    assert "Running this again picks up where it stopped" in out
    assert fake.quizzes[6]["groups"][0]["assessment_question_bank_id"] == 7


def test_a_run_with_the_earlier_copy_moves_rebuilds_and_lists_what_to_save(canvas, capsys):
    fake = canvas({5: _quiz(), 6: _quiz()})
    fake.quizzes[6]["groups"] = [{**g, "assessment_question_bank_id": 8}
                                 for g in fake.quizzes[6]["groups"]]
    quizzes = [{"id": 5, "title": "Not taken", "published": True, "can_unpublish": True,
                "groups": [{"assessment_question_bank_id": 7}]},
               {"id": 6, "title": "Taken, moved before", "published": True,
                "can_unpublish": False, "groups": [{"assessment_question_bank_id": 8}]}]
    earlier = {"id": 8, "title": "Fake Bank", "context_type": "Course", "context_id": 1}
    p = _p(quizzes, earlier)
    text = qbu.describe(p, "https://c.invalid", "1")
    assert "nothing is imported again" in text and "already moved by an earlier run" in text
    assert qbu._apply(p, API, "https://c.invalid", "1", {}, "old.csv", "new.csv") == 0
    out = capsys.readouterr().out
    assert 'Published "Not taken" again' in out
    assert "Taken, moved before: https://c.invalid/courses/1/quizzes/6/edit" in out
    assert not any(m == "POST" and "/quizzes/6/" in u for m, u in fake.sent)


def test_the_plan_says_what_happens_to_each_quiz():
    quizzes = [
        {"id": 1, "title": "Not taken", "published": True, "can_unpublish": True,
         "groups": [{"assessment_question_bank_id": 7}]},
        {"id": 2, "title": "Taken", "published": True, "can_unpublish": False,
         "groups": [{"assessment_question_bank_id": 7}]},
        {"id": 3, "title": "Other bank", "published": True, "groups": [
            {"assessment_question_bank_id": 6}]}]
    p = _p(quizzes)
    text = qbu.describe(p, "https://c.invalid", "1")
    assert [q["id"] for q in p["quizzes"]] == [1, 2]
    assert "unpublished and published again" in text and "click Save" in text
    assert "not yet published reaches students too" in text and "Other bank" not in text


@pytest.mark.parametrize("find,new", [('<a href="x">', '<a href="y">'), ("old", "<b>new</b>"),
                                      ("old", "new&nbsp;text")])
def test_markup_is_refused_before_canvas_is_read(find, new, monkeypatch, capsys):
    monkeypatch.setattr(qbu, "_env_canvas", lambda: pytest.fail("Canvas was read"))
    assert qbu.main(["--bank-id", "9", "--find", find, "--replace-with", new]) == 2
    assert "without HTML tags" in capsys.readouterr().err

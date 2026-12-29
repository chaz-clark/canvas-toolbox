"""#1115 part 3: a bank file written in the course folder makes a new question bank, and a
new question group draws from a bank by its name."""
from __future__ import annotations

import io
import json
import re
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "lib" / "tools"))
import _question_banks as qb  # noqa: E402
import _quiz_questions as qq  # noqa: E402
import _sync_state  # noqa: E402
import canvas_sync as cs  # noqa: E402
import question_bank_find as qbf  # noqa: E402
import question_bank_update as qbu  # noqa: E402

DOC = (ROOT / "skills" / "course-build" / "references" / "question-banks.md").read_text(encoding="utf-8")
XML = re.search(r"```xml\n(.*?)\n```", DOC, re.S).group(1)  # the page's own example


class Canvas:
    """The course's banks; an import adds one, as the local Canvas did 2026-12-29."""

    def __init__(self, monkeypatch):
        self.banks: dict = {}
        self.imports = 0
        self.drop = self.garble = self.slow = self.refuse = False
        monkeypatch.setattr(cs, "CANVAS_COURSE_ID", "29")
        monkeypatch.setattr(qbf, "_get_all", lambda *a, **k: self.listed())
        monkeypatch.setattr(cs, "_get", lambda path, params=None: self.listed())
        monkeypatch.setattr(cs, "_LAST_GET_ERROR", "")
        monkeypatch.setattr(qbu, "export_bank", lambda api, h, i: self.banks[i])
        monkeypatch.setattr(qbu, "import_package", self.take)

    def listed(self):
        return [{"id": i, "title": qb.name(qb.bank_xml(e))} for i, e in self.banks.items()]

    def take(self, api, headers, data, name):
        self.imports += 1
        if self.refuse:
            raise qbu.Refused("Canvas said no (fake)")
        if self.slow:                                  # still importing when the wait ends
            raise qbu.Stop("took too long (fake)")
        xml = qb.bank_xml(data).replace("</qtimetadatafield></qtimetadata>\n<item", "</qtimetadatafield><qtimetadatafield>"
                                        "<fieldlabel>bank_context_uuid</fieldlabel><fieldentry>x</fieldentry>"
                                        "</qtimetadatafield></qtimetadata>\n<item", 1)
        if self.garble:
            xml = xml.replace("version A.", "something else")
        self.banks[40 + self.imports] = qb.new_package(xml)
        if self.drop:
            raise qbu.requests.ConnectionError("dropped (fake)")
        return []


@pytest.fixture
def course(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cs, "COURSE_DIR", Path("canvas-copy"))
    monkeypatch.setattr(cs, "_save_index", lambda i: None)
    monkeypatch.setattr(_sync_state, "COURSE_DIR", Path("canvas-copy"))
    fp = Path("canvas-copy/question_banks/week-3.bank.xml")
    fp.parent.mkdir(parents=True)
    fp.write_text(XML)
    return Canvas(monkeypatch), str(fp), {}


def _run():
    return {k: [] for k in ("changed", "not_checked", "unchecked", "frame_only", "failed", "unsure")}


def test_a_written_bank_file_waits_and_is_named(course, monkeypatch, capsys):
    canvas, fp, index = course
    assert ("New question bank", fp) in _sync_state._special_file_changes(index)
    assert cs._target_problem(fp, {"files": {}}) is None
    monkeypatch.setattr(cs, "_load_index", lambda: {"files": {}})
    cs.cmd_status()
    assert "'Week 3 versions' with 2 question(s): Version A, The mean" in capsys.readouterr().out


def test_a_new_bank_is_made_once_and_kept(course):
    canvas, fp, index = course
    assert cs._create_bank(index, fp, _run()) is True
    rec = index["question_banks"][fp]
    assert rec["canvas_bank_id"] == 41 and rec["title"] == "Week 3 versions"
    assert "bank_context_uuid" in Path(fp).read_text()                     # Canvas's version now
    assert qb.export_path(Path(fp)).exists() and cs._banks_changed(index) == []
    assert qb.new_files(Path("canvas-copy"), index) == []                  # nothing waiting


def test_the_order_canvas_lists_questions_in_isnt_a_difference():
    a, b = re.findall(r"<item\b.*?</item>", XML, re.S)
    swapped = XML.replace(a, "@").replace(b, a).replace("@", b)
    assert swapped != XML and qb.same_bank(XML, swapped)
    assert qb.differing(XML, swapped.replace("version A.", "another")) == ["Version A"]
    assert qb.differing(XML, XML.replace(b, a)) == ["The mean"]             # a repeat isn't a match
    assert qb.differing(XML, XML.replace(b, "")) == ["The mean"]
    assert qb.differing(XML.replace(b, ""), XML) == ["1 question(s) fewer than Canvas's"]


def test_a_dropped_import_isnt_made_twice(course):
    canvas, fp, index = course
    canvas.drop = True
    run = _run()
    assert cs._create_bank(index, fp, run) is False and run["unsure"] == [fp] and "question_banks" not in index
    canvas.drop = False
    assert cs._create_bank(index, fp, _run()) is True
    assert canvas.imports == 1 and index["question_banks"][fp]["canvas_bank_id"] == 41


def test_a_bank_that_reads_back_differently_is_not_done(course, capsys):
    canvas, fp, index = course
    canvas.garble = True
    run = _run()
    assert cs._create_bank(index, fp, run) is False and run["failed"] == [fp] and "question_banks" not in index
    assert "don't read as in your file: Version A" in capsys.readouterr().out
    assert cs._create_bank(index, fp, _run()) is False and canvas.imports == 1
    assert "already has another bank named" in capsys.readouterr().out


def test_a_slow_import_isnt_sent_again_until_it_had_time(course, capsys, monkeypatch):
    canvas, fp, index = course
    canvas.slow = True
    assert cs._create_bank(index, fp, _run()) is False
    canvas.slow = False
    run = _run()
    assert cs._create_bank(index, fp, run) is False and run["not_checked"] == [fp] and canvas.imports == 1
    assert "may still be importing it" in capsys.readouterr().out
    index["question_banks_sent"][fp]["at"] -= cs._IMPORT_WAIT + 1
    assert cs._create_bank(index, fp, _run()) is True and canvas.imports == 2
    assert index["question_banks_sent"] == {}


def test_a_refused_import_can_be_sent_again_at_once(course):
    canvas, fp, index = course
    canvas.refuse = True
    run = _run()
    assert cs._create_bank(index, fp, run) is False and run["failed"] == [fp]
    canvas.refuse = False
    assert cs._create_bank(index, fp, _run()) is True


@pytest.mark.parametrize("url, state, kind", [
    ("http://x/content_migrations/1", "failed", qbu.Refused), ("http://x/content_exports/1", "failed", qbu.Stop)])
def test_only_a_failed_import_counts_as_refused(monkeypatch, url, state, kind):
    class Got:
        def json(self):
            return {"workflow_state": state}
    monkeypatch.setattr(qbu, "_call", lambda *a, **k: Got())
    with pytest.raises(qbu.Stop) as exc:
        qbu._wait(url, {}, ("done",), ("failed",), sleep=lambda s: None)
    assert type(exc.value) is kind


def test_a_file_that_isnt_utf8_is_named_not_a_crash(course, monkeypatch, capsys):
    canvas, fp, index = course
    Path(fp).write_bytes(XML.replace("The mean", "Café").encode("cp1252"))
    monkeypatch.setattr(cs, "_load_index", lambda: {"files": {}})
    cs.cmd_status()
    assert cs._create_bank(index, fp, _run()) is False and canvas.imports == 0
    assert "Save it as UTF-8" in capsys.readouterr().out


@pytest.mark.parametrize("old, new, why", [
    ("Week 3 versions", " ", "no bank_title"),
    ('ident="q2"', 'ident="q1"', "an ident of its own"),
    ('title="Version A"', "", "question 1 has no title"),
    ("file_upload_question", "upload", "question 1 needs a question_type"),
    ("<fieldlabel>points_possible", "<fieldlabel>points", "needs points_possible"),
    ("</objectbank>", "", "isn't valid XML"),
    ('<objectbank ident="bank">', "<objectbank>", "needs an ident"),
    ('ident="q2"', "ident='q2'", "Write it plainly"),
    ("<presentation>", "<!-- note --><presentation>", "Write it plainly"),
])
def test_a_file_canvas_would_misread_isnt_sent(course, capsys, old, new, why):
    canvas, fp, index = course
    Path(fp).write_text(XML.replace(old, new))
    run = _run()
    assert cs._create_bank(index, fp, run) is False
    assert canvas.imports == 0 and run["invalid"] == [fp] and why in capsys.readouterr().out


def test_a_bank_canvas_wrote_never_becomes_a_new_one(course):
    """A course copied to a new one drops its records but keeps the files."""
    canvas, fp, index = course
    cs._create_bank(index, fp, _run())
    assert qb.new_files(Path("canvas-copy"), {}) == []


def test_the_package_holds_only_the_bank_under_new_keys():
    """An ident written by hand can be a word used elsewhere: "bank" is in bank_title."""
    data = qb.new_package(XML)
    z = zipfile.ZipFile(io.BytesIO(data))
    [bank] = [n for n in z.namelist() if n.endswith(".qti")]
    manifest, sent = z.read("imsmanifest.xml").decode(), qb.bank_xml(data)
    assert all(n in manifest for n in z.namelist() if n != "imsmanifest.xml")
    assert qb.same_bank(sent, XML) and 'ident="bank"' not in sent
    key = re.search(r'<objectbank ident="([^"]+)"', sent).group(1)
    assert key in bank and f'identifier="{key}"' in manifest
    assert qb.bank_xml(qb.new_package(XML)) != sent                        # new each time


# --- a group that draws from a bank ---------------------------------------------------

GROUP = {"name": "V (fake)", "pick_count": 1, "question_points": 1}


def _banks(monkeypatch, kept=None, listed=((7, "Week 3 versions"),)):
    monkeypatch.setattr(cs, "_LAST_GET_ERROR", "")
    monkeypatch.setattr(cs, "_get", lambda *a, **k: [{"id": i, "title": t} for i, t in listed])
    monkeypatch.setattr(cs, "_load_index", lambda: {"question_banks": kept or {}})


def test_a_group_finds_its_bank_by_name(monkeypatch):
    _banks(monkeypatch)
    local = {"questions": [], "groups": [{**GROUP, "bank": "Week 3 versions"}]}
    assert cs._find_group_banks(local) == []
    [new] = qq.plan(local, {"questions": [], "groups": []})["group_create"]
    assert qq.group_payload(new)["quiz_groups"][0]["assessment_question_bank_id"] == 7
    assert "bank" not in qq.group_payload(new)["quiz_groups"][0]
    assert "picks 1 from the question bank 'Week 3 versions'" in qq.group_lines(local, {})[0]


@pytest.mark.parametrize("group, why", [
    ({"bank": "Nope"}, "no bank with that name"), ({"assessment_question_bank_id": 99}, "doesn't have")])
def test_a_bank_the_course_doesnt_have_stops_the_file(monkeypatch, group, why):
    _banks(monkeypatch)
    assert why in cs._find_group_banks({"groups": [{**GROUP, **group}]})[0]


def test_two_banks_with_one_name(monkeypatch):
    """An edited bank's old copy keeps its name (#1002): the one the folder keeps is meant."""
    both = ((7, "W"), (8, "W"))
    _banks(monkeypatch, listed=both)
    assert "2 banks with that name" in cs._find_group_banks({"groups": [{**GROUP, "bank": "W"}]})[0]
    _banks(monkeypatch, listed=both, kept={"x.bank.xml": {"title": "W", "canvas_bank_id": 8}})
    local = {"groups": [{**GROUP, "bank": "W"}]}
    assert cs._find_group_banks(local) == [] and local["groups"][0]["assessment_question_bank_id"] == 8


def test_a_waiting_bank_file_s_name_never_means_another_bank(course, monkeypatch):
    """The new bank failed, or its name is taken: the quiz mustn't draw from the other one."""
    _banks(monkeypatch)
    local = {"groups": [{**GROUP, "bank": "Week 3 versions"}]}
    assert "Make that bank first" in cs._find_group_banks(local)[0]
    assert "assessment_question_bank_id" not in local["groups"][0]


def test_the_preview_names_the_bank_s_questions_and_warns(course):
    """Before the yes, for a bank still waiting and for one Canvas has."""
    canvas, fp, index = course
    group = {**GROUP, "pick_count": 3}
    for bank in ({"bank": "Week 3 versions"}, {"assessment_question_bank_id": 41}):
        lines = qq.group_lines({"questions": [], "groups": [{**group, **bank}]}, {},
                               qb.held(Path("canvas-copy"), index))
        assert "Version A, The mean" in lines[0] and "students get 2" in lines[1]
        cs._create_bank(index, fp, _run())


def test_one_update_makes_the_bank_before_the_quiz(course, monkeypatch):
    monkeypatch.setattr(cs, "_check_env", lambda: None)
    canvas, fp, index = course
    qp = Path("canvas-copy/quiz-1.questions.json")
    qp.write_text(json.dumps({"canvas_quiz_id": 21, "questions": [], "groups": []}))
    order = []
    index.update(files={"canvas-copy/quiz-1.json": {"type": "Quiz", "canvas_id": 21, "title": "Q (fake)",
                                                    "questions_path": str(qp), "questions_hash": "old"}})
    Path("canvas-copy/quiz-1.json").write_text("{}")
    index["files"]["canvas-copy/quiz-1.json"]["hash"] = cs._file_hash(Path("canvas-copy/quiz-1.json"))
    monkeypatch.setattr(cs, "_load_index", lambda: index)
    monkeypatch.setattr(cs, "_save_index", lambda i: None)
    monkeypatch.setattr(cs, "_create_bank", lambda *a: order.append("bank") or True)
    monkeypatch.setattr(cs, "_push_quiz_questions", lambda *a: order.append("quiz") or True)
    cs.cmd_push(summary="test")
    assert order == ["bank", "quiz"]


def test_a_plan_s_preview_names_the_new_bank(course):
    import canvas_change_plan as plan
    canvas, fp, index = course
    assert plan._contents({"tool": "canvas_sync.py", "args": ["--update", fp]}, Path(".")) == [
        "New question bank: 'Week 3 versions' with 2 question(s): Version A, The mean"]

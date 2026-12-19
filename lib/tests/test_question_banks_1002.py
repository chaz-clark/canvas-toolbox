"""#1002 ticket "bank a": a refresh asked for banks writes each Classic question bank the
course's quizzes draw from to the course folder, as Canvas's own export. Nothing is
sent. A bank file edited since the refresh, or written by hand, is never overwritten
unless asked; a bank owned elsewhere is named, not fetched."""
from __future__ import annotations

import io
import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import _course_rebind  # noqa: E402
import _question_banks as qb  # noqa: E402
import canvas_sync as cs  # noqa: E402
import question_bank_update as qbu  # noqa: E402


def _qti(text="Pick the fake answer.", ident="g1", ctx="ctxA", title="Bank (fake)"):
    return (f'<questestinterop><objectbank ident="{ident}"><qtimetadata>'
            f"<qtimetadatafield><fieldlabel>bank_title</fieldlabel><fieldentry>{title}"
            f"</fieldentry></qtimetadatafield><qtimetadatafield><fieldlabel>bank_context_uuid"
            f"</fieldlabel><fieldentry>{ctx}</fieldentry></qtimetadatafield></qtimetadata>"
            f'<item ident="{ident}i" title="Q1 (fake)"><mattext>{text}</mattext></item>'
            f"</objectbank></questestinterop>")


def _export(xml=None, banks=1):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("imsmanifest.xml", "<manifest/>")
        for n in range(banks):
            z.writestr(f"non_cc_assessments/g{n}.xml.qti", xml or _qti())
    return out.getvalue()


def test_the_bank_file_is_the_export_s_qti():
    assert qb.bank_xml(_export()) == _qti()
    with pytest.raises(qb.NotOneBank):
        qb.bank_xml(_export(banks=2))
    assert qb.title(_qti()) == "Bank (fake)"
    assert qb.export_path(Path("c/question_banks/bank-fake.bank.xml")) == \
        Path(".canvas/question_banks/bank-fake.zip")


def test_two_exports_compare_apart_from_keys_and_course():
    assert qb.same_bank(_qti(), _qti(ident="g9", ctx="ctxB"))
    assert not qb.same_bank(_qti(), _qti(text="Edited (fake)."))


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cs, "COURSE_DIR", tmp_path / "canvas-copy")
    return tmp_path


def test_a_bank_file_is_written_with_its_export_and_record(folder):
    index: dict = {}
    fp = cs._bank_file(index, 15, "Bank (fake)")
    assert fp == folder / "canvas-copy" / "question_banks" / "bank-fake.bank.xml"
    assert cs._write_bank(index, fp, {"id": 15, "title": "Bank (fake)"}, _export())
    assert fp.read_text() == _qti()
    assert qb.export_path(fp).read_bytes() == _export()
    rec = index["question_banks"][str(fp)]
    assert rec["canvas_bank_id"] == 15 and rec["hash"] == cs._file_hash(fp)
    assert cs._bank_file(index, 15, "Renamed (fake)") == fp      # kept by its bank
    other = cs._bank_file(index, 16, "Bank (fake)")              # same title, another bank
    assert other.name == "bank-fake-2.bank.xml"


def test_edits_since_the_refresh_are_kept_unless_asked(folder, capsys):
    index: dict = {}
    fp = cs._bank_file(index, 15, "Bank (fake)")
    cs._write_bank(index, fp, {"id": 15}, _export())
    fp.write_text(_qti(text="My fix (fake)."))
    assert not cs._write_bank(index, fp, {"id": 15}, _export())
    assert "Kept your edits" in capsys.readouterr().out
    assert "My fix" in fp.read_text() and cs._banks_changed(index) == [str(fp)]
    assert cs._write_bank(index, fp, {"id": 15}, _export(), take_canvas=True)
    assert fp.read_text() == _qti() and not cs._banks_changed(index)


def test_a_hand_written_bank_file_is_kept_unless_it_matches(folder, capsys):
    index: dict = {}
    fp = cs._bank_file(index, 15, "Bank (fake)")
    fp.parent.mkdir(parents=True)
    fp.write_text(_qti(text="Mine (fake)."))
    assert not cs._write_bank(index, fp, {"id": 15}, _export())
    assert "Kept the bank file you wrote" in capsys.readouterr().out
    fp.write_text(_qti(ident="other", ctx="otherCourse"))         # a copy from another course
    assert cs._write_bank(index, fp, {"id": 15}, _export())
    assert index["question_banks"][str(fp)]["canvas_bank_id"] == 15


def _canvas(monkeypatch, quizzes, groups, own, fail=False):
    def get(endpoint, params=None):
        if fail:
            monkeypatch.setattr(cs, "_LAST_GET_ERROR", "boom")
            return []
        if endpoint.endswith("/quizzes"):
            return quizzes
        if endpoint.endswith("/groups"):
            return {"quiz_groups": groups.get(int(endpoint.split("/")[-2]), [])}
        if endpoint == "/question_banks":
            return own
        raise AssertionError(endpoint)
    monkeypatch.setattr(cs, "_get", get)
    exported = []
    monkeypatch.setattr(qbu, "export_bank", lambda api, h, bid: exported.append(bid) or _export(
        _qti(title=f"Bank {bid} (fake)")))
    monkeypatch.setattr(cs, "_save_index", lambda i: None)
    return exported


def test_only_the_course_s_banks_its_quizzes_draw_from_are_fetched(folder, monkeypatch, capsys):
    index: dict = {}
    monkeypatch.setattr(cs, "_load_index", lambda: index)
    exported = _canvas(monkeypatch, [{"id": 1, "title": "Quiz A (fake)"}],
                       {1: [{"assessment_question_bank_id": 15},
                            {"assessment_question_bank_id": 99}, {"name": "own questions"}]},
                       [{"id": 15, "title": "Bank 15 (fake)"},
                        {"id": 16, "title": "Unused (fake)"}])
    assert cs.cmd_pull_banks() == 0
    out = capsys.readouterr().out
    assert exported == [15]                                       # not 16 (no quiz), not 99
    assert "Not this course's bank (id 99, drawn on by Quiz A (fake))" in out
    assert (folder / "canvas-copy/question_banks/bank-15-fake.bank.xml").exists()


def test_canvas_unreadable_refreshes_nothing(folder, monkeypatch, capsys):
    monkeypatch.setattr(cs, "_load_index", lambda: {})
    exported = _canvas(monkeypatch, [], {}, [], fail=True)
    assert cs.cmd_pull_banks() == 1 and not exported
    assert "no bank file was refreshed" in capsys.readouterr().out


def test_refreshing_one_bank_file_takes_canvas_s(folder, monkeypatch):
    index: dict = {}
    monkeypatch.setattr(cs, "_load_index", lambda: index)
    monkeypatch.setattr(cs, "_log_push", lambda *a, **k: None)
    _canvas(monkeypatch, [{"id": 1, "title": "Quiz A (fake)"}],
            {1: [{"assessment_question_bank_id": 15}]}, [{"id": 15, "title": "Bank 15 (fake)"}])
    cs.cmd_pull_banks()
    fp = next(iter(index["question_banks"]))
    Path(fp).write_text("edited (fake)")
    with pytest.raises(SystemExit) as done:
        cs.cmd_pull("bank-15-fake.bank.xml")
    assert done.value.code == 0 and "Bank 15 (fake)" in Path(fp).read_text()


def test_a_course_copy_drops_the_old_course_s_banks_and_marks():
    index = {"files": {"q.json": {"type": "Quiz", "canvas_id": 1, "questions_rebuild": True,
                                  "questions_left_unpublished": "x"}},
             "question_banks": {"b.bank.xml": {"canvas_bank_id": 15}}}
    out = _course_rebind.apply_rebind(index, {"matched": {"q.json": (1, 2, "title")}}, "30")
    assert "question_banks" not in out
    assert not {"questions_rebuild", "questions_left_unpublished"} & set(out["files"]["q.json"])


# --- ticket "bank b": an update sends an edited bank file -------------------------------

def test_the_read_back_compares_question_by_question():
    assert not qb.differing(_qti(), _qti(ident="g9", ctx="ctxB"))
    wrapped = _qti(text="&lt;p&gt;Pick the fake answer.&lt;/p&gt;")
    assert not qb.differing(wrapped, _qti())                     # a lone <p>, dropped on import
    assert qb.differing(_qti(text="Edited (fake)."), _qti()) == ["Q1 (fake)"]
    points = _qti().replace("</mattext>", "</mattext><fieldentry>1</fieldentry>")
    assert not qb.differing(points, points.replace(">1<", ">1.0<"))  # live: 1 came back 1.0
    assert qb.differing(points, points.replace(">1<", ">2<"))
    two = _qti().replace("</objectbank>", '<item ident="x" title="Q2 (fake)"></item></objectbank>')
    assert qb.differing(two, _qti()) == ["1 question(s) more than Canvas's"]


def test_the_package_is_the_export_with_the_file_under_new_keys():
    out = zipfile.ZipFile(io.BytesIO(qbu.package_with(_export(), _qti(text="Fixed (fake)."))))
    qti = [n for n in out.namelist() if n.endswith(".qti")]
    body = out.read(qti[0]).decode()
    assert "Fixed (fake)." in body and 'ident="g1"' not in body
    with pytest.raises(qbu.Stop):
        qbu.package_with(_export(), _qti() + _qti())


class _Bank:
    """One course's banks as the update reads them: the edited bank's export, quizzes
    drawing from it, and what an import makes."""

    def __init__(self, monkeypatch, tmp, canvas_text="Pick the fake answer.", fail=False):
        self.exports = {15: _export(_qti(text=canvas_text))}
        self.applied: list = []
        self.fail = fail
        monkeypatch.setattr(qbu, "_call", lambda m, url, h, **k: _Reply(
            {"id": 15, "title": "Bank (fake)", "context_id": 29, "context_type": "Course"}))
        monkeypatch.setattr(qbu, "export_bank", lambda api, h, bid: self.exports[bid])
        import question_bank_find as qbf
        monkeypatch.setattr(qbf, "read_quizzes", lambda b, h, c: ([
            {"id": 1, "title": "Quiz (fake)", "published": False,
             "groups": [{"assessment_question_bank_id": 15}]}], True))
        monkeypatch.setattr(qbf, "_get_all", lambda url, h, params=None, **k: [
            {"id": 15, "title": "Bank (fake)"}])

        def apply(p, api, base, cid, headers, build, check):
            self.applied.append(p)
            if self.fail == "unsure":
                p["unsure"] = "Canvas may still finish importing (fake)."
                return 1
            if self.fail == "hidden":
                p["to_save"] = [{"id": 2, "title": "Taken (fake)"}]
                p["left_unpublished"] = ({"id": 1}, "Quiz (fake) may be unpublished (fake).")
                return 1
            if self.fail:
                return 1
            p["to_save"] = [{"id": 2, "title": "Taken (fake)"}]
            data = build()
            self.exports[30] = data                               # Canvas imports it as-is
            assert not check({"id": 30})
            p["new_bank"] = {"id": 30, "title": "Bank (fake)"}
            return 0
        monkeypatch.setattr(qbu, "_apply", apply)
        monkeypatch.setattr(cs, "CANVAS_COURSE_ID", "29")


class _Reply:
    def __init__(self, body):
        self._b = body
        self.status_code = 200

    def json(self):
        return self._b


def _kept(folder, text="Pick the fake answer."):
    index: dict = {}
    fp = cs._bank_file(index, 15, "Bank (fake)")
    cs._write_bank(index, fp, {"id": 15, "title": "Bank (fake)"}, _export(_qti(text=text)))
    return index, str(fp)


def _run():
    return {"changed": [], "failed": [], "not_checked": [], "unsure": []}


def test_an_edited_bank_file_is_imported_and_the_file_becomes_canvas_s(folder, monkeypatch):
    canvas = _Bank(monkeypatch, folder)
    index, fp = _kept(folder)
    Path(fp).write_text(_qti(text="Fixed (fake)."))
    assert cs._send_bank(index, fp, [], set(), _run()) is True
    assert [q["id"] for q in canvas.applied[0]["quizzes"]] == [1]
    rec = index["question_banks"][fp]
    assert rec["canvas_bank_id"] == 30 and rec["hash"] == cs._file_hash(Path(fp))
    assert "Fixed (fake)." in Path(fp).read_text() and not cs._banks_changed(index)


def test_a_bank_changed_in_canvas_isn_t_replaced_unless_asked(folder, monkeypatch, capsys):
    canvas = _Bank(monkeypatch, folder, canvas_text="Changed in Canvas (fake).")
    index, fp = _kept(folder)
    Path(fp).write_text(_qti(text="Fixed (fake)."))
    run = _run()
    assert cs._send_bank(index, fp, [], set(), run) is False
    assert run["changed"] == [fp] and not canvas.applied
    assert "changed in Canvas since your last refresh" in capsys.readouterr().out
    used: set = set()
    assert cs._send_bank(index, fp, [fp], used, _run()) is True and used == {fp}


def test_a_file_canvas_already_has_sends_nothing(folder, monkeypatch, capsys):
    canvas = _Bank(monkeypatch, folder)
    index, fp = _kept(folder)
    Path(fp).write_text(_qti(text="&lt;p&gt;Pick the fake answer.&lt;/p&gt;"))
    assert cs._send_bank(index, fp, [], set(), _run()) is False  # nothing sent
    assert not canvas.applied and "Canvas already has this bank" in capsys.readouterr().out
    assert not cs._banks_changed(index)


def test_a_file_that_isn_t_a_bank_isn_t_sent(folder, monkeypatch, capsys):
    canvas = _Bank(monkeypatch, folder)
    index, fp = _kept(folder)
    Path(fp).write_text("<questestinterop><objectbank>")
    run = _run()
    assert cs._send_bank(index, fp, [], set(), run) is False
    assert run["invalid"] == [fp] and not canvas.applied


def test_a_stopped_run_is_failed_and_the_file_waits(folder, monkeypatch):
    _Bank(monkeypatch, folder, fail=True)
    index, fp = _kept(folder)
    Path(fp).write_text(_qti(text="Fixed (fake)."))
    run = _run()
    assert cs._send_bank(index, fp, [], set(), run) is False
    assert run["failed"] == [fp] and cs._banks_changed(index) == [fp]


def test_an_edited_bank_file_is_a_change_an_update_sends(folder):
    index, fp = _kept(folder)
    Path(fp).write_text(_qti(text="Fixed (fake)."))
    assert ("Question bank", fp) in cs.pending_changes(index)["special"]


def test_the_bank_tool_refuses_a_bank_the_course_folder_keeps(folder, capsys):
    index, fp = _kept(folder)
    Path(".canvas").mkdir(exist_ok=True)
    import json
    Path(".canvas/index.json").write_text(json.dumps(index))
    assert qbu.main(["--bank-id", "15", "--find", "a", "--replace-with", "b"]) == 2
    assert "keeps that bank in a file" in capsys.readouterr().err


def test_a_run_cut_off_while_importing_is_unsure_not_failed(folder, monkeypatch):
    """Review: "Unsure" from the run is reported as unsure, not as not done."""
    _Bank(monkeypatch, folder, fail="unsure")
    index, fp = _kept(folder)
    Path(fp).write_text(_qti(text="Fixed (fake)."))
    run = _run()
    assert cs._send_bank(index, fp, [], set(), run) is False
    assert run["unsure"] == [fp] and not run["failed"]


def test_canvas_unreadable_before_sending_is_not_checked(folder, monkeypatch):
    _Bank(monkeypatch, folder)
    monkeypatch.setattr(qbu, "export_bank", lambda *a: (_ for _ in ()).throw(
        qbu.requests.ConnectionError("down")))
    index, fp = _kept(folder)
    Path(fp).write_text(_qti(text="Fixed (fake)."))
    run = _run()
    assert cs._send_bank(index, fp, [], set(), run) is False
    assert run["not_checked"] == [fp] and not run["failed"]


def test_a_renamed_bank_isn_t_imported(folder, monkeypatch, capsys):
    """Review: a new name would import a bank no later update finds."""
    canvas = _Bank(monkeypatch, folder)
    index, fp = _kept(folder)
    Path(fp).write_text(_qti(text="Fixed (fake).", title="Renamed (fake)"))
    run = _run()
    assert cs._send_bank(index, fp, [], set(), run) is False
    assert run["invalid"] == [fp] and not canvas.applied
    assert "doesn't rename a bank" in capsys.readouterr().out


def test_taken_quizzes_and_a_hidden_quiz_reach_the_end_of_the_update(folder, monkeypatch):
    _Bank(monkeypatch, folder, fail="hidden")
    index, fp = _kept(folder)
    Path(fp).write_text(_qti(text="Fixed (fake)."))
    run = _run()
    cs._send_bank(index, fp, [], set(), run)
    assert run["needs_save"] == [f"Taken (fake) (bank file {fp})"]
    assert run["left_unpublished"] == ["Quiz (fake) may be unpublished (fake)."]
    assert index["question_banks"][fp][cs._HIDDEN_MARK]["quiz_id"] == 1


def test_old_banks_are_kept_listed_across_updates(folder, monkeypatch, capsys):
    canvas = _Bank(monkeypatch, folder)
    index, fp = _kept(folder)
    Path(fp).write_text(_qti(text="Fixed (fake)."))
    cs._send_bank(index, fp, [], set(), _run())
    assert index["question_banks"][fp]["old_bank_ids"] == [15]
    # a second fix: the bank is now 30, Canvas exports it, and the import makes 31
    canvas.exports[30] = _export(Path(fp).read_text())
    monkeypatch.setattr(qbu, "_call", lambda m, url, h, **k: _Reply(
        {"id": 30, "title": "Bank (fake)", "context_id": 29}))
    def apply(p, api, base, cid, headers, build, check):
        canvas.exports[31] = build()
        assert not check({"id": 31})
        p["new_bank"] = {"id": 31, "title": "Bank (fake)"}
        return 0
    monkeypatch.setattr(qbu, "_apply", apply)
    Path(fp).write_text(_qti(text="Fixed again (fake)."))
    assert cs._send_bank(index, fp, [], set(), _run()) is True
    assert index["question_banks"][fp]["old_bank_ids"] == [15, 30]
    assert "Old banks from earlier updates" in capsys.readouterr().out


def test_a_failed_read_back_after_moving_is_unsure(folder, monkeypatch, capsys):
    """Review: an earlier copy re-read after the quizzes moved mustn't crash the update."""
    _Bank(monkeypatch, folder)
    index, fp = _kept(folder)
    Path(fp).write_text(_qti(text="Fixed (fake)."))
    def apply(p, api, base, cid, headers, build, check):
        p["new_bank"] = {"id": 40, "title": "Bank (fake)"}      # an earlier copy, used
        return 0
    monkeypatch.setattr(qbu, "_apply", apply)
    real = qbu.export_bank
    monkeypatch.setattr(qbu, "export_bank", lambda api, h, bid: (
        _ for _ in ()).throw(qbu.requests.ConnectionError("down")) if bid == 40 else real(api, h, bid))
    run = _run()
    assert cs._send_bank(index, fp, [], set(), run) is False
    assert run["unsure"] == [fp] and cs._banks_changed(index) == [fp]
    assert "The next update finishes it" in capsys.readouterr().out

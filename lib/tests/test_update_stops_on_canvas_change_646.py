"""Tests — an update of Canvas leaves alone items changed in Canvas since the last
refresh (#646).

`canvas_sync --update` sent every item changed in the course folder without looking
at Canvas, so an edit made in Canvas since the last refresh was overwritten without
warning. Now each item is checked against the version recorded at the last refresh
(and after each send Canvas answered, by reading it back) before it is sent. An item
with no recorded version is sent unchecked, as before, and the run says so.
"""
import json
import sys
from pathlib import Path

import pytest
import requests

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import canvas_sync as cs  # noqa: E402

V1 = "<p>Week 3, as refreshed</p>"


def _run(monkeypatch, tmp_path, capsys, files, canvas, overwrite=None, sends=None,
         homepage=None, syllabus=None, push_ok=True):
    """Run an update over `files` (index entries). `canvas` maps a page_url or kind to
    what Canvas holds now (a string, None for unreadable, or an exception), or is a
    function (kind, meta) -> that."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cs, "_UNSURE", [])
    sends = [] if sends is None else sends
    saved = {}
    index = {"files": files}
    if homepage:
        index["homepage"] = homepage
    if syllabus:
        index["syllabus"] = syllabus

    def now(kind, meta):
        v = canvas(kind, meta) if callable(canvas) else canvas[meta.get("page_url") or kind]
        if isinstance(v, Exception):
            raise v
        return v

    monkeypatch.setattr(cs, "_canvas_text", now)
    monkeypatch.setattr(cs, "_check_env", lambda: None)
    monkeypatch.setattr(cs, "_load_index", lambda: index)
    monkeypatch.setattr(cs, "_save_index", lambda i: saved.update(json.loads(json.dumps(i))))
    monkeypatch.setattr(cs, "_log_push", lambda *a, **k: None)

    def push_page(path, meta):
        sends.append(str(path))
        if not callable(canvas):
            canvas[meta["page_url"]] = path.read_text(encoding="utf-8") + "\n"  # Canvas tidies
        return push_ok
    monkeypatch.setattr(cs, "_push_page", push_page)
    monkeypatch.setenv("CANVAS_SYNC_NO_PROMPT", "test")
    cs.cmd_push(None, overwrite=overwrite)
    return capsys.readouterr().out, saved, sends


def _page(tmp_path, name, local, **meta):
    f = tmp_path / name
    f.write_text(local, encoding="utf-8")
    return str(f), {"type": "Page", "page_url": name, "hash": "refreshed", **meta}


# --- the check ----------------------------------------------------------------

def test_an_item_canvas_didnt_change_is_sent_and_read_back(monkeypatch, tmp_path, capsys):
    fp, meta = _page(tmp_path, "w3", "<p>mine</p>", canvas_hash=cs._text_hash(V1))
    out, saved, sends = _run(monkeypatch, tmp_path, capsys, {fp: meta}, {"w3": V1})
    assert sends == [fp]
    # Read back: the version recorded is what Canvas holds now (tidied), not the file.
    assert saved["files"][fp]["canvas_hash"] == cs._text_hash("<p>mine</p>\n")
    assert "Updated 1/1" in out and "Not tried" not in out


def test_an_item_changed_in_canvas_is_not_sent(monkeypatch, tmp_path, capsys):
    fp, meta = _page(tmp_path, "w3", "<p>mine</p>", canvas_hash=cs._text_hash(V1))
    out, saved, sends = _run(monkeypatch, tmp_path, capsys, {fp: meta},
                             {"w3": "<p>fixed a typo in Canvas</p>"})
    assert sends == []
    assert "Not tried: this was changed in Canvas since your last refresh" in out
    assert f"--pull {fp}" in out and f"--overwrite {fp}" in out
    assert "Not tried because it was changed in Canvas since your last refresh: 1" in out
    assert saved["files"][fp]["hash"] == "refreshed"  # still marked as changed locally


def test_an_item_canvas_cant_be_read_for_is_not_sent(monkeypatch, tmp_path, capsys):
    fp, meta = _page(tmp_path, "w3", "<p>mine</p>", canvas_hash=cs._text_hash(V1))
    out, _, sends = _run(monkeypatch, tmp_path, capsys, {fp: meta}, {"w3": None})
    assert sends == []
    assert "couldn't read Canvas's copy" in out
    assert "Not tried because Canvas couldn't be checked: 1" in out


def test_an_item_canvas_says_doesnt_exist_gets_the_rebind_hint(monkeypatch, tmp_path, capsys):
    fp, meta = _page(tmp_path, "w3", "<p>mine</p>", canvas_hash=cs._text_hash(V1))
    monkeypatch.setattr(cs, "_REBIND_HINTED", False)

    def gone(kind, m):
        cs._LAST_GET_ERROR = '{"errors":[{"message":"The specified resource does not exist."}]}'
        return None
    out, _, sends = _run(monkeypatch, tmp_path, capsys, {fp: meta}, gone)
    assert sends == []
    assert "Canvas says this item doesn't exist in this course" in out
    assert "--rebind" in out  # #294: ids from another course
    assert "Safe to run again" not in out


def test_no_answer_during_the_check_counts_toward_the_stop_rule(monkeypatch, tmp_path, capsys):
    files = dict(_page(tmp_path, f"p{n}", "<p>mine</p>", canvas_hash="x") for n in range(5))
    tried = []

    def down(kind, meta):
        tried.append(meta["page_url"])
        raise requests.exceptions.ConnectionError("down")
    out, _, sends = _run(monkeypatch, tmp_path, capsys, files, down)
    assert sends == [] and len(tried) == 3
    assert "hasn't answered for 3 files in a row" in out


def test_a_refused_send_is_read_back_so_it_isnt_mistaken_for_a_canvas_edit(monkeypatch, tmp_path, capsys):
    fp, meta = _page(tmp_path, "w3", "<p>mine</p>", canvas_hash=cs._text_hash(V1))
    canvas = {"w3": V1}
    _, saved, _ = _run(monkeypatch, tmp_path, capsys, {fp: meta}, canvas, push_ok=False)
    # Part of it may have landed; whatever Canvas holds now is the new baseline.
    assert saved["files"][fp]["canvas_hash"] == cs._text_hash(canvas["w3"])


# --- --overwrite ---------------------------------------------------------------------

def test_overwrite_sends_the_named_item_without_checking(monkeypatch, tmp_path, capsys):
    fp, meta = _page(tmp_path, "w3", "<p>mine</p>", canvas_hash=cs._text_hash(V1))
    other, ometa = _page(tmp_path, "w4", "<p>mine too</p>", canvas_hash=cs._text_hash(V1))
    canvas = {"w3": "<p>changed in Canvas</p>", "w4": "<p>changed in Canvas</p>"}
    out, _, sends = _run(monkeypatch, tmp_path, capsys, {fp: meta, other: ometa}, canvas,
                         overwrite=[fp])
    assert sends == [fp]  # only the one named; the other is still protected
    assert "replacing Canvas's version, as asked" in out
    assert "Not tried because it was changed in Canvas since your last refresh: 1" in out


def test_an_overwrite_that_matches_nothing_is_reported(monkeypatch, tmp_path, capsys):
    fp, meta = _page(tmp_path, "w3", "<p>mine</p>", canvas_hash=cs._text_hash(V1))
    out, _, _ = _run(monkeypatch, tmp_path, capsys, {fp: meta}, {"w3": "<p>edited</p>"},
                     overwrite=["course/typo.html"])
    assert "--overwrite course/typo.html matched no item changed in the course folder" in out


# --- no recorded version: sent unchecked, as before, and said ----------------------

def test_an_item_with_no_recorded_version_is_sent_and_said(monkeypatch, tmp_path, capsys):
    fp, meta = _page(tmp_path, "w3", "<p>mine</p>")  # refreshed before this check existed
    out, saved, sends = _run(monkeypatch, tmp_path, capsys, {fp: meta},
                             {"w3": "<p>anything</p>"})
    assert sends == [fp]
    assert "Sent without checking for changes in Canvas: 1 file(s) had no recorded" in out
    assert saved["files"][fp]["canvas_hash"]  # checked from now on


# --- homepage and syllabus --------------------------------------------------------

class _Resp:
    status_code = 200
    text = "{}"


@pytest.mark.parametrize("which", ["homepage", "syllabus"])
def test_homepage_and_syllabus_changed_in_canvas_are_not_sent(monkeypatch, tmp_path, capsys, which):
    f = tmp_path / f"{which}.html"
    f.write_text("<p>mine</p>", encoding="utf-8")
    entry = {"filepath": str(f), "hash": "refreshed", "canvas_hash": cs._text_hash(V1)}
    sent = []
    monkeypatch.setattr(cs, "_http", lambda *a, **k: sent.append(a) or _Resp())
    out, _, _ = _run(monkeypatch, tmp_path, capsys, {}, {which: "<p>edited in Canvas</p>"},
                     **{which: entry})
    assert sent == []
    assert "changed in Canvas since your last refresh" in out
    assert "Nothing to update" not in out  # no contradiction in the summary


@pytest.mark.parametrize("which", ["homepage", "syllabus"])
def test_homepage_and_syllabus_unchanged_are_sent_and_read_back(monkeypatch, tmp_path, capsys, which):
    f = tmp_path / f"{which}.html"
    f.write_text("<p>mine</p>", encoding="utf-8")
    entry = {"filepath": str(f), "hash": "refreshed", "canvas_hash": cs._text_hash(V1)}
    sent = []
    state = {which: V1}

    def http(method, url, **k):
        sent.append(method)
        state[which] = "<p>mine</p>\n"
        return _Resp()
    monkeypatch.setattr(cs, "_http", http)
    out, saved, _ = _run(monkeypatch, tmp_path, capsys, {}, lambda kind, meta: state[kind],
                         **{which: entry})
    assert sent == ["PUT"]
    assert saved[which]["canvas_hash"] == cs._text_hash("<p>mine</p>\n")


def test_a_page_tracked_twice_shares_its_new_version(monkeypatch, tmp_path, capsys):
    fp, meta = _page(tmp_path, "w3", "<p>mine</p>", canvas_hash=cs._text_hash(V1))
    hp = tmp_path / "homepage.html"
    hp.write_text(V1, encoding="utf-8")
    home = {"filepath": str(hp), "page_url": "w3", "hash": cs._file_hash(hp),
            "canvas_hash": cs._text_hash(V1)}
    _, saved, _ = _run(monkeypatch, tmp_path, capsys, {fp: meta}, {"w3": V1}, homepage=home)
    # Sending the module copy changed the page; the home page copy must know it.
    assert saved["homepage"]["canvas_hash"] == cs._text_hash("<p>mine</p>\n")


# --- New Quiz settings and questions ----------------------------------------------

def _new_quiz(tmp_path, shell_text="{}"):
    shell = tmp_path / "q.json"
    shell.write_text(shell_text, encoding="utf-8")
    side = tmp_path / "q.newquiz.json"
    side.write_text('{"items": ["mine"]}', encoding="utf-8")
    return shell, {"type": "NewQuiz", "canvas_id": 7, "hash": cs._file_hash(shell),
                   "canvas_hash": cs._text_hash("A"), "settings_path": str(side),
                   "sidecar_hash": "refreshed", "sidecar_canvas_hash": cs._text_hash("S1")}


def test_new_quiz_questions_changed_in_canvas_are_not_sent(monkeypatch, tmp_path, capsys):
    shell, meta = _new_quiz(tmp_path)
    sent = []
    monkeypatch.setattr(cs, "_push_newquiz_dates", lambda *a: sent.append("dates") or True)
    monkeypatch.setattr(cs, "_push_newquiz_content", lambda *a: sent.append("content") or True)
    out, _, _ = _run(monkeypatch, tmp_path, capsys, {str(shell): meta},
                     lambda kind, m: {"NewQuiz": "A", "newquiz_sidecar": "S2"}[kind])
    assert sent == []
    assert "changed in Canvas since your last refresh" in out


def test_with_question_writes_off_canvas_question_edits_dont_block_dates(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("CANVAS_SYNC_ALLOW_NEWQUIZ_WRITE", "false")
    shell, meta = _new_quiz(tmp_path)
    shell.write_text('{"due_at": "2027-01-10"}', encoding="utf-8")  # a date edited locally
    sent = []
    monkeypatch.setattr(cs, "_push_newquiz_dates", lambda *a: sent.append("dates") or True)
    monkeypatch.setattr(cs, "_push_newquiz_content", lambda *a: True)
    _, saved, _ = _run(monkeypatch, tmp_path, capsys, {str(shell): meta},
                       lambda kind, m: {"NewQuiz": "A", "newquiz_sidecar": "S2"}[kind])
    assert sent == ["dates"]
    # Questions weren't sent, so their recorded version stays as it was.
    assert saved["files"][str(shell)]["sidecar_canvas_hash"] == cs._text_hash("S1")


# --- refreshing one item records Canvas's version ------------------------------------

def _pull_one(monkeypatch, tmp_path, index, target, canvas):
    monkeypatch.chdir(tmp_path)
    saved = {}
    monkeypatch.setattr(cs, "_load_index", lambda: index)
    monkeypatch.setattr(cs, "_save_index", lambda i: saved.update(json.loads(json.dumps(i))))
    monkeypatch.setattr(cs, "_log_push", lambda *a, **k: None)
    monkeypatch.setattr(cs, "_canvas_text", lambda kind, meta: canvas[kind])
    monkeypatch.setattr(cs, "_read_assign_to_cards", lambda c: None)  # #894, its own tests
    monkeypatch.setattr("builtins.input", lambda *a: "")
    cs.cmd_pull(target)
    return saved


def test_refreshing_one_page_records_canvas_version(monkeypatch, tmp_path):
    f = tmp_path / "w3.html"
    f.write_text("<p>mine</p>", encoding="utf-8")
    index = {"files": {str(f): {"type": "Page", "page_url": "w3", "hash": "old"}}}
    saved = _pull_one(monkeypatch, tmp_path, index, "w3.html", {"Page": V1})
    assert saved["files"][str(f)]["canvas_hash"] == cs._text_hash(V1)
    assert f.read_text(encoding="utf-8") == V1


@pytest.mark.parametrize("which", ["syllabus", "homepage"])
def test_the_syllabus_and_home_page_refresh_one_at_a_time(monkeypatch, tmp_path, which):
    f = tmp_path / f"{which}.html"
    f.write_text("<p>mine</p>", encoding="utf-8")
    index = {"files": {}, which: {"filepath": str(f), "hash": "old"}}
    saved = _pull_one(monkeypatch, tmp_path, index, f"{which}.html", {which: V1})
    assert f.read_text(encoding="utf-8") == V1
    assert saved[which]["canvas_hash"] == cs._text_hash(V1)
    assert "type" not in saved[which] and "_key" not in saved[which]


def test_a_classic_quiz_refreshes_one_at_a_time(monkeypatch, tmp_path):
    f = tmp_path / "quiz.json"
    f.write_text("{}", encoding="utf-8")
    index = {"files": {str(f): {"type": "Quiz", "canvas_id": 4, "hash": "old"}}}
    text = json.dumps({"canvas_id": 4, "title": "Quiz 1"}, indent=2)
    saved = _pull_one(monkeypatch, tmp_path, index, "quiz.json", {"Quiz": text})
    assert saved["files"][str(f)]["canvas_hash"] == cs._text_hash(text)


def test_the_check_and_the_refresh_build_the_same_text():
    data = {"canvas_id": 1, "name": "Lab", "description": "<p>x</p>", "due_at": None}
    # A refresh writes json.dumps(data, indent=2, default=str); the check rebuilds it the same way.
    assert cs._item_text("Assignment", data) == json.dumps(data, indent=2, default=str)
    assert cs._item_text("Page", "<p>x</p>") == "<p>x</p>"


def test_rebinding_clears_the_recorded_versions():
    from _course_rebind import apply_rebind
    index = {"course_id": "1",
             "files": {"a.html": {"canvas_id": 5, "type": "Page",
                                  "canvas_hash": "h", "sidecar_canvas_hash": "s"}},
             "homepage": {"filepath": "h.html", "canvas_hash": "h"},
             "syllabus": {"filepath": "s.html", "canvas_hash": "h"}}
    plan = {"matched": {"a.html": (5, 9, "title")}, "ambiguous": [], "unmatched": []}
    out = apply_rebind(index, plan, "2")
    # They describe the old course's items; the new course's are sent unchecked, and said.
    assert "canvas_hash" not in out["files"]["a.html"]
    assert "sidecar_canvas_hash" not in out["files"]["a.html"]
    assert "canvas_hash" not in out["homepage"] and "canvas_hash" not in out["syllabus"]


# --- the permission prompt says what an update does to items changed in Canvas -------

def test_the_prompt_says_items_changed_in_canvas_are_left_alone():
    import grade_guardian as gg
    r = gg.ask_reason("Bash", {"command": "uv run python lib/tools/canvas_sync.py --update"})
    assert "Items changed in Canvas since your last refresh are left alone." in r


def test_the_prompt_names_the_files_overwrite_replaces():
    import grade_guardian as gg
    r = gg.ask_reason("Bash", {"command": "uv run python lib/tools/canvas_sync.py --update "
                                          "--overwrite course/week-3/overview.html"})
    assert "replaces Canvas's version of overview.html" in r
    assert "left alone" not in r

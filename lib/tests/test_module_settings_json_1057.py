"""#1057: module_settings_sync --json. A change is done only when Canvas, read again
afterwards, has it; what is sent, the messages and the exit codes are the same."""
from __future__ import annotations

import json
import sys

import pytest
import requests
from test_module_settings_folder_956 import folder  # noqa: F401
from test_module_settings_sync_folder_957 import mss, tool  # noqa: F401

ITEM, PRE = "module-26/item-50", "module-27/prerequisites"


@pytest.fixture
def run(tool, monkeypatch, capsys):  # noqa: F811
    monkeypatch.setattr(mss, "_ENDS", {})
    monkeypatch.setattr(mss.subprocess, "run", _child(mss.subprocess.run))

    def go(*extra, direct=False):
        if direct:
            monkeypatch.setenv("CANVAS_COURSE_ID", "30")
        monkeypatch.setattr(sys, "argv", ["module_settings_sync.py", "--target", "29",
                                          "--module-prefix", "week-", *extra])
        capsys.readouterr()
        code: object = 0
        try:
            mss._run()
        except SystemExit as e:
            code = e.code
        except requests.RequestException:
            code = "crashed"
        out, err = capsys.readouterr()
        return code, (json.loads(out) if "--json" in extra else out), err
    return go


def _child(real):
    def start(cmd, cwd=None, check=False, stdout=None):
        assert (stdout is sys.stderr) == ("--json" in sys.argv)  # never inside the JSON
        ours, mss._out._run = mss._out._run, None  # the update is a process of its own
        try:
            return real(cmd, cwd=cwd, check=check)
        finally:
            mss._out._run = ours
    return start


def _ended(data):
    return {c["id"]: (c["result"], (c["reason"] or {}).get("code")) for c in data["changes"]}


def test_the_preview_lists_each_change(run, tool):  # noqa: F811
    code, data, err = run("--json")
    assert (code, data["kind"], data["course_id"]) == (0, "change_preview", "29") and tool.sent == []
    rows = {c["id"]: c for c in data["changes"]}
    assert set(rows) == {ITEM, PRE} and all(c["ready"] for c in rows.values())
    assert (rows[ITEM]["before"], rows[ITEM]["expected"]) == (None, "must_submit")
    assert rows[PRE]["expected"] == "Week 1 (fake)" and "READ-ONLY" in err


@pytest.mark.parametrize("direct", [False, True])
def test_done_is_what_canvas_has_afterwards(run, direct):
    code, data, _err = run("--apply", "--yes", "--json", direct=direct)
    assert (code, data["kind"]) == (0, "change_result")
    assert _ended(data) == {ITEM: ("done", None), PRE: ("done", None)}
    code, data, _err = run("--apply", "--yes", "--json", direct=direct)
    assert (code, data["kind"], data["changes"]) == (0, "change_result", [])


@pytest.mark.parametrize("status,reason", [(200, "not_kept"), (403, "canvas_refused"), (502, "not_kept")])
def test_a_change_canvas_doesnt_have_afterwards_isnt_done(run, monkeypatch, status, reason):
    put = mss._put_form
    monkeypatch.setattr(mss, "_put_form", lambda ep, d: (status, "") if ep.endswith("/items/50") else put(ep, d))
    code, data, _err = run("--apply", "--yes", "--json", direct=True)
    assert code == 1 and _ended(data) == {ITEM: ("not_done", reason), PRE: ("done", None)}


def test_a_dropped_connection_is_unsure_and_the_rest_not_tried(run, monkeypatch):
    def drop(ep, d):
        raise requests.exceptions.ConnectionError("fake")
    monkeypatch.setattr(mss, "_put_form", drop)
    code, data, _err = run("--apply", "--yes", "--json", direct=True)
    assert code == "crashed" and data["kind"] == "change_result"
    assert _ended(data) == {ITEM: ("unsure", "connection_dropped"), PRE: ("not_done", "not_tried")}


@pytest.mark.parametrize("direct", [False, True])
def test_when_canvas_cant_be_read_afterwards_nothing_is_called_done(run, monkeypatch, direct):
    monkeypatch.setattr(mss, "verify_plan", lambda *a: sys.exit(1))
    code, data, _err = run("--apply", "--yes", "--json", direct=direct)
    assert code == 1 and set(_ended(data).values()) == {("unsure", "not_confirmed")}


def test_an_item_gone_from_canvas_afterwards_is_unsure(run, tool, monkeypatch):  # noqa: F811
    put = mss._put_form

    def then_deleted(ep, d):
        got = put(ep, d)
        tool.mods[26]["items"] = [i for i in tool.mods[26]["items"] if i["id"] != 50]
        return got
    monkeypatch.setattr(mss, "_put_form", then_deleted)
    _code, data, _err = run("--apply", "--yes", "--json", direct=True)
    assert _ended(data)[ITEM] == ("unsure", "module_not_found")


def test_complete_one_that_only_canvas_can_change(run, tool):  # noqa: F811
    tool.mods[26]["requirement_type"] = "one"
    code, data, _err = run("--apply", "--yes", "--json", direct=True)
    assert code == 0 and _ended(data)["module-26/requirement-mode"] == ("not_done", "canvas_only")


def test_a_course_folder_behind_canvas_refuses(run, tool):  # noqa: F811
    tool.mods[26]["require_sequential_progress"] = True
    _code, data, _err = run("--json")
    assert data["kind"] == "change_preview" and not any(c["ready"] for c in data["changes"])
    code, data, _err = run("--apply", "--yes", "--json")
    assert (code, data["kind"], data["reason"]["code"]) == (2, "change_refused", "refresh_first")
    assert tool.sent == []


def test_no_one_said_yes(run, tool, monkeypatch):  # noqa: F811
    monkeypatch.setattr(mss, "typed_answer", lambda q: "")
    code, data, _err = run("--apply", "--json")
    assert (code, data["kind"]) == (0, "change_refused") and tool.sent == []


def test_a_course_the_check_refuses(run, monkeypatch):
    monkeypatch.setattr(mss.guard, "enforce", lambda **k: sys.exit(2))
    code, data, _err = run("--apply", "--yes", "--json")
    assert (code, data["reason"]["code"], data["changes"]) == (2, "course_refused", [])


def test_the_messages_are_the_same_on_stderr(run):
    _code, plain, _err = run()
    _code, _data, err = run("--json")
    assert err == plain


def test_a_renamed_item(run, monkeypatch):
    names = {"title": "Old (fake)"}
    module = {"id": 26, "name": "Week 1 (fake)", "position": 1,
              "_items": [{"id": 50, "type": "Assignment", "content_id": 7}]}

    def plan(*a):
        items = [dict(module["_items"][0], **names)]
        renames = [] if names["title"] == "New (fake)" else [{
            "module": module["name"], "module_id": 26, "item_id": 50, "content_id": 7,
            "from": names["title"], "to": "New (fake)"}]
        return {"renames": renames, "policy": "graded-work-only", "target": "29", "prefix": "week-",
                "rename_match": "x", "ms_mods": [dict(module, _items=items)], "bp_mods": [],
                "plan": [{"module": dict(module, _items=items), "prereq": (False, [], [], None),
                          "req_count": False, "req_manual": False, "items": [], "roster_found": True}]}
    monkeypatch.setattr(mss, "build_plan", plan)
    monkeypatch.setattr(mss, "_check_env", lambda *a: None)
    monkeypatch.setattr(mss, "_put_form", lambda ep, d: (names.update(title="New (fake)"), (200, ""))[1])
    _code, data, _err = run("--apply", "--yes", "--json", "--policy", "graded-work-only", direct=True)
    assert _ended(data) == {"module-26/item-50/title": ("done", None)}
    assert data["changes"][0]["before"] == "Old (fake)"

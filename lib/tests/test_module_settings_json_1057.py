"""#1057: module_settings_sync --json. A change is done only when Canvas, read again
afterwards, has it; what is sent, the messages and the exit codes are the same."""
from __future__ import annotations

import json
import sys
from pathlib import Path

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
    assert (code, data["kind"], data["reason"]["code"]) == (0, "change_refused", "not_confirmed_by_person")
    assert tool.sent == []


def test_a_course_folder_with_unsent_changes_refuses(run, tool):  # noqa: F811
    path = Path("canvas-copy/week-2-fake/_module.json")
    path.write_text(json.dumps({**json.loads(path.read_text()), "require_sequential_progress": True}))
    code, data, _err = run("--apply", "--yes", "--json")
    assert (code, data["reason"]["code"]) == (2, "unsent_changes") and tool.sent == []


def test_a_change_made_in_canvas_meanwhile_is_a_notice(run, tool, monkeypatch):  # noqa: F811
    put = mss._put_form

    def and_someone_edits(ep, d):
        tool.mods[26]["prerequisite_module_ids"] = [27]
        return put(ep, d)
    monkeypatch.setattr(mss, "_put_form", and_someone_edits)
    code, data, _err = run("--apply", "--yes", "--json", direct=True)
    assert code == 1 and [n["code"] for n in data["notices"]] == ["more_to_change"]


def test_a_course_the_check_refuses(run, monkeypatch):
    monkeypatch.setattr(mss.guard, "enforce", lambda **k: sys.exit(2))
    code, data, _err = run("--apply", "--yes", "--json")
    assert (code, data["reason"]["code"], data["changes"]) == (2, "course_refused", [])


def test_the_messages_are_the_same_on_stderr(run):
    _code, plain, _err = run()
    _code, _data, err = run("--json")
    assert err == plain


RENAME = "module-26/item-50/title"


@pytest.fixture
def rename(run, monkeypatch):
    """One item to rename in a course with no Blueprint match. `answers`: Canvas's to the
    assignment's change and to the module item's; `lands`: whether the new title is there."""
    def go(*answers, lands=True, read_after=True, extra_later=False):
        state = {"title": "Old (fake)", "sent": 0, "extra": False}
        module = {"id": 26, "name": "Week 1 (fake)", "position": 1}

        def plan(*a):
            items = [{"id": 50, "type": "Assignment", "content_id": 7, "title": state["title"]},
                     {"id": 49, "type": "Page", "title": "Read (fake)"}]
            here = dict(module, _items=items)
            renames = [] if state["title"] == "New (fake)" else [{
                "module": module["name"], "module_id": 26, "item_id": 50, "content_id": 7,
                "from": state["title"], "to": "New (fake)"}]
            more = [{"item_id": 49, "title": "Read (fake)", "type": "Page", "cur": "must_view",
                     "want": None, "action": "REMOVE requirement"}] if state["extra"] else []
            return {"renames": renames, "policy": "graded-work-only", "target": "29", "prefix": "week-",
                    "rename_match": "x", "ms_mods": [here], "bp_mods": [],
                    "plan": [{"module": here, "prereq": (False, [], [], None), "req_count": False,
                              "req_manual": False, "items": more, "roster_found": False}]}

        def put(ep, d):
            if ep.endswith("/items/49"):
                state["extra"] = False
                return 200, ""
            state["sent"] += 1
            if lands:
                state["title"] = "New (fake)"
            state["extra"] = state["extra"] or extra_later
            return answers[state["sent"] - 1], ""
        monkeypatch.setattr(mss, "build_plan", plan)
        monkeypatch.setattr(mss, "_check_env", lambda *a: None)
        monkeypatch.setattr(mss, "_put_form", put)
        if not read_after:
            monkeypatch.setattr(mss, "verify_plan", lambda *a: sys.exit(1))
        return run("--apply", "--yes", "--json", "--policy", "graded-work-only", direct=True)[1]
    return go


def test_a_renamed_item(rename):
    data = rename(200, 200)
    assert _ended(data) == {RENAME: ("done", None)} and data["changes"][0]["before"] == "Old (fake)"
    assert [n["code"] for n in data["notices"]] == ["no_blueprint_match"]


@pytest.mark.parametrize("answers,lands,read_after,ended", [
    ((200, 400), True, True, ("done", None)),            # the item's title follows the assignment's
    ((200, 400), True, False, ("unsure", "partly_landed")),
    ((502, 400), True, False, ("unsure", "partly_landed")),
    ((502, 502), False, True, ("not_done", "not_kept")),
    ((403, 403), False, False, ("not_done", "canvas_refused"))])
def test_a_rename_is_two_requests(rename, answers, lands, read_after, ended):
    assert _ended(rename(*answers, lands=lands, read_after=read_after)) == {RENAME: ended}


def test_a_change_found_after_a_rename_isnt_sent(rename):
    """#1078: the instructor said yes to the list they saw, and this wasn't in it."""
    data = rename(200, 200, extra_later=True)              # its fake Canvas would take it
    assert _ended(data) == {RENAME: ("done", None)}
    assert "more_to_change" in [n["code"] for n in data["notices"]]


def test_after_a_rename_only_what_was_shown_is_kept(capsys, monkeypatch):
    monkeypatch.setattr(mss, "_ENDS", {})

    def plan(prereq, *items):
        return {"renames": [], "ms_mods": [{"id": 25, "name": "A"}, {"id": 26, "name": "B"}, {"id": 24, "name": "C"}],
                "plan": [{"module": {"id": 26}, "prereq": prereq, "req_count": True,
                          "items": [{"item_id": i, "cur": None, "want": w} for i, w in items]}]}
    shown = mss._changes(plan((True, [], [25], "A"), (1, "must_view"), (2, "must_view"), (4, "must_view")))
    kept = mss._only_shown(plan((True, [], [24], "C"), (1, "must_view"), (2, "must_submit"), (3, None)), shown)
    p = kept["plan"][0]
    assert p["prereq"][0] is False and p["req_count"] and [a["item_id"] for a in p["items"]] == [1]
    assert "3 change(s) weren't in the list above" in capsys.readouterr().out
    assert set(mss._ENDS.values()) == {("not_done", "changed_meanwhile")}


@pytest.mark.parametrize("now,ended", [
    ({"prerequisite_module_ids": [25], "_items": [{"id": 4, "completion_requirement": {"type": "must_view"}}]},
     ("done", "already_in_canvas")),                                        # someone else made them
    ({"prerequisite_module_ids": [24], "_items": []}, ("not_done", "changed_meanwhile"))])
def test_a_shown_change_not_needed_any_more_is_done_only_if_canvas_has_it(monkeypatch, now, ended):
    monkeypatch.setattr(mss, "_ENDS", {})
    module = {"id": 26, "name": "B"}
    before = {"renames": [], "ms_mods": [{"id": 25, "name": "A"}, module], "plan": [{
        "module": module, "prereq": (True, [], [25], "A"), "req_count": False,
        "items": [{"item_id": 4, "cur": None, "want": "must_view"}]}]}
    mss._only_shown({"renames": [], "ms_mods": [{**module, **now}], "plan": []}, mss._changes(before))
    assert set(mss._ENDS.values()) == {ended} and len(mss._ENDS) == 2


def test_a_module_with_the_same_title_isnt_the_one_shown(monkeypatch):
    monkeypatch.setattr(mss, "_ENDS", {})

    def plan(prior):
        return {"renames": [], "ms_mods": [{"id": 25, "name": "Week 1"}, {"id": 30, "name": "Week 1"},
                                           {"id": 26, "name": "Week 2"}],
                "plan": [{"module": {"id": 26}, "prereq": (True, [], [prior], "Week 1"), "req_count": False,
                          "items": []}]}
    assert mss._only_shown(plan(30), mss._changes(plan(25)))["plan"][0]["prereq"][0] is False
    assert mss._only_shown(plan(25), mss._changes(plan(25)))["plan"][0]["prereq"][0] is True


def test_renames_say_to_refresh_afterwards(tool, monkeypatch):  # noqa: F811
    seen = []
    real = mss.build_plan
    monkeypatch.setattr(mss, "build_plan", lambda *a: dict(real(*a), renames=[{
        "module": "Week 1 (fake)", "module_id": 26, "item_id": 50, "content_id": 7,
        "from": "Old (fake)", "to": "New (fake)"}]))
    monkeypatch.setattr(mss._out, "notice", seen.append)
    monkeypatch.setattr(mss._out, "active", lambda: True)
    monkeypatch.setattr(sys, "argv", ["module_settings_sync.py", "--target", "29", "--module-prefix", "week-"])
    mss.main()
    assert seen == ["refresh_afterwards"]

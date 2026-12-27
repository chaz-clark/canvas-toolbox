"""Tests — updating Canvas from the course folder, and its status list, as JSON (#1057).

Runs the real command against a small fake Canvas. Each item ends as done, not done or
unsure by what reached Canvas, and the messages and what is sent don't change.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_plan_results_1053 import C, TOOLS, canvas, course, cs, res  # noqa: E402, F401

# The real command, without the pauses between tries
NO_WAITS = """import runpy, sys
tools = sys.argv.pop(1)
sys.path.insert(0, tools)
import _canvas_retry as cr
cr._WAITS = tuple(0 for _ in cr._WAITS)
sys.argv[0] = tools + "/canvas_sync.py"
runpy.run_path(sys.argv[0], run_name="__main__")
"""
P1, P2 = "canvas-copy/p1.html", "canvas-copy/p2.html"


def _run(root, canvas, *args):
    env = {k: v for k, v in os.environ.items()
           if "COURSE_ID" not in k and k not in ("CODEX_THREAD_ID", "CLAUDE_CODE_SESSION_ID", res.ENV)}
    env |= {"HOME": str(root.parent), "USERPROFILE": str(root.parent), "CANVAS_BASE_URL": canvas.url,
            "CANVAS_API_TOKEN": "fake-token", "CANVAS_COURSE_ID": "1234", "PYTHONUTF8": "1"}
    return subprocess.run([sys.executable, "-c", NO_WAITS, str(TOOLS), *args], cwd=root, env=env,
                          capture_output=True, text=True, timeout=60, encoding="utf-8", stdin=subprocess.DEVNULL)


def _json(root, canvas, *args):
    r = _run(root, canvas, *args, "--json")
    data = json.loads(r.stdout)
    rows = {Path(c["id"]).as_posix(): c for c in data["changes"]}
    return r, data, {k: (c.get("result"), (c["reason"] or {}).get("code")) for k, c in rows.items()}


@pytest.fixture
def root(course):  # noqa: F811
    return course[0]


def _index(root, edit=None):
    path = root / ".canvas" / "index.json"
    index = json.loads(path.read_text())
    if edit:
        edit(index)
        path.write_text(json.dumps(index))
    return index


def test_every_item_of_an_update_is_done(root, canvas):  # noqa: F811
    r, data, ended = _json(root, canvas, "--update")
    assert r.returncode == 0, r.stderr
    assert (data["kind"], data["tool"], data["course_id"]) == ("change_result", "canvas_sync.py", "1234")
    assert ended == {"syllabus.html": ("done", None), P1: ("done", None), P2: ("done", None)}
    assert {c["action"] for c in data["changes"]} == {"update syllabus", "update page"}


def test_a_refusal_a_change_in_canvas_and_a_lost_reply_are_told_apart(root, canvas):  # noqa: F811
    canvas.on[f"PUT {C}/pages/p1"] = (403, {"errors": "no"})
    canvas.pages["p2"]["body"] = "<p>edited there</p>"
    canvas.on[f"PUT {C}"] = "drop"
    r, _data, ended = _json(root, canvas, "--update")
    assert r.returncode == 1
    assert ended == {"syllabus.html": ("unsure", "connection_dropped"), P1: ("not_done", "canvas_refused"),
                     P2: ("not_done", "changed_in_canvas")}


def test_an_item_after_one_that_failed_isnt_blamed_for_it(root, canvas):  # noqa: F811
    canvas.on[f"PUT {C}/pages/p1"] = "drop"
    _r, _data, ended = _json(root, canvas, "--update")
    assert ended[P1] == ("unsure", "connection_dropped") and ended[P2] == ("done", None)


def test_items_not_reached_when_canvas_stops_answering_were_not_tried(root, canvas):  # noqa: F811
    def add(index):
        for n in (3, 4):
            (root / f"canvas-copy/p{n}.html").write_text("<p>new</p>")
            index["files"][f"canvas-copy/p{n}.html"] = {**index["files"][P1], "page_url": f"p{n}", "canvas_id": n}
    _index(root, add)
    canvas.pages.update({f"p{n}": {**canvas.pages["p1"], "url": f"p{n}"} for n in (3, 4)})
    for n in (1, 2, 3):
        canvas.on[f"GET {C}/pages/p{n}"] = "drop"
    _r, _data, ended = _json(root, canvas, "--update")
    assert ended[P1] == ("not_done", "canvas_unreachable")
    assert ended["canvas-copy/p4.html"] == ("not_done", "not_tried")


def test_an_item_with_no_recorded_version_is_sent_with_a_warning(root, canvas):  # noqa: F811
    _index(root, lambda i: i["files"][P1].pop("canvas_hash"))
    _r, data, ended = _json(root, canvas, "--update", P1)
    assert ended == {P1: ("done", None)}
    assert [w["code"] for w in data["changes"][0]["warnings"]] == ["not_compared"]


def test_the_status_list_says_what_would_be_sent_and_reads_nothing(root, canvas):  # noqa: F811
    _index(root, lambda i: i["files"].update({
        "canvas-copy/gone.html": {"type": "Page", "canvas_id": 9, "hash": "x"}}))
    canvas.on[f"PUT {C}/pages/p1"] = (500, {})
    r, data, _ended = _json(root, canvas, "--status")
    assert r.returncode == 0 and data["kind"] == "change_preview" and not canvas.sent
    ready = {Path(c["id"]).as_posix(): (c["ready"], (c["reason"] or {}).get("code")) for c in data["changes"]}
    assert ready == {"syllabus.html": (True, None), P1: (True, None), P2: (True, None),
                     "canvas-copy/gone.html": (False, "file_missing")}
    assert [n["code"] for n in data["notices"]] == ["canvas_not_read"]


def test_a_name_that_matches_nothing_is_refused(root, canvas):  # noqa: F811
    r, data, _ended = _json(root, canvas, "--update", "nothing-like-it")
    assert r.returncode == 2 and not canvas.sent
    assert (data["kind"], data["reason"]["code"]) == ("change_refused", "target_unclear")


def test_the_messages_and_exit_codes_are_the_same_with_json(course, canvas, tmp_path):  # noqa: F811
    import shutil
    root = course[0]
    canvas.on[f"PUT {C}/pages/p1"] = (403, {"errors": "no"})
    shutil.copytree(root, tmp_path / "again" / "course")
    before = {k: dict(v) for k, v in canvas.pages.items()}
    for args in (("--status",), ("--update",)):
        plain = _run(root, canvas, *args)
        sent, canvas.sent[:] = list(canvas.sent), []
        canvas.pages, canvas.syllabus = {k: dict(v) for k, v in before.items()}, "<p>old</p>"
        asked = _run(tmp_path / "again" / "course", canvas, *args, "--json")
        assert (plain.returncode, sent) == (asked.returncode, canvas.sent)
        canvas.sent.clear()
        assert sorted((plain.stdout + plain.stderr).splitlines()) == sorted(asked.stderr.splitlines())


def test_json_goes_with_status_or_update_only(root, canvas):  # noqa: F811
    r = _run(root, canvas, "--pull", "--json")
    assert r.returncode == 2 and not r.stdout


def test_an_edited_new_quiz_content_file_is_in_the_status_list(tmp_path):
    """An update sends it, so the status list has to show it."""
    import _sync_state as ss
    main, side = tmp_path / "q.json", tmp_path / "q.newquiz.json"
    main.write_text("{}")
    side.write_text("{}")
    meta = {"type": "NewQuiz", "hash": ss._file_hash(main), "settings_path": str(side),
            "sidecar_hash": ss._file_hash(side)}
    index = {"files": {str(main): meta}}
    assert ss.pending_changes(index)["changed"] == []
    side.write_text('{"items": []}')
    assert [f for f, _ in ss.pending_changes(index)["changed"]] == [str(main)]


def test_every_reason_the_tool_gives_has_words():
    import re

    import _json_report as jr
    source = (TOOLS / "canvas_sync.py").read_text(encoding="utf-8")
    used = set(re.findall(r'_out\.(?:refuse|refusing|notice)\("(\w+)"', source))
    used |= set(re.findall(r'_out\.(?:warn|ended|change)\([^\n]*?"([a-z]+_\w+)"\)', source))
    assert len(used) > 9 and used <= {*jr._result.REASONS, *cs._REASONS}

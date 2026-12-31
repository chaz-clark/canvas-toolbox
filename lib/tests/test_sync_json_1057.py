"""Tests — updating Canvas from the course folder, and its status list, as JSON (#1057).

Runs the real command against a small fake Canvas. Each item ends as done, not done or
unsure by what reached Canvas, and the messages and what is sent don't change.
"""
import json
import os
import re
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


# --- what the reviews of #1075 found ------------------------------------------------

def test_a_file_that_cant_be_read_isnt_blamed_on_the_item_before(root, canvas):  # noqa: F811
    (root / "canvas-copy" / "homepage.html").write_text("<p>H</p>")
    _index(root, lambda i: i.update(homepage={"filepath": "canvas-copy/homepage.html", "page_url": "p1",
                                              "hash": "old", "canvas_hash": cs._text_hash("<p>old</p>")}))
    (root / "canvas-copy" / "_course.json").write_text("{bad,")
    canvas.on[f"GET {C}/front_page"] = canvas.pages["p1"]
    r, data, ended = _json(root, canvas, "--update")
    assert r.returncode == 1 and ended == {"canvas-copy/homepage.html": ("done", None)}
    assert "stopped_early" in [n["code"] for n in data["notices"]]
    assert _json(root, canvas, "--status")[1]["kind"] == "change_refused"  # not a finished list


def test_an_item_whose_file_cant_be_read_is_not_done(root, canvas):  # noqa: F811
    (root / "canvas-copy" / "a.json").write_text("{bad,")
    _index(root, lambda i: i["files"].update({"canvas-copy/a.json": {
        "type": "Assignment", "canvas_id": 70, "hash": "x"}}))
    _r, _data, ended = _json(root, canvas, "--update", "canvas-copy/a.json")
    assert ended == {"canvas-copy/a.json": ("not_done", "stopped_before_sending")} and not canvas.sent


def test_a_course_change_no_update_sends_isnt_ready(root, canvas):  # noqa: F811
    (root / "canvas-copy" / "_course.json").write_text('{"name": "x"}')
    _index(root, lambda i: i.update(course_hash="recorded-with-dates", course={"start_at": None}))
    _r, data, _ended = _json(root, canvas, "--status")
    one = next(c for c in data["changes"] if c["id"].endswith("_course.json"))
    assert (one["ready"], one["reason"]["code"]) == (False, "nothing_to_send")


@pytest.fixture
def quiz(root, canvas):  # noqa: F811
    """A published quiz with two questions and its questions file; `edit` changes the file."""
    import _quiz_questions as qq
    path = "canvas-copy/quiz-a.questions.json"

    def make(edit=None, owed=False, can_unpublish=False):
        questions = [{"id": i, "quiz_group_id": None, "question_name": n, "question_type": "essay_question",
                      "question_text": "t", "points_possible": 1.0, "answers": [], "position": i}
                     for i, n in ((1, "A"), (2, "B"))]
        canvas.quiz["can_unpublish"] = can_unpublish
        before = canvas.answer

        def answer(method, url, body):
            one = re.fullmatch(rf"{C}/quizzes/7/questions(?:/(\d+))?", url)
            if one and method == "GET":
                return questions
            if one:
                canvas.sent.append(f"{method} {url}")
                q = next(q for q in questions if q["id"] == int(one[1]))
                q["question_text"] = json.loads(body)["question"]["question_text"]
                return q
            if url == f"{C}/quizzes/7/groups":
                return {"quiz_groups": []}
            if url == f"{C}/quizzes/7" and method == "PUT":
                canvas.sent.append(f"{method} {url}")
                canvas.quiz["published"] = b"true" in body
                return canvas.quiz
            return before(method, url, body)
        canvas.answer = answer
        data = qq.file_data(7, json.loads(json.dumps(questions)), [])
        local = json.loads(json.dumps(data))
        if edit:
            edit(local)
        (root / path).write_text(json.dumps(local, indent=2, default=str))
        (root / "canvas-copy/quiz-a.json").write_text("{}")
        meta = {"type": "Quiz", "canvas_id": 7, "title": "Quiz A", "questions_path": path,
                "hash": cs._file_hash(root / "canvas-copy/quiz-a.json"),
                "questions_hash": cs._file_hash(root / path) if owed else "old",
                "questions_canvas_hash": cs._text_hash(json.dumps(data, indent=2, default=str)),
                "questions_format": qq.FORMAT, **({cs._REBUILD_MARK: True} if owed else {})}
        _index(root, lambda i: (i.update(files={"canvas-copy/quiz-a.json": meta}), i.pop("syllabus")))
        return path
    return make


def _edit(local):
    local["questions"][0]["question_text"] = "edited"


def _edit_and_reorder(local):
    _edit(local)
    local["questions"].reverse()


@pytest.mark.parametrize("edit,ended_as,warnings", [
    (_edit, ("done", "needs_save"), []), (_edit_and_reorder, ("not_done", "partly_sent"), ["needs_save"])])
def test_questions_of_a_quiz_students_took_say_it_needs_a_save(root, canvas, quiz, edit, ended_as, warnings):  # noqa: F811
    path = quiz(edit)
    _r, data, ended = _json(root, canvas, "--update")
    assert ended == {path: ended_as} and len(canvas.sent) == 1
    assert [w["code"] for w in data["changes"][0]["warnings"]] == warnings


def test_a_quiz_students_dont_have_yet_is_in_the_status_list(root, canvas, quiz):  # noqa: F811
    path = quiz(owed=True, can_unpublish=True)
    assert [c["id"] for c in _json(root, canvas, "--status")[1]["changes"]] == [path]
    assert _json(root, canvas, "--update")[2] == {path: ("done", None)}


@pytest.mark.parametrize("case,ended_as", [
    ("changed", ("not_done", "changed_in_canvas")), ("renamed", ("not_done", "invalid_value")),
    ("dropped", ("not_done", "canvas_unreachable")), ("same", ("done", "already_in_canvas"))])
def test_comparing_a_question_bank_isnt_a_change(root, canvas, case, ended_as):  # noqa: F811
    """Canvas exports the bank to compare it: a POST that changes nothing."""
    import http.server
    import threading

    from test_question_banks_1002 import _export, _qti
    raw = _export(_qti(text="someone's edit") if case == "changed" else _qti())
    answers = {"/api/v1/question_banks/15": {"id": 15, "title": "Bank (fake)", "context_id": 1234},
               f"{C}/content_exports": {"id": 3},
               C: {"id": 1234, "name": "Fake", "total_students": 0, "workflow_state": "unpublished"}}

    class Handler(http.server.BaseHTTPRequestHandler):
        def _go(self):
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            path = self.path.split("?")[0]
            if case == "dropped" and path.endswith("/content_exports"):
                self.close_connection = True
                return
            body = raw if path == "/f.zip" else json.dumps(answers.get(path, [])).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        do_GET = do_POST = do_PUT = do_DELETE = _go

        def log_message(self, *a):
            pass
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
    canvas.url = f"http://127.0.0.1:{server.server_port}"
    answers[f"{C}/content_exports/3"] = {"workflow_state": "exported",
                                         "attachment": {"url": f"{canvas.url}/f.zip"}}
    path = "canvas-copy/question_banks/b.bank.xml"
    (root / path).parent.mkdir()
    (root / path).write_text(_qti(ident="zz") if case == "same" else
                             _qti(text="mine", title="Other" if case == "renamed" else "Bank (fake)"))
    _index(root, lambda i: (i.pop("syllabus"), i.update(files={}, question_banks={
        path: {"canvas_bank_id": 15, "hash": "old", "canvas_hash": cs._text_hash(_qti())}})))
    assert _json(root, canvas, "--update")[2] == {path: ended_as}
    server.shutdown()


@pytest.mark.parametrize("other", [("--pull",), ("--apply",), ("--destination", "x"), ("--status",)])
def test_json_with_another_action_too_is_an_option_error(root, canvas, other):  # noqa: F811
    r = _run(root, canvas, "--update", "--json", *other)
    assert r.returncode == 2 and not r.stdout and not canvas.sent


def test_the_reminder_asks_again_when_a_new_quizs_content_changes_again(tmp_path, monkeypatch):
    import update_reminder as ur
    main, side = tmp_path / "q.json", tmp_path / "q.newquiz.json"
    main.write_text("{}")
    side.write_text("1")
    meta = {"type": "NewQuiz", "title": "Q", "settings_path": str(side)}
    monkeypatch.setattr(ur, "INDEX_PATH", main)
    monkeypatch.setattr(ur, "pending_changes", lambda: {"special": [], "changed": [(str(main), meta)]})
    first = ur.waiting()
    side.write_text("2")
    assert ur.waiting() != first

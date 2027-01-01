"""#1053: each change in a plan ends as done, not done or unsure. Real writer programs,
against a stand-in for Canvas on this computer. Fake data only."""
import hashlib
import http.server
import json
import os
import re
import subprocess
import sys
import threading
from pathlib import Path

import pytest
import yaml

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
import _canvas_retry as cr  # noqa: E402
import _change_result as res  # noqa: E402
import canvas_sync as cs  # noqa: E402

C = "/api/v1/courses/1234"


class Canvas:
    """One course: two pages and a published quiz. `on` overrides an answer by "METHOD path"."""

    def __init__(self):
        self.sent, self.on = [], {}
        self.pages = {f"p{n}": {"page_id": n, "url": f"p{n}", "title": f"P{n}", "body": "<p>old</p>",
                                "published": True} for n in (1, 2)}
        self.quiz = {"id": 7, "title": "Quiz A", "assignment_id": 70, "published": True,
                     "only_visible_to_overrides": False}
        self.overrides, self.syllabus = [], "<p>old</p>"

    def answer(self, method, path, body):
        if method != "GET":
            self.sent.append(f"{method} {path}")
        if f"{method} {path}" in self.on:
            return self.on[f"{method} {path}"]
        page = re.fullmatch(rf"{C}/pages/(\w+)", path)
        if page:
            if method == "PUT":
                self.pages[page[1]].update(json.loads(body)["wiki_page"])
            return self.pages[page[1]]
        if path == C and method == "PUT":
            self.syllabus = json.loads(body)["course"].get("syllabus_body", self.syllabus)
        if path == f"{C}/quizzes/7":
            if method == "PUT":
                self.quiz["only_visible_to_overrides"] = True
            return self.quiz
        if path == f"{C}/assignments/overrides":
            self.overrides.append({"id": 1, "course_section_id": 456})
            return {}
        return {C: {"id": 1234, "name": "Fake", "total_students": 0, "syllabus_body": self.syllabus, "workflow_state": "unpublished"},
                f"{C}/quizzes": [self.quiz],
                f"{C}/assignments/70": {"id": 70, "overrides": self.overrides}}.get(path, [])


@pytest.fixture
def canvas():
    state = Canvas()

    class Handler(http.server.BaseHTTPRequestHandler):
        def _go(self):
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            got = state.answer(self.command, self.path.split("?")[0], body)
            if isinstance(got, list) and got and got[0] == "then":  # one answer after another
                got = got.pop(1) if len(got) > 2 else got[1]
            if got == "drop":  # Canvas has the request; the answer never comes
                self.close_connection = True
                return
            code, data = got if isinstance(got, tuple) else (200, got)
            raw = json.dumps(data).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        do_GET = do_POST = do_PUT = do_DELETE = _go

        def log_message(self, *a):
            pass
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
    state.url = f"http://127.0.0.1:{server.server_port}"
    yield state
    server.shutdown()


def _op(ident, tool, args, sha="", **more):
    return {"id": ident, "summary": f"Change {ident}", "tool": tool, "args": args, "depends_on": [],
            "source_sha256": sha, "before": "Old.", "expected": "New.", "validate": "Look.",
            "verify": "Read it back.", **more}


@pytest.fixture
def course(tmp_path, canvas):
    root = tmp_path / "course"
    (root / ".canvas").mkdir(parents=True)
    (root / ".env").write_text("CANVAS_COURSE_ID=1234\n")
    files, ops = {}, []
    for n in (1, 2):
        path = root / "canvas-copy" / f"p{n}.html"
        path.parent.mkdir(exist_ok=True)
        path.write_text(f"<p>new {n}</p>")
        name = f"canvas-copy/p{n}.html"
        files[name] = {"type": "Page", "page_url": f"p{n}", "canvas_id": n, "title": f"P{n}", "hash": "refreshed",
                       "canvas_hash": cs._text_hash("<p>old</p>"), "published": True}
        ops.append(_op(f"page-{n}", "canvas_sync.py", ["--update", name],
                       hashlib.sha256(path.read_bytes()).hexdigest()))
    (root / "syllabus.html").write_text("<p>new</p>")
    syllabus = {"filepath": "syllabus.html", "hash": "refreshed", "canvas_hash": cs._text_hash("<p>old</p>")}
    (root / ".canvas" / "index.json").write_text(
        json.dumps({"files": files, "modules": [], "syllabus": syllabus}))
    quiz = _op("quiz", "quiz_assign_to.py", ["--title", "Quiz A", "--section-id", "456", "--apply"])
    words = _op("syllabus", "canvas_sync.py", ["--update", "syllabus.html"],
                hashlib.sha256(b"<p>new</p>").hexdigest())
    return root, {"page-1": ops[0], "page-2": ops[1], "quiz": quiz, "syllabus": words}


def _plan(root, ops, **more):
    path = root / "plan.yaml"
    path.write_text(yaml.safe_dump({"version": 1, "title": "Week 1", "course_id": "1234", "door": "two-way",
                                    "blast_radius": "One course.", "operations": ops, **more}))
    return path


def _run(root, canvas, *args, words=False):
    env = {k: v for k, v in os.environ.items()
           if "COURSE_ID" not in k and k not in ("CODEX_THREAD_ID", "CLAUDE_CODE_SESSION_ID", res.ENV)}
    env |= {"HOME": str(root.parent), "USERPROFILE": str(root.parent), "CANVAS_BASE_URL": canvas.url,
            "CANVAS_API_TOKEN": "fake-token", "CANVAS_COURSE_ID": "1234", "PYTHONUTF8": "1"}
    r = subprocess.run([sys.executable, str(TOOLS / "canvas_change_plan.py"), "plan.yaml", *([] if words else ["--json"]), *args],
                       cwd=root, env=env, capture_output=True, text=True, timeout=60, encoding="utf-8")
    return r, r.stdout if words else json.loads(r.stdout)


def _apply(root, canvas, ops, look=True):
    sha = hashlib.sha256(_plan(root, ops).read_bytes()).hexdigest()
    if look:  # the instructor's review
        _run(root, canvas)
    r, got = _run(root, canvas, "--apply", "--sha256", sha)
    assert got["kind"] == "plan_result", r.stderr
    return r, got, {c["id"]: (c["result"], (c["reason"] or {}).get("code")) for c in got["changes"]}


def test_every_change_lands_and_is_done(course, canvas):
    root, ops = course
    r, got, ended = _apply(root, canvas, list(ops.values()))
    assert ended == dict.fromkeys(ops, ("done", None)), r.stderr
    assert r.returncode == 0
    assert canvas.pages["p1"]["body"] == "<p>new 1</p>"
    log = json.loads((root / got["log"]).read_text())
    assert [o["result"] for o in log["operations"]] == ["done"] * 4
    assert [o["status"] for o in log["operations"]] == ["completed"] * 4  # the older field stays


def test_a_dropped_connection_is_unsure_and_nothing_after_it_runs(course, canvas):
    root, ops = course
    canvas.on[f"POST {C}/assignments/overrides"] = "drop"
    r, _, ended = _apply(root, canvas, [ops["page-1"], ops["quiz"], ops["page-2"]])
    assert ended == {"page-1": ("done", None), "quiz": ("unsure", "connection_dropped"),
                     "page-2": ("not_done", "not_tried")}, r.stderr
    assert r.returncode != 0
    assert canvas.sent.count(f"POST {C}/assignments/overrides") == 1  # never sent again
    assert canvas.pages["p2"]["body"] == "<p>old</p>"


def test_a_read_back_that_doesnt_match_is_unsure(course, canvas):
    root, ops = course
    canvas.on[f"POST {C}/assignments/overrides"] = {}  # accepted, but nothing was added
    assert _apply(root, canvas, [ops["quiz"]])[2] == {"quiz": ("unsure", "not_confirmed")}


def test_a_refusal_is_not_done(course, canvas):
    root, ops = course
    canvas.on[f"PUT {C}/quizzes/7"] = (403, {"errors": "no"})
    assert _apply(root, canvas, [ops["quiz"]])[2] == {"quiz": ("not_done", "canvas_refused")}
    canvas.on[f"PUT {C}/pages/p1"] = (403, {"errors": "no"})
    assert _apply(root, canvas, [ops["page-1"]])[2] == {"page-1": ("not_done", "canvas_refused")}


def test_an_item_changed_in_canvas_is_not_done_and_not_sent(course, canvas):
    root, ops = course
    canvas.pages["p1"]["body"] = "<p>fixed in Canvas</p>"
    _plan(root, [ops["page-1"]])
    _run(root, canvas)
    canvas.pages["p1"]["body"] = "<p>old</p>"
    answer, reads = canvas.answer, []

    def changing(method, path, body):  # someone edits it just before it would be sent
        if method == "GET" and path == f"{C}/pages/p1":
            reads.append(path)
            if len(reads) > 1:
                canvas.pages["p1"]["body"] = "<p>fixed in Canvas</p>"
        return answer(method, path, body)
    _run(root, canvas)
    canvas.answer = changing
    assert _apply(root, canvas, [ops["page-1"]], look=False)[2] == {"page-1": ("not_done", "changed_in_canvas")}
    assert canvas.sent == []


def test_stopping_before_anything_is_sent_is_not_done(course, canvas):
    root, ops = course
    canvas.quiz["title"] = "Another quiz"
    ops["quiz"]["depends_on"] = ["page-1"]  # an earlier change might have made it
    assert _apply(root, canvas, [ops["page-1"], ops["quiz"]])[2]["quiz"] == ("not_done", "stopped_before_sending")


def test_running_a_finished_plan_again_sends_nothing(course, canvas):
    root, ops = course
    _apply(root, canvas, [ops["page-1"]])
    canvas.sent.clear()
    assert _apply(root, canvas, [ops["page-1"]])[2] == {"page-1": ("done", "already_in_canvas")}
    assert canvas.sent == []


def test_a_finished_plan_run_again_reads_canvas_before_saying_its_there(course, canvas):
    root, ops = course
    both = [ops["syllabus"], ops["page-1"]]
    _apply(root, canvas, both)
    canvas.sent.clear()
    assert _apply(root, canvas, both)[2] == dict.fromkeys(("syllabus", "page-1"), ("done", "already_in_canvas"))
    sha = hashlib.sha256((root / "plan.yaml").read_bytes()).hexdigest()
    canvas.pages["p1"]["body"] = "<p>someone's fix</p>"
    assert _run(root, canvas, "--apply", "--sha256", sha)[1]["reason"]["code"] == "changed_in_canvas"
    canvas.on[f"GET {C}/pages/p1"] = (500, {})
    assert _run(root, canvas, "--apply", "--sha256", sha)[1]["reason"]["code"] == "canvas_unreachable"
    assert canvas.sent == []


def test_a_change_that_partly_landed_is_unsure(course, canvas):
    """The quiz was limited to its Assign to; then adding the section was refused."""
    root, ops = course
    canvas.on[f"POST {C}/assignments/overrides"] = (403, {"errors": "no"})
    assert _apply(root, canvas, [ops["quiz"]])[2] == {"quiz": ("unsure", "partly_landed")}


def test_a_refusal_after_an_unanswered_try_is_read_back(course, canvas):
    root, ops = course
    canvas.on[f"PUT {C}/pages/p1"] = ["then", "drop", (403, {"errors": "no"})]
    assert _apply(root, canvas, [ops["page-1"]])[2] == {"page-1": ("not_done", "not_in_canvas")}


def test_a_note_for_the_log_is_allowed_in_a_plan_and_shown(course, canvas):
    root, ops = course
    ops["page-1"]["args"] += ["--summary", "Clearer directions"]
    _plan(root, [ops["page-1"]])
    assert "Clearer directions" in _run(root, canvas)[1]["changes"][0]["action"]
    assert _apply(root, canvas, [ops["page-1"]])[2] == {"page-1": ("done", None)}


# --- the preview and refusals as JSON ---------------------------------------------------

def test_the_preview_is_json_and_changes_nothing(course, canvas):
    root, ops = course
    _plan(root, list(ops.values()))
    r, got = _run(root, canvas)
    assert r.returncode == 0 and got["kind"] == "plan_preview" and canvas.sent == []
    assert got["plan_sha256"] == hashlib.sha256((root / "plan.yaml").read_bytes()).hexdigest()
    assert [c["id"] for c in got["changes"]] == list(ops)
    assert "canvas-copy/p1.html" in got["changes"][0]["action"]


@pytest.mark.parametrize("spoil, code", [
    (lambda root, ops: (root / "canvas-copy/p1.html").write_text("later"), "file_changed"),
    (lambda root, ops: ops[0].update(args=["--pull"]), "unsupported_change"),
    (lambda root, ops: ops[0].pop("before"), "plan_invalid"),
])
def test_a_refusal_has_a_code_and_plain_words(course, canvas, spoil, code):
    root, ops = course
    chosen = [ops["page-1"]]
    spoil(root, chosen)
    _plan(root, chosen)
    r, got = _run(root, canvas)
    assert r.returncode == 2 and got["kind"] == "plan_refused"
    assert got["reason"]["code"] == code and got["reason"]["message"]


def test_a_plan_changed_after_the_yes_and_another_course_are_refused(course, canvas):
    root, ops = course
    _plan(root, [ops["quiz"]])
    assert _run(root, canvas, "--apply", "--sha256", "0" * 64)[1]["reason"]["code"] == "plan_changed"
    _plan(root, [ops["quiz"]], course_id="999")
    assert _run(root, canvas)[1]["reason"]["code"] == "wrong_course"
    (root / "plan.yaml").write_text("a: [")
    assert _run(root, canvas)[1]["reason"]["code"] == "plan_unreadable"
    assert canvas.sent == []


def test_no_student_name_in_the_preview_or_the_result(course, canvas):
    root, ops = course
    (root / "grading" / "lab").mkdir(parents=True)
    (root / "grading" / ".known_names.txt").write_text("# names\nFake Middle Learnerson\nSolo\n")
    (root / "grading" / "lab" / ".known_names.txt").write_bytes("Zoë Pretendly\n".encode("latin-1"))
    (root / "grading" / "lab2").mkdir()
    (root / "grading" / "lab2" / ".known_names.txt").write_text("Madeup Persona\n")
    ops["page-1"].update(summary="Fix the page Fake Learnerson reported", before="Learnerson, Fake saw a typo, and Madeup Persona. Solo.")
    _plan(root, [ops["page-1"]])
    preview = _run(root, canvas)[0].stdout
    result = _apply(root, canvas, [ops["page-1"]])[0].stdout
    for text in (preview, result):
        assert "Learnerson" not in text and "Persona" not in text and "[student]" in text
    assert "Solo" in preview  # one word alone could be anything


def test_the_example_plan_the_ai_copies_is_accepted(course, canvas):
    root, _ = course
    skill = (TOOLS.parents[1] / "skills/course-build/references/plans.md").read_text(encoding="utf-8")
    (root / "plan.yaml").write_text(re.search(r"```yaml\n(version: 1\n.*?)```", skill, re.S)[1])
    r, got = _run(root, canvas)
    assert got["kind"] == "plan_preview", got


# --- the small parts --------------------------------------------------------------------

@pytest.mark.parametrize("text", ["", "{", '{"result": "yes", "reason": null}', '{"result": "done"}',
                                  '{"result": "done", "reason": "made_up"}'])
def test_an_answer_that_cant_be_used_is_unsure_never_done(tmp_path, text):
    (tmp_path / "r").write_text(text)
    assert res.read(tmp_path / "r") == ("unsure", "no_report")
    assert res.read(tmp_path / "missing") == ("unsure", "no_report")


@pytest.mark.parametrize("landed, busy, flags, run, want", [
    (1, 0, {}, {"not_checked": ["f"]}, ("unsure", "partly_landed")),
    (1, 0, {}, {"failed": ["f"]}, ("unsure", "partly_landed")),
    (0, 1, {}, {"failed": ["f"]}, ("not_done", "canvas_busy")),
    (1, 0, {"partly": True}, {}, ("not_done", "partly_sent")),
    (0, 0, {"already": True}, {}, ("done", "already_in_canvas")),
])
def test_what_reached_canvas_decides_the_result(tmp_path, monkeypatch, landed, busy, flags, run, want):
    monkeypatch.setenv(res.ENV, str(tmp_path / "r"))
    monkeypatch.setattr(res, "_said", False)
    monkeypatch.setattr(cr, "WRITES", {"landed": landed, "unsure": 0, "busy": busy})
    monkeypatch.setattr(cs, "_FOR_PLAN", {"already": False, "partly": False, **flags})
    cs._tell_plan({"changed": [], "not_checked": [], "failed": [], "unsure": [], "frame_only": [], **run},
                  "partly" in flags, [], [])
    assert res.read(tmp_path / "r") == want


@pytest.mark.parametrize("run, sent, not_done, want", [
    ({}, True, [], ("done", None)),
    ({"unsure": ["f"]}, True, [], ("unsure", "not_confirmed")),
    ({}, False, ["f"], ("not_done", "canvas_refused")),
    ({"not_checked": ["f"]}, False, [], ("not_done", "canvas_unreachable")),
    ({"invalid": ["f"]}, False, [], ("not_done", "invalid_value")),
    ({"needs_save": ["f"]}, True, [], ("done", "needs_save")),
    ({"left_unpublished": ["m"]}, True, [], ("done", "left_unpublished")),
    ({}, False, [], ("not_done", "nothing_to_send")),
])
def test_how_an_update_reports_itself(tmp_path, monkeypatch, run, sent, not_done, want):
    monkeypatch.setenv(res.ENV, str(tmp_path / "r"))
    monkeypatch.setattr(res, "_said", False)
    monkeypatch.setattr(cr, "WRITES", {"landed": 0, "unsure": 0, "busy": 0})
    monkeypatch.setattr(cs, "_FOR_PLAN", {"already": False, "partly": False})
    cs._tell_plan({"changed": [], "not_checked": [], "failed": [], "unsure": [], "frame_only": [], **run},
                  sent, not_done, [])
    assert res.read(tmp_path / "r") == want


@pytest.mark.parametrize("error, unsure", [("timed out reading", 1), ("Connection refused", 0)])
def test_an_update_canvas_never_answered_is_counted_only_if_it_may_have_landed(monkeypatch, error, unsure):
    monkeypatch.setattr(cr, "WRITES", {"landed": 0, "unsure": 0, "busy": 0})

    class Client:
        @staticmethod
        def put(url, **k):
            raise cr.requests.exceptions.ConnectionError(error)
    with pytest.raises(cr.requests.exceptions.ConnectionError):
        cr.request("PUT", "http://x", client=Client, sleep=lambda s: None)
    assert cr.WRITES == {"landed": 0, "unsure": unsure, "busy": 1 - unsure}

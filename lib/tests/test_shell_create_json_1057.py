"""#1057: canvas_shell_create --json: creating an item, putting it in modules and
publishing it. Canvas is faked where requests are sent, so refused, lost and ignored
changes end as they really would."""
from __future__ import annotations

import json
import sys

import pytest
import requests
from test_publish_through_folder_920 import LAB, _course_folder, _fake_update, _index, sc

DROPPED = requests.exceptions.ReadTimeout("fake")


class _Answer:
    links: dict = {}
    headers: dict = {}
    text = "fake"

    def __init__(self, body, status=200):
        self.body, self.status_code = body, status

    def json(self):
        return self.body


class _Canvas:
    """One course: assignments by id, and modules' items. `on` answers a change itself:
    a status, an exception, or a function run after the change is made."""

    def __init__(self):
        self.items, self.modules, self.on, self.sent = {}, {"26": [], "27": []}, {}, []

    def add(self, title, published=False):
        self.items[9] = {"id": 9, "name": title, "published": published}

    def get(self, url, **k):
        path = url.split("/courses/1")[1]
        got = self.on.get(f"GET {path}")
        if got:
            return _Answer({}, got)
        if path == "/assignments":
            return _Answer(list(self.items.values()))
        if path.startswith("/modules/"):
            return _Answer(self.modules[path.split("/")[2]])
        one = self.items.get(int(path.rsplit("/", 1)[1]))
        return _Answer(one or {}, 200 if one else 404)

    def change(self, method):
        def send(url, json=None, data=None, **k):
            path = url.split("/courses/1")[1]
            self.sent.append(f"{method} {path}")
            got = self.on.get(f"{method} {path}")
            if isinstance(got, int):
                return _Answer({}, got)
            if isinstance(got, Exception):
                raise got
            if method == "PUT":
                self.items[9]["published"] = True
                body: dict = self.items[9]
            elif path == "/assignments":
                self.add(json["assignment"]["name"])
                body = dict(self.items[9])
            else:
                body = {"id": 1, "type": "Assignment", "content_id": 9}
                self.modules[path.split("/")[2]].append(body)
            if got:
                got()
            return _Answer(body)
        return send


@pytest.fixture
def canvas(monkeypatch, tmp_path):
    fake = _Canvas()
    for name, value in (("CANVAS_API_TOKEN", "t"), ("CANVAS_BASE_URL", "https://x")):
        monkeypatch.setattr(sc, name, value)
    monkeypatch.setattr(sc.guard, "enforce", lambda **k: None)
    monkeypatch.setattr(requests, "get", fake.get)
    monkeypatch.setattr(requests, "post", fake.change("POST"))
    monkeypatch.setattr(requests, "put", fake.change("PUT"))
    monkeypatch.setattr(sc._cr.time, "sleep", lambda s: None)
    monkeypatch.chdir(tmp_path)
    (tmp_path / "new.json").write_text(json.dumps({"kind": "assignment", "title": "Lab 3 (fake)"}))
    return fake


@pytest.fixture
def run(canvas, monkeypatch, capsys):
    def go(*argv):
        monkeypatch.setattr(sys, "argv", ["canvas_shell_create.py", "--course-id", "1", *argv])
        code: object = None
        try:
            with sc._out.running("canvas_shell_create.py", sc._REASONS):
                code = sc.main()
        except SystemExit as e:
            code = e.code
        out, err = capsys.readouterr()
        return code, (json.loads(out) if "--json" in argv else out), err
    go.out = lambda: capsys.readouterr().out
    return go


NEW = ("--draft", "new.json", "--module-id", "26", "--module-id", "27")
PLACE = ("--place", "assignment", "--title", "Lab 3 (fake)", "--module-id", "26", "--module-id", "27")
PUBLISH = ("--publish", "assignment", "--title", "Lab 3 (fake)")


def _ended(data):
    return {c["id"]: (c["result"], (c["reason"] or {}).get("code")) for c in data["changes"]}


def _ready(data):
    return {c["id"]: (c["ready"], (c["reason"] or {}).get("code")) for c in data["changes"]}


def test_a_new_item_and_its_modules(run, canvas):
    code, data, _err = run(*NEW, "--json")
    assert (code, data["kind"], canvas.sent) == (0, "change_preview", [])
    assert _ready(data) == dict.fromkeys(("create", "module-26", "module-27"), (True, None))
    code, data, _err = run(*NEW, "--apply", "--json")
    assert (code, data["kind"], data["item_id"]) == (0, "change_result", "9")
    assert _ended(data) == dict.fromkeys(("create", "module-26", "module-27"), ("done", None))
    sent = list(canvas.sent)
    code, data, _err = run(*NEW, "--apply", "--json")          # again: nothing is doubled
    there = ("done", "already_in_module")
    assert (code, canvas.sent) == (0, sent)
    assert _ended(data) == {"create": ("not_done", "already_exists"), "module-26": there, "module-27": there}


@pytest.mark.parametrize("answer,ended", [
    (403, ("not_done", "canvas_refused")), (DROPPED, ("unsure", "connection_dropped")),
    (429, ("not_done", "canvas_busy")), (500, ("unsure", "connection_dropped"))])
def test_a_create_that_didnt_go_through(run, canvas, answer, ended):
    canvas.on["POST /assignments"] = answer
    code, data, _err = run(*NEW, "--apply", "--json")
    not_tried = ("not_done", "not_tried")
    assert code == 1 and _ended(data) == {"create": ended, "module-26": not_tried, "module-27": not_tried}


def test_an_item_made_but_not_as_asked_is_unsure(run, canvas):
    canvas.on["POST /assignments"] = lambda: canvas.items[9].update(published=True)
    code, data, _err = run("--draft", "new.json", "--apply", "--json")
    assert code == 1 and _ended(data) == {"create": ("unsure", "partly_landed")} and data["item_id"] == "9"
    assert "not_in_a_module" in [n["code"] for n in data["notices"]]


def test_one_module_failing_leaves_the_others(run, canvas):
    canvas.add("Lab 3 (fake)")
    canvas.on["POST /modules/26/items"] = 403
    code, data, _err = run(*PLACE, "--apply", "--json")
    assert code == 1 and _ended(data) == {"module-26": ("not_done", "canvas_refused"), "module-27": ("done", None)}
    del canvas.on["POST /modules/26/items"]
    canvas.on["GET /modules/26/items"] = 403
    code, data, _err = run(*PLACE, "--json")
    assert code == 3 and _ready(data) == {"module-26": (False, "module_unreadable"),
                                          "module-27": (False, "already_in_module")}
    code, data, _err = run(*PLACE, "--apply", "--json")
    assert code == 1 and _ended(data)["module-26"] == ("not_done", "module_unreadable")


def test_publishing(run, canvas):
    canvas.add("Lab 3 (fake)")
    code, data, _err = run(*PUBLISH, "--json")
    assert (code, _ready(data), canvas.sent) == (0, {"publish": (True, None)}, [])
    assert (data["changes"][0]["before"], data["changes"][0]["expected"]) == ("unpublished", "published")
    code, data, _err = run(*PUBLISH, "--apply", "--json")
    assert code == 0 and _ended(data) == {"publish": ("done", None)}
    code, data, _err = run(*PUBLISH, "--apply", "--json")
    assert code == 0 and _ended(data) == {"publish": ("done", "already_in_canvas")}
    assert _ready(run(*PUBLISH, "--json")[1]) == {"publish": (False, "already_in_canvas")}


@pytest.mark.parametrize("answer,ended", [
    (403, ("not_done", "canvas_refused")), (429, ("not_done", "canvas_busy")),
    (DROPPED, ("not_done", "not_in_canvas")),
    ("ignored", ("not_done", "not_in_canvas")), ("unread", ("unsure", "not_confirmed"))])
def test_publishing_that_isnt_confirmed(run, canvas, answer, ended):
    canvas.add("Lab 3 (fake)")
    canvas.on["PUT /assignments/9"] = {
        "ignored": lambda: canvas.items[9].update(published=False),
        "unread": lambda: canvas.on.update({"GET /assignments/9": 403})}.get(answer, answer)
    code, data, _err = run(*PUBLISH, "--apply", "--json")
    assert code == 1 and _ended(data) == {"publish": ended}


@pytest.mark.parametrize("lands,ended", [(True, ("done", None)), (False, ("not_done", "not_in_canvas"))])
def test_publishing_through_the_course_folder(run, canvas, monkeypatch, tmp_path, lands, ended):
    canvas.add("Lab 3 (fake)")
    _course_folder(tmp_path)
    update = _fake_update(tmp_path, [], lands)

    def child(cmd, cwd, check, stdout=None):
        assert stdout is sys.stderr                 # its messages never land in the JSON
        canvas.items[9]["published"] = lands
        return update(cmd, cwd, check)
    monkeypatch.setattr(sc.subprocess, "run", child)
    _code, data, _err = run(*PUBLISH, "--apply", "--json")
    assert _ended(data) == {"publish": ended} and canvas.sent == []


def test_a_publish_that_landed_before_the_run_broke_is_unsure(run, canvas, monkeypatch, tmp_path):
    canvas.add("Lab 3 (fake)")
    _course_folder(tmp_path)

    def child(cmd, cwd, check, stdout=None):
        canvas.items[9]["published"] = True
        (tmp_path / ".canvas" / "index.json").write_text("{cut")
    monkeypatch.setattr(sc.subprocess, "run", child)
    monkeypatch.setattr(sc, "settle_marks", lambda *a: json.loads("{cut"))
    with pytest.raises(ValueError):
        run(*PUBLISH, "--apply", "--json")
    data = json.loads(run.out())
    assert _ended(data) == {"publish": ("unsure", "no_report")}


def test_an_item_already_there_isnt_said_to_be_in_no_module(run, canvas):
    canvas.add("Lab 3 (fake)")
    assert run("--draft", "new.json", "--json")[1]["notices"] == []
    assert [n["code"] for n in run(*NEW, "--apply", "--json")[1]["notices"]] == ["refresh_afterwards"]


@pytest.mark.parametrize("change,why", [("edit", "unsent_changes"), ("remove", "refresh_first"),
                                        ("unpublished_there", "refresh_first")])
def test_a_course_folder_that_doesnt_match_refuses(run, canvas, tmp_path, change, why):
    canvas.add("Lab 3 (fake)")
    _course_folder(tmp_path)
    if change == "remove":
        (tmp_path / LAB).unlink()
    else:
        (tmp_path / LAB).write_text(json.dumps({"name": "Lab 3 (fake)", "published": change != "edit",
                                                "points": 5}))
    if change == "unpublished_there":
        index = _index(tmp_path)
        index["files"][LAB].update(hash=sc._file_hash(tmp_path / LAB), published=True)
        (tmp_path / ".canvas" / "index.json").write_text(json.dumps(index))
    code, data, _err = run(*PUBLISH, "--apply", "--json")
    assert (code, data["kind"], data["reason"]["code"]) == (1, "change_refused", why) and not canvas.sent


def test_refusals_say_why(run, canvas, monkeypatch, tmp_path):
    (tmp_path / "bad.json").write_text("{bad,")
    for argv, why in (((), "options_unclear"), ((*PUBLISH, "--draft", "new.json"), "options_unclear"),
                      (("--publish", "assignment"), "options_unclear"), (PUBLISH, "item_not_found"),
                      (PLACE, "item_not_found"), (("--draft", "bad.json"), "draft_unusable")):
        code, data, _err = run(*argv, "--json")
        assert data["kind"] == "change_refused" and (data["reason"]["code"], bool(code)) == (why, True), argv
    canvas.on["GET /assignments"] = 403
    code, data, _err = run(*NEW, "--apply", "--json")
    assert (code, data["reason"]["code"]) == (3, "canvas_unreachable")
    monkeypatch.setattr(sc.guard, "enforce", lambda **k: sys.exit(2))
    assert run(*NEW, "--apply", "--json")[1]["reason"]["code"] == "course_refused" and not canvas.sent


@pytest.mark.parametrize("argv", [NEW, PLACE, PUBLISH])
def test_the_messages_are_the_same_on_stderr(run, canvas, argv):
    canvas.add("Lab 3 (fake)")
    assert run(*argv)[1] == run(*argv, "--json")[2]

"""Tests — blueprint_sync survives a dropped connection without duplicating (#445).

Before this, one dropped connection crashed the master → blueprint update with a
traceback: no summary, no log, no way to tell what had landed. Now every call goes
through the shared retry rules (_canvas_retry): an update is retried, a create that
may have landed is never sent again in the run, the run stops after 3 calls in a
row get no answer, and it ends with done / not done / unsure. Sleeps are skipped.
"""
import json
import sys
from pathlib import Path

import pytest
import requests

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import _canvas_retry as cr  # noqa: E402
import blueprint_sync as bs  # noqa: E402

BASE = "https://canvas.test"


class _Resp:
    def __init__(self, status=200, body=None):
        self.status_code, self.headers = status, {}
        self._body = {} if body is None else body
        self.text = json.dumps(self._body)

    def json(self):
        return self._body


def _canvas(monkeypatch, route):
    """requests.get/put/post answer through route(method, url, kwargs); calls recorded."""
    calls = []

    def make(method):
        def call(url, **kwargs):
            calls.append((method, url))
            out = route(method, url, kwargs)
            if isinstance(out, Exception):
                raise out
            return out
        return call
    for m in ("get", "put", "post"):
        monkeypatch.setattr(requests, m, make(m.upper()))
    monkeypatch.setattr(cr.time, "sleep", lambda s: None)
    return calls


def _course(monkeypatch, tmp_path, mapped=1, new_page=False, new_pages=0):
    """A master course folder with `mapped` pages already in the blueprint and
    new pages the blueprint doesn't have yet (`new_page`: one called New Page)."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(bs, "CANVAS_BASE_URL", BASE)
    monkeypatch.setattr(bs, "BLUEPRINT_COURSE_ID", "2")
    monkeypatch.setattr(bs, "_check_env", lambda: None)
    mod = tmp_path / "course" / "mod-1"
    mod.mkdir(parents=True)
    (mod / "_module.json").write_text(json.dumps({"title": "Mod 1", "position": 1, "items": []}))
    bp_mod = tmp_path / "blueprint_course" / "mod-1"
    bp_mod.mkdir(parents=True)
    (bp_mod / "_module.json").write_text(json.dumps({"title": "Mod 1", "canvas_id": 7, "items": []}))
    files, mappings = {}, {}
    for n in range(mapped):
        fp = f"course/mod-1/page-{n}.html"
        (tmp_path / fp).write_text(f"<p>{n}</p>")
        files[fp] = {"type": "Page", "title": f"Page {n}", "module_slug": "mod-1"}
        mappings[fp] = {"type": "Page", "blueprint_page_url": f"page-{n}"}
    if new_page:
        fp = "course/mod-1/new-page.html"
        (tmp_path / fp).write_text("<p>new</p>")
        files[fp] = {"type": "Page", "title": "New Page", "module_slug": "mod-1"}
    for n in range(new_pages):
        fp = f"course/mod-1/extra-{n}.html"
        (tmp_path / fp).write_text(f"<p>extra {n}</p>")
        files[fp] = {"type": "Page", "title": f"Extra {n}", "module_slug": "mod-1"}
    (tmp_path / ".canvas").mkdir()
    (tmp_path / ".canvas" / "index.json").write_text(json.dumps({"files": files}))
    (tmp_path / ".canvas" / "blueprint_index.json").write_text(json.dumps({"mappings": mappings}))


def test_an_update_is_retried_through_a_dropped_connection(monkeypatch):
    answers = [requests.exceptions.ConnectionError("Connection aborted."), _Resp(200, {"id": 1})]
    calls = _canvas(monkeypatch, lambda m, u, k: answers.pop(0))
    out = bs._put("/courses/2/pages/a", {"wiki_page": {"body": "x"}})
    assert not out.get("error") and [m for m, _ in calls] == ["PUT", "PUT"]


def test_an_update_canvas_never_answers_is_not_done_not_a_crash(monkeypatch):
    _canvas(monkeypatch, lambda m, u, k: requests.exceptions.ConnectionError("reset"))
    out = bs._put("/courses/2/pages/a", {"wiki_page": {"body": "x"}})
    assert "Canvas didn't answer" in out["error"]


def _new_page_route(page_landed):
    def route(method, url, kwargs):
        if method == "GET" and url.endswith("/courses/2/modules"):
            return _Resp(200, [{"id": 7, "name": "Mod 1"}])
        if method == "GET" and url.endswith("/courses/2/pages"):  # the search by title
            return _Resp(200, [{"title": "New Page", "url": "new-page"}] if page_landed else [])
        if method == "GET" and url.endswith("/modules/7/items"):
            return _Resp(200, [{"type": "Page", "page_url": "new-page"}] if page_landed else [])
        if method == "POST" and url.endswith("/courses/2/pages"):
            return requests.exceptions.ReadTimeout("the reply never came")
        return _Resp(200, {})
    return route


def test_a_new_page_whose_create_may_have_landed_is_unsure_and_never_sent_twice(
        monkeypatch, tmp_path, capsys):
    _course(monkeypatch, tmp_path, mapped=1, new_page=True)
    calls = _canvas(monkeypatch, _new_page_route(page_landed=False))
    bs.cmd_push()
    out = capsys.readouterr().out
    assert calls.count(("POST", f"{BASE}/api/v1/courses/2/pages")) == 1
    assert not any(u.endswith("/modules/7/items") and m == "POST" for m, u in calls)
    assert "Unsure: 1" in out and "new-page.html" in out.split("Unsure: 1")[1]
    assert "1 updated" in out


def test_the_next_update_finds_a_page_that_did_land_instead_of_creating_it_again(
        monkeypatch, tmp_path, capsys):
    """The Unsure line says running it again won't duplicate: pin that claim."""
    _course(monkeypatch, tmp_path, mapped=1, new_page=True)
    calls = _canvas(monkeypatch, _new_page_route(page_landed=True))
    bs.cmd_push()
    assert not any(m == "POST" for m, _ in calls)
    assert ("PUT", f"{BASE}/api/v1/courses/2/pages/new-page") in calls


def test_the_update_stops_when_canvas_stops_answering(monkeypatch, tmp_path, capsys):
    _course(monkeypatch, tmp_path, mapped=5)

    def route(method, url, kwargs):
        if method == "GET":
            return _Resp(200, [])
        return requests.exceptions.ConnectionError("down")
    calls = _canvas(monkeypatch, route)
    bs.cmd_push()
    out = capsys.readouterr().out
    # 3 items tried 4 times each, then nothing more is sent
    assert sum(1 for m, _ in calls if m == "PUT") == 12
    assert "Canvas failed to answer 3 times since the last change went through" in out
    # the 5 pages and the module's published state
    assert "Not done: 6" in out
    assert (tmp_path / ".canvas" / "blueprint_log.md").exists()


def test_the_update_stops_when_canvas_reads_but_takes_no_changes(monkeypatch, tmp_path, capsys):
    """Found on a local Canvas: with reads still answered, every lookup between
    updates made Canvas look alive, so the run waited out every item."""
    _course(monkeypatch, tmp_path, mapped=1, new_pages=5)

    def route(method, url, kwargs):
        if method == "GET" and url.endswith("/courses/2/modules"):
            return _Resp(200, [{"id": 7, "name": "Mod 1"}])
        if method == "GET" and url.endswith("/courses/2/pages"):  # each page exists already
            title = kwargs["params"]["search_term"]
            return _Resp(200, [{"title": title, "url": title.lower().replace(" ", "-")}])
        if method == "GET":
            return _Resp(200, [])
        return requests.exceptions.ConnectionError("writes down")
    calls = _canvas(monkeypatch, route)
    bs.cmd_push()
    out = capsys.readouterr().out
    assert sum(1 for m, _ in calls if m == "PUT") == 12  # 3 pages × 4 tries, then nothing
    assert "Not done: 7" in out  # 6 pages + the module's published state


def test_a_create_that_may_have_landed_counts_toward_the_stop(monkeypatch, tmp_path, capsys):
    _course(monkeypatch, tmp_path, mapped=1, new_pages=5)

    def route(method, url, kwargs):
        if method == "GET" and url.endswith("/courses/2/modules"):
            return _Resp(200, [{"id": 7, "name": "Mod 1"}])
        if method == "GET":
            return _Resp(200, [])
        return requests.exceptions.ReadTimeout("no reply")
    calls = _canvas(monkeypatch, route)
    bs.cmd_push()
    out = capsys.readouterr().out
    # the mapped page's update gets no answer, then 2 creates are each sent once: stop
    assert sum(1 for m, _ in calls if m == "POST") == 2
    # not done: the mapped page, the 3 new pages not tried, the module's published state
    assert "Unsure: 2" in out and "Not done: 5" in out


def test_a_pull_that_loses_canvas_stops_with_a_plain_message(monkeypatch, tmp_path, capsys):
    _course(monkeypatch, tmp_path, mapped=1)
    (tmp_path / ".canvas" / "blueprint_index.json").unlink()
    monkeypatch.setattr(bs, "_course_guard", lambda *a, **k: None)
    monkeypatch.setattr(sys, "argv", ["blueprint_sync.py", "--pull"])
    _canvas(monkeypatch, lambda m, u, k: requests.exceptions.ConnectionError("down"))
    with pytest.raises(SystemExit) as exit_:
        bs.main()
    assert exit_.value.code == 1
    assert "Canvas didn't answer" in capsys.readouterr().out
    assert not (tmp_path / ".canvas" / "blueprint_index.json").exists()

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
            if method == "GET" and url.endswith("/courses/2/pages") and out.status_code == 200 \
                    and "search_term" not in (kwargs.get("params") or {}):  # the whole list, read once
                index = json.loads(Path(".canvas/blueprint_index.json").read_text())
                known = [{"url": m["blueprint_page_url"], "published": True} for m in index["mappings"].values()
                         if m.get("blueprint_page_url")]
                return _Resp(200, [*out.json(), *known])
            if method == "GET" and url.endswith("/modules/7") and out.json() in ([], {}):
                return _Resp(200, {"id": 7, "published": True})  # the module, read back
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
    monkeypatch.setattr(bs, "_no_answer_in_a_row", 0)  # one run per process in real use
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
    (tmp_path / ".canvas" / "blueprint_index.json").write_text(json.dumps(
        {"mappings": mappings, "blueprint_course_id": "2"}))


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


class _BlueprintCanvas:
    """A blueprint course that remembers what was made in it, across runs.
    cut_page_create / cut_link_create: Canvas makes it, then the reply is cut (once).
    search_lags: a new page doesn't show in the title search yet.
    lookup_status: the title search answers with this error instead."""

    def __init__(self):
        self.pages, self.links = [], []
        self.cut_page_create = self.cut_link_create = False
        self.search_lags = False
        self.lookup_status = None

    def route(self, method, url, kwargs):
        if method == "GET" and url.endswith("/courses/2/modules"):
            return _Resp(200, [{"id": 7, "name": "Mod 1"}])
        if method == "GET" and url.endswith("/courses/2/pages"):
            if self.lookup_status:
                return _Resp(self.lookup_status, {"errors": "x"})
            want = kwargs["params"].get("search_term")
            if want is None:  # the whole list, read once to see what's unpublished
                return _Resp(200, self.pages)
            seen = [] if self.search_lags else [p for p in self.pages if p["title"] == want]
            return _Resp(200, seen)
        if method == "GET" and url.endswith("/modules/7/items"):
            return _Resp(200, [{"type": "Page", "page_url": u} for u in self.links])
        if method == "POST" and url.endswith("/courses/2/pages"):
            page = kwargs["json"]["wiki_page"]
            self.pages.append({"title": page["title"], "url": page["title"].lower().replace(" ", "-")})
            if self.cut_page_create:
                self.cut_page_create = False
                return requests.exceptions.ReadTimeout("the reply never came")
            return _Resp(200, self.pages[-1])
        if method == "POST" and url.endswith("/modules/7/items"):
            self.links.append(kwargs["json"]["module_item"]["page_url"])
            if self.cut_link_create:
                self.cut_link_create = False
                return requests.exceptions.ReadTimeout("the reply never came")
            return _Resp(200, {})
        return _Resp(200, {})


def test_a_create_whose_reply_was_cut_is_found_by_title_in_the_same_run(monkeypatch, tmp_path, capsys):
    _course(monkeypatch, tmp_path, mapped=1, new_page=True)
    canvas = _BlueprintCanvas()
    canvas.cut_page_create = True
    calls = _canvas(monkeypatch, canvas.route)
    bs.cmd_push()
    out = capsys.readouterr().out
    assert len(canvas.pages) == 1 and canvas.links == ["new-page"]
    assert calls.count(("POST", f"{BASE}/api/v1/courses/2/pages")) == 1
    assert "the page is in Canvas: it was created" in out and "Unsure" not in out


def test_an_unsure_page_is_not_duplicated_by_the_next_run(monkeypatch, tmp_path, capsys):
    _course(monkeypatch, tmp_path, mapped=1, new_page=True)
    canvas = _BlueprintCanvas()
    canvas.cut_page_create, canvas.search_lags = True, True
    _canvas(monkeypatch, canvas.route)
    bs.cmd_push()
    assert "Unsure: 1" in capsys.readouterr().out
    canvas.search_lags = False  # the next run, once Canvas shows it
    bs.cmd_push()
    out = capsys.readouterr().out
    assert len(canvas.pages) == 1 and canvas.links == ["new-page"]
    assert "UPDATED → new-page (linked to module)" in out


def test_a_lookup_that_gets_an_error_never_leads_to_a_create(monkeypatch, tmp_path, capsys):
    """A failed title search isn't "no such page": creating then would duplicate it."""
    _course(monkeypatch, tmp_path, mapped=1, new_page=True)
    canvas = _BlueprintCanvas()
    canvas.pages.append({"title": "New Page", "url": "new-page"})  # it's already there
    canvas.lookup_status = 500
    calls = _canvas(monkeypatch, canvas.route)
    bs.cmd_push()
    out = capsys.readouterr().out
    assert not any(m == "POST" for m, _ in calls) and len(canvas.pages) == 1
    # The page, and whether the mapped one is published: its list couldn't be read either.
    assert "Not done: 2" in out and "new-page.html" in out.split("Not done: 2")[1]


def test_an_unsure_module_link_is_settled_or_reported_and_never_doubled(monkeypatch, tmp_path, capsys):
    _course(monkeypatch, tmp_path, mapped=1, new_page=True)
    canvas = _BlueprintCanvas()
    canvas.cut_link_create = True
    _canvas(monkeypatch, canvas.route)
    bs.cmd_push()
    out = capsys.readouterr().out
    assert canvas.links == ["new-page"]  # made once, found in the module, not sent again
    assert "the link is in Canvas" in out and "Unsure" not in out
    bs.cmd_push()
    assert canvas.links == ["new-page"]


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
    assert "Update stopped: Canvas didn't answer 3 times in a row, so nothing more was sent" in out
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
            title = kwargs["params"].get("search_term")
            if title is None:
                return _Resp(200, [])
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


def test_the_update_stops_when_canvas_answers_every_change_with_busy(monkeypatch, tmp_path, capsys):
    """After its last try the retry helper returns Canvas's final 503; that's no
    change getting through, so it mustn't reset the stop count (review, #445)."""
    _course(monkeypatch, tmp_path, mapped=5)

    def route(method, url, kwargs):
        if method == "GET":
            return _Resp(200, [])
        return _Resp(503, {"errors": "busy"})
    calls = _canvas(monkeypatch, route)
    bs.cmd_push()
    out = capsys.readouterr().out
    assert sum(1 for m, _ in calls if m == "PUT") == 12
    assert "Not done: 6" in out


def test_a_match_made_for_another_blueprint_is_never_used(monkeypatch, tmp_path, capsys):
    """3.2.39's retro: with a new Blueprint in the settings, the old one's item IDs went with it."""
    _course(monkeypatch, tmp_path, mapped=1)
    index = tmp_path / ".canvas" / "blueprint_index.json"
    index.write_text(json.dumps({**json.loads(index.read_text()), "blueprint_course_id": "9"}))
    calls = _canvas(monkeypatch, lambda m, u, k: _Resp(200, []))
    for step in (bs.cmd_status, bs.cmd_push):
        with pytest.raises(SystemExit) as stop:
            step()
        assert stop.value.code == 1
        out = capsys.readouterr().out
        assert "is for course 9" in out and "now set to course 2" in out and "blueprint_sync.py --pull" in out
    assert calls == []


def test_a_pull_that_loses_canvas_stops_with_a_plain_message(monkeypatch, tmp_path, capsys):
    _course(monkeypatch, tmp_path, mapped=1)
    (tmp_path / ".canvas" / "blueprint_index.json").unlink()
    monkeypatch.setattr(bs, "_course_guard", lambda *a, **k: None)
    monkeypatch.setattr(sys, "argv", ["blueprint_sync.py", "--pull"])
    _canvas(monkeypatch, lambda m, u, k: requests.exceptions.ConnectionError("down"))
    with pytest.raises(SystemExit) as exit_:
        bs.main()
    assert exit_.value.code == 1
    out = capsys.readouterr().out
    assert "Canvas didn't answer after several tries" in out
    assert "refresh from Canvas stopped partway" in out
    assert not (tmp_path / ".canvas" / "blueprint_index.json").exists()


def test_a_refused_change_starts_the_count_again(monkeypatch, tmp_path, capsys):
    """#606: one stop rule for every tool. A refusal is an answer, so it doesn't count
    toward the stop and starts the count again, as in grader_push (#605)."""
    _course(monkeypatch, tmp_path, mapped=6)

    def route(method, url, kwargs):  # pages 2 and 5 refused, the rest get no answer
        if method == "GET":
            return _Resp(200, [])
        if url.endswith(("/pages/page-2", "/pages/page-5")):
            return _Resp(403, {})
        return requests.exceptions.ConnectionError("down")
    calls = _canvas(monkeypatch, route)
    bs.cmd_push()
    out = capsys.readouterr().out
    # never 3 in a row with no answer: all 6 pages were tried
    pages = {u for m, u in calls if m == "PUT" and "/pages/" in u}
    assert len(pages) == 6 and "Update stopped" not in out



@pytest.mark.parametrize("readable", [True, False])
@pytest.mark.parametrize("kind, key", [("Assignment", "assignments"), ("Quiz", "quizzes")])
def test_hidden_work_stays_hidden_in_the_blueprint(monkeypatch, tmp_path, capsys, kind, key, readable):
    """L65, L67: a due date sent without the setting assigned the work to everyone."""
    _course(monkeypatch, tmp_path, mapped=0)
    fp = "course/mod-1/x.json"
    (tmp_path / fp).write_text(json.dumps({"description": "d", "due_at": "2027-01-10T06:59:00Z"}))
    (tmp_path / ".canvas" / "index.json").write_text(json.dumps({"files": {fp: {"type": kind, "title": "X"}}}))
    (tmp_path / ".canvas" / "blueprint_index.json").write_text(json.dumps(
        {"mappings": {fp: {"type": kind, "blueprint_canvas_id": 3}}, "blueprint_course_id": "2"}))
    for folder, item in (("course", {"published": True}), ("blueprint_course", {"published": False, "module_item_id": 5, "content_id": 3})):
        f = tmp_path / folder / "mod-1" / "_module.json"
        f.write_text(json.dumps({**json.loads(f.read_text()), "items": [{"title": "X", "type": kind, **item}]}))
    sent, published = [], []

    def route(method, url, kwargs):
        if method == "PUT" and "/items/5" in url:
            published.append(kwargs.get("data"))
        if method == "PUT" and url.endswith(f"/{key}/3"):
            sent.append(kwargs["json"])
        if method == "GET" and url.endswith(f"/courses/2/{key}"):
            return _Resp(200, [{"id": 3, "published": True}])
        if method == "GET" and "/quizzes/3" in url:
            return _Resp(200, {"assignment_id": 9, "only_visible_to_overrides": False})
        if method == "GET" and "/assignments/" in url:
            return _Resp(200, {"only_visible_to_overrides": True}) if readable else _Resp(404)
        return _Resp(200, [] if method == "GET" else {})
    _canvas(monkeypatch, route)
    bs.cmd_push()
    out = capsys.readouterr().out
    if readable:
        assert next(iter(sent[0].values()))["only_visible_to_overrides"] is True
    else:
        assert sent == [] and "Nothing was sent to it" in out and "1 not done" in out
    # publishing a quiz's module item saves the quiz, so not one that couldn't be read (L67)
    assert bool(published) is (readable or kind == "Assignment")

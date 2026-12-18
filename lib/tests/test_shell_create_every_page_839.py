"""#839: canvas_shell_create's title lookups read every page of a Canvas list, and a
failed read stops the run (exit 3) instead of reading as "none found"."""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import canvas_shell_create as sc  # noqa: E402


class _R:
    def __init__(self, status, body, next_url=None):
        self.status_code, self._body, self.headers, self.text = status, body, {}, ""
        self.links = {"next": {"url": next_url}} if next_url else {}

    def json(self):
        return self._body


class FakeCanvas:
    """Quizzes 1..250, served 100 a page; `fail` maps a page number to a status, or
    to None for no answer."""

    def __init__(self, n=250):
        self.quizzes = [{"id": i, "title": f"Quiz {i} (fake)"} for i in range(1, n + 1)]
        self.fail: dict = {}
        self.posts: list = []
        self.gets = 0
        self.module_items: list = []

    def get(self, url, headers=None, params=None, timeout=None):
        self.gets += 1
        m = re.search(r"[?&]page=(\d+)", url)
        page = int(m.group(1)) if m else 1
        if page in self.fail:
            if self.fail[page] is None:
                raise sc.requests.ConnectionError("dropped")
            return _R(self.fail[page], {"errors": [{"message": "no"}]})
        if "/modules/" in url:
            chunk = self.module_items[(page - 1) * 100:page * 100]
            more = page * 100 < len(self.module_items)
            base = url.split("?", 1)[0]
            return _R(200, chunk, f"{base}?page={page + 1}&per_page=100" if more else None)
        chunk = self.quizzes[(page - 1) * 100:page * 100]
        more = page * 100 < len(self.quizzes)
        base = url.split("?", 1)[0]
        return _R(200, chunk, f"{base}?page={page + 1}&per_page=100" if more else None)


@pytest.fixture
def canvas(monkeypatch):
    f = FakeCanvas()
    monkeypatch.setattr(sc.requests, "get", f.get)
    monkeypatch.setattr(sc, "CANVAS_BASE_URL", "https://c.invalid")
    monkeypatch.setattr(sc, "CANVAS_API_TOKEN", "t")
    monkeypatch.setattr(sc.guard, "enforce", lambda **k: None)
    monkeypatch.setattr(sc._cr.time, "sleep", lambda s: None)  # retries don't wait here

    def post(ep, form):
        f.posts.append(ep)
        return {"id": 1}, ""
    monkeypatch.setattr(sc, "_post", post)
    return f


def _main(monkeypatch, *argv):
    monkeypatch.setattr(sys, "argv", ["canvas_shell_create.py", "--course-id", "29", *argv])
    return sc.main()


def test_a_title_past_the_first_page_is_found(canvas):
    assert sc.find_existing("29", "quiz", "Quiz 237 (fake)")["id"] == 237
    assert [q["id"] for q in sc.find_all_by_title("29", "quiz", "Quiz 201 (fake)")] == [201]


def test_a_title_on_no_page_is_none(canvas):
    assert sc.find_existing("29", "quiz", "Quiz 999 (fake)") is None


def test_a_short_list_reads_one_page(canvas):
    canvas.quizzes = canvas.quizzes[:3]
    assert sc.find_existing("29", "quiz", "Quiz 2 (fake)")["id"] == 2
    assert canvas.gets == 1


@pytest.mark.parametrize("status", [403, 500, None])
def test_a_failed_page_is_a_failure_not_none(canvas, status):
    canvas.fail[3] = status
    with pytest.raises(sc.ReadFailed) as e:
        sc.find_existing("29", "quiz", "Quiz 999 (fake)")
    assert "the course's quizzes" in str(e.value) and "/courses/29/quizzes" in str(e.value)
    assert (f"HTTP {status}" if status else "no answer") in str(e.value)


def test_place_stops_with_exit_3_and_changes_nothing(canvas, monkeypatch, capsys):
    canvas.fail[1] = 503
    rc = _main(monkeypatch, "--place", "quiz", "--title", "Quiz 5 (fake)",
               "--module-id", "26", "--apply")
    out = capsys.readouterr().out
    assert rc == 3 and canvas.posts == []
    assert "Stopped before changing anything" in out and "HTTP 503" in out


def test_publish_stops_with_exit_3(canvas, monkeypatch, capsys):
    canvas.fail[2] = None
    rc = _main(monkeypatch, "--publish", "quiz", "--title", "Quiz 5 (fake)")
    assert rc == 3 and "no answer" in capsys.readouterr().out


def test_create_stops_with_exit_3_before_creating(canvas, monkeypatch, tmp_path, capsys):
    draft = tmp_path / "d.json"
    draft.write_text('{"kind": "quiz", "title": "Quiz 300 (fake)"}')
    canvas.fail[1] = 401
    rc = _main(monkeypatch, "--draft", str(draft), "--apply")
    assert rc == 3 and canvas.posts == []


def test_a_module_canvas_wont_list_isnt_added_to(canvas, monkeypatch):
    real = canvas.get

    def get(url, **kw):
        if "/modules/26/items" in url:
            return _R(403, {})
        return real(url, **kw)
    monkeypatch.setattr(sc.requests, "get", get)
    status, err = sc.add_to_module("29", "26", "quiz", 5, "Quiz 5 (fake)")
    assert status == "not_tried" and "couldn't be checked" in err and canvas.posts == []


def test_an_answer_that_isnt_a_list_says_so(canvas, monkeypatch):
    monkeypatch.setattr(sc.requests, "get", lambda url, **kw: _R(200, {"id": 1}))
    with pytest.raises(sc.ReadFailed) as e:
        sc.find_existing("29", "quiz", "Quiz 1 (fake)")
    assert "wasn't a list" in str(e.value) and "HTTP 200" not in str(e.value)


def test_an_item_on_a_modules_second_page_is_already_there(canvas):
    canvas.module_items = [{"type": "Quiz", "content_id": i} for i in range(1000, 1150)]
    canvas.module_items.append({"type": "Quiz", "content_id": 5})
    assert sc.item_in_module("29", "26", "quiz", 5) is True
    status, _ = sc.add_to_module("29", "26", "quiz", 5, "Quiz 5 (fake)")
    assert status == "already_in_module" and canvas.posts == []


def test_place_with_a_module_canvas_wont_list_exits_1_and_adds_nothing_there(canvas, monkeypatch, capsys):
    real = canvas.get

    def get(url, **kw):
        if "/modules/26/items" in url:
            return _R(500, {})
        return real(url, **kw)
    monkeypatch.setattr(sc.requests, "get", get)
    rc = _main(monkeypatch, "--place", "quiz", "--title", "Quiz 5 (fake)",
               "--module-id", "26", "--module-id", "27", "--apply")
    out = capsys.readouterr().out
    assert rc == 1 and canvas.posts == ["/courses/29/modules/27/items"]
    assert "Not tried for module 26" in out and "Stopped before changing anything" not in out


def test_a_busy_canvas_is_retried_not_failed(canvas, monkeypatch):
    real, tries = canvas.get, []

    def get(url, **kw):
        tries.append(url)
        if len(tries) == 1:
            return _R(503, {})
        return real(url, **kw)
    monkeypatch.setattr(sc.requests, "get", get)
    assert sc.find_existing("29", "quiz", "Quiz 5 (fake)")["id"] == 5 and len(tries) >= 2

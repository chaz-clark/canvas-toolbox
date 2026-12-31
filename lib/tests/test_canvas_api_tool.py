"""Tier 1 — canvas_api_tool: Python-direct Canvas write helpers + local index (BYU-59).

No credentials / network: requests.request is stubbed and the index path is
redirected to tmp_path. Prioritises the write paths (create_page, update_page,
insert_module_item, update_module_item, ledger/index writes, write_local_file).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import canvas_api_tool as T  # noqa: E402


@pytest.fixture(autouse=True)
def _someone_at_the_keyboard(monkeypatch):
    """These tests play a person typing; with nobody there, tools don't ask (#1052)."""
    monkeypatch.setattr("_typed_answer.someone_there", lambda: True)


class _Resp:
    def __init__(self, body=None, status=200):
        self._body, self.status_code = body, status
        self.text = "" if body is None else json.dumps(body)

    def json(self):
        return self._body


@pytest.fixture
def canvas(monkeypatch, tmp_path):
    """Token + course set, index redirected, requests recorded."""
    monkeypatch.setattr(T, "CANVAS_API_TOKEN", "tok")
    monkeypatch.setattr(T, "CANVAS_BASE_URL", "https://c.example")
    monkeypatch.setattr(T, "CANVAS_COURSE_ID", "42")
    monkeypatch.setattr(T, "_INDEX_PATH", tmp_path / ".canvas" / "index.json")
    calls: list[dict] = []
    reply = {"resp": _Resp({})}

    def fake_request(method, url, headers=None, json=None, timeout=None):
        calls.append({"method": method, "url": url, "headers": headers, "json": json})
        return reply["resp"]

    for m in ("GET", "POST", "PUT", "DELETE"):  # _canvas_retry calls each by name
        monkeypatch.setattr(T._cr.requests, m.lower(), lambda url, _m=m, **kw: fake_request(_m, url, **kw))
    return type("C", (), {"calls": calls, "reply": reply})


# ---------------------------------------------------------------- _canvas_request

def test_request_error_returns_truncated_error(canvas):
    canvas.reply["resp"] = _Resp(None, 403)
    canvas.reply["resp"].text = "x" * 1000
    out = T._canvas_request("POST", "/courses/42/pages", {})
    assert out["status_code"] == 403 and len(out["error"]) == 300


def test_request_get_returns_full_json(canvas):
    canvas.reply["resp"] = _Resp([{"id": 1}])
    assert T._canvas_request("GET", "/x") == [{"id": 1}]
    assert canvas.calls[0]["url"] == "https://c.example/api/v1/x"
    assert canvas.calls[0]["headers"]["Authorization"] == "Bearer tok"


def test_request_write_is_compacted(canvas):
    canvas.reply["resp"] = _Resp({"id": 9, "url": "my-page", "title": "T", "body": "<p>big</p>"})
    out = T._canvas_request("POST", "/x", {})
    assert out == {"success": True, "status_code": 200, "canvas_id": 9, "slug": "my-page"}


# ---------------------------------------------------------------- guards without token

@pytest.mark.parametrize("call", [
    lambda: T.fetch_modules(),
    lambda: T.fetch_module_items(1),
    lambda: T.create_page("t", "b"),
    lambda: T.update_page("s", "t", "b"),
    lambda: T.insert_module_item(1, "t", "s"),
    lambda: T.update_module_item(1, 2, "t"),
])
def test_writes_and_reads_blocked_without_token(monkeypatch, canvas, call):
    monkeypatch.setattr(T, "CANVAS_API_TOKEN", "")
    assert "error" in call()
    assert canvas.calls == []  # nothing left the machine


def test_canvas_available(monkeypatch):
    for v in ("CANVAS_API_TOKEN", "CANVAS_BASE_URL", "CANVAS_COURSE_ID"):
        monkeypatch.delenv(v, raising=False)
    out = T.canvas_available()
    assert out["available"] is False and "CANVAS_API_TOKEN" in out["reason"]
    monkeypatch.setenv("CANVAS_API_TOKEN", "t")
    monkeypatch.setenv("CANVAS_BASE_URL", "https://c")
    monkeypatch.setenv("CANVAS_COURSE_ID", "1")
    assert T.canvas_available()["available"] is True


# ---------------------------------------------------------------- write helpers

def test_create_page_payload_returns_ids_and_caches_slug(canvas):
    # Canvas's Page object carries `page_id` (not `id`) and its slug in `url`.
    canvas.reply["resp"] = _Resp({"page_id": 77, "url": "week-1"})
    out = T.create_page("Week 1", "<p>hi</p>", published=False)
    call = canvas.calls[0]
    assert call["method"] == "POST" and call["url"].endswith("/courses/42/pages")
    assert call["json"] == {"wiki_page": {"title": "Week 1", "body": "<p>hi</p>", "published": False}}
    assert out["canvas_id"] == 77 and out["slug"] == "week-1"
    cached = json.loads(T._INDEX_PATH.read_text())["pages"]["week-1"]
    assert cached == {"canvas_id": 77, "title": "Week 1", "published": False}


def test_create_page_api_error_is_passed_through_and_not_cached(canvas):
    canvas.reply["resp"] = _Resp(None, 422)
    canvas.reply["resp"].text = "bad"
    out = T.create_page("t", "b")
    assert out["status_code"] == 422 and "error" in out
    assert not T._INDEX_PATH.exists()


def test_update_page_payload(canvas):
    canvas.reply["resp"] = _Resp({"url": "week-1"})
    out = T.update_page("week-1", "New", "<p>x</p>")
    call = canvas.calls[0]
    assert call["method"] == "PUT" and call["url"].endswith("/courses/42/pages/week-1")
    assert call["json"]["wiki_page"] == {"title": "New", "body": "<p>x</p>", "published": True}
    assert out["success"] is True


def test_insert_module_item_payload_and_item_id(canvas):
    canvas.reply["resp"] = _Resp({"id": 555})
    out = T.insert_module_item(7, "Week 1", "week-1", position=3, published=False)
    call = canvas.calls[0]
    assert call["method"] == "POST" and call["url"].endswith("/courses/42/modules/7/items")
    assert call["json"]["module_item"] == {
        "title": "Week 1", "type": "Page", "page_url": "week-1", "position": 3, "published": False}
    assert out["module_item_id"] == 555


def test_update_module_item_published_only_sent_when_given(canvas):
    T.update_module_item(7, 8, "Renamed")
    assert canvas.calls[-1]["json"] == {"module_item": {"title": "Renamed"}}
    assert canvas.calls[-1]["method"] == "PUT" and canvas.calls[-1]["url"].endswith("/modules/7/items/8")
    T.update_module_item(7, 8, "Renamed", published=False)
    assert canvas.calls[-1]["json"] == {"module_item": {"title": "Renamed", "published": False}}


def test_renaming_a_hidden_quizs_item_sets_the_limit_on_the_quiz_first(monkeypatch):
    """L67: the rename saves the quiz, which assigned it to everyone."""
    sent, readable = [], [True]

    def request(method, endpoint, payload=None):
        if method == "PUT":
            sent.append((endpoint, payload))
            return {"success": True}
        if "/items/" in endpoint:
            return {"type": "Quiz", "content_id": 3}
        if "/quizzes/" in endpoint:
            return {"assignment_id": 9, "only_visible_to_overrides": False}
        return {"only_visible_to_overrides": True} if readable[0] else {"error": "no", "status_code": 500}
    monkeypatch.setattr(T, "CANVAS_API_TOKEN", "t")
    monkeypatch.setattr(T, "CANVAS_COURSE_ID", "42")
    monkeypatch.setattr(T, "_canvas_request", request)
    T.update_module_item(7, 8, "Renamed")
    assert sent == [("/courses/42/quizzes/3", {"quiz": {"only_visible_to_overrides": True}}),
                    ("/courses/42/modules/7/items/8", {"module_item": {"title": "Renamed"}})]
    sent.clear()
    readable[0] = False
    assert "error" in T.update_module_item(7, 8, "Renamed") and sent == []


# ---------------------------------------------------------------- reads

def test_fetch_modules_minimal_fields_and_caches_ids(canvas):
    canvas.reply["resp"] = _Resp([
        {"id": 1, "name": "Mod A", "published": True, "items_count": 4, "items": ["junk"]},
        {"id": 2, "name": "Mod B"},
    ])
    out = T.fetch_modules()
    assert out["count"] == 2
    assert out["modules"][0] == {"title": "Mod A", "canvas_id": 1, "published": True, "item_count": 4}
    assert out["modules"][1]["published"] is False
    idx = json.loads(T._INDEX_PATH.read_text())
    assert idx["modules"]["Mod A"]["canvas_id"] == 1


def test_fetch_module_items_drops_subheaders(canvas):
    canvas.reply["resp"] = _Resp([
        {"id": 1, "title": "H", "type": "ContextModuleSubHeader", "position": 1},
        {"id": 2, "title": "P", "type": "Page", "position": 2, "published": True},
    ])
    out = T.fetch_module_items(5)
    assert out["count"] == 1 and out["items"][0]["canvas_id"] == 2


def test_fetch_modules_api_error_passthrough(canvas):
    canvas.reply["resp"] = _Resp(None, 401)
    canvas.reply["resp"].text = "nope"
    assert T.fetch_modules()["status_code"] == 401


# ---------------------------------------------------------------- local index / ledger

def test_load_index_default_shape(canvas):
    idx = T._load_index()
    assert idx["course_id"] == "42" and idx["modules"] == {} and idx["change_ledger"] == {}


def test_record_canvas_write_appends_to_ledger(canvas):
    out = T.record_canvas_write("chg-1", "R1", "page", 9, "/bak/p.html")
    assert out == {"recorded": True, "change_id": "chg-1", "status": "applied"}
    T.record_canvas_write("chg-2", "R2", "module_item", 3, None, status="reverted")
    ledger = json.loads(T._INDEX_PATH.read_text())["change_ledger"]
    assert set(ledger) == {"chg-1", "chg-2"}
    assert ledger["chg-1"]["local_backup"] == "/bak/p.html" and ledger["chg-1"]["applied_at"]
    assert ledger["chg-2"]["status"] == "reverted"


def test_update_index_after_audit_preserves_known_canvas_ids(canvas):
    T.cache_module_id("Mod A", 11)
    T.update_index_after_audit(
        {"modules": [{"title": "Mod A", "position": 1, "published": True, "item_count": 3},
                     {"title": "Mod B", "position": 2, "published": False, "item_count": 0}]}, 88)
    idx = json.loads(T._INDEX_PATH.read_text())
    assert idx["last_audit_score"] == 88 and idx["last_audit"]
    assert idx["modules"]["Mod A"]["canvas_id"] == 11
    assert idx["modules"]["Mod B"]["canvas_id"] is None


def test_cache_page_slug_and_module_id(canvas):
    T.cache_page_slug("Intro", 5, "intro", True)
    T.cache_module_id("M", 6)
    T.cache_module_id("M", 7)  # overwrite keeps a single entry
    idx = json.loads(T._INDEX_PATH.read_text())
    assert idx["pages"]["intro"]["canvas_id"] == 5
    assert idx["modules"]["M"]["canvas_id"] == 7


# ---------------------------------------------------------------- local file tools

def test_write_local_file_backs_up_existing(tmp_path):
    p = tmp_path / "page.html"
    first = T.write_local_file(str(p), "one")
    assert first["success"] and first["backup"] is None
    second = T.write_local_file(str(p), "two ✓")
    assert p.read_text(encoding="utf-8") == "two ✓"
    assert Path(second["backup"]).read_text() == "one"
    assert second["bytes_written"] == len("two ✓".encode("utf-8"))


def test_read_local_file(tmp_path):
    p = tmp_path / "a.txt"
    p.write_text("hello", encoding="utf-8")
    assert T.read_local_file(str(p)) == "hello"
    assert T.read_local_file(str(tmp_path / "nope")).startswith("ERROR: File not found")


@pytest.mark.parametrize("answer,approved", [("yes", True), ("Y", True), (" YES ", True),
                                             ("no", False), ("", False), ("maybe", False)])
def test_request_confirmation_gate(monkeypatch, capsys, answer, approved):
    monkeypatch.setattr("builtins.input", lambda prompt="": answer)
    out = T.request_confirmation("rename", "page", "old", "new")
    assert out == {"approved": approved}
    shown = capsys.readouterr().out
    assert "PROPOSED CANVAS CHANGE" in shown and "old" in shown and "new" in shown
    assert ("rejected" in shown) is (not approved)

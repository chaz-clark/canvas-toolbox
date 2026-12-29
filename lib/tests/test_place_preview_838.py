"""#838: canvas_shell_create --place previews each module (will add / already in),
by the same check --apply uses, so the dry run is also the read-back; and a title two
items share stops it, as --publish does."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import canvas_shell_create as sc  # noqa: E402


class FakeCanvas:
    """Quizzes by title, and each module's quiz ids; placing adds to a module."""

    def __init__(self):
        self.quizzes = [{"id": 5, "title": "Quiz 5 (fake)"}, {"id": 6, "title": "Twin (fake)"},
                        {"id": 7, "title": "Twin (fake)"}]
        self.modules = {"26": [5], "27": [], "28": []}
        self.unreadable: set = set()
        self.posts: list = []

    def get_all(self, endpoint):
        if endpoint.endswith("/quizzes"):
            return list(self.quizzes)
        mid = endpoint.split("/modules/")[1].split("/")[0]
        if mid in self.unreadable:
            raise sc.ReadFailed(endpoint, 503)
        return [{"type": "Quiz", "content_id": c} for c in self.modules[mid]]

    def post(self, endpoint, form):
        self.posts.append(endpoint)
        mid = endpoint.split("/modules/")[1].split("/")[0]
        self.modules[mid].append(5)
        return {"id": 1}, ""


@pytest.fixture
def canvas(monkeypatch):
    f = FakeCanvas()
    monkeypatch.setattr(sc, "_get_all", f.get_all)
    monkeypatch.setattr(sc, "_post", f.post)
    monkeypatch.setattr(sc, "CANVAS_API_TOKEN", "t")
    monkeypatch.setattr(sc, "CANVAS_BASE_URL", "https://c.invalid")
    monkeypatch.setattr(sc.guard, "enforce", lambda **k: None)
    return f


def _place(monkeypatch, capsys, title, *extra):
    argv = ["canvas_shell_create.py", "--course-id", "29", "--place", "quiz", "--title", title]
    for m in ("26", "27", "28"):
        argv += ["--module-id", m]
    monkeypatch.setattr(sys, "argv", argv + list(extra))
    capsys.readouterr()
    rc = sc.main()
    return rc, capsys.readouterr().out


def test_the_preview_says_per_module_what_apply_would_do(canvas, monkeypatch, capsys):
    rc, out = _place(monkeypatch, capsys, "Quiz 5 (fake)")
    assert rc == 0 and canvas.posts == []
    assert "already in module 26" in out
    assert "will add to module 27" in out and "will add to module 28" in out
    assert "--apply would make 2 placement(s)." in out


def test_the_preview_after_apply_is_the_read_back(canvas, monkeypatch, capsys):
    rc, _ = _place(monkeypatch, capsys, "Quiz 5 (fake)", "--apply")
    assert rc == 0 and len(canvas.posts) == 2
    rc, out = _place(monkeypatch, capsys, "Quiz 5 (fake)")
    assert rc == 0 and out.count("already in module") == 3
    assert "--apply would make 0 placement(s)." in out and "Re-run with --apply" not in out


@pytest.mark.parametrize("apply", [[], ["--apply"]])
def test_a_title_two_items_share_stops_it(canvas, monkeypatch, capsys, apply):
    rc, out = _place(monkeypatch, capsys, "Twin (fake)", *apply)
    assert rc == 1 and canvas.posts == []
    assert "2 quizzes are titled 'Twin (fake)' (6, 7)" in out
    assert "Nothing was placed" in out


def test_a_module_the_preview_cant_check_makes_it_incomplete(canvas, monkeypatch, capsys):
    canvas.unreadable.add("27")
    rc, out = _place(monkeypatch, capsys, "Quiz 5 (fake)")
    assert rc == 3 and canvas.posts == []
    assert "couldn't check module 27" in out and "will add to module 28" in out
    assert "isn't complete" in out


def test_a_module_named_twice_is_counted_once(canvas, monkeypatch, capsys):
    rc, out = _place(monkeypatch, capsys, "Quiz 5 (fake)", "--module-id", "27")
    assert out.count("will add to module 27") == 1
    assert "--apply would make 2 placement(s)." in out


# --- where in the module (#1114) -----------------------------------------------------

@pytest.fixture
def module(monkeypatch, canvas):
    """Module 27 with three items, numbered with gaps as Canvas leaves them."""
    items = [{"type": "Page", "page_url": f"p{n}", "title": f"Fake {n}", "position": p} for n, p in ((1, 1), (2, 4), (3, 9))]
    quizzes = canvas.quizzes
    monkeypatch.setattr(sc, "_get_all", lambda e: list(quizzes) if e.endswith("/quizzes") else [dict(i) for i in items])

    def post(endpoint, form):
        new = dict(form["module_item"])
        canvas.posts.append((endpoint, new))
        if endpoint.endswith("/quizzes"):
            return {"id": 5}, ""
        at = canvas.lands or new.get("position", 99)
        for i in items:
            i["position"] += i["position"] >= at
        items.append({**new, "position": at})
        items.sort(key=lambda i: i["position"])
        return {"id": 1}, ""
    canvas.lands = None
    monkeypatch.setattr(sc, "_post", post)
    return items


def _one(monkeypatch, capsys, *extra):
    monkeypatch.setattr(sys, "argv", ["canvas_shell_create.py", "--course-id", "29", *extra])
    capsys.readouterr()
    rc = sc.main()
    return rc, capsys.readouterr().out


PLACE = ("--place", "quiz", "--title", "Quiz 5 (fake)", "--module-id", "27")


def test_an_item_is_placed_where_asked_the_first_time(module, canvas, monkeypatch, capsys):
    rc, out = _one(monkeypatch, capsys, *PLACE, "--position", "2")
    assert rc == 0 and canvas.posts == [] and "at position 2, after 'Fake 1' and before 'Fake 2'" in out
    rc, out = _one(monkeypatch, capsys, *PLACE, "--position", "2", "--apply")
    assert rc == 0 and "added to module 27 at position 2" in out
    assert [i["title"] for i in module] == ["Fake 1", "Quiz 5 (fake)", "Fake 2", "Fake 3"]


def test_the_place_after_the_last_item_works(module, monkeypatch, capsys):
    assert _one(monkeypatch, capsys, *PLACE, "--position", "4", "--apply")[0] == 0
    assert module[-1]["title"] == "Quiz 5 (fake)"


@pytest.mark.parametrize("apply", [[], ["--apply"]])
def test_a_place_the_module_doesnt_have_adds_nothing(module, canvas, monkeypatch, capsys, apply):
    rc, out = _one(monkeypatch, capsys, *PLACE, "--position", "6", *apply)
    assert rc in (1, 2) and canvas.posts == [] and "position 1 to 4, not 6" in out


def test_landing_elsewhere_is_said_and_isnt_success(module, canvas, monkeypatch, capsys):
    canvas.lands = 50
    rc, out = _one(monkeypatch, capsys, *PLACE, "--position", "1", "--apply")
    assert rc == 1 and "shows it at position 4, not 1" in out


@pytest.mark.parametrize("extra", [("--position", "0"), ("--position", "2", "--module-id", "28")])
def test_a_position_is_for_one_module(module, canvas, monkeypatch, capsys, extra):
    rc, out = _one(monkeypatch, capsys, *PLACE, *extra)
    assert rc == 2 and canvas.posts == [] and "exactly one --module-id" in out


@pytest.mark.parametrize("position, code, created", [("2", 0, True), ("9", 2, False)])
def test_a_new_item_isnt_created_when_its_place_doesnt_exist(module, canvas, monkeypatch, capsys, tmp_path, position, code, created):
    draft = tmp_path / "d.json"
    draft.write_text('{"kind": "quiz", "title": "New (fake)"}')
    made = []
    monkeypatch.setattr(sc, "create_shell", lambda c, d: (made.append(d) or {"id": 5}, ""))
    rc, out = _one(monkeypatch, capsys, "--draft", str(draft), "--module-id", "27", "--position", position, "--apply")
    assert rc == code and bool(made) is created
    assert ("New (fake)" == module[1]["title"]) is created

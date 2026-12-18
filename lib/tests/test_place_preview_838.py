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

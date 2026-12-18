"""#970: --draft for an item that already exists stops on a title two items share,
and with --module-id previews each module the way --place does (#838)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import canvas_shell_create as sc  # noqa: E402
from test_place_preview_838 import canvas  # noqa: E402,F401  (the #838 fake Canvas)


def _draft(monkeypatch, capsys, tmp_path, title, *extra):
    d = tmp_path / "d.json"
    d.write_text(json.dumps({"kind": "quiz", "title": title}))
    monkeypatch.setattr(sys, "argv", ["canvas_shell_create.py", "--course-id", "29",
                                      "--draft", str(d), *extra])
    capsys.readouterr()
    rc = sc.main()
    return rc, capsys.readouterr().out


@pytest.mark.parametrize("extra", [[], ["--apply"], ["--module-id", "27", "--apply"],
                                   ["--module-id", "27"]])
def test_a_title_two_items_share_stops_the_draft(canvas, monkeypatch, capsys, tmp_path, extra):
    rc, out = _draft(monkeypatch, capsys, tmp_path, "Twin (fake)", *extra)
    assert rc == 1 and canvas.posts == []
    assert "2 quizzes are titled 'Twin (fake)' (6, 7)" in out
    assert "Nothing was created or placed" in out


def test_an_existing_item_previews_each_module(canvas, monkeypatch, capsys, tmp_path):
    rc, out = _draft(monkeypatch, capsys, tmp_path, "Quiz 5 (fake)",
                     "--module-id", "26", "--module-id", "27", "--module-id", "27")
    assert rc == 0 and canvas.posts == [] and "PREVIEW" in out
    assert "already in module 26" in out and out.count("will add to module 27") == 1
    assert "--apply would make 1 placement(s)." in out


def test_an_existing_item_is_placed_on_apply(canvas, monkeypatch, capsys, tmp_path):
    rc, _ = _draft(monkeypatch, capsys, tmp_path, "Quiz 5 (fake)",
                   "--module-id", "26", "--module-id", "27", "--apply")
    assert rc == 0 and canvas.posts == ["/courses/29/modules/27/items"]

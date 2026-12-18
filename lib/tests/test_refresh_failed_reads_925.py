"""#925 (its "same pattern" item), #964: a refresh treats a Canvas read that fails as
a failure, never as "nothing there". A failed read of the module list used to look
like a course with no modules, and a failed read of one item like an item gone, so
the refresh's cleanup deleted their copies in the course folder though Canvas still
had them."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import canvas_sync  # noqa: E402
from test_module_settings_folder_956 import FakeCanvas, folder  # noqa: E402,F401

LAB = Path("canvas-copy/week-1-fake/lab-1-fake.json")


def test_the_first_refresh_has_the_lab(folder):
    assert LAB.exists()


def test_a_module_list_canvas_wont_give_stops_the_refresh_and_removes_nothing(folder, capsys):
    before = LAB.read_text()
    folder.refuse.add("/courses/29/modules")
    with pytest.raises(SystemExit) as e:
        canvas_sync.cmd_init()
    out = capsys.readouterr().out
    assert e.value.code == 2 and "didn't give the course's modules (HTTP 403)" in out
    assert LAB.read_text() == before
    assert str(LAB) in json.loads(Path(".canvas/index.json").read_text())["files"]


def test_an_item_canvas_wont_give_keeps_its_copy(folder, capsys):
    before = LAB.read_text()
    folder.refuse.add("/courses/29/assignments/7")
    capsys.readouterr()
    canvas_sync.cmd_init()
    out = capsys.readouterr().out
    assert LAB.read_text() == before  # kept, not removed
    index = json.loads(Path(".canvas/index.json").read_text())
    assert str(LAB) in index["files"]  # still tracked
    assert "Canvas didn't give 1 item" in out and str(LAB) in out
    canvas_sync.cmd_status()
    assert "Nothing to update" in capsys.readouterr().out


def test_an_item_back_in_reach_is_refreshed_as_usual(folder):
    folder.refuse.add("/courses/29/assignments/7")
    canvas_sync.cmd_init()
    folder.refuse.clear()
    canvas_sync.cmd_init()
    assert json.loads(LAB.read_text())["name"] == "Lab 1 (fake)"

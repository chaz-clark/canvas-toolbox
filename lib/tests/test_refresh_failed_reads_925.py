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
    assert e.value.code == 2 and "didn't give me the course's modules (HTTP 403)" in out
    assert "isn't allowed to read this course" in out and "try again" not in out
    assert LAB.read_text() == before
    assert str(LAB) in json.loads(Path(".canvas/index.json").read_text())["files"]
    canvas_sync.cmd_status()  # nothing else was rewritten either (_course.json, syllabus)
    assert "Nothing to update" in capsys.readouterr().out


def test_an_item_canvas_wont_give_keeps_its_copy(folder, capsys):
    before = LAB.read_text()
    folder.refuse.add("/courses/29/assignments/7")
    capsys.readouterr()
    canvas_sync.cmd_init()
    out = capsys.readouterr().out
    assert LAB.read_text() == before  # kept, not removed
    index = json.loads(Path(".canvas/index.json").read_text())
    assert str(LAB) in index["files"]  # still tracked
    assert "Canvas didn't give 1 item(s), so their copies" in out and str(LAB) in out
    canvas_sync.cmd_status()
    assert "Nothing to update" in capsys.readouterr().out


def test_an_item_back_in_reach_is_refreshed_as_usual(folder):
    folder.refuse.add("/courses/29/assignments/7")
    canvas_sync.cmd_init()
    folder.refuse.clear()
    canvas_sync.cmd_init()
    assert json.loads(LAB.read_text())["name"] == "Lab 1 (fake)"


def _wrap(folder, monkeypatch, serve=None, drop=()):
    """The fake Canvas, plus a few reads it serves (`serve`) or drops (`drop`)."""
    def http(method, url, **kw):
        path = url.split("/api/v1", 1)[1].split("?", 1)[0]
        if method == "GET" and path in drop:
            raise canvas_sync._cr.requests.ConnectionError("dropped")
        if method == "GET" and serve and path in serve:
            return _R(200, serve[path])
        return folder(method, url, **kw)
    monkeypatch.setattr(canvas_sync, "_http", http)


class _R:
    def __init__(self, status, body):
        self.status_code, self.body, self.headers = status, body, {}
        self.text = json.dumps(body)

    def json(self):
        return self.body


def test_a_dropped_connection_on_the_module_list_stops_without_a_traceback(folder, monkeypatch, capsys):
    _wrap(folder, monkeypatch, drop={"/courses/29/modules"})
    with pytest.raises(SystemExit) as e:
        canvas_sync.cmd_init()
    out = capsys.readouterr().out
    assert e.value.code == 2 and "(HTTP" not in out and "try again in a minute" in out
    assert LAB.exists()


def test_a_large_module_whose_items_canvas_wont_give_stops_and_removes_nothing(folder, capsys):
    folder.omit_items = True
    folder.refuse.add("/courses/29/modules/26/items")
    with pytest.raises(SystemExit) as e:
        canvas_sync.cmd_init()
    assert e.value.code == 2 and "Week 1 (fake)" in capsys.readouterr().out
    assert LAB.exists() and Path("course-text/week-1-fake/lab-1-fake.md").exists()
    canvas_sync.cmd_status()
    assert "Nothing to update" in capsys.readouterr().out


def test_a_dropped_connection_on_one_item_keeps_its_copy(folder, monkeypatch, capsys):
    before = LAB.read_text()
    _wrap(folder, monkeypatch, drop={"/courses/29/assignments/7"})
    canvas_sync.cmd_init()
    assert LAB.read_text() == before and str(LAB) in capsys.readouterr().out
    assert Path("course-text/week-1-fake/lab-1-fake.md").exists()


def test_a_kept_item_keeps_its_dates_in_the_index(folder, monkeypatch):
    folder.refuse.add("/courses/29/assignments/7")
    canvas_sync.cmd_init()
    index = json.loads(Path(".canvas/index.json").read_text())
    lab = next(i for m in index["modules"] for i in m["items"] if i["title"] == "Lab 1 (fake)")
    assert lab["filepath"] == str(LAB) and "due_at" in lab


def test_an_item_renamed_in_canvas_while_unread_keeps_its_old_copy(folder, capsys):
    folder.mods[26]["items"][1]["title"] = "Lab 1 renamed (fake)"
    folder.refuse.add("/courses/29/assignments/7")
    canvas_sync.cmd_init()
    assert LAB.exists() and str(LAB) in json.loads(Path(".canvas/index.json").read_text())["files"]
    assert "kept as they were" in capsys.readouterr().out


def test_a_page_canvas_wont_give_keeps_its_copy_and_address(folder, monkeypatch, capsys):
    folder.mods[26]["items"][0]["page_url"] = "reading-fake"
    page = {"/courses/29/pages/reading-fake": {"url": "reading-fake", "body": "<p>Read</p>"}}
    _wrap(folder, monkeypatch, serve=page)
    canvas_sync.cmd_init()
    html = Path("canvas-copy/week-1-fake/reading-fake.html")
    assert html.read_text() == "<p>Read</p>"
    folder.refuse.add("/courses/29/pages/reading-fake")
    _wrap(folder, monkeypatch)
    canvas_sync.cmd_init()
    assert html.read_text() == "<p>Read</p>"
    mod = json.loads(Path("canvas-copy/week-1-fake/_module.json").read_text())
    reading = next(i for i in mod["items"] if i["title"] == "Reading (fake)")
    assert reading["filename"] == "reading-fake.html" and reading["page_url"] == "reading-fake"


def test_a_new_item_canvas_wont_give_isnt_called_kept(folder, capsys):
    folder.mods[27]["items"].append({"id": 60, "type": "Assignment", "title": "Lab 2 (fake)",
                                     "position": 1, "content_id": 70})
    folder.refuse.add("/courses/29/assignments/70")
    capsys.readouterr()
    canvas_sync.cmd_init()
    out = capsys.readouterr().out
    assert "no copy of yet" in out and "lab-2-fake.json" in out and "kept as they were" not in out


def test_a_folder_two_modules_shared_never_mixes_their_items(folder, capsys, monkeypatch):
    """#961: before 3.2.22 both labs were one file, the second's. When Canvas doesn't give the
    second on the refresh that splits them, its record isn't put on the first's file."""
    real = folder.__call__

    def with_twin(method, url, **kw):
        if method == "GET" and "/assignments/9" in url and "/courses/29/assignments/9" not in folder.refuse:
            r = real(method, url.replace("/assignments/9", "/assignments/7"), **kw)
            r.body.update(id=9, description="<p>Twin</p>")
            return r
        return real(method, url, **kw)
    monkeypatch.setattr(canvas_sync, "_http", with_twin)
    folder.mods[28] = {**folder.mods[27], "id": 28, "name": "Week 1 (fake)!", "position": 3, "items": [
        {"id": 60, "type": "Assignment", "title": "Lab 1 (fake)", "position": 1, "content_id": 9,
         "completion_requirement": None, "content_details": {"points_possible": 10.0}}]}
    with monkeypatch.context() as old:
        old.setattr(canvas_sync, "_module_slugs", lambda mods, prior: {
            m["id"]: canvas_sync._slug(m["name"]) for m in mods})
        canvas_sync.cmd_init()
    assert "Twin" in LAB.read_text()
    index = json.loads(Path(".canvas/index.json").read_text())
    for m in index["modules"]:  # older versions kept no settings for modules sharing a folder
        if m["canvas_id"] in (26, 28):
            m.pop("settings", None)
    Path(".canvas/index.json").write_text(json.dumps(index))
    folder.refuse.add("/courses/29/assignments/9")
    canvas_sync.cmd_init()
    entry = json.loads(Path(".canvas/index.json").read_text())["files"][str(LAB)]
    assert entry["canvas_id"] == 7 and "Twin" not in LAB.read_text()
    folder.refuse.clear()
    canvas_sync.cmd_init()
    assert "Twin" in Path("canvas-copy/week-1-fake-2/lab-1-fake.json").read_text()
    assert "Twin" not in LAB.read_text()

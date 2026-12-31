"""#864: a Blueprint update must not get ahead of unsent Master pages."""
import json
import sys
from pathlib import Path

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import pytest  # noqa: E402

import blueprint_sync as bs  # noqa: E402
from _sync_state import _file_hash  # noqa: E402


def _folder(tmp_path, monkeypatch, waiting):
    monkeypatch.chdir(tmp_path)
    Path(".canvas").mkdir()
    page = Path("course/mod-1/page.html")
    page.parent.mkdir(parents=True)
    page.write_text("<p>edited</p>")
    (Path("course/mod-1/_module.json")).write_text(json.dumps({"title": "Mod 1", "items": []}))
    (Path("blueprint_course/mod-1")).mkdir(parents=True)
    (Path("blueprint_course/mod-1/_module.json")).write_text(json.dumps({"title": "Mod 1", "items": []}))
    (Path(".canvas/index.json")).write_text(json.dumps({"files": {
        str(page): {"type": "Page", "title": "Page", "module_slug": "mod-1",
                    "hash": "stale" if waiting else _file_hash(page)}
    }}))
    (Path(".canvas/blueprint_index.json")).write_text(json.dumps({"mappings": {
        str(page): {"type": "Page", "blueprint_page_url": "page"}
    }}))
    monkeypatch.setattr(bs, "MASTER_INDEX", Path(".canvas/index.json"))
    monkeypatch.setattr(bs, "BLUEPRINT_INDEX", Path(".canvas/blueprint_index.json"))


def test_update_stops_before_sending_waiting_page(monkeypatch, tmp_path, capsys):
    _folder(tmp_path, monkeypatch, True)
    calls = []
    monkeypatch.setattr(bs, "_check_env", lambda: None)
    monkeypatch.setattr(bs, "_get", lambda *a, **k: calls.append(a))
    monkeypatch.setattr(bs, "_put", lambda *a, **k: calls.append(a))
    with pytest.raises(SystemExit) as e:
        bs.cmd_push()
    assert e.value.code == 1 and not calls
    out = capsys.readouterr().out
    assert "1 page has changes not yet sent to the Master course" in out
    assert "Nothing was sent to the Blueprint." in out


def test_status_preview_names_waiting_master_page(monkeypatch, tmp_path, capsys):
    _folder(tmp_path, monkeypatch, True)
    monkeypatch.setattr(bs, "MASTER_INDEX", Path(".canvas/index.json"))
    monkeypatch.setattr(bs, "BLUEPRINT_INDEX", Path(".canvas/blueprint_index.json"))
    bs.cmd_status()
    assert "1 page has changes not yet sent to the Master course" in capsys.readouterr().out


def test_update_passes_guard_when_page_has_no_waiting_changes(monkeypatch, tmp_path):
    _folder(tmp_path, monkeypatch, False)
    monkeypatch.setattr(bs, "_check_env", lambda: None)
    class ReachedCanvas(Exception):
        pass
    monkeypatch.setattr(bs, "_get", lambda *a, **k: (_ for _ in ()).throw(ReachedCanvas()))
    with pytest.raises(ReachedCanvas):
        bs.cmd_push()


@pytest.mark.parametrize("key", ["homepage", "syllabus"])
def test_a_waiting_home_page_or_syllabus_counts(monkeypatch, tmp_path, key):
    _folder(tmp_path, monkeypatch, False)
    special = Path(f"course/{key}.html")
    special.write_text("<p>edited (fake)</p>")
    master = json.loads(Path(".canvas/index.json").read_text())
    master[key] = {"filepath": str(special), "hash": "stale"}
    blueprint = json.loads(Path(".canvas/blueprint_index.json").read_text())
    blueprint["homepage"] = {"page_url": "home"}
    assert bs._waiting_in_master(master, blueprint) == [str(special)]


@pytest.mark.parametrize("waiting, said", [
    (["a.html"], "1 page has"), (["a.html", "b.html"], "2 pages have"),
    (["s.html"], "The syllabus has"), (["s.html", "a.html"], "1 page and the syllabus have"),
    (["e.json"], "1 assignment has"),
    (["a.html", "e.json", "q.json", "r.json"], "1 page, 1 assignment and 2 quizzes have")])
def test_the_syllabus_isnt_called_a_page(capsys, waiting, said):
    bs._say_waiting(waiting, {"syllabus": {"filepath": "s.html"}, "files": {
        "e.json": {"type": "Assignment"}, "q.json": {"type": "Quiz"}, "r.json": {"type": "Quiz"}}})
    assert capsys.readouterr().out.startswith(said + " changes not yet sent")


def test_a_waiting_page_the_blueprint_doesnt_have_yet_counts(monkeypatch, tmp_path):
    """Its module may have been added in the Blueprint since the last refresh."""
    _folder(tmp_path, monkeypatch, True)
    master = json.loads(Path(".canvas/index.json").read_text())
    assert bs._waiting_in_master(master, {"mappings": {}}) == ["course/mod-1/page.html"]


@pytest.mark.parametrize("kind, mapped, counts", [
    ("Assignment", True, True), ("Quiz", True, True), ("Discussion", True, True),
    ("NewQuiz", True, False), ("Assignment", False, False)])
def test_waiting_work_the_update_would_send_counts(monkeypatch, tmp_path, kind, mapped, counts):
    """A New Quiz, or work the Blueprint doesn't have yet, isn't sent, so it doesn't stop one."""
    _folder(tmp_path, monkeypatch, False)
    essay = Path("course/mod-1/essay.json")
    essay.write_text("{}")
    master = json.loads(Path(".canvas/index.json").read_text())
    master["files"][str(essay)] = {"type": kind, "title": "Essay (fake)", "hash": "stale"}
    waiting = bs._waiting_in_master(master, {"mappings": {str(essay): {}} if mapped else {}})
    assert waiting == ([str(essay)] if counts else [])

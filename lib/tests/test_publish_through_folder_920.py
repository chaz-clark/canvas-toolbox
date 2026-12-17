"""#920: publishing an item goes through the course folder when it tracks the item.

  folder   the item is marked published in the course folder ("published": true in
           its file; a page's index entry gets a mark the update sends and clears),
           then sent with the course's update (#646 checks apply)
  unsent   changes in the course folder Canvas doesn't have stop it
  undo     a mark the update didn't send is taken off again
  direct   only for what the course folder doesn't track
"""
import json
import sys
from pathlib import Path

import pytest

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import _sync_state  # noqa: E402
import canvas_shell_create as sc  # noqa: E402
import canvas_sync  # noqa: E402
from test_canvas_shell_create import _run_publish  # noqa: E402

LAB = "canvas-copy/week-1/lab-3-fake.json"
PAGE = "canvas-copy/week-1/week-3-fake.html"


def _course_folder(root: Path) -> None:
    (root / ".canvas").mkdir()
    (root / "canvas-copy" / "week-1").mkdir(parents=True)
    (root / LAB).write_text(json.dumps({"name": "Lab 3 (fake)", "published": False},
                                       indent=2), encoding="utf-8")
    (root / PAGE).write_text("<p>Fake week 3</p>", encoding="utf-8")
    index = {"course": {"canvas_id": 1}, "files": {
        LAB: {"canvas_id": 9, "type": "Assignment", "hash": _sync_state._file_hash(root / LAB),
              "published": False, "canvas_hash": "fake"},
        PAGE: {"canvas_id": 4, "type": "Page", "page_url": "week-3-fake",
               "hash": _sync_state._file_hash(root / PAGE), "published": False,
               "canvas_hash": "fake"},
        "canvas-copy/week-1/quiz-fake.json": {"canvas_id": 12, "type": "NewQuiz"},
    }}
    (root / ".canvas" / "index.json").write_text(json.dumps(index), encoding="utf-8")


def _index(root):
    return json.loads((root / ".canvas" / "index.json").read_text(encoding="utf-8"))


def _fake_update(root, sent, lands=True):
    """canvas_sync --update <file>, as far as the course folder sees it. `lands`: True,
    False, or a set of the files that land."""
    def run(cmd, cwd, check):
        f = cmd[cmd.index("--update") + 1]
        sent.append((f, cwd, cmd[cmd.index("--summary") + 1]))
        if lands is True or (isinstance(lands, set) and f in lands):
            index = _index(root)
            meta = index["files"][f]
            meta["hash"] = _sync_state._file_hash(root / f)
            if meta.pop("publish", None):
                meta["published"] = True
            elif f.endswith(".json"):
                meta["published"] = json.loads((root / f).read_text())["published"]
            (root / ".canvas" / "index.json").write_text(json.dumps(index), encoding="utf-8")
        return type("R", (), {"returncode": 0})()
    return run


def test_the_course_folder_copies_of_an_item(tmp_path):
    _course_folder(tmp_path)
    assert sc.folder_copies(tmp_path, "assignment", {"id": 9}) == [LAB]
    assert sc.folder_copies(tmp_path, "page", {"url": "week-3-fake"}) == [PAGE]
    assert sc.folder_copies(tmp_path, "assignment", {"id": 12}) == []  # a New Quiz
    assert sc.folder_copies(tmp_path, "page", {"url": None}) == []


@pytest.mark.parametrize("kind,title,item,copy", [
    ("assignment", "Lab 3 (fake)", {"id": 9, "published": False}, LAB),
    ("page", "Week 3 (fake)", {"url": "week-3-fake", "published": False}, PAGE),
])
def test_publishing_goes_through_the_course_folder(tmp_path, monkeypatch, capsys,
                                                   kind, title, item, copy):
    _course_folder(tmp_path)
    monkeypatch.setenv("CANVAS_COURSE_ID", "1")
    sent: list = []
    monkeypatch.setattr(sc.subprocess, "run", _fake_update(tmp_path, sent))
    rc, puts = _run_publish(monkeypatch, ["--publish", kind, "--title", title, "--apply"],
                            matches=[item], cwd=tmp_path)
    assert rc == 0 and puts == []  # nothing sent straight to Canvas
    assert sent == [(copy, tmp_path.resolve(), f"Published the {kind}")]
    meta = _index(tmp_path)["files"][copy]
    if kind == "assignment":
        assert json.loads((tmp_path / LAB).read_text())["published"] is True
    else:
        assert meta["published"] is True and "publish" not in meta
    assert "the course folder records it" in capsys.readouterr().out


def test_a_preview_marks_nothing(tmp_path, monkeypatch, capsys):
    _course_folder(tmp_path)
    monkeypatch.setenv("CANVAS_COURSE_ID", "1")
    monkeypatch.setattr(sc.subprocess, "run", lambda *a, **k: pytest.fail("sent"))
    before = (tmp_path / LAB).read_bytes(), _index(tmp_path)
    rc, puts = _run_publish(monkeypatch, ["--publish", "assignment", "--title", "Lab 3 (fake)"],
                            matches=[{"id": 9, "published": False}], cwd=tmp_path)
    assert rc == 0 and puts == []
    assert ((tmp_path / LAB).read_bytes(), _index(tmp_path)) == before
    assert "goes through the course folder" in capsys.readouterr().out


def test_unsent_changes_in_the_course_folder_stop_it(tmp_path, monkeypatch, capsys):
    _course_folder(tmp_path)
    monkeypatch.setenv("CANVAS_COURSE_ID", "1")
    (tmp_path / PAGE).write_text("<p>Fake week 3, edited, not sent</p>", encoding="utf-8")
    monkeypatch.setattr(sc.subprocess, "run", lambda *a, **k: pytest.fail("sent"))
    rc, puts = _run_publish(monkeypatch, ["--publish", "page", "--title", "Week 3 (fake)",
                                          "--apply"],
                            matches=[{"url": "week-3-fake", "published": False}], cwd=tmp_path)
    assert rc == 1 and puts == []
    assert "Nothing was published" in capsys.readouterr().out
    assert "publish" not in _index(tmp_path)["files"][PAGE]


@pytest.mark.parametrize("kind,title,item", [
    ("assignment", "Lab 3 (fake)", {"id": 9, "published": False}),
    ("page", "Week 3 (fake)", {"url": "week-3-fake", "published": False}),
])
def test_a_mark_the_update_didnt_send_is_taken_off(tmp_path, monkeypatch, capsys,
                                                   kind, title, item):
    """Left alone (changed in Canvas since the refresh): no later update publishes it."""
    _course_folder(tmp_path)
    monkeypatch.setenv("CANVAS_COURSE_ID", "1")
    before = (tmp_path / LAB).read_bytes()
    monkeypatch.setattr(sc.subprocess, "run", _fake_update(tmp_path, [], lands=False))
    rc, puts = _run_publish(monkeypatch, ["--publish", kind, "--title", title, "--apply"],
                            matches=[item], back_published=False, cwd=tmp_path)
    assert rc == 1 and puts == []
    assert (tmp_path / LAB).read_bytes() == before
    assert "publish" not in _index(tmp_path)["files"][PAGE]
    monkeypatch.chdir(tmp_path)
    assert _sync_state.pending_changes(_index(tmp_path))["changed"] == []
    assert "taken off again" in capsys.readouterr().out


def test_what_the_course_folder_doesnt_have_is_published_directly(tmp_path, monkeypatch, capsys):
    _course_folder(tmp_path)
    monkeypatch.setenv("CANVAS_COURSE_ID", "1")
    monkeypatch.setattr(sc.subprocess, "run", lambda *a, **k: pytest.fail("sent"))
    rc, puts = _run_publish(monkeypatch, ["--publish", "assignment", "--title", "Quiz (fake)",
                                          "--apply"],
                            matches=[{"id": 12, "published": False,
                                      "submission_types": ["external_tool"]}], cwd=tmp_path)
    assert rc == 0 and puts == [("/courses/1/assignments/12", {"assignment[published]": "true"})]
    assert "a New Quiz is published on its assignment" in capsys.readouterr().out


def test_the_update_sends_a_page_marked_to_publish(tmp_path, monkeypatch):
    _course_folder(tmp_path)
    monkeypatch.chdir(tmp_path)
    index = _index(tmp_path)
    assert _sync_state.pending_changes(index)["changed"] == []
    index["files"][PAGE]["publish"] = True
    assert [f for f, _ in _sync_state.pending_changes(index)["changed"]] == [PAGE]
    sent = []
    monkeypatch.setattr(canvas_sync, "_put", lambda ep, payload: sent.append(payload) or {})
    assert canvas_sync._push_page(Path(PAGE), index["files"][PAGE])
    assert sent == [{"wiki_page": {"body": "<p>Fake week 3</p>", "published": True}}]


def test_an_update_publishes_an_unchanged_page_a_build_could_have_made(
        tmp_path, monkeypatch, capsys):
    """Found on a local Canvas: a simple page's HTML is exactly what a build makes from
    its course text, so the check for pages an old build stripped (#856) took it for one
    and didn't send it. A page sent only to publish it, its file unchanged, is sent."""
    monkeypatch.chdir(tmp_path)
    page = Path("canvas-copy/week-1/week-3-fake.html")
    md = Path("course-text/week-1/week-3-fake.md")
    page.parent.mkdir(parents=True)
    md.parent.mkdir(parents=True)
    md.write_text("---\ntitle: Week 3 (fake)\n---\n\nFake week 3\n", encoding="utf-8")
    page.write_text(canvas_sync._md_to_html(md.read_text(encoding="utf-8")), encoding="utf-8")
    body = page.read_text(encoding="utf-8")
    Path(".canvas").mkdir()
    index = {"files": {str(page): {
        "canvas_id": 4, "type": "Page", "title": "Week 3 (fake)", "page_url": "week-3-fake",
        "hash": _sync_state._file_hash(page), "published": False, "publish": True,
        "markdown_path": str(md), "canvas_hash": canvas_sync._text_hash(body)}}}
    Path(".canvas/index.json").write_text(json.dumps(index), encoding="utf-8")
    for name, value in (("COURSE_DIR", Path("canvas-copy")), ("COURSE_SRC_DIR", Path("course-text")),
                        ("INDEX_PATH", Path(".canvas/index.json")),
                        ("CANVAS_BASE_URL", "https://c.invalid"), ("CANVAS_COURSE_ID", "29")):
        monkeypatch.setattr(canvas_sync, name, value)
    monkeypatch.setattr(canvas_sync, "_check_env", lambda: None)
    monkeypatch.setattr(canvas_sync, "_pull_page", lambda cid, url: body)
    sent = []
    monkeypatch.setattr(canvas_sync, "_put", lambda ep, payload: sent.append(payload) or {})
    canvas_sync.cmd_push(target=str(page), summary="Published the page")
    assert sent == [{"wiki_page": {"body": body, "published": True}}]
    meta = json.loads(Path(".canvas/index.json").read_text())["files"][str(page)]
    assert meta["published"] is True and "publish" not in meta


def _two_copies(root: Path) -> str:
    """The lab sits in a second module too: a second copy of the same item."""
    second = "canvas-copy/week-2/lab-3-fake.json"
    (root / second).parent.mkdir(parents=True)
    (root / second).write_bytes((root / LAB).read_bytes())
    index = _index(root)
    index["files"][second] = dict(index["files"][LAB])
    (root / ".canvas" / "index.json").write_text(json.dumps(index), encoding="utf-8")
    return second


def test_a_copy_the_update_didnt_send_is_recorded_as_canvas_shows_it(
        tmp_path, monkeypatch, capsys):
    """Copy 1 lands, copy 2 doesn't, Canvas shows the item published: Done, and copy 2
    is recorded as published, so a later update of it can't unpublish the item."""
    _course_folder(tmp_path)
    second = _two_copies(tmp_path)
    monkeypatch.setenv("CANVAS_COURSE_ID", "1")
    sent: list = []
    monkeypatch.setattr(sc.subprocess, "run", _fake_update(tmp_path, sent, lands={LAB}))
    rc, puts = _run_publish(monkeypatch, ["--publish", "assignment", "--title", "Lab 3 (fake)",
                                          "--apply"],
                            matches=[{"id": 9, "published": False}], cwd=tmp_path)
    assert rc == 0 and puts == [] and [s[0] for s in sent] == [LAB, second]
    for f in (LAB, second):
        assert json.loads((tmp_path / f).read_text())["published"] is True
        meta = _index(tmp_path)["files"][f]
        assert meta["hash"] == _sync_state._file_hash(tmp_path / f) and meta["published"]
    assert "Done" in capsys.readouterr().out


def test_an_unreadable_canvas_is_unsure_and_takes_the_marks_off(tmp_path, monkeypatch, capsys):
    _course_folder(tmp_path)
    monkeypatch.setenv("CANVAS_COURSE_ID", "1")
    before = (tmp_path / LAB).read_bytes()
    monkeypatch.setattr(sc.subprocess, "run", _fake_update(tmp_path, [], lands=False))
    rc, _ = _run_publish(monkeypatch, ["--publish", "assignment", "--title", "Lab 3 (fake)",
                                       "--apply"],
                         matches=[{"id": 9, "published": False}], back_published=None,
                         cwd=tmp_path)
    assert rc == 1 and "Unsure" in capsys.readouterr().out
    assert (tmp_path / LAB).read_bytes() == before


def test_an_interrupted_run_takes_the_marks_off(tmp_path, monkeypatch):
    _course_folder(tmp_path)
    monkeypatch.setenv("CANVAS_COURSE_ID", "1")
    before = (tmp_path / LAB).read_bytes()

    def interrupted(*a, **k):
        raise KeyboardInterrupt
    monkeypatch.setattr(sc.subprocess, "run", interrupted)
    with pytest.raises(KeyboardInterrupt):
        _run_publish(monkeypatch, ["--publish", "page", "--title", "Week 3 (fake)", "--apply"],
                     matches=[{"url": "week-3-fake", "published": False}], cwd=tmp_path)
    assert "publish" not in _index(tmp_path)["files"][PAGE]
    with pytest.raises(KeyboardInterrupt):
        _run_publish(monkeypatch, ["--publish", "assignment", "--title", "Lab 3 (fake)",
                                   "--apply"],
                     matches=[{"id": 9, "published": False}], cwd=tmp_path)
    assert (tmp_path / LAB).read_bytes() == before


def test_a_mark_left_by_a_killed_run_isnt_taken_for_unsent_changes(tmp_path, monkeypatch):
    _course_folder(tmp_path)
    data = json.loads((tmp_path / LAB).read_text())
    data["published"] = True
    (tmp_path / LAB).write_text(json.dumps(data, indent=2), encoding="utf-8")
    assert sc.unsent(tmp_path, "assignment", [LAB]) == []
    data["name"] = "Lab 3 (fake), edited"
    (tmp_path / LAB).write_text(json.dumps(data, indent=2), encoding="utf-8")
    assert sc.unsent(tmp_path, "assignment", [LAB]) == [LAB]


@pytest.mark.parametrize("change,said", [
    ("published in the folder", "unpublished in Canvas since the last refresh"),
    ("missing file", "missing from the course folder"),
    ("no Canvas version", "no record of Canvas's version"),
])
def test_what_would_send_the_wrong_thing_stops_it(tmp_path, monkeypatch, capsys, change, said):
    _course_folder(tmp_path)
    monkeypatch.setenv("CANVAS_COURSE_ID", "1")
    index = _index(tmp_path)
    if change == "published in the folder":
        index["files"][PAGE]["published"] = True
    elif change == "missing file":
        (tmp_path / PAGE).unlink()
    else:
        index["files"][PAGE].pop("canvas_hash")
    (tmp_path / ".canvas" / "index.json").write_text(json.dumps(index), encoding="utf-8")
    monkeypatch.setattr(sc.subprocess, "run", lambda *a, **k: pytest.fail("sent"))
    rc, puts = _run_publish(monkeypatch, ["--publish", "page", "--title", "Week 3 (fake)",
                                          "--apply"],
                            matches=[{"url": "week-3-fake", "published": False}], cwd=tmp_path)
    out = capsys.readouterr().out
    assert rc == 1 and puts == [] and said in out and "Nothing was published" in out


def test_a_course_folder_for_another_course_is_never_used(tmp_path, monkeypatch, capsys):
    _course_folder(tmp_path)
    index = _index(tmp_path)
    index["course"]["canvas_id"] = 2
    (tmp_path / ".canvas" / "index.json").write_text(json.dumps(index), encoding="utf-8")
    monkeypatch.setattr(sc.subprocess, "run", lambda *a, **k: pytest.fail("sent"))
    rc, puts = _run_publish(monkeypatch, ["--publish", "page", "--title", "Week 3 (fake)",
                                          "--apply"],
                            matches=[{"url": "week-3-fake", "published": False}], cwd=tmp_path)
    assert rc == 0 and puts == [("/courses/1/pages/week-3-fake", {"wiki_page[published]": "true"})]
    assert "for course 2" in capsys.readouterr().out


@pytest.mark.parametrize("kind,folder_type", [("quiz", "Quiz"), ("discussion", "Discussion")])
def test_a_classic_quiz_or_discussion_is_marked_in_its_file(tmp_path, kind, folder_type):
    _course_folder(tmp_path)
    f = f"canvas-copy/week-1/{kind}-fake.json"
    (tmp_path / f).write_text(json.dumps({"title": f"{kind} (fake)"}), encoding="utf-8")
    index = _index(tmp_path)
    index["files"][f] = {"canvas_id": 30, "type": folder_type, "canvas_hash": "fake",
                         "hash": _sync_state._file_hash(tmp_path / f)}
    (tmp_path / ".canvas" / "index.json").write_text(json.dumps(index), encoding="utf-8")
    assert sc.folder_copies(tmp_path, kind, {"id": 30}) == [f]
    sc.mark_published(tmp_path, kind, [f])
    assert json.loads((tmp_path / f).read_text())["published"] is True

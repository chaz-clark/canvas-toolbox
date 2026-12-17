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
    index = {"files": {
        LAB: {"canvas_id": 9, "type": "Assignment", "hash": _sync_state._file_hash(root / LAB),
              "published": False},
        PAGE: {"canvas_id": 4, "type": "Page", "page_url": "week-3-fake",
               "hash": _sync_state._file_hash(root / PAGE), "published": False},
        "canvas-copy/week-1/quiz-fake.json": {"canvas_id": 12, "type": "NewQuiz"},
    }}
    (root / ".canvas" / "index.json").write_text(json.dumps(index), encoding="utf-8")


def _index(root):
    return json.loads((root / ".canvas" / "index.json").read_text(encoding="utf-8"))


def _fake_update(root, sent, lands=True):
    """canvas_sync --update <file>, as far as the course folder sees it."""
    def run(cmd, cwd, check):
        f = cmd[cmd.index("--update") + 1]
        sent.append((f, cwd, cmd[cmd.index("--summary") + 1]))
        if lands:
            index = _index(root)
            meta = index["files"][f]
            meta["hash"] = _sync_state._file_hash(root / f)
            if meta.pop("publish", None):
                meta["published"] = True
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
    assert "Through the course folder" in capsys.readouterr().out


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

"""A full refresh cleans course_src/ Markdown too (#672).

Markdown a refresh wrote for an item that's gone from Canvas is moved aside to
.canvas/removed/ (kept: the instructor may have edited it). Markdown with no item in
the index that a refresh didn't write (made by hand) is listed, never touched, by the
refresh and by --status. Fake data only.
"""
import importlib.util
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
spec = importlib.util.spec_from_file_location("canvas_sync", TOOLS / "canvas_sync.py")
canvas_sync = importlib.util.module_from_spec(spec)
sys.modules["canvas_sync"] = canvas_sync
spec.loader.exec_module(canvas_sync)
_sync_state = sys.modules["_sync_state"]  # where the status helpers live (#806)


def _md(path: str, text: str = "# page (fake)\n") -> str:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return path


def test_markdown_of_a_removed_item_is_moved_aside_not_deleted(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    kept = _md("course_src/week-1/intro.md")
    gone = _md("course_src/week-1/old-page.md", "# old page, edited (fake)\n")
    moved = canvas_sync._move_aside_stale_markdown({kept, gone}, {kept})
    assert moved == [gone]
    assert Path(kept).is_file() and not Path(gone).exists()
    assert (Path(".canvas/removed") / gone).read_text() == "# old page, edited (fake)\n"


def test_a_page_already_gone_locally_is_skipped(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert canvas_sync._move_aside_stale_markdown({"course_src/w/none.md"}, set()) == []


def test_markdown_with_no_item_is_listed_not_touched(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    tracked = _md("course_src/week-1/intro.md")
    mine = _md("course_src/notes/my-plan.md")
    index = {"files": {"course/week-1/intro.html": {"markdown_path": tracked},
                       "course/week-1/link.json": {}}}
    assert canvas_sync._unindexed_markdown(index) == [mine]
    assert Path(mine).is_file()


def test_status_lists_markdown_with_no_item(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    html = Path("course/week-1/intro.html")
    html.parent.mkdir(parents=True)
    html.write_text("<p>intro</p>", encoding="utf-8")
    tracked = _md("course_src/week-1/intro.md")
    leftover = _md("course_src/week-1/old-page.md")
    index = {"files": {str(html): {"hash": canvas_sync._file_hash(html), "type": "Page",
                                   "markdown_path": tracked}}}
    monkeypatch.setattr(canvas_sync, "_load_index", lambda: index)
    monkeypatch.setattr(_sync_state, "_special_file_changes", lambda idx: [])
    canvas_sync.cmd_status()
    out = capsys.readouterr().out
    assert "No item in Canvas (1 Markdown file(s) in course_src/" in out
    assert f"?  {leftover}" in out
    assert "Everything up to date" in out


def test_status_says_nothing_extra_when_course_src_matches(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    html = Path("course/w/a.html")
    html.parent.mkdir(parents=True)
    html.write_text("<p>a</p>", encoding="utf-8")
    md = _md("course_src/w/a.md")
    index = {"files": {str(html): {"hash": canvas_sync._file_hash(html), "type": "Page",
                                   "markdown_path": md}}}
    monkeypatch.setattr(canvas_sync, "_load_index", lambda: index)
    monkeypatch.setattr(_sync_state, "_special_file_changes", lambda idx: [])
    canvas_sync.cmd_status()
    assert "No item in Canvas" not in capsys.readouterr().out

"""#856: a build rebuilds only pages whose Markdown was edited, and keeps what Canvas
holds around a page's text.

A build rebuilt every page from its Markdown, which can't hold the stylesheet link at
the top of a Canvas page or the page's wrapper <div>. So every page looked changed,
and saying yes to the update would have sent 74 pages without them. Fake data only.
"""
import importlib.util
import json
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
spec = importlib.util.spec_from_file_location("canvas_sync", TOOLS / "canvas_sync.py")
canvas_sync = importlib.util.module_from_spec(spec)
sys.modules["canvas_sync"] = canvas_sync
spec.loader.exec_module(canvas_sync)
_sync_state = sys.modules["_sync_state"]

LINK = ('<link rel="stylesheet" href="https://fake-uploads.example/account_1/'
        'fake_global_app.css">')
WRAP = '<div class="fake-theme fake-blue" id="fake-page">'
CANVAS = f"{LINK}\n{WRAP}\n<h2>Week 1 (fake)</h2>\n<p>Read chapter 1.</p>\n</div>"
PAGE = "canvas-copy/week-1/intro.html"


def _course(tmp_path, monkeypatch, html=CANVAS, record=False):
    monkeypatch.chdir(tmp_path)
    Path(PAGE).parent.mkdir(parents=True)
    Path(PAGE).write_text(html, encoding="utf-8")
    md = canvas_sync._html_to_md(html, title="Intro (fake)", canvas_id=1, page_url="intro")
    Path("course-text/week-1").mkdir(parents=True)
    Path("course-text/week-1/intro.md").write_text(md, encoding="utf-8")
    meta = {"type": "Page", "canvas_id": 1, "markdown_path": "course-text/week-1/intro.md",
            "hash": canvas_sync._file_hash(Path(PAGE))}
    if record:
        meta["markdown_hash"] = canvas_sync._md_body_hash(md)
    Path(".canvas").mkdir()
    Path(".canvas/index.json").write_text(json.dumps({"files": {PAGE: meta}}))


def _edit_markdown(old, new):
    p = Path("course-text/week-1/intro.md")
    p.write_text(p.read_text(encoding="utf-8").replace(old, new), encoding="utf-8")


def test_an_unedited_page_stays_exactly_as_canvas_has_it(tmp_path, monkeypatch, capsys):
    _course(tmp_path, monkeypatch)                     # refreshed before #856: no record
    canvas_sync.cmd_build()
    assert Path(PAGE).read_text(encoding="utf-8") == CANVAS
    assert _sync_state.pending_changes()["changed"] == []
    assert "1 page(s) left as Canvas has them" in capsys.readouterr().out


def test_a_page_edited_only_in_its_html_isnt_overwritten(tmp_path, monkeypatch):
    _course(tmp_path, monkeypatch, record=True)
    Path(PAGE).write_text(CANVAS.replace("chapter 1", "chapter 2"), encoding="utf-8")
    canvas_sync.cmd_build()
    assert "chapter 2" in Path(PAGE).read_text(encoding="utf-8")


def test_an_edited_page_keeps_the_stylesheet_and_wrapper(tmp_path, monkeypatch):
    _course(tmp_path, monkeypatch)
    _edit_markdown("chapter 1", "chapter 3")
    canvas_sync.cmd_build()
    built = Path(PAGE).read_text(encoding="utf-8")
    assert "chapter 3" in built
    assert built.startswith(LINK + "\n" + WRAP)
    assert built.rstrip().endswith("</div>")
    assert [n for n in [built.count(LINK), built.count(WRAP)]] == [1, 1]
    # building again without another edit leaves it alone
    canvas_sync.cmd_build()
    assert Path(PAGE).read_text(encoding="utf-8") == built


def test_a_page_with_nothing_around_its_text_builds_plainly(tmp_path, monkeypatch):
    plain = "<h2>Week 2 (fake)</h2>\n<p>Read chapter 4.</p>"
    _course(tmp_path, monkeypatch, html=plain)
    _edit_markdown("chapter 4", "chapter 5")
    canvas_sync.cmd_build()
    built = Path(PAGE).read_text(encoding="utf-8")
    assert "chapter 5" in built and "<link" not in built and "<div" not in built


def test_two_top_level_blocks_arent_taken_for_a_wrapper():
    old = '<div class="a">x</div>\n<p>y</p>'
    assert canvas_sync._keep_canvas_frame(old, "<p>z</p>") == "<p>z</p>"


# ── found in review ───────────────────────────────────────────────────────────

def test_a_page_whose_html_is_missing_is_built_again(tmp_path, monkeypatch):
    _course(tmp_path, monkeypatch, record=True)
    Path(PAGE).unlink()
    canvas_sync.cmd_build()
    assert "chapter 1" in Path(PAGE).read_text(encoding="utf-8")


def test_a_build_in_a_folder_never_refreshed_writes_no_index(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    canvas_sync.cmd_build()
    assert not Path(".canvas/index.json").exists()


def test_an_edit_then_its_revert_leaves_nothing_to_send(tmp_path, monkeypatch):
    _course(tmp_path, monkeypatch, html=CANVAS + "\n")
    _edit_markdown("chapter 1", "chapter 9")
    canvas_sync.cmd_build()
    _edit_markdown("chapter 9", "chapter 1")
    canvas_sync.cmd_build()
    built = Path(PAGE).read_text(encoding="utf-8")
    assert built.startswith(LINK) and built.endswith("</div>\n") and not built.endswith("\n\n")


@pytest.mark.parametrize("old,keeps", [
    (f"<!-- theme -->\n{LINK}\n{WRAP}<p>x</p></div>", [LINK, WRAP]),
    (f"{WRAP}<p>x</p></div><!-- end -->", [WRAP]),
    ('<div class="outer"><div class="inner"><p>x</p></div></div>',
     ['<div class="outer">', '<div class="inner">']),
])
def test_the_frame_is_kept_around_comments_and_nested_wrappers(old, keeps):
    built = canvas_sync._keep_canvas_frame(old, "<p>new</p>")
    for part in keeps:
        assert built.count(part) == 1, (part, built)
    assert built.count("</div>") == built.count("<div")
    assert "<p>new</p>" in built


def test_refreshing_one_page_refreshes_its_course_text_and_keeps_an_unsent_edit(
        tmp_path, monkeypatch, capsys):
    _course(tmp_path, monkeypatch)
    _edit_markdown("chapter 1", "chapter 4 (not sent yet)")
    in_canvas = CANVAS.replace("chapter 1", "chapter 7 (edited in Canvas)")
    monkeypatch.setattr(canvas_sync, "_canvas_text", lambda kind, meta: in_canvas)
    monkeypatch.setattr("builtins.input", lambda *a: "")
    canvas_sync.cmd_pull(PAGE)
    md = Path("course-text/week-1/intro.md").read_text(encoding="utf-8")
    assert "chapter 7" in md
    kept = Path(".canvas/removed/course-text/week-1/intro.md").read_text(encoding="utf-8")
    assert "chapter 4 (not sent yet)" in kept
    assert "earlier course text is kept" in capsys.readouterr().out
    canvas_sync.cmd_build()                         # no old text put back
    assert Path(PAGE).read_text(encoding="utf-8") == in_canvas

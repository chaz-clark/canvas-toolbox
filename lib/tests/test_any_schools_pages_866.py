"""A page reads the same whatever its school calls the <div>s around it (#866)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import accessibility_audit as aa  # noqa: E402
import canvas_sync as cs  # noqa: E402

TEXT = "<h2>Week 1</h2><p>Read this (fake).</p>"


def _text(html):
    return cs._md_body(cs._html_to_md(html))


@pytest.mark.parametrize("wrapper", ["byui", "byui theme", "fake-school", "x"])
def test_one_wrapper_of_any_class_gives_the_same_text(wrapper):
    assert _text(f'<div class="{wrapper}">{TEXT}</div>') == _text(TEXT)


@pytest.mark.parametrize("school", ["byui", "fake-school"])
def test_text_outside_a_schools_block_is_never_lost(school):
    page = f'<p>Before.</p><div class="{school}"><p>One.</p></div><div class="{school}"><p>Two.</p></div><p>After.</p>'
    assert _text(page) == "Before.\n\nOne.\n\nTwo.\n\nAfter."


def test_every_schools_canvas_studio_video_is_a_video():
    from bs4 import BeautifulSoup
    found = [aa.check_video_embeds(BeautifulSoup(
        f'<iframe src="https://{s}.instructuremedia.com/embed/1"></iframe>', "html.parser"), "Fake page")
        for s in ("byui", "fake-school")]
    assert found[0] and [f["violation"] for f in found[0]] == [f["violation"] for f in found[1]]


PAGE = '<p>Before.</p>\n<div class="byui"><p>Inside.</p></div>\n<p>After.</p>'


@pytest.fixture
def old_course(tmp_path, monkeypatch):
    """A course refreshed by the version that kept only the block's text."""
    monkeypatch.chdir(tmp_path)
    html, md = Path("canvas-copy/p.html"), Path("course-text/p.md")
    for f, text in ((html, PAGE), (md, "---\ntitle: P\n---\n\nInside.")):
        f.parent.mkdir()
        f.write_text(text)
    index = {"files": {str(html): {"type": "Page", "markdown_path": str(md)}}}
    monkeypatch.setattr(cs, "_load_index", lambda: index)
    monkeypatch.setattr(cs, "_save_index", lambda i: None)
    return html, md, index


def test_an_old_refreshs_course_text_nobody_edited_is_left_alone(old_course):
    html, md, index = old_course
    assert cs.unbuilt_text(index) == []
    cs.cmd_build()
    assert html.read_text() == PAGE
    html.write_text(cs._md_to_html(md.read_text()))  # an old build stripped it
    assert cs._frame_check(html, index["files"][str(html)], PAGE) == "nothing to change"


@pytest.mark.parametrize("recorded", [True, False])
def test_editing_it_changes_the_block_and_keeps_the_text_around_it(old_course, recorded):
    html, md, index = old_course
    if recorded:
        index["files"][str(html)]["markdown_hash"] = cs._md_body_hash("Inside.")
    md.write_text("---\ntitle: P\n---\n\nInside, edited.")
    cs.cmd_build()
    assert _text(html.read_text()) == "Before.\n\nInside, edited.\n\nAfter."


def test_after_a_new_refresh_removing_that_text_removes_it(old_course):
    html, md, index = old_course
    index["files"][str(html)].update(whole_page=True, markdown_hash="refreshed")
    md.write_text("Inside.")
    cs.cmd_build()
    assert _text(html.read_text()) == "Inside."

"""#856: an update doesn't send a page an old build stripped.

A build before 2.41.4 rebuilt every page from its course text, dropping the page frame
(the stylesheet link, the wrapping <div>) and markup the course text can't hold. Those
pages waited to be sent, and a yes would have stripped each one. An update already
reads each page from Canvas (#646). Now, when a page's local copy is exactly a build of
its course text and Canvas's page gives that same course text, nothing changed: it
isn't sent, and its local copy becomes Canvas's again. A page whose course text was
edited is sent inside Canvas's frame. Anything else is sent as it is. Fake data only.
"""
import json
import sys
from pathlib import Path

import pytest

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import canvas_sync as cs  # noqa: E402

LINK = '<link rel="stylesheet" href="https://fake-uploads.example/account_1/fake_app.css">'
WRAP = '<div class="fake-theme">'
CANVAS = (f'{LINK}\n{WRAP}\n<h2>Week 1 (fake)</h2>\n<p>Read <a href="https://fake.example/c1" '
          'target="_blank">chapter 1</a>.</p>\n<p><span style="color: red;">Due Friday</span>'
          '</p>\n<table><tbody><tr><td>a</td></tr></tbody></table>\n</div>')


def _page(tmp_path, canvas_text=CANVAS, edit=None, local=None, **meta):
    """A page as an old build left it: its local copy is a build of its course text."""
    md = cs._html_to_md(canvas_text, title="Intro (fake)", canvas_id=1, page_url="intro")
    if edit:
        md = md.replace(*edit)
    mdf = tmp_path / "course-text" / "week-1" / "intro.md"
    mdf.parent.mkdir(parents=True, exist_ok=True)
    mdf.write_text(md, encoding="utf-8")
    f = tmp_path / "canvas-copy" / "week-1" / "intro.html"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(cs._md_to_html(md) if local is None else local, encoding="utf-8")
    return str(f), {"type": "Page", "canvas_id": 1, "page_url": "intro", "hash": "refreshed",
                    "canvas_hash": cs._text_hash(canvas_text), "markdown_path": str(mdf), **meta}


def _update(monkeypatch, tmp_path, capsys, files, overwrite=None, canvas_text=CANVAS):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cs, "_UNSURE", [])
    canvas = {"text": canvas_text}
    saved, sends = {}, []
    monkeypatch.setattr(cs, "_canvas_text", lambda k, meta: canvas["text"])
    monkeypatch.setattr(cs, "_check_env", lambda: None)
    monkeypatch.setattr(cs, "_load_index", lambda: {"files": files})
    monkeypatch.setattr(cs, "_save_index", lambda i: saved.update(json.loads(json.dumps(i))))
    monkeypatch.setattr(cs, "_log_push", lambda *a, **k: None)

    def send(path, meta):
        sends.append(Path(path).read_text(encoding="utf-8"))
        canvas["text"] = sends[-1]
        return True
    monkeypatch.setattr(cs, "_push_page", send)
    monkeypatch.setenv("CANVAS_SYNC_NO_PROMPT", "test")
    cs.cmd_push(None, overwrite=overwrite)
    return capsys.readouterr().out, saved, sends


def test_a_page_an_old_build_stripped_isnt_sent(monkeypatch, tmp_path, capsys):
    f, meta = _page(tmp_path)
    assert "target" not in Path(f).read_text(encoding="utf-8")   # the old build's loss
    out, saved, sends = _update(monkeypatch, tmp_path, capsys, {f: meta})
    assert sends == []
    assert Path(f).read_text(encoding="utf-8") == CANVAS            # Canvas's again
    assert saved["files"][f]["hash"] == cs._file_hash(Path(f))     # nothing left to send
    assert "Nothing to change: 1 page(s)" in out


def test_an_edited_course_text_is_sent_inside_canvass_frame(monkeypatch, tmp_path, capsys):
    f, meta = _page(tmp_path, edit=("Due Friday", "Due Monday"))
    out, _, sends = _update(monkeypatch, tmp_path, capsys, {f: meta})
    assert len(sends) == 1 and "Due Monday" in sends[0]
    assert sends[0].startswith(LINK) and WRAP in sends[0]
    assert Path(f).read_text(encoding="utf-8") == sends[0]          # local is what was sent
    assert "Kept the page's stylesheet and layout" in out


@pytest.mark.parametrize("local", [
    "<pre>def f():\n        return 1</pre>",                      # a code block re-indented
    "<p>a</p>",                                                     # the stylesheet left out on purpose
    CANVAS.replace("chapter 1", "chapter 3"),                       # a frame of its own
])
def test_a_hand_edited_page_is_sent_as_it_is(monkeypatch, tmp_path, capsys, local):
    f, meta = _page(tmp_path, local=local)
    _, _, sends = _update(monkeypatch, tmp_path, capsys, {f: meta})
    assert sends == [local]


def test_overwrite_sends_the_local_copy_as_it_is(monkeypatch, tmp_path, capsys):
    f, meta = _page(tmp_path, edit=("Due Friday", "Due Tuesday"))
    built = Path(f).read_text(encoding="utf-8")
    _, _, sends = _update(monkeypatch, tmp_path, capsys, {f: meta}, overwrite=[f])
    assert sends == [built]


def test_a_page_with_no_recorded_canvas_version_is_sent_as_before(monkeypatch, tmp_path, capsys):
    f, meta = _page(tmp_path)
    del meta["canvas_hash"]
    built = Path(f).read_text(encoding="utf-8")
    _, _, sends = _update(monkeypatch, tmp_path, capsys, {f: meta})
    assert sends == [built]


def test_a_page_with_no_course_text_is_sent_as_it_is(tmp_path):
    f = tmp_path / "p.html"
    f.write_text("<p>new</p>", encoding="utf-8")
    assert cs._frame_check(f, {"type": "Page"}, CANVAS) == "send"
    assert f.read_text(encoding="utf-8") == "<p>new</p>"

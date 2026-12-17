"""#912: the home page goes through the course folder. The builder writes the course
folder's home page; an update makes it the front page when Canvas has none; a refresh
keeps one built but not yet sent; the status check counts it."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
import _sync_state  # noqa: E402
import canvas_sync  # noqa: E402
import course_homepage_build as chb  # noqa: E402


class _R:
    def __init__(self, status, body=None):
        self.status_code, self.body, self.text = status, body, json.dumps(body or {})

    def json(self):
        return self.body


@pytest.fixture
def canvas(monkeypatch):
    sent = []

    def make(front_page_status):
        def http(method, url, **kw):
            sent.append((method, url, kw.get("json")))
            if method == "GET":
                return _R(front_page_status, {"url": "home"} if front_page_status < 400 else {})
            return _R(200, {"url": "home", "title": "Home"})
        monkeypatch.setattr(canvas_sync, "_http", http)
        monkeypatch.setattr(canvas_sync, "_record_canvas_version", lambda kind, entry: {})
        monkeypatch.setattr(canvas_sync, "CANVAS_BASE_URL", "https://c.invalid")
        monkeypatch.setattr(canvas_sync, "CANVAS_COURSE_ID", "29")
        return sent
    return make


def test_an_update_makes_the_built_home_page_the_front_page(tmp_path, canvas, capsys):
    sent = canvas(404)
    page = tmp_path / "homepage.html"
    page.write_text("<p>Fake home</p>")
    index: dict = {"course": {"default_view": "modules"}}
    assert canvas_sync._create_front_page(page, index) is True
    method, url, body = sent[-1]
    assert (method, url) == ("PUT", "https://c.invalid/api/v1/courses/29/front_page")
    assert body == {"wiki_page": {"title": "Home", "body": "<p>Fake home</p>",
                                  "published": True, "front_page": True}}
    assert index["homepage"]["page_url"] == "home" and index["homepage"]["filepath"] == str(page)
    assert "Choose Home Page" in capsys.readouterr().out  # Home shows modules, not the page


def test_a_front_page_made_in_canvas_since_the_refresh_is_left_alone(tmp_path, canvas, capsys):
    sent = canvas(200)
    page = tmp_path / "homepage.html"
    page.write_text("<p>Fake home</p>")
    index: dict = {}
    assert canvas_sync._create_front_page(page, index) is False
    assert [m for m, _u, _b in sent] == ["GET"] and "homepage" not in index
    assert "LEFT ALONE" in capsys.readouterr().out


def test_the_status_check_counts_a_built_home_page_canvas_doesnt_have(tmp_path):
    (tmp_path / "homepage.html").write_text("<p>Fake home</p>")
    course = tmp_path / "_course.json"
    assert _sync_state._special_file_changes({}, course) == [
        ("Homepage", str(tmp_path / "homepage.html"))]
    recorded = {"homepage": {"filepath": str(tmp_path / "homepage.html"),
                             "hash": _sync_state._file_hash(tmp_path / "homepage.html")}}
    assert _sync_state._special_file_changes(recorded, course) == []


def _course_folder(root: Path, recorded: str | None = None) -> None:
    (root / ".canvas").mkdir()
    (root / "canvas-copy").mkdir()
    index = {"files": {}, **({"homepage": {"filepath": recorded}} if recorded else {})}
    (root / ".canvas" / "index.json").write_text(json.dumps(index))


def test_the_builder_finds_the_course_folders_home_page(tmp_path):
    assert chb.course_folder_homepage(tmp_path) is None
    _course_folder(tmp_path)
    assert chb.course_folder_homepage(tmp_path) == tmp_path / "canvas-copy" / "homepage.html"
    (tmp_path / ".canvas" / "index.json").write_text(
        json.dumps({"homepage": {"filepath": "canvas-copy/home.html"}}))
    assert chb.course_folder_homepage(tmp_path) == tmp_path / "canvas-copy" / "home.html"


SCHEDULE = """course: {name: Fake, code: FAKE 1, base_url: https://c.invalid, course_id: 29}
weeks:
  - {week: 1, title: Week 01, start: "2026-12-14", end: "2026-12-20"}
"""


def _run_builder(tmp_path, monkeypatch, *args):
    (tmp_path / "schedule.yml").write_text(SCHEDULE)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CANVAS_COURSE_ID", "29")
    monkeypatch.setattr(sys, "argv", ["course_homepage_build.py", "--schedule",
                                      "schedule.yml", "--date", "2026-12-17", *args])
    return chb.main()


def test_in_a_course_folder_the_page_goes_into_it_and_apply_updates_through_it(
        tmp_path, monkeypatch):
    _course_folder(tmp_path)
    routed = []
    monkeypatch.setattr(chb, "update_through_course_folder",
                        lambda page, allow: routed.append((page, allow)) or 0)
    monkeypatch.setattr(chb, "push_homepage_to_canvas",
                        lambda *a, **k: pytest.fail("sent straight to Canvas"))
    assert _run_builder(tmp_path, monkeypatch) == 0
    page = Path("canvas-copy") / "homepage.html"
    assert "Week 01" in (tmp_path / page).read_text() and routed == []
    assert _run_builder(tmp_path, monkeypatch, "--apply", "--allow-enrolled") == 0
    assert routed == [(page, True)]


def test_a_course_id_other_than_the_folders_is_refused(tmp_path, monkeypatch):
    _course_folder(tmp_path)
    monkeypatch.setattr(chb, "update_through_course_folder",
                        lambda *a: pytest.fail("sent to the wrong course"))
    assert _run_builder(tmp_path, monkeypatch, "--apply", "--course-id", "30") == 1


def test_outside_a_course_folder_the_page_is_printed_and_apply_is_direct(
        tmp_path, monkeypatch, capsys):
    direct = []
    monkeypatch.setattr(chb, "push_homepage_to_canvas",
                        lambda html, cid, **k: direct.append(cid) or "https://c.invalid")
    assert _run_builder(tmp_path, monkeypatch) == 0
    assert "Week 01" in capsys.readouterr().out and direct == []
    assert _run_builder(tmp_path, monkeypatch, "--apply") == 0
    assert direct == [29]

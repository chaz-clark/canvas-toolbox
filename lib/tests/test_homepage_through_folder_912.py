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
        self.status_code, self.body = status, body
        self.text, self.headers = json.dumps(body if body is not None else {}), {}

    def json(self):
        return self.body


class FakeCanvas:
    """Course 29 with no modules or files: its front page, pages and settings."""

    def __init__(self, front=None):
        self.front = front  # {"url", "title", "body"} or None
        self.sent = []
        self.drop_put = False

    def __call__(self, method, url, **kw):
        path = url.split("/api/v1", 1)[1].split("?", 1)[0]
        self.sent.append((method, path, kw.get("json")))
        if path == "/courses/29/front_page" or (
                self.front and path == f"/courses/29/pages/{self.front['url']}"):
            if method == "PUT":
                page = kw["json"]["wiki_page"]
                if self.front is None:
                    self.front = {"url": "home", "title": page["title"]}
                self.front["body"] = page["body"]
                if self.drop_put:
                    raise canvas_sync._cr.requests.ConnectionError("reply lost")
                return _R(200, dict(self.front))
            return _R(200, dict(self.front)) if self.front else _R(404, {"errors": "none"})
        if path == "/courses/29":
            return _R(200, {"id": 29, "name": "Fake 912", "course_code": "FAKE 912",
                            "default_view": "modules"})
        if path in ("/courses/29/settings", "/courses/29/late_policy"):
            return _R(200, {})
        return _R(200, [])


@pytest.fixture
def canvas(monkeypatch):
    def make(front=None):
        fake = FakeCanvas(front)
        monkeypatch.setattr(canvas_sync, "_http", fake)
        monkeypatch.setattr(canvas_sync, "CANVAS_BASE_URL", "https://c.invalid")
        monkeypatch.setattr(canvas_sync, "CANVAS_COURSE_ID", "29")
        return fake
    return make


def _run():
    return {"changed": [], "not_checked": [], "unchecked": [], "frame_only": [], "failed": []}


def test_an_update_makes_the_built_home_page_the_front_page(tmp_path, canvas, capsys):
    fake = canvas()
    page = tmp_path / "homepage.html"
    page.write_text("<p>Fake home</p>")
    index: dict = {}
    assert canvas_sync._create_front_page(page, index, [], set(), _run()) is True
    puts = [b for m, _p, b in fake.sent if m == "PUT"]
    assert puts == [{"wiki_page": {"title": "Home", "body": "<p>Fake home</p>",
                                   "published": True, "front_page": True}}]
    assert index["homepage"]["page_url"] == "home" and index["homepage"]["canvas_hash"]
    assert "Choose Home Page" in capsys.readouterr().out  # Home shows modules


def test_a_front_page_made_in_canvas_since_the_refresh_is_left_alone(tmp_path, canvas, capsys):
    fake = canvas({"url": "welcome", "title": "Welcome", "body": "<p>Made in Canvas</p>"})
    page = tmp_path / "homepage.html"
    page.write_text("<p>Fake home</p>")
    index: dict = {}
    run = _run()
    assert canvas_sync._create_front_page(page, index, [], set(), run) is False
    assert not any(m == "PUT" for m, _p, _b in fake.sent) and "homepage" not in index
    assert run["changed"] == [str(page)] and "--overwrite" in capsys.readouterr().out
    used: set = set()
    assert canvas_sync._create_front_page(page, index, [str(page)], used, _run()) is True
    assert fake.front["body"] == "<p>Fake home</p>" and fake.front["title"] == "Welcome"
    assert used == {str(page)}


def test_a_page_an_earlier_cut_off_update_made_is_recorded_not_blamed(tmp_path, canvas, capsys):
    fake = canvas()
    fake.drop_put = True
    page = tmp_path / "homepage.html"
    page.write_text("<p>Fake home</p>")
    index: dict = {}
    run = _run()
    assert canvas_sync._create_front_page(page, index, [], set(), run) is False
    assert run["failed"] == [str(page)] and "Unsure:" in capsys.readouterr().out
    fake.drop_put = False
    assert canvas_sync._create_front_page(page, index, [], set(), _run()) is True
    assert "an earlier update made it" in capsys.readouterr().out
    assert index["homepage"]["page_url"] == "home"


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


def test_the_builder_finds_the_course_folder_and_its_home_page(tmp_path):
    assert chb.course_folder_root(tmp_path) is None
    _course_folder(tmp_path)
    (tmp_path / "instructor-files").mkdir()
    assert chb.course_folder_root(tmp_path / "instructor-files") == tmp_path.resolve()
    assert chb.course_folder_homepage(tmp_path) == tmp_path / "canvas-copy" / "homepage.html"
    (tmp_path / ".canvas" / "index.json").write_text(
        json.dumps({"homepage": {"filepath": "canvas-copy/home.html"}}))
    assert chb.course_folder_homepage(tmp_path) == tmp_path / "canvas-copy" / "home.html"
    (tmp_path / ".canvas" / "index.json").write_text(  # an old folder name, gone
        json.dumps({"homepage": {"filepath": "course/homepage.html"}}))
    assert chb.course_folder_homepage(tmp_path) == tmp_path / "canvas-copy" / "homepage.html"


SCHEDULE = """course: {name: Fake, code: FAKE 1, base_url: https://c.invalid, course_id: 29}
weeks:
  - {week: 1, title: Week 01, start: "2026-12-14", end: "2026-12-20"}
"""


def _run_builder(tmp_path, monkeypatch, *args, where=None):
    (tmp_path / "schedule.yml").write_text(SCHEDULE)
    monkeypatch.chdir(where or tmp_path)
    monkeypatch.setenv("CANVAS_COURSE_ID", "29")
    monkeypatch.setattr(sys, "argv", ["course_homepage_build.py", "--schedule",
                                      str(tmp_path / "schedule.yml"), "--date", "2026-12-17",
                                      *args])
    return chb.main()


def test_in_a_course_folder_the_page_goes_into_it_and_apply_updates_through_it(
        tmp_path, monkeypatch, capsys):
    _course_folder(tmp_path)
    (tmp_path / "instructor-files").mkdir()
    routed = []
    monkeypatch.setattr(chb, "update_through_course_folder",
                        lambda root, page, allow: routed.append((root, page, allow)) or 0)
    monkeypatch.setattr(chb, "push_homepage_to_canvas",
                        lambda *a, **k: pytest.fail("sent straight to Canvas"))
    page = tmp_path / "canvas-copy" / "homepage.html"
    assert _run_builder(tmp_path, monkeypatch) == 0  # --date alone: a preview, printed
    assert not page.exists() and "Week 01" in capsys.readouterr().out
    assert _run_builder(tmp_path, monkeypatch, "--apply", "--allow-enrolled",
                        where=tmp_path / "instructor-files") == 0
    assert "Week 01" in page.read_text()
    assert routed == [(tmp_path.resolve(), page.resolve(), True)]


def test_apply_reports_failure_unless_the_folder_records_the_page_as_sent(
        tmp_path, monkeypatch, capsys):
    _course_folder(tmp_path)
    page = tmp_path / "canvas-copy" / "homepage.html"
    page.write_text("<p>Fake</p>")
    calls = []
    monkeypatch.setattr(chb.subprocess, "run", lambda cmd, cwd, check: calls.append(
        (cmd[2:], cwd)) or type("R", (), {"returncode": 0})())
    assert chb.update_through_course_folder(tmp_path, page, True) == 1  # not recorded
    assert calls == [(["--update", "canvas-copy/homepage.html", "--allow-enrolled"],
                      tmp_path)]
    assert "wasn't updated in Canvas" in capsys.readouterr().err
    (tmp_path / ".canvas" / "index.json").write_text(json.dumps({"homepage": {
        "filepath": "canvas-copy/homepage.html", "hash": _sync_state._file_hash(page)}}))
    assert chb.update_through_course_folder(tmp_path, page, False) == 0


def test_a_course_other_than_the_folders_is_refused(tmp_path, monkeypatch):
    _course_folder(tmp_path)
    monkeypatch.setattr(chb, "update_through_course_folder",
                        lambda *a: pytest.fail("sent to the wrong course"))
    assert _run_builder(tmp_path, monkeypatch, "--apply", "--course-id", "30") == 1
    (tmp_path / "other").mkdir()
    monkeypatch.setenv("CANVAS_COURSE_ID", "31")  # the schedule names course 29
    monkeypatch.setattr(sys, "argv", ["b", "--schedule", str(tmp_path / "schedule.yml"),
                                      "--apply"])
    assert chb.main() == 1


def test_outside_a_course_folder_the_page_is_printed_and_apply_is_direct(
        tmp_path, monkeypatch, capsys):
    direct = []
    monkeypatch.setattr(chb, "push_homepage_to_canvas",
                        lambda html, cid, **k: direct.append(cid) or "https://c.invalid")
    assert _run_builder(tmp_path, monkeypatch) == 0
    assert "Week 01" in capsys.readouterr().out and direct == []
    assert _run_builder(tmp_path, monkeypatch, "--apply") == 0  # no course folder
    assert direct == [29]


def test_the_round_trip_refresh_build_update_refresh(tmp_path, monkeypatch, canvas, capsys):
    """#912 Wanted 3, against a fake Canvas: a course with no front page gets the built
    page as its front page, a second build changes it in place, and each refresh brings
    it back unchanged. A front page removed in Canvas is then forgotten, not kept."""
    fake = canvas()
    monkeypatch.chdir(tmp_path)
    copy = Path("canvas-copy")
    (copy).mkdir()
    for name in ("COURSE_DIR",):
        monkeypatch.setattr(canvas_sync, name, copy)
    monkeypatch.setattr(canvas_sync, "COURSE_SRC_DIR", Path("course-text"))
    monkeypatch.setattr(canvas_sync, "INDEX_PATH", Path(".canvas/index.json"))
    monkeypatch.setattr(canvas_sync, "_check_env", lambda: None)
    monkeypatch.setattr(chb._folders, "folder", lambda kind, root=".": Path(
        {"canvas": "canvas-copy", "text": "course-text"}.get(kind, "instructor-files")))
    schedule = chb.yaml.safe_load(SCHEDULE)
    schedule["weeks"].append({"week": 2, "title": "Week 02", "start": "2026-12-21",
                              "end": "2026-12-27"})

    canvas_sync.cmd_init()
    page = chb.course_folder_homepage(tmp_path)
    page.write_text(chb.render_homepage(schedule, chb.parse_iso_date("2026-12-17")))
    canvas_sync.cmd_init()  # a built page Canvas doesn't have survives a refresh
    assert page.exists() and "kept" in capsys.readouterr().out
    canvas_sync.cmd_push()
    assert fake.front["url"] == "home" and "Week 1 (this week)" in fake.front["body"]
    canvas_sync.cmd_init()
    assert page.read_text() == fake.front["body"]

    page.write_text(chb.render_homepage(schedule, chb.parse_iso_date("2026-12-22")))
    canvas_sync.cmd_push()
    assert "Week 2 (this week)" in fake.front["body"]
    assert sum(m == "PUT" for m, _p, _b in fake.sent) == 2
    canvas_sync.cmd_init()
    capsys.readouterr()
    canvas_sync.cmd_status()
    assert "Nothing to update" in capsys.readouterr().out

    fake.front = None  # removed as the front page in Canvas
    canvas_sync.cmd_init()
    index = json.loads(Path(".canvas/index.json").read_text())
    assert "homepage" not in index and not page.exists()

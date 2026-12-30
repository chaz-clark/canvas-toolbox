"""#1039: the index records completed full refreshes and updates."""
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pytest  # noqa: E402

import canvas_sync as cs  # noqa: E402
from _course_rebind import apply_rebind  # noqa: E402
from test_module_settings_folder_956 import folder  # noqa: E402,F401


def test_single_item_refresh_does_not_record_full_refresh(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    Path(".canvas").mkdir()
    page = Path("canvas-copy/page.html")
    page.parent.mkdir()
    page.write_text("old")
    Path(".canvas/index.json").write_text(json.dumps({"last_full_refresh": "2026-12-01T00:00:00+00:00", "files": {str(page): {
        "type": "Page", "hash": "old", "canvas_id": 1, "page_url": "page"
    }}}))
    monkeypatch.setattr(cs, "INDEX_PATH", Path(".canvas/index.json"))
    monkeypatch.setattr(cs, "_canvas_text", lambda *a: "new")
    monkeypatch.setattr(cs, "_nobody_to_answer", lambda: True)
    monkeypatch.setattr(cs, "_log_push", lambda *a, **k: None)
    cs.cmd_pull("page.html")
    index = json.loads(Path(".canvas/index.json").read_text())
    assert index["last_full_refresh"] == "2026-12-01T00:00:00+00:00"


@pytest.fixture
def course(folder, monkeypatch):
    """The fake course, with a Canvas that has no home page and takes the syllabus."""
    real = cs._http

    class R:
        headers: dict = {}
        def __init__(self, status):
            self.status_code, self.text = status, "{}"
        def json(self):
            return {}

    def http(method, url, **kw):
        if method == "GET" and url.endswith("/front_page"):
            return R(404)
        if method == "PUT" and url.endswith("/courses/29"):
            return R(200)
        return real(method, url, **kw)
    monkeypatch.setattr(cs, "_http", http)
    cs.cmd_init()
    return folder


def _index():
    return json.loads(Path(".canvas/index.json").read_text())


def _forget():
    index = _index()
    index.pop("last_full_refresh", None)
    index.pop("last_update", None)
    Path(".canvas/index.json").write_text(json.dumps(index))


def test_a_full_refresh_records_a_utc_time(course):
    when = datetime.fromisoformat(_index()["last_full_refresh"])
    assert when.utcoffset() == timedelta(0)
    assert "last_update" not in _index()


def test_a_refresh_missing_an_item_is_not_a_full_one(course):
    _forget()
    course.refuse.add("/courses/29/assignments/7")
    cs.cmd_init()
    assert "last_full_refresh" not in _index()
    course.refuse.clear()
    cs.cmd_init()
    assert "last_full_refresh" in _index()


def test_an_update_records_a_time_only_when_it_sends_something(course):
    cs.cmd_push()
    assert "last_update" not in _index()
    syllabus = Path("canvas-copy/syllabus.html")
    syllabus.write_text("<p>New (fake)</p>")
    cs.cmd_push(overwrite=[str(syllabus)])  # only the syllabus: ends before the files
    assert "last_update" in _index()


def test_moving_to_a_new_course_drops_the_old_courses_times():
    index = {"files": {}, "last_full_refresh": "x", "last_update": "y", "other": 1}
    out = apply_rebind(index, {"matched": {}, "unmatched": []}, "30")
    assert "last_full_refresh" not in out and "last_update" not in out and out["other"] == 1


def test_a_new_item_canvas_wont_give_is_not_a_full_refresh(course):
    _forget()
    index = _index()
    index["files"] = {}  # no earlier copy to keep
    Path(".canvas/index.json").write_text(json.dumps(index))
    course.refuse.add("/courses/29/assignments/7")
    cs.cmd_init(discard_local=True)
    assert "last_full_refresh" not in _index()


@pytest.mark.parametrize("status, counts", [(500, False), (0, False), (403, True)])
def test_an_unread_part_counts_unless_it_can_never_be_read(course, monkeypatch, status, counts):
    _forget()
    real = cs._read_assign_to_cards
    monkeypatch.setattr(cs, "_read_assign_to_cards",
                        lambda *a: cs._GET_REFUSED.append(status) or real(*a))
    cs.cmd_init()
    assert ("last_full_refresh" in _index()) is counts


def test_an_unanswered_new_quiz_read_is_noted(monkeypatch):
    def drop(*a, **k):
        raise cs._cr.requests.ConnectionError("dropped")
    monkeypatch.setattr(cs, "_http", drop)
    before = len(cs._GET_REFUSED)
    cs._get_new_quiz("/courses/29/quizzes/1")
    assert cs._GET_REFUSED[before:] == [0]


def test_part_of_a_failed_send_counts_as_an_update(course, monkeypatch):
    """A quiz's settings land and its dates are refused: Canvas has changed."""
    lab = Path("canvas-copy/week-1-fake/lab-1-fake.json")
    lab.write_text(json.dumps({**json.loads(lab.read_text()), "name": "Lab 1 new (fake)"}))

    def part(*a, **k):
        cs._cr.count(200)
        return False
    monkeypatch.setattr(cs, "_push_assignment", part)
    cs.cmd_push(overwrite=[str(lab)])
    assert "last_update" in _index()

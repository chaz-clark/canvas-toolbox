"""Tier 1 unit tests — course_mirror (Canvas write path: mirror course/ into MASTER_COURSE_ID).

Source: lib/tools/course_mirror.py. No network: `requests` and the page helpers
are replaced on the module; every test runs in a tmp course folder.
"""
import json
import sys
from pathlib import Path

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import pytest
import requests

import course_mirror as cm

BASE, TARGET = "https://c.example", "999"


@pytest.fixture(autouse=True)
def _someone_at_the_keyboard(monkeypatch):
    """These tests play a person typing; with nobody there, tools don't ask (#1052)."""
    monkeypatch.setattr("_typed_answer.someone_there", lambda: True)


class Resp:
    def __init__(self, status=200, data=None, headers=None, text=""):
        self.status_code, self._d, self.headers, self.text = status, data, headers or {}, text

    def json(self):
        if isinstance(self._d, Exception):
            raise self._d
        return self._d


class FakeRequests:
    """Records every call; GET answers come from `gets` keyed by URL suffix."""

    def __init__(self, gets=None, put_status=200, post_status=200):
        self.gets = gets or {}
        self.put_status, self.post_status = put_status, post_status
        self.calls = []

    def get(self, url, **kw):
        self.calls.append(("GET", url, kw))
        for suffix, data in self.gets.items():
            if url.endswith(suffix):
                return data if isinstance(data, Resp) else Resp(200, data)
        return Resp(200, []) if url.endswith("/modules") else Resp(404, None)

    def put(self, url, **kw):
        self.calls.append(("PUT", url, kw))
        return Resp(self.put_status, {}, text="put failed")

    def post(self, url, **kw):
        self.calls.append(("POST", url, kw))
        return Resp(self.post_status, {}, text="post failed")

    def writes(self):
        return [c for c in self.calls if c[0] != "GET"]


@pytest.fixture
def course(tmp_path, monkeypatch):
    """A tmp course folder with env + module constants pointed at a fake Canvas."""
    monkeypatch.chdir(tmp_path)
    for k, v in {"CANVAS_API_TOKEN": "t", "CANVAS_BASE_URL": BASE,
                 "CANVAS_COURSE_ID": "111", "MASTER_COURSE_ID": TARGET}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(cm, "BASE", BASE)
    monkeypatch.setattr(cm, "TARGET_ID", TARGET)
    monkeypatch.setattr(cm, "SOURCE_ID", "111")
    (tmp_path / "course").mkdir()
    return tmp_path


def _write_index(files, **extra):
    cm.MASTER_INDEX.parent.mkdir(parents=True, exist_ok=True)
    cm.MASTER_INDEX.write_text(json.dumps({"files": files, **extra}))


def _write_mirror(mappings, **extra):
    cm.MIRROR_INDEX.parent.mkdir(parents=True, exist_ok=True)
    cm.MIRROR_INDEX.write_text(json.dumps({"mappings": mappings, "target_course_id": TARGET, **extra}))


def _write_item(rel, data):
    p = Path(rel)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")


# ---------------------------------------------------------------------------
# _put / _get
# ---------------------------------------------------------------------------

def test_put_error_returns_truncated_error_text(monkeypatch):
    fake = FakeRequests()
    fake.put = lambda url, **kw: Resp(422, None, text="x" * 500)
    monkeypatch.setattr(cm, "requests", fake)
    assert cm._put("Page", "P", "/courses/1", {}) == {"error": "x" * 300}


def test_put_empty_or_non_json_body_counts_as_ok(monkeypatch):
    fake = FakeRequests()
    fake.put = lambda url, **kw: Resp(200, {})
    monkeypatch.setattr(cm, "requests", fake)
    assert cm._put("Page", "P", "/courses/1", {}) == {"ok": True}
    fake.put = lambda url, **kw: Resp(200, ValueError("not json"))
    assert cm._put("Page", "P", "/courses/1", {}) == {"ok": True}


def test_get_follows_link_pagination_and_drops_params(monkeypatch):
    pages = {
        f"{BASE}/api/v1/x": Resp(200, [1, 2], {"Link": f'<{BASE}/api/v1/x?page=2>; rel="next"'}),
        f"{BASE}/api/v1/x?page=2": Resp(200, [3]),
    }
    seen = []

    class R:
        @staticmethod
        def get(url, params=None, **kw):
            seen.append((url, params))
            return pages[url]

    monkeypatch.setattr(cm, "BASE", BASE)
    monkeypatch.setattr(cm, "requests", R)
    assert cm._get("/x", params={"per_page": 50}) == [1, 2, 3]
    assert seen == [(f"{BASE}/api/v1/x", {"per_page": 50}), (f"{BASE}/api/v1/x?page=2", None)]


def test_get_http_error_returns_none(monkeypatch):
    monkeypatch.setattr(cm, "BASE", BASE)
    monkeypatch.setattr(cm, "requests", FakeRequests())
    assert cm._get("/missing") is None


# ---------------------------------------------------------------------------
# _confirm_module_match — exact match only, never fuzzy
# ---------------------------------------------------------------------------

def test_module_match_single_exact_returns_it():
    mods = [{"id": 1, "name": "Week 01: Intro"}, {"id": 2, "name": "Week 02"}]
    assert cm._confirm_module_match("week 01 intro", mods)["id"] == 1


def test_module_match_no_exact_never_fuzzy_matches(capsys):
    mods = [{"id": 1, "name": "Week 01: Introduction"}]
    assert cm._confirm_module_match("Week 01: Intro", mods) is None
    assert "no exact match" in capsys.readouterr().out


def test_module_match_duplicates_require_a_choice(monkeypatch):
    mods = [{"id": 1, "name": "Week 1"}, {"id": 2, "name": "week 1"}]
    monkeypatch.setattr("builtins.input", lambda _: "1")
    assert cm._confirm_module_match("Week 1", mods)["id"] == 2


@pytest.mark.parametrize("answer", ["", "7", "abc"])
def test_module_match_duplicates_skip_without_valid_choice(monkeypatch, answer):
    mods = [{"id": 1, "name": "Week 1"}, {"id": 2, "name": "week 1"}]
    monkeypatch.setattr("builtins.input", lambda _: answer)
    assert cm._confirm_module_match("Week 1", mods) is None


def test_module_match_duplicates_eof_skips(monkeypatch):
    def eof(_):
        raise EOFError

    mods = [{"id": 1, "name": "Week 1"}, {"id": 2, "name": "Week 1"}]
    monkeypatch.setattr("builtins.input", eof)
    assert cm._confirm_module_match("Week 1", mods) is None


# ---------------------------------------------------------------------------
# cmd_pull — maps target ids by title, writes the mirror index
# ---------------------------------------------------------------------------

def test_pull_maps_items_by_title_case_insensitive(course, monkeypatch):
    _write_index({
        "course/w1/intro.html": {"title": "Intro", "type": "Page"},
        "course/w1/hw.json": {"title": "Homework 1", "type": "Assignment"},
    })
    fake = FakeRequests(gets={
        "/front_page": {"url": "home", "title": "Home"},
        "/modules": [{"id": 5, "name": "Week 1", "items": [
            {"title": " intro ", "content_id": None, "page_url": "intro-page", "type": "Page"},
            {"title": "Only In Target", "content_id": 77, "type": "Assignment"},
        ]}],
    })
    monkeypatch.setattr(cm, "requests", fake)

    cm.cmd_pull()

    mirror = json.loads(cm.MIRROR_INDEX.read_text())
    assert mirror["target_course_id"] == TARGET
    assert mirror["homepage"] == {"page_url": "home", "title": "Home"}
    assert mirror["mappings"] == {"course/w1/intro.html": {
        "target_canvas_id": None, "target_page_url": "intro-page", "target_module_id": 5,
        "type": "Page", "title": " intro ", "module": "Week 1"}}
    assert mirror["unmapped_local"] == ["course/w1/hw.json"]
    assert mirror["unmapped_target"] == ["Only In Target"]
    assert fake.writes() == []  # --pull never writes to Canvas


def test_pull_empty_local_index_exits(course):
    with pytest.raises(SystemExit):
        cm.cmd_pull()


@pytest.mark.parametrize("modules,says", [
    ([], f"course {TARGET} has no modules yet"),
    ([{"id": 5, "name": "Unit A", "items": [{"title": "Other", "content_id": 9}]}],
     f"no item in the modules of course {TARGET} has the same title as one in this course folder"),
])
def test_a_course_with_nothing_to_match_is_told_as_it_is(course, monkeypatch, capsys, modules, says):
    """3.2.39's Codex check: an empty course was "could not fetch", and "run --pull" went in a circle."""
    _write_index({"course/w1/intro.html": {"title": "Intro", "type": "Page"}})
    _write_mirror({"course/w1/intro.html": {"target_page_url": "gone"}})  # an earlier match no longer holds
    fake = FakeRequests(gets={"/modules": modules, "/courses/111": {"id": 111}})
    monkeypatch.setattr(cm, "requests", fake)
    with pytest.raises(SystemExit) as stop:
        cm.cmd_pull()
    out = capsys.readouterr().out
    assert stop.value.code == 1 and says in out and "can't fill a course from scratch" in out
    assert "Could not fetch" not in out
    assert cm.cmd_preview() == 1
    for step in (cm.cmd_status, cm.cmd_push):
        with pytest.raises(SystemExit) as stop:
            step()
        assert stop.value.code == 1
    out = capsys.readouterr().out
    assert out.count("Nothing to match: no item in the modules of") == out.count("changed since, run --pull again") == 3
    assert fake.writes() == []


def test_modules_that_couldnt_be_read_arent_an_empty_course(course, monkeypatch, capsys):
    _write_index({"a": {"title": "A"}})
    _write_mirror({"a": {"target_canvas_id": 1}})
    monkeypatch.setattr(cm, "requests", FakeRequests(gets={"/modules": Resp(500, None)}))
    with pytest.raises(SystemExit):
        cm.cmd_pull()
    out = capsys.readouterr().out
    assert "Could not fetch target modules" in out and "Nothing to match" not in out
    assert json.loads(cm.MIRROR_INDEX.read_text())["mappings"], "a failed read leaves the earlier match alone"


@pytest.mark.parametrize("made_for,says", [("555", "is for course 555"), (None, "a course it doesn't name")])
def test_a_match_made_for_another_course_is_never_used(course, monkeypatch, capsys, made_for, says):
    """3.2.39's retro: point the folder at another second course, and the old item IDs went with it."""
    fp = "course/w1/intro.html"
    _write_item(fp, "x")
    _write_index({fp: {"title": "Intro", "type": "Page"}})
    _write_mirror({fp: {"target_page_url": "intro"}}, target_course_id=made_for)
    monkeypatch.setattr(cm, "requests", fake := FakeRequests(gets={"/courses/111": {"id": 111}}))
    assert cm.cmd_preview() == 1
    for step in (cm.cmd_status, cm.cmd_push):
        with pytest.raises(SystemExit) as stop:
            step()
        assert stop.value.code == 1
    out = capsys.readouterr().out
    assert out.count(says) == out.count(f"now set to course {TARGET}") == 3 and fake.writes() == []
    monkeypatch.setattr(cm, "TARGET_ID", "")
    cm.cmd_status()  # no second course set: what was saved is still shown
    assert "Mapped:" in capsys.readouterr().out


def test_pull_missing_env_exits(course, monkeypatch):
    monkeypatch.delenv("MASTER_COURSE_ID")
    _write_index({"a": {"title": "A"}})
    with pytest.raises(SystemExit):
        cm.cmd_pull()


# ---------------------------------------------------------------------------
# cmd_push — the write path
# ---------------------------------------------------------------------------

def _push(monkeypatch, fake, upsert=None, in_module=False):
    monkeypatch.setattr(cm, "requests", fake)
    calls = []

    def fake_upsert(base, hdr, target, title, body, published, **_kw):
        calls.append((target, title, body, published))
        return upsert or ("new-page", "created")

    monkeypatch.setattr(cm, "upsert_page", fake_upsert)
    monkeypatch.setattr(cm, "page_in_module", lambda *a, **k: in_module)
    try:
        cm.cmd_push()
    except SystemExit as stop:  # something failed: the run says so and exits 1
        calls.append(stop.code)
    return calls


def test_push_requires_mirror_mapping(course):
    _write_index({"a": {"title": "A"}})
    with pytest.raises(SystemExit):
        cm.cmd_push()


def test_push_mapped_assignment_puts_body_dates_and_points(course, monkeypatch, capsys):
    fp = "course/w1/hw.json"
    _write_item(fp, {"description": "<p>Do it</p>", "points_possible": 10, "published": False,
                     "due_at": "2026-01-02T00:00:00Z", "lock_at": None, "unlock_at": None})
    _write_index({fp: {"title": "HW", "type": "Assignment"}})
    _write_mirror({fp: {"target_canvas_id": 42}})
    fake = FakeRequests(gets={"/assignments/42": {"id": 42, "only_visible_to_overrides": False}})

    _push(monkeypatch, fake)

    puts = [c for c in fake.writes() if "/assignments/" in c[1]]
    assert len(puts) == 1
    assert puts[0][1] == f"{BASE}/api/v1/courses/{TARGET}/assignments/42"
    assert puts[0][2]["json"] == {"assignment": {
        "description": "<p>Do it</p>", "points_possible": 10, "published": False,
        "due_at": "2026-01-02T00:00:00Z", "lock_at": None, "unlock_at": None}}
    assert "1 updated, 0 skipped, 0 failed" in capsys.readouterr().out


def test_push_mapped_page_puts_body_and_published(course, monkeypatch):
    fp = "course/w1/intro.html"
    _write_item(fp, "<h1>Hi</h1>")
    _write_index({fp: {"title": "Intro", "type": "Page", "published": False}})
    _write_mirror({fp: {"target_page_url": "intro"}})
    fake = FakeRequests()

    _push(monkeypatch, fake)

    (put,) = [c for c in fake.writes() if "/pages/" in c[1]]
    assert put[1] == f"{BASE}/api/v1/courses/{TARGET}/pages/intro"
    assert put[2]["json"] == {"wiki_page": {"body": "<h1>Hi</h1>", "published": False}}


def test_push_discussion_maps_unlock_to_delayed_post(course, monkeypatch):
    fp = "course/w1/d.json"
    _write_item(fp, {"title": "Talk", "description": "msg", "unlock_at": "U", "lock_at": "L"})
    _write_index({fp: {"title": "Talk", "type": "Discussion"}})
    _write_mirror({fp: {"target_canvas_id": 8}})
    fake = FakeRequests()

    _push(monkeypatch, fake)

    (put,) = [c for c in fake.writes() if "/discussion_topics/" in c[1]]
    assert put[2]["json"] == {"title": "Talk", "message": "msg", "published": True,
                              "delayed_post_at": "U", "lock_at": "L"}


def test_push_quiz_sends_only_description_and_dates(course, monkeypatch):
    fp = "course/w1/q.json"
    _write_item(fp, {"description": "d", "due_at": "D", "points_possible": 99})
    _write_index({fp: {"title": "Q", "type": "Quiz"}})
    _write_mirror({fp: {"target_canvas_id": 3}})
    fake = FakeRequests(gets={"/quizzes/3": {"id": 3, "assignment_id": None}})

    _push(monkeypatch, fake)

    (put,) = [c for c in fake.writes() if "/quizzes/" in c[1]]
    assert put[2]["json"] == {"quiz": {"description": "d", "due_at": "D",
                                       "lock_at": None, "unlock_at": None}}


@pytest.mark.parametrize("kind, key, gets", [
    ("Assignment", "assignments", {"/assignments/3": {"only_visible_to_overrides": True}}),
    ("Quiz", "quizzes", {"/quizzes/3": {"assignment_id": 9, "only_visible_to_overrides": False},
                         "/assignments/9": {"only_visible_to_overrides": True}})])
def test_hidden_work_stays_hidden_and_isnt_sent_when_unreadable(course, monkeypatch, capsys, kind, key, gets):
    fp = "course/w1/x.json"
    _write_item(fp, {"description": "d", "due_at": "D"})
    _write_index({fp: {"title": "X", "type": kind}})
    _write_mirror({fp: {"target_canvas_id": 3}})
    fake = FakeRequests(gets=gets)
    _push(monkeypatch, fake)
    (put,) = [c for c in fake.writes() if f"/{key}/" in c[1]]
    assert next(iter(put[2]["json"].values()))["only_visible_to_overrides"] is True
    capsys.readouterr()
    fake = FakeRequests()  # every read answers 404
    _push(monkeypatch, fake)
    assert not [c for c in fake.writes() if f"/{key}/" in c[1]]
    out = capsys.readouterr().out
    assert "Nothing was sent to it" in out and "1 failed" in out


def test_push_failed_put_is_counted_failed(course, monkeypatch, capsys):
    fp = "course/w1/hw.json"
    _write_item(fp, {"description": "x"})
    _write_index({fp: {"title": "HW", "type": "Assignment"}})
    _write_mirror({fp: {"target_canvas_id": 42}})

    assert _push(monkeypatch, FakeRequests(gets={"/assignments/42": {"id": 42, "only_visible_to_overrides": False}}, put_status=500)) == [1]

    assert "0 updated, 0 skipped, 1 failed" in capsys.readouterr().out


def test_push_never_writes_unpushable_or_creates_unmapped_graded_items(course, monkeypatch, capsys):
    files = {
        "course/w1/nq.json": {"title": "NQ", "type": "NewQuiz"},
        "course/w1/tool.json": {"title": "Tool", "type": "ExternalTool"},
        "course/w1/hw.json": {"title": "HW", "type": "Assignment"},  # unmapped
        "course/w1/q.json": {"title": "Q", "type": "Quiz"},  # unmapped
    }
    for fp in files:
        _write_item(fp, {"description": "x"})
    _write_index(files)
    _write_mirror({"course/w1/nq.json": {"target_canvas_id": 1},
                   "course/w1/tool.json": {"target_canvas_id": 2}})
    fake = FakeRequests()

    _push(monkeypatch, fake)

    assert fake.writes() == []
    assert "0 updated, 4 skipped, 0 failed" in capsys.readouterr().out


def test_push_missing_local_file_is_skipped(course, monkeypatch, capsys):
    _write_index({"course/w1/gone.html": {"title": "Gone", "type": "Page"}})
    _write_mirror({"course/w1/gone.html": {"target_page_url": "gone"}})
    fake = FakeRequests()

    _push(monkeypatch, fake)

    assert fake.writes() == []
    assert "0 updated, 1 skipped" in capsys.readouterr().out


def test_push_new_page_without_exact_module_match_is_not_created(course, monkeypatch):
    fp = "course/w1/new.html"
    _write_item(fp, "<p>new</p>")
    _write_index({fp: {"title": "New", "type": "Page", "module_slug": "week-1-intro"}})
    _write_mirror({"other": {}})
    fake = FakeRequests(gets={"/modules": [{"id": 5, "name": "Week 1: Introduction"}]})

    upserts = _push(monkeypatch, fake)

    assert upserts == []
    assert fake.writes() == []


def test_push_new_page_upserts_then_links_to_module(course, monkeypatch):
    fp = "course/w1/new.html"
    _write_item(fp, "<p>new</p>")
    _write_index({fp: {"title": "New", "type": "Page", "module_slug": "week-1", "published": False}})
    _write_mirror({"other": {}})
    fake = FakeRequests(gets={"/modules": [{"id": 5, "name": "Week 1"}]})

    upserts = _push(monkeypatch, fake)

    assert upserts == [(TARGET, "New", "<p>new</p>", False)]
    (post,) = [c for c in fake.writes() if c[0] == "POST"]
    assert post[1] == f"{BASE}/api/v1/courses/{TARGET}/modules/5/items"
    assert post[2]["json"] == {"module_item": {"type": "Page", "page_url": "new-page", "position": 1}}


def test_push_new_page_already_in_module_is_not_relinked(course, monkeypatch):
    fp = "course/w1/new.html"
    _write_item(fp, "<p>new</p>")
    _write_index({fp: {"title": "New", "type": "Page", "module_slug": "week-1"}})
    _write_mirror({"other": {}})
    fake = FakeRequests(gets={"/modules": [{"id": 5, "name": "Week 1"}]})

    _push(monkeypatch, fake, upsert=("new", "updated"), in_module=True)

    assert [c for c in fake.writes() if c[0] == "POST"] == []


@pytest.mark.parametrize("action", ["ambiguous", "error:boom"])
def test_push_new_page_ambiguous_or_error_upsert_does_not_link(course, monkeypatch, capsys, action):
    fp = "course/w1/new.html"
    _write_item(fp, "<p>new</p>")
    _write_index({fp: {"title": "New", "type": "Page", "module_slug": "week-1"}})
    _write_mirror({"other": {}})
    fake = FakeRequests(gets={"/modules": [{"id": 5, "name": "Week 1"}]})

    _push(monkeypatch, fake, upsert=(None, action))

    assert fake.writes() == []
    out = capsys.readouterr().out
    assert ("1 skipped" in out) if action == "ambiguous" else ("1 failed" in out)


def test_push_course_settings_and_syllabus(course, monkeypatch):
    _write_item("course/_course.json", {"grading_standard_id": 12})
    _write_item("course/syllabus.html", "<p>syl</p>")
    # cmd_push requires non-empty files; give it one unpushable item
    _write_index({"x": {"type": "NewQuiz"}}, syllabus={"filepath": "course/syllabus.html"})
    _write_mirror({"x": {}})
    fake = FakeRequests()

    _push(monkeypatch, fake)

    course_puts = [c[2]["json"] for c in fake.writes()
                   if c[1] == f"{BASE}/api/v1/courses/{TARGET}"]
    assert course_puts == [
        {"course": {"grading_standard_id": 12}},
        {"course": {"show_announcements_on_home_page": False}},
        {"course": {"syllabus_body": "<p>syl</p>"}},
    ]


def test_push_module_structure_publish_state_items_and_sprint_prereqs(course, monkeypatch):
    _write_item("course/a/_module.json", {"title": "Sprint 1", "position": 1, "published": False,
                                          "items": [{"title": "Item A", "published": True, "position": 2}]})
    _write_item("course/b/_module.json", {"title": "Sprint 2", "position": 2, "items": []})
    _write_index({"x": {"type": "NewQuiz"}})
    _write_mirror({"x": {}})
    fake = FakeRequests(gets={"/modules": [
        {"id": 10, "name": "Sprint 1", "items": [{"id": 100, "title": "item a", "published": False,
                                                  "position": 1}]},
        {"id": 20, "name": "Sprint 2", "items": []},
    ]})

    _push(monkeypatch, fake)

    form = [(c[1].removeprefix(f"{BASE}/api/v1/courses/{TARGET}"), c[2]["data"])
            for c in fake.writes() if "data" in c[2]]
    assert form == [
        ("/modules/10", {"module[published]": "false", "module[skip_content_tags]": "true"}),
        ("/modules/10/items/100", {"module_item[published]": "true", "module_item[position]": 2}),
        ("/modules/20", {"module[published]": "true", "module[skip_content_tags]": "true"}),
        ("/modules/20", {"module[prerequisite_module_ids][]": 10}),
    ]
    # form-encoded writes must not claim a JSON content type
    assert all("Content-Type" not in c[2]["headers"] for c in fake.writes() if "data" in c[2])


@pytest.mark.parametrize("after, said, failed", [
    ({"published": False}, "unpublished → Done", 0),
    ({"published": True}, "Not done: Canvas answered OK, but didn't change it", 1),
    (None, "Unsure: it couldn't be read back", 1),
    (requests.ConnectionError("down"), "Unsure: it couldn't be read back", 1),
])
def test_a_modules_published_state_is_read_back(course, monkeypatch, capsys, after, said, failed):
    """#1128: Canvas ignored the setting this used to send, and it said OK."""
    _write_item("course/a/_module.json", {"title": "Week 1", "published": False, "items": []})
    _write_index({"x": {"type": "NewQuiz"}})
    _write_mirror({"x": {}})
    fake = FakeRequests(gets={"/modules": [{"id": 10, "name": "Week 1", "published": True, "items": []}],
                              "/modules/10": after if isinstance(after, dict) else Resp(500, None)})
    if isinstance(after, Exception):
        get = fake.get

        def drops(url, **kw):
            if url.endswith("/modules/10"):
                raise after
            return get(url, **kw)
        fake.get = drops
    _push(monkeypatch, fake)
    out = capsys.readouterr().out
    assert said in out and f"{failed} failed" in out


def test_two_modules_with_nearly_one_title_change_nothing(course, monkeypatch, capsys):
    """#961: each has its own folder now, and both would match the course's one."""
    _write_item("course/a/_module.json", {"title": "Week 1", "published": False, "items": []})
    _write_item("course/a-2/_module.json", {"title": "Week 1!", "published": False, "items": []})
    _write_index({"x": {"type": "NewQuiz"}})
    _write_mirror({"x": {}})
    fake = FakeRequests(gets={"/modules": [{"id": 10, "name": "Week 1", "published": True, "items": []}]})
    _push(monkeypatch, fake)
    out = capsys.readouterr().out
    assert out.count("another module whose title differs only") == 2 and "2 failed" in out and "→ Done" not in out


# --- the preview (#1195) ----------------------------------------------------------------

class Canvas(FakeRequests):
    """Keeps a new page, and puts it first in its module, as Canvas does."""

    def post(self, url, **kw):
        self.calls.append(("POST", url, kw))
        end = url.split("/api/v1")[1]
        new = {**next(iter(kw["json"].values()))}
        if end.endswith("/pages"):
            new["url"] = f"made-{len(self.calls)}"
            self.gets = {f"{end}/{new['url']}": new, **self.gets, end: [*self.gets[end], new]}
            return Resp(200, new)
        module = next(m for m in self.gets[f"/courses/{TARGET}/modules"] if f"/modules/{m['id']}/" in end)
        page = self.gets[f"/courses/{TARGET}/pages/{new['page_url']}"]
        for i in module["items"]:
            i["position"] += 1
        module["items"].insert(0, {"id": 90 + module["id"], "title": page["title"], "published": page["published"], **new})
        return Resp(200, new)


def _whole_course(course):
    """A course folder with every kind of change, and the target it's compared with."""
    def item(name, data):
        path = course / "course" / "week-1" / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(data if isinstance(data, str) else json.dumps(data))
        return f"course/week-1/{name}"
    (course / "course" / "_course.json").write_text(json.dumps({"grading_standard_id": 5}))
    (course / "course" / "home.html").write_text("<p>New home</p>")
    (course / "course" / "syllabus.html").write_text("<p>Same</p>")
    files = {
        item("old.html", "<p>new text</p>"): {"type": "Page", "title": "Old page"},
        item("fresh.html", "<p>fresh</p>"): {"type": "Page", "title": "Fresh page", "module_slug": "week-1"},
        item("fresh2.html", "<p>other</p>"): {"type": "Page", "title": "Fresh page", "module_slug": "sprint-1"},
        item("lost.html", "<p>lost</p>"): {"type": "Page", "title": "Lost page", "module_slug": "no-such"},
        item("essay.json", {"description": "Write", "points_possible": 10, "due_at": "2027-02-01T06:59:00Z"}):
            {"type": "Assignment", "title": "Essay"},
        item("talk.json", {"title": "Talk", "message": "Hi"}): {"type": "Discussion", "title": "Talk"},
        item("quiz.json", {"description": "Q"}): {"type": "Quiz", "title": "Quiz 1"},
        item("nq.json", {}): {"type": "NewQuiz", "title": "New quiz"},
        item("extra.json", {}): {"type": "Assignment", "title": "Only here"},
        "course/week-1/gone.html": {"type": "Page", "title": "Gone page"}}
    _write_index(files, homepage={"filepath": "course/home.html"}, syllabus={"filepath": "course/syllabus.html"})
    ids = {"old": {"target_page_url": "old"}, "essay": {"target_canvas_id": 1}, "talk": {"target_canvas_id": 2},
           "quiz": {"target_canvas_id": 3}, "nq": {"target_canvas_id": 4}}
    _write_mirror({f: ids[Path(f).stem] for f in files if Path(f).stem in ids}, homepage={"page_url": "home", "title": "Home"})
    for folder, title, more in (("week-1", "Week 1", {"items": [{"title": "Essay", "published": True, "position": 1},
                                                             {"title": "Talk", "published": True, "position": 2},
                                                             {"title": "Fresh page", "published": True, "position": 3},
                                                             {"title": "Publisher", "type": "ExternalTool", "position": 5},
                                                             {"title": "Link", "type": "ExternalUrl", "position": 4}]}),
                                ("sprint-1", "Sprint 1", {}), ("sprint-2", "Sprint 2", {}), ("twins", "Twins", {}),
                                ("alone", "Alone", {})):
        (course / "course" / folder).mkdir(exist_ok=True)
        (course / "course" / folder / "_module.json").write_text(json.dumps({"title": title, "published": True, **more}))
    c = f"/courses/{TARGET}"
    return Canvas({
        "/courses/111": {"id": 111}, f"{c}/settings": {"show_announcements_on_home_page": True},
        f"{c}/modules": [
            {"id": 11, "name": "Week 1", "published": False, "items": [
                {"id": 71, "title": "Essay", "published": False, "position": 1},
                {"id": 72, "title": "Talk", "published": True, "position": 2},
                {"id": 73, "title": "Link", "published": None, "position": 3}]},
            {"id": 12, "name": "Sprint 1", "published": True, "items": []},
            {"id": 13, "name": "Sprint 2", "published": True, "items": [], "prerequisite_module_ids": []},
            {"id": 14, "name": "Twins", "items": []}, {"id": 15, "name": "twins!", "items": []}],
        c: {"id": 999, "grading_standard_id": 5, "syllabus_body": "<p>Same</p>"},
        f"{c}/pages/home": {"body": "<p>Old home</p>"}, f"{c}/pages/old": {"body": "<p>old</p>", "published": True},
        f"{c}/pages": [], f"{c}/modules/11/items": [], f"{c}/modules/12/items": [],
        f"{c}/assignments/1": {"description": "Write", "points_possible": 8.0, "published": True,
                               "due_at": "2027-01-25T06:59:00Z"},
        f"{c}/discussion_topics/2": {"title": "Talk", "message": "Hi", "published": True},
        f"{c}/quizzes/3": {"description": "Q", "due_at": None}})


PLAN = """\
SAME setting Grading scheme
UPDATE setting Home page (announcements on the home page: off)
UPDATE home page Home (text)
SAME syllabus Syllabus
UPDATE Page Old page (text)
CREATE Page Fresh page
CREATE module item Fresh page
UPDATE Page Fresh page (text)
CREATE module item Fresh page
SKIP Page Lost page: no single module in the target matches its module
UPDATE Assignment Essay (points, due date)
SAME Discussion Talk
SAME Quiz Quiz 1
SKIP New Quiz New quiz: Canvas's API can't send it
SKIP Assignment Only here: it isn't in the target, and this tool only creates pages there
SKIP Page Gone page: its file isn't in the course folder
SKIP module Alone: no module in the target has this title
SKIP module Twins: 2 modules in the target share this title
UPDATE module Week 1 (published)
UPDATE module item Essay (published, order)
UPDATE module item Talk (order)
UPDATE module item Fresh page (order)
SKIP module item Publisher: it isn't in the target's module, and only new pages are added
SKIP ExternalUrl Link: only its order and whether it's published are sent
UPDATE module Sprint 2 (prerequisite)"""


def test_the_preview_lists_every_change_and_sends_nothing(course, monkeypatch, capsys):
    fake = _whole_course(course)
    monkeypatch.setattr(cm, "requests", fake)
    monkeypatch.setattr("builtins.input", lambda *a: pytest.fail("a preview never asks"))
    assert cm.cmd_preview() == 0
    out = capsys.readouterr().out
    lines = [line for line in out.splitlines() if line.split(" ")[0] in ("UPDATE", "CREATE", "SAME", "SKIP")]
    assert sorted(lines) == sorted(PLAN.splitlines())
    assert fake.writes() == [] and "nothing was changed" in out and cm._plan is None


def test_every_request_the_update_sends_is_in_the_preview(course, monkeypatch, capsys):
    """The update's own requests, one line each: the preview can't leave one out."""
    monkeypatch.setattr(cm, "requests", _whole_course(course))
    cm.cmd_preview()
    planned = [line for line in capsys.readouterr().out.splitlines() if line.startswith(("UPDATE", "CREATE", "SAME"))]
    fake = _whole_course(course)
    monkeypatch.setattr(cm, "requests", fake)
    monkeypatch.setattr("builtins.input", lambda *a: "")
    with pytest.raises(SystemExit):  # the stand-in's modules never change, so the read-back fails
        cm.cmd_push()
    assert len(fake.writes()) == len(planned)
    out = capsys.readouterr().out
    assert "Modules not sent:" in out and "Twins: 2 modules in the target share this title" in out


@pytest.mark.parametrize("unread", ["/courses/111", f"/courses/{TARGET}/modules", f"/courses/{TARGET}/settings",
                                    f"/courses/{TARGET}/assignments/1", f"/courses/{TARGET}/pages/old",
                                    f"/courses/{TARGET}/quizzes/3", f"/courses/{TARGET}/discussion_topics/2"])
def test_a_preview_that_couldnt_read_everything_isnt_one(course, monkeypatch, capsys, unread):
    fake = _whole_course(course)
    fake.gets[unread] = Resp(500, None)
    monkeypatch.setattr(cm, "requests", fake)
    assert cm.cmd_preview() == 1
    out = capsys.readouterr().out
    assert out.startswith("No preview") and "couldn't be read" in out and len(out.splitlines()) < 3
    assert fake.writes() == [] and cm._plan is None


def test_a_preview_that_breaks_doesnt_leave_the_tool_in_preview(course, monkeypatch):
    monkeypatch.setattr(cm, "requests", _whole_course(course))
    (course / "course" / "week-1" / "essay.json").write_text("{not json")
    with pytest.raises(json.JSONDecodeError):
        cm.cmd_preview()
    assert cm._plan is None and cm._made == {}


def test_a_folder_that_isnt_ready_gives_no_preview(course, monkeypatch, capsys):
    monkeypatch.setattr(cm, "requests", fake := _whole_course(course))
    _write_mirror({}, target_course_id=None)
    assert cm.cmd_preview() == 1
    assert "Run --pull first" in capsys.readouterr().out and fake.writes() == []


def test_a_missing_home_page_or_syllabus_is_listed(course, monkeypatch, capsys):
    monkeypatch.setattr(cm, "requests", _whole_course(course))
    (course / "course" / "home.html").unlink()
    (course / "course" / "syllabus.html").unlink()
    assert cm.cmd_preview() == 0
    _write_mirror(json.loads(cm.MIRROR_INDEX.read_text())["mappings"])
    assert cm.cmd_preview() == 0
    out = capsys.readouterr().out
    for line in ("SKIP home page Home page: its file", "SKIP syllabus Syllabus: its file", "SKIP home page Home page: the target has none"):
        assert line in out


def test_unread_modules_arent_taken_for_none(course, monkeypatch, capsys):
    fake = _whole_course(course)
    fake.gets[f"/courses/{TARGET}/modules"] = Resp(500, None)
    monkeypatch.setattr(cm, "requests", fake)
    with pytest.raises(SystemExit):
        cm.cmd_push()
    out = capsys.readouterr().out
    assert "no new page was added" in out and "none were changed" in out
    assert not [c for c in fake.writes() if "/modules/" in c[1]]


@pytest.mark.parametrize("other", ["--update", "--pull", "--status"])
def test_a_preview_goes_on_its_own(course, monkeypatch, capsys, other):
    monkeypatch.setattr(cm, "requests", fake := _whole_course(course))
    monkeypatch.setattr(sys, "argv", ["course_mirror.py", "--preview", other])
    with pytest.raises(SystemExit) as stop:
        cm.main()
    assert stop.value.code == 2 and "on its own" in capsys.readouterr().err and fake.calls == []


@pytest.mark.parametrize("a, b, same", [("true", True, True), ("true", False, False), (10, 10.0, True), (10, 8.0, False),
                                        (None, "", True), ([13], ["13"], True), ([13], [], False), (" x", "x", True)])
def test_what_counts_as_the_same(a, b, same):
    assert cm._same(a, b) is same

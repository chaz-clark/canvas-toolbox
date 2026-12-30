"""#956: module settings go through the course folder. A refresh records each
module's prerequisites (by title), requirement mode, sequential order and each item's
completion requirement in its _module.json; changing them there is a change the
status check lists; an update checks Canvas, sends them form-encoded and reads them
back, because Canvas answers 200 and drops what it won't keep (seen on a local
Canvas). Also #959: a module whose items Canvas leaves out is read item by item."""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
import _sync_state  # noqa: E402
import canvas_sync  # noqa: E402


class _R:
    def __init__(self, status, body=None):
        self.status_code, self.body = status, body
        self.text, self.headers = json.dumps(body if body is not None else {}), {}

    def json(self):
        return self.body


def _modules():
    return {
        26: {"id": 26, "name": "Week 1 (fake)", "position": 1, "published": True,
             "prerequisite_module_ids": [], "require_sequential_progress": False,
             "requirement_type": "all",
             "items": [{"id": 49, "type": "Page", "title": "Reading (fake)", "position": 1,
                        "completion_requirement": {"type": "must_view"}},
                       {"id": 50, "type": "Assignment", "title": "Lab 1 (fake)", "position": 2,
                        "content_id": 7, "completion_requirement": None,
                        "content_details": {"points_possible": 10.0}},
                       {"id": 51, "type": "Discussion", "title": "Chat (fake)", "position": 3,
                        "content_id": 8, "completion_requirement": {"type": "must_contribute"},
                        "content_details": {}}]},
        27: {"id": 27, "name": "Week 2 (fake)", "position": 2, "published": True,
             "prerequisite_module_ids": [], "require_sequential_progress": False,
             "requirement_type": "all", "items": []},
    }


class FakeCanvas:
    """Course 29's modules, keeping only what Canvas keeps: an earlier module as a
    prerequisite, a graded requirement on graded work (on anything else it clears the
    requirement), and never requirement_count (not a Canvas Career course)."""

    def __init__(self):
        self.mods = _modules()
        self.sent: list = []
        self.down = False      # Canvas doesn't answer reads
        self.omit_items = False  # #959: a module too large for include[]=items
        self.page_size = 0       # items per page when reading a module's items
        self.refuse: set = set()  # paths Canvas refuses to give (403)

    def _item(self, iid):
        for m in self.mods.values():
            for it in m["items"]:
                if it["id"] == iid:
                    return it
        return None

    def __call__(self, method, url, **kw):
        path = url.split("/api/v1", 1)[1].split("?", 1)[0]
        parts = path.strip("/").split("/")
        if self.down and method == "GET":
            raise canvas_sync._cr.requests.ConnectionError("down")
        if method == "GET" and path in self.refuse:
            return _R(403, {"errors": [{"message": "user not authorized"}]})
        if method == "PUT":
            form = list(kw.get("data") or [])
            self.sent.append((path, form))
            if len(parts) == 6 and parts[4] == "items":
                self._put_item(int(parts[5]), dict(form))
                return _R(200, {})
            self._put_module(self.mods[int(parts[3])], form)
            return _R(200, {})
        if path == "/courses/29":
            return _R(200, {"id": 29, "name": "Fake 956", "course_code": "FAKE 956"})
        if path == "/courses/29/modules":
            out = copy.deepcopy(list(self.mods.values()))
            if self.omit_items:
                for m in out:
                    m["items_count"] = len(m.pop("items"))
            return _R(200, out)
        if len(parts) == 4 and parts[2] == "modules":
            m = self.mods.get(int(parts[3]))
            if m is None:
                return _R(404, {"errors": [{"message": "not found"}]})
            return _R(200, {k: v for k, v in copy.deepcopy(m).items() if k != "items"})
        if len(parts) == 5 and parts[4] == "items":
            items = copy.deepcopy(self.mods[int(parts[3])]["items"])
            if not self.page_size:
                return _R(200, items)
            page = int(url.split("page=", 1)[1]) if "page=" in url else 1
            r = _R(200, items[(page - 1) * self.page_size:page * self.page_size])
            if page * self.page_size < len(items):
                r.headers["Link"] = f'<https://c.invalid/api/v1{path}?page={page + 1}>; rel="next"'
            return r
        if path in ("/courses/29/settings", "/courses/29/late_policy"):
            return _R(200, {})
        if path == "/courses/29/discussion_topics/8":
            return _R(200, {"id": 8, "title": "Chat (fake)", "message": "<p>Chat</p>",
                            "published": True})
        if path == "/courses/29/assignments/7":
            return _R(200, {"id": 7, "name": "Lab 1 (fake)", "description": "<p>Lab</p>",
                            "points_possible": 10, "published": True})
        return _R(200, [])

    def _put_module(self, m, form):
        ids = [int(v) for k, v in form if k == "module[prerequisite_module_ids][]"]
        if ids or ("module[prerequisite_module_ids]", "") in form:
            m["prerequisite_module_ids"] = [
                i for i in ids if self.mods[i]["position"] < m["position"]]
        for k, v in form:
            if k == "module[require_sequential_progress]":
                m["require_sequential_progress"] = v == "true"
            if k == "module[requirement_count]" and "requirement_count" in m:
                # only a Canvas Career course's modules carry and take it (L62)
                m["requirement_count"] = int(v) if v else None
                m["requirement_type"] = "one" if v == "1" else "all"

    def _put_item(self, iid, form):
        it = self._item(iid)
        if form.get("module_item[completion_requirement]") == "":
            it["completion_requirement"] = None
            return
        kind = form.get("module_item[completion_requirement][type]")
        if kind in ("must_submit", "min_score", "min_percentage") and \
                "points_possible" not in (it.get("content_details") or {}):
            it["completion_requirement"] = None
            return
        req = {"type": kind}
        if kind in ("min_score", "min_percentage"):
            req[kind] = float(form[f"module_item[completion_requirement][{kind}]"])
        it["completion_requirement"] = req


@pytest.fixture
def folder(tmp_path, monkeypatch):
    fake = FakeCanvas()
    monkeypatch.chdir(tmp_path)
    Path("canvas-copy").mkdir()
    monkeypatch.setattr(canvas_sync, "_http", fake)
    monkeypatch.setattr(canvas_sync, "CANVAS_BASE_URL", "https://c.invalid")
    monkeypatch.setattr(canvas_sync, "CANVAS_COURSE_ID", "29")
    monkeypatch.setattr(canvas_sync, "COURSE_DIR", Path("canvas-copy"))
    monkeypatch.setattr(canvas_sync, "COURSE_SRC_DIR", Path("course-text"))
    monkeypatch.setattr(canvas_sync, "INDEX_PATH", Path(".canvas/index.json"))
    monkeypatch.setattr(canvas_sync, "_check_env", lambda: None)
    monkeypatch.setattr(_sync_state, "INDEX_PATH", Path(".canvas/index.json"))
    monkeypatch.setattr(_sync_state._folders, "folder", lambda kind, root=".": Path(
        {"canvas": "canvas-copy", "text": "course-text"}.get(kind, "instructor-files")))
    monkeypatch.setenv("CANVAS_SYNC_NO_PROMPT", "1")
    canvas_sync.cmd_init()
    return fake


def _mod_file(name="week-2-fake"):
    return Path("canvas-copy") / name / "_module.json"


def _edit(change, name="week-2-fake"):
    p = _mod_file(name)
    d = json.loads(p.read_text())
    change(d)
    p.write_text(json.dumps(d, indent=2))
    return p


def _item(d, title):
    return next(i for i in d["items"] if i["title"] == title)


def _status(capsys):
    capsys.readouterr()
    canvas_sync.cmd_status()
    return capsys.readouterr().out


def test_a_refresh_records_the_settings_in_the_module_file(folder):
    d = json.loads(_mod_file("week-1-fake").read_text())
    assert d["prerequisites"] == [] and d["requirement_mode"] == "all"
    assert d["require_sequential_progress"] is False
    assert _item(d, "Reading (fake)")["completion_requirement"] == {"type": "must_view"}
    assert _item(d, "Lab 1 (fake)")["completion_requirement"] is None


def test_a_freshly_refreshed_folder_has_no_change(folder, capsys):
    assert "Nothing to update" in _status(capsys)


def test_prerequisites_are_kept_by_title(folder):
    folder.mods[27]["prerequisite_module_ids"] = [26]
    canvas_sync.cmd_init()
    assert json.loads(_mod_file().read_text())["prerequisites"] == ["Week 1 (fake)"]


def test_a_folder_refreshed_by_an_older_toolkit_shows_no_change(folder, capsys):
    index = json.loads(Path(".canvas/index.json").read_text())
    for m in index["modules"]:
        m.pop("settings")
    Path(".canvas/index.json").write_text(json.dumps(index))
    _edit(lambda d: d.update(require_sequential_progress=True))
    assert "Nothing to update" in _status(capsys)


def test_a_change_is_listed_sent_and_read_back(folder, capsys):
    p = _edit(lambda d: d.update(prerequisites=["Week 1 (fake)"],
                                 require_sequential_progress=True))
    _edit(lambda d: _item(d, "Lab 1 (fake)").update(
        completion_requirement={"type": "min_score", "min_score": 7}), "week-1-fake")
    out = _status(capsys)
    assert "Module settings" in out and str(p) in out
    canvas_sync.cmd_push()
    out = capsys.readouterr().out
    assert out.count("    OK") == 2 and "Chat (fake)" not in out
    assert folder.mods[27]["prerequisite_module_ids"] == [26]
    assert folder.mods[27]["require_sequential_progress"] is True
    assert folder.mods[26]["items"][1]["completion_requirement"] == {"type": "min_score",
                                                                     "min_score": 7.0}
    assert ("/courses/29/modules/27", [("module[prerequisite_module_ids][]", 26),
                                       ("module[require_sequential_progress]", "true")]) in folder.sent
    assert "Nothing to update" in _status(capsys)
    canvas_sync.cmd_init()  # a refresh brings back exactly what was sent
    assert "Nothing to update" in _status(capsys)


def test_clearing_a_requirement_blanks_the_whole_object(folder, capsys):
    _edit(lambda d: _item(d, "Reading (fake)").update(completion_requirement=None), "week-1-fake")
    canvas_sync.cmd_push()
    assert folder.sent == [("/courses/29/modules/26/items/49",
                            [("module_item[completion_requirement]", "")])]
    assert folder.mods[26]["items"][0]["completion_requirement"] is None


def test_bad_values_are_refused_before_anything_is_sent(folder, capsys):
    _edit(lambda d: d.update(prerequisites=["Week 9 (fake)"]))
    _edit(lambda d: (_item(d, "Reading (fake)").update(completion_requirement={"type": "must_submit"}),
                     _item(d, "Lab 1 (fake)").update(completion_requirement={"type": "min_score"})),
          "week-1-fake")
    capsys.readouterr()
    canvas_sync.cmd_push()
    out = capsys.readouterr().out
    assert folder.sent == []
    assert 'prerequisite "Week 9 (fake)" matches no module' in out
    assert '"Reading (fake)" isn\'t graded, so it can\'t have must_submit' in out
    assert '"Lab 1 (fake)": min_score needs a number' in out
    assert "Not tried because a value in it can't be sent" in out and "Not done" not in out
    assert "Nothing to update" not in out


def test_a_later_module_as_a_prerequisite_is_refused(folder, capsys):
    _edit(lambda d: d.update(prerequisites=["Week 2 (fake)"]), "week-1-fake")
    canvas_sync.cmd_push()
    assert folder.sent == [] and "isn't an earlier module" in capsys.readouterr().out


def test_an_unknown_requirement_type_or_mode_is_refused(folder, capsys):
    _edit(lambda d: (d.update(requirement_mode="any"),
                     _item(d, "Lab 1 (fake)").update(completion_requirement="must_finish")),
          "week-1-fake")
    canvas_sync.cmd_push()
    out = capsys.readouterr().out
    assert folder.sent == [] and 'use "all" (complete all)' in out
    assert '"Lab 1 (fake)": "must_finish" isn\'t a requirement Canvas has' in out


def test_complete_one_that_canvas_ignores_is_reported_not_applied(folder, capsys):
    p = _edit(lambda d: d.update(requirement_mode="one"), "week-1-fake")
    canvas_sync.cmd_push()
    out = capsys.readouterr().out
    assert ("/courses/29/modules/26", [("module[requirement_count]", "1")]) in folder.sent
    assert "Not done: Canvas didn't keep \"complete all\" or \"complete one\"" in out
    assert "Not done" in out and str(p) in _status(capsys)  # still listed as changed


def test_settings_changed_in_canvas_are_left_alone_unless_overwritten(folder, capsys):
    folder.mods[27]["require_sequential_progress"] = True  # changed in Canvas
    p = _edit(lambda d: d.update(prerequisites=["Week 1 (fake)"]))
    canvas_sync.cmd_push()
    out = capsys.readouterr().out
    assert folder.sent == [] and "changed in Canvas since your last refresh" in out
    canvas_sync.cmd_push(overwrite=[str(p)])
    assert folder.mods[27]["prerequisite_module_ids"] == [26]
    assert folder.mods[27]["require_sequential_progress"] is False  # the folder's wins


def test_a_read_back_that_fails_is_unsure(folder, capsys, monkeypatch):
    _edit(lambda d: d.update(require_sequential_progress=True))
    real = canvas_sync._canvas_module
    calls = []

    def flaky(mid):
        calls.append(mid)
        return real(mid) if len(calls) == 1 else (None, -1)
    monkeypatch.setattr(canvas_sync, "_canvas_module", flaky)
    canvas_sync.cmd_push()
    out = capsys.readouterr().out
    assert folder.mods[27]["require_sequential_progress"] is True
    assert "Unsure: sent, but Canvas couldn't be read back" in out


def test_canvas_down_sends_nothing(folder, capsys):
    _edit(lambda d: d.update(require_sequential_progress=True))
    folder.down = True
    canvas_sync.cmd_push()
    assert folder.sent == [] and "Canvas couldn't be checked" in capsys.readouterr().out


def test_an_update_for_one_module_sends_only_it(folder, capsys):
    _edit(lambda d: d.update(require_sequential_progress=True))
    _edit(lambda d: d.update(require_sequential_progress=True), "week-1-fake")
    canvas_sync.cmd_push(target="week-2-fake")
    assert [p for p, _ in folder.sent] == ["/courses/29/modules/27"]


def test_a_refresh_warns_before_dropping_unsent_settings(folder, capsys):
    p = _edit(lambda d: d.update(require_sequential_progress=True))
    capsys.readouterr()
    with pytest.raises(SystemExit):
        canvas_sync.cmd_init()
    assert str(p) in capsys.readouterr().out
    assert json.loads(p.read_text())["require_sequential_progress"] is True


def test_a_large_module_is_read_item_by_item(folder):
    folder.omit_items = True  # #959
    canvas_sync.cmd_init()
    d = json.loads(_mod_file("week-1-fake").read_text())
    assert [i["title"] for i in d["items"]] == ["Reading (fake)", "Lab 1 (fake)", "Chat (fake)"]


def test_requirement_values_compare_as_canvas_gives_them():
    rv = _sync_state.requirement_value
    assert rv({"type": "min_score", "min_score": 5, "completed": False}) == {
        "type": "min_score", "min_score": 5.0}
    assert rv("must_view") == {"type": "must_view"}
    assert rv({}) is None and rv("") is None


def test_an_ungraded_discussion_cant_get_a_graded_requirement(folder, capsys):
    _edit(lambda d: _item(d, "Chat (fake)").update(completion_requirement="must_submit"),
          "week-1-fake")
    canvas_sync.cmd_push()
    out = capsys.readouterr().out
    assert folder.sent == [] and '"Chat (fake)" isn\'t graded' in out
    assert folder.mods[26]["items"][2]["completion_requirement"] == {"type": "must_contribute"}


def test_a_requirement_canvas_drops_says_the_old_one_is_gone(folder, capsys, monkeypatch):
    # Should a graded item read as ungraded in Canvas, the read-back says what was lost.
    monkeypatch.setattr(canvas_sync, "_module_settings_problems", lambda *a: ([], []))
    _edit(lambda d: _item(d, "Chat (fake)").update(completion_requirement="must_submit"),
          "week-1-fake")
    canvas_sync.cmd_push()
    assert "and it removed the requirement the item had" in capsys.readouterr().out


def test_a_prerequisite_matching_two_modules_is_refused(folder, capsys):
    folder.mods[28] = {"id": 28, "name": "Week 1 (fake)", "position": 3, "published": True,
                       "prerequisite_module_ids": [], "require_sequential_progress": False,
                       "requirement_type": "all", "items": []}
    _edit(lambda d: d.update(prerequisites=["Week 1 (fake)"]))
    canvas_sync.cmd_push()
    assert folder.sent == [] and "matches 2 modules" in capsys.readouterr().out


def test_an_unchanged_prerequisite_never_blocks_another_change(folder, capsys):
    folder.mods[27]["prerequisite_module_ids"] = [26]
    canvas_sync.cmd_init()
    folder.mods[29] = {"id": 29, "name": "Week 1 (fake)", "position": 4, "published": True,
                       "prerequisite_module_ids": [], "require_sequential_progress": False,
                       "requirement_type": "all", "items": []}  # a second "Week 1" later
    _edit(lambda d: d.update(require_sequential_progress=True))
    canvas_sync.cmd_push()
    assert folder.mods[27]["require_sequential_progress"] is True
    assert "    OK" in capsys.readouterr().out


def test_clearing_prerequisites(folder, capsys):
    folder.mods[27]["prerequisite_module_ids"] = [26]
    canvas_sync.cmd_init()
    _edit(lambda d: d.update(prerequisites=[]))
    canvas_sync.cmd_push()
    assert folder.sent == [("/courses/29/modules/27", [("module[prerequisite_module_ids]", "")])]
    assert folder.mods[27]["prerequisite_module_ids"] == []


def test_an_item_left_out_of_the_file_is_no_change(folder, capsys):
    _edit(lambda d: d.update(items=[i for i in d["items"] if i["title"] != "Lab 1 (fake)"]),
          "week-1-fake")
    assert "Nothing to update" in _status(capsys)


def test_settings_made_in_canvas_too_are_already_there(folder, capsys):
    # The instructor did it in Canvas, as an update told them to, and in the file.
    folder.mods[27]["require_sequential_progress"] = True
    _edit(lambda d: d.update(require_sequential_progress=True))
    canvas_sync.cmd_push()
    assert folder.sent == [] and "Canvas already has these settings" in capsys.readouterr().out
    assert "Nothing to update" in _status(capsys)


def test_a_module_file_refreshes_on_its_own(folder, capsys):
    folder.mods[27]["require_sequential_progress"] = True  # changed in Canvas
    p = _edit(lambda d: d.update(prerequisites=["Week 1 (fake)"]))
    canvas_sync.cmd_pull(str(p))
    d = json.loads(p.read_text())
    assert d["require_sequential_progress"] is True and d["prerequisites"] == []
    assert "Nothing to update" in _status(capsys)


def test_modules_with_nearly_the_same_title_each_have_a_folder(folder, capsys):
    """#961: they shared one, and the second's file replaced the first's."""
    folder.mods[28] = {"id": 28, "name": "Week 2 (fake)!", "position": 3, "published": True,
                       "prerequisite_module_ids": [26], "require_sequential_progress": True,
                       "requirement_type": "all", "items": []}
    capsys.readouterr()
    canvas_sync.cmd_init()
    root = Path("canvas-copy")

    def ids():
        return {d.name: json.loads((d / "_module.json").read_text())["canvas_id"]
                for d in root.iterdir() if (d / "_module.json").exists()}
    assert ids()["week-2-fake"] == 27 and ids()["week-2-fake-2"] == 28
    assert "Nothing to update" in _status(capsys)
    folder.mods = dict(sorted(folder.mods.items(), key=lambda kv: -kv[0]))  # Canvas's order changes
    canvas_sync.cmd_init()
    assert ids()["week-2-fake"] == 27 and ids()["week-2-fake-2"] == 28  # each keeps its own
    del folder.mods[27]
    canvas_sync.cmd_init()
    assert ids()["week-2-fake"] == 28  # no clash now: it takes its own name


def test_a_large_module_is_read_page_by_page(folder):
    folder.omit_items, folder.page_size = True, 1  # #959
    canvas_sync.cmd_init()
    d = json.loads(_mod_file("week-1-fake").read_text())
    assert [i["title"] for i in d["items"]] == ["Reading (fake)", "Lab 1 (fake)", "Chat (fake)"]

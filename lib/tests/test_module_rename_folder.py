"""A module's title goes through the course folder: change "title" in its _module.json,
and the status check lists it and the course's update sends it (form-encoded
module[name]), after its other module settings, then reads the module back. A title
another module has, or one that would give the same folder, is refused before
anything is sent. A refresh then moves the module's folders to the name its new
title gives, whoever renamed it, so nothing is left behind in the old folder (a second
_module.json there showed the module twice)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _sync_state  # noqa: E402
import canvas_sync  # noqa: E402
from test_module_settings_folder_956 import _R, FakeCanvas, folder  # noqa: E402,F401


@pytest.fixture
def canvas(folder, monkeypatch):
    """Course 29's Canvas, which also keeps a module's new name (unless told not to),
    and can refuse every change."""
    folder.keep_old_name = False
    folder.refuse_puts = False
    put_module = folder._put_module

    def _put_module(m, form):
        for k, v in form:
            if k == "module[name]" and not folder.keep_old_name:
                m["name"] = v
        put_module(m, form)
    monkeypatch.setattr(folder, "_put_module", _put_module)

    def _http(method, url, **kw):
        if method == "PUT" and folder.refuse_puts:
            folder.sent.append((url.split("/api/v1", 1)[1], list(kw.get("data") or [])))
            return _R(400, {"errors": [{"message": "refused"}]})
        return folder(method, url, **kw)
    monkeypatch.setattr(canvas_sync, "_http", _http)
    return folder


def _mod_file(name="week-2-fake"):
    return Path("canvas-copy") / name / "_module.json"


def _retitle(title, name="week-2-fake"):
    p = _mod_file(name)
    d = json.loads(p.read_text())
    d["title"] = title
    p.write_text(json.dumps(d, indent=2))
    return p


def _status(capsys):
    capsys.readouterr()
    canvas_sync.cmd_status()
    return capsys.readouterr().out


def _push(capsys, **kw):
    capsys.readouterr()
    code = canvas_sync.cmd_push(**kw)
    return code, capsys.readouterr().out


def test_a_new_title_is_listed_sent_and_read_back(canvas, capsys):
    p = _retitle("Week 2: Wrap-Up (fake)")
    out = _status(capsys)
    assert "[Module title]" in out and str(p) in out
    code, out = _push(capsys)
    assert canvas.sent == [("/courses/29/modules/27", [("module[name]", "Week 2: Wrap-Up (fake)")])]
    assert canvas.mods[27]["name"] == "Week 2: Wrap-Up (fake)"
    assert '"Week 2 (fake)" to "Week 2: Wrap-Up (fake)"' in out
    assert "Done: Canvas shows the module as \"Week 2: Wrap-Up (fake)\"" in out
    assert "canvas_sync.py --pull" in out and "course_quality_check.py" in out
    assert code == 0
    assert "Nothing to update" in _status(capsys)


def test_the_refresh_after_a_rename_moves_the_module_folders(canvas, capsys):
    old_text = sorted(p.name for p in (Path("course-text") / "week-1-fake").iterdir())
    assert old_text  # the course text of its assignment and discussion
    (Path("canvas-copy") / "week-1-fake" / "notes.txt").write_text("my notes")
    _retitle("Week 1: Start Here (fake)", "week-1-fake")
    canvas_sync.cmd_push()
    capsys.readouterr()
    canvas_sync.cmd_init()
    out = capsys.readouterr().out
    new = Path("canvas-copy") / "week-1-start-here-fake"
    assert not (Path("canvas-copy") / "week-1-fake").exists()
    assert not (Path("course-text") / "week-1-fake").exists()
    assert json.loads((new / "_module.json").read_text())["title"] == "Week 1: Start Here (fake)"
    assert (new / "lab-1-fake.json").exists() and (new / "notes.txt").read_text() == "my notes"
    assert sorted(p.name for p in (Path("course-text") / "week-1-start-here-fake").iterdir()) \
        == old_text
    ids = [json.loads(f.read_text())["canvas_id"] for f in Path("canvas-copy").glob("*/_module.json")]
    assert sorted(ids) == [26, 27]  # each module once
    assert "canvas-copy/week-1-fake/ is now canvas-copy/week-1-start-here-fake/" in out
    assert "moved aside" not in out and "[deleted]" not in out
    assert not Path(".canvas/removed").exists()
    assert "Nothing to update" in _status(capsys)


def test_a_module_renamed_in_canvas_moves_its_folders_too(canvas, capsys):
    canvas.mods[26]["name"] = "Week 1 renamed in Canvas (fake)"
    canvas_sync.cmd_init()
    names = sorted(p.name for p in Path("canvas-copy").iterdir() if p.is_dir())
    assert names == ["week-1-renamed-in-canvas-fake", "week-2-fake"]
    assert sorted(p.name for p in Path("course-text").iterdir()) == [
        "week-1-renamed-in-canvas-fake"]
    assert "Nothing to update" in _status(capsys)


def test_a_folder_already_holding_the_new_name_is_left_and_the_old_module_file_goes(
        canvas, capsys):
    Path("canvas-copy/week-1-renamed-fake").mkdir()
    canvas.mods[26]["name"] = "Week 1 renamed (fake)"
    capsys.readouterr()
    canvas_sync.cmd_init()
    out = capsys.readouterr().out
    assert "week-1-renamed-fake/ is still there" in out and "old _module.json" in out
    assert not (Path("canvas-copy") / "week-1-fake" / "_module.json").exists()
    ids = [json.loads(f.read_text())["canvas_id"] for f in Path("canvas-copy").glob("*/_module.json")]
    assert sorted(ids) == [26, 27]


def test_a_folder_that_cant_be_moved_is_left_and_the_refresh_goes_on(canvas, capsys,
                                                                     monkeypatch):
    canvas.mods[26]["name"] = "Week 1 renamed (fake)"
    real = Path.rename

    def held_open(self, target):
        if self.name == "week-1-fake":
            raise PermissionError("in use")
        return real(self, target)
    monkeypatch.setattr(Path, "rename", held_open)
    capsys.readouterr()
    canvas_sync.cmd_init()
    out = capsys.readouterr().out
    assert "couldn't be moved (PermissionError)" in out
    assert (Path("canvas-copy") / "week-1-renamed-fake" / "_module.json").exists()
    assert not (Path("canvas-copy") / "week-1-fake" / "_module.json").exists()


def test_a_title_another_module_has_is_refused(canvas, capsys):
    _retitle("Week 1 (fake)")
    code, out = _push(capsys)
    assert canvas.sent == [] and 'another module is already called "Week 1 (fake)"' in out
    assert "Not tried because a value in it can't be sent" in out and code == 1


def test_a_title_giving_another_modules_folder_is_refused(canvas, capsys):
    _retitle("WEEK 1 (fake)!")
    code, out = _push(capsys)
    assert canvas.sent == [] and "differs from \"Week 1 (fake)\" only in punctuation" in out and code == 1


@pytest.mark.parametrize("title", ["", "   ", "!!!", 7])
def test_a_blank_title_or_one_with_no_letters_is_refused(canvas, capsys, title):
    _retitle(title)
    code, out = _push(capsys)
    assert canvas.sent == [] and "Not tried" in out and code == 1


def test_a_module_renamed_in_canvas_since_the_refresh_is_left_alone_unless_overwritten(
        canvas, capsys):
    canvas.mods[27]["name"] = "Week 2 renamed in Canvas (fake)"
    p = _retitle("Week 2: Wrap-Up (fake)")
    code, out = _push(capsys)
    assert canvas.sent == [] and "renamed in Canvas since your last refresh" in out
    assert code == 1
    code, out = _push(capsys, overwrite=[str(p)])
    assert canvas.mods[27]["name"] == "Week 2: Wrap-Up (fake)" and code == 0
    assert "--overwrite" not in out.split("Done", 1)[1]  # the overwrite was used


def test_a_title_canvas_doesnt_keep_is_not_done(canvas, capsys):
    canvas.keep_old_name = True
    p = _retitle("Week 2: Wrap-Up (fake)")
    code, out = _push(capsys)
    assert 'Not done: Canvas still shows the module as "Week 2 (fake)"' in out and code == 1
    assert "canvas_sync.py --pull" not in out  # no rename to refresh for
    assert str(p) in _status(capsys)  # still waiting


def test_a_refused_title_is_not_done(canvas, capsys):
    canvas.refuse_puts = True
    _retitle("Week 2: Wrap-Up (fake)")
    code, out = _push(capsys)
    assert "Canvas refused it" in out and "Not done" in out and code == 1
    assert canvas.mods[27]["name"] == "Week 2 (fake)"


def test_a_read_back_that_fails_is_unsure(canvas, capsys, monkeypatch):
    _retitle("Week 2: Wrap-Up (fake)")
    real = canvas_sync._canvas_module
    calls = []

    def flaky(mid):
        calls.append(mid)
        return real(mid) if len(calls) == 1 else (None, -1)
    monkeypatch.setattr(canvas_sync, "_canvas_module", flaky)
    code, out = _push(capsys)
    assert canvas.mods[27]["name"] == "Week 2: Wrap-Up (fake)"
    assert "Unsure: sent, but Canvas couldn't be read back" in out and code == 1


def test_canvas_down_sends_nothing(canvas, capsys):
    _retitle("Week 2: Wrap-Up (fake)")
    canvas.down = True
    code, out = _push(capsys)
    assert canvas.sent == [] and "Not tried: Canvas couldn't be checked" in out and code == 1


def test_a_title_canvas_already_has_is_recorded(canvas, capsys):
    canvas.mods[27]["name"] = "Week 2: Wrap-Up (fake)"  # made in Canvas too
    _retitle("Week 2: Wrap-Up (fake)")
    code, out = _push(capsys)
    assert canvas.sent == [] and "Canvas already has this title" in out and code == 0
    assert "Nothing to update" in _status(capsys)


def test_a_refresh_warns_before_dropping_an_unsent_title(canvas, capsys):
    p = _retitle("Week 2: Wrap-Up (fake)")
    capsys.readouterr()
    with pytest.raises(SystemExit):
        canvas_sync.cmd_init()
    assert str(p) in capsys.readouterr().out
    assert json.loads(p.read_text())["title"] == "Week 2: Wrap-Up (fake)"


def test_settings_go_before_a_rename_in_the_same_update(canvas, capsys):
    # Week 2's new prerequisite names Week 1 by the title Canvas has until the rename.
    _retitle("Week 1: Start Here (fake)", "week-1-fake")
    p = _mod_file()
    d = json.loads(p.read_text())
    d["prerequisites"] = ["Week 1 (fake)"]
    p.write_text(json.dumps(d, indent=2))
    code, out = _push(capsys)
    assert [path for path, _ in canvas.sent] == ["/courses/29/modules/27", "/courses/29/modules/26"]
    assert canvas.mods[27]["prerequisite_module_ids"] == [26]
    assert canvas.mods[26]["name"] == "Week 1: Start Here (fake)" and code == 0


def test_one_module_file_refreshed_gets_canvas_title_back(canvas, capsys):
    p = _retitle("Week 2: Wrap-Up (fake)")
    canvas_sync.cmd_pull(str(p))
    assert json.loads(p.read_text())["title"] == "Week 2 (fake)"
    assert "Nothing to update" in _status(capsys)


def test_a_title_goes_to_its_own_module_beside_a_near_twin(canvas, capsys):  # #961
    canvas.mods[28] = {"id": 28, "name": "Week 2 (fake)!", "position": 3, "published": True,
                       "prerequisite_module_ids": [], "require_sequential_progress": False,
                       "requirement_type": "all", "items": []}
    canvas_sync.cmd_init()
    _retitle("Week 2: Wrap-Up (fake)")
    canvas_sync.cmd_push()
    assert canvas.sent == [("/courses/29/modules/27", [("module[name]", "Week 2: Wrap-Up (fake)")])]


def test_an_update_naming_the_module_file_sends_only_its_title(canvas, capsys):
    p = _retitle("Week 2: Wrap-Up (fake)")
    _retitle("Week 1: Start Here (fake)", "week-1-fake")
    code, _out = _push(capsys, target=str(p))
    assert canvas.sent == [("/courses/29/modules/27", [("module[name]", "Week 2: Wrap-Up (fake)")])]
    assert canvas.mods[26]["name"] == "Week 1 (fake)" and code == 0


def test_an_update_for_another_module_leaves_the_title(canvas, capsys):
    _retitle("Week 2: Wrap-Up (fake)")
    canvas_sync.cmd_push(target="week-1-fake")
    assert canvas.sent == [] and canvas.mods[27]["name"] == "Week 2 (fake)"


def test_title_change_is_read_without_canvas(canvas):
    index = _sync_state.load_index()
    entry = next(m for m in index["modules"] if m["canvas_id"] == 27)
    assert not _sync_state.module_title_changed(entry)
    _retitle("Week 2: Wrap-Up (fake)")
    assert _sync_state.module_title_changed(entry)
    assert not _sync_state.module_settings_changed(entry)  # settings alone
    assert _sync_state.module_changed(entry)
    _retitle("Week 2 (fake)")
    p = _mod_file()
    d = json.loads(p.read_text())
    del d["title"]
    p.write_text(json.dumps(d))
    assert not _sync_state.module_title_changed(entry)  # no title in the file isn't a change


def _module_ids_by_folder():
    return {f.parent.name: json.loads(f.read_text())["canvas_id"]
            for f in Path("canvas-copy").glob("*/_module.json")}


def test_a_chain_of_renames_in_canvas_moves_every_folder(canvas, capsys):
    canvas.mods[27]["name"] = "Week 3 (fake)"
    canvas.mods[26]["name"] = "Week 2 (fake)"  # Week 1 takes Week 2's old name
    capsys.readouterr()
    canvas_sync.cmd_init()
    out = capsys.readouterr().out
    assert _module_ids_by_folder() == {"week-2-fake": 26, "week-3-fake": 27}
    assert sorted(p.name for p in (Path("course-text") / "week-2-fake").iterdir()) == [
        "chat-fake.md", "lab-1-fake.md"]
    assert "moved aside" not in out and "[deleted]" not in out
    assert "Nothing to update" in _status(capsys)


def test_a_chain_of_renames_goes_through_one_update(canvas, capsys):
    _retitle("Week 2 (fake)", "week-1-fake")
    _retitle("Week 3 (fake)")
    code, _out = _push(capsys)
    assert [form for _p, form in canvas.sent] == [[("module[name]", "Week 3 (fake)")],
                                                [("module[name]", "Week 2 (fake)")]]
    assert canvas.mods[26]["name"] == "Week 2 (fake)" and code == 0
    canvas_sync.cmd_init()
    assert _module_ids_by_folder() == {"week-2-fake": 26, "week-3-fake": 27}


def test_two_modules_swapping_titles_leave_their_folders(canvas, capsys):
    canvas.mods[26]["name"], canvas.mods[27]["name"] = "Week 2 (fake)", "Week 1 (fake)"
    capsys.readouterr()
    canvas_sync.cmd_init()
    out = capsys.readouterr().out
    assert out.count("is still there") == 2
    assert _module_ids_by_folder() == {"week-1-fake": 27, "week-2-fake": 26}


def test_prerequisites_renamed_with_their_module_in_one_update(canvas, capsys):
    # Find-and-replace: Week 1's new title in its file and in Week 2's prerequisites.
    new = "Week 1: Start Here (fake)"
    _retitle(new, "week-1-fake")
    p = _mod_file()
    d = json.loads(p.read_text())
    d["prerequisites"] = [new]
    p.write_text(json.dumps(d, indent=2))
    code, out = _push(capsys)
    assert "Not tried" not in out and code == 0
    assert canvas.mods[27]["prerequisite_module_ids"] == [26]
    assert canvas.mods[26]["name"] == new
    assert "Nothing to update" in _status(capsys)
    canvas_sync.cmd_init()
    assert json.loads(_mod_file().read_text())["prerequisites"] == [new]
    assert "Nothing to update" in _status(capsys)


def test_an_existing_prerequisite_renamed_with_its_module(canvas, capsys):
    canvas.mods[27]["prerequisite_module_ids"] = [26]
    canvas_sync.cmd_init()
    new = "Week 1: Start Here (fake)"
    _retitle(new, "week-1-fake")
    p = _mod_file()
    d = json.loads(p.read_text())
    d["prerequisites"] = [new]
    p.write_text(json.dumps(d, indent=2))
    code, out = _push(capsys)
    assert canvas.sent == [("/courses/29/modules/26", [("module[name]", new)])] and code == 0
    assert "Nothing to update" in _status(capsys)


def test_a_title_is_sent_without_spaces_at_its_ends(canvas, capsys):
    _retitle("  Week 2: Wrap-Up (fake) ")
    code, _out = _push(capsys)
    assert canvas.sent == [("/courses/29/modules/27", [("module[name]", "Week 2: Wrap-Up (fake)")])]
    assert code == 0 and "Nothing to update" in _status(capsys)
    _retitle("Week 2: Wrap-Up (fake)   ")
    assert "Nothing to update" in _status(capsys)


def test_a_kept_item_follows_its_module_to_the_new_folder(canvas, capsys):
    canvas.refuse.add("/courses/29/assignments/7")  # Canvas doesn't give Lab 1 (#964)
    canvas.mods[26]["name"] = "Week 1 renamed (fake)"
    canvas_sync.cmd_init()
    index = json.loads(Path(".canvas/index.json").read_text())
    kept = index["files"]["canvas-copy/week-1-renamed-fake/lab-1-fake.json"]
    assert kept["module_slug"] == "week-1-renamed-fake"
    assert kept["markdown_path"] == "course-text/week-1-renamed-fake/lab-1-fake.md"


@pytest.mark.parametrize("mods, prior, want", [
    ([(1, "Week 2"), (2, "Week 2!")], {}, {1: "week-2", 2: "week-2-2"}),
    ([(1, "Week 2"), (2, "Week 2!")], {1: "week-2", 2: "week-2"}, {1: "week-2", 2: "week-2-2"}),  # shared before
    ([(2, "Week 2!"), (1, "Week 2")], {1: "week-2", 2: "week-2-2"}, {1: "week-2", 2: "week-2-2"}),
    ([(1, "Week"), (2, "Week!"), (3, "Week 2")], {}, {1: "week", 2: "week-3", 3: "week-2"}),  # never another's name
    ([(1, "Week")], {1: "week-2"}, {1: "week"}),  # renamed from "Week 2"
    ([(1, "!!!")], {}, {1: "module-1"}),
])
def test_each_module_gets_its_own_folder_name(mods, prior, want):
    assert canvas_sync._module_slugs([{"id": i, "name": n} for i, n in mods], prior) == want

"""#957: module_settings_sync goes through the course folder for its course: the plan
is written into each matched module's _module.json and sent with the course's update,
then checked in Canvas. It stops first on unsent changes; another course is written
directly. #958: "complete one" is seen from requirement_type, and never reported done
unless Canvas kept the change."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import canvas_sync  # noqa: E402
import module_settings_sync as mss  # noqa: E402
from test_module_settings_folder_956 import FakeCanvas, folder  # noqa: E402,F401


@pytest.fixture
def tool(folder, monkeypatch):
    base = "https://c.invalid/api/v1"
    monkeypatch.setattr(mss, "CANVAS_BASE_URL", "https://c.invalid")
    monkeypatch.setattr(mss, "CANVAS_API_TOKEN", "fake-token")
    monkeypatch.setattr(mss, "_get", lambda ep, params=None: folder("GET", base + ep).json())
    monkeypatch.setattr(mss, "_put_form", lambda ep, data: (folder(
        "PUT", base + ep, data=list(data.items()) if isinstance(data, dict) else data
    ).status_code, ""))
    monkeypatch.setattr(mss.guard, "enforce", lambda **k: None)
    monkeypatch.setattr(mss.subprocess, "run", lambda cmd, cwd=None, check=False: (
        canvas_sync.cmd_push(target=cmd[3]) if cmd[2] == "--update" else canvas_sync.cmd_pull(cmd[3])))
    monkeypatch.setenv("CANVAS_COURSE_ID", "29")
    return folder


def _main(monkeypatch, *extra):
    monkeypatch.setattr(sys, "argv", ["module_settings_sync.py", "--target", "29",
                                      "--module-prefix", "week-", *extra])
    mss.main()


def _mod(name):
    return json.loads((Path("canvas-copy") / name / "_module.json").read_text())


def test_in_its_course_folder_the_plan_goes_through_it(tool, monkeypatch, capsys):
    _main(monkeypatch, "--apply", "--yes")
    out = capsys.readouterr().out
    assert "Through the course folder" in out and "Done: the matched modules" in out
    assert tool.mods[27]["prerequisite_module_ids"] == [26]
    assert tool.mods[26]["items"][1]["completion_requirement"] == {"type": "must_submit"}
    assert _mod("week-2-fake")["prerequisites"] == ["Week 1 (fake)"]
    lab = next(i for i in _mod("week-1-fake")["items"] if i["title"] == "Lab 1 (fake)")
    assert lab["completion_requirement"] == {"type": "must_submit"}
    sent = [p for p, _ in tool.sent]
    assert sent == ["/courses/29/modules/26/items/50", "/courses/29/modules/27"]
    capsys.readouterr()
    canvas_sync.cmd_status()
    assert "Nothing to update" in capsys.readouterr().out


def test_the_preview_says_which_way_and_writes_nothing(tool, monkeypatch, capsys):
    _main(monkeypatch)
    out = capsys.readouterr().out
    assert "Through the course folder" in out and "READ-ONLY" in out
    assert tool.sent == [] and _mod("week-2-fake")["prerequisites"] == []


def test_it_stops_on_settings_not_yet_in_canvas(tool, monkeypatch, capsys):
    p = Path("canvas-copy/week-2-fake/_module.json")
    d = json.loads(p.read_text())
    d["require_sequential_progress"] = True
    p.write_text(json.dumps(d))
    with pytest.raises(SystemExit) as e:
        _main(monkeypatch, "--apply", "--yes")
    assert e.value.code == 2 and tool.sent == []
    assert "not yet in Canvas" in capsys.readouterr().out
    assert _mod("week-1-fake")["items"][1]["completion_requirement"] is None


def test_it_stops_when_the_folder_doesnt_keep_the_settings_yet(tool, monkeypatch, capsys):
    index = json.loads(Path(".canvas/index.json").read_text())
    for m in index["modules"]:
        m.pop("settings")
    Path(".canvas/index.json").write_text(json.dumps(index))
    with pytest.raises(SystemExit):
        _main(monkeypatch, "--apply", "--yes")
    assert tool.sent == [] and "Refresh the course from Canvas" in capsys.readouterr().out


def test_another_course_is_written_directly(tool, monkeypatch, capsys):
    monkeypatch.setenv("CANVAS_COURSE_ID", "30")  # the folder is another course's
    _main(monkeypatch, "--apply", "--yes")
    out = capsys.readouterr().out
    assert "Directly in Canvas: this course folder is for course 30, not course 29" in out
    assert "Done: the matched modules" in out
    assert tool.mods[27]["prerequisite_module_ids"] == [26]
    assert _mod("week-2-fake")["prerequisites"] == []  # the folder isn't touched


def test_complete_one_is_a_note_where_canvas_cant_change_it(tool, monkeypatch, capsys):
    tool.mods[26]["requirement_type"] = "one"  # no requirement_count: not Canvas Career
    canvas_sync.cmd_init()
    capsys.readouterr()
    _main(monkeypatch, "--apply", "--yes")
    out = capsys.readouterr().out
    assert "Canvas's API can't change this in this course" in out
    assert not any(("module[requirement_count]", "") in f or ("module[requirement_count]", "1") in f
                   for _p, f in tool.sent)
    assert "Still to do in Canvas" in out and _mod("week-1-fake")["requirement_mode"] == "one"


def test_complete_one_is_sent_in_a_canvas_career_course(tool, monkeypatch, capsys):
    tool.mods[26].update(requirement_type="one", requirement_count=1)
    canvas_sync.cmd_init()
    capsys.readouterr()
    _main(monkeypatch, "--apply", "--yes")
    out = capsys.readouterr().out
    assert "REQUIREMENT MODE: 'complete one' -> 'complete all'" in out
    assert tool.mods[26]["requirement_type"] == "all" and "Done: the matched modules" in out


def test_directly_a_change_canvas_ignores_is_not_done_and_exits_1(tool, monkeypatch, capsys):
    tool.mods[26].update(requirement_type="one", requirement_count=1)
    monkeypatch.setattr(tool, "_put_module", lambda m, form: None)  # Canvas keeps nothing
    monkeypatch.setenv("CANVAS_COURSE_ID", "30")
    with pytest.raises(SystemExit) as e:
        _main(monkeypatch, "--apply", "--yes")
    out = capsys.readouterr().out
    assert e.value.code == 1 and "[Week 1 (fake)] requirement mode sent; checked below" in out
    assert "Not done:" in out and "OK" not in out.split("Sent ")[1].split("Checking")[0]


def test_a_change_in_canvas_since_the_refresh_stops_before_asking(tool, monkeypatch, capsys):
    tool.mods[27]["require_sequential_progress"] = True
    monkeypatch.setattr("builtins.input", lambda *a: pytest.fail("asked before stopping"))
    with pytest.raises(SystemExit) as e:
        _main(monkeypatch, "--apply")
    out = capsys.readouterr().out
    assert e.value.code == 2 and tool.sent == [] and "was changed in Canvas" in out
    assert _mod("week-2-fake")["prerequisites"] == []


def test_the_preview_warns_of_the_stop(tool, monkeypatch, capsys):
    tool.mods[27]["require_sequential_progress"] = True
    _main(monkeypatch)
    out = capsys.readouterr().out
    assert "was changed in Canvas" in out and "Nothing was written" not in out


def test_an_update_canvas_didnt_keep_leaves_no_plan_waiting(tool, monkeypatch, capsys):
    monkeypatch.setattr(tool, "_put_module", lambda m, form: None)  # drops prerequisites
    with pytest.raises(SystemExit) as e:
        _main(monkeypatch, "--apply", "--yes")
    out = capsys.readouterr().out
    assert e.value.code == 1 and "set back to what Canvas has" in out
    assert _mod("week-2-fake")["prerequisites"] == []
    capsys.readouterr()
    canvas_sync.cmd_status()
    assert "Nothing to update" in capsys.readouterr().out


def test_modules_sharing_a_folder_are_written_directly(tool, monkeypatch, capsys):
    tool.mods[28] = {"id": 28, "name": "Week 2 (fake)!", "position": 3, "published": True,
                     "prerequisite_module_ids": [], "require_sequential_progress": False,
                     "requirement_type": "all", "items": []}
    canvas_sync.cmd_init()
    capsys.readouterr()
    _main(monkeypatch, "--apply", "--yes")
    out = capsys.readouterr().out
    assert "Directly in Canvas" in out and "shares its folder" in out
    assert tool.mods[27]["prerequisite_module_ids"] == [26]


def test_a_prerequisite_title_two_modules_share_is_written_directly(tool, monkeypatch, capsys):
    # Two modules with one title always share a folder too, so either reason sends it directly.
    tool.mods[24] = {"id": 24, "name": "Week 1 (fake)", "position": 5, "published": True,
                     "prerequisite_module_ids": [], "require_sequential_progress": False,
                     "requirement_type": "all", "items": []}
    canvas_sync.cmd_init()
    capsys.readouterr()
    _main(monkeypatch, "--apply", "--yes")
    out = capsys.readouterr().out
    assert "Directly in Canvas" in out and "Done: the matched modules" in out
    assert tool.mods[27]["prerequisite_module_ids"] == [26]


def test_outside_a_course_folder_it_says_so(tool, monkeypatch, capsys):
    monkeypatch.setattr(mss._folders, "course_root", lambda *a: None)
    _main(monkeypatch)
    assert "Directly in Canvas: there's no course folder here" in capsys.readouterr().out


def test_every_tool_that_runs_the_update_flushes_first():
    """#962: a tool's own lines come before the update's, even through a pipe."""
    import re
    for f in sorted(TOOLS.glob("*.py")):
        lines = f.read_text(encoding="utf-8").splitlines()
        for n, line in enumerate(lines):
            if re.search(r"subprocess\.run\(cmd, cwd=root", line):
                assert "sys.stdout.flush()" in lines[n - 1], f"{f.name}:{n + 1}"

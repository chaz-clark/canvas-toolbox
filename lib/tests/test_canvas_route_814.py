"""Tests — each tool that changes Canvas says how it does (#814).

A tool's package entry gave its effect, approval, data class, skill and summary, but
not whether it changes Canvas from the course folder, directly, or in another course.
An agent had to read code to learn whether a change could go through the course folder.
Now every Canvas writer carries `canvas_route` (folder | direct | other_course), a
`direct` one says in one sentence why (`canvas_route_why`), and each skill's tool
table shows it.
"""
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parent.parent / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import package_catalog as pc  # noqa: E402
import package_validate as pv  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]


def _issues(tmp_path, **tool_fields):
    (tmp_path / "agent-packages/example").mkdir(parents=True)
    (tmp_path / "agent-packages/example/AGENT.md").write_text("# A\n", encoding="utf-8")
    (tmp_path / "skills/s").mkdir(parents=True)
    (tmp_path / "skills/s/SKILL.md").write_text("---\nname: s\ndescription: S.\n---\n",
                                                encoding="utf-8")
    (tmp_path / "lib/tools").mkdir(parents=True)
    (tmp_path / "lib/tools/t.py").write_text("# t\n", encoding="utf-8")
    tool = {"id": "t", "command": "lib/tools/t.py", "effect": "canvas_content_write",
            "data_class": "course_content", "approval": "always",
            "summary": "Sets module requirements in Canvas.", "skill": "s"}
    tool.update(tool_fields)
    tool = {k: v for k, v in tool.items() if v is not None}
    doc = {"schema_version": 1, "id": "example", "version": "2.0.0", "name": "Example",
           "description": "Synthetic.", "entry_prompt": "agent-packages/example/AGENT.md",
           "requires_course_folder": True, "skills": [{"id": "s", "path": "skills/s"}],
           "tools": [tool],
           "data_access": {"classes": ["course_content"], "ferpa_zone_2": "deny",
                           "student_names_in_evaluations": "deny"},
           "credentials": [], "network": ["canvas_base_url_only"], "ships": True}
    schema, problems = pv.load_schema(pv.PACKAGE_SCHEMA)
    assert problems == []
    tracked = {"agent-packages/example/AGENT.md", "skills/s/SKILL.md", "lib/tools/t.py"}
    found = pv.validate_package_document(
        doc, source="manifest.yaml", repo_root=tmp_path, tracked=tracked, schema=schema)
    return {i.code for i in found}


def test_a_canvas_writer_with_a_route_passes(tmp_path):
    assert _issues(tmp_path, canvas_route="folder") == set()


def test_a_direct_writer_with_its_reason_passes(tmp_path):
    assert _issues(tmp_path, canvas_route="direct",
                   canvas_route_why="Module requirements aren't kept in the course folder."
                   ) == set()


def test_a_canvas_writer_without_a_route_fails(tmp_path):
    assert "canvas-route-missing" in _issues(tmp_path)


def test_a_route_on_a_tool_that_doesnt_change_canvas_fails(tmp_path):
    assert "canvas-route-not-a-writer" in _issues(
        tmp_path, effect="read", approval="none", data_class="none", canvas_route="folder")


def test_a_direct_writer_without_its_reason_fails(tmp_path):
    assert "canvas-route-why-missing" in _issues(tmp_path, canvas_route="direct")


def test_a_reason_on_a_route_that_isnt_direct_fails(tmp_path):
    assert "canvas-route-why-not-direct" in _issues(
        tmp_path, canvas_route="folder", canvas_route_why="It reads the course folder.")


@pytest.mark.parametrize("why", ["Uses module_settings_sync instead.",
                                 "Run it with --apply. It writes directly."])
def test_the_reason_is_one_plain_sentence(tmp_path, why):
    assert "canvas-route-why-wording" in _issues(tmp_path, canvas_route="direct",
                                                 canvas_route_why=why)


def test_an_unknown_route_fails(tmp_path):
    assert _issues(tmp_path, canvas_route="api")


def test_every_canvas_writer_in_the_toolkit_has_its_route():
    for pkg in pc.load_packages(ROOT):
        for tool in pkg["tools"]:
            if tool["effect"] in pv.CANVAS_EFFECTS:
                assert tool.get("canvas_route"), tool["command"]
                if tool["canvas_route"] == "direct":
                    assert tool.get("canvas_route_why"), tool["command"]
            else:
                assert "canvas_route" not in tool, tool["command"]


def test_only_the_update_goes_from_the_folder():
    """As #814 says: only the update sends the course folder to its own course. A tool
    that sends a file it reads itself is direct. The home page builder is folder since
    #912: it writes the course folder's copy of the home page and sends it through the
    update (before, it replaced the page without using that copy). The module-settings
    tool is folder since #957: it writes its plan into each module's _module.json and
    sends it through the update."""
    folder = {t["command"].rsplit("/", 1)[-1] for pkg in pc.load_packages(ROOT)
              for t in pkg["tools"] if t.get("canvas_route") == "folder"}
    other = {t["command"].rsplit("/", 1)[-1] for pkg in pc.load_packages(ROOT)
             for t in pkg["tools"] if t.get("canvas_route") == "other_course"}
    assert folder == {"canvas_sync.py", "course_homepage_build.py", "module_settings_sync.py"}
    assert other == {"blueprint_sync.py", "course_mirror.py", "sync_to_new.py",
                     "canvas_pages.py"}


def test_the_skill_table_shows_the_route(tmp_path):
    (tmp_path / "skills/s").mkdir(parents=True)
    (tmp_path / "skills/s/SKILL.md").write_text("# Skill\n", encoding="utf-8")
    pkg = {"id": "p", "skills": [{"id": "s", "path": "skills/s"}], "tools": [
        {"id": "a", "command": "lib/tools/a.py", "effect": "read", "approval": "none",
         "skill": "s", "summary": "Lists the course's assignments."},
        {"id": "b", "command": "lib/tools/b.py", "effect": "canvas_content_write",
         "approval": "always", "skill": "s", "summary": "Sets module requirements.",
         "canvas_route": "direct", "canvas_route_why": "Not in the course folder."},
        {"id": "c", "command": "lib/tools/c.py", "effect": "canvas_content_write",
         "approval": "always", "skill": "s", "summary": "Updates the Blueprint.",
         "canvas_route": "other_course"}]}
    text = pc.skill_tables(tmp_path, [pkg])[tmp_path / "skills/s/SKILL.md"]
    assert "| Tool | What it does | How it changes Canvas | Asks first, every time |" in text
    assert "| `a.py` | Lists the course's assignments. | doesn't | no |" in text
    assert "| `b.py` | Sets module requirements. | directly in Canvas | yes |" in text
    assert "| `c.py` | Updates the Blueprint. | in another course | yes |" in text


@pytest.mark.parametrize("fields, code", [
    ({}, "missing"),
    ({"effect": "read", "approval": "none", "data_class": "none", "canvas_route": "folder"},
     "not a writer"),
    ({"canvas_route": "direct"}, "no reason"),
    ({"canvas_route": "folder", "canvas_route_why": "An update sends this as it is."},
     "reason not direct"),
])
def test_the_schema_alone_requires_the_route(tmp_path, fields, code):
    """Something that checks only the schema (the desktop app's copy) refuses it too."""
    import jsonschema
    schema, _ = pv.load_schema(pv.PACKAGE_SCHEMA)
    tool = {"id": "t", "command": "lib/tools/t.py", "effect": "canvas_content_write",
            "data_class": "course_content", "approval": "always",
            "summary": "Sets module requirements in Canvas.", "skill": "s", **fields}
    items = schema["properties"]["tools"]["items"]
    assert list(jsonschema.Draft202012Validator(
        {**items, "$defs": schema["$defs"]}).iter_errors(tool)), code

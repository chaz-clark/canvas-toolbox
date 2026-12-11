"""Tier 1 unit tests — package_catalog pure render/registry helpers.
Source: lib/tools/package_catalog.py
"""
import sys

import pytest
from pathlib import Path

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import package_catalog as pc


def _make_pkg(id="grader", name="Grader", version="1.0.0"):
    return {
        "schema_version": 1,
        "id": id,
        "name": name,
        "version": version,
        "description": "Test package",
        "entry_prompt": "skills/grader_skill.md",
        "requires_course_folder": True,
        "ships": ["skills/grading"],
        "data_access": {"classes": ["submission"]},
        "credentials": ["CANVAS_API_TOKEN"],
        "skills": [{"id": "grader", "path": "skills/grader"}],
        "tools": [
            {"id": "grader_fetch", "effect": "read", "command": "lib/tools/grader_fetch.py",
             "data_class": "submission", "approval": "never"},
            {"id": "grader_import", "effect": "canvas_grade_comment_write",
             "command": "lib/tools/grader_import.py", "data_class": "student_evaluation",
             "approval": "always"},
        ],
    }


def test_build_registry_structure():
    pkgs = [_make_pkg("grader", "Grader", "1.0")]
    reg = pc.build_registry(pkgs)
    assert reg["schema_version"] == 1
    assert len(reg["packages"]) == 1
    p = reg["packages"][0]
    assert p["id"] == "grader"
    assert p["version"] == "1.0"


def test_build_registry_multiple():
    pkgs = [_make_pkg("a", "A", "1.0"), _make_pkg("b", "B", "2.0")]
    reg = pc.build_registry(pkgs)
    ids = [p["id"] for p in reg["packages"]]
    assert ids == ["a", "b"]


def test_render_catalog_contains_name_and_id():
    pkgs = [_make_pkg("grader", "Grader Package", "1.0.0")]
    out = pc.render_catalog(pkgs)
    assert "Grader Package" in out
    assert "`grader`" in out
    assert "1.0.0" in out


def test_render_catalog_effect_counts():
    pkgs = [_make_pkg()]
    out = pc.render_catalog(pkgs)
    assert "read" in out
    assert "grade/comment write" in out


def test_load_packages_from_repo(tmp_path):
    """load_packages reads real manifest.yaml files."""
    import yaml
    pkg_dir = tmp_path / "agent-packages" / "test-pkg"
    pkg_dir.mkdir(parents=True)
    manifest = _make_pkg("test-pkg", "Test Pkg", "0.1")
    (pkg_dir / "manifest.yaml").write_text(yaml.safe_dump(manifest))
    pkgs = pc.load_packages(tmp_path)
    assert len(pkgs) == 1
    assert pkgs[0]["id"] == "test-pkg"


def test_the_catalog_lists_each_tool_with_its_summary():  # #785
    pkg = {
        "id": "example", "name": "Example", "description": "Synthetic.", "version": "2.0.0",
        "skills": [{"id": "s", "path": "skills/s"}], "entry_prompt": "x/AGENT.md",
        "data_access": {"classes": ["none"]}, "credentials": [],
        "tools": [{"id": "read-fixture", "command": "lib/tools/read_fixture.py", "effect": "read",
                   "data_class": "none", "approval": "none", "skill": "s",
                   "summary": "Lists the course's assignments."}],
    }
    text = pc.render_catalog([pkg])
    assert "`read_fixture.py` (s): Lists the course's assignments." in text


# --- #787: every skill lists its tools, generated from the manifests ----------------

def _pkg(tmp_path, body="# Skill\n\nProse stays.\n"):
    (tmp_path / "skills/s").mkdir(parents=True)
    (tmp_path / "skills/s/SKILL.md").write_text(body, encoding="utf-8")
    return {"id": "p", "skills": [{"id": "s", "path": "skills/s"}], "tools": [
        {"id": "a", "command": "lib/tools/a.py", "effect": "read", "approval": "none",
         "skill": "s", "summary": "Lists the course's assignments."},
        {"id": "b", "command": "lib/tools/b.py", "effect": "canvas_content_write",
         "approval": "always", "skill": "s", "summary": "Moves a due date in Canvas.",
         "canvas_route": "direct", "canvas_route_why": "Due dates for one student aren't kept there."}]}


def test_a_skill_gets_a_generated_table_and_keeps_its_prose(tmp_path):
    pkg = _pkg(tmp_path)
    out = pc.skill_tables(tmp_path, [pkg])
    text = out[tmp_path / "skills/s/SKILL.md"]
    assert text.startswith("# Skill\n\nProse stays.\n")
    assert "| `a.py` | Lists the course's assignments. | doesn't | no |" in text
    assert ("| `b.py` | Moves a due date in Canvas. | directly: Due dates for one student "
            "aren't kept there. | yes |") in text
    assert text.count(pc.TOOLS_START) == 1 and text.count(pc.TOOLS_END) == 1


def test_regenerating_replaces_the_table_in_place(tmp_path):
    pkg = _pkg(tmp_path)
    first = pc.skill_tables(tmp_path, [pkg])[tmp_path / "skills/s/SKILL.md"]
    (tmp_path / "skills/s/SKILL.md").write_text(first.replace("no |", "maybe |") + "\nAfter.\n")
    pkg["tools"][0]["summary"] = "Lists every assignment."
    second = pc.skill_tables(tmp_path, [pkg])[tmp_path / "skills/s/SKILL.md"]
    assert "Lists every assignment." in second and "maybe" not in second
    assert second.rstrip().endswith("After.") and second.count(pc.TOOLS_START) == 1


def test_check_fails_on_a_stale_or_hand_edited_table(tmp_path, monkeypatch):
    import shutil
    root = Path(__file__).resolve().parents[2]
    for d in ("agent-packages", "skills"):
        shutil.copytree(root / d, tmp_path / d)
    assert pc.main(["--repo-root", str(tmp_path)]) == 0
    assert pc.main(["--repo-root", str(tmp_path), "--check"]) == 0
    skill = tmp_path / "skills/grading/SKILL.md"
    skill.write_text(skill.read_text().replace("| yes |", "| no |", 1))
    assert pc.main(["--repo-root", str(tmp_path), "--check"]) == 1


def test_every_declared_tool_is_in_its_skills_table():
    root = Path(__file__).resolve().parents[2]
    for pkg in pc.load_packages(root):
        paths = {s["id"]: root / s["path"] / "SKILL.md" for s in pkg["skills"]}
        for tool in pkg["tools"]:
            text = paths[tool["skill"]].read_text(encoding="utf-8")
            section = text.split(pc.TOOLS_START, 1)[-1].split(pc.TOOLS_END, 1)[0]
            name = tool["command"].rsplit("/", 1)[-1]
            assert f"| `{name}` |" in section, f"{name} missing from skills/{tool['skill']}"


def test_a_tool_never_offered_to_be_remembered_asks_every_time():  # #787 review
    root = Path(__file__).resolve().parents[2]
    text = (root / "skills/printing/SKILL.md").read_text(encoding="utf-8")
    assert "| `grader_print.py` |" in text and text.split("| `grader_print.py` |", 1)[1].split("\n")[0].endswith("| yes |")


@pytest.mark.parametrize("body", [
    "# S\n" + pc.TOOLS_START + "\nA prose kept.\n",
    "# S\n" + pc.TOOLS_END + "\nprose\n" + pc.TOOLS_START + "\n",
    "# S\n" + pc.TOOLS_START + "\nx\n" + pc.TOOLS_END + "\n" + pc.TOOLS_START + "\ny\n" + pc.TOOLS_END + "\n",
])
def test_broken_markers_stop_instead_of_losing_guidance(tmp_path, body):  # #787 review
    pkg = _pkg(tmp_path, body)
    with pytest.raises(ValueError):
        pc.skill_tables(tmp_path, [pkg])

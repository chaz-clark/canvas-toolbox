"""Tier 1 unit tests — package_catalog pure render/registry helpers.
Source: lib/tools/package_catalog.py
"""
import sys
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

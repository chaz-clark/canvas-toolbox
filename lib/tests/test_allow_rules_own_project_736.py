"""#736: in a nested course folder with its own pyproject.toml, tools run as
`uv run --project canvas-toolbox python canvas-toolbox/lib/tools/<tool>.py` (#719).
Remembering a tool writes a rule for that form, the offer gives a command that runs,
and runs in that form are counted. Other folders keep exactly today's rules."""
import json
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parent.parent / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import allow_learning as al  # noqa: E402

ROOT = TOOLS.parent.parent
SHORT = "uv run python canvas-toolbox/lib/tools/"
LONG = "uv run --project canvas-toolbox python canvas-toolbox/lib/tools/"


def _nested(tmp_path, own_project):
    (tmp_path / ".git").mkdir()
    (tmp_path / "AGENTS.md").write_text("# course\n")
    if own_project:
        (tmp_path / "pyproject.toml").write_text("[project]\nname = 'course'\n")
    return tmp_path, tmp_path / "canvas-toolbox" / "lib" / "tools" / "allow_learning.py"


@pytest.mark.parametrize("own_project, prefix", [(True, LONG), (False, SHORT)])
def test_the_run_prefix_follows_the_course_folder(tmp_path, own_project, prefix):
    root, here = _nested(tmp_path, own_project)
    assert al.layout(here) == (root, prefix)
    assert al.run_prefix(root, "canvas-toolbox") == prefix


def test_a_flat_folder_keeps_the_short_form_even_with_its_own_project(tmp_path):
    (tmp_path / "pyproject.toml").write_text("[project]\n")
    assert al.layout(tmp_path / "lib" / "tools" / "allow_learning.py") == (
        tmp_path, "uv run python lib/tools/")
    assert al.run_prefix(tmp_path, "") == "uv run python lib/tools/"


@pytest.mark.parametrize("prefix", [LONG, SHORT, "uv run python lib/tools/"])
def test_the_offer_gives_a_command_in_the_folders_own_form(prefix):
    text = al.offer_text("grader_fetch.py", prefix)
    assert f"`{prefix}allow_learning.py --remember grader_fetch.py`" in text
    assert f"`{prefix}allow_learning.py --decline grader_fetch.py`" in text


def test_remember_writes_the_project_form_rule_for_that_tool_only(tmp_path):
    root, _ = _nested(tmp_path, True)
    (root / ".codex").mkdir()
    al.remember("grader_fetch.py", root, LONG, ROOT)
    allow = json.loads((root / ".claude" / "settings.json").read_text())["permissions"]["allow"]
    assert allow == [f"Bash({LONG}grader_fetch.py *)"]
    assert ('pattern = ["uv", "run", "--project", "canvas-toolbox", "python", '
            '"canvas-toolbox/lib/tools/grader_fetch.py"]') in (root / al.CODEX_RULES).read_text()


@pytest.mark.parametrize("prefix", [LONG, SHORT])
def test_runs_in_either_form_are_counted(tmp_path, prefix):
    root, _ = _nested(tmp_path, prefix == LONG)
    cmd = f"{prefix}grader_fetch.py --assignment-id 7"
    for _ in range(al.OFFER_AT - 1):
        al.on_asked(cmd, root, ROOT)
        assert al.on_command(cmd, root, prefix, ROOT) is None
    al.on_asked(cmd, root, ROOT)
    assert "--remember grader_fetch.py" in al.on_command(cmd, root, prefix, ROOT)


def test_the_update_recommends_rules_in_the_folders_own_form(tmp_path):
    import _allow_rules as ar
    root, _ = _nested(tmp_path, True)
    rules = ar.recommended_rules(ROOT, al.run_prefix(root, "canvas-toolbox"))
    assert f"Bash({LONG}build_deid_master.py *)" in rules
    assert not any(SHORT in r for r in rules)


@pytest.mark.parametrize("prefix", [LONG, SHORT])
def test_remembering_in_either_form_is_the_instructors_click(prefix):
    import grade_guardian as gg
    assert "grader_fetch.py" in gg.remember_ask(f"{prefix}allow_learning.py --remember grader_fetch.py")

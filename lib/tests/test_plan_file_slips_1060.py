"""#1060: a slip in a plan file's format says what's wrong. In Codex, an unquoted colon in a
quiz title stopped every plan once, and one refusal was read as a toolkit bug. Fake data."""
import re
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "lib" / "tools"))
import canvas_change_plan as plan  # noqa: E402
from test_canvas_change_plan_1027 import plan_file  # noqa: E402,F401

SKILL = (ROOT / "skills" / "course-build" / "SKILL.md").read_text(encoding="utf-8")
PLANS = (ROOT / "skills" / "course-build" / "references" / "plans.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("arg", ["Practice: Mean", "456"])
def test_an_unquoted_title_or_number_says_to_use_quotes_not_that_the_tool_is_wrong(plan_file, capsys, arg):  # noqa: F811
    data = yaml.safe_load(plan_file.read_text(encoding="utf-8"))
    data["operations"][0]["args"] = ["--title", yaml.safe_load(f"[{arg}]")[0], "--apply"]
    plan_file.write_text(yaml.safe_dump(data), encoding="utf-8")
    assert plan.main([str(plan_file)]) == 2
    said = capsys.readouterr().err
    assert "Put quotes around each one that has a colon or is only a number" in said
    assert "supported" not in said


def test_a_plan_file_that_cant_be_read_says_what_usually_causes_it(plan_file, capsys):  # noqa: F811
    text = plan_file.read_text(encoding="utf-8")
    plan_file.write_text(text.replace("Course redesign", "Week 2: practice: quizzes"), encoding="utf-8")
    assert plan.main([str(plan_file)]) == 2
    assert "often a colon in text without quotes" in capsys.readouterr().err
    assert plan.main([str(plan_file), "--json"]) == 2
    assert "often a colon in text without quotes" in capsys.readouterr().out


def test_the_skills_own_examples_read_as_plain_texts():
    blocks = re.findall(r"```yaml\n(.*?)```", PLANS, re.S)
    ops = [op for b in blocks for op in (lambda d: d["operations"] if isinstance(d, dict) else d)(yaml.safe_load(b))]
    assert len(ops) == 4
    assert all(isinstance(a, str) for op in ops for a in op["args"])
    assert not re.search(r"^\s+args: \[[^\"]", PLANS, re.M)
    assert "with quotes around every text" in PLANS


def test_course_build_sends_several_changes_to_the_planning_skill_before_any_edit():
    top = SKILL[:SKILL.index("## Core principle")]
    assert "Load the `planning-interview` skill now, before you edit" in " ".join(top.replace("\n> ", " ").split())

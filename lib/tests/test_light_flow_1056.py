"""A few questions, one plan, one yes (#1056, spec #1047).

The flow is prose an AI follows; scripts/codex_conversation_test.py plays it for real.
These pin what the ticket settled, and that course folders get the rule."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "lib" / "tools"))
import course_agents_md as cam  # noqa: E402

SKILL = " ".join((ROOT / "skills" / "planning-interview" / "SKILL.md").read_text(encoding="utf-8").split())


@pytest.mark.parametrize("settled", [
    "A clear request goes straight to the plan",
    "Questions, only if an answer would change the result",
    "Every question carries your recommended answer",
    "show the plan your recommendations lead to in the same reply",
    "that's the yes to the plan just shown",
    "A plan line is a change, not something to look into",
    "One open question never holds back the plan",
    "Publishing is its own line",
    "A yes covers exactly the changes they saw",
    "A problem with one item doesn't stop the rest",
    "If a TA is answering**, their yes doesn't start the plan",
    "don't ask the TA to update Canvas",
    "Yes to my recommendations and these 9 changes?",
    "`update_reminder.py --asked` as you show the plan",
    "What's left over goes to the board, if they want it",
])
def test_the_skill_says_what_the_ticket_settled(settled):
    assert settled in SKILL


def test_an_audit_ends_with_one_question_about_the_course():
    audit = " ".join((ROOT / "skills" / "audit" / "SKILL.md").read_text(encoding="utf-8").split())
    assert "Findings already decided on the board need no questions" in audit
    assert "the only question an audit ends with" in audit


@pytest.mark.parametrize("own_project", [False, True])
def test_the_one_plan_rule_reaches_the_course_copy(own_project):
    copy = " ".join(cam.nested_copy((ROOT / "AGENTS.md").read_text(encoding="utf-8"), "9.9.9",
                                    own_project=own_project).split())
    for part in ("one plan, one yes", "Load `planning-interview`", "a changed plan needs a new yes",
                 "changes for one student", "A TA's yes waits for the instructor's"):
        assert part in copy, part


@pytest.mark.parametrize("skill", ["audit", "course-build", "improve"])
def test_the_other_skills_lead_to_it(skill):
    assert "planning-interview" in (ROOT / "skills" / skill / "SKILL.md").read_text(encoding="utf-8")

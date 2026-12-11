"""The planning interview: after an audit, the AI asks the instructor before a card
moves to Ready (#799, spec #791).

The skill is prose an AI follows, so these tests pin the decisions the spec settled,
not its wording: where it is shipped, the word instructors see, the answered-card
line, and the hold on audit cards.
"""
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
SKILL = ROOT / "skills" / "planning-interview" / "SKILL.md"
IMPROVE = ROOT / "skills" / "improve" / "SKILL.md"
AUDIT = ROOT / "skills" / "audit" / "SKILL.md"


def _frontmatter(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    return yaml.safe_load(text.split("---", 2)[1])


def test_the_skill_ships_in_the_course_design_package():
    assert _frontmatter(SKILL)["name"] == "planning-interview"
    pkg = yaml.safe_load((ROOT / "agent-packages" / "course-design" / "manifest.yaml")
                         .read_text(encoding="utf-8"))
    assert {"id": "planning-interview", "path": "skills/planning-interview"} in pkg["skills"]


def test_the_description_says_when_to_load_it():
    desc = _frontmatter(SKILL)["description"].lower()
    assert "audit" in desc and "before" in desc


def test_the_glossary_names_it_and_retires_grill_for_instructors():
    text = (ROOT / "knowledge" / "glossary.md").read_text(encoding="utf-8")
    m = re.search(r"^\*\*Planning interview\*\*:\n(.+)\n_Avoid_: (.+)$", text, re.M)
    assert m, "glossary entry for Planning interview"
    assert "grill" in m.group(2).lower()


def test_rounds_have_no_fixed_cap_and_every_question_a_recommendation():
    text = SKILL.read_text(encoding="utf-8").lower()
    assert "as few questions as" in text
    assert "no fixed" in text
    for reply in ('"yes"', '"use your recommendations"', '"skip"'):
        assert reply in text, reply


def test_the_answer_goes_on_the_card_with_role_not_name():
    for path in (SKILL, IMPROVE):
        text = path.read_text(encoding="utf-8")
        assert "  - decided: " in text, path
        assert "by instructor" in text and "by TA (needs instructor)" in text, path


def test_an_audit_card_waits_for_the_instructors_answer():
    for path in (SKILL, IMPROVE):
        text = path.read_text(encoding="utf-8").lower()
        assert "can't move to ready" in text, path


def test_the_audit_and_board_offer_it_now_or_later():
    for path in (AUDIT, IMPROVE):
        text = " ".join(path.read_text(encoding="utf-8").split())  # prose wraps anywhere
        assert "planning-interview" in text, path
        assert "now, or later" in text.lower(), path


def test_recommendations_cite_the_knowledge_base_or_say_judgment_call():
    text = SKILL.read_text(encoding="utf-8").lower()
    assert "knowledge base" in text and "judgment call" in text

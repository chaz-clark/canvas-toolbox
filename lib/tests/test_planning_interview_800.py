"""The planning interview for AI-workflow help, with the answers on a card (#800, spec #791).

When an instructor asks for help setting up an AI workflow (a grading setup, an AI-use
policy, a new kind of assignment), the same rounds and recommendations run, and the
result is a decided card in Ready, so the board stays the one place decisions live.
"""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
SKILL = ROOT / "skills" / "planning-interview" / "SKILL.md"


def _text(path: Path) -> str:
    return " ".join(path.read_text(encoding="utf-8").split())


def test_the_description_names_the_workflow_phrases():
    desc = yaml.safe_load(SKILL.read_text(encoding="utf-8").split("---", 2)[1])["description"]
    for phrase in ("grading setup", "AI-use policy", "new kind of assignment", "help me set up"):
        assert phrase in desc, phrase


def test_workflow_answers_become_a_decided_card_straight_to_ready():
    text = _text(SKILL)
    assert "src: user" in text and "straight to Ready" in text
    assert "decided:" in text


def test_the_rules_table_says_it_serves_workflows_too():
    row = next(ln for ln in (ROOT / "AGENTS.md").read_text(encoding="utf-8").splitlines()
               if ln.startswith("| **`planning-interview`**"))
    assert "workflow" in row.lower()

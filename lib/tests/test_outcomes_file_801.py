"""The course's OUTCOMES.md: its institution's outcomes and the links from its course
outcomes to them (#801, spec #794).

Every outcome here is visibly fake: no institution's real outcomes go in the toolkit.
"""
import re
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "lib" / "tools"))
import _outcomes_file as of  # noqa: E402

GOOD = """# Outcomes — FAKE 101

## Institutional outcomes

| Label | Outcome |
|---|---|
| I1 | Communicate clearly (fake example) |
| I2 | Reason with data (fake example) |
| I3 | Act with integrity \\| and care (fake example) |

## Links

| Course outcome | Institutional outcomes | Status |
|---|---|---|
| Write a clear data report | I1, I2 | confirmed |
| Explain a model's limits | I3 | suggested |
"""


def test_reads_both_tables():
    o = of.parse(GOOD)
    assert list(o.institutional) == ["I1", "I2", "I3"]
    assert o.institutional["I3"] == "Act with integrity | and care (fake example)"
    assert o.links[0] == of.Link("Write a clear data report", ("I1", "I2"), "confirmed")
    assert o.links[1].status == "suggested"


def test_only_confirmed_links_count():
    assert [lk.course_outcome for lk in of.parse(GOOD).confirmed()] == ["Write a clear data report"]


def test_no_file_means_no_institutional_outcomes(tmp_path):
    assert of.load(tmp_path) is None


def test_loads_from_the_course_root(tmp_path):
    (tmp_path / "OUTCOMES.md").write_text(GOOD, encoding="utf-8")
    assert len(of.load(tmp_path).links) == 2


def test_an_empty_links_table_is_fine():
    text = GOOD.split("| Write")[0]
    assert of.parse(text).links == ()


@pytest.mark.parametrize("broken, says", [
    (GOOD.replace("## Institutional outcomes", "## Outcomes of the school"), "Institutional outcomes"),
    (GOOD.replace("## Links", "## Connections"), "Links"),
    (GOOD.replace("| Label | Outcome |", "| Code | Outcome |"), "Label"),
    (GOOD.replace("| I2 | Reason", "| Two | Reason"), "Two"),
    (GOOD.replace("| I2 | Reason", "| I1 | Reason"), "I1"),
    (GOOD.replace("Reason with data (fake example)", " "), "I2"),
    (GOOD.replace("| I1, I2 | confirmed", "| I1, I9 | confirmed"), "I9"),
    (GOOD.replace("| I1, I2 | confirmed", "|  | confirmed"), "Write a clear data report"),
    (GOOD.replace("| I3 | suggested", "| I3 | maybe"), "maybe"),
    (GOOD.replace("| Explain a model's limits |", "| Write a clear data report |"), "twice"),
    (GOOD.replace("| Explain a model's limits | I3 | suggested |", "| Explain a model's limits | I3 |"), "Explain"),
])
def test_a_malformed_file_stops_with_a_plain_message(broken, says):
    with pytest.raises(of.OutcomesFileError) as e:
        of.parse(broken)
    msg = str(e.value)
    assert "OUTCOMES.md" in msg and says in msg


def test_the_template_ships_in_the_audit_skill_and_reads_cleanly():
    template = ROOT / "skills" / "audit" / "OUTCOMES.template.md"
    o = of.parse(template.read_text(encoding="utf-8"))
    assert o.institutional and o.links
    assert all("fake" in text.lower() for text in o.institutional.values())


def test_the_audit_skill_says_how_to_fill_and_confirm_it():
    text = " ".join((ROOT / "skills" / "audit" / "SKILL.md").read_text(encoding="utf-8").split())
    assert "OUTCOMES.md" in text and "OUTCOMES.template.md" in text
    assert "planning-interview" in text
    assert "suggested" in text and "confirmed" in text


def test_the_glossary_has_course_and_institutional_outcomes():
    text = (ROOT / "knowledge" / "glossary.md").read_text(encoding="utf-8")
    for term, acronym in (("Course outcome", "CLO"), ("Institutional outcome", "ILO")):
        m = re.search(rf"^\*\*{term}\*\*:\n(.+)\n_Avoid_: (.+)$", text, re.M)
        assert m, term
        assert acronym in m.group(1) and acronym in m.group(2)


def test_no_institution_specific_outcomes_ship():
    pkg = yaml.safe_load((ROOT / "distribution" / "manifest.yaml").read_text(encoding="utf-8"))
    assert pkg  # the template is the only outcomes file the toolkit ships
    assert not list(ROOT.glob("OUTCOMES.md"))

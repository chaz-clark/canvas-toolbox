"""The alignment audit reports each institutional outcome and flags gaps (#802, spec #794).

All outcomes, assignments and criteria here are visibly fake.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))

import _outcomes_file as of  # noqa: E402
import course_alignment_audit as c  # noqa: E402

OUTCOMES = of.parse("""
## Institutional outcomes

| Label | Outcome |
|---|---|
| I1 | Communicate clearly (fake) |
| I2 | Reason with data (fake) |
| I3 | Serve the community (fake) |
| I4 | Act with integrity (fake) |

## Links

| Course outcome | Institutional outcomes | Status |
|---|---|---|
| Write a clear report | I1, I2 | confirmed |
| Model a dataset | I2 | confirmed |
| Explain bias in data | I4 | confirmed |
| Volunteer reflection | I3 | suggested |
| A title that changed | I1 | confirmed |
""")

CLOS = [
    {"id": 11, "title": "Write a clear report", "description": "Write a clear report of an analysis."},
    {"id": 12, "title": "Model a dataset", "description": "Fit and check a model."},
    {"id": 13, "title": "Explain bias in data", "description": "Explain where bias enters data."},
]
ASSIGNMENTS = [
    {"id": 1, "name": "Lab 1 (fake)", "rubric": [
        {"id": "c1", "description": "Report is clear", "learning_outcome_id": 11}]},
    {"id": 2, "name": "Project (fake)", "rubric": [
        {"id": "c2", "description": "Model is checked", "learning_outcome_id": 12}]},
]


@pytest.fixture
def report():
    alignment = c.audit_alignment(CLOS, ASSIGNMENTS, [])
    return c.audit_institutional(OUTCOMES, CLOS, alignment)


def _row(report, label):
    return next(r for r in report["institutional"] if r["label"] == label)


def test_each_institutional_outcome_lists_what_supports_it(report):
    i2 = _row(report, "I2")
    assert i2["status"] == "supported"
    assert i2["course_outcomes"] == ["Write a clear report", "Model a dataset"]
    assert sorted(i2["assignments"]) == ["Lab 1 (fake)", "Project (fake)"]
    assert {cr["criterion"] for cr in i2["criteria"]} == {"Report is clear", "Model is checked"}


def test_an_outcome_with_no_confirmed_link_is_not_served_not_a_gap(report):
    assert _row(report, "I3")["status"] == "not_served"  # its only link is suggested


def test_linked_but_never_assessed_is_a_gap(report):
    i4 = _row(report, "I4")
    assert i4["status"] == "gap"
    assert i4["course_outcomes"] == ["Explain bias in data"]


def test_a_link_to_an_outcome_it_cant_find_is_flagged(report):
    assert report["unfound_links"] == ["A title that changed"]


def test_suggested_links_are_counted_but_not_used(report):
    assert report["suggested_count"] == 1
    assert "Volunteer reflection" not in sum((r["course_outcomes"] for r in report["institutional"]), [])


def test_a_course_outcome_matches_by_title_or_text_ignoring_case_and_spacing():
    outcomes = of.parse("""
## Institutional outcomes
| Label | Outcome |
|---|---|
| I1 | Communicate (fake) |
## Links
| Course outcome | Institutional outcomes | Status |
|---|---|---|
| write a clear  REPORT of an analysis. | I1 | confirmed |
""")
    res = c.audit_institutional(outcomes, CLOS, c.audit_alignment(CLOS, ASSIGNMENTS, []))
    assert res["unfound_links"] == []
    assert _row(res, "I1")["status"] == "supported"


def test_a_syllabus_outcome_without_an_id_is_found_but_unassessed():
    syllabus = [{"description": "Explain bias in data"}]
    res = c.audit_institutional(OUTCOMES, syllabus, c.audit_alignment(syllabus, ASSIGNMENTS, []))
    assert _row(res, "I4")["status"] == "gap"
    assert "Explain bias in data" not in res["unfound_links"]


def test_the_report_section_names_gaps_and_unserved_outcomes(report):
    text = "\n".join(c._render_institutional(report))
    assert "## Institutional outcomes" in text
    assert "I4" in text and "gap" in text.lower()
    assert "not served by this course" in text.lower()
    assert "A title that changed" in text


def test_json_carries_the_section_only_when_present(report):
    res = c.audit_alignment(CLOS, ASSIGNMENTS, [])
    assert "institutional" not in c._render_json("1", "Fake", res, "now")
    res["institutional"] = report
    assert c._render_json("1", "Fake", res, "now")["institutional"] == report


def test_the_outcomes_file_is_found_at_the_course_root(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert c._course_root(None) == tmp_path.resolve()
    assert c._course_root(str(tmp_path / "course")) == tmp_path.resolve()


def test_the_audit_skill_says_gaps_become_cards():
    text = " ".join((Path(__file__).parents[2] / "skills" / "audit" / "SKILL.md")
                    .read_text(encoding="utf-8").split())
    assert "gap" in text and "card" in text and "not served by this course" in text

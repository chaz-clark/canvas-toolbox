"""
test_clo_quality_audit.py

Unit tests for clo_quality_audit.py CLO scoring logic.

Tests focus on per-CLO scoring flags (measurable, single_barreled, process_not_outcome)
and the course-level verdict logic, NOT on Canvas API integration.
"""

import sys
from pathlib import Path

# Allow imports from lib/tools/
sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))

from clo_quality_audit import score_clo


def test_process_not_outcome_rubric_criterion():
    """Issue #122 — rubric criterion language flagged as process, not outcome."""
    # The false positive from issue #122
    text = "Skills Practice: ... — This criterion uses the assignment total score to assess mastery"
    result = score_clo(text)

    assert "process_not_outcome" in result["hard_flags"], \
        f"Expected 'process_not_outcome' flag for rubric criterion text, got: {result['hard_flags']}"
    assert result["verdict"] in ("partial", "needs_revision"), \
        f"Expected verdict partial/needs_revision, got: {result['verdict']}"


def test_process_not_outcome_instructor_focused():
    """Instructor-focused outcome flagged per Process vs. Outcome anti-pattern."""
    text = "The instructor will describe types of fire extinguishers"
    result = score_clo(text)

    assert "process_not_outcome" in result["hard_flags"], \
        f"Expected 'process_not_outcome' flag for instructor-focused text, got: {result['hard_flags']}"


def test_valid_clo_not_flagged_as_process():
    """Well-formed CLO should NOT be flagged as process."""
    # Valid observable-verb outcome
    text = "Students will evaluate the ecological impact of deforestation using the criteria discussed in class"
    result = score_clo(text)

    assert "process_not_outcome" not in result["hard_flags"], \
        f"Valid CLO should not be flagged as process, got: {result['hard_flags']}"


def test_measurable_flag():
    """Non-observable verb (understand) should be flagged as not_measurable."""
    text = "Students will understand the water cycle"
    result = score_clo(text)

    assert "not_measurable" in result["hard_flags"], \
        f"Expected 'not_measurable' flag for 'understand' verb, got: {result['hard_flags']}"


def test_double_barreled_flag():
    """Two distinct goals in one outcome should be flagged as double_barreled."""
    text = "Students will design and evaluate a mobile application"
    result = score_clo(text)

    assert "double_barreled" in result["hard_flags"], \
        f"Expected 'double_barreled' flag for 'design and evaluate', got: {result['hard_flags']}"


def test_means_clause_not_double_barreled():
    """Means clause ('to produce') should NOT be flagged as double-barreled."""
    text = "Students will use Python to produce visualizations"
    result = score_clo(text)

    assert "double_barreled" not in result["hard_flags"], \
        f"Means clause should not be flagged as double-barreled, got: {result['hard_flags']}"


def test_clean_clo_meets_criteria():
    """Well-formed CLO with observable verb should meet criteria."""
    text = "Students will explain the water cycle and its phases"
    result = score_clo(text)

    assert result["verdict"] == "meets_criteria", \
        f"Clean CLO should meet criteria, got verdict: {result['verdict']}, flags: {result['hard_flags']}"
    assert len(result["hard_flags"]) == 0, \
        f"Clean CLO should have no hard flags, got: {result['hard_flags']}"


def test_multiple_flags_needs_revision():
    """CLO with 2+ hard flags should get needs_revision verdict."""
    # Instructor-focused + double-barreled
    text = "The instructor will design and evaluate learning activities"
    result = score_clo(text)

    assert result["verdict"] == "needs_revision", \
        f"Expected needs_revision for 2+ flags, got: {result['verdict']}"
    assert len(result["hard_flags"]) >= 2, \
        f"Expected at least 2 hard flags, got: {result['hard_flags']}"


# --- Beyond Bloom advisories (outcomes_quality_knowledge.md "Beyond Bloom") ---

from clo_quality_audit import audit_clos


def test_ai_automatable_advisory_on_leading_verb():
    """A CLO led by a step AI performs gets the advisory — and no hard flag."""
    r = score_clo("Calculate how much of each material to order, and when.")
    assert "ai_automatable" in r["advisory"]
    assert r["verdict"] == "meets_criteria"


def test_ai_automatable_not_fired_by_incidental_verb():
    """'calculate' later in the sentence is a means, not the outcome's verb."""
    r = score_clo("Recommend an order plan to a manager, using calculated shadow prices.")
    assert "ai_automatable" not in r["advisory"]


def test_translate_is_not_ai_automatable():
    """'translate a problem into a model' is formulation — must not fire."""
    r = score_clo("Translate a supply chain decision into an optimization model.")
    assert "ai_automatable" not in r["advisory"]


# Outcome kinds come from the course folder (outcome_kinds.json), never built in:
# which kinds a course must name is the institution's call, not the toolkit's.
import json  # noqa: E402

import pytest  # noqa: E402

from clo_quality_audit import load_outcome_kinds, _render  # noqa: E402

KINDS = [
    {"name": "character_values", "keywords": ["ethic*", "integrity", "act with"]},
    {"name": "learning_to_learn", "keywords": ["reflect*", "own learning"]},
]


def test_kinds_gaps_reports_kinds_no_clo_names():
    res = audit_clos(["Formulate an optimization model.", "Evaluate inventory policies."], KINDS)
    assert res["kinds_gaps"] == ["character_values", "learning_to_learn"]
    assert "kinds_gaps" not in res["course_flags"]  # review signal, not a flag


def test_kinds_gaps_cleared_by_matching_clo():
    res = audit_clos(["Formulate an optimization model.",
                      "Recognize and deal with ethical issues at work.",
                      "Reflect on how their own learning process changed over the course."], KINDS)
    assert res["kinds_gaps"] == []


def test_a_star_keyword_matches_word_starts_never_the_middle_of_a_word():
    """'ethic*' matches 'ethical', never 'metaethic'."""
    res = audit_clos(["Apply a metaethic framework.", "Model the data."],
                     [{"name": "character_values", "keywords": ["ethic*"]}])
    assert res["kinds_gaps"] == ["character_values"]
    res = audit_clos(["Weigh ethical trade-offs."],
                     [{"name": "character_values", "keywords": ["ethic*"]}])
    assert res["kinds_gaps"] == []


def test_a_plain_keyword_matches_the_whole_word_only():
    """'character' must not match 'Characterize'; 'desire' not 'desired accuracy'."""
    kinds = [{"name": "character_values", "keywords": ["character", "desire"]}]
    res = audit_clos(["Characterize the sampling distribution to the desired accuracy."], kinds)
    assert res["kinds_gaps"] == ["character_values"]


def test_kinds_gaps_does_not_change_verdict():
    """Same CLOs with and without a gap → same verdict."""
    base = ["Formulate an optimization model.", "Evaluate inventory policies.",
            "Recommend a course of action to a manager."]
    with_gap = audit_clos(base, KINDS)
    no_gap = audit_clos(base + ["Act with integrity when reporting model limits."], KINDS)
    assert "character_values" in with_gap["kinds_gaps"]
    assert "character_values" not in no_gap["kinds_gaps"]
    assert with_gap["verdict"] == no_gap["verdict"] == "meets_criteria"


def test_no_kinds_file_means_no_kinds_check(tmp_path):
    assert load_outcome_kinds(tmp_path) is None
    res = audit_clos(["Formulate an optimization model."], None)
    assert res["kinds_gaps"] is None


def test_kinds_file_is_read_from_the_course_folder(tmp_path):
    (tmp_path / "outcome_kinds.json").write_text(json.dumps({"kinds": KINDS}))
    assert load_outcome_kinds(tmp_path) == KINDS


@pytest.mark.parametrize("body", ["not json", json.dumps({"kinds": "x"}),
                                  json.dumps({"kinds": [{"name": "a"}]}),
                                  json.dumps({"kinds": [{"name": "a", "keywords": []}]})])
def test_a_kinds_file_that_cant_be_used_stops_with_a_plain_message(tmp_path, body):
    (tmp_path / "outcome_kinds.json").write_text(body)
    with pytest.raises(ValueError, match="outcome_kinds.json"):
        load_outcome_kinds(tmp_path)


def test_report_says_how_to_turn_on_the_kinds_check():
    res = audit_clos(["Formulate an optimization model."], None)
    text = "\n".join(_render("1", "Course", res, False, "now"))
    assert "outcome_kinds.json" in text


def test_the_example_file_in_the_knowledge_doc_works(tmp_path):
    """The BYU-I example in outcomes_quality_knowledge.md loads and catches the
    cases the built-in patterns used to (#465)."""
    doc = (Path(__file__).resolve().parents[1] / "agents" / "knowledge"
           / "outcomes_quality_knowledge.md").read_text(encoding="utf-8")
    block = doc.split("Example `outcome_kinds.json`", 1)[1].split("```json", 1)[1].split("```", 1)[0]
    (tmp_path / "outcome_kinds.json").write_text(block)
    kinds = load_outcome_kinds(tmp_path)
    assert audit_clos(["Formulate an optimization model.", "Evaluate inventory policies."],
                      kinds)["kinds_gaps"] == ["character_values", "learning_to_learn"]
    assert audit_clos(["Recognize and deal with ethical issues at work.",
                       "Reflect on how their own learning process changed."],
                      kinds)["kinds_gaps"] == []
    # narrow on purpose: "values of a variable" is not a character outcome
    assert "character_values" in audit_clos(["Compute the values of a variable."],
                                            kinds)["kinds_gaps"]


def test_report_says_plainly_that_the_kinds_check_is_off():
    res = audit_clos(["Formulate an optimization model."], None)
    line = next(l for l in _render("1", "Course", res, False, "now") if "outcome_kinds.json" in l)
    assert line.index("outcome_kinds.json") > line.index("(")  # the file name follows the sentence


def test_kinds_file_found_next_to_course_dir(tmp_path):
    from clo_quality_audit import kinds_folder
    assert kinds_folder(str(tmp_path / "other" / "course")) == tmp_path / "other"
    assert kinds_folder(None) == Path.cwd()


@pytest.mark.parametrize("clo,flagged", [
    ("Listen to stakeholder concerns and propose a plan.", False),
    ("Defines the key terms of inventory theory.", True),
    ("Listing the steps of the simplex method.", True),
    ("Summarizing a case for a manager.", True),
])
def test_leading_verb_endings_are_real_endings(clo, flagged):
    assert ("ai_automatable" in score_clo(clo)["advisory"]) is flagged

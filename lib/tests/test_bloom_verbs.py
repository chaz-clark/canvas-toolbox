"""Tests for bloom_verbs — pure-data taxonomy helpers."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))

from bloom_verbs import (
    BLOOM_LEVELS,
    BLOOM_RANK,
    BLOOM_VERBS,
    AI_AUTOMATABLE,
    NON_OBSERVABLE,
    detect_bloom,
    all_bloom_levels,
    primary_verb,
    leading_nonobservable,
)


# ---------------------------------------------------------------------------
# Structural sanity
# ---------------------------------------------------------------------------

def test_bloom_levels_ordered():
    assert BLOOM_LEVELS == ["remember", "understand", "apply", "analyze", "evaluate", "create"]


def test_bloom_rank_matches_levels():
    for i, lvl in enumerate(BLOOM_LEVELS):
        assert BLOOM_RANK[lvl] == i + 1


def test_bloom_verbs_covers_all_levels():
    for lvl in BLOOM_LEVELS:
        assert lvl in BLOOM_VERBS
        assert len(BLOOM_VERBS[lvl]) > 0


# ---------------------------------------------------------------------------
# detect_bloom
# ---------------------------------------------------------------------------

def test_detect_bloom_remember_verb():
    lvl, rank = detect_bloom("Students will define key terms.")
    assert lvl == "remember"
    assert rank == 1


def test_detect_bloom_create_verb():
    lvl, rank = detect_bloom("Learners will design a prototype.")
    assert lvl == "create"
    assert rank == 6


def test_detect_bloom_returns_highest_level():
    # Text has both 'list' (remember) and 'analyze' (analyze); should return analyze
    lvl, rank = detect_bloom("Students will list and analyze the data.")
    assert lvl == "analyze"
    assert rank > 1


def test_detect_bloom_no_verb():
    lvl, rank = detect_bloom("No recognizable verb here at all!")
    # "recognize" is in NON_OBSERVABLE, not BLOOM_VERBS, so no match
    assert lvl is None
    assert rank == 0


def test_detect_bloom_stemmed_verb():
    # "designing" → base "design" → create
    lvl, rank = detect_bloom("Students are designing a system.")
    assert lvl == "create"


def test_detect_bloom_html_stripped():
    lvl, rank = detect_bloom("<p>Students will <b>evaluate</b> outcomes.</p>")
    assert lvl == "evaluate"


def test_detect_bloom_empty():
    assert detect_bloom("") == (None, 0)
    assert detect_bloom(None) == (None, 0)


# ---------------------------------------------------------------------------
# all_bloom_levels
# ---------------------------------------------------------------------------

def test_all_bloom_levels_single():
    result = all_bloom_levels("Students will apply the concept.")
    assert result == {"apply"}


def test_all_bloom_levels_multiple():
    result = all_bloom_levels("Define the terms and design a solution.")
    assert "remember" in result
    assert "create" in result


def test_all_bloom_levels_empty():
    assert all_bloom_levels("") == set()


# ---------------------------------------------------------------------------
# primary_verb
# ---------------------------------------------------------------------------

def test_primary_verb_plain():
    assert primary_verb("Analyze the case study.") == "analyze"


def test_primary_verb_sata_stem():
    # 'will be able to' prefix stripped
    assert primary_verb("Students will be able to evaluate options.") == "evaluate"


def test_primary_verb_students_will_stem():
    assert primary_verb("Students will describe the process.") == "describe"


def test_primary_verb_ai_automatable():
    # "calculate" is in AI_AUTOMATABLE
    result = primary_verb("Calculate the mean of the dataset.")
    assert result == "calculate"


def test_primary_verb_none_when_no_known_verb():
    assert primary_verb("The sky is blue and the sun shines.") is None


# ---------------------------------------------------------------------------
# leading_nonobservable
# ---------------------------------------------------------------------------

def test_leading_nonobservable_detects_understand():
    result = leading_nonobservable("Students will understand the concept.")
    assert result == "understand"


def test_leading_nonobservable_detects_phrase():
    result = leading_nonobservable("Be aware of the lab safety rules.")
    assert result == "be aware of"


def test_leading_nonobservable_observable_verb_first():
    # "analyze" is observable, so should return None
    result = leading_nonobservable("Students will analyze the data.")
    assert result is None


def test_leading_nonobservable_empty():
    assert leading_nonobservable("") is None


# ---------------------------------------------------------------------------
# AI_AUTOMATABLE sanity
# ---------------------------------------------------------------------------

def test_ai_automatable_contains_key_entries():
    for v in ("calculate", "summarize", "list", "recall"):
        assert v in AI_AUTOMATABLE

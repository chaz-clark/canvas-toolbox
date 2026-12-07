"""Tier 1 unit tests — bloom_verbs (pure data + verb checks). Source: lib/tools/bloom_verbs.py"""
import sys
from pathlib import Path

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import bloom_verbs as bv


def test_every_level_has_rank_and_verbs():
    assert list(bv.BLOOM_RANK) == bv.BLOOM_LEVELS
    assert all(bv.BLOOM_VERBS[l] for l in bv.BLOOM_LEVELS)


def test_detect_bloom_returns_highest_level():
    assert bv.detect_bloom("List and then design a system") == ("create", 6)


def test_detect_bloom_inflected_and_html():
    assert bv.detect_bloom("<p>Students <b>analyzed</b> data</p>")[0] == "analyze"


def test_detect_bloom_none():
    assert bv.detect_bloom("") == (None, 0)
    assert bv.detect_bloom(None) == (None, 0)
    assert bv.detect_bloom("xyzzy plugh") == (None, 0)


def test_all_bloom_levels_collects_each_distinct():
    assert bv.all_bloom_levels("Define terms and evaluate options") == {"remember", "evaluate"}
    assert bv.all_bloom_levels("") == set()


def test_primary_verb_leading_after_stem():
    assert bv.primary_verb("Students will be able to calculate loan payments") == "calculate"
    assert bv.primary_verb("1. Summarizing results") == "summarize"
    assert bv.primary_verb("") is None


def test_primary_verb_listen_is_not_list():
    assert bv.primary_verb("Listen to the client") is None


def test_leading_nonobservable():
    assert bv.leading_nonobservable("Students will be able to understand recursion") == "understand"
    assert bv.leading_nonobservable("Be aware of the risks") == "be aware of"
    assert bv.leading_nonobservable("Students will explain recursion") is None


def test_ai_automatable_excludes_translate():
    assert "translate" not in bv.AI_AUTOMATABLE and "calculate" in bv.AI_AUTOMATABLE

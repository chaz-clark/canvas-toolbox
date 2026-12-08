"""Tier 1 unit tests — vote_feature pure-logic helpers (no network).
Source: lib/tools/vote_feature.py
"""
import sys
from pathlib import Path

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import vote_feature as vf


def test_get_user_hash_is_64_hex_chars():
    h = vf._get_user_hash()
    assert len(h) == 64 and all(c in "0123456789abcdef" for c in h)


def test_get_user_hash_is_deterministic():
    assert vf._get_user_hash() == vf._get_user_hash()


def test_fuzzy_match_exact_id():
    assert vf._fuzzy_match_feature("grade-forecast") == "grade-forecast"


def test_fuzzy_match_partial_name():
    result = vf._fuzzy_match_feature("grade forecast")
    assert result == "grade-forecast"


def test_fuzzy_match_no_match():
    assert vf._fuzzy_match_feature("completely-unknown-feature-xyz") is None


def test_all_features_have_names():
    for fid, name in vf._FEATURES.items():
        assert isinstance(fid, str) and isinstance(name, str)
        assert fid and name

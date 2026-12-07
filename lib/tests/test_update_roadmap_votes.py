"""Tests for update_roadmap_votes — pure regex helpers."""
from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))

import update_roadmap_votes as urv


# ---------------------------------------------------------------------------
# _FEATURES registry sanity
# ---------------------------------------------------------------------------

def test_features_non_empty():
    assert len(urv._FEATURES) > 0


def test_features_all_string_keys_and_values():
    for k, v in urv._FEATURES.items():
        assert isinstance(k, str)
        assert isinstance(v, str)
        assert k  # non-empty key
        assert v  # non-empty label


# ---------------------------------------------------------------------------
# update_roadmap content logic (extracted from update_roadmap)
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# Note: the update_roadmap function calls fetch_votes (network) so we test
# the pure regex patterns inline rather than calling the full function.
# ---------------------------------------------------------------------------


def test_vote_string_singular():
    name = "Student grade forecast"
    md = f"## Phase 1\n\n- **{name}** — description here\n"
    # Simulate what update_roadmap does for 1 vote
    vote_str = "vote"
    pattern_plain = re.escape(f"**{name}**")
    result = re.sub(pattern_plain, f"**{name} (1 {vote_str})**", md)
    assert "(1 vote)" in result


def test_vote_string_plural():
    name = "Student grade forecast"
    md = f"## Phase 1\n\n- **{name}** — description here\n"
    vote_str = "votes"
    pattern_plain = re.escape(f"**{name}**")
    result = re.sub(pattern_plain, f"**{name} (5 {vote_str})**", md)
    assert "(5 votes)" in result


def test_vote_replacement_overwrites_old_count():
    name = "Student grade forecast"
    md = f"- **{name} (3 votes)** — description\n"
    # Remove old count first
    pattern_with = re.escape(f"**{name}") + r" \(\d+ votes?\)\*\*"
    md = re.sub(pattern_with, f"**{name}**", md)
    # Now insert new count
    md = re.sub(re.escape(f"**{name}**"), f"**{name} (10 votes)**", md)
    assert "(10 votes)" in md
    assert "(3 votes)" not in md


def test_zero_votes_not_inserted():
    # update_roadmap skips features with 0 votes — no "(0 votes)" noise
    name = "Student grade forecast"
    md = f"- **{name}** — something\n"
    votes = {urv._FEATURES[k]: 0 for k in urv._FEATURES}
    for feature_id, feature_name in urv._FEATURES.items():
        count = votes.get(feature_name, 0)
        if count == 0:
            continue  # module skips zeros
        md = re.sub(re.escape(f"**{feature_name}**"), f"**{feature_name} ({count} votes)**", md)
    assert "(0 votes)" not in md

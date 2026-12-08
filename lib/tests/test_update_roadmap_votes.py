"""Tests for update_roadmap_votes — registry sanity + update_roadmap with fetch_votes stubbed."""
from __future__ import annotations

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
# update_roadmap — exercised end-to-end against a tmp ROADMAP with fetch_votes
# monkeypatched (no network)
# ---------------------------------------------------------------------------

NAME = "Student grade forecast"
FID = "grade-forecast"


def _run(monkeypatch, tmp_path, md, votes, dry_run=False):
    roadmap = tmp_path / "ROADMAP.md"
    roadmap.write_text(md)
    monkeypatch.setattr(urv, "_ROADMAP_PATH", roadmap)
    monkeypatch.setattr(urv, "fetch_votes", lambda: votes)
    urv.update_roadmap(dry_run=dry_run)
    return roadmap.read_text()


def test_vote_string_singular(monkeypatch, tmp_path):
    out = _run(monkeypatch, tmp_path, f"- **{NAME}** — desc\n", {FID: 1})
    assert f"**{NAME} (1 vote)**" in out
    assert "(1 votes)" not in out


def test_vote_string_plural(monkeypatch, tmp_path):
    out = _run(monkeypatch, tmp_path, f"- **{NAME}** — desc\n", {FID: 5})
    assert f"**{NAME} (5 votes)**" in out


def test_vote_replacement_overwrites_old_count(monkeypatch, tmp_path):
    out = _run(monkeypatch, tmp_path, f"- **{NAME} (3 votes)** — desc\n", {FID: 10})
    assert "(10 votes)" in out
    assert "(3 votes)" not in out


def test_zero_votes_not_inserted(monkeypatch, tmp_path):
    md = f"- **{NAME}** — desc\n"
    out = _run(monkeypatch, tmp_path, md, {FID: 0})
    assert out == md
    assert "(0 votes)" not in out


def test_dry_run_does_not_write(monkeypatch, tmp_path):
    md = f"- **{NAME}** — desc\n"
    out = _run(monkeypatch, tmp_path, md, {FID: 4}, dry_run=True)
    assert out == md


def test_no_votes_leaves_file_untouched(monkeypatch, tmp_path):
    md = f"- **{NAME}** — desc\n"
    assert _run(monkeypatch, tmp_path, md, {}) == md


def test_missing_roadmap_exits(monkeypatch, tmp_path):
    import pytest
    monkeypatch.setattr(urv, "_ROADMAP_PATH", tmp_path / "nope.md")
    with pytest.raises(SystemExit):
        urv.update_roadmap(dry_run=False)

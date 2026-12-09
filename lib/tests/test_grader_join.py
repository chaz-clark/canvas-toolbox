"""Tier 1 unit tests — grader_join pure-logic helpers (no Canvas, no network).
Source: lib/tools/grader_join.py
"""
import json
import sys
from pathlib import Path

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import grader_join as gj


def test_extract_uid_fetch_format():
    """grader_fetch.py format: prefix_userid.ext"""
    r = gj.extract_uid("SURVEY_900003.pdf")
    assert r == (900003, False)


def test_extract_uid_external_flag():
    r = gj.extract_uid("SURVEY_900003_external.md")
    assert r == (900003, True)


def test_extract_uid_bulk_canvas_format():
    """Canvas bulk-download format: Lastname_Firstname_userid_..."""
    r = gj.extract_uid("Smith_John_900001_submission.pdf")
    assert r is not None and r[0] == 900001


def test_extract_uid_no_match():
    assert gj.extract_uid("README.md") is None
    assert gj.extract_uid("") is None
    assert gj.extract_uid(None) is None


def test_find_surface_dirs_own_keymap(tmp_path):
    (tmp_path / ".keymap.json").write_text('{"map":{}}')
    surfaces = gj.find_surface_dirs(tmp_path)
    assert len(surfaces) == 1
    assert surfaces[0][0] == tmp_path.name


def test_find_surface_dirs_subdirs(tmp_path):
    for d in ["ai_log", "cohesive_narrative"]:
        sd = tmp_path / d
        sd.mkdir()
        (sd / ".keymap.json").write_text('{"map":{}}')
    surfaces = gj.find_surface_dirs(tmp_path)
    names = {s[0] for s in surfaces}
    assert names == {"ai_log", "cohesive_narrative"}


def test_find_surface_dirs_no_keymap(tmp_path):
    assert gj.find_surface_dirs(tmp_path) == []


def test_load_keymap(tmp_path):
    p = tmp_path / ".keymap.json"
    p.write_text(json.dumps({"map": {"K1": "SURVEY_1001.pdf"}}))
    km = gj.load_keymap(tmp_path)
    assert km == {"K1": "SURVEY_1001.pdf"}


def test_load_keymap_flat_format(tmp_path):
    """Flat dict (not wrapped in {map:...}) returns empty because load_keymap
    expects the {map:{...}} wrapper form; flat dicts return {}."""
    p = tmp_path / ".keymap.json"
    p.write_text(json.dumps({"K2": "file_1002.pdf"}))
    km = gj.load_keymap(tmp_path)
    # flat dict has no "map" key → load_keymap returns {}
    assert km == {}


def test_load_ta_grades(tmp_path):
    data = [{"user_id": 1001, "grade": "complete", "score": 1.0}]
    (tmp_path / "ta_grades_ai_log.json").write_text(json.dumps(data))
    result = gj.load_ta_grades(tmp_path, "ai_log")
    assert result[1001] == {"grade": "complete", "score": 1.0}


def test_build_join_single_surface(tmp_path):
    keymap = {"K1": "SURVEY_900001.pdf", "K2": "SURVEY_900002.pdf"}
    (tmp_path / ".keymap.json").write_text(json.dumps({"map": keymap}))
    rows = gj.build_join(tmp_path)
    uids = {r["user_id"] for r in rows}
    assert uids == {900001, 900002}
    assert all(tmp_path.name in r["keys"] for r in rows)


def test_build_join_prefers_original_over_external(tmp_path):
    """External key seen first, original second → the swap branch keeps the original."""
    keymap = {
        "K-EXT": "SURVEY_900001_external.md",
        "K-ORIG": "SURVEY_900001.pdf",
    }
    (tmp_path / ".keymap.json").write_text(json.dumps({"map": keymap}))
    rows = gj.build_join(tmp_path)
    assert len(rows) == 1
    assert rows[0]["user_id"] == 900001
    assert rows[0]["keys"] == {tmp_path.name: "K-ORIG"}


def test_build_join_keeps_original_when_external_comes_second(tmp_path):
    """Original key seen first, external second → the external is ignored."""
    keymap = {
        "K-ORIG": "SURVEY_900001.pdf",
        "K-EXT": "SURVEY_900001_external.md",
    }
    (tmp_path / ".keymap.json").write_text(json.dumps({"map": keymap}))
    rows = gj.build_join(tmp_path)
    assert len(rows) == 1
    assert rows[0]["keys"] == {tmp_path.name: "K-ORIG"}

"""Tier 1 — grader_config_audit: grading config ↔ Canvas assignment cross-check (BYU-59).

Read-only. Config normalisation, flag evaluation (fails/warns), and the audit
loop with a stubbed assignment index — no credentials.
"""
from __future__ import annotations

import sys
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import grader_config_audit as G  # noqa: E402


def test_env_canvas_adds_scheme(monkeypatch):
    monkeypatch.setenv("CANVAS_API_TOKEN", "t")
    monkeypatch.setenv("CANVAS_COURSE_ID", "5")
    monkeypatch.setenv("CANVAS_BASE_URL", "x.instructure.com/")
    assert G._env_canvas(None) == ("t", "5", "https://x.instructure.com")
    assert G._env_canvas("9")[1] == "9"


def test_load_config_json_and_yaml(tmp_path):
    j = tmp_path / "c.json"
    j.write_text('{"a": 1}', encoding="utf-8")
    assert G._load_config(j) == {"a": 1}
    y = tmp_path / "c.yaml"
    y.write_text("a:\n  - 1\n  - 2\n", encoding="utf-8")
    assert G._load_config(y) == {"a": [1, 2]}


def test_extract_dimensions_both_shapes():
    cfg = {
        "reconciliation": {"dimensions": [
            {"dimension": "Labs", "assignment_ids": [1, 2], "expected_group_regex": "lab",
             "due_before": "2026-04-01"}]},
        "competency": {"elements": {"Quiz": {"ids": [3], "due_after": "2026-01-01"}}},
    }
    dims = G._extract_dimensions(cfg)
    assert [d["name"] for d in dims] == ["Labs", "Quiz"]
    assert dims[0]["source"] == "gradebook" and dims[0]["ids"] == [1, 2]
    assert dims[0]["origin"] == "reconciliation.dimensions"
    assert dims[1]["origin"] == "competency.elements" and dims[1]["due_after"] == "2026-01-01"
    assert G._extract_dimensions({}) == []


def test_name_tokens():
    assert G._name_tokens("Weekly_Lab-Reports and the Quiz") == {"weekly", "lab", "reports", "quiz"}


def test_parse_due_and_iso_date():
    assert G._parse_due(None) is None and G._parse_due("garbage") is None
    assert G._parse_due("2026-03-15T06:59:00Z").year == 2026
    d = G._parse_iso_date("2026-03-15")
    assert d.tzinfo is not None and d.hour == 0
    assert G._parse_iso_date("bad") is None and G._parse_iso_date("") is None


def _assn(group="Labs", due="2026-03-10T06:59:00Z"):
    return {"assignment_group_name": group, "due_at": due, "name": "A"}


def test_evaluate_missing_assignment_fails():
    assert G._evaluate({"name": "X"}, None) == (["id_not_in_course"], [])


def test_evaluate_group_regex_match_and_mismatch():
    ok = G._evaluate({"name": "Labs", "expected_group_regex": "^lab"}, _assn())
    assert ok == ([], [])  # case-insensitive match, due set → no warn
    fails, _ = G._evaluate({"name": "Labs", "expected_group_regex": "^exam"}, _assn())
    assert fails and fails[0].startswith("group_mismatch")


def test_evaluate_invalid_regex_is_warning_not_crash():
    fails, warns = G._evaluate({"name": "L", "expected_group_regex": "("}, _assn())
    assert fails == [] and any(w.startswith("expected_group_regex_invalid") for w in warns)


def test_evaluate_name_token_hint_when_no_regex():
    _, warns = G._evaluate({"name": "Projects"}, _assn(group="Exams"))
    assert any(w.startswith("group_mismatch_hint") for w in warns)
    _, warns = G._evaluate({"name": "Labs"}, _assn(group="Weekly Labs"))
    assert not warns


def test_evaluate_due_window():
    dim = {"name": "Labs", "due_before": "2026-03-01", "due_after": "2026-01-01"}
    fails, _ = G._evaluate(dim, _assn(due="2026-03-10T06:59:00Z"))
    assert fails == ["due_out_of_range (due_at=2026-03-10 > due_before=2026-03-01)"]
    fails, _ = G._evaluate(dim, _assn(due="2025-12-10T06:59:00Z"))
    assert fails == ["due_out_of_range (due_at=2025-12-10 < due_after=2026-01-01)"]
    assert G._evaluate(dim, _assn(due="2026-02-01T06:59:00Z"))[0] == []


def test_evaluate_due_unset_warnings():
    _, warns = G._evaluate({"name": "Labs", "due_before": "2026-03-01"}, _assn(due=None))
    assert "due_unset_but_dim_states_cutoff" in warns
    _, warns = G._evaluate({"name": "Labs"}, _assn(due=None))
    assert "due_unset" in warns


def test_build_assignment_index(monkeypatch):
    monkeypatch.setattr(G, "_get_paged", lambda *a, **k: [
        {"id": 1, "name": "Labs", "assignments": [
            {"id": "11", "name": "L1", "points_possible": 10, "due_at": "d"},
            {"name": "no id"}]},
        {"id": 2, "name": None, "assignments": None},
    ])
    idx = G._build_assignment_index("b", {}, "1")
    assert list(idx) == [11]
    assert idx[11]["assignment_group_name"] == "Labs" and idx[11]["assignment_group_id"] == 1


def test_audit_id_prefers_index_then_direct_lookup(monkeypatch):
    idx = {1: {"id": 1, "name": "cached"}}
    assert G._audit_id("b", {}, "c", 1, idx)["name"] == "cached"
    monkeypatch.setattr(G, "_get_one", lambda *a: {"id": 2, "name": "direct", "assignment_group_id": 7})
    out = G._audit_id("b", {}, "c", 2, idx)
    assert out["name"] == "direct" and "direct lookup" in out["assignment_group_name"]
    monkeypatch.setattr(G, "_get_one", lambda *a: None)
    assert G._audit_id("b", {}, "c", 3, idx) is None


def test_audit_end_to_end_rows(monkeypatch):
    monkeypatch.setattr(G, "_build_assignment_index", lambda *a: {
        1: {"id": 1, "name": "L1", "assignment_group_name": "Labs",
            "points_possible": 10, "due_at": "2026-03-10T06:59:00Z"}})
    monkeypatch.setattr(G, "_get_one", lambda *a: None)
    dims = [{"name": "Labs", "source": "gradebook", "ids": [1, 404], "origin": "o",
             "expected_group_regex": "labs"},
            {"name": None, "ids": [1], "source": "gradebook", "origin": "o"}]  # nameless: skipped
    res = G.audit("b", {}, "c", dims)
    assert len(res["dimensions"]) == 1
    rows = res["dimensions"][0]["rows"]
    assert rows[0]["fails"] == [] and rows[0]["name"] == "L1"
    assert rows[1]["fails"] == ["id_not_in_course"] and rows[1]["name"] == "<NOT IN COURSE>"

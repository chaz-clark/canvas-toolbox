"""Tier 1 unit tests — workload_audit pure-logic helpers.
Source: lib/tools/workload_audit.py
"""
import sys
from pathlib import Path

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import workload_audit as wa


def _asgn(due=None, pts=10, types=("online_upload",)):
    return {"due_at": due, "points_possible": pts, "submission_types": list(types)}


def _week(y, w, d=1):
    """ISO year/week/day -> date string in format workload_audit._parse_dt handles."""
    from datetime import date
    dt = date.fromisocalendar(y, w, d)
    return dt.strftime("%Y-%m-%dT12:00:00Z")


def test_parse_dt_valid():
    result = wa._parse_dt("2026-09-01T23:59:00Z")
    assert result is not None


def test_parse_dt_none():
    assert wa._parse_dt(None) is None
    assert wa._parse_dt("") is None


def test_is_work_online_upload():
    assert wa._is_work(_asgn(types=["online_upload"])) is True


def test_is_work_no_submission():
    assert wa._is_work(_asgn(types=["none"])) is False
    assert wa._is_work(_asgn(types=[])) is False


def test_audit_workload_basic():
    items = [_asgn(due=_week(2026, i)) for i in range(1, 8)]
    r = wa.audit_workload(items, None)
    assert r["gradable_items"] == 7
    assert r["verdict"] == "balanced"
    assert r["flags"] == []


def test_audit_workload_uneven_distribution():
    # 3 items in week 1 vs 1 each in weeks 3, 5 -> should flag uneven
    heavy = [_asgn(due=_week(2026, 1)) for _ in range(4)]
    light = [_asgn(due=_week(2026, i)) for i in range(3, 8)]
    r = wa.audit_workload(heavy + light, None)
    assert "uneven_distribution" in r["flags"]


def test_audit_workload_mostly_unscheduled():
    items = [_asgn(due=None) for _ in range(10)] + [_asgn(due=_week(2026, 1))]
    r = wa.audit_workload(items, None)
    assert "mostly_unscheduled" in r["flags"]


def test_audit_workload_volume_credits():
    items = [_asgn(due=_week(2026, i % 14 + 1)) for i in range(50)]
    r = wa.audit_workload(items, 3)
    # 50 items vs ~18-54 expected for 3 credits — in range
    assert r["volume_note"].startswith("in range")
    assert "low_volume" not in r["flags"]
    assert "high_volume" not in r["flags"]


def test_audit_workload_volume_low():
    items = [_asgn(due=_week(2026, i)) for i in range(1, 4)]
    r = wa.audit_workload(items, 3)
    # 3 items vs ~18-54 expected for 3 credits
    assert r["volume_note"].startswith("low")
    assert "low_volume" in r["flags"]


def test_audit_workload_volume_high():
    items = [_asgn(due=_week(2026, i % 14 + 1)) for i in range(60)]
    r = wa.audit_workload(items, 3)
    # 60 items vs ~18-54 expected for 3 credits
    assert r["volume_note"].startswith("high")
    assert "high_volume" in r["flags"]


def test_audit_workload_no_credits_no_volume_note():
    items = [_asgn(due=_week(2026, i)) for i in range(1, 8)]
    assert wa.audit_workload(items, None)["volume_note"] is None


def test_audit_workload_front_loaded():
    # 6 active weeks; first third (2 weeks) carries 4 items, last third 2.
    counts = {1: 2, 2: 2, 3: 1, 4: 1, 5: 1, 6: 1}
    items = [_asgn(due=_week(2026, w)) for w, c in counts.items() for _ in range(c)]
    r = wa.audit_workload(items, None)
    assert "front_loaded" in r["flags"]
    assert "back_loaded" not in r["flags"]
    assert r["verdict"] == "uneven"


def test_audit_workload_back_loaded():
    counts = {1: 1, 2: 1, 3: 1, 4: 1, 5: 2, 6: 2}
    items = [_asgn(due=_week(2026, w)) for w, c in counts.items() for _ in range(c)]
    r = wa.audit_workload(items, None)
    assert "back_loaded" in r["flags"]
    assert "front_loaded" not in r["flags"]
    assert r["verdict"] == "uneven"


def test_audit_workload_sparse():
    r = wa.audit_workload([_asgn(due=_week(2026, 1))], None)
    assert r["verdict"] == "sparse"

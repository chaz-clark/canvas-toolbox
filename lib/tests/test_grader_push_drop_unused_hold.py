"""Tests — a run that switched to manual posting and sent nothing switches back (#596, #604).

The review hold switches the assignment from automatic to manual posting before
the run's other checks. A run those checks stopped (every regrade row refused, a
review gate, a crash) left the switch behind, and the instructor had to put it
back by hand. Now the run puts it back, unless a grade or comment was sent.
"""
import sys
from pathlib import Path

import pytest

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import grader_post_policy as _GPP  # noqa: E402
import grader_push as _GP  # noqa: E402


def _run(monkeypatch, tmp_path, was_manual):
    """main() up to just past the review hold, with Canvas faked: the fake course
    has nothing to update, so the run stops right after it. `was_manual` is the
    policy the assignment has when this run starts."""
    monkeypatch.chdir(tmp_path)
    for k, v in (("CANVAS_API_TOKEN", "t"), ("CANVAS_BASE_URL", "https://canvas.test"),
                 ("CANVAS_COURSE_ID", "42")):
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(_GP, "guard_enforce", lambda *a, **k: None)

    def hold(base, cid, headers, aid, state_dir):  # mirrors ensure_review_hold
        spath = _GPP.state_path(Path(state_dir), cid, aid)
        if was_manual:
            if not _GPP.read_state(spath):
                _GPP.write_state(spath, cid, aid, True)
            return True, "already MANUAL"
        _GPP.write_state(spath, cid, aid, False)
        return True, f"{_GPP.SWITCHED} — held"
    dropped = []
    monkeypatch.setattr(_GPP, "ensure_review_hold", hold)
    monkeypatch.setattr(_GPP, "drop_unused_review_hold", lambda *a: dropped.append(a) or (True, "ok"))
    (tmp_path / "ch").mkdir()
    monkeypatch.setattr(sys, "argv", ["grader_push.py", "--challenge-dir", str(tmp_path / "ch"),
                                      "--assignment-id", "7", "--update"])
    try:
        _GP.main()
    except BaseException:  # noqa: BLE001 — past the hold the fake course has nothing
        pass
    return dropped


def test_a_run_that_switched_and_stopped_switches_back(monkeypatch, tmp_path, capsys):
    dropped = _run(monkeypatch, tmp_path, was_manual=False)
    assert len(dropped) == 1 and dropped[0][3] == "7"
    assert "back to posting grades automatically" in capsys.readouterr().out


def test_an_assignment_that_was_already_manual_is_left_alone(monkeypatch, tmp_path):
    assert _run(monkeypatch, tmp_path, was_manual=True) == []


def test_a_review_hold_from_an_earlier_run_is_left_alone(monkeypatch, tmp_path):
    """An earlier run's switch, still in place (MANUAL now): this run didn't make it."""
    _GPP.write_state(_GPP.state_path(tmp_path / ".canvas", "42", "7"), "42", "7", False)
    assert _run(monkeypatch, tmp_path, was_manual=True) == []


def test_a_leftover_record_doesnt_stop_this_runs_switch_from_being_dropped(monkeypatch, tmp_path):
    """The record outlived its hold (grades posted and the policy set back in
    Canvas). The assignment is AUTOMATIC again, so this run switched it: drop it."""
    _GPP.write_state(_GPP.state_path(tmp_path / ".canvas", "42", "7"), "42", "7", False)
    assert len(_run(monkeypatch, tmp_path, was_manual=False)) == 1


def _hold_state(monkeypatch, **extra):
    dropped = []
    monkeypatch.setattr(_GPP, "drop_unused_review_hold", lambda *a: dropped.append(a) or (True, "ok"))
    _GP._HOLD.update(switched=True, base="b", cid="42", headers={}, aid="7",
                     state_dir=".canvas", **extra)
    _GP._drop_unused_review_hold()
    return dropped


def test_once_anything_was_sent_the_review_hold_stays(monkeypatch):
    assert _hold_state(monkeypatch, sent=True) == []


def test_a_failed_switch_back_says_how_to_finish(monkeypatch, capsys):
    monkeypatch.setattr(_GPP, "drop_unused_review_hold", lambda *a: (False, "HTTP 500"))
    _GP._HOLD.update(switched=True, base="b", cid="42", headers={}, aid="7", state_dir=".canvas")
    _GP._drop_unused_review_hold()
    err = capsys.readouterr().err
    assert "still on manual posting" in err and "--restore --apply" in err


def _roster(monkeypatch, tmp_path, update, put_status=200):
    (tmp_path / "r.csv").write_text("user_id,comment\n900003,Nice work (fake)\n", encoding="utf-8")
    calls = []

    class R:
        status_code = put_status
        text = ""
        def json(self):
            return {"submission_comments": [{"id": 1}]}

    def put(*a, **k):
        calls.append(_GP._HOLD.get("sent"))
        return R()
    monkeypatch.setattr(_GP.requests, "put", put)
    args = type("A", (), dict(roster_csv=str(tmp_path / "r.csv"), force=False, update=update,
                              yes=True, assignment_id="7"))()
    _GP.push_roster_comments(args, "b", "42", {}, tmp_path, "ai")
    return calls


def test_roster_comments_mark_sent_before_the_write_goes_out(monkeypatch, tmp_path):
    assert _roster(monkeypatch, tmp_path, update=True) == [True]


def test_a_roster_dry_run_sends_nothing_so_the_review_hold_can_go(monkeypatch, tmp_path):
    assert _roster(monkeypatch, tmp_path, update=False) == []
    assert not _GP._HOLD.get("sent")


def test_a_comment_canvas_refused_was_not_sent(monkeypatch, tmp_path):
    _roster(monkeypatch, tmp_path, update=True, put_status=404)
    assert not _GP._HOLD.get("sent")


def test_a_comment_canvas_failed_on_may_have_landed(monkeypatch, tmp_path):
    """A 5xx after the write went out: it may have landed, so the hold stays."""
    _roster(monkeypatch, tmp_path, update=True, put_status=502)
    assert _GP._HOLD.get("sent") is True


@pytest.fixture(autouse=True)
def _clean_hold():
    _GP._HOLD.clear()
    yield
    _GP._HOLD.clear()

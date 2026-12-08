"""Unit tests — grader_post_policy (hold graded work hidden, then release).

The dangerous failures here are not "refused to run". They are: a hold that
reports success but leaves the assignment on AUTOMATIC (so the next push is
student-visible), a release that restores the policy after a FAILED post, and a
state file that remembers anything about students. So the failure paths carry
more weight than the happy path.
"""
import json
import sys
from pathlib import Path

import pytest

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import grader_post_policy as gpp  # noqa: E402

BASE, CID, AID, H = "https://canvas.test", "42", 7, {"Authorization": "Bearer x"}


class FakeResp:
    def __init__(self, status=200, body=None, links=None, text=""):
        self.status_code = status
        self._body = body if body is not None else {}
        self.links = links or {}
        self.text = text

    def json(self):
        return self._body


# --- Canvas helpers ---------------------------------------------------------

@pytest.mark.parametrize("field,expected", [(True, True), (False, False), (None, None)])
def test_get_post_manually_reads_field(monkeypatch, field, expected):
    monkeypatch.setattr(gpp.requests, "get",
                        lambda *a, **k: FakeResp(200, {"post_manually": field}))
    assert gpp.get_post_manually(BASE, CID, H, AID) is expected


def test_get_post_manually_unknown_is_never_automatic(monkeypatch):
    monkeypatch.setattr(gpp.requests, "get", lambda *a, **k: FakeResp(500))
    assert gpp.get_post_manually(BASE, CID, H, AID) is None

    def boom(*a, **k):
        raise OSError("down")
    monkeypatch.setattr(gpp.requests, "get", boom)
    assert gpp.get_post_manually(BASE, CID, H, AID) is None


def test_set_post_manually_sends_mutation(monkeypatch):
    sent = {}

    def fake_post(url, headers, json, timeout):
        sent.update(url=url, json=json)
        return FakeResp(200, {"data": {"setAssignmentPostPolicy": {"errors": None}}})
    monkeypatch.setattr(gpp.requests, "post", fake_post)
    assert gpp.set_post_manually(BASE, H, AID, True) == (True, "")
    assert sent["url"].endswith("/api/graphql")
    assert "setAssignmentPostPolicy" in sent["json"]["query"]
    assert sent["json"]["variables"] == {"a": "7", "m": True}


@pytest.mark.parametrize("resp", [
    FakeResp(200, {"data": {"setAssignmentPostPolicy": {"errors": [{"message": "nope"}]}}}),
    FakeResp(200, {"errors": [{"message": "not authorized"}]}),
    FakeResp(403, {}, text="forbidden"),
])
def test_set_post_manually_reports_errors(monkeypatch, resp):
    monkeypatch.setattr(gpp.requests, "post", lambda *a, **k: resp)
    ok, detail = gpp.set_post_manually(BASE, H, AID, True)
    assert ok is False and detail


def test_count_hidden_graded_follows_pages_and_counts_only_unposted(monkeypatch):
    pages = [
        FakeResp(200, [{"workflow_state": "graded", "posted_at": None},
                       {"workflow_state": "graded", "posted_at": "2026-10-19T00:00:00Z"},
                       {"workflow_state": "submitted", "posted_at": None}],
                 links={"next": {"url": "https://canvas.test/page2"}}),
        FakeResp(200, [{"workflow_state": "graded", "posted_at": None}]),
    ]
    monkeypatch.setattr(gpp.requests, "get", lambda *a, **k: pages.pop(0))
    assert gpp.count_hidden_graded(BASE, CID, H, AID) == 2


def test_count_hidden_graded_none_on_error(monkeypatch):
    monkeypatch.setattr(gpp.requests, "get", lambda *a, **k: FakeResp(500))
    assert gpp.count_hidden_graded(BASE, CID, H, AID) is None


# --- state ------------------------------------------------------------------

def test_state_holds_ids_and_a_boolean_only(tmp_path):
    p = gpp.state_path(tmp_path, CID, AID)
    gpp.write_state(p, CID, AID, False)
    data = json.loads(p.read_text())
    assert set(data) == {"course_id", "assignment_id", "previous_post_manually", "held_at"}
    assert data["previous_post_manually"] is False


# --- flows (Canvas calls faked at the module seam) --------------------------

class Canvas:
    """Records writes; models the policy so read-back is meaningful."""
    def __init__(self, manual, hidden=3, post_ok=True, sets_stick=True, hidden_after=0):
        self.manual, self.hidden, self.post_ok = manual, hidden, post_ok
        self.sets_stick, self.hidden_after = sets_stick, hidden_after
        self.sets, self.posts = [], 0

    def install(self, monkeypatch):
        monkeypatch.setattr(gpp, "get_post_manually", lambda *a: self.manual)
        monkeypatch.setattr(gpp, "set_post_manually", self._set)
        monkeypatch.setattr(gpp, "post_graded", self._post)
        monkeypatch.setattr(gpp, "count_hidden_graded", lambda *a: self.hidden)
        monkeypatch.setattr(gpp.time, "sleep", lambda s: None)
        monkeypatch.setattr(gpp, "_POLL_TRIES", 2)

    def _set(self, base, headers, aid, manual):
        self.sets.append(manual)
        if self.sets_stick:
            self.manual = manual
        return True, ""

    def _post(self, base, headers, aid):
        self.posts += 1
        if self.post_ok:
            self.hidden = self.hidden_after
            return True, ""
        return False, "HTTP 500"


def run(fn, cv, tmp_path, apply):
    return fn(BASE, CID, H, AID, gpp.state_path(tmp_path, CID, AID), apply)


def test_hold_dry_run_changes_nothing(monkeypatch, tmp_path):
    cv = Canvas(manual=False); cv.install(monkeypatch)
    assert run(gpp.do_hold, cv, tmp_path, False) == 0
    assert cv.sets == [] and not gpp.state_path(tmp_path, CID, AID).exists()


def test_hold_apply_sets_manual_and_records_previous(monkeypatch, tmp_path):
    cv = Canvas(manual=False); cv.install(monkeypatch)
    assert run(gpp.do_hold, cv, tmp_path, True) == 0
    assert cv.sets == [True] and cv.manual is True
    assert gpp.read_state(gpp.state_path(tmp_path, CID, AID))["previous_post_manually"] is False


def test_hold_readback_mismatch_fails_and_records_nothing(monkeypatch, tmp_path):
    cv = Canvas(manual=False, sets_stick=False); cv.install(monkeypatch)
    assert run(gpp.do_hold, cv, tmp_path, True) == 1
    assert not gpp.state_path(tmp_path, CID, AID).exists()


def test_hold_when_already_manual_does_not_write_and_remembers_manual(monkeypatch, tmp_path):
    cv = Canvas(manual=True); cv.install(monkeypatch)
    assert run(gpp.do_hold, cv, tmp_path, True) == 0
    assert cv.sets == []
    assert gpp.read_state(gpp.state_path(tmp_path, CID, AID))["previous_post_manually"] is True


def test_hold_unknown_policy_refuses_to_guess(monkeypatch, tmp_path):
    cv = Canvas(manual=None); cv.install(monkeypatch)
    assert run(gpp.do_hold, cv, tmp_path, True) == 1 and cv.sets == []


def test_release_without_hold_is_refused(monkeypatch, tmp_path):
    cv = Canvas(manual=True); cv.install(monkeypatch)
    assert run(gpp.do_release, cv, tmp_path, True) == 2
    assert cv.posts == 0 and cv.sets == []


def test_release_dry_run_posts_nothing(monkeypatch, tmp_path):
    cv = Canvas(manual=True); cv.install(monkeypatch)
    gpp.write_state(gpp.state_path(tmp_path, CID, AID), CID, AID, False)
    assert run(gpp.do_release, cv, tmp_path, False) == 0
    assert cv.posts == 0 and cv.sets == []


def test_release_put_back_posts_then_puts_automatic_back_and_clears_state(monkeypatch, tmp_path):
    cv = Canvas(manual=True); cv.install(monkeypatch)
    p = gpp.state_path(tmp_path, CID, AID)
    gpp.write_state(p, CID, AID, False)
    assert gpp.do_release(BASE, CID, H, AID, p, True, "put-back") == 0
    assert cv.posts == 1 and cv.sets == [False] and cv.manual is False
    assert not p.exists()


def test_release_by_default_stays_manual_and_keeps_the_hold_recorded(monkeypatch, tmp_path, capsys):
    """#656: a resubmission graded later is held for review too."""
    cv = Canvas(manual=True); cv.install(monkeypatch)
    p = gpp.state_path(tmp_path, CID, AID)
    gpp.write_state(p, CID, AID, False)
    assert run(gpp.do_release, cv, tmp_path, True) == 0
    assert cv.posts == 1 and cv.sets == [] and cv.manual is True
    assert gpp.read_state(p)["previous_post_manually"] is False  # put back stays possible
    assert "Policy left MANUAL" in capsys.readouterr().out


def test_after_staying_manual_a_later_update_is_held_without_a_new_switch(monkeypatch, tmp_path):
    cv = Canvas(manual=True); cv.install(monkeypatch)
    p = gpp.state_path(tmp_path, CID, AID)
    gpp.write_state(p, CID, AID, False)
    assert run(gpp.do_release, cv, tmp_path, True) == 0
    ok, msg = gpp.ensure_review_hold(BASE, CID, H, AID, tmp_path)  # the next grade update
    assert ok and gpp.SWITCHED not in msg and cv.sets == []
    # No switch this run, so grader_push never drops a hold it didn't make (#604).


def test_after_staying_manual_the_policy_can_still_be_put_back(monkeypatch, tmp_path):
    cv = Canvas(manual=True); cv.install(monkeypatch)
    p = gpp.state_path(tmp_path, CID, AID)
    gpp.write_state(p, CID, AID, False)
    run(gpp.do_release, cv, tmp_path, True)
    assert run(gpp.do_restore, cv, tmp_path, True) == 0
    assert cv.manual is False and not p.exists()


def test_release_that_cant_read_the_policy_back_says_so(monkeypatch, tmp_path, capsys):
    cv = Canvas(manual=True); cv.install(monkeypatch)
    p = gpp.state_path(tmp_path, CID, AID)
    gpp.write_state(p, CID, AID, False)
    monkeypatch.setattr(gpp, "get_post_manually", lambda *a: None)
    assert run(gpp.do_release, cv, tmp_path, True) == 0
    assert "Couldn't read the posting policy back" in capsys.readouterr().out


def test_release_preview_says_what_happens_after(monkeypatch, tmp_path, capsys):
    cv = Canvas(manual=True); cv.install(monkeypatch)
    p = gpp.state_path(tmp_path, CID, AID)
    gpp.write_state(p, CID, AID, False)
    gpp.do_release(BASE, CID, H, AID, p, False)
    assert "leave the assignment on MANUAL posting" in capsys.readouterr().out
    gpp.do_release(BASE, CID, H, AID, p, False, "put-back")
    assert "put the policy back to AUTOMATIC" in capsys.readouterr().out


def test_release_says_so_if_the_policy_was_changed_outside_the_run(monkeypatch, tmp_path, capsys):
    cv = Canvas(manual=True); cv.install(monkeypatch)
    p = gpp.state_path(tmp_path, CID, AID)
    gpp.write_state(p, CID, AID, False)
    cv.manual = False  # someone switched it to automatic in Canvas after the hold
    assert run(gpp.do_release, cv, tmp_path, True) == 0
    assert cv.sets == [] and "switched to AUTOMATIC posting outside this run" in capsys.readouterr().out


@pytest.mark.parametrize("flag,env,want", [
    (None, None, "stay-manual"),
    (None, "put-back", "put-back"),
    ("stay-manual", "put-back", "stay-manual"),
    ("put-back", None, "put-back"),
    (None, "Put-Back ", "put-back"),
    (None, "sometimes", "stay-manual"),
])
def test_the_flag_wins_then_the_course_setting_then_stay_manual(monkeypatch, capsys, flag, env, want):
    if env is None:
        monkeypatch.delenv("CANVAS_AFTER_POSTING", raising=False)
    else:
        monkeypatch.setenv("CANVAS_AFTER_POSTING", env)
    assert gpp.resolve_after_posting(flag) == want
    assert ("isn't stay-manual or put-back" in capsys.readouterr().out) == (env == "sometimes")


def test_main_passes_the_choice_to_posting(monkeypatch):
    seen = {}
    monkeypatch.setattr(gpp, "CANVAS_API_TOKEN", "t")
    monkeypatch.setattr(gpp, "CANVAS_BASE_URL", BASE)
    monkeypatch.setattr(gpp.guard, "enforce", lambda **k: None)
    monkeypatch.setattr(gpp, "do_release", lambda *a: seen.setdefault("after", a[-1]) and 0)
    monkeypatch.delenv("CANVAS_AFTER_POSTING", raising=False)
    gpp.main(["--assignment-id", "7", "--course-id", CID, "--release", "--after-posting", "put-back"])
    assert seen["after"] == "put-back"


def test_release_failed_post_does_not_restore_and_keeps_state(monkeypatch, tmp_path):
    cv = Canvas(manual=True, post_ok=False); cv.install(monkeypatch)
    p = gpp.state_path(tmp_path, CID, AID)
    gpp.write_state(p, CID, AID, False)
    assert run(gpp.do_release, cv, tmp_path, True) == 1
    assert cv.sets == [] and cv.manual is True and p.exists()


def test_release_still_hidden_after_wait_does_not_restore(monkeypatch, tmp_path):
    cv = Canvas(manual=True, hidden_after=2); cv.install(monkeypatch)
    p = gpp.state_path(tmp_path, CID, AID)
    gpp.write_state(p, CID, AID, False)
    assert run(gpp.do_release, cv, tmp_path, True) == 1
    assert cv.sets == [] and p.exists()


def test_release_leaves_manual_if_it_was_manual_before(monkeypatch, tmp_path):
    cv = Canvas(manual=True); cv.install(monkeypatch)
    p = gpp.state_path(tmp_path, CID, AID)
    gpp.write_state(p, CID, AID, True)
    assert gpp.do_release(BASE, CID, H, AID, p, True, "put-back") == 0
    assert cv.posts == 1 and cv.sets == [] and cv.manual is True and not p.exists()


def test_restore_without_hold_is_refused(monkeypatch, tmp_path):
    cv = Canvas(manual=True); cv.install(monkeypatch)
    assert run(gpp.do_restore, cv, tmp_path, True) == 2 and cv.sets == []


def test_restore_puts_policy_back_without_posting(monkeypatch, tmp_path):
    cv = Canvas(manual=True); cv.install(monkeypatch)
    p = gpp.state_path(tmp_path, CID, AID)
    gpp.write_state(p, CID, AID, False)
    assert run(gpp.do_restore, cv, tmp_path, True) == 0
    assert cv.posts == 0 and cv.sets == [False] and not p.exists()


# --- CLI / guard ------------------------------------------------------------

def _cli(monkeypatch, tmp_path, argv, enforce_calls):
    monkeypatch.setattr(gpp, "CANVAS_API_TOKEN", "t")
    monkeypatch.setattr(gpp, "CANVAS_BASE_URL", BASE)
    monkeypatch.setenv("CANVAS_COURSE_ID", CID)
    monkeypatch.setattr(gpp.guard, "enforce", lambda **k: enforce_calls.append(k))
    cv = Canvas(manual=False); cv.install(monkeypatch)
    rc = gpp.main(["--assignment-id", str(AID), "--state-dir", str(tmp_path), *argv])
    return rc, cv


def test_guard_runs_in_write_mode_only_when_applying_a_write(monkeypatch, tmp_path):
    calls = []
    _cli(monkeypatch, tmp_path, ["--hold", "--apply"], calls)
    assert calls[-1]["mode"] == "write"
    _cli(monkeypatch, tmp_path, ["--hold"], calls)          # dry run
    assert calls[-1]["mode"] == "read"
    _cli(monkeypatch, tmp_path, ["--status", "--apply"], calls)  # status never writes
    assert calls[-1]["mode"] == "read"


def test_allow_enrolled_is_passed_to_the_guard(monkeypatch, tmp_path):
    calls = []
    _cli(monkeypatch, tmp_path, ["--hold", "--apply", "--allow-enrolled"], calls)
    assert calls[-1]["allow_override"] is True


def test_modes_are_mutually_exclusive(monkeypatch, tmp_path):
    with pytest.raises(SystemExit):
        _cli(monkeypatch, tmp_path, ["--hold", "--release"], [])


def test_missing_credentials_refuse_before_any_call(monkeypatch, tmp_path):
    monkeypatch.setattr(gpp, "CANVAS_API_TOKEN", "")
    assert gpp.main(["--assignment-id", "7", "--course-id", "42"]) == 2


def test_status_is_read_only_and_warns_on_automatic(monkeypatch, tmp_path, capsys):
    calls = []
    rc, cv = _cli(monkeypatch, tmp_path, ["--status"], calls)
    out = capsys.readouterr().out
    assert rc == 0 and cv.sets == [] and cv.posts == 0
    assert "AUTOMATIC" in out and "student-visible" in out


# --- ensure_review_hold: the draft-by-default hook grader_push calls ---------

def test_ensure_hold_switches_automatic_to_manual_and_records(monkeypatch, tmp_path):
    cv = Canvas(manual=False); cv.install(monkeypatch)
    ok, msg = gpp.ensure_review_hold(BASE, CID, H, AID, tmp_path)
    assert ok and cv.sets == [True] and cv.manual is True
    assert gpp.read_state(gpp.state_path(tmp_path, CID, AID))["previous_post_manually"] is False


def test_ensure_hold_already_manual_writes_nothing_but_remembers(monkeypatch, tmp_path):
    cv = Canvas(manual=True); cv.install(monkeypatch)
    ok, _ = gpp.ensure_review_hold(BASE, CID, H, AID, tmp_path)
    assert ok and cv.sets == []
    assert gpp.read_state(gpp.state_path(tmp_path, CID, AID))["previous_post_manually"] is True


def test_ensure_hold_keeps_an_existing_record_when_rerun(monkeypatch, tmp_path):
    cv = Canvas(manual=False); cv.install(monkeypatch)
    gpp.ensure_review_hold(BASE, CID, H, AID, tmp_path)            # first push: was AUTOMATIC
    ok, _ = gpp.ensure_review_hold(BASE, CID, H, AID, tmp_path)    # second push: now MANUAL
    assert ok and cv.sets == [True]
    assert gpp.read_state(gpp.state_path(tmp_path, CID, AID))["previous_post_manually"] is False


def test_ensure_hold_fails_closed_when_policy_unreadable(monkeypatch, tmp_path):
    cv = Canvas(manual=None); cv.install(monkeypatch)
    ok, _ = gpp.ensure_review_hold(BASE, CID, H, AID, tmp_path)
    assert ok is False and cv.sets == []


def test_ensure_hold_says_switched_only_when_it_switched(monkeypatch, tmp_path):
    cv = Canvas(manual=False); cv.install(monkeypatch)
    _, first = gpp.ensure_review_hold(BASE, CID, H, AID, tmp_path)
    _, second = gpp.ensure_review_hold(BASE, CID, H, AID, tmp_path)
    assert first.startswith(gpp.SWITCHED) and not second.startswith(gpp.SWITCHED)


def test_ensure_hold_fails_when_readback_mismatches(monkeypatch, tmp_path):
    cv = Canvas(manual=False, sets_stick=False); cv.install(monkeypatch)
    ok, _ = gpp.ensure_review_hold(BASE, CID, H, AID, tmp_path)
    assert ok is False and not gpp.state_path(tmp_path, CID, AID).exists()


# --- drop_unused_review_hold: a run that switched and then sent nothing (#596, #604)

def test_drop_puts_back_automatic_and_forgets_the_review_hold(monkeypatch, tmp_path):
    cv = Canvas(manual=False); cv.install(monkeypatch)
    gpp.ensure_review_hold(BASE, CID, H, AID, tmp_path)
    ok, _ = gpp.drop_unused_review_hold(BASE, CID, H, AID, tmp_path)
    assert ok and cv.sets == [True, False] and cv.manual is False
    assert not gpp.state_path(tmp_path, CID, AID).exists()


def test_drop_never_switches_an_assignment_that_was_manual(monkeypatch, tmp_path):
    cv = Canvas(manual=True); cv.install(monkeypatch)
    gpp.ensure_review_hold(BASE, CID, H, AID, tmp_path)
    ok, _ = gpp.drop_unused_review_hold(BASE, CID, H, AID, tmp_path)
    assert ok is False and cv.sets == [] and cv.manual is True


def test_drop_with_no_record_does_nothing(monkeypatch, tmp_path):
    cv = Canvas(manual=True); cv.install(monkeypatch)
    ok, _ = gpp.drop_unused_review_hold(BASE, CID, H, AID, tmp_path)
    assert ok is False and cv.sets == []


def test_a_failed_drop_keeps_the_record_for_restore(monkeypatch, tmp_path):
    cv = Canvas(manual=False); cv.install(monkeypatch)
    gpp.ensure_review_hold(BASE, CID, H, AID, tmp_path)
    cv.sets_stick = False
    ok, _ = gpp.drop_unused_review_hold(BASE, CID, H, AID, tmp_path)
    assert ok is False and gpp.state_path(tmp_path, CID, AID).exists()


@pytest.mark.parametrize("extra,setting,says", [
    ("", None, "stays on manual posting, so grades sent later are held too.\n"),
    ("", "put-back", "goes back to what it was before the hold"),
    (" --after-posting stay-manual", "put-back", "stays on manual posting"),
    (" --after-posting put-back", None, "goes back to what it was before the hold"),
    (" --after-posting=put-back", None, "goes back to what it was before the hold"),
])
def test_the_posting_prompt_says_what_happens_to_the_policy(monkeypatch, extra, setting, says):
    import grade_guardian as gg
    monkeypatch.setattr(gg, "_course_setting", lambda name: setting)
    reason = gg.ask_reason("Bash", {"command": "uv run python lib/tools/grader_post_policy.py "
                                               f"--assignment-id 7 --release --apply{extra}"})
    assert reason.startswith("Post grades for") and says in reason
    assert reason.endswith("Allow posts them; Deny keeps them held.")


# --- BYU-57: programming errors in write/guard paths are not swallowed ------

def test_get_post_manually_network_error_is_unknown_not_automatic(monkeypatch):
    import requests

    def boom(*a, **k):
        raise requests.ConnectionError("down")
    monkeypatch.setattr(gpp.requests, "get", boom)
    assert gpp.get_post_manually(BASE, CID, H, AID) is None


def test_get_post_manually_does_not_swallow_programming_errors(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("bug, not a network failure")
    monkeypatch.setattr(gpp, "_req", boom)
    with pytest.raises(RuntimeError):
        gpp.get_post_manually(BASE, CID, H, AID)

"""Tests — sending comments by user id keeps the posting setting when it can (#936).

A comment on a submission that's already posted shows at once whatever the setting, so the
switch to manual posting hid nothing there and kept every later grade from students.
"""
import sys
from pathlib import Path

import pytest

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import grader_post_policy as gpp  # noqa: E402
import grader_push as gp  # noqa: E402

POSTED = "2026-12-01T00:00:00Z"


@pytest.fixture
def run(monkeypatch, tmp_path, capsys):
    """main() for a two-student comment file; `posted` gives each one's posted_at."""
    monkeypatch.chdir(tmp_path)
    for k, v in (("CANVAS_API_TOKEN", "t"), ("CANVAS_BASE_URL", "https://canvas.test"),
                 ("CANVAS_COURSE_ID", "42")):
        monkeypatch.setenv(k, v)
    (tmp_path / "ch").mkdir()
    (tmp_path / "r.csv").write_text("user_id,comment\n900001,Note (fake)\n900002,Note (fake)\n")
    monkeypatch.setattr(gp, "guard_enforce", lambda *a, **k: None)
    order: list = []

    def go(posted, *flags, hold_ok=True):
        def subs(*a, **k):
            if posted is None:
                raise gp.requests.ConnectionError("down")
            return [{"user_id": 900001 + n, "posted_at": p} for n, p in enumerate(posted)]

        def hold(*a):
            order.append("hold")
            return (True, f"{gpp.SWITCHED} — held") if hold_ok else (False, "could not read it")
        monkeypatch.setattr(gp, "fetch_submissions", subs)
        monkeypatch.setattr(gpp, "ensure_review_hold", hold)
        monkeypatch.setattr(gp, "send_once",
                            lambda *a, **k: order.append("comment") or ("confirmed", 1, True))
        monkeypatch.setattr(sys, "argv", [
            "grader_push.py", "--challenge-dir", str(tmp_path / "ch"), "--assignment-id", "7",
            "--roster-csv", str(tmp_path / "r.csv"), "--disclosure", "ai", "--yes", *flags])
        code = gp.main()
        return code, order, capsys.readouterr().out
    return go


def test_all_already_posted_leaves_the_posting_setting_alone_and_says_so(run):
    code, order, out = run([POSTED, POSTED], "--update")
    assert code == 0 and order == ["comment", "comment"]
    assert "posting setting stays as it is" in out and "MANUAL" not in out


@pytest.mark.parametrize("posted", [[POSTED, None], [None, None], [POSTED], None])
def test_one_not_posted_or_not_known_still_holds_before_sending(run, posted):
    code, order, out = run(posted, "--update")
    assert order == ["hold", "comment", "comment"]
    assert "Later grades on this assignment stay hidden too" in out and "--restore --apply" in out
    assert "posting setting stays as it is" not in out


def test_nothing_is_sent_when_it_cant_hold(run):
    code, order, _ = run([POSTED, None], "--update", hold_ok=False)
    assert code == 1 and order == ["hold"]


def test_the_preview_says_it_too_and_changes_nothing(run):
    code, order, out = run([POSTED, POSTED])
    assert code == 0 and order == [] and "posting setting stays as it is" in out


def test_publish_now_never_holds(run, monkeypatch):
    monkeypatch.setattr(gp, "assignment_posts_manually", lambda *a: False)
    _, order, _ = run([None, None], "--update", "--publish-now")
    assert order == ["comment", "comment"]

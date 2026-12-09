"""Tests — a run names each student whose submission is already posted (#603, L51).

Posting is per submission. A review hold, or any manual posting policy, hides only
submissions not yet posted; a new grade or comment on one already posted shows to the
student at once. grader_push, grader_correct and grader_push_comments still send to
those students (the review was done before sending), but name them, by key or user id,
before and after the write, so nobody approves a run thinking they'll get a second
look. The hold status counts them too.
"""
import sys
from pathlib import Path

import pytest

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import grader_correct as gc  # noqa: E402
import grader_post_policy as gpp  # noqa: E402
import grader_push as gp  # noqa: E402
import grader_push_comments as gpc  # noqa: E402

POSTED = "2026-11-01T10:00:00Z"


class _R:
    def __init__(self, status, body, links=None):
        self.status_code, self._b, self.text, self.links = status, body, "x", links or {}

    def json(self):
        return self._b

    def raise_for_status(self):
        if self.status_code >= 400:
            raise gp.requests.HTTPError(str(self.status_code))


# --- the shared pieces -------------------------------------------------------------

def test_the_submissions_read_keeps_posted_at(monkeypatch):
    pages = [[{"user_id": 1, "id": 10, "posted_at": POSTED}], []]
    monkeypatch.setattr(gp.requests, "get", lambda *a, **k: _R(200, pages.pop(0)))
    assert gp.fetch_submissions("b", "c", {}, 7)[0]["posted_at"] == POSTED


def test_posted_ids_names_only_posted_submissions():
    pairs = [("A-1", {"posted_at": POSTED}), ("A-2", {"posted_at": None}), ("A-3", None)]
    assert gp.posted_ids(pairs) == ["A-1"]


def test_the_note_before_sending_says_they_see_it_at_once(capsys):
    gp.note_already_posted(["A-1", "A-4"], sent=False)
    out = capsys.readouterr().out
    assert "2" in out and "A-1, A-4" in out and "at once" in out


def test_the_note_after_sending_says_they_can_see_it_now(capsys):
    gp.note_already_posted(["A-1"], sent=True)
    assert "can see" in capsys.readouterr().out


def test_no_posted_submissions_no_note(capsys):
    gp.note_already_posted([], sent=False)
    assert capsys.readouterr().out == ""


# --- the hold status ---------------------------------------------------------------

def test_count_posted_counts_every_posted_submission_across_pages(monkeypatch):
    """A resubmission over a posted placeholder reads as 'submitted', not 'graded',
    and is still posted: it counts."""
    p1 = _R(200, [{"workflow_state": "graded", "posted_at": POSTED},
                  {"workflow_state": "submitted", "posted_at": POSTED}],
            links={"next": {"url": "next-page"}})
    p2 = _R(200, [{"workflow_state": "graded", "posted_at": None}])
    pages = [p1, p2]
    monkeypatch.setattr(gpp.requests, "get", lambda *a, **k: pages.pop(0))
    assert gpp.count_posted("b", "c", {}, 7) == 2


def test_count_posted_is_none_when_canvas_cant_be_read(monkeypatch):
    monkeypatch.setattr(gpp.requests, "get", lambda *a, **k: _R(500, None))
    assert gpp.count_posted("b", "c", {}, 7) is None


def test_status_names_the_already_posted_count(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(gpp, "get_post_manually", lambda *a: True)
    monkeypatch.setattr(gpp, "count_hidden_graded", lambda *a: 1)
    monkeypatch.setattr(gpp, "posted_user_ids", lambda *a: [900001, 900002, 900003])
    gpp.do_status("b", "c", {}, 7, tmp_path / "s.json")
    out = capsys.readouterr().out
    assert "Already posted, so a new grade or comment shows at once: 3" in out
    assert "user_id: 900001, 900002, 900003" in out          # #682: who, not only how many


def test_the_review_hold_message_names_the_exception(monkeypatch, tmp_path):
    monkeypatch.setattr(gpp, "get_post_manually", lambda *a: True)
    _, msg = gpp.ensure_review_hold("b", "c", {}, 7, tmp_path)
    assert "except" in msg and "already posted" in msg


# --- grader_correct ----------------------------------------------------------------

@pytest.fixture
def correct(monkeypatch, tmp_path):
    csv = tmp_path / "fix.csv"
    csv.write_text("user_id,new_grade,comment\n1,3,Fixed (fake)\n2,3,Fixed (fake)\n")
    state = {"manual": True, "puts": []}
    for k, v in (("CANVAS_API_TOKEN", "t"), ("CANVAS_BASE_URL", "https://canvas.test"),
                 ("CANVAS_COURSE_ID", "42")):
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(gc.requests, "get",
                        lambda *a, **k: _R(200, {"name": "Lab (fake)", "grading_type": "points",
                                                 "points_possible": 4}))
    monkeypatch.setattr(gc, "fetch_roster_index", lambda *a: ({"1": 1, "2": 2}, None))
    monkeypatch.setattr(gc, "fetch_active_filter", lambda *a: ({1, 2}, {}, None))
    monkeypatch.setattr(gc, "fetch_submissions", lambda *a, **k: [
        {"user_id": 1, "grade": None, "score": None, "posted_at": POSTED},
        {"user_id": 2, "grade": None, "score": None, "posted_at": None}])
    monkeypatch.setattr(gc, "assignment_posts_manually", lambda *a: state["manual"])
    monkeypatch.setattr(gc, "guard_enforce", lambda *a, **k: None)
    monkeypatch.setattr(gc, "standing_push_decision", lambda *a: "go")

    def put(url, data=None, **k):
        state["puts"].append(url)
        return _R(200, {"submission_comments": []})
    monkeypatch.setattr(gc.requests, "put", put)

    def run(*extra):
        monkeypatch.setattr(sys, "argv", ["grader_correct.py", "--csv", str(csv),
                                          "--assignment-id", "7", "--log",
                                          str(tmp_path / "log.md"), *extra])
        return gc.main()
    state["run"] = run
    return state


def test_correct_preview_names_the_already_posted_student(correct, capsys):
    correct["run"]()
    out = capsys.readouterr().out
    assert "already posted" in out and "user_id=1" in out and "user_id=2" not in out.split("already posted")[1]


def test_correct_names_them_again_after_sending(correct, capsys):
    correct["run"]("--update", "--yes")
    out = capsys.readouterr().out
    assert len(correct["puts"]) == 2                  # still sends to both
    assert "can see" in out and "user_id=1" in out


def test_correct_on_automatic_posting_says_nothing_extra(correct, capsys):
    correct["manual"] = False
    correct["run"]()
    assert "already posted" not in capsys.readouterr().out


# --- grader_push_comments ----------------------------------------------------------

@pytest.fixture
def comments(monkeypatch, tmp_path):
    task = tmp_path / "grading" / "fake_task"
    (task / "feedback" / "_pass1").mkdir(parents=True)
    for uid in (501, 502):
        (task / "feedback" / "_pass1" / f"uid-{uid}.md").write_text(
            "# fake\n\n## Suggested Canvas Comment\n\n> Nice work on the fake task.\n")
    state = {"manual": True, "puts": []}
    for k, v in (("CANVAS_API_TOKEN", "t"), ("CANVAS_BASE_URL", "https://canvas.invalid"),
                 ("CANVAS_COURSE_ID", "1")):
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("CANVAS_DISCLOSURE_DEFAULT", raising=False)
    monkeypatch.setattr(gpc, "resolve_challenge_dir", lambda p, **k: Path(p))
    monkeypatch.setattr(gpc, "fetch_active_filter", lambda *a: ({501, 502}, {}, None))
    monkeypatch.setattr(gpc, "fetch_thread", lambda *a: {
        501: {"user_id": 501, "posted_at": POSTED, "submission_comments": []},
        502: {"user_id": 502, "posted_at": None, "submission_comments": []}})
    monkeypatch.setattr(gpc, "fetch_assignment_lock_state", lambda *a: {"locked_now": False})
    monkeypatch.setattr(gpc, "assignment_posts_manually", lambda *a: state["manual"])
    monkeypatch.setattr(gpc.guard, "enforce", lambda *a, **k: None)

    def put(url, data=None, **kw):
        state["puts"].append(url)
        return _R(200, {"submission_comments": [{"id": 9}]})
    monkeypatch.setattr(gpc.requests, "put", put)

    def run(*extra):
        monkeypatch.setattr(sys, "argv", ["grader_push_comments.py", "--task-dir", str(task),
                                          "--assignment-id", "77", "--no-collision-check",
                                          *extra])
        return gpc.main()
    state["run"] = run
    return state


def test_comments_preview_names_the_already_posted_student(comments, capsys):
    comments["run"]()
    out = capsys.readouterr().out
    assert "already posted" in out and "user_id=501" in out.split("already posted")[1]
    assert "user_id=502" not in out.split("already posted")[1]


def test_comments_names_them_again_after_sending(comments, capsys):
    comments["run"]("--update", "--yes")
    out = capsys.readouterr().out
    assert len(comments["puts"]) == 2 and "can see" in out


def test_comments_on_automatic_posting_say_nothing_extra(comments, capsys):
    comments["manual"] = False
    comments["run"]()
    assert "already posted" not in capsys.readouterr().out


# --- grader_push, comments by user id (roster) -------------------------------------

def _roster(monkeypatch, tmp_path, capsys, read_fails=False, **flags):
    (tmp_path / "r.csv").write_text("user_id,comment\n501,Note (fake)\n502,Note (fake)\n")

    def subs(*a, **k):
        if read_fails:
            raise gp.requests.ConnectionError("down")
        return [{"user_id": 501, "posted_at": POSTED}, {"user_id": 502, "posted_at": None}]
    monkeypatch.setattr(gp, "fetch_submissions", subs)
    puts = []
    monkeypatch.setattr(gp.requests, "put",
                        lambda url, **k: puts.append(url) or _R(200, {"submission_comments": []}))
    fields = dict(roster_csv=str(tmp_path / "r.csv"), force=False, update=True,
                  yes=True, assignment_id="7", publish_now=False, post=False)
    fields.update(flags)
    args = type("A", (), fields)()
    gp.push_roster_comments(args, "b", "42", {}, tmp_path, "ai")
    return puts, capsys.readouterr().out


def test_roster_names_the_already_posted_student_before_and_after(monkeypatch, tmp_path, capsys):
    puts, out = _roster(monkeypatch, tmp_path, capsys)
    assert len(puts) == 2
    before, after = out.split("already posted", 1)[1], out.split("can see", 1)[1]
    assert "user_id=501" in before and "user_id=502" not in before.split("\n")[0]
    assert "user_id=501" in after and "user_id=502" not in after


def test_roster_with_post_says_nothing_extra(monkeypatch, tmp_path, capsys):
    """--post posts everything at the end: every student sees it, so naming some is noise."""
    puts, out = _roster(monkeypatch, tmp_path, capsys, post=True)
    assert len(puts) == 2 and "already posted" not in out


@pytest.mark.parametrize("manual, named", [(False, False), (True, True), (None, True)])
def test_roster_publish_now_follows_the_actual_policy(monkeypatch, tmp_path, capsys, manual, named):
    """--publish-now only skips making a review hold: on an assignment already on manual
    posting (or one Canvas didn't answer for), grades are still held, so name them."""
    monkeypatch.setattr(gp, "assignment_posts_manually", lambda *a: manual)
    _, out = _roster(monkeypatch, tmp_path, capsys, publish_now=True)
    assert ("already posted" in out) is named


def test_roster_says_it_couldnt_tell_after_sending_too(monkeypatch, tmp_path, capsys):
    _, out = _roster(monkeypatch, tmp_path, capsys, read_fails=True)
    assert out.count("Couldn't read the submissions") == 2


def test_grades_held_by_default_and_not_with_post():
    A = lambda **k: type("A", (), dict(dict(publish_now=False, post=False), **k))()  # noqa: E731
    assert gp.grades_held(A(), "b", "c", {}, 7) is True
    assert gp.grades_held(A(post=True), "b", "c", {}, 7) is False


def test_roster_says_so_when_it_cant_read_the_submissions(monkeypatch, tmp_path, capsys):
    puts, out = _roster(monkeypatch, tmp_path, capsys, read_fails=True)
    assert "Couldn't read the submissions" in out and len(puts) == 2


def test_posted_user_ids_lists_who_across_pages(monkeypatch):
    p1 = _R(200, [{"user_id": 900002, "workflow_state": "graded", "posted_at": POSTED},
                  {"user_id": 900009, "workflow_state": "graded", "posted_at": None}],
            links={"next": {"url": "next-page"}})
    p2 = _R(200, [{"user_id": 900001, "workflow_state": "submitted", "posted_at": POSTED}])
    pages = [p1, p2]
    monkeypatch.setattr(gpp.requests, "get", lambda *a, **k: pages.pop(0))
    assert gpp.posted_user_ids("b", "c", {}, 7) == [900001, 900002]


def test_status_says_unknown_when_canvas_cant_be_read(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(gpp, "get_post_manually", lambda *a: True)
    monkeypatch.setattr(gpp, "count_hidden_graded", lambda *a: 1)
    monkeypatch.setattr(gpp, "posted_user_ids", lambda *a: None)
    gpp.do_status("b", "c", {}, 7, tmp_path / "s.json")
    out = capsys.readouterr().out
    assert "shows at once: unknown" in out and "user_id:" not in out

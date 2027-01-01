"""A dropped connection never ends a run partway without saying what was sent.

Two sprints in a row, a lost reply from Canvas was handled wrong in a tool and only a
reviewer noticed. Here the connection drops in every tool that sends changes: none may crash,
each student or item is accounted for, and no comment is sent twice (L50). Fake data only.
"""
import ast
import json
import sys
from pathlib import Path

import pytest
import requests

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
import _canvas_retry as cr  # noqa: E402

LOST = requests.exceptions.ReadTimeout("no reply (fake)")  # Canvas may have it
DOWN = requests.exceptions.ConnectionError("NewConnectionError: Failed to establish (fake)")

# Tools that send a change with `requests` itself, and why that's all right. Any other goes
# through _canvas_retry (`request` or `answer`), which retries what's safe to send again.
OWN_SEND = {
    "canvas_quiz_questions.py": "catches a lost reply; a question is never created twice",
    "canvas_shell_create.py": "catches a lost reply, then looks for the item by title",
    "grader_correct.py": "catches a lost reply, stops, and names who is unsure",
    "_override_recalc_helper.py": "tries again, then raises the kind its callers catch and report",
    "_fix_group_override_recalc_python.py": "sends an override as it is, so sending again is safe",
    "canvas_pages.py": "each caller passes its own `request` (checked below)",
    # Not a course's Canvas content:
    "_update_ping.py": "", "cb_report_bug.py": "", "vote_feature.py": "",
    "clo_catalog_import.py": "", "rubric_recommender.py": "", "export_imscc.py": "",
    "grader_fetch_nq_responses.py": "", "new_quiz_crud_probe.py": "",
    "sandbox_new_quiz_fixtures.py": "", "sandbox_rubric_fixtures.py": "",
}


def _is_requests(node) -> bool:
    """`requests`, or a session (`self.session`, `s = Session()` by that name)."""
    name = getattr(node, "id", None) or getattr(node, "attr", "")
    return name in ("requests", "_requests", "session", "_session")


def test_every_change_goes_through_the_shared_retry():
    found = set()
    for path in TOOLS.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            f = getattr(node, "func", None)
            args = getattr(node, "args", [])
            if isinstance(f, ast.Name) and f.id == "getattr" and _is_requests(args[0]):
                found.add(path.name)
            if (isinstance(f, ast.Attribute) and f.attr in ("post", "put", "patch", "delete", "request")
                    and _is_requests(f.value)):
                found.add(path.name)
            name = getattr(f, "id", "")
            if name in ("upsert_page", "page_in_module", "find_pages_by_title") and path.name != "canvas_pages.py":
                assert any(k.arg == "request" for k in node.keywords), f"{path.name}: pass request="  # type: ignore[attr-defined]
    assert not found - set(OWN_SEND), ("send the change with _canvas_retry.answer or .request, so a "
                                       "dropped connection doesn't crash the run")
    assert {k for k, why in OWN_SEND.items() if why} <= found, "no longer needed: take it off OWN_SEND"


class _R:
    def __init__(self, body=None, status=200):
        self.status_code, self.body, self.text = status, body if body is not None else {}, "x"
        self.ok, self.headers, self.links = status < 400, {}, {}

    def json(self):
        return self.body

    def raise_for_status(self):
        pass


@pytest.fixture
def canvas(monkeypatch):
    """A Canvas that keeps each student's comments and grade, and drops the connection.
    `drop[n]` is what happens to the nth change: LOST (it landed), or DOWN (it didn't)."""
    class C:
        sent: list = []
        drop: dict = {}
        always = None
        comments: dict = {}
        reads: dict = {}
    c = C()
    c.sent, c.drop, c.comments, c.reads = [], {}, {}, {}

    def change(url, **kw):
        n = len(c.sent)
        c.sent.append(url)
        what = c.always or c.drop.get(n)
        text = (kw.get("data") or {}).get("comment[text_comment]") if isinstance(kw.get("data"), dict) else None
        if text and what is not DOWN:
            c.comments.setdefault(url.rsplit("/", 1)[1], []).append({"id": n + 1, "comment": text})
        if what:
            raise what
        return _R({"submission_comments": c.comments.get(url.rsplit("/", 1)[1], [])})

    def read(url, **kw):
        for part, body in c.reads.items():
            if part in url:
                return _R(body)
        return _R({"submission_comments": list(c.comments.get(url.rsplit("/", 1)[1], []))})
    for m in ("put", "post", "delete", "patch"):
        monkeypatch.setattr(requests, m, change)
    monkeypatch.setattr(requests, "get", read)
    monkeypatch.setattr(requests, "request",
                        lambda method, url, **kw: (read if method == "GET" else change)(url, **kw))
    for k, v in (("CANVAS_API_TOKEN", "fake"), ("CANVAS_BASE_URL", "https://canvas.invalid"),
                 ("CANVAS_COURSE_ID", "1")):
        monkeypatch.setenv(k, v)
    return c


# --- the shared helper ------------------------------------------------------

def test_a_change_that_stays_unanswered_says_whether_it_may_have_landed(canvas):
    canvas.always = LOST
    assert "may or may not" in cr.answer("PUT", "https://canvas.invalid/a").text
    canvas.always = DOWN
    assert "nothing was sent" in cr.answer("PUT", "https://canvas.invalid/a").text


def test_a_create_with_a_lost_reply_is_sent_once(canvas):
    canvas.always = LOST
    assert cr.answer("POST", "https://canvas.invalid/a").status_code == 599 and len(canvas.sent) == 1


def test_after_three_in_a_row_the_rest_arent_tried_until_a_read_gets_through(canvas):
    canvas.always = DOWN
    for _ in range(3):
        cr.answer("PUT", "https://canvas.invalid/a")
    tried = len(canvas.sent)
    assert "not tried" in cr.answer("PUT", "https://canvas.invalid/a").text and len(canvas.sent) == tried
    canvas.always = None
    cr.answer("GET", "https://canvas.invalid/a")
    assert cr.answer("PUT", "https://canvas.invalid/a").status_code == 200


# --- comments: never twice, and everyone accounted for ---------------------

@pytest.fixture
def letters(canvas, monkeypatch, tmp_path):
    import grader_letter_comments as glc
    csv = tmp_path / "c.csv"
    csv.write_text("user_id,comment\n" + "".join(f"{u},Fake note {u}\n" for u in range(501, 507)))
    monkeypatch.setattr(glc, "_env_canvas", lambda: ("t", "1", "https://canvas.invalid"))
    monkeypatch.setattr(glc, "fetch_roster_index",
                        lambda *a: ({str(u): u for u in range(501, 507)}, set(range(501, 507))))
    monkeypatch.setattr(glc, "note_automatic_posting", lambda *a: None)
    monkeypatch.setattr(glc, "guard_enforce", lambda *a, **k: None)

    def run():
        monkeypatch.setattr(sys, "argv", ["x", "--csv", str(csv), "--assignment-id", "77", "--update", "--yes"])
        return glc.main()
    return run


def test_letter_comments_run_again_after_a_drop_reach_everyone_once(letters, canvas, capsys):
    canvas.always = DOWN
    canvas.sent.clear()
    assert letters() == 1
    err = capsys.readouterr().err
    assert "Not tried: user 504, 505, 506" in err and canvas.comments == {}
    canvas.always = None
    assert letters() == 0
    assert letters() == 0  # and a third run sends nothing
    assert "6 already had theirs" in capsys.readouterr().out
    assert {u: len(c) for u, c in canvas.comments.items()} == {str(u): 1 for u in range(501, 507)}


def test_a_letter_comment_whose_reply_was_lost_is_found_not_sent_again(letters, canvas, capsys):
    canvas.drop = {1: LOST}
    assert letters() == 0
    assert "Sent 6 comment(s), failed 0" in capsys.readouterr().out
    assert all(len(c) == 1 for c in canvas.comments.values()) and len(canvas.sent) == 6


def test_reviewed_comments_with_a_lost_reply_are_sent_once_and_logged(canvas, monkeypatch, tmp_path, capsys):
    import grader_push_comments as gpc
    task = tmp_path / "grading" / "fake_task"
    (task / "feedback" / "_pass1").mkdir(parents=True)
    for u in (501, 502):
        (task / "feedback" / "_pass1" / f"uid-{u}.md").write_text(
            f"# fake\n\n## Suggested Canvas Comment\n\n> Fake note {u}.\n")
    monkeypatch.setattr(gpc, "resolve_challenge_dir", lambda p, **k: Path(p))
    monkeypatch.setattr(gpc, "fetch_active_filter", lambda *a: ({501, 502}, {}, None))
    monkeypatch.setattr(gpc, "fetch_thread", lambda *a: {
        u: {"user_id": u, "submission_comments": list(canvas.comments.get(str(u), []))} for u in (501, 502)})
    monkeypatch.setattr(gpc, "fetch_assignment_lock_state", lambda *a: {"locked_now": False})
    monkeypatch.setattr(gpc, "assignment_posts_manually", lambda *a: False)
    monkeypatch.setattr(gpc.guard, "enforce", lambda *a, **k: None)
    monkeypatch.setattr(sys, "argv", ["x", "--task-dir", str(task), "--assignment-id", "77", "--update",
                                      "--yes", "--no-collision-check"])
    canvas.drop = {0: LOST}
    assert gpc.main() == 0
    log = (task / ".push_log.md").read_text()
    assert "uid-501: comment 1 updated" in log and "uid-502" in log
    assert {u: len(c) for u, c in canvas.comments.items()} == {"501": 1, "502": 1}


# --- grades, settings and pages: each one reported ------------------------

def test_your_grade_column_reports_each_student(canvas, monkeypatch, tmp_path, capsys):
    import grader_standing as gs
    csv = tmp_path / "s.csv"
    csv.write_text("user_id,grade\n501,8\n502,9\n")
    monkeypatch.setattr(gs, "_env_canvas", lambda: ("t", "1", "https://canvas.invalid"))
    monkeypatch.setattr(gs, "fetch_roster_index", lambda *a: ({"501": 501, "502": 502}, {501, 502}))
    monkeypatch.setattr(gs, "fetch_submissions", lambda *a, **k: [])
    monkeypatch.setattr(gs, "guard_enforce", lambda *a, **k: None)
    canvas.reads = {"/assignments/77": {"points_possible": 10, "grading_type": "points"}}
    monkeypatch.setattr(sys, "argv", ["x", "--csv", str(csv), "--assignment-id", "77", "--update", "--yes"])
    canvas.drop = dict.fromkeys(range(4), LOST)  # the first student's four tries
    assert gs.main() == 1
    out = capsys.readouterr()
    assert "user 501: Canvas didn't answer" in out.err and "Updated 1 in Canvas, failed 1" in out.out


def test_a_waiting_quiz_grade_reports_each_student(canvas, monkeypatch, capsys):
    import grader_quiz_clear_pending as gq
    monkeypatch.setattr(gq, "guard_enforce", lambda *a, **k: None)
    subs = [{"user_id": u, "workflow_state": "pending_review", "score": 5.0, "entered_score": 5.0} for u in (501, 502)]
    canvas.reads = {"/items": [{"entry_type": "Item", "points_possible": 0,
                                "entry": {"interaction_type_slug": "essay"}}],
                    "/late_policy": {"late_policy": {}}, "/submissions": subs}
    canvas.always = LOST
    assert gq.clear_new_quiz("https://canvas.invalid", "1", {}, {"id": 77, "grading_type": "points",
                             "points_possible": 10}, apply=True, allow_enrolled=False) == 1
    out = capsys.readouterr()
    assert "501: Canvas didn't answer" in out.err and "502: Canvas didn't answer" in out.err
    assert "Cleared 0, failed 2" in out.out


def test_module_settings_a_rename_with_no_answer_is_a_failure(canvas):
    import module_settings_sync as ms
    canvas.always = LOST
    assert ms.apply_renames([{"module_id": 1, "item_id": 2, "content_id": 3, "from": "A", "to": "B"}], "1") == 1


def test_duplicate_cleanup_counts_a_delete_with_no_answer_as_not_done(canvas, capsys):
    import course_quality_check as cq
    canvas.always = LOST
    cq._apply_fixes("1", {"auto_fixable": [{"type": "duplicate_quiz", "action": "DELETE /api/v1/x", "note": "Fake"}]})
    assert "Unsure: Fake (Canvas didn't answer" in capsys.readouterr().out


def test_a_home_page_with_no_answer_says_so(canvas, monkeypatch):
    import course_homepage_build as hb
    monkeypatch.setattr(hb, "guard_enforce", lambda *a, **k: None)
    canvas.always = LOST
    with pytest.raises(RuntimeError, match="Canvas didn't answer"):
        hb.push_homepage_to_canvas("<p>Fake</p>", 1, title="Home")


def test_the_page_and_recalculation_helpers_dont_crash(canvas):
    import _override_recalc_helper as rh
    import canvas_api_tool as at
    import course_mirror as cm
    canvas.always = LOST
    assert at._canvas_request("PUT", "/courses/1/pages/a", {})["status_code"] == 599
    assert "Canvas didn't answer" in cm._put("Page", "P", "/courses/1", {})["error"]
    with pytest.raises(requests.HTTPError):  # the kind its callers catch and report
        rh._request_with_backoff("PUT", "https://canvas.invalid/a")


def test_the_tools_that_send_for_themselves_dont_crash(canvas):
    import canvas_quiz_questions as qq
    import canvas_shell_create as sc
    import group_set_random as gs
    import peer_review_assign as pr
    canvas.always = LOST
    assert "error" in qq._create_question("1", 2, {"question_type": "essay_question"})
    assert qq._delete_question("1", 2, 3) is False
    assert sc._post("/courses/1/pages", {})[0] is None
    assert sc._put_form("/courses/1/modules/2", {})[0] == "no answer"
    assert pr._post("/courses/1/x", {})[0] is False
    with pytest.raises(gs.Stop, match="stopped answering"):
        gs._post("/groups/1/memberships", {})
    assert len(canvas.sent) == 6, json.dumps(canvas.sent)  # a create is never sent again


def test_a_page_repair_lists_each_step_with_no_answer(canvas, monkeypatch, capsys):
    import canvas_course_guard as guard
    import blueprint_orphan_pages as bo
    from types import SimpleNamespace as Step
    monkeypatch.setattr(guard, "enforce", lambda *a, **k: None)
    canvas.always = LOST
    base = {"target_id": "2", "slug": "a", "body": "<p>Fake</p>", "module_id": 3, "item_id": 4, "note": ""}
    report = bo.apply_plan([Step(kind=k, **base) for k in ("OverwriteBody", "DeleteModuleItem", "DeletePage")],
                           "2", "1", dry_run=False, allow_enrolled=False)
    assert report["counts"]["http_failure"] == 3 and len(report["failures"]) == 3
    assert capsys.readouterr().out.count("Canvas didn't answer") == 3


def test_a_try_that_may_have_landed_isnt_forgotten_when_the_last_one_couldnt_connect(canvas):
    canvas.drop = {0: LOST, 1: DOWN, 2: DOWN, 3: DOWN}
    r = cr.answer("PUT", "https://canvas.invalid/a")
    assert "may or may not" in r.text and cr.outcome(r) == "Unsure"


def test_a_copy_that_cant_read_canvas_stops_and_never_says_complete(monkeypatch, capsys):
    import course_mirror as cm
    monkeypatch.setattr(cm, "_course_guard", lambda *a, **k: None)
    monkeypatch.setattr(cm._folders, "check", lambda *a: None)

    def down(url, **kw):
        raise LOST
    monkeypatch.setattr(requests, "get", down)
    monkeypatch.setattr(cm, "cmd_push", lambda: cm._get("/courses/1/modules"))
    monkeypatch.setattr(sys, "argv", ["x", "--update"])
    with pytest.raises(SystemExit) as e:
        cm.main()
    out = capsys.readouterr().out
    assert e.value.code == 1 and "Stopped: Canvas couldn't be read" in out and "the rest wasn't tried" in out


def test_a_lost_read_isnt_called_a_change(monkeypatch):
    def down(url, **kw):
        raise LOST
    monkeypatch.setattr(requests, "get", down)
    assert cr.answer("GET", "https://canvas.invalid/a").text == "Canvas didn't answer, so this couldn't be read"


def test_a_student_canvas_wont_show_doesnt_stop_the_others(letters, canvas, monkeypatch, capsys):
    import grader_letter_comments as glc
    real = glc.read_submission

    def read(base, cid, headers, aid, uid):
        if uid < 504:
            raise requests.HTTPError("no", response=_R(status=403))
        return real(base, cid, headers, aid, uid)
    monkeypatch.setattr(glc, "read_submission", read)
    assert letters() == 1
    out = capsys.readouterr()
    assert "Sent 3 comment(s), failed 3" in out.out and "stopped answering" not in out.err


def test_a_waiting_classic_quiz_whose_attempts_cant_be_read_is_a_failure(canvas, monkeypatch, capsys):
    import grader_quiz_clear_pending as gq
    real = cr.answer
    monkeypatch.setattr(cr, "answer", lambda m, u, **k: cr.NoAnswer("Canvas didn't answer, so this couldn't be read")
                        if m == "GET" else real(m, u, **k))
    monkeypatch.setattr(gq, "_env_canvas", lambda: ("t", "1", "https://canvas.invalid"))
    monkeypatch.setattr(gq, "guard_enforce", lambda *a, **k: None)
    monkeypatch.setattr(gq, "_get_all_quiz_submissions", lambda *a: [
        {"id": 9, "user_id": 501, "attempt": 1, "workflow_state": "pending_review"}])
    monkeypatch.setattr(gq, "_get", lambda *a: [{"id": 5, "question_type": "essay_question", "points_possible": 0}])
    canvas.reads = {"/quizzes/7": {"assignment_id": 77}}
    monkeypatch.setattr(sys, "argv", ["x", "--quiz-id", "7", "--apply"])
    assert gq.main() == 1
    out = capsys.readouterr()
    assert "501: not changed, because the attempts couldn't be read" in out.err and "line up" not in out.out
    assert canvas.sent == []

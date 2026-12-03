"""Tests: a regrade keeps the comment on the earlier attempt (#654).

A logged comment is replaced only when it's on the attempt the new comment goes on.
Canvas records a comment's attempt only for some ways of commenting; comments the
toolkit sends through the API come back with none (seen on a local Canvas), so then
the comment's time against when the current attempt was turned in decides.
"""
import sys
from pathlib import Path

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import grader_push as gp  # noqa: E402

UIDS = {"KC-A": 11, "KC-B": 12}
ATTEMPT_1_IN = "2026-12-01T21:44:24Z"
GRADED_1 = "2026-12-02T16:40:38Z"
ATTEMPT_2_IN = "2026-12-02T16:46:31Z"
GRADED_2 = "2026-12-02T16:54:10Z"


def _sub(uid, attempt, submitted_at, *comments):
    return {"user_id": uid, "attempt": attempt, "submitted_at": submitted_at,
            "submission_comments": [{"id": cid, "attempt": a, "created_at": t}
                                    for cid, a, t in comments]}


# --- as the toolkit's comments really come back: no attempt -----------------------

def test_a_regrade_of_attempt_2_keeps_the_comment_made_on_attempt_1():
    subs = {11: _sub(11, 2, ATTEMPT_2_IN, (501, None, GRADED_1))}
    assert gp.split_by_attempt([("KC-A", 501)], UIDS, subs) == ([], [("KC-A", 501, True)])


def test_a_comment_sent_again_on_the_same_attempt_is_replaced():
    subs = {11: _sub(11, 2, ATTEMPT_2_IN, (501, None, GRADED_1), (502, None, GRADED_2))}
    replace, keep = gp.split_by_attempt([("KC-A", 501), ("KC-A", 502)], UIDS, subs)
    assert replace == [("KC-A", 502)] and keep == [("KC-A", 501, True)]


def test_a_comment_on_work_never_turned_in_is_replaced():
    subs = {11: _sub(11, None, None, (501, None, GRADED_1))}
    assert gp.split_by_attempt([("KC-A", 501)], UIDS, subs) == ([("KC-A", 501)], [])


def test_a_comment_made_before_any_work_came_in_is_kept_once_it_does():
    subs = {11: _sub(11, 1, ATTEMPT_2_IN, (501, None, GRADED_1))}
    assert gp.split_by_attempt([("KC-A", 501)], UIDS, subs) == ([], [("KC-A", 501, True)])


def test_a_comment_whose_time_cant_be_read_is_kept():
    subs = {11: _sub(11, 2, ATTEMPT_2_IN, (501, None, "not a time"))}
    assert gp.split_by_attempt([("KC-A", 501)], UIDS, subs) == ([], [("KC-A", 501, False)])


# --- when Canvas does record the attempt ---------------------------------------------

def test_a_recorded_attempt_decides_over_time():
    subs = {11: _sub(11, 2, ATTEMPT_2_IN, (501, 1, GRADED_2), (502, 2, GRADED_1))}
    replace, keep = gp.split_by_attempt([("KC-A", 501), ("KC-A", 502)], UIDS, subs)
    assert replace == [("KC-A", 502)] and keep == [("KC-A", 501, True)]


def test_attempts_as_text_compare_as_numbers():
    subs = {11: {"user_id": 11, "attempt": "2", "submitted_at": ATTEMPT_2_IN,
                 "submission_comments": [{"id": "501", "attempt": 2, "created_at": GRADED_1}]}}
    assert gp.split_by_attempt([("KC-A", 501)], UIDS, subs) == ([("KC-A", 501)], [])


# --- when Canvas can't tell us -------------------------------------------------------

def test_a_logged_comment_canvas_no_longer_has_is_left_alone():
    subs = {11: _sub(11, 2, ATTEMPT_2_IN)}
    assert gp.split_by_attempt([("KC-A", 501)], UIDS, subs) == ([], [])


def test_when_canvas_cant_be_read_nothing_is_replaced():
    replace, keep = gp.split_by_attempt([("KC-A", 501), ("KC-B", 601)], UIDS, None)
    assert replace == [] and keep == [("KC-A", 501, False), ("KC-B", 601, False)]


def test_a_student_missing_from_the_read_keeps_their_comment():
    replace, keep = gp.split_by_attempt([("KC-B", 601)], UIDS, {11: _sub(11, 1, ATTEMPT_1_IN)})
    assert replace == [] and keep == [("KC-B", 601, False)]


def test_the_replace_step_reads_canvas_and_says_what_it_keeps():
    src = (_TOOLS_DIR / "grader_push.py").read_text(encoding="utf-8")
    i = src.index("# Replace a comment: delete our own earlier logged comment")
    block = src[i:i + 2600]
    assert "split_by_attempt(" in block and "include_comments=True" in block
    assert "comment on the earlier attempt; the new one" in block


def test_a_sent_comment_names_its_attempt_except_on_a_group_comment():
    src = (_TOOLS_DIR / "grader_push.py").read_text(encoding="utf-8")
    i = src.index("# #654: name the attempt the comment is on")
    block = src[i:i + 600]
    assert 'data["comment[attempt]"] = str(attempt_now)' in block
    assert '"comment[group_comment]" not in data' in block
    assert '"attempt": s.get("attempt")' in src  # read with the submissions


def test_a_grade_correction_keeps_its_note_on_an_earlier_attempt():
    src = (_TOOLS_DIR / "grader_correct.py").read_text(encoding="utf-8")
    i = src.index("Only one on the same attempt (#654)")
    block = src[i:i + 700]
    assert "split_by_attempt(earlier_notes, {key: uid}, {int(uid): sub_after})" in block
    assert "for s_key, s_id in replace:" in block


def test_a_correction_note_made_before_the_resubmission_is_kept():
    """What grader_correct hands split_by_attempt: Canvas's answer to the update."""
    sub_after = {"user_id": 11, "attempt": 2, "submitted_at": ATTEMPT_2_IN,
                 "submission_comments": [{"id": 501, "attempt": None, "created_at": GRADED_1},
                                         {"id": 777, "attempt": 2, "created_at": GRADED_2}]}
    assert gp.split_by_attempt([("user-11", 501)], {"user-11": 11}, {11: sub_after}) == \
        ([], [("user-11", 501, True)])


def test_a_tie_keeps_the_comment():
    subs = {11: _sub(11, 2, ATTEMPT_2_IN, (501, None, ATTEMPT_2_IN))}
    assert gp.split_by_attempt([("KC-A", 501)], UIDS, subs) == ([], [("KC-A", 501, True)])

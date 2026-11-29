"""Tests — grader_quiz_clear_pending for New Quizzes (#427).

Canvas has no API that scores one New Quiz question, so for a New Quiz the tool
re-posts each pending submission's own score, and only when every hand-graded
question in the quiz is worth 0 points. It re-posts entered_score, because
Canvas applies the late policy again to whatever is posted: on a local Canvas a
late 8/10 with a 3-point deduction (score 5) stayed 5 when 8 was re-posted, and
dropped to 2 when 5 was (lesson L43).
"""
import sys
from pathlib import Path

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import grader_quiz_clear_pending as gq  # noqa: E402


def item(slug, pts, entry_type="Item"):
    return {"entry_type": entry_type, "points_possible": pts,
            "entry": {"interaction_type_slug": slug}}


# --- the safety invariant -------------------------------------------------

def test_clears_only_when_every_hand_graded_question_is_worth_zero():
    assert gq.new_quiz_blocker([item("choice", 1), item("essay", 0), item("file-upload", 0)]) is None


def test_refuses_when_any_hand_graded_question_is_worth_points():
    why = gq.new_quiz_blocker([item("choice", 1), item("essay", 0), item("essay", 2)])
    assert why and "worth points" in why and "SpeedGrader" in why


def test_refuses_a_quiz_that_draws_from_a_question_bank():
    why = gq.new_quiz_blocker([item("essay", 0), {"entry_type": "BankEntry", "points_possible": 1}])
    assert why and "question bank" in why


def test_no_hand_graded_question_means_nothing_to_clear():
    assert "no hand-graded" in gq.new_quiz_blocker([item("choice", 1), item("true-false", 1)])


def test_a_stimulus_is_not_a_question():
    assert gq.new_quiz_blocker([{"entry_type": "Stimulus"}, item("essay", 0)]) is None


def test_reposts_the_score_before_the_late_deduction():
    assert gq.repost_value({"score": 5.0, "entered_score": 8.0}) == 8.0
    assert gq.repost_value({"score": None, "entered_score": None}) is None


# --- the run --------------------------------------------------------------

class _R:
    def __init__(self, status, body, headers=None):
        self.status_code, self._b, self.headers, self.text = status, body, headers or {}, "x"

    def json(self):
        return self._b

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


POLICY = {"late_submission_deduction_enabled": True, "late_submission_deduction": 10.0,
          "late_submission_interval": "day", "late_submission_minimum_percent_enabled": False}


def _canvas(monkeypatch, items, subs, after=None, policy=POLICY):
    puts = []

    def get(url, **kw):
        if url.endswith("/items"):
            return _R(200, items)
        if url.endswith("/late_policy"):
            return _R(200, {"late_policy": policy})
        return _R(200, subs)

    def put(url, json=None, **kw):
        puts.append((url, json))
        uid = int(url.rsplit("/", 1)[1])
        return _R(200, (after or {}).get(uid, {"score": next(s["score"] for s in subs if s["user_id"] == uid),
                                                "workflow_state": "graded"}))
    monkeypatch.setattr(gq.requests, "get", get)
    monkeypatch.setattr(gq.requests, "put", put)
    monkeypatch.setattr(gq, "guard_enforce", lambda *a, **k: None)
    return puts


A = {"id": 77, "grading_type": "points", "points_possible": 10}
SUBS = [  # 501: 3 days late at 10% a day → 8 entered, 3 off, grade 5
    {"user_id": 501, "workflow_state": "pending_review", "score": 5.0, "entered_score": 8.0,
     "late": True, "seconds_late": 2 * 86400 + 600},
    {"user_id": 502, "workflow_state": "graded", "score": 9.0, "entered_score": 9.0},
]


def test_apply_reposts_entered_score_for_pending_only(monkeypatch, capsys):
    puts = _canvas(monkeypatch, [item("choice", 10), item("essay", 0)], SUBS)
    assert gq.clear_new_quiz("https://x", "1", {}, A, apply=True, allow_enrolled=False) == 0
    assert puts == [("https://x/api/v1/courses/1/assignments/77/submissions/501",
                     {"submission": {"posted_grade": 8.0}})]
    assert "cleared user 501 (grade unchanged at 5.0)" in capsys.readouterr().out


def test_dry_run_writes_nothing(monkeypatch, capsys):
    puts = _canvas(monkeypatch, [item("essay", 0)], SUBS)
    assert gq.clear_new_quiz("https://x", "1", {}, A, apply=False, allow_enrolled=False) == 0
    assert puts == [] and "Dry run" in capsys.readouterr().out


def test_a_quiz_with_a_pointed_essay_writes_nothing(monkeypatch, capsys):
    puts = _canvas(monkeypatch, [item("essay", 1)], SUBS)
    assert gq.clear_new_quiz("https://x", "1", {}, A, apply=True, allow_enrolled=False) == 0
    out = capsys.readouterr().out
    assert puts == [] and "not cleared" in out and "Nothing was changed" in out


def test_a_letter_graded_quiz_is_refused(monkeypatch, capsys):
    puts = _canvas(monkeypatch, [item("essay", 0)], SUBS)
    gq.clear_new_quiz("https://x", "1", {}, {"id": 77, "grading_type": "letter_grade", "points_possible": 10},
                      apply=True, allow_enrolled=False)
    assert puts == [] and "letter_grade" in capsys.readouterr().out


def test_a_changed_grade_is_reported_as_a_failure(monkeypatch, capsys):
    _canvas(monkeypatch, [item("essay", 0)], SUBS,
            after={501: {"score": 2.0, "workflow_state": "graded"}})
    assert gq.clear_new_quiz("https://x", "1", {}, A, apply=True, allow_enrolled=False) == 1
    assert "changed from 5.0 to 2.0" in capsys.readouterr().err


def test_still_pending_after_the_repost_is_a_failure(monkeypatch, capsys):
    _canvas(monkeypatch, [item("essay", 0)], SUBS,
            after={501: {"score": 5.0, "workflow_state": "pending_review"}})
    assert gq.clear_new_quiz("https://x", "1", {}, A, apply=True, allow_enrolled=False) == 1
    assert "still pending" in capsys.readouterr().err


def test_a_new_quiz_assignment_takes_the_new_quiz_path(monkeypatch):
    nq = {"id": 77, "quiz_id": None, "submission_types": ["external_tool"],
          "external_tool_tag_attributes": {"url": "https://x.quiz-lti-iad-prod.instructure.com/lti/launch"}}
    monkeypatch.setattr(gq.requests, "get", lambda url, **kw: _R(200, nq))
    assert gq.resolve_quiz_id("https://x", "1", {}, "77", None) == ("new", nq)


# --- the late policy Canvas applies to a re-post (lesson L43) -------------

SANDBOX_SUB = {"entered_score": 1.0, "late": True, "seconds_late": 86400 + 314}  # 2 days


def _policy(pct, **kw):
    return dict(late_submission_deduction_enabled=True, late_submission_deduction=pct,
                late_submission_interval="day", **kw)


def test_regraded_score_matches_what_canvas_produced_on_the_sandbox():
    # Real numbers: a 1-point New Quiz, just over a day late (2 intervals).
    assert gq.regraded_score(SANDBOX_SUB, _policy(50.0), 1, "points") == 0.0   # Canvas: 0
    assert gq.regraded_score(SANDBOX_SUB, _policy(25.0), 1, "points") == 0.5   # Canvas: 0.5


def test_regraded_score_respects_the_minimum_and_other_cases():
    sub = {"entered_score": 8.0, "late": True, "seconds_late": 5 * 86400}
    floor = _policy(20.0, late_submission_minimum_percent_enabled=True,
                    late_submission_minimum_percent=50.0)
    assert gq.regraded_score(sub, floor, 10, "points") == 5.0          # floored at 50%
    assert gq.regraded_score({"entered_score": 8.0, "late": False}, None, 10, "points") == 8.0
    assert gq.regraded_score(sub, None, 10, "points") is None          # policy unknown
    assert gq.regraded_score(sub, _policy(10.0), 10, "pass_fail") == 8.0
    off = dict(_policy(10.0), late_submission_deduction_enabled=False)
    assert gq.regraded_score(sub, off, 10, "points") == 8.0


def test_a_late_policy_changed_after_scoring_holds_the_student(monkeypatch, capsys):
    # Canvas doesn't re-apply a changed policy to a pending submission: stored grade 5
    # (10% a day), but the policy now says 25% a day: 3 days, 7.5 off, so a re-post makes it 0.5.
    puts = _canvas(monkeypatch, [item("essay", 0)], SUBS, policy=_policy(25.0))
    assert gq.clear_new_quiz("https://x", "1", {}, A, apply=True, allow_enrolled=False) == 0
    out = capsys.readouterr().out
    assert puts == [] and "[hold ] user 501" in out and "would now make the grade 0.5, not 5" in out
    assert "Nothing was changed" in out


def test_an_unreadable_late_policy_holds_late_students(monkeypatch, capsys):
    puts = _canvas(monkeypatch, [item("essay", 0)], SUBS, policy=None)
    gq.clear_new_quiz("https://x", "1", {}, A, apply=True, allow_enrolled=False)
    assert puts == [] and "couldn't be read" in capsys.readouterr().out

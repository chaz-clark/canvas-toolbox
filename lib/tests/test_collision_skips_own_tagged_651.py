"""Tests: on a regrade, the collision check leaves out the toolkit's own comment (#651).

Before a regrade, the check for recent comments from someone other than the student
flagged the toolkit's own earlier comment (it ends with a disclosure tag). Now a
staff comment ending with a disclosure tag is left out on a regrade; any other staff
comment is still flagged, and nothing changes on other runs.
"""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import grader_push as gp  # noqa: E402

NOW = datetime(2026, 12, 3, tzinfo=timezone.utc)
RECENT = (NOW - timedelta(days=2)).isoformat()


def _c(role, text):
    return {"author_role": role, "scrubbed_text": text, "created_at": RECENT}


@pytest.mark.parametrize("tag", list(gp.DISCLOSURE_TAGS.values()))
def test_a_staff_comment_ending_with_any_disclosure_tag_is_left_out(tag):
    assert gp.without_own_tagged([_c("instructor", f"Good work.\n\n{tag}  \n")]) == []


@pytest.mark.parametrize("old", list(gp.DEPRECATED_DISCLOSURE_TAGS))
def test_an_older_tag_format_is_still_flagged(old):
    # As #651 asks: only the tags the toolkit sends today mark its own comment.
    c = _c("instructor", f"Good work.\n\n{old}")
    assert gp.without_own_tagged([c]) == [c]


def test_a_comment_typed_by_hand_is_still_flagged():
    hand = _c("ta", "Please see me about the dataset.")
    assert gp.without_own_tagged([hand]) == [hand]


def test_a_tag_in_the_middle_is_not_the_toolkits_comment():
    mid = _c("instructor", f"{gp.DISCLOSURE_TAGS['ai']} was on the last one; this one I wrote.")
    assert gp.without_own_tagged([mid]) == [mid]


def test_the_students_own_comment_is_never_dropped_here():
    own = _c("self", f"quoting you: {gp.DISCLOSURE_TAGS['ai']}")
    assert gp.without_own_tagged([own]) == [own]


def test_with_the_collision_check_the_tagged_one_goes_and_the_hand_one_stays():
    tagged = _c("instructor", f"Nice.\n\n{gp.DISCLOSURE_TAGS['ai']}")
    hand = _c("ta", "Typed in SpeedGrader")
    others, _ = gp.collision_warnings_for_submission([tagged, hand], window_days=14, now=NOW)
    assert others == [tagged, hand]  # the check itself is unchanged
    assert gp.without_own_tagged(others) == [hand]


def test_only_a_regrade_leaves_it_out():
    src = (_TOOLS_DIR / "grader_push.py").read_text(encoding="utf-8")
    i = src.index("others, latest = collision_warnings_for_submission(")
    assert "if args.regrade:\n                    others = without_own_tagged(others)" in src[i:i + 300]


def test_the_tag_survives_name_removal_as_the_collision_check_runs_it():
    from grader_deidentify_comments import deidentify_submission_comments
    raw = [{"id": 1, "author_id": 9, "created_at": RECENT,
            "comment": f"Nice work, Zaphodina.\n\n{gp.DISCLOSURE_TAGS['hybrid-ta']}"},
           {"id": 2, "author_id": 9, "created_at": RECENT, "comment": "Typed by hand."}]
    deid = deidentify_submission_comments(raw, owner_user_id=5, role_map={9: "ta"},
                                          roster=["Zaphodina Fakename", "Instructor Reviewedsky"])
    assert [c["comment_id"] for c in gp.without_own_tagged(deid)] == [2]

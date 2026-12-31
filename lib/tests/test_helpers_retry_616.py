"""Tests — the posting policy, comment authors and the stuck-grade check survive a
dropped connection (#616, #445).

grader_push's own calls go through the shared retry rules since #605; these helpers
it calls did not. Reads retry through no answer and busy. Switching the posting
policy and posting grades are safe to repeat (setting it again changes nothing, and
the switch is read back); so is sending the same grade again with no comment.
A refusal isn't retried.
"""
import sys
from pathlib import Path

import pytest
import requests

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import _canvas_retry as cr  # noqa: E402
import grader_audit_workflow as gaw  # noqa: E402
import grader_deidentify_comments as gdc  # noqa: E402
import grader_post_policy as gpp  # noqa: E402

DROP = requests.ConnectionError("Connection aborted.")


@pytest.fixture(autouse=True)
def _no_pauses(monkeypatch):
    monkeypatch.setattr(cr.time, "sleep", lambda s: None)


class _R:
    def __init__(self, status, body=None):
        self.status_code, self._b, self.text = status, body if body is not None else {}, "x"
        self.headers, self.links = {}, {}

    def json(self):
        return self._b

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code))


def _answers(monkeypatch, method, seq):
    calls = []

    def call(*a, **k):
        calls.append(1)
        x = seq.pop(0)
        if isinstance(x, Exception):
            raise x
        return x
    monkeypatch.setattr(requests, method, call)
    return calls


def test_policy_read_retries_a_dropped_connection(monkeypatch):
    calls = _answers(monkeypatch, "get", [DROP, _R(200, {"post_manually": True})])
    assert gpp.get_post_manually("https://c", "1", {}, 7) is True and len(calls) == 2


def test_policy_read_doesnt_retry_a_refusal(monkeypatch):
    calls = _answers(monkeypatch, "get", [_R(403)])
    assert gpp.get_post_manually("https://c", "1", {}, 7) is None and len(calls) == 1


def test_policy_switch_is_retried_through_a_lost_reply(monkeypatch):
    ok = _R(200, {"data": {"setAssignmentPostPolicy": {"postPolicy": {"postManually": True}}}})
    calls = _answers(monkeypatch, "post", [requests.ReadTimeout("lost"), ok])
    assert gpp.set_post_manually("https://c", {}, 7, True) == (True, "") and len(calls) == 2


def test_posting_grades_is_retried_through_busy(monkeypatch):
    ok = _R(200, {"data": {"postAssignmentGrades": {"progress": {"_id": 1}}}})
    calls = _answers(monkeypatch, "post", [_R(503), ok])
    assert gpp.post_graded("https://c", {}, 7)[0] is True and len(calls) == 2


def test_counts_retry_a_dropped_connection(monkeypatch):
    calls = _answers(monkeypatch, "get", [DROP, _R(200, [{"posted_at": "x"}])])
    assert gpp.count_posted("https://c", "1", {}, 7) == 1 and len(calls) == 2


def test_role_map_read_retries(monkeypatch):
    calls = _answers(monkeypatch, "get", [DROP, _R(200, [])])
    assert gdc._get_paged("https://c", {}, "/courses/1/users") == [] and len(calls) == 2


def test_stuck_grade_check_read_retries(monkeypatch):
    calls = _answers(monkeypatch, "get", [DROP, _R(200, [])])
    assert gaw.fetch_submissions("https://c", "1", {}, 7) == [] and len(calls) == 2


def test_sending_the_same_grade_again_retries(monkeypatch):
    calls = _answers(monkeypatch, "put", [DROP, _R(200)])
    assert gaw.repost_grade("https://c", "1", {}, 7, 5, "3").status_code == 200 and len(calls) == 2


# --- a refusal is sent once, for every helper (#616 review) --------------------

def test_a_refused_policy_switch_is_sent_once(monkeypatch):
    calls = _answers(monkeypatch, "post", [_R(403)])
    assert gpp.set_post_manually("https://c", {}, 7, True)[0] is False and len(calls) == 1


def test_refused_posting_is_sent_once(monkeypatch):
    calls = _answers(monkeypatch, "post", [_R(403)])
    assert gpp.post_graded("https://c", {}, 7)[0] is False and len(calls) == 1


def test_a_refused_role_map_read_is_sent_once(monkeypatch):
    calls = _answers(monkeypatch, "get", [_R(403)])
    with pytest.raises(requests.HTTPError):
        gdc._get_paged("https://c", {}, "/courses/1/users")
    assert len(calls) == 1


def test_a_refused_stuck_grade_read_is_sent_once(monkeypatch):
    calls = _answers(monkeypatch, "get", [_R(403)])
    with pytest.raises(requests.HTTPError):
        gaw.fetch_submissions("https://c", "1", {}, 7)
    assert len(calls) == 1


def test_a_refused_same_grade_send_is_sent_once(monkeypatch):
    calls = _answers(monkeypatch, "put", [_R(403)])
    assert gaw.repost_grade("https://c", "1", {}, 7, 5, "3").status_code == 403 and len(calls) == 1


def test_a_gateway_timeout_on_posting_is_retried(monkeypatch):
    """The case safe_to_repeat matters for: a 502/504 on a POST would otherwise be
    'unsure' and never sent again."""
    ok = _R(200, {"data": {"postAssignmentGrades": {"progress": {"_id": 1}}}})
    calls = _answers(monkeypatch, "post", [_R(504), ok])
    assert gpp.post_graded("https://c", {}, 7)[0] is True and len(calls) == 2


def test_a_switch_that_landed_with_every_reply_lost_is_done(monkeypatch, tmp_path):
    """Attempt 1 lands, its reply is lost, the retries get 504: read back and record
    it, so the review hold can still be dropped (#616 review)."""
    _answers(monkeypatch, "post", [requests.ReadTimeout("lost"), _R(504), _R(504), _R(504)])
    reads = [_R(200, {"post_manually": False}), _R(200, {"post_manually": True})]
    monkeypatch.setattr(requests, "get", lambda *a, **k: reads.pop(0))
    ok, _ = gpp.ensure_review_hold("https://c", "1", {}, 7, tmp_path)
    assert ok and gpp.read_state(gpp.state_path(tmp_path, "1", 7))["previous_post_manually"] is False


def test_a_switch_that_didnt_land_still_fails(monkeypatch, tmp_path):
    _answers(monkeypatch, "post", [_R(403)])
    reads = [_R(200, {"post_manually": False}), _R(200, {"post_manually": False})]
    monkeypatch.setattr(requests, "get", lambda *a, **k: reads.pop(0))
    ok, _ = gpp.ensure_review_hold("https://c", "1", {}, 7, tmp_path)
    assert not ok and gpp.read_state(gpp.state_path(tmp_path, "1", 7)) is None

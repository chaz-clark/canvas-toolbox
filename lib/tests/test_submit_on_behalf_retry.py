"""Tests — submit_on_behalf survives a dropped connection without doubling (#445).

Three steps, none safe to send twice blindly: the file (a resend leaves an extra,
unsubmitted copy in the student's files, as a manual re-run would, so the upload
is retried from a new slot), the proxy submission (a resend makes a second
attempt), and the comment (a repeated PUT adds a second comment). A submission or
comment whose reply was lost is never sent again: the student's submission is
read back, and it counts as done only if a new attempt carries this file, or one
more copy of this comment is there; otherwise it's unsure. Sleeps are skipped.
"""
import json
import sys
from pathlib import Path

import requests

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import _canvas_retry as cr  # noqa: E402
import submit_on_behalf as sob  # noqa: E402

BASE = "https://canvas.test"
SUB = f"{BASE}/api/v1/courses/1/assignments/9/submissions/5"
UPLOAD = "https://upload.test/put-here"


class _Resp:
    def __init__(self, status=200, body=None):
        self.status_code, self.headers = status, {}
        self._body = {} if body is None else body
        self.text = json.dumps(self._body)

    def json(self):
        return self._body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.exceptions.HTTPError(f"HTTP {self.status_code}")


class _Canvas:
    """One student (5), one assignment (9). Remembers attempts and comments.
    cut: kinds whose next request Canvas carries out, then the reply is lost.
    drop: kinds whose next request is lost before reaching Canvas."""

    def __init__(self):
        self.attempt, self.attachments, self.comments = 0, [], []
        self.files, self.slots, self.mutations, self.puts = 0, 0, 0, 0
        self.cut: set = set()
        self.drop: set = set()
        self.fail: set = set()

    def _sub(self):
        return {"id": 77, "attempt": self.attempt or None, "workflow_state":
                "submitted" if self.attempt else "unsubmitted",
                "submitted_at": "2026-11-30T12:00:00Z" if self.attempt else None,
                "attachments": [{"id": a} for a in self.attachments],
                "submission_comments": [{"comment": c} for c in self.comments]}

    def _maybe(self, kind, landed_body):
        if kind in self.drop:
            self.drop.discard(kind)
            return requests.exceptions.ConnectionError(
                "Failed to establish a new connection: [Errno 61] Connection refused")
        if kind in self.cut:
            self.cut.discard(kind)
            return requests.exceptions.ReadTimeout("the reply never came")
        return landed_body

    def route(self, method, url, kwargs):
        base = url.split("?")[0]
        if method == "GET" and base.endswith("/assignments/9"):
            if "assignment" in self.drop:
                return requests.exceptions.ConnectionError("down")
            return _Resp(200, {"id": 9, "name": "Essay"})
        if method == "GET" and base == SUB:
            return _Resp(500, {}) if "read" in self.fail else _Resp(200, self._sub())
        if method == "POST" and base == SUB + "/files":
            self.slots += 1
            return self._maybe("slot", _Resp(200, {"upload_url": UPLOAD, "upload_params": {}}))
        if method == "POST" and base == UPLOAD:
            if "file" in self.drop:
                self.drop.discard("file")
                return requests.exceptions.ConnectionError("Connection aborted.")
            self.files += 1
            if "file" in self.cut:  # the file landed; its reply is lost
                self.cut.discard("file")
                return requests.exceptions.ConnectionError("Connection aborted.")
            return _Resp(201, {"id": 30 + self.files})
        if method == "POST" and base == f"{BASE}/api/graphql":
            self.mutations += 1
            if "gql_errors" in self.fail:
                return _Resp(200, {"data": {"createSubmission": {"submission": None, "errors": [
                    {"attribute": "studentId", "message": "not allowed"}]}}})
            if "gql_lost_before" in self.cut:
                self.cut.discard("gql_lost_before")
                return requests.exceptions.ReadTimeout("the reply never came")
            fid = int(kwargs["json"]["variables"]["fileIds"][0])
            self.attempt += 1
            self.attachments = [fid]
            body = {"data": {"createSubmission": {"submission": {
                "_id": "77", "attempt": self.attempt, "submittedAt": "x", "state": "submitted",
                "proxySubmitter": "Instructor"}, "errors": None}}}
            if "gql500" in self.fail:
                return _Resp(500, {})
            return self._maybe("gql", _Resp(200, body))
        if method == "PUT" and base == SUB:
            self.puts += 1
            if "comment403" in self.fail:
                return _Resp(403, {"errors": "unauthorized"})
            if "comment_lost_before" in self.cut:
                self.cut.discard("comment_lost_before")
                return requests.exceptions.ReadTimeout("the reply never came")
            self.comments.append(kwargs["data"]["comment[text_comment]"])
            return self._maybe("comment", _Resp(200, self._sub()))
        raise AssertionError((method, url))


def _run(monkeypatch, capsys, tmp_path, canvas, comment=None):
    f = tmp_path / "essay.txt"
    f.write_text("fake essay\n")
    monkeypatch.setenv("CANVAS_API_TOKEN", "t")
    monkeypatch.setenv("CANVAS_BASE_URL", BASE)
    monkeypatch.setenv("CANVAS_COURSE_ID", "1")
    monkeypatch.setattr(sob, "_course_guard", lambda *a, **k: None)
    calls = []

    def make(method):
        def call(url, **kwargs):
            calls.append((method, url))
            out = canvas.route(method, url, kwargs)
            if isinstance(out, Exception):
                raise out
            return out
        return call
    for m in ("get", "post", "put"):
        monkeypatch.setattr(requests, m, make(m.upper()))
    monkeypatch.setattr(cr.time, "sleep", lambda s: None)
    argv = ["submit_on_behalf.py", "--user-id", "5", "--assignment-id", "9",
            "--file", str(f), "--apply"] + (["--comment", comment] if comment else [])
    monkeypatch.setattr(sys, "argv", argv)
    rc = sob.main()
    cap = capsys.readouterr()
    return rc, calls, cap.out + cap.err


def test_a_clean_run_submits_once(monkeypatch, capsys, tmp_path):
    canvas = _Canvas()
    rc, _, out = _run(monkeypatch, capsys, tmp_path, canvas, comment="via Slack")
    assert rc == 0 and canvas.attempt == 1 and canvas.comments == ["via Slack"]


def test_the_upload_slot_is_retried_through_a_dropped_connection(monkeypatch, capsys, tmp_path):
    canvas = _Canvas()
    canvas.drop.add("slot")
    rc, _, _ = _run(monkeypatch, capsys, tmp_path, canvas)
    assert rc == 0 and canvas.slots == 2 and canvas.attempt == 1


def test_the_file_send_is_retried_from_a_new_slot(monkeypatch, capsys, tmp_path):
    canvas = _Canvas()
    canvas.drop.add("file")
    rc, _, _ = _run(monkeypatch, capsys, tmp_path, canvas)
    assert rc == 0 and canvas.slots == 2 and canvas.files == 1 and canvas.attempt == 1


def test_a_lost_submission_reply_is_confirmed_by_reading_back(monkeypatch, capsys, tmp_path):
    canvas = _Canvas()
    canvas.cut.add("gql")
    rc, _, out = _run(monkeypatch, capsys, tmp_path, canvas, comment="via Slack")
    assert rc == 0 and canvas.mutations == 1 and canvas.attempt == 1
    assert "confirmed by reading it back" in out and canvas.comments == ["via Slack"]
    assert "Proxy submitter (evidence): (confirmed" not in out  # it wasn't read


def test_a_lost_submission_that_doesnt_read_back_is_unsure_and_not_sent_again(
        monkeypatch, capsys, tmp_path):
    canvas = _Canvas()
    canvas.cut.add("gql_lost_before")
    rc, _, out = _run(monkeypatch, capsys, tmp_path, canvas, comment="via Slack")
    assert rc == 1 and canvas.mutations == 1 and canvas.attempt == 0
    assert "Unsure" in out and "second attempt" in out and canvas.puts == 0
    assert "was uploaded" in out and "comment wasn't sent" in out


def test_a_lost_comment_reply_is_confirmed_by_reading_back(monkeypatch, capsys, tmp_path):
    canvas = _Canvas()
    canvas.cut.add("comment")
    rc, _, out = _run(monkeypatch, capsys, tmp_path, canvas, comment="via Slack")
    assert rc == 0 and canvas.puts == 1 and canvas.comments == ["via Slack"]


def test_a_lost_comment_that_doesnt_read_back_is_unsure_and_not_sent_again(
        monkeypatch, capsys, tmp_path):
    canvas = _Canvas()
    canvas.cut.add("comment_lost_before")
    rc, _, out = _run(monkeypatch, capsys, tmp_path, canvas, comment="via Slack")
    assert rc == 1 and canvas.puts == 1 and canvas.comments == [] and canvas.attempt == 1
    assert "Unsure" in out and "comment" in out.split("Unsure")[1]


def test_an_earlier_copy_of_the_comment_doesnt_confirm_this_one(monkeypatch, capsys, tmp_path):
    canvas = _Canvas()
    canvas.comments = ["via Slack"]  # from an earlier run
    canvas.cut.add("comment_lost_before")
    rc, _, out = _run(monkeypatch, capsys, tmp_path, canvas, comment="via Slack")
    assert rc == 1 and canvas.comments == ["via Slack"] and "Unsure" in out


def test_a_submission_that_cant_be_read_first_submits_nothing(monkeypatch, capsys, tmp_path):
    canvas = _Canvas()
    canvas.fail.add("read")
    rc, calls, out = _run(monkeypatch, capsys, tmp_path, canvas)
    assert rc == 1 and canvas.slots == 0 and canvas.mutations == 0
    assert "Nothing was submitted" in out



def test_a_file_send_that_landed_before_its_reply_was_lost_submits_the_second_copy(
        monkeypatch, capsys, tmp_path):
    canvas = _Canvas()
    canvas.cut.add("file")
    rc, _, out = _run(monkeypatch, capsys, tmp_path, canvas)
    assert rc == 0 and canvas.files == 2 and canvas.attachments == [32] and canvas.attempt == 1


def test_a_submission_server_error_is_read_back(monkeypatch, capsys, tmp_path):
    canvas = _Canvas()
    canvas.fail.add("gql500")
    rc, _, out = _run(monkeypatch, capsys, tmp_path, canvas)
    assert rc == 0 and canvas.mutations == 1 and "confirmed by reading it back" in out


def test_a_submission_canvas_refuses_is_a_failure_not_unsure(monkeypatch, capsys, tmp_path):
    canvas = _Canvas()
    canvas.fail.add("gql_errors")
    rc, _, out = _run(monkeypatch, capsys, tmp_path, canvas)
    assert rc == 1 and "Unsure" not in out and "not allowed" in out


def test_a_refused_comment_doesnt_call_the_submission_failed(monkeypatch, capsys, tmp_path):
    """The submission went through: telling the instructor to submit again would
    make a second attempt."""
    canvas = _Canvas()
    canvas.fail.add("comment403")
    rc, _, out = _run(monkeypatch, capsys, tmp_path, canvas, comment="via Slack")
    assert rc == 1 and canvas.attempt == 1
    assert "Submission failed" not in out and "submit manually" not in out
    assert "comment wasn't added" in out


def test_an_assignment_read_that_gives_up_submits_nothing(monkeypatch, capsys, tmp_path):
    canvas = _Canvas()
    canvas.drop.add("assignment")
    rc, _, out = _run(monkeypatch, capsys, tmp_path, canvas)
    assert rc == 1 and canvas.slots == 0 and "Nothing was submitted" in out

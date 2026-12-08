"""Tests — a file upload survives a dropped connection during the file send (#445).

The file send is step 2 of a Canvas upload. Before, it was sent once with no
retry: a dropped connection lost the upload, and a plain retry would have sent a
used-up file handle (an empty or partial file). Now each attempt asks Canvas for
a new upload slot and reopens the file, so every attempt sends the whole file.
The slot is asked for with on_duplicate=overwrite, so a send that had already
landed is replaced, not doubled. Sleeps are recorded, not taken.
"""
import sys
from pathlib import Path

import pytest
import requests

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import _canvas_retry as cr  # noqa: E402


class _Resp:
    def __init__(self, status, body=None, headers=None):
        self.status_code, self.headers = status, headers or {}
        self._body = body or {}
        self.text = "x" if body else ""
        self.history, self.url = [], "https://x/confirm"

    def json(self):
        return self._body


class _Client:
    """A stand-in for `requests`: POSTs to the slot URL hand out slots; POSTs to
    an upload URL read the file and return or raise each outcome in turn."""
    exceptions = requests.exceptions

    def __init__(self, outcomes):
        self.outcomes, self.slots, self.sent, self.slot_asks = list(outcomes), 0, [], []

    def post(self, url, **kw):
        if "files" not in kw:                         # step 1: the slot
            self.slots += 1
            self.slot_asks.append(kw.get("json") or kw.get("data"))
            return _Resp(200, {"upload_url": f"https://up/{self.slots}",
                               "upload_params": {"slot": self.slots}})
        name, fh, _ = kw["files"]["file"]
        self.sent.append((url, kw["data"]["slot"], fh.read()))
        o = self.outcomes.pop(0)
        if isinstance(o, Exception):
            raise o
        return o

    def get(self, url, **kw):
        return _Resp(200, {"id": 99, "url": "https://x/files/99"})


def _start(client):
    def start():
        r = client.post("https://x/api/v1/courses/1/files", json={"on_duplicate": "overwrite"})
        d = r.json()
        return d["upload_url"], d["upload_params"]
    return start


@pytest.fixture
def doc(tmp_path):
    p = tmp_path / "syllabus.pdf"
    p.write_bytes(b"%PDF-1.4 the whole file")
    return p


def test_a_dropped_send_starts_again_from_a_new_slot_with_the_whole_file(doc):
    c = _Client([requests.exceptions.ConnectionError("Connection aborted."), _Resp(201, {"id": 7})])
    waits = []
    r = cr.send_file(_start(c), doc, doc.name, "application/pdf", client=c, sleep=waits.append)
    assert r.status_code == 201 and waits == [2]
    # two slots, and each send carried the whole file (not a used-up handle)
    assert [(u, s) for u, s, _ in c.sent] == [("https://up/1", 1), ("https://up/2", 2)]
    assert all(body == b"%PDF-1.4 the whole file" for _, _, body in c.sent)


def test_a_cut_reply_and_a_busy_answer_are_retried(doc):
    c = _Client([requests.exceptions.ChunkedEncodingError("cut"), _Resp(503),
                 _Resp(429, headers={"Retry-After": "7"}), _Resp(201, {"id": 7})])
    waits = []
    r = cr.send_file(_start(c), doc, doc.name, "application/pdf", client=c, sleep=waits.append)
    assert r.status_code == 201 and waits == [2, 5, 7] and c.slots == 4


def test_a_refusal_is_returned_not_retried(doc):
    c = _Client([_Resp(400, {"message": "bad"})])
    r = cr.send_file(_start(c), doc, doc.name, "application/pdf", client=c, sleep=lambda s: None)
    assert r.status_code == 400 and c.slots == 1


def test_it_gives_up_after_four_attempts(doc, capsys):
    c = _Client([requests.exceptions.ConnectionError("Connection aborted.")] * 4)
    with pytest.raises(requests.exceptions.ConnectionError):
        cr.send_file(_start(c), doc, doc.name, "application/pdf", client=c, sleep=lambda s: None)
    assert c.slots == 4
    err = capsys.readouterr().err
    assert "while sending syllabus.pdf" in err and "attempt 4 of 4" in err


def test_canvas_sync_upload_survives_a_dropped_send(doc, monkeypatch):
    import canvas_sync
    c = _Client([requests.exceptions.ConnectionError("Connection aborted."), _Resp(201, {"id": 7, "url": "u"})])
    monkeypatch.setattr(canvas_sync, "requests", c)
    monkeypatch.setattr(cr.time, "sleep", lambda s: None)
    meta = canvas_sync._upload_file_to_canvas(doc, "course_assets", "1")
    assert meta["canvas_file_id"] == 7 and c.slots == 2
    # a resend is safe only because every slot asks Canvas to overwrite
    assert all(a["on_duplicate"] == "overwrite" for a in c.slot_asks)
    assert all(body == b"%PDF-1.4 the whole file" for _, _, body in c.sent)


def test_sync_to_new_upload_survives_a_dropped_send(doc, monkeypatch):
    import sync_to_new
    c = _Client([requests.exceptions.ConnectionError("Connection aborted."), _Resp(201, {"id": 7})])
    monkeypatch.setattr(sync_to_new, "requests", c)
    monkeypatch.setattr(cr.time, "sleep", lambda s: None)
    f = sync_to_new.upload_file_local("https://x", "1", doc, doc.name, "tok")
    assert f == {"id": 7} and c.slots == 2
    assert all(a["on_duplicate"] == "overwrite" for a in c.slot_asks)
    assert all(body == b"%PDF-1.4 the whole file" for _, _, body in c.sent)


def test_canvas_sync_says_not_done_and_safe_to_repeat_when_canvas_never_answers(doc, monkeypatch, capsys):
    import canvas_sync
    c = _Client([requests.exceptions.ConnectionError("Connection aborted.")] * 4)
    monkeypatch.setattr(canvas_sync, "requests", c)
    monkeypatch.setattr(cr.time, "sleep", lambda s: None)
    monkeypatch.setattr(canvas_sync, "_load_index", lambda: {})
    monkeypatch.setattr(canvas_sync, "_save_index", lambda i: None)
    canvas_sync.cmd_upload(str(doc))
    out = capsys.readouterr().out
    assert "Not done: syllabus.pdf" in out and "running the upload again is safe" in out
    assert "0 uploaded, 1 failed" in out


def test_canvas_sync_says_not_done_when_canvas_stays_busy(doc, monkeypatch, capsys):
    import canvas_sync
    c = _Client([_Resp(502)] * 4)
    monkeypatch.setattr(canvas_sync, "requests", c)
    monkeypatch.setattr(cr.time, "sleep", lambda s: None)
    monkeypatch.setattr(canvas_sync, "_load_index", lambda: {})
    monkeypatch.setattr(canvas_sync, "_save_index", lambda i: None)
    canvas_sync.cmd_upload(str(doc))
    assert "Not done: syllabus.pdf" in capsys.readouterr().out


def test_a_slow_down_403_on_the_send_is_retried_from_a_new_slot(doc, capsys):
    """#574: Canvas's throttle answers 403 (Rate Limit Exceeded) by default."""
    slow = _Resp(403)
    slow.text = "403 Forbidden (Rate Limit Exceeded)\n"
    c = _Client([slow, _Resp(201, {"id": 7})])
    waits = []
    r = cr.send_file(_start(c), doc, doc.name, "application/pdf", client=c, sleep=waits.append)
    assert r.status_code == 201 and waits == [2] and c.slots == 2
    assert "asked to slow down (HTTP 403) while receiving syllabus.pdf" in capsys.readouterr().err

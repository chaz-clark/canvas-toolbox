"""A report that couldn't be sent is kept, and a later session sends it (#978)."""
import json
import os
import sys
import time
from pathlib import Path

import pytest
import requests

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
import _saved_reports as sr  # noqa: E402
import cb_report_bug as crb  # noqa: E402
import update_reminder as ur  # noqa: E402

NO_WIFI = requests.ConnectionError("Max retries: NewConnectionError('failed')")
DROPPED = requests.ReadTimeout("no answer")
FILED = (200, {"url": "https://example.com/7", "number": 7})


@pytest.fixture
def service(tmp_path, monkeypatch):
    """The report service: answers with .says; .got is what it was sent."""
    monkeypatch.chdir(tmp_path)

    class Service:
        says: object = FILED
        got: list = []
    Service.got = []

    def post(endpoint, payload, timeout=30):
        Service.got.append(payload)
        if isinstance(Service.says, Exception):
            raise Service.says
        return Service.says
    monkeypatch.setattr(crb, "_post_to_worker", post)
    return Service


def _report(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["cb_report_bug.py", *(args or ("--title", "bug: fake", "--body", "It broke (fake)"))])
    return crb.main()


@pytest.mark.parametrize("says", [(429, {"error": "max 5"}), (503, {}), NO_WIFI], ids=["busy", "down", "no connection"])
def test_a_later_session_sends_it_and_says_its_number(service, monkeypatch, capsys, says):
    service.says = says
    assert _report(monkeypatch) == 2
    assert capsys.readouterr().err.strip().endswith("goes by itself at the start of a later session.")
    ur.main(["--session-start"])
    assert "sent" not in capsys.readouterr().out and len(sr.waiting()) == 1  # still busy: kept
    service.says = FILED
    ur.main(["--session-start"])
    assert '"bug: fake" is #7.' in capsys.readouterr().out
    assert service.got[-1] == service.got[0] and not sr.waiting()
    ur.main(["--session-start"])
    assert len(service.got) == 3  # never twice


@pytest.mark.parametrize("why", ["dropped", "old", "refused", "server error"])
def test_one_that_may_have_arrived_or_is_old_is_asked_about(service, monkeypatch, capsys, why):
    service.says = {"dropped": DROPPED, "server error": (502, {})}.get(why, (429, {}))
    _report(monkeypatch)
    if why == "old":
        path, report = sr.waiting()[0]
        path.write_text(json.dumps({**report, "kept": time.time() - 15 * 86400}))
    if why == "refused":
        service.says = (400, {"error": "no"})
        ur.main(["--session-start"])
    service.says, sent = FILED, len(service.got)
    ur.main(["--session-start"])
    says = {"old": "hasn't gone in 14 days", "refused": "was refused"}.get(why, "may have arrived already")
    out = capsys.readouterr().out
    assert f'"bug: fake" {says}' in out and "drop it?" in out and len(service.got) == sent
    assert _report(monkeypatch, "--send-saved") == 0
    assert "#7" in capsys.readouterr().out and not sr.waiting()


def test_dropping_deletes_it_unsent(service, monkeypatch, capsys):
    service.says = DROPPED
    _report(monkeypatch)
    assert _report(monkeypatch, "--drop-saved") == 0
    assert not sr.waiting() and len(service.got) == 1


def test_only_the_cleaned_text_is_saved(service, monkeypatch):
    service.says = (429, {})
    _report(monkeypatch, "--title", "bug: fake", "--body", "Mail fake.student@example.com")
    assert "fake.student" not in next(sr.FOLDER.glob("*.json")).read_text()


def test_two_sessions_never_send_the_same_report(service, monkeypatch, capsys):
    service.says = (429, {})
    _report(monkeypatch)
    post = crb._post_to_worker

    def another_session_starts(*a):
        monkeypatch.setattr(crb, "_post_to_worker", post)
        service.says = FILED
        assert sr.send() == []  # it finds nothing to send
        return post(*a)
    monkeypatch.setattr(crb, "_post_to_worker", another_session_starts)
    assert len(sr.send()) == 1 and len(service.got) == 2 and not list(sr.FOLDER.iterdir())


def test_one_left_halfway_is_asked_about(service, monkeypatch):
    service.says = (429, {})
    _report(monkeypatch)
    path = sr.waiting()[0][0]
    path = path.rename(path.with_name(path.name + ".sending"))
    assert sr.waiting() == []
    os.utime(path, (1, 1))
    assert sr.reason(sr.waiting()[0][1]) == "may have arrived already" and sr.send() == []
    assert _report(monkeypatch, "--send-saved", "--dry-run") == 0 and len(service.got) == 1

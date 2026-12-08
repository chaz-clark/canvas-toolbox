"""Tests — secrets are removed before a bug report or share leaves the machine (#462).

cb_report_bug (and cb-share, the same tool) scrubbed names, emails and paths but not
a Canvas token, an Authorization header or an API key, so one pasted into a report
or caught in an attached log would reach a public issue. Every fake token below is
built at runtime, so this file never holds a string a secret scanner would flag.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))
import _secret_scan as ss  # noqa: E402
import cb_report_bug as crb  # noqa: E402

FAKE = "Fk" * 32                                    # 64 visibly fake characters
CANVAS = "1234" + "~" + FAKE
SAMPLES = {
    "Canvas token": f"my token is {CANVAS} ok",
    "Bearer value": "Authorization: Bearer " + "fakeFAKE" * 5,
    "GitHub token": "gh" + "p_" + "F" * 36,
    "AWS key": "AK" + "IA" + "FAKEFAKEFAKEFAKE",
    "Anthropic key": "sk-" + "ant-" + "fake" * 10,
    "OpenAI key": "sk-" + "proj-" + "Fake1" * 8,
    "Google key": "AI" + "za" + "F" * 35,
    "token assignment": "CANVAS_API_TOKEN=" + FAKE,
    "quoted secret": 'api_key = "' + "Fake1" * 4 + '"',
    "JSON key": '{"access_token": "' + "Fake1" * 6 + '"}',
    "Python dict": "{'CANVAS_API_TOKEN': '" + "Fake1" * 6 + "'}",
    "short Canvas token": "x" + "12" + "~" + "Fk" * 15,
    "Authorization Token": "Authorization: Token " + "fakeFAKE1" * 2,
    "Authorization Basic": "authorization: basic " + "ZmFrZTpmYWtl" * 2,
    "private key": "-----BEGIN " + "RSA PRIVATE KEY-----\n" + "Fk" * 30 + "\n-----END RSA PRIVATE KEY-----",
}


@pytest.mark.parametrize("kind,text", SAMPLES.items())
def test_each_kind_is_found_and_removed(kind, text):
    clean, found = ss.redact_secrets(text)
    assert found, kind
    assert ss.find_secrets(clean) == []
    for piece in (FAKE, "FAKEFAKEFAKEFAKE", "F" * 35, "fake" * 10, "fakeFAKE" * 5, "Fake1" * 4, "Fake1" * 8,
                  "Fk" * 15, "fakeFAKE1", "ZmFrZTpmYWtl", "Fk" * 30):
        if piece in text:
            assert piece not in clean, kind


@pytest.mark.parametrize("text", [
    "grader_push --update failed with HTTP 403 on assignment 17870099; "
    "the token check said Invalid access token. See sk-learn docs. ~/course",
    "max_tokens=1000000000 and input_tokens: 12345678",
    "token: expired, please refresh. password: incorrect",
    "TOKENIZER_PATH=/opt/models/tok",
    "    token = get_token(course_id)",
    "CANVAS_API_TOKEN=your_token_here",
    "sk-learnsomethinglongaboutmachinelearningtoday",
    "commit 3f9a1c2b7d4e5f60718293a4b5c6d7e8f9012345, uuid 123e4567-e89b-12d3-a456-426614174000",
    "payload: eyJhbGciOiJIUzI1NiJ9 in a base64 trace",
])
def test_ordinary_text_is_left_alone_and_sent(text):
    assert ss.redact_secrets(text) == (text, [])
    assert ss.find_secrets(text) == []


def test_the_final_check_catches_what_the_redactor_doesnt_know():
    # Shapes the redactor has no rule for are still stopped by the independent check.
    for text in ("my key 99~" + "Fk" * 9 + "!!", "auth secret " + "Fk1" * 10,
                 "Basic " + "fakefake"):
        assert ss.find_secrets(text), text


def test_found_names_the_kind_never_the_value():
    _, found = ss.redact_secrets(SAMPLES["Canvas token"])
    assert found == ["Canvas token"] and FAKE not in " ".join(found)


# --- cb_report_bug -----------------------------------------------------------

def _run(monkeypatch, capsys, *argv):
    sent = []
    monkeypatch.setattr(crb, "_post_to_worker",
                        lambda ep, payload: sent.append(payload) or (201, {"url": "u", "number": 1}))
    monkeypatch.setattr(crb, "_load_local_roster", lambda: [])
    monkeypatch.setattr(sys, "argv", ["cb_report_bug.py", *argv])
    rc = crb.main()
    cap = capsys.readouterr()
    return rc, sent, cap.out + cap.err


def test_a_report_with_a_token_is_sent_without_it_and_says_to_revoke(monkeypatch, capsys):
    rc, sent, out = _run(monkeypatch, capsys, "--title", "bug: x", "--body",
                         f"it failed; my .env has CANVAS_API_TOKEN={FAKE}")
    assert rc == 0 and len(sent) == 1
    assert FAKE not in str(sent[0]) and FAKE not in out
    assert "revoke" in out.lower()


def test_a_token_in_the_title_is_removed_too(monkeypatch, capsys):
    rc, sent, out = _run(monkeypatch, capsys, "--title", f"bug: {CANVAS}", "--body", "x")
    assert rc == 0 and FAKE not in str(sent[0])


def test_a_token_in_an_attached_log_is_removed(monkeypatch, capsys, tmp_path):
    log = tmp_path / "run.log"
    log.write_text("starting\nAuthorization: Bearer " + FAKE + "\ndone\n")
    rc, sent, out = _run(monkeypatch, capsys, "--title", "bug: x", "--body", "see log",
                         "--from", str(log))
    assert rc == 0 and FAKE not in str(sent[0])


def test_a_comment_on_an_issue_is_scrubbed_too(monkeypatch, capsys):
    rc, sent, out = _run(monkeypatch, capsys, "--issue", "7", "--body", f"again: {CANVAS}")
    assert rc == 0 and FAKE not in str(sent[0]) and sent[0]["issue"] == 7


def test_text_typed_in_the_editor_is_scrubbed_too(monkeypatch, capsys):
    monkeypatch.setattr(crb, "_open_in_editor", lambda: f"typed: {CANVAS}")
    rc, sent, out = _run(monkeypatch, capsys, "--title", "bug: x")
    assert rc == 0 and FAKE not in str(sent[0])


def test_the_cleaned_report_is_shown_before_it_is_sent(monkeypatch, capsys):
    rc, sent, out = _run(monkeypatch, capsys, "--title", "bug: x", "--body", f"token {CANVAS}")
    assert "[REDACTED-CREDENTIAL]" in out and out.index("[REDACTED-CREDENTIAL]") < out.index("filed")


def test_in_a_terminal_a_no_sends_nothing(monkeypatch, capsys):
    monkeypatch.setattr(crb.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda prompt="": "n")
    rc, sent, out = _run(monkeypatch, capsys, "--title", "bug: x", "--body", "plain")
    assert rc == 1 and sent == []


def test_a_placeholder_is_not_called_a_credential(monkeypatch, capsys):
    rc, sent, out = _run(monkeypatch, capsys, "--title", "bug: x", "--body",
                         "my .env says CANVAS_API_TOKEN=your_token_here")
    assert rc == 0 and "revoke" not in out.lower()


def test_the_dry_run_preview_shows_no_token(monkeypatch, capsys):
    rc, sent, out = _run(monkeypatch, capsys, "--dry-run", "--title", "bug: x", "--body",
                         f"token {CANVAS}")
    assert rc == 0 and sent == [] and FAKE not in out and "[REDACTED-CREDENTIAL]" in out


def test_anything_still_looking_like_a_secret_blocks_the_send(monkeypatch, capsys):
    # A belt-and-braces stop: if the scrub ever misses one, nothing is sent.
    monkeypatch.setattr(crb, "redact_secrets", lambda text: (text, []))
    rc, sent, out = _run(monkeypatch, capsys, "--title", "bug: x", "--body", f"token {CANVAS}")
    assert rc == 2 and sent == [] and FAKE not in out

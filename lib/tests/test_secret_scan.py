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
    "OpenAI key": "sk-" + "proj-" + "fake" * 10,
    "Google key": "AI" + "za" + "F" * 35,
    "token assignment": "CANVAS_API_TOKEN=" + FAKE,
    "quoted secret": 'api_key = "' + "fake" * 4 + '"',
}


@pytest.mark.parametrize("kind,text", SAMPLES.items())
def test_each_kind_is_found_and_removed(kind, text):
    clean, found = ss.redact_secrets(text)
    assert found, kind
    assert ss.find_secrets(clean) == []
    for piece in (FAKE, "FAKEFAKEFAKEFAKE", "F" * 35, "fake" * 10, "fakeFAKE" * 5, "fake" * 4):
        if piece in text:
            assert piece not in clean, kind


def test_ordinary_text_is_left_alone():
    text = ("grader_push --update failed with HTTP 403 on assignment 17870099; "
            "the token check said Invalid access token. See sk-learn docs. ~/course")
    assert ss.redact_secrets(text) == (text, [])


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


def test_the_dry_run_preview_shows_no_token(monkeypatch, capsys):
    rc, sent, out = _run(monkeypatch, capsys, "--dry-run", "--title", "bug: x", "--body",
                         f"token {CANVAS}")
    assert rc == 0 and sent == [] and FAKE not in out and "[REDACTED-SECRET]" in out


def test_anything_still_looking_like_a_secret_blocks_the_send(monkeypatch, capsys):
    # A belt-and-braces stop: if the scrub ever misses one, nothing is sent.
    monkeypatch.setattr(crb, "redact_secrets", lambda text: (text, []))
    rc, sent, out = _run(monkeypatch, capsys, "--title", "bug: x", "--body", f"token {CANVAS}")
    assert rc == 2 and sent == [] and FAKE not in out

"""Unit tests — cb_report_bug.py comment mode (#275).

The safety property lives server-side (the worker only accepts an issue number it
filed itself — see edge-infra/workers/bug-intake-worker). What the client must get
right: never send a title alongside an issue number, route to the right endpoint,
and surface the worker's refusal reasons (403 unknown issue, 503 no registry)
clearly instead of a generic "rejected".
"""
import sys
from pathlib import Path

import pytest

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import cb_report_bug as crb  # noqa: E402
from cb_report_bug import _bug_payload, _comment_payload  # noqa: E402


# --- payload shape -----------------------------------------------------------

def test_bug_payload_has_a_title_comment_payload_does_not():
    bug = _bug_payload("t", "b")
    comment = _comment_payload(5, "b")
    assert "title" in bug and "issue" not in bug
    assert "issue" in comment and "title" not in comment
    assert comment["issue"] == 5


def test_both_payloads_carry_version_and_user_agent():
    for p in (_bug_payload("t", "b"), _comment_payload(5, "b")):
        assert p["toolkit_version"] == crb.__version__
        assert p["user_agent"] == crb._USER_AGENT


# --- main(): argument handling ------------------------------------------------

def _run(monkeypatch, capsys, argv):
    monkeypatch.setattr(sys, "argv", ["cb_report_bug.py", *argv])
    rc = crb.main()
    return rc, capsys.readouterr()


def test_issue_and_title_together_is_refused_before_any_network_call(monkeypatch, capsys):
    monkeypatch.setattr(crb, "_post_to_worker", lambda *a, **k: pytest.fail("must not POST"))
    rc, out = _run(monkeypatch, capsys, ["--issue", "5", "--title", "t", "--body", "b"])
    assert rc == 1 and "mutually exclusive" in out.err


def test_non_positive_issue_is_refused(monkeypatch, capsys):
    monkeypatch.setattr(crb, "_post_to_worker", lambda *a, **k: pytest.fail("must not POST"))
    for n in ("0", "-3"):
        rc, out = _run(monkeypatch, capsys, ["--issue", n, "--body", "b"])
        assert rc == 1 and "positive issue number" in out.err


def test_comment_mode_never_prompts_for_a_title(monkeypatch, capsys):
    """No --title, no stdin available for input() — must not hang or prompt."""
    monkeypatch.setattr(crb, "_post_to_worker", lambda *a, **k: (200, {"url": "https://x/c", "id": 1}))
    rc, _ = _run(monkeypatch, capsys, ["--issue", "5", "--body", "more detail"])
    assert rc == 0


def test_dry_run_comment_shows_issue_number_not_title(monkeypatch, capsys):
    rc, out = _run(monkeypatch, capsys, ["--dry-run", "--issue", "5", "--body", "b"])
    assert rc == 0 and "issue: #5" in out.out and "title:" not in out.out


def test_dry_run_bug_mode_unchanged(monkeypatch, capsys):
    rc, out = _run(monkeypatch, capsys, ["--dry-run", "--title", "t", "--body", "b"])
    assert rc == 0 and "title: t" in out.out


def test_comment_mode_posts_to_the_comment_endpoint_by_default(monkeypatch, capsys):
    seen = {}
    monkeypatch.setattr(crb, "_post_to_worker",
                        lambda endpoint, payload: (seen.setdefault("endpoint", endpoint),
                                                   (200, {"url": "https://x/c", "id": 1}))[1])
    _run(monkeypatch, capsys, ["--issue", "5", "--body", "b"])
    assert seen["endpoint"] == crb._COMMENT_ENDPOINT


def test_bug_mode_still_posts_to_the_bug_endpoint(monkeypatch, capsys):
    seen = {}
    monkeypatch.setattr(crb, "_post_to_worker",
                        lambda endpoint, payload: (seen.setdefault("endpoint", endpoint),
                                                   (200, {"url": "https://x/i", "number": 9}))[1])
    _run(monkeypatch, capsys, ["--title", "t", "--body", "b"])
    assert seen["endpoint"] == crb._ENDPOINT


def test_endpoint_override_applies_to_whichever_mode_is_selected(monkeypatch, capsys):
    seen = {}
    monkeypatch.setattr(crb, "_post_to_worker",
                        lambda endpoint, payload: (seen.setdefault("endpoint", endpoint),
                                                   (200, {"url": "https://x/c", "id": 1}))[1])
    _run(monkeypatch, capsys, ["--issue", "5", "--body", "b", "--endpoint", "https://dev/comment"])
    assert seen["endpoint"] == "https://dev/comment"


def test_403_on_an_unfiled_issue_gets_a_clear_explanation(monkeypatch, capsys):
    monkeypatch.setattr(crb, "_post_to_worker",
                        lambda *a, **k: (403, {"error": "issue_not_filed_by_worker"}))
    rc, out = _run(monkeypatch, capsys, ["--issue", "999999", "--body", "b"])
    assert rc == 2 and "was not filed through this tool" in out.err


def test_503_when_worker_has_no_registry(monkeypatch, capsys):
    monkeypatch.setattr(crb, "_post_to_worker",
                        lambda *a, **k: (503, {"error": "comment_registry_unavailable"}))
    rc, out = _run(monkeypatch, capsys, ["--issue", "5", "--body", "b"])
    assert rc == 2 and "not ready to accept comments" in out.err


def test_successful_comment_prints_the_comment_url_not_an_issue_number(monkeypatch, capsys):
    monkeypatch.setattr(crb, "_post_to_worker",
                        lambda *a, **k: (200, {"url": "https://x/issues/5#issuecomment-1", "id": 1}))
    rc, out = _run(monkeypatch, capsys, ["--issue", "5", "--body", "b"])
    assert rc == 0 and "comment posted:" in out.out and "issuecomment" in out.out


# --- anonymous reporter ID ----------------------------------------------------

def test_reporter_id_is_stable_across_calls_and_not_the_raw_uuid(tmp_path, monkeypatch):
    f = tmp_path / ".canvas" / "reporter_id"
    monkeypatch.setattr(crb, "_REPORTER_ID_FILE", f)
    first = crb._reporter_id()
    assert first == crb._reporter_id()
    assert len(first) == 8 and first != "unavailable"
    assert first not in f.read_text(encoding="utf-8")


def test_reporter_id_differs_per_install_and_resets_when_file_deleted(tmp_path, monkeypatch):
    f = tmp_path / "reporter_id"
    monkeypatch.setattr(crb, "_REPORTER_ID_FILE", f)
    first = crb._reporter_id()
    f.unlink()
    assert crb._reporter_id() != first


def test_reporter_id_degrades_when_home_is_unwritable(tmp_path, monkeypatch):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    monkeypatch.setattr(crb, "_REPORTER_ID_FILE", blocker / "sub" / "reporter_id")
    assert crb._reporter_id() == "unavailable"


def test_rendered_body_includes_reporter_line(tmp_path, monkeypatch):
    monkeypatch.setattr(crb, "_REPORTER_ID_FILE", tmp_path / "reporter_id")
    ns = type("A", (), {"from_log": None})()
    body = crb._render_body("desc", crb._bundle_context(ns, ""))
    assert f"reporter: `{crb._reporter_id()}`" in body


@pytest.mark.parametrize("raw", [
    r"C:\Users\travis040fm\Documents\GitHub\course",
    "c:/users/travis040fm/Documents/GitHub/course",
])
def test_windows_home_is_redacted_even_when_getuser_differs(raw):
    out = crb._sanitize_path(raw, "CodexSandboxOffline")
    assert "travis040fm" not in out
    assert out.startswith("~")


@pytest.mark.parametrize("raw,expected", [
    ("~", "~"),
    ("~/OneDrive - BYU-Idaho/Desktop/AI and Canvas", "~/\u2026"),
    ("/srv/courses/ds460", "(outside home directory)"),
])
def test_summarize_cwd_drops_folder_names(raw, expected):
    assert crb._summarize_cwd(raw) == expected


def test_scrub_body_strips_colour_codes_before_names():
    # A pasted traceback's colour code ends in a letter that hid the name from the
    # match (BYU-315). The body goes to a public issue, so it must be stripped first.
    body = "Error: \x1b[0;31mZelda Quixotic\x1b[0m failed at C:\\Users\\Zelda Quixotic\\hw.py"
    text, n = crb._scrub_body(body, ["Zelda Quixotic"])
    assert "zelda" not in text.lower() and "quixotic" not in text.lower()
    assert "\x1b" not in text
    assert n >= 1

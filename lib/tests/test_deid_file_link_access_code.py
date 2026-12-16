"""A file link's access code (verifier) never reaches a de-identified copy, and the
name check flags a copy made before the toolkit removed it, so the recheck redoes it."""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import grader_deidentify_comments as dcom  # noqa: E402
import grader_deidentify_databricks as ddb  # noqa: E402
import grader_deidentify_docx as ddocx  # noqa: E402
import grader_deidentify_jupyter as djup  # noqa: E402
import grader_deidentify_pdf as dpdf  # noqa: E402
import grader_deidentify_xlsx as dxlsx  # noqa: E402
import grader_deidentify_text as dtext  # noqa: E402
import grader_name_leak_check as lc  # noqa: E402

LINK = ('<a href="https://canvas.example.edu/users/42/files/7/preview?verifier=AbC123xyz&amp;'
        'wrap=1">plot</a> and <img src="/users/42/files/8/download?sf_verifier=Zz9.Qq">')
CODES = ("AbC123xyz", "Zz9.Qq")


def test_the_shared_link_step_removes_only_the_code():
    out, n = ddb.redact_handle_urls(LINK)
    assert n == 2 and not any(c in out for c in CODES)
    assert "/users/42/files/7/preview?verifier=[REDACTED]&amp;wrap=1" in out
    amp, _ = ddb.redact_handle_urls("x?a=1&amp;verifier=SECRET9 y")
    assert "SECRET9" not in amp


def test_each_scrub_removes_it():
    assert not any(c in dtext.scrub(LINK, [])[0] for c in CODES)
    assert not any(c in dcom.scrub_comment(LINK, [])[0] for c in CODES)
    assert not any(c in ddb.scrub(LINK, [])[0] for c in CODES)
    for out in (ddocx.scrub(LINK, [], [])[0], dpdf.scrub(LINK, [])[0],
                dxlsx.scrub(repr(LINK), [])[0], djup.scrub(LINK, [])[0]):
        assert not any(c in out for c in CODES)


def test_the_other_forms_a_code_takes():
    for text in ("preview?\nverifier=FAKEWRAP1", "x&amp;\nverifier=FAKEWRAP1",
                 '"url": "/files/1?a=1\\u0026verifier=FAKEWRAP1"',
                 "return_to=%2Ffiles%2F1%3Fverifier%3DFAKEWRAP1", "x&#38;verifier=FAKEWRAP1",
                 "x&#x26;verifier=FAKEWRAP1", "x&amp;amp;verifier=FAKEWRAP1",
                 "[plot](/files/1?verifier=FAKEWRAP1)"):
        out, n = ddb.redact_handle_urls(text)
        assert "FAKEWRAP1" not in out and n == 1, text
    assert ddb.redact_handle_urls("[plot](/files/1?verifier=FAKEWRAP1)")[0].endswith(")")
    for near_marker in ("removed_abc9", "removed.x", "[REDACTED]extra"):
        assert ddb.VERIFIER_RE.search(f"?verifier={near_marker}"), near_marker


def test_every_deidentifier_runs_the_shared_link_step():
    tools = Path(__file__).resolve().parents[1] / "tools"
    for name in ("comments", "databricks", "docx", "jupyter", "pdf", "text", "xlsx"):
        src = (tools / f"grader_deidentify_{name}.py").read_text(encoding="utf-8")
        assert "redact_handle_urls(" in src, name


def test_an_old_copy_holding_a_code_is_flagged_for_a_redo(tmp_path):
    cd = tmp_path / "lab1"
    (cd / "submissions_deid").mkdir(parents=True)
    (cd / ".keymap.json").write_text(json.dumps({"map": {"LAB-A1B2C3": "a1_900001.txt"}}))
    (cd / "submissions_deid" / "LAB-A1B2C3.md").write_text(LINK)
    said: list[str] = []
    kinds: dict[str, str] = {}
    lc.scan({"LAB-A1B2C3": "a1_900001.txt"}, cd / "submissions_deid", [], set(lc.DEFAULT_STOP),
            say=said.append, kinds=kinds)
    assert kinds == {"LAB-A1B2C3": "url"}
    assert "access code" in said[0] and not any(c in said[0] for c in CODES)
    assert lc.flagged_keys(cd)[0] == {"LAB-A1B2C3"}


def test_a_copy_already_cleaned_is_not_flagged(tmp_path):
    """The replacement isn't matched again: a clean copy (this scrub's, or a quiz page
    from 2.42.8 on) passes the name check, and a second pass changes nothing."""
    clean = dtext.scrub(LINK, [])[0]
    assert ddb.redact_handle_urls(clean) == (clean, 0)
    quiz = "see /courses/5/files/9/download?verifier=removed&wrap=1"
    assert not ddb.VERIFIER_RE.search(quiz)
    assert ddb.VERIFIER_RE.search("?verifier=removedX9")       # a real code that starts so
    for text in (clean, quiz):
        kinds: dict[str, str] = {}
        (tmp_path / "LAB-A1B2C3.md").write_text(text)
        c = lc.scan({"LAB-A1B2C3": "a1_900001.txt"}, tmp_path, [], set(lc.DEFAULT_STOP),
                    say=lambda *a: None, kinds=kinds)
        assert kinds == {} and c["url"] == 0


def test_a_greeting_word_does_not_hide_a_code_from_the_redo(tmp_path):
    (tmp_path / "LAB-A1B2C3.md").write_text("Dear Zorblax (fake name),\n" + LINK)
    kinds: dict[str, str] = {}
    lc.scan({"LAB-A1B2C3": "a1_900001.txt"}, tmp_path, [], set(lc.DEFAULT_STOP),
            say=lambda *a: None, kinds=kinds)
    assert kinds == {"LAB-A1B2C3": "url"}

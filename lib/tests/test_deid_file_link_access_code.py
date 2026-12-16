"""A file link's access code (verifier) never reaches a de-identified copy, and the
name check flags a copy made before the toolkit removed it, so the recheck redoes it."""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import grader_deidentify_comments as dcom  # noqa: E402
import grader_deidentify_databricks as ddb  # noqa: E402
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

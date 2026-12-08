"""A student's OS username in a file path is removed on every OS (BYU-254).

As an instructor, I want student file paths from any OS to have the username
removed before AI grading, so that a student's login name never reaches the model.

USERPATH_RE (grader_deidentify_databricks) was case-sensitive and Mac-only:
lowercase /users (a real path on case-insensitive APFS), Windows C:\\Users and
Linux /home paths passed through unchanged. Every scrubber imports the one regex,
so each is checked here.
"""
import sys
from pathlib import Path

import pytest

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import cb_report_bug as crb  # noqa: E402
import grader_deidentify_comments as gdc  # noqa: E402
import grader_deidentify_databricks as gdd  # noqa: E402
import grader_deidentify_docx as gdo  # noqa: E402
import grader_deidentify_jupyter as gdj  # noqa: E402
import grader_deidentify_pdf as gdp  # noqa: E402
import grader_deidentify_text as gdt  # noqa: E402
import grader_deidentify_xlsx as gdx  # noqa: E402
import grader_prep_answer_key as gpa  # noqa: E402

SCRUBBERS = {
    "text": lambda s: gdt.scrub(s, []),
    "xlsx": lambda s: gdx.scrub(s, []),
    "databricks": lambda s: gdd.scrub(s, []),
    "jupyter": lambda s: gdj.scrub(s, []),
    "pdf": lambda s: gdp.scrub(s, []),
    "docx": lambda s: gdo.scrub(s, [], []),
    "comments": lambda s: gdc.scrub_comment(s, []),
    "answer_key": gpa.scrub_secrets,
}

USER = "jdoe123"  # visibly fake


@pytest.fixture(params=sorted(SCRUBBERS), ids=sorted(SCRUBBERS))
def scrub(request):
    return SCRUBBERS[request.param]


@pytest.mark.parametrize("text,expected", [
    (f"/Users/{USER}/x", "[REDACTED]/x"),
    (f"/users/{USER}/x", "[REDACTED]/x"),
    (f"/USERS/{USER}/x", "[REDACTED]/x"),
    (f"/home/{USER}/x", "[REDACTED]/x"),
    (f"c:/users/{USER}/x", "[REDACTED]/x"),
    (f"C:\\Users\\{USER}\\x", "[REDACTED]\\x"),
    (f"D:\\users\\{USER}", "[REDACTED]"),
    # A Windows path inside a JSON string (notebook source) has doubled backslashes.
    (f'"C:\\\\Users\\\\{USER}\\\\data.csv"', '"[REDACTED]\\\\data.csv"'),
    (f"open('/home/{USER}')", "open('[REDACTED]')"),
    (f"cd /home/{USER} && ls", "cd [REDACTED] && ls"),
])
def test_userpath_every_os_redacted(scrub, text, expected):
    assert scrub(text) == (expected, 1)


@pytest.mark.parametrize("text", [
    "/Users/",            # no username segment
    "my_users/list.txt",  # 'users' as an ordinary folder name, not a home root
    "homework/a.py",
])
def test_userpath_leaves_non_home_paths(scrub, text):
    assert scrub(text) == (text, 0)


def test_report_bug_scrub_redacts_every_os(monkeypatch):
    monkeypatch.setattr(crb, "_local_user", lambda: "")
    for text in (f"/users/{USER}/x", f"C:\\Users\\{USER}\\x", f"/home/{USER}/x"):
        out, _ = crb._scrub_body(text, [])
        assert USER not in out, text
        assert "[REDACTED-PATH]" in out, text

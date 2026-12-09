"""A student's OS username in a file path is removed on every OS (BYU-254, BYU-352).

As an instructor, I want student file paths from any OS to have the username
removed before AI grading, so that a student's login name never reaches the model.

USERPATH_RE (grader_deidentify_databricks) matched /Users/ with a capital U only,
so a lowercase /users path (real on case-insensitive APFS) passed through unchanged;
Windows C:\\Users and Linux /home paths were already covered by #771. A Windows account folder is often
"<First> <Last>"; the whole folder name goes, not just the part before the space
(BYU-352). Every scrubber imports the one regex, so each is checked here.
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


SPACED = "Zelda Quixotic"  # visibly fake "<First> <Last>" Windows account folder


@pytest.mark.parametrize("text,expected", [
    (f"C:\\Users\\{SPACED}\\Documents\\a.csv", "[REDACTED]\\Documents\\a.csv"),
    (f"C:/Users/{SPACED}/Documents/a.csv", "[REDACTED]/Documents/a.csv"),
    # JSON-escaped, as in notebook source and metadata
    (f'"C:\\\\Users\\\\{SPACED}\\\\Documents\\\\a.csv"',
     '"[REDACTED]\\\\Documents\\\\a.csv"'),
], ids=["backslash", "forward-slash", "json-doubled"])
def test_windows_home_folder_with_a_space_redacted_in_full(scrub, text, expected):
    assert scrub(text) == (expected, 1)


def test_windows_home_folder_mid_sentence_over_redacts_up_to_64_characters(scrub):
    # The known trade-off (BYU-340, BYU-352): the account name may contain spaces, so a
    # path that ends at the account folder mid-sentence takes the following words, up
    # to the next separator or 64 characters. Losing prose is the safer mistake.
    text, n = scrub(f"I saved it in C:\\Users\\{SPACED} then wrote my analysis " + "word " * 20)
    assert "Zelda" not in text and "Quixotic" not in text
    assert n == 1
    assert "word word" in text  # capped: the rest of the paragraph survives


@pytest.mark.parametrize("text", [
    "/Users/",            # no username segment
    "my_users/list.txt",  # 'users' as an ordinary folder name, not a home root
    "homework/a.py",
    "see /Home/Index view",  # a web route; Linux /home is case-sensitive
])
def test_userpath_leaves_non_home_paths(scrub, text):
    assert scrub(text) == (text, 0)


def test_report_bug_scrub_redacts_every_os(monkeypatch):
    monkeypatch.setattr(crb, "_local_user", lambda: "")
    for text in (f"/users/{USER}/x", f"C:\\Users\\{USER}\\x", f"/home/{USER}/x"):
        out, _ = crb._scrub_body(text, [])
        assert USER not in out, text
        assert "[REDACTED-PATH]" in out, text

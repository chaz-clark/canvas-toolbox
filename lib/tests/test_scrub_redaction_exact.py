"""Exact-output tests for the de-identification scrub's non-name redaction paths.

Every grader de-identifier ends its scrub with the same sweep: secret prefixes,
secret assignments, userpaths and handle URLs (#396). Earlier tests only checked
that "REDACTED" appeared somewhere; these pin the exact replacement text and the
count, for each tool, so a regex change that half-redacts (leaves a tail, eats
neighbouring text, or stops counting) fails loudly. Raised as a nit on #760.

All credentials below are synthetic and assembled at runtime so no scanner sees a
credential-shaped literal in the source.
"""
import sys
from pathlib import Path

import pytest

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import grader_deidentify_comments as gdc  # noqa: E402
import grader_deidentify_databricks as gdd  # noqa: E402
import grader_deidentify_jupyter as gdj  # noqa: E402
import grader_deidentify_pdf as gdp  # noqa: E402
import grader_deidentify_text as gdt  # noqa: E402
import grader_deidentify_xlsx as gdx  # noqa: E402

SCRUBBERS = {
    "text": lambda s: gdt.scrub(s, []),
    "xlsx": lambda s: gdx.scrub(s, []),
    "databricks": lambda s: gdd.scrub(s, []),
    "jupyter": lambda s: gdj.scrub(s, []),
    "pdf": lambda s: gdp.scrub(s, []),
    "comments": lambda s: gdc.scrub_comment(s, []),
}

GH_PAT = "github_pat_" + "A1b2" * 10
GHP = "ghp_" + "Z9" * 18
AWS = "AKIA" + "ABCDEFGH23456789"
SLACK = "xoxb-" + "1234-5678-abcdEFGH"


@pytest.fixture(params=sorted(SCRUBBERS), ids=sorted(SCRUBBERS))
def scrub(request):
    return SCRUBBERS[request.param]


# --- secret prefix ----------------------------------------------------------

@pytest.mark.parametrize("secret", [GH_PAT, GHP, AWS, SLACK],
                         ids=["github_pat", "ghp", "aws", "slack"])
def test_secret_prefix_replaced_exactly(scrub, secret):
    assert scrub(f"key {secret} end") == ("key [REDACTED-SECRET] end", 1)


def test_secret_prefix_needs_word_boundary(scrub):
    text = "myghp_" + "Z9" * 18
    assert scrub(text) == (text, 0)


def test_aws_key_needs_exactly_16_chars(scrub):
    text = "AKIA" + "ABC123"
    assert scrub(text) == (text, 0)


# --- secret assignment ------------------------------------------------------

@pytest.mark.parametrize("text,expected", [
    ('api_key = "abcdef1234567890"', "api_key=[REDACTED-SECRET]"),
    ("PASSWORD: 'hunter2hunter2'", "PASSWORD=[REDACTED-SECRET]"),
    ('x = 1; token="0123456789"; y = 2', "x = 1; token=[REDACTED-SECRET]; y = 2"),
    ('census-key:"abcdefgh"', "census-key=[REDACTED-SECRET]"),
])
def test_secret_assign_replaced_exactly(scrub, text, expected):
    assert scrub(text) == (expected, 1)


@pytest.mark.parametrize("text", [
    'password = "short"',          # under 8 chars
    # Unquoted: deliberately left alone. In Python an unquoted right-hand side is
    # an expression (token = resp.json()["t"]), so redacting it would misfire
    # constantly. Known gap: .env/YAML-style TOKEN=abc... lines pass through.
    # This pins today's trade-off, not a rule that unquoted values never redact.
    "token = abcdefghijklmnop",
    "tokenize = \"abcdefghijk\"",  # key must be a whole word
    "api_key = \"abcdefgh'",       # mismatched quotes
])
def test_secret_assign_leaves_non_matches(scrub, text):
    assert scrub(text) == (text, 0)


def test_prefixed_secret_inside_assignment_fully_redacted(scrub):
    # Prefix pass runs first, then the assignment pass swallows its marker.
    # The count of 2 is one secret hit by both passes; the output is what
    # matters. If a later change dedupes the count to 1, update this, it is
    # not a regression.
    assert scrub(f'token = "{GHP}"') == ("token=[REDACTED-SECRET]", 2)


# --- userpath ---------------------------------------------------------------

@pytest.mark.parametrize("text,expected", [
    ("/Users/jdoe123/Workspace/nb.py", "[REDACTED]/Workspace/nb.py"),
    ("open('/Users/jdoe123')", "open('[REDACTED]')"),
    ("cd /Users/jdoe123 && ls", "cd [REDACTED] && ls"),
    # Linux/JupyterHub and Windows home folders (#771).
    ("/home/jdoe123/x", "[REDACTED]/x"),
    ("c:/users/jdoe123/x", "[REDACTED]/x"),
    ("C:\\Users\\jdoe123\\x", "[REDACTED]\\x"),
])
def test_userpath_replaced_exactly(scrub, text, expected):
    assert scrub(text) == (expected, 1)


@pytest.mark.xfail(
    strict=True,
    reason="a lowercase /users/<name> path without a drive letter (macOS is "
    "case-insensitive) still leaks the username (follow-up BYU-254)",
)
def test_userpath_lowercase_users_redacted(scrub):
    out, count = scrub("/users/jdoe123/x")
    assert "jdoe123" not in out and count >= 1


# --- handle URL -------------------------------------------------------------

@pytest.mark.parametrize("text,expected", [
    ("See https://github.com/janedoe123/proj.", "See [LINK REDACTED]."),
    ("(https://gist.github.com/janedoe123/abc)", "([LINK REDACTED])"),
    ("site: janedoe123.github.io/blog, ok", "site: [LINK REDACTED], ok"),
    ("colab.research.google.com/github/janedoe123/r/blob/main/a.ipynb?",
     "[LINK REDACTED]?"),
])
def test_handle_url_replaced_exactly(scrub, text, expected):
    assert scrub(text) == (expected, 1)


def test_non_handle_url_untouched(scrub):
    text = "Docs at https://pandas.pydata.org/docs/."
    assert scrub(text) == (text, 0)


# --- all four together ------------------------------------------------------

def test_all_paths_in_one_body_counted(scrub):
    body = (f"repo https://github.com/janedoe123/p; path /Users/jdoe123/w; "
            f"key {AWS}; password = 'abcdefghij'")
    assert scrub(body) == (
        "repo [LINK REDACTED]; path [REDACTED]/w; "
        "key [REDACTED-SECRET]; password=[REDACTED-SECRET]",
        4,
    )

"""Tier 1 unit tests — grader_name_leak_check heuristic pass.

Source: lib/tools/grader_name_leak_check.py (issue #94 — heuristic safety
net for off-roster greeting-position names).

These tests cover the PURE-LOGIC helpers `heuristic_greeting_hits()` and
`heuristic_name_spot_hits()` (#875), and `scan()`'s count.
The CLI main() loop is exercised end-to-end via the existing sprint
tests (gated on CANVAS_SANDBOX_ID) and via manual end-to-end runs.

PLACEHOLDER-NAME CONVENTION (per AGENTS.md → Working Style):
  ALL names appearing in test fixture strings below (Sarah, Alex, Maya,
  There, Spark, Pandas, etc.) are OBVIOUSLY-FAKE placeholders chosen
  for readability, the way "Alice/Bob" are used in crypto examples.
  They are NOT real students. Quotes are omitted INSIDE the test
  strings because the tests assert against literal grading-comment
  shapes; the convention is documented HERE so reviewers don't mistake
  them for real names.
"""
import sys

import pytest
from pathlib import Path

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

from grader_name_leak_check import heuristic_greeting_hits  # noqa: E402


# ---------------------------------------------------------------------------
# The headline regression test for #94 — a name NOT in the roster but
# present in greeting position MUST be flagged by the heuristic.
# ---------------------------------------------------------------------------

def test_heuristic_catches_off_roster_greeting_name():
    """The precipitating #94 bug: a name absent from .known_names.txt that
    survives the scrub MUST still be caught by the heuristic pass."""
    text = "Excellent work, Sarah!"
    hits = heuristic_greeting_hits(text)
    assert "Sarah" in hits


def test_heuristic_catches_multiple_greetings():
    """Multiple greeting hits in one body — all reported."""
    text = "Hi Alex, great work. Excellent work, Maya!"
    hits = heuristic_greeting_hits(text)
    assert "Alex" in hits
    assert "Maya" in hits
    assert len(hits) == 2


def test_heuristic_clean_text_returns_empty():
    """No greeting + no capitalized-after-greeting → no hits."""
    text = "Submission processed. All counts match the gradebook."
    assert heuristic_greeting_hits(text) == []


def test_heuristic_no_match_without_greeting():
    """A capitalized name NOT preceded by a greeting phrase is NOT flagged.
    Heuristic is greeting-anchored deliberately."""
    text = "Worked with Spark and Pandas all week."
    hits = heuristic_greeting_hits(text)
    # Neither Spark nor Pandas should match (no greeting prefix)
    assert "Spark" not in hits
    assert "Pandas" not in hits


def test_heuristic_lowercase_greeting_case_insensitive():
    """Greeting phrase is case-insensitive; 'hi sarah' wouldn't capture
    'sarah' (lowercase fails the name shape) but 'hi Sarah' should."""
    assert "Sarah" in heuristic_greeting_hits("hi Sarah, well done")
    # lowercase name not caught — that's the design (avoid over-scrubbing
    # every word; rely on the roster for lowercase variants)
    assert heuristic_greeting_hits("hi sarah, well done") == []


def test_heuristic_handles_empty_and_none():
    """Defensive: empty + None inputs return empty list, never crash."""
    assert heuristic_greeting_hits("") == []
    assert heuristic_greeting_hits(None) == []  # type: ignore[arg-type]


def test_heuristic_over_redaction_documented():
    """Documents the accepted trade — 'Hi There,' yields 'There' as a hit.
    A leaked name is the larger harm; an occasional false-positive on a
    capitalized non-name in greeting position is acceptable."""
    text = "Hi There, your code is fine"
    assert "There" in heuristic_greeting_hits(text)


# ---------------------------------------------------------------------------
# #854 — a home-folder path keeps a login name the roster can't see. The
# logins below ("jdoe-fake", "fake.student") are visibly fake placeholders.
# ---------------------------------------------------------------------------

from grader_name_leak_check import leftover_user_paths  # noqa: E402


def test_user_paths_windows_mac_linux_counted():
    text = (r"WARNING: C:\Users\jdoe-fake\AppData\Local\Programs\Python ..."
            "\nopen('/Users/fake.student/data.csv') and /home/jdoe-fake/x")
    assert leftover_user_paths(text) == 3


def test_user_paths_already_redacted_not_counted():
    # The adapters replace the whole match; a hand fix keeps the drive prefix.
    text = r"[REDACTED]\AppData\Local and C:\Users\[REDACTED]\AppData"
    assert leftover_user_paths(text) == 0


def test_user_paths_redacted_elsewhere_on_the_line_still_counted():
    # Review of #859: [REDACTED] later in the match, or only part of the login
    # scrubbed by an old name scrub, must not hide the login.
    assert leftover_user_paths(r"saved to C:\Users\jdoe-fake by [REDACTED] today") == 1
    assert leftover_user_paths(r"C:\Users\jdoe-[REDACTED]\AppData") == 1
    assert leftover_user_paths("/Users/[REDACTED]/x and /home/[REDACTED]/y") == 0


def test_user_paths_clean_and_empty():
    assert leftover_user_paths("no paths here, just users and homes") == 0
    assert leftover_user_paths("") == 0
    assert leftover_user_paths(None) == 0  # type: ignore[arg-type]


def test_main_flags_a_file_with_a_login_path(tmp_path, monkeypatch, capsys):
    """End to end: a de-identified file with a Windows login path exits 2 and
    the output never echoes the login."""
    import json
    import grader_name_leak_check as nlc

    deid = tmp_path / "submissions_deid"
    deid.mkdir()
    (deid / "K-1.md").write_text(r"site-packages from C:\Users\jdoe-fake\AppData", encoding="utf-8")
    (deid / "K-2.md").write_text("clean text", encoding="utf-8")
    keymap = tmp_path / ".keymap.json"
    keymap.write_text(json.dumps({"map": {"K-1": "m6_900001.pdf", "K-2": "m6_900002.pdf"}}))
    names = tmp_path / ".known_names.txt"
    names.write_text("Sarah Fakename\n", encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["x", "--map", str(keymap), "--deid-dir", str(deid),
                                      "--names", str(names)])
    assert nlc.main() == 2
    out = capsys.readouterr()
    assert "K-1: 1 home-folder path" in out.out
    assert "1 clean" in out.out and "1 path-flagged" in out.out
    assert "jdoe-fake" not in out.out + out.err


# --- #875: names in other spots, roster or not (fake names) -------------------------
from grader_name_leak_check import heuristic_name_spot_hits  # noqa: E402

ROSTER = ["Zzannabelle", "Zzsmithers", "Zzannabelle Zzsmithers", "Dan", "Hill"]


@pytest.mark.parametrize("text", [
    "Hello everyone, my name is Zzann Zzsmyth and today",      # a transcript's spelling
    "um so my name is [REDACTED] Zzsmyth and",                 # partly removed
])
def test_a_name_after_my_name_is_is_counted_without_a_known_names_list(text):
    assert heuristic_name_spot_hits(text, []) >= 1


@pytest.mark.parametrize("text", [
    "Zzann [REDACTED], 5 out of 5",                            # self-rating
    "presented by [REDACTED] Zzsmythers",
    "Hi, I'm Zzann and this is our project",
    "my name is zzannabel and",                                # lower case, near the list
])
def test_a_word_near_a_known_name_in_a_name_spot_is_counted(text):
    assert heuristic_name_spot_hits(text, ROSTER) >= 1


def test_a_short_form_opening_a_line_counts_when_near_a_roster_name():
    text = "Zzann, my biggest suggestion is more examples."
    assert heuristic_name_spot_hits(text, ROSTER) == 1
    assert heuristic_name_spot_hits(text, []) == 0                 # no roster, no guess
    assert heuristic_name_spot_hits("Zzanabele: great job", ROSTER) == 1   # misspelled


@pytest.mark.parametrize("text", [
    "Contact me at [REDACTED] Monday", "Email [REDACTED] Python questions",
    "I worked with [REDACTED] Tuesday night", "Dear [REDACTED] Committee",
    "my name's going to be on it", "I am Going to run it", "Dang, that failed",
    "Hilly, the plot", "This is Spark",
    "Overall, the lab went well.", "Step: load the data", "Thanks [REDACTED], see you",
    "The [REDACTED] team met", "See [LINK REDACTED] Python docs", "my name is [REDACTED]",
    "Note: this is the output", "[REDACTED] [REDACTED], 5 out of 5",
])
def test_ordinary_words_are_not_counted(text):
    assert heuristic_name_spot_hits(text, ROSTER) == 0


def test_the_scan_counts_it_as_heuristic_and_never_prints_the_word(tmp_path):
    from grader_name_leak_check import scan
    (tmp_path / "K-1.md").write_text("Zzann [REDACTED], 5 out of 5\n")
    said, kinds = [], {}
    c = scan({"K-1": "kc_1.md"}, tmp_path, ["Zzannabelle Zzsmithers"], set(), said.append, kinds)
    assert c["heuristic"] == 1 and kinds == {"K-1": "heuristic"}
    assert "Zzann" not in said[0] and "HEURISTIC" in said[0]

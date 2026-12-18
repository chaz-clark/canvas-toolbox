"""The shared name scrub (every format adapter, the comment tools, bug reports):
names in any alphabet, 2-letter names, names typed run together, and names typed
without their accents are all removed, and the leak check sees each of them.
All names here are fake."""
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from grader_deidentify_comments import leak_count, scrub_comment  # noqa: E402
from grader_deidentify_databricks import expand_name_terms, name_parts  # noqa: E402

ROSTER = ["Jordan Smithfake", "Mía Pérezfake", "Jo Ann Leefake", "Bo Quillfake", "An Nguyenfake",
          "Fakey O'Brienzz", "Kai Smithzz-Joneszz", "Łukaszfake Øyvindfake", "王小明"]


def _clean(text):
    out, _n = scrub_comment(text, ROSTER)
    return out


def test_accented_names_are_whole_words():
    assert name_parts("Mía Pérezfake") == ["Mía", "Pérezfake"]
    assert {"Mía", "Pérezfake", "Mia", "Perezfake"} <= set(expand_name_terms(["Mía Pérezfake"]))
    assert _clean("Mía’s idea, Mia agreed, Pérezfake wrote it") == \
        "[REDACTED]’s idea, [REDACTED] agreed, [REDACTED] wrote it"


def test_possessives_and_capitals():
    assert _clean("I used Jordan's submission") == "I used [REDACTED]'s submission"
    assert _clean("JORDAN'S code") == "[REDACTED]'S code"


def test_two_letter_names_as_written_or_in_capitals():
    assert _clean("Bo's notes; BO again; bo is a word here") == \
        "[REDACTED]'s notes; [REDACTED] again; bo is a word here"
    assert _clean("Jo Ann's draft") == "[REDACTED] [REDACTED]'s draft"
    # Never ordinary words: "et al." and "AI" stay.
    assert _clean("et al. said AI helped") == "et al. said AI helped"


def test_a_signature_typed_with_no_space():
    assert _clean("Signed JordanSmithfake") == "Signed [REDACTED]"
    assert _clean("SmithfakeJordan_123") == "[REDACTED]_123"


def test_the_leak_check_sees_what_the_scrub_would_remove():
    for raw in ("Mía wrote", "Bo wrote", "BO wrote", "JordanSmithfake wrote", "Perezfake wrote"):
        assert leak_count(raw, ROSTER) == 1, raw
        assert leak_count(_clean(raw), ROSTER) == 0, raw


def test_no_damage_inside_words():
    assert _clean("same Samsung plus climate") == "same Samsung plus climate"


def test_a_two_letter_name_that_is_an_english_word_is_scrubbed_only_in_a_longer_form():
    # "An Nguyenfake": "An array" stays; the full name and the joined form go.
    assert _clean("An array. An Nguyenfake wrote it, AnNguyenfake signed") == \
        "An array. [REDACTED] wrote it, [REDACTED] signed"


def test_a_separate_accent_mark_cannot_hide_a_name():
    nfd = unicodedata.normalize("NFD", "Mía and Pérezfake")
    assert _clean(nfd) == "[REDACTED] and [REDACTED]"
    assert expand_name_terms([unicodedata.normalize("NFD", "Mía Pérezfake")]) == \
        expand_name_terms(["Mía Pérezfake"])


def test_neighbouring_parts_and_punctuated_names_run_together():
    assert _clean("JoAnn and Joann wrote") == "[REDACTED] and [REDACTED] wrote"
    assert _clean("OBrienzz, obrienzz, O'Brienzz") == "[REDACTED], [REDACTED], [REDACTED]"
    assert _clean("SmithzzJoneszz and KaiSmithzz") == "[REDACTED] and [REDACTED]"


def test_letters_an_accent_strip_leaves_alone_are_typed_plain_too():
    assert _clean("Lukaszfake and Oyvindfake") == "[REDACTED] and [REDACTED]"


def test_a_name_in_a_script_written_without_spaces():
    assert "王小明" not in _clean("我是王小明。")


def test_the_leak_heuristic_matches_a_two_letter_name_only_in_its_case():
    from grader_name_leak_check import _near
    assert _near("Bo", ["Bo"]) and _near("BO", ["Bo"])
    assert not _near("bo", ["Bo"])


def test_the_word_format_adapter_uses_the_shared_scrub():
    from grader_deidentify_docx import scrub
    out, _n = scrub("Mía wrote BO a note; bo stays", ["Mía Pérezfake", "Bo Quillfake"], [])
    assert out == "[REDACTED] wrote [REDACTED] a note; bo stays"

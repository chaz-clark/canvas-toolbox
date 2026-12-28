"""Tests — Word and PDF de-id follow one rule for a free-form submission (#538).

A free-form submission has no Name: / From: / sign-off line, so the class roster
(.known_names.txt) is what scrubs the author's name. The Word adapter set every such
file aside in _REVIEW; the PDF adapter let the same letter through. The rule now, for
both: a free-form file goes through when the list exists and isn't empty (grader_fetch
always fills it from the whole class) and is set aside in _REVIEW only when it's missing
or empty. A Name: line is scrubbed in both formats. Names here are visibly fake.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))
import grader_deidentify_docx as gdx  # noqa: E402
import grader_deidentify_pdf as gpdf  # noqa: E402

FREE_FORM = ["Dear Professor,", "I think I earned a B because Fakey Fakerson did the charts.",
             "That is my request."]
STRUCTURED = ["Name: Zed Notonroster", "My work this term was steady."]
ROSTER = ["Fakey Fakerson", "Testy McTestface", "Placeholder Person"]


def _run(monkeypatch, tmp_path, adapter, lines, roster):
    cd = tmp_path / "grading" / "fake_task"
    raw = cd / "submissions_raw"
    raw.mkdir(parents=True)
    ext = "docx" if adapter is gdx else "pdf"
    for uid in (101, 102):
        (raw / f"fake_{uid}.{ext}").write_bytes(b"")
    if roster is not None:
        (cd / ".known_names.txt").write_text("\n".join(roster) + "\n")
    if adapter is gdx:
        monkeypatch.setattr(gdx, "docx_lines", lambda p: list(lines))
    else:
        monkeypatch.setattr(gpdf, "extract_pdf_text", lambda p: (["\n".join(lines)], {}, True))
    monkeypatch.setattr(adapter, "resolve_challenge_dir", lambda p, **k: Path(p))
    monkeypatch.setattr(sys, "argv", ["deid", "--challenge-dir", str(cd), "--prefix", "FAKE"])
    rc = adapter.main()
    deid = cd / "submissions_deid"
    return rc, sorted(deid.glob("*.md")), sorted((deid / "_REVIEW").glob("*.md"))


BOTH = pytest.mark.parametrize("adapter", [gdx, gpdf], ids=["word", "pdf"])


@BOTH
def test_free_form_goes_through_when_the_roster_is_complete(monkeypatch, tmp_path, adapter):
    rc, out, review = _run(monkeypatch, tmp_path, adapter, FREE_FORM, ROSTER)
    assert rc == 0 and len(out) == 2 and review == []
    assert all("Fakerson" not in f.read_text() for f in out)


@BOTH
def test_free_form_is_set_aside_when_there_is_no_roster(monkeypatch, tmp_path, adapter, capsys):
    rc, out, review = _run(monkeypatch, tmp_path, adapter, FREE_FORM, None)
    assert rc == 2 and out == [] and len(review) == 2
    assert "_REVIEW" in capsys.readouterr().err


@BOTH
def test_any_non_empty_list_lets_free_form_through(monkeypatch, tmp_path, adapter):
    # One name for two submissions is enough: the rule is "the list exists and isn't empty".
    rc, out, review = _run(monkeypatch, tmp_path, adapter, FREE_FORM, ["Fakey Fakerson"])
    assert rc == 0 and len(out) == 2 and review == []
    assert all("Fakerson" not in f.read_text() for f in out)


@BOTH
def test_a_name_line_is_scrubbed_in_both_formats_even_without_a_roster(monkeypatch, tmp_path,
                                                                        adapter):
    rc, out, review = _run(monkeypatch, tmp_path, adapter, STRUCTURED, None)
    assert rc == 0 and len(out) == 2 and review == []
    assert all("Notonroster" not in f.read_text() for f in out)


def test_a_real_word_file_follows_the_rule(monkeypatch, tmp_path):
    # The same check on a real .docx (python-docx), not the stubbed reader.
    docx = pytest.importorskip("docx")
    for roster, where in ((ROSTER, "deid"), (None, "review")):
        cd = tmp_path / where / "grading" / "fake_task"
        raw = cd / "submissions_raw"
        raw.mkdir(parents=True)
        d = docx.Document()
        for line in FREE_FORM:
            d.add_paragraph(line)
        d.save(raw / "fake_101.docx")
        if roster:
            (cd / ".known_names.txt").write_text("\n".join(roster) + "\n")
        monkeypatch.setattr(gdx, "resolve_challenge_dir", lambda p, **k: Path(p))
        monkeypatch.setattr(sys, "argv", ["deid", "--challenge-dir", str(cd), "--prefix", "FAKE"])
        rc = gdx.main()
        deid = cd / "submissions_deid"
        if where == "deid":
            out = list(deid.glob("*.md"))
            assert rc == 0 and len(out) == 1 and "Fakerson" not in out[0].read_text()
        else:
            assert rc == 2 and len(list((deid / "_REVIEW").glob("*.md"))) == 1


@BOTH
def test_a_list_with_only_a_hand_added_nickname_counts(monkeypatch, tmp_path, adapter):
    rc, out, review = _run(monkeypatch, tmp_path, adapter, FREE_FORM, ["Fakey"])
    assert rc == 0 and review == [] and all("Fakey" not in f.read_text() for f in out)


@BOTH
def test_with_the_courses_list_nobody_is_told_to_make_another(monkeypatch, tmp_path, adapter, capsys):
    (tmp_path / "grading").mkdir()
    (tmp_path / "grading" / ".known_names.txt").write_text("Fakey Fakerson\n")
    rc, _, review = _run(monkeypatch, tmp_path, adapter, FREE_FORM, None)
    said = capsys.readouterr().err
    assert rc == 2 and len(review) == 2 and all("Fakerson" not in f.read_text() for f in review)
    assert "the course's was used" in said and "empty or missing" not in said and "fill " not in said

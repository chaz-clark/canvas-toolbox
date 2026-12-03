"""Tests — a de-identified PDF says "1 page", not "1 pages" (#664).

The header of each de-identified PDF submission, the note for one with no text,
and the console line give the page count. Names here are visibly fake.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))
import grader_deidentify_pdf as gpdf  # noqa: E402

ROSTER = ["Fakey Fakerson"]


def _run(monkeypatch, tmp_path, pages, has_text=True):
    cd = tmp_path / "grading" / "fake_task"
    raw = cd / "submissions_raw"
    raw.mkdir(parents=True)
    (raw / "fake_101.pdf").write_bytes(b"")
    (cd / ".known_names.txt").write_text("\n".join(ROSTER) + "\n")
    monkeypatch.setattr(gpdf, "extract_pdf_text", lambda p: (list(pages), {}, has_text))
    monkeypatch.setattr(gpdf, "resolve_challenge_dir", lambda p, **k: Path(p))
    monkeypatch.setattr(sys, "argv", ["deid", "--challenge-dir", str(cd), "--prefix", "FAKE"])
    gpdf.main()
    return next((cd / "submissions_deid").glob("*.md")).read_text()


@pytest.mark.parametrize("pages, words", [(["Name: Zed Fake\nOne page."], "1 page,"),
                                          (["Name: Zed Fake\nPage one.", "Page two."], "2 pages,")])
def test_the_header_counts_pages_in_plain_english(monkeypatch, tmp_path, capsys, pages, words):
    text = _run(monkeypatch, tmp_path, pages)
    assert f"_Source: PDF ({words} metadata scrubbed)_" in text
    out = capsys.readouterr().out
    assert f": {words}" in out and "1 pages" not in out


def test_a_one_page_pdf_with_no_text_says_1_page(monkeypatch, tmp_path):
    assert "_(File had 1 page, no extractable text.)_" in _run(monkeypatch, tmp_path, [""], False)


def test_page_words():
    assert [gpdf.page_count(n) for n in (0, 1, 2)] == ["0 pages", "1 page", "2 pages"]

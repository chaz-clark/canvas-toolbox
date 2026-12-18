"""De-identifying needs the class list. Without one for the assignment, the course's
(grading/.known_names.txt) is used; with neither, the text, notebook, spreadsheet and
Databricks tools stop before writing anything. The text tool also blanks an author
line, on the list or not. Names here are visibly fake."""
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parent.parent / "tools"
sys.path.insert(0, str(TOOLS))
import grader_deidentify_databricks as gdb  # noqa: E402
import grader_deidentify_text as gdt  # noqa: E402

QUARTO = """<html><head><meta name="author" content="Zaphodina Fakename"></head><body>
<header id="title-block-header"><h1 class="title">Project 1</h1>
<div class="quarto-title-meta"><div>
<div class="quarto-title-meta-heading">Author</div>
<div class="quarto-title-meta-contents"><p>Zaphodina Fakename</p></div>
</div></div></header>
<p>Hey Testy, the chart in Q2 needs labels.</p></body></html>"""
QMD = """---
title: "Project 1"
author:
  - name: Zaphodina Fakename
    email: notreal@example.invalid
format: html
---

Answer text.
"""


def _run(monkeypatch, tmp_path, files, names=None, course_names=None):
    grading = tmp_path / "grading"
    cd = grading / "fake_task"
    (cd / "submissions_raw").mkdir(parents=True)
    for name, text in files.items():
        (cd / "submissions_raw" / name).write_text(text, encoding="utf-8")
    if names is not None:
        (cd / ".known_names.txt").write_text("# a note, not a name\n" + "\n".join(names) + "\n")
    if course_names is not None:
        (grading / ".known_names.txt").write_text("\n".join(course_names) + "\n")
    monkeypatch.setattr(gdt, "resolve_challenge_dir", lambda p, **k: Path(p))
    monkeypatch.setattr(sys, "argv", ["deid", "--challenge-dir", str(cd), "--prefix", "FAKE"])
    try:
        rc = gdt.main()
    except SystemExit as e:
        rc = e.code
    out = "".join(f.read_text() for f in sorted((cd / "submissions_deid").glob("*.md")))
    return rc, out


def test_no_class_list_anywhere_stops_before_writing(monkeypatch, tmp_path, capsys):
    rc, out = _run(monkeypatch, tmp_path, {"fake_101.html": QUARTO})
    assert rc == 2 and out == ""
    assert "Stopped before de-identifying anything" in capsys.readouterr().err


def test_an_empty_class_list_stops_too(monkeypatch, tmp_path):
    assert _run(monkeypatch, tmp_path, {"fake_101.html": QUARTO}, names=[])[0] == 2


def test_the_courses_class_list_is_used_when_the_assignment_has_none(monkeypatch, tmp_path, capsys):
    rc, out = _run(monkeypatch, tmp_path, {"fake_101.html": QUARTO},
                   course_names=["Testy McTestface"])
    assert rc == 0 and "Testy" not in out and "Zaphodina" not in out
    assert "using the course's" in capsys.readouterr().err


def test_a_rendered_author_is_blanked_even_when_not_on_the_list(monkeypatch, tmp_path):
    rc, out = _run(monkeypatch, tmp_path, {"fake_101.html": QUARTO}, names=["Testy McTestface"])
    assert rc == 0 and "Zaphodina" not in out and "Fakename" not in out
    assert "[REDACTED]" in out and "Testy" not in out


def test_a_quarto_author_list_is_blanked(monkeypatch, tmp_path):
    rc, out = _run(monkeypatch, tmp_path, {"fake_101.qmd": QMD}, names=["Testy McTestface"])
    assert rc == 0 and "Zaphodina" not in out and "notreal" not in out
    assert "title: \"Project 1\"" in out and "format: html" in out and "Answer text." in out


def test_a_one_line_author_is_blanked():
    text, n = gdt.redact_author_lines('---\nauthor: "Zaphodina Fakename"\n---\nBody\n')
    assert n == 1 and "Zaphodina" not in text and "Body" in text


@pytest.mark.parametrize("tool", ["text", "jupyter", "xlsx", "databricks"])
def test_each_tool_without_a_safety_net_stops(tool):
    src = (TOOLS / f"grader_deidentify_{tool}.py").read_text(encoding="utf-8")
    assert "extra_names = known_names_or_stop(nf)" in src


@pytest.mark.parametrize("tool", ["docx", "pdf"])
def test_word_and_pdf_use_the_courses_list_too(tool):
    # without any list they keep setting free-form files aside (#538)
    src = (TOOLS / f"grader_deidentify_{tool}.py").read_text(encoding="utf-8")
    assert "= load_known_names(nf)" in src


def test_no_names_file_given_stops(capsys):
    with pytest.raises(SystemExit) as e:
        gdb.known_names_or_stop(None)
    assert e.value.code == 2

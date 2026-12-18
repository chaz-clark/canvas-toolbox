"""De-identifying needs the known-names list. Without one for the assignment, the course's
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
    assert "Using the known-names list in" in capsys.readouterr().err


def test_a_rendered_author_is_blanked_even_when_not_on_the_list(monkeypatch, tmp_path):
    rc, out = _run(monkeypatch, tmp_path, {"fake_101.html": QUARTO}, names=["Testy McTestface"])
    assert rc == 0 and "Zaphodina" not in out and "Fakename" not in out
    assert "[REDACTED]" in out and "Testy" not in out


def test_a_quarto_author_list_is_blanked(monkeypatch, tmp_path):
    rc, out = _run(monkeypatch, tmp_path, {"fake_101.qmd": QMD}, names=["Testy McTestface"])
    assert rc == 0 and "Zaphodina" not in out and "notreal" not in out
    assert "title: \"Project 1\"" in out and "format: html" in out and "Answer text." in out


def test_a_one_line_author_is_blanked():
    text, n, names = gdt.redact_author_lines('---\nauthor: "Zaphodina Fakename"\n---\nBody\n')
    assert n == 1 and "Zaphodina" not in text and "Body" in text
    assert names == ["Zaphodina Fakename"]


@pytest.mark.parametrize("tool", ["text", "jupyter", "xlsx", "databricks"])
def test_each_tool_without_a_safety_net_stops(tool):
    src = (TOOLS / f"grader_deidentify_{tool}.py").read_text(encoding="utf-8")
    assert "extra_names = known_names_or_stop(nf, Path(args.indir))" in src


@pytest.mark.parametrize("tool", ["docx", "pdf"])
def test_word_and_pdf_use_the_courses_list_too(tool):
    # without any list they keep setting free-form files aside (#538)
    src = (TOOLS / f"grader_deidentify_{tool}.py").read_text(encoding="utf-8")
    assert "= load_known_names(nf, Path(args.indir))" in src
    assert "roster_weakness(own_known_names(nf)" in src


def test_no_known_names_list_given_stops(capsys):
    with pytest.raises(SystemExit) as e:
        gdb.known_names_or_stop(None)
    assert e.value.code == 2


def test_answers_after_an_author_list_are_never_touched():
    qmd = "---\ntitle: P1\nauthor:\n  - Zaphod Fakename\n---\n- answer one: 42\n  code line\n"
    text, n, names = gdt.redact_author_lines(qmd)
    assert n == 1 and "Zaphod" not in text and names == ["Zaphod Fakename"]
    assert text.endswith("---\n- answer one: 42\n  code line\n")


def test_a_block_author_is_blanked():
    text, n, _ = gdt.redact_author_lines("---\nauthor: |\n  Zaphod Fakename\ndate: x\n---\nBody\n")
    assert "Zaphod" not in text and n == 1 and "date: x" in text


def test_prose_outside_front_matter_is_left_alone():
    essay = "Author: Toni Morrison wrote Beloved in 1987.\nAuthors: many disagree.\n"
    assert gdt.redact_author_lines(essay) == (essay, 0, [])


def test_an_authors_name_is_scrubbed_everywhere_else(monkeypatch, tmp_path):
    page = QUARTO.replace("</body>", "<p>-- Zaphodina Fakename</p></body>")
    rc, out = _run(monkeypatch, tmp_path, {"fake_101.html": page}, names=["Testy McTestface"])
    assert rc == 0 and "Zaphodina" not in out and "Fakename" not in out


def test_without_names_given_the_course_list_is_found_from_the_submissions(monkeypatch, tmp_path):
    grading = tmp_path / "grading"
    raw = grading / "p1_combined" / "ai_log" / "submissions_raw"   # a nested folder
    raw.mkdir(parents=True)
    (raw / "fake_101.html").write_text(QUARTO)
    (grading / ".known_names.txt").write_text("Testy McTestface\n")
    out = raw.parent / "submissions_deid"
    monkeypatch.setattr(sys, "argv", ["deid", "--in", str(raw), "--out", str(out),
                                      "--map", str(raw.parent / ".keymap.json"), "--prefix", "FAKE"])
    assert gdt.main() == 0
    assert "Testy" not in "".join(f.read_text() for f in out.glob("*.md"))


def test_a_stop_changes_nothing_not_even_the_output_folder(monkeypatch, tmp_path):
    rc, _ = _run(monkeypatch, tmp_path, {"fake_101.html": QUARTO})
    assert rc == 2 and not (tmp_path / "grading" / "fake_task" / "submissions_deid").exists()


def test_the_course_list_has_the_names_students_go_by():
    import build_deid_master as bdm
    users = [{"name": "Zaphodina Fakename", "short_name": "Zaph"},
             {"name": "Testy McTestface", "short_name": "Testy McTestface"},
             {"name": "Al Fakeman", "short_name": "Al"},
             {"name": "Test Student", "short_name": "Test Student"}]
    assert bdm.preferred_names(users) == ["Zaph"]


def test_word_keeps_setting_free_form_aside_without_its_own_list(monkeypatch, tmp_path):
    import grader_deidentify_docx as gdx
    cd = tmp_path / "grading" / "fake_task"
    (cd / "submissions_raw").mkdir(parents=True)
    for uid in (101, 102):
        (cd / "submissions_raw" / f"fake_{uid}.docx").write_bytes(b"")
    (tmp_path / "grading" / ".known_names.txt").write_text("Fakey Fakerson\n")
    monkeypatch.setattr(gdx, "docx_lines", lambda p: ["Dear Professor,", "Fakey Fakerson helped."])
    monkeypatch.setattr(gdx, "resolve_challenge_dir", lambda p, **k: Path(p))
    monkeypatch.setattr(sys, "argv", ["deid", "--challenge-dir", str(cd), "--prefix", "FAKE"])
    gdx.main()
    review = list((cd / "submissions_deid" / "_REVIEW").glob("*.md"))
    assert len(review) == 2 and all("Fakerson" not in f.read_text() for f in review)


def test_the_recheck_says_why_a_copy_wasnt_made():
    src = (TOOLS / "deid_recheck.py").read_text(encoding="utf-8")
    assert 'if line.startswith("⛔")' in src

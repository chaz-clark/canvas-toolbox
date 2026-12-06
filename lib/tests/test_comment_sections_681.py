"""#681: a section after `## Comment to student` (grader notes) is not sent to the
student, and the preview names it. A whole update against a fake Canvas, reusing
the #667 harness."""
import os

from test_send_rubric_marks_667 import GOOD, _run, _task

NOTES = ("\n## Grader notes\n\nPOSSIBLE-NOT-OWN-MODEL: check with the instructor (fake).\n")


def _with_notes(task):
    fb = task / "feedback" / "fk-FK-1.md"
    fb.write_text(fb.read_text(encoding="utf-8") + NOTES, encoding="utf-8")
    later = fb.stat().st_mtime + 5   # reviewed after the edit, or the review gate refuses
    os.utime(task / ".reviewed", (later, later))
    return task


def test_the_preview_names_the_section_that_isnt_sent(monkeypatch, tmp_path, capsys):
    rc, puts = _run(monkeypatch, tmp_path, _with_notes(_task(tmp_path, GOOD)))
    out = capsys.readouterr().out
    assert rc == 0 and puts == []
    assert "not sent to the student (after the comment): ## Grader notes" in out


def test_the_comment_sent_stops_before_the_grader_notes(monkeypatch, tmp_path, capsys):
    rc, puts = _run(monkeypatch, tmp_path, _with_notes(_task(tmp_path, GOOD)),
                    extra=("--update", "--yes"))
    out = capsys.readouterr().out
    sent = " ".join(str(v) for p in puts for k, v in p.items() if "comment" in k)
    assert "Good work (fake)." in sent, out
    assert "Grader notes" not in sent and "POSSIBLE-NOT-OWN-MODEL" not in sent


def test_a_comment_written_under_double_hash_headings_says_how_to_fix_it(monkeypatch, tmp_path,
                                                                         capsys):
    task = _task(tmp_path, GOOD)
    fb = task / "feedback" / "fk-FK-1.md"
    fb.write_text("# FK-1 · 7\n\n## Comment to student\n\n## Overall:\n\nGood (fake).\n",
                  encoding="utf-8")
    later = fb.stat().st_mtime + 5
    os.utime(task / ".reviewed", (later, later))
    rc, puts = _run(monkeypatch, tmp_path, task)
    out = capsys.readouterr().out
    assert puts == []
    assert "not sent to the student (after the comment): ## Overall:" in out
    assert "the comment is empty: its text is under a later heading. Use ###" in out

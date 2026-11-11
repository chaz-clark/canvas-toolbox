"""grader_print — classify, convert-then-print, dry-run safety, no names in output.

Never prints for real: subprocess and the printer list are mocked. Runs on Mac and
Windows CI.
"""
import sys
from pathlib import Path

import pytest

_TOOLS = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS) not in sys.path:
    sys.path.insert(0, str(_TOOLS))

import grader_print as gp  # noqa: E402


@pytest.fixture
def work(tmp_path, monkeypatch):
    d = tmp_path / "subs"
    d.mkdir()
    for n in ("Fake Alice essay.pdf", "Fake Bob report.docx", "carol.py", ".hidden.pdf"):
        (d / n).write_bytes(b"x")
    monkeypatch.setattr(gp, "list_printers", lambda: ["LAB-1", "LAB-2"])
    return d


def test_classify_and_hidden_files_skipped(work):
    pdfs, office, skipped = gp.classify(gp.collect([work]))
    assert [p.suffix for p in pdfs] == [".pdf"] and len(pdfs) == 1
    assert [o.suffix for o in office] == [".docx"]
    assert skipped == {".py": 1}


def test_preview_prints_nothing_and_shows_no_file_names(work, monkeypatch, capsys):
    monkeypatch.setattr(gp, "print_pdf", lambda *a: pytest.fail("printed in the preview"))
    monkeypatch.setattr(gp, "convert_to_pdf", lambda *a: pytest.fail("converted in the preview"))
    assert gp.run([work], "LAB-1", apply=False) == 0
    out = capsys.readouterr().out
    assert "Preview" in out and "Nothing printed" in out and "Alice" not in out and "Bob" not in out


def test_unknown_printer_is_rejected(work, capsys):
    assert gp.run([work], "NOPE", apply=True) == 1
    assert "not found" in capsys.readouterr().out


def test_apply_converts_office_then_prints_pdfs_and_cleans_temp(work, monkeypatch, capsys):
    printed, tmpdirs = [], []

    def fake_convert(src, outdir):
        tmpdirs.append(outdir)
        out = outdir / (src.stem + ".pdf")
        out.write_bytes(b"pdf")
        return out, "fake"

    monkeypatch.setattr(gp, "convert_to_pdf", fake_convert)
    monkeypatch.setattr(gp, "print_pdf", lambda pdf, pr: printed.append((pdf.suffix, pr)) or (True, "ok"))
    assert gp.run([work], "LAB-1", apply=True) == 0
    assert printed == [(".pdf", "LAB-1"), (".pdf", "LAB-1")]      # 1 native + 1 converted
    assert not tmpdirs[0].exists()                                # temp PDFs removed
    out = capsys.readouterr().out
    assert "Alice" not in out and "Bob" not in out and "2 sent" in out


def test_failed_conversion_is_reported_not_silent(work, monkeypatch, capsys):
    monkeypatch.setattr(gp, "convert_to_pdf", lambda s, o: (None, "no converter found"))
    monkeypatch.setattr(gp, "print_pdf", lambda *a: (True, "ok"))
    assert gp.run([work], "LAB-1", apply=True) == 1
    assert "NOT converted" in capsys.readouterr().out


def test_windows_print_uses_sumatra_when_present(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(gp, "IS_WIN", True)
    monkeypatch.setattr(gp, "_first_existing", lambda n, p: "C:/Sumatra.exe")
    monkeypatch.setattr(gp.subprocess, "run",
                        lambda cmd, **k: calls.append(cmd) or type("R", (), {"returncode": 0, "stderr": ""})())
    ok, _ = gp.print_pdf(tmp_path / "a.pdf", "Lab Printer")
    assert ok and calls[0][:3] == ["C:/Sumatra.exe", "-print-to", "Lab Printer"] and "-silent" in calls[0]


def test_posix_print_uses_lp(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(gp, "IS_WIN", False)
    monkeypatch.setattr(gp.subprocess, "run",
                        lambda cmd, **k: calls.append(cmd) or type("R", (), {"returncode": 0, "stderr": ""})())
    assert gp.print_pdf(tmp_path / "a.pdf", "LAB-1")[0]
    assert calls[0][:3] == ["lp", "-d", "LAB-1"]


def _proc(rc=0):
    return type("R", (), {"returncode": rc, "stderr": "", "stdout": ""})()


def test_same_file_name_in_two_folders_never_prints_the_wrong_students_work(tmp_path, monkeypatch, capsys):
    """Two students' essay.docx: if the second conversion fails, the first one's PDF
    must not be printed in its place."""
    for who in ("a", "b"):
        (tmp_path / who).mkdir()
        (tmp_path / who / "essay.docx").write_bytes(b"x")
    monkeypatch.setattr(gp, "list_printers", lambda: ["LAB-1"])
    monkeypatch.setattr(gp, "IS_WIN", False)
    monkeypatch.setattr(gp, "IS_MAC", False)
    monkeypatch.setattr(gp, "_first_existing", lambda n, p: "soffice")
    converted = []

    def fake_run(cmd, **k):
        if cmd[0] == "soffice":
            outdir = Path(cmd[cmd.index("--outdir") + 1])
            if not converted:  # only the first conversion works
                (outdir / "essay.pdf").write_bytes(b"pdf")
            converted.append(cmd[-1])
        return _proc()

    printed = []
    monkeypatch.setattr(gp.subprocess, "run", fake_run)
    monkeypatch.setattr(gp, "print_pdf", lambda pdf, pr: printed.append(pdf) or (True, "ok"))
    assert gp.run([tmp_path], "LAB-1", apply=True) == 1
    assert len(printed) == 1
    assert "1 sent" in capsys.readouterr().out


def test_word_conversion_on_windows_survives_an_apostrophe(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(gp, "IS_WIN", True)
    monkeypatch.setattr(gp, "IS_MAC", False)
    monkeypatch.setattr(gp, "_first_existing", lambda n, p: None)
    monkeypatch.setattr(gp.subprocess, "run", lambda cmd, **k: calls.append(cmd) or _proc())
    gp.convert_to_pdf(tmp_path / "O'Brien essay.docx", tmp_path)
    ps = calls[0][-1]
    assert "O''Brien essay.docx" in ps and "O'Brien" not in ps.replace("O''Brien", "")


def test_printto_on_windows_survives_an_apostrophe(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(gp, "IS_WIN", True)
    monkeypatch.setattr(gp, "_first_existing", lambda n, p: None)
    monkeypatch.setattr(gp.subprocess, "run", lambda cmd, **k: calls.append(cmd) or _proc())
    gp.print_pdf(tmp_path / "O'Brien.pdf", "Bob's Printer")
    ps = calls[0][-1]
    assert "O''Brien.pdf" in ps and "Bob''s Printer" in ps


def test_version_flag(capsys):
    with pytest.raises(SystemExit) as e:
        gp.main(["--version"])
    assert e.value.code == 0 and "canvas-toolbox" in capsys.readouterr().out

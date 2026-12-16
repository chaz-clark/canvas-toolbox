"""#902: files a student attached to their own submission comments are downloaded
into submissions_raw/ keyed by user_id, and de-identified with the rest."""
from __future__ import annotations

import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import grader_fetch as gf  # noqa: E402
import grader_reidentify as gr  # noqa: E402


def _att(i, name):
    return {"id": i, "filename": name, "url": f"https://canvas.invalid/files/{i}/download"}


SUBS = [
    {"user_id": 900001, "user": {"display_name": "Sarah (fake name)"}, "submission_comments": [
        {"author_id": 900001, "attachments": [_att(71, "revised.ipynb"), _att(72, "notes.pdf")]},
        {"author_id": 5, "attachments": [_att(73, "rubric-feedback.pdf")]},      # the instructor
    ]},
    {"user_id": 900002, "user": {"display_name": "Test Student"}, "submission_comments": [
        {"author_id": 900002, "attachments": [_att(74, "test.pdf")]}]},
    {"user_id": 900003, "user": {"display_name": "Raj (fake name)"},
     "submission_comments": [{"author_id": 900003, "comment": "thanks"}]},
]


def _stub(monkeypatch, fail_ids=()):
    got = []

    def fake(att, headers, out):
        if att["id"] in fail_ids:
            raise requests.HTTPError(response=type("R", (), {"status_code": 403})())
        out.write_bytes(b"x")
        got.append(out.name)
        return 1
    monkeypatch.setattr(gf, "download_attachment", fake)
    return got


def test_only_a_students_own_comment_files_are_saved_by_user_id(monkeypatch, tmp_path, capsys):
    got = _stub(monkeypatch)
    files, ok, kept, failed = gf.fetch_comment_attachments(SUBS, {}, tmp_path, "CC")
    assert files == {"900001": ["CC_900001_c71.ipynb", "CC_900001_c72.pdf"],
                     "900002": ["CC_900002_c74.pdf"]}
    assert (ok, kept, failed) == (3, 0, 0) and "CC_900001_c73.pdf" not in got
    out = capsys.readouterr().out
    assert "fake name" not in out and "revised" not in out and "notes" not in out
    # re-identification reads the user_id from these names, as for any other file
    keys = gr.build_user_to_keys({"K1": "CC_900001_c71.ipynb", "K2": "CC_900001_c72.pdf"})
    assert keys == {900001: ["K1", "K2"]}


def test_a_second_run_keeps_what_is_there_and_a_refusal_is_counted(monkeypatch, tmp_path):
    (tmp_path / "CC_900001_c71.ipynb").write_text("{}")
    _stub(monkeypatch, fail_ids=(72,))
    files, ok, kept, failed = gf.fetch_comment_attachments(SUBS, {}, tmp_path, "CC")
    assert files["900001"] == ["CC_900001_c71.ipynb"] and (ok, kept, failed) == (1, 1, 1)


def test_test_student_only_keeps_to_the_test_student(monkeypatch, tmp_path):
    _stub(monkeypatch)
    files, *_ = gf.fetch_comment_attachments(SUBS, {}, tmp_path, "CC", test_student_only=True)
    assert files == {"900002": ["CC_900002_c74.pdf"]}


def test_a_folder_of_notebooks_and_a_pdf_runs_both_adapters(tmp_path):
    for n in ("CC_900001.ipynb", "CC_900004.ipynb", "CC_900001_c72.pdf"):
        (tmp_path / n).write_text("x")
    assert gf.detect_adapter(tmp_path) == "mixed_or_unknown"
    assert gf.folder_adapters(tmp_path) == ["pdf", "jupyter"]
    (tmp_path / "CC_900005.html").write_text("<p>x</p>")
    assert gf.folder_adapters(tmp_path)[0] == "text"

"""#914 item 6: course_quality_check --fix deletes duplicates directly (the course
folder can't delete) and never picks a date; a date outside the term names the item's
file in the course folder, where it's changed before Canvas is updated."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import course_quality_check as cqc  # noqa: E402


def _folder(tmp_path, monkeypatch, cid="7"):
    (tmp_path / ".canvas").mkdir()
    (tmp_path / "canvas-copy" / "week-1-fake").mkdir(parents=True)
    (tmp_path / ".canvas" / "index.json").write_text(json.dumps({"files": {
        "canvas-copy/week-1-fake/lab-fake.json": {"type": "Assignment", "canvas_id": 150},
        "canvas-copy/week-1-fake/quiz-fake.json": {"type": "Quiz", "canvas_id": 77}}}))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CANVAS_COURSE_ID", cid)


def _item(**kw):
    return {"type": "date_out_of_window", "item_type": "assignment", "canvas_id": 150,
            "field": "due_at", "note": "Assignment 'Lab (fake)' due_at=2027-06-01 is outside "
            "course window", **kw}


def test_a_date_outside_the_term_names_its_file(tmp_path, monkeypatch, capsys):
    _folder(tmp_path, monkeypatch)
    cqc._apply_fixes("7", {"auto_fixable": [_item()]})
    out = capsys.readouterr().out
    assert "Set due_at in its file in the course folder (canvas-copy/week-1-fake/lab-fake.json)" in out
    assert "canvas_sync --update canvas-copy/week-1-fake/lab-fake.json" in out


def test_a_quiz_and_a_quizs_assignment_find_the_quiz_file(tmp_path, monkeypatch):
    _folder(tmp_path, monkeypatch)
    q = "canvas-copy/week-1-fake/quiz-fake.json"
    assert cqc._folder_files("7", _item(item_type="quiz", canvas_id=77)) == [q]
    assert cqc._folder_files("7", _item(canvas_id=999, quiz_id=77)) == [q]


def test_an_item_in_two_modules_names_the_copy_to_refresh(tmp_path, monkeypatch, capsys):
    _folder(tmp_path, monkeypatch)
    idx = json.loads(Path(".canvas/index.json").read_text())
    idx["files"]["canvas-copy/week-2-fake/lab-fake.json"] = {"type": "Assignment", "canvas_id": 150}
    Path(".canvas/index.json").write_text(json.dumps(idx))
    cqc._apply_fixes("7", {"auto_fixable": [_item()]})
    assert "refresh its other copy (canvas_sync --pull canvas-copy/week-2-fake/lab-fake.json)" \
        in capsys.readouterr().out


def test_another_courses_item_is_changed_in_canvas(tmp_path, monkeypatch, capsys):
    _folder(tmp_path, monkeypatch, cid="8")   # e.g. --master from a section's folder
    cqc._apply_fixes("7", {"auto_fixable": [_item()]})
    assert "doesn't have its file, so change it in Canvas" in capsys.readouterr().out


def test_no_date_is_ever_sent(tmp_path, monkeypatch):
    _folder(tmp_path, monkeypatch)
    monkeypatch.setattr(cqc.requests, "put", lambda *a, **k: (_ for _ in ()).throw(AssertionError))
    monkeypatch.setattr(cqc.requests, "delete", lambda *a, **k: (_ for _ in ()).throw(AssertionError))
    cqc._apply_fixes("7", {"auto_fixable": [_item()]})

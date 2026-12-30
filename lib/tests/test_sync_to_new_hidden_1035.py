"""Tests — a new course never assigns the old course's hidden work to everyone (#1035).

The Assign-to cards can't come along (they name the old course's students and
sections), so work limited to them is created unpublished and listed for the instructor.
"""
import json
import sys
from pathlib import Path

import pytest

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import _assign_to_cards  # noqa: E402
import sync_to_new as stn  # noqa: E402


def _cards(limited, overrides=()):
    return _assign_to_cards.cards({"only_visible_to_overrides": limited, "overrides": list(overrides)}, {})


def _files(tmp_path, **items):
    files = {}
    for name, data in items.items():
        fp = tmp_path / f"{name}.json"
        fp.write_text(json.dumps({"name": name, "due_at": "2027-01-10T06:59:00Z", **data}), encoding="utf-8")
        files[str(fp)] = {"type": "Assignment", "title": name, "published": data.get("published")}
    return files


@pytest.fixture
def sent(monkeypatch):
    out = {}

    def fake_post(url, payload, token, title=None, **kwargs):
        out[title] = payload["assignment"]
        return {"success": True, "data": {"id": len(out)}}
    monkeypatch.setattr(stn, "_post", fake_post)
    return out


def test_hidden_work_is_created_unpublished_and_other_work_as_it_was(tmp_path, sent):
    files = _files(tmp_path,
                   Reserve={"published": True, "assign_to": _cards(True)},
                   Essay={"published": True, "assign_to": _cards(False)},
                   Older={"published": True})
    stn.create_assignments_in_modules("https://x", "9", files, {}, {}, "tok")
    assert {t: a["published"] for t, a in sent.items()} == {
        "Reserve": False, "Essay": True, "Older": True}


def test_it_lists_hidden_work_with_who_it_was_assigned_to(tmp_path):
    files = _files(tmp_path,
                   Reserve={"published": True, "assign_to": _cards(True)},
                   Retake={"published": True, "assign_to": _cards(True, [{"student_ids": [1, 2]}])},
                   Draft={"published": False, "assign_to": _cards(True)},
                   Essay={"published": True, "assign_to": _cards(False)})
    files[str(tmp_path / "gone.json")] = {"type": "Assignment", "title": "Gone"}
    lines = "\n".join(stn.hidden_work_lines(files))
    assert "Reserve (was assigned to no one)" in lines
    assert "Retake (was assigned to 2 students)" in lines
    assert "Draft" in lines                       # unpublished, but publishing it shows it to everyone
    assert "Essay" not in lines and "Gone" not in lines


def test_a_hidden_new_quiz_is_listed_too(tmp_path):
    files = _files(tmp_path, Quiz={"published": True, "assign_to": _cards(True)})
    next(iter(files.values()))["type"] = "NewQuiz"
    assert "Quiz (was assigned to no one)" in "\n".join(stn.hidden_work_lines(files))


def test_it_says_when_the_course_folder_doesnt_record_who_work_is_assigned_to(tmp_path):
    lines = "\n".join(stn.hidden_work_lines(_files(tmp_path, Older={"published": True})))
    assert "doesn't say who 1 published assignment" in lines and "Older" in lines


def test_nothing_is_said_when_nothing_is_hidden(tmp_path):
    assert stn.hidden_work_lines(_files(tmp_path, Essay={"published": True, "assign_to": _cards(False)})) == []


def test_the_preview_lists_it(tmp_path, capsys):
    files = _files(tmp_path, Reserve={"published": True, "assign_to": _cards(True)})
    stn.preview_restoration({"modules": [], "files": files})
    out = capsys.readouterr().out
    assert "Reserve (was assigned to no one)" in out
    assert "✓ Reserve" not in out and "○ Reserve" in out


def test_a_resumed_run_says_when_hidden_work_is_already_published(tmp_path, monkeypatch):
    """A run from before #1035 made it published; --resume reuses it as it is."""
    monkeypatch.setattr(stn, "RESULTS", {})
    files = _files(tmp_path, Reserve={"published": True, "assign_to": _cards(True)},
                   Essay={"published": True, "assign_to": _cards(False)})
    monkeypatch.setattr(stn, "_post", lambda *a, **k: {
        "success": True, "data": {"id": 3, "published": True, "_reused": True}})
    made = stn.create_assignments_in_modules("https://x", "9", files, {}, {}, "tok")
    lines = "\n".join(stn.hidden_work_lines(files, made))
    assert "Check now (1)" in lines and "Reserve" in lines
    assert "unpublished in the new course" not in lines and "Essay" not in lines


def test_the_closing_report_leaves_out_what_wasnt_created(tmp_path):
    files = _files(tmp_path, Reserve={"published": True, "assign_to": _cards(True)})
    assert stn.hidden_work_lines(files, {}) == []

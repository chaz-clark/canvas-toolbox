"""The AI reminds the instructor to update Canvas when course changes are waiting (#805,
spec #804).

The course sync tool's status check decides what is waiting (no Canvas call). The
reminder names the items in course words and the course they go to, stays quiet after
"not yet" until more changes arrive, and can be turned off for one course.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "lib" / "tools"
sys.path.insert(0, str(TOOLS))

import canvas_sync  # noqa: E402
import update_reminder as ur  # noqa: E402


def _h(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


@pytest.fixture
def course(tmp_path, monkeypatch):
    """A course folder whose last update to Canvas recorded two pages and an assignment."""
    monkeypatch.chdir(tmp_path)
    mod = tmp_path / "course" / "week-3"
    mod.mkdir(parents=True)
    files = {
        "course/week-3/overview.html": ("Page", "Week 3 overview (fake)", "<p>old</p>"),
        "course/week-3/lab-3.json": ("Assignment", "Lab 3 (fake)", '{"points": 10}'),
        "course/week-3/notes.html": ("Page", "Notes (fake)", "<p>same</p>"),
    }
    index = {"files": {}}
    for fp, (kind, title, text) in files.items():
        p = tmp_path / fp
        p.write_text(text, encoding="utf-8")
        index["files"][fp] = {"type": kind, "title": title, "hash": _h(p)}
    course_json = tmp_path / "course" / "_course.json"
    course_json.write_text(json.dumps({"name": "FAKE 101 (S1)"}), encoding="utf-8")
    index["course_hash"] = canvas_sync._course_pushable_hash(course_json)
    (tmp_path / ".canvas").mkdir()
    (tmp_path / ".canvas" / "index.json").write_text(json.dumps(index), encoding="utf-8")
    return tmp_path


def _edit(course, fp, text):
    (course / fp).write_text(text, encoding="utf-8")


def test_pending_changes_is_what_the_status_check_reports(course):
    _edit(course, "course/week-3/overview.html", "<p>new</p>")
    changes = canvas_sync.pending_changes()
    assert [fp for fp, _ in changes["changed"]] == ["course/week-3/overview.html"]
    assert changes["special"] == [] and changes["missing"] == []


def test_nothing_waiting_asks_nothing(course):
    assert ur.question() is None


def test_the_question_names_the_items_and_the_course(course):
    _edit(course, "course/week-3/overview.html", "<p>new</p>")
    _edit(course, "course/week-3/lab-3.json", '{"points": 12}')
    q = ur.question()
    assert 'The page "Week 3 overview (fake)"' in q
    assert 'the assignment "Lab 3 (fake)"' in q
    assert "FAKE 101 (S1)" in q
    assert "Update Canvas" in q
    assert "Notes (fake)" not in q


def test_a_new_quiz_is_called_a_quiz_and_unknown_kinds_an_item(course):
    index_path = course / ".canvas" / "index.json"
    index = json.loads(index_path.read_text(encoding="utf-8"))
    for fp, kind, title in (("course/week-3/midterm.json", "NewQuiz", "Midterm (fake)"),
                            ("course/week-3/odd.json", "Mystery", "Odd (fake)")):
        (course / fp).write_text("{}", encoding="utf-8")
        index["files"][fp] = {"type": kind, "title": title, "hash": "stale"}
    index_path.write_text(json.dumps(index), encoding="utf-8")
    q = ur.question()
    assert 'quiz "Midterm (fake)"' in q and 'item "Odd (fake)"' in q
    assert "newquiz" not in q.lower() and "mystery" not in q.lower()


def test_not_yet_keeps_it_quiet_until_more_changes(course):
    _edit(course, "course/week-3/overview.html", "<p>new</p>")
    ur.not_yet()
    assert ur.question() is None
    _edit(course, "course/week-3/lab-3.json", '{"points": 12}')
    q = ur.question()
    assert "Lab 3 (fake)" in q and "Week 3 overview (fake)" in q  # the bigger set


def test_editing_the_same_file_again_counts_as_more(course):
    _edit(course, "course/week-3/overview.html", "<p>new</p>")
    ur.not_yet()
    _edit(course, "course/week-3/overview.html", "<p>newer</p>")
    assert ur.question() is not None


def test_a_smaller_set_after_not_yet_stays_quiet(course):
    _edit(course, "course/week-3/overview.html", "<p>new</p>")
    _edit(course, "course/week-3/lab-3.json", '{"points": 12}')
    ur.not_yet()
    _edit(course, "course/week-3/lab-3.json", '{"points": 10}')  # back as Canvas has it
    assert ur.question() is None


def test_a_new_session_asks_again_after_an_earlier_not_yet(course):
    _edit(course, "course/week-3/overview.html", "<p>new</p>")
    ur.not_yet()
    assert ur.question() is None
    assert "Week 3 overview (fake)" in ur.question(session_start=True)
    ur.set_off(True)
    assert ur.question(session_start=True) is None  # off still wins


def test_off_for_this_course_until_turned_back_on(course):
    _edit(course, "course/week-3/overview.html", "<p>new</p>")
    ur.set_off(True)
    assert ur.question() is None
    ur.set_off(False)
    assert ur.question() is not None


def test_a_folder_never_refreshed_from_canvas_says_nothing(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert ur.question() is None


def test_the_question_says_what_to_run_for_each_answer(course):
    _edit(course, "course/week-3/overview.html", "<p>new</p>")
    q = ur.question()
    assert "--not-yet" in q and "--off" in q


def _cli(course, *args):
    return subprocess.run([sys.executable, str(TOOLS / "update_reminder.py"), *args],
                          cwd=course, capture_output=True, text=True, timeout=60)


def test_the_command_line(course):
    assert _cli(course, "--check").stdout.strip() == ""
    _edit(course, "course/week-3/overview.html", "<p>new</p>")
    assert "Week 3 overview (fake)" in _cli(course, "--check").stdout
    assert _cli(course, "--not-yet").returncode == 0
    assert _cli(course, "--check").stdout.strip() == ""
    assert "Week 3 overview (fake)" in _cli(course, "--session-start").stdout
    assert _cli(course, "--off").returncode == 0 and _cli(course, "--on").returncode == 0


def test_declared_with_a_summary_in_course_build():
    import yaml
    pkg = yaml.safe_load((ROOT / "agent-packages" / "course-design" / "manifest.yaml")
                         .read_text(encoding="utf-8"))
    entry = next(t for t in pkg["tools"] if t["command"] == "lib/tools/update_reminder.py")
    assert entry["effect"] == "local_write" and entry["skill"] == "course-build"


def test_the_skills_name_the_breakpoints():
    for skill in ("course-build", "improve", "planning-interview"):
        text = " ".join((ROOT / "skills" / skill / "SKILL.md").read_text(encoding="utf-8").split())
        assert "update_reminder.py --check" in text, skill
    build = " ".join((ROOT / "skills" / "course-build" / "SKILL.md").read_text(encoding="utf-8").split())
    assert "--session-start" in build and "update_reminder.py --on" in build


def test_the_rules_carry_it_and_the_incident_story_left_course_copies():
    import merge_cleanup as m
    agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    copy = m.course_constitution(agents)
    assert "update_reminder.py --check" in " ".join(copy.split())
    learned = ROOT / "lib/agents/knowledge/learned/2026-07-28_names-read-and-names-printed.md"
    assert "2026-07-28" not in copy and "2026-07-28, printing" in learned.read_text(encoding="utf-8")


def test_the_glossary_names_the_reminder():
    text = (ROOT / "knowledge" / "glossary.md").read_text(encoding="utf-8")
    assert "**Update reminder**:" in text

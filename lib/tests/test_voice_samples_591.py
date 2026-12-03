"""Tests: your own past comments, names removed, for a voicing profile (#591).

Names below are visibly fake placeholders (AGENTS.md → placeholder names).
Canvas is stubbed: `_get_paged` answers by path, and nothing but reads exist.
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import grader_voice_samples as gvs  # noqa: E402
from grader_push import DEPRECATED_DISCLOSURE_TAGS, DISCLOSURE_TAGS  # noqa: E402

ME = 7
ROSTER_USERS = [
    {"id": 1, "name": "Zaphodina Fakename", "short_name": "Zaphodina Fakename",
     "sortable_name": "Fakename, Zaphodina"},
    {"id": 2, "name": "Quorbin Testperson", "short_name": "Q-Bo",
     "sortable_name": "Testperson, Quorbin"},
    {"id": ME, "name": "Professor Placeholdery", "short_name": "Prof Placeholdery",
     "sortable_name": "Placeholdery, Professor"},
]
TAG = DISCLOSURE_TAGS["ai"]


def _subs():
    return [
        {"assignment_id": 10, "user_id": 1, "submission_comments": [
            {"author_id": ME, "created_at": "2025-02-01", "comment": "Nice work, Zaphodina. Tighten the chart labels."},
            {"author_id": 1, "created_at": "2025-02-02", "comment": "Thanks! - Zaphodina"},  # the student's
            {"author_id": 99, "created_at": "2025-02-03", "comment": "TA note"},          # a TA's
            {"author_id": ME, "created_at": "2025-02-04", "comment": f"Drafted words.\n\n{TAG}"},
        ]},
        {"assignment_id": 11, "user_id": 2, "submission_comments": [
            {"author_id": ME, "created_at": "2025-03-01", "comment": "Quorbin, compare with Zaphodina's approach. - Prof Placeholdery"},
            {"author_id": ME, "created_at": "2025-03-02", "comment": "unsent", "draft": True},
            {"author_id": ME, "created_at": "2025-03-03", "comment": "   "},
        ]},
    ]


COURSES = {
    "500": {"id": 500, "course_code": "ITM 327", "name": "ITM 327 Winter 2027",
            "term": {"name": "Winter 2027"}, "total_students": 30},
    "301": {"id": 301, "course_code": "ITM 327", "name": "ITM 327 Fall 2024",
            "term": {"name": "Fall 2024"}, "concluded": True},
    "302": {"id": 302, "course_code": "ITM327-01", "name": "ITM 327 Spring 2025",
            "term": {"name": "Spring 2025"}, "concluded": True},
    "303": {"id": 303, "course_code": "DS 250", "name": "DS 250 Fall 2024",
            "term": {"name": "Fall 2024"}, "concluded": True},
    "304": {"id": 304, "course_code": "ITM 327", "name": "ITM 327 Master",
            "term": {"name": "Default Term"}, "template": True},
}


def _canvas(monkeypatch, *, teacher=True, subs=None, calls=None):
    calls = [] if calls is None else calls

    def fake(base, headers, path, params=None):
        calls.append(path)
        if path.startswith("/courses/") and path.count("/") == 2:
            return [COURSES[path.split("/")[2]]]
        if path == "/users/self":
            return [{"id": ME, "name": "Professor Placeholdery"}]
        if path.endswith("/enrollments"):
            return [{"type": "TeacherEnrollment"}] if teacher else [{"type": "TaEnrollment"}]
        if path.endswith("/users"):
            return ROSTER_USERS
        if path.endswith("/assignments"):
            return [{"id": 10, "name": "Lab 1"}, {"id": 11, "name": "Lab 2"}]
        if path.endswith("/students/submissions"):
            return _subs() if subs is None else subs
        raise AssertionError(f"unexpected read {path}")
    monkeypatch.setattr(gvs, "_get_paged", fake)
    return calls


@pytest.fixture
def course_folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    monkeypatch.setenv("CANVAS_BASE_URL", "https://canvas.example.edu")
    monkeypatch.setenv("CANVAS_API_TOKEN", "fake-token")
    monkeypatch.setenv("CANVAS_COURSE_ID", "500")
    return tmp_path


# --- the pieces ------------------------------------------------------------------

@pytest.mark.parametrize("tag", list(DISCLOSURE_TAGS.values()) + list(DEPRECATED_DISCLOSURE_TAGS))
def test_every_disclosure_tag_old_or_new_is_spotted(tag):
    assert gvs.has_disclosure_tag(f"Good start.\n\n{tag}")


def test_an_untagged_comment_is_not_spotted():
    assert not gvs.has_disclosure_tag("Good start. Tighten the labels.")


@pytest.mark.parametrize("code,key", [
    ("ITM 327", "ITM327"), ("itm327", "ITM327"), ("ITM 327 Fall 2025", "ITM327"),
    ("DS-250-01", "DS250"), ("CSE 110A", "CSE110A")])
def test_course_codes_match_whatever_the_spacing_or_term(code, key):
    assert gvs.course_key(code) == key


NOW = "2026-12-03T00:00:00Z"


@pytest.mark.parametrize("course,kind", [
    ({"blueprint": True, "name": "X"}, "Blueprint"),
    ({"template": True, "name": "X"}, "Master"),
    ({"name": "X", "term": {"name": "Fall 2025", "end_at": "2025-12-20T00:00:00Z"}}, "concluded"),
    ({"name": "X", "workflow_state": "completed"}, "concluded"),
    ({"name": "X", "concluded": True}, "concluded"),
    ({"name": "My Sandbox", "term": {"name": "Winter 2027"}}, "sandbox course"),
    ({"name": "ITM 327 Master", "term": {"name": "Winter 2027"}}, "Master"),
    ({"name": "X", "term": {"name": "Default Term"}, "total_students": 0}, "sandbox course"),
    ({"name": "X", "term": {"name": "Winter 2027"}, "total_students": 30}, "current"),
])
def test_course_kind(course, kind):
    assert gvs.course_kind(course, NOW) == kind


def test_only_your_sent_untagged_comments_are_kept_and_every_name_is_removed():
    roster = ["Zaphodina Fakename", "Quorbin Testperson", "Q-Bo", "Professor Placeholdery",
              "Prof Placeholdery"]
    assignments, n, leaks = gvs.gather_course(_subs(), {10: "Lab 1", 11: "Lab 2"}, ME, roster)
    assert leaks == 0
    assert n == {"yours": 5, "kept": 2, "tagged": 1, "draft": 1, "empty": 1}
    text = json.dumps(assignments)
    for name in ("Zaphodina", "Quorbin", "Placeholdery", "TA note", "Thanks", "Drafted", "unsent"):
        assert name not in text
    assert [a["assignment"] for a in assignments] == ["Lab 1", "Lab 2"]
    assert "Tighten the chart labels." in assignments[0]["comments"][0]
    assert set(assignments[0]) == {"assignment", "comments"}  # no codes, scores or dates


def test_a_name_left_in_a_title_counts_as_a_leak(monkeypatch):
    monkeypatch.setattr(gvs, "scrub_comment", lambda text, roster: (text, 0))
    _, _, leaks = gvs.gather_course(_subs(), {10: "Zaphodina's makeup lab"}, ME, ["Zaphodina Fakename"])
    assert leaks >= 2


# --- a whole run -----------------------------------------------------------------

def test_a_run_saves_name_free_samples_grouped_by_course_and_prints_counts_only(course_folder, monkeypatch, capsys):
    _canvas(monkeypatch)
    assert gvs.main(["--course-ids", "301,302"]) == 0
    out = capsys.readouterr()
    saved = json.loads((course_folder / "grading" / "voice_samples.json").read_text())
    assert [c["course_id"] for c in saved["courses"]] == [301, 302]
    assert saved["courses"][0]["assignments"][0]["assignment"] == "Lab 1"
    assert "can't be spotted" in saved["note"]
    for leak in ("Zaphodina", "Quorbin", "Placeholdery", "Tighten", "Lab 1"):
        assert leak not in out.out + out.err  # ids and counts only on screen
    assert "course 301: 5 of your comments, 2 kept" in out.out
    assert "1 with a disclosure tag" in out.out
    gi = (course_folder / "grading" / ".gitignore").read_text()
    assert "*" in gi.splitlines()  # the same .gitignore grading setup writes


def test_a_selective_grading_gitignore_gets_one_line_for_the_samples(course_folder, monkeypatch):
    (course_folder / "grading").mkdir()
    template = (_TOOLS_DIR.parent.parent / "scaffold" / "grading" / ".gitignore").read_text()
    template = template.replace("voice_samples.json", "")  # an older copy of the template
    (course_folder / "grading" / ".gitignore").write_text(template)
    _canvas(monkeypatch)
    assert gvs.main(["--course-ids", "301"]) == 0
    after = (course_folder / "grading" / ".gitignore").read_text()
    assert after.startswith(template) and after.rstrip().endswith("voice_samples.json")
    assert gvs.out_path_refusal(Path("grading/voice_samples.json")) is None


def test_the_grading_template_ignores_the_samples():
    template = (_TOOLS_DIR.parent.parent / "scaffold" / "grading" / ".gitignore").read_text()
    assert "voice_samples.json" in template.splitlines()


def test_a_name_surviving_the_scrub_saves_nothing(course_folder, monkeypatch, capsys):
    _canvas(monkeypatch)
    monkeypatch.setattr(gvs, "scrub_comment", lambda text, roster: (text, 0))
    assert gvs.main(["--course-ids", "301"]) == 1
    assert not (course_folder / "grading" / "voice_samples.json").exists()
    out = capsys.readouterr()
    assert "Zaphodina" not in out.out + out.err


def test_a_course_where_you_arent_the_teacher_is_skipped(course_folder, monkeypatch, capsys):
    calls = _canvas(monkeypatch, teacher=False)
    assert gvs.main(["--course-ids", "301"]) == 0
    assert "not read, because you weren't its instructor" in capsys.readouterr().out
    assert not any(p.endswith(("/users", "/students/submissions")) for p in calls)


def test_a_course_with_another_course_code_is_not_read(course_folder, monkeypatch, capsys):
    calls = _canvas(monkeypatch)
    assert gvs.main(["--course-ids", "301,303"]) == 0
    out = capsys.readouterr().out
    assert "course 303: not read, because it isn't this course (its course code is DS250, " \
           "this course's is ITM327)" in out
    assert "/courses/303/users" not in calls and "/courses/303/students/submissions" not in calls
    saved = json.loads((course_folder / "grading" / "voice_samples.json").read_text())
    assert [c["course_id"] for c in saved["courses"]] == [301]


def test_a_master_course_is_not_read(course_folder, monkeypatch, capsys):
    calls = _canvas(monkeypatch)
    gvs.main(["--course-ids", "304"])
    assert "course 304: not read, because it's a Master, not a Course Section" in capsys.readouterr().out
    assert "/courses/304/users" not in calls


def test_without_this_folders_course_id_nothing_is_read(course_folder, monkeypatch, capsys):
    monkeypatch.delenv("CANVAS_COURSE_ID")
    calls = _canvas(monkeypatch)
    assert gvs.main(["--course-ids", "301"]) == 2
    assert calls == [] and "Nothing was read" in capsys.readouterr().err


def test_when_git_cant_be_asked_inside_a_git_folder_nothing_is_saved(course_folder, monkeypatch, capsys):
    def no_git(*a, **k):
        raise OSError("git not found")
    monkeypatch.setattr(gvs.subprocess, "run", no_git)
    calls = _canvas(monkeypatch)
    assert gvs.main(["--course-ids", "301", "--out", "grading/voice_samples.json"]) == 2
    assert "couldn't ask git" in capsys.readouterr().err and calls == []


def test_version_flag(capsys):
    with pytest.raises(SystemExit) as e:
        gvs.main(["--version"])
    assert e.value.code == 0 and "grader_voice_samples" in capsys.readouterr().out


def test_more_than_three_courses_is_refused_before_reading(course_folder, monkeypatch, capsys):
    calls = _canvas(monkeypatch)
    assert gvs.main(["--course-ids", "1,2,3,4"]) == 2
    assert calls == [] and "at most 3" in capsys.readouterr().err


def test_no_courses_named_is_refused(course_folder, monkeypatch):
    _canvas(monkeypatch)
    assert gvs.main([]) == 2


def test_a_path_git_would_commit_is_refused(course_folder, monkeypatch, capsys):
    calls = _canvas(monkeypatch)
    assert gvs.main(["--course-ids", "301", "--out", "notes/voice.json"]) == 2
    assert "isn't ignored by git" in capsys.readouterr().err
    assert calls == [] and not (course_folder / "notes" / "voice.json").exists()


def test_a_path_git_ignores_is_fine(course_folder, monkeypatch):
    (course_folder / ".gitignore").write_text("private/\n")
    _canvas(monkeypatch)
    assert gvs.main(["--course-ids", "301", "--out", "private/voice.json"]) == 0
    assert (course_folder / "private" / "voice.json").exists()


def test_reading_another_course_gives_the_read_only_notice(course_folder, monkeypatch, capsys):
    _canvas(monkeypatch)
    gvs.main(["--course-ids", "301"])
    assert "Read-only; proceeding" in capsys.readouterr().err


def test_find_lists_your_course_sections_with_this_code_newest_first(course_folder, monkeypatch, capsys):
    def fake(base, headers, path, params=None):
        if path == "/courses/500":
            return [{"id": 500, "course_code": "ITM 327"}]
        assert path == "/courses" and params["enrollment_type"] == "teacher"
        assert "completed" in params["state[]"] and "concluded" in params["include[]"]
        return [
            {"id": 304, "course_code": "ITM 327", "name": "ITM 327 Master", "template": True},
            {"id": 305, "course_code": "ITM 327", "name": "ITM 327 Sandbox",
             "term": {"name": "Winter 2027", "start_at": "2027-01-05"}},
            {"id": 301, "course_code": "ITM 327", "name": "ITM 327 Fall 2024",
             "term": {"name": "Fall 2024", "start_at": "2024-09-01", "end_at": "2024-12-20T00:00:00Z"}},
            {"id": 500, "course_code": "ITM327", "name": "ITM 327 Winter 2027",
             "term": {"name": "Winter 2027", "start_at": "2027-01-05"}, "total_students": 30},
            {"id": 302, "course_code": "ITM 327-01", "name": "ITM 327 Spring 2025",
             "term": {"name": "Spring 2025", "start_at": "2025-04-01", "end_at": "2025-07-20T00:00:00Z"}},
            {"id": 900, "course_code": "DS 250", "name": "DS 250"},
        ]
    monkeypatch.setattr(gvs, "_get_paged", fake)
    assert gvs.main(["--find"]) == 0
    out = capsys.readouterr().out
    ids = [line.split()[0] for line in out.splitlines() if line.startswith("  ")]
    assert ids == ["500", "302", "301"]
    assert "(this folder's course)" in out and "concluded" in out and "current" in out
    assert "900" not in out and "304" not in out and "305" not in out


def test_the_tool_only_reads():
    src = (_TOOLS_DIR / "grader_voice_samples.py").read_text(encoding="utf-8")
    for verb in ("requests.post", "requests.put", "requests.delete", '"POST"', '"PUT"', '"DELETE"'):
        assert verb not in src


def test_the_guardian_lets_the_agent_read_the_samples():
    import grade_guardian as gg
    assert gg.evaluate("Read", {"file_path": "grading/voice_samples.json"}) is None
    assert gg.ask_reason("Bash", {"command": "uv run python lib/tools/grader_voice_samples.py "
                                             "--course-ids 301"}) is None

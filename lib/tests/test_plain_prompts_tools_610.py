"""Tests — every other tool that changes Canvas gets a plain prompt (#610, after the
grading tools in #623).

The fallback names the course (from the mirror) and no tool, flag or issue number.
A tool family gets its own sentence: accommodations first. A student is "one
student", never a name; the student's id from the command isn't repeated.
"""
import json
import re
import sys
from pathlib import Path

import pytest

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import grade_guardian as gg  # noqa: E402

T = "uv run python lib/tools/"


@pytest.fixture
def course(tmp_path, monkeypatch):
    (tmp_path / ".canvas").mkdir()
    (tmp_path / ".env").write_text("CANVAS_COURSE_ID=4242\n")
    (tmp_path / ".canvas" / "index.json").write_text(json.dumps({
        "course": {"canvas_id": 4242, "name": "Fake Course", "course_code": "ABC 101"},
        "files": {"m/lab.json": {"canvas_id": 77, "type": "Assignment", "title": "Lab 3 (fake)"}}}))
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
    return tmp_path


def _ask(cmd):
    return gg.ask_reason("Bash", {"command": T + cmd})


def test_the_fallback_names_the_course_and_no_tool(course):
    r = _ask("sync_to_new.py --apply")
    assert r.startswith("This changes ABC 101 in Canvas. Students may see it right away.")
    assert "sync_to_new" not in r and "--apply" not in r and not re.search(r"#\d+", r)


ACCOMMODATIONS = {
    "student_quiz_time_extension.py --user-id 900001 --multiplier 1.5 --all-timed --apply":
        "Give one student 1.5 times the usual time on timed quizzes in ABC 101.",
    "student_quiz_time_extension.py --user-id 900001 --quiz-id 5 --extra-attempts 1 --apply":
        "Give one student 1 more attempt in ABC 101.",
    "student_late_accommodation.py --user-id 900001 --apply":
        "Let one student submit late in ABC 101.",
    "student_late_accommodation.py --user-id 900001 --assignment-id 77 --apply":
        "Let one student submit late on 'Lab 3 (fake)' in ABC 101.",
    "student_late_accommodation.py --user-id 900001 --shift-by-days 3 --apply":
        "Reschedule one student's dates (available from, due and until) 3 days later in ABC 101.",
    "student_late_accommodation.py --user-id 900001 --shift 3 --apply":
        "Reschedule one student's dates (available from, due and until) 3 days later in ABC 101.",
    "student_late_accommodation.py --user-id 900001 --shift-by-days 0 --apply":
        "Let one student submit late in ABC 101.",
    "student_late_accommodation.py --user-id 900001 --remove --apply":
        "Take away one student's late grace or rescheduled dates in ABC 101.",
    "student_late_accommodation.py --user-id 900001 --rem --apply":
        "Take away one student's late grace or rescheduled dates in ABC 101.",
    "exempt_by_date.py --user-id 900001 --apply":
        "Excuse one student from the chosen assignments in ABC 101.",
    "exempt_by_date.py --user-id 900001 --undo --apply":
        "Take back all of one student's excused assignments in ABC 101.",
    "exempt_by_date.py --user-id 900001 --und --apply":
        "Take back all of one student's excused assignments in ABC 101.",
    "submit_on_behalf.py --user-id 900001 --assignment-id 77 --file x.pdf --apply":
        "Submit work for one student on 'Lab 3 (fake)' in ABC 101.",
    "submit_on_behalf.py --user-id 900001 --assignment-id 77 --file x.pdf --comment hi --apply":
        "Submit work for one student on 'Lab 3 (fake)' in ABC 101, with a comment they'll see.",
    "apply_sas_accommodations.py --file h.yaml --apply":
        "Apply the accommodation letters in this file, for each student it lists, in ABC 101.",
}


@pytest.mark.parametrize("cmd,opening", ACCOMMODATIONS.items())
def test_accommodations_say_what_changes_for_one_student(course, cmd, opening):
    r = _ask(cmd)
    assert r.startswith(opening), r
    assert "Allow" in r and "Deny" in r
    assert "900001" not in r and ".py" not in r and "/" not in r and not re.search(r"#\d+", r)


def test_a_preview_still_asks_nothing(course):
    assert _ask("student_quiz_time_extension.py --user-id 900001") is None


@pytest.mark.parametrize("bad", ["[]", '{"course": [1], "files": {"x": "y"}}', "not json", '{"files": [1]}'])
def test_a_broken_mirror_never_costs_the_prompt(course, bad):
    (course / ".canvas" / "index.json").write_text(bad)
    for cmd in ("canvas_sync.py --update", "exempt_by_date.py --user-id 9 --apply",
                "grader_push.py --challenge-dir g --assignment-id 77 --update"):
        r = _ask(cmd)
        assert r and "Allow" in r and "Deny" in r, cmd


# --- course content (#610, the next family) -------------------------------------

CONTENT = {
    "canvas_sync.py --update":
        ("Update ABC 101 in Canvas from your course folder: what you changed there (items, dates "
         "and settings) replaces what's in Canvas. Items changed in Canvas since your last refresh "
         "are left alone.", "Students see changes to published items right away."),  # #646
    "canvas_sync.py --upload syllabus.pdf":
        ("Upload files from your course folder to ABC 101's Files; a file with the same name is replaced.",
         "Students can see them unless their folder is hidden."),
    "canvas_sync.py --set-todo-dates dates.json":
        ("Set to-do dates on pages in ABC 101.", "Students see them in their to-do list right away."),
    "blueprint_sync.py --update":
        ("Update the Blueprint course from the Master course.",
         "Students in the Course Sections see it only after the Course Sections are updated from the Blueprint."),
    "canvas_shell_create.py --draft d.json --apply":
        ("Create a new item in ABC 101, unpublished where Canvas allows it.",
         "Students can't see an unpublished item."),
    "canvas_shell_create.py --place assignment --title X --module-id 3 --apply":
        ("Place an existing item into modules in ABC 101.", "Students see it there if it's published."),
    "canvas_shell_create.py --publish assignment --title X --apply":
        ("Publish an item in ABC 101, through the course folder when it has the item.",
         "Students can see it right away."),
    "course_homepage_build.py --schedule s.md --apply":
        ("Replace the home page of the course it's aimed at with one built from your schedule, "
         "through the course folder when there is one (made the front page if Canvas has "
         "none).", "Students see it right away."),
    "question_bank_update.py --bank-id 9 --find a --replace-with b --apply":
        ("Import a corrected copy of a question bank into ABC 101 and move every Classic Quiz "
         "drawing from the old bank to it; a quiz no student has taken is unpublished and "
         "published again.", "Students get it in quizzes nobody has taken right away, and "
         "in a taken quiz once you save it in Canvas."),
    "assign_to_dates.py --module 'Week 3' --until 2026-12-17 --apply":
        ("Change the Until date of the chosen assignments in ABC 101 and of their overrides; "
         "an assignment's own dates go through the course folder when it has the item.",
         "Students see the new dates right away."),
    "assign_to_dates.py --assignment-id 1 --until 2026-12-17 --due 2026-12-17 --only-later "
    "--remove-whole-course-override --apply":
        ("Change the Until and due dates of the chosen assignments in ABC 101 and of their "
         "overrides, only where the new date is later, and remove overrides that cover every "
         "student; an assignment's own dates go through the course folder when it has the "
         "item.", "Students see the new dates right away."),
    "assign_to_dates.py --assignment-id 1 --due 2026-12-17 --apply":
        ("Change the due date of the chosen assignments in ABC 101 and of their overrides; "
         "an assignment's own dates go through the course folder when it has the item.",
         "Students see the new dates right away."),
    "module_remove.py --module 'Week 9' --apply":
        ("Remove the module 'Week 9' from ABC 101. The work in it stays in the course; its text headers, "
         "links and external tools are deleted with it. It can't be brought back.",
         "Students stop seeing the module right away, and may be able to open published work that the "
         "module kept closed."),
    "assign_to_student_cards.py --include-groups --apply":
        ("Remove individual students' and groups' Assign-to cards from all graded work in ABC 101. They "
         "can't be brought back.", "Students in them get the Everyone card's dates right away. Work assigned "
         "only through Assign-to cards is taken from them, and a student exempted by one gets the work back."),
    "module_settings_sync.py --apply":
        ("Change module prerequisites and requirements in the Master course.",
         "Students see the new requirements right away."),
    "course_quality_check.py --fix":
        ("Delete duplicate items in ABC 101, keeping one of each; a deleted duplicate assignment "
         "takes its submissions and grades with it.", "Students stop seeing the extras right away."),
    "clo_catalog_import.py --write":
        ("Add the course's outcomes from the catalog to ABC 101.", "Students don't see outcomes on their own."),
    "export_imscc.py --output x.imscc":
        ("Export ABC 101 from Canvas as a package file.", "Nothing in the course changes."),
    "cb_snapshot.py":
        ("Save a snapshot of ABC 101: Canvas exports the course, and the zip stays in the course "
         "folder.", "Nothing in the course changes."),
    "cb_snapshot.py --output-dir ~/Backups":
        ("Save a snapshot of ABC 101: Canvas exports the course, and the zip is saved in "
         "~/Backups.", "Nothing in the course changes."),
}


@pytest.mark.parametrize("cmd,said", CONTENT.items())
def test_course_content_says_what_changes(course, cmd, said):
    r = _ask(cmd)
    sentence, when = said
    assert r.startswith(f"{sentence} {when}"), r
    assert "Allow" in r and ".py" not in r and "--" not in r and not re.search(r"#\d+", r)


def test_content_runs_not_yet_worded_keep_the_plain_fallback(course):
    for cmd in ("canvas_sync.py --rebind --apply", "sync_to_new.py --apply",
                "canvas_quiz_questions.py quiz.json --update"):
        assert _ask(cmd).startswith("This changes ABC 101 in Canvas."), cmd


# --- #625 review: the right branch, the right course, every part of a chain --------

def test_update_wins_over_upload_and_migration_keeps_the_fallback(course):
    assert _ask("canvas_sync.py --update --upload x.pdf").startswith("Update ABC 101 in Canvas")
    r = _ask("canvas_sync.py --migrate-from 1 --to 2 --apply --update")
    assert r.startswith("This changes the course it's aimed at in Canvas.")


@pytest.mark.parametrize("cmd", [
    "CANVAS_COURSE_ID=999 uv run python lib/tools/canvas_sync.py --update",
    "uv run python lib/tools/course_quality_check.py --fix --master",
    "uv run python lib/tools/course_quality_check.py --fix --course 555",
    "uv run python lib/tools/course_quality_check.py --fix --all",
])
def test_a_command_aimed_at_another_course_doesnt_name_the_folders(course, cmd):
    r = gg.ask_reason("Bash", {"command": cmd})
    assert "ABC 101" not in r and "the course it's aimed at" in r, r


def test_module_settings_name_their_target(course):
    assert "in course 555." in _ask("module_settings_sync.py --apply --target 555")


def test_a_chain_lists_every_change(course):
    r = gg.ask_reason("Bash", {"command": T + "canvas_sync.py --update && " + T + "blueprint_sync.py --update"})
    assert "Update ABC 101 in Canvas" in r and "Update the Blueprint course" in r
    assert r.count("Allow") == 1


# --- other grading tools, rubrics, peer review, sandbox (#610, the next family) ----

HELD = ("Students see them right away unless the assignment holds grades until you post them; "
        "students whose grades were already posted see them right away either way.")
GRADING_TOOLS = {
    "grader_standing.py --csv s.csv --assignment-id 77 --update":
        ("Update the standing column on 'Lab 3 (fake)' in ABC 101 with the grades you computed.", HELD),
    "grader_standing.py --csv s.csv --assignment-id 77 --update --post":
        ("Update the standing column on 'Lab 3 (fake)' in ABC 101 with the grades you computed, "
         "then post grades.", "Students see them right away."),
    "grader_letter_comments.py --csv c.csv --assignment-id 77 --update":
        ("Send your own comments, with no grade change, on 'Lab 3 (fake)' in ABC 101.", HELD),
    "grader_push_comments.py --task-dir g --assignment-id 77 --update":
        ("Send the reviewed comments on 'Lab 3 (fake)' in ABC 101.", HELD),
    "grader_audit_workflow.py --fix":
        ("Send stuck grades again, unchanged, in ABC 101, so Canvas marks them graded.",
         "Students see no change: one the current late policy would change is left alone."),  # #627
    "grader_quiz_clear_pending.py --apply":
        ("Clear quizzes left waiting in ABC 101 on a question worth no points.",
         "Scores normally don't change; any that do are reported."),
    "grader_quiz_clear_pending.py --quiz-id 5 --blank-answers-zero --user-id 9 --apply":  # #930
        ("Score 0 on the blank essay answers of the named students on one quiz in ABC 101, so "
         "it leaves your To-Do.", "Grades don't change; any that do are reported."),
    "grader_quiz_mirror.py --spec s.json --create":
        ("Create unpublished Classic copies of New Quizzes in ABC 101.",
         "Students can't see the new copies until they're published."),
    "grader_quiz_mirror.py --spec s.json --rebuild":
        ("Delete Classic quizzes with the same titles in ABC 101 and recreate them as unpublished "
         "copies of New Quizzes.", "Students can't see the new copies until they're published."),
    "grading_scheme_setup.py --file s.json --apply":
        ("Create a grading scheme in ABC 101.", "Students see no change until it's used."),
    "grading_scheme_setup.py --file s.json --assignment-ids 1,2 --apply":
        ("Create a grading scheme in ABC 101 and use it on the chosen assignments.",
         "Students see those assignments' grades shown in the scheme right away."),
    "rubric_clone_without_criterion.py --rubric-id 9 --drop x --apply":
        ("Give some assignments in ABC 101 a copy of their shared rubric without one criterion.",
         "Students see the new rubric on those assignments right away."),
    "rubric_grading_off.py --assignment-id 7 --apply":
        ("Stop the chosen assignments in ABC 101 grading from their rubric, and add a card to "
         "update it to the course's improvement board.",
         "Students still see the rubric and their marks, and their grades don't change."),
    "peer_review_schedule.py --apply":
        ("Pair students for peer review in the course its schedule names, if it's inside the scheduled "
         "window.", "Students see their peer reviews to do right away."),
    "grading_scheme_setup.py --file s.json --set-course-default --apply":
        ("Create a grading scheme in ABC 101 and make it the course's grading scheme "
         "(through the course folder when it's run in one).",
         "Students see their course grade shown in it right away."),
    "sandbox_new_quiz_fixtures.py --apply --teardown --quiz-id 5":
        ("Delete the test quiz from the sandbox course.", "Only the sandbox course changes."),
    "sandbox_new_quiz_fixtures.py --apply --publish":
        ("Publish the test quiz in the sandbox course.", "Only the sandbox course changes."),
    "sandbox_rubric_fixtures.py --apply":
        ("Add test items to the sandbox course.", "Only the sandbox course changes."),
    "sandbox_rubric_fixtures.py --teardown":
        ("Delete the test items from the sandbox course.", "Only the sandbox course changes."),
    "sandbox_new_quiz_fixtures.py --apply":
        ("Add a test quiz to the sandbox course.", "Only the sandbox course changes."),
    "new_quiz_crud_probe.py --apply":
        ("Create, change and delete a test quiz in the sandbox course.", "Only the sandbox course changes."),
}


@pytest.mark.parametrize("cmd,said", GRADING_TOOLS.items())
def test_grading_tools_say_what_changes(course, cmd, said):
    r = _ask(cmd)
    sentence, when = said
    assert r.startswith(f"{sentence} {when}"), r
    assert ".py" not in r and "--" not in r and not re.search(r"#\d+", r)


def test_rubric_recommender_keeps_the_plain_fallback(course):
    assert _ask("rubric_recommender.py --apply").startswith("This changes ABC 101 in Canvas.")


def test_sending_staged_comments_isnt_taken_for_a_grade_update(course):
    """It sends comments only and doesn't hold them; the grade update's prompt said both."""
    r = _ask("grader_push_comments.py --task-dir g --assignment-id 77 --update")
    assert "grades and comments" not in r and "hidden until you post them" not in r
    assert gg._grader_push_checkpoint(T + "grader_push_comments.py --update") is None
    assert gg._grader_push_checkpoint(T + "grader_push.py --challenge-dir g --update")



def test_a_sandbox_tool_aimed_at_another_course_doesnt_say_sandbox(course):
    """It names the course it was given, also by a shortened flag (#1194)."""
    for run, does in (("sandbox_rubric_fixtures.py --course-id 4242 --apply", "Add test items to"),
                      ("sandbox_rubric_fixtures.py --cou=4242 --teardown", "Delete the test items from"),
                      ("sandbox_new_quiz_fixtures.py --apply --teardown --quiz-id 5 --course-id 4242", "Delete the test quiz from"),
                      ("new_quiz_crud_probe.py --cou 4242 --apply --yes", "Create, change and delete a test quiz in")):
        r = _ask(run)
        assert "sandbox" not in r and r.startswith(f"{does} course 4242. Students may see it right away.")
    for run in ("sandbox_rubric_fixtures.py --course-id $ID --apply", "sandbox_rubric_fixtures.py --course-id --apply"):
        assert _ask(run).startswith("This changes the course it's aimed at in Canvas.")


def test_listing_what_a_teardown_would_delete_asks_nothing(course):
    run = T + "sandbox_rubric_fixtures.py --teardown"
    assert gg.canvas_write_ask(f"{run} --plan") is None
    for other in (run, f"{run} # --plan", f"{run} --plan; {run}"):
        assert gg.canvas_write_ask(other)


def test_staged_comments_in_the_turn_of_the_confirm_are_refused(tmp_path):
    import json as _json
    p = tmp_path / "t.jsonl"
    confirm = {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Bash",
               "input": {"command": T + "grader_push.py --challenge-dir g --mark-reviewed --yes"}}]}}
    p.write_text(_json.dumps({"type": "user", "message": {"content": "I read them"}}) + "\n"
                 + _json.dumps(confirm) + "\n")
    cmd = T + "grader_push_comments.py --task-dir g --assignment-id 77 --update --yes"
    assert gg.sequence_refusal("Bash", {"command": cmd}, str(p)) == gg._READ_FIRST
    assert gg.sequence_refusal("Bash", {"command": cmd}, None) is None



# --- #628: the peer-review tools change Canvas, so they ask --------------------------

def test_pairing_students_asks_in_plain_words(course):
    r = _ask("peer_review_assign.py --assignment-id 77 --group-set 3 --apply")
    assert r.startswith("Make each group's members peer reviewers of their groupmates on "
                        "'Lab 3 (fake)' in ABC 101. Students see their peer reviews to do")
    assert _ask("peer_review_assign.py --assignment-id 77 --group-set 3") is None


def test_setting_up_a_peer_review_assignment_asks_in_plain_words(course):
    r = _ask("peer_review_setup.py --title X --rubric r.json --apply")
    assert r.startswith("Create an unpublished peer-review assignment with a peer rubric in ABC 101. "
                        "Students can't see it until it's published.")

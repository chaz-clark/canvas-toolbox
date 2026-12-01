"""Tests — grading permission prompts say what will change in plain words, and the
confirm and the send never come back to back (#610).

Each grading prompt opens with one sentence about the course: what is sent or
changed, to which assignment in which course, and when students see it. Then one
line on what each button does. No issue numbers, rule labels, file paths, tool
names or student names. The names come from the course folder's mirror, never
from Canvas; an assignment that isn't mirrored is "assignment <id>".

When reviewing before sending, each step needs its own message from the instructor:
a confirm in the same turn the review was shown is refused, and so is a send in the
same turn as the confirm (and a correction in the same turn as its preview), with
the plain reason "Read the comments first, then tell me when you're ready."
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

GP = "uv run python lib/tools/grader_push.py --challenge-dir grading/lab3 --assignment-id 77"
GC = "uv run python lib/tools/grader_correct.py --csv fix.csv --assignment-id 77"
PP = "uv run python lib/tools/grader_post_policy.py --assignment-id 77"


@pytest.fixture
def course(tmp_path, monkeypatch):
    """A course folder with a mirror (fake names)."""
    (tmp_path / ".canvas").mkdir()
    (tmp_path / ".env").write_text("CANVAS_COURSE_ID=4242\n")
    (tmp_path / ".canvas" / "index.json").write_text(json.dumps({
        "course": {"canvas_id": 4242, "name": "Data Science Programming (fake)",
                   "course_code": "DS 250"},
        "files": {"course/m1/lab-3.json": {"canvas_id": 77, "type": "Assignment",
                                           "title": "Lab 3"}},
        "assignment_groups": [{"assignments": [{"canvas_id": 88, "name": "Unit quiz"}]}],
    }))
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
    return tmp_path


def _ask(cmd):
    return gg.ask_reason("Bash", {"command": cmd})


ALL = [f"{GP} --update", f"{GP} --update --publish-now", f"{GP} --update --comments-only",
       f"{GP} --mark-reviewed", f"{GC} --update", f"{PP} --release --apply"]


# --- wording -----------------------------------------------------------------

def test_the_send_names_the_assignment_course_and_when_students_see_it(course):
    r = _ask(f"{GP} --update")
    assert r.startswith("Send grades and comments to 'Lab 3' in DS 250.")
    assert "hidden until you post them" in r and "already posted will see theirs right away" in r
    assert "Allow" in r and "Deny" in r


def test_sending_straight_to_students_says_so(course):
    for flag in ("--publish-now", "--post"):
        r = _ask(f"{GP} --update {flag}")
        assert "Students see them right away" in r and "hidden until" not in r


def test_comments_only_says_comments(course):
    assert _ask(f"{GP} --update --comments-only").startswith("Send comments to 'Lab 3' in DS 250.")


def test_the_confirm_says_nothing_is_sent_yet(course):
    r = _ask(f"{GP} --mark-reviewed")
    assert r.startswith("Confirm you've read the comments for 'Lab 3' in DS 250.")
    assert "Nothing is sent yet" in r


def test_a_correction_and_posting_grades_name_the_assignment(course):
    assert _ask(f"{GC} --update").startswith("Change grades on 'Lab 3' in DS 250")
    assert _ask(f"{PP} --release --apply").startswith("Post grades for 'Lab 3' in DS 250")


def test_an_assignment_found_only_in_the_groups_list(course):
    assert "'Unit quiz'" in _ask(f"{GP.replace('77', '88')} --update")


def test_without_a_mirror_it_says_assignment_id(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
    r = _ask(f"{GP} --update")
    assert r.startswith("Send grades and comments to assignment 77 in this course.")


def test_a_mirror_for_another_course_isnt_used(course):
    (course / ".env").write_text("CANVAS_COURSE_ID=999\n")
    assert _ask(f"{GP} --update").startswith("Send grades and comments to assignment 77 in this course.")


def test_outside_a_hook_run_it_still_works(monkeypatch):
    monkeypatch.delenv("CLAUDE_PROJECT_DIR", raising=False)
    assert _ask(f"{GP} --update").startswith("Send grades and comments to assignment 77")


@pytest.mark.parametrize("cmd", ALL)
def test_no_prompt_carries_labels_paths_or_tool_names(course, cmd):
    r = _ask(cmd)
    assert r is not None
    assert not re.search(r"#\d+", r), r
    assert "HG-5" not in r and ".py" not in r and "/" not in r, r
    assert "LIVE" not in r and "agent" not in r.lower(), r


# --- never back to back ----------------------------------------------------------

def _user(text):
    return {"type": "user", "message": {"role": "user", "content": text}}


def _tool(cmd=None, read=None):
    if read:
        block = {"type": "tool_use", "name": "Read", "input": {"file_path": read}}
    else:
        block = {"type": "tool_use", "name": "Bash", "input": {"command": cmd}}
    return {"type": "assistant", "message": {"role": "assistant", "content": [block]}}


def _result():
    return {"type": "user", "message": {"role": "user",
                                        "content": [{"type": "tool_result", "content": "ok"}]}}


def _transcript(tmp_path, entries):
    p = tmp_path / "t.jsonl"
    p.write_text("\n".join(json.dumps(e) for e in entries) + "\n")
    return str(p)


def _refusal(tmp_path, entries, cmd):
    return gg.sequence_refusal("Bash", {"command": cmd}, _transcript(tmp_path, entries))


SHOW = _tool(read="grading/lab3/feedback/_all_comments.md")
CONFIRM = _tool(f"{GP} --mark-reviewed --yes")


def test_a_confirm_in_the_turn_the_review_was_shown_is_refused(tmp_path):
    r = _refusal(tmp_path, [_user("grade lab 3"), SHOW, _result()], f"{GP} --mark-reviewed --yes")
    assert r == "Read the comments first, then tell me when you're ready."


def test_a_preview_counts_as_showing_the_review(tmp_path):
    entries = [_user("grade lab 3"), _tool(GP), _result()]
    assert _refusal(tmp_path, entries, f"{GP} --mark-reviewed --yes")


def test_a_confirm_after_the_instructor_replied_is_allowed(tmp_path):
    entries = [_user("grade lab 3"), SHOW, _result(), _user("I read them, looks good")]
    assert _refusal(tmp_path, entries, f"{GP} --mark-reviewed --yes") is None


def test_a_send_in_the_turn_of_the_confirm_is_refused(tmp_path):
    entries = [_user("I read them"), CONFIRM, _result()]
    r = _refusal(tmp_path, entries, f"{GP} --update --yes")
    assert r and r.startswith("Read the comments first")


def test_a_send_after_the_instructor_replied_is_allowed(tmp_path):
    entries = [_user("I read them"), CONFIRM, _result(), _user("send them")]
    assert _refusal(tmp_path, entries, f"{GP} --update --yes") is None


def test_notices_and_tool_results_are_not_the_instructor(tmp_path):
    entries = [_user("I read them"), CONFIRM, _result(),
               _user("<task-notification>\n<task-id>x</task-id>"),
               {"type": "user", "isMeta": True, "message": {"role": "user", "content": "peer"}}]
    assert _refusal(tmp_path, entries, f"{GP} --update --yes")


def test_a_correction_in_the_turn_of_its_preview_is_refused(tmp_path):
    entries = [_user("fix these"), _tool(GC), _result()]
    r = _refusal(tmp_path, entries, f"{GC} --update --yes")
    assert r == "Read the changes first, then tell me when you're ready."


def test_other_calls_are_never_refused(tmp_path):
    entries = [_user("go"), SHOW, CONFIRM, _result()]
    assert _refusal(tmp_path, entries, "uv run python lib/tools/canvas_sync.py --update") is None
    assert gg.sequence_refusal("Read", {"file_path": "x"}, _transcript(tmp_path, entries)) is None


def test_no_transcript_never_blocks(tmp_path):
    assert gg.sequence_refusal("Bash", {"command": f"{GP} --update"}, None) is None
    assert gg.sequence_refusal("Bash", {"command": f"{GP} --update"},
                               str(tmp_path / "missing.jsonl")) is None


def test_the_hook_refuses_with_the_plain_reason(tmp_path, monkeypatch, capsys):
    path = _transcript(tmp_path, [_user("I read them"), CONFIRM, _result()])
    import io
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({
        "tool_name": "Bash", "tool_input": {"command": f"{GP} --update --yes"},
        "transcript_path": path})))
    monkeypatch.setattr(sys, "argv", ["grade_guardian.py"])
    assert gg.main() == 2
    assert "Read the comments first" in capsys.readouterr().err


def test_a_title_with_its_own_quote_is_double_quoted(course):
    idx = json.loads((course / ".canvas" / "index.json").read_text())
    idx["files"]["course/m1/lab-3.json"]["title"] = "Contract of 'Employment'"
    (course / ".canvas" / "index.json").write_text(json.dumps(idx))
    assert _ask(f"{GP} --update").startswith('Send grades and comments to "Contract of \'Employment\'" in DS 250.')

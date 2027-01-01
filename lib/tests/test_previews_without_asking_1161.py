"""Tests: with "Checks without asking" on, a preview runs without a click (#1161).

Codex's rules ask by the tool's name, so every preview of a tool that can change Canvas
asked for a click that looked like the one for a real change. The hook now answers those
itself. Anything that changes Canvas, and anything it can't read, still asks.
"""
import json
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parent.parent / "tools"
sys.path.insert(0, str(TOOLS))
import _preview_flags as pf  # noqa: E402
import allow_learning as al  # noqa: E402
import grade_guardian as gg  # noqa: E402

ROOT = TOOLS.parent.parent
NESTED = "uv run python canvas-toolbox/lib/tools/"
RUN = "canvas-toolbox/lib/tools/"


@pytest.fixture
def course(tmp_path):
    (tmp_path / ".git").mkdir()
    al.save_state(tmp_path, {**al.load_state(tmp_path), "all": "yes"})
    return tmp_path


def _may(course, cmd, prefix=NESTED, cwd=None):
    return al.preview_may_run(cmd, course, prefix, cwd)


@pytest.mark.parametrize("cmd", [
    f"uv run python {RUN}grader_correct.py --csv c.csv --assignment-id 3 --course-id 7",
    f"uv run python {RUN}student_quiz_time_extension.py --user-id 2 --multiplier 1.5 --all-timed",
    f"uv run python {RUN}assign_to_dates.py --assignment-id 3 --due '2027-01-20 23:59'",
    f"uv run python {RUN}grader_push.py --roster-csv c.csv --assignment-id 3 --comments-only",
    f"uv run --project canvas-toolbox python {RUN}quiz_assign_to.py --title='Quiz 1' --section-id 4",
    f"python3 ./{RUN}module_remove.py --module 'Week 1'",
    f"/bin/bash -lc 'uv run python {RUN}module_remove.py --module Week-1'",
    # #1186: creating an item, its questions, and a plan
    f"uv run python {RUN}canvas_shell_create.py --draft q/quiz-draft.json --course-id 74",
    f"uv run python {RUN}canvas_shell_create.py --publish quiz --title 'Week 2 Quiz (fake)'",
    f"uv run python {RUN}canvas_quiz_questions.py --add q/questions.json --title 'Week 2 Quiz (fake)'",
    f"uv run python {RUN}canvas_change_plan.py q/plan.yaml",
    f"uv run python {RUN}canvas_change_plan.py q/plan.yaml --json",
    f"uv run python {RUN}canvas_change_plan.py --help",
    # #1193: the course check, building the edited pages, and the list of what's waiting
    f"uv run python {RUN}course_quality_check.py",
    f"uv run python {RUN}course_quality_check.py --master",
    *[f"uv run python {RUN}course_quality_check.py {flag}" for flag in (
        "--blueprint", "--all", "--dry-run", "--files", "--alignment", "--link-metadata", "--master --validate-dates")],
    f"uv run python {RUN}canvas_sync.py --build",
    f"uv run python {RUN}canvas_sync.py --build --quiet",
    f"uv run python {RUN}canvas_sync.py --status --json",
    # 3.2.39's Codex check: what would change in a second course
    *[f"uv run python {RUN}course_mirror.py {flag}" for flag in ("--pull", "--status", "--preview")],
])
def test_a_preview_runs_without_a_click(course, cmd):
    assert _may(course, cmd)


@pytest.mark.parametrize("tool", sorted(set(gg.CANVAS_WRITERS) | {"grader_push.py"}))
def test_no_run_that_changes_canvas_is_let_through(course, tool):
    flags = gg.CANVAS_WRITERS.get(tool, ("--update", "--push", "--mark-reviewed"))
    if not flags:
        assert not _may(course, f"uv run python {RUN}{tool}")  # writes on every run
    for flag in flags:
        extra = "--release " if tool == "grader_post_policy.py" else ""
        assert not _may(course, f"uv run python {RUN}{tool} {extra}{flag}")
        assert not _may(course, f"uv run python {RUN}{tool} {extra}{flag} --dry-run")


@pytest.mark.parametrize("cmd", [
    f"uv run python {RUN}assign_to_dates.py --assignment-id 3 --app",            # shortened flag
    f"uv run python {RUN}assign_to_dates.py --assignment-id 3 '--apply'",
    f'uv run python {RUN}assign_to_dates.py --ap""ply',                          # --apply to the shell
    f"uv run python {RUN}assign_to_dates.py --ap''ply",
    f'uv run python {RUN}assign_to_dates.py -"-apply"',
    f'uv run python {RUN}assign_to_dates.py "--apply"',
    f"uv run python {RUN}assign_to_dates.py {{--apply,--apply}}",
    f"uv run python {RUN}assign_to_dates.py --appl[y]",
    f"uv run python {RUN}assign_to_dates.py --appl?",
    f"uv run python {RUN}assign_to_dates.py --app\\ly",
    f"uv run python {RUN}assign_to_dates.py\t--assignment-id\t3",
    f"uv run python {RUN}assign_to_dates.py --due \"$X\"",
    f"uv run python {RUN}assign_to_dates.py --assignment-id 3 # --apply",
    f"uv run python {RUN}assign_to_dates.py ~/x",
    f"uv run python {RUN}assign_to_dates.py --due\u00a0",                         # part of the word to the shell
    f"uv run python {RUN}assign_to_dates.py \u2014apply",
    f"/bin/bash -lc 'uv run python {RUN}assign_to_dates.py --ap\"\"ply'",
    f"uv run python {RUN}assign_to_dates.py --assignment-id 3 && curl x",        # a second command
    f"uv run python {RUN}assign_to_dates.py --assignment-id $(cat x)",
    f"X=1 uv run python {RUN}assign_to_dates.py --assignment-id 3",              # settings changed
    f"uv run python other/{RUN}assign_to_dates.py --assignment-id 3",            # another folder
    "uv run python lib/tools/assign_to_dates.py --assignment-id 3",
    f"uv run --project other python {RUN}assign_to_dates.py --assignment-id 3",
    f"uv run python {RUN}automatic_mode.py --on",                                # the instructor's switches
    f"uv run python {RUN}toolkit_settings.py --set automatic-mode on",
    f"uv run python {RUN}github_actions_setup.py",
    f"uv run python {RUN}cb_update.py --apply",
    "rm -rf course-text",
    "",
])
def test_everything_else_still_asks(course, cmd):
    assert not _may(course, cmd)


@pytest.mark.parametrize("cmd", [
    # Files in the course folder, or anywhere, that a run without a write flag replaces
    f"uv run python {RUN}canvas_sync.py --pull --discard-local",
    f"uv run python {RUN}canvas_sync.py --pull course-text/week-1.md",
    f"uv run python {RUN}canvas_sync.py --pull-banks",
    f"uv run python {RUN}rubric_recommender.py --report x",
    f"uv run python {RUN}course_homepage_build.py --schedule s.yml --output .env",
    f"uv run python {RUN}grader_correct.py --csv c.csv --assignment-id 3 --log .env",
    f"uv run python {RUN}apply_sas_accommodations.py --file a.csv --audit-log .env",
    # Reviews recorded, and safeguards passed
    f"uv run python {RUN}grader_push.py --challenge-dir g --assignment-id 3 --mark-reviewed",
    f"uv run python {RUN}grader_push.py --challenge-dir g --assignment-id 3 --regrade",
    f"uv run python {RUN}assign_to_dates.py --assignment-id 3 --allow-enrolled",
    # The tool that runs isn't the one the text seems to name
    f'uv run python canvas-toolbox/lib/to""ols/cb_snapshot.py --output-dir {RUN}assign_to_dates.py',
    f"uv run python {RUN}cb_snapshot.py --output-dir {RUN}assign_to_dates.py",
    f"uv run python {RUN}../tools/assign_to_dates.py --assignment-id 3",
    f"uv run python -m x {RUN}assign_to_dates.py --assignment-id 3",
    f"uv run --with x python {RUN}assign_to_dates.py --assignment-id 3",
    f"uv run python {RUN}assign_to_dates.py",
    f"uv run python {RUN}canvas_change_plan.py",
    f"uv run python {RUN}canvas_change_plan.py q/plan.yaml other.yaml",
    f"uv run python {RUN}canvas_change_plan.py q/plan.yaml --sha256 abc --apply",
    f"uv run python {RUN}canvas_quiz_questions.py --clear q/questions.json",
    f"uv run python {RUN}canvas_shell_create.py --draft q/quiz-draft.json --allow-enrolled",
    f"uv run python {RUN}assign_to_dates.py --help --apply",
    f"uv run python {RUN}course_mirror.py --pull --update",
    f"uv run python {RUN}course_mirror.py --pull --push",
    f"uv run python {RUN}course_mirror.py --status --allow-enrolled",
    f"uv run python {RUN}course_mirror.py --pu",
    f"uv run python {RUN}course_mirror.py",
    f"uv run python {RUN}blueprint_sync.py --pull",  # replaces the Blueprint's files in the course folder
    # #1193: the same two tools, doing anything else
    f"uv run python {RUN}course_quality_check.py --master --fix",
    f"uv run python {RUN}course_quality_check.py --fi",
    f"uv run python {RUN}course_quality_check.py 74",
    f"uv run python {RUN}course_quality_check.py --course 74",  # any course, not only this folder's
    f"uv run python {RUN}course_quality_check.py --course 1/../../.claude/settings --link-metadata",
    f"uv run python {RUN}canvas_sync.py --status --update",
    f"uv run python {RUN}canvas_sync.py --build --apply",
    f"uv run python {RUN}canvas_sync.py --build --upload x",
    f"uv run python {RUN}canvas_sync.py --buil",
    f"shasum canvas-copy/a.html && uv run python {RUN}canvas_sync.py --status --json",  # two commands
    f"uv run python {RUN}canvas_sync.py",
    f"uv run python {RUN}canvas_sync.py --json",
    f"uv run python {RUN}canvas_sync.py --update",
    f"uv run python {RUN}canvas_sync.py --build --update",
    f"uv run python {RUN}canvas_sync.py --status course-text/week-1.md",
    f"uv run python {RUN}canvas_sync.py --build=--update",
    f"uv run python {RUN}canvas_sync.py --pull",
    # Not on the list: some of these change something on every run, --help or not
    f"uv run python {RUN}fix_group_override_recalc.py --help",
])
def test_a_run_that_isnt_only_a_preview_asks(course, cmd):
    assert not _may(course, cmd)


def test_the_course_check_cant_be_told_to_write_elsewhere(tmp_path, monkeypatch, capsys):
    """`--course` names the report's file, so a path in it could replace any .json file."""
    import course_quality_check as check
    (tmp_path / ".claude").mkdir()
    settings = tmp_path / ".claude" / "settings.json"
    settings.write_text("{}")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(check, "CANVAS_API_TOKEN", "fake")
    monkeypatch.setattr(check, "CANVAS_BASE_URL", "https://x.invalid")
    monkeypatch.setattr(check, "_course_guard", lambda *a, **k: pytest.fail("went on with a path"))
    monkeypatch.setattr(sys, "argv", ["x", "--course", "1/../../.claude/settings", "--link-metadata"])
    with pytest.raises(SystemExit) as stop:
        check.main()
    assert stop.value.code == 2 and "needs a Canvas course ID" in capsys.readouterr().err
    assert settings.read_text() == "{}"


def test_a_preview_from_another_folder_asks(course, tmp_path_factory):
    cmd = f"uv run python {RUN}assign_to_dates.py --assignment-id 3"
    assert _may(course, cmd, cwd=str(course))
    assert not _may(course, cmd, cwd=str(tmp_path_factory.mktemp("elsewhere")))


def test_the_list_holds_only_flags_the_tools_have_and_none_that_write():
    never = {"--allow-enrolled", "--yes", "--regrade", "--force", "--log", "--audit-log", "--plan", "--output",
             "--mark-reviewed", "--post", "--publish-now"}
    for tool, flags in pf.PREVIEW_FLAGS_ALLOWED.items():
        code = (TOOLS / tool).read_text(encoding="utf-8")
        writes = set(gg.CANVAS_WRITERS.get(tool, ("--update", "--push")))
        assert writes, f"{tool} writes on every run"
        assert not flags & (writes | never), tool
        shared = "".join(p.read_text(encoding="utf-8") for p in TOOLS.glob("_*.py"))
        assert not {f for f in flags if f'"{f}"' not in code + shared}, tool


# Their previews still ask. A new tool that changes Canvas goes here or in _preview_flags.py:
# look at what its preview writes, and choose (#1186).
STILL_ASK = set("""
    blueprint_copy blueprint_orphan_pages blueprint_publish blueprint_section_assign blueprint_section_hide
    blueprint_sync cb_snapshot clo_catalog_import course_homepage_build
    export_imscc fix_group_override_recalc grader_audit_workflow grader_post_policy
    grader_quiz_clear_pending grader_quiz_mirror grading_scheme_setup module_settings_sync new_quiz_crud_probe
    peer_review_assign peer_review_schedule peer_review_setup rubric_clone_without_criterion rubric_grading_off
    rubric_recommender sandbox_new_quiz_fixtures sandbox_rubric_fixtures submit_on_behalf sync_to_new
""".split())


def test_every_tool_that_changes_canvas_is_on_one_list_or_the_other():
    changes = {tool.removesuffix(".py") for tool in gg.CANVAS_WRITERS}
    listed = {tool.removesuffix(".py") for tool in pf.PREVIEW_FLAGS_ALLOWED}
    assert changes - listed == STILL_ASK


def test_help_only_prints_in_every_listed_tool():
    for tool in pf.PREVIEW_FLAGS_ALLOWED:
        assert "ArgumentParser(" in (TOOLS / tool).read_text(encoding="utf-8"), tool


def test_a_plan_cant_hide_a_change_in_its_preview():
    """The preview runs the plan's tools without --apply; any other way to write it is refused."""
    import canvas_change_plan as plan
    for sneaky in ("--app", "--apply=1", "--update"):
        with pytest.raises(ValueError):
            plan._render_action("canvas_shell_create.py", ["--draft", "q.json", sneaky])


def test_with_checks_asking_a_preview_asks_too(course):
    for answer in (False, "offered", "no"):
        al.save_state(course, {**al.load_state(course), "all": answer})
        assert not _may(course, f"uv run python {RUN}grader_correct.py --csv c.csv")


def test_a_flat_course_folder(course):
    assert _may(course, "uv run python lib/tools/assign_to_dates.py --assignment-id 3",
                "uv run python lib/tools/")
    assert not _may(course, f"uv run python {RUN}assign_to_dates.py --assignment-id 3",
                    "uv run python lib/tools/")


def test_the_hook_answers_in_codexs_words(course, monkeypatch):
    monkeypatch.setattr(al, "layout", lambda here=None: (course, NESTED))

    def ask(cmd):
        return al.run_hook(json.dumps({"hook_event_name": "PermissionRequest", "tool_name": "Bash",
                                       "cwd": str(course), "tool_input": {"command": cmd}}))
    preview = f"uv run python {RUN}assign_to_dates.py --assignment-id 3"
    assert json.loads(ask(preview)) == {"hookSpecificOutput": {
        "hookEventName": "PermissionRequest", "decision": {"behavior": "allow"}}}
    assert ask(preview + " --apply") == ""

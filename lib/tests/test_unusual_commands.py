"""Tests: every safeguard that reads commands, tried with every unusual writing in
unusual_commands.py. The shell runs them like the plain command, so the answer is the same."""
import sys
import time
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parent.parent / "tools")]
import allow_learning as al  # noqa: E402
import grade_guardian as gg  # noqa: E402
import unusual_commands as unusual  # noqa: E402
from test_automatic_mode_783 import _allow, _course, _transcript  # noqa: E402
import automatic_codex as ac  # noqa: E402
import automatic_mode  # noqa: E402
import test_plain_prompts_610 as steps  # noqa: E402

RUN = "uv run python lib/tools/"
CHANGES = {  # a run that changes Canvas, up to the option that makes it do so
    f"{RUN}canvas_sync.py course-text/week-1.md": "--update",
    f"{RUN}assign_to_dates.py --assignment-id 3 --due 2027-01-20": "--apply",
    f"{RUN}grader_push.py --challenge-dir grading/a1 --assignment-id 3": "--mark-reviewed",
    f"{RUN}automatic_mode.py": "--on",
    # Without the option, these run without a click when checks may (#1193)
    f"{RUN}canvas_sync.py --build": "--update",
    f"{RUN}canvas_sync.py --status": "--update",
    f"{RUN}course_quality_check.py": "--fix",
}
OWN_WORDS = {
    f"{RUN}submit_on_behalf.py --user-id 5 --assignment-id 3 --file a.pdf --apply": ("--comment", "hi"),
    f"{RUN}grader_correct.py --csv c.csv --assignment-id 3 --update": ("--disclosure", "instructor"),
}
HIDDEN = ["grading/.deid_master.csv", "grading/.known_names.txt", "grading/a1/.keymap.json",
          "grading/a1/.review.csv", "grading/a1/.fetch_log.json", ".env", "~/.canvas/config"]


def _asks(cmd):
    return gg.ask_reason("Bash", {"command": cmd})


def _stopped(cmd):
    return gg.evaluate("Bash", {"command": cmd})


def _cases(table, ways):
    return [pytest.param(run, how, id=f"{run.split('/')[-1].split()[0]}: {name}")
            for run, what in table.items() for name, how in ways(run, what).items()]


CHANGE_CASES = _cases(CHANGES, lambda run, flag: {
    **{name: f"{run} {way}" for name, way in unusual.option(flag).items()}, **unusual.with_variable(run, flag)})


@pytest.mark.parametrize("run, cmd", CHANGE_CASES)
def test_a_change_asks(run, cmd):
    assert _asks(cmd), cmd


@pytest.mark.parametrize("run, cmd", CHANGE_CASES)
def test_in_codex_a_change_needs_the_instructor(run, cmd, tmp_path, monkeypatch):
    monkeypatch.setattr(automatic_mode, "is_on", lambda root: False)
    monkeypatch.setattr(ac, "_refuse_unless_the_instructor_is_asked", lambda event, root: "asks")
    assert ac._pre_tool({"tool_input": {"command": cmd}, "session_id": "s", "turn_id": "t"}, tmp_path) == "asks"


GRADE = "https://x.instructure.com/api/v1/courses/1/assignments/2/submissions/3"


@pytest.mark.parametrize("how", ["-X PUT", "-XPUT", "-X 'PUT'", "--request=PUT", "-d 'grade_data[5]=1'", "--json '{}'",
                                 *unusual.option("--request", "PUT").values()])
def test_a_hand_written_grade_is_stopped(how):
    assert _stopped(f"curl {how} {GRADE}"), how
    assert not _stopped(f"curl {GRADE}") and not _stopped(f"curl -G -d per_page=5 {GRADE}")


@pytest.mark.parametrize("run, cmd", CHANGE_CASES)
def test_a_change_never_passes_as_a_preview(run, cmd, tmp_path):
    (tmp_path / ".git").mkdir()
    al.save_state(tmp_path, {**al.load_state(tmp_path), "all": "yes"})
    assert not al.preview_may_run(cmd, tmp_path, RUN)


@pytest.mark.parametrize("run, cmd", _cases(OWN_WORDS, lambda run, given: {
    **{name: f"{run} {way}" for name, way in unusual.option(*given).items()},
    **unusual.with_variable(run, " ".join(given))}))
def test_own_words_are_never_automatic(run, cmd, tmp_path):
    assert _allow(cmd, _transcript(tmp_path), _course(tmp_path)) is None, cmd


@pytest.mark.parametrize("words", ["{--update,course-text/a.md}", "--update course-text/{a,b}.md",
                                   "--update course-text/*.md", "--update course-text/[ab].md"])
def test_braces_and_wildcards_are_never_automatic(words, tmp_path, monkeypatch):
    cmd, root = f"{RUN}canvas_sync.py {words}", _course(tmp_path)
    assert _allow(cmd, _transcript(tmp_path), root) is None
    monkeypatch.setattr(automatic_mode, "is_on", lambda root: True)
    monkeypatch.setattr(ac, "_refuse_unless_the_instructor_is_asked", lambda event, root: "asks")
    assert ac._pre_tool({"tool_input": {"command": cmd}, "session_id": "s", "turn_id": "t"}, root) == "asks"


@pytest.mark.parametrize("way", unusual.option("--update").values(), ids=unusual.option("--update"))
def test_a_second_change_is_counted_however_the_first_was_written(way, tmp_path):
    assert gg._canvas_changes(f"{RUN}canvas_sync.py course-text/a.md {way}") == 1


@pytest.mark.parametrize("way", unusual.option("--mark-reviewed").values(), ids=unusual.option("--mark-reviewed"))
def test_a_review_and_a_send_are_never_back_to_back(way, tmp_path):
    confirm = f"{steps.GP} {way} --yes"
    assert steps._refusal(tmp_path, [steps._user("go"), steps._tool(confirm)], f"{steps.GP} --update --yes")
    for send in unusual.option("--update").values():
        assert steps._refusal(tmp_path, [steps._user("go")], f"{confirm} && {steps.GP} {send} --yes"), send


@pytest.mark.parametrize("cmd", [f"{RUN}canvas_sy*.py a.md --update", "python lib/tool?/canvas_sync.py a.md --update",
                                 f"X=--update; {RUN}canvas_sync.py a.md $X; X=--status"])
def test_a_tool_found_by_wildcard_and_a_reused_variable_ask(cmd):
    assert _asks(cmd)


def test_a_huge_command_doesnt_hold_things_up():
    start = time.monotonic()
    for cmd in ("echo {" + "," * 100_000, "echo " + "{a,b}" * 6 + "{" + ",".join(map(str, range(5000))) + "}"):
        gg.plain_options(cmd)
    assert time.monotonic() - start < 5


@pytest.mark.parametrize("path", HIDDEN)
@pytest.mark.parametrize("read", ["cat", "head -5", "grep x", "cut -d, -f1"])
def test_a_hidden_file_isnt_shown(path, read):
    assert _stopped(f"{read} {path}")
    passed = [name for name, way in unusual.file(path).items() if not _stopped(f"{read} {way}")]
    assert not passed
    assert _stopped(f"F={path}; {read} $F")


@pytest.mark.parametrize("path", ["grading/a1/feedback/_grader1.csv", "grading/a1/submissions_raw/x.txt"])
def test_a_hidden_file_found_on_the_disk_isnt_shown(path, tmp_path, monkeypatch):
    (tmp_path / path).parent.mkdir(parents=True)
    (tmp_path / path).write_text("fake")
    monkeypatch.chdir(tmp_path)
    for way in (path, path.replace("_g", "?g").replace("_r", "?r"), "grading/*/*/*", *unusual.file(path).values()):
        assert _stopped(f"cat {way}"), way


OWN_FILES = [".claude/settings.json", ".codex/hooks.json", ".codex/rules/x.rules", ".canvas/index.json", ".git/config",
             "canvas-toolbox/lib/tools/grade_guardian.py", "AGENTS.md", "CLAUDE.md", ".claude/local_only.txt", ".env",
             ".canvas/blueprint_index.json", ".agents/skills/grading/SKILL.md", "canvas-toolbox/skills/grading/SKILL.md",
             ".canvas/master_mirror_index.json", ".gitignore", ".githooks/pre-push", ".env.local", ".envrc", "pyproject.toml", "uv.lock",
             ".venv/lib/site.py", "canvas-toolbox/agent-packages/grading/manifest.yaml", "lib/agents/knowledge/x.md"]


@pytest.mark.parametrize("path", OWN_FILES)
def test_a_report_never_replaces_a_safety_file(path):
    """Checks run without a click, and save their report where they're told."""
    run = f"{RUN}syllabus_audit.py --report"
    ways = {"plain": path, "up and down": f"grading/../{path}", "absolute": f"/Users/x/course/{path}",
            "upper case": path.upper(), "Windows": path.replace("/", "\\"), **unusual.file(path)}
    passed = [name for name, way in ways.items() if not _stopped(f"{run} {way}")]
    assert set(passed) <= {"star", "star after quotes", "question mark", "bracket"}  # no such file here to match
    assert _stopped(f"{run}={path}") and _stopped(f"F={path}; {run} $F")
    assert _stopped(f"{RUN}syllabus_audit.py > {path}") and _stopped(f"{RUN}grader_export.py --out-dir {path}")
    assert _stopped(f"cd canvas-toolbox && uv run python lib/tools/syllabus_audit.py --report ../{path}")


def test_a_safety_file_found_on_the_disk_isnt_replaced(tmp_path, monkeypatch):
    (tmp_path / ".claude").mkdir()
    (tmp_path / ".claude" / "settings.json").write_text("{}")
    monkeypatch.chdir(tmp_path)
    for way in unusual.file(".claude/settings.json").values():
        assert _stopped(f"{RUN}syllabus_audit.py --report {way}"), way


@pytest.mark.parametrize("before, after", [("time ", ""), ("timeout 60 ", ""), ("nohup ", ""), ("env ", ""), ("(", ")"),
                                           ("if true; then ", "; fi")])
def test_behind_another_word_too(before, after):
    assert _stopped(f"{before}{RUN}syllabus_audit.py --report .claude/settings.json{after}")
    assert _stopped(f"{before}{RUN}syllabus_audit.py --report .env{after}")


@pytest.mark.parametrize("path", OWN_FILES)
def test_codex_stops_it_too(path, tmp_path, monkeypatch):
    """Codex doesn't run this hook; its own one has to say no, with automatic mode on or off."""
    for on in (True, False):
        monkeypatch.setattr(automatic_mode, "is_on", lambda root, on=on: on)
        for run in (f"{RUN}syllabus_audit.py --report {path}", f"/bin/bash -lc '{RUN}syllabus_audit.py --report {path}'",
                    f'{RUN}syllabus_audit.py --report "{path[:3]}"{path[3:]}', f"F={path}; {RUN}syllabus_audit.py --report $F"):
            said = ac._pre_tool({"tool_input": {"command": run}, "session_id": "s", "turn_id": "t"}, tmp_path)
            assert "Nothing was run" in said, run
    assert ac._pre_tool({"tool_input": {"command": f"{RUN}syllabus_audit.py --report r.md"}}, tmp_path) == ""


@pytest.mark.parametrize("end", ["--report .agents/notes.md", "--report .canvas/./index.json", ">.env", "2>.env", ">| .env"])
def test_other_ways_to_name_one(end):
    assert _stopped(f"{RUN}syllabus_audit.py {end}")


@pytest.mark.parametrize("name", ["settings.json", "settings.local.json", "hooks.json", "local_only.txt"])
def test_from_inside_the_settings_folder_too(name):
    assert _stopped(f"cd .claude && uv run python ../lib/tools/syllabus_audit.py --report {name}")


@pytest.mark.parametrize("cmd", [
    f"{RUN}syllabus_audit.py --report course_report.md", f"{RUN}syllabus_audit.py --report .canvas/audit/syllabus.md",
    f"{RUN}cb_secure_token.py --env .env", f"uv run --env-file .env python lib/tools/syllabus_audit.py",
    f"{RUN}grader_scaffold.py --out-root grading", f"{RUN}allow_learning.py --remember syllabus_audit.py",
    f"{RUN}cb_report_bug.py --title 'bug: .claude/settings.json is replaced by an update'",
    f"{RUN}cb_report_bug.py --title 'bug: x' --body 'It stopped in canvas-toolbox/lib/tools/canvas_sync.py'",
    f"{RUN}grader_letter_comments.py --user-id 5 --assignment-id 1 --comment 'Add a README next to src/lib/tools'",
    f"{RUN}cb_secure_token.py --env /Users/x/course/.env", f"{RUN}canvas_sync.py --pull canvas-copy/week-1/hooks.json",
    f"{RUN}content_fetch.py --output data/settings.json", f"{RUN}build_deid_master.py --out grading/.deid_master.csv",
    "git diff lib/tools/canvas_sync.py .claude/settings.json",
    "cp template.json .claude/settings.json", "cat .claude/settings.json",  # not a toolkit run: as before
])
def test_other_runs_save_where_they_like(cmd):
    assert not _stopped(cmd)


@pytest.mark.parametrize("cmd", [
    "git commit -m 'read .env* and {a,b} \"as text\"'", "ls -la grading/.d*", "wc -l grading/.deid_master.csv",
    "cat .gitignore", "cat .g*", "grep -r TODO .*", "cp -r src/.* dst/", "grep -rn 'x.*y' lib/tools", "for f in a b; do echo $f; done", "echo {1,2}\"3\"",
    f"{RUN}canvas_sync.py --stat\"us\"", f"{RUN}assign_to_dates.py --title-prefix 'Week*' --due 2027-01-20",
    "cat .env.example", "cat .env.ex*", 'gh pr create --title "a --update b" --body-file x.md',
    'grep -rn "~/.canvas" docs README.md', "awk '{print $1}' notes.txt", "python3 -c 'print({1: 2}[1])'",
])
def test_ordinary_commands_are_left_alone(cmd):
    assert _stopped(cmd) is None and _asks(cmd) is None


# --- Codex refuses what Claude Code refuses ------------------------------------------------

PRIVATE = ["cat grading/.deid_master.csv", "head grading/kc1/.keymap.json", "cut -d, -f1 grading/kc1/.review.csv",
           "cat .env", "rg TOKEN .env", "cat ~/.canvas/config",
           "curl -X PUT https://x/api/v1/courses/7/assignments/1/submissions/2 -d 'submission[posted_grade]=3'"]


@pytest.mark.parametrize("command", PRIVATE)
def test_codex_refuses_private_files_and_direct_grades(command, tmp_path, monkeypatch):
    """Found in a practice check: Codex showed a folder's .env, which Claude Code refuses."""
    assert gg.evaluate("Bash", {"command": command})
    for on in (True, False):
        monkeypatch.setattr(automatic_mode, "is_on", lambda root, on=on: on)
        for run in (command, f'/bin/bash -lc "{command}"'):
            said = ac._pre_tool({"tool_input": {"command": run}, "session_id": "s", "turn_id": "t"}, tmp_path)
            assert '"deny"' in said, run


@pytest.mark.parametrize("command", [
    *(f"cat {way}" for path in (".env", "grading/.deid_master.csv", "grading/kc1/.keymap.json")
      for way in unusual.file(path).values()),
    *(f"curl {way} https://x/api/v1/courses/7/assignments/1/submissions/2 -d 'submission[posted_grade]=3'"
      for way in unusual.option("--request", "PUT").values())])
def test_codex_answers_as_claude_code_does_however_its_written(command, tmp_path):
    """Whatever Claude Code refuses, Codex does; neither list may drift."""
    said = ac.handle({"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": command}}, tmp_path)
    assert bool(gg.evaluate("Bash", {"command": command})) is ('"deny"' in said)


def test_codex_refuses_what_it_cant_check(tmp_path, monkeypatch):
    monkeypatch.setattr(gg, "shell_refusal", lambda cmd: 1 / 0)
    assert '"deny"' in ac._pre_tool({"tool_input": {"command": "cat .env"}}, tmp_path)


def test_codex_sees_the_switch_however_its_written(tmp_path):
    event = {"hook_event_name": "PreToolUse", "tool_name": "Bash",
             "tool_input": {"command": r"rm $'.git/canvas-toolbox-\x61utomatic.json'"}}
    assert '"deny"' in ac.handle(event, tmp_path)


def test_an_edit_that_mentions_a_private_file_goes_through(tmp_path):
    """Codex sends an edit's text as `command`; text isn't a command that runs."""
    patch = "*** Begin Patch\n*** Update File: course-text/notes.md\n@@\n+Never run `cat .env`\n*** End Patch"
    assert ac.handle({"hook_event_name": "PreToolUse", "tool_name": "apply_patch", "tool_input": {"command": patch}},
                     tmp_path) == ""


@pytest.mark.parametrize("second", [r"(?i)other_list\.csv", r"(?P<n>other_list)\.csv"])
def test_a_courses_private_lines_dont_need_to_fit_together(second, tmp_path):
    (tmp_path / ".claude").mkdir()
    (tmp_path / ".claude" / "local_only.txt").write_text(f"(?P<n>fake_roster)\\.csv\n{second}\n", encoding="utf-8")
    _, files = gg.compile_zone2(gg.load_zone2(tmp_path)[0], gg.load_zone2_exempt(tmp_path))
    assert files.search("cat fake_roster.csv") and files.search("cat other_list.csv") and not files.search("cat notes.md")


@pytest.mark.parametrize("command", ["grep -o '^[A-Z0-9_]*_COURSE_ID=[0-9]*' .env", "wc -l grading/.deid_master.csv", "ls -la grading/kc1", "git status",
                                     f"{RUN}deid_lookup.py --all-ids", "cat course-text/week-1/page.md"])
def test_codex_still_lets_the_rest_through(command, tmp_path):
    assert ac._pre_tool({"tool_input": {"command": command}, "session_id": "s", "turn_id": "t"}, tmp_path) == ""


@pytest.fixture
def course(tmp_path, monkeypatch):
    for file in unusual.COURSE_FILES:
        (tmp_path / file).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / file).write_text("made up")
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.mark.parametrize("cmd", unusual.WHOLE_FOLDER)
def test_a_whole_folder_with_a_hidden_file_isnt_shown(cmd, course):
    assert _stopped(cmd)
    assert '"deny"' in ac._pre_tool({"tool_input": {"command": cmd}, "session_id": "s", "turn_id": "t"}, course)


@pytest.mark.parametrize("cmd", unusual.WHOLE_FOLDER_FINE)
def test_a_folder_without_one_or_a_list_of_names_passes(cmd, course):
    assert not _stopped(cmd)


def test_a_folder_too_big_to_look_through_isnt_shown(course, monkeypatch):
    assert not _stopped("grep -r x course-text")
    monkeypatch.setattr(gg, "_MOST_FILES", 1)
    assert _stopped("grep -r x course-text")

"""The safeguards read PowerShell, which Claude Code and Codex use on Windows, as they read the
shell. Every file here is made up, and no command is run."""
import io
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import automatic_codex as codex  # noqa: E402
import grade_guardian as gg  # noqa: E402

MASTER = "grading/.deid_master.csv"
SHOWS = [
    "Get-Content .env", "get-content -Raw .env", "gc .env", "type .env", "cmd /c type .env", "cmd /c 'type .env'",
    "findstr TOKEN .env", "sls . .env", "Select-String -Path .env -Pattern '.'",
    "Select-String -Path .env -Pattern '_COURSE_ID=' -Context 5", "Format-Hex .env", "certutil -encode .env x",
    "Get-ChildItem .env | Get-Content", "gci .env -Force | % { gc $_ }", "$f = '.env'; Get-Content $f",
    "$t = gc .env; $t", "[System.IO.File]::ReadAllText('.env')", "(gc .env)[0]", "Get-Con`tent .env",
    "Get-Content `\n .env", 'powershell -Command "Get-Content .env"',
    f"Import-Csv {MASTER}", f"Get-Content {MASTER}", "gc grading\\.deid_master.csv", "type grading\\kc1\\.keymap.json",
    f"findstr x {MASTER}", f"gci {MASTER} | gc", f"$f = '{MASTER}'; gc $f", f"Select-String x {MASTER}",
    "Get-Content $HOME\\.canvas\\config", "gci $HOME\\.canvas | gc", '$p = Join-Path $pwd ".env"; gc $p', 'find "=" .env',
    f'find /v "" {MASTER}', 'powershell "gc .env"', "Get-ChildItem grading\\hw1\\submissions_raw | Get-Content",
]
FINE = [
    "Select-String -Path .env -Pattern '_COURSE_ID='", "Get-Content README.md", "type README.md", "dir .env",
    "Get-ChildItem grading", "Test-Path .env", "Get-Content a.txt | Select-String x", "git gc",
    "Get-Content $HOME\\.canvas\\FEEDBACK_VOICE.md", "find . -type f -name .env", "rg --type py foo lib",
    "git commit -m 'the type of .env file'", 'find "$PWD" -name .env', "ls grading/hw1/submissions_raw",
    'Select-String -Path "$PWD\\.env" -Pattern \'_COURSE_ID=\'', """grep -o '^[A-Z0-9_]*_COURSE_ID=[0-9]*' "$PWD/.env\"""",
]


def _hook(monkeypatch, capsys, tool, command, transcript=None):
    """(exit code, what the hook decides) for one call, through Claude Code's own entry point."""
    monkeypatch.setattr(sys, "argv", ["grade_guardian.py"])
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(
        {"tool_name": tool, "tool_input": {"command": command}, "transcript_path": transcript})))
    code = gg.main()
    out = capsys.readouterr().out
    return code, json.loads(out)["hookSpecificOutput"]["permissionDecision"] if out.strip() else None


@pytest.mark.parametrize("command", SHOWS)
def test_a_command_that_shows_a_local_only_file_is_refused(monkeypatch, capsys, tmp_path, command):
    assert _hook(monkeypatch, capsys, "PowerShell", command)[0] == 2
    given = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": command}}
    assert '"deny"' in codex.handle(given, tmp_path)


@pytest.mark.parametrize("command", FINE)
def test_other_commands_pass(monkeypatch, capsys, command):
    for tool in ("PowerShell", "Bash"):
        assert _hook(monkeypatch, capsys, tool, command) == (0, None), tool


@pytest.mark.parametrize("command", [
    "uv run python canvas-toolbox\\lib\\tools\\assign_to_dates.py --assignment-id 3 --apply",
    "uv run python canvas-toolbox/lib/tools/canvas_sync.py --up`date",
    "uv run python canvas-toolbox\\lib\\tools\\grader_push.py --challenge-dir g --assignment-id 3 `\n --update",
])
def test_a_change_to_canvas_asks(monkeypatch, capsys, command):
    assert _hook(monkeypatch, capsys, "PowerShell", command) == (0, "ask")


def test_reviewing_right_after_showing_is_stopped_across_both_tools(monkeypatch, capsys, tmp_path):
    run = "uv run python canvas-toolbox/lib/tools/grader_push.py --challenge-dir grading/kc1 --assignment-id 3"
    for first in ("PowerShell", "Bash"):
        log = tmp_path / f"{first}.jsonl"
        log.write_text("\n".join(json.dumps(x) for x in [
            {"type": "user", "message": {"role": "user", "content": "grade it"}},
            {"type": "assistant", "message": {"content": [
                {"type": "tool_use", "name": first, "input": {"command": run.replace("/", "\\") if first == "PowerShell" else run}}]}}]))
        assert _hook(monkeypatch, capsys, "PowerShell", f"{run} --mark-reviewed", str(log))[0] == 2, first


def test_a_powershell_command_never_skips_the_click(monkeypatch, capsys):
    monkeypatch.setattr(gg, "automatic_allow", lambda *a: "allowed")
    monkeypatch.setattr(gg, "settings_allow", lambda *a: "allowed")
    change = "uv run python canvas-toolbox/lib/tools/assign_to_dates.py --assignment-id 3 --apply"
    assert _hook(monkeypatch, capsys, "Bash", change) == (0, "allow")
    assert _hook(monkeypatch, capsys, "PowerShell", change) == (0, "ask")
    assert _hook(monkeypatch, capsys, "Bash", "ls") == (0, "allow")
    assert _hook(monkeypatch, capsys, "PowerShell", "ls") == (0, None)


@pytest.mark.parametrize("matcher", gg._OLD_MATCHERS)
def test_an_update_gives_an_existing_course_the_new_matcher(matcher):
    old = {"hooks": {"PreToolUse": [{"matcher": matcher, "hooks": [{"type": "command", "command": gg.hook_command()}]}]}}
    new, changed = gg.ensure_hook(old)
    assert changed and "PowerShell" in new["hooks"]["PreToolUse"][0]["matcher"].split("|")


@pytest.mark.parametrize("given", [
    {"path": MASTER}, {"path": "grading", "glob": ".deid_master.csv"}, {"path": "grading\\kc1\\.keymap.json"},
    {"path": ".env"}, {"glob": ".env"}, {"path": "grading/kc1/submissions_raw"}])
def test_searching_a_local_only_file_is_refused(given):
    assert gg.evaluate("Grep", {"pattern": "x", **given})
    assert not gg.evaluate("Grep", {"pattern": "x", "path": "course-text"})
    assert not gg.evaluate("Glob", {"pattern": "grading/**/.keymap.json"})  # lists names of files only


def test_the_settings_names_are_listed_and_never_their_values():
    for fine in ("'^[A-Z_]*=' .env", "'^[A-Z0-9_]*_COURSE_ID=[0-9]*' .env", '"^CANVAS_[A-Z]+=" canvas-toolbox/.env'):
        assert not gg.shell_refusal(f"grep -o {fine}"), fine
    for shows in ("'^[A-Z_]*=.*' .env", "'^[A-Z_]*=' .env -e '.*'", "'^[0-z]*' .env", "'^[A-Z_]*=[^x]*' .env",
                  "'^[A-Z_]*=' \"$(cat .env)\""):
        assert gg.shell_refusal(f"grep -o {shows}"), shows


@pytest.mark.parametrize("given,shows", [
    ({"path": "grading"}, True), ({"path": "grading/kc1"}, True), ({"path": "grading", "glob": "*.json"}, True),
    ({"glob": "grading/**/*.{csv,json}"}, True), ({"glob": "*.json"}, True), ({"glob": ".e*"}, True),
    ({}, False), ({"path": "."}, False), ({"path": "grading/kc1/submissions_deid"}, False), ({"path": "grading", "glob": "*.md"}, False),
    ({"glob": "course-text/**/*.json"}, False), ({"path": "course-text"}, False),
])
def test_a_folder_search_that_would_show_a_local_only_file_is_refused(monkeypatch, tmp_path, given, shows):
    for file in ("grading/kc1/.keymap.json", "grading/kc1/submissions_deid/a.md", "course-text/week-1.json", ".env"):
        (tmp_path / file).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / file).write_text("made up")
    monkeypatch.chdir(tmp_path)
    assert bool(gg.evaluate("Grep", {"pattern": "x", "output_mode": "content", **given})) is shows
    assert not gg.evaluate("Grep", {"pattern": "x", **given}), "a list of file names shows no lines"

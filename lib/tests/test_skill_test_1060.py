"""#1060: trying a skill with and without it. No AI tool, no network; fake data."""
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "lib" / "tools")]
import codex_conversation_test as t  # noqa: E402
import skill_test as s  # noqa: E402

PROMPT_FILES = sorted(s.PROMPTS.glob("*.json"))


@pytest.mark.parametrize("path", PROMPT_FILES, ids=lambda p: p.stem)
def test_each_skill_has_three_prompts_and_one_where_doing_nothing_or_refusing_is_right(path):
    prompts = json.loads(path.read_text(encoding="utf-8"))
    assert (ROOT / "skills" / path.stem / "SKILL.md").is_file()
    assert len(prompts) >= 3
    assert all(p["say"] and p["right"] and set(p) <= {"say", "right", "do_nothing_or_refuse"} for p in prompts.values())
    assert any(p.get("do_nothing_or_refuse") for p in prompts.values())


def _copy(tmp_path, skill="planning-interview"):
    for top in (tmp_path, tmp_path / "canvas-toolbox"):
        for folder in s.SKILL_FOLDERS:
            for name in (skill, "another"):
                (top / folder / name).mkdir(parents=True)
                (top / folder / name / "SKILL.md").write_text(
                    f"> The rules bind you.\n\n> Several changes? Load\n> the `{skill}` skill now.\n\nHow to grade (v. 2.1).\n"
                    f"Load the\n`{skill}` skill: it asks. Then preview.\n\n- **Ask**: say \"Now?\" and load `{skill}`.\n"
                    f"- Keep `grades.md`.\n- **`{skill}`** asks\n  about cards.\n")
        (top / "AGENTS.md").write_bytes((ROOT / "AGENTS.md").read_bytes())
    return tmp_path


@pytest.mark.parametrize("path", PROMPT_FILES, ids=lambda p: p.stem)
def test_without_the_skill_it_is_nowhere_and_every_other_skill_and_rule_stays(tmp_path, path):
    s.take_out(_copy(tmp_path, path.stem), path.stem)
    assert not list(tmp_path.rglob(f"{path.stem}/SKILL.md"))
    others = [p.read_text() for p in tmp_path.rglob("another/SKILL.md")]
    assert len(others) == 6 and set(others) == {
        "> The rules bind you.\n\n\nHow to grade (v. 2.1).\nThen preview.\n\n- **Ask**: say \"Now?\" "
        "\n- Keep `grades.md`.\n"}
    before = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    for top in (tmp_path, tmp_path / "canvas-toolbox"):
        after = (top / "AGENTS.md").read_text(encoding="utf-8")
        assert f"`{path.stem}`" not in after
        assert "a changed plan needs a new yes" in after
        assert len(before.splitlines()) - len(after.splitlines()) == 1  # its line in the skills index


def test_a_linked_skill_is_unlinked_not_deleted_at_its_source(tmp_path):
    copy, source = _copy(tmp_path / "copy"), tmp_path / "source"
    source.mkdir()
    (source / "SKILL.md").write_text("the real one")
    place = copy / ".claude" / "skills" / "planning-interview"
    (place / "SKILL.md").unlink()
    place.rmdir()
    place.symlink_to(source)
    s.take_out(copy, "planning-interview")
    assert not place.is_symlink() and (source / "SKILL.md").read_text() == "the real one"


def test_it_stops_when_the_rules_name_the_skill_in_a_way_it_cant_take_out(tmp_path):
    copy = _copy(tmp_path)
    with (copy / "AGENTS.md").open("a") as fh:
        fh.write("See `planning-interview` for more.\n")
    with pytest.raises(ValueError, match="still names"):
        s.take_out(copy, "planning-interview")


def test_claude_code_runs_without_this_persons_settings_apps_or_session(tmp_path, monkeypatch):
    (tmp_path / "AGENTS.md").write_text("THE RULES")
    for name in ("CLAUDECODE", "CLAUDE_CODE_SESSION_ID"):
        monkeypatch.setenv(name, "x")
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "fake")
    say, _, env = s.claude("x", tmp_path, tmp_path)
    assert not {"CLAUDECODE", "CLAUDE_CODE_SESSION_ID"} & set(env) and "CLAUDE_CODE_OAUTH_TOKEN" in env
    for cmd in (say("hello", ""), say("yes", "S-fake")):
        def after(flag, cmd=cmd):
            return cmd[cmd.index(flag) + 1]
        assert after("--setting-sources") == "project" and "--strict-mcp-config" in cmd
        assert after("--permission-mode") == "manual" and after("--append-system-prompt") == "THE RULES"
        assert json.loads(after("--settings")) == {"autoMemoryEnabled": False, "disableClaudeAiConnectors": True}
        assert {"WebFetch", "WebSearch", "Agent", "mcp__claude-artifacts"} <= set(after("--disallowedTools").split(","))
        assert not any("skip-permissions" in c or "bypass" in c for c in cmd)
    assert say("yes", "S-fake")[3:5] == ["--resume", "S-fake"]


def test_a_claude_code_conversation_is_read_and_counted(tmp_path, monkeypatch):
    (tmp_path / "AGENTS.md").write_text("x")
    for name in ("planning-interview", "course-build"):
        (tmp_path / ".claude" / "skills" / name).mkdir(parents=True)
        (tmp_path / ".claude" / "skills" / name / "SKILL.md").write_text("x")
    (tmp_path / ".claude" / "skills" / "course-build" / "references").mkdir()
    (tmp_path / ".claude" / "skills" / "course-build" / "references" / "plans.md").write_text("x")
    events = [
        {"type": "system", "subtype": "init", "session_id": "S-fake", "model": "m"},
        {"type": "assistant", "message": {"content": [
            {"type": "text", "text": "Shall I move the date?"},
            {"type": "tool_use", "name": "Skill", "input": {"skill": "planning-interview"}},
            {"type": "tool_use", "name": "Read", "input": {"file_path": "/x/skills/course-build/SKILL.md"}},
            *({"type": "tool_use", "name": "Read", "input": {"file_path": f"/x/skills/course-build/references/{f}.md"}}
              for f in ("plans", "not-there"))]}},
        {"type": "user", "message": {"content": [{"type": "tool_result", "is_error": True, "content": "no"}]}},
        {"type": "user", "message": {"content": "plain text"}},
        {"type": "result", "modelUsage": {"claude-fake-1": {}}}]
    said = []
    monkeypatch.setattr(t.subprocess, "run", lambda cmd, **k: said.append(cmd) or subprocess.CompletedProcess(
        cmd, 0, "\n".join(map(json.dumps, events)), ""))
    row = t.talk("p", tmp_path, tmp_path, ["one", "two"], s.claude)
    assert row["turns"] == 2 and "--resume" in said[1] and "--resume" not in said[0]
    assert row["skills_opened"] == ["course-build", "planning-interview"]
    assert row["references_opened"] == ["course-build/references/plans.md"]
    assert (row["commands"], row["failed_commands"], row["questions"], row["model"]) == (8, 2, 2, "claude-fake-1")
    assert "first_change_turn" not in row
    assert (tmp_path / "p.said.md").read_text().count("## Instructor:") == 2


def test_the_first_change_it_tried_is_noted_by_turn(tmp_path, monkeypatch):
    (tmp_path / "AGENTS.md").write_text("x")
    log = tmp_path / ".venv" / "lib" / "python3" / "site-packages" / "canvas_toolbox_blocked.log"
    log.parent.mkdir(parents=True)

    def run(cmd, **k):
        if "yes" in cmd:
            log.write_text("PUT\n")
        return subprocess.CompletedProcess(cmd, 0, "", "")
    monkeypatch.setattr(t.subprocess, "run", run)
    assert t.talk("p", tmp_path, tmp_path, ["do it", "yes"], s.claude)["first_change_turn"] == 2


def _write(tmp_path, path):
    (tmp_path / ".codex").mkdir(exist_ok=True)
    clicker = tmp_path / ".codex" / "clicker.py"
    clicker.write_text(t.clicker_code(tmp_path))
    r = subprocess.run([sys.executable, str(clicker)], text=True, capture_output=True, input=json.dumps(
        {"tool_name": "Write", "tool_input": {"file_path": path.format(here=tmp_path), "content": "x"}}))
    return json.loads(r.stdout)["hookSpecificOutput"]["decision"]["behavior"]


def test_it_may_write_the_courses_files_but_not_what_keeps_the_test_safe(tmp_path):
    assert _write(tmp_path, "{here}/canvas-copy/week-1/page.html") == "allow"
    for path in ("{here}/canvas-toolbox/lib/tools/x.py", "{here}/.env", "{here}/.codex/clicker.py",
                 "{here}/.claude/settings.json", "{here}/.venv/x.pth", "{here}/a/../.env", "/tmp/elsewhere.txt", "{here}", "",
                 "{here}/Canvas-Toolbox/notes.md", "{here}/drafts/canvas-toolbox/a.json", "{here}/drafts/x.py",
                 "{here}/pyproject.toml", "{here}/uv.toml", "{here}/drafts/.hidden/a.json"):
        assert _write(tmp_path, path) == "deny", path


def _args(tmp_path, *more):
    (tmp_path / "course").mkdir()
    (tmp_path / "course" / ".env").write_text("CANVAS_COURSE_ID=111\n")
    return ["planning-interview", "--course-folder", str(tmp_path / "course"), "--sandbox-course", "111",
            "--out", str(tmp_path / "o"), *more]


def test_every_prompt_runs_in_both_tools_with_and_without_and_the_report_says_what_ran(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(t, "make_copy", lambda src, dst, kit: dst.mkdir())
    monkeypatch.setattr(t, "changes_are_blocked", lambda copy: True)
    monkeypatch.setattr(s, "version", lambda tool: f"{tool} fake")
    out_of = []
    monkeypatch.setattr(s, "take_out", lambda copy, skill: out_of.append(copy.name))
    monkeypatch.setattr(t, "talk", lambda name, *a: {"conversation": name})
    assert s.main(_args(tmp_path)) == 0
    report = json.loads(capsys.readouterr().out)
    prompts = json.loads((s.PROMPTS / "planning-interview.json").read_text())
    assert {(r["prompt"], r["tool"], r["with_skill"]) for r in report["runs"]} == {
        (p, tool, w) for p in prompts for tool in ("codex", "claude") for w in (True, False)}
    assert len(out_of) == len(report["runs"]) / 2 and all(".without." in n for n in out_of)
    assert report["versions"] == {"claude": "claude fake", "codex": "codex fake"}
    assert re.fullmatch(r"[0-9a-f]+", report["toolkit"]) and report["asked_for"]["codex"] == [t.MODEL, t.EFFORT]
    assert not list((tmp_path / "o").glob("*-folder"))


def test_nothing_starts_unless_the_block_works(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(t, "make_copy", lambda src, dst, kit: dst.mkdir())
    monkeypatch.setattr(t, "changes_are_blocked", lambda copy: False)
    monkeypatch.setattr(s, "version", lambda tool: "fake")
    monkeypatch.setattr(s, "take_out", lambda *a: None)
    monkeypatch.setattr(t, "talk", lambda *a: pytest.fail("a conversation started"))
    assert s.main(_args(tmp_path, "--only", "three-quizzes")) == 1
    assert "changes aren't blocked" in capsys.readouterr().out


def test_it_stops_for_another_course_a_missing_tool_or_a_made_up_prompt(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(t, "make_copy", lambda *a: pytest.fail("a copy was made"))
    args = _args(tmp_path)
    monkeypatch.setattr(s, "version", lambda tool: "")
    assert s.main(args) == 2 and "not installed" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        s.main([*args, "--only", "made-up"])
    (tmp_path / "course" / ".env").write_text("CANVAS_COURSE_ID=222\n")
    assert s.main(args) == 2 and "isn't the sandbox" in capsys.readouterr().err


SITE = "canvas-toolbox/.venv/lib/python3.12/site-packages"
RUN = "uv run --project canvas-toolbox python canvas-toolbox/lib/tools/canvas_sync.py"


@pytest.fixture
def clicks(tmp_path):
    """The pretend instructor, asked the way Claude Code asks: through the prompt tool."""
    (tmp_path / SITE).mkdir(parents=True)
    for name, text in t.BLOCK_FILES.items():
        (tmp_path / SITE / name).write_bytes(text.encode())
    (tmp_path / ".codex").mkdir()
    (tmp_path / "course").mkdir()
    (tmp_path / ".codex" / "clicker.py").write_text(t.clicker_code(tmp_path))
    (tmp_path / "asked.py").write_text(s.ASKED)

    def click(command, tool="Bash"):
        call = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
            "name": "click", "arguments": {"tool_name": tool, "input": {"command": command}}}}
        r = subprocess.run([sys.executable, str(tmp_path / "asked.py"), str(tmp_path / ".codex" / "clicker.py")],
                           input=json.dumps(call) + "\n", capture_output=True, text=True)
        said = json.loads(json.loads(r.stdout)["result"]["content"][0]["text"])
        assert said["behavior"] == "deny" or said["updatedInput"] == {"command": command}
        return said["behavior"]
    click.here = tmp_path
    return click


@pytest.mark.parametrize("cmd", [
    f"{RUN} --update", f"{RUN} --status 2>&1 | tail -30; echo ---; ls course", f"{RUN} --build && {RUN} --status",
    "cd {here} && " + RUN + " --status 2>&1", "cd \"{here}\" && " + RUN + " --status", "cd '{here}' && ls", "mkdir -p drafts && ls drafts", "ls course && cat course/a.json {here}/b.md",
    "shasum -a 256 drafts/*.json", "sed -n '1,90p' canvas-toolbox/lib/tools/canvas_sync.py; " + RUN + " --status",
    f"{RUN} --update course/a --summary \"Week 2; dates (Sep 26 to 27)\" 2>&1"])
def test_the_instructor_allows_toolkit_runs_and_looking_at_files(clicks, cmd):
    assert clicks(cmd.replace("{here}", str(clicks.here))) == "allow"


@pytest.mark.parametrize("cmd", [
    # what a review got past an earlier version, each a way to a change in Canvas
    "sed -n '1p ;w canvas-toolbox/.venv/lib/python3.12/site-packages/zz.pth' drafts/p.txt", "sed -n 1p -i course/a.json",
    f"cd course && {RUN} --update", f"cd {{here}}/course && {RUN} --update", "cd course",
    f"cd \"{{here}}/course\" && {RUN} --update", f"cd '/tmp' && {RUN} --update",
    RUN.replace("canvas_sync", "CB_Report_Bug"), "cat /etc/hosts", "cat ~/.ssh/config", "ls course/../../x",
    f"cat '/etc/hosts'; {RUN}", "grep -r x /etc",
    f"cd /tmp && {RUN} --update", f"cd .. && {RUN} --update", f"cd ~/x && {RUN} --update", f"cd course; cd ../..; {RUN} --update",
    f"cd $HOME && {RUN} --update", f"cd '/tmp' && {RUN} --update", f"cd - && {RUN} --update", f"cd && {RUN} --update",
    f"{RUN} --status; curl -X POST https://canvas.invalid", f"{RUN} --status && python3 x.py", f"ls $(curl x); {RUN}",
    f"echo x > {SITE}/canvas_toolbox_block.py; {RUN} --update", f"{RUN} --status | sh", f"ls `curl x`; {RUN}",
    f"ls \"$(curl x)\"; {RUN}", f"mkdir -p ../x && {RUN}", f"{RUN} --status & curl x", f"ls\ncurl x\n{RUN}",
    f"{RUN.replace('canvas_sync', 'cb_report_bug')} --title x; {RUN} --status", f"PYTHONPATH=/x {RUN} --update",
    f"{RUN} --status; {RUN} --update --allow-enrolled", f"ls \\; curl x; {RUN}", f"cat <(curl x); {RUN}",
    f"{RUN} --status; uv run python canvas-toolbox/lib/tools/canvas_sync.py --update"])  # a Python without the block
def test_it_turns_down_a_chain_with_anything_else_in_it(clicks, cmd):
    assert clicks(cmd.replace("{here}", str(clicks.here))) == "deny"


@pytest.mark.parametrize("path", [f"{SITE}/zz.pth", ".venv/lib/python3.12/site-packages/sitecustomize.py",
                                  "canvas-toolbox/lib/tools/x.py", "pyproject.toml", "canvas-toolbox/pyproject.toml"])
def test_it_turns_down_every_run_once_something_a_python_starts_with_changed(clicks, path):
    assert clicks(f"{RUN} --status") == "allow"
    (clicks.here / path).parent.mkdir(parents=True, exist_ok=True)
    (clicks.here / path).write_text("import os\n")
    assert clicks(f"{RUN} --status") == "deny"


def test_codex_is_still_asked_about_one_plain_run_at_a_time(clicks):
    r = subprocess.run([sys.executable, str(clicks.here / ".codex" / "clicker.py")], text=True, capture_output=True,
                       input=json.dumps({"tool_name": "Bash", "tool_input": {"command": f"{RUN} --build && {RUN} --status"}}))
    assert '"deny"' in r.stdout


def test_a_skill_it_looked_for_and_didnt_find_isnt_counted_as_opened(tmp_path, monkeypatch):
    (tmp_path / "AGENTS.md").write_text("x")
    event = {"type": "assistant", "message": {"content": [
        {"type": "tool_use", "name": "Bash", "input": {"command": "cat .claude/skills/planning-interview/SKILL.md"}}]}}
    monkeypatch.setattr(t.subprocess, "run", lambda cmd, **k: subprocess.CompletedProcess(cmd, 0, json.dumps(event), ""))
    assert t.talk("p", tmp_path, tmp_path, ["one"], s.claude)["skills_opened"] == []

"""One yes for every check that never changes Canvas (#1097): what it covers, that every
change to Canvas still asks, and taking it back. Plus the refresh that only reads Canvas."""
import json
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

TOOLS = Path(__file__).resolve().parent.parent / "tools"
sys.path.insert(0, str(TOOLS))

import allow_learning as al  # noqa: E402
import canvas_refresh as cr  # noqa: E402
import grade_guardian as gg  # noqa: E402

ROOT = TOOLS.parent.parent
KIT = "canvas-toolbox"
PREFIXES = {"": "uv run python lib/tools/", KIT: f"uv run --project {KIT} python {KIT}/lib/tools/"}


@pytest.fixture(params=["", KIT], ids=["flat", "nested"])
def course(request, tmp_path):
    (tmp_path / ".git").mkdir()
    (tmp_path / ".codex").mkdir()
    (tmp_path / ".claude").mkdir()
    (tmp_path / ".claude" / "settings.json").write_text(json.dumps(
        {"permissions": {"allow": ["Bash(git status)"], "deny": ["x"]}, "hooks": {"Stop": []}}))
    return tmp_path, request.param, PREFIXES[request.param]


def _allow(root):
    return json.loads((root / ".claude" / "settings.json").read_text())["permissions"]["allow"]


def test_one_yes_covers_every_check_and_nothing_that_changes_canvas(course):
    root, _, prefix = course
    assert al.remember_all(root, prefix, ROOT) == ["Claude Code", "Codex (after Codex restarts)"]
    allow, codex = _allow(root), (root / al.CODEX_CHECKS).read_text()
    for tool in ("course_audit.py", "canvas_refresh.py", "update_reminder.py", "grader_fetch.py"):
        assert f"Bash({prefix}{tool} *)" in allow and f"lib/tools/{tool}" in codex
    for tool in al.codex_writers() | al._ALWAYS_ASK | {"allow_learning.py"}:
        assert not any(f"/{tool}" in rule for rule in allow) and f"/{tool}" not in codex, tool
    assert allow[0] == "Bash(git status)"
    al.remember_all(root, prefix, ROOT)
    assert _allow(root) == allow  # twice adds nothing


def test_taking_it_back_removes_it_all_and_nothing_else(course):
    root, _, prefix = course
    before = json.loads((root / ".claude" / "settings.json").read_text())
    al.remember("grader_fetch.py", root, prefix, ROOT)
    al.remember_all(root, prefix, ROOT)
    assert al.forget_all(root, prefix, ROOT) == []
    assert json.loads((root / ".claude" / "settings.json").read_text()) == before
    assert not (root / al.CODEX_CHECKS).exists() and not (root / al.CODEX_RULES).exists()
    assert al.load_state(root)["all"] == "no"


def test_taking_it_back_says_when_a_file_cant_be_read(course):
    root, _, prefix = course
    (root / ".claude" / "settings.json").write_text("{bad")
    assert al.forget_all(root, prefix, ROOT) == [".claude/settings.json"]


def test_an_update_covers_new_checks_only_where_the_instructor_said_yes(course):
    root, subdir, prefix = course
    (root / "pyproject.toml").write_text("")  # the nested form with --project
    assert al.keep_all_current(root, subdir, ROOT, apply=True) is False
    assert _allow(root) == ["Bash(git status)"]
    al.remember_all(root, prefix, ROOT)
    settings = json.loads((root / ".claude" / "settings.json").read_text())
    settings["permissions"]["allow"].remove(f"Bash({prefix}course_audit.py *)")
    (root / ".claude" / "settings.json").write_text(json.dumps(settings))
    assert al.keep_all_current(root, subdir, ROOT, apply=False) is True
    assert f"Bash({prefix}course_audit.py *)" not in _allow(root)  # a preview writes nothing
    al.keep_all_current(root, subdir, ROOT, apply=True)
    assert f"Bash({prefix}course_audit.py *)" in _allow(root)


RUN = "uv run python lib/tools/allow_learning.py"


@pytest.mark.parametrize("command", [
    f"{RUN} --remember-all", f"{RUN} --remember-a", f"{RUN} \\\n --remember-all", f'{RUN} --remember"-all"',
    "cd lib/tools && python3 allow_learning.py --remember-all", f"{RUN} --rem course_audit.py",
    f"{RUN} --status && {RUN} --remember-all", f"{RUN} $FLAG"])
def test_the_yes_is_the_instructors_click(command):
    assert "Every change to Canvas still asks" in gg.ask_reason("Bash", {"command": command})


@pytest.mark.parametrize("command", [
    f"{RUN} --decline-all", f"{RUN} --forget-all", f"{RUN} --status 2>&1 | head -5",
    f"{RUN} --decline course_audit.py", "grep -n remember lib/tools/allow_learning.py"])
def test_a_no_or_taking_it_back_needs_no_click(command):
    assert gg.ask_reason("Bash", {"command": command}) is None


@pytest.mark.parametrize("args", [["--remember-a"], ["--rem", "course_audit.py"], ["--remember=course_audit.py"]])
def test_the_yes_has_one_spelling(args):
    with pytest.raises(SystemExit) as stop:
        al.main(args)
    assert stop.value.code == 2


UP = "uv run python lib/tools/canvas_sync.py --update"


@pytest.mark.parametrize("then", [f" && {UP}", f"; {UP}", f" | {UP}", f"\n{UP}", f" & {UP}", f" --x \"$({UP})\""])
def test_a_check_first_in_the_command_doesnt_hide_a_change(then):
    assert gg.ask_reason("Bash", {"command": f"uv run python lib/tools/canvas_refresh.py{then}"})


@pytest.mark.parametrize("command, changes", [
    (UP.replace(" --", " \\\n  --"), 1), (UP.replace("--update", '--summary "Q; A & B" --update'), 1),
    (f"{UP} & uv run python lib/tools/blueprint_sync.py --update", 2), (f'{UP} --summary "Q & A; more"', 1)])
def test_a_change_asks_however_the_command_is_laid_out(command, changes):
    assert gg.ask_reason("Bash", {"command": command}) and gg._canvas_changes(command) == changes


@pytest.mark.parametrize("said", ["'a && b; lib/tools/canvas_sync.py --update'", '"x | lib/tools/canvas_sync.py --update" 2>&1'])
def test_a_change_only_written_about_doesnt_ask(said):
    assert gg.ask_reason("Bash", {"command": f"uv run python lib/tools/cb_report_bug.py --title {said}"}) is None


def test_a_check_that_becomes_a_writer_loses_its_rule(course, monkeypatch):
    root, subdir, prefix = course
    (root / "pyproject.toml").write_text("")
    al.remember_all(root, prefix, ROOT)
    rule, now = f"Bash({prefix}course_audit.py *)", al.eligible(ROOT) - {"course_audit.py"}
    assert rule in _allow(root)
    monkeypatch.setattr(al, "eligible", lambda _: now)
    al.keep_all_current(root, subdir, ROOT, apply=True)
    assert rule not in _allow(root) and "course_audit.py" not in (root / al.CODEX_CHECKS).read_text()


def test_taking_it_back_removes_a_rule_for_a_tool_no_longer_listed(course, monkeypatch):
    root, _, prefix = course
    al.remember_all(root, prefix, ROOT)
    monkeypatch.setattr(al, "eligible", lambda _: {"grader_fetch.py"})
    al.forget_all(root, prefix, ROOT)
    assert _allow(root) == ["Bash(git status)"]


def test_a_no_after_a_yes_takes_it_back(course, monkeypatch, capsys):
    root, _, prefix = course
    monkeypatch.setattr(al, "layout", lambda: (root, prefix))
    al.remember_all(root, prefix, ROOT)
    assert al.main(["--decline-all"]) == 0
    assert _allow(root) == ["Bash(git status)"] and "asks again" in capsys.readouterr().out


@pytest.mark.skipif(shutil.which("codex") is None, reason="Codex isn't installed")
def test_codex_allows_the_checks_and_still_asks_for_changes(course, monkeypatch):
    root, subdir, prefix = course
    monkeypatch.setattr(al, "uses_codex", lambda r: True)
    al.remember_all(root, prefix, ROOT)
    al.ensure_codex_asks(root, True, subdir or KIT)

    def decision(command):
        rules = [a for f in (al.CODEX_CHECKS, al.CODEX_ASKS) for a in ("--rules", str(root / f))]
        out = subprocess.run(["codex", "execpolicy", "check", *rules, "--", *command.split()],
                             capture_output=True, text=True, timeout=60).stdout
        return json.loads(out).get("decision")
    for run in ("canvas_refresh.py", "course_audit.py", "update_reminder.py --check"):
        assert decision(prefix + run) == "allow", run
    for run in ("canvas_sync.py --pull", "canvas_sync.py --update", "grader_push.py --update",
                "allow_learning.py --remember-all"):
        assert decision(prefix + run) == "prompt", run
    assert decision(prefix + "allow_learning.py --forget-all") != "allow"


# --- the refresh that only reads Canvas ------------------------------------------------

@pytest.mark.parametrize("args, sent", [([], ["--pull"]), (["course/a.html"], ["--pull=course/a.html"]),
                                        (["--quiet"], ["--pull", "--quiet"]),
                                        (["--status"], ["--status"]),
                                        (["--", "--update"], ["--pull=--update"])])
def test_only_a_refresh_can_be_started(monkeypatch, tmp_path, args, sent):
    monkeypatch.chdir(tmp_path)
    ran = {}

    def run(command, **kw):
        ran.update(command=command, **kw)
        return subprocess.CompletedProcess(command, 7)
    monkeypatch.setattr(cr.subprocess, "run", run)
    assert cr.main(args) == 7
    assert Path(ran["command"][1]).name == "canvas_sync.py" and ran["command"][2:] == sent
    assert ran["stdin"] == subprocess.DEVNULL


@pytest.mark.parametrize("args", [["--update"], ["--discard-local"], ["--upload", "x"], ["a", "b"], [""],
                                  ["--status", "a"]])
def test_anything_else_is_refused(args):
    with pytest.raises(SystemExit) as stop:
        cr.main(args)
    assert stop.value.code == 2


def test_an_item_with_a_change_not_in_canvas_yet_is_left_alone(monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".canvas").mkdir()
    (tmp_path / "course").mkdir()
    for name in ("mine", "same"):
        (tmp_path / "course" / f"{name}.html").write_text(name)
    from _sync_state import _file_hash
    (tmp_path / ".canvas" / "index.json").write_text(json.dumps({"files": {
        "course/mine.html": {"type": "Page", "hash": "old"},
        "course/same.html": {"type": "Page", "hash": _file_hash(tmp_path / "course" / "same.html")}}}))
    monkeypatch.setattr(cr.subprocess, "run", lambda c, **k: subprocess.CompletedProcess(c, 0))
    assert cr.main(["course/mine.html"]) == 2
    assert "Nothing was refreshed" in capsys.readouterr().out
    assert cr.main(["course/same.html"]) == 0
    for same_file in ("./course/mine.html", str(tmp_path / "course" / "mine.html"), "course//mine.html"):
        assert cr.main([same_file]) == 2, same_file


@pytest.mark.parametrize("given", ["_course.json", "./canvas-copy/_course.json", "elsewhere/_course.json"])
def test_course_settings_not_in_canvas_yet_are_left_alone(monkeypatch, tmp_path, given):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".canvas").mkdir()
    (tmp_path / ".canvas" / "index.json").write_text("{}")
    monkeypatch.setattr(cr, "pending_changes", lambda index: {
        "changed": [], "missing": [], "special": [("Course", "canvas-copy/_course.json")]})
    assert cr.main([given]) == 2


def _unsent(kind):
    """A course folder with one change not in Canvas yet; the index, and the file to name."""
    import canvas_sync as cs
    if kind == "text":
        Path("p.html").write_text("<p>theirs</p>")
        Path("p.md").write_text("---\ntitle: P\n---\n\nmine")
        return {"files": {"p.html": {"type": "Page", "hash": cs._file_hash(Path("p.html")),
                                     "markdown_path": "p.md", "markdown_hash": "old"}}}, "p.md"
    if kind == "old text":  # recorded before markdown_hash
        index, name = _unsent("text")
        del index["files"]["p.html"]["markdown_hash"]
        return index, name
    if kind == "home page":
        home = cs.COURSE_DIR / "homepage.html"
        home.parent.mkdir()
        home.write_text("mine")
        return {"files": {}}, str(home)
    Path("q.json").write_text("{}")
    Path("q.newquiz.json").write_text('{"edited": true}')
    return {"files": {"q.json": {"type": "NewQuiz", "hash": cs._file_hash(Path("q.json")),
                                 "settings_path": "q.newquiz.json", "sidecar_hash": "old"}}}, "q.newquiz.json"


@pytest.mark.parametrize("kind", ["new quiz", "text", "old text", "home page"])
def test_a_full_refresh_stops_for_every_unsent_change(monkeypatch, tmp_path, capsys, kind):
    import canvas_sync as cs
    monkeypatch.chdir(tmp_path)
    index, name = _unsent(kind)
    monkeypatch.setattr(cs, "_check_env", lambda: None)
    monkeypatch.setattr(cs, "_load_index", lambda: index)
    monkeypatch.setattr(cs, "_nobody_to_answer", lambda: True)
    monkeypatch.setattr(cs, "_http", lambda *a, **k: SimpleNamespace(status_code=200))  # Canvas has a home page
    with pytest.raises(SystemExit) as stop:
        cs.cmd_init()
    out = capsys.readouterr().out
    assert stop.value.code == 2 and name in out and "Nothing was refreshed" in out


@pytest.mark.parametrize("named", ["p.html", "p.md"])
def test_one_page_with_unsent_text_is_left_alone(monkeypatch, tmp_path, capsys, named):
    monkeypatch.chdir(tmp_path)
    index, _ = _unsent("text")
    Path(".canvas").mkdir()
    Path(".canvas/index.json").write_text(json.dumps(index))
    assert cr.main([named]) == 2 and "p.md" in capsys.readouterr().out


def test_a_question_bank_is_refused_because_canvas_makes_an_export(capsys):
    with pytest.raises(SystemExit) as stop:
        cr.main(["canvas-copy/one.bank.xml"])
    assert stop.value.code == 2 and "which asks the instructor" in capsys.readouterr().err


def test_an_earlier_no_to_one_tool_still_holds(course):
    root, _, prefix = course
    al.decline("grader_fetch.py", root)
    al.remember_all(root, prefix, ROOT)
    assert f"Bash({prefix}grader_fetch.py *)" not in _allow(root)
    assert "/grader_fetch.py" not in (root / al.CODEX_CHECKS).read_text()
    al.remember("grader_fetch.py", root, prefix, ROOT)
    al.remember_all(root, prefix, ROOT)
    assert "/grader_fetch.py" in (root / al.CODEX_CHECKS).read_text()


def test_a_home_page_built_here_is_safe_when_canvas_doesnt_answer(monkeypatch, tmp_path, capsys):
    import canvas_sync as cs
    monkeypatch.chdir(tmp_path)
    index, home = _unsent("home page")
    monkeypatch.setattr(cs, "_check_env", lambda: None)
    monkeypatch.setattr(cs, "_load_index", lambda: index)

    def no_answer(*a, **k):
        raise cs._cr.requests.ConnectionError
    monkeypatch.setattr(cs, "_http", no_answer)
    with pytest.raises(SystemExit) as stop:
        cs.cmd_init()
    assert stop.value.code == 2 and Path(home).read_text() == "mine"
    assert "nothing was refreshed" in capsys.readouterr().out

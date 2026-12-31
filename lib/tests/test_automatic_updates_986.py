"""Automatic toolkit updates (#986) and the one settings tool (#990)."""
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
import _automatic_updates as au  # noqa: E402
import allow_learning as al  # noqa: E402
import automatic_mode  # noqa: E402
import grade_guardian as gg  # noqa: E402
import toolkit_settings as ts  # noqa: E402

RUN = "uv run python canvas-toolbox/lib/tools/toolkit_settings.py"
# The fake toolkit's update: writes the version it installed, or fails when told to.
_UPDATE = '''import pathlib, re, sys
kit = pathlib.Path({kit!r})
v = re.search('version = "(.*)"', (kit / "pyproject.toml").read_text()).group(1)
if v == {broken!r}:
    pathlib.Path("installed.txt").write_text("half of " + v)
    sys.exit("it broke (fake)")
pathlib.Path("installed.txt").write_text(v)
print("What's new: something (fake)")
'''


def _git(d, *a):
    return subprocess.run(["git", "-C", str(d), "-c", "user.email=t@t", "-c", "user.name=t", *a],
                          check=True, capture_output=True, text=True).stdout.strip()


class Course:
    """A course folder with automatic updates on, and the address its toolkit comes from."""

    def __init__(self, tmp, monkeypatch, flat, broken=""):
        self.origin, self.root = tmp / "origin", tmp / "course"
        self.root.mkdir()
        _git(self.root, "init", "-q")
        self.kit = self.root / (au.CLONE_DIR if flat else "canvas-toolbox")
        self.origin.mkdir()
        _git(self.origin, "init", "-q", "-b", "main")
        home = self.root if flat else self.origin
        script = home / "lib" / "tools" / "cb_update.py"
        script.parent.mkdir(parents=True)
        script.write_text(_UPDATE.format(kit=str(self.kit), broken=broken))
        self.release("3.2.1")
        subprocess.run(["git", "clone", "-q", str(self.origin), str(self.kit)], check=True)
        if not flat:
            monkeypatch.setattr(au, "clone_of", lambda root: self.kit)
        monkeypatch.delenv(au.UPDATE_CHECK_OFF, raising=False)
        assert au.turn(self.root, True)

    def release(self, version, tools=("canvas-sync",), **files):
        manifest = self.origin / "agent-packages" / "p" / "manifest.yaml"
        manifest.parent.mkdir(parents=True, exist_ok=True)
        manifest.write_text("id: p\ntools:\n" + "".join(
            f"- id: {t}\n  effect: canvas_content_write\n" for t in tools))
        (self.origin / "pyproject.toml").write_text(f'version = "{version}"\n')
        for name, text in files.items():
            (self.origin / name).write_text(text)
        _git(self.origin, "add", "-A")
        _git(self.origin, "commit", "-qm", version)

    def update(self):
        """What the start of a session does: the check names the update, then it runs."""
        au._save(self.root, {**au.load(self.root), "offered": time.time()})
        return au.update(self.root)

    @property
    def version(self):
        return (self.kit / "pyproject.toml").read_text().split('"')[1]

    @property
    def installed(self):
        f = self.root / "installed.txt"
        return f.read_text() if f.exists() else None


@pytest.fixture(params=[True, False], ids=["flat", "nested"])
def flat(request):
    return request.param


def test_a_small_update_installs_and_says_whats_new(tmp_path, monkeypatch, flat):
    c = Course(tmp_path, monkeypatch, flat)
    c.release("3.2.2")
    code, said = c.update()
    assert (code, c.version, c.installed) == (0, "3.2.2", "3.2.2")
    assert "What's new" in said and "from version 3.2.1 to 3.2.2" in said
    assert not au.due(c.root)
    assert c.update() == (0, "The toolkit is up to date.")


@pytest.mark.parametrize("version, tools, why", [
    ("3.3.0", ("canvas-sync",), "bigger change (version 3.2.1 to 3.3.0)"),
    ("4.0.0", ("canvas-sync",), "bigger change"),
    ("3.2.0", ("canvas-sync",), "bigger change"),
    ("3.2.2", ("canvas-sync", "page-eraser"), "a new tool that changes Canvas")])
def test_a_bigger_one_or_a_new_tool_that_changes_canvas_asks(tmp_path, monkeypatch, flat,
                                                             version, tools, why):
    c = Course(tmp_path, monkeypatch, flat)
    c.release(version, tools)
    code, said = c.update()
    assert (code, c.version, c.installed) == (0, "3.2.1", None)
    assert why in said and "ask once" in said and "cb_update.py --pull --apply" in said
    assert "don't ask again" in c.update()[1]


def test_one_that_fails_goes_back_and_is_said_once(tmp_path, monkeypatch, flat):
    c = Course(tmp_path, monkeypatch, flat, broken="3.2.2")
    c.release("3.2.2")
    code, said = c.update()
    assert (code, c.version, c.installed) == (1, "3.2.1", None)
    assert "it broke (fake)" in said and "put back as it was" in said and "offer to report" in said
    assert au.due(c.root)  # the next session tries again
    assert "don't repeat it" in c.update()[1]
    c.release("3.2.3")
    assert c.update()[0] == 0 and c.version == "3.2.3"


def test_the_instructors_own_edits_are_never_replaced(tmp_path, monkeypatch, flat):
    c = Course(tmp_path, monkeypatch, flat)
    c.release("3.2.2")
    (c.kit / "pyproject.toml").write_text('version = "3.2.1"\n# mine\n')
    code, said = c.update()
    assert (code, c.installed) == (1, None) and "pyproject.toml" in said
    assert "# mine" in (c.kit / "pyproject.toml").read_text()


def test_flat_a_changed_copy_or_a_file_of_the_same_name_stops_it(tmp_path, monkeypatch):
    from cb_flatten import render_gitignore_block
    c = Course(tmp_path, monkeypatch, True)
    (c.root / ".gitignore").write_text(render_gitignore_block(["pyproject.toml"]))
    (c.root / "pyproject.toml").write_text("mine")
    c.release("3.2.2", **{"notes.md": "theirs"})
    (c.root / "notes.md").write_text("mine too")
    code, said = c.update()
    assert (code, c.version) == (1, "3.2.1") and "pyproject.toml, notes.md" in said


def test_a_toolkit_from_another_address_isnt_installed(tmp_path, monkeypatch, flat):
    c = Course(tmp_path, monkeypatch, flat)
    c.release("3.2.2")
    data = au.load(c.root)
    au._save(c.root, {**data, "source": "https://example.invalid/other.git"})
    assert c.update()[0] == 1 and c.version == "3.2.1"


def test_offline_is_not_a_problem_to_report(tmp_path, monkeypatch, flat):
    c = Course(tmp_path, monkeypatch, flat)
    c.origin.rename(tmp_path / "gone")
    code, said = c.update()
    assert code == 0 and "Couldn't reach" in said and "report" not in said and au.due(c.root)


def test_off_or_held_off_by_another_program_nothing_happens(tmp_path, monkeypatch, flat):
    c = Course(tmp_path, monkeypatch, flat)
    c.release("3.2.2")
    monkeypatch.setenv(au.UPDATE_CHECK_OFF, "1")
    assert not au.due(c.root) and au.session_start_note(c.root) is None
    c.update()
    monkeypatch.delenv(au.UPDATE_CHECK_OFF)
    assert au.due(c.root) and "--update" in au.session_start_note(c.root)
    au.turn(c.root, False)
    assert not au.due(c.root)
    c.update()
    assert (c.version, c.installed) == ("3.2.1", None)


def test_only_just_after_the_session_start_check_named_it(tmp_path, monkeypatch, flat):
    c = Course(tmp_path, monkeypatch, flat)
    c.release("3.2.2")
    assert "only at the start of a session" in au.update(c.root)[1] and c.version == "3.2.1"
    assert au.session_start_note(c.root)
    assert au.update(c.root)[0] == 0 and c.version == "3.2.2"
    c.release("3.2.3")
    au.update(c.root)
    assert c.version == "3.2.2"  # one update for each time it's named


def test_a_folder_that_cant_update_gives_the_instructor_no_command(tmp_path, monkeypatch, flat):
    c = Course(tmp_path, monkeypatch, flat)
    _git(c.kit, "branch", "--unset-upstream")
    code, said = c.update()
    told, _, detail = said.partition("Detail, for you and not the instructor")
    assert code == 1 and "git" not in told and "git" in detail


# --- the real toolkit, in a real course folder ------------------------------------------------

_BROKEN = "raise SystemExit('broken (fake)'\n"  # not even valid Python


@pytest.mark.parametrize("layout", ["flat", "nested"])
def test_the_real_update_installs_and_a_broken_one_leaves_no_trace(tmp_path, monkeypatch, layout):
    root_kit = TOOLS.parents[1]
    origin, root = tmp_path / "origin", tmp_path / "course"
    for rel in subprocess.run(["git", "-C", str(root_kit), "ls-files"], capture_output=True,
                              text=True, check=True).stdout.splitlines():
        src, to = root_kit / rel, origin / rel
        if src.is_file():
            to.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, to)
    home = tmp_path / "home"
    home.mkdir()
    for key, value in {"HOME": home, "USERPROFILE": home, "CB_UPDATE_PINGS_OFF": 1,
                       "CB_TOKEN_FILE_OFF": 1}.items():
        monkeypatch.setenv(key, str(value))
    for key in ("CANVAS_API_TOKEN", "CANVAS_BASE_URL", "CANVAS_COURSE_ID", au.UPDATE_CHECK_OFF):
        monkeypatch.delenv(key, raising=False)
    _git(origin, "init", "-q", "-b", "main")

    def release(version, **files):
        text = (origin / "pyproject.toml").read_text()
        old = text.split('version = "')[1].split('"')[0]
        (origin / "pyproject.toml").write_text(text.replace(f'version = "{old}"', f'version = "{version}"', 1))
        for name, body in files.items():
            (origin / "lib" / "tools" / f"{name}.py").write_text(body)
        _git(origin, "add", "-A")
        _git(origin, "commit", "-qm", version)
        _git(origin, "tag", f"v{version}")
    release("9.9.1")
    root.mkdir()
    _git(root, "init", "-q")
    (root / ".codex").mkdir()
    flat = layout == "flat"
    kit = root / (au.CLONE_DIR if flat else "canvas-toolbox")
    subprocess.run(["git", "clone", "-q", str(origin), str(kit)], check=True)
    tool = kit / "lib" / "tools" / ("cb_flatten.py" if flat else "cb_update.py")
    subprocess.run([sys.executable, str(tool), "--apply"], cwd=root, check=True, capture_output=True)
    (root / "AGENTS.md").write_text((root / "AGENTS.md").read_text() + "\nMy course's own rule.\n")
    monkeypatch.setattr(au, "clone_of", lambda r: kit)
    assert au.turn(root, True)

    def update():
        au._save(root, {**au.load(root), "offered": time.time()})
        return au.update(root)

    def files():
        return {p.relative_to(root): p.read_bytes() for p in root.rglob("*")
                if p.is_file() and ".git" not in p.relative_to(root).parts
                and "__pycache__" not in p.parts}
    before = files()
    release("9.9.2", cb_update=_BROKEN, cb_flatten=_BROKEN)
    code, said = update()
    assert code == 1 and "put back as it was" in said, said
    assert files() == before
    good = {n: (TOOLS / f"{n}.py").read_text() for n in ("cb_update", "cb_flatten")}
    release("9.9.3", **good)
    code, said = update()
    assert code == 0 and "to 9.9.3" in said, said
    assert "My course's own rule." in (root / "AGENTS.md").read_text()

    # The instructor changed one of the toolkit's rules: it's never replaced without asking.
    rules = (root / "AGENTS.md").read_text()
    (root / "AGENTS.md").write_text(rules.replace("Students are codes", "Students are my codes", 1))
    (origin / "AGENTS.md").write_text((origin / "AGENTS.md").read_text().replace(
        "## Skills", "One more rule.\n\n## Skills", 1))
    before = files()
    release("9.9.4")
    code, said = update()
    assert code == 1 and "someone changed the toolkit's rules" in said, said
    assert files() == before


def test_the_question_is_asked_until_its_answered(tmp_path):
    assert au.offer(tmp_path) == ""  # no git: it can't be turned on
    (tmp_path / ".git").mkdir()
    assert "not asked yet" in au.offer(tmp_path)
    au.turn(tmp_path, False)
    assert au.offer(tmp_path) == ""


# --- only the instructor can turn it on --------------------------------------------------

@pytest.mark.parametrize("name", ["automatic-updates", "automatic-mode", "checks-without-asking"])
def test_turning_on_what_loosens_a_safeguard_is_the_instructors_click(name):
    cmd = f"{RUN} --set {name} on"
    assert gg.evaluate("Bash", {"command": cmd}) is None
    assert "Allow " in gg.ask_reason("Bash", {"command": cmd})
    assert gg.settings_allow("Bash", {"command": cmd}, None) is None
    off = {"command": f"{RUN} --set {name} off"}
    assert gg.evaluate("Bash", off) is None and gg.ask_reason("Bash", off) is None
    assert gg.settings_allow("Bash", off, None)


@pytest.mark.parametrize("cmd", [
    f"{RUN} --set 'automatic-updates' on",
    f"{RUN} --set automatic-up\\dates on",
    f"true && {RUN} --set automatic-updates on",
    f"{RUN} --set $(echo automatic-updates) on",
    "python -c 'import toolkit_settings as t; t.change(r, \"automatic-updates\", True)'",
    "python -c 'import _automatic_updates as u; u.turn(r, True)'",
    "echo '{\"on\": true}' > .git/canvas-toolbox-automatic-updates.json",
    "sed -i s/a/b/ lib/tools/_automatic_updates.py"])
def test_ways_around_the_click_are_refused(cmd):
    assert gg.evaluate("Bash", {"command": cmd})


@pytest.mark.parametrize("path", [".git/canvas-toolbox-automatic-updates.json",
                                  "lib/tools/_automatic_updates.py",
                                  "canvas-toolbox/lib/tools/toolkit_settings.py"])
def test_the_switch_and_its_tool_cant_be_edited(path):
    assert gg.evaluate("Write", {"file_path": path})


def test_the_update_runs_without_a_click_only_while_its_on(tmp_path):
    (tmp_path / ".git").mkdir()
    run = {"command": f"{RUN} --update"}
    assert gg.evaluate("Bash", run) is None
    assert gg.settings_allow("Bash", run, tmp_path) is None
    au.turn(tmp_path, True)
    assert gg.settings_allow("Bash", run, tmp_path)
    for other in (f"{RUN} --update; rm x", f"{RUN} --set automatic-mode on", f"{RUN} --status; rm x",
                  "uv run python canvas-toolbox/lib/tools/cb_update.py --update"):
        assert gg.settings_allow("Bash", {"command": other}, tmp_path) is None


def test_in_codex_the_rules_ask_and_allow_the_same_way(tmp_path):
    (tmp_path / ".git").mkdir()
    (tmp_path / ".codex").mkdir()

    def rules(decision):
        al.ensure_codex_asks(tmp_path, True)
        lines = (tmp_path / al.CODEX_ASKS).read_text().splitlines()
        return [ln for ln in lines if "toolkit_settings.py" in ln and f'"{decision}"' in ln]
    assert rules("prompt") and all(
        '["--set"], ["automatic-mode", "automatic-updates", "checks-without-asking"], ["on"]' in ln
        for ln in rules("prompt"))
    assert all('["off"]' in ln for ln in rules("allow"))
    au.turn(tmp_path, True)
    assert any('["--update"]' in ln for ln in rules("allow"))
    au.turn(tmp_path, False)
    assert not any('["--update"]' in ln for ln in rules("allow"))


# --- the settings tool ----------------------------------------------------------------------

@pytest.fixture
def course(tmp_path, monkeypatch):
    (tmp_path / ".git").mkdir()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(automatic_mode, "_root", lambda: tmp_path)
    monkeypatch.setattr(ts.pings, "CHOICE_FILE", tmp_path / "pings.json")
    monkeypatch.setattr(al, "layout", lambda: (tmp_path, "uv run python lib/tools/"))
    (tmp_path / ".claude").mkdir()
    (tmp_path / ".claude" / "settings.json").write_text("{}")
    return tmp_path


def test_status_lists_every_setting_and_since_when(course, capsys):
    assert ts.main(["--status"]) == 0
    said = capsys.readouterr().out
    for line in ("Automatic mode: off", "Automatic updates: off", "Update reminders: on",
                 "Update pings (every course folder on this computer): off"):
        assert line in said
    for name in ts.NAMES:
        assert ts.main(["--set", name, "on"]) == 0
    capsys.readouterr()
    ts.main(["--status"])
    assert capsys.readouterr().out.count(": on since 20") == 4  # the fifth doesn't keep a date
    for name in ts.NAMES:
        assert ts.main(["--set", name, "off"]) == 0
    capsys.readouterr()
    ts.main(["--status"])
    assert ": on" not in capsys.readouterr().out


def test_the_old_commands_still_change_the_same_settings(course, capsys):
    automatic_mode.main(["--on"])
    ts.main(["--status"])
    assert "Automatic mode: on since" in capsys.readouterr().out
    ts.main(["--set", "automatic-mode", "off"])
    assert not automatic_mode.is_on(course)


def test_a_setting_it_doesnt_know_changes_nothing(course):
    for bad in (["--set", "automatic", "on"], ["--set", "update-pings", "yes"]):
        with pytest.raises(SystemExit):
            ts.main(bad)
    assert not list((course / ".git").iterdir())


def test_a_program_that_stores_junk_reads_as_off(tmp_path):
    (tmp_path / ".git").mkdir()
    for junk in ("", "[]", '{"on": "yes"}'):
        (tmp_path / ".git" / au.STATE_FILE).write_text(junk)
        assert not au.is_on(tmp_path)
    assert json.dumps(au.load(tmp_path))

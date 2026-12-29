"""Typing `setup` in the starter folder installs everything (#1111): Git when it's missing,
setup continued where it stopped, grading, and the starter's text gone at the end."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "lib" / "tools"))

import cb_init  # noqa: E402
import course_agents_md as cam  # noqa: E402
from merge_cleanup import COURSE_MARKER  # noqa: E402

STARTER = ROOT / "starter" / "my-canvas-course" / "AGENTS.md"
INSTALL = ROOT / "scripts" / "install.sh"
PS1 = (ROOT / "scripts" / "install.ps1").read_text(encoding="utf-8")


def _program(folder, name, text):
    folder.mkdir(exist_ok=True)
    (folder / name).write_text("#!/bin/bash\n" + text + "\n")
    (folder / name).chmod(0o755)


def _install(tmp_path, *args, **env):
    course = tmp_path / "course"
    course.mkdir(exist_ok=True)
    done = subprocess.run(["/bin/bash", str(INSTALL), *args], cwd=course, capture_output=True, text=True, timeout=60,
                          env={"PATH": f"{tmp_path / 'bin'}:/usr/bin:/bin", "HOME": str(tmp_path), **env})
    return done.returncode, done.stdout + done.stderr


@pytest.fixture
def toolkit(tmp_path):
    """A stand-in toolkit whose setup says how it was started, and uv already there."""
    kit = tmp_path / "kit"
    _program(tmp_path / "bin", "uv", "echo uv 1")
    (kit / "bin").mkdir(parents=True)
    _program(kit / "bin", "cb-init", 'echo "SETUP $* in $(basename "$PWD")"; exit "${SETUP_EXIT:-0}"')
    for args in (["init", "-q"], ["add", "-A"],
                 ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "x"]):
        subprocess.run(["git", "-C", str(kit), *args], check=True)
    return {"CANVAS_TOOLBOX_INSTALL_FROM": str(kit)}


def test_it_downloads_and_starts_setup_with_grading(tmp_path, toolkit):
    code, out = _install(tmp_path, **toolkit)
    assert code == 0 and "SETUP --yes --grading --popup in course" in out
    assert "isn't finished" not in out


def test_setup_names_the_exact_command_to_run_again(monkeypatch, tmp_path, capsys):
    for script in (INSTALL.read_text(encoding="utf-8"), PS1):
        assert "CB_SETUP_COMMAND" in script
    starter = STARTER.read_text(encoding="utf-8")
    command = "curl -fsSL https://raw.githubusercontent.com/chaz-clark/canvas-toolbox/main/scripts/install.sh | bash"
    assert command in starter
    monkeypatch.setenv("CB_SETUP_COMMAND", command)
    cb_init._print_credential_next_step(tmp_path)
    out = capsys.readouterr().out
    assert f"from the same folder: {command}" in out and "cb-init yourself" not in out


@pytest.mark.parametrize("theirs", [None, "my notes"])
def test_an_empty_folder_learns_what_setup_means(tmp_path, toolkit, theirs):
    kit = tmp_path / "kit"
    (kit / "starter" / "my-canvas-course").mkdir(parents=True)
    (kit / "starter" / "my-canvas-course" / "AGENTS.md").write_text("starter")
    for args in (["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "y"]):
        subprocess.run(["git", "-C", str(kit), *args], check=True)
    rules = tmp_path / "course" / "AGENTS.md"
    if theirs:
        rules.parent.mkdir()
        rules.write_text(theirs)
    assert _install(tmp_path, **toolkit)[0] == 0
    assert rules.read_text() == (theirs or "starter")


def test_the_readme_sends_an_assistant_to_the_setup_steps_first():
    top = (ROOT / "README.md").read_text(encoding="utf-8")[:1500]
    assert "main/starter/my-canvas-course/AGENTS.md" in top


def test_running_it_again_continues_setup(tmp_path, toolkit):
    code, out = _install(tmp_path, SETUP_EXIT="1", **toolkit)
    assert code == 0 and "run this same command again" in out
    code, out = _install(tmp_path, **toolkit)
    assert code == 0 and "already here; continuing" in out and "SETUP --yes --grading" in out


def test_a_failed_download_says_so_and_touches_nothing_else(tmp_path):
    _program(tmp_path / "bin", "uv", "echo uv 1")
    theirs = tmp_path / "course" / "canvas-toolbox.download"
    theirs.mkdir(parents=True)
    (theirs / "notes.txt").write_text("mine")
    code, out = _install(tmp_path, CANVAS_TOOLBOX_INSTALL_FROM=str(tmp_path / "nothing-here"))
    assert code != 0 and "run this same command again" in out
    assert [p.name for p in (tmp_path / "course").iterdir()] == ["canvas-toolbox.download"]
    assert (theirs / "notes.txt").read_text() == "mine"


def _mac_without_git(tmp_path, xcode):
    """A Mac where only Apple's stand-in /usr/bin/git exists until the tools install."""
    _program(tmp_path / "bin", "uname", "echo Darwin")
    _program(tmp_path / "bin", "xcode-select", xcode)
    _program(tmp_path / "bin", "sleep", "exit 0")


@pytest.mark.skipif(not os.access("/usr/bin/git", os.X_OK), reason="no /usr/bin/git here")
def test_a_mac_without_git_waits_for_the_install_window(tmp_path, toolkit):
    done = tmp_path / "installed"
    _mac_without_git(tmp_path, f'[ "$1" = --install ] && {{ touch "{done}"; exit 1; }}; [ -e "{done}" ]')
    code, out = _install(tmp_path, **toolkit)
    assert code == 0 and "click Install" in out and "Git installed" in out and "SETUP" in out


@pytest.mark.skipif(not os.access("/usr/bin/git", os.X_OK), reason="no /usr/bin/git here")
def test_a_git_install_nobody_finishes_stops_and_says_to_run_it_again(tmp_path, toolkit):
    _mac_without_git(tmp_path, "exit 1")
    code, out = _install(tmp_path, GIT_WAIT="10", **toolkit)
    assert code != 0 and "run this same command again" in out
    assert not (tmp_path / "course" / "canvas-toolbox").exists()


def test_windows_installs_git_without_an_administrator_when_winget_cant():
    assert "winget install --id Git.Git" in PS1 and "/CURRENTUSER" in PS1
    assert "continuing its setup" in PS1 and "--yes --grading --popup @courseFlags" in PS1


def test_the_starter_runs_the_install_scripts_and_nothing_else():
    text = STARTER.read_text(encoding="utf-8")
    assert "main/scripts/install.sh | bash" in text and "main/scripts/install.ps1 | iex" in text
    assert [p.name for p in STARTER.parent.iterdir() if p.name != ".DS_Store"] == ["AGENTS.md"]


@pytest.mark.parametrize("added", ["", "\nLab reports are due on Fridays.\n"])
def test_the_toolkits_rules_replace_the_starters_text(tmp_path, added):
    rules = tmp_path / "AGENTS.md"
    rules.write_text(STARTER.read_text(encoding="utf-8") + added, encoding="utf-8")
    cam.ensure_nested_agents_md(tmp_path, ROOT, "9.9.9", apply=True)
    text = rules.read_text(encoding="utf-8")
    assert COURSE_MARKER in text and "canvas-toolbox:starter" not in text
    assert "not set up yet" not in text and added.strip() in text
    assert bool(list(tmp_path.glob("AGENTS.before*"))) == bool(added)  # theirs is backed up


@pytest.mark.parametrize("address, invited", [
    ("https://byui.instructure.com", True), ("byui.instructure.com/", True), ("https://canvas.byui.edu", True),
    ("https://school.instructure.com", False), ("https://notbyui.edu", False), ("", False)])
def test_byui_instructors_are_invited_to_the_user_group(capsys, address, invited):
    cb_init.print_welcome(address, grading=True)
    out = capsys.readouterr().out
    assert ("Connect directly with Chaz Clark and ask any questions you want." in out) is invited
    assert (cb_init.USER_GROUP in out) is invited
    assert "ready to grade" in out and "open this" in out


def test_a_setup_that_stops_late_still_ends_with_the_welcome(monkeypatch, tmp_path, capsys):
    """The sandbox refusing one folder is explained, and the next run still welcomes them."""
    kit = tmp_path / "canvas-toolbox"
    (kit / ".git").mkdir(parents=True)
    monkeypatch.setattr(cb_init, "REPO_ROOT", kit)
    monkeypatch.setattr(cb_init, "COURSE_ROOT", tmp_path)
    monkeypatch.setattr(cb_init, "_resolved_credentials", lambda root: {})
    for name in [n for n in vars(cb_init) if n.startswith("step_")]:
        monkeypatch.setattr(cb_init, name, lambda **k: True)

    def refused(**k):
        (tmp_path / "AGENTS.md").write_text(COURSE_MARKER)
        raise PermissionError(1, "Operation not permitted", ".agents")
    monkeypatch.setattr(cb_init, "step_14_slash_commands", refused)
    monkeypatch.setattr(sys, "argv", ["cb_init.py", "--yes", "--grading", "--mode", "adopter"])
    assert cb_init.main() == 1 and "outside it" in capsys.readouterr().out
    monkeypatch.setattr(cb_init, "step_14_slash_commands", lambda **k: True)
    assert cb_init.main() == 0 and "ready to grade" in capsys.readouterr().out
    assert cb_init.main() == 0 and "ready to grade" not in capsys.readouterr().out  # once


@pytest.mark.parametrize("edit", [
    lambda t: t.replace("<!-- canvas-toolbox:starter-end -->", "Labs are due Fridays.\n<!-- canvas-toolbox:starter-end -->"),
    lambda t: t.replace("<!-- canvas-toolbox:starter-end -->", "Labs are due Fridays.")])
def test_a_note_written_inside_the_starters_text_isnt_lost(tmp_path, edit):
    rules = tmp_path / "AGENTS.md"
    rules.write_text(edit(STARTER.read_text(encoding="utf-8")), encoding="utf-8")
    cam.ensure_nested_agents_md(tmp_path, ROOT, "9.9.9", apply=True)
    assert "not set up yet" not in rules.read_text(encoding="utf-8")
    assert "Labs are due Fridays." in next(tmp_path.glob("AGENTS.before*")).read_text(encoding="utf-8")


def test_a_student_list_made_before_anyone_enrolled_is_built_again(monkeypatch, tmp_path):
    import grader_fetch as gf
    master, ran = tmp_path / ".deid_master.csv", []
    master.write_text("deid_code,user_id\n")

    def build(cmd, **k):
        ran.append("--force" in cmd)
        master.write_text("deid_code,user_id\n" + ("S-1,1\n" if len(ran) > 1 else ""))
        return subprocess.CompletedProcess(cmd, 0)
    monkeypatch.setattr(gf.subprocess, "run", build)
    assert [gf.ensure_deid_master(master, "t", "1", "b") for _ in range(3)] == ["no students yet", "built", "present"]
    assert ran == [True, True]


def test_setup_gives_whole_commands(tmp_path, capsys):
    cb_init._print_credential_next_step(tmp_path)
    assert 'lib/tools/cb_enter_token.py" --popup' in capsys.readouterr().out.replace("\\", "/")


def test_typing_setup_later_still_means_something():
    assert "They type `setup`" in (ROOT / "AGENTS.md").read_text(encoding="utf-8")


# --- one line, one window -------------------------------------------------------------

def test_the_course_number_goes_straight_to_setup(tmp_path, toolkit):
    assert "SETUP --yes --grading --popup --course 12345 in course" in _install(tmp_path, "12345", **toolkit)[1]


@pytest.mark.parametrize("given, course", [
    ("12345", ("12345", "")), (" https://school.instructure.com/courses/12345/pages ", ("12345", "https://school.instructure.com")),
    ("school.instructure.com/courses/9", ("9", "https://school.instructure.com"))])
def test_a_course_is_its_number_or_its_link(given, course):
    assert cb_init.parse_course(given) == course


@pytest.fixture
def new_folder(monkeypatch, tmp_path):
    """A computer with no token: what the window is asked with, and whether they save one."""
    asked, saved = [], {"token": True}
    import cb_enter_token
    monkeypatch.setattr(cb_enter_token, "cmd_popup", lambda base: asked.append(base) or (0 if saved["token"] else 1))
    monkeypatch.setattr(cb_init, "credentials_already_resolve", lambda root: (False, ""))
    monkeypatch.setattr(cb_init, "IS_SUBDIRECTORY", True)
    monkeypatch.setattr(cb_init, "REPO_ROOT", tmp_path / "canvas-toolbox")

    def step(course, popup=True):
        return cb_init.step_3_env_stub(course_root=tmp_path, auto_yes=True, check_only=False, course=course, popup=popup)
    return step, asked, saved, tmp_path / ".env"


def test_setup_opens_the_token_window_and_goes_on(new_folder, capsys):
    step, asked, _, env = new_folder
    assert step(("12345", "https://school.instructure.com")) is True
    assert asked == ["https://school.instructure.com"]
    assert cb_init.read_env_file(env)["CANVAS_COURSE_ID"] == "12345"
    assert "tell them now" in capsys.readouterr().out


def test_a_closed_window_stops_with_what_to_do_and_keeps_the_course(new_folder, capsys):
    step, asked, saved, env = new_folder
    saved["token"] = False
    assert step(("12345", "")) is False and asked == [None]
    out = capsys.readouterr().out
    assert "NEXT STEP" in out and "Ask which Canvas course" not in out
    assert step(None, popup=False) is False and len(asked) == 1  # no window unless asked for


def test_a_mistyped_number_is_corrected_but_a_folder_never_changes_course(new_folder, capsys):
    step, _, _, env = new_folder
    step(("1234", ""))
    assert step(("12345", "")) is True
    (env.parent / ".canvas").mkdir()
    (env.parent / ".canvas" / "index.json").write_text("{}")   # the course is here now
    assert step(("999", "")) is False
    assert "already for course 12345" in capsys.readouterr().out
    assert cb_init.read_env_file(env)["CANVAS_COURSE_ID"] == "12345"


@pytest.mark.parametrize("link, ok", [("https://a.edu", True), ("https://b.edu", False)])
def test_a_link_to_another_canvas_than_the_saved_token_stops(new_folder, monkeypatch, capsys, link, ok):
    step, _, _, env = new_folder
    monkeypatch.setattr(cb_init, "credentials_already_resolve", lambda root: (True, "the token file"))
    monkeypatch.setattr(cb_init, "_resolved_credentials", lambda root: {"CANVAS_BASE_URL": "https://A.edu/"})
    assert step(("5", link)) is ok
    assert env.exists() is ok and ("which Canvas" in capsys.readouterr().out) is not ok


def test_a_token_canvas_refuses_opens_the_window_again(monkeypatch, tmp_path):
    monkeypatch.setattr(cb_init, "_resolved_credentials", lambda r: {"CANVAS_API_TOKEN": "t", "CANVAS_BASE_URL": "https://x.y"})
    monkeypatch.setattr(cb_init, "smoke_test_canvas", lambda t, b: (False, "HTTP 401"))
    opened = []
    monkeypatch.setattr(cb_init, "get_credentials", lambda *a: opened.append(a) or True)
    assert cb_init.step_8_canvas_smoke(cwd=tmp_path, check_only=False, popup=True) is True and opened
    assert cb_init.step_8_canvas_smoke(cwd=tmp_path, check_only=False) is False and len(opened) == 1


@pytest.mark.parametrize("typed, address", [
    ("https://school.instructure.com/courses/5?x=1", "https://school.instructure.com"), ("school.instructure.com", "https://school.instructure.com"),
    ("https://", ""), ("", ""), ("my school", ""), ("http://a.edu", "https://a.edu"), ("https://me@evil.example", "https://evil.example")])
def test_the_canvas_address_is_read_from_what_they_paste(typed, address):
    from cb_enter_token import canvas_address
    assert canvas_address(typed) == address


def test_only_the_token_window_hides_what_is_typed():
    import cb_enter_token as cet
    assert "hidden answer" in cet._MAC and "hidden answer" not in cet._MAC_ADDRESS
    assert "UseSystemPasswordChar" in cet._WINDOWS and "UseSystemPasswordChar" not in cet._WINDOWS_ADDRESS
    assert "Canvas address" in cet._WINDOWS_ADDRESS and "you''ll" in cet._WINDOWS_ADDRESS


def test_the_repo_copied_into_the_course_folder_is_noticed(tmp_path):
    def folder(name, *made):
        root = tmp_path / name
        for m in made:
            (root / m).mkdir(parents=True)
        return root
    assert cb_init.copied_into_course_folder(folder("bio-101", "starter", ".git"))
    assert cb_init.copied_into_course_folder(folder("bio-102", "starter"))
    assert not cb_init.copied_into_course_folder(folder("canvas-toolbox", "starter", ".git"))
    assert not cb_init.copied_into_course_folder(folder("flat-course", "lib"))
    worktree = folder("ctb-x", "starter")
    (worktree / ".git").write_text("gitdir: x")
    assert not cb_init.copied_into_course_folder(worktree)


def test_a_course_folders_copy_leaves_out_the_note_about_the_repo(tmp_path):
    cam.ensure_nested_agents_md(tmp_path, ROOT, "9.9.9", apply=True)
    assert "this repo's address" in (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    assert "this repo's address" not in (tmp_path / "AGENTS.md").read_text(encoding="utf-8")


@pytest.fixture
def copied(tmp_path, toolkit):
    """What an AI tool often does first: the whole repo cloned into the instructor's folder."""
    kit = tmp_path / "kit"
    for name in ("starter/my-canvas-course/AGENTS.md", "lib/tools/cb_init.py", "AGENTS.md", ".agents/skills/a.md"):
        (kit / name).parent.mkdir(parents=True, exist_ok=True)
        (kit / name).write_text("toolkit")
    for args in (["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "y"]):
        subprocess.run(["git", "-C", str(kit), *args], check=True)
    course = tmp_path / "course"
    subprocess.run(["git", "clone", "-q", str(kit), str(course)], check=True)
    return course


def test_a_copy_in_the_folder_moves_one_level_down(tmp_path, toolkit, copied):
    (copied / "my notes.txt").write_text("mine")
    code, out = _install(tmp_path, "5", **toolkit)
    assert code == 0 and "--course 5 in course" in out
    assert (copied / "canvas-toolbox" / ".git").is_dir() and not (copied / ".git").exists()
    assert sorted(p.name for p in copied.iterdir()) == ["AGENTS.md", "canvas-toolbox", "my notes.txt"]
    left = subprocess.run(["git", "status", "--porcelain"], cwd=copied / "canvas-toolbox", capture_output=True, text=True)
    assert left.stdout == ""


@pytest.mark.parametrize("theirs", ["AGENTS.md", "lib/mine.txt"])
def test_a_copy_mixed_with_other_work_is_left_alone(tmp_path, toolkit, copied, theirs):
    (copied / theirs).write_text("mine")
    code, out = _install(tmp_path, **toolkit)
    assert code == 1 and "nothing was changed" in out
    assert (copied / theirs).read_text() == "mine" and (copied / ".git").is_dir()
    assert not (copied / "canvas-toolbox").exists()


def test_many_files_of_other_work_still_count_as_mixed(tmp_path, toolkit, copied):
    for n in range(1500):
        (copied / "lib" / f"a-rather-long-file-name-to-fill-a-pipe-{n:05d}.txt").touch()
    assert _install(tmp_path, **toolkit)[0] == 1 and not (copied / "canvas-toolbox").exists()


def test_a_move_that_fails_partway_is_put_back(tmp_path, toolkit, copied):
    _program(tmp_path / "bin", "mv", '[ "$1" != lib ] || exit 1; exec /bin/mv "$@"')
    before = sorted(p.name for p in copied.iterdir())
    code, out = _install(tmp_path, **toolkit)
    assert code == 1 and "outside the sandbox" in out
    assert sorted(p.name for p in copied.iterdir()) == before and (copied / ".agents/skills/a.md").exists()


def test_a_copy_git_cant_read_is_left_alone(tmp_path, toolkit, copied):
    (copied / ".git" / "HEAD").unlink()
    code, out = _install(tmp_path, **toolkit)
    assert code == 1 and "nothing was changed" in out and (copied / "lib").is_dir()


def test_it_doesnt_set_up_the_starter_folder_inside_a_copy(tmp_path, toolkit, copied):
    done = subprocess.run(["/bin/bash", str(INSTALL)], cwd=copied / "starter" / "my-canvas-course", capture_output=True, text=True,
                          env={"PATH": f"{tmp_path / 'bin'}:/usr/bin:/bin", "HOME": str(tmp_path), **toolkit})
    assert done.returncode == 1 and "folder they opened" in done.stderr


def test_codex_not_letting_the_skills_folder_move_doesnt_stop_it(tmp_path, toolkit, copied):
    _program(tmp_path / "bin", "mv", '[ "$1" != .agents ] || exit 1; exec /bin/mv "$@"')
    _program(tmp_path / "bin", "rmdir", 'exit 1')
    assert _install(tmp_path, **toolkit)[0] == 0
    assert (copied / "canvas-toolbox" / ".agents" / "skills" / "a.md").exists()
    assert not list((copied / ".agents").iterdir())

"""#858 (part 1): a toolkit update says which of the course folder's own packages are
older than the toolkit's, and on a yes brings just those up to the toolkit's versions."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import _course_packages as cp  # noqa: E402


def _pkg(name, version, source='{ registry = "https://pypi.org/simple" }', extra=""):
    return (f'[[package]]\nname = "{name}"\nversion = "{version}"\nsource = {source}\n'
            f'{extra}\n')


HEAD = 'version = 1\nrequires-python = ">=3.11"\n\n'


def _lock(d: Path, *pkgs: str) -> Path:
    d.mkdir(parents=True, exist_ok=True)
    (d / "uv.lock").write_text(HEAD + "\n".join(pkgs), encoding="utf-8")
    return d


def _folder(tmp_path, course_pkgs, toolkit_pkgs):
    course = _lock(tmp_path / "course", *course_pkgs)
    (course / "pyproject.toml").write_text('[project]\nname = "course"\n', encoding="utf-8")
    toolkit = _lock(course / "canvas-toolbox", *toolkit_pkgs)
    return course, toolkit


def test_lists_only_shared_packages_where_the_course_is_older(tmp_path):
    course, toolkit = _folder(
        tmp_path,
        [_pkg("pillow", "12.3.0"), _pkg("certifi", "2026.7.22"), _pkg("requests", "2.33.0"),
         _pkg("pandas", "2.0.0"), _pkg("course-thing", "0.1.0", '{ virtual = "." }')],
        [_pkg("pillow", "12.4.0"), _pkg("certifi", "2026.11.1"), _pkg("requests", "2.33.0"),
         _pkg("course-thing", "9.0.0")])
    assert cp.older(course, toolkit) == [
        ("certifi", "2026.7.22", "2026.11.1"), ("pillow", "12.3.0", "12.4.0")]


def test_course_newer_or_equal_is_not_listed(tmp_path):
    course, toolkit = _folder(tmp_path, [_pkg("pillow", "12.5"), _pkg("lxml", "6.0")],
                              [_pkg("pillow", "12.4.0"), _pkg("lxml", "6.0.0")])
    assert cp.older(course, toolkit) == []


def test_numbers_compare_as_numbers_not_text(tmp_path):
    course, toolkit = _folder(tmp_path, [_pkg("soupsieve", "2.9.2")],
                              [_pkg("soupsieve", "2.10")])
    assert cp.older(course, toolkit) == [("soupsieve", "2.9.2", "2.10")]


def test_names_are_compared_normalized(tmp_path):
    course, toolkit = _folder(tmp_path, [_pkg("Typing_Extensions", "4.0.0")],
                              [_pkg("typing-extensions", "4.15.0")])
    assert cp.older(course, toolkit) == [("typing-extensions", "4.0.0", "4.15.0")]


def test_local_projects_are_left_out(tmp_path):
    course, toolkit = _folder(
        tmp_path, [_pkg("canvas-toolbox", "2.0.0", '{ editable = "canvas-toolbox" }')],
        [_pkg("canvas-toolbox", "2.41.6", '{ virtual = "." }')])
    assert cp.older(course, toolkit) == []


def test_a_sub_table_does_not_lend_its_fields(tmp_path):
    extra = '\n[package.metadata]\nrequires-dist = [{ name = "x", version = "99" }]\n'
    course, toolkit = _folder(tmp_path, [_pkg("pillow", "12.3.0", extra=extra)],
                              [_pkg("pillow", "12.4.0")])
    assert cp.older(course, toolkit) == [("pillow", "12.3.0", "12.4.0")]


def test_two_versions_of_one_package_compare_the_newest(tmp_path):
    course, toolkit = _folder(tmp_path, [_pkg("numpy", "1.26.0"), _pkg("numpy", "2.3.0")],
                              [_pkg("numpy", "2.3.0")])
    assert cp.older(course, toolkit) == []


def test_no_own_lock_means_nothing_to_say(tmp_path):
    course = tmp_path / "course"
    toolkit = _lock(course / "canvas-toolbox", _pkg("pillow", "12.4.0"))
    assert not cp.own_lock(course, toolkit)
    assert cp.older(course, toolkit) == []


def test_the_toolkits_own_lock_is_not_its_own(tmp_path):
    toolkit = _lock(tmp_path / "tk", _pkg("pillow", "12.4.0"))
    assert not cp.own_lock(toolkit, toolkit)


def test_unreadable_lock_compares_as_nothing(tmp_path):
    course, toolkit = _folder(tmp_path, [], [_pkg("pillow", "12.4.0")])
    (course / "uv.lock").write_bytes(b"\xff\xfe\x00garbage")
    assert cp.older(course, toolkit) == []


def test_describe_and_preview(tmp_path):
    course, toolkit = _folder(tmp_path, [_pkg("pillow", "12.3.0")], [_pkg("pillow", "12.4.0")])
    rows = cp.older(course, toolkit)
    assert cp.describe(rows) == ("the course folder's Python packages: 1 older than "
                                 "the toolkit's: pillow 12.3.0 (toolkit has 12.4.0)")
    assert cp.describe([]).endswith("none older than the toolkit's")
    many = [(f"p{i}", "1.0", "2.0") for i in range(8)]
    assert cp.describe(many).endswith("p5 1.0 (toolkit has 2.0), and 2 more")
    assert cp.catch_up(course, toolkit, apply=False) == (
        "the course folder's Python packages: would try to bring pillow up to the "
        "toolkit's versions")
    assert (course / "uv.lock").read_text().count('"12.3.0"') == 1  # untouched


def test_catch_up_runs_uv_lock_for_just_the_older_packages(tmp_path, monkeypatch):
    course, toolkit = _folder(tmp_path, [_pkg("pillow", "12.3.0"), _pkg("certifi", "2026.1.1")],
                              [_pkg("pillow", "12.4.0"), _pkg("certifi", "2026.11.1")])
    calls = []

    def fake_run(cmd, cwd, **kw):
        calls.append((cmd, cwd))
        # uv moves pillow forward; the course's own pin keeps certifi where it is.
        _lock(course, _pkg("pillow", "12.4.0"), _pkg("certifi", "2026.1.1"))
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(cp.shutil, "which", lambda name: "/fake/uv")
    monkeypatch.setattr(cp.subprocess, "run", fake_run)
    line = cp.catch_up(course, toolkit, apply=True)
    assert calls == [(["/fake/uv", "lock", "--upgrade-package", "certifi",
                       "--upgrade-package", "pillow"], course)]
    assert line == ("the course folder's Python packages: brought pillow up to the "
                    "toolkit's versions; certifi couldn't be moved forward (something in "
                    "the course folder's own settings keeps them where they are)")


def test_catch_up_says_so_when_uv_fails_or_is_missing(tmp_path, monkeypatch):
    course, toolkit = _folder(tmp_path, [_pkg("pillow", "12.3.0")], [_pkg("pillow", "12.4.0")])
    monkeypatch.setattr(cp.shutil, "which", lambda name: None)
    assert "uv command wasn't found" in cp.catch_up(course, toolkit, apply=True)
    monkeypatch.setattr(cp.shutil, "which", lambda name: "/fake/uv")
    leaky = "error: Distribution not found at: file:///Users/zzfakelogin/x\n"
    monkeypatch.setattr(cp.subprocess, "run", lambda cmd, cwd, **kw:
                        subprocess.CompletedProcess(cmd, 1, "", leaky))
    line = cp.catch_up(course, toolkit, apply=True)
    assert "zzfakelogin" not in line and "file://" not in line
    assert line.endswith("not brought up to date: uv couldn't work out new versions "
                         "for the course folder (its own settings may need a look)")


def test_the_toolkits_real_lock_parses(tmp_path):
    root = Path(__file__).resolve().parents[2]
    found = cp.lock_versions(root / "uv.lock")
    assert "requests" in found and "canvas-toolbox" not in found


TOOLS = Path(__file__).resolve().parents[1] / "tools"


def test_both_updates_report_and_catch_up_only_with_the_flag():
    for tool in ("cb_update.py", "cb_flatten.py"):
        src = (TOOLS / tool).read_text(encoding="utf-8")
        assert '"--catch-up-packages"' in src, tool
        assert "_course_packages.own_lock(" in src, tool
        assert "elif args.catch_up_packages:" in src, tool
        assert "print(_course_packages.ASK" in src, tool
    # A flat folder's update is handed to cb_flatten with the instructor's yes.
    assert 'argv.append("--catch-up-packages")' in (TOOLS / "cb_update.py").read_text()


def test_the_helper_needs_only_the_standard_library():
    import ast
    tree = ast.parse((TOOLS / "_course_packages.py").read_text(encoding="utf-8"))
    mods = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import)
            for a in n.names}
    mods |= {n.module.split(".")[0] for n in ast.walk(tree)
             if isinstance(n, ast.ImportFrom) and n.module}
    assert mods <= set(sys.stdlib_module_names) | {"__future__"}, mods


def test_a_lone_lock_without_its_own_project_is_not_checked(tmp_path):
    # uv lock there would look upward and change the parent's project.
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "parent"\n')
    course = _lock(tmp_path / "course", _pkg("pillow", "12.3.0"))
    toolkit = _lock(course / "canvas-toolbox", _pkg("pillow", "12.4.0"))
    assert not cp.own_lock(course, toolkit)
    assert cp.older(course, toolkit) == []


def test_epochs_and_toolkit_pre_releases_are_not_compared(tmp_path):
    course, toolkit = _folder(
        tmp_path, [_pkg("a", "0.9"), _pkg("b", "2.0"), _pkg("c", "1.0"), _pkg("d", "1.0")],
        [_pkg("a", "1.0rc1"), _pkg("b", "1!1.0"), _pkg("c", "1.0.post1"), _pkg("d", "1.1+cpu")])
    assert cp.older(course, toolkit) == [("d", "1.0", "1.1+cpu")]


def test_the_ask_says_to_apply():
    assert "--catch-up-packages --apply" in cp.ASK

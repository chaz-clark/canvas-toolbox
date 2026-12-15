"""#696: a unit test runs without the real Canvas credentials in its environment.

conftest used to call load_env() at import, which wrote the token from
~/.canvas/config into os.environ for every test and every child process. These
checks never print a value: each assert compares key NAMES computed beforehand,
because pytest's failure message would otherwise show os.environ or the parsed
token file.
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import _env_loader

_TOOLS = str(Path(_env_loader.__file__).resolve().parent)


def test_no_canvas_credentials_in_a_unit_tests_environment():
    present = [k for k in ("CANVAS_API_TOKEN", "CANVAS_BASE_URL") if k in os.environ]
    assert present == []


def test_child_processes_inherit_no_token():
    out = subprocess.run(
        [sys.executable, "-c",
         "import os; print('CANVAS_API_TOKEN' in os.environ, 'CANVAS_BASE_URL' in os.environ)"],
        capture_output=True, text=True, check=True)
    assert out.stdout.split() == ["False", "False"]


def test_load_env_in_a_unit_test_cannot_read_the_real_token_file():
    assert _env_loader.GLOBAL_CONFIG != Path.home() / ".canvas" / "config"
    assert not _env_loader.GLOBAL_CONFIG.exists()
    allowed, rejected = _env_loader._global_values()
    names = sorted(allowed) + sorted(rejected)
    assert names == []


def test_a_child_process_cannot_read_the_token_file(tmp_path):
    """#723: the setup's repointing of GLOBAL_CONFIG is in this process only; a tool
    a test starts imports _env_loader afresh. Here the child's home holds a token
    file with a fake token: with the switch inherited, load_env() loads nothing."""
    home = tmp_path / "home"
    (home / ".canvas").mkdir(parents=True)
    (home / ".canvas" / "config").write_text(
        "CANVAS_API_TOKEN=fake-not-a-token\nCANVAS_BASE_URL=https://example.invalid\n")
    tools = tmp_path / "tools"            # a copy, so no .env above it is found
    tools.mkdir()
    shutil.copy(Path(_env_loader.__file__), tools / "_env_loader.py")
    shutil.copy(Path(_env_loader.__file__).with_name("_everyone_card.py"),
                tools / "_everyone_card.py")    # _env_loader installs it (#894)
    work = tmp_path / "work"
    work.mkdir()
    out = subprocess.run(
        [sys.executable, "-c",
         f"import os, sys; sys.path.insert(0, {str(tools)!r}); import _env_loader; "
         "_env_loader.load_env(); "
         "print('CANVAS_API_TOKEN' in os.environ, _env_loader.GLOBAL_CONFIG.exists())"],
        cwd=work, capture_output=True, text=True, check=True,
        env={**os.environ, "HOME": str(home), "USERPROFILE": str(home)})
    assert out.stdout.split() == ["False", "False"]


def test_with_the_switch_the_token_file_cannot_be_created():
    """#723: with the switch, the token file's folder can't be created, so a child
    run of a tool that writes the token file (the update moving a token, the
    token-entry tool saving one) can't write it anywhere."""
    out = subprocess.run(
        [sys.executable, "-c",
         f"import sys; sys.path.insert(0, {str(_TOOLS)!r}); import _env_loader as e\n"
         "try:\n    e.GLOBAL_CONFIG.parent.mkdir(parents=True, exist_ok=True)\n"
         "    print('created')\nexcept OSError:\n    print('refused')"],
        capture_output=True, text=True, check=True,
        env={**os.environ, _env_loader.TOKEN_FILE_OFF: "1"})
    assert out.stdout.strip() == "refused"

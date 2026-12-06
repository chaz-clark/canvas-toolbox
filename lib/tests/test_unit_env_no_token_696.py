"""#696: a unit test runs without the real Canvas credentials in its environment.

conftest used to call load_env() at import, which wrote the token from
~/.canvas/config into os.environ for every test and every child process. These
checks never print a value: each assert compares key NAMES computed beforehand,
because pytest's failure message would otherwise show os.environ or the parsed
token file.
"""
import os
import subprocess
import sys

import _env_loader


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
    from pathlib import Path
    assert _env_loader.GLOBAL_CONFIG != Path.home() / ".canvas" / "config"
    assert not _env_loader.GLOBAL_CONFIG.exists()
    allowed, rejected = _env_loader._global_values()
    names = sorted(allowed) + sorted(rejected)
    assert names == []

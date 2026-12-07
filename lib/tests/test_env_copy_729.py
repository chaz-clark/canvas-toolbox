"""#729: grade_guardian's .env check refuses copying, moving, linking or archiving a
.env, not only showing it: a copy under another name is a file the hook doesn't
know. Making a .env (`cp .env.example .env`) is a write to it, and stays allowed."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

from grade_guardian import evaluate  # noqa: E402


def denied(cmd: str) -> bool:
    return evaluate("Bash", {"command": cmd}) is not None


@pytest.mark.parametrize("cmd", [
    "cp .env o.txt",
    "cp course-folder/.env /tmp/o.txt",
    "mv .env old.env",
    "ln -s .env x",
    "rsync .env backup-host:",
    "Copy-Item .env o.txt",
    "copy .env o.txt",
    "tar czf b.tgz .env",
    "zip o.zip course-folder/.env",
    "python3 -c \"import shutil; shutil.copy('.env', 'o.txt')\"",
])
def test_copying_moving_linking_or_archiving_a_env_is_refused(cmd):
    assert denied(cmd)


@pytest.mark.parametrize("cmd", [
    "cp .env.example .env",
    "cp scaffold/.env.example course-folder/.env",
    "ls -la .env",
    "wc -l .env",
    "stat .env",
    "grep -o '^[A-Z_]*=' .env",
    "cat .env.example",
    "cp .envrc /tmp/x",
    "uv run python lib/tools/cb_secure_token.py",
])
def test_making_a_env_and_the_sanctioned_checks_stay_allowed(cmd):
    assert not denied(cmd)

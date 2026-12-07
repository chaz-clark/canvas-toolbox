"""#738: the safety hook follows a .env named through a variable, and only the
part of a command that runs a toolkit script is exempt, everywhere in the hook."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

from grade_guardian import evaluate  # noqa: E402


def denied(cmd: str) -> bool:
    return evaluate("Bash", {"command": cmd}) is not None


@pytest.mark.parametrize("cmd", [
    "f=.env; cp $f /tmp/o",
    "export F=course-folder/.env && cp \"$F\" /tmp/o",
    "f=.env; cat ${f}",
    "python3 -c \"p='.env'; import shutil; shutil.copy(p, 'o')\"",
    "python3 -c \"from pathlib import Path; Path('x').symlink_to('.env')\"",
    "python3 -c \"from pathlib import Path; p = '.env'; Path(p).rename('o')\"",
    # a later toolkit run no longer exempts the parts before it
    "cat .env; uv run python ./lib/tools/cb_update.py",
    "cat grading/x/.keymap.json; uv run python ./lib/tools/cb_update.py",
    "cat grading/.deid_master.csv && uv run python lib/tools/grader_fetch.py --help",
])
def test_these_are_refused(cmd):
    assert denied(cmd)


@pytest.mark.parametrize("cmd", [
    "f=.env.example; cp $f .env",
    "python3 -c \"p='.env.example'; import shutil; shutil.copy(p, '.env')\"",
    "uv run python ./lib/tools/cb_update.py",
    "uv run python lib/tools/grader_reidentify.py --keymap grading/x/.keymap.json | tail -5",
    "uv run --project canvas-toolbox python canvas-toolbox/lib/tools/grader_fetch.py --assignment-id 7",
    "wc -l grading/.deid_master.csv && uv run python lib/tools/grader_fetch.py --help",
])
def test_these_stay_allowed(cmd):
    assert not denied(cmd)

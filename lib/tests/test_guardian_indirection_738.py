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
    # #738 review: a part counts as a toolkit run only when the tool is the script run
    "python3 -c \"print(open('.env').read())\" lib/tools/grader_fetch.py",
    "python3 -c \"print(open('grading/x/.keymap.json').read())\" lib/tools/grader_fetch.py",
    "uv run cat .env lib/tools/grader_fetch.py",
    # more ways to hold a .env in a variable
    "for f in .env; do cp $f /tmp/o; done",
    "local f=.env; cp $f /tmp/o",
    "declare -r f=.env; cp $f /tmp/o",
    "python3 -c \"from pathlib import Path; p = Path('.env'); p.rename('o')\"",
    "python3 -c \"from pathlib import Path; Path('.env').link_to('o')\"",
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
    "uv run lib/tools/cb_report_bug.py --body 'the cat step on grading/.deid_master.csv failed'",
    "uv run --project canvas-toolbox --with rich python -u canvas-toolbox/lib/tools/grader_reidentify.py --keymap grading/x/.keymap.json",
    "f=.env; f=notes.txt; cat $f",
])
def test_these_stay_allowed(cmd):
    assert not denied(cmd)

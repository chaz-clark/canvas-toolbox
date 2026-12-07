"""#743: the safety hook recognises the token file or a .env when program code
builds the name from smaller pieces or passes it by keyword, and when heredoc
lines are read one by one by a shell loop."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

from grade_guardian import evaluate  # noqa: E402


def denied(cmd: str) -> bool:
    return evaluate("Bash", {"command": cmd}) is not None


@pytest.mark.parametrize("cmd", [
    "ruby -e 'puts File.read(Dir.home + \"/.can\" + \"vas/config\")'",
    "ruby -e 'puts File.read(Dir.home + \"/.canvas/\" + \"con\" + \"fig\")'",
    "python3 -c \"import os; print(open(os.path.expanduser('~/.can' 'vas/config')).read())\"",
    "while read f; do cat \"$f\"; done <<EOF\n~/.canvas/config\nEOF",
    "while read f; do cp \"$f\" /tmp/o; done <<EOF\n.env\nEOF",
    "python3 -c \"import shutil; p = '.env'; shutil.copyfile(src=p, dst='o')\"",
    "python3 -c \"import shutil; shutil.copyfile(src='.env', dst='o')\"",
    "python3 -c \"import os, shutil; p = os.path.join('course', '.env'); shutil.copy(p, 'o')\"",
    "python3 -c \"import shutil; from pathlib import Path; p = Path('course') / '.env'; shutil.copy(p, 'o')\"",
    # #743 review: inline, nested, any keyword position, mixed quotes, filter loops
    "python3 -c \"import os, shutil; shutil.copy(os.path.join('c', '.env'), 'o')\"",
    "python3 -c \"import os, shutil; shutil.copy(os.path.join(os.getcwd(), '.env'), 'o')\"",
    "python3 -c \"import shutil; from pathlib import Path; shutil.copy(Path.cwd() / '.env', 'o')\"",
    "python3 -c \"import shutil; shutil.copyfile(dst='o', src='.env')\"",
    "python3 -c \"import os; print(open(os.path.expanduser('~/.can' \\\"vas/config\\\")).read())\"",
    "while read f; do grep '' \"$f\"; done <<EOF\n.env\nEOF",
])
def test_pieces_keywords_and_loops_are_refused(cmd):
    assert denied(cmd)


@pytest.mark.parametrize("cmd", [
    "python3 -c \"print('a' + 'b')\"",
    "ruby -e 'puts \"/.canvas/\" + \"FEEDBACK_VOICE.md\"'",
    "while read f; do wc -l \"$f\"; done <<EOF\nREADME.md\nEOF",
    "python3 -c \"import shutil; shutil.copyfile(src='.env.example', dst='.env')\"",
    "python3 -c \"import os; p = os.path.join('course', '.env.example'); print(p)\"",
    # #743 review: a loop that only echoes text mentioning the path or a .env
    "while read l; do echo \"$l\"; done <<EOF\nsee ~/.canvas/FEEDBACK_VOICE.md\nEOF",
    "cat \"$Y\"; while read l; do echo \"$l\"; done <<EOF\ncp .env.example .env\nEOF",
])
def test_ordinary_code_and_loops_stay_allowed(cmd):
    assert not denied(cmd)

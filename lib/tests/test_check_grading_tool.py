"""scripts/check_grading_tool.py names each place a new grading tool isn't listed yet."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import check_grading_tool as c  # noqa: E402


@pytest.mark.parametrize("name", ["grader_correct.py", "grader_completion.py", "grader_quiz_scores.py"])
def test_a_listed_tool_has_nothing_missing(name):
    assert c.missing(name) == []


def test_a_new_tool_is_told_every_place_at_once(tmp_path):
    for file in [p[0] for p in c.PLACES] + [c.FLAGS]:
        copy = tmp_path / file
        copy.parent.mkdir(parents=True, exist_ok=True)
        copy.write_text((c.ROOT / file).read_text(encoding="utf-8"), encoding="utf-8")
    (tmp_path / "lib/tools/grader_fake.py").write_text('ap.add_argument("--csv")\nguard(grading=True)\n')
    found = c.missing("grader_fake.py", tmp_path)
    assert len(found) == len(c.PLACES) + 1 and "--csv" in found[-1]

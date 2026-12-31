"""Tests: an option with a quote or a backslash inside it is still that option to the shell,
so a change written that way asks like any other."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import grade_guardian as gg  # noqa: E402

RUN = "uv run python lib/tools/canvas_sync.py "


@pytest.mark.parametrize("flag", ['--u"pdate"', "--up'date'", '"--up"date', '-"-update"', "--up\\date", '--""update'])
def test_it_asks(flag):
    plain = gg.ask_reason("Bash", {"command": RUN + "--update"})
    assert plain and gg.ask_reason("Bash", {"command": RUN + flag}) == plain
    assert gg._canvas_changes(RUN + flag) == 1


@pytest.mark.parametrize("rest", ["--status", '--stat"us"', "--status --json"])
def test_a_preview_still_changes_nothing(rest):
    assert gg._canvas_changes(RUN + rest) == 0


def test_only_the_option_is_read_that_way():
    """Words in a value stay a value."""
    cmd = RUN + '--stat"us" && echo "all done"'
    assert gg._canvas_changes(cmd) == 0

"""An update points out stale lines in the course's own section of AGENTS.md (#879)."""
import sys
from pathlib import Path

import pytest
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import _own_rules_check as orc  # noqa: E402
import course_agents_md as cam  # noqa: E402

RULE = ("Every change to Canvas needs the instructor's yes. Say in plain words what will change, "
        "and in which course, before you run it.")


def _stale(own, closed=lambda n: False):
    return orc.stale(own, "# Rules\n\n" + RULE, closed)


@pytest.mark.parametrize("own, says", [
    (RULE, "Repeats a rule"),
    ("- " + RULE.replace("Say in plain words", "Always tell them"), "Repeats a rule"),
    ("Never read Zone 2 files.", "local only"),
    ("Push the page to Canvas on Fridays.", "update Canvas"),
    ("After an update run it with --approve.", "--approve")])
def test_each_kind_of_stale_line_is_said_once(own, says):
    found = _stale(f"## My course\n\n{own}\n\nLabs are due on Fridays at noon in this course (fake).")
    assert len(found) == 1 and says in found[0]


def test_the_courses_own_notes_print_nothing(tmp_path):
    own = ("## My course (fake)\n\nPush back on late work. Use git push for the notes. Issue #12 on my own list "
           "is open.\n\nLabs are due on Fridays, and the instructor reads every reflection before class.")
    assert _stale(own, closed=lambda n: True) == []
    (tmp_path / "AGENTS.md").write_text(cam._join("# Rules\n\n" + RULE, own), encoding="utf-8")
    assert orc.note(tmp_path) == "" == orc.note(tmp_path / "nowhere")


def test_a_closed_toolkit_issue_is_named_and_one_it_cant_look_up_isnt():
    own = "Waiting on canvas-toolbox#12 and toolkit issue #13."
    assert _stale(own, closed=lambda n: n == "12") == ["Names toolkit issue #12, which is closed"]

    class Offline:
        @staticmethod
        def get(url, timeout):
            raise requests.ConnectionError
    assert orc._closed("12", Offline) is False


def test_the_file_is_only_read(tmp_path):
    f = tmp_path / "AGENTS.md"
    f.write_text(cam._join("# Rules\n\n" + RULE, "Never read Zone 2 files."), encoding="utf-8")
    before = f.read_bytes()
    assert "ask whether to tidy" in orc.note(tmp_path) and f.read_bytes() == before

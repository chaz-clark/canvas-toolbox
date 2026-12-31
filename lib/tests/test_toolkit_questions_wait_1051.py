"""#1051: questions about the toolkit wait until the instructor's work is done.

In a real Codex run, "an update is available, ask whether to update now" came in the
middle of a request, and the instructor's next "yes" went to the update. Fake data only.
"""
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "lib" / "tools"))
import _course_packages  # noqa: E402
import _env_loader as e  # noqa: E402
import _grading_area  # noqa: E402
import _update_ping  # noqa: E402
import deid_recheck  # noqa: E402

UPDATE, RULES = "update is available", "come from v0.0.1"


@pytest.fixture
def behind(tmp_path, monkeypatch):
    """A nested course folder whose toolkit is known to be behind, with older rules."""
    import subprocess
    for name in ("CODEX_THREAD_ID", "CLAUDE_CODE_SESSION_ID"):
        monkeypatch.delenv(name, raising=False)
    course, kit = tmp_path / "course", tmp_path / "course" / "canvas-toolbox"
    (course / ".git").mkdir(parents=True)
    kit.mkdir()
    def git(*a):
        subprocess.run(["git", "-C", str(kit), "-c", "user.email=t@t", "-c", "user.name=t", *a],
                       check=True, capture_output=True)
    git("init", "-q"); git("commit", "-q", "--allow-empty", "-m", "x")
    (course / "AGENTS.md").write_text("<!-- canvas-toolbox:copy v0.0.1 (x) -->\n")
    (course / ".git" / e._STALENESS_MARKER).write_text("0" * 40)
    return course, kit


def _hear(course, kit, capsys):
    e._check_toolkit_staleness(course, kit)
    return capsys.readouterr().err


def test_an_update_and_older_rules_are_one_question_not_two(behind, capsys):
    err = _hear(*behind, capsys)
    assert UPDATE in err and RULES not in err


@pytest.mark.parametrize("name", ["CODEX_THREAD_ID", "CLAUDE_CODE_SESSION_ID"])
def test_one_session_hears_it_once_and_the_next_hears_it_again(behind, capsys, monkeypatch, name):
    monkeypatch.setenv(name, "s1")
    assert UPDATE in _hear(*behind, capsys)
    assert _hear(*behind, capsys) == ""        # nor the rules' question in its place
    monkeypatch.setenv(name, "s2")
    assert UPDATE in _hear(*behind, capsys)


def test_older_rules_alone_are_said_once_a_session(behind, capsys, monkeypatch):
    course, kit = behind
    (course / ".git" / e._STALENESS_MARKER).write_text("")
    monkeypatch.setenv("CODEX_THREAD_ID", "s1")
    assert RULES in _hear(course, kit, capsys)
    assert _hear(course, kit, capsys) == ""


def test_without_a_session_id_it_is_still_said(behind, capsys):
    assert UPDATE in _hear(*behind, capsys) and UPDATE in _hear(*behind, capsys)


@pytest.mark.parametrize("text", [
    e._UPDATE_NOTICE, e._UPDATE_NOTICE_NESTED, e._RULES_NOTICE, _course_packages.ASK,
    _grading_area.SELECTIVE_ASK, deid_recheck.ASK,
    "\n".join(_update_ping.status_lines("unasked", "lib/tools/")),
])
def test_every_toolkit_question_waits_for_the_work_and_stands_alone(text):
    low = re.sub(r"\s+", " ", text.lower())
    assert "this can wait" in low or "not now" in low
    assert "asked for" in low
    assert "of its own" in low or "never together with another question" in low
    assert "update now" not in low and "to date now" not in low


def test_the_rule_reaches_course_folders():
    import merge_cleanup as m
    copy = m.course_constitution((ROOT / "AGENTS.md").read_text(encoding="utf-8"))
    assert "wait until the instructor's own work is done" in copy


def test_an_update_notice_says_to_offer_a_report_for_a_problem():
    """An update isn't offered as the fix unless a newer version is known to fix it."""
    for text in (e._UPDATE_NOTICE, e._UPDATE_NOTICE_NESTED, e._RULES_NOTICE):
        assert "isn't the fix" in text and "follow AGENTS.md on when to offer a report" in text
    rules = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    assert "**Offer the report, not an update.**" in rules

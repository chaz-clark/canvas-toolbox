"""The course-changes reminder asks once, in one plain sentence.

As an instructor building a run of course changes, I want the reminder to ask me once,
in one plain sentence, so that I'm not given phrases to type back or asked twice for
the same changes. (Real Codex session, 2026-12-22: the AI turned the reminder's three
answers into a menu, "Yes, update Canvas / Not yet / Stop reminding me", and the
instructor typed the first label back ten times; once the AI had already asked in its
own words and the end-of-turn hook asked again.)
"""
from __future__ import annotations

import json
import subprocess
import sys

from test_update_reminder_hook_806 import TOOLS, _add_page, _edit, _stop, course  # noqa: F401
import update_reminder as ur


def _ask(now: bool) -> str:
    q = ur.question(now=now)
    assert q
    return q


def test_the_question_says_a_plain_yes_answers_it(course):
    _edit(course)
    for now in (False, True):
        q = _ask(now)
        assert "one plain sentence" in q and "a plain yes" in q
        assert "no list of answers to choose from or type back" in q


def test_not_yet_and_stop_stay_possible_but_are_not_quoted_options(course):
    _edit(course)
    for now in (False, True):
        q = _ask(now)
        assert "--not-yet" in q and "--off" in q
        assert '"not yet"' not in q and '"stop reminding me"' not in q


def test_the_hook_says_dont_ask_twice(course):
    _edit(course)
    reason = json.loads(ur.hook(_stop(course)))["reason"]
    assert "already asked" in reason and "don't ask again" in reason


def _run(course, *args):
    return subprocess.run([sys.executable, str(TOOLS / "update_reminder.py"), *args],
                          cwd=course, capture_output=True, text=True, timeout=60)


def test_after_the_ai_asked_in_its_own_words_the_hook_stays_quiet(course):
    _edit(course)
    r = _run(course, "--asked")
    assert r.returncode == 0, r.stderr
    assert ur.hook(_stop(course)) is None


def test_asked_covers_only_the_changes_waiting_then(course):
    _edit(course)
    _run(course, "--asked")
    _add_page(course, "lab-5")  # a new change after the ask: remind about it
    assert "lab-5 (fake)" in json.loads(ur.hook(_stop(course)))["reason"]


def test_asked_with_nothing_waiting_is_harmless(course):
    r = _run(course, "--asked")
    assert r.returncode == 0 and r.stderr == ""
    _edit(course)
    assert ur.hook(_stop(course)) is not None

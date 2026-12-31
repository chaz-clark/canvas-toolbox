"""Tests: a time extension is said as minutes before and after, and more than double time
waits for the instructor's own number (#1162). In Codex, "time and a half" became 2.5 times
and reached a student after two approvals: the preview said only "+45 min"."""
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "tools")]
from test_student_quiz_time_extension_helpers import _NQ_TIMED, _run  # noqa: E402

QUIZ = [{"id": 1, "title": "Quiz (fake)", "time_limit": 30}]
ALL = ["--all-timed", "--no-force-recalc"]


@pytest.mark.parametrize("apply_", [[], ["--apply"]])
def test_the_minutes_before_and_after(monkeypatch, capsys, apply_):
    code, _sent, out, _err = _run(monkeypatch, capsys, ["--multiplier", "1.5", *ALL, *apply_],
                                  classic=QUIZ, new=[_NQ_TIMED])
    assert code == 0
    assert "30 minutes becomes 45 (+15 min)" in out and "10 minutes becomes 15 (+5 min)" in out
    assert "1.5 times the usual time (50% more)" in out


def test_an_attempt_alone_says_nothing_about_time(monkeypatch, capsys):
    import student_quiz_time_extension as sqt
    monkeypatch.setattr(sqt, "fetch_new_quiz", lambda *a, **k: _NQ_TIMED)
    code, _sent, out, _err = _run(monkeypatch, capsys, ["--new-quiz-id", "900501", "--extra-attempts", "1"])
    assert code == 0 and "+1 attempt(s)" in out
    assert "becomes" not in out and "no time change" in out


@pytest.mark.parametrize("confirm", [[], ["--confirm-multiplier", "2"], ["--confirm-multiplier", "3"]])
def test_more_than_double_is_not_sent_until_confirmed(monkeypatch, capsys, confirm):
    code, sent, _out, err = _run(monkeypatch, capsys, ["--multiplier", "2.5", *ALL, "--apply", *confirm],
                                 classic=QUIZ, new=[_NQ_TIMED])
    assert code == 2 and sent == {"classic": [], "new": []}
    assert "Nothing was sent. 2.5 times the usual time (150% more) is more than double time." in err
    assert "Time and a half is 1.5" in err and "--confirm-multiplier 2.5" in err


def test_a_confirmed_number_is_sent(monkeypatch, capsys):
    code, sent, out, _err = _run(monkeypatch, capsys, ["--multiplier", "2.5", *ALL, "--apply",
                                                       "--confirm-multiplier", "2.5"], classic=QUIZ)
    assert code == 0 and len(sent["classic"]) == 1 and "30 minutes becomes 75" in out


def test_the_preview_warns_above_double(monkeypatch, capsys):
    code, _sent, out, _err = _run(monkeypatch, capsys, ["--multiplier", "2.5", *ALL], classic=QUIZ)
    assert code == 0 and "more than double time" in out and "30 minutes becomes 75" in out


def test_double_time_needs_no_confirmation(monkeypatch, capsys):
    code, sent, out, err = _run(monkeypatch, capsys, ["--multiplier", "2.0", *ALL, "--apply"], classic=QUIZ)
    assert code == 0 and len(sent["classic"]) == 1 and "more than double" not in out + err


def test_the_result_says_it_replaced_what_they_had(monkeypatch, capsys):
    """30 extra minutes before, 15 now: "30 becomes 45" alone would read as a gain."""
    _code, _sent, out, _err = _run(monkeypatch, capsys, ["--multiplier", "1.5", *ALL, "--apply"], classic=QUIZ)
    assert "whole time on each quiz now" in out and "replaced, not added to" in out


def test_a_number_just_above_double_is_named_exactly(monkeypatch, capsys):
    code, _sent, _out, err = _run(monkeypatch, capsys, ["--multiplier", "2.0000001", *ALL, "--apply"], classic=QUIZ)
    assert code == 2 and "--confirm-multiplier 2.0000001" in err


@pytest.mark.parametrize("number", ["nan", "inf", "1"])
def test_a_number_that_cant_be_a_time_is_refused(monkeypatch, capsys, number):
    code, sent, _out, err = _run(monkeypatch, capsys, ["--multiplier", number, *ALL, "--apply"], classic=QUIZ)
    assert code == 2 and "must be > 1.0" in err and sent == {"classic": [], "new": []}


def test_ten_percent_of_thirty_minutes_is_three():
    from student_quiz_time_extension import compute_extra_minutes
    assert [compute_extra_minutes(30, m) for m in (1.1, 1.25, 1.5)] == [3, 8, 15]


@pytest.mark.parametrize("flags, says", [
    ("--multiplier 1.5", "1.5 times the usual time"), ("--multiplier=2", "2 times the usual time"),
    ("--multiplier 1.5 --multiplier 3", "a time extension"), ("--multiplier 1.5.", "a time extension"),
])
def test_the_approval_never_names_a_number_that_isnt_sent(flags, says):
    import grade_guardian as gg
    ask = gg.canvas_write_ask("uv run python lib/tools/student_quiz_time_extension.py --user-id 900001 "
                              f"{flags} --all-timed --apply")
    assert says in ask and ("times the usual" in ask) == ("times the usual" in says)


def test_the_confirmation_never_skips_the_click():
    import _preview_flags
    assert "--confirm-multiplier" not in _preview_flags.PREVIEW_FLAGS_ALLOWED["student_quiz_time_extension.py"]

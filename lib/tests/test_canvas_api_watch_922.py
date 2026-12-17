"""#922: the weekly check of Canvas's API docs. The page text ignores what changes
daily (the generation date) and the sidebar, a change gives a diff, and a page that
fails or moves is reported, never skipped."""
import importlib.util
from pathlib import Path

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "canvas_api_watch.py"
_spec = importlib.util.spec_from_file_location("canvas_api_watch", _SCRIPT)
watch = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(watch)


def _page(body: str, day: str = "Thu Dec 17 02:03:23 2026") -> str:
    return (f'<html><div id="sidebar"><a>Every page</a></div><div id="content">{body}</div>'
            f'<div id="footer">© Instructure, Inc. Generated on {day}</div></html>')


def test_the_daily_date_and_the_sidebar_are_ignored():
    a = watch.page_text(_page("<h2>Quiz Question Groups API</h2><p>pick_count</p>"))
    b = watch.page_text(_page("<h2>Quiz Question Groups API</h2><p>pick_count</p>",
                              day="Fri Dec 18 02:01:00 2026"))
    assert a == b == "Quiz Question Groups API\npick_count\n"


def test_a_change_gives_a_diff_and_no_change_gives_none():
    old = "Quiz Question Groups API\npick_count\n"
    assert watch.compare("quiz_question_groups", old, old) is None
    section = watch.compare("quiz_question_groups", old, old + "sample_num\n")
    assert "+sample_num" in section and "quiz_question_groups.html" in section
    assert "New to the watch list" in watch.compare("rubrics", None, old)


def test_every_listed_page_is_a_plain_name():
    names = watch.page_names()
    assert "quiz_question_groups" in names and "new_quiz_items" in names
    assert len(names) == len(set(names))
    assert all(n.replace("_", "").replace(".", "").isalnum() for n in names)


def test_a_run_reports_changes_and_pages_that_failed(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(watch, "page_names", lambda: ["quizzes", "rubrics", "pages"])
    prev = tmp_path / "prev"
    prev.mkdir()
    for name in ("quizzes", "rubrics", "pages"):
        (prev / f"{name}.txt").write_text("Same text\n", encoding="utf-8")
    pages = {"quizzes": ("Same text\n", ""), "rubrics": ("Same text\nA new field\n", ""),
             "pages": (None, "moved to https://developerdocs.instructure.com/x")}
    monkeypatch.setattr(watch, "fetch", lambda name: pages[name])
    report = tmp_path / "report.md"
    assert watch.main(["--out", str(tmp_path / "now"), "--previous", str(prev),
                       "--report", str(report)]) == 0
    assert "changed=true" in capsys.readouterr().out
    text = report.read_text()
    assert "## Changed (1)" in text and "+A new field" in text
    assert "## Couldn't read (1)" in text and "moved to https://developerdocs" in text
    # A page that failed keeps last week's copy, to compare next time.
    assert (tmp_path / "now" / "pages.txt").read_text() == "Same text\n"


def test_a_first_run_only_saves_copies(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(watch, "page_names", lambda: ["quizzes"])
    monkeypatch.setattr(watch, "fetch", lambda name: ("Text\n", ""))
    report = tmp_path / "report.md"
    watch.main(["--out", str(tmp_path / "now"), "--report", str(report)])
    assert "changed=false" in capsys.readouterr().out
    assert "First run" in report.read_text()
    assert (tmp_path / "now" / "quizzes.txt").is_file()

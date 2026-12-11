"""Tests — an update aimed at one page sends only that page (#816).

`canvas_sync --update <target>` matched the target as part of a path, so
`--update week-1` also sent weeks 10-14, and a path containing "syllabus" also sent
the syllabus. In automatic mode a yes for one page then sent several without a click.
Now the target names a file or a folder exactly; one that names nothing sends nothing.
"""
import json
import sys
from pathlib import Path

import pytest

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import canvas_sync as cs  # noqa: E402

PAGES = ["course/ta-resources/week-1.html", "course/ta-resources/week-10.html",
         "course/ta-resources/week-11.html", "course/week-01-intro/overview.html",
         "course/ta-resources/syllabus-notes.html"]


@pytest.mark.parametrize("target, sent", [
    ("course/ta-resources/week-1.html", ["course/ta-resources/week-1.html"]),
    ("ta-resources/week-1.html", ["course/ta-resources/week-1.html"]),
    ("week-1.html", ["course/ta-resources/week-1.html"]),
    ("week-1", ["course/ta-resources/week-1.html"]),
    ("ta-resources", [p for p in PAGES if "/ta-resources/" in p]),
    ("course/ta-resources/", [p for p in PAGES if "/ta-resources/" in p]),
    ("week-01-intro", ["course/week-01-intro/overview.html"]),
    ("course", PAGES),
    ("week-", []),
    ("resources", []),
])
def test_the_target_names_a_file_or_folder_exactly(target, sent):
    assert [p for p in PAGES if cs._names(p, target)] == sent


def test_a_windows_path_matches_too():
    assert cs._names("course\\ta-resources\\week-1.html", "ta-resources/week-1.html")


def _run(monkeypatch, tmp_path, capsys, target, syllabus_changed=True):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CANVAS_SYNC_NO_PROMPT", "test")
    monkeypatch.setattr(cs, "_UNSURE", [])
    files = {}
    for rel in PAGES:
        f = tmp_path / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("<p>new</p>", encoding="utf-8")
        files[rel] = {"type": "Page", "page_url": Path(rel).stem, "hash": "old"}
    syl = tmp_path / "course" / "syllabus.html"
    syl.write_text("<p>syllabus</p>", encoding="utf-8")
    index = {"files": files,
             "syllabus": {"filepath": "course/syllabus.html",
                          "hash": "old" if syllabus_changed else cs._file_hash(syl)}}
    sent, syllabus_puts = [], []

    class Resp:
        status_code, text = 200, "{}"

    def http(method, url, **kw):
        syllabus_puts.append(url)
        return Resp()

    monkeypatch.setattr(cs, "_http", http)
    monkeypatch.setattr(cs, "_canvas_text", lambda kind, meta: None)
    monkeypatch.setattr(cs, "_check_env", lambda: None)
    monkeypatch.setattr(cs, "_load_index", lambda: index)
    monkeypatch.setattr(cs, "_save_index", lambda i: json.dumps(i))
    monkeypatch.setattr(cs, "_log_push", lambda *a, **k: None)
    monkeypatch.setattr(cs, "_push_page", lambda path, meta: sent.append(str(path)) or True)
    cs.cmd_push(target)
    return sent, syllabus_puts, capsys.readouterr().out


def test_an_update_for_one_page_sends_only_that_page(monkeypatch, tmp_path, capsys):
    sent, syllabus, _ = _run(monkeypatch, tmp_path, capsys, "course/ta-resources/week-1.html")
    assert sent == ["course/ta-resources/week-1.html"]
    assert syllabus == []


def test_a_page_whose_name_contains_syllabus_doesnt_send_the_syllabus(monkeypatch, tmp_path,
                                                                     capsys):
    sent, syllabus, _ = _run(monkeypatch, tmp_path, capsys, "ta-resources/syllabus-notes.html")
    assert sent == ["course/ta-resources/syllabus-notes.html"]
    assert syllabus == []


def test_the_syllabus_goes_when_named(monkeypatch, tmp_path, capsys):
    sent, syllabus, _ = _run(monkeypatch, tmp_path, capsys, "syllabus")
    assert sent == [] and len(syllabus) == 1


def test_a_target_that_names_nothing_sends_nothing_and_lists_close_matches(
        monkeypatch, tmp_path, capsys):
    sent, syllabus, out = _run(monkeypatch, tmp_path, capsys, "week-1-", syllabus_changed=True)
    assert sent == [] and syllabus == []
    assert "Nothing in the course folder is named week-1-" in out
    assert "course/ta-resources/week-1.html" not in out  # "week-1-" isn't in its path
    sent, _, out = _run(monkeypatch, tmp_path, capsys, "week-")
    assert sent == []
    assert "Nothing in the course folder is named week-" in out
    assert "course/ta-resources/week-10.html" in out  # listed as a close match


def test_no_target_still_sends_everything_changed(monkeypatch, tmp_path, capsys):
    sent, syllabus, _ = _run(monkeypatch, tmp_path, capsys, None)
    assert sorted(sent) == sorted(PAGES) and len(syllabus) == 1

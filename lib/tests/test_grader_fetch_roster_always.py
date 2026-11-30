"""Tests — grading always gets the course's students, with preferred names (maintainer rule).

The known-names list (.known_names.txt) is what removes a student's name from a
submission that has no Name: line, so grader_fetch always pulls the whole class
into it, adds the name each student goes by in Canvas (their display name), and
stops when it can't. Names here are visibly fake.
"""
import sys
from pathlib import Path

import pytest
import requests

sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))
import grader_fetch as gf  # noqa: E402


class _R:
    def __init__(self, body):
        self._b, self.status_code = body, 200

    def json(self):
        return self._b

    def raise_for_status(self):
        pass


def test_the_preferred_name_is_added_with_the_full_name(monkeypatch):
    pages = [[{"id": 1, "name": "Fakey Fakerson", "short_name": "Fakes"},
              {"id": 2, "name": "Testy McTestface", "short_name": "Testy McTestface"},
              {"id": 3, "name": "Test Student", "short_name": "Test Student"},
              {"id": 4, "name": "Placeholder Person", "short_name": "Ai"}], []]
    monkeypatch.setattr(gf.requests, "get", lambda *a, **k: _R(pages.pop(0)))
    names = [r["display_name"] for r in gf.fetch_roster("https://canvas.invalid", "1", {})]
    # "Ai" is left out: on its own it would also remove every "AI" in the work.
    assert names == ["Fakey Fakerson", "Fakes", "Testy McTestface", "Placeholder Person"]


def test_a_failure_on_a_later_page_returns_nothing_partial(monkeypatch):
    pages = [[{"id": 1, "name": "Fakey Fakerson"}]]

    def get(*a, **k):
        if pages:
            return _R(pages.pop(0))
        raise requests.ConnectionError("page 2 dropped")
    monkeypatch.setattr(gf.requests, "get", get)
    with pytest.raises(requests.RequestException):
        gf.fetch_roster("https://canvas.invalid", "1", {})


def test_an_answer_that_isnt_a_list_counts_as_a_failure(monkeypatch):
    monkeypatch.setattr(gf.requests, "get", lambda *a, **k: _R({"errors": ["odd"]}))
    with pytest.raises(requests.RequestException):
        gf.fetch_roster("https://canvas.invalid", "1", {})


@pytest.fixture
def fetch(monkeypatch, tmp_path):
    cd = tmp_path / "grading" / "fake_task"
    monkeypatch.setattr(gf, "_env_canvas", lambda *a: ("fake", "1", "https://canvas.invalid"))
    monkeypatch.setattr(gf, "resolve_challenge_dir", lambda p, **k: cd)
    calls = []

    def other_canvas_call(*a, **k):
        calls.append(a)
        raise AssertionError("nothing else should be fetched")
    monkeypatch.setattr(gf.requests, "get", other_canvas_call)

    def go(*extra):
        monkeypatch.setattr(sys, "argv", ["grader_fetch.py", "--challenge-dir", str(cd),
                                          "--assignment-id", "77", *extra])
        return gf.main()
    return go, cd, calls


def test_failing_to_get_the_students_stops_the_fetch(fetch, monkeypatch, capsys):
    go, cd, calls = fetch
    def down(*a, **k):
        raise requests.ConnectionError("down")
    monkeypatch.setattr(gf, "fetch_roster", down)
    assert go() == 2
    assert calls == [] and list((cd / "submissions_raw").iterdir()) == []
    assert "Nothing was fetched" in capsys.readouterr().err


def test_no_roster_still_gets_the_students(fetch, monkeypatch, capsys):
    go, cd, _ = fetch
    pulled = []
    def pull(*a, **k):
        pulled.append(1)
        raise requests.ConnectionError("down")    # stop right after, the pull is what we check
    monkeypatch.setattr(gf, "fetch_roster", pull)
    go("--no-roster")
    assert pulled == [1] and "no longer skips" in capsys.readouterr().out

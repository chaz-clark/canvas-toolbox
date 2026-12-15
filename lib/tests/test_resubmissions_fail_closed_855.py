"""#855: the resubmission check takes the Canvas address as the other tools do, reads
every page, and a failed read never reads as "nothing to grade". Fake data only."""
import sys
from pathlib import Path

import pytest
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "lib" / "tools"))
import _canvas_retry as cr  # noqa: E402
import grader_fetch_resubmissions as gfr  # noqa: E402


class _R:
    def __init__(self, status, body, next_url=None):
        self.status_code, self._body = status, body
        self.links = {"next": {"url": next_url}} if next_url else {}
        self.headers = {}

    def json(self):
        return self._body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.exceptions.HTTPError(f"{self.status_code} (fake)")


@pytest.fixture(autouse=True)
def _no_wait(monkeypatch):
    monkeypatch.setattr(cr.time, "sleep", lambda s: None)


@pytest.mark.parametrize("given,want", [
    ("fake.instructure.com", "https://fake.instructure.com"),
    ("https://fake.instructure.com/", "https://fake.instructure.com"),
    ("http://localhost:3000", "http://localhost:3000"),
    ("", ""),
])
def test_the_address_gets_https_when_it_has_none(given, want):
    assert gfr.normalize_base_url(given) == want


def test_no_school_is_assumed_when_no_address_is_set(monkeypatch):
    monkeypatch.setenv("CANVAS_API_TOKEN", "fake")
    monkeypatch.delenv("CANVAS_BASE_URL", raising=False)
    assert gfr.get_canvas_config() == ("fake", "")


def test_every_page_is_read(monkeypatch):
    pages = {"https://f/api/v1/courses/1/assignments/2/submissions":
             _R(200, [{"user_id": 1, "submitted_at": "2026-12-02T00:00:00Z", "graded_at": None}],
                next_url="https://f/page2"),
             "https://f/page2":
             _R(200, [{"user_id": 2, "submitted_at": "2026-12-02T00:00:00Z", "graded_at": None}])}
    monkeypatch.setattr(gfr.requests, "get", lambda url, **k: pages[url])
    found = gfr.fetch_resubmissions(1, 2, {}, "https://f")
    assert [r["user_id"] for r in found] == [1, 2]


@pytest.mark.parametrize("fail", [
    lambda url, **k: _R(401, {"errors": "fake"}),
    lambda url, **k: (_ for _ in ()).throw(requests.exceptions.MissingSchema("No scheme supplied")),
])
def test_a_failed_read_says_nothing_was_checked(monkeypatch, capsys, tmp_path, fail):
    monkeypatch.setenv("CANVAS_API_TOKEN", "fake")
    monkeypatch.setenv("CANVAS_BASE_URL", "fake.instructure.com")
    monkeypatch.setattr(gfr.requests, "get", fail)
    monkeypatch.setattr(sys, "argv", ["x", "--course-id", "1", "--all", "--output-dir", str(tmp_path)])
    with pytest.raises(SystemExit) as e:
        gfr.main()
    out = capsys.readouterr()
    assert e.value.code == 2
    assert "did NOT check what needs grading" in out.err
    assert "No assignments found" not in out.out


def test_the_env_address_without_https_reaches_canvas(monkeypatch, capsys, tmp_path):
    monkeypatch.setenv("CANVAS_API_TOKEN", "fake")
    monkeypatch.setenv("CANVAS_BASE_URL", "fake.instructure.com")
    seen = []
    monkeypatch.setattr(gfr.requests, "get", lambda url, **k: seen.append(url) or _R(200, []))
    monkeypatch.setattr(sys, "argv", ["x", "--course-id", "1", "--all", "--output-dir", str(tmp_path)])
    gfr.main()
    assert seen == ["https://fake.instructure.com/api/v1/courses/1/assignments"]
    assert "No assignments found" in capsys.readouterr().out

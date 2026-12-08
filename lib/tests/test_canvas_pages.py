"""Tier 1 unit tests — canvas_pages (Canvas write path: idempotent page upsert).

Source: lib/tools/canvas_pages.py. No network: an injected fake `request`.
"""
import sys
from pathlib import Path

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import pytest

import canvas_pages as cp

BASE, HDR, CID = "https://c.example", {"Authorization": "Bearer x"}, "7"


class Resp:
    def __init__(self, status=200, data=None, headers=None, text=""):
        self.status_code, self._d, self.headers, self.text = status, data, headers or {}, text

    def json(self):
        return self._d


def fake(pages, put_status=200, post_status=200, list_status=200):
    calls = []

    def request(method, url, **kw):
        calls.append((method, url, kw))
        if method == "GET":
            return Resp(list_status, pages)
        if method == "PUT":
            return Resp(put_status, {}, text="boom")
        return Resp(post_status, {"url": "new-page"}, text="boom")

    request.calls = calls
    return request


def writes(r):
    return [c for c in r.calls if c[0] != "GET"]


def test_find_pages_exact_case_insensitive_match_only():
    r = fake([{"title": " Welcome ", "url": "a"}, {"title": "Welcome back", "url": "b"}])
    assert [p["url"] for p in cp.find_pages_by_title(BASE, HDR, CID, "welcome", request=r)] == ["a"]


def test_find_pages_blank_title_makes_no_request():
    r = fake([])
    assert cp.find_pages_by_title(BASE, HDR, CID, "  ", request=r) == []
    assert r.calls == []


def test_lookup_error_raises_not_empty():
    with pytest.raises(cp.LookupFailed):
        cp.find_pages_by_title(BASE, HDR, CID, "x", request=fake([], list_status=500))


def test_paginated_get_follows_next_link():
    seen = []

    def request(method, url, **kw):
        seen.append(url)
        if "page2" in url:
            return Resp(200, [{"n": 2}])
        return Resp(200, [{"n": 1}], {"Link": '<https://c.example/page2>; rel="next"'})

    assert cp._paginated_get(BASE, HDR, "/x", request=request) == [{"n": 1}, {"n": 2}]
    assert len(seen) == 2


def test_upsert_creates_when_none_match():
    r = fake([])
    assert cp.upsert_page(BASE, HDR, CID, "T", "<p>b</p>", request=r) == ("new-page", "created")
    (m, url, kw), = writes(r)
    assert m == "POST" and url.endswith("/courses/7/pages")
    assert kw["json"]["wiki_page"] == {"title": "T", "body": "<p>b</p>", "published": True}


def test_upsert_updates_single_match_in_place():
    r = fake([{"title": "T", "url": "t-slug"}])
    assert cp.upsert_page(BASE, HDR, CID, "T", "b", published=False, request=r) == ("t-slug", "updated")
    (m, url, kw), = writes(r)
    assert m == "PUT" and url.endswith("/pages/t-slug")
    assert kw["json"]["wiki_page"]["published"] is False


def test_upsert_ambiguous_does_not_write():
    r = fake([{"title": "T", "url": "a"}, {"title": "t", "url": "b"}])
    assert cp.upsert_page(BASE, HDR, CID, "T", "b", request=r) == (None, "ambiguous")
    assert writes(r) == []


def test_upsert_write_failure_reports_error():
    page, action = cp.upsert_page(BASE, HDR, CID, "T", "b", request=fake([], post_status=422))
    assert page is None and action.startswith("error:")
    page, action = cp.upsert_page(BASE, HDR, CID, "T", "b",
                                  request=fake([{"title": "T", "url": "a"}], put_status=500))
    assert page is None and action.startswith("error:")


def test_upsert_lookup_failure_propagates_so_no_duplicate_created():
    r = fake([], list_status=503)
    with pytest.raises(cp.LookupFailed):
        cp.upsert_page(BASE, HDR, CID, "T", "b", request=r)
    assert writes(r) == []


def test_page_in_module():
    items = [{"type": "SubHeader"}, {"type": "Page", "page_url": "p1"}]
    r = fake(items)
    assert cp.page_in_module(BASE, HDR, CID, 3, "p1", request=r) is True
    assert cp.page_in_module(BASE, HDR, CID, 3, "p2", request=r) is False

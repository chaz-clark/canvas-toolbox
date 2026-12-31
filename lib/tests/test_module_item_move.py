"""Move a module item to another module, or remove it from one (module_item_move)."""
from __future__ import annotations

import copy
import sys
from pathlib import Path

import pytest
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import module_item_move as mim  # noqa: E402

BASE = "https://canvas.test"
API = f"{BASE}/api/v1/courses/42"


class Resp:
    links: dict = {}

    def __init__(self, status: int = 200, body=None):
        self.status_code = status
        self.body = body

    def json(self):
        return self.body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")


class FakeCanvas:
    """Just enough of a course's modules for the tool: moves and removals change state."""

    def __init__(self):
        self.modules = [{"id": 10, "name": "Week 1"}, {"id": 20, "name": "Reserves"},
                        {"id": 30, "name": "Week 2"}, {"id": 31, "name": "Week 2"}]
        self.items = {
            10: [{"id": 100, "title": "Fake Quiz 1", "type": "Quiz", "content_id": 555,
                  "position": 1},
                 {"id": 101, "title": "Read me", "type": "Page", "page_url": "read-me",
                  "position": 2},
                 {"id": 102, "title": "Coming up", "type": "SubHeader", "position": 3},
                 {"id": 103, "title": "Twin", "type": "Assignment", "content_id": 7,
                  "position": 4},
                 {"id": 104, "title": "Twin", "type": "Assignment", "content_id": 8,
                  "position": 5}],
            20: [{"id": 200, "title": "Reserve A", "type": "Quiz", "content_id": 600,
                  "position": 1}],
            30: [], 31: [],
        }
        self.content = {"quizzes/555": {"id": 555}, "pages/read-me": {"url": "read-me"},
                        "assignments/7": {"id": 7}, "assignments/8": {"id": 8}}
        self.calls: list[tuple] = []
        self.refuse: int | None = None   # answer every write with this status
        self.ignore_writes = False       # answer 200 but change nothing
        self.lose_content = False        # a removal also deletes the content

    def __call__(self, method, url, *, params=None, data=None):
        self.calls.append((method, url, data))
        path = url[len(API) + 1:]
        parts = path.split("/")
        if method == "GET" and path == "modules":
            return Resp(body=copy.deepcopy(self.modules))
        if method == "GET" and len(parts) == 3 and parts[0] == "modules" and parts[2] == "items":
            return Resp(body=copy.deepcopy(self.items[int(parts[1])]))
        if method in ("PUT", "DELETE") and len(parts) == 4 and parts[2] == "items":
            if self.refuse:
                return Resp(self.refuse, {"errors": "no"})
            mid, iid = int(parts[1]), int(parts[3])
            found = [i for i in self.items[mid] if i["id"] == iid]
            if not found:
                return Resp(404, {"errors": "not found"})
            if self.ignore_writes:
                return Resp(body=found[0])
            self.items[mid].remove(found[0])
            if method == "DELETE" and self.lose_content:
                self.content.pop(f"quizzes/{found[0].get('content_id')}", None)
            if method == "PUT":
                to = int(data.get("module_item[module_id]", mid))
                self.insert_at(self.items[to], found[0], data.get("module_item[position]"), to == mid)
            return Resp(body=found[0])
        if method == "GET" and path in self.content:
            return Resp(body=self.content[path])
        if method == "GET":
            return Resp(404, {"errors": "not found"})
        raise AssertionError(f"unexpected {method} {url}")

    def insert_at(self, items, item, position, within):
        """Canvas's insert_at (gems/acts_as_list): numbers shift, gaps stay. An item moved
        to another module without a position has none."""
        if position is None:
            items.append(item | {"position": None})
            return
        now = item["position"] if within else None
        for i in items:
            if now and now < i["position"] <= position:
                i["position"] -= 1
            elif i["position"] >= position and (not now or i["position"] < now):
                i["position"] += 1
        item["position"] = position
        items.append(item)
        items.sort(key=lambda i: i["position"])

    def writes(self):
        return [c for c in self.calls if c[0] in ("PUT", "DELETE", "POST")]

    def where(self, item_id):
        return [m for m, items in self.items.items() if any(i["id"] == item_id for i in items)]


@pytest.fixture
def canvas(monkeypatch):
    fake = FakeCanvas()
    monkeypatch.setattr(mim, "BASE_URL", BASE)
    monkeypatch.setattr(mim, "TOKEN", "fake-token")
    monkeypatch.setattr(mim, "_request", fake)
    fake.guard = []
    monkeypatch.setattr(mim.guard, "enforce", lambda **k: fake.guard.append(k))
    return fake


def run(*args):
    return mim.main(["--course-id", "42", *args])


def test_preview_changes_nothing(canvas, capsys):
    assert run("--title", "Fake Quiz 1", "--from-module", "Week 1", "--to-module", "Reserves") == 0
    assert canvas.writes() == []
    assert canvas.guard[0]["mode"] == "preview"
    out = capsys.readouterr().out
    assert "move it to module Reserves" in out and "Preview only" in out


def test_move_sends_the_target_module_form_encoded_and_reads_it_back(canvas, capsys):
    assert run("--title", "Fake Quiz 1", "--from-module", "Week 1", "--to-module", "Reserves",
               "--apply") == 0
    assert canvas.guard[0]["mode"] == "write"
    assert canvas.writes() == [("PUT", f"{API}/modules/10/items/100",
                                {"module_item[module_id]": 20})]
    assert canvas.where(100) == [20]
    assert "Done." in capsys.readouterr().out


def test_move_by_module_id_with_a_position(canvas):
    assert run("--title", "Fake Quiz 1", "--from-module", "10", "--to-module", "20",
               "--position", "1", "--apply") == 0
    assert canvas.writes()[0][2] == {"module_item[module_id]": 20, "module_item[position]": 1}
    assert canvas.items[20][0]["id"] == 100


def test_remove_takes_the_item_out_and_the_content_stays(canvas, capsys):
    assert run("--title", "Fake Quiz 1", "--from-module", "Week 1", "--remove", "--apply") == 0
    assert canvas.writes() == [("DELETE", f"{API}/modules/10/items/100", None)]
    assert canvas.where(100) == []
    assert ("GET", f"{API}/quizzes/555", None) in canvas.calls
    assert "still in the course" in capsys.readouterr().out


def test_removing_a_text_header_says_it_deletes_it_in_glossary_words(canvas, capsys):
    assert run("--title", "Coming up", "--from-module", "Week 1", "--remove") == 0
    out = capsys.readouterr().out
    assert "A text header has nothing behind it: removing it deletes it" in out
    assert "SubHeader" not in out


def test_a_move_without_a_position_reports_where_canvas_put_it(canvas, capsys):
    assert run("--title", "Read me", "--from-module", "Week 1", "--to-module", "Reserves") == 0
    out = capsys.readouterr().out
    assert "(page, item 101)" in out and "at the end" not in out
    assert run("--title", "Read me", "--from-module", "Week 1", "--to-module", "Reserves",
               "--apply") == 0
    assert "at position 2" in capsys.readouterr().out


def test_content_gone_after_the_removal_is_unsure(canvas, capsys):
    canvas.lose_content = True
    assert run("--title", "Fake Quiz 1", "--from-module", "Week 1", "--remove", "--apply") == 1
    assert canvas.where(100) == []
    assert "Unsure" in capsys.readouterr().err


@pytest.mark.parametrize("args", [
    ("--title", "Not here", "--from-module", "Week 1", "--remove"),          # no such item
    ("--title", "Twin", "--from-module", "Week 1", "--remove"),              # two items
    ("--title", "Fake Quiz 1", "--from-module", "Week 9", "--remove"),       # no module
    ("--title", "Fake Quiz 1", "--from-module", "Week 1", "--to-module", "Week 2"),  # two modules
    ("--title", "Fake Quiz 1", "--from-module", "Week 1", "--to-module", "Week 1"),  # same one
])
def test_anything_but_exactly_one_match_stops_with_nothing_changed(canvas, args, capsys):
    assert run(*args, "--apply") == 2
    assert canvas.writes() == []
    assert "Nothing was changed" in capsys.readouterr().out


def test_remove_stops_when_the_content_is_already_gone(canvas):
    del canvas.content["quizzes/555"]
    assert run("--title", "Fake Quiz 1", "--from-module", "Week 1", "--remove", "--apply") == 2
    assert canvas.writes() == []


def test_a_refused_change_is_not_done(canvas, capsys):
    canvas.refuse = 403
    assert run("--title", "Fake Quiz 1", "--from-module", "Week 1", "--to-module", "Reserves",
               "--apply") == 1
    assert "Not done" in capsys.readouterr().err


def test_a_read_back_that_does_not_match_is_unsure(canvas, capsys):
    canvas.ignore_writes = True
    assert run("--title", "Fake Quiz 1", "--from-module", "Week 1", "--to-module", "Reserves",
               "--apply") == 1
    assert "Unsure" in capsys.readouterr().err
    canvas.calls.clear()
    assert run("--title", "Fake Quiz 1", "--from-module", "Week 1", "--remove", "--apply") == 1


@pytest.mark.parametrize("args", [
    ("--title", "Fake Quiz 1", "--from-module", "Week 1", "--remove", "--position", "2"),
    ("--title", "Fake Quiz 1", "--from-module", "Week 1", "--to-module", "Reserves",
     "--position", "0"),
    ("--title", " ", "--from-module", "Week 1", "--remove"),
])
def test_bad_arguments_stop_before_reading_canvas(canvas, args):
    assert run(*args) == 2
    assert canvas.calls == [] and canvas.guard == []


# --- within one module (#1114) -------------------------------------------------------

def _week1(canvas, *positions):
    canvas.items[10] = [{"id": n, "title": f"Fake {n}", "type": "Page", "page_url": f"f{n}", "position": p}
                        for n, p in enumerate(positions, 1)]


def _order(canvas):
    return [i["id"] for i in canvas.items[10]]


@pytest.mark.parametrize("positions", [(1, 2, 3, 4, 5), (1, 3, 6, 7, 11)])   # Canvas keeps gaps
@pytest.mark.parametrize("title, place, order", [
    ("Fake 5", 2, [1, 5, 2, 3, 4]), ("Fake 5", 1, [5, 1, 2, 3, 4]), ("Fake 1", 5, [2, 3, 4, 5, 1]),
    ("Fake 2", 3, [1, 3, 2, 4, 5]), ("Fake 4", 3, [1, 2, 4, 3, 5])])
def test_an_item_moves_within_its_module_in_one_change(canvas, capsys, positions, title, place, order):
    _week1(canvas, *positions)
    assert run("--title", title, "--from-module", "Week 1", "--to-module", "Week 1",
               "--position", str(place), "--apply") == 0
    assert _order(canvas) == order and len(canvas.writes()) == 1
    assert list(canvas.writes()[0][2]) == ["module_item[position]"]   # nothing else of the item
    assert f"at position {place} in module Week 1" in capsys.readouterr().out


def test_the_preview_says_the_old_place_the_new_one_and_its_neighbors(canvas, capsys):
    _week1(canvas, 1, 2, 3)
    assert run("--title", "Fake 3", "--from-module", "Week 1", "--to-module", "10", "--position", "2") == 0
    out = capsys.readouterr().out
    assert "from position 3 to position 2, after 'Fake 1' and before 'Fake 2'" in out
    assert canvas.writes() == []


def test_already_there_sends_nothing(canvas, capsys):
    _week1(canvas, 1, 4, 9)
    assert run("--title", "Fake 2", "--from-module", "Week 1", "--to-module", "Week 1", "--position", "2", "--apply") == 0
    assert canvas.writes() == [] and "Nothing to change" in capsys.readouterr().out


@pytest.mark.parametrize("to, place, count", [("Week 1", "4", "3"), ("Reserves", "3", "2")])
def test_a_place_the_module_doesnt_have_is_refused(canvas, capsys, to, place, count):
    _week1(canvas, 1, 2, 3)
    assert run("--title", "Fake 1", "--from-module", "Week 1", "--to-module", to, "--position", place, "--apply") == 2
    assert canvas.writes() == [] and f"has {count} item(s)" in capsys.readouterr().out


def test_another_module_with_gaps_gets_the_item_in_the_place_shown(canvas):
    canvas.items[20] = [{"id": n, "title": f"R{n}", "type": "SubHeader", "position": p} for n, p in ((1, 2), (2, 7), (3, 9))]
    assert run("--title", "Read me", "--from-module", "Week 1", "--to-module", "Reserves", "--position", "3", "--apply") == 0
    assert [i["id"] for i in canvas.items[20]] == [1, 2, 101, 3]


def test_canvas_not_moving_it_is_said(canvas, capsys):
    canvas.ignore_writes = True
    _week1(canvas, 1, 2, 3)
    assert run("--title", "Fake 3", "--from-module", "Week 1", "--to-module", "Week 1", "--position", "1", "--apply") == 1
    assert "at position 3, not 1" in capsys.readouterr().err


def test_the_other_items_changing_order_is_said(canvas, capsys, monkeypatch):
    _week1(canvas, 1, 2, 3, 4)
    real = canvas.insert_at

    def shuffled(items, item, position, within):
        real(items, item, position, within)
        items[2], items[3] = items[3], items[2]
    monkeypatch.setattr(canvas, "insert_at", shuffled)
    assert run("--title", "Fake 2", "--from-module", "Week 1", "--to-module", "Week 1", "--position", "1", "--apply") == 1
    assert "same order as before" in capsys.readouterr().err

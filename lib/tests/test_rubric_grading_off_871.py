"""#871: stop an assignment grading from its out-of-date rubric, and put updating it
on the board; the rubric coverage audit counts it as missing a rubric until then."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import _rubric_out_of_date as rood  # noqa: E402
import rubric_coverage_audit as rca  # noqa: E402
import rubric_grading_off as rgo  # noqa: E402

BOARD = """# Improvement Board — Test course

## 🟡 In Progress (max ≈2)

## 🔴 Ready (ordered — top = next)

- **[C-004] Fix the Lab 2 due date** — src: user 2026-12-01 · size S · risk low

## 🗄 Backlog (unordered)

<!-- raw ideas -->
- **[C-002] Try a video intro** — src: user 2026-11-01 · size S · risk low

## ✅ Done

- **[C-001] Update the rubric on "Old"** — src: session 2026-10-01 · size S · risk low · rubric out of date: assignment 77
"""


@pytest.fixture
def board(tmp_path):
    p = tmp_path / "IMPROVEMENTS.md"
    p.write_text(BOARD, encoding="utf-8")
    return p


def test_a_card_goes_at_the_end_of_backlog_with_the_next_id(board):
    assert rood.add_card(board, 123, "Key Challenge 1", "2026-12-15") == "C-005"
    lines = board.read_text(encoding="utf-8").splitlines()
    i = next(n for n, ln in enumerate(lines) if "C-005" in ln)
    assert "C-002" in lines[i - 1]
    assert lines[i + 2].startswith("## ✅ Done")
    assert "rubric out of date: assignment 123" in lines[i]
    assert '"Key Challenge 1"' in lines[i] and "src: session 2026-12-15" in lines[i]


def test_adding_again_keeps_the_one_card(board):
    first = rood.add_card(board, 123, "Key Challenge 1", "2026-12-15")
    assert rood.add_card(board, 123, "Key Challenge 1", "2026-12-16") == first
    assert board.read_text(encoding="utf-8").count("assignment 123") == 1


def test_a_done_card_doesnt_count(board):
    assert rood.open_cards(board) == {}
    assert rood.add_card(board, 77, "Old", "2026-12-15") == "C-005"
    assert rood.open_cards(board) == {77: "C-005"}


def test_no_board_means_no_card(tmp_path):
    assert rood.add_card(tmp_path / "IMPROVEMENTS.md", 1, "A", "2026-12-15") is None
    assert rood.open_cards(tmp_path / "IMPROVEMENTS.md") == {}
    noback = tmp_path / "b.md"
    noback.write_text("# Board\n\n## 🔴 Ready\n", encoding="utf-8")
    assert rood.add_card(noback, 1, "A", "2026-12-15") is None


def test_a_crlf_board_keeps_its_line_endings(tmp_path):
    b = tmp_path / "IMPROVEMENTS.md"
    b.write_bytes(BOARD.replace("\n", "\r\n").encode("utf-8"))
    assert rood.board_ready(b)
    rood.add_card(b, 9, "A", "2026-12-15")
    raw = b.read_bytes()
    assert raw.count(b"\r\n") == raw.count(b"\n") and b"assignment 9\r\n" in raw


def test_board_ready_needs_a_backlog(tmp_path, board):
    assert rood.board_ready(board)
    assert not rood.board_ready(tmp_path / "none.md")
    (tmp_path / "r.md").write_text("## Ready\n", encoding="utf-8")
    assert not rood.board_ready(tmp_path / "r.md")


def test_a_title_cant_break_the_card(board):
    rood.add_card(board, 5, "Bold **title**\nsecond line", "2026-12-15")
    line = next(ln for ln in board.read_text(encoding="utf-8").splitlines() if "assignment 5" in ln)
    assert '"Bold title second line"' in line


# --- the audit ---------------------------------------------------------------

def _buckets(*decorative):
    b = {k: [] for k in (rca.HAS_RUBRIC, rca.DECORATIVE_RUBRIC, rca.MISSING_RUBRIC,
                         rca.LTI_EXTERNAL_TOOL, rca.NON_SUBMITTABLE, rca.NON_GRADABLE)}
    b[rca.DECORATIVE_RUBRIC] = [{"id": i, "name": f"A{i}", "points_possible": 10}
                                for i in decorative]
    return b


def test_the_audit_counts_an_out_of_date_rubric_as_missing():
    b = _buckets(1, 2)
    b[rca.MISSING_RUBRIC] = [{"id": 9, "name": "A9", "points_possible": 5}]
    rca.move_out_of_date(b, {2: "C-009"})
    assert [a["id"] for a in b[rca.DECORATIVE_RUBRIC]] == [1]
    assert [a["id"] for a in b[rca.MISSING_RUBRIC]] == [2, 9]
    lines = rca._bucket_lines("missing", b[rca.MISSING_RUBRIC], {}, False)
    assert "rubric out of date, not grading; on the board as C-009" in "\n".join(lines)
    assert rca._render_json("1", "c", b, {}, "t")["buckets"][rca.MISSING_RUBRIC][0][
        "rubric_out_of_date_card"] == "C-009"


def test_a_peer_review_rubric_with_no_card_stays_where_it_was():
    b = _buckets(1)
    rca.move_out_of_date(b, {})
    assert [a["id"] for a in b[rca.DECORATIVE_RUBRIC]] == [1] and not b[rca.MISSING_RUBRIC]


# --- the tool, against a pretend Canvas ----------------------------------------

class Resp:
    def __init__(self, data, status=200):
        self._data, self.status_code, self.links = data, status, {}

    def json(self):
        return self._data

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


class Canvas:
    """One course: assignment 10 grades from rubric 5 (link 50), two students marked;
    assignment 11 has no rubric; assignment 12 has rubric 6 that doesn't grade."""

    def __init__(self):
        self.grades = {10: True, 12: False}
        self.rubric = {10: 5, 12: 6}
        self.marked = {10: 2, 12: 0}
        self.puts = []
        self.drop_marks = False

    def get(self, url, headers, params=None):
        tail = url.split("/courses/1/")[1]
        if tail.startswith("assignments/") and tail.endswith("/submissions"):
            aid = int(tail.split("/")[1])
            return Resp([{"rubric_assessment": {"c": {"points": 1}}}] * self.marked[aid]
                        + [{"rubric_assessment": None}])
        if tail.startswith("assignments/"):
            aid = int(tail.split("/")[1])
            rid = self.rubric.get(aid)
            return Resp({"name": f"Key Challenge {aid}", "use_rubric_for_grading": self.grades.get(aid, False),
                         "rubric_settings": {"id": rid} if rid else None})
        if tail.startswith("rubrics/"):
            rid = int(tail.split("/")[1])
            aid = {5: 10, 6: 12}[rid]
            return Resp({"title": f"Rubric {rid}", "associations": [
                {"id": rid * 10, "association_type": "Assignment", "association_id": aid,
                 "purpose": "grading", "use_for_grading": self.grades[aid], "hide_score_total": True}]})
        raise AssertionError(url)

    def request(self, method, url, **kw):
        assert method == "PUT" and url.endswith("/rubric_associations/50")
        self.puts.append(kw["data"])
        if kw["data"]["rubric_association[use_for_grading]"] == "false":
            self.grades[10] = False
        if self.drop_marks:
            self.marked[10] = 0
        return Resp({})


@pytest.fixture
def canvas(monkeypatch, tmp_path):
    c = Canvas()
    monkeypatch.setattr(rgo, "_get", c.get)
    monkeypatch.setattr(rgo._cr, "request", c.request)
    monkeypatch.setattr(rgo, "guard_enforce", lambda *a, **k: None)
    monkeypatch.setattr(rgo, "_env_canvas", lambda: ("tok", "1", "https://x.test"))
    monkeypatch.chdir(tmp_path)
    (tmp_path / "IMPROVEMENTS.md").write_text(BOARD, encoding="utf-8")
    return c


def test_the_preview_changes_nothing(canvas, capsys, tmp_path):
    assert rgo.main(["--assignment-id", "10"]) == 0
    out = capsys.readouterr().out
    assert '"Key Challenge 10" (10): rubric "Rubric 5", grades from it; 2 student(s)' in out
    assert "Preview only" in out and not canvas.puts
    assert "assignment 10" not in (tmp_path / "IMPROVEMENTS.md").read_text(encoding="utf-8")


def test_apply_turns_it_off_keeps_the_link_and_adds_the_card(canvas, capsys, tmp_path):
    assert rgo.main(["--assignment-id", "10", "--apply"]) == 0
    assert canvas.puts == [{"rubric_association[rubric_id]": "5",
                            "rubric_association[association_id]": "10",
                            "rubric_association[association_type]": "Assignment",
                            "rubric_association[purpose]": "grading",
                            "rubric_association[use_for_grading]": "false",
                            "rubric_association[hide_score_total]": "true"}]
    out = capsys.readouterr().out
    assert "marks of all 2 student(s) are still there" in out and "Board: C-005" in out
    assert rood.open_cards(tmp_path / "IMPROVEMENTS.md") == {10: "C-005"}


def test_marks_gone_after_the_change_is_reported(canvas, capsys):
    canvas.drop_marks = True
    assert rgo.main(["--assignment-id", "10", "--apply"]) == 1
    assert "2 student(s) had marks before, 0 now" in capsys.readouterr().err


def test_no_rubric_is_refused_before_anything_changes(canvas, capsys):
    assert rgo.main(["--assignment-id", "10,11", "--apply"]) == 2
    assert "has no rubric" in capsys.readouterr().err and not canvas.puts


def test_no_marks_is_said_plainly(canvas, capsys):
    canvas.marked[10] = 0
    assert rgo.main(["--assignment-id", "10", "--apply"]) == 0
    assert "and no student had marks on it" in capsys.readouterr().out


def test_an_assignment_already_off_gets_no_card(canvas, capsys, tmp_path):
    assert rgo.main(["--assignment-id", "12", "--apply"]) == 0
    assert not canvas.puts
    assert "gets no card" in capsys.readouterr().out
    assert rood.open_cards(tmp_path / "IMPROVEMENTS.md") == {}


def test_no_board_stops_before_canvas_changes(canvas, capsys, tmp_path):
    (tmp_path / "IMPROVEMENTS.md").unlink()
    assert rgo.main(["--assignment-id", "10", "--apply"]) == 2
    assert "No improvement board" in capsys.readouterr().err
    assert not canvas.puts and canvas.grades[10] is True


def test_no_answer_but_canvas_shows_it_off_counts_as_done(canvas, capsys, tmp_path, monkeypatch):
    def unsure(method, url, **kw):
        canvas.grades[10] = False
        raise rgo._cr.UnsureWrite("no answer")
    monkeypatch.setattr(rgo._cr, "request", unsure)
    assert rgo.main(["--assignment-id", "10", "--apply"]) == 0
    assert rood.open_cards(tmp_path / "IMPROVEMENTS.md") == {10: "C-005"}


def test_no_answer_and_still_on_says_so(canvas, capsys, monkeypatch):
    def unsure(method, url, **kw):
        raise rgo._cr.UnsureWrite("no answer")
    monkeypatch.setattr(rgo._cr, "request", unsure)
    assert rgo.main(["--assignment-id", "10", "--apply"]) == 1
    assert "still grades from its rubric (no answer from Canvas)" in capsys.readouterr().err


def test_a_failed_check_afterwards_is_unsure_not_a_crash(canvas, capsys, monkeypatch):
    real = canvas.get
    def flaky(url, headers, params=None):
        if canvas.puts:
            raise RuntimeError("down")
        return real(url, headers, params)
    monkeypatch.setattr(rgo, "_get", flaky)
    assert rgo.main(["--assignment-id", "10", "--apply"]) == 1
    assert "unsure whether it changed" in capsys.readouterr().err


def test_bad_ids_are_refused(canvas, capsys):
    assert rgo.main(["--assignment-id", "x"]) == 2
    assert "Nothing was changed" in capsys.readouterr().err

"""Tests — a comment by user id on one assignment never blocks one on another (#954).

The push log is shared by every assignment sent from one challenge folder. A
roster comment's log line names its assignment, so "already logged" must be
read per assignment, as the grade lines already are.
"""
import sys
from pathlib import Path

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import grader_push as gp  # noqa: E402


class _R:
    def __init__(self, status, body):
        self.status_code, self._b, self.text, self.links = status, body, "x", {}

    def json(self):
        return self._b


def _run(monkeypatch, tmp_path, capsys, log_lines, assignment_id="8", force=False):
    (tmp_path / "r.csv").write_text("user_id,comment\n501,New note (fake)\n")
    (tmp_path / ".push_log.md").write_text("".join(ln + "\n" for ln in log_lines))
    monkeypatch.setattr(gp, "fetch_submissions", lambda *a, **k: [{"user_id": 501, "posted_at": None}])
    monkeypatch.setattr(gp, "grades_held", lambda *a, **k: False)
    puts = []
    monkeypatch.setattr(gp.requests, "put",
                        lambda url, **k: puts.append(url) or _R(200, {"submission_comments": [{"id": 9}]}))
    args = type("A", (), dict(roster_csv=str(tmp_path / "r.csv"), force=force, update=True,
                              yes=True, assignment_id=assignment_id, publish_now=False,
                              post=False))()
    gp.push_roster_comments(args, "b", "42", {}, tmp_path, "ai")
    return puts, capsys.readouterr().out


def test_a_comment_logged_on_another_assignment_does_not_block(monkeypatch, tmp_path, capsys):
    puts, out = _run(monkeypatch, tmp_path, capsys,
                     ["- roster-501: comment 3 updated on assignment 7 (grade untouched)"])
    assert len(puts) == 1
    assert "1 to post" in out and "already logged" not in out


def test_a_comment_logged_on_this_assignment_is_still_skipped(monkeypatch, tmp_path, capsys):
    puts, out = _run(monkeypatch, tmp_path, capsys,
                     ["- roster-501: comment 3 updated on assignment 8 (grade untouched)"])
    assert puts == []
    assert "0 to post, 1 already logged on this assignment" in out


def test_older_log_wording_is_read_per_assignment_too(monkeypatch, tmp_path, capsys):
    puts, _ = _run(monkeypatch, tmp_path, capsys,
                   ["- roster-501: comment 3 pushed to assignment 7 (grade untouched)"])
    assert len(puts) == 1
    puts, _ = _run(monkeypatch, tmp_path, capsys,
                   ["- roster-501: comment 3 pushed to assignment 8 (grade untouched)"])
    assert puts == []


def test_an_assignment_id_that_starts_the_same_is_another_assignment(monkeypatch, tmp_path, capsys):
    puts, _ = _run(monkeypatch, tmp_path, capsys,
                   ["- roster-501: comment 3 updated on assignment 88 (grade untouched)"])
    assert len(puts) == 1


def test_force_still_resends(monkeypatch, tmp_path, capsys):
    puts, _ = _run(monkeypatch, tmp_path, capsys,
                   ["- roster-501: comment 3 updated on assignment 8 (grade untouched)"], force=True)
    assert len(puts) == 1


def test_the_new_line_names_its_assignment(monkeypatch, tmp_path, capsys):
    _run(monkeypatch, tmp_path, capsys, [])
    log = (tmp_path / ".push_log.md").read_text()
    assert "- roster-501: comment 9 updated on assignment 8 (grade untouched)" in log

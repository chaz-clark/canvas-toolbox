"""Tests — grader_push finds this run's comment files whatever the folder is called (#589).

The default prefix is the folder name uppercased (`S5_fa26` → `S5-FA26`), but the
comment files are named by their keys (`S5-1A2B3C.md`, or a short prefix like
`M4E-`, #596). When none matched, the run was treated as value-only: the instructor
confirmed a review of grades alone, the consensus check was skipped, and the
review sheet still sent the comments. Codes and content here are fake.
"""
import sys
from pathlib import Path

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import grader_push as _GP  # noqa: E402
from grader_push import resolve_prefix  # noqa: E402


def _fb(tmp_path, *names):
    fb = tmp_path / "feedback"
    fb.mkdir(parents=True, exist_ok=True)
    for n in names:
        (fb / n).write_text("Good work on the analysis.\n", encoding="utf-8")
    return fb


def test_the_folder_name_is_kept_when_files_match(tmp_path):
    fb = _fb(tmp_path, "KC1-1A2B3C.md", "_all_comments.md")
    assert resolve_prefix(None, "kc1", fb) == ("KC1", None, False)


def test_no_comment_files_is_still_grades_only(tmp_path):
    fb = _fb(tmp_path, "_all_comments.md")
    assert resolve_prefix(None, "S5_fa26", fb) == ("S5-FA26", None, False)
    assert resolve_prefix(None, "S5_fa26", tmp_path / "missing") == ("S5-FA26", None, False)


def test_a_term_suffix_folder_uses_the_files_prefix(tmp_path):
    fb = _fb(tmp_path, "S5-1A2B3C.md", "S5-4D5E6F.md", "_all_comments.md")
    prefix, msg, stop = resolve_prefix(None, "S5_fa26", fb)
    assert (prefix, stop) == ("S5", False) and "S5-…" in msg


def test_a_note_named_with_a_hyphen_is_not_a_comment_file(tmp_path):
    """Found in a real folder: an instructor's own `all-comments.md` beside the keys."""
    fb = _fb(tmp_path, "FR-1A2B3C.md", "FR-33619.md", "all-comments.md")
    assert resolve_prefix(None, "final_review", fb)[0] == "FR"
    assert resolve_prefix(None, "final_review", _fb(tmp_path / "x", "all-comments.md")) == (
        "FINAL-REVIEW", None, False)


def test_a_short_key_prefix_is_found(tmp_path):
    """#596: keys made with a short prefix under a long folder name."""
    fb = _fb(tmp_path, "M4E-1A2B3C.md")
    assert resolve_prefix(None, "m4_exec_summary", fb)[0] == "M4E"


def test_more_than_one_prefix_stops_and_names_them(tmp_path):
    fb = _fb(tmp_path, "KC1-1A2B3C.md", "KC2-4D5E6F.md")
    prefix, msg, stop = resolve_prefix(None, "S5_fa26", fb)
    assert stop and "KC1-…" in msg and "KC2-…" in msg and "--prefix KC1" in msg
    assert "moved out of feedback/" in msg  # a stray note isn't a comment file


def test_a_prefix_that_matches_nothing_stops(tmp_path):
    fb = _fb(tmp_path, "S5-1A2B3C.md")
    prefix, msg, stop = resolve_prefix("S5-FA26", "S5_fa26", fb)
    assert stop and "--prefix S5" in msg


def test_a_given_prefix_that_matches_is_used(tmp_path):
    fb = _fb(tmp_path, "S5-1A2B3C.md", "KC2-4D5E6F.md")
    assert resolve_prefix("S5", "S5_fa26", fb) == ("S5", None, False)


def _main(monkeypatch, capsys, argv):
    monkeypatch.setattr(sys, "argv", ["grader_push.py", *argv])
    rc = _GP.main()
    cap = capsys.readouterr()
    return rc, cap.out + cap.err


def _s5_run(tmp_path):
    ch = tmp_path / "S5_fa26"
    _fb(ch, "S5-1A2B3C.md", "_all_comments.md")
    (ch / ".review.csv").write_text(
        "key,final_grade,feedback_file\nS5-1A2B3C,4,feedback/S5-1A2B3C.md\n", encoding="utf-8")
    return ch


def test_mark_reviewed_on_a_term_suffix_folder_reviews_the_comments(monkeypatch, capsys, tmp_path):
    """The reported run: before, this marked a value-only review (rc 0) with the
    comments unseen and no consensus check. Now the consensus check applies."""
    ch = _s5_run(tmp_path)
    rc, out = _main(monkeypatch, capsys, ["--challenge-dir", str(ch), "--mark-reviewed", "--yes"])
    assert rc == 1 and "_consensus.csv is missing" in out
    assert "value-only" not in out and not (ch / ".reviewed").exists()


def test_mark_reviewed_counts_the_comments_once_consensus_ran(monkeypatch, capsys, tmp_path):
    ch = _s5_run(tmp_path)
    (ch / "feedback" / "_consensus.csv").write_text("k,consensus\nS5-1A2B3C,4\n", encoding="utf-8")
    rc, out = _main(monkeypatch, capsys, ["--challenge-dir", str(ch), "--mark-reviewed", "--yes"])
    assert rc == 0 and "reviewed all 1 comments" in out and "S5-…" in out


def test_an_unclear_prefix_stops_before_the_review_hold(monkeypatch, capsys, tmp_path):
    """Stops before the assignment is switched to manual posting, so there's
    nothing to put back by hand (#596)."""
    import grader_post_policy as _GPP
    ch = tmp_path / "S5_fa26"
    _fb(ch, "KC1-1A2B3C.md", "KC2-4D5E6F.md")
    held = []
    monkeypatch.setattr(_GPP, "ensure_review_hold", lambda *a: held.append(a) or (True, "x"))
    monkeypatch.setattr(_GP, "guard_enforce", lambda *a, **k: None)
    for k, v in (("CANVAS_API_TOKEN", "t"), ("CANVAS_BASE_URL", "https://canvas.test"),
                 ("CANVAS_COURSE_ID", "42")):
        monkeypatch.setenv(k, v)
    rc, out = _main(monkeypatch, capsys, ["--challenge-dir", str(ch), "--assignment-id", "7",
                                          "--update"])
    assert rc == 1 and held == [] and "Nothing was marked or changed" in out

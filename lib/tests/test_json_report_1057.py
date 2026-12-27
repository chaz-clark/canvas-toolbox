"""Tests — a tool that changes Canvas answers in JSON for programs (#1057).

The shape is the change plan's (#1053). `--json` moves the printed messages to stderr,
unchanged, and never changes what is sent. Rows are named by code; comment text and typed
placeholders, which could hold a student's name, stay out.
"""
import json
import sys
from pathlib import Path

import pytest
import requests

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import _canvas_retry as cr  # noqa: E402
import _json_report as jr  # noqa: E402
import grader_push as gp  # noqa: E402
import grader_post_policy as gpp  # noqa: E402

ASSIGNMENT = {"id": 77, "points_possible": 10, "grading_type": "points",
              "submission_types": ["online_upload"], "post_manually": True}
# key, Canvas user id, new grade, grade in Canvas now
ROWS = [("FK-000001", 900001, "8", None), ("FK-000002", 900002, "(held for Zoe Fake)", None),
        ("FK-000003", 900003, "12", None), ("FK-000004", 900004, "9", "7"),
        ("FK-000005", 900005, "7", None), ("FK-000006", 900006, "6", None)]


class _R:
    def __init__(self, status, body=None):
        self.status_code, self._b, self.text, self.links, self.headers = status, body or {}, "x", {}, {}

    def json(self):
        return self._b

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code), response=self)


@pytest.fixture
def run(monkeypatch, tmp_path, capsys):
    """Runs the tool on fake rows; returns (exit code, stdout, stderr, what was sent)."""
    folder = tmp_path / "grading" / "lab"
    (folder / "feedback").mkdir(parents=True)
    lines = ["key,submission_file,final_grade,recommended_score,feedback_file"]
    for key, uid, grade, _now in ROWS:
        (folder / "feedback" / f"{key}.md").write_text(
            f"# {key}\n\n## Comment to student\n\nNice work Zoe (fake).\n")
        lines.append(f"{key},fake_{uid}_1_lab.txt,{grade},,feedback/{key}.md")
    (folder / ".review.csv").write_text("\n".join(lines) + "\n")
    for name, value in (("CANVAS_API_TOKEN", "t"), ("CANVAS_BASE_URL", "https://c.test"),
                        ("CANVAS_COURSE_ID", "42")):
        monkeypatch.setenv(name, value)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cr.time, "sleep", lambda s: None)
    monkeypatch.setattr(gp, "resolve_challenge_dir", lambda d, **k: Path(d))
    monkeypatch.setattr(gp, "guard_enforce", lambda *a, **k: None)
    monkeypatch.setattr(gp, "fetch_active_filter", lambda *a: ({r[1] for r in ROWS}, {}, None))
    monkeypatch.setattr(gp, "fetch_submissions", lambda *a, **k: [
        {"user_id": uid, "id": uid, "grade": now, "score": now and float(now),
         "workflow_state": "graded" if now else "submitted", "submitted_at": "2026-12-01T00:00:00Z",
         "graded_at": now and "2026-12-02T00:00:00Z", "attempt": 1, "submission_comments": []}
        for _k, uid, _g, now in ROWS])
    monkeypatch.setattr(gpp, "ensure_review_hold", lambda *a: (True, "held"))
    monkeypatch.setattr(gp.requests, "get", lambda *a, **k: _R(200, ASSIGNMENT))
    sent = []

    def go(*options, answers=(), reviewed=True):
        waiting = list(answers)

        def put(url, **k):
            sent.append(url.rsplit("/", 1)[-1])
            a = waiting.pop(0) if waiting else 200
            if isinstance(a, BaseException):
                raise a
            return _R(a)
        monkeypatch.setattr(gp.requests, "put", put)
        sent.clear()
        (folder / ".push_log.md").unlink(missing_ok=True)
        if reviewed:
            (folder / ".reviewed").write_text("reviewed\n")
        monkeypatch.setattr(sys, "argv", ["grader_push.py", "--challenge-dir", str(folder),
                                          "--assignment-id", "77", "--prefix", "FK",
                                          "--no-collision-check", *options])
        code = gp.main()
        out, err = capsys.readouterr()
        return code, out, err, list(sent)
    go.folder = folder
    return go


def _by_id(out):
    data = json.loads(out)
    return data, {c["id"]: c for c in data["changes"]}


def test_the_preview_says_what_would_be_sent_and_why_not(run):
    code, out, _err, sent = run("--json")
    data, rows = _by_id(out)
    assert (code, sent) == (0, [])
    assert {k: data[k] for k in ("version", "kind", "tool", "course_id", "assignment_id")} == {
        "version": 1, "kind": "change_preview", "tool": "grader_push.py",
        "course_id": "42", "assignment_id": "77"}
    first = rows["FK-000001"]
    assert first == {"id": "FK-000001", "action": "grade and comment", "before": None,
                     "expected": "8", "ready": True, "reason": None, "warnings": []}
    codes = {k: r["reason"] and r["reason"]["code"] for k, r in rows.items()}
    assert codes == {"FK-000001": None, "FK-000002": "not_a_grade", "FK-000003": "outside_points",
                     "FK-000004": "already_graded", "FK-000005": None, "FK-000006": None}
    assert rows["FK-000004"]["before"] == "7"


def test_no_name_comment_or_typed_placeholder_is_in_it(run):
    for options in (("--json",), ("--json", "--update", "--yes")):
        out = run(*options)[1]
        assert "Zoe" not in out and "Nice work" not in out and "held for" not in out


@pytest.mark.parametrize("grading_type", ["pass_fail", "", "something_new"])
def test_a_typed_test_grade_or_user_id_that_isnt_one_isnt_repeated(run, monkeypatch, grading_type):
    monkeypatch.setitem(ASSIGNMENT, "grading_type", grading_type)
    path = run.folder / "notes.csv"
    path.write_text("user_id,comment\nZoe Fake,Hello (fake)\n")
    for options in (("--test-user", "900001", "--grade", "ask Zoe Fake"), ("--roster-csv", str(path)), ()):
        assert "Zoe" not in run("--json", *options)[1]


def test_a_test_grade(run):
    _code, out, _err, sent = run("--json", "--test-user", "900001", "--update", "--yes")
    _data, rows = _by_id(out)
    assert sent == ["900001"] and rows["test-user"]["result"] == "done"
    assert rows["test-user"]["expected"] == "10"


def test_a_held_grade_is_a_comment_with_a_reason(run):
    (run.folder / "feedback" / "FK-000001.md").write_text(
        "# FK-000001 · 8 · HOLD_HOURS\n\n## Comment to student\n\nNice work (fake).\n")
    _data, rows = _by_id(run("--json", "--update", "--yes")[1])
    one = rows["FK-000001"]
    assert (one["action"], one["expected"], one["result"], one["reason"]["code"]) == (
        "comment", None, "done", "grade_held")


def test_an_assignment_that_isnt_graded_has_its_own_reason(run, monkeypatch):
    monkeypatch.setitem(ASSIGNMENT, "grading_type", "not_graded")
    _data, rows = _by_id(run("--json")[1])
    assert rows["FK-000001"]["reason"]["code"] == "assignment_not_graded"


def test_the_messages_and_what_is_sent_are_the_same_with_json(run):
    for options in ((), ("--update", "--yes")):
        plain, asked = run(*options), run(*options, "--json")
        assert plain[0] == asked[0] and plain[3] == asked[3]
        assert asked[2] == plain[1] + plain[2]


def test_each_row_ends_as_done_not_done_or_unsure(run):
    code, out, _err, sent = run("--json", "--update", "--yes", answers=[200, 502, 403])
    data, rows = _by_id(out)
    assert code == 2 and data["kind"] == "change_result" and sent == ["900001", "900005", "900006"]
    ended = {k: (r["result"], r["reason"] and r["reason"]["code"]) for k, r in rows.items()}
    assert ended == {"FK-000001": ("done", None), "FK-000002": ("not_done", "not_a_grade"),
                     "FK-000003": ("not_done", "outside_points"),
                     "FK-000004": ("not_done", "already_graded"),
                     "FK-000005": ("unsure", "connection_dropped"),
                     "FK-000006": ("not_done", "canvas_refused")}
    assert [n["code"] for n in data["notices"]] == ["grades_hidden"]


def test_rows_after_a_refusal_were_not_tried(run):
    _code, out, _err, _sent = run("--json", "--update", "--yes", answers=[403])
    _data, rows = _by_id(out)
    assert rows["FK-000005"]["reason"]["code"] == rows["FK-000006"]["reason"]["code"] == "not_tried"


def test_a_run_that_breaks_while_sending_is_unsure_about_that_row(run, capsys):
    with pytest.raises(RuntimeError):
        run("--json", "--update", "--yes", answers=[200, RuntimeError("broke")])
    _data, rows = _by_id(capsys.readouterr().out)
    assert rows["FK-000001"]["result"] == "done"
    assert (rows["FK-000005"]["result"], rows["FK-000005"]["reason"]["code"]) == ("unsure", "no_report")
    assert rows["FK-000006"]["reason"]["code"] == "not_tried"
    assert sys.stdout is not sys.stderr


def test_unreviewed_grades_are_refused_with_json_too(run):
    code, out, _err, sent = run("--json", "--update", "--yes", reviewed=False)
    data, _rows = _by_id(out)
    assert (code, sent) == (1, [])
    assert data["kind"] == "change_refused" and data["reason"]["code"] == "review_needed"


def test_a_yes_is_still_needed(run, monkeypatch):
    code, out, _err, sent = run("--json", "--update")   # nobody at a terminal
    assert (code, sent) == (1, [])
    assert json.loads(out)["reason"]["code"] == "not_confirmed_by_person"


def test_the_course_check_refusing_is_a_refusal(run, monkeypatch, capsys):
    def stop(*a, **k):
        raise SystemExit(2)
    monkeypatch.setattr(gp, "guard_enforce", stop)
    with pytest.raises(SystemExit):
        run("--json", "--update", "--yes")
    assert json.loads(capsys.readouterr().out)["reason"]["code"] == "course_refused"


def test_comments_by_user_id(run):
    path = run.folder / "notes.csv"
    path.write_text("user_id,comment\n900001,Hello Zoe (fake)\n")
    _code, out, _err, sent = run("--json", "--update", "--yes", "--roster-csv", str(path))
    _data, rows = _by_id(out)
    assert sent == ["900001"] and rows["roster-900001"]["result"] == "done"
    assert "Zoe" not in out


def test_a_student_twice_in_the_file_is_two_changes(run):
    path = run.folder / "notes.csv"
    path.write_text("user_id,comment\n900001,One (fake)\n900001,Two (fake)\n")
    _code, out, _err, _sent = run("--json", "--update", "--yes", "--roster-csv", str(path),
                                  answers=[200, 403])
    _data, rows = _by_id(out)
    assert {k: r["result"] for k, r in rows.items()} == {
        "roster-900001": "done", "roster-900001-2": "not_done"}


@pytest.fixture
def deletes(run, monkeypatch):
    """One comment already sent for FK-000001; the answers each delete gets."""
    (run.folder / ".keymap.json").write_text(json.dumps({"map": {"FK-000001": "fake_900001_1_lab.txt"}}))
    monkeypatch.setattr(gp, "_read_comment_ledger", lambda *a: [("FK-000001", 55)])
    monkeypatch.setattr(gp, "split_by_attempt", lambda old, *a: (old, []))

    def answer(*answers):
        waiting = list(answers)

        def delete(*a, **k):
            one = waiting.pop(0)
            if isinstance(one, Exception):
                raise one
            return _R(one)
        monkeypatch.setattr(gp.requests, "delete", delete)
    return answer


@pytest.mark.parametrize("answers,result", [
    ([200], ("done", None)), ([404], ("done", None)), ([403], ("not_done", "canvas_refused")),
    ([503] * 4, ("not_done", "canvas_busy")), ([500], ("unsure", "not_confirmed")),
    ([requests.ReadTimeout("lost"), 503, 503, 503], ("unsure", "connection_dropped")),
    ([requests.ReadTimeout("lost")] * 4, ("unsure", "connection_dropped"))])
def test_taking_a_comment_back(run, deletes, answers, result):
    deletes(*answers)
    _code, out, _err, _sent = run("--json", "--retract", "--update", "--yes")
    _data, rows = _by_id(out)
    one = rows["FK-000001/55"]
    assert (one["result"], one["reason"] and one["reason"]["code"]) == result


@pytest.mark.parametrize("answers,warning", [
    ([200], "earlier_comment_removed"), ([requests.ReadTimeout("lost")] * 4, "earlier_comment_unsure"),
    ([403], None)])
def test_replacing_a_comment_says_what_happened_to_the_old_one(run, deletes, answers, warning):
    deletes(*answers)
    _code, out, _err, _sent = run("--json", "--comments-only", "--update", "--yes", answers=[403])
    _data, rows = _by_id(out)
    assert rows["FK-000001"]["result"] == "not_done"
    assert [w["code"] for w in rows["FK-000001"]["warnings"]] == ([warning] if warning else [])


def test_one_id_sent_twice_is_unsure_when_only_one_landed():
    with jr.running("x.py", {}):
        jr.change("A", "grade")
        jr.ended("A", jr.DONE)
        jr.ended("A", jr.NOT_DONE, "canvas_refused")
        assert jr._run.changes["A"]["result"] == jr.UNSURE


def test_json_with_mark_reviewed_is_refused(run):
    with pytest.raises(SystemExit):
        run("--json", "--mark-reviewed")


def test_every_reason_the_tool_gives_has_words():
    """A code with no words would break the JSON after grades were already sent."""
    import re
    source = (_TOOLS_DIR / "grader_push.py").read_text(encoding="utf-8")
    known = {**jr._result.REASONS, **gp._REASONS}
    used = set(re.findall(r'_out\.(?:refuse|refusing|notice)\("(\w+)"', source))
    used |= set(re.findall(r'_out\.warn\([^\n]*?"(\w+)"\)', source))
    used |= set(re.findall(r'_out\.ended\([^\n]*?"(\w+)"\)', source))
    used |= set(re.findall(r'why_not\[key\] = "(\w+)"', source)) | {"no_match", "no_grade", "no_comment"}
    assert len(used) > 25 and used <= set(known)

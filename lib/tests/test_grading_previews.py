"""What stops or surprises a grading tool's real run is said in its preview, before the yes; and
each option of a tool works through the real reader. The first "full points for everyone who
submitted" got both wrong (#880). Fake data only; the fake Canvas is test_drop_at_every_step's."""
import re

import pytest
import requests
from odd_cases import SUBMISSIONS
from test_drop_at_every_step import RUNS, URL, USERS, FakeCanvas, _R, _run

GRADERS = {k: v for k, v in RUNS.items() if k != "course_mirror.py"}
_SENDS = {"--update", "--apply", "--fix", "--yes"}
_GROUP = {"group_category_id": 40, "grade_group_students_individually": False}


class GroupCanvas(FakeCanvas):
    """The five students are one group (id 9)."""

    def get(self, path, kw):
        if int(dict(kw.get("params") or {}).get("page", 1)) == 1:
            if path == "/group_categories/40/groups":
                return _R([{"id": 9, "name": "Fake team", "members_count": len(USERS)}])
            if path == "/groups/9/users":
                return _R([{"id": u, "name": f"Fake {u}"} for u in USERS])
            if path == "/groups/9/memberships":
                return _R([{"id": u, "user_id": u, "workflow_state": "accepted"} for u in USERS])
        return super().get(path, kw)


@pytest.fixture
def start(tmp_path, monkeypatch):
    for k, v in (("CANVAS_API_TOKEN", "fake"), ("CANVAS_BASE_URL", URL), ("CANVAS_COURSE_ID", "1")):
        monkeypatch.setenv(k, v)
    monkeypatch.setattr("time.sleep", lambda s: None)
    here: dict = {}
    for m in ("get", "put", "post", "delete", "patch"):
        monkeypatch.setattr(requests, m, lambda url, _m=m.upper(), **kw: here["canvas"].call(_m, url, **kw))
    monkeypatch.setattr(requests, "request", lambda method, url, **kw: here["canvas"].call(method.upper(), url, **kw))

    def begin(name, tool, change):
        folder = tmp_path / name
        folder.mkdir()
        monkeypatch.chdir(folder)
        canvas = here["canvas"] = GroupCanvas()
        module, args = RUNS[tool](canvas, folder, monkeypatch)
        change(canvas)
        return canvas, module, args
    return begin


def _one_group(canvas):
    canvas.assignment.update(_GROUP)


def _one_group_one_left_out(canvas):
    _one_group(canvas)
    canvas.subs[505].update(grade="7", score=7.0, entered_grade="7", entered_score=7.0,
                            workflow_state="graded", graded_at="2026-12-02T00:00:00Z")


def _posted(canvas):
    for s in canvas.subs.values():
        s["posted_at"] = "2026-12-03T00:00:00Z"


def _odd_work(canvas):  # one odd case for each student
    for s, case in zip(canvas.subs.values(), SUBMISSIONS.values(), strict=True):
        s.update(case)


@pytest.mark.parametrize("change", [_one_group, _one_group_one_left_out, _posted, _odd_work])
@pytest.mark.parametrize("tool", GRADERS)
def test_a_preview_says_what_the_real_run_would(tool, change, start, monkeypatch, capsys):
    canvas, module, args = start("real", tool, change)
    before = canvas.state()
    code, real = _run(monkeypatch, capsys, module, args)
    assert not canvas.unknown, canvas.unknown
    refused = code != 0 and canvas.state() == before

    canvas, module, args = start("preview", tool, change)
    before = canvas.state()
    code, preview = _run(monkeypatch, capsys, module, [a for a in args if a not in _SENDS])
    assert canvas.state() == before, "the preview changed Canvas"
    assert not str(code).startswith("crashed"), preview
    if refused:
        assert code != 0 or "⛔" in preview, f"the real run stops, the preview doesn't say so:\n{real[-900:]}"
    named = r"(are|a submission) already posted, so"  # grader_push.note_already_posted
    if re.search(named, real):
        assert re.search(named, preview), "who sees it at once is said only after the yes"


@pytest.mark.parametrize("flags, grades", [
    ([], {501: 10.0, 502: 10.0, 503: 3.0, 504: None, 505: None}),
    (["--zero-if-not-submitted"], {501: 10.0, 502: 10.0, 503: 3.0, 504: 0.0, 505: None}),
    (["--replace-grades"], {501: 10.0, 502: 10.0, 503: 10.0, 504: None, 505: None}),
    (["--leave-out", "501"], {501: None, 502: 10.0, 503: 3.0, 504: None, 505: None})])
def test_each_option_of_grading_by_completion_reaches_canvas(flags, grades, start, monkeypatch, capsys):
    def work(canvas):
        canvas.subs[503].update(grade="3", score=3.0, entered_grade="3", entered_score=3.0, workflow_state="graded")
        for u, due in ((504, "2026-01-01T00:00:00Z"), (505, "2099-01-01T00:00:00Z")):
            canvas.subs[u].update(submitted_at=None, workflow_state="unsubmitted", cached_due_date=due)
    canvas, module, args = start("run", "grader_completion.py", work)
    code, out = _run(monkeypatch, capsys, module, [*args, *flags])
    assert code == 0 and canvas.state()["grades"] == grades, out


def test_a_field_the_reader_drops_is_an_error_not_an_empty_value(start):
    start("reader", "grader_completion.py", lambda c: None)
    import grader_push as gp
    sub = gp.fetch_submissions(URL, "1", {}, "77")[0]
    assert sub.get("cached_due_date") is None
    with pytest.raises(KeyError, match="doesn't keep 'missing'"):
        sub.get("missing")

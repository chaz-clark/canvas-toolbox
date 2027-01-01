"""The sandbox test-item tools name their course, list what a run would do, and fail when it
failed (#1194). No network: `requests` is a stand-in Canvas."""
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))

import new_quiz_crud_probe as probe  # noqa: E402
import sandbox_new_quiz_fixtures as quizzes  # noqa: E402
import sandbox_rubric_fixtures as rubrics  # noqa: E402

OURS = f"{probe.PREFIX} matrix 20270101T000000Z"


class Answer:
    def __init__(self, data, status=200, then=""):
        self.data, self.status_code, self.text = data, status, "no"
        self.links = {"next": {"url": then}} if then else {}
        self.headers = {}

    def json(self):
        return self.data


class Canvas:
    """Answers GETs by the end of the address (without ?...); records the rest."""
    RequestException = probe.requests.RequestException

    def __init__(self, gets, refuse=()):
        self.gets, self.refuse, self.sent = gets, refuse, []

    def get(self, url, **_):
        for end, data in self.gets.items():
            if url.split("?")[0].endswith(end) or url == end:
                return data if isinstance(data, Answer) else Answer(data)
        return Answer(None, 500)

    def _change(self, method, url, **kw):
        self.sent.append((method, url))
        if any(part in url for part in self.refuse):
            return Answer(None, 500)
        return Answer({"id": len(self.sent), "published": True, "entry": {"title": "Q"}})

    def post(self, url, **kw):
        return self._change("POST", url, **kw)

    def put(self, url, **kw):
        return self._change("PUT", url, **kw)

    def delete(self, url, **kw):
        return self._change("DELETE", url, **kw)


@pytest.fixture
def run(monkeypatch):
    checked = []
    monkeypatch.setattr("canvas_course_guard.enforce", lambda *a, **k: checked.append(
        (k.get("course_id") or a[2], k["mode"])))

    def go(tool, canvas, *args):
        for module in (probe, quizzes, rubrics):
            monkeypatch.setattr(module, "requests", canvas)
            for name in ("BASE_URL", "CANVAS_BASE_URL"):
                monkeypatch.setattr(module, name, "https://c.example", raising=False)
            for name in ("TOKEN", "CANVAS_API_TOKEN"):
                monkeypatch.setattr(module, name, "t", raising=False)
        monkeypatch.setattr(sys, "argv", ["tool", "--course-id", "42", *args])
        try:
            return tool.main() or 0
        except SystemExit as stop:
            return stop.code or 0
    go.checked = checked
    return go


def _lines(out):
    return [x.strip() for x in out.splitlines() if x.strip().startswith(("CREATE", "UPDATE", "DELETE", "SKIP"))]


def test_the_probe_lists_each_step_and_changes_nothing(run, capsys):
    canvas = Canvas({})
    assert run(probe, canvas) == 0
    out = capsys.readouterr().out
    assert [x.split()[0] for x in _lines(out)] == ["CREATE", "CREATE", "UPDATE", "UPDATE", "DELETE", "DELETE"]
    assert "course 42" in out and canvas.sent == [] and run.checked == [("42", "preview")]


@pytest.mark.parametrize("refuse, code", [((), 0), (("/items/2",), 1), (("/quizzes/1",), 1)])
def test_a_probe_that_leaves_something_behind_fails(monkeypatch, refuse, code):
    """Every step works; only the cleanup is refused."""
    class Working(Canvas):
        def _change(self, method, url, **kw):
            self.sent.append((method, url))
            if method == "DELETE" and url.endswith(self.refuse):
                return Answer(None, 500)
            if "items" in url:
                return Answer({"id": 2, "entry": {"title": "Probe question — updated"}})
            self.title = (kw.get("data") or {}).get("quiz[title]")
            self.gets["/quizzes/1"] = {"id": 1, "title": self.title}
            return Answer({"id": 1, "title": self.title})

        def patch(self, url, **kw):
            return self._change("PATCH", url, **kw)
    monkeypatch.setattr(probe, "requests", Working({"/items/2": {"id": 2}}, refuse=refuse))
    assert probe.run_probe("42") == code


def test_the_probe_runs_in_the_course_it_was_given(run, monkeypatch):
    ran = []
    monkeypatch.setattr(probe, "run_probe", lambda course: ran.append(course) or 0)
    assert run(probe, Canvas({}), "--apply", "--yes") == 0
    assert ran == ["42"] and run.checked == [("42", "write")]


def test_seeding_lists_the_quiz_and_every_question(run, capsys):
    canvas = Canvas({"/quizzes": [{"id": 1, "title": "Chapter 1"}]})
    assert run(quizzes, canvas) == 0
    assert len(_lines(capsys.readouterr().out)) == 1 + len(quizzes._fixtures())
    assert canvas.sent == [] and run.checked == [("42", "preview")]
    assert run(quizzes, canvas, "--apply", "--yes") == 0
    assert len(canvas.sent) == 1 + len(quizzes._fixtures()) and all("/courses/42/" in url for _, url in canvas.sent)


@pytest.mark.parametrize("there, code", [(12, 0), (5, 1)])
@pytest.mark.parametrize("go", [(), ("--apply", "--yes")])
def test_a_second_run_makes_no_second_quiz(run, capsys, there, code, go):
    """The quiz is on the list's second page; a run that was cut off left it incomplete."""
    canvas = Canvas({"https://c.example/p2": [{"id": 7, "title": OURS}],
                     "/quizzes": Answer([{"id": 1, "title": "Chapter 1"}], then="https://c.example/p2"),
                     "/7/items": [{"id": n} for n in range(there)]})
    assert run(quizzes, canvas, *go) == code
    out = capsys.readouterr().out
    assert f"{there} of 12 questions" in out and "quiz 7" in out and canvas.sent == []


def test_an_unread_quiz_list_stops_seeding(run):
    canvas = Canvas({})
    assert run(quizzes, canvas, "--apply", "--yes") == 1 and canvas.sent == []


def test_teardown_lists_then_deletes_the_quiz_and_its_questions(run, capsys):
    canvas = Canvas({"/quizzes/7": {"id": 7, "title": OURS}, "/7/items": [{"id": 70, "entry": {"title": "Essay"}}]})
    assert run(quizzes, canvas, "--teardown", "--quiz-id", "7") == 0
    assert _lines(capsys.readouterr().out) == ["DELETE question Essay", f"DELETE quiz {OURS}"] and canvas.sent == []
    assert run(quizzes, canvas, "--teardown", "--quiz-id", "7", "--apply", "--yes") == 0
    assert [url.split("/quizzes")[1] for _, url in canvas.sent] == ["/7/items/70", "/7"]


@pytest.mark.parametrize("what", ["--teardown", "--publish"])
@pytest.mark.parametrize("go", [(), ("--apply", "--yes")])
def test_a_quiz_that_isnt_the_fixture_is_left_alone(run, capsys, what, go):
    canvas = Canvas({"/quizzes/8": {"id": 8, "title": "Midterm"}, "/8/items": []})
    assert run(quizzes, canvas, what, "--quiz-id", "8", *go) == 1
    assert "isn't a fixture" in capsys.readouterr().err and canvas.sent == []


def _assignments(*extra, rubric=True):
    return [{"id": n, "name": rubrics.full_title(fx), **({"rubric": [1]} if fx["rubric"] and rubric else {})}
            for n, fx in enumerate(rubrics.FIXTURES, 1)] + list(extra)


def test_a_refused_rubric_fails_the_run_and_the_next_one(run, capsys):
    canvas = Canvas({"/assignments": []}, refuse=["/rubrics"])
    assert run(rubrics, canvas, "--apply") == 1
    left = Canvas({"/assignments": _assignments(rubric=False)})
    assert run(rubrics, left, "--apply") == 1 and left.sent == []
    assert "it has no rubric" in capsys.readouterr().out
    assert run(rubrics, left) == 0 and "INCOMPLETE" in capsys.readouterr().out


def test_every_fixture_there_is_success(run):
    canvas = Canvas({"/assignments": _assignments()})
    assert run(rubrics, canvas, "--apply") == 0 and canvas.sent == []


@pytest.mark.parametrize("args", [(), ("--apply",), ("--teardown",), ("--teardown", "--plan")])
def test_an_unread_assignment_list_isnt_an_empty_one(run, capsys, args):
    canvas = Canvas({})
    assert run(rubrics, canvas, *args) == 1 and canvas.sent == []
    said = capsys.readouterr()
    assert "couldn't be read" in said.err and "CREATE" not in said.out


def test_teardown_deletes_its_own_titles_only_and_lists_them_first(run, capsys):
    own = {"id": 99, "name": f"{rubrics.FIXTURE_PREFIX} my own example"}
    twice = {"id": 50, "name": rubrics.full_title(rubrics.FIXTURES[0])}
    canvas = Canvas({"/assignments": _assignments(own, twice)})
    assert run(rubrics, canvas, "--teardown", "--plan") == 0
    lines = _lines(capsys.readouterr().out)
    assert len(lines) == 10 and not any("my own" in x for x in lines)
    assert canvas.sent == [] and run.checked == [("42", "preview")]
    assert run(rubrics, canvas, "--teardown") == 0
    ids = {url.rsplit("/", 1)[1] for _, url in canvas.sent}
    assert len(ids) == 10 and "99" not in ids and "50" in ids


def test_a_refused_delete_fails_the_run(run):
    assert run(rubrics, Canvas({"/assignments": _assignments()}, refuse=["/assignments/3"]), "--teardown") == 1


def test_plan_and_apply_together_change_nothing(run, capsys):
    canvas = Canvas({"/assignments": []})
    assert run(rubrics, canvas, "--plan", "--apply") == 2
    assert "not both" in capsys.readouterr().err and canvas.sent == []

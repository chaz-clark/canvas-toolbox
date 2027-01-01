"""The connection drops at every request, one at a time, in the tools that send grades or
comments and in the course copy tool.

test_dropped_connections.py drops chosen requests; the reviews of 3.2.26 found bugs at ones it
didn't choose (reads between two changes). Here each tool runs whole, against a fake Canvas that
keeps what it's sent, once for every request it makes. Fake data only.
"""
import copy
import json
import re
import sys
import time
from pathlib import Path

import pytest
import requests

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
import _canvas_retry as cr  # noqa: E402

LOST = requests.exceptions.ReadTimeout("no reply (fake)")  # Canvas has it
DOWN = requests.exceptions.ConnectionError("NewConnectionError: Failed to establish (fake)")
USERS = (501, 502, 503, 504, 505)
URL = "https://canvas.invalid"
# Which requests after the first lost one fail too: none, that one's retries, or all the rest.
MODES = {"one lost reply": 0, "a short outage": 3, "gone for good": 10_000}


class _R:
    def __init__(self, body=None, status=200):
        self.status_code, self.body, self.text = status, body, json.dumps(body)
        self.ok, self.headers, self.links = status < 400, {}, {}
        self.content = self.text.encode()

    def json(self):
        return copy.deepcopy(self.body)

    def raise_for_status(self):
        if not self.ok:
            raise requests.HTTPError(f"HTTP {self.status_code}", response=self)


class FakeCanvas:
    """Course 1: assignment 77 (quiz 7) and five students; course 2: what the copy tool sends to."""

    def __init__(self):
        self.n, self.fail_at, self.more, self.unknown = 0, None, 0, []
        self.subs = {u: {"user_id": u, "id": u, "assignment_id": 77, "grade": None, "score": None,
                         "entered_grade": None, "entered_score": None, "workflow_state": "submitted",
                         "submitted_at": "2026-12-01T00:00:00Z", "graded_at": None, "attempt": 1,
                         "submission_comments": [], "posted_at": None, "late": False} for u in USERS}
        self.assignment = {"id": 77, "name": "Fake lab", "points_possible": 10, "grading_type": "points",
                           "submission_types": ["online_upload"], "post_manually": True, "published": True}
        self.sticky = False  # a grade's first send leaves the submission waiting (#226)
        self.quiz_subs: list = []
        self.questions: list = []
        self.course2: dict = {}
        self.modules: list = []

    def state(self):
        """What a student or an instructor would see."""
        return {"grades": {u: s["score"] for u, s in self.subs.items()},
                "comments": {u: [c["comment"] for c in s["submission_comments"]] for u, s in self.subs.items()},
                "stuck": [] if self.sticky else self.stuck(),
                "manual": self.assignment["post_manually"], "posted": self.assignment.get("posted", False),
                "quiz": {q["user_id"]: q["workflow_state"] for q in self.quiz_subs},
                "course2": copy.deepcopy(self.course2)}

    def stuck(self):
        return [u for u, s in self.subs.items() if s["score"] is not None and s["workflow_state"] != "graded"]

    def call(self, method, url, **kw):
        n, self.n = self.n, self.n + 1
        if self.fail_at is not None and self.fail_at < n <= self.fail_at + self.more:
            raise DOWN
        path = url.removeprefix(URL).removeprefix("/api/v1").split("?")[0]
        answer = self.get(path, kw) if method == "GET" else self.change(method, path, kw)
        if n == self.fail_at:
            raise LOST
        return answer

    def get(self, path, kw):
        params = dict(kw.get("params") or {})
        if int(params.get("page", 1)) > 1:
            return _R([])  # everything fits on one page
        if m := re.fullmatch(r"/courses/1/assignments/77/submissions/(\d+)", path):
            s = self.subs[int(m[1])]
            return _R({**s, "submission_history": [{"attempt": 1, "id": 1, "submission_data": s.get("answers")}]})
        table = {
            "/courses/1": {"id": 1, "name": "Fake course", "total_students": 5, "blueprint": False},
            "/courses/2": {"id": 2, "name": "Fake Master", "total_students": 0, "blueprint": False},
            "/courses/1/assignments": [self.assignment], "/courses/1/assignments/77": self.assignment,
            "/courses/1/assignments/77/submissions": list(self.subs.values()),
            "/courses/1/enrollments": [{"user_id": u, "enrollment_state": "active", "type": "StudentEnrollment",
                                        "user": {"id": u, "name": f"Fake {u}"}} for u in USERS],
            "/courses/1/users": [{"id": u, "name": f"Fake {u}"} for u in USERS],
            "/courses/1/blueprint_subscriptions": [], "/courses/2/blueprint_subscriptions": [],
            "/courses/1/student_view_student": {"id": 599},
            "/courses/1/late_policy": {"late_policy": {}},
            "/api/quiz/v1/courses/1/quizzes/77/items": [{"entry_type": "Item", "points_possible": 0,
                                                         "entry": {"interaction_type_slug": "essay"}}],
            "/courses/1/quizzes/7": {"id": 7, "assignment_id": 77}, "/courses/1/quizzes/7/questions": self.questions,
            "/courses/1/quizzes/7/submissions": {"quiz_submissions": self.quiz_subs},
            "/courses/2/modules": self.modules, "/courses/2/pages": self.course2.get("pages", []),
        }
        if path in table:
            return _R(table[path])
        if m := re.fullmatch(r"/courses/2/modules/(\d+)(/items)?", path):
            mod = next(x for x in self.modules if x["id"] == int(m[1]))
            return _R(mod["items"] if m[2] else mod)
        if re.fullmatch(r"/courses/2/(assignments|quizzes)/\d+", path):
            return _R({"id": 1, "only_visible_to_overrides": False})
        self.unknown.append(path)
        return _R({"errors": "unknown to the fake"}, 404)

    def change(self, method, path, kw):
        data = kw.get("data") or {}
        if path == "/api/graphql":
            ask, v = kw["json"]["query"], kw["json"]["variables"]
            if "setAssignmentPostPolicy" in ask:
                self.assignment["post_manually"] = v["m"]
                return _R({"data": {"setAssignmentPostPolicy": {"postPolicy": {"postManually": v["m"]}}}})
            self.assignment["posted"] = True
            return _R({"data": {"postAssignmentGrades": {"progress": {"_id": 1, "state": "queued"}}}})
        if m := re.fullmatch(r"/courses/1/assignments/77/submissions/(\d+)/comments/(\d+)", path):
            s = self.subs[int(m[1])]
            if not any(c["id"] == int(m[2]) for c in s["submission_comments"]):
                return _R({"errors": "not found"}, 404)
            s["submission_comments"] = [c for c in s["submission_comments"] if c["id"] != int(m[2])]
            return _R({})
        if "submission" in (kw.get("json") or {}):  # the New Quiz path sends JSON
            data = {"submission[posted_grade]": kw["json"]["submission"]["posted_grade"]}
        if m := re.fullmatch(r"/courses/1/assignments/77/submissions/(\d+)", path):
            s = self.subs[int(m[1])]
            if "submission[posted_grade]" in data:
                g = data["submission[posted_grade]"]
                again = s["score"] == float(g)
                s.update(grade=f"{float(g):g}", score=float(g), entered_grade=f"{float(g):g}", entered_score=float(g),
                         workflow_state="submitted" if self.sticky and not again else "graded", graded_at="2026-12-02T00:00:00Z")
            if data.get("comment[text_comment]"):
                s["submission_comments"].append({"id": self.n + 9000, "comment": data["comment[text_comment]"],
                                                 "attempt": 1, "author_id": 1})
            return _R(copy.deepcopy(s))
        if m := re.fullmatch(r"/courses/1/quizzes/7/submissions/(\d+)", path):
            q = next(x for x in self.quiz_subs if x["id"] == int(m[1]))
            q["workflow_state"] = "complete"
            s = self.subs[q["user_id"]]
            if s.get("answers"):
                for qid, given in kw["json"]["quiz_submissions"][0]["questions"].items():
                    next(a for a in s["answers"] if a["question_id"] == int(qid)).update(
                        points=given["score"], correct="defined")
                total = sum(a["points"] for a in s["answers"])
                q.update(score=total, kept_score=total)
                s.update(grade=f"{total:g}", score=total, entered_score=total, workflow_state="graded")
            return _R({"quiz_submissions": [q]})
        if path.startswith("/courses/2"):
            return self.change_course2(method, path, kw)
        self.unknown.append(f"{method} {path}")
        return _R({"errors": "unknown to the fake"}, 404)

    def change_course2(self, method, path, kw):
        body = kw.get("json") or kw.get("data")
        if path == "/courses/2/pages" and method == "POST":
            page = {"url": "new-page", "title": body["wiki_page"]["title"]}
            self.course2.setdefault("pages", []).append(page)
            self.course2.setdefault("set", {})["/courses/2/pages/new-page"] = {
                "wiki_page": {k: v for k, v in body["wiki_page"].items() if k != "title"}}
            return _R(page)
        if m := re.fullmatch(r"/courses/2/modules/(\d+)/items", path):
            mod = next(x for x in self.modules if x["id"] == int(m[1]))
            mod["items"].append({"id": 900 + len(mod["items"]), "type": "Page", **body["module_item"]})
            self.course2.setdefault("linked", []).append(body["module_item"]["page_url"])
            return _R({})
        if m := re.fullmatch(r"/courses/2/modules/(\d+)", path):
            mod = next(x for x in self.modules if x["id"] == int(m[1]))
            if "module[published]" in body:
                mod["published"] = str(body["module[published]"]).lower() == "true"
        self.course2.setdefault("set", {}).setdefault(path, {}).update(json.loads(json.dumps(body)))
        return _R({"id": 1})


# --- how each tool is run -------------------------------------------------

def _feedback(folder: Path, name: str, u: int, heading: str) -> None:
    (folder / "feedback").mkdir(parents=True, exist_ok=True)
    (folder / "feedback" / name).write_text(f"# {u}\n\n## {heading}\n\nFake note {u}.\n")


def _push(canvas, tmp, mp):
    import grader_push as gp
    mp.setattr(gp, "resolve_challenge_dir", lambda d, **k: Path(d))
    folder = tmp / "grading" / "lab"
    rows = ["key,submission_file,final_grade,recommended_score,feedback_file"]
    for i, u in enumerate(USERS):
        _feedback(folder, f"FK-00000{i}.md", u, "Comment to student")
        rows.append(f"FK-00000{i},fake_{u}_1_lab.txt,8,,feedback/FK-00000{i}.md")
    (folder / ".review.csv").write_text("\n".join(rows) + "\n")
    (folder / ".reviewed").write_text("reviewed\n")
    return gp, ["--challenge-dir", str(folder), "--assignment-id", "77", "--prefix", "FK", "--update", "--yes",
                "--allow-enrolled"]


def _push_and_post(canvas, tmp, mp):
    module, args = _push(canvas, tmp, mp)
    return module, [*args, "--post"]


def _push_and_fix(canvas, tmp, mp):
    canvas.sticky = True
    module, args = _push(canvas, tmp, mp)
    return module, [*args, "--auto-fix-workflow"]


def _push_from_automatic(canvas, tmp, mp):
    canvas.assignment["post_manually"] = False  # so the run makes the review hold itself
    return _push(canvas, tmp, mp)


def _push_roster(canvas, tmp, mp):
    module, args = _push(canvas, tmp, mp)
    f = tmp / "notes.csv"
    f.write_text("user_id,comment\n" + "".join(f"{u},Fake note {u}\n" for u in USERS))
    return module, [*args, "--roster-csv", str(f)]


def _take_back(canvas, tmp, mp):
    module, args = _push(canvas, tmp, mp)
    log = tmp / "grading" / "lab" / ".push_log.md"
    for i, u in enumerate(USERS):
        canvas.subs[u]["submission_comments"].append({"id": u + 100, "comment": f"Fake old {u}", "attempt": 1})
        with log.open("a") as f:
            f.write(f"- FK-00000{i}: comment {u + 100} updated on assignment 77\n")
    (log.parent / ".keymap.json").write_text(json.dumps(
        {"map": {f"FK-00000{i}": f"fake_{u}_1_lab.txt" for i, u in enumerate(USERS)}}))
    return module, [*args, "--retract"]


def _push_comments(canvas, tmp, mp):
    import grader_push_comments as gpc
    mp.setattr(gpc, "resolve_challenge_dir", lambda d, **k: Path(d))
    task = tmp / "grading" / "lab"
    for u in USERS:
        (task / "feedback" / "_pass1").mkdir(parents=True, exist_ok=True)
        (task / "feedback" / "_pass1" / f"uid-{u}.md").write_text(
            f"# fake\n\n## Suggested Canvas Comment\n\n> Fake note {u}.\n")
    return gpc, ["--task-dir", str(task), "--assignment-id", "77", "--update", "--yes", "--allow-enrolled"]


def _csv(tmp, column, value):
    f = tmp / "rows.csv"
    f.write_text(f"user_id,{column}\n" + "".join(f"{u},{value(u)}\n" for u in USERS))
    return ["--csv", str(f), "--assignment-id", "77", "--update", "--yes", "--allow-enrolled"]


def _letters(canvas, tmp, mp):
    import grader_letter_comments as m
    return m, _csv(tmp, "comment", lambda u: f"Fake note {u}")


def _standing(canvas, tmp, mp):
    import grader_standing as m
    return m, _csv(tmp, "grade", lambda u: 8)


def _correct(canvas, tmp, mp):
    import grader_correct as m
    for s in canvas.subs.values():
        s.update(grade="5", score=5.0, entered_grade="5", entered_score=5.0, workflow_state="graded")
    f = tmp / "rows.csv"
    f.write_text("user_id,new_grade,note\n" + "".join(f"{u},8,Fake note {u}\n" for u in USERS))
    return m, ["--csv", str(f), "--assignment-id", "77", "--update", "--yes", "--allow-change",
               "--allow-enrolled", "--log", str(tmp / "log.md")]


def _correct_again(canvas, tmp, mp):
    module, args = _correct(canvas, tmp, mp)
    with (tmp / "log.md").open("w") as f:  # each has this tool's earlier note, which the new one replaces
        for u in USERS:
            canvas.subs[u]["submission_comments"].append({"id": u + 100, "comment": f"Fake old {u}", "attempt": 1})
            f.write(f"- user-{u}: comment {u + 100} updated on assignment 77\n")
    return module, args


def _audit_late(canvas, tmp, mp):
    for s in canvas.subs.values():
        s["late"] = True
    return _audit(canvas, tmp, mp)


def _audit(canvas, tmp, mp):
    import grader_audit_workflow as m
    for s in canvas.subs.values():
        s.update(grade="8", score=8.0, entered_grade="8", entered_score=8.0)
    return m, ["--assignment-id", "77", "--fix", "--yes", "--allow-enrolled"]


def _quiz(canvas, tmp, mp):
    import grader_quiz_clear_pending as m
    canvas.questions[:] = [{"id": 5, "question_type": "essay_question", "points_possible": 0}]
    canvas.quiz_subs[:] = [{"id": u + 100, "user_id": u, "attempt": 1, "workflow_state": "pending_review"} for u in USERS]
    return m, ["--quiz-id", "7", "--apply", "--allow-enrolled"]


def _quiz_scores(canvas, tmp, mp):
    import grader_quiz_scores as m
    canvas.questions[:] = [{"id": 5, "position": 1, "question_name": "Question 1", "points_possible": 1},
                           {"id": 6, "position": 2, "question_name": "Question 2", "points_possible": 2}]
    canvas.quiz_subs[:] = [{"id": u + 100, "user_id": u, "attempt": 1, "workflow_state": "pending_review",
                            "score": 1.0, "kept_score": 1.0} for u in USERS]
    for s in canvas.subs.values():
        s.update(grade="1", score=1.0, entered_score=1.0, workflow_state="pending_review", answers=[
            {"question_id": 5, "points": 1.0, "correct": True}, {"question_id": 6, "points": 0.0, "correct": "undefined"}])
    f = tmp / "scores.csv"
    f.write_text("user_id,Q1,Q2\n" + "".join(f"{u},0.5,1.25\n" for u in USERS))
    return m, ["--quiz-id", "7", "--csv", str(f), "--update", "--yes", "--allow-enrolled"]


def _completion(canvas, tmp, mp):
    import grader_completion as m
    return m, ["--assignment-id", "77", "--update", "--yes", "--allow-enrolled"]


def _new_quiz(canvas, tmp, mp):
    import grader_quiz_clear_pending as m
    canvas.assignment.update(submission_types=["external_tool"], external_tool_tag_attributes={
        "url": "https://fake.quiz-lti.invalid/lti/launch"})
    for s in canvas.subs.values():
        s.update(grade="8", score=8.0, entered_grade="8", entered_score=8.0, workflow_state="pending_review", late=True)
    return m, ["--assignment-id", "77", "--apply", "--allow-enrolled"]


def _mirror(canvas, tmp, mp):
    import course_mirror as m
    for k, v in (("BASE", URL), ("SOURCE_ID", "1"), ("TARGET_ID", "2"), ("COURSE_DIR", tmp / "canvas-copy")):
        mp.setattr(m, k, v)
    week = tmp / "canvas-copy" / "week-1"
    week.mkdir(parents=True, exist_ok=True)
    (week / "hw.json").write_text(json.dumps({"description": "x", "points_possible": 1, "published": True}))
    (week / "quiz.json").write_text(json.dumps({"description": "x"}))
    (week / "read.html").write_text("<p>Fake</p>")
    (week / "new.html").write_text("<p>Fake new</p>")
    (week / "_module.json").write_text(json.dumps({"title": "Week 1", "position": 1, "published": True, "items": [
        {"title": "HW", "type": "Assignment", "published": True, "position": 2}]}))
    w = "canvas-copy/week-1"
    files = {f"{w}/hw.json": {"title": "HW", "type": "Assignment"}, f"{w}/quiz.json": {"title": "Quiz", "type": "Quiz"},
             f"{w}/read.html": {"title": "Read", "type": "Page"},
             f"{w}/new.html": {"title": "New page", "type": "Page", "module_slug": "week-1"}}
    maps = {f"{w}/hw.json": {"target_canvas_id": 11}, f"{w}/quiz.json": {"target_canvas_id": 12},
            f"{w}/read.html": {"target_page_url": "read"}}
    for path, data in ((m.MASTER_INDEX, {"files": files}), (m.MIRROR_INDEX, {"target_course_id": "2", "mappings": maps})):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(json.dumps(data))
    canvas.modules[:] = [{"id": 20, "name": "Week 1", "published": False, "items": [
        {"id": 31, "title": "HW", "type": "Assignment", "published": False, "position": 1}]}]
    return m, ["--update", "--allow-enrolled"]


RUNS = {"grader_push.py": _push, "grader_push_comments.py": _push_comments, "grader_letter_comments.py": _letters,
        "grader_standing.py": _standing, "grader_correct.py": _correct, "grader_audit_workflow.py": _audit,
        "grader_quiz_scores.py": _quiz_scores, "grader_completion.py": _completion,
        "grader_quiz_clear_pending.py": _quiz, "course_mirror.py": _mirror,
        # The same tools, sending in their other ways (not here: rubric marks, group grades, blank answers)
        "grader_push.py --post": _push_and_post, "grader_push.py --auto-fix-workflow": _push_and_fix,
        "grader_push.py making the hold": _push_from_automatic, "grader_push.py --roster-csv": _push_roster,
        "grader_push.py --retract": _take_back, "grader_correct.py replacing a note": _correct_again,
        "grader_audit_workflow.py late work": _audit_late, "grader_quiz_clear_pending.py New Quiz": _new_quiz}


def test_every_tool_that_sends_grades_or_comments_is_here():
    from package_validate import CONSTITUTIONAL_WRITERS
    assert {Path(w).name for w in CONSTITUTIONAL_WRITERS} | {"course_mirror.py"} == {r.split()[0] for r in RUNS}


def _run(mp, capsys, module, args):
    mp.setattr(sys, "argv", [module.__name__ + ".py", *args])
    cr._unanswered["in_a_row"] = 0
    cr.WRITES.update(dict.fromkeys(cr.WRITES, 0))
    try:
        code = module.main()
    except SystemExit as e:
        code = e.code
    except Exception as e:  # noqa: BLE001 — a crash is what this looks for
        code = f"crashed: {type(e).__name__}"
    out = capsys.readouterr()
    return code or 0, out.out + out.err


# A second run doesn't finish these, by design; the first says what to do instead. Posting grades is
# done in the Gradebook, and a correction that landed isn't sent again, so its earlier note stays.
NOT_FINISHED_BY_ANOTHER_RUN = {"grader_push.py --post", "grader_correct.py replacing a note"}


def _student(state, u):
    return state["grades"][u], state["comments"][u], u in state["stuck"], state["quiz"].get(u)


def _wrong(code, out, before, clean, now, still_stuck):
    """What this run got wrong, in words; empty when it told the truth."""
    if now != before and {**now, "manual": before["manual"]} == before:  # only the posting policy changed
        if not re.search(r"(?i)grade posting policy|manual posting", out):
            yield "left the assignment on manual posting without saying so"
        now = before
    if isinstance(code, str) and code.startswith("crashed"):
        yield code
    if code == 0 and now != clean:
        yield "said it worked, but Canvas doesn't have everything"
    if any(len(set(c)) < len(c) for c in now["comments"].values()):
        yield "a comment was sent twice"
    if now != before and re.search(r"Nothing (was )?(sent|changed|written)(?! to it)|no grade was sent", out):
        yield "said nothing was sent, but something was"
    if m := re.search(r"existing grade again for (\d+)/", out):
        if int(m[1]) > len(USERS) - still_stuck:
            yield "said more grades were sent again than were"
    for i, u in enumerate(USERS):
        had, has, should = _student(before, u), _student(now, u), _student(clean, u)
        lines = [x for x in out.splitlines() if str(u) in x or f"FK-00000{i}" in x]
        if has != should and now != before and "Canvas couldn't be read" not in out and not any(
                re.search(r"Not done|Unsure|Not tried|⛔|left alone|lost for|still|not sent|waiting|may be there", x) for x in lines):
            yield f"{u} isn't accounted for"
        if has != should and any(re.search(r"(commented|updated|corrected|cleared) (Canvas )?user|✓|  sent FK|chars sent|retracted", x) for x in lines):
            yield f"{u} was called done"
        if has != had and any(re.search(r"Not done|Not tried|couldn't be reached", x) for x in lines):
            yield f"{u} was called not done"


@pytest.mark.parametrize("tool", RUNS)
def test_a_drop_at_any_request_is_told_as_it_is(tool, tmp_path, monkeypatch, capsys):
    for k, v in (("CANVAS_API_TOKEN", "fake"), ("CANVAS_BASE_URL", URL), ("CANVAS_COURSE_ID", "1"),
                 ("MASTER_COURSE_ID", "2")):
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(time, "sleep", lambda s: None)
    here: dict = {}
    for m in ("get", "put", "post", "delete", "patch"):
        monkeypatch.setattr(requests, m, lambda url, _m=m.upper(), **kw: here["canvas"].call(_m, url, **kw))
    monkeypatch.setattr(requests, "request", lambda method, url, **kw: here["canvas"].call(method.upper(), url, **kw))

    def start(name):
        folder = tmp_path / name
        folder.mkdir()
        monkeypatch.chdir(folder)
        canvas = here["canvas"] = FakeCanvas()
        module, args = RUNS[tool](canvas, folder, monkeypatch)
        return canvas, module, args

    canvas, module, args = start("clean")
    before = canvas.state()
    code, out = _run(monkeypatch, capsys, module, args)
    clean, steps = canvas.state(), canvas.n
    assert code == 0 and clean != before and not canvas.unknown, (code, canvas.unknown, out[-1500:])

    problems: dict = {}
    for mode, more in MODES.items():
        for at in range(steps):
            canvas, module, args = start(f"{more}-{at}")
            canvas.fail_at, canvas.more = at, more
            code, out = _run(monkeypatch, capsys, module, args)
            found = list(_wrong(code, out, before, clean, canvas.state(), len(canvas.stuck())))
            canvas.fail_at = None
            _run(monkeypatch, capsys, module, args)  # the instructor runs it again
            after = canvas.state()
            if any(len(set(c)) < len(c) for c in after["comments"].values()):
                found.append("running it again sent a comment twice")
            elif after != clean and tool not in NOT_FINISHED_BY_ANOTHER_RUN:
                found.append("running it again didn't finish the work")
            for f in found:
                problems.setdefault(f, []).append((mode, at))
                here.setdefault("example", {}).setdefault(f, out[-900:])
    assert not problems, "\n\n".join(f"{f}: {w}\n{here['example'][f]}" for f, w in problems.items())

"""Tests: previews that say what the instructor needs before a yes (3.2.24): a student who
isn't in the course (#1098), what extra quiz time they already have (#1085), the rows a grade
update leaves out (#1099), and a correction that would reach a whole group (#953). Fake data."""
import json
import re
import sys
from pathlib import Path

import pytest
import requests

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import _canvas_retry as cr  # noqa: E402
import _student_here as sh  # noqa: E402
import apply_sas_accommodations as sas  # noqa: E402
import grade_guardian as gg  # noqa: E402
import grader_correct as gc  # noqa: E402
import grader_push as gp  # noqa: E402
import student_quiz_time_extension as sqt  # noqa: E402


class _R:
    def __init__(self, body=None, status=200):
        self.status_code, self._b, self.links, self.headers, self.text = status, body, {}, {}, "x"

    def json(self):
        return self._b

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code), response=self)


@pytest.fixture(autouse=True)
def _course(monkeypatch, tmp_path):
    for k, v in (("CANVAS_API_TOKEN", "t"), ("CANVAS_BASE_URL", "https://c.test"),
                 ("CANVAS_COURSE_ID", "42")):
        monkeypatch.setenv(k, v)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cr.time, "sleep", lambda s: None)


# --- #1098 ---------------------------------------------------------------------------

@pytest.mark.parametrize("answer, said", [
    (_R([{"enrollment_state": "active"}]), None), (_R([{"enrollment_state": "invited"}]), None),
    (_R([]), "isn't a student in course 42"), (_R({}, 404), "isn't a student in course 42"),
    (_R([{"enrollment_state": "inactive"}]), "isn't an active one now (inactive)"),
    (_R({}, 403), "Couldn't check with Canvas")])
def test_a_student_who_isnt_here_is_said(monkeypatch, answer, said):
    monkeypatch.setattr(requests, "get", lambda *a, **k: answer)
    out = sh.not_here("https://c.test", "42", 900001, "t")
    assert (said in out) if said else out == ""
    assert ("Course Section" in out) == bool(said and "Couldn't" not in said)


def test_the_accommodation_letters_preview_names_them_by_code(monkeypatch, tmp_path):
    master = tmp_path / "m.csv"
    master.write_text("deid_code,user_id\nS-000001,900001\nS-000002,900002\n")
    monkeypatch.setattr(sas, "not_here", lambda b, c, uid, t: "not here" if uid == 900002 else "")
    assert sas.not_in_course(["S-000001", "S-000002"], master) == ["S-000002: not here"]
    assert "S-000009" in sas.not_in_course(["S-000009"], master)[0]


# --- #1085 ---------------------------------------------------------------------------

@pytest.fixture
def quizzes(monkeypatch, capsys):
    has = {1: {"extra_time": 15, "extra_attempts": 1}, 2: {}, 3: requests.ConnectionError("x")}
    posts = []

    def get(url, **k):
        m = re.search(r"/quizzes/(\d+)/submissions", url)
        if m:
            now = has[int(m[1])]
            if isinstance(now, Exception):
                raise now
            return _R({"quiz_submissions": [{"user_id": 900001, **now}] if now else []})
        if "/enrollments" in url:
            return _R([{"enrollment_state": "active"}])
        if "/api/quiz/v1" in url:
            return _R([{"id": 9, "title": "Fake new quiz", "quiz_settings": {}}])
        page = (k.get("params") or {}).get("page", 1)
        return _R([{"id": n, "title": f"Fake {n}", "time_limit": 30} for n in has] if page == 1 else [])
    monkeypatch.setattr(requests, "get", get)
    monkeypatch.setattr(requests, "post", lambda *a, **k: posts.append(a) or _R({}))
    monkeypatch.setattr(sqt, "_course_guard", lambda *a, **k: None)

    def go(*argv):
        monkeypatch.setattr(sys, "argv", ["x", "--user-id", "900001", *argv])
        code = sqt.main()
        assert posts == []
        out = capsys.readouterr()
        return code, out.out + out.err
    return go


def test_the_check_lists_every_quiz_and_what_it_cant_know(quizzes):
    code, out = quizzes("--check")
    assert code == 1  # one couldn't be read
    assert "quiz 1 (Fake 1): 15 extra min, 1 extra attempt(s)" in out
    assert "quiz 2 (Fake 2): nothing extra" in out
    assert "quiz 3 (Fake 3): couldn't be read from Canvas" in out
    assert "New Quiz 9 (Fake new quiz): Canvas can't be asked" in out and "Moderate page" in out
    assert "it isn't missing" in out


def test_the_preview_shows_what_they_have_next_to_what_it_gives(quizzes):
    _code, out = quizzes("--multiplier", "2", "--all-timed")
    assert "would give: 30 minutes becomes 60 (+30 min); has now: 15 extra min, 1 extra attempt(s)" in out
    assert "replaces what the student has" in out


@pytest.mark.parametrize("extra", [["--apply"], ["--multiplier", "2"], ["--extra-attempts", "1"]])
def test_the_check_never_gives_anything(quizzes, extra):
    assert quizzes("--check", "--quiz-id", "1", *extra)[0] == 2


def test_which_quizzes_is_still_required_to_give_time(quizzes):
    assert quizzes("--multiplier", "2")[0] == 2


# --- #1099 ---------------------------------------------------------------------------

def _sub(uid, **k):
    return {"user_id": uid, "id": uid + 10, "submitted_at": "2026-12-01T00:00:00Z",
            "workflow_state": "submitted", "grade": None, "score": None, **k}


def test_who_submitted_and_isnt_in_the_sheet():
    subs = [_sub(1), _sub(2), _sub(3, grade="4", workflow_state="graded"), _sub(4, submitted_at=None), _sub(5)]
    rows = [{"submission_file": "fake_1_11_lab.txt"}]
    assert gp.submitted_without_a_row(subs, rows, [], None, {1}) == [(2, "no_row"), (5, "no_row")]
    group = {"grade_group_students_individually": False,
             "user_to_group": {"1": {"member_user_ids": [1, 2]}, "2": {"member_user_ids": [1, 2]}}}
    assert gp.submitted_without_a_row(subs, rows, [], group, {1}) == [(5, "no_row")]
    assert gp.submitted_without_a_row(subs, rows, [], group, set()) == [(2, "group_not_sent"), (5, "no_row")]


@pytest.mark.parametrize("going, why, said", [
    ({"FK-1"}, {}, "group_member"), (set(), {"FK-1": "no_grade"}, "group_not_sent"),
    (set(), {}, "group_not_sent"), (set(), {"FK-1": "already_sent"}, "already_sent")])
def test_a_member_gets_the_groups_grade_only_when_one_is_going(going, why, said):
    assert gp.why_member_left_out("FK-1", why, going) == said


def test_the_left_out_list_is_by_reason_and_never_looks_like_a_row(capsys):
    gp.print_left_out([("FK-1", "no_grade"), ("user_id 5", "no_row"), ("FK-2", "no_grade")])
    out = capsys.readouterr().out
    assert "Left out: 3" in out and "- 2: The review sheet has no grade for this row. FK-1, FK-2" in out
    assert "user_id 5" in out and not re.search(r"^\s*\[", out, re.M)
    gp.print_left_out([])
    assert capsys.readouterr().out == ""


# --- #953 ----------------------------------------------------------------------------

@pytest.fixture
def group(monkeypatch, tmp_path, capsys):
    """Fake group 5: students 1, 2, 3 at grade 3; student 4 alone in group 6."""
    c = {"grades": {1: "3", 2: "3", 3: "3", 4: "3"}, "individually": False, "puts": [],
         "excused": set(), "fail": None, "switch_fails": False, "also": {}}
    monkeypatch.setattr(gc, "fetch_roster_index", lambda *a: ({str(n): n for n in c["grades"]}, None))
    monkeypatch.setattr(gc, "fetch_active_filter", lambda *a: (set(c["grades"]), {}, None))
    monkeypatch.setattr(gc, "fetch_submissions", lambda *a, **k: [
        {"user_id": u, "grade": g, "score": g and float(g), "excused": u in c["excused"]}
        for u, g in c["grades"].items()])
    monkeypatch.setattr(gc, "assignment_posts_manually", lambda *a: False)
    monkeypatch.setattr(gc, "guard_enforce", lambda *a, **k: None)
    monkeypatch.setattr(gc, "standing_push_decision", lambda *a: "go")
    monkeypatch.setattr(gc.gg, "read_groups", lambda *a: {
        **{u: {"group_id": 5, "member_user_ids": [1, 2, 3]} for u in (1, 2, 3)},
        4: {"group_id": 6, "member_user_ids": [4]}})
    monkeypatch.setattr(gc.time, "sleep", lambda s: None)
    monkeypatch.setattr(requests, "get", lambda *a, **k: _R({
        "name": "Fake team lab", "grading_type": "points", "points_possible": 4,
        "group_category_id": 8, "grade_group_students_individually": c["individually"]}))

    def put(url, data=None, json=None, **k):
        c["puts"].append(url.rsplit("/", 1)[-1])
        if json:
            if not c["switch_fails"]:
                c["individually"] = json["assignment"]["grade_group_students_individually"]
            return _R({})
        if c["fail"]:
            raise c["fail"]
        uid = int(url.rsplit("/", 1)[-1])
        for u in ([1, 2, 3] if uid < 4 and not c["individually"] else [uid]):
            if u not in c["excused"]:
                c["grades"][u] = data["submission[posted_grade]"]
        c["grades"].update(c["also"])
        return _R({"submission_comments": []})
    monkeypatch.setattr(requests, "put", put)

    def go(rows, *extra):
        f = tmp_path / "fix.csv"
        f.write_text("user_id,new_grade\n" + rows)
        csv = [] if "--back-to-group-grade" in extra else ["--csv", str(f)]
        monkeypatch.setattr(sys, "argv", ["x", *csv, "--assignment-id", "7", "--log",
                                          str(tmp_path / "log.md"), *extra])
        code = gc.main()
        out = capsys.readouterr()
        return code, out.out, out.err
    c["go"], c["log"] = go, tmp_path / "log.md"
    return c


SEND = ("--update", "--allow-change", "--yes")


@pytest.mark.parametrize("extra", [(), SEND])
def test_one_member_of_a_shared_grade_stops_and_offers_both(group, extra):
    code, out, err = group["go"]("1,3.3\n", *extra)
    assert code == 1 and group["puts"] == []
    assert "[UP   ] user 1: 3.0 -> 3.3" in out and "group 5 shares one grade: this reaches all 3 members (1, 2, 3)" in out
    assert "--whole-group" in err and "--grade-individually" in err


def test_the_whole_group_listed_with_one_grade_goes_through(group):
    code, out, _err = group["go"]("1,3.3\n2,3.3\n3,3.3\n", *SEND)
    assert code == 0 and group["puts"] == ["1", "2", "3"] and "No other grade" in out


def test_different_grades_for_one_group_stop(group):
    code, _out, err = group["go"]("1,3.3\n2,3\n3,3.3\n", *SEND)
    assert code == 1 and group["puts"] == [] and "gives its members different ones" in err


def test_the_whole_group_from_one_row(group):
    code, out, _err = group["go"]("1,3.3\n", "--whole-group")
    assert code == 0 and "also user 2: 3.0 -> 3.3" in out and group["puts"] == []
    code, out, _err = group["go"]("1,3.3\n", "--whole-group", *SEND)
    assert code == 0 and group["puts"] == ["1"] and "2 of 2 have the grade" in out
    assert "user-3: grade correction 3.0 → 3.3 (with group 5)" in group["log"].read_text()


def test_a_groupmates_different_grade_needs_allow_change_too(group):
    group["grades"].update({1: None, 2: "2"})
    code, _out, err = group["go"]("1,3.3\n", "--whole-group", "--update", "--yes")
    assert code == 1 and group["puts"] == [] and "--allow-change" in err


def test_an_excused_member_isnt_counted(group):
    group["excused"] = {3}
    code, out, _err = group["go"]("1,3.3\n", "--whole-group", *SEND)
    assert code == 0 and "all 2 members (1, 2)" in out and "user 3" not in out


def test_a_group_of_one_goes_through_as_before(group):
    code, out, _err = group["go"]("4,3.3\n", *SEND)
    assert code == 0 and group["puts"] == ["4"] and "shares one grade" not in out


def test_just_this_student_switches_first_and_changes_only_them(group):
    code, out, _err = group["go"]("1,3.3\n", "--grade-individually")
    assert code == 0 and "EVERY group on it (2)" in out and group["puts"] == []
    code, out, _err = group["go"]("1,3.3\n", "--grade-individually", *SEND)
    assert code == 0 and group["puts"] == ["7", "1"]
    assert group["grades"] == {1: "3.3", 2: "3", 3: "3", 4: "3"} and "--back-to-group-grade" in out


def test_no_grade_is_sent_when_the_switch_didnt_happen(group):
    group["switch_fails"] = True
    code, _out, err = group["go"]("1,3.3\n", "--grade-individually", *SEND)
    assert code == 1 and group["puts"] == ["7"] and "no grade was sent" in err


def test_a_correction_that_fails_after_the_switch_says_so(group):
    group["fail"] = requests.ConnectionError("x")
    code, out, err = group["go"]("1,3.3\n", "--grade-individually", *SEND)
    assert code == 1 and "Unsure user 1" in err
    assert "now grades each student individually" in out and "--back-to-group-grade" in out


def test_a_lost_reply_leaves_the_whole_group_unsure(group):
    real = requests.put

    def lost(*a, **k):
        real(*a, **k)
        raise requests.ConnectionError("x")
    requests.put = lost
    try:
        code, out, err = group["go"]("1,3.3\n", "--whole-group", "--json", *SEND)
    finally:
        requests.put = real
    assert code == 1 and {c["result"] for c in json.loads(out)["changes"]} == {"unsure"}
    assert "[1, 2, 3] have the new grade" in err and "wasn't being corrected" not in err


RUBRIC = [{"id": "c1", "description": "Clarity", "points": 4, "criterion_use_range": True,
           "ratings": [{"id": "r1", "description": "Clear", "points": 4},
                       {"id": "r2", "description": "Thin", "points": 0}]}]


def _reach(marks, whole, subs, rows=(1,)):
    plan = [{"uid": u, "grade": "3", "change": "same"} for u in rows]
    groups = {u: {"group_id": 5, "member_user_ids": [1, 2]} for u in (1, 2)}
    return plan, gc.gg.groups_reached(
        plan, groups, subs, gc._same_grade, gc.comparable_current, whole, marks,
        lambda f, s: bool(gc.marks_landed(f, s.get("rubric_assessment"), RUBRIC)))


def test_a_groupmates_different_marks_are_still_sent():
    subs = {u: {"score": 3, "rubric_assessment": {"c1": {"points": p}}} for u, p in ((1, 3), (2, 2))}
    marks = {1: {"fields": {"rubric_assessment[c1][points]": "3"}}}
    plan, (reached, stops) = _reach(marks, True, subs)
    assert plan[0]["change"] == "changed" and [m for m, _ in reached[0]["others"]] == [2] and stops == []
    subs[2]["rubric_assessment"]["c1"]["points"] = 3
    assert _reach(marks, True, subs)[1] == ([], [])


def test_another_grade_that_changed_is_said(group):
    group["also"] = {4: "1"}
    code, out, _err = group["go"]("1,3.3\n", "--grade-individually", *SEND)
    assert code == 1 and "The grade of user(s) [4] changed too" in out


def test_switching_back_sends_no_grade(group):
    group["individually"] = True
    assert group["go"]("", "--back-to-group-grade")[0] == 0 and group["puts"] == []
    assert group["go"]("", "--back-to-group-grade", *SEND)[0] == 0
    assert group["puts"] == ["7"] and group["individually"] is False


def test_the_warning_is_in_json(group):
    code, out, err = group["go"]("1,3.3\n", "--json")
    data = json.loads(out)
    assert code == 1 and data["kind"] == "change_refused" and data["reason"]["code"] == "group_shared_grade"
    assert data["groups"] == [{"group_id": 5, "user_ids": [1, 2, 3]}]
    assert data["changes"][0]["warnings"][0]["code"] == "group_shared_grade" and "shares one grade" in err
    data = json.loads(group["go"]("1,3.3\n", "--json", "--whole-group", *SEND)[1])
    assert [(c["id"], c["result"]) for c in data["changes"]] == [
        ("user-1", "done"), ("user-2", "done"), ("user-3", "done")]


@pytest.mark.parametrize("flag, says", [
    ("--grade-individually", "for every group on it, then change the grades of only the students"),
    ("--whole-group", "for every member of those students' groups"),
    ("--back-to-group-grade", "back to one grade per group, for every group on it")])
def test_the_approval_says_what_happens_to_the_groups(flag, says):
    cmd = f"uv run python lib/tools/grader_correct.py --assignment-id 7 {flag} --update"
    assert says in gg.ask_reason("Bash", {"command": cmd})

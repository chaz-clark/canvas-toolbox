"""#931: the end-of-term scan for student comments waiting on the instructor. Read
only; students by user_id and code; a name never reaches the report or the screen."""
import datetime as dt
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import grader_comment_scan as scan  # noqa: E402
import grader_deidentify_comments as comments  # noqa: E402

STUDENTS = {20, 21, 22, 23, 24, 30, 31, 99}  # the course's student list; 1 is the teacher
PUB = {10: "Lab 3 (fake)", 11: "Lab 4 (fake)"}


def _c(author, text, when, **kw):
    return {"author_id": author, "comment": text, "created_at": when, **kw}


def _sub(aid, uid, *comments):
    return {"assignment_id": aid, "user_id": uid, "submission_comments": list(comments)}


def test_a_thread_waits_when_the_student_wrote_last():
    subs = [_sub(10, 20, _c(1, "Fix part 2.", "2026-12-01T00:00:00Z"),
                 _c(20, "Here is the fixed notebook.", "2026-12-02T00:00:00Z",
                    attachments=[{"id": 9}])),
            _sub(10, 21, _c(21, "Please regrade?", "2026-12-01T00:00:00Z"),
                 _c(1, "Done.", "2026-12-02T00:00:00Z"))]
    found = scan.threads(subs, STUDENTS, None, PUB)
    assert [(t["user_id"], t["waiting"]) for t in found] == [(20, True)]
    assert [c["comment"] for c in found[0]["comments"]] == ["Here is the fixed notebook."]


def test_since_adds_answered_threads_with_recent_student_comments():
    subs = [_sub(10, 21, _c(21, "Please regrade?", "2026-12-05T00:00:00Z"),
                 _c(1, "Done.", "2026-12-06T00:00:00Z")),
            _sub(10, 22, _c(22, "Old question", "2026-11-01T00:00:00Z"),
                 _c(1, "Answer", "2026-11-02T00:00:00Z"))]
    since = dt.datetime(2026, 12, 1, tzinfo=dt.timezone.utc)
    found = scan.threads(subs, STUDENTS, since, PUB)
    assert [(t["user_id"], t["waiting"]) for t in found] == [(21, False)]


def test_peer_reviewers_unpublished_assignments_and_staff_only_threads_are_left_out():
    subs = [_sub(10, 20, _c(1, "Nice.", "2026-12-01T00:00:00Z"),
                 _c(99, "Peer review: good.", "2026-12-02T00:00:00Z")),
            _sub(12, 20, _c(20, "On an unpublished assignment", "2026-12-02T00:00:00Z")),
            _sub(10, 23, _c(1, "Only the teacher.", "2026-12-02T00:00:00Z"))]
    assert scan.threads(subs, STUDENTS, None, PUB, peer_reviewed={10}) == []


def test_a_teammates_file_on_a_members_submission_is_listed_even_after_a_reply():
    # A group-mate (31) posted the team's updated file on member 30's submission only,
    # then the teacher commented: the file is still new work to check (#931).
    subs = [_sub(10, 30, _c(31, "This is the updated one.", "2026-10-09T00:00:00Z",
                            attachments=[{"id": 5}]),
                 _c(1, "Graded.", "2026-10-12T00:00:00Z"))]
    found = scan.threads(subs, STUDENTS, None, PUB)
    assert [(t["user_id"], t["waiting"]) for t in found] == [(30, False)]
    assert [c["_side"] for c in found[0]["comments"]] == ["other"]


def test_a_teammates_comment_counts_toward_waiting():
    subs = [_sub(10, 30, _c(1, "Fix part 2.", "2026-12-01T00:00:00Z"),
                 _c(31, "We fixed it, please look.", "2026-12-02T00:00:00Z"))]
    found = scan.threads(subs, STUDENTS, None, PUB)
    assert found and found[0]["waiting"]


def test_a_students_file_is_listed_after_the_teacher_answered(tmp_path):
    subs = [_sub(11, 20, _c(20, "Resubmitting here.", "2026-11-01T00:00:00Z",
                            attachments=[{"id": 6}]),
                 _c(1, "Thanks.", "2026-11-02T00:00:00Z"))]
    found = scan.threads(subs, STUDENTS, None, PUB)
    assert [(t["user_id"], t["waiting"]) for t in found] == [(20, False)]
    path, _w = scan.write_report(found, [], "https://canvas.example", "5", {}, None,
                                 out_dir=tmp_path)
    assert "a file to check" in path.read_text(encoding="utf-8")


def test_a_hidden_author_is_listed_not_hidden():
    found = scan.threads([_sub(11, 24, _c(None, "Anonymous grading", "2026-12-02T00:00:00Z"))],
                         STUDENTS, None, PUB)
    assert found and found[0]["waiting"]


def test_a_group_comment_is_listed_once_under_its_author():
    # Canvas copies a group comment to each member's submission, without saying so
    # (no group_comment_id in REST): the copy on a group-mate's submission is another
    # student's comment, so only the author's own thread lists it.
    subs = [_sub(10, 30, _c(30, "Our fix", "2026-12-02T00:00:00Z")),
            _sub(10, 31, _c(30, "Our fix", "2026-12-02T00:00:00Z"))]
    found = scan.threads(subs, STUDENTS, None, PUB)
    assert len(found) == 1 and found[0]["user_id"] == 30


def test_a_reply_from_anyone_not_a_student_answers_the_thread():
    # A TA whose enrollment ended (id 7) or an account admin isn't on the student list.
    subs = [_sub(10, 20, _c(20, "Regrade?", "2026-12-01T00:00:00Z"),
                 _c(7, "Done.", "2026-12-02T00:00:00Z"))]
    assert scan.threads(subs, STUDENTS, None, PUB) == []


def test_student_views_test_student_is_skipped():
    # Not on the course's student list (fetch_roster leaves it out).
    subs = [_sub(10, 555, _c(555, "Testing as a student", "2026-12-02T00:00:00Z"))]
    assert scan.threads(subs, STUDENTS, None, PUB) == []


def test_the_report_has_no_names_and_withholds_text_a_name_survives(tmp_path, monkeypatch):
    # "Avery Quill" (fake name), as in every test here.
    found = scan.threads([_sub(10, 20, _c(20, "Hi, Avery Quill here: please regrade.",
                                          "2026-12-02T00:00:00Z"))], STUDENTS, None, PUB)
    path, withheld = scan.write_report(found, ["Avery Quill"], "https://canvas.example", "5",
                                       {20: "S-ABC123"}, None, out_dir=tmp_path / "scan")
    text = path.read_text()
    assert "Avery" not in text and "Quill" not in text and withheld == 0
    assert "user_id 20 (S-ABC123)" in text and "speed_grader?assignment_id=10&student_id=20" in text
    assert (tmp_path / "scan" / ".gitignore").read_text() == "*\n"
    # A name the scrub misses keeps no text at all.
    monkeypatch.setattr(scan, "scrub_comment", lambda body, n: (body, 0))
    path, withheld = scan.write_report(found, ["Avery Quill"], "https://canvas.example", "5",
                                       {}, None, out_dir=tmp_path / "scan2")
    assert withheld == 1 and "Quill" not in path.read_text() and scan._WITHHELD in path.read_text()


def test_the_run_prints_counts_only_and_never_asks_for_read_state(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    calls = []
    monkeypatch.setattr(scan, "_env_canvas", lambda: ("tok", "5", "https://canvas.example"))
    monkeypatch.setattr(scan, "guard_enforce", lambda *a, **k: None)
    monkeypatch.setattr(scan, "fetch_roster", lambda *a: [{"user_id": 20, "display_name": "Avery Quill"}])
    monkeypatch.setattr(scan, "fetch_staff_names", lambda *a: ["Tatum Fakerson"])

    def get_all(url, headers, params):
        calls.append((url, params))
        if url.endswith("/assignments"):
            return [{"id": 10, "name": "Lab 3 (fake)", "published": True}]
        return [_sub(10, 20, _c(20, "Avery Quill: I clicked the wrong option. Tatum Fakerson said to ask.",
                                "2026-12-02T00:00:00Z", attachments=[{"id": 1}]))]
    monkeypatch.setattr(scan, "_get_all", get_all)
    assert scan.main([]) == 0
    out = capsys.readouterr().out
    assert "1 thread(s) waiting on you; 1 comment(s) with a file" in out
    assert "Avery" not in out and "wrong option" not in out
    assert all("read_state" not in str(p) for _u, p in calls)
    report = next((tmp_path / "grading" / "comment_scan").glob("*.md")).read_text()
    assert "Avery" not in report and "Quill" not in report and "wrong option" in report
    assert "Tatum" not in report and "Fakerson" not in report  # a TA's name too (#976)


def test_a_waiting_question_is_flagged_and_listed_first(tmp_path):
    # #945: a question no one answered stands out from notes that need no reply.
    subs = [_sub(10, 20, _c(20, "Stand-up: did the joins.", "2026-12-01T00:00:00Z")),
            _sub(11, 21, _c(21, "Should I turn it in again?", "2026-11-10T00:00:00Z"),
                 _c(21, "Here is my link https://x.example/a?b=1", "2026-11-11T00:00:00Z")),
            _sub(10, 22, _c(22, "See https://x.example/p?id=3 for my project",
                            "2026-12-02T00:00:00Z"))]
    found = scan.threads(subs, STUDENTS, None, PUB)
    flagged = {t["user_id"]: t["question"] for t in found}
    assert flagged == {20: None, 21: "2026-11-10T00:00:00Z", 22: None}
    path, _w = scan.write_report(found, [], "https://canvas.example", "5", {}, None,
                                 out_dir=tmp_path)
    text = path.read_text(encoding="utf-8")
    top = text.index("## Questions never answered (1)")
    assert top < text.index("## Lab 3 (fake)")
    assert "Lab 4 (fake) · user_id 21 · asked 2026-11-10" in text
    assert "a question, never answered" in text


def test_an_answered_question_is_not_flagged():
    subs = [_sub(10, 20, _c(20, "Can I resubmit?", "2026-12-01T00:00:00Z"),
                 _c(1, "Yes.", "2026-12-02T00:00:00Z"))]
    assert scan.threads(subs, STUDENTS, None, PUB) == []


NOTICE = ("Please look again. Zadie Notreal just made a new comment on the submission for Avery Quill "
          "for Lab 3 (fake)\nNice start, Avery. Zadie\nClick here to view the comment\nThanks!")


def test_a_pasted_notification_email_shows_no_name():
    """#976: its commenter may be in no list at all."""
    text, n = scan.scrub_comment(NOTICE, ["Avery Quill"])
    assert not any(w in text for w in ("Zadie", "Notreal", "Avery", "Quill")) and n >= 1
    assert text.startswith("Please look again. [a pasted Canvas notification]\nNice start") and text.endswith("Thanks!")


def test_a_students_own_words_stay_and_a_long_word_is_quick():
    own = "my group member just made a new comment on our doc, can you look? click here to view"
    assert scan.scrub_comment(own, []) == (own, 0)
    start = time.monotonic()
    comments._drop_notices("x" * 50_000)
    assert time.monotonic() - start < 1


def test_everyone_who_commented_is_a_name_to_remove():
    subs = [{"submission_comments": [{"author_name": "Tatum Fakerson"}, {"author_name": None}, {"author_name": "Al"}]}]
    assert scan.comment_authors(subs) == ["Tatum Fakerson"]


def test_every_assignment_is_read_once_a_few_at_a_time(monkeypatch):  # #857
    asked = []

    def get_all(url, headers, params):
        asked.append(params["assignment_ids[]"])
        return [_sub(i, 20) for i in params["assignment_ids[]"]]
    monkeypatch.setattr(scan, "_get_all", get_all)
    ids = list(range(1, 13))
    assert [s["assignment_id"] for s in scan.read_submissions("x", {}, ids)] == ids
    assert sorted(i for group in asked for i in group) == ids and max(map(len, asked)) == 5
    assert scan.read_submissions("x", {}, []) == []


def test_one_part_that_cant_be_read_stops_the_scan(monkeypatch):  # never a report missing some
    def get_all(url, headers, params):
        if 7 in params["assignment_ids[]"]:
            raise scan.requests.ConnectionError("down")
        return []
    monkeypatch.setattr(scan, "_get_all", get_all)
    with pytest.raises(scan.requests.RequestException):
        scan.read_submissions("x", {}, list(range(1, 13)))

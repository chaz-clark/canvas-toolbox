"""#883: grader_fetch downloads the files students attach to Classic Quiz answers (a
file-upload question's attachment_ids, a Canvas file link in an essay answer),
names them by user ID and question, and the quiz file points to each by de-id key.
Names and file names here are visibly fake."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import grader_fetch as gf  # noqa: E402
import grader_name_leak_check as lc  # noqa: E402
from grader_deidentify_databricks import key_for  # noqa: E402

LINK = ('<p>My work: <a class="instructure_file_link" '
        'href="https://canvas.invalid/courses/1/files/555/download?verifier=x">'
        'zzfakeann_kc3.html</a></p>')
DATA = [
    {"question_id": 11, "text": "", "attachment_ids": ["501", 502]},
    {"question_id": 12, "text": LINK},
    {"question_id": 13, "text": "<p>plain</p>", "attachment_ids": None},
]


class _R:
    def __init__(self, body, status=200):
        self._b, self.status_code = body, status

    def json(self):
        return self._b

    def raise_for_status(self):
        if self.status_code >= 400:
            e = requests.HTTPError(f"HTTP {self.status_code}")
            e.response = self
            raise e


def test_file_ids_come_from_attachments_and_file_links():
    assert gf.quiz_answer_file_ids(DATA, "https://canvas.invalid") == {1: ["501", "502"],
                                                                        2: ["555"]}
    dup = [{"text": LINK + LINK, "attachment_ids": ["555", "x"]}]
    assert gf.quiz_answer_file_ids(dup) == {1: ["555"]}


def test_answer_file_names_are_the_toolkits():
    assert gf.answer_file_name("kc3", "900003", 2, 0, 1, "html") == "kc3_900003_q2.html"
    assert gf.answer_file_name("kc3", "900003", 1, 1, 2, "qmd") == "kc3_900003_q1b.qmd"
    for name in ("kc3_900003_q2.html", "kc3_900003_q12b.qmd", "kc3_900003_a.pdf"):
        assert lc.is_grader_fetch_naming(name)
    assert not lc.is_grader_fetch_naming("kc3_900003_quiz.html")


def _files(monkeypatch, metas: dict[str, object]):
    """Stand-in Canvas files API and download: metas {file id: meta dict | status}."""
    def get(url, **k):
        meta = metas[url.rsplit("/", 1)[1]]
        return _R({}, meta) if isinstance(meta, int) else _R(meta)
    monkeypatch.setattr(gf.requests, "get", get)
    monkeypatch.setattr(gf, "download_attachment",
                        lambda meta, h, path: path.write_text(meta["body"]) or 1)


def test_files_are_downloaded_and_named_by_key_and_question(tmp_path, monkeypatch, capsys):
    _files(monkeypatch, {
        "501": {"filename": "zzfakeann_KC3.html", "url": "u", "body": "<p>code</p>"},
        "502": {"filename": "template.qmd", "url": "u", "body": "x"},
        "555": 403,
    })
    lines, written, failed = gf.fetch_answer_files("https://canvas.invalid", {}, tmp_path,
                                                   "kc3", "900003", DATA)
    assert written == ["kc3_900003_q1a.html", "kc3_900003_q1b.qmd"]
    assert (tmp_path / "kc3_900003_q1a.html").read_text() == "<p>code</p>"
    assert failed == 1
    assert lines[1] == [f"`{key_for('kc3_900003_q1a.html', 'KC3')}` (a .html file, de-identified)",
                        f"`{key_for('kc3_900003_q1b.qmd', 'KC3')}` (a .qmd file, de-identified)"]
    assert "didn't let your account open it" in lines[2][0] and "SpeedGrader" in lines[2][0]
    out = capsys.readouterr().out
    assert "zzfakeann" not in out and "template" not in out


def test_a_file_type_no_format_adapter_reads_is_left_in_canvas(tmp_path, monkeypatch):
    _files(monkeypatch, {"501": {"filename": "photo.png", "url": "u", "body": "x"},
                         "502": {"filename": "a.pdf", "url": "u", "body": "x"}})
    lines, written, failed = gf.fetch_answer_files("https://canvas.invalid", {}, tmp_path,
                                                   "kc3", "900003", DATA[:1])
    assert written == ["kc3_900003_q1b.pdf"] and failed == 0
    assert "a .png file the toolkit can't de-identify" in lines[1][0]
    assert not (tmp_path / "kc3_900003_q1a.png").exists()


@pytest.mark.parametrize("filename", ["Ann.Zzfake", "Lab 3 by Ann Zzfake", "x.zzfakeann"])
def test_a_file_type_from_a_students_filename_is_never_shown(tmp_path, monkeypatch, capsys,
                                                             filename):
    _files(monkeypatch, {"501": {"filename": filename, "url": "u", "body": "x"},
                         "502": {"filename": "a.pdf", "url": "u", "body": "x"}})
    lines, _, _ = gf.fetch_answer_files("https://canvas.invalid", {}, tmp_path,
                                        "kc3", "900003", DATA[:1])
    assert lines[1][0].startswith("a file of another type")
    out = capsys.readouterr().out + "".join(lines[1])
    assert "zzfake" not in out.lower() and "ann" not in out.lower()
    assert gf._ext_from_url_or_filename("", filename) == "bin"


def test_a_link_off_canvas_isnt_a_canvas_file():
    off = [{"text": '<a href="https://elsewhere.invalid/files/777">x</a>'
                    '<a href="/courses/1/files/778/download">y</a>'}]
    assert gf.quiz_answer_file_ids(off, "https://canvas.invalid") == {1: ["778"]}


def test_a_refetch_removes_the_earlier_attempts_answer_files(tmp_path, monkeypatch):
    raw, deid = tmp_path / "submissions_raw", tmp_path / "submissions_deid"
    raw.mkdir(); deid.mkdir()
    (raw / "kc3_900003_q1a.html").write_text("old")
    (raw / "kc3_900003_q1b.qmd").write_text("old")
    (raw / "kc3_900003.md").write_text("quiz")
    old_copy = deid / f"{key_for('kc3_900003_q1a.html', 'KC3')}.md"
    old_copy.write_text("old copy")
    _files(monkeypatch, {"501": {"filename": "a.html", "url": "u", "body": "new"}})
    gf.fetch_answer_files("https://canvas.invalid", {}, raw, "kc3", "900003",
                          [{"attachment_ids": ["501"]}])
    assert sorted(p.name for p in raw.iterdir()) == ["kc3_900003.md", "kc3_900003_q1.html"]
    assert not old_copy.exists()


def test_the_quiz_file_points_to_each_answers_files_without_the_link_text():
    md = gf.render_quiz_markdown(DATA, {}, "KC3", {2: ["`KC3-ABC123` (a .html file)"]})
    assert "zzfakeann" not in md and "[a file: see Files in this answer]" in md
    assert "**Files in this answer:**" in md and "- `KC3-ABC123` (a .html file)" in md


def test_the_chain_runs_each_format_adapter_the_files_need(tmp_path):
    for name, body in (("kc3_1.md", "q"), ("kc3_1_q1.qmd", "x"), ("kc3_1_q2.pdf", "x"),
                       ("kc3_2_q1.html", "__DATABRICKS_NOTEBOOK_MODEL = 'x'"),
                       ("kc3_3_q1.html", "<p>plain</p>")):
        (tmp_path / name).write_text(body)
    assert gf.quiz_adapters(tmp_path) == ["text", "pdf", "databricks"]


def test_answer_files_are_not_graded_on_their_own_and_keys_are_upper_case(tmp_path):
    for name in ("kc3_900003.md", "kc3_900003_q1.html"):
        (tmp_path / name).write_text("x")
    subs = [{"user_id": 900003, "workflow_state": "graded", "grade": "9", "score": 9}]
    rows = gf.existing_grades_rows(tmp_path, subs, "kc3")
    assert [r["key"] for r in rows] == [key_for("kc3_900003.md", "KC3")]


@pytest.fixture
def quiz_fetch(monkeypatch, tmp_path):
    cd = tmp_path / "grading" / "kc3"
    monkeypatch.setattr(gf, "_env_canvas", lambda *a: ("fake", "1", "https://canvas.invalid"))
    monkeypatch.setattr(gf, "resolve_challenge_dir", lambda p, **k: cd)
    monkeypatch.setattr(gf, "fetch_roster", lambda *a: [])
    monkeypatch.setattr(gf, "ensure_deid_master", lambda *a: "present")

    def go(meta, subs=(), files=None):
        monkeypatch.setattr(gf, "fetch_assignment_metadata", lambda *a: meta)
        monkeypatch.setattr(gf, "fetch_quiz_questions",
                            lambda *a, **k: {d["question_id"]: {} for d in DATA if d.get("question_id")})
        monkeypatch.setattr(gf, "fetch_submissions", lambda *a: list(subs))
        _files(monkeypatch, files or {})
        monkeypatch.setattr(sys, "argv", ["grader_fetch.py", "--challenge-dir", str(cd),
                                          "--assignment-id", "77", "--no-chain"])
        return gf.main()
    return go, cd


def test_a_quiz_fetch_writes_the_answer_files_and_logs_them(quiz_fetch):
    go, cd = quiz_fetch
    sub = {"user_id": 900003, "workflow_state": "submitted", "submitted_at": "2026-12-01",
           "attempt": 1, "submission_data": DATA[:1], "user": {"display_name": "Zz Fake"}}
    rc = go({"name": "KC3", "quiz_id": 9, "submission_types": ["online_quiz"]}, [sub],
            {"501": {"filename": "a.html", "url": "u", "body": "<p>x</p>"},
             "502": {"filename": "b.qmd", "url": "u", "body": "y"}})
    assert rc == 0
    raw = sorted(p.name for p in (cd / "submissions_raw").iterdir())
    assert raw == ["kc3_900003.md", "kc3_900003_q1a.html", "kc3_900003_q1b.qmd"]
    log = json.loads((cd / ".fetch_log.json").read_text())
    assert log["entries"]["900003"]["files"] == raw
    assert log["entries"]["900003"]["answer_files_checked"] == gf.ANSWER_FILES_CHECK


def test_a_folder_fetched_before_answer_files_gets_them(quiz_fetch):
    go, cd = quiz_fetch
    sub = {"user_id": 900003, "workflow_state": "submitted", "submitted_at": "2026-12-01",
           "attempt": 1, "submission_data": DATA[:1], "user": {"display_name": "Zz Fake"}}
    raw = cd / "submissions_raw"
    raw.mkdir(parents=True)
    (raw / "kc3_900003.md").write_text("old")
    (cd / ".fetch_log.json").write_text(json.dumps({"entries": {"900003": {
        "files": ["kc3_900003.md"], "attempt": 1, "submitted_at": "2026-12-01"}}}))
    go({"name": "KC3", "quiz_id": 9, "submission_types": ["online_quiz"]}, [sub],
       {"501": {"filename": "a.html", "url": "u", "body": "x"},
        "502": {"filename": "b.qmd", "url": "u", "body": "y"}})
    assert (raw / "kc3_900003_q1a.html").exists()
    assert key_for("kc3_900003_q1a.html", "KC3") in (cd / "submissions_raw" / "kc3_900003.md").read_text()


def test_a_new_quiz_says_plainly_it_cant(quiz_fetch, capsys):
    go, cd = quiz_fetch
    meta = {"name": "NQ", "submission_types": ["external_tool"],
            "external_tool_tag_attributes": {"url": "https://x.quiz-lti.invalid/launch"}}
    assert go(meta) == 2
    err = capsys.readouterr().err
    assert "New Quiz" in err and "SpeedGrader" in err and "nothing was downloaded" in err


# --- #891: a file in the student's own files opens only with its link's verifier ---

def test_nested_file_upload_ids_are_read():
    assert gf.quiz_answer_file_ids([{"attachment_ids": [["44"]]}]) == {1: ["44"]}


def test_a_links_verifier_is_kept_for_the_download(tmp_path, monkeypatch):
    href = "/users/900003/files/777/download?verifier=fakeVER&amp;wrap=1"
    data = [{"text": f'<a href="{href}">zzfakeann.html</a>'}]
    assert gf.quiz_answer_file_access(data, "https://canvas.invalid") == {"777": {"verifier": "fakeVER"}}
    seen = {}

    def get(url, params=None, **k):
        seen[url.rsplit("/", 1)[1]] = params
        if not (params or {}).get("verifier"):
            return _R({}, 403)
        return _R({"filename": "zzfakeann.html", "url": "u", "body": "<p>x</p>"})
    monkeypatch.setattr(gf.requests, "get", get)
    monkeypatch.setattr(gf, "download_attachment",
                        lambda meta, h, path: path.write_text(meta["body"]) or 1)
    raw = tmp_path / "submissions_raw"
    raw.mkdir()
    lines, written, failed = gf.fetch_answer_files("https://canvas.invalid", {}, raw, "kc3",
                                                   "900003", data)
    assert seen["777"] == {"verifier": "fakeVER"} and failed == 0
    assert written == ["kc3_900003_q1.html"]


def test_a_refused_file_says_why_in_plain_words(tmp_path, monkeypatch, capsys):
    _files(monkeypatch, {"501": 403})
    raw = tmp_path / "submissions_raw"
    raw.mkdir()
    lines, _, failed = gf.fetch_answer_files("https://canvas.invalid", {}, raw, "kc3", "900003",
                                             [{"attachment_ids": ["501"]}])
    assert failed == 1                       # a file-upload answer: no claim about where it is
    assert "didn't let your account open it" in lines[1][0]
    assert "own files" not in lines[1][0] and lines[1][0].index("Canvas") < lines[1][0].index("HTTP")


def test_a_refused_linked_file_never_shows_its_verifier(tmp_path, monkeypatch, capsys):
    href = "https://canvas.invalid/users/900003/files/778/download?verifier=fakeVER"
    data = [{"text": f'<p><a href="{href}">zzfakeann.html</a>'
                     f'<img src="/users/900003/files/779/preview?verifier=fakeVER2"></p>'}]
    _files(monkeypatch, {"778": 403})
    raw = tmp_path / "submissions_raw"
    raw.mkdir()
    lines, _, failed = gf.fetch_answer_files("https://canvas.invalid", {}, raw, "kc3", "900003", data)
    assert failed == 1 and "student's own files" in lines[1][0]
    assert "missing the part" not in lines[1][0]        # its link had the verifier
    md = gf.render_quiz_markdown(data, {}, "KC3", files=lines)
    out = capsys.readouterr().out
    for text in (out, " ".join(lines[1]), md):
        assert "fakeVER" not in text


@pytest.mark.parametrize("prior", [True, 0])   # 2.42.4-2.42.7's mark; a file that failed
def test_a_student_checked_by_an_older_download_or_with_a_failed_file_is_fetched_again(
        quiz_fetch, prior):
    go, cd = quiz_fetch
    sub = {"user_id": 900003, "workflow_state": "submitted", "submitted_at": "2026-12-01",
           "attempt": 1, "submission_data": DATA[:1], "user": {"display_name": "Zz Fake"}}
    raw = cd / "submissions_raw"
    raw.mkdir(parents=True)
    (raw / "kc3_900003.md").write_text("old")
    (cd / ".fetch_log.json").write_text(json.dumps({"entries": {"900003": {
        "files": ["kc3_900003.md"], "attempt": 1, "submitted_at": "2026-12-01",
        "answer_files_checked": prior}}}))
    files = {"501": {"filename": "a.html", "url": "u", "body": "x"}, "502": 403}
    go({"name": "KC3", "quiz_id": 9, "submission_types": ["online_quiz"]}, [sub], files)
    assert (raw / "kc3_900003_q1a.html").exists()
    log = json.loads((cd / ".fetch_log.json").read_text())
    assert log["entries"]["900003"]["answer_files_checked"] == 0      # 502 failed: next run retries
    files["502"] = {"filename": "b.qmd", "url": "u", "body": "y"}
    go({"name": "KC3", "quiz_id": 9, "submission_types": ["online_quiz"]}, [sub], files)
    assert (raw / "kc3_900003_q1b.qmd").exists()
    log = json.loads((cd / ".fetch_log.json").read_text())
    assert log["entries"]["900003"]["answer_files_checked"] == gf.ANSWER_FILES_CHECK


def test_file_links_written_other_ways_are_found():
    """An unquoted href, and a link that names the file only in Canvas's
    data-api-endpoint, are file links too; other links and other hosts aren't."""
    base = "https://canvas.invalid"
    text = ('<a href=https://canvas.invalid/users/9/files/501/preview?verifier=fakeA>a</a> '
            '<a href="#" data-api-endpoint="https://canvas.invalid/api/v1/files/502">b</a> '
            "<a data-api-endpoint='/api/v1/files/503' href='/courses/1/files/503?verifier=fakeC'>c</a> "
            '<a href="https://example.invalid/files/504">d</a> '
            '<a href="https://canvas.invalid/courses/1/pages/x">e</a>')
    got = gf._canvas_file_links({"text": text}, base, with_owner=True)
    assert got == [("501", {"verifier": "fakeA"}, True), ("502", {}, False),
                   ("503", {"verifier": "fakeC"}, False)]
    md = gf.render_quiz_markdown([{"question_id": 1, "text": text}], {}, "KC3", files={})
    # the quiz page replaces every /files/ link, another site's too, as before
    assert md.count("[a file: see Files in this answer]") == 4
    assert "fakeA" not in md and "fakeC" not in md


# --- #934: the newest attempt, and the text of questions drawn from a bank ---

def _retake(attempts=(2, 1)):
    """As the local Canvas sent it 2026-12-30: newest first, the quiz submission's id."""
    return {"user_id": 900003, "workflow_state": "submitted", "submitted_at": "2026-12-02", "attempt": 2,
            "user": {"display_name": "Zz Fake"}, "submission_history": [
                {"id": 21, "attempt": a, "submission_data": [{"question_id": 380 + a, "text": f"try {a}"}]}
                for a in attempts]}


@pytest.mark.parametrize("order", [(2, 1), (1, 2)])
def test_a_retake_is_read_not_the_first_try(quiz_fetch, monkeypatch, order):
    go, cd = quiz_fetch
    asked = []

    def questions(base, cid, headers, quiz_id, drawn_for=None):
        if not drawn_for:
            return {}
        asked.append((drawn_for["id"], drawn_for["attempt"]))
        return {382: {"question_name": "Question 1", "question_text": "Drawn text"}}
    meta = {"name": "KC3", "quiz_id": 9, "submission_types": ["online_quiz"]}
    go(meta)  # go() sets its own stand-ins first
    monkeypatch.setattr(gf, "fetch_quiz_questions", questions)
    monkeypatch.setattr(gf, "fetch_submissions", lambda *a: [_retake(order)])
    assert gf.main() == 0
    md = (cd / "submissions_raw" / "kc3_900003.md").read_text()
    assert "try 2" in md and "try 1" not in md and "Drawn text" in md and asked == [(21, 2)]


def test_drawn_questions_that_cant_be_read_are_said_and_fetched_again(quiz_fetch, monkeypatch, capsys):
    go, cd = quiz_fetch

    def questions(*a, drawn_for=None):
        if drawn_for:
            raise gf.requests.ConnectionError("dropped (fake)")
        return {}
    go({"name": "KC3", "quiz_id": 9, "submission_types": ["online_quiz"]})
    monkeypatch.setattr(gf, "fetch_quiz_questions", questions)
    monkeypatch.setattr(gf, "fetch_submissions", lambda *a: [_retake()])
    gf.main()
    assert "without its question's text" in capsys.readouterr().out
    assert json.loads((cd / ".fetch_log.json").read_text())["entries"]["900003"]["answer_files_checked"] == 0


def test_an_answered_question_missing_from_canvas_reply_is_said_too(quiz_fetch, monkeypatch, capsys):
    go, cd = quiz_fetch
    go({"name": "KC3", "quiz_id": 9, "submission_types": ["online_quiz"]}, [_retake()])  # {} each time
    assert "1 student(s) have an answer without its question's text" in capsys.readouterr().out
    assert json.loads((cd / ".fetch_log.json").read_text())["entries"]["900003"]["answer_files_checked"] == 0


@pytest.mark.parametrize("order, entry, said", [
    ((2, 1), {"attempt": 2, "answer_files_checked": 2}, True),    # an earlier version read the first try
    ((2, 1), {"attempt": 1, "answer_files_checked": 3, "newest_attempt": True}, True),   # retaken since
    ((2, 1), {"attempt": 2, "answer_files_checked": 0, "newest_attempt": True}, False),  # only a retry
    ((2,), {"attempt": 2, "answer_files_checked": 2}, False),
])
def test_who_was_graded_on_older_answers_is_named_by_code(quiz_fetch, capsys, order, entry, said):
    go, cd = quiz_fetch
    raw = cd / "submissions_raw"
    raw.mkdir(parents=True)
    (raw / "kc3_900003.md").write_text("old")
    (cd / ".fetch_log.json").write_text(json.dumps({"entries": {"900003": entry}}))
    go({"name": "KC3", "quiz_id": 9, "submission_types": ["online_quiz"]}, [_retake(order)])
    out = capsys.readouterr().out
    assert ("grade them again before" in out) is said
    assert (key_for("kc3_900003.md", "KC3") in out) is said and "Zz Fake" not in out


def test_the_drawn_questions_are_asked_for_by_attempt(monkeypatch):
    seen = []

    def get(url, params=None, **k):
        seen.append(params)
        return _R([{"id": 5, "question_text": "t"}])  # the same page whatever is asked
    monkeypatch.setattr(gf.requests, "get", get)
    assert list(gf.fetch_quiz_questions("https://canvas.invalid", "1", {}, "9", {"id": 21, "attempt": 2})) == [5]
    assert seen[0]["quiz_submission_id"] == 21 and seen[0]["quiz_submission_attempt"] == 2 and len(seen) == 2

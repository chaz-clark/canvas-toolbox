"""A checking tool that can't read something from Canvas says so; it never looks like "all clear".

Each tool runs on a small fake course, once with every read working, then once more for each
read it made, with that read failing. The second run has to stop with an error, or say what
wasn't read. A new checking tool goes in TOOLS_HERE.
"""
import contextlib
import io
import json
import os
import re
import runpy
import sys
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qsl, urlsplit

import pytest
import requests

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))

BASE = "https://fake.instructure.com"
PAGE = "<h2>Outcomes</h2><p>By the end you can explain fake things.</p><img src='x.png' alt='A fake chart'>"
ESSAY = {"id": 1, "name": "Fake essay", "published": True, "points_possible": 10, "description": PAGE,
         "submission_types": ["online_text_entry"], "assignment_group_id": 5, "due_at": "2027-02-01T00:00:00Z",
         "lock_at": "2027-02-02T00:00:00Z", "unlock_at": None, "overrides": [], "grading_type": "points",
         "html_url": f"{BASE}/courses/1/assignments/1", "rubric": [
             {"id": "c1", "description": "Clear (fake)", "long_description": "Says it plainly", "points": 10,
              "ratings": [{"id": "r1", "description": "Full", "points": 10}, {"id": "r2", "description": "None", "points": 0}]}]}
MODULE = {"id": 3, "name": "Week 1", "position": 1, "published": True, "items_count": 1, "prerequisite_module_ids": [],
          "items": [{"id": 31, "title": "Fake essay", "type": "Assignment", "content_id": 1, "position": 1, "indent": 0,
                     "published": True, "html_url": f"{BASE}/x"}]}
STUDENT = {"id": 90, "user_id": 900001, "type": "StudentEnrollment", "enrollment_state": "active", "course_section_id": 7,
           "last_activity_at": "2027-01-10T00:00:00Z", "total_activity_time": 60, "grades": {},
           "user": {"id": 900001, "name": "Fake Student", "sortable_name": "Student, Fake"}}
WORK = {"id": 8, "user_id": 900001, "assignment_id": 1, "attempt": 1, "score": 9, "grade": "9", "entered_score": 9,
        "submitted_at": "2027-01-10T00:00:00Z", "graded_at": "2027-01-11T00:00:00Z", "workflow_state": "graded",
        "body": "Fake work", "submission_type": "online_text_entry", "missing": False, "late": False,
        "submission_comments": [], "submission_history": [], "grade_matches_current_submission": True}
# The first pattern that matches a path answers it; anything else is an empty list.
COURSE = [
    (r"/courses/1$", {"id": 1, "name": "Fake course", "course_code": "FAKE", "workflow_state": "available",
                      "start_at": "2027-01-06T00:00:00Z", "end_at": "2027-04-10T00:00:00Z", "total_students": 1,
                      "syllabus_body": PAGE, "blueprint": True, "restrict_enrollments_to_course_dates": True,
                      "apply_assignment_group_weights": True, "account_id": 1, "time_zone": "America/Denver"}),
    (r"/assignments/1$", ESSAY), (r"/assignments$", [ESSAY]),
    (r"/assignment_groups$", [{"id": 5, "name": "Fake work", "group_weight": 100, "rules": {}, "assignments": [ESSAY]}]),
    (r"/modules/3/items$", MODULE["items"]), (r"/modules$", [MODULE]),
    (r"/pages/[^/]+$", {"url": "fake", "title": "Fake page", "body": PAGE, "published": True}),
    (r"/pages$", [{"url": "fake", "title": "Fake page", "page_id": 4, "published": True}]),
    (r"/enrollments$", [STUDENT]), (r"/users$", [{**STUDENT["user"], "enrollments": [STUDENT]}]),
    (r"/sections$", [{"id": 7, "name": "Fake section", "total_students": 1}]),
    (r"submissions$", [WORK]), (r"/blueprint_templates/default$", {"id": 6, "last_export_completed_at": None}),
    (r"/migrations/11/details$", [{"asset_id": 1, "asset_type": "assignment", "asset_name": "Fake essay",
                                   "change_type": "updated", "exceptions": []}]),
    (r"/blueprint_templates/default/migrations$", [{"id": 11, "created_at": "2027-01-05T00:00:00Z",
                                                    "workflow_state": "completed"}]),
    (r"/blueprint_subscriptions$", [{"id": 12, "template_id": 6, "blueprint_course": {"id": 1}}]),
    (r"/associated_courses$", [{"id": 1, "name": "Fake section"}]),
    (r"/front_page$", {"url": "fake", "title": "Fake page", "body": PAGE, "published": True}),
]
TOOLS_HERE = {
    "course_quality_check.py": [], "assign_to_report.py": ["--assignment-id", "1"], "course_dates.py": [], "workload_audit.py": [],
    "syllabus_audit.py": [], "clo_quality_audit.py": [], "rubric_coverage_audit.py": [], "rubric_quality_audit.py": [],
    "accessibility_audit.py": [], "content_representation_audit.py": [], "course_alignment_audit.py": [],
    "formative_variety_audit.py": [], "learning_model_audit.py": [], "grading_load_audit.py": [],
    "grading_structure_audit.py": [], "blueprint_exception_report.py": [], "grader_comment_scan.py": [],
    "grader_end_of_term_check.py": [], "grader_list_assignments.py": [],
    "course_engagement_audit.py": ["--dry-run"],
}
# "couldn't be read", "not checked", "unread", "WARN: GET ... failed" and the like
SAID = re.compile(r"couldn.t|could not|can.t (?:be )?(?:read|check)|not checked|unread|unreadable|unavailable|"
                  r"didn.t (?:give|answer)|incomplete|HTTP ?503|\bfailed\b|WARN", re.I)


def _answer(path, broken):
    r = requests.Response()
    r.status_code, r.url = 200, BASE + path
    data = next((d for p, d in COURSE if re.search(p, path)), [])
    if path == broken:
        r.status_code, data = 503, {"errors": [{"message": "fake outage"}]}
    r._content = json.dumps(data).encode()
    return r


def run(tool, args, folder, broken=None):
    """(exit code, everything said and written, the paths it read)"""
    read = []

    def request(self, method, url, *more, **kw):
        path = url.split("?")[0].removeprefix(BASE).removeprefix("/api/v1")
        read.append(path)
        query = {**dict(parse_qsl(urlsplit(url).query)), **dict(kw.get("params") or (more[0] if more else {}) or {})}
        if str(query.get("page", 1)) != "1":  # one page of everything
            return _answer("/nothing-more", None)
        return _answer(path, broken)
    out, code = io.StringIO(), 0
    env = {k: v for k, v in os.environ.items() if "CANVAS" not in k and "COURSE_ID" not in k}
    env |= {"CANVAS_BASE_URL": BASE, "CANVAS_API_TOKEN": "fake", "CANVAS_COURSE_ID": "1", "MASTER_COURSE_ID": "1",
            "BLUEPRINT_COURSE_ID": "1", "S1_COURSE_ID": "1", "HOME": str(folder), "CB_TOKEN_FILE_OFF": "1", "CB_NO_POPUP": "1"}
    folder.mkdir(parents=True)
    here = os.getcwd()
    ours = {n: m for n, m in sys.modules.items() if str(TOOLS) in str(getattr(m, "__file__", None))}
    for name in ours:  # each run reads its own settings, whatever ran before
        del sys.modules[name]
    os.chdir(folder)
    import _md_to_pdf  # the tools get this one: no test starts the real Chrome
    _md_to_pdf.find_chrome = lambda: None
    try:
        with mock.patch.dict(os.environ, env, clear=True), mock.patch("time.sleep"), \
                mock.patch.object(requests.Session, "request", request), \
                mock.patch.object(sys, "argv", [tool, *args]), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            try:
                runpy.run_path(str(TOOLS / tool), run_name="__main__")
            except SystemExit as e:
                code = e.code if isinstance(e.code, int) else int(e.code is not None)
                out.write("" if isinstance(e.code, int) else str(e.code or ""))
    finally:
        os.chdir(here)
        for name in [n for n, m in sys.modules.items() if str(TOOLS) in str(getattr(m, "__file__", None))]:
            del sys.modules[name]
        sys.modules.update(ours)
    written = "\n".join(p.read_text(errors="replace") for p in folder.rglob("*") if p.is_file())
    return code, out.getvalue() + written, list(dict.fromkeys(read))


@pytest.mark.parametrize("tool", TOOLS_HERE)
def test_a_read_that_fails_is_said(tool, tmp_path):
    code, said, reads = run(tool, TOOLS_HERE[tool], tmp_path / "good")
    assert reads, f"{tool} read nothing, so this tests nothing:\n{said[-800:]}"
    clean = SAID.findall(said)
    quiet = []
    for n, path in enumerate(reads):
        code_now, now, _ = run(tool, TOOLS_HERE[tool], tmp_path / str(n), broken=path)
        if not (code_now and code_now != code) and len(SAID.findall(now)) <= len(clean):
            quiet.append(path)
    assert not quiet, f"{tool} doesn't say it couldn't read: {', '.join(quiet)}"

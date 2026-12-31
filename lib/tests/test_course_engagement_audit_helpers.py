"""Tier 1 unit tests — course_engagement_audit pure-logic helpers.

Source: lib/tools/course_engagement_audit.py
  - parse_uf_date (operator-provided UF cutoff string)
  - parse_iso_utc (Canvas ISO timestamp parsing)
  - compute_last_engagement (max across submissions + discussions + quizzes)
  - activity_screening_group (activity date grouping)
  - downloads_dir (cross-platform Downloads detection)
  - render_report_md (the named report content)

These tests cover activity screening + the FERPA tier 3
discipline (Downloads-folder write refusal inside repo).
"""
import sys
from datetime import timezone
from pathlib import Path

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

from course_engagement_audit import (  # noqa: E402
    parse_uf_date,
    resolve_uf_cutoff,
    parse_iso_utc,
    compute_last_engagement,
    activity_screening_group,
    keyed_enrollment_row,
    slugify_course,
    downloads_dir,
    render_report_md,
    render_named_report_pdf,
    open_report_pdf,
)


# ---------------------------------------------------------------------------
# slugify_course — course name in the report filename (identify across sections)
# ---------------------------------------------------------------------------

def test_slugify_course_basic():
    assert slugify_course("Big Data Programming") == "big-data-programming"


def test_slugify_course_strips_punctuation_and_edges():
    assert slugify_course("ITM 327: Web Apps (S2)!") == "itm-327-web-apps-s2"


def test_slugify_course_empty_falls_back():
    assert slugify_course("") == "course"
    assert slugify_course(None) == "course"


def test_slugify_course_truncates_long_names():
    assert len(slugify_course("word " * 40)) <= 40
from datetime import datetime as _dt, timezone as _tz  # noqa: E402


def _eng(day):
    """A UTC activity datetime on 2026-04-<day>."""
    return _dt(2026, 4, day, tzinfo=_tz.utc)


_CUTOFF = _dt(2026, 4, 15, tzinfo=_tz.utc)


# ---------------------------------------------------------------------------
# activity_screening_group — date-only, no grade classification
# ---------------------------------------------------------------------------

def test_activity_screening_group_no_activity():
    assert activity_screening_group(None, _CUTOFF) == "no-activity"


def test_activity_screening_group_before_cutoff():
    assert activity_screening_group(_eng(10), _CUTOFF) == "before-cutoff"


def test_activity_screening_group_on_cutoff_is_on_or_after():
    assert activity_screening_group(_CUTOFF, _CUTOFF) == "on-after-cutoff"


def test_activity_screening_group_after_cutoff():
    assert activity_screening_group(_eng(20), _CUTOFF) == "on-after-cutoff"


def test_keyed_enrollment_row_discards_grade_fields():
    row = keyed_enrollment_row({
        "user_id": "123", "enrollment_state": "active",
        "grades": {"current_score": 59.99, "final_score": 59.99},
    })
    assert row == {"user_id": 123, "enrollment_state": "active"}
    assert keyed_enrollment_row({"user_id": None}) is None


# ---------------------------------------------------------------------------
# parse_uf_date — operator-provided YYYY-MM-DD
# ---------------------------------------------------------------------------

def test_parse_uf_date_valid():
    """Standard YYYY-MM-DD parses to midnight UTC."""
    d = parse_uf_date("2026-04-15")
    assert d is not None
    assert d.year == 2026 and d.month == 4 and d.day == 15
    assert d.tzinfo == timezone.utc


def test_parse_uf_date_handles_whitespace():
    """Operator whitespace tolerated."""
    d = parse_uf_date("  2026-04-15  ")
    assert d is not None
    assert d.month == 4


def test_parse_uf_date_invalid_returns_none():
    """Garbage → None (caller refuses)."""
    for bad in ("", None, "garbage", "2026", "2026/04/15", "04-15-2026"):
        assert parse_uf_date(bad) is None


# ---------------------------------------------------------------------------
# resolve_uf_cutoff — derive the cutoff from Canvas course/term settings so the
# operator doesn't hand-look-up a date ("check the end date in Canvas settings")
# ---------------------------------------------------------------------------

def test_resolve_uf_cutoff_defaults_to_course_end_date():
    """No arg -> the course's Canvas end_at (date part), labeled as such."""
    course = {"end_at": "2026-07-25T05:59:59Z", "term": {"end_at": "2026-08-01T00:00:00Z"}}
    d, src = resolve_uf_cutoff(None, course)
    assert d is not None and d.strftime("%Y-%m-%d") == "2026-07-25"
    assert src == "Canvas course end date"


def test_resolve_uf_cutoff_end_keyword_matches_default():
    course = {"end_at": "2026-07-25T05:59:59Z"}
    assert resolve_uf_cutoff("end", course)[0].day == 25


def test_resolve_uf_cutoff_falls_back_to_term_end_when_no_course_end():
    """A course with no end_at (the common case — dates come from the term)."""
    course = {"end_at": None, "term": {"end_at": "2026-08-01T12:00:00Z"}}
    d, src = resolve_uf_cutoff(None, course)
    assert d is not None and d.strftime("%Y-%m-%d") == "2026-08-01"
    assert src == "Canvas term end date"


def test_resolve_uf_cutoff_term_end_keyword_forces_term():
    course = {"end_at": "2026-07-25T00:00:00Z", "term": {"end_at": "2026-08-01T00:00:00Z"}}
    d, src = resolve_uf_cutoff("term-end", course)
    assert d.strftime("%Y-%m-%d") == "2026-08-01" and src == "Canvas term end date"


def test_resolve_uf_cutoff_explicit_date_wins():
    course = {"end_at": "2026-07-25T00:00:00Z"}
    d, src = resolve_uf_cutoff("2026-06-01", course)
    assert d.strftime("%Y-%m-%d") == "2026-06-01" and src == "explicit --uf-date"


def test_resolve_uf_cutoff_none_when_no_dates_available():
    """No arg + Canvas has neither course nor term end -> caller must ask for one."""
    d, src = resolve_uf_cutoff(None, {"end_at": None, "term": {}})
    assert d is None and src == "Canvas term end date"


def test_resolve_uf_cutoff_invalid_explicit_reports_explicit_source():
    """A bad explicit date returns None but labels the source so the caller can
    print the right 'invalid --uf-date' message rather than 'no end date'."""
    d, src = resolve_uf_cutoff("not-a-date", {"end_at": "2026-07-25T00:00:00Z"})
    assert d is None and src == "explicit --uf-date"


def test_parse_uf_date_invalid_day_returns_none():
    """Out-of-range day → None."""
    assert parse_uf_date("2026-02-30") is None  # Feb has no 30


# ---------------------------------------------------------------------------
# parse_iso_utc — Canvas ISO timestamps
# ---------------------------------------------------------------------------

def test_parse_iso_utc_z_suffix():
    """Canvas's typical Z-suffix format."""
    d = parse_iso_utc("2026-04-15T18:32:11Z")
    assert d is not None
    assert d.year == 2026 and d.hour == 18 and d.tzinfo == timezone.utc


def test_parse_iso_utc_explicit_offset():
    """Explicit +00:00 offset works too."""
    d = parse_iso_utc("2026-04-15T18:32:11+00:00")
    assert d is not None
    assert d.hour == 18


def test_parse_iso_utc_handles_none_and_empty():
    """Missing timestamp → None (not a crash)."""
    assert parse_iso_utc(None) is None
    assert parse_iso_utc("") is None


def test_parse_iso_utc_garbage_returns_none():
    """Malformed timestamps return None — caller skips them."""
    assert parse_iso_utc("not-a-date") is None
    assert parse_iso_utc("2026-13-01T00:00:00Z") is None  # invalid month


# ---------------------------------------------------------------------------
# compute_last_engagement — max across three sources
# ---------------------------------------------------------------------------

def test_compute_last_engagement_picks_max():
    """The max timestamp across all three sources wins."""
    subs = ["2026-04-10T10:00:00Z", "2026-04-12T10:00:00Z"]
    disc = ["2026-04-11T10:00:00Z"]
    quiz = []  # quiz timestamps merge with submissions in our pipeline; covered
    result = compute_last_engagement(subs, disc, quiz)
    assert result is not None
    assert result.day == 12


def test_compute_last_engagement_discussion_can_win():
    """Discussion entries are valid Title IV engagement; if newer, they win."""
    subs = ["2026-04-10T10:00:00Z"]
    disc = ["2026-04-20T10:00:00Z"]
    result = compute_last_engagement(subs, disc, [])
    assert result is not None
    assert result.day == 20


def test_compute_last_engagement_all_empty_returns_none():
    """No engagement → None → NEVER_PARTICIPATED downstream."""
    assert compute_last_engagement([], [], []) is None


def test_compute_last_engagement_skips_unparseable():
    """Garbage timestamps don't crash the max computation."""
    subs = ["not-a-date", "2026-04-15T10:00:00Z", None]
    result = compute_last_engagement(subs, [], [])
    assert result is not None
    assert result.day == 15


# ---------------------------------------------------------------------------
# downloads_dir — cross-platform Downloads
# ---------------------------------------------------------------------------

def test_downloads_dir_returns_downloads_path(monkeypatch, tmp_path):
    """Missing Downloads never causes a fallback to the home directory."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("XDG_DOWNLOAD_DIR", raising=False)
    p = downloads_dir()
    assert isinstance(p, Path)
    assert p == tmp_path / "Downloads"


def test_downloads_dir_xdg_override(tmp_path, monkeypatch):
    """XDG_DOWNLOAD_DIR overrides ~/Downloads even before folder creation."""
    custom = tmp_path / "MyDownloads"
    monkeypatch.setenv("XDG_DOWNLOAD_DIR", str(custom))
    p = downloads_dir()
    assert p == custom


def test_named_report_is_rendered_to_pdf_without_markdown_left_behind(tmp_path, monkeypatch):
    import _md_to_pdf
    output = tmp_path / "Downloads" / "engagement-fake-course-123.pdf"
    seen = {}

    def render(source, title):
        seen["source"] = source
        seen["content"] = source.read_text(encoding="utf-8")
        seen["title"] = title
        pdf = source.with_suffix(".pdf")
        pdf.write_bytes(b"%PDF-1.4 fake rendered report")
        return pdf

    monkeypatch.setattr(_md_to_pdf, "render_pair", render)
    assert render_named_report_pdf("# Fake Course\n", output, "Title IV Engagement Report")
    assert seen["content"] == "# Fake Course\n"
    assert seen["title"] == "Title IV Engagement Report"
    assert not seen["source"].exists()
    assert output.read_bytes().startswith(b"%PDF-")


def test_named_report_pdf_render_failure_leaves_no_output(tmp_path, monkeypatch):
    import _md_to_pdf
    output = tmp_path / "Downloads" / "report.pdf"
    monkeypatch.setattr(_md_to_pdf, "render_pair", lambda *a, **k: None)
    assert not render_named_report_pdf("# Fake\n", output, "Title IV Engagement Report")
    assert not output.exists()


def test_report_pdf_opens_in_platform_viewer(tmp_path, monkeypatch):
    import course_engagement_audit as audit
    opened = []
    monkeypatch.setattr(audit.sys, "platform", "darwin")
    monkeypatch.setattr(audit.subprocess, "Popen", lambda cmd, **k: opened.append(cmd))
    path = tmp_path / "report.pdf"
    assert open_report_pdf(path)
    assert opened == [["open", str(path)]]


# ---------------------------------------------------------------------------
# render_report_md — the named report content (FERPA tier 3 output)
# ---------------------------------------------------------------------------

def _named_rows():
    """Named rows use visibly fake labels and activity data only."""
    return [
        {"user_id": 1, "name": "Fake Student A (fake name)", "last_engagement_str": "2026-03-15",
         "activity_group": "before-cutoff", "enrollment_state": "active"},
        {"user_id": 3, "name": "Fake Student B (fake name)", "last_engagement_str": "(never)",
         "activity_group": "no-activity", "enrollment_state": "active"},
        {"user_id": 5, "name": "Fake Student C (fake name)", "last_engagement_str": "2026-05-01",
         "activity_group": "on-after-cutoff", "enrollment_state": "active"},
    ]


def test_render_report_md_includes_title_iv_verification_date():
    """The report MUST include the Title IV verification date stamp
    so the recipient knows when the rules were last sanity-checked."""
    md = render_report_md(_named_rows(), "Test Course", "12345",
                          "2026-04-15", "2026-12-22 12:00 UTC")
    assert "2026-12-22" in md  # the source review date stamp


def test_render_report_md_has_the_three_activity_sections():
    """The named report groups Canvas activity without grade categories."""
    md = render_report_md(_named_rows(), "Test Course", "12345",
                          "2026-04-15", "2026-06-26 12:00 UTC")
    assert "## No qualifying Canvas activity found" in md
    assert "## Canvas activity before cutoff" in md
    assert "## Canvas activity on/after cutoff" in md
    assert "Canvas inactivity does not prove a student never attended" in md
    assert "does not decide withdrawal status, an exemption" in md
    assert "Current score" not in md
    assert "Failing/ungraded" not in md


def test_render_report_md_counts_match_input():
    """The activity summary counts must include all rows (1 each, 3 total)."""
    md = render_report_md(_named_rows(), "Test Course", "12345",
                          "2026-04-15", "2026-06-26 12:00 UTC")
    assert "**1** no Canvas activity" in md
    assert "**1** activity before cutoff" in md
    assert "**1** activity on/after cutoff" in md
    assert "**3** current enrollments listed" in md


def test_render_report_md_lists_all_rows_without_scores():
    """Passing activity rows remain listed, with no associated evaluation."""
    md = render_report_md(_named_rows(), "Test Course", "12345",
                          "2026-04-15", "2026-06-26 12:00 UTC")
    assert "Fake Student B (fake name)" in md
    assert "enrollment" in md.lower()
    assert "95.0" not in md


def test_render_report_md_warning_about_PII():
    """The report carries a FERPA warning at the top — recipients
    need to know it contains student names + shouldn't be re-imported
    into the repo."""
    md = render_report_md(_named_rows(), "Test Course", "12345",
                          "2026-04-15", "2026-06-26 12:00 UTC")
    assert "FERPA" in md
    assert "student names" in md.lower() or "FERPA" in md


def test_render_report_md_cites_title_iv_regulation():
    """The report names the specific federal regulation (34 CFR 668.22)
    so recipients have the citation for follow-up."""
    md = render_report_md(_named_rows(), "Test Course", "12345",
                          "2026-04-15", "2026-06-26 12:00 UTC")
    assert "34 CFR 668.22" in md


def test_render_report_md_empty_rows_renders_cleanly():
    """No enrollments → a valid empty report, with each activity section empty."""
    md = render_report_md([], "Empty Course", "99999",
                          "2026-04-15", "2026-06-26 12:00 UTC")
    assert "## No qualifying Canvas activity found" in md
    assert "_(none)_" in md
    assert "**0** current enrollments listed" in md


def test_render_report_md_sorts_within_section():
    """Within a class section, students are sorted by name (deterministic report)."""
    rows = [
        {"user_id": 1, "name": "Fake Student Z (fake name)", "last_engagement_str": "2026-03-15",
         "activity_group": "before-cutoff", "enrollment_state": "active"},
        {"user_id": 2, "name": "Fake Student A (fake name)", "last_engagement_str": "2026-03-16",
         "activity_group": "before-cutoff", "enrollment_state": "active"},
    ]
    md = render_report_md(rows, "Test", "1", "2026-04-15",
                          "2026-06-26 12:00 UTC")
    assert 0 < md.find("Fake Student A (fake name)") < md.find("Fake Student Z (fake name)")


# ---------------------------------------------------------------------------
# fetch_enrollments — Link-header pagination (crash fix) + inactive inclusion
# ---------------------------------------------------------------------------

import course_engagement_audit as _CEA  # noqa: E402


class _EnrollResp:
    def __init__(self, payload, link=""):
        self._payload = payload
        self.headers = {"Link": link}

    def raise_for_status(self):
        pass

    def json(self):
        return self._payload


def test_fetch_enrollments_single_page_does_not_crash(monkeypatch):
    """The bug: blind page+=1 hit page 2, which /enrollments answers with HTTP 400,
    crashing the audit for any course <=100 students. Link-header pagination stops
    after one page when there's no rel=next — no second request."""
    calls = []

    def fake_get(url, **kw):
        calls.append(url)
        return _EnrollResp([{"user_id": 1, "enrollment_state": "active"}])  # no Link
    monkeypatch.setattr(_CEA.requests, "get", fake_get)
    out = _CEA.fetch_enrollments("https://x", "1", {})
    assert len(out) == 1
    assert len(calls) == 1  # exactly one page — never asked for the crashing page 2


def test_fetch_enrollments_follows_link_next(monkeypatch):
    pages = [
        _EnrollResp([{"user_id": 1, "enrollment_state": "active"}],
                    link='<https://x/enrollments?page=2>; rel="next"'),
        _EnrollResp([{"user_id": 2, "enrollment_state": "inactive"}]),  # no next
    ]
    seq = iter(pages)
    monkeypatch.setattr(_CEA.requests, "get", lambda url, **kw: next(seq))
    out = _CEA.fetch_enrollments("https://x", "1", {})
    assert [e["user_id"] for e in out] == [1, 2]


def test_fetch_enrollments_include_inactive_requests_inactive_states(monkeypatch):
    captured = {}

    def fake_get(url, **kw):
        captured["params"] = kw.get("params")
        return _EnrollResp([])
    monkeypatch.setattr(_CEA.requests, "get", fake_get)

    _CEA.fetch_enrollments("https://x", "1", {}, include_inactive=True)
    states = [v for (k, v) in captured["params"] if k == "state[]"]
    assert "inactive" in states and "active" in states

    _CEA.fetch_enrollments("https://x", "1", {}, include_inactive=False)
    states = [v for (k, v) in captured["params"] if k == "state[]"]
    assert "inactive" not in states and "active" in states


def test_students_no_longer_enrolled_are_in_a_section_of_their_own():  # #1026
    """They may be official withdrawals, so they are in none of the screening groups."""
    rows = [
        {"user_id": 9, "name": "Fake Student G (fake name)", "last_engagement_str": "2026-02-01",
         "activity_group": "before-cutoff", "enrollment_state": "inactive"},
    ]
    md = render_report_md(rows, "Test", "1", "2026-04-15", "2026-06-26 12:00 UTC")
    assert "Fake Student G (fake name)" in md
    groups, _, ended = md.partition("## Not current: inactive or completed enrollments (1)")
    assert "Fake Student G" not in groups and "| inactive |" in ended
    assert "**0** activity before cutoff" in groups and "**1** inactive or completed" in groups
    assert "Not current" not in render_report_md(_named_rows(), "Test", "1", "2026-04-15", "now")


def test_a_student_who_changed_sections_is_only_listed_as_current(monkeypatch, capsys):
    row = {"user_id": 1, "checked": True, "submission_timestamps": [], "discussion_timestamps": []}
    real = _CEA.keyed_enrollment_row
    states = iter(["inactive", "active"])
    monkeypatch.setattr(_CEA, "keyed_enrollment_row", lambda e: {**real(e), "enrollment_state": next(states)})
    out = _screen(monkeypatch, capsys, [row, row], 0)
    assert "for 1 current enrollments" in out and "Listed separately" not in out


def _screen(monkeypatch, capsys, results, unread, exits=0):
    import _course_engagement_audit_python as engine
    monkeypatch.setattr(_CEA, "_env_canvas", lambda c: ("t", "https://x", "1"))
    monkeypatch.setattr(_CEA, "fetch_enrollments", lambda *a, **k: [
        {"user_id": r["user_id"], "enrollment_state": "active", "user": {"name": "Fake"}} for r in results])

    class Course:
        def raise_for_status(self): pass
        def json(self): return {"name": "C", "end_at": "2026-12-01T00:00:00Z"}
    monkeypatch.setattr(_CEA.requests, "get", lambda *a, **k: Course())
    monkeypatch.setattr(engine, "fetch_engagement", lambda **k: (results, unread))
    monkeypatch.setattr(sys, "argv", ["x", "--dry-run"])
    assert _CEA.main() == exits
    return capsys.readouterr().out


def test_a_failed_lookup_goes_in_its_own_group_unless_later_activity_settles_it(monkeypatch, capsys):
    def row(uid, checked, *posts):
        return {"user_id": uid, "checked": checked, "submission_timestamps": [], "discussion_timestamps": list(posts)}
    out = _screen(monkeypatch, capsys, [
        row(1, False), row(2, False, "2026-01-01T00:00:00Z"), row(3, False, "2026-12-05T00:00:00Z"), row(4, True)], 2)
    counts = {ln.split()[0]: int(ln.split()[1]) for ln in out.splitlines() if ln.strip().split(" ")[0] in _CEA._CLASS_ORDER}
    assert counts == {"not-checked": 2, "no-activity": 1, "before-cutoff": 0, "on-after-cutoff": 1}
    assert "2 of the course's discussions" in out and "could not be read" in out


def test_the_report_says_when_discussions_are_missing():
    report = _CEA.render_report_md([], "C", "1", "2026-12-01", "now", -1)
    assert "The course's discussions could not be read" in report
    assert "could not be read" not in _CEA.render_report_md([], "C", "1", "2026-12-01", "now")


def test_no_report_when_canvas_returned_nobodys_submissions(monkeypatch, capsys):
    gone = {"user_id": 1, "checked": False, "submission_timestamps": [], "discussion_timestamps": []}
    assert "grouped" not in _screen(monkeypatch, capsys, [gone], 0, exits=2)


def test_an_unchecked_student_never_reads_never(monkeypatch, capsys, tmp_path):
    seen = []
    monkeypatch.setattr(_CEA, "render_report_md", lambda rows, *a: seen.extend(rows) or "x")
    monkeypatch.setattr(_CEA, "render_named_report_pdf", lambda *a: False)
    none = {"submission_timestamps": [], "discussion_timestamps": []}
    late = {"submission_timestamps": [], "discussion_timestamps": ["2026-12-05T00:00:00Z"]}
    rows = [{"user_id": 1, "checked": False, **none}, {"user_id": 2, "checked": False, **late}, {"user_id": 3, "checked": True, **none}]
    _screen(monkeypatch, capsys, rows, 0)  # counts only
    monkeypatch.setattr(sys, "argv", ["x"])
    monkeypatch.setattr(_CEA, "downloads_dir", lambda: tmp_path)
    _CEA.main()
    assert [r["last_engagement_str"] for r in seen] == ["not checked", "2026-12-05, submissions not checked", "(never)"]


def test_without_any_discussions_nobody_is_called_inactive(monkeypatch, capsys):
    row = {"user_id": 1, "checked": True, "submission_timestamps": [], "discussion_timestamps": []}
    out = _screen(monkeypatch, capsys, [row], -1)
    assert any(ln.split() == ["not-checked", "1"] for ln in out.splitlines())

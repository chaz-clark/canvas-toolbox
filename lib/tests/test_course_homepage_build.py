"""Tier 1 unit tests — course_homepage_build pure-logic helpers.

Source: lib/tools/course_homepage_build.py (DesignPLUS-free home page
generator; v0.58.0).

These tests cover the deterministic helpers — date parsing, schedule
validation, current-week selection, module-URL building, render output.
The Canvas-API + filesystem-touching code (bootstrap, push) is exercised
manually via sandbox-first testing per AGENTS.md.

PLACEHOLDER-NAME CONVENTION (per AGENTS.md → Working Style):
  Fixture courses ("Sample Course", "REL 130") + module titles below
  are obviously-fake placeholders chosen for readability. NOT real
  student data — modules + dates are course-design metadata, not
  educational records.
"""
import sys

import pytest
import re
from datetime import date
from pathlib import Path

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import course_homepage_build as chb  # noqa: E402
from course_homepage_build import (  # noqa: E402
    parse_iso_date,
    validate_schedule,
    pick_current_week,
    build_module_href,
    render_homepage,
    _html_escape,
)


# ---------------------------------------------------------------------------
# parse_iso_date
# ---------------------------------------------------------------------------

def test_parse_iso_date_from_string():
    assert parse_iso_date("2026-05-10") == date(2026, 5, 10)


def test_parse_iso_date_from_date_object():
    """YAML parses bare YYYY-MM-DD as a date object; should pass through."""
    d = date(2026, 5, 10)
    assert parse_iso_date(d) == d


def test_parse_iso_date_invalid_raises():
    try:
        parse_iso_date("not-a-date")
    except ValueError:
        return
    raise AssertionError("expected ValueError on garbage input")


def test_parse_iso_date_none_raises():
    try:
        parse_iso_date(None)
    except ValueError:
        return
    raise AssertionError("expected ValueError on None input")


# ---------------------------------------------------------------------------
# validate_schedule
# ---------------------------------------------------------------------------

_MINIMAL_VALID_SCHEDULE = {
    "course": {
        "name": "Sample Course",
        "code": "SMPL 101",
        "base_url": "https://example.instructure.com",
        "course_id": 12345,
    },
    "weeks": [
        {"week": 1, "title": "Week 01", "start": "2026-04-18", "end": "2026-04-24"},
    ],
}


def test_validate_minimal_valid_schedule():
    assert validate_schedule(_MINIMAL_VALID_SCHEDULE) == []


def test_validate_missing_course_block():
    errors = validate_schedule({"weeks": _MINIMAL_VALID_SCHEDULE["weeks"]})
    assert any("course" in e for e in errors)


def test_validate_missing_course_fields():
    bad = {"course": {"name": "x"}, "weeks": _MINIMAL_VALID_SCHEDULE["weeks"]}
    errors = validate_schedule(bad)
    assert any("course.code" in e for e in errors)
    assert any("course.base_url" in e for e in errors)
    assert any("course.course_id" in e for e in errors)


def test_validate_empty_weeks():
    bad = {"course": _MINIMAL_VALID_SCHEDULE["course"], "weeks": []}
    errors = validate_schedule(bad)
    assert any("weeks" in e for e in errors)


def test_validate_missing_week_fields():
    bad = {
        "course": _MINIMAL_VALID_SCHEDULE["course"],
        "weeks": [{"week": 1, "title": "x"}],  # missing start, end
    }
    errors = validate_schedule(bad)
    assert any("start" in e for e in errors)
    assert any("end" in e for e in errors)


def test_validate_malformed_date_in_week():
    bad = {
        "course": _MINIMAL_VALID_SCHEDULE["course"],
        "weeks": [
            {"week": 1, "title": "x", "start": "garbage", "end": "2026-04-24"},
        ],
    }
    errors = validate_schedule(bad)
    assert any("date parse error" in e for e in errors)


# ---------------------------------------------------------------------------
# pick_current_week — the load-bearing logic
# ---------------------------------------------------------------------------

_THREE_WEEKS = [
    {"week": 1, "title": "Week 01", "start": "2026-04-18", "end": "2026-04-24"},
    {"week": 2, "title": "Week 02", "start": "2026-04-25", "end": "2026-05-01"},
    {"week": 3, "title": "Week 03", "start": "2026-05-02", "end": "2026-05-08"},
]


def test_pick_current_week_first_day():
    assert pick_current_week(_THREE_WEEKS, date(2026, 4, 18))["week"] == 1


def test_pick_current_week_mid_week():
    assert pick_current_week(_THREE_WEEKS, date(2026, 4, 28))["week"] == 2


def test_pick_current_week_last_day():
    assert pick_current_week(_THREE_WEEKS, date(2026, 5, 8))["week"] == 3


def test_pick_current_week_before_term():
    """Pre-term: no week matches — return None."""
    assert pick_current_week(_THREE_WEEKS, date(2026, 4, 17)) is None


def test_pick_current_week_after_term():
    """Post-term: no week matches — return None."""
    assert pick_current_week(_THREE_WEEKS, date(2026, 5, 9)) is None


def test_pick_current_week_gap_in_schedule_returns_none():
    """Gap between weeks (Sat-Sun unscheduled) → no match → None."""
    gappy = [
        {"week": 1, "title": "Wk1", "start": "2026-04-18", "end": "2026-04-22"},
        {"week": 2, "title": "Wk2", "start": "2026-04-25", "end": "2026-04-29"},
    ]
    # Wednesday in the gap
    assert pick_current_week(gappy, date(2026, 4, 23)) is None


def test_pick_current_week_skips_malformed_dates():
    """A week with garbage dates is skipped, not crashed on."""
    weeks = [
        {"week": 1, "title": "x", "start": "garbage", "end": "garbage"},
        {"week": 2, "title": "y", "start": "2026-04-25", "end": "2026-05-01"},
    ]
    result = pick_current_week(weeks, date(2026, 4, 28))
    assert result["week"] == 2


# ---------------------------------------------------------------------------
# build_module_href
# ---------------------------------------------------------------------------

def test_build_module_href_from_components():
    course = {"base_url": "https://example.instructure.com", "course_id": 999}
    week = {"module_id": 42}
    assert build_module_href(course, week) == "https://example.instructure.com/courses/999/modules/42"


def test_build_module_href_explicit_href_wins():
    """Per-week `href` override takes precedence over the computed URL."""
    course = {"base_url": "https://example.instructure.com", "course_id": 999}
    week = {"module_id": 42, "href": "https://other.example.com/path"}
    assert build_module_href(course, week) == "https://other.example.com/path"


def test_build_module_href_no_module_id_returns_hash():
    """Without a module_id + without an explicit href: return '#' so the
    caller can suppress the link."""
    course = {"base_url": "https://example.instructure.com", "course_id": 999}
    week = {"title": "Week 1"}
    assert build_module_href(course, week) == "#"


# ---------------------------------------------------------------------------
# render_homepage — output-shape assertions, not exact HTML
# ---------------------------------------------------------------------------

def test_render_includes_course_header():
    html = render_homepage(_MINIMAL_VALID_SCHEDULE, date(2026, 4, 20))
    assert "Sample Course" in html
    assert "SMPL 101" in html


def test_render_styles_are_inline_attributes_canvas_keeps():
    """#908: Canvas removes a <style> block and the `open` attribute of <details>,
    so every style is an inline attribute, no external <link> either."""
    html = render_homepage({"course": _MINIMAL_VALID_SCHEDULE["course"],
                            "weeks": _THREE_WEEKS}, date(2026, 4, 28))
    assert "<style" not in html.lower()
    assert "<link " not in html
    assert not re.search(r"<details[^>]*\bopen\b", html)
    assert 'class="ct-homepage" style="' in html


# The style properties Canvas's HTML filter keeps (canvas_sanitize's css properties,
# the ones this page could use). Anything else is removed from the stored page.
_CANVAS_KEEPS = {
    "background", "border", "border-radius", "color", "cursor", "display", "font",
    "font-family", "font-size", "gap", "grid-template-columns", "height", "line-height",
    "list-style", "margin", "margin-bottom", "margin-right", "margin-top", "max-width", "padding",
    "text-align", "text-decoration", "width"}


def test_every_inline_style_property_is_one_canvas_keeps():
    html = render_homepage({**_MINIMAL_VALID_SCHEDULE, "weeks": _THREE_WEEKS,
                            "quick_links": [{"title": "Syllabus", "href": "/s", "icon": "x"}],
                            "course": {**_MINIMAL_VALID_SCHEDULE["course"],
                                       "banner_url": "https://example.com/b.jpg"}},
                           date(2026, 4, 28))
    used = {decl.split(":", 1)[0].strip()
            for style in re.findall(r'style="([^"]*)"', html)
            for decl in style.split(";") if decl.strip()}
    assert used and used <= _CANVAS_KEEPS, used - _CANVAS_KEEPS


def test_dates_are_written_the_same_way_on_every_system():
    """#908: `%-d` raises on Windows and the dates line was dropped; the dates are
    built without it."""
    html = render_homepage({"course": _MINIMAL_VALID_SCHEDULE["course"],
                            "weeks": _THREE_WEEKS}, date(2026, 4, 28))
    assert "Apr 18 – Apr 24, 2026" in html
    assert chb._short_date(date(2026, 5, 3)) == "May 3"


def test_render_no_javascript():
    """Pure HTML+CSS guarantee — no <script>, no inline event handlers."""
    html = render_homepage(_MINIMAL_VALID_SCHEDULE, date(2026, 4, 20))
    assert "<script" not in html
    assert "onclick=" not in html
    assert "onload=" not in html


def test_render_shows_current_week_open_without_details():
    """The week matching today is its own open block marked "This week" (#908:
    Canvas drops `open`); the others stay collapsible."""
    schedule = {
        "course": _MINIMAL_VALID_SCHEDULE["course"],
        "weeks": _THREE_WEEKS,
    }
    html = render_homepage(schedule, date(2026, 4, 28))  # week 2
    assert '<div id="week-2" class="ct-week current"' in html
    assert "<strong>This week: " in html
    assert '<details id="week-1" class="ct-week"' in html
    assert '<details id="week-3" class="ct-week"' in html
    assert '<details id="week-2"' not in html


def test_render_no_week_open_when_pre_term():
    """Pre-term: no week matches, no `<details open>` anywhere."""
    schedule = {
        "course": _MINIMAL_VALID_SCHEDULE["course"],
        "weeks": _THREE_WEEKS,
    }
    html = render_homepage(schedule, date(2026, 4, 17))
    assert "This week" not in html and "ct-week current" not in html


def test_render_marks_current_week_button():
    """The current week's button is highlighted and says so in its text."""
    schedule = {
        "course": _MINIMAL_VALID_SCHEDULE["course"],
        "weeks": _THREE_WEEKS,
    }
    html = render_homepage(schedule, date(2026, 5, 5))  # week 3
    assert re.search(r'<a href="#week-3" class="current" style="background: #FFD700;[^"]*">'
                     r'<strong>Week 3 \(this week\)</strong></a>', html)
    assert re.search(r'<a href="#week-1" class="" style="[^"]*"><strong>Week 1</strong></a>',
                     html)


def test_render_quick_links_appear():
    schedule = {
        **_MINIMAL_VALID_SCHEDULE,
        "quick_links": [
            {"title": "Syllabus", "href": "/syllabus", "icon": "📄"},
        ],
    }
    html = render_homepage(schedule, date(2026, 4, 20))
    assert "Syllabus" in html
    assert "/syllabus" in html
    assert "📄" in html


def test_render_banner_appears_when_set():
    schedule = {
        **_MINIMAL_VALID_SCHEDULE,
        "course": {
            **_MINIMAL_VALID_SCHEDULE["course"],
            "banner_url": "https://example.com/banner.jpg",
        },
    }
    html = render_homepage(schedule, date(2026, 4, 20))
    assert "https://example.com/banner.jpg" in html
    assert 'class="ct-banner"' in html


def test_render_banner_skipped_when_not_set():
    html = render_homepage(_MINIMAL_VALID_SCHEDULE, date(2026, 4, 20))
    assert 'class="ct-banner"' not in html


def test_render_style_overrides_applied():
    """Custom colors flow through the inline styles."""
    schedule = {
        **_MINIMAL_VALID_SCHEDULE,
        "style": {"primary_color": "#003366", "current_color": "#FF6600"},
    }
    html = render_homepage(schedule, date(2026, 4, 20))
    assert "#003366" in html
    assert "#FF6600" in html


# ---------------------------------------------------------------------------
# _html_escape (defensive)
# ---------------------------------------------------------------------------

def test_html_escape_basic():
    assert _html_escape("<script>") == "&lt;script&gt;"
    assert _html_escape('a & b') == "a &amp; b"
    assert _html_escape('"quoted"') == "&quot;quoted&quot;"


def test_html_escape_none_returns_empty():
    assert _html_escape(None) == ""


def test_html_escape_non_string():
    """Numbers, etc., get str()'d safely."""
    assert _html_escape(42) == "42"


# ---------------------------------------------------------------------------
# updating the front page (push_homepage_to_canvas) — #471: title on create, --allow-enrolled, error body
# ---------------------------------------------------------------------------


class _Resp:
    def __init__(self, status, payload=None, text=""):
        self.status_code, self._payload, self.text = status, payload or {}, text
        self.ok = 200 <= status < 300

    def json(self):
        return self._payload


def _fake_canvas(monkeypatch, front_page_status=200, put_resp=None):
    calls = {"put": None, "guard": None, "order": []}
    monkeypatch.setenv("CANVAS_API_TOKEN", "t")
    monkeypatch.setenv("CANVAS_BASE_URL", "https://x.instructure.com")
    def get(url, **kw):
        calls["order"].append("get")
        return _Resp(front_page_status, {"title": "Welcome"})
    monkeypatch.setattr(chb.requests, "get", get)

    def put(url, data=None, **kw):
        calls["order"].append("put")
        calls["put"] = data
        return put_resp or _Resp(200, {"html_url": "https://x/courses/1/pages/home"})
    monkeypatch.setattr(chb.requests, "put", put)

    def guard(base, headers, cid, mode, allow_override=False, **kw):
        calls["order"].append("guard")
        calls["guard"] = allow_override
    monkeypatch.setattr(chb, "guard_enforce", guard)
    return calls


def test_update_sends_a_title_when_the_course_has_no_front_page(monkeypatch):
    """#471: Canvas refuses to CREATE a front page without a title (400)."""
    calls = _fake_canvas(monkeypatch, front_page_status=404)
    chb.push_homepage_to_canvas("<p>x</p>", 1)
    assert calls["put"]["wiki_page[title]"] == "Home"


def test_update_keeps_an_existing_front_page_title(monkeypatch):
    """Sending a title on update renames the page and changes its URL, so
    links to it break. Leave it out unless asked."""
    calls = _fake_canvas(monkeypatch, front_page_status=200)
    chb.push_homepage_to_canvas("<p>x</p>", 1)
    assert "wiki_page[title]" not in calls["put"]


def test_update_uses_an_explicit_title(monkeypatch):
    calls = _fake_canvas(monkeypatch, front_page_status=200)
    chb.push_homepage_to_canvas("<p>x</p>", 1, title="Start Here")
    assert calls["put"]["wiki_page[title]"] == "Start Here"


def test_update_passes_allow_enrolled_to_the_course_guard(monkeypatch):
    calls = _fake_canvas(monkeypatch)
    chb.push_homepage_to_canvas("<p>x</p>", 1)
    assert calls["guard"] is False
    chb.push_homepage_to_canvas("<p>x</p>", 1, allow_enrolled=True)
    assert calls["guard"] is True


def test_update_runs_the_course_guard_before_any_canvas_request(monkeypatch):
    calls = _fake_canvas(monkeypatch, front_page_status=404)
    chb.push_homepage_to_canvas("<p>x</p>", 1)
    assert calls["order"] == ["guard", "get", "put"]


def test_update_error_includes_canvas_response_body(monkeypatch):
    body = '{"errors":{"title":[{"message":"title cannot be blank"}]}}'
    _fake_canvas(monkeypatch, put_resp=_Resp(400, text=body))
    with pytest.raises(RuntimeError, match="title cannot be blank"):
        chb.push_homepage_to_canvas("<p>x</p>", 1)


def test_cli_has_allow_enrolled_and_title_flags(capsys, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["course_homepage_build.py", "--help"])
    with pytest.raises(SystemExit):
        chb.main()
    out = capsys.readouterr().out
    assert "--allow-enrolled" in out and "--title" in out


# Attributes Canvas's page sanitizer keeps (canvas_sanitize.rb, read 2026-12-17): it
# dropped aria-current in a local round trip (#912), so only these are written.
_CANVAS_KEEPS_ATTRS = {"href", "class", "style", "id", "aria-label", "aria-hidden", "src",
                      "alt"}


def test_every_attribute_written_is_one_canvas_keeps():
    """With every option the example schedule shows: banner, quick links with icons."""
    example = Path(__file__).resolve().parents[1] / "agents" / "templates" / \
        "course_homepage" / "schedule.example.yml"
    schedule = chb.yaml.safe_load(example.read_text())
    schedule["course"]["banner_url"] = "https://example.invalid/banner.png"
    assert schedule.get("quick_links"), "the example lost its quick links"
    html = render_homepage(schedule, date(2026, 5, 5))
    used = set(re.findall(r'\s([a-z-]+)="', html))
    assert used and used <= _CANVAS_KEEPS_ATTRS, used - _CANVAS_KEEPS_ATTRS

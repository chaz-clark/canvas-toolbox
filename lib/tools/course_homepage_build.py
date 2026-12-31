"""course_homepage_build.py — generate a Canvas course home page from a schedule file.

The DesignPLUS-free replacement for the "module list on the home page that
auto-tracks the current week" pattern. Pure HTML + inline styles — no
JavaScript in the rendered page, no DesignPLUS dependencies, no
account-level CSS injection required.

THE MODEL
  The instructor maintains `schedule.yml` (one per course-section)
  with the semester's week-by-week structure. This tool reads the
  schedule + today's date, renders a static HTML home page with the
  matching week shown open and highlighted, and writes it into the
  course folder's home page (#912). The course's update sends it, or
  `--apply` does at once; Canvas gets a front page if it has none.
  Outside a course folder the page prints, and `--apply` writes the
  front page directly.

  Re-run whenever the "current week" should change — manually (Monday
  morning routine), via local cron, or via a GitHub Actions scheduled
  workflow. The page is static at render time; the regeneration is
  the cadence-controlled refresh.

PURE-CSS BEHAVIOR
  - Block buttons at top — anchor-jump links to each week's section
    (`<a href="#week-04">`). The current week's button is highlighted
    and says "(this week)".
  - Sections below — the current week is shown open, in its own
    highlighted block headed "This week:"; the others are `<details>`
    collapsibles.
  - Every style is an inline `style` attribute: Canvas removes a
    <style> block and the `open` attribute of <details> (#908).
  - No JavaScript in the rendered page; the only "dynamic" part is
    the build-time selection of which week is current.

USAGE
  # Bootstrap a schedule file from the course's current modules
  uv run python lib/tools/course_homepage_build.py \\
      --bootstrap-from-canvas --course-id 415138 \\
      --output schedule.yml

  # Build the home page into the course folder (default today's date)
  uv run python lib/tools/course_homepage_build.py --schedule schedule.yml

  # Render for a specific date (e.g., preview what week 4's page looks like)
  uv run python lib/tools/course_homepage_build.py \\
      --schedule schedule.yml --output homepage.html \\
      --date 2026-05-10

  # Build it into the course folder and update Canvas with it
  # (the course's update; honors canvas_course_guard's enrolled-course write-gate)
  uv run python lib/tools/course_homepage_build.py \\
      --schedule schedule.yml --apply

EXIT CODES
  0  rendered (or applied) successfully
  1  setup / config / Canvas error
  2  the schedule.yml is malformed or missing required fields

FERPA
  Reads modules + their unlock dates from the Canvas API. NO student
  data touched. The rendered HTML contains module names + dates only.
"""
from __future__ import annotations

import argparse
from _write_flag import add_write_flag  # #585: flags that change Canvas

try:
    from _env_loader import force_utf8_console
except ImportError:
    def force_utf8_console() -> None:
        pass  # No-op if _env_loader not available
import json
import os
import subprocess
import sys
from datetime import date, datetime
from pathlib import Path

import requests
import _canvas_retry as _cr  # a dropped connection never ends a run partway (#445)
import yaml

try:
    from __toolbox_version__ import __version__
except ImportError:
    __version__ = "0.0.0+unknown"

try:
    from _env_loader import load_env
    load_env()
except ImportError:
    pass

import _folders
from _sync_state import _file_hash
from canvas_course_guard import enforce as guard_enforce


_TIMEOUT = 30


# ---------------------------------------------------------------------------
# Pure-logic helpers (testable without Canvas API / filesystem)
# ---------------------------------------------------------------------------

def parse_iso_date(s) -> date:
    """Accept a YAML date object OR an ISO-8601 string OR a datetime. Return
    a date. Raises ValueError on garbage."""
    if isinstance(s, date) and not isinstance(s, datetime):
        return s
    if isinstance(s, datetime):
        return s.date()
    if isinstance(s, str):
        return date.fromisoformat(s)
    raise ValueError(f"cannot parse as date: {s!r}")


def validate_schedule(schedule: dict) -> list[str]:
    """Return a list of validation errors. Empty list = valid."""
    errors: list[str] = []
    if not isinstance(schedule, dict):
        return ["schedule is not a dict at top level"]

    course = schedule.get("course")
    if not isinstance(course, dict):
        errors.append("missing or non-dict `course` block")
    else:
        for field in ("name", "code", "base_url", "course_id"):
            if not course.get(field):
                errors.append(f"course.{field} is required")

    weeks = schedule.get("weeks")
    if not isinstance(weeks, list) or not weeks:
        errors.append("missing or empty `weeks` list")
        return errors

    for i, w in enumerate(weeks):
        if not isinstance(w, dict):
            errors.append(f"weeks[{i}] is not a dict")
            continue
        for field in ("week", "title", "start", "end"):
            if field not in w:
                errors.append(f"weeks[{i}].{field} is required")
        try:
            if "start" in w:
                parse_iso_date(w["start"])
            if "end" in w:
                parse_iso_date(w["end"])
        except ValueError as e:
            errors.append(f"weeks[{i}] date parse error: {e}")
    return errors


def pick_current_week(weeks: list[dict], today: date) -> dict | None:
    """Find the week whose start <= today <= end. Returns the week dict,
    or None if no week matches (pre-term, post-term, gap between weeks)."""
    for w in weeks:
        try:
            start = parse_iso_date(w["start"])
            end = parse_iso_date(w["end"])
        except (ValueError, KeyError):
            continue
        if start <= today <= end:
            return w
    return None


def build_module_href(course_block: dict, week: dict) -> str:
    """Compute the Canvas URL for a week's module. If the week dict carries
    `href` use that; otherwise build from base_url + course_id + module_id."""
    if week.get("href"):
        return week["href"]
    base = course_block.get("base_url", "").rstrip("/")
    cid = course_block.get("course_id")
    mid = week.get("module_id")
    if base and cid and mid:
        return f"{base}/courses/{cid}/modules/{mid}"
    return "#"  # caller can pick this up as "no link"


# ---------------------------------------------------------------------------
# Styles — inline `style` attributes only (#908). Canvas's HTML filter removes a
# <style> block and the `open` attribute of <details>, and keeps only some style
# properties: background, border, border-radius, color, display, font-family,
# font-size, gap, grid-template-columns, margin, padding, text-align,
# text-decoration and a few more. font-weight, box-shadow, letter-spacing and
# transition are removed, so bold text is <strong>.
# ---------------------------------------------------------------------------

def _styles(style: dict) -> dict[str, str]:
    """The inline style for each part of the page, with the schedule's colors."""
    primary = style.get("primary_color", "#800000")
    secondary = style.get("secondary_color", "#f5f5f5")
    current = style.get("current_color", "#FFD700")
    font = style.get("font_family",
                     "system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif")
    tile = (f"background: {secondary}; color: #1a1a1a; text-decoration: none; "
            "border: 1px solid #d0d0d0; border-radius: 6px;")
    return {
        "page": (f"font-family: {font}; max-width: 1100px; margin: 0 auto; "
                 "padding: 16px; color: #1a1a1a;"),
        "header": (f"background: {primary}; color: #fff; padding: 16px 24px; "
                   "border-radius: 8px; margin-bottom: 16px;"),
        "h2": "margin: 0; font-size: 1.6rem; color: #fff;",
        "code": ("display: inline-block; background: rgba(255,255,255,0.18); "
                 "padding: 2px 10px; border-radius: 4px; margin-right: 12px; "
                 "font-size: 0.85rem;"),
        "banner": ("width: 100%; height: auto; border-radius: 8px; "
                   "margin-bottom: 16px; display: block;"),
        "quick_links": ("display: grid; grid-template-columns: repeat(auto-fit, "
                        "minmax(180px, 1fr)); gap: 12px; margin-bottom: 24px;"),
        "quick_link": tile + " padding: 14px 18px; display: block;",
        "icon": "font-size: 1.2rem; line-height: 1; margin-right: 10px;",
        "week_buttons": ("display: grid; grid-template-columns: repeat(auto-fit, "
                         "minmax(140px, 1fr)); gap: 8px; margin-bottom: 24px;"),
        "week_button": tile + " padding: 14px 10px; text-align: center; display: block;",
        "week_button_current": (f"background: {current}; color: #1a1a1a; "
                                "text-decoration: none; border: 2px solid #a8861f; "
                                "border-radius: 6px; padding: 13px 9px; "
                                "text-align: center; display: block;"),
        "week": ("border: 1px solid #d0d0d0; border-radius: 6px; margin-bottom: 10px; "
                 "background: #fff;"),
        "week_current": (f"border: 3px solid {primary}; border-radius: 6px; "
                         "margin-bottom: 10px; background: #fff;"),
        "summary": "cursor: pointer; padding: 14px 18px; font-size: 1.05rem;",
        "current_title": f"padding: 14px 18px 8px; font-size: 1.05rem; color: {primary};",
        "body": "padding: 0 18px 16px; font-size: 0.95rem; line-height: 1.5;",
        "dates": "color: #555; font-size: 0.85rem; margin-bottom: 8px;",
        "week_summary": "margin-bottom: 12px;",
        "link": (f"display: inline-block; color: {primary}; text-decoration: none; "
                 f"padding: 6px 12px; border: 1px solid {primary}; border-radius: 4px;"),
        "footer": ("color: #777; font-size: 0.8rem; text-align: center; "
                   "margin-top: 24px;"),
    }


def _short_date(d: date, year: bool = False) -> str:
    """"Apr 8" (or "Apr 8, 2026"), the same on every system: `%-d` isn't
    understood on Windows (#908)."""
    return f"{d:%b} {d.day}" + (f", {d.year}" if year else "")


# ---------------------------------------------------------------------------
# Render
# ---------------------------------------------------------------------------

def render_homepage(schedule: dict, today: date) -> str:
    """Pure rendering — schedule + today's date → HTML string. No Canvas API.

    Every style is an inline `style` attribute, and the current week is shown
    open as its own highlighted block marked "This week" rather than through
    <details open>, because Canvas keeps neither a <style> block nor `open`.
    """
    course = schedule["course"]
    weeks = schedule["weeks"]
    st = {k: _html_escape(v) for k, v in _styles(schedule.get("style") or {}).items()}
    quick_links = schedule.get("quick_links") or []
    current_week = pick_current_week(weeks, today)

    def is_current(w: dict) -> bool:
        return current_week is not None and w.get("week") == current_week.get("week")

    parts: list[str] = [f'<div class="ct-homepage" style="{st["page"]}">']

    # Header
    parts.append(f'  <div class="ct-header" style="{st["header"]}">')
    parts.append(f'    <h2 style="{st["h2"]}"><span class="ct-code" style="{st["code"]}">'
                 f'{_html_escape(course["code"])}</span>'
                 f'{_html_escape(course["name"].replace(course.get("code","") + " — ", ""))}</h2>')
    parts.append('  </div>')

    # Banner (optional)
    if course.get("banner_url"):
        parts.append(f'  <img class="ct-banner" style="{st["banner"]}" '
                     f'src="{_html_escape(course["banner_url"])}" '
                     f'alt="{_html_escape(course["name"])} banner">')

    # Quick links
    if quick_links:
        parts.append(f'  <nav class="ct-quick-links" style="{st["quick_links"]}" '
                     'aria-label="Quick links">')
        for ql in quick_links:
            icon = ql.get("icon", "")
            icon_html = (f'<span class="ct-icon" style="{st["icon"]}" aria-hidden="true">'
                         f'{_html_escape(icon)}</span>') if icon else ""
            parts.append(f'    <a href="{_html_escape(ql.get("href","#"))}" '
                         f'style="{st["quick_link"]}">'
                         f'{icon_html}{_html_escape(ql.get("title",""))}</a>')
        parts.append('  </nav>')

    # Week buttons (anchor-jump nav)
    parts.append(f'  <nav class="ct-week-buttons" style="{st["week_buttons"]}" '
                 'aria-label="Week navigation">')
    for w in weeks:
        wk_id = f"week-{w.get('week', '?')}"
        label = _html_escape(f"Week {w.get('week', '?')}")
        if is_current(w):
            parts.append(f'    <a href="#{wk_id}" class="current" '
                         f'style="{st["week_button_current"]}">'
                         # The text says "this week": Canvas drops aria-current (#912).
                         f'<strong>{label} (this week)</strong></a>')
        else:
            parts.append(f'    <a href="#{wk_id}" class="" style="{st["week_button"]}">'
                         f'<strong>{label}</strong></a>')
    parts.append('  </nav>')

    # Week sections: the current week shown open, the others collapsible
    parts.append('  <section class="ct-weeks">')
    for w in weeks:
        wk_id = f"week-{w.get('week', '?')}"
        title = _html_escape(w.get("title", f"Week {w.get('week','?')}"))
        href = build_module_href(course, w)
        try:
            dates = (f"{_short_date(parse_iso_date(w['start']))} – "
                     f"{_short_date(parse_iso_date(w['end']), year=True)}")
        except (ValueError, KeyError):
            dates = ""
        summary_text = w.get("summary", "")

        body = [f'      <div class="ct-week-body" style="{st["body"]}">']
        if dates:
            body.append(f'        <div class="ct-week-dates" style="{st["dates"]}">'
                        f'{_html_escape(dates)}</div>')
        if summary_text:
            body.append(f'        <div class="ct-week-summary" style="{st["week_summary"]}">'
                        f'{_html_escape(summary_text)}</div>')
        if href != "#":
            body.append(f'        <a class="ct-week-link" style="{st["link"]}" '
                        f'href="{_html_escape(href)}">Open the {title} module →</a>')
        body.append('      </div>')

        if is_current(w):
            parts.append(f'    <div id="{wk_id}" class="ct-week current" '
                         f'style="{st["week_current"]}">')
            parts.append(f'      <div class="ct-week-title" style="{st["current_title"]}">'
                         f'<strong>This week: {title}</strong></div>')
            parts += body
            parts.append('    </div>')
        else:
            parts.append(f'    <details id="{wk_id}" class="ct-week" style="{st["week"]}">')
            parts.append(f'      <summary style="{st["summary"]}"><strong>{title}</strong>'
                         '</summary>')
            parts += body
            parts.append('    </details>')
    parts.append('  </section>')

    # Footer (rendering provenance — useful for debugging cron drift)
    parts.append(f'  <div class="ct-footer" style="{st["footer"]}">Last rendered: '
                 f'{today.isoformat()} · canvas-toolbox v{__version__}</div>')
    parts.append('</div>')
    return "\n".join(parts)


def _html_escape(s) -> str:
    """Lightweight HTML escape — sufficient for the values we control (no
    arbitrary user input flows into here; schedule.yml is operator-authored)."""
    if s is None:
        return ""
    s = str(s)
    return (s.replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
            .replace('"', "&quot;"))


# ---------------------------------------------------------------------------
# Canvas API helpers (subprocess-shaped; not heavily unit-tested)
# ---------------------------------------------------------------------------

def _env_canvas() -> tuple[str, str]:
    tok = os.environ.get("CANVAS_API_TOKEN", "")
    base = os.environ.get("CANVAS_BASE_URL", "").rstrip("/")
    if base and not base.startswith("http"):
        base = "https://" + base
    return tok, base


def fetch_course_modules(base: str, headers: dict, course_id: int) -> list[dict]:
    """Pull modules with their date fields. Used for --bootstrap-from-canvas."""
    out: list[dict] = []
    url = f"{base}/api/v1/courses/{course_id}/modules"
    params = {"per_page": 100}
    while url:
        r = requests.get(url, headers=headers, params=params, timeout=_TIMEOUT)
        r.raise_for_status()
        page = r.json()
        if isinstance(page, list):
            out.extend(page)
        link = r.headers.get("Link", "")
        next_url = None
        for part in link.split(","):
            if 'rel="next"' in part:
                next_url = part.split(";")[0].strip().strip("<>")
        url = next_url
        params = None
    return out


def fetch_course_info(base: str, headers: dict, course_id: int) -> dict:
    """Fetch the course's name/code for the bootstrap helper."""
    r = requests.get(f"{base}/api/v1/courses/{course_id}", headers=headers, timeout=_TIMEOUT)
    r.raise_for_status()
    return r.json() or {}


def bootstrap_schedule_from_canvas(course_id: int) -> dict:
    """Generate a starter schedule.yml dict from the course's modules.

    Output may need hand-editing — Canvas's `unlock_at` / `lock_at` may not
    line up exactly with the semester structure the instructor intends;
    the bootstrap is a *starting point*, not a final spec."""
    tok, base = _env_canvas()
    if not tok or not base:
        raise RuntimeError("Missing CANVAS_API_TOKEN or CANVAS_BASE_URL in .env")
    headers = {"Authorization": f"Bearer {tok}"}

    course = fetch_course_info(base, headers, course_id)
    modules = fetch_course_modules(base, headers, course_id)

    weeks: list[dict] = []
    week_num = 0
    for m in modules:
        name = m.get("name") or ""
        # Skip non-week modules (front matter, resources, etc.)
        lname = name.lower()
        if not any(tok in lname for tok in ("week ", "wk ", "unit ")):
            continue
        week_num += 1
        unlock = m.get("unlock_at")
        # Canvas doesn't expose lock_at on Module; we use the NEXT module's
        # unlock_at as the lock boundary, with a 1-week default at the end.
        weeks.append({
            "week": week_num,
            "module_id": m.get("id"),
            "title": name,
            "_canvas_unlock_at": unlock,  # underscore prefix = operator should clean up
        })

    # Best-effort start/end pass — uses unlock_at where present, leaves
    # placeholders where not.
    for i, w in enumerate(weeks):
        unlock = w.pop("_canvas_unlock_at", None)
        if unlock:
            start = unlock[:10]
            w["start"] = start
            # End = next week's start - 1 day, OR start + 7 days
            if i + 1 < len(weeks):
                next_unlock = weeks[i + 1].get("_canvas_unlock_at") or ""
                if next_unlock:
                    next_start = parse_iso_date(next_unlock[:10])
                    from datetime import timedelta
                    w["end"] = (next_start - timedelta(days=1)).isoformat()
                else:
                    w["end"] = "<EDIT: end date>"
            else:
                w["end"] = "<EDIT: end date>"
        else:
            w["start"] = "<EDIT: start date YYYY-MM-DD>"
            w["end"] = "<EDIT: end date YYYY-MM-DD>"

    return {
        "course": {
            "name": course.get("name", ""),
            "code": course.get("course_code", ""),
            "base_url": base,
            "course_id": course_id,
        },
        "weeks": weeks,
    }


def push_homepage_to_canvas(html: str, course_id: int, title: str | None = None,
                            allow_enrolled: bool = False) -> str:
    """PUT the rendered HTML as the course's front page. Returns the page URL.

    Canvas refuses to CREATE a front page without a title (HTTP 400, #471), so
    a course with no front page gets `title` or "Home". An existing front page
    keeps its title unless `title` is passed: renaming a Canvas page changes
    its URL, which breaks links to it."""
    tok, base = _env_canvas()
    if not tok or not base:
        raise RuntimeError("Missing CANVAS_API_TOKEN or CANVAS_BASE_URL in .env")
    headers = {"Authorization": f"Bearer {tok}"}

    guard_enforce(base, headers, str(course_id), mode="write",
                  allow_override=allow_enrolled)

    url = f"{base}/api/v1/courses/{course_id}/front_page"
    data = {
        "wiki_page[body]": html,
        "wiki_page[published]": "true",
        "wiki_page[front_page]": "true",
    }
    if title:
        data["wiki_page[title]"] = title
    else:
        existing = requests.get(url, headers=headers, timeout=_TIMEOUT)
        if existing.status_code == 404:
            data["wiki_page[title]"] = "Home"
        elif not existing.ok:
            raise RuntimeError(f"Canvas returned HTTP {existing.status_code} "
                               f"reading the front page: {existing.text[:500]}")

    # Canvas API: PUT /api/v1/courses/:id/front_page
    r = _cr.answer("PUT", url, headers=headers, data=data, timeout=_TIMEOUT)
    if not r.ok:
        raise RuntimeError(r.text if isinstance(r, _cr.NoAnswer) else
                           f"Canvas returned HTTP {r.status_code}: {r.text[:500]}")
    return (r.json() or {}).get("html_url", f"{base}/courses/{course_id}")


course_folder_root = _folders.course_root  # moved there for #920


def course_folder_homepage(root: Path) -> Path:
    """The course folder's home page file: the one a refresh recorded, else homepage.html
    in the copy of the course from Canvas (#912)."""
    copy = root / _folders.folder("canvas", root)
    try:
        recorded = (json.loads((root / ".canvas" / "index.json").read_text(encoding="utf-8"))
                    .get("homepage") or {}).get("filepath")
    except (OSError, ValueError):
        recorded = None
    page = root / recorded if recorded else copy / "homepage.html"
    return page if page.parent.is_dir() else copy / "homepage.html"


def _sent(root: Path, page: Path) -> bool:
    """Whether the course folder records this home page as what Canvas has now."""
    try:
        meta = json.loads((root / ".canvas" / "index.json").read_text(encoding="utf-8")
                          ).get("homepage") or {}
    except (OSError, ValueError):
        return False
    return bool(meta) and (root / meta.get("filepath", "")).resolve() == page.resolve() \
        and meta.get("hash") == _file_hash(page)


def update_through_course_folder(root: Path, page: Path, allow_enrolled: bool) -> int:
    """Send the course folder's home page with the course's update (#912), so it's
    checked against changes made in Canvas (#646), like any other item. 0 only when
    the course folder then records the page as Canvas's."""
    cmd = [sys.executable, str(Path(__file__).with_name("canvas_sync.py")),
           "--update", str(page.relative_to(root))]
    if allow_enrolled:
        cmd.append("--allow-enrolled")
    sys.stdout.flush()  # its output after ours, in order (#962)
    code = subprocess.run(cmd, cwd=root, check=False).returncode
    if code == 0 and _sent(root, page):
        return 0
    print("The home page wasn't updated in Canvas; the lines above say why. It's in the "
          f"course folder ({page}) for the next update.", file=sys.stderr)
    return code or 1


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> int:
    force_utf8_console()  # Fix issue #123 — Windows cp1252 console crash

    ap = argparse.ArgumentParser(
        description=(
            "Generate a Canvas course home page from a schedule.yml. "
            "Pure HTML + inline CSS — DesignPLUS-free replacement for the "
            "module-list-on-home-page pattern. See "
            "lib/agents/knowledge/course_homepage_knowledge.md for the design."
        ),
    )
    ap.add_argument("--version", action="version",
                    version=f"%(prog)s {__version__}")
    ap.add_argument("--schedule", help="Path to schedule.yml")
    ap.add_argument("--output", help="Path to write the rendered HTML (default: the course "
                    "folder's home page, or the screen outside a course folder)")
    ap.add_argument("--date", help="Render the page as if today is this date "
                    "(YYYY-MM-DD; default: today). Useful for previewing.")
    add_write_flag(ap, "--apply", action="store_true",
                    help="Update Canvas with the home page: in a course folder, through "
                         "the course's update (it becomes the front page if Canvas has "
                         "none); elsewhere, directly to CANVAS_COURSE_ID's front page. "
                         "Honors canvas_course_guard's enrolled-course write-gate.")
    ap.add_argument("--course-id", type=int,
                    help="Canvas course ID (used by --apply and --bootstrap-from-canvas)")
    ap.add_argument("--title",
                    help="Front page title for --apply outside a course folder. "
                         "Default: keep the current title, or \"Home\" if the course has "
                         "no front page yet. Changing it changes the page's URL.")
    ap.add_argument("--allow-enrolled", action="store_true",
                    help="With --apply: proceed even if the course has enrolled "
                         "students. After a plain yes to the question the tool prints.")
    ap.add_argument("--bootstrap-from-canvas", action="store_true",
                    help="Generate a starter schedule.yml from the course's modules. "
                         "Requires --course-id and --output.")
    args = ap.parse_args()

    # ---- bootstrap mode ----
    if args.bootstrap_from_canvas:
        if not args.course_id:
            print("--bootstrap-from-canvas requires --course-id", file=sys.stderr)
            return 1
        if not args.output:
            print("--bootstrap-from-canvas requires --output <path>", file=sys.stderr)
            return 1
        try:
            schedule = bootstrap_schedule_from_canvas(args.course_id)
        except (requests.HTTPError, RuntimeError) as e:
            print(f"bootstrap failed: {e}", file=sys.stderr)
            return 1
        Path(args.output).write_text(
            "# Bootstrapped from Canvas — EDIT before using.\n"
            "# Hand-tune week titles, fill in <EDIT> dates, add quick_links + style.\n"
            "# See lib/agents/templates/course_homepage/schedule.example.yml for the schema.\n\n"
            + yaml.dump(schedule, sort_keys=False, allow_unicode=True),
            encoding="utf-8",
        )
        print(f"✓ Wrote starter schedule to {args.output}", file=sys.stderr)
        print(f"  {len(schedule.get('weeks', []))} weeks detected. "
              f"Review + edit before using.", file=sys.stderr)
        return 0

    # ---- render mode ----
    if not args.schedule:
        print("--schedule <path> is required (or use --bootstrap-from-canvas)", file=sys.stderr)
        return 1

    sched_path = Path(args.schedule)
    if not sched_path.exists():
        print(f"Schedule file not found: {sched_path}", file=sys.stderr)
        return 1

    try:
        schedule = yaml.safe_load(sched_path.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        print(f"YAML parse error in {sched_path}: {e}", file=sys.stderr)
        return 2

    errors = validate_schedule(schedule)
    if errors:
        print(f"Schedule validation failed ({len(errors)} errors):", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 2

    # Resolve the as-of date
    if args.date:
        try:
            today = parse_iso_date(args.date)
        except ValueError as e:
            print(f"--date parse error: {e}", file=sys.stderr)
            return 1
    else:
        today = date.today()

    html = render_homepage(schedule, today)
    current = pick_current_week(schedule["weeks"], today)
    if current:
        print(f"Rendered for {today}; current week = "
              f"#{current.get('week')} ({current.get('title','?')})",
              file=sys.stderr)
    else:
        print(f"Rendered for {today}; NO week matches "
              f"(pre-term, post-term, or gap between weeks). "
              f"All weeks render collapsed.", file=sys.stderr)

    # Write the output: into the course folder's home page unless told elsewhere (#912).
    # A preview (--date with no --apply) prints, so it never replaces the course's page.
    root = course_folder_root()
    folder_page = course_folder_homepage(root) if root else None
    into_folder = bool(folder_page) and (args.apply or not (args.output or args.date))
    env_cid = os.environ.get("CANVAS_COURSE_ID", "").strip()
    named = {str(c) for c in (args.course_id, schedule.get("course", {}).get("course_id"))
             if c}
    if args.apply and folder_page and env_cid and named - {env_cid}:
        print(f"This course folder is for course {env_cid}, but the schedule or command "
              f"names course {', '.join(sorted(named - {env_cid}))}, so nothing was sent.",
              file=sys.stderr)
        return 1
    if args.output:
        Path(args.output).write_text(html, encoding="utf-8")
        print(f"✓ Wrote HTML to {args.output}", file=sys.stderr)
    if into_folder and folder_page:
        folder_page.write_text(html, encoding="utf-8")
        print(f"✓ Wrote the home page into the course folder: {folder_page}",
              file=sys.stderr)
    elif not args.output:
        print(html)

    if not args.apply:
        if into_folder:
            print("  Canvas changes with the course's next update.", file=sys.stderr)
        token, base = _env_canvas()
        target = str(args.course_id or schedule.get("course", {}).get("course_id") or env_cid)
        if token and base and target.isdigit():  # who sees it, before anyone approves (#1164)
            guard_enforce(base, {"Authorization": f"Bearer {token}"}, target, mode="preview",
                          allow_override=args.allow_enrolled)
        return 0
    if root and folder_page:
        if args.title:
            print("  The title you gave is used only outside a course folder; the page "
                  "keeps its title in Canvas (or \"Home\" if Canvas has none yet).",
                  file=sys.stderr)
        return update_through_course_folder(root, folder_page, args.allow_enrolled)

    # Outside a course folder: straight to Canvas's front page (the one exception).
    cid = args.course_id or schedule.get("course", {}).get("course_id")
    if not cid:
        cid_env = os.environ.get("CANVAS_COURSE_ID", "").strip()
        try:
            cid = int(cid_env) if cid_env else None
        except ValueError:
            cid = None
    if not cid:
        print("--apply: no course_id resolved. Pass --course-id, "
              "set CANVAS_COURSE_ID in env, or fill course.course_id "
              "in schedule.yml.", file=sys.stderr)
        return 1
    print(f"  No copy of the course from Canvas here (a refresh makes one), so updating "
          f"Canvas course {cid}'s front page directly...", file=sys.stderr)
    try:
        url = push_homepage_to_canvas(html, cid, title=args.title,
                                      allow_enrolled=args.allow_enrolled)
    except (requests.HTTPError, RuntimeError) as e:
        print(f"  ✗ update failed: {e}", file=sys.stderr)
        return 1
    print(f"  ✓ Updated. View at: {url}", file=sys.stderr)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())

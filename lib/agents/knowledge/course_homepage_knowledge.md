---
name: course_homepage_knowledge
version: "0.1"
last_updated: 2026-06-22
description: Pure-HTML/CSS Canvas course home page generator (DesignPLUS-free) — reads a schedule.yml + today's date and renders a static home page with the current week pre-expanded, auto-tracked via regenerate-on-cadence rather than runtime JS.
skill_type: knowledge
shape: reference
scope: "Design rationale + when-to-use for course_homepage_build.py — the HTML/CSS-native, DesignPLUS-free, regenerate-on-cadence home-page pattern."
consumed_by:
  - lib/tools/course_homepage_build.py
companion_json_deprecated: "2026-07-16 - authored as YAML frontmatter (JSON purge convention)"
runtime_strategy: read_at_runtime
metadata:
  knowledge_id: course_homepage_knowledge
  topic: canvas-page-generation
  precipitating_event: "2026-06-22 — BYUI moving off DesignPLUS for cost savings; need an HTML/CSS-native course-home-page tool"
---

# Course-homepage generation — pure HTML/CSS, DesignPLUS-free

## When to use this knowledge file

When an instructor (or an agent acting on an instructor's behalf) wants a Canvas course home page that:

- Has block-button navigation to each week's module
- Pre-expands the **current week** based on today's date
- Renders cleanly in Canvas without DesignPLUS (CIDI Labs) licensing or account-level CSS/JS injection
- Survives Canvas's WYSIWYG editor on re-edits (no fragile `:target` or radio-hack CSS)
- Auto-tracks the semester via a scheduled regenerate rather than runtime JavaScript

The accompanying tool is `lib/tools/course_homepage_build.py`. This knowledge file is the design rationale + when to use it + how to teach an instructor to use it.

## The pattern this replaces

DesignPLUS (CIDI Labs) ships a `dp-module-list dp-auto-update` pattern that:
1. Renders a styled module list on the home page
2. Auto-refreshes the list via JavaScript at page load by hitting the Canvas API

Without DesignPLUS, the second behavior requires either:
- Custom JavaScript in the page body (Canvas sandboxes / strips most page-body JS, plus FERPA + portability concerns)
- An account-level CSS+JS injection — same cost+lock-in shape as DesignPLUS

This knowledge file's pattern picks a third path: **the page is static at render time; "the current week" is baked in at build time; regenerate the page on a cadence to keep it fresh.**

## The model

```
schedule.yml (one per course-section, semester-long structure)
        │
        ▼
course_homepage_build.py reads schedule + today's date
        │
        ▼
Pure HTML + inline style attributes, current week shown open and highlighted
        │
        ▼
Written into the course folder's home page; the course's update sends it (or --apply does)
```

The regenerate trigger is the operator's choice:

| Trigger | Cadence | Pros | Cons |
|---|---|---|---|
| Manual `--apply` on Monday morning | Weekly | Zero infrastructure; instructor is paying attention then anyway | Depends on instructor habit |
| Local cron on operator's machine | Daily / hourly | Hands-off if their machine is on | Machine-on dependency |
| GitHub Actions scheduled workflow | Configurable | Cloud-run; reliable | Needs Canvas token as repo secret; cloud dependency |

The page itself contains NO JavaScript. Pure HTML + inline `<style>` block. Robust in Canvas's WYSIWYG editor.

## The schedule.yml schema (the source of truth)

One file per course-section. Lives in the consumer repo (the instructor's repo that vendors canvas-toolbox), NOT in canvas-toolbox itself — it's per-course state.

```yaml
course:
  name: "REL 130 — Missionary Preparation"   # REQUIRED — visible header
  code: "REL 130"                             # REQUIRED — visible header chip
  base_url: "https://institution.instructure.com"  # REQUIRED — for module links
  course_id: 415138                            # REQUIRED — for module links
  banner_url: "https://..."                    # OPTIONAL — top banner image

quick_links:                                   # OPTIONAL — top quick-link tiles
  - title: "Syllabus"
    href: "/courses/415138/assignments/syllabus"
    icon: "📄"                                 # emoji or text; no FA dependency

weeks:                                         # REQUIRED — the semester schedule
  - week: 1                                    # week number (used in #week-N anchor)
    module_id: 4592419                         # Canvas module ID; used for "Open module" link
    title: "Week 01: Come Unto Christ"         # REQUIRED — section title
    start: 2026-04-18                          # REQUIRED — ISO date YYYY-MM-DD
    end: 2026-04-24                            # REQUIRED — ISO date YYYY-MM-DD
    summary: "Optional intro text..."          # OPTIONAL — shown inside the expanded section

style:                                         # OPTIONAL — color/font overrides
  primary_color: "#800000"
  secondary_color: "#f5f5f5"
  current_color: "#FFD700"
  font_family: "system-ui, ..."
```

The full example with comments lives at `lib/agents/templates/course_homepage/schedule.example.yml`.

## Workflow for an instructor adopting this

### One-time setup (per course)

```bash
# 1. Bootstrap a starter schedule from the course's current Canvas modules
uv run python lib/tools/course_homepage_build.py \
    --bootstrap-from-canvas --course-id 415138 \
    --output schedule.yml

# 2. Hand-edit the schedule:
#    - Fill in <EDIT> date placeholders the bootstrap couldn't infer
#    - Clean up module titles if needed
#    - Add quick_links + style overrides
#    - Add summary text per week (optional)
$EDITOR schedule.yml
```

### Per-week (or per-day) refresh

```bash
# Build into the course folder's home page (in a course folder; elsewhere it prints)
uv run python lib/tools/course_homepage_build.py --schedule schedule.yml

# Render to another file for review
uv run python lib/tools/course_homepage_build.py \
    --schedule schedule.yml --output homepage.html

# Preview at a future date (e.g., what will week 6 look like?)
uv run python lib/tools/course_homepage_build.py \
    --schedule schedule.yml --output homepage.html --date 2026-05-15

# Build into the course folder and update Canvas with it
uv run python lib/tools/course_homepage_build.py \
    --schedule schedule.yml --apply
```

**Through the course folder (#912).** In a course folder, the page is written to the
course folder's home page (`canvas-copy/homepage.html`). The folder is found from any
subfolder, as the `.env` is. A preview (`--date` without `--apply`) prints instead.
`--apply` sends the page with the course's update (`canvas_sync --update` for that one
file), and reports success only when Canvas took it. A schedule or `--course-id` naming
another course than the folder's is refused. So, like any item:

- A home page changed in Canvas since the last refresh is left alone and said so (#646).
- A refresh afterwards shows nothing changed.
- If Canvas has no front page, the update makes this page the front page, titled
  "Home". A front page made in Canvas since the last refresh is left alone, unless
  the update is run with `--overwrite` for the page on the instructor's say-so. One an
  earlier, cut-off update made is recognised and recorded.
- A refresh keeps a home page built but not yet sent. A front page removed in Canvas is
  forgotten at the next refresh, like any removed item, and the next build and update
  make it again.

Canvas shows the front page on the course's Home only when Home is set to Pages Front
Page; the update says when it isn't. Outside a course folder, `--apply` writes the
front page directly. That is the one exception. There, a course with no front page
gets one titled "Home" (or `--title "..."`), and an existing front page keeps its
title unless `--title` is passed, because renaming a Canvas page changes its URL. A
published course with enrolled students needs `--allow-enrolled`: ask the question the
tool prints, and a plain yes to it is enough for that one change.

**What Canvas keeps.** Canvas's page sanitizer drops a `<style>` block, the `open`
attribute of `<details>` and `aria-current` (#908, #912). So the page uses inline styles
from Canvas's allowed list, shows the current week in its own block, and says "(this
week)" in the button's text. A round trip on a local Canvas (refresh, build, update,
refresh, 2026-12-17) brought the page back byte for byte.

## Pure-CSS techniques used (and why)

Three patterns make this work without JavaScript:

| Pattern | What it gives | Why this one |
|---|---|---|
| **Anchor-jump links** (`<a href="#week-04">`) | Click button → page scrolls to that week's section | Pure HTML, robust in Canvas's editor, screen-reader friendly |
| **`<details>/<summary>` accordions** | Click summary → section expands/collapses | Native HTML element, no CSS hack, accessible by default |
| **The current week as its own open block** | Current week is shown open, highlighted, headed "This week:", and its button says "(this week)" | Canvas removes the `open` attribute of `<details>`, so the current week isn't a `<details>` at all (#908) |
| **Inline `style` attributes, never a `<style>` block** | Colors, tiles and layout survive in Canvas | Canvas's HTML filter removes a `<style>` block and keeps only some style properties (background, border, border-radius, color, display, font-family, font-size, gap, grid-template-columns, margin, padding, text-align, text-decoration…); `font-weight`, `box-shadow`, `letter-spacing` and `transition` are removed, so bold text is `<strong>` (#908) |
| **CSS grid for responsive tiles** | Mobile / tablet / desktop layouts | `repeat(auto-fit, minmax(…))` adapts without a media query, which only a `<style>` block could hold |

Techniques DELIBERATELY AVOIDED:

| Pattern | Why not |
|---|---|
| `:target` pseudo-class for tab-switching | Needs a `<style>` block, which Canvas removes when the page is saved |
| Radio-button + `:checked` hack | Same fragility + accessibility concerns |
| JavaScript anywhere in the page body | Canvas sandboxing; portability across institutions; cost-savings goal explicitly avoids JS injection |
| External CSS via `<link>` | Adds a dependency; Canvas's allowed-CDN list is institution-specific |
| Font Awesome via CDN | Same dependency concern; emoji / SVG inline is simpler |

## Accessibility

- All buttons are `<a>` tags with descriptive text → screen-reader friendly
- `<details>/<summary>` is the native HTML accordion pattern, fully ARIA-compliant by default
- `<nav>` elements wrap link groups for semantic clarity
- Color choices need a 4.5:1 contrast ratio minimum — the `style.primary_color` + `style.current_color` should be reviewed against WCAG 2.1 AA before going live; consider running `accessibility_audit.py` on the rendered page (it doesn't catch live-CSS contrast specifically but the rest of the WCAG checks apply)

## FERPA notes

The tool reads:
- Course metadata (name, code) — institutional metadata, NOT student data
- Module structure (names, dates) — course-design metadata, NOT student data

The tool does NOT read:
- Any student submissions
- Any enrollments
- Any grades

The rendered HTML contains NO student information. FERPA-clean by construction.

## Decision tree: when NOT to use this

| If... | Use instead |
|---|---|
| The course doesn't follow a weekly cadence (free-form units) | Manual home page; `course_map_build.py` for the structural map |
| You need real-time updates (sub-day precision matters) | DesignPLUS or accept the cadence-gap |
| Your institution still has DesignPLUS licensed + the team prefers it | Keep DesignPLUS; this tool's value is for the DesignPLUS-free case |
| You want a syllabus page, not a home page | Use Canvas's built-in syllabus tool |

## Integration with other canvas-toolbox tools

- **`course_audit.py --full`** — could be extended with a "home page out of sync with current modules" check (parking-lot follow-up)
- **`canvas_pages.py`** — shared helper for "upsert a page" mechanics; the push path uses the same auth + guard discipline
- **`canvas_course_guard.py`** — the `--apply` mode enforces the enrolled-course write-gate; canvas-toolbox standard
- **`course_map_build.py`** — sibling tool with similar shape (reads Canvas + template, renders structured doc); operators familiar with course_map will find course_homepage's mental model familiar

## Anti-patterns to refuse if an instructor asks

- **"Can you add JavaScript that fetches the module list at page load?"** No — defeats the whole point. The cadence-regenerate model solves this without JS.
- **"Can you embed the entire syllabus in the homepage?"** Bad UX (huge wall of text); use a quick_link to the syllabus page instead.
- **"Can you make each week's section show the assignments INLINE (not just a link to the module)?"** Possible v0.2 enhancement — would need to fetch module ITEMS at bootstrap time + embed them. Defer until an instructor asks.
- **"Can you sync the schedule.yml back from Canvas changes automatically?"** Out of scope for v0.1. The schedule.yml is the SOURCE of truth (versioned, plannable); Canvas is the TARGET. If you change Canvas, re-run `--bootstrap-from-canvas` to detect the new structure + merge by hand.

## Bootstrap-from-Canvas caveats

The `--bootstrap-from-canvas` flag is a STARTER — output needs hand-editing:

- Modules without "Week N" / "Wk N" / "Unit N" in the title are SKIPPED (intentional; resource / overview modules don't fit the per-week structure)
- Module `unlock_at` is used as the week's `start`; the NEXT module's `unlock_at - 1 day` is used as `end`
- Modules with no `unlock_at` get `<EDIT: ...>` placeholders that the validator refuses to accept until filled in
- This is a feature: the bootstrap won't silently produce a wrong schedule; it forces the operator to make explicit choices

## Cross-reference

- Tool: `lib/tools/course_homepage_build.py`
- Template: `lib/agents/templates/course_homepage/schedule.example.yml`
- Tests: `lib/tests/test_course_homepage_build.py`
- Design discovery: `handoffs/2026-06-22_designplus-replacement-discovery.md` (gitignored; local-only)
- Source HTML referenced: `handoffs/2026-06-22_missionary-prep-homepage-source.html` (gitignored; local-only)
- Working-style rule it operationalizes: AGENTS.md → "Deterministic-first grader design" — this tool's `course_homepage_build.py` is a pure-Python deterministic generator; no LLM in the loop. Date matching is a regex/comparison; rendering is string templating. Lean Python, not LLM.

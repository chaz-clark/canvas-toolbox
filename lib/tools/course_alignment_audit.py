#!/usr/bin/env python3
"""
course_alignment_audit.py — read-only audit of the outcomes ↔ rubric criteria ↔ activity chain.

Closes the open gap surfaced in `course_design_standards_knowledge.md` standard 2.3:
"Outcomes, department-approved key assessments, activities, and instructional
content align." The existing audits cover each link in isolation (clo_quality for
outcomes, rubric_coverage for assignment→rubric, rubric_quality for rubric quality)
but no tool produces the full chain. This is that chain.

ALIGNMENT CHAIN (per BYUI Course Design Standards + backwards_design_knowledge):

  Course Outcome  →  Rubric Criterion  →  Assignment  →  Module Activity
  (the WHAT)         (the MEASURE)        (the EVIDENCE)   (the TEACHING)

A broken link anywhere = a latent alignment gap. Specifically:

  - **Orphan outcome**:   no rubric criterion is linked to it
                           → "the course CLAIMS to teach X but never assesses X"
  - **Orphan criterion**: no `learning_outcome_id` on the criterion
                           → "this assignment measures something not tied to a CLO"
  - **Untaught outcome**: no module overview page mentions the outcome's verbs/nouns
                           → "the course assesses X but doesn't visibly teach X"
                           (soft signal — text-match heuristic; surface as review prompt)

WHAT'S DETERMINISTIC vs. SOFT

  DETERMINISTIC (drives the verdict):
    - outcome→criterion linkage via Canvas's `learning_outcome_id` field on rubric criteria
    - criterion→assignment linkage via the rubric→assignment relationship

  SOFT (advisory, never drives the verdict):
    - module-overview text overlap with outcome verbs/nouns (heuristic; same
      stance as rubric_quality C1 — "not detected ≠ proven absent")

ENDPOINTS (all GET, read-only):
  GET /courses/:id                                        (course name)
  GET /courses/:id?include[]=total_students               (safety guard, advisory)
  GET /courses/:id/blueprint_subscriptions                (safety guard, advisory)
  GET /courses/:id/outcome_group_links?outcome_style=full (CLOs — shared helper)
  GET /courses/:id/assignments
      ?include[]=rubric                                   (criteria w/ learning_outcome_id)
      &include[]=rubric_settings                          (use_rubric_for_grading)
  GET /courses/:id/modules?include[]=items                (module structure)
  GET /courses/:id/pages/:url                             (module overview text)

EXIT CODES
  0  complete (no orphans of either type)
  1  partial (orphan outcomes OR orphan criteria present)
  2  configuration error / no CLOs discovered

USAGE
  uv run python canvas_toolbox/lib/tools/course_alignment_audit.py --course-id 402262
  uv run python canvas_toolbox/lib/tools/course_alignment_audit.py --target CANVAS_SANDBOX_ID --detailed
  uv run python canvas_toolbox/lib/tools/course_alignment_audit.py --course-id 402262 \\
    --report /tmp/itm327_alignment.md

ANCHORS
  - lib/agents/knowledge/course_design_standards_knowledge.md (standard 2.3 — the
    institutional anchor; this tool closes the named OPEN gap)
  - lib/agents/knowledge/backwards_design_knowledge.md (UbD 3-stage — the design
    framework this audit operationalizes)
  - lib/agents/knowledge/outcomes_quality_knowledge.md (outcome well-formedness
    must pass before alignment is meaningful)
  - lib/agents/knowledge/rubrics_knowledge.md (rubric quality framework)

PAIRS WITH
  - clo_quality_audit.py  (outcomes are well-formed — precedes alignment)
  - rubric_coverage_audit.py (every assignment HAS a rubric — precedes alignment)
  - rubric_quality_audit.py (rubrics are well-formed — precedes alignment)
"""
from __future__ import annotations

import argparse

try:
    from _env_loader import force_utf8_console
except ImportError:
    def force_utf8_console() -> None:
        pass  # No-op if _env_loader not available
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import requests
from dotenv import load_dotenv

import canvas_course_guard as guard
from __toolbox_version__ import __version__
from rubric_quality_audit import fetch_course_outcomes_structured, with_outcomes_note
from _outcomes_file import Outcomes, OutcomesFileError, load as load_outcomes

# ~/.canvas/config holds the shared, rotating token and ONLY _env_loader
# reads it (#293). A bare load_dotenv() sees .env alone, so a repo whose
# .env carries no token resolves to an empty bearer and 401s as though the
# token were revoked.
try:
    from _env_loader import load_env
    load_env()
except ImportError:
    load_dotenv()

CANVAS_API_TOKEN = os.environ.get("CANVAS_API_TOKEN", "")
_raw_url = os.environ.get("CANVAS_BASE_URL", "").strip().rstrip("/")
if _raw_url and not _raw_url.startswith("http"):
    _raw_url = "https://" + _raw_url
CANVAS_BASE_URL = _raw_url
_TIMEOUT = 30


def _headers() -> dict:
    return {"Authorization": f"Bearer {CANVAS_API_TOKEN}"}


def _get(path: str, params: dict | None = None) -> object:
    """Single-page GET helper. Returns JSON body or None on error."""
    url = f"{CANVAS_BASE_URL}/api/v1{path}"
    try:
        r = requests.get(url, headers=_headers(), params=params or {}, timeout=_TIMEOUT)
        r.raise_for_status()
        return r.json()
    except Exception as e:
        print(f"WARN: GET {path} failed ({type(e).__name__}): {e}", file=sys.stderr)
        return None


def _get_paged(path: str, params: dict | None = None) -> list:
    """Paged GET — follows Link rel=next per Canvas API. Returns concatenated list."""
    out: list = []
    url = f"{CANVAS_BASE_URL}/api/v1{path}"
    base_params = {**(params or {}), "per_page": 100}
    while url:
        try:
            r = requests.get(url, headers=_headers(), params=base_params if "?" not in url else None,
                             timeout=_TIMEOUT)
            r.raise_for_status()
            page = r.json()
            if isinstance(page, list):
                out.extend(page)
            else:
                return [page]
            # parse next link
            link_hdr = r.headers.get("Link", "")
            m = re.search(r'<([^>]+)>;\s*rel="next"', link_hdr)
            url = m.group(1) if m else None
            base_params = None
        except Exception as e:
            print(f"WARN: GET {path} paged failed ({type(e).__name__}): {e}", file=sys.stderr)
            break
    return out


# ---------------------------------------------------------------------------
# Outcome → criterion link extraction (the deterministic backbone)
# ---------------------------------------------------------------------------

def extract_criterion_outcome_id(criterion: dict) -> int | None:
    """Pull the Canvas outcome ID from a rubric criterion, if linked.

    Canvas exposes the outcome link as `learning_outcome_id` on the criterion when
    the criterion is bound to a Learning Outcome (the canonical alignment signal).
    Older API responses may use `outcome_id` — fall back to that.
    """
    for key in ("learning_outcome_id", "outcome_id"):
        v = criterion.get(key)
        if v:
            try:
                return int(v)
            except (TypeError, ValueError):
                pass
    return None


def pull_assignments_with_rubrics(course_id: str) -> list[dict]:
    """All assignments with their rubric criteria + settings. Read-only."""
    return _get_paged(
        f"/courses/{course_id}/assignments",
        params={"include[]": ["rubric", "rubric_settings"]},
    )


# ---------------------------------------------------------------------------
# Module overview text (the soft-match layer)
# ---------------------------------------------------------------------------

_HTML_TAG_RE = re.compile(r"<[^>]+>")
_STOPWORDS = {
    "the", "and", "for", "with", "this", "that", "from", "into", "your", "you",
    "are", "will", "can", "use", "have", "has", "but", "not", "all", "any",
    "course", "module", "week", "assignment", "students", "student", "should",
    "their", "what", "when", "where", "which", "while", "would", "could",
}


def _significant_tokens(text: str, min_len: int = 4) -> set[str]:
    """Lowercased significant tokens for soft text matching."""
    clean = _HTML_TAG_RE.sub(" ", text or "")
    words = re.findall(r"[A-Za-z][A-Za-z'-]+", clean.lower())
    return {w for w in words if len(w) >= min_len and w not in _STOPWORDS}


def pull_module_overviews(course_id: str) -> list[dict]:
    """Pull each module's overview page text (if discoverable from module items).

    Convention: the overview is the first Page item in a module, typically titled
    "Overview", "Module N — Title", or similar. We pull every Page item per module
    and merge the text — broader than just "the overview" but cheaper than guessing.
    """
    modules = _get_paged(f"/courses/{course_id}/modules", params={"include[]": "items"})
    out: list[dict] = []
    for m in modules:
        page_items = [i for i in m.get("items") or [] if i.get("type") == "Page"]
        text_parts: list[str] = []
        for it in page_items:
            page_url = it.get("page_url")
            if not page_url:
                continue
            page = _get(f"/courses/{course_id}/pages/{page_url}") or {}
            body = page.get("body") or ""
            if body:
                text_parts.append(body)
        out.append({
            "id": m.get("id"),
            "name": m.get("name", ""),
            "position": m.get("position", 0),
            "text": "\n".join(text_parts),
            "tokens": _significant_tokens("\n".join(text_parts)),
        })
    return out


def local_module_overviews(course) -> list[dict]:
    """Offline mirror of pull_module_overviews — module text from the local
    course/<module>/*.html page bodies (offline_import / canvas_sync --pull).

    The API path merges each module's Page-item bodies; offline the module's
    pages ARE its <module-slug>/*.html files, so we merge those. The module id
    is the cartridge slug (no Canvas numeric module id exists offline)."""
    out: list[dict] = []
    for pos, m in enumerate(course.modules):
        html_paths = sorted((course.dir / m.slug).glob("*.html"))
        text = "\n".join(p.read_text(encoding="utf-8") for p in html_paths)
        out.append({
            "id": m.slug,
            "name": m.title,
            "position": m.meta.get("position", pos),
            "text": text,
            "tokens": _significant_tokens(text),
        })
    return out


# ---------------------------------------------------------------------------
# The audit
# ---------------------------------------------------------------------------

def audit_alignment(
    clos: list[dict],
    assignments: list[dict],
    modules: list[dict],
) -> dict:
    """Run the full alignment chain audit.

    Returns:
      {
        "outcomes": [{id, text, linked_criteria: [...], plausible_modules: [...], status}],
        "criteria": [{assignment_id, assignment_name, criterion_id, description, outcome_id, status}],
        "orphan_outcome_count": N,
        "orphan_criterion_count": M,
        "untaught_outcome_count": K,
        "verdict": "complete" | "partial" | "unverified",
      }
    """
    # Build outcome lookup
    outcomes_by_id: dict = {}
    for clo in clos:
        oid = clo.get("id")
        if oid is None:
            continue
        # Online outcomes carry a Canvas numeric id; local (offline_import) ones
        # carry the .imscc cartridge identifier (a string like "g126f5..."). Keep
        # whatever id we have — coerce numerics to int, leave cartridge strings
        # as-is. Never fabricate a numeric id (there is no Canvas outcome offline).
        try:
            oid = int(oid)
        except (TypeError, ValueError):
            pass
        outcomes_by_id[oid] = {
            "id": oid,
            "text": clo.get("description") or clo.get("display_name") or "",
            "short_description": clo.get("title") or clo.get("short_description") or "",
            "linked_criteria": [],
            "plausible_modules": [],
        }

    if not outcomes_by_id:
        return {
            "outcomes": [],
            "criteria": [],
            "orphan_outcome_count": 0,
            "orphan_criterion_count": 0,
            "untaught_outcome_count": 0,
            "verdict": "unverified",
            "reason": "no course outcomes discovered (precondition for alignment audit)",
        }

    # Walk assignments → rubrics → criteria; build the link table
    criterion_records: list[dict] = []
    for a in assignments:
        rubric = a.get("rubric") or []  # list of criterion dicts
        if not isinstance(rubric, list):
            continue
        for crit in rubric:
            oid = extract_criterion_outcome_id(crit)
            rec = {
                "assignment_id": a.get("id"),
                "assignment_name": a.get("name", ""),
                "criterion_id": crit.get("id"),
                "description": crit.get("description") or "",
                "outcome_id": oid,
                "status": "linked" if oid and oid in outcomes_by_id else "orphan_criterion",
            }
            criterion_records.append(rec)
            if oid and oid in outcomes_by_id:
                outcomes_by_id[oid]["linked_criteria"].append({
                    "assignment_id": a.get("id"),
                    "assignment_name": a.get("name", ""),
                    "criterion_description": crit.get("description") or "",
                })

    # Soft module-overview match: for each outcome, find modules whose token set
    # overlaps the outcome's significant tokens (≥3 tokens shared = "plausible coverage").
    for oid, oc in outcomes_by_id.items():
        ot = _significant_tokens(oc["text"])
        for m in modules:
            overlap = ot & m["tokens"]
            if len(overlap) >= 3:
                oc["plausible_modules"].append({
                    "module_id": m["id"],
                    "module_name": m["name"],
                    "shared_tokens": sorted(overlap)[:5],
                })

    # Tag per-outcome status
    for oc in outcomes_by_id.values():
        if not oc["linked_criteria"]:
            oc["status"] = "orphan_outcome"  # no assessment evidence
        elif not oc["plausible_modules"]:
            oc["status"] = "untaught_outcome"  # assessed but no module-level teaching signal
        else:
            oc["status"] = "covered"

    orphan_outcomes = [o for o in outcomes_by_id.values() if o["status"] == "orphan_outcome"]
    untaught_outcomes = [o for o in outcomes_by_id.values() if o["status"] == "untaught_outcome"]
    orphan_criteria = [c for c in criterion_records if c["status"] == "orphan_criterion"]

    # Verdict — deterministic only (orphan outcomes + orphan criteria drive it;
    # untaught is advisory, doesn't move the bar)
    if not orphan_outcomes and not orphan_criteria:
        verdict = "complete"
    else:
        verdict = "partial"

    return {
        "outcomes": list(outcomes_by_id.values()),
        "criteria": criterion_records,
        "orphan_outcome_count": len(orphan_outcomes),
        "orphan_criterion_count": len(orphan_criteria),
        "untaught_outcome_count": len(untaught_outcomes),
        "verdict": verdict,
    }


# ---------------------------------------------------------------------------
# Institutional outcomes (#802): one level up the chain, from the course's OUTCOMES.md
# ---------------------------------------------------------------------------

def _key(text: str | None) -> str:
    """How a link names a course outcome: by title or text, ignoring case, spacing
    and a final full stop."""
    return " ".join((text or "").lower().split()).rstrip(".")


def _course_root(course_dir: str | None) -> Path:
    """Where OUTCOMES.md lives: the course folder, which holds course/."""
    return Path(course_dir).resolve().parent if course_dir else Path.cwd().resolve()


def audit_institutional(outcomes: Outcomes, clos: list[dict], alignment: dict) -> dict:
    """For each institutional outcome, the course outcomes linked to it (confirmed
    links only) and the rubric criteria and assignments that assess them.

    status: supported (some linked course outcome is assessed), gap (linked, but no
    rubric criterion assesses any of them), not_served (no confirmed link: information,
    not a gap; a course isn't expected to serve every institutional outcome).
    A confirmed link whose course outcome isn't found by title or text is flagged.
    A syllabus outcome has no Canvas id and so no linked criteria: found, unassessed.
    """
    by_id = {o["id"]: o for o in alignment.get("outcomes", [])}
    index: dict[str, list] = {}
    for clo in clos:
        oid = clo.get("id")
        try:
            oid = int(oid) if oid is not None else None
        except (TypeError, ValueError):
            pass
        criteria = by_id[oid]["linked_criteria"] if oid in by_id else []
        for name in (clo.get("title"), clo.get("display_name"),
                     clo.get("short_description"), clo.get("description")):
            if name:
                index.setdefault(_key(name), criteria)

    confirmed = outcomes.confirmed()
    found = {lk.course_outcome: index[_key(lk.course_outcome)]
             for lk in confirmed if _key(lk.course_outcome) in index}
    rows = []
    for label, text in outcomes.institutional.items():
        course_outcomes = [lk.course_outcome for lk in confirmed
                           if label in lk.labels and lk.course_outcome in found]
        criteria = [{"assignment": cr["assignment_name"], "criterion": cr["criterion_description"]}
                    for co in course_outcomes for cr in found[co]]
        assignments = list(dict.fromkeys(cr["assignment"] for cr in criteria))
        status = ("not_served" if not course_outcomes
                  else "gap" if not criteria else "supported")
        rows.append({"label": label, "text": text, "status": status,
                     "course_outcomes": course_outcomes, "assignments": assignments,
                     "criteria": criteria})
    return {
        "institutional": rows,
        "unfound_links": [lk.course_outcome for lk in confirmed if lk.course_outcome not in found],
        "suggested_count": sum(1 for lk in outcomes.links if lk.status == "suggested"),
        "gap_count": sum(1 for r in rows if r["status"] == "gap"),
        "not_served_count": sum(1 for r in rows if r["status"] == "not_served"),
    }


def _render_institutional(inst: dict) -> list[str]:
    L = ["", "## Institutional outcomes", "",
         "From the course's OUTCOMES.md; only links the instructor confirmed count.", ""]
    for r in inst["institutional"]:
        head = f"- **{r['label']}** {r['text']}"
        if r["status"] == "supported":
            L.append(f"{head}: served by {', '.join(r['course_outcomes'])}; "
                     f"assessed in {', '.join(r['assignments'])}.")
        elif r["status"] == "gap":
            L.append(f"{head}: **gap**. Linked to {', '.join(r['course_outcomes'])}, but no "
                     "rubric criterion assesses it.")
        else:
            L.append(f"{head}: not served by this course (no confirmed link).")
    if inst["unfound_links"]:
        L += ["", "Links to a course outcome this audit couldn't find (check its title in "
              "OUTCOMES.md): " + "; ".join(inst["unfound_links"]) + "."]
    if inst["suggested_count"]:
        L += ["", f"{inst['suggested_count']} suggested link(s) still wait for the "
              "instructor's confirmation."]
    L.append("")
    return L


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------

def _render_markdown(course_id: str, course_name: str, res: dict, detailed: bool, ts: str) -> list[str]:
    L: list[str] = []
    L.append(f"# Course Alignment Audit — {course_name}")
    L.append("")
    L.append(f"**Course ID:** {course_id}")
    L.append(f"**Generated:** {ts}")
    L.append(f"**Tool:** course_alignment_audit.py (canvas-toolbox {__version__})")
    L.append(f"**Standard:** NWCCU 2.3 — Outcomes ↔ assessments ↔ activities alignment "
             f"(`course_design_standards_knowledge.md`)")
    L.append("")
    if res["verdict"] == "unverified":
        L.append("**Verdict:** ⚠ unverified — " + res.get("reason", ""))
        return L
    icon = {"complete": "✅", "partial": "⚠"}.get(res["verdict"], "⚠")
    L.append(f"**Verdict:** {icon} **{res['verdict']}**")
    L.append("")
    L.append("## Summary")
    L.append("")
    L.append(f"- **{len(res['outcomes'])}** course outcomes")
    L.append(f"- **{len(res['criteria'])}** rubric criteria (across all assignments)")
    linked = sum(1 for c in res["criteria"] if c["status"] == "linked")
    L.append(f"- **{linked}** of {len(res['criteria'])} criteria linked to a course outcome")
    L.append(f"- **{res['orphan_outcome_count']}** orphan outcomes "
             "(no rubric criterion linked — assessment gap)")
    L.append(f"- **{res['orphan_criterion_count']}** orphan criteria "
             "(no `learning_outcome_id` — outcome gap)")
    L.append(f"- **{res['untaught_outcome_count']}** outcomes with no module-level "
             "coverage signal *(soft / advisory)*")
    L.append("")
    L.append("> **Note on the soft signal:** module-overview text matching is a "
             "heuristic. *Not detected* means **review**, not proven absent — same "
             "evidence-based stance as `rubric_quality_audit` Criterion 1.")
    L.append("")

    # Orphan outcomes (highest priority — assessment gap)
    orphans = [o for o in res["outcomes"] if o["status"] == "orphan_outcome"]
    if orphans:
        L.append("## ⛔ Orphan outcomes — assessed by no rubric criterion")
        L.append("")
        L.append("These course outcomes have **no rubric criterion** linked to them. "
                 "The course claims to teach X but has no measure for X.")
        L.append("")
        for o in orphans:
            L.append(f"### {o['short_description'] or '(unnamed)'} (id={o['id']})")
            L.append("")
            if o["text"]:
                L.append(f"> {o['text']}")
                L.append("")
            if o["plausible_modules"]:
                L.append(f"_Plausibly covered by modules:_ " +
                         ", ".join(m["module_name"] for m in o["plausible_modules"][:3]) +
                         " — but **no assessment**.")
            else:
                L.append("_No module-level teaching signal either._ Outcome may be vestigial.")
            L.append("")

    # Orphan criteria (outcome gap — assignment measures something not tied to a CLO)
    orphan_crits = [c for c in res["criteria"] if c["status"] == "orphan_criterion"]
    if orphan_crits:
        L.append("## ⛔ Orphan criteria — measure something with no upstream outcome")
        L.append("")
        L.append("These rubric criteria have no `learning_outcome_id`. They measure "
                 "*something*, but that something isn't tied to a declared course outcome.")
        L.append("")
        # Group by assignment for readability
        by_a: dict[str, list[dict]] = {}
        for c in orphan_crits:
            by_a.setdefault(c["assignment_name"] or f"(assignment {c['assignment_id']})", []).append(c)
        for a_name, items in sorted(by_a.items()):
            L.append(f"### {a_name}")
            L.append("")
            for c in items:
                L.append(f"- {c['description'] or '(no description)'}")
            L.append("")

    # Untaught outcomes (soft signal — instructor should review)
    untaught = [o for o in res["outcomes"] if o["status"] == "untaught_outcome"]
    if untaught:
        L.append("## ⚠ Untaught outcomes (soft signal — review)")
        L.append("")
        L.append("These outcomes ARE assessed (rubric criteria linked) but no module "
                 "overview text overlaps the outcome's significant tokens. This is a "
                 "heuristic — the outcome may be taught implicitly or via materials "
                 "this audit doesn't read.")
        L.append("")
        for o in untaught:
            assess_count = len(o["linked_criteria"])
            L.append(f"- **{o['short_description'] or '(unnamed)'}** "
                     f"({assess_count} criterion link(s); no module-overview overlap)")
        L.append("")

    # Covered outcomes (per-outcome chain — detailed mode)
    if detailed:
        covered = [o for o in res["outcomes"] if o["status"] == "covered"]
        if covered:
            L.append("## ✅ Covered outcomes (per-outcome chain — detailed)")
            L.append("")
            for o in covered:
                L.append(f"### {o['short_description'] or '(unnamed)'} (id={o['id']})")
                if o["text"]:
                    L.append("")
                    L.append(f"> {o['text']}")
                L.append("")
                L.append(f"**Rubric criteria linked:** {len(o['linked_criteria'])}")
                for c in o["linked_criteria"]:
                    L.append(f"- _{c['assignment_name']}:_ {c['criterion_description']}")
                L.append("")
                L.append(f"**Plausibly taught in modules:** "
                         + ", ".join(m["module_name"] for m in o["plausible_modules"][:5]))
                L.append("")

    # Audit tag for downstream consumers
    L.append("---")
    L.append("")
    L.append("## Audit tag")
    L.append("")
    L.append(f"`alignment_chain`: **{res['verdict']}** "
             f"(orphan_outcomes={res['orphan_outcome_count']}, "
             f"orphan_criteria={res['orphan_criterion_count']}, "
             f"untaught_outcomes={res['untaught_outcome_count']} [soft])")
    L.append("")
    return L


def _render_json(course_id: str, course_name: str, res: dict, ts: str) -> dict:
    return {
        "course_id": course_id,
        "course_name": course_name,
        "generated": ts,
        "tool": "course_alignment_audit",
        "version": __version__,
        "standard": "NWCCU 2.3 — outcomes ↔ assessments ↔ activities alignment",
        "verdict": res["verdict"],
        "alignment_chain": res["verdict"],
        "summary": {
            "outcome_count": len(res["outcomes"]),
            "criterion_count": len(res["criteria"]),
            "linked_criteria_count": sum(1 for c in res["criteria"] if c["status"] == "linked"),
            "orphan_outcomes": res["orphan_outcome_count"],
            "orphan_criteria": res["orphan_criterion_count"],
            "untaught_outcomes_soft": res["untaught_outcome_count"],
        },
        "outcomes": res["outcomes"],
        "criteria": res["criteria"],
        **({"institutional": res["institutional"]} if "institutional" in res else {}),
    }


def _write_report(path: Path, body: str) -> None:
    path.write_text(with_outcomes_note(path, body) + "\n", encoding="utf-8")
    print(f"\nReport written to {path}", file=sys.stderr)
    if path.suffix.lower() in (".md", ".markdown"):
        try:
            from _md_to_pdf import render_pair
            render_pair(path)
        except ImportError:
            pass


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

try:
    from _canvas_mode import is_offline_mode as _is_offline
except ImportError:
    def _is_offline() -> bool:
        return False


def main() -> int:
    force_utf8_console()  # Fix issue #123 — Windows cp1252 console crash

    ap = argparse.ArgumentParser(
        description="Outcomes ↔ rubric criteria ↔ activities alignment audit (NWCCU 2.3).")
    ap.add_argument("--version", action="version", version=f"canvas-toolbox {__version__}")
    course_grp = ap.add_mutually_exclusive_group()
    course_grp.add_argument("--course-id", help="Canvas course id (overrides --target).")
    course_grp.add_argument("--target", default="CANVAS_COURSE_ID",
                            help="Env var to read the course id from. Default CANVAS_COURSE_ID.")
    ap.add_argument("--report", help="Write the audit to this .md path (with .pdf sibling if Chrome available).")
    ap.add_argument("--emit-json", action="store_true",
                    help="Emit JSON to stdout instead of human-readable markdown.")
    ap.add_argument("--detailed", action="store_true",
                    help="Include the full per-outcome chain table for covered outcomes.")
    ap.add_argument("--allow-enrolled", action="store_true",
                    help="Bypass canvas_course_guard advisory for enrolled-course reads (read is "
                         "advisory anyway; this flag silences the verdict echo).")
    ap.add_argument("--local", action="store_true",
                    help="Read Canvas's copy of the course (canvas-copy/, or course/ by the old names; from canvas_sync --pull / offline_import) "
                         "instead of the Canvas API. Auto-on when CANVAS_MODE=offline.")
    ap.add_argument("--course-dir", default=None,
                    help="Folder to read (implies --local). Default: Canvas's copy, canvas-copy/ "
                         "(course/ by the old names)")
    args = ap.parse_args()

    use_local = args.local or bool(args.course_dir) or _is_offline()
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    try:  # #802: read before any Canvas call, so a malformed file stops early
        outcomes = load_outcomes(_course_root(args.course_dir))
    except OutcomesFileError as e:
        print(str(e), file=sys.stderr)
        return 2

    if use_local:
        from _course_loader import load_course, CourseNotFound, default_course_dir
        try:
            c = load_course(args.course_dir or default_course_dir())
        except CourseNotFound as e:
            print(f"ERROR: {e}", file=sys.stderr)
            return 2
        course_id = str(c.canvas_id or "local")
        course_name = c.name
        # Outcomes: course/_outcomes.json (offline_import writes course-OWNED CLOs
        # from learning_outcomes.xml). Shaped {id, title, description, display_name}
        # exactly like fetch_course_outcomes_structured — but the `id` is the .imscc
        # cartridge identifier, NOT a Canvas numeric outcome id. Rubric criteria
        # carry NO learning_outcome_id offline (the .imscc doesn't export the link),
        # so the deterministic outcome↔criterion linkage cannot be reconstructed
        # offline: every criterion reads as orphan_criterion and every outcome as
        # orphan_outcome. This is the correct, honest offline behavior — no id is
        # fabricated to force a match. The soft module-overview signal still runs.
        clos = c.outcomes()
        assignments = c.assignments
        modules = local_module_overviews(c)
    else:
        if not CANVAS_API_TOKEN:
            print("ERROR: CANVAS_API_TOKEN missing from .env.", file=sys.stderr)
            return 2
        if not CANVAS_BASE_URL:
            print("ERROR: CANVAS_BASE_URL missing from .env.", file=sys.stderr)
            return 2

        course_id = args.course_id
        source = "--course-id"
        if not course_id:
            course_id = os.environ.get(args.target, "")
            source = f"env {args.target}"
        if not course_id:
            print(f"ERROR: course ID not found via {source}. Pass --course-id <id>.", file=sys.stderr)
            return 2

        guard.enforce(base_url=CANVAS_BASE_URL, headers=_headers(), course_id=course_id,
                      mode="read", allow_override=args.allow_enrolled, label="audit target")

        course = _get(f"/courses/{course_id}") or {}
        course_name = (course.get("name") if isinstance(course, dict) else None) or "<unknown course>"

        print(f"[1/3] Fetching course outcomes for {course_id}...", file=sys.stderr)
        clos = fetch_course_outcomes_structured(course_id)
        print(f"[2/3] Fetching assignments + rubrics...", file=sys.stderr)
        assignments = pull_assignments_with_rubrics(course_id)
        print(f"[3/3] Fetching module overviews (soft-match)...", file=sys.stderr)
        modules = pull_module_overviews(course_id)

    res = audit_alignment(clos, assignments, modules)
    if outcomes is not None:
        res["institutional"] = audit_institutional(outcomes, clos, res)

    if args.emit_json:
        out = json.dumps(_render_json(course_id, course_name, res, ts), indent=2, ensure_ascii=False)
        print(out)
        if args.report:
            _write_report(Path(args.report), out)
    else:
        lines = _render_markdown(course_id, course_name, res, args.detailed, ts)
        if "institutional" in res:
            lines += _render_institutional(res["institutional"])
        print("\n".join(lines))
        if args.report:
            _write_report(Path(args.report), "\n".join(lines))

    # Exit codes per the docstring
    if res["verdict"] == "unverified":
        return 2
    if res["verdict"] == "partial":
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

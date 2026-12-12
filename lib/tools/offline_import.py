#!/usr/bin/env python3
"""
Import a Canvas .imscc export into the local course/ folder (Sprint 6).

Produces the SAME structure canvas_sync --pull creates, so _course_loader and
every tool converted to read course/ work identically offline — the only
difference is that course/ was populated from a .imscc instead of the API.

Mapping (verified against 5 real exports — see imscc_format_knowledge.md):
  course_settings/course_settings.xml   -> course/_course.json
  course_settings/module_meta.xml       -> course/<module-slug>/_module.json
  <identifierref>/assignment_settings.xml -> course/<mod>/<item>.json (name,
      points_possible, due_at, submission_types, ...)  [module item = Assignment]
  <identifierref>/assessment_meta.xml   -> course/<mod>/<item>.json (quiz, shaped
      like an assignment: submission_types=["online_quiz"])  [item = Quizzes::Quiz]
  wiki_content/<page>.html (via manifest href) -> course/<mod>/<item>.html  [WikiPage]

Item field names match the Canvas API shape so the local dicts are drop-in for
API responses. (SubHeaders / ExternalUrls / external tools are skipped — they
carry no gradeable or page content.)

USAGE
  uv run python lib/tools/offline_import.py --imscc ~/Downloads/course_export.imscc
  uv run python lib/tools/offline_import.py --imscc export.imscc --out course
"""
from __future__ import annotations

import argparse
import _folders  # #826: the course folder's folders, old names or new
import html
import json
import re
import shutil
import sys
import zipfile
from pathlib import Path

try:
    from _env_loader import force_utf8_console
except ImportError:
    def force_utf8_console() -> None:
        pass


def slugify(s: str) -> str:
    s = re.sub(r"[^\w\s-]", "", (s or "").lower())
    s = re.sub(r"[\s_]+", "-", s).strip("-")
    return s or "item"


def _field(xml: str, tag: str):
    m = re.search(rf"<{tag}>([^<]*)</{tag}>", xml)
    # Decode XML entities (&amp; -> &, &lt; -> <, ...) so extracted text matches
    # what the Canvas API returns (and produces clean slugs).
    return html.unescape(m.group(1)) if m else None


def _dates_points(xml: str, d: dict) -> None:
    for t in ("due_at", "unlock_at", "lock_at"):
        v = _field(xml, t)
        if v:
            d[t] = v
    pp = _field(xml, "points_possible")
    if pp:
        try:
            d["points_possible"] = float(pp)
        except ValueError:
            pass


def assignment_from_xml(xml: str, published: bool | None) -> dict:
    d = {"name": _field(xml, "title")}
    # Emit workflow_state (API shape) — audits filter on it ("published").
    ws = _field(xml, "workflow_state") or ("published" if published else "unpublished")
    d["workflow_state"] = ws
    d["published"] = (ws == "published")
    st = _field(xml, "submission_types")
    if st is not None:
        d["submission_types"] = [s for s in st.split(",") if s]
    gt = _field(xml, "grading_type")
    if gt:
        d["grading_type"] = gt
    ae = _field(xml, "allowed_extensions")
    if ae:
        d["allowed_extensions"] = [e for e in ae.split(",") if e]
    ref = _field(xml, "assignment_group_identifierref")
    if ref:
        d["assignment_group_identifierref"] = ref   # join key for assignment groups
    rr = _field(xml, "rubric_identifierref")
    if rr:
        d["rubric_identifierref"] = rr              # attached in import (attach_rubric)
        d["rubric_use_for_grading"] = _field(xml, "rubric_use_for_grading") or "false"
    _dates_points(xml, d)
    return d


def quiz_from_xml(xml: str, published: bool | None) -> dict:
    d = {"name": _field(xml, "title"), "submission_types": ["online_quiz"]}
    ws = _field(xml, "workflow_state") or ("published" if published else "unpublished")
    d["workflow_state"] = ws
    d["published"] = (ws == "published")
    qt = _field(xml, "quiz_type")
    if qt:
        d["quiz_type"] = qt
    ref = _field(xml, "assignment_group_identifierref")
    if ref:
        d["assignment_group_identifierref"] = ref   # quizzes belong to a group too
    rr = _field(xml, "rubric_identifierref")
    if rr:
        d["rubric_identifierref"] = rr              # a quiz can carry a rubric too
        d["rubric_use_for_grading"] = _field(xml, "rubric_use_for_grading") or "false"
    _dates_points(xml, d)
    return d


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def parse_rubrics(xml: str) -> dict:
    """rubrics.xml -> {rubric_identifier: {id, title, points_possible, criteria}}.
    Each criterion is API-shaped: {id, description, points, ratings:[{id, description, points}]}."""
    rubrics = {}
    for rm in re.finditer(r'<rubric\b[^>]*\bidentifier="([^"]+)"[^>]*>(.*?)</rubric>', xml, re.S):
        rid, body = rm.group(1), rm.group(2)
        criteria = []
        for cm in re.finditer(r"<criterion\b[^>]*>(.*?)</criterion>", body, re.S):
            cbody = cm.group(1)
            head = cbody.split("<ratings>")[0]  # criterion's own fields precede its ratings
            crit = {
                "id": _field(head, "criterion_id"),
                "description": _field(head, "description"),
                "points": _num(_field(head, "points")),
                "ratings": [],
            }
            rblock = re.search(r"<ratings>(.*?)</ratings>", cbody, re.S)
            if rblock:
                for rt in re.finditer(r"<rating\b[^>]*>(.*?)</rating>", rblock.group(1), re.S):
                    rb = rt.group(1)
                    crit["ratings"].append({
                        "id": _field(rb, "id"),
                        "description": _field(rb, "description"),
                        "points": _num(_field(rb, "points")),
                    })
            criteria.append(crit)
        rubrics[rid] = {
            "id": rid,
            "title": _field(body, "title"),
            "points_possible": _num(_field(body, "points_possible")),
            "criteria": criteria,
        }
    return rubrics


def attach_rubric(data: dict, rubrics: dict) -> None:
    """If an assignment references a rubric, attach it API-shaped: data['rubric']
    (criteria list) + data['rubric_settings'] (use_rubric_for_grading, ...)."""
    ref = data.pop("rubric_identifierref", None)
    use = data.pop("rubric_use_for_grading", "false")
    if ref and ref in rubrics:
        r = rubrics[ref]
        data["rubric"] = r["criteria"]
        # The API exposes use_rubric_for_grading at the assignment TOP LEVEL
        # (rubric_coverage_audit reads it there) — mirror that, not just settings.
        data["use_rubric_for_grading"] = (use == "true")
        data["rubric_settings"] = {
            "id": r["id"],
            "title": r["title"],
            "points_possible": r["points_possible"],
            "use_rubric_for_grading": (use == "true"),
        }


def _manifest_hrefs(manifest: str) -> dict:
    """identifier -> first file href, for resolving WikiPage items."""
    return dict(re.findall(
        r'<resource\b[^>]*\bidentifier="([^"]+)"[^>]*>\s*<file\s+href="([^"]+)"', manifest
    ))


def parse_learning_outcomes(lo: str) -> list[dict]:
    """Parse course_settings/learning_outcomes.xml into canvas_sync's
    _outcomes.json shape: {id, title, description, display_name}. The id is the
    cartridge identifier (there is no Canvas numeric id offline). Empty list when
    the XML is empty/absent — account-level *linked* outcomes aren't exported."""
    outcomes = []
    for m in re.finditer(r'<learningOutcome\s+identifier="([^"]+)"[^>]*>(.*?)</learningOutcome>', lo or "", re.S):
        oid, body = m.group(1), m.group(2)
        title = _field(body, "title")
        outcomes.append({
            "id": oid, "title": title,
            "description": _field(body, "description"), "display_name": title,
        })
    return outcomes


def import_imscc(imscc_path, out_dir=None) -> dict:
    """Convert a .imscc into course/. Returns a summary count dict."""
    out = Path(out_dir or _folders.folder("canvas"))
    out.mkdir(parents=True, exist_ok=True)

    # Keep the ORIGINAL cartridge as a sidecar (course/.source.imscc). course/ is
    # a lossy, audit-oriented projection; the .imscc is the faithful source of
    # truth (quiz questions, files, LTI, rubric text). imscc_record patches this
    # sidecar in place to record course/ edits. Dotfile at the course root: the
    # loader only globs `*/_module.json` + named files, so it never sees it.
    shutil.copyfile(imscc_path, out / ".source.imscc")

    z = zipfile.ZipFile(imscc_path)
    names = set(z.namelist())

    def read(n):
        return z.read(n).decode("utf-8", "ignore") if n in names else ""

    # --- course metadata ---
    cs = read("course_settings/course_settings.xml")
    ctx = read("course_settings/context.xml")
    course_meta = {
        "name": _field(cs, "title") or "<imported course>",
        "course_code": _field(cs, "course_code"),
        "start_at": _field(cs, "start_at"),
        "end_at": _field(cs, "conclude_at"),
        "canvas_id": _field(ctx, "course_id") or _field(cs, "canvas_id"),
        "workflow_state": _field(cs, "workflow_state"),
    }
    (out / "_course.json").write_text(json.dumps(course_meta, indent=2), encoding="utf-8")

    # Syllabus (course/syllabus.html — same path canvas_sync/course_quality_check use)
    syllabus = read("course_settings/syllabus.html")
    if syllabus:
        (out / "syllabus.html").write_text(syllabus, encoding="utf-8")

    # Assignment groups (for grading-structure / weighting audits). The group↔
    # assignment link is assignment_group_identifierref on each assignment.
    ag = read("course_settings/assignment_groups.xml")
    if ag:
        groups = []
        for m in re.finditer(r'<assignmentGroup\s+identifier="([^"]+)"[^>]*>(.*?)</assignmentGroup>', ag, re.S):
            gid, body = m.group(1), m.group(2)
            groups.append({
                "identifier": gid,
                "name": _field(body, "title"),
                "group_weight": float(_field(body, "group_weight") or 0),
                "position": int(_field(body, "position") or 0),
            })
        (out / "_assignment_groups.json").write_text(json.dumps(groups, indent=2), encoding="utf-8")

    # Learning outcomes (course-OWNED CLOs). Canvas exports course-level outcomes
    # into course_settings/learning_outcomes.xml (account-level *linked* outcomes
    # are NOT exported). Matches canvas_sync's _outcomes.json shape
    # {id, title, description, display_name} so the loader + CLO/alignment audits
    # read either source identically. The id is the cartridge identifier — there's
    # no Canvas numeric id offline, so alignment matches on text, not id.
    outcomes = parse_learning_outcomes(read("course_settings/learning_outcomes.xml"))
    if outcomes:
        (out / "_outcomes.json").write_text(json.dumps(outcomes, indent=2), encoding="utf-8")

    rubrics = parse_rubrics(read("course_settings/rubrics.xml"))  # attached per-assignment below

    hrefs = _manifest_hrefs(read("imsmanifest.xml"))
    counts = {"modules": 0, "assignments": 0, "quizzes": 0, "pages": 0}
    captured: set[str] = set()   # identifierrefs written via modules
    # EXACT ref -> file join for the WRITE path (imscc_record). A resource can be
    # an item in several modules under different per-module titles, so the mirror
    # cannot re-derive the filename from a title — we record the real path here.
    index: dict[str, dict] = {}

    mm = read("course_settings/module_meta.xml")
    for mpos, mod in enumerate(re.findall(r"<module\b[^>]*>(.*?)</module>", mm, re.S), start=1):
        title = _field(mod, "title") or "module"
        mod_slug = slugify(title)
        mod_dir = out / mod_slug
        mod_dir.mkdir(parents=True, exist_ok=True)
        published = _field(mod, "workflow_state") == "active"
        item_summaries = []
        for ipos, it in enumerate(re.findall(r"<item\b[^>]*>(.*?)</item>", mod, re.S), start=1):
            ct = _field(it, "content_type")
            ref = _field(it, "identifierref")
            it_title = _field(it, "title") or "item"
            it_pub = _field(it, "workflow_state") == "active"
            item_summaries.append({"title": it_title, "content_type": ct, "identifierref": ref, "position": ipos})
            # An item can be linked from several modules — write it ONCE (the
            # module summaries still reference it), else audits double-count it.
            if not ref or ref in captured:
                continue
            if ct == "Assignment" and f"{ref}/assignment_settings.xml" in names:
                data = assignment_from_xml(read(f"{ref}/assignment_settings.xml"), it_pub)
                attach_rubric(data, rubrics)
                # description body is a sibling .html in the assignment dir
                body = next((n for n in names if n.startswith(f"{ref}/") and n.endswith(".html")), None)
                if body:
                    data["description"] = read(body)
                fn = f"{slugify(it_title)}.json"
                (mod_dir / fn).write_text(json.dumps(data, indent=2), encoding="utf-8")
                index[ref] = {"path": f"{mod_slug}/{fn}", "type": ct}
                counts["assignments"] += 1
                captured.add(ref)
            elif ct == "Quizzes::Quiz" and f"{ref}/assessment_meta.xml" in names:
                data = quiz_from_xml(read(f"{ref}/assessment_meta.xml"), it_pub)
                attach_rubric(data, rubrics)
                fn = f"{slugify(it_title)}.json"
                (mod_dir / fn).write_text(json.dumps(data, indent=2), encoding="utf-8")
                index[ref] = {"path": f"{mod_slug}/{fn}", "type": ct}
                counts["quizzes"] += 1
                captured.add(ref)
            elif ct == "WikiPage" and hrefs.get(ref) in names:
                fn = f"{slugify(it_title)}.html"
                (mod_dir / fn).write_text(read(hrefs[ref]), encoding="utf-8")
                index[ref] = {"path": f"{mod_slug}/{fn}", "type": ct}
                counts["pages"] += 1
                captured.add(ref)
        (mod_dir / "_module.json").write_text(
            json.dumps({"title": title, "position": mpos, "published": published,
                        "items": item_summaries}, indent=2),
            encoding="utf-8",
        )
        counts["modules"] += 1

    # Non-module assignments/quizzes: present in the .imscc but not referenced by
    # any module (e.g. a standalone graded item). Capture into an "_unfiled"
    # module so grading/points audits see the full set.
    unfiled = out / "_unfiled"
    for n in names:
        if not (n.endswith("/assignment_settings.xml") or n.endswith("/assessment_meta.xml")):
            continue
        rid = n.split("/")[0]
        if rid in captured:
            continue
        captured.add(rid)
        unfiled.mkdir(parents=True, exist_ok=True)
        if n.endswith("assignment_settings.xml"):
            data = assignment_from_xml(read(n), None)
            attach_rubric(data, rubrics)
            body = next((b for b in names if b.startswith(f"{rid}/") and b.endswith(".html")), None)
            if body:
                data["description"] = read(body)
            counts["assignments"] += 1
        else:
            data = quiz_from_xml(read(n), None)
            attach_rubric(data, rubrics)
            counts["quizzes"] += 1
        fn = f"{slugify(data.get('name') or rid)}.json"
        (unfiled / fn).write_text(json.dumps(data, indent=2), encoding="utf-8")
        index[rid] = {"path": f"_unfiled/{fn}",
                      "type": "Assignment" if n.endswith("assignment_settings.xml")
                      else "Quizzes::Quiz"}
    if unfiled.is_dir():
        (unfiled / "_module.json").write_text(
            json.dumps({"title": "(unfiled)", "published": False, "items": []}, indent=2),
            encoding="utf-8")

    # The exact ref -> file map imscc_record joins on (top-level `_` file, so the
    # loader's `*/...` globs never pick it up — same as _outcomes.json).
    (out / "_index.json").write_text(json.dumps(index, indent=2), encoding="utf-8")
    return counts


def main(argv=None) -> int:
    force_utf8_console()
    ap = argparse.ArgumentParser(description="Import a Canvas .imscc into Canvas's copy of the course (canvas-copy/, or course/ by the old names).")
    ap.add_argument("--imscc", type=Path, required=True, help="the .imscc export")
    ap.add_argument("--out", type=Path, default=None,
                    help="output folder (default: Canvas's copy, canvas-copy/, or course/ by the old names)")
    args = ap.parse_args(argv)
    _folders.check()  # #826: stop before anything if old and new folder names mix

    if not zipfile.is_zipfile(args.imscc):
        print(f"ERROR: {args.imscc} is not a valid .imscc (ZIP).", file=sys.stderr)
        return 2
    c = import_imscc(args.imscc, args.out)
    print(f"✓ imported {args.imscc.name} -> {args.out}/")
    print(f"  modules={c['modules']} assignments={c['assignments']} quizzes={c['quizzes']} pages={c['pages']}")
    print(f"  source of truth saved: {args.out}/.source.imscc (imscc_record patches this to record your edits)")
    print("  Now any tool with --local reads it: e.g. workload_audit.py --local")
    return 0


if __name__ == "__main__":
    sys.exit(main())

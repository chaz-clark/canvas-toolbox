"""
module_settings_sync.py

Reconciliation of a target course's prefix-matched module SETTINGS only.
Never creates, deletes, or edits content — only:
  - module prerequisite chain (each matched module requires the prior one)
  - module requirement mode ("complete all")
  - per-item completion_requirement

Target / scope (all default to the prior ITM-327 behavior if omitted):
  --target <course_id>     course to plan/write (default: MASTER_COURSE_ID env)
  --module-prefix <str>    slug prefix selecting modules (default: "sprint-")
  --yes                    apply without the APPLY prompt (caller already confirmed the plan with the instructor)
  --allow-enrolled         write to a live course / Blueprint child (the course guard refuses otherwise)
  --rename-match <str>     enable self-assessment rename-discovery, matching
                           item titles containing <str> (default: OFF — no
                           rename-discovery unless this is given)

Two completion-gate policies (--policy):

  chain-complete  (DEFAULT — AGENTS.md "Completion requirements" rule):
    Every gateable item gets a chain-safe completion requirement by type:
    Assignment/Quiz -> must_submit, Discussion -> must_contribute,
    Page/ExternalTool/ExternalUrl -> must_view. SubHeaders and unknown
    types are left untouched (never strips a requirement). Does not need
    the blueprint; operates on the target course only.

  graded-work-only  (OPT-IN — accepted deviation from the AGENTS.md rule;
    originally an ITM-327 instructor request):
    "complete all" is satisfied by exactly the gradable items
    (Assignment / classic Quiz) that exist in BOTH master and the
    blueprint module (title-matched). Every other item (pages, tools,
    master-only, blueprint-only) has its completion requirement REMOVED
    so the gate is graded work only. Requires BLUEPRINT_COURSE_ID and
    runs rename-discovery (only when --rename-match is given).

Matching is by title slug across courses, never by ID (AGENTS.md Rule 2).
Module/item writes are form-encoded (AGENTS.md External System Lessons).

Where it writes (#957): run in the course folder for the target course, --apply
writes the plan into the matched modules' _module.json files and sends each with the
course's update (canvas_sync --update), which checks Canvas first and reads the
settings back (#956). It stops first, sending nothing, if those modules have other
changes not yet in Canvas, or if the course folder doesn't keep their settings yet.
A module that shares its folder with another (one not refreshed since 3.2.22), or a prerequisite whose title another
module shares, can't be kept in the folder: then the run writes directly, as before,
and says why. A module whose update didn't fully land gets Canvas's settings back in
its file, so the plan isn't left waiting there. For another course (the Blueprint, a
Course Section) it writes directly. Renaming items (--rename-match) is always direct;
after the renames, only changes that were in the list shown are sent, and anything new waits
for the next run (#1078);
refresh afterwards so the course folder has the new titles.

"Complete one" -> "complete all" (#958): Canvas's API takes requirement_count only in
Canvas Career courses (the only ones whose modules show it). Elsewhere the plan says
to change it in Canvas and doesn't send it.

Usage:
    uv run python tools/module_settings_sync.py                          # --plan, chain-complete (default)
    uv run python tools/module_settings_sync.py --policy graded-work-only
    uv run python tools/module_settings_sync.py --apply                  # write (confirmation-gated)
    # Reproduce the original ITM-327 behavior exactly:
    uv run python tools/module_settings_sync.py --policy graded-work-only --rename-match "performance review"
"""

import argparse
from _write_flag import add_write_flag  # #585: flags that change Canvas
from _typed_answer import typed_answer
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import _canvas_retry as _cr  # a dropped connection never ends a run partway (#445)

import _json_report as _out
import canvas_course_guard as guard
import _folders

from __toolbox_version__ import __version__

try:
    from _env_loader import load_env, force_utf8_console
    load_env()
except ImportError:
    def force_utf8_console() -> None:
        pass  # No-op if _env_loader not available

CANVAS_API_TOKEN = os.environ.get("CANVAS_API_TOKEN", "")
_raw_url = os.environ.get("CANVAS_BASE_URL", "").strip().rstrip("/")
if _raw_url and not _raw_url.startswith("http"):
    _raw_url = "https://" + _raw_url
CANVAS_BASE_URL = _raw_url

MASTER_COURSE_ID = os.environ.get("MASTER_COURSE_ID", "")
BLUEPRINT_COURSE_ID = os.environ.get("BLUEPRINT_COURSE_ID", "")

GRADABLE_TYPES = {"Assignment", "Quiz"}

# chain-complete policy: item type -> chain-safe completion requirement.
# Faithful to the AGENTS.md "Completion requirements" rule (must_submit for
# assignments/quizzes, must_view for pages/tools/URLs) + discussions ->
# must_contribute. Types absent from this map (e.g. SubHeader) are left
# untouched — chain-complete never strips a requirement.
CHAIN_COMPLETE_REQ = {
    "Assignment": "must_submit",
    "Quiz": "must_submit",
    "Discussion": "must_contribute",
    "Page": "must_view",
    "ExternalTool": "must_view",
    "ExternalUrl": "must_view",
}


# --json (#1057): what each code means, in plain words
_REASONS = {
    "canvas_only": "Canvas only lets this be changed on its own page: set the module to \"complete all\" in its settings there.",
    "not_kept": "Canvas was read afterwards and doesn't have this change. The messages say why, if Canvas gave a reason.",
    "changed_meanwhile": "Someone changed this in Canvas during the run, so it wasn't sent. Run a new preview.",
    "module_not_found": "The module or item wasn't found when Canvas was read afterwards. Check Canvas first.",
    # notices: about the whole run
    "refresh_afterwards": "The change goes directly to Canvas. Refresh the course from Canvas afterwards, so the course folder has it.",
    "more_to_change": "Canvas now has settings to change that weren't in this list. Run a new preview to see them.",
    "no_blueprint_match": "A module has no match in the Blueprint, so its items would lose their requirements. Check the list.",
    # why nothing was sent
    "settings_missing": "The Canvas address, token or course isn't set up in this folder.",
    "course_refused": "The course check refused this course.",
    "not_confirmed_by_person": "The update wasn't confirmed.",
    "refresh_first": "The course folder doesn't have this module's settings as Canvas has them now. Refresh it from Canvas first.",
    "unsent_changes": "The course folder has changes to this module that aren't in Canvas yet. Update Canvas with them, or refresh them, first.",
}
_ENDS: dict[str, tuple[str, str | None]] = {}  # --json: how each change ended, as far as is known


def _changes(result) -> dict[str, dict]:
    """Each change in a plan by a stable id, made of Canvas's own ids."""
    names = {m["id"]: m["name"] for m in result["ms_mods"]}
    out: dict[str, dict] = {}
    for r in result["renames"]:
        out[_ident(r["module_id"], f"item-{r['item_id']}/title")] = {
            "action": "rename item", "before": r["from"], "expected": r["to"]}
    for p in result["plan"]:
        mid = p["module"]["id"]
        changed, cur, want, _prior = p["prereq"]
        if changed:
            out[_ident(mid, "prerequisites")] = {
                "action": "set module prerequisites",
                "before": ", ".join(str(names.get(i, i)) for i in cur) or None,
                "expected": ", ".join(str(names.get(i, i)) for i in want) or None, "want": want}
        if p["req_count"] or p.get("req_manual"):
            out[_ident(mid, "requirement-mode")] = {
                "action": "set requirement mode", "before": "one", "expected": "all",
                "reason": None if p["req_count"] else "canvas_only"}
        for a in p["items"]:
            out[_ident(mid, f"item-{a['item_id']}")] = {
                "action": "set item requirement" if a["want"] else "remove item requirement",
                "before": a["cur"], "expected": a["want"]}
    return out


def _ident(module_id, what: str) -> str:
    return f"module-{module_id}/{what}"


def _sending(ident: str) -> None:
    _ENDS[ident] = (_out.UNSURE, "connection_dropped")  # until Canvas answers


def _answered(ident: str, *status: int) -> None:
    """Canvas's answer to each request of a change; reading Canvas afterwards settles it
    (_settle)."""
    refused = [400 <= s < 500 for s in status]
    _ENDS[ident] = ((_out.NOT_DONE, "canvas_refused") if all(refused) else
                    (_out.UNSURE, "partly_landed" if any(refused) else "not_confirmed"))


def _wanted(one: dict):
    """A change's new value: module ids for prerequisites, since titles can be shared."""
    return one.get("want", one["expected"])


def _only_shown(result, shown: dict[str, dict]) -> dict:
    """After renames the plan is made again from Canvas. Only what was in the list the
    instructor saw is sent (#1078); the rest shows in the check at the end."""
    now = _changes(dict(result, renames=[]))
    ok = {i for i, one in now.items() if i in shown and _wanted(one) == _wanted(shown[i])}
    if set(now) - ok:
        print(f"{len(set(now) - ok)} change(s) weren't in the list above: a module was changed in "
              "Canvas in the meantime. They aren't sent.")
    has = {}  # what Canvas has now for each thing a plan can change
    for m in result["ms_mods"]:
        has[_ident(m["id"], "prerequisites")] = sorted(m.get("prerequisite_module_ids") or [])
        has.update({_ident(m["id"], f"item-{i['id']}"): _req_type(i) for i in m.get("_items") or []})
    for ident in set(shown) - ok:
        if not ident.endswith("/title") and not shown[ident].get("reason"):
            _ENDS[ident] = ((_out.DONE, "already_in_canvas")  # someone else made it
                            if ident in has and has[ident] == _wanted(shown[ident])
                            else (_out.NOT_DONE, "changed_meanwhile"))
    plan = []
    for p in result["plan"]:
        mid = p["module"]["id"]
        changed, *rest = p["prereq"]
        plan.append(dict(p, prereq=(changed and _ident(mid, "prerequisites") in ok, *rest),
                         req_count=p["req_count"] and _ident(mid, "requirement-mode") in ok,
                         items=[a for a in p["items"] if _ident(mid, f"item-{a['item_id']}") in ok]))
    return dict(result, plan=plan)


def _settle(verify) -> None:
    """--json: how each change that was sent ended, from Canvas as it is now."""
    left = _changes(verify)
    there = {p["module"]["id"]: {i.get("id") for i in p["module"]["_items"]} for p in verify["plan"]}
    for ident, (_was, code) in list(_ENDS.items()):
        module, _, what = ident.partition("/")
        items = there.get(int(module.removeprefix("module-")))
        item = re.match(r"item-(\d+)", what)
        if code in ("already_in_canvas", "changed_meanwhile"):
            continue  # nothing was sent for it
        if items is None or (item and int(item[1]) not in items):
            _ENDS[ident] = (_out.UNSURE, "module_not_found")
        elif ident in left:
            _ENDS[ident] = ((_out.UNSURE, code) if code == "partly_landed" else
                            (_out.NOT_DONE, code if code == "canvas_refused" else "not_kept"))
        else:
            _ENDS[ident] = (_out.DONE, None)
    if any(_ENDS[i][1] == "changed_meanwhile" if i in _ENDS else not _out.planned(i) for i in left):
        _out.notice("more_to_change")


def _check_env(policy: str, target: str):
    required = [
        ("CANVAS_BASE_URL", CANVAS_BASE_URL and CANVAS_BASE_URL != "https://"),
        ("CANVAS_API_TOKEN", CANVAS_API_TOKEN),
        ("target course id (--target or MASTER_COURSE_ID env)", target),
    ]
    # BLUEPRINT_COURSE_ID is only needed by graded-work-only (it title-matches
    # against the blueprint roster + runs rename-discovery). chain-complete
    # operates on the target course alone.
    if policy == "graded-work-only":
        required.append(("BLUEPRINT_COURSE_ID", BLUEPRINT_COURSE_ID))
    missing = [n for n, v in required if not v]
    if missing:
        print(f"ERROR: Missing env vars: {', '.join(missing)}")
        sys.exit(1)


def _headers() -> dict:
    return {"Authorization": f"Bearer {CANVAS_API_TOKEN}"}


def _get(endpoint: str, params: dict = None):
    url = f"{CANVAS_BASE_URL}/api/v1{endpoint}"
    results = []
    while url:
        resp = _cr.answer("GET", url, headers=_headers(), params=params, timeout=20)
        if resp.status_code >= 400:
            print(f"Canvas didn't answer, so {endpoint} couldn't be read. Try again in a minute."
                  if isinstance(resp, _cr.NoAnswer) else
                  f"ERROR {resp.status_code} GET {endpoint}: {resp.text[:200]}")
            _out.refuse("canvas_unreachable")
            sys.exit(1)
        data = resp.json()
        if isinstance(data, list):
            results.extend(data)
        else:
            return data
        url = None
        for part in resp.headers.get("Link", "").split(","):
            if 'rel="next"' in part:
                url = part.split(";")[0].strip().strip("<>")
        params = None
    return results


def _put_form(endpoint: str, data) -> tuple:
    """Form-encoded PUT (Canvas ignores JSON for module/item writes)."""
    resp = _cr.answer("PUT", f"{CANVAS_BASE_URL}/api/v1{endpoint}",
                         headers=_headers(), data=data, timeout=20)
    return resp.status_code, resp.text[:200]


def _slug(text: str) -> str:
    text = (text or "").lower()
    text = re.sub(r"[^\w\s-]", "", text)
    text = re.sub(r"[\s_]+", "-", text)
    return re.sub(r"-+", "-", text).strip("-")[:80]


def _req_type(item: dict):
    cr = item.get("completion_requirement")
    return cr.get("type") if cr else None


def _is_target_module(name: str, prefix: str) -> bool:
    return _slug(name).startswith(prefix)


def fetch_modules(course_id: str) -> list:
    """Modules with items attached (items via the per-module endpoint)."""
    mods = _get(f"/courses/{course_id}/modules", params={"per_page": 100})
    for m in mods:
        m["_items"] = _get(
            f"/courses/{course_id}/modules/{m['id']}/items",
            params={"per_page": 100})
    return mods


def report_chain(mods: list, label: str, prefix: str):
    """Print each course's matched-module prerequisite chain by name."""
    id_to_name = {m["id"]: m["name"] for m in mods}
    sprints = sorted((m for m in mods if _is_target_module(m["name"], prefix)),
                     key=lambda m: m.get("position", 0))
    print(f"\n{label} module prerequisite chain (prefix '{prefix}'):")
    for m in sprints:
        prereqs = [id_to_name.get(p, f"<id {p}>")
                   for p in (m.get("prerequisite_module_ids") or [])]
        print(f"  {m['name']}  <-  {prereqs or 'NONE'}")


def discover_renames(ms_mods: list, bp_mods: list, prefix: str,
                      rename_match: str) -> list:
    """
    Locate target-course Assignment items whose title contains rename_match
    (case-insensitive) that do NOT title-match their blueprint module, and
    that have exactly one blueprint counterpart also matching rename_match.
    Returns rename instructions to the EXACT blueprint title (fetched, never
    transcribed). Caller only invokes this when rename_match is non-empty.
    """
    needle = rename_match.lower()
    bp_by_slug = {_slug(m["name"]): m for m in bp_mods}
    renames = []
    for m in ms_mods:
        if not _is_target_module(m["name"], prefix):
            continue
        bp_mod = bp_by_slug.get(_slug(m["name"]))
        if not bp_mod:
            continue
        bp_slugs = {_slug(it.get("title", "")) for it in bp_mod["_items"]}
        bp_self = [it for it in bp_mod["_items"]
                   if it.get("type") == "Assignment"
                   and needle in it.get("title", "").lower()]
        for it in m["_items"]:
            t = it.get("title", "")
            if (it.get("type") == "Assignment"
                    and needle in t.lower()
                    and _slug(t) not in bp_slugs and len(bp_self) == 1):
                renames.append({
                    "module": m["name"],
                    "module_id": m["id"],
                    "item_id": it["id"],
                    "content_id": it.get("content_id"),
                    "from": t,
                    "to": bp_self[0]["title"],
                })
    return renames


def apply_renames(renames: list, target: str) -> int:
    cid = target
    failed = 0
    for r in renames:
        ok, answers = True, []
        ident = _ident(r["module_id"], f"item-{r['item_id']}/title")
        _sending(ident)
        if r["content_id"]:
            sc, body = _put_form(
                f"/courses/{cid}/assignments/{r['content_id']}",
                {"assignment[name]": r["to"]})
            ok = sc < 400
            answers.append(sc)
            if not ok:
                print(f"  RENAME FAIL (assignment) {r['from']!r}: {body}")
        sc, body = _put_form(
            f"/courses/{cid}/modules/{r['module_id']}/items/{r['item_id']}",
            {"module_item[title]": r["to"]})
        _answered(ident, *answers, sc)
        # module item title for content items follows the assignment; a 400
        # here is non-fatal if the assignment rename succeeded.
        failed += not ok
        print(f"  RENAMED {r['from']!r} -> {r['to']!r} "
              f"({'OK' if ok else 'FAILED'})")
    return failed


def build_plan(policy: str, target: str, prefix: str, rename_match: str):
    ms_mods = fetch_modules(target)

    if policy == "graded-work-only":
        bp_mods = fetch_modules(BLUEPRINT_COURSE_ID)
        # Renamed self-assessments: reflect the new title in-memory so the
        # item plan shows post-rename state (they title-match -> keep
        # must_submit). Rename-discovery is opt-in: only when --rename-match
        # is given (default OFF — no ITM-327 assumption on a generic course).
        renames = (discover_renames(ms_mods, bp_mods, prefix, rename_match)
                   if rename_match else [])
        rename_by_item = {r["item_id"]: r["to"] for r in renames}
        for m in ms_mods:
            for it in m["_items"]:
                if it["id"] in rename_by_item:
                    it["title"] = rename_by_item[it["id"]]
        # Blueprint roster: module-slug -> set of gradable item title-slugs.
        bp_roster = {
            _slug(m["name"]): {
                _slug(it.get("title", ""))
                for it in m["_items"] if it.get("type") in GRADABLE_TYPES
            }
            for m in bp_mods
        }
    else:  # chain-complete — no blueprint, no renames
        bp_mods = []
        renames = []
        bp_roster = {}

    sprint_mods = sorted(
        (m for m in ms_mods if _is_target_module(m["name"], prefix)),
        key=lambda m: m.get("position", 0),
    )

    plan = []
    for idx, m in enumerate(sprint_mods):
        mslug = _slug(m["name"])
        roster = bp_roster.get(mslug)
        prior = sprint_mods[idx - 1] if idx > 0 else None

        cur_prereqs = sorted(m.get("prerequisite_module_ids") or [])
        want_prereqs = sorted([prior["id"]] if prior else [])
        prereq_change = (cur_prereqs != want_prereqs, cur_prereqs, want_prereqs,
                         prior["name"] if prior else None)

        # "Complete one": requirement_type "one". Canvas gives requirement_count, and
        # takes a change to it, only in Canvas Career courses; elsewhere the change is
        # made in Canvas, so it's planned as a note, not sent (#958, L62).
        complete_one = (m.get("requirement_type") == "one"
                        or m.get("requirement_count") == 1)
        req_count_change = complete_one and "requirement_count" in m
        req_manual = complete_one and "requirement_count" not in m

        item_actions = []
        for it in m["_items"]:
            itype = it.get("type", "")
            if itype == "SubHeader":
                continue  # SubHeaders cannot hold a completion requirement
            if policy == "graded-work-only":
                tslug = _slug(it.get("title", ""))
                in_bp = roster is not None and tslug in roster
                want = ("must_submit"
                        if (itype in GRADABLE_TYPES and in_bp) else None)
            else:  # chain-complete
                if itype not in CHAIN_COMPLETE_REQ:
                    continue  # unknown type — leave as-is, never strip
                want = CHAIN_COMPLETE_REQ[itype]
            cur = _req_type(it)
            if cur != want:
                action = (f"SET {want}" if want else "REMOVE requirement")
                item_actions.append({
                    "item_id": it["id"], "title": it.get("title", ""),
                    "type": itype, "cur": cur, "want": want,
                    "action": action,
                })

        plan.append({
            "module": m, "roster_found": roster is not None,
            "prereq": prereq_change, "req_count": req_count_change,
            "req_manual": req_manual,
            "items": item_actions,
        })
    return {"plan": plan, "renames": renames, "policy": policy,
            "target": target, "prefix": prefix, "rename_match": rename_match,
            "ms_mods": ms_mods, "bp_mods": bp_mods}


def print_plan(result):
    plan, renames = result["plan"], result["renames"]
    policy = result.get("policy", "graded-work-only")
    target = result["target"]
    prefix = result["prefix"]
    rename_match = result["rename_match"]
    if result["bp_mods"]:
        report_chain(result["bp_mods"], "BLUEPRINT", prefix)
    report_chain(result["ms_mods"], "TARGET", prefix)
    print("\n" + "=" * 72)
    print(f"PLAN — target course {target}, settings only")
    print(f"SCOPE: module-prefix='{prefix}'  rename-match="
          + (f"'{rename_match}'" if rename_match else "OFF"))
    print(f"POLICY: {policy}", end="")
    if policy == "chain-complete":
        print("  (default; AGENTS.md Completion-requirements rule. "
              "For the prior behavior pass --policy graded-work-only)")
    else:
        print("  (opt-in; accepted deviation from the AGENTS.md "
              "Completion-requirements rule — see module docstring)")
    print("=" * 72)
    total = len(renames)
    if renames:
        print("\nRENAME (master assignment -> exact blueprint title):")
        for r in renames:
            print(f"  [{r['module']}] {r['from']!r}\n      -> {r['to']!r}")
    for p in plan:
        m = p["module"]
        changed, cur, want, prior_name = p["prereq"]
        print(f"\n[{m['name']}]  (master module id {m['id']})")
        if policy == "graded-work-only" and not p["roster_found"]:
            print("  ! no blueprint module matched this title — all item "
                  "requirements would be REMOVED. Review carefully.")
        if changed:
            print(f"  PREREQ: {cur or '[]'} -> {want or '[]'}"
                  + (f"  (prior sprint: {prior_name})" if prior_name else "  (Sprint 1: none)"))
            total += 1
        else:
            print(f"  prereq OK ({cur or 'none'})")
        if p["req_count"]:
            print("  REQUIREMENT MODE: 'complete one' -> 'complete all'")
            total += 1
        elif p.get("req_manual"):
            print("  REQUIREMENT MODE: 'complete one'. Canvas's API can't change this in "
                  "this course: change it to 'complete all' in Canvas, in the module's "
                  "settings (#958). Not sent.")
        else:
            print("  requirement mode OK (complete all)")
        if p["items"]:
            for a in p["items"]:
                total += 1
                print(f"  {a['action']:<22} {a['title']!r} ({a['type']}) "
                      f"[{a['cur'] or '—'} -> {a['want'] or '—'}]")
        else:
            print("  item requirements already correct")
    print("\n" + "=" * 72)
    print(f"{total} change(s) planned across {len(plan)} matched modules.")
    return total


def apply_plan(result):
    cid = result["target"]
    applied, failed = 0, 0

    if result["renames"]:
        print("Renaming target assignments to match blueprint titles...")
        shown = _changes(result)
        failed += apply_renames(result["renames"], cid)
        # Re-fetch: renamed items now title-match, so they drop out of the
        # removal plan and correctly keep must_submit.
        result = build_plan(result["policy"], result["target"],
                            result["prefix"], result["rename_match"])
        result = _only_shown(result, shown)

    for p in result["plan"]:
        m = p["module"]
        mid = m["id"]
        changed, _cur, want, _pn = p["prereq"]
        if changed:
            data = ([("module[prerequisite_module_ids][]", want[0])] if want
                    else [("module[prerequisite_module_ids][]", "")])
            _sending(_ident(mid, "prerequisites"))
            sc, body = _put_form(f"/courses/{cid}/modules/{mid}", data)
            _answered(_ident(mid, "prerequisites"), sc)
            ok = sc < 400
            applied += ok
            failed += not ok
            print(f"[{m['name']}] prereq {'OK' if ok else 'FAIL ' + body}")
        if p["req_count"]:
            _sending(_ident(mid, "requirement-mode"))
            sc, body = _put_form(f"/courses/{cid}/modules/{mid}",
                                 {"module[requirement_count]": ""})
            _answered(_ident(mid, "requirement-mode"), sc)
            ok = sc < 400
            failed += not ok
            # Canvas answers 200 and may ignore it (#958, L62): only the check below counts.
            print(f"[{m['name']}] requirement mode "
                  f"{'sent; checked below' if ok else 'Refused ' + body}")
        for a in p["items"]:
            iid = a["item_id"]
            # SET: send the [type] subkey. REMOVE: send the whole
            # completion_requirement blank — Canvas treats a blank object as
            # "clear", but a blank [type] as an invalid type.
            data = ({"module_item[completion_requirement][type]": a["want"]}
                    if a["want"] else {"module_item[completion_requirement]": ""})
            _sending(_ident(mid, f"item-{iid}"))
            sc, body = _put_form(
                f"/courses/{cid}/modules/{mid}/items/{iid}", data)
            _answered(_ident(mid, f"item-{iid}"), sc)
            ok = sc < 400
            applied += ok
            failed += not ok
            print(f"[{m['name']}] {a['action']} {a['title']!r}: "
                  f"{'OK' if ok else 'FAIL ' + body}")
    print("\n" + "=" * 72)
    print(f"Sent {applied}, refused {failed}. Checking Canvas...")
    return verify_plan(result, failed)


def verify_plan(result, failed: int = 0) -> bool:
    """Read Canvas again and rebuild the plan: nothing left to change is Done."""
    verify = build_plan(result["policy"], result["target"],
                        result["prefix"], result["rename_match"])
    remaining = print_plan(verify)
    if _out.active():
        _settle(verify)
    if remaining == 0 and failed == 0:
        print("Done: the matched modules' settings now match the policy in Canvas.")
        ok = True
    else:
        print(f"Not done: {remaining} change(s) above are still to make. Run this again "
              "to see them, after checking the reasons above.")
        ok = False
    if any(p.get("req_manual") for p in verify["plan"]):
        print('Still to do in Canvas: a module above is "complete one". Canvas\'s API can\'t '
              'change that in this course; change it to "complete all" in the module\'s '
              "settings in Canvas (#958).")
    return ok


def course_folder(course_id: str) -> tuple[Path | None, str]:
    """(the course folder, "") when this runs in the one for `course_id`: there the
    plan goes through it (#957). Else (None, why there's none for this course)."""
    root = _folders.course_root()
    if not root:
        return None, "there's no course folder here"
    here = os.environ.get("CANVAS_COURSE_ID", "").strip()
    if here != str(course_id):
        return None, (f"this course folder is for course {here or '(none set)'}, "
                      f"not course {course_id}")
    return root, ""


def _planned(result) -> list:
    return [p for p in result["plan"] if p["prereq"][0] or p["req_count"] or p["items"]]


def _canvas_settings(m: dict, names: dict) -> dict:
    """What Canvas has for a module's settings, in its _module.json's terms (#956)."""
    from _sync_state import module_settings
    return module_settings({
        "prerequisites": [names.get(i, f"module-{i}") for i in m.get("prerequisite_module_ids") or []],
        "requirement_mode": m.get("requirement_type") or "all",
        "require_sequential_progress": bool(m.get("require_sequential_progress")),
        "items": [{"module_item_id": i.get("id"),
                   "completion_requirement": i.get("completion_requirement")}
                  for i in m.get("_items") or []],
    })


def _index(root: Path) -> dict:
    try:
        return json.loads((root / ".canvas" / "index.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def folder_problem(result, root: Path) -> tuple[str, str] | tuple[str, str, str] | None:
    """Whether the plan can go through the course folder, checked before the
    instructor is asked and before anything is written or sent (#957):
    None when it can; ("direct", why) when the folder can't hold these settings, so
    the run writes directly as before; ("stop", why, code) when the folder must be
    brought up to date first."""
    from _sync_state import module_changed
    index = _index(root)
    entries = [e for e in index.get("modules") or [] if isinstance(e, dict)]
    by_id = {e.get("canvas_id"): e for e in entries}
    names = {m["id"]: m["name"] for m in result["ms_mods"]}
    for p in _planned(result):
        m = p["module"]
        e = by_id.get(m["id"])
        if e and not isinstance(e.get("settings"), dict) and \
                sum(x.get("module_file") == e.get("module_file") for x in entries) > 1:
            return "direct", (f'"{m["name"]}" shares its folder in the course folder with '
                              "another module, so the folder can't keep its settings")
        changed, _cur, want, _pn = p["prereq"]
        if changed and any(sum(n == names[i] for n in names.values()) > 1 for i in want):
            return "direct", (f'the module "{m["name"]}" must require has a title another '
                              "module shares, and the course folder names prerequisites "
                              "by title")
        if not e or not isinstance(e.get("settings"), dict):
            return "stop", (f'The course folder doesn\'t keep the settings of "{m["name"]}" '
                            "yet. Refresh the course from Canvas, then run this again."), "refresh_first"
        path = root / e["module_file"]
        if module_changed(dict(e, module_file=str(path))):
            return "stop", (f'"{m["name"]}" has changes to its settings or title in the '
                            "course folder "
                            f"not yet in Canvas ({path}). Update Canvas with them, or refresh "
                            "them from Canvas, then run this again."), "unsent_changes"
        if _canvas_settings(m, names) != e["settings"]:
            return "stop", (f'"{m["name"]}" was changed in Canvas since the course folder\'s '
                            f"last refresh. Refresh it from Canvas (canvas_sync --pull {path}), "
                            "then run this again."), "refresh_first"
    return None


def apply_through_course_folder(result, root: Path, allow_enrolled: bool) -> None:
    """Write the plan into each matched module's _module.json and send it with the
    course's update, one module at a time (#957). The update checks Canvas first and
    reads each module back. A module the update didn't fully send gets Canvas's
    settings back in its file, so the plan isn't left waiting there."""
    from _sync_state import module_settings_changed
    by_id = {e.get("canvas_id"): e for e in _index(root).get("modules") or []
             if isinstance(e, dict)}
    names = {m["id"]: m["name"] for m in result["ms_mods"]}
    files = []
    for p in _planned(result):
        path = root / by_id[p["module"]["id"]]["module_file"]
        d = json.loads(path.read_text(encoding="utf-8"))
        changed, _cur, want, _pn = p["prereq"]
        if changed:
            d["prerequisites"] = [names[i] for i in want]
        if p["req_count"]:
            d["requirement_mode"] = "all"
        wants = {a["item_id"]: a["want"] for a in p["items"]}
        for it in d.get("items") or []:
            if it.get("module_item_id") in wants:
                w = wants[it["module_item_id"]]
                it["completion_requirement"] = {"type": w} if w else None
        path.write_text(json.dumps(d, indent=2), encoding="utf-8")
        files.append((p["module"], path))
    sync = str(Path(__file__).with_name("canvas_sync.py"))
    for m, path in files:
        for ident, one in _changes(dict(result, renames=[], plan=[
                p for p in result["plan"] if p["module"] is m])).items():
            if not one.get("reason"):  # it was sent; Canvas is read again at the end
                _ENDS[ident] = (_out.UNSURE, "not_confirmed")
        cmd = [sys.executable, sync, "--update", str(path.relative_to(root))]
        if allow_enrolled:
            cmd.append("--allow-enrolled")
        sys.stdout.flush()  # its output after ours, in order (#962)
        subprocess.run(cmd, cwd=root, check=False, **_out.child_output())
    after = {e.get("canvas_id"): e for e in _index(root).get("modules") or []
             if isinstance(e, dict)}
    for m, path in files:
        e = after.get(m["id"])
        if e and module_settings_changed(dict(e, module_file=str(path))):
            print(f'Canvas didn\'t take all of "{m["name"]}"\'s settings, so its settings file '
                  "is set back to what Canvas has.")
            sys.stdout.flush()
            subprocess.run([sys.executable, sync, "--pull", str(path.relative_to(root))],
                           cwd=root, check=False, **_out.child_output())


def main():
    force_utf8_console()  # Fix issue #123 — Windows cp1252 console crash

    ap = argparse.ArgumentParser()
    ap.add_argument("--version", action="version",
                    version=f"canvas-toolbox {__version__}")
    add_write_flag(ap, "--apply", action="store_true",
                    help="write changes to the target (default is read-only plan)")
    ap.add_argument("--policy", choices=["chain-complete", "graded-work-only"],
                    default="chain-complete",
                    help="completion-gate policy (default: chain-complete, "
                         "AGENTS.md Completion-requirements rule). "
                         "graded-work-only is the opt-in ITM-327 deviation.")
    ap.add_argument("--target", default="",
                    help="course id to plan/write (default: MASTER_COURSE_ID env)")
    ap.add_argument("--module-prefix", default="sprint-",
                    help="slug prefix selecting modules (default: 'sprint-')")
    ap.add_argument("--yes", action="store_true",
                    help="apply without the interactive APPLY prompt. Only for a caller that has "
                         "ALREADY shown this exact plan to the instructor and had them confirm it "
                         "(e.g. a program's own confirm step). Never add it on your own judgment.")
    ap.add_argument("--allow-enrolled", action="store_true",
                    help="write even though the target has enrolled students or is a Blueprint "
                         "child (the course guard refuses otherwise). After a plain yes to the question the preview prints.")
    ap.add_argument("--rename-match", default="",
                    help="enable self-assessment rename-discovery, matching item "
                         "titles containing this substring (default: OFF). "
                         "graded-work-only only.")
    ap.add_argument("--json", action="store_true",
                    help="print the plan or the result as JSON, for a program to read; the "
                         "messages go to stderr")
    args = ap.parse_args()
    _out.start(args.json)

    target = args.target or MASTER_COURSE_ID
    _out.about(course_id=str(target))
    with _out.refusing("settings_missing"):
        _check_env(args.policy, target)
    # Same course guard as every other writer: refuses a live (enrolled, published) course or a Blueprint
    # child on --apply unless --allow-enrolled. Before this, the tool wrote to any course after "APPLY".
    with _out.refusing("course_refused"):
        guard.enforce(base_url=CANVAS_BASE_URL, headers=_headers(), course_id=target,
                      mode="write" if args.apply else "preview",
                      allow_override=args.allow_enrolled, label="module settings target")

    result = build_plan(args.policy, target, args.module_prefix,
                        args.rename_match)
    total = print_plan(result)
    root, why_none = course_folder(target)
    route = folder_problem(result, root) if root else None
    stopped = route[2] if route and len(route) > 2 else None
    if _out.active():
        for ident, one in _changes(result).items():
            _out.change(ident, one["action"], before=one["before"], expected=one["expected"],
                        reason=one.get("reason") or stopped)
        if root and (result["renames"] or (route and route[0] == "direct")):
            _out.notice("refresh_afterwards")
        if args.policy == "graded-work-only" and not all(p["roster_found"] for p in result["plan"]):
            _out.notice("no_blueprint_match")
    if root and route and route[0] == "direct":
        print(f"\nDirectly in Canvas: {route[1]}. A refresh brings the change into the "
              "course folder.")
        root = None
    elif root:
        print("\nThrough the course folder: applying writes these settings into each "
              "module's settings file in the course folder, then updates Canvas with them "
              "(#957).")
        if result["renames"]:
            print("Renaming items to the Blueprint's titles is done directly in Canvas; "
                  "refresh the course from Canvas afterwards so the course folder has them.")
    else:
        print(f"\nDirectly in Canvas: {why_none}, so there's no course folder to keep "
              "these module settings.")
    if route and route[0] == "stop":
        print(f"⛔ {route[1]}" + (" Nothing was written or sent." if args.apply else ""))
        if args.apply:
            _out.refuse(route[2])
            sys.exit(2)

    if not args.apply:
        _out.preview_ready()
        print("\nREAD-ONLY: nothing written. Re-run with --apply to write.")
        return
    if total == 0:
        _out.applying()
        print("\nNothing to apply.")
        return

    rm_disp = f"'{args.rename_match}'" if args.rename_match else "OFF"
    print(f"\n--apply will WRITE the above to course {target} "
          f"(live), policy={args.policy}, module-prefix='{args.module_prefix}', "
          f"rename-match={rm_disp}. Content is NOT touched — settings only.")
    if args.yes:
        print("--yes: the caller confirmed this plan with the instructor; not prompting.")
        confirm = "APPLY"
    else:
        try:
            confirm = typed_answer('Type "APPLY" to proceed: ').strip()
        except (EOFError, KeyboardInterrupt):
            confirm = ""
    if confirm != "APPLY":
        _out.refuse("not_confirmed_by_person")
        print("Aborted — no changes written.")
        return
    _out.applying()
    if not root:
        if not apply_plan(result):
            sys.exit(1)
        return
    failed = 0
    if result["renames"]:  # item titles change directly in Canvas
        shown = _changes(result)
        print("Renaming target assignments to match blueprint titles (directly in Canvas)...")
        failed += apply_renames(result["renames"], target)
        result = build_plan(result["policy"], target, result["prefix"], result["rename_match"])
        result = _only_shown(result, shown)
    apply_through_course_folder(result, root, args.allow_enrolled)
    print("\n" + "=" * 72)
    print("Checking Canvas...")
    if not verify_plan(result, failed):
        sys.exit(1)


def _run() -> None:
    with _out.running("module_settings_sync.py", _REASONS):
        try:
            main()
        finally:
            for ident, (how, why) in _ENDS.items():
                _out.ended(ident, how, why)


if __name__ == "__main__":
    _run()

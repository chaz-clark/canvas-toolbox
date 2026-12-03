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

Usage:
    uv run python tools/module_settings_sync.py                          # --plan, chain-complete (default)
    uv run python tools/module_settings_sync.py --policy graded-work-only
    uv run python tools/module_settings_sync.py --apply                  # write (confirmation-gated)
    # Reproduce the original ITM-327 behavior exactly:
    uv run python tools/module_settings_sync.py --policy graded-work-only --rename-match "performance review"
"""

import argparse
from _write_flag import add_write_flag  # #585: flags that change Canvas
import os
import re
import sys

import requests

import canvas_course_guard as guard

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
        resp = requests.get(url, headers=_headers(), params=params, timeout=20)
        if resp.status_code >= 400:
            print(f"ERROR {resp.status_code} GET {endpoint}: {resp.text[:200]}")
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
    resp = requests.put(f"{CANVAS_BASE_URL}/api/v1{endpoint}",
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
        ok = True
        if r["content_id"]:
            sc, body = _put_form(
                f"/courses/{cid}/assignments/{r['content_id']}",
                {"assignment[name]": r["to"]})
            ok = sc < 400
            if not ok:
                print(f"  RENAME FAIL (assignment) {r['from']!r}: {body}")
        sc, body = _put_form(
            f"/courses/{cid}/modules/{r['module_id']}/items/{r['item_id']}",
            {"module_item[title]": r["to"]})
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

        # Canvas: requirement_count == 1 => complete ONE; null => complete ALL.
        req_count_change = m.get("requirement_count") == 1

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
        failed += apply_renames(result["renames"], cid)
        # Re-fetch: renamed items now title-match, so they drop out of the
        # removal plan and correctly keep must_submit.
        result = build_plan(result["policy"], result["target"],
                            result["prefix"], result["rename_match"])

    for p in result["plan"]:
        m = p["module"]
        mid = m["id"]
        changed, _cur, want, _pn = p["prereq"]
        if changed:
            data = ([("module[prerequisite_module_ids][]", want[0])] if want
                    else [("module[prerequisite_module_ids][]", "")])
            sc, body = _put_form(f"/courses/{cid}/modules/{mid}", data)
            ok = sc < 400
            applied += ok
            failed += not ok
            print(f"[{m['name']}] prereq {'OK' if ok else 'FAIL ' + body}")
        if p["req_count"]:
            sc, body = _put_form(f"/courses/{cid}/modules/{mid}",
                                 {"module[requirement_count]": ""})
            ok = sc < 400
            applied += ok
            failed += not ok
            print(f"[{m['name']}] requirement mode {'OK' if ok else 'FAIL ' + body}")
        for a in p["items"]:
            iid = a["item_id"]
            # SET: send the [type] subkey. REMOVE: send the whole
            # completion_requirement blank — Canvas treats a blank object as
            # "clear", but a blank [type] as an invalid type.
            data = ({"module_item[completion_requirement][type]": a["want"]}
                    if a["want"] else {"module_item[completion_requirement]": ""})
            sc, body = _put_form(
                f"/courses/{cid}/modules/{mid}/items/{iid}", data)
            ok = sc < 400
            applied += ok
            failed += not ok
            print(f"[{m['name']}] {a['action']} {a['title']!r}: "
                  f"{'OK' if ok else 'FAIL ' + body}")
    print("\n" + "=" * 72)
    print(f"Applied {applied}, failed {failed}. Re-verifying...")

    # Verify by rebuilding the plan — zero remaining changes == success.
    verify = build_plan(result["policy"], result["target"],
                        result["prefix"], result["rename_match"])
    remaining = print_plan(verify)
    if remaining == 0 and failed == 0:
        print("VERIFIED: target module settings now match the policy.")
    else:
        print("INCOMPLETE: re-run --plan and inspect the remaining items above.")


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
                         "(e.g. the desktop app's confirm sheet). Never add it on your own judgment.")
    ap.add_argument("--allow-enrolled", action="store_true",
                    help="write even though the target has enrolled students or is a Blueprint "
                         "child (the course guard refuses otherwise). Instructor's explicit say-so only.")
    ap.add_argument("--rename-match", default="",
                    help="enable self-assessment rename-discovery, matching item "
                         "titles containing this substring (default: OFF). "
                         "graded-work-only only.")
    args = ap.parse_args()

    target = args.target or MASTER_COURSE_ID
    _check_env(args.policy, target)
    # Same course guard as every other writer: refuses a live (enrolled, published) course or a Blueprint
    # child on --apply unless --allow-enrolled. Before this, the tool wrote to any course after "APPLY".
    guard.enforce(base_url=CANVAS_BASE_URL, headers=_headers(), course_id=target,
                  mode="write" if args.apply else "read",
                  allow_override=args.allow_enrolled, label="module settings target")

    result = build_plan(args.policy, target, args.module_prefix,
                        args.rename_match)
    total = print_plan(result)

    if not args.apply:
        print("\nREAD-ONLY: nothing written. Re-run with --apply to write.")
        return
    if total == 0:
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
            confirm = input('Type "APPLY" to proceed: ').strip()
        except (EOFError, KeyboardInterrupt):
            confirm = ""
    if confirm != "APPLY":
        print("Aborted — no changes written.")
        return
    apply_plan(result)


if __name__ == "__main__":
    main()

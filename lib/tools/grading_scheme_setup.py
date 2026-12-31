#!/usr/bin/env python3
"""
grading_scheme_setup.py — create a Canvas grading standard, verified by read-back.

WHY THIS EXISTS (#302)
  The toolkit could already READ a course's `grading_standard_id` (canvas_sync
  cmd_init) and PROPAGATE it master -> blueprint -> section (blueprint_sync,
  course_mirror). What it could not do is CREATE the standard those ids point at.
  So a course using a custom scale — competency tiers, specifications grading,
  anything that isn't A/B/C/D/F — had to be set up by hand in the Canvas UI before
  any of the propagation was usable.

  This closes that gap. It creates ONE course-level grading standard and, on
  request, sets it as the course default and/or attaches it to an EXPLICIT list of
  assignments (--assignment-ids, #372). Attaching changes how already-earned grades
  DISPLAY to enrolled students, so it is never inferred: the caller names the
  assignments, the default is a dry run, the course guard applies, and each
  assignment is read back. points_possible is never touched.

WHY THE WRITE IS READ BACK
  Same reason course dates are (#182): Canvas can answer 200 and not apply the
  change. `manage_grades` is restricted at some institutions, and a create that
  "succeeds" while leaving nothing behind is the worst outcome — the operator
  moves on and discovers it when grades render wrong. So the standard is fetched
  back and its entries compared before this reports success.

WHY THE SCALE IS VALIDATED BEFORE IT IS SENT
  Canvas accepts a scheme with a gap under the lowest tier and then has no letter
  for scores that fall in it. A refused command costs a retype; a silently
  incomplete scale costs a semester of wrong letters. So: descending, unique,
  within 0-100, and floored at 0.

Usage:
  # dry run (default) — validates and shows what would be created
  uv run python lib/tools/grading_scheme_setup.py \
      --title "Industry Performance Tiers" \
      --tiers "Leading:90,Strong:80,Solid:70,Building:60,Insufficient:0"

  # write it
  uv run python lib/tools/grading_scheme_setup.py --title ... --tiers ... --apply

  # write it and make it the course default
  uv run python lib/tools/grading_scheme_setup.py --title ... --tiers ... \
      --apply --set-course-default

  In the course folder for this course, the course default is chosen through the
  folder (#949): the scheme's id is written into _course.json and sent with the
  course's update, which reads it back. A hand edit of grading_standard_id there
  (or null to clear it) is sent the same way by the next update. Outside a course
  folder, or for another course, it's set directly.

Requires in .env: CANVAS_API_TOKEN, CANVAS_BASE_URL, and the env var named by
--target (default CANVAS_COURSE_ID).

Exit codes:
  0  created (or already present) and verified
  1  Canvas did not apply the write, read-back disagreed, Canvas couldn't be asked
     (for an existing scheme, or for the scored work on an assignment), or a create
     whose reply was lost couldn't be confirmed (Unsure). Running again is safe.
  2  configuration / validation error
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
from pathlib import Path

import requests
from dotenv import load_dotenv

import _folders
import _canvas_retry as _cr  # retry through a dropped connection; never re-send an unsure create (#445)
import canvas_course_guard as guard
from __toolbox_version__ import __version__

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
# The .env convention is scheme-less ("byui.instructure.com"); requests needs a
# scheme. Matches canvas_sync.py / rubric_quality_audit.py.
_raw_url = os.environ.get("CANVAS_BASE_URL", "").strip().rstrip("/")
if _raw_url and not _raw_url.startswith("http"):
    _raw_url = "https://" + _raw_url
CANVAS_BASE_URL = _raw_url

_TIMEOUT = 30

#: Named schemes so a course doesn't hand-type --tiers (#372).
PRESETS = {
    "performance-tiers": {
        "title": "Industry Performance Tiers",
        "tiers": "Leading:90,Strong:80,Solid:70,Building:60,Insufficient:0",
    },
}
# Canvas stores tier lower bounds as fractions and may echo them rounded, so
# read-back compares within a tolerance rather than by equality.
_VALUE_TOL = 1e-4


def _headers() -> dict:
    return {"Authorization": f"Bearer {CANVAS_API_TOKEN}"}


class ReadFailed(requests.exceptions.RequestException):
    """A read Canvas didn't answer, or refused. Never the same as "nothing there"
    (#445): a failed search would create a second scheme, and a failed count of
    scored work would get past --convert-graded."""


def _get(endpoint: str) -> list | dict | None:
    """Retried through a dropped connection (#445). None if it still fails."""
    try:
        resp = _cr.request("GET", f"{CANVAS_BASE_URL}/api/v1{endpoint}",
                           headers=_headers(), params={"per_page": 100},
                           timeout=_TIMEOUT, client=requests)
    except Exception:
        return None
    if resp.status_code >= 400:
        return None
    try:
        return resp.json()
    except Exception:
        return None


def _get_all(endpoint: str) -> list:
    """Every page of a list, following Canvas's `next` links (P-LL7, #581).
    Raises ReadFailed if any page can't be read: a partial list must never pass
    for the whole one."""
    url: str | None = f"{CANVAS_BASE_URL}/api/v1{endpoint}"
    params: dict | None = {"per_page": 100}
    out: list = []
    seen: set = set()
    while url and url not in seen:
        seen.add(url)
        try:
            resp = _cr.request("GET", url, headers=_headers(), params=params,
                               timeout=_TIMEOUT, client=requests)
            page = resp.json() if resp.status_code < 400 else None
        except Exception:
            page = None
        if not isinstance(page, list):
            raise ReadFailed(f"couldn't read {endpoint}")
        out += page
        url, params = resp.links.get("next", {}).get("url"), None
    return out


def _post(endpoint: str, payload: dict) -> tuple[dict | None, str]:
    """Returns (json, error_text). Canvas error bodies name the real cause
    (permissions, duplicate title), so they are surfaced rather than swallowed.
    Raises _cr.UnsureWrite when the create may have reached Canvas (#445)."""
    try:
        resp = _cr.request("POST", f"{CANVAS_BASE_URL}/api/v1{endpoint}",
                           headers=_headers(), json=payload, timeout=_TIMEOUT,
                           client=requests)
    except _cr.UnsureWrite:
        raise
    except Exception as e:
        return None, f"Canvas didn't answer after several tries ({type(e).__name__})"
    if resp.status_code >= 400:
        return None, f"HTTP {resp.status_code}: {resp.text[:300]}"
    try:
        return resp.json(), ""
    except Exception:
        return None, "response was not JSON"


# ---------------------------------------------------------------------------
# Scale parsing + validation
# ---------------------------------------------------------------------------

def parse_tiers(spec: str) -> list[dict]:
    """Parse "Leading:90,Strong:80,...". PURE — raises ValueError, writes nothing.

    The value is the tier's LOWER BOUND in percent, which is how Canvas models a
    scheme: each entry claims everything from its bound up to the next one."""
    tiers: list[dict] = []
    for chunk in (spec or "").split(","):
        chunk = chunk.strip()
        if not chunk:
            continue
        if ":" not in chunk:
            raise ValueError(f"expected NAME:PERCENT, got {chunk!r}")
        name, _, raw = chunk.rpartition(":")
        name = name.strip()
        if not name:
            raise ValueError(f"missing tier name in {chunk!r}")
        try:
            pct = float(raw)
        except ValueError:
            raise ValueError(f"{raw!r} in {chunk!r} is not a number") from None
        tiers.append({"name": name, "percent": pct})
    if not tiers:
        raise ValueError("no tiers given")
    return tiers


def validate_tiers(tiers: list[dict]) -> None:
    """Refuse a scale Canvas would accept but render wrong. Raises ValueError."""
    names = [t["name"] for t in tiers]
    dupes = {n for n in names if names.count(n) > 1}
    if dupes:
        raise ValueError(f"duplicate tier name(s): {', '.join(sorted(dupes))}")

    for t in tiers:
        if not 0 <= t["percent"] <= 100:
            raise ValueError(f"{t['name']}: {t['percent']} is outside 0-100")

    pcts = [t["percent"] for t in tiers]
    if pcts != sorted(pcts, reverse=True) or len(set(pcts)) != len(pcts):
        raise ValueError(
            "tiers must be listed high to low with no repeated bound; got "
            + ", ".join(f"{t['name']}:{t['percent']:g}" for t in tiers))

    if pcts[-1] != 0:
        raise ValueError(
            f"the lowest tier must start at 0, but {tiers[-1]['name']} starts at "
            f"{pcts[-1]:g}. Canvas has no letter for scores below the lowest tier, "
            f"so 0-{pcts[-1]:g}% would render blank.")


def find_existing(course_id: str, title: str) -> dict | None:
    """A standard already carrying this title, if any. Account-level standards are
    visible here too and are reused rather than shadowed by a course-level copy of
    the same name — two same-named scales is a support ticket waiting to happen.
    Reads every page: the list includes the account's schemes, and past one page a
    scheme on a later page would be missed and created again (#910). Raises
    ReadFailed if any page can't be read."""
    try:
        found = _get_all(f"/courses/{course_id}/grading_standards")
    except ReadFailed:
        raise ReadFailed("couldn't read the course's grading schemes") from None
    for s in found:
        if isinstance(s, dict) and (s.get("title") or "").strip() == title.strip():
            return s
    return None


def entries_match(standard: dict, tiers: list[dict]) -> bool:
    # POST sends grading_scheme_entry; GET returns the tiers as grading_scheme
    # (verified live, #372) — reading only the former made every read-back fail.
    got = standard.get("grading_scheme") or standard.get("grading_scheme_entry") or []
    if len(got) != len(tiers):
        return False
    for g, t in zip(got, tiers):
        if (g.get("name") or "").strip() != t["name"]:
            return False
        if abs(float(g.get("value", -1)) - t["percent"] / 100.0) > _VALUE_TOL:
            return False
    return True


def create_standard(course_id: str, title: str,
                    tiers: list[dict]) -> tuple[dict | None, str]:
    return _post(f"/courses/{course_id}/grading_standards", {
        "title": title,
        # POST takes PERCENT (90); GET echoes a fraction (0.9). Sending 0.9 makes
        # Canvas divide again and store 0.009 (#372) — and there is no edit
        # endpoint, so a bad scheme means recreating it and repointing everything.
        "grading_scheme_entry": [
            {"name": t["name"], "value": t["percent"]} for t in tiers
        ],
    })


def scored_count(course_id: str, assignment_id: int) -> int:
    """Submissions already carrying a score. Switching grading_type makes Canvas
    REINTERPRET those scores (a 4/4 'complete' can read as 100% = top tier), so a
    count is what the operator must see before converting (#372). Raises ReadFailed
    if they can't be read: 0 would get past --convert-graded. Every page is read:
    scored work past the first 100 submissions used to go uncounted (#581)."""
    try:
        subs = _get_all(f"/courses/{course_id}/assignments/{assignment_id}/submissions")
    except ReadFailed:
        raise ReadFailed(f"couldn't read assignment {assignment_id}'s submissions") from None
    return sum(1 for x in subs if isinstance(x, dict) and x.get("score") is not None)


def _put_outcome(endpoint: str, payload: dict) -> str:
    """Send an update; "" if Canvas took it, else why not, in plain words. Either
    way the caller reads back (#445): an update with no answer may still have landed."""
    try:
        resp = _cr.request("PUT", f"{CANVAS_BASE_URL}/api/v1{endpoint}", headers=_headers(),
                           json=payload, timeout=_TIMEOUT, client=requests)
    except Exception as e:
        return f"Canvas didn't answer after several tries ({type(e).__name__})"
    if resp.status_code in _cr._RETRY_STATUS:
        return f"Canvas was still busy after several tries (HTTP {resp.status_code})"
    if resp.status_code >= 400:
        return f"Canvas refused (HTTP {resp.status_code})"
    return ""


def attach_to_assignments(course_id: str, standard_id: int,
                          assignment_ids: list[int]) -> dict[int, str]:
    """Point each assignment at the standard (grading_type=letter_grade), leaving
    points_possible untouched, then READ EACH ONE BACK. Returns {assignment id: why
    it isn't attached}; empty means every assignment reports the intended id."""
    problems: dict[int, str] = {}
    for aid in assignment_ids:
        why = _put_outcome(f"/courses/{course_id}/assignments/{aid}",
                           {"assignment": {"grading_type": "letter_grade",
                                           "grading_standard_id": standard_id}})
        after = _get(f"/courses/{course_id}/assignments/{aid}")
        if not isinstance(after, dict):
            problems[aid] = ((f"{why}; " if why else "")
                             + "the change couldn't be read back to confirm it")
        elif not (after.get("grading_standard_id") == standard_id
                  and after.get("grading_type") == "letter_grade"):
            problems[aid] = why or (
                f"reads back grading_type={after.get('grading_type')!r}, "
                f"grading_standard_id={after.get('grading_standard_id')!r}")
    return problems


def course_file(course_id: str) -> tuple[Path, Path] | None:
    """(the course folder, its _course.json) when this runs in the course folder for
    `course_id`: there the course's scheme is chosen through the folder (#949). None
    outside a course folder, or for another course (--course-id, --target)."""
    root = _folders.course_root()
    if not root or os.environ.get("CANVAS_COURSE_ID", "").strip() != str(course_id):
        return None
    f = root / _folders.folder("canvas", root) / "_course.json"
    return (root, f) if f.is_file() else None


def choose_through_course_folder(root: Path, course_json: Path, course_id: str,
                                 standard_id: int | None,
                                 allow_enrolled: bool) -> tuple[bool, str]:
    """Write the scheme into the course folder's _course.json, then send it with the
    course's update (#949). Only the scheme: if the course settings file has other
    changes not yet in Canvas, nothing is written or sent, since the instructor's yes
    was for the scheme. Success is read from Canvas, not from the course folder."""
    from _sync_state import _course_pushable_hash, scheme_value
    index_path = root / ".canvas" / "index.json"
    try:
        index = json.loads(index_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        index = {}
    if _course_pushable_hash(course_json) != index.get("course_hash"):
        return False, (f"The course settings file ({course_json}) has other changes not yet "
                       f"in Canvas (late policy or dates), so the grading scheme wasn't sent "
                       f"with them. Update those first, or refresh them from Canvas, then "
                       f"run this again.")
    data = json.loads(course_json.read_text(encoding="utf-8"))
    data["grading_standard_id"] = standard_id
    course_json.write_text(json.dumps(data, indent=2), encoding="utf-8")
    cmd = [sys.executable, str(Path(__file__).with_name("canvas_sync.py")),
           "--update", str(course_json.relative_to(root))]
    if allow_enrolled:
        cmd.append("--allow-enrolled")
    sys.stdout.flush()  # its output after ours, in order (#962)
    subprocess.run(cmd, cwd=root, check=False)
    after = _get(f"/courses/{course_id}")
    if not isinstance(after, dict) or not after.get("id"):
        return False, ("Unsure: the course couldn't be read back, so it isn't known whether "
                       "Canvas took the grading scheme. Check Canvas -> Settings -> Course "
                       "Details before running this again.")
    got = scheme_value(after.get("grading_standard_id"))[1]
    if got == standard_id:
        return True, ""
    try:
        recorded = scheme_value((json.loads(index_path.read_text(encoding="utf-8"))
                                 .get("course") or {}).get("grading_standard_id"))[1]
    except (OSError, ValueError):
        recorded = None
    if recorded == standard_id:  # nothing was sent: the folder thought Canvas had it
        return False, (f"Canvas has grading scheme {got}, chosen in Canvas since the course "
                       f"folder's last refresh, so it was left as it is. Refresh the course "
                       f"from Canvas, then run this again.")
    return False, ("The course's grading scheme wasn't changed in Canvas; the lines above "
                   f"say why. The choice is in the course folder ({course_json}) for the "
                   "next update.")


def set_course_default(course_id: str, standard_id: int) -> tuple[bool, str]:
    """Point the course at the standard, then READ IT BACK (#182's lesson)."""
    why = _put_outcome(f"/courses/{course_id}",
                       {"course": {"grading_standard_id": standard_id}})
    after = _get(f"/courses/{course_id}")
    if isinstance(after, dict) and after.get("grading_standard_id") == standard_id:
        return True, ""
    if not isinstance(after, dict):
        return False, ((f"{why}; " if why else "")
                       + "the course default couldn't be read back to confirm it. Check "
                         "Canvas -> Settings -> Course Details, or run the same command "
                         "again (it's safe).")
    if why:
        return False, (f"{why}, so the course default wasn't changed. Running the same "
                       f"command again is safe.")
    return False, (
        f"Canvas reported success but the course still shows "
        f"grading_standard_id={after.get('grading_standard_id')!r}. This is normally "
        f"a permissions restriction on the token — set it in Canvas -> Settings -> "
        f"Course Details, or ask a Canvas admin.")


def main() -> int:
    force_utf8_console()  # #123 — Windows cp1252 console crash

    ap = argparse.ArgumentParser(
        description="Create a Canvas grading standard (custom grading scheme).")
    ap.add_argument("--version", action="version",
                    version=f"canvas-toolbox {__version__}")
    ap.add_argument("--preset", choices=sorted(PRESETS),
                    help="Named scheme (fills --title/--tiers unless you pass them)")
    ap.add_argument("--title", help="Scheme name as it appears in Canvas")
    ap.add_argument("--tiers",
                    metavar="NAME:PCT,...",
                    help='Lower bounds, high to low, ending at 0. '
                         'e.g. "Leading:90,Strong:80,Solid:70,Building:60,Insufficient:0"')
    ap.add_argument("--target", default="CANVAS_COURSE_ID",
                    help="Env var holding the course id (default CANVAS_COURSE_ID)")
    ap.add_argument("--course-id", default=None, help="Literal course id; overrides --target")
    add_write_flag(ap, "--apply", action="store_true",
                    help="Write to Canvas. Without this the run is a dry run.")
    ap.add_argument("--set-course-default", action="store_true",
                    help="Also make it the course's scheme: through the course folder's "
                         "_course.json in its course folder, else directly")
    ap.add_argument("--assignment-ids", metavar="ID,ID,...",
                    help="Also attach the scheme to these assignments "
                         "(grading_type=letter_grade; points_possible untouched)")
    ap.add_argument("--convert-graded", action="store_true",
                    help="Allow attaching to assignments that already have scored "
                         "submissions (their displayed grades will be reinterpreted)")
    ap.add_argument("--allow-enrolled", action="store_true",
                    help="change a course with students: after a plain yes to the "
                         "question the toolkit prints, for this change only")
    args = ap.parse_args()

    if args.preset:
        args.title = args.title or PRESETS[args.preset]["title"]
        args.tiers = args.tiers or PRESETS[args.preset]["tiers"]
    if not args.title or not args.tiers:
        print("ERROR: give --preset, or both --title and --tiers.")
        return 2
    try:
        assignment_ids = [int(x) for x in (args.assignment_ids or "").split(",")
                          if x.strip()]
    except ValueError:
        print("ERROR: --assignment-ids must be comma-separated numbers.")
        return 2

    if not CANVAS_API_TOKEN or not CANVAS_BASE_URL:
        print("ERROR: CANVAS_API_TOKEN and CANVAS_BASE_URL must be set.")
        return 2
    course_id = (args.course_id or os.environ.get(args.target, "")).strip()
    if not course_id:
        source = "--course-id" if args.course_id else f"${args.target}"
        print(f"ERROR: course ID not found via {source}.")
        print("       Set the env var, or pass --course-id <id> directly.")
        return 2

    try:
        tiers = parse_tiers(args.tiers)
        validate_tiers(tiers)
    except ValueError as e:
        print(f"ERROR: {e}")
        return 2

    print(f"Grading scheme: {args.title}"
          f"   ({'APPLYING' if args.apply else 'DRY RUN — pass --apply to write'})")
    for i, t in enumerate(tiers):
        upper = 100.0 if i == 0 else tiers[i - 1]["percent"]
        print(f"  {t['name']:<20} {t['percent']:g}% – {upper:g}%")

    guard.enforce(base_url=CANVAS_BASE_URL, headers=_headers(), course_id=course_id,
                  mode="write" if args.apply else "preview",
                  allow_override=args.allow_enrolled, label="scheme target")

    try:
        existing = find_existing(course_id, args.title)
    except ReadFailed:
        print(f"\nERROR: Canvas didn't answer, or refused, when checking for a scheme "
              f"titled {args.title!r}. Nothing was created: Canvas can't edit a scheme, so "
              f"a second copy made without that check couldn't be fixed in place.")
        return 1
    if existing:
        where = (existing.get("context_type") or "Course").lower()
        same = entries_match(existing, tiers)
        print(f"\n  already exists at {where} level (id {existing.get('id')}) — "
              f"{'tiers match' if same else 'TIERS DIFFER from what you passed'}")
        if not same:
            print("  Canvas has no scheme-edit endpoint; rename this run's --title "
                  "or change the scheme in the Canvas UI.")
            return 1
        standard_id = existing.get("id")
    else:
        if not args.apply:
            print("\nRe-run with --apply to create it.")
            return 0
        try:
            created, err = create_standard(course_id, args.title, tiers)
        except _cr.UnsureWrite:
            # Never sent again (#445): look for it by title instead.
            created, err = _cr.settle(lambda: find_existing(course_id, args.title)), ""
            if not created:
                print(f"\nUnsure: the connection dropped while creating {args.title!r}, and "
                      f"it couldn't be confirmed in Canvas. Running the same command again is "
                      f"safe: it looks for the title first and never makes a second copy.")
                return 1
            print(f"\n  (the connection dropped, but {args.title!r} is in Canvas: it was created)")
        if not created:
            print(f"\nERROR creating scheme: {err}")
            return 1
        standard_id = created.get("id")
        # Read back — a 200 is not proof it landed (#182).
        try:
            back = find_existing(course_id, args.title)
        except ReadFailed:
            print("\nCanvas accepted the scheme, but the course's schemes couldn't be read "
                  "back to confirm it. Running the same command again is safe: it looks "
                  "for the title first.")
            return 1
        if not back or not entries_match(back, tiers):
            print("\nCanvas reported success but the scheme did not read back "
                  "intact. Check Canvas -> Settings -> Grading Schemes before running "
                  "the same command again.")
            return 1
        standard_id = back.get("id")
        print(f"\n  ✓ created and verified (id {standard_id})")

    if args.set_course_default:
        folder = course_file(course_id)
        if not args.apply:
            print("  would set it as the course default"
                  + (" through the course folder's _course.json and the course's update"
                     if folder else ""))
        else:
            if folder:
                print(f"  choosing it in the course folder ({folder[1]}) and updating "
                      f"the course:")
                ok, err = choose_through_course_folder(*folder, course_id, standard_id,
                                                       args.allow_enrolled)
            else:  # outside a course folder: straight to Canvas
                ok, err = set_course_default(course_id, standard_id)
            print("  ✓ course default set" if ok else f"\n  {err}")
            if not ok:
                if assignment_ids:
                    print(f"  not tried: attaching it to {len(assignment_ids)} "
                          f"assignment(s), because the course default didn't go through.")
                return 1

    graded: dict[int, int] = {}
    if assignment_ids:
        for aid in assignment_ids:
            a = _get(f"/courses/{course_id}/assignments/{aid}") or {}
            try:
                n = scored_count(course_id, aid)
            except ReadFailed:
                print(f"\n  ERROR: couldn't count the scored submissions on "
                      f"{(a.get('name') or f'assignment {aid}')!r}, "
                      f"so the scheme wasn't attached to any assignment (attaching changes "
                      f"how earned grades display). Running the same command again is safe.")
                return 1
            if n:
                graded[aid] = n
            print(f"  assignment {aid} {(a.get('name') or '?')[:40]!r}: "
                  f"{a.get('grading_type')} -> letter_grade, {n} scored submission(s)")
        if graded and not args.convert_graded:
            print("\n  REFUSING to attach: assignments with scored work would have "
                  "their existing grades reinterpreted. Re-run with --convert-graded "
                  "if that is intended.")
            return 2 if args.apply else 0
    if assignment_ids:
        if not args.apply:
            print(f"  would attach it to {len(assignment_ids)} assignment(s): "
                  f"{', '.join(map(str, assignment_ids))}")
        else:
            problems = attach_to_assignments(course_id, standard_id, assignment_ids)
            if problems:
                done = [aid for aid in assignment_ids if aid not in problems]
                if done:
                    print(f"  ✓ attached and verified: {', '.join(map(str, done))}")
                print("\n  not attached:")
                for aid, why in problems.items():
                    print(f"    assignment {aid}: {why}")
                print("  Running the same command again is safe.")
                return 1
            print(f"  ✓ attached to {len(assignment_ids)} assignment(s), verified")

    if args.apply and not assignment_ids:
        print(f"\nUse it on an assignment with grading_type=letter_grade and "
              f"grading_standard_id={standard_id}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

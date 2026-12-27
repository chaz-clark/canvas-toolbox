#!/usr/bin/env python3
"""Change a shared rubric for some assignments only: copy it without one criterion (#425).

One Canvas rubric is often shared by several assignments (a per-module peer-review
rubric, say). Editing it changes every assignment on it. Canvas marks a rubric
read-only when it is associated with more than one assignment, whether or not students
have been assessed; a rubric associated with one assignment remains editable after
scores are recorded. To drop a criterion for the coming assignments while leaving
earlier ones as they were, this tool:

  1. copies the rubric without the named criterion, scaling the remaining criteria
     and their ratings so the rubric's total points are unchanged;
  2. moves only the named assignments onto the copy;
  3. reads every assignment back: the moved ones show the copy, the rest still
     show the original.

It refuses an assignment that already has rubric scores (grading or peer), since
moving it would detach work students were already assessed on.
"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal


def _cents(x) -> Decimal:
    return Decimal(str(x)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _num(d: Decimal):
    """A Decimal as an int when whole, else a float with 2 places."""
    return int(d) if d == d.to_integral_value() else float(d)


def find_criterion(criteria: list[dict], name_or_id: str) -> dict:
    key = name_or_id.strip().lower()
    for c in criteria:
        if str(c.get("id", "")).lower() == key or (c.get("description") or "").strip().lower() == key:
            return c
    raise ValueError(f"the rubric has no criterion called {name_or_id!r}. Criteria: "
                     + ", ".join(repr(c.get("description")) for c in criteria))


CLAMPED: list[str] = []   # ratings worth more than their criterion, cut to its points


def without_criterion(criteria: list[dict], name_or_id: str) -> list[dict]:
    """The criteria without the named one, rescaled so the total is unchanged.
    Each remaining criterion and its ratings are multiplied by total / remaining,
    rounded to the cent; the rounding remainder goes to the last criterion, and each
    criterion's top rating equals its points."""
    gone = find_criterion(criteria, name_or_id)
    rest = [c for c in criteria if c is not gone]
    special = [c.get("description") for c in rest
               if c.get("learning_outcome_id") or c.get("ignore_for_scoring")]
    if special:
        raise ValueError("these criteria are linked to an outcome or don't count toward the "
                         f"score, which this tool can't copy faithfully: {special}. Change the "
                         "rubric in Canvas instead.")
    if not rest:
        raise ValueError("that is the rubric's only criterion; there would be nothing left.")
    total = sum(_cents(c.get("points") or 0) for c in criteria)
    remaining = sum(_cents(c.get("points") or 0) for c in rest)
    if remaining == 0:
        raise ValueError("the other criteria are worth 0 points, so they can't be scaled "
                         "up to the rubric's total.")
    factor = total / remaining
    out, running = [], Decimal(0)
    for i, c in enumerate(rest):
        pts = _cents(Decimal(str(c.get("points") or 0)) * factor)
        if i == len(rest) - 1:
            pts = total - running          # the remainder, so the total is exact
        running += pts
        old = Decimal(str(c.get("points") or 0))
        ratings = []
        for r in c.get("ratings") or []:
            rp = Decimal(str(r.get("points") or 0))
            new = pts if rp == old else _cents(rp * factor)
            if new > pts:
                CLAMPED.append(f"{c.get('description')}: {r.get('description')}")
            ratings.append({**r, "points": _num(min(new, pts))})
        out.append({**c, "points": _num(pts), "ratings": ratings})
    return out


# ---------------------------------------------------------------------------
# Canvas side
# ---------------------------------------------------------------------------

import argparse  # noqa: E402
from _write_flag import add_write_flag  # #585: flags that change Canvas
import sys  # noqa: E402

import requests  # noqa: E402

try:
    from _env_loader import force_utf8_console, load_env
    load_env()
except ImportError:  # pragma: no cover
    def force_utf8_console() -> None:
        pass

import _json_report as _out  # noqa: E402  (--json, #1057)
import _canvas_retry as _cr  # noqa: E402  (retry a dropped connection; never re-send an unsure create)
from canvas_course_guard import enforce as guard_enforce  # noqa: E402
from grader_push import _env_canvas  # noqa: E402

try:
    from __toolbox_version__ import __version__
except ImportError:  # pragma: no cover
    __version__ = "0.0.0+unknown"

_TIMEOUT = 60
_COPY = "rubric-copy"
_REASONS = {  # --json: what each code means, in plain words
    "already_scored": "Students already have rubric scores on this assignment, so moving it would detach them.",
    # warnings: about a change that is still sent, or was
    "ratings_capped": "A rating was worth more than its criterion, so the copy caps it at the criterion's points.",
    # notices: about the whole run
    "copy_reused": "The copy was made in an earlier run, so it's used again.",
    "other_assignment_differs": "An assignment that was to stay on the original rubric doesn't show it. Check it in Canvas.",
    "others_not_checked": "An assignment that was to stay on the original rubric couldn't be checked.",
    # why nothing was sent
    "settings_missing": "The Canvas address, token or course isn't set up in this folder.",
    "course_refused": "The course check refused this course.",
    "assignments_unclear": "The assignments to move must be given as Canvas IDs.",
    "criterion_unusable": "That criterion can't be left out of a copy. The messages say why.",
    "not_on_rubric": "An assignment named doesn't use this rubric, or none was named.",
}


def _moves(aid: int) -> str:
    return f"assignment-{aid}"


def _answer(status: int) -> tuple[str, str]:
    """--json: how a change stands from Canvas's answer alone, until it's read again."""
    return (_out.NOT_DONE, "canvas_refused") if 400 <= status < 500 else (_out.UNSURE, "not_confirmed")


def _get(url, headers, params=None):
    r = _cr.request("GET", url, headers=headers, params=params, timeout=_TIMEOUT, client=requests)
    r.raise_for_status()
    return r


def read_rubric(api: str, headers: dict, rubric_id) -> dict:
    """The rubric with its criteria, its assignment associations and any peer
    assessments (lesson L24: those come back under `assessments`)."""
    return _get(f"{api}/rubrics/{rubric_id}", headers,
                {"include[]": ["associations", "peer_assessments"], "style": "full"}).json()


def find_rubric_by_title(api: str, headers: dict, title: str):
    """The id of a course rubric with exactly this title, or None. Used to reuse the
    copy an earlier run made, so running again never makes a second one."""
    url, params = f"{api}/rubrics", {"per_page": 100}
    while url:
        r = _get(url, headers, params)
        for rub in r.json() or []:
            if (rub.get("title") or "") == title:
                return rub.get("id")
        url, params = r.links.get("next", {}).get("url"), None
    return None


def scored_counts(api: str, headers: dict, rubric: dict, aids: list[int]) -> dict[int, int]:
    """Per assignment, how many submissions already have rubric scores (grading or peer).
    Counts only; no student ids."""
    assoc_to_aid = {a["id"]: a["association_id"] for a in rubric.get("associations") or []
                    if a.get("association_type") == "Assignment"}
    counts = {aid: 0 for aid in aids}
    for p in rubric.get("assessments") or []:
        aid = assoc_to_aid.get(p.get("rubric_association_id"))
        if aid in counts:
            counts[aid] += 1
    for aid in aids:
        url, params = f"{api}/assignments/{aid}/submissions", {"include[]": "rubric_assessment",
                                                               "per_page": 100}
        while url:
            r = _get(url, headers, params)
            counts[aid] += sum(1 for s in r.json() if s.get("rubric_assessment"))
            url, params = r.links.get("next", {}).get("url"), None
    return counts


def _assoc_form(rubric_id, aid: int, assoc: dict) -> dict:
    return {"rubric_association[rubric_id]": str(rubric_id),
            "rubric_association[association_id]": str(aid),
            "rubric_association[association_type]": "Assignment",
            "rubric_association[purpose]": "grading",
            "rubric_association[use_for_grading]": "true" if assoc.get("use_for_grading") else "false",
            "rubric_association[hide_score_total]": "true" if assoc.get("hide_score_total") else "false"}


def _rubric_form(title: str, criteria: list[dict], aid: int, assoc: dict, rubric: dict) -> dict:
    data = {"rubric[title]": title,
            "rubric[free_form_criterion_comments]":
                "1" if rubric.get("free_form_criterion_comments") else "0",
            **{k: v for k, v in _assoc_form(0, aid, assoc).items()
               if k != "rubric_association[rubric_id]"}}
    for ci, c in enumerate(criteria):
        b = f"rubric[criteria][{ci}]"
        data[f"{b}[description]"] = c.get("description") or ""
        data[f"{b}[long_description]"] = c.get("long_description") or ""
        data[f"{b}[points]"] = str(c["points"])
        data[f"{b}[criterion_use_range]"] = "true" if c.get("criterion_use_range") else "false"
        for ri, r in enumerate(c.get("ratings") or []):
            data[f"{b}[ratings][{ri}][description]"] = r.get("description") or ""
            data[f"{b}[ratings][{ri}][long_description]"] = r.get("long_description") or ""
            data[f"{b}[ratings][{ri}][points]"] = str(r["points"])
    return data


def _render(criteria: list[dict]) -> list[str]:
    return [f"    {c['description']} ({c['points']} pts): "
            + ", ".join(f"{r['description']} {r['points']}" for r in c.get("ratings") or [])
            for c in criteria]


def main(argv: list[str] | None = None) -> int:
    force_utf8_console()
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--version", action="version", version=f"canvas-toolbox {__version__}")
    ap.add_argument("--rubric-id", required=True, help="the shared rubric to copy")
    ap.add_argument("--drop", required=True, help="the criterion to leave out (its name or id)")
    ap.add_argument("--move", required=True,
                    help="comma-separated assignment ids that move to the copy; the rest stay")
    ap.add_argument("--title", default=None, help="the copy's title (default: '<old> (without …)')")
    ap.add_argument("--course-id", default=None, help="defaults to $CANVAS_COURSE_ID")
    add_write_flag(ap, "--apply", action="store_true", help="make the change (else preview)")
    ap.add_argument("--allow-enrolled", action="store_true",
                    help="write to a course with students, on the instructor's explicit say-so")
    ap.add_argument("--json", action="store_true",
                    help="print the preview, the result or the refusal as JSON, for a program to "
                         "read; the messages go to stderr")
    args = ap.parse_args(argv)
    _out.start(args.json)

    tok, env_cid, base = _env_canvas()
    cid = args.course_id or env_cid
    if not (tok and base and cid):
        _out.refuse("settings_missing")
        print("⛔ set CANVAS_API_TOKEN, CANVAS_BASE_URL, CANVAS_COURSE_ID (or --course-id).",
              file=sys.stderr)
        return 2
    headers = {"Authorization": f"Bearer {tok}"}
    api = f"{base}/api/v1/courses/{cid}"
    try:
        move = list(dict.fromkeys(int(x) for x in args.move.split(",") if x.strip()))
    except ValueError:
        _out.refuse("assignments_unclear")
        print("⛔ --move takes assignment ids, e.g. 123,456. Nothing was changed.", file=sys.stderr)
        return 2
    _out.about(course_id=str(cid))
    with _out.refusing("course_refused"):
        guard_enforce(base, headers, cid, mode="write" if args.apply else "read",
                      allow_override=args.allow_enrolled)

    rubric = read_rubric(api, headers, args.rubric_id)
    assocs = {a["association_id"]: a for a in rubric.get("associations") or []
              if a.get("association_type") == "Assignment" and a.get("purpose") == "grading"}
    criteria = rubric.get("data") or []
    CLAMPED.clear()
    try:
        dropped = find_criterion(criteria, args.drop)["description"]
        new_criteria = without_criterion(criteria, args.drop)
    except ValueError as e:
        _out.refuse("criterion_unusable")
        print(f"⛔ {e} Nothing was changed.", file=sys.stderr)
        return 2
    title = args.title or f"{rubric.get('title', 'Rubric')} (without {dropped})"
    existing = find_rubric_by_title(api, headers, title)
    already = {aid for aid in move if existing and aid not in assocs
               and (_get(f"{api}/assignments/{aid}", headers).json().get("rubric_settings") or {}).get("id") == existing}
    not_on = [a for a in move if a not in assocs and a not in already]
    if not move or not_on:
        _out.refuse("not_on_rubric")
        print(f"⛔ Not on rubric {args.rubric_id}: {not_on or 'no assignments given'}. "
              f"Its assignments: {sorted(assocs)}. Nothing was changed.", file=sys.stderr)
        return 2
    todo = [a for a in move if a not in already]
    total = sum(Decimal(str(c["points"])) for c in new_criteria)
    print(f"Rubric {args.rubric_id} '{rubric.get('title')}': a copy without '{dropped}', "
          f"total still {_num(total)}:")
    print("\n".join(_render(new_criteria)))
    for item in CLAMPED:
        print(f"  ⚠ {item} was worth more than its criterion; it's capped at the criterion's points.")
    print(f"  Move to the copy '{title}': {todo}"
          + (f" (already on it from an earlier run: {sorted(already)})" if already else ""))
    print(f"  Stay on the original: {sorted(a for a in assocs if a not in move) or 'none'}")
    if existing:
        print(f"  The copy already exists (rubric {existing}); it will be reused, not made again.")

    scored = {a: n for a, n in scored_counts(api, headers, rubric, todo).items() if n}
    if existing:
        _out.notice("copy_reused")
    elif todo:
        _out.change(_COPY, "make rubric copy", expected=title)
        if CLAMPED:
            _out.warn(_COPY, "ratings_capped")
    for aid in todo:
        _out.change(_moves(aid), "move to rubric copy", before=str(rubric.get("title") or args.rubric_id),
                    expected=title, reason="already_scored" if aid in scored else None)
    if scored:
        _out.refuse("already_scored")
        print("⛔ These assignments already have rubric scores, so moving them would detach "
              "work students were assessed on: "
              + ", ".join(f"{a} ({n} scored)" for a, n in sorted(scored.items()))
              + ". Nothing was changed.", file=sys.stderr)
        return 2
    if args.apply:
        _out.applying()
    else:
        _out.preview_ready()
    if not todo:
        print("\nNothing to move: every named assignment is already on the copy.")
        return 0
    if not args.apply:
        print("\nPreview only. Add --apply to make the copy and move the assignments.")
        return 0

    new_id, rest = existing, list(todo)
    if not new_id:
        first = rest.pop(0)  # made on it, so one send does both
        _out.so_far(_moves(first), _out.UNSURE, "connection_dropped")
        _out.so_far(_COPY, _out.UNSURE, "connection_dropped")
        try:
            made = _cr.request("POST", f"{api}/rubrics", headers=headers, timeout=_TIMEOUT,
                               data=_rubric_form(title, new_criteria, first, assocs[first], rubric),
                               client=requests)
        except _cr.UnsureWrite as e:
            print(f"⚠ Unsure: {e} Running the same command again finds the copy by its title "
                  "if it was made, and doesn't make another.", file=sys.stderr)
            return 1
        _out.so_far(_moves(first), *_answer(made.status_code))
        _out.so_far(_COPY, *_answer(made.status_code))
        new_id = (made.json().get("rubric") or {}).get("id") if made.status_code < 400 else None
        if not new_id:
            print(f"⛔ Canvas refused the copy (HTTP {made.status_code}). Nothing was changed.",
                  file=sys.stderr)
            return 2
        _out.ended(_COPY, _out.DONE)
    refused = set()
    for aid in rest:
        # Associating again is harmless (an assignment keeps one grading rubric, L44).
        _out.so_far(_moves(aid), _out.UNSURE, "connection_dropped")
        lost = _cr.WRITES["unsure"]
        got = _cr.request("POST", f"{api}/rubric_associations", headers=headers, timeout=_TIMEOUT,
                          data=_assoc_form(new_id, aid, assocs[aid]), safe_to_repeat=True, client=requests)
        if _cr.WRITES["unsure"] > lost:
            continue  # an earlier try had no answer, and may have landed whatever the last one says
        _out.so_far(_moves(aid), *_answer(got.status_code))
        if 400 <= got.status_code < 500:
            refused.add(aid)

    wrong, unknown = [], []
    for aid in sorted(set(assocs) | set(move)):
        try:
            shows = (_get(f"{api}/assignments/{aid}", headers).json().get("rubric_settings") or {}).get("id")
        except Exception:                                  # noqa: BLE001 — reported, not raised
            unknown.append(aid)
            continue
        want = new_id if aid in move else int(args.rubric_id)
        if shows is None or int(shows) != int(want):
            wrong.append((aid, shows, want))
    differs = {w[0] for w in wrong}
    for aid in todo:
        if aid in differs:
            _out.ended(_moves(aid), _out.NOT_DONE, "canvas_refused" if aid in refused else "not_in_canvas")
        elif aid not in unknown:
            _out.ended(_moves(aid), _out.DONE)
    if differs - set(todo):
        _out.notice("other_assignment_differs")
    if set(unknown) - set(todo):
        _out.notice("others_not_checked")
    moved = [a for a in move if a not in unknown and a not in {w[0] for w in wrong}]
    print(f"\nRubric {new_id} {'reused' if existing else 'made'}. On it now: {len(moved)} of "
          f"{len(move)} named assignment(s).")
    for aid, shows, want in wrong:
        print(f"  ⛔ assignment {aid} shows rubric {shows}, expected {want}.", file=sys.stderr)
    if unknown:
        print(f"  ⚠ Couldn't check {unknown}; look at them in Canvas.", file=sys.stderr)
    if wrong or unknown:
        print("  Running the same command again reuses the copy and moves only what's left.",
              file=sys.stderr)
        return 1
    print("  Checked: every assignment shows the rubric it should.")
    return 0


if __name__ == "__main__":
    with _out.running("rubric_clone_without_criterion.py", _REASONS):
        raise SystemExit(main())

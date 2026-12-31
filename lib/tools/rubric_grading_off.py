#!/usr/bin/env python3
"""Stop an assignment grading from its out-of-date rubric, and put updating it on the board (#871).

When an assignment's rubric no longer fits what it's graded on, a corrected score
may be one no mix of its ratings adds up to, and grader_correct refuses it ("this
assignment grades from its rubric, so a new grade needs new marks"). This tool
turns off "Use this rubric for assignment grading" so grading can go on:

  1. Without --apply, it shows each assignment's rubric, whether it grades from it,
     and how many students have marks on it (a count, never who).
  2. With --apply, it turns grading from the rubric off. The rubric stays on the
     assignment and the marks already given stay, visible to students as
     feedback; their total may no longer match the score. It checks the setting
     and the count of marked students in Canvas afterwards.
  3. It adds a card to the course's improvement board (IMPROVEMENTS.md): update
     the rubric after grading, then turn grading from it back on. Until then the
     rubric coverage audit lists the assignment as missing a rubric (out of date).
     Without a board it stops before changing anything. An assignment that already
     doesn't grade from its rubric (a peer-review one, say) is left alone, no card.

Turning grading from it back on isn't part of this tool: it happens when the
rubric is updated. It only edits the assignment's existing rubric link, never adds
one (adding a grading link moves the assignment onto another rubric, lesson L44).

  uv run python lib/tools/rubric_grading_off.py --assignment-id 123[,456]
  uv run python lib/tools/rubric_grading_off.py --assignment-id 123 --apply --allow-enrolled
"""
from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

import requests

try:
    from _env_loader import force_utf8_console, load_env
    load_env()
except ImportError:  # pragma: no cover
    def force_utf8_console() -> None:
        pass

import _canvas_retry as _cr
from _rubric_out_of_date import BOARD, add_card, board_ready
from _write_flag import add_write_flag  # #585: flags that change Canvas
from canvas_course_guard import enforce as guard_enforce
from grader_push import _env_canvas

try:
    from __toolbox_version__ import __version__
except ImportError:  # pragma: no cover
    __version__ = "0.0.0+unknown"

_TIMEOUT = 60


def _get(url, headers, params=None):
    r = _cr.request("GET", url, headers=headers, params=params, timeout=_TIMEOUT, client=requests)
    r.raise_for_status()
    return r


def read_state(api: str, headers: dict, aid: int) -> dict:
    """The assignment's title, its rubric, the rubric's grading link to it, whether
    it grades from the rubric, and how many students have marks on it."""
    a = _get(f"{api}/assignments/{aid}", headers).json()
    rubric_id = (a.get("rubric_settings") or {}).get("id")
    state = {"aid": aid, "title": a.get("name") or f"assignment {aid}", "rubric_id": rubric_id,
             "grades": bool(a.get("use_rubric_for_grading")), "link": None, "rubric_title": None,
             "marked": 0}
    if not rubric_id:
        return state
    rubric = _get(f"{api}/rubrics/{rubric_id}", headers,
                  {"include[]": "associations"}).json()
    state["rubric_title"] = rubric.get("title")
    state["link"] = next((x for x in rubric.get("associations") or []
                          if x.get("association_type") == "Assignment"
                          and int(x.get("association_id") or 0) == aid
                          and x.get("purpose") == "grading"), None)
    state["marked"] = marked_count(api, headers, aid)
    return state


def marked_count(api: str, headers: dict, aid: int) -> int:
    """How many submissions have rubric marks. A count only; no student ids."""
    n, url = 0, f"{api}/assignments/{aid}/submissions"
    params: dict | None = {"include[]": "rubric_assessment", "per_page": 100}
    while url:
        r = _get(url, headers, params)
        n += sum(1 for s in r.json() if s.get("rubric_assessment"))
        url, params = r.links.get("next", {}).get("url"), None
    return n


def off_form(state: dict) -> dict:
    """The rubric link as it is, with grading from it turned off."""
    link = state["link"]
    return {"rubric_association[rubric_id]": str(state["rubric_id"]),
            "rubric_association[association_id]": str(state["aid"]),
            "rubric_association[association_type]": "Assignment",
            "rubric_association[purpose]": "grading",
            "rubric_association[use_for_grading]": "false",
            "rubric_association[hide_score_total]":
                "true" if link.get("hide_score_total") else "false"}


def describe(state: dict) -> str:
    if not state["rubric_id"]:
        return f"\"{state['title']}\" ({state['aid']}): no rubric."
    grades = "grades from it" if state["grades"] else "doesn't grade from it"
    return (f"\"{state['title']}\" ({state['aid']}): rubric \"{state['rubric_title']}\", "
            f"{grades}; {state['marked']} student(s) have marks on it.")


def main(argv: list[str] | None = None) -> int:
    force_utf8_console()
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--version", action="version", version=f"canvas-toolbox {__version__}")
    ap.add_argument("--assignment-id", required=True, help="one id, or several separated by commas")
    ap.add_argument("--course-id", default=None, help="defaults to $CANVAS_COURSE_ID")
    ap.add_argument("--board", default=BOARD, help=f"the course's improvement board (default {BOARD})")
    add_write_flag(ap, "--apply", action="store_true",
                   help="turn grading from the rubric off and add the board card (else preview)")
    ap.add_argument("--allow-enrolled", action="store_true",
                    help="change a course with students: after a plain yes to the "
                         "question the preview prints, for this change only")
    args = ap.parse_args(argv)

    try:
        aids = list(dict.fromkeys(int(x) for x in args.assignment_id.split(",") if x.strip()))
    except ValueError:
        aids = []
    if not aids:
        print("⛔ --assignment-id takes assignment ids, e.g. 123,456. Nothing was changed.",
              file=sys.stderr)
        return 2
    tok, env_cid, base = _env_canvas()
    cid = args.course_id or env_cid
    if not (tok and base and cid):
        print("⛔ set CANVAS_API_TOKEN, CANVAS_BASE_URL, CANVAS_COURSE_ID (or --course-id).",
              file=sys.stderr)
        return 2
    headers = {"Authorization": f"Bearer {tok}"}
    api = f"{base}/api/v1/courses/{cid}"
    guard_enforce(base, headers, cid, mode="write" if args.apply else "preview",
                  allow_override=args.allow_enrolled)

    states = [read_state(api, headers, aid) for aid in aids]
    for s in states:
        print(describe(s))
    bad = [s for s in states if not s["rubric_id"] or (s["grades"] and not s["link"])]
    if bad:
        print("⛔ " + "; ".join(
            f"\"{s['title']}\" has no rubric" if not s["rubric_id"]
            else f"\"{s['title']}\" grades from a rubric whose link Canvas didn't return"
            for s in bad) + ". Nothing was changed.", file=sys.stderr)
        return 2
    todo = [s for s in states if s["grades"]]
    for s in states:
        if not s["grades"]:
            print(f"  \"{s['title']}\" already doesn't grade from its rubric, so it's left as it "
                  "is and gets no card (a peer-review rubric doesn't grade by design).")
    if not todo:
        print("\nNothing to change.")
        return 0
    board = Path(args.board)
    if not board_ready(board):
        print(f"⛔ No improvement board with a Backlog column at {board}, so there'd be nowhere "
              "to note that the rubric needs updating. Ask the instructor whether to start one "
              "(the improve skill), then run this again. Nothing was changed.", file=sys.stderr)
        return 2
    if not args.apply:
        print(f"\nPreview only. --apply turns grading from the rubric off on {len(todo)} "
              "assignment(s). The rubric and the marks already given stay, visible to students "
              "as feedback, but their total may no longer match the score. Each gets a card on "
              "the improvement board to update its rubric after grading.")
        return 0

    today = date.today().isoformat()
    problems = []
    for s in todo:
        unsure = False
        try:
            r = _cr.request("PUT", f"{api}/rubric_associations/{s['link']['id']}",
                            headers=headers, data=off_form(s), timeout=_TIMEOUT,
                            safe_to_repeat=True, client=requests)
            refused = r.status_code >= 400
        except _cr.UnsureWrite:
            refused, unsure = False, True
        try:
            after = read_state(api, headers, s["aid"])
        except Exception:                                  # noqa: BLE001 — reported, not raised
            problems.append(f"\"{s['title']}\": unsure whether it changed (Canvas couldn't be "
                            "checked afterwards)")
            continue
        if after["grades"] or after["rubric_id"] != s["rubric_id"]:
            problems.append(f"\"{s['title']}\" still grades from its rubric"
                            + (" (Canvas refused the change)" if refused else
                               " (no answer from Canvas)" if unsure else ""))
            continue
        if after["marked"] != s["marked"]:
            problems.append(f"\"{s['title']}\": {s['marked']} student(s) had marks before, "
                            f"{after['marked']} now")
        else:
            kept = (f"the marks of all {s['marked']} student(s) are still there"
                    if s["marked"] else "no student had marks on it")
            print(f"✓ \"{s['title']}\" no longer grades from its rubric; checked in Canvas, "
                  f"and {kept}.")
        card = add_card(board, s["aid"], s["title"], today)
        print(f"  Board: {card}, update the rubric on \"{s['title']}\" after grading."
              if card else f"  ⚠ The card for \"{s['title']}\" couldn't be added to {board}.")
        if not card:
            problems.append(f"\"{s['title']}\": no board card")
    for f in problems:
        print(f"⛔ {f}. Look at it in Canvas; running this again does only what's left.",
              file=sys.stderr)
    return 1 if problems else 0

if __name__ == "__main__":
    raise SystemExit(main())

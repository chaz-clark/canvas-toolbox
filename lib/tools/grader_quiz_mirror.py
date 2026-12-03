#!/usr/bin/env python3
"""
Mirror New Quizzes as UNPUBLISHED Classic quizzes so per-student responses are pullable.

Part of the canvas-toolbox generic grader skill (v0.1). See:
  - lib/agents/canvas_grader.md (operator-facing pipeline guide)
  - lib/agents/knowledge/grader_setup_knowledge.md §J (verifiable self-report quiz pattern)
  - lib/agents/knowledge/grader_knowledge.md verifiable_quiz_classic_mirror

WHY THIS EXISTS
  New Quizzes do NOT expose per-student item responses via the Canvas API
  (only metadata; /api/quiz/v1/.../{submissions,results,reports} return 404).
  Classic Quizzes DO via submission_data on /assignments/:aid/submissions
  ?include[]=submission_history. To make weekly self-reports (hours, missed
  meetings, involvement signals) reconcilable for performance reviews:

    1. Mirror each New Quiz as an UNPUBLISHED Classic Quiz (same title /
       description / due / assignment-group / module).
    2. Use NUMERIC questions with a WIDE RANGE (any answer = correct = full
       points → auto-grades on submit; no manual review).
    3. No essay questions (essays force manual grading).
    4. Missed-work justifications come in as Canvas submission COMMENTS
       instead.

REAL BUG TO AVOID
  Quizzes ARE assignments. A naive name-only filter mirrors your own Classic
  output → duplicates. This tool filters source on
  `submission_types == external_tool` (the New-Quizzes marker) only.

USAGE
  # Dry-run all matching New Quizzes
  uv run python lib/tools/grader_quiz_mirror.py --spec mirror_spec.json

  # Create one (e.g. week 7)
  uv run python lib/tools/grader_quiz_mirror.py --spec mirror_spec.json \\
    --filter-extra "Week 7" --create --allow-enrolled

  # Rebuild (delete + recreate) all mirrors
  uv run python lib/tools/grader_quiz_mirror.py --spec mirror_spec.json \\
    --rebuild --allow-enrolled

SPEC FILE (JSON; YAML supported if pyyaml is installed)
  {
    "source_pattern": "stand.?up",     // regex; case-insensitive
    "module_id": 4620497,              // module to add the mirror to (optional)
    "description": "<p>...</p>",       // HTML body for the Classic quiz
    "questions": [
      {"name": "Standups missed", "type": "numerical_question", "points": 1,
       "text": "<p>How many stand-up meetings did you miss this week?</p>",
       "any_answer": true},
      {"name": "Hours", "type": "numerical_question", "points": 1,
       "text": "<p>How many hours did you spend on the course this week?</p>",
       "any_answer": true}
    ]
  }

  `any_answer: true` produces a wide-range numeric question (auto-grades to full).

GENERALIZED FROM: ds460-master/mirror_standups_classic.py (commit 2fd277f).
The ds460 source hardcoded the description, the two questions, and the module
ID; the generic version takes all three via the spec file so any quiz pattern
can be mirrored.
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
import re
import sys
from pathlib import Path

import requests

import _canvas_retry as _cr  # retry through a dropped connection; never re-send an unsure create (#445)

try:
    from __toolbox_version__ import __version__
except ImportError:
    __version__ = "0.0.0+unknown"

try:
    from canvas_course_guard import enforce as guard_enforce
except ImportError:
    guard_enforce = None

try:
    from _env_loader import load_env
    load_env()
except ImportError:
    pass

_TIMEOUT = 30
WIDE = 1000000  # range that swallows any realistic answer => auto-full
_NO_ANSWER_LIMIT = 3  # quizzes in a row Canvas didn't answer before the run stops (#445)


class ReadFailed(requests.exceptions.RequestException):
    """A read Canvas didn't answer, or refused. Never "nothing there" (#445): a
    failed list of existing quizzes would make duplicate mirrors."""


def _req(method: str, url: str, headers: dict, **kwargs):
    """Every Canvas call goes through the retry rules (#445)."""
    return _cr.request(method, url, headers=headers, timeout=_TIMEOUT, client=requests,
                       **kwargs)


NO_ANSWER = "Canvas didn't answer"
STILL_BUSY = "Canvas was still busy"


def _why(resp=None, exc: Exception | None = None) -> str:
    """Why a call didn't go through, in plain words; "" if it did."""
    if exc is not None:
        return f"{NO_ANSWER} after several tries ({type(exc).__name__})"
    if resp.status_code in _cr._RETRY_STATUS:
        return f"{STILL_BUSY} after several tries (HTTP {resp.status_code})"
    if resp.status_code >= 400:
        return f"Canvas refused (HTTP {resp.status_code})"
    return ""


def _env_canvas() -> tuple[str, str, str]:
    tok = os.environ.get("CANVAS_API_TOKEN", "")
    cid = os.environ.get("CANVAS_COURSE_ID", "")
    base = os.environ.get("CANVAS_BASE_URL", "").rstrip("/")
    if base and not base.startswith("http"):
        base = "https://" + base
    return tok, cid, base


def _load_spec(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        try:
            import yaml  # type: ignore
            return yaml.safe_load(text)
        except ImportError:
            print(f"Spec at {path} is not valid JSON. Install pyyaml for YAML support.",
                  file=sys.stderr)
            raise


def pages(url: str, headers: dict, **p) -> list:
    """Every page of a list. Raises ReadFailed if any page fails: an error answer
    is not an empty page (it used to loop here forever)."""
    out: list = []
    pg = 1
    while True:
        try:
            resp = _req("GET", url, headers, params={**p, "per_page": 100, "page": pg})
        except requests.exceptions.RequestException as e:
            raise ReadFailed(_why(exc=e)) from e
        if _why(resp):
            raise ReadFailed(_why(resp))
        r = resp.json()
        if not isinstance(r, list):
            raise ReadFailed("Canvas answered with something other than a list")
        if not r:
            break
        out += r
        pg += 1
    return out


def _question_payload(q: dict) -> dict:
    """Build the Canvas-side question payload from a spec entry."""
    qtype = q.get("type", "numerical_question")
    payload: dict = {
        "question_name": q["name"],
        "question_type": qtype,
        "points_possible": q.get("points", 1),
        "question_text": q.get("text", ""),
    }
    answers: list[dict] = []
    if q.get("any_answer") and qtype == "numerical_question":
        answers = [{"numerical_answer_type": "range_answer",
                    "answer_range_start": -WIDE, "answer_range_end": WIDE}]
    elif q.get("answers"):
        answers = q["answers"]
    payload["answers"] = answers
    return payload


def _no_answer(why: str) -> bool:
    """No answer, or still busy after the retries: both count toward the stop."""
    return why.startswith((NO_ANSWER, STILL_BUSY))


def _create(url: str, headers: dict, data: dict, look) -> tuple[str, object]:
    """Send one create. Returns ("done", response json), ("unsure", None) or
    ("not done", why). A create whose reply was lost is never sent again: look()
    decides, after 5 s and 20 s (#445), and its result stands in for the json."""
    try:
        resp = _req("POST", url, headers, data=data)
    except _cr.UnsureWrite:
        found = _cr.settle(look)
        return ("done", found) if found else ("unsure", None)
    except requests.exceptions.RequestException as e:
        return "not done", _why(exc=e)
    if _why(resp):
        return "not done", _why(resp)
    return "done", resp.json()


def create_one(base: str, cid: str, headers: dict, source: dict, spec: dict,
               known_ids: set) -> dict:
    """Create a Classic quiz mirroring a single New-Quiz source assignment.

    Returns {"quiz": "done" | "unsure" | "not done", "why", "qid", "pts",
    "not_done": [...], "unsure": [...]} — the last two name the parts (questions,
    module link, settings) that didn't go through or couldn't be confirmed."""
    title = source["name"]
    out: dict = {"quiz": "", "why": "", "qid": None, "pts": None, "not_done": [], "unsure": []}
    body = {
        "quiz[title]": title,
        "quiz[description]": spec.get("description", ""),
        "quiz[quiz_type]": "assignment",
        "quiz[assignment_group_id]": source.get("assignment_group_id"),
        "quiz[published]": "false",  # UNPUBLISHED in source; operator publishes when ready to swap
        "quiz[due_at]": source.get("due_at") or "",
        "quiz[unlock_at]": source.get("unlock_at") or "",
        "quiz[lock_at]": source.get("lock_at") or "",
    }
    quizzes_url = f"{base}/api/v1/courses/{cid}/quizzes"

    def new_quiz():
        """The quiz with this title that wasn't there before this run, if exactly one."""
        ids = [q["id"] for q in pages(quizzes_url, headers)
               if q.get("title") == title and q.get("id") not in known_ids]
        return {"id": ids[0]} if len(ids) == 1 else None

    state, got = _create(quizzes_url, headers, body, new_quiz)
    out["quiz"] = state
    if state != "done":
        out["why"] = got if state == "not done" else ""
        return out
    qid = out["qid"] = got["id"]

    questions_url = f"{quizzes_url}/{qid}/questions"
    for q_spec in spec.get("questions", []):
        qd = _question_payload(q_spec)
        d = {f"question[{k}]": v for k, v in qd.items() if k != "answers"}
        for i, ans in enumerate(qd["answers"]):
            for k, v in ans.items():
                d[f"question[answers][{i}][{k}]"] = v
        name = q_spec["name"]
        state, why = _create(questions_url, headers, d, lambda name=name: name in {
            x.get("question_name") for x in pages(questions_url, headers)})
        if state == "unsure":
            out["unsure"].append(f"question {name!r}")
        elif state == "not done":
            out["not_done"].append(f"question {name!r}: {why}")
    if spec.get("module_id"):
        items_url = f"{base}/api/v1/courses/{cid}/modules/{spec['module_id']}/items"
        state, why = _create(
            items_url, headers, {"module_item[type]": "Quiz", "module_item[content_id]": qid},
            lambda: qid in {i.get("content_id") for i in pages(items_url, headers)
                            if i.get("type") == "Quiz"})
        if state == "unsure":
            out["unsure"].append("its module item")
        elif state == "not done":
            out["not_done"].append(f"its module item: {why}")
    # suppress notify-of-update emails on first publish
    try:
        why = _why(_req("PUT", f"{quizzes_url}/{qid}", headers,
                        data={"quiz[notify_of_update]": "false"}))
    except requests.exceptions.RequestException as e:
        why = _why(exc=e)
    if why:
        out["not_done"].append(f"turning off update notifications: {why}")
    try:
        resp = _req("GET", f"{quizzes_url}/{qid}", headers)
        out["pts"] = None if _why(resp) else resp.json().get("points_possible")
    except requests.exceptions.RequestException:
        pass
    return out


def main() -> int:
    force_utf8_console()  # Fix issue #123 — Windows cp1252 console crash

    ap = argparse.ArgumentParser(description="Mirror New Quizzes as UNPUBLISHED Classic quizzes (§J pattern).")
    ap.add_argument("--version", action="version", version=f"canvas-toolbox {__version__}")
    ap.add_argument("--spec", required=True,
                    help="Path to mirror spec JSON (or YAML if pyyaml installed). See module docstring for shape.")
    ap.add_argument("--filter-extra", default=None,
                    help="Additional substring filter on source assignment name (e.g. 'Week 7') to mirror just one.")
    add_write_flag(ap, "--create", action="store_true", help="Actually create mirrors (default: dry-run).")
    add_write_flag(ap, "--rebuild", action="store_true",
                    help="Delete existing Classic mirrors with matching titles + recreate clean.")
    ap.add_argument("--allow-enrolled", action="store_true",
                    help="Bypass canvas_course_guard for enrolled-course writes.")
    args = ap.parse_args()

    spec = _load_spec(Path(args.spec))
    names = [q.get("name") for q in spec.get("questions", [])]
    dupes = sorted({n for n in names if names.count(n) > 1})
    if dupes:
        # A lost reply is settled by looking for the question's name (#445): two
        # questions with one name would make the second look already made.
        print(f"Spec has more than one question named: {', '.join(map(str, dupes))}. "
              f"Give each question its own name.")
        return 1
    source_pattern = spec.get("source_pattern")
    if not source_pattern:
        print("Spec missing required field 'source_pattern' (regex matched against assignment names).",
              file=sys.stderr)
        return 1

    tok, cid, base = _env_canvas()
    for var, val in (("CANVAS_API_TOKEN", tok), ("CANVAS_BASE_URL", base), ("CANVAS_COURSE_ID", cid)):
        if not val:
            print(f"Missing {var} in .env", file=sys.stderr)
            return 1
    headers = {"Authorization": f"Bearer {tok}"}

    write = args.create or args.rebuild
    if guard_enforce and write:
        guard_enforce(base, headers, cid, mode="write", allow_override=args.allow_enrolled)

    # SOURCE = only the New Quizzes (external_tool); never own Classic mirrors (online_quiz) — else duplicates
    name_rx = re.compile(source_pattern, re.I)
    try:
        src = [a for a in pages(f"{base}/api/v1/courses/{cid}/assignments", headers)
               if name_rx.search(a.get("name", ""))
               and "external_tool" in a.get("submission_types", [])]
        existing = {q["title"]: q["id"]
                    for q in pages(f"{base}/api/v1/courses/{cid}/quizzes", headers)}
    except ReadFailed as e:
        print(f"Couldn't read the course's assignments and quizzes from Canvas ({e}). "
              f"Nothing was created: without that list, Classic Quizzes could be duplicated.")
        return 1
    src.sort(key=lambda a: a.get("name", ""))
    if args.filter_extra:
        src = [a for a in src if args.filter_extra in a.get("name", "")]

    mode = "REBUILD" if args.rebuild else "CREATE" if args.create else "DRY RUN"
    print(f"{mode} — {len(src)} source quiz(es) matching /{source_pattern}/i, course {cid}\n")

    known_ids = set(existing.values())
    done: list[str] = []
    incomplete: list[str] = []   # made, but some part didn't go through or isn't confirmed
    unsure: list[str] = []       # the quiz itself may or may not exist
    not_done: list[str] = []
    deleted_not_remade: list[str] = []  # --rebuild: the old one is gone, the new one isn't made
    not_tried: list[str] = []
    no_answer_in_a_row = 0
    for n, a in enumerate(src):
        title = a["name"]
        if title in existing and not args.rebuild:
            print(f"  SKIP {title} — classic quiz exists (use --rebuild to replace)")
            continue
        print(f"  {title}: due={a.get('due_at')} grp={a.get('assignment_group_id')} "
              f"→ {len(spec.get('questions', []))} questions, unpublished")
        if not write:
            continue
        if no_answer_in_a_row >= _NO_ANSWER_LIMIT:
            # Canvas has stopped answering (#445): name what this run would have made.
            not_tried = [x["name"] for x in src[n:]
                         if args.rebuild or x["name"] not in existing]
            break
        if args.rebuild and title in existing:
            # Create only once the old one is gone: otherwise two quizzes share the title.
            try:
                resp = _req("DELETE", f"{base}/api/v1/courses/{cid}/quizzes/{existing[title]}",
                            headers)
                why = "" if resp.status_code == 404 else _why(resp)
            except requests.exceptions.RequestException as e:
                why = _why(exc=e)
            if why:
                print(f"     not done: the old quiz wasn't deleted ({why}), so no new one was made")
                not_done.append(title)
                no_answer_in_a_row = no_answer_in_a_row + 1 if _no_answer(why) else 0
                continue
        rebuilt = args.rebuild and title in existing
        r = create_one(base, cid, headers, a, spec, known_ids)
        no_answer_in_a_row = (no_answer_in_a_row + 1
                              if r["quiz"] == "unsure" or _no_answer(r["why"]) else 0)
        if r["quiz"] == "unsure":
            print("     Unsure: Canvas's reply to making the quiz didn't come back, and it "
                  "couldn't be confirmed in Canvas. Nothing more was added to it.")
            if rebuilt:
                print("     (the old Classic Quiz was deleted)")
            unsure.append(title)
            continue
        if r["quiz"] == "not done":
            if rebuilt:
                print(f"     the old Classic Quiz was deleted, but the new one wasn't made: "
                      f"{r['why']}")
                deleted_not_remade.append(title)
            else:
                print(f"     not done: {r['why']}")
                not_done.append(title)
            continue
        known_ids.add(r["qid"])
        pts = r["pts"] if r["pts"] is not None else "? (couldn't be read back)"
        print(f"     -> quiz {r['qid']}  pts={pts}  ({len(spec.get('questions', []))} questions, "
              f"any-answer wide-range numerics auto-grade to full)")
        for part in r["not_done"]:
            print(f"     not done: {part}")
        for part in r["unsure"]:
            print(f"     Unsure: {part} (Canvas's reply didn't come back; couldn't confirm it)")
        (incomplete if r["not_done"] or r["unsure"] else done).append(title)

    if not write:
        print("\nDry run — nothing written. Add --create (or --rebuild) to write.")
        return 0
    # Done / not done / unsure (#445)
    # Replacing one quiz: delete it in Canvas, then make it again with --create, which
    # makes only titles that aren't there. Not --rebuild --filter-extra: that matches any
    # title containing the text ("Week 1" also rebuilds "Week 10"), deleting their responses.
    again = ("then run the same command with --create: it makes only the Classic Quizzes "
             "that aren't there")
    print(f"\n{len(done)} Classic Quiz(zes) made and complete.")
    if incomplete:
        print(f"Incomplete: {len(incomplete)} (made, but a part above didn't go through or "
              f"couldn't be confirmed). To replace one, delete it in Canvas, {again}:")
        for t in incomplete:
            print(f"  - {t}")
    if unsure:
        print(f"Unsure: {len(unsure)}. Check Canvas for each title. If it's there, delete it "
              f"(it has no questions); either way, {again}:")
        for t in unsure:
            print(f"  - {t}")
    if deleted_not_remade:
        print(f"Deleted but not made again: {len(deleted_not_remade)}. To make them, {again}:")
        for t in deleted_not_remade:
            print(f"  - {t}")
    if not_done:
        print(f"Not done: {len(not_done)}. Running the same command again is safe:")
        for t in not_done:
            print(f"  - {t}")
    if not_tried:
        print(f"Not tried: {len(not_tried)} (Canvas didn't answer {_NO_ANSWER_LIMIT} quizzes in "
              f"a row, so the run stopped). Running the same command again is safe:")
        for t in not_tried:
            print(f"  - {t}")
    return 1 if (incomplete or unsure or deleted_not_remade or not_done or not_tried) else 0


if __name__ == "__main__":
    raise SystemExit(main())

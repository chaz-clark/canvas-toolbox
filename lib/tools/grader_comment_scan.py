#!/usr/bin/env python3
"""grader_comment_scan.py: find student comments still waiting on the instructor (#931).

A student sometimes sends work or a request in a submission comment: a fixed notebook
attached to a comment, "I clicked the wrong option", "please regrade". In Canvas a
comment raises no To-Do item and doesn't count as needing grading (#857), so at the end
of a term these are easy to miss. This reads every student's submissions with their
comments, across the course's published assignments, and reports:

  - each thread where the latest comment is a student's (waiting on you), and
  - with --since DATE, every student comment made since then.

It flags a comment with a file or a media recording, and lists a comment whose author
Canvas doesn't show (anonymous grading) as "unknown author" instead of hiding it. A
group comment, copied to each member's submission, is listed once, under its author.
Anyone who isn't on the course's student list counts as staff, so a reply from a TA
whose enrollment ended, or an account admin, answers the thread.

Known limit: under moderated grading, a provisional grader's reply isn't in Canvas's
comment list until grades are released (Submission#submission_comments), so the
student's comment shows as waiting until then.

READ ONLY. Nothing is written to Canvas. It never asks Canvas for read state, which
would mark the student's submission as read (lib/api/v1/submission.rb).

FERPA. Students appear by Canvas user ID and, when the course's de-id master exists,
their de-id code; never by name. Comment text goes through the same scrub as
grader_deidentify_comments (the course's students, with preferred names, its teachers,
TAs and designers, everyone who commented, plus grading/.known_names.txt), then a leak check; a comment where a name survives keeps
no text. Only counts are printed. The report, with names removed (AI-readable), is
written to grading/comment_scan/<date>.md, a folder that keeps itself out of git.
Read the text from the report, never from Canvas directly. A file sent in a comment isn't
downloaded here: `grader_fetch.py --comment-attachments` saves and de-identifies it (#902).

    uv run python lib/tools/grader_comment_scan.py                 # waiting on you
    uv run python lib/tools/grader_comment_scan.py --since 2026-12-01
"""
from __future__ import annotations

import argparse
import datetime as dt
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

try:
    from _env_loader import force_utf8_console, load_env
    load_env()
except ImportError:  # pragma: no cover
    def force_utf8_console() -> None:
        pass

import requests

import _canvas_retry as _cr
from canvas_course_guard import enforce as guard_enforce
from grader_push import _env_canvas
from grader_deidentify_comments import comment_authors, fetch_staff_names, leak_count, scrub_comment
from grader_fetch import fetch_roster

try:
    from __toolbox_version__ import __version__
except ImportError:  # pragma: no cover
    __version__ = "0.0.0+unknown"

_TIMEOUT = 60
_REPORT_DIR = Path("grading") / "comment_scan"
_WITHHELD = "[text withheld: a name survived the scrub]"


def _get_all(url: str, headers: dict, params: dict) -> list:
    """Every page of a list, through the retry rules."""
    out: list = []
    nxt: str | None = url
    params = {"per_page": 100, **params}
    while nxt:
        r = _cr.request("GET", nxt, headers=headers, params=params, timeout=_TIMEOUT,
                        client=requests)
        r.raise_for_status()
        body = _cr.json_of(r)
        if not isinstance(body, list):
            raise requests.exceptions.InvalidJSONError("not a list", response=r)
        out += body
        nxt = r.links.get("next", {}).get("url")
        params = {}
    return out


def read_submissions(api: str, headers: dict, assignment_ids: list[int],
                     include: str = "submission_comments") -> list[dict]:
    """Every student's submissions with their comments (or another `include`), a few assignments at a time, four
    reads at once (#857). It reads all of them on every run: remembering the last run would
    keep students' comments on disk, and would miss a draft comment published later.
    Never include[]=read_state: it marks the submission as read."""
    groups = [assignment_ids[i:i + 5] for i in range(0, len(assignment_ids), 5)]
    with ThreadPoolExecutor(4) as pool:
        parts = pool.map(lambda ids: _get_all(
            f"{api}/students/submissions", headers,
            {"student_ids[]": "all", "assignment_ids[]": ids, "include[]": include}), groups)
        return [s for part in parts for s in part]


def _when(value: str | None) -> dt.datetime | None:
    try:
        return dt.datetime.fromisoformat((value or "").replace("Z", "+00:00"))
    except ValueError:
        return None


def _side(c: dict, uid: int, students: set[int]) -> str:
    """Whose comment it is: "student" (the submission's own student), "unknown"
    (Canvas hides the author: only the submission's own student on an anonymized
    assignment, lib/api/v1/submission_comment.rb), "other" (another student: a peer
    reviewer, or a group-mate whose group comment Canvas copied here) or "staff"
    (anyone else: teachers, TAs, designers, including ones no longer enrolled and
    account admins). Canvas's REST comments carry no group_comment_id, so a group
    comment is shown once, on its author's own submission."""
    a = c.get("author_id")
    if a is None:
        return "unknown"
    a = int(a)
    if a == uid:
        return "student"
    return "other" if a in students else "staff"


_URL = re.compile(r"\S+://\S+|www\.\S+")


def asks(c: dict) -> bool:
    """The comment asks something: a "?" outside any web address (#945)."""
    return "?" in _URL.sub(" ", c.get("comment") or "")


def _has_file(c: dict) -> bool:
    return bool(c.get("attachments")) or bool(c.get("media_comment"))


def threads(submissions: list[dict], students: set[int], since: dt.datetime | None,
            published: dict[int, str], peer_reviewed: frozenset[int] | set[int] = frozenset()
            ) -> list[dict]:
    """The threads to report, one per submission of a course student:
      - those whose latest comment from a student or staff is a student's (waiting on you);
      - with `since`, those with a student comment since then;
      - those with a student comment that has a file, even one staff answered: a file
        is new work, and a later grade doesn't mean the file was what got graded.
    A comment from another student counts as the student's (a group-mate posting the
    team's file on a member's submission, #931), except:
      - on a peer-review assignment, where it's a review;
      - a group comment's copy, the same comment also on its author's own submission,
        so it's listed once, under its author.
    A submission by someone not on the course's student list (Student View's test
    student) is skipped."""
    own = {(s.get("assignment_id"), c.get("author_id"), c.get("created_at"), c.get("comment"))
           for s in submissions for c in s.get("submission_comments") or []
           if c.get("author_id") is not None and s.get("user_id") is not None
           and int(c["author_id"]) == int(s["user_id"])}
    out = []
    for s in submissions:
        aid, uid = s.get("assignment_id"), s.get("user_id")
        if aid not in published or uid is None or int(uid) not in students:
            continue
        uid = int(uid)
        comments = []
        for c in sorted(s.get("submission_comments") or [],
                        key=lambda c: c.get("created_at") or ""):
            side = _side(c, uid, students)
            if side == "other" and (aid in peer_reviewed or (
                    aid, c.get("author_id"), c.get("created_at"), c.get("comment")) in own):
                continue
            comments.append((side, {**c, "_side": side}))
        if not comments:
            continue
        waiting = comments[-1][0] != "staff"
        tail: list[dict] = []
        if waiting:  # the students' comments since staff last wrote
            for side, c in reversed(comments):
                if side == "staff":
                    break
                tail.append(c)
        recent = [c for side, c in comments if side != "staff" and since
                  and (_when(c.get("created_at")) or since) > since]
        filed = [c for side, c in comments if side != "staff" and _has_file(c)]
        shown_ids = {id(c) for c in tail + recent + filed}
        if not shown_ids:
            continue
        out.append({"assignment_id": aid, "assignment": published[aid], "user_id": uid,
                    "waiting": waiting, "recent": bool(recent),
                    "question": next((c.get("created_at") for c in reversed(tail)
                                      if asks(c)), None),
                    "comments": [c for _side_, c in comments if id(c) in shown_ids]})
    out.sort(key=lambda t: (t["assignment"].lower(), t["user_id"]))
    return out


def comment_line(c: dict, names: list[str]) -> tuple[str, bool]:
    """One comment for the report: when, who (student or unknown author), whether it
    has a file, and its scrubbed text. True when the text was withheld."""
    text, _n = scrub_comment(c.get("comment") or "", names)
    withheld = leak_count(text, names) > 0
    has_file = _has_file(c)
    who = {"unknown": "unknown author", "other": "another student"}.get(
        c.get("_side") or "", "unknown author" if c.get("author_id") is None else "student")
    body = _WITHHELD if withheld else " ".join(text.split())
    return (f"  - {c.get('created_at')} · {who}{' · **has a file**' if has_file else ''}: "
            f"{body}", withheld)


def codes(master: Path) -> dict[int, str]:
    """user_id → de-id code from the course's de-id master, or {} without one. Only
    the code and user_id columns are read (deid_lookup._rows)."""
    try:
        from deid_lookup import MasterError, _rows
        return {int(r[1]): r[0] for r in _rows(master) if r}
    except (ImportError, MasterError, ValueError):
        return {}


def _who(t: dict, code_of: dict[int, str]) -> str:
    return f"user_id {t['user_id']}" + (f" ({code_of[t['user_id']]})"
                                       if t["user_id"] in code_of else "")


def _link(t: dict, base: str, cid: str) -> str:
    return (f"{base}/courses/{cid}/gradebook/speed_grader?assignment_id="
            f"{t['assignment_id']}&student_id={t['user_id']}")


def write_report(found: list[dict], names: list[str], base: str, cid: str,
                 code_of: dict[int, str], since: dt.datetime | None,
                 out_dir: Path = _REPORT_DIR) -> tuple[Path, int]:
    """The report, local only; and how many comments had their text withheld."""
    out_dir.mkdir(parents=True, exist_ok=True)
    ignore = out_dir / ".gitignore"
    if not ignore.exists():
        ignore.write_text("*\n", encoding="utf-8")
    lines = [f"# Student comments waiting on you, {dt.date.today().isoformat()}", "",
             "Comment text with names removed; kept out of git. Students by Canvas user ID "
             "and de-id code.", ""]
    if since:
        lines += [f"Also listed: every student comment since {since.date().isoformat()}.", ""]
    asked = [t for t in found if t.get("question")]
    if asked:
        lines += [f"## Questions never answered ({len(asked)})", "",
                  "A student asked something and no one has replied since. Each is also "
                  "listed under its assignment below.", ""]
        for t in sorted(asked, key=lambda t: t["question"] or ""):
            lines.append(f"- {t['assignment']} · {_who(t, code_of)} · asked "
                         f"{(t['question'] or '')[:10]} · [SpeedGrader]({_link(t, base, cid)})")
    withheld = 0
    current = None
    for t in found:
        if t["assignment"] != current:
            current = t["assignment"]
            lines += ["", f"## {current} (assignment {t['assignment_id']})", ""]
        who, link = _who(t, code_of), _link(t, base, cid)
        why = ("a question, never answered" if t.get("question")
               else "waiting on you" if t["waiting"] else "since the date" if t.get("recent")
               else "a file to check")
        lines.append(f"- **{who}** · {why}"
                     f" · [SpeedGrader]({link})")
        for c in t["comments"]:
            line, w = comment_line(c, names)
            withheld += w
            lines.append(line)
    if not found:
        lines.append("Nothing found.")
    path = out_dir / f"{dt.date.today().isoformat()}.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path, withheld


def main(argv: list[str] | None = None) -> int:
    force_utf8_console()
    ap = argparse.ArgumentParser(description="Find student comments still waiting on the "
                                 "instructor, across the course (read only).")
    ap.add_argument("--since", help="also list every student comment since this date "
                    "(YYYY-MM-DD)")
    ap.add_argument("--course-id", default=None, help="defaults to $CANVAS_COURSE_ID")
    ap.add_argument("--version", action="version", version=f"canvas-toolbox {__version__}")
    args = ap.parse_args(argv)
    since = None
    if args.since:
        try:
            since = dt.datetime.fromisoformat(args.since).replace(tzinfo=dt.timezone.utc)
        except ValueError:
            print("⛔ --since takes a date like 2026-12-01.", file=sys.stderr)
            return 2

    tok, env_cid, base = _env_canvas()
    cid = args.course_id or env_cid
    if not (tok and base and cid):
        print("⛔ This course folder isn't set up to reach Canvas yet, so nothing was "
              "scanned. (CANVAS_API_TOKEN and CANVAS_BASE_URL: cb_enter_token.py --popup "
              "saves them; CANVAS_COURSE_ID in .env, or --course-id.)", file=sys.stderr)
        return 2
    headers = {"Authorization": f"Bearer {tok}"}
    guard_enforce(base, headers, cid, mode="read")
    api = f"{base}/api/v1/courses/{cid}"
    try:
        assignments = _get_all(f"{api}/assignments", headers, {})
        published = {a["id"]: a.get("name") or f"assignment {a['id']}"
                     for a in assignments if a.get("published")}
        peer_reviewed = {a["id"] for a in assignments if a.get("peer_reviews")}
        roster = fetch_roster(base, cid, headers)
        staff = fetch_staff_names(base, headers, cid)
        subs = read_submissions(api, headers, sorted(published))
    except requests.RequestException as e:
        print(f"⛔ Canvas couldn't be read ({_cr.why_unread(e)}), so nothing was scanned. "
              f"{_cr.next_step(e)}", file=sys.stderr)
        return 2

    names = [r["display_name"] for r in roster] + staff + comment_authors(subs)  # #976
    known = Path("grading") / ".known_names.txt"
    if known.is_file():
        names += [ln.strip() for ln in known.read_text(encoding="utf-8").splitlines()
                  if ln.strip() and not ln.lstrip().startswith("#")]  # #984
    students = {int(r["user_id"]) for r in roster if r.get("user_id") is not None}
    found = threads(subs, students, since, published, peer_reviewed)
    path, withheld = write_report(found, names, base, cid,
                                  codes(Path("grading") / ".deid_master.csv"), since)
    waiting = sum(t["waiting"] for t in found)
    files = sum(bool(c.get("attachments") or c.get("media_comment"))
                for t in found for c in t["comments"])
    unknown = sum(c.get("author_id") is None for t in found for c in t["comments"])
    asked = sum(bool(t.get("question")) for t in found)
    recent = sum(1 for t in found if not t["waiting"] and t.get("recent"))
    print(f"Read {len(published)} published assignment(s): {waiting} thread(s) waiting on "
          f"you" + (f", {asked} with a question never answered" if asked else "")
          + (f", {recent} more with student comments since {args.since}" if since else "")
          + f"; {files} comment(s) with a file"
          + (f"; {unknown} by an author Canvas doesn't show" if unknown else "")
          + f". Nothing was changed in Canvas.")
    if withheld:
        print(f"{withheld} comment(s) kept no text: a name survived the scrub. Open them in "
              "SpeedGrader.")
    print(f"Report (names removed, kept out of git): {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

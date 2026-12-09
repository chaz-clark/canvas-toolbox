#!/usr/bin/env python3
"""grader_voice_samples.py: your own past feedback comments, names removed, for
drafting a voicing profile (#591).

A voicing profile is best drafted from how the instructor actually writes. This tool
gathers the instructor's own submission comments from Course Sections they taught
(sibling Course Sections of this course, or concluded ones), removes every name, and
leaves out every comment that carries a disclosure tag, so a profile never learns
from AI-drafted words. Drafting the profile itself is a judgment step for the grader
(the `voicing` skill); this tool only gathers.

READ-ONLY IN CANVAS. It sends nothing but GET. It reads only the course ids it is
given (at most 3), and only comments written by the token's own user: not a TA's, not
a student's. A course is read only when it is a Course Section of this same course
(same course code; not a Master, Blueprint or sandbox course) and that user was its
instructor (teacher role); any other course is skipped and says why. Reading a course
outside this folder's .env prints the course guard's read-only notice; changes to
Canvas stay limited to this folder's course, as everywhere else.

FERPA
  - Each course's roster (every role and every enrollment state, since students in a
    finished course show as "completed") is held in memory only, never saved.
  - Every name is removed, the instructor's own included, with the same name removal
    `grader_deidentify_comments` uses. If any roster name survives, no file is written.
  - The output holds comment text only, grouped by course id then assignment: no
    student codes, no scores, no dates. Removing names doesn't remove every detail that
    could identify a student, so the output must stay out of git: the tool refuses to
    write inside a git folder to a path git doesn't ignore (or can't check).
  - It prints course ids and counts only, never a name or a comment.

USAGE
  # Which of your Course Sections share this course's code (names, ids). Reads only
  # your own course list; opens no course.
  uv run python lib/tools/grader_voice_samples.py --find

  # Gather from the courses you chose (default output: grading/voice_samples.json)
  uv run python lib/tools/grader_voice_samples.py --course-ids 1234,5678

EXIT CODES
  0  gathered and saved (or the list printed)
  1  a name survived name removal: nothing written
  2  setup or Canvas error, or a refused output path
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

try:
    from _env_loader import force_utf8_console, load_env
    load_env()
except ImportError:
    def force_utf8_console() -> None:
        pass

try:
    from __toolbox_version__ import __version__
except ImportError:
    __version__ = "0.0.0+unknown"

try:
    import canvas_course_guard as guard
except ImportError:
    guard = None  # type: ignore[assignment]

from grader_deidentify_comments import _get_paged, leak_count, scrub_comment  # noqa: E402
from grader_push import DEPRECATED_DISCLOSURE_TAGS, DISCLOSURE_TAGS  # noqa: E402

MAX_COURSES = 3
DEFAULT_OUT = Path("grading") / "voice_samples.json"
_ALL_TAGS = tuple(DISCLOSURE_TAGS.values()) + tuple(DEPRECATED_DISCLOSURE_TAGS)
_ROLES = ["student", "teacher", "ta", "designer", "observer"]
_STATES = ["active", "invited", "inactive", "completed", "rejected"]
_CODE_RE = re.compile(r"([A-Za-z]{2,6})\s*-?\s*(\d{3,4}[A-Za-z]?)")
UNTAGGED_NOTE = ("An AI draft that was pasted by hand, or sent before disclosure tags "
                 "existed, has no tag and can't be spotted. Courses taught before AI "
                 "drafting began give the cleanest samples.")


def has_disclosure_tag(text: str) -> bool:
    """True when a comment carries any disclosure tag the toolkit has used."""
    return any(tag in (text or "") for tag in _ALL_TAGS)


def course_key(text: str) -> str:
    """The course code with term words dropped: 'ITM 327 Fall 2025' -> 'ITM327'."""
    m = _CODE_RE.search(text or "")
    if m:
        return (m.group(1) + m.group(2)).upper()
    return re.sub(r"[^A-Za-z0-9]", "", text or "").upper()


COURSE_SECTION_KINDS = ("current", "concluded")
_COURSE_FIELDS = ["term", "total_students", "concluded"]


def course_kind(c: dict, now: str) -> str:
    """Blueprint / Master / concluded / sandbox course / current, from Canvas's own
    fields (glossary words). The first rule that fits wins. Only "current" and
    "concluded" are Course Sections. `now` is an ISO timestamp (compared as text)."""
    name = (c.get("name") or "").lower()
    term = c.get("term") or {}
    if c.get("blueprint"):
        return "Blueprint"
    if c.get("template"):
        return "Master"
    ends = [e for e in (c.get("end_at"), term.get("end_at")) if e]
    if c.get("concluded") or c.get("workflow_state") == "completed" or any(e < now for e in ends):
        return "concluded"
    if "sandbox" in name:
        return "sandbox course"
    if "master" in name:
        return "Master"
    no_term = not term or term.get("name") in (None, "", "Default Term")
    if no_term and not c.get("sis_course_id") and not c.get("total_students"):
        return "sandbox course"
    return "current"


def _now() -> str:
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _code_of(c: dict) -> str:
    return course_key(c.get("course_code") or c.get("name") or "")


def _newest_first(c: dict) -> str:
    term = c.get("term") or {}
    return term.get("start_at") or c.get("start_at") or c.get("created_at") or ""


def find_courses(base: str, headers: dict, key: str, now: str) -> list[dict]:
    """Your Course Sections (current or concluded) whose code matches `key`, newest
    first, where you were the instructor. Courses where you were only an observer or a
    TA aren't listed (someone else's voice), nor Master, Blueprint or sandbox courses.
    `state[]=completed` brings concluded courses; one past its end date but not
    concluded comes with `available` (checked on a local Canvas)."""
    rows = _get_paged(base, headers, "/courses", params={
        "enrollment_type": "teacher",
        "state[]": ["available", "completed", "unpublished"],
        "include[]": _COURSE_FIELDS,
    })
    hits = [c for c in rows if _code_of(c) == key and course_kind(c, now) in COURSE_SECTION_KINDS]
    return sorted(hits, key=_newest_first, reverse=True)


def why_not_read(c: dict, key: str, now: str) -> str | None:
    """Why a chosen course isn't read, or None. It must be a Course Section of this
    same course: the AGENTS.md exception covers nothing wider."""
    if _code_of(c) != key:
        return f"it isn't this course (its course code is {_code_of(c)}, this course's is {key})"
    kind = course_kind(c, now)
    if kind not in COURSE_SECTION_KINDS:
        return f"it's a {kind}, not a Course Section"
    return None


def roster_names(base: str, headers: dict, cid) -> list[str]:
    """Every name on the course, every role and state. In memory only: never printed,
    never saved."""
    users = _get_paged(base, headers, f"/courses/{cid}/users", params={
        "enrollment_type[]": _ROLES, "enrollment_state[]": _STATES})
    names: set[str] = set()
    for u in users:
        for field in ("name", "short_name", "sortable_name"):
            v = (u.get(field) or "").strip()
            if field == "sortable_name" and "," in v:
                v = " ".join(p.strip() for p in reversed(v.split(",", 1)))
            if v and (" " in v or len(v) >= 3):
                names.add(v)
    return sorted(names)


def is_teacher(base: str, headers: dict, cid, me) -> bool:
    rows = _get_paged(base, headers, f"/courses/{cid}/enrollments", params={
        "user_id": me, "type[]": "TeacherEnrollment",
        "state[]": ["active", "invited", "completed", "inactive"]})
    return any(r.get("type") == "TeacherEnrollment" for r in rows)


def gather_course(submissions: list[dict], assignment_names: dict, me, roster: list[str]):
    """Your comments in one course, names removed, grouped by assignment.
    Returns (assignments, counts, leaks). Pure: no Canvas calls."""
    counts = {"yours": 0, "kept": 0, "tagged": 0, "draft": 0, "empty": 0}
    by_assignment: dict = {}
    leaks = 0
    for sub in submissions:
        aid = sub.get("assignment_id")
        for c in sorted(sub.get("submission_comments") or [],
                        key=lambda c: str(c.get("created_at") or "")):
            if c.get("author_id") is None or str(c.get("author_id")) != str(me):
                continue
            counts["yours"] += 1
            text = (c.get("comment") or "").strip()
            if c.get("draft"):
                counts["draft"] += 1
            elif not text:
                counts["empty"] += 1
            elif has_disclosure_tag(text):
                counts["tagged"] += 1
            else:
                scrubbed, _ = scrub_comment(text, roster)
                leaks += leak_count(scrubbed, roster)
                by_assignment.setdefault(aid, []).append(scrubbed)
                counts["kept"] += 1
    assignments = []
    for aid, comments in by_assignment.items():
        title, _ = scrub_comment(str(assignment_names.get(aid) or f"Assignment {aid}"), roster)
        leaks += leak_count(title, roster)
        assignments.append({"assignment": title, "comments": comments})
    assignments.sort(key=lambda a: a["assignment"].lower())
    return assignments, counts, leaks


def out_path_refusal(path: Path) -> str | None:
    """Why `path` may not be written, or None. Inside a git folder it must be ignored."""
    folder = path.resolve().parent
    while not folder.exists():
        folder = folder.parent
    try:
        inside = subprocess.run(["git", "-C", str(folder), "rev-parse", "--is-inside-work-tree"],
                                capture_output=True, text=True, timeout=30)
        if inside.returncode != 0 or inside.stdout.strip() != "true":
            return None
        ignored = subprocess.run(["git", "-C", str(folder), "check-ignore", "-q", str(path.resolve())],
                                 capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        if any((d / ".git").exists() for d in (folder, *folder.parents)):
            return (f"I couldn't ask git whether {path} is ignored, so I didn't risk "
                    "saving these comments where they could be committed.")
        return None
    if ignored.returncode == 0:
        return None
    return (f"{path} isn't ignored by git, so these comments could end up in a commit. "
            "Save them under grading/ (the default), or another ignored folder.")


def _ensure_grading_area(path: Path) -> None:
    """Make sure the default output is ignored by git before anything is read.
    A new grading/ folder gets its own .gitignore (the same one grading setup writes).
    An existing grading/ whose .gitignore doesn't cover the file (the selective
    template ignores named files only) gets one line added for it: tightening only,
    never loosening."""
    if path.parent != Path("grading"):
        return
    if not path.parent.exists():
        from build_deid_master import ensure_grading_gitignore
        ensure_grading_gitignore(path.parent)
        return
    if out_path_refusal(path) is None:
        return
    gi = path.parent / ".gitignore"
    before = gi.read_text(encoding="utf-8") if gi.exists() else ""
    sep = "" if not before or before.endswith("\n") else "\n"
    gi.write_text(before + sep + "\n# Your past comments, names removed (#591). Local only.\n"
                  + path.name + "\n", encoding="utf-8")


def _env() -> tuple[str, str, dict]:
    tok = os.environ.get("CANVAS_API_TOKEN", "")
    base = os.environ.get("CANVAS_BASE_URL", "").rstrip("/")
    if base and not base.startswith("http"):
        base = "https://" + base
    return base, os.environ.get("CANVAS_COURSE_ID", "").strip(), {"Authorization": f"Bearer {tok}"} if tok else {}


def _parse_ids(raw: str) -> list[str]:
    ids: list[str] = []
    for part in (raw or "").split(","):
        p = part.strip()
        if p and p not in ids:
            ids.append(p)
    return ids


def cmd_find(base: str, headers: dict, folder_cid: str, code: str | None) -> int:
    if not code:
        if not folder_cid:
            print("I don't know this course's code, because this folder has no course id "
                  "set up. Tell me the code to look for (--course-code).", file=sys.stderr)
            return 2
        code = _folder_code(base, headers, folder_cid)
    key, now = course_key(code), _now()
    hits = find_courses(base, headers, key, now)
    if not hits:
        print(f"None of your Course Sections have the course code {key}.")
        return 0
    print(f"Your Course Sections with the course code {key}, newest first:")
    for c in hits:
        mark = "  (this folder's course)" if str(c.get("id")) == folder_cid else ""
        term = (c.get("term") or {}).get("name") or "no term"
        print(f"  {c.get('id')}  {course_kind(c, now):9}  {term}: {c.get('name')}{mark}")
    print("Tell me which to read (at most 3). I read nothing until you choose.")
    return 0


def _folder_code(base: str, headers: dict, folder_cid: str) -> str:
    return _get_paged(base, headers, f"/courses/{folder_cid}")[0].get("course_code") or ""


def cmd_gather(base: str, headers: dict, ids: list[str], out: Path, folder_cid: str) -> int:
    if not ids:
        print("Tell me which courses to read first (--course-ids, for example 1234,5678).",
              file=sys.stderr)
        return 2
    if not folder_cid:
        print("This folder has no course id set up, so I can't tell which courses are "
              "Course Sections of this course. Nothing was read.", file=sys.stderr)
        return 2
    if len(ids) > MAX_COURSES:
        print(f"That's {len(ids)} courses; I read at most {MAX_COURSES}, for speed and so "
              "the samples stay recent. Pick the ones closest to how you teach now.",
              file=sys.stderr)
        return 2
    _ensure_grading_area(out)
    refusal = out_path_refusal(out)
    if refusal:
        print(f"Not saved: {refusal}", file=sys.stderr)
        return 2
    key, now = course_key(_folder_code(base, headers, folder_cid)), _now()
    me = _get_paged(base, headers, "/users/self")[0].get("id")
    result, leaks, lines = [], 0, []
    for cid in ids:
        if guard is not None:
            guard.check_session_scope(cid, "read", "course")
        course = _get_paged(base, headers, f"/courses/{cid}", params={"include[]": _COURSE_FIELDS})[0]
        why = why_not_read(course, key, now)
        if why is None and not is_teacher(base, headers, cid, me):
            why = "you weren't its instructor"
        if why:
            lines.append(f"  course {cid}: not read, because {why}.")
            continue
        roster = roster_names(base, headers, cid)
        names = {a.get("id"): a.get("name") for a in _get_paged(base, headers, f"/courses/{cid}/assignments")}
        subs = _get_paged(base, headers, f"/courses/{cid}/students/submissions", params={
            "student_ids[]": "all", "include[]": "submission_comments"})
        assignments, n, leaked = gather_course(subs, names, me, roster)
        leaks += leaked
        result.append({"course_id": int(cid) if cid.isdigit() else cid, "assignments": assignments})
        left = [f"{n['tagged']} with a disclosure tag"] if n["tagged"] else []
        left += [f"{n['draft']} never sent (drafts)"] if n["draft"] else []
        left += [f"{n['empty']} with no text"] if n["empty"] else []
        lines.append(f"  course {cid}: {n['yours']} of your comments, {n['kept']} kept"
                     + (f"; left out {', '.join(left)}" if left else "")
                     + f" ({len(assignments)} assignment{'' if len(assignments) == 1 else 's'}).")
    if leaks:
        print(f"Not saved: {leaks} name(s) were still there after removing names, so I "
              "wrote nothing. Nothing was printed either.", file=sys.stderr)
        return 1
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"note": UNTAGGED_NOTE, "courses": result},
                              indent=2, ensure_ascii=False), encoding="utf-8")
    print("Your past comments, names removed:")
    print("\n".join(lines))
    print(f"Saved to {out}. It stays on this computer and out of git.")
    print(UNTAGGED_NOTE)
    return 0


def main(argv: list[str] | None = None) -> int:
    force_utf8_console()
    ap = argparse.ArgumentParser(prog="grader_voice_samples.py", description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    ap.add_argument("--find", action="store_true",
                    help="List your Course Sections with this course's code (reads your course list only).")
    ap.add_argument("--course-code", default=None,
                    help="With --find: the course code to match (default: this folder's course).")
    ap.add_argument("--course-ids", default="",
                    help=f"Comma-separated course ids to read, at most {MAX_COURSES}.")
    ap.add_argument("--out", default=str(DEFAULT_OUT),
                    help=f"Where to save (default {DEFAULT_OUT}); must be ignored by git.")
    args = ap.parse_args(argv)
    base, folder_cid, headers = _env()
    if not base or not headers:
        print("Canvas isn't set up for this folder yet (no address or token).", file=sys.stderr)
        return 2
    try:
        if args.find:
            return cmd_find(base, headers, folder_cid, args.course_code)
        return cmd_gather(base, headers, _parse_ids(args.course_ids), Path(args.out), folder_cid)
    except Exception as e:  # noqa: BLE001 — Canvas errors are reported plainly
        print(f"Canvas didn't answer as expected, so I stopped and saved nothing "
              f"({type(e).__name__}).", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

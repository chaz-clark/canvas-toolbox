"""Startup safety guard for write-capable Canvas tools (#27).

A stale or hand-edited .env can silently point `CANVAS_COURSE_ID` (or
another course-id env var) at an enrolled student section or a Blueprint
**child** course. Write-capable tools then push into the wrong kind of
course, which (combined with the non-idempotent page upsert #26 fixed)
amplified into the same page duplicated 4× across master/blueprint/2
sections during the ITM-327 incident.

This module checks before a tool writes:
  - GET /courses/:id?include[]=total_students   -> enrolled? (live section?)
  - GET /courses/:id/blueprint_subscriptions    -> Blueprint child?

`enforce()` hard-stops a write when either is true (sys.exit(2)) unless
the caller passes `allow_override=True` (from `--allow-enrolled`). On
`mode="read"` it prints an advisory and continues. On `mode="preview"` (a
write tool showing what it would change) it prints the question to ask the
instructor, before anyone approves anything: a plain yes to that question is
their go-ahead for that one change (#1164). When the guard itself
can't reach Canvas, a read warns and continues, but a write is refused
(#535): skipping the check exactly when
Canvas is flaky is how a write could land in an enrolled course or a Blueprint
child unchecked. Either call failing counts (a 4xx on the Blueprint call doesn't:
many courses have no access to it). A tool with `--allow-enrolled` lets an
instructor go ahead on purpose; the per-student tools have no such flag, so they
say to try again.

Exception: an enrolled course that is still `unpublished` (students cannot
see it yet — e.g. a section built before the term starts) is NOT a
live-exposure risk. That case verdicts as ENROLLED_UNPUBLISHED and
`enforce()` proceeds with an advisory, no `--allow-enrolled` needed. A
Blueprint child still hard-stops regardless of publish state — that risk
is content propagation, not student exposure.

Pure functions: takes base_url + headers as args; no caller-globals
dependence; matches the canvas_pages.py / __toolbox_version__.py shared-
helper pattern.
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

import requests

import _change_result as _result  # is this run part of a plan? (#1164)
import _canvas_retry as _cr  # retry a dropped connection before calling the check failed (#445)

_TIMEOUT = 20

# Verdict values
SAFE = "safe"
ENROLLED = "enrolled"
ENROLLED_UNPUBLISHED = "enrolled_unpublished"  # enrolled but students can't see it yet
BLUEPRINT_CHILD = "blueprint_child"
ENROLLED_AND_BLUEPRINT_CHILD = "enrolled_and_blueprint_child"
ERROR = "error"  # the guard couldn't reach Canvas; a write is refused (#535)

# Course workflow_states in which students cannot see the course: enrollment
# exists but carries no live-exposure risk. "available" is the only published
# state; "completed"/"deleted" are handled elsewhere (concluded / 404).
_PREPUBLISH_STATES = {"unpublished", "created", "claimed"}

_SAFE_ALTERNATIVE = (
    "Sections belong in S#_COURSE_ID (S1_COURSE_ID, S2_COURSE_ID, …), "
    "not CANVAS_COURSE_ID."
)

# Some courses are for faculty (a training course, a cohort of instructors) but Canvas
# enrolls the participants under the Student role. COURSE_AUDIENCE=faculty in the
# course's .env tells the guard so its messages stop calling them students and stop
# pointing at the section-ID advice. It is context ONLY: the verdict, the write refusal
# and --allow-enrolled are unchanged — faculty-only never authorizes a write by itself.
_FACULTY_AUDIENCE_NOTE = (
    "Faculty-only course (COURSE_AUDIENCE=faculty): the Student-role enrollments are "
    "faculty, not students. Write safeguards are unchanged."
)


def is_faculty_only() -> bool:
    """True when the course's .env declares COURSE_AUDIENCE=faculty."""
    return os.environ.get("COURSE_AUDIENCE", "").strip().lower() == "faculty"


# ── Session scope lock (#444) ───────────────────────────────────────────────────
# One folder = one course family. The course ids this folder's .env declares
# (CANVAS_COURSE_ID, MASTER_/BLUEPRINT_/S1_… COURSE_ID) ARE the session's scope. A
# write aimed at any other course id is refused — the field failure was an agent
# working in one course and starting to change a different one. Reads only warn: the
# harm is a write to the wrong course, not looking at it.
#
# The explicit switch is CB_COURSE_SWITCH=<id>[,<id>] on that one command, per id, so
# permission is never blanket. Like --allow-enrolled it is for the instructor to
# authorize, not for the agent to reach for on its own.
_COURSE_ID_VAR = re.compile(r"^[A-Z0-9_]*COURSE_ID$")


def session_course_ids() -> set[str]:
    """Course ids this folder's environment declares. Empty set = nothing declared."""
    return {v.strip() for k, v in os.environ.items()
            if _COURSE_ID_VAR.match(k) and v.strip().isdigit()}


def check_session_scope(course_id: str, mode: str, label: str = "course") -> None:
    """Refuse a write to a course outside the folder's declared scope (#444)."""
    scope = session_course_ids()
    cid = str(course_id).strip()
    if not scope or cid in scope:
        return
    switched = {x.strip() for x in os.environ.get("CB_COURSE_SWITCH", "").split(",")}
    if cid in switched:
        print(f"ℹ️  canvas_course_guard: {label} {cid} is outside this folder's course "
              f"scope; CB_COURSE_SWITCH allows it for this command.", file=sys.stderr)
        return
    msg = (f"{label} {cid} is not one of this folder's courses "
           f"({', '.join(sorted(scope))}).")
    if mode == "read":
        print(f"⚠️  canvas_course_guard: {msg} Read-only; proceeding.", file=sys.stderr)
        return
    print(f"🔴 canvas_course_guard: REFUSING WRITE — {msg}", file=sys.stderr)
    print("    One folder is one course. Open that course's own folder/window, or, if "
          "the instructor explicitly wants this, re-run with "
          f"CB_COURSE_SWITCH={cid}.", file=sys.stderr)
    sys.exit(2)


def _read_only_reference_marker(start: Path | None = None) -> Path | None:
    """Find a named reference mirror containing the current working directory."""
    here = (start or Path.cwd()).resolve()
    for folder in (here, *here.parents):
        marker = folder / ".canvas" / "reference.json"
        if marker.is_file():
            return marker
    return None


# ── Wrong-folder guard (#444) ───────────────────────────────────────────────────
# Opening a folder that CONTAINS several course folders means no AGENTS.md, skills or
# grade_guardian hook load (they live in each course folder) and tools resolve .env by
# their own location, so there is no single course to lock to. Detect it and say so.
PARENT_FOLDER_MESSAGE = (
    "Please open one course folder per VS Code Window (or your IDE of Choice), this "
    "tool cannot be used if opened from a higher level folder with multiple courses."
)


def _is_course_folder(d) -> bool:
    return (d / ".env").is_file() or (d / "AGENTS.md").is_file()


def opened_above_courses(cwd=None) -> bool:
    """True when the working folder is not inside a course folder but holds two or
    more course folders directly beneath it."""
    from pathlib import Path
    here = Path(cwd or os.getcwd()).resolve()
    if any(_is_course_folder(d) for d in (here, *here.parents)):
        return False
    try:
        kids = [c for c in here.iterdir() if c.is_dir() and _is_course_folder(c)]
    except OSError:
        return False
    return len(kids) >= 2


def check_course_safety(
    base_url: str, headers: dict, course_id: str,
) -> tuple[str, list[str], str]:
    """Return (verdict, reasons, course_name).

    verdict: SAFE | ENROLLED | ENROLLED_UNPUBLISHED | BLUEPRINT_CHILD
             | ENROLLED_AND_BLUEPRINT_CHILD | ERROR
    reasons: human-readable lines explaining the verdict
    course_name: from the course object, or "<unknown>" if the call failed

    Both reads are retried through a dropped connection or a busy answer (#445);
    Canvas still not answering after that is ERROR, and a write is refused (#535).
    """
    course_name = "<unknown>"
    reasons: list[str] = []
    enrolled = False
    blueprint_child = False
    workflow_state = None

    try:
        resp = _cr.request(
            "GET", f"{base_url}/api/v1/courses/{course_id}",
            headers=headers, params={"include[]": "total_students"},
            timeout=_TIMEOUT, client=requests,
        )
        if resp.status_code >= 400:
            return ERROR, [f"GET /courses/{course_id} returned {resp.status_code}: "
                           f"{resp.text[:150]}"], course_name
        course = resp.json() if resp.content else {}
        course_name = course.get("name") or course_name
        workflow_state = course.get("workflow_state")
        total = course.get("total_students")
        if isinstance(total, int) and total > 0:
            enrolled = True
            reasons.append(f"{total} enrolled student{'s' if total != 1 else ''}")
    except Exception as e:  # network / JSON error
        return ERROR, [f"GET /courses/{course_id}: {e}"], course_name

    try:
        resp = _cr.request(
            "GET", f"{base_url}/api/v1/courses/{course_id}/blueprint_subscriptions",
            headers=headers, timeout=_TIMEOUT, client=requests,
        )
        if resp.status_code >= 500 or resp.status_code in _cr._RETRY_STATUS:
            # Canvas had trouble, or was still busy after the retries (a 429), so
            # whether this is a Blueprint child is unknown (#535, #445).
            return ERROR, [f"GET /courses/{course_id}/blueprint_subscriptions returned "
                           f"{resp.status_code}: {resp.text[:150]}"], course_name
        if resp.status_code < 400:
            subs = resp.json() if resp.content else []
            if isinstance(subs, list) and len(subs) > 0:
                blueprint_child = True
                reasons.append(
                    f"Blueprint child — subscribed to {len(subs)} blueprint"
                    f"{'s' if len(subs) != 1 else ''}"
                )
        # 4xx here is non-fatal: many courses simply have no subscriptions
        # endpoint access; we already learned what we needed from the course
        # object call. Fall through.
    except Exception as e:  # network / JSON error: the Blueprint half is unknown (#535)
        return ERROR, [f"GET /courses/{course_id}/blueprint_subscriptions: {e}"], course_name

    if enrolled and blueprint_child:
        return ENROLLED_AND_BLUEPRINT_CHILD, reasons, course_name
    if blueprint_child:
        return BLUEPRINT_CHILD, reasons, course_name
    if enrolled and workflow_state in _PREPUBLISH_STATES:
        reasons.append(f"course is {workflow_state} — students cannot see it yet")
        return ENROLLED_UNPUBLISHED, reasons, course_name
    if enrolled:
        return ENROLLED, reasons, course_name
    return SAFE, reasons, course_name


def _refused(why: str) -> bool:
    """Canvas said no to the check itself (bad token, no access, no such course),
    as opposed to being busy: a 429, or a 403 "Rate Limit Exceeded", is busy."""
    m = re.search(r"returned (\d{3})", why)
    status = int(m.group(1)) if m else 0
    if status in (401, 404):
        return True
    return status == 403 and "rate limit" not in why.lower()


def _grading_advisory(verdict: str, reasons: list[str], name: str,
                      label: str, course_id: str) -> None:
    """The note a grading write gets instead of a refusal (#967)."""
    counts = [r for r in reasons if not r.startswith("Blueprint child")]
    who = "; ".join(counts)
    if is_faculty_only():
        who = re.sub(r"enrolled students?\b", "faculty enrolled", who)
        audience = "the faculty"
    else:
        audience = "students"
    who = who or "no one enrolled yet"
    if verdict in (BLUEPRINT_CHILD, ENROLLED_AND_BLUEPRINT_CHILD):
        why = ("It's a Course Section that gets updates from the Blueprint; grades and "
               "comments stay in this course and don't spread to other courses")
    else:
        why = f"Grades and comments go to the course {audience} are enrolled in"
    print(f"ℹ️  canvas_course_guard: {label} {course_id} ('{name}') — {who}. {why}; "
          "proceeding.", file=sys.stderr)


def _students(reasons: list[str]) -> str:
    """"2 students", as the instructor says it; "" when no one is enrolled."""
    m = re.match(r"(\d+) enrolled student", reasons[0]) if reasons else None
    if not m:
        return ""
    n = int(m.group(1))
    if is_faculty_only():
        return f"{n} faculty"
    return f"{n} student{'' if n == 1 else 's'}"


def _what_happens(verdict: str, reasons: list[str], name: str, unpublished: bool = False) -> tuple[str, str]:
    """What changing this course does, in plain words, and the end of the question (#1164).
    Students don't see unpublished work until it's published (#1176)."""
    who, says = _students(reasons), []
    if who:
        says.append(f"{name} has {who} in it. They'll see this once it's published." if unpublished else
                    f"{name} has {who} in it, so they'll see this right away.")
    if verdict in (BLUEPRINT_CHILD, ENROLLED_AND_BLUEPRINT_CHILD):
        says.append(f"{'It also' if who else name} gets updates from the Blueprint, so a later update "
                    "could replace this change.")
    return " ".join(says), "<the change> anyway?" if who else "<the change> here anyway?"


def plan_question(base_url: str, headers: dict, course_id: str) -> tuple[str, str] | None:
    """What a plan's one yes also has to answer in a course with students, or a Course Section
    that gets updates from the Blueprint (#1178): (what happens there, the question's end).
    None when the course needs no question, or couldn't be checked: then each change stops."""
    verdict, reasons, name = check_course_safety(base_url, headers, course_id)
    if verdict not in (ENROLLED, BLUEPRINT_CHILD, ENROLLED_AND_BLUEPRINT_CHILD):
        return None
    who, says = _students(reasons), []
    if who:
        says.append(f"{name} has {who} in it. They'll see changes to published work right away, and "
                    "changes to unpublished work once it's published.")
    if verdict != ENROLLED:
        says.append(f"{'It also' if who else name} gets updates from the Blueprint, so a later update "
                    "could replace what you change.")
    return " ".join(says), "anyway?" if who else "here anyway?"


# One "yes" once answered the dates question and the publishing question beside it (#1178)
PUBLISH_APART = ("Publishing gets a message of its own: ask about it only once every other change is done, never "
                 "beside another question. A yes to anything else isn't a yes to publish.")
_NO_WAY = "The toolkit doesn't make the change in such a course this way."
_IN_PLAN = "The plan's own preview gives the question to ask, once for all its changes."


def _if_unpublished(verdict: str, reasons: list[str], name: str) -> str:
    """The question to ask when the work is unpublished (#1176). The check runs before the tool
    has read the item, so only the AI, which sees the preview, can tell."""
    if not _students(reasons):
        return ""
    says, ending = _what_happens(verdict, reasons, name, True)
    return ("    If the item is unpublished and this change doesn't publish it, ask this instead:\n"
            f"      {says} {ending}\n")


def _preview_note(verdict: str, reasons: list[str], name: str, can_override: bool) -> None:
    says, ending = _what_happens(verdict, reasons, name)
    print(f"⚠️  If this course is changed: {says}", file=sys.stderr)
    if not can_override:
        print(f"    {_NO_WAY}", file=sys.stderr)
        return
    print("    AGENT: to make a change here, first ask the instructor this, with the change in "
          "plain words (such as \"Move the Essay's due date to January 21\") and no option named:\n"
          f"      {says} {ending}\n"
          f"{_if_unpublished(verdict, reasons, name)}"
          "    A plain yes to that question is enough, for that one change in this course: then "
          "add --allow-enrolled to that run. Without it, the toolkit stops the change.\n"
          f"    {PUBLISH_APART}", file=sys.stderr)


def enforce(
    base_url: str, headers: dict, course_id: str,
    mode: str, allow_override: bool | None = None, label: str = "course",
    per_student: bool = False, grading: bool = False, hide_only: bool = False,
) -> None:
    """Run the guard. On unsafe + mode='write' + not allow_override -> exit 2.
    On unsafe + mode='read' -> advisory warning, continue.
    On unsafe + mode='preview' -> the question to ask the instructor, continue (#1164).
    allow_override=None: the tool has no --allow-enrolled, so no message offers it.
    On enrolled-but-unpublished -> advisory, continue (no override needed).
    On guard error -> mode='read': warning, continue; mode='write': exit 2 unless
    allow_override (#535), since a write the guard can't check must not go ahead.

    per_student=True is for an intervention: a write for ONE student (an
    accommodation, marking work Excused, a submission on their behalf, #475). A
    course with students enrolled is that write's normal target, so an enrolled
    course or a Blueprint-child Course Section gets an advisory naming the course,
    not a refusal. The folder and session-scope checks still refuse.

    grading=True is for the grading writers (grades, comments, posting, #967). Every
    grading write goes to a course with students, so an enrolled course, and (by the
    instructor's decision) a Blueprint-child Course Section, gets an advisory naming
    it and its student count, not a refusal: grades and comments stay in that course.
    The folder, reference and session-scope checks still refuse, and so does a check
    that can't reach Canvas, which --allow-enrolled alone overrides.

    hide_only=True is for `blueprint_section_hide.py` alone (#1128): it assigns the Blueprint's
    hidden work to no one in a Course Section. The Blueprint's updates keep that setting (L70),
    so a Course Section, with students or not, gets an advisory. The other checks still refuse."""
    if mode not in ("read", "preview", "write"):
        raise ValueError(f"mode must be 'read', 'preview' or 'write', got {mode!r}")
    preview = mode == "preview"
    in_plan = bool(os.environ.get(_result.LOOK) or os.environ.get(_result.ENV))  # the plan asks, once (#1178)
    can_override = allow_override is not None and not in_plan
    if preview:
        mode = "read"  # it changes nothing; only what it says about the course differs

    if mode == "write" and _read_only_reference_marker():
        print("🔴 canvas_course_guard: REFUSING WRITE — this folder is a read-only "
              "course reference. Make changes in the primary course folder.",
              file=sys.stderr)
        sys.exit(2)

    if opened_above_courses():
        if mode == "write":
            print(f"🔴 canvas_course_guard: REFUSING WRITE — {PARENT_FOLDER_MESSAGE}",
                  file=sys.stderr)
            sys.exit(2)
        print(f"⚠️  canvas_course_guard: {PARENT_FOLDER_MESSAGE}", file=sys.stderr)

    check_session_scope(course_id, mode, label)

    verdict, reasons, name = check_course_safety(base_url, headers, course_id)

    if verdict == SAFE:
        return

    if per_student and verdict != ERROR:
        print(f"ℹ️  canvas_course_guard: {label} {course_id} ('{name}') — "
              f"{'; '.join(reasons)}. An intervention for one student (or one group) is written to the "
              f"course they are enrolled in; proceeding.", file=sys.stderr)
        return

    if hide_only and verdict in (BLUEPRINT_CHILD, ENROLLED_AND_BLUEPRINT_CHILD):
        print(f"ℹ️  canvas_course_guard: {label} {course_id} ('{name}') — {'; '.join(reasons)}. Assigning the "
              "Blueprint's hidden work to no one is kept through its updates; proceeding.", file=sys.stderr)
        return

    if verdict == ERROR:
        why = "; ".join(reasons)
        if mode == "read":
            print(f"⚠️  canvas_course_guard: couldn't check {label} {course_id} — {why}. "
                  "Reading only, so going ahead.", file=sys.stderr)
            return
        if allow_override and not in_plan:  # a plan's yes doesn't cover a course nobody could check
            print(f"⚠️  canvas_course_guard: couldn't check {label} {course_id} — {why}.",
                  file=sys.stderr)
            print("    --allow-enrolled passed — proceeding with write despite the "
                  "missing check.", file=sys.stderr)
            return
        print(f"🔴 canvas_course_guard: couldn't check {label} {course_id} with Canvas, "
              "so nothing was changed.", file=sys.stderr)
        print("    Canvas refused the check: the token or the course ID in this folder's "
              "settings may be wrong." if _refused(why) else
              "    Canvas didn't answer: try again in a few minutes.", file=sys.stderr)
        print("    The check confirms this isn't a course students are using or a Course "
              "Section that gets updates from the Blueprint.", file=sys.stderr)
        print(f"    Canvas said: {why}.", file=sys.stderr)
        if can_override:
            print("    AGENT: a plain yes isn't enough here, because nobody could check the course.",
                  file=sys.stderr)
        sys.exit(2)

    reason_str = "; ".join(reasons)

    if verdict == ENROLLED_UNPUBLISHED:
        print(f"ℹ️  canvas_course_guard: {label} {course_id} ('{name}') — "
              f"{reason_str}. Students cannot see this course yet; proceeding.",
              file=sys.stderr)
        return

    if grading:
        _grading_advisory(verdict, reasons, name, label, course_id)
        return

    header = (f"⚠️  canvas_course_guard: {label} {course_id} ('{name}') "
              f"flagged as {verdict.replace('_', ' ')} — {reason_str}.")
    # Faculty-only is context for a plain ENROLLED verdict. A Blueprint child is a
    # content-propagation risk regardless of who is enrolled, so it keeps the stock text.
    faculty = is_faculty_only() and verdict == ENROLLED
    advice = _FACULTY_AUDIENCE_NOTE if faculty else _SAFE_ALTERNATIVE

    if preview:
        if not in_plan:
            _preview_note(verdict, reasons, name, can_override)
        return
    if mode == "read":
        print(header, file=sys.stderr)
        print(f"    Read-only operation — proceeding with advisory. {advice}",
              file=sys.stderr)
        return

    # mode == "write"
    if allow_override:
        print(header, file=sys.stderr)
        print("    --allow-enrolled passed — proceeding with write despite the flag.",
              file=sys.stderr)
        return

    says, ending = _what_happens(verdict, reasons, name)
    print("🔴 The toolkit stopped this, not Canvas. "
          f"{'This change was not made' if in_plan else 'Nothing was changed'}. "
          f"{says.replace('so they\'ll see this', 'so they\'d see the change')}", file=sys.stderr)
    print(f"    Course: {label} {course_id}. If that isn't the course they meant, its ID in this "
          f"folder's settings is wrong. {advice}", file=sys.stderr)
    if can_override:
        print("    AGENT: ask the instructor this, with the change in plain words and no option named:\n"
              f"      {says} {ending}\n"
              f"{_if_unpublished(verdict, reasons, name)}"
              "    Only after a plain yes to that question: run this one change again with "
              f"--allow-enrolled.\n    {PUBLISH_APART}", file=sys.stderr)
    else:
        print(f"    {_IN_PLAN if in_plan else _NO_WAY}", file=sys.stderr)
    sys.exit(2)

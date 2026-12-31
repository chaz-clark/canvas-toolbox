#!/usr/bin/env python3
"""
Push finalized grades + comments to Canvas — LOCAL only, behind required review gate.

Part of the canvas-toolbox generic grader skill (v0.1). See:
  - lib/agents/canvas_grader.md (operator-facing pipeline guide)
  - lib/agents/knowledge/grader_knowledge.md §10 (push gate, idempotency, canvas_course_guard)

WHAT IT DOES
  Reads the LOCAL review sheet (.review.csv from grader_reidentify.py) and the
  per-student feedback files; resolves Canvas user_id by matching the original
  filename's embedded numeric IDs against the submissions API; writes
  `posted_grade` (+ optional `comment[text_comment]`) via PUT to
  /api/v1/courses/:id/assignments/:aid/submissions/:user_id.

  RUBRIC MARKS (#666): on an assignment that grades from its rubric in Canvas (and
  whose RUBRIC.md is that rubric), each grade sent is the sum of the student's rubric
  marks in feedback/_marks.csv, so a mark changed in review changes it. The run stops,
  sending nothing, on [rubric_marks_missing] (a student with no marks),
  [rubric_marks_differ] (a grade typed in the review sheet that isn't the sum) or
  [rubric_marks_invalid] (marks that don't fit RUBRIC.md). A held placeholder such as
  "(held)" stays held.
  The marks go to Canvas with the grade (#667): each criterion's points and its
  rating (points only on a criterion whose points are a range), no per-criterion
  comments, matched to the Canvas rubric by name; [rubric_marks_unmatched] stops the
  run when a criterion or rating isn't named as in Canvas. The preview lists each
  student's marks, and after the update they are read back from Canvas with the grade
  (Canvas sets the grade from the rubric, so marks that landed partly change it); marks
  or a grade that aren't the ones sent (Not done) or couldn't be read back (Unsure) are named and the
  run exits 2. Not with a held grade. A rubric already filled in Canvas counts as an
  existing grade (left alone; --regrade replaces one filled in with no grade). On a
  shared group grade Canvas fills the whole group's rubric from the representative's,
  as it does the grade. A member's own grade typed in the review sheet is refused
  there (#677): Canvas would give it to the whole group.

  FERPA: pushing instructor → Canvas is the authorized owner writing to the system
  of record — NOT disclosure to a third party — so it's allowed in the LOCAL zone.
  No student name is fetched or printed; console shows keys + grades + comment
  previews only. Identity resolution is local via the numeric IDs in
  Canvas-format filenames.

GUARDRAILS (no override on the first three)
  1. --mark-reviewed REQUIRED before --update. Marker auto-invalidates if any
     comment file mtime > marker mtime (you can't approve a state and then
     mutate it). **HG-5 chat-approval (#264)** — on the AI-drafted (LLM-comment)
     path, --yes IS honored (no terminal keystroke — that dead-ended non-technical
     faculty at a shell). The human gate moved UP to the grade_guardian PreToolUse
     hook, which forces an 'ask' permission prompt on the --update write: the
     instructor's in-chat click is the attestation. A deprecated disclosure tag in
     any comment file refuses the push (override: --allow-bad-disclosure-tags).
  2. canvas_course_guard checks the course before any write. A course with
     students, Blueprint-child Course Sections included, is the normal target
     for grades (#967); a course outside this folder is refused.
  3. Per-assignment idempotency. Keys already in the .push_log.md scoped to
     THIS assignment ID are skipped; --force overrides. Multi-output flows
     (one submission → N grades → N Canvas items) don't shadow each other.
  4. Test Student first (operator-explicit). Run with --test-user <id> before
     the real batch.
  5. **Issue #61** — push surface excludes Canvas's Test Student + inactive/
     withdrawn/completed/rejected enrollments by default. Excluded user_ids
     are printed before the plan. `--include-inactive` reverts to the
     unfiltered behavior for the rare intentional case.
  6. **Issue #62** — pre-push comment-collision guard. For each pushable
     row that ships a comment, peek at existing `submission_comments`
     through the FERPA-safe deid layer (#65) and warn on non-self
     comments within `--collision-window-days` (default 14). Operator
     must type `collisions` to ack OR pass `--allow-collisions`.
     `--skip-if-student-replied` drops rows where the latest comment is
     from the student. `--grade-only` / `--no-collision-check` opt out.
  7. **Issue #63** — availability awareness. Pre-fetch
     `/assignments/:aid` for `lock_at`/`unlock_at`; if the assignment is
     locked AND a pushable comment contains resubmit-style language
     (resubmit/redo/new template/wrong file/...), surface a warning.
     Operator types `locked` to ack OR passes `--allow-locked-resubmit`.
     `--no-lock-check` / `--grade-only` opt out.

RETRACT MODE (issue #63)
  Every comment sent records `- <KEY>: comment <ID> updated on assignment
  <AID>` to `.push_log.md` (`pushed to assignment` before 2.12.4; both are
  read). `--retract` reads that ledger for THIS
  assignment, optionally scoped via `--retract-keys K1,K2,...`, and
  DELETEs each comment via /comments/:id. Idempotent: a `- KEY: comment
  ID retracted from assignment AID` line is appended on success, and
  subsequent retract runs skip the already-retracted entries.

  Dry-run by default (same as the push path):
    uv run python lib/tools/grader_push.py --challenge-dir grading/kc1 \\
      --assignment-id 12345 --retract --retract-keys KC1-A1B2C3,KC1-DEF456

  Real retract (--update is the verb; --mark-reviewed is NOT required —
  retract is a corrective action, not a fresh review surface):
    uv run python lib/tools/grader_push.py --challenge-dir grading/kc1 \\
      --assignment-id 12345 --retract --retract-keys KC1-A1B2C3 \\
      --update

MULTI-OUTPUT SUPPORT
  --grade-only suppresses the comment (e.g. the consequential grade in a two-
  output flow where the completion grade carries the comment).
  --comments-only is the mirror image: post comments with NO grade change — add
  or FIX feedback on ALREADY-GRADED work (grade now, comment later; or replace a
  wrong comment). It bypasses the regrade gate (no re-grade is happening) and
  replaces the toolkit's earlier comment for the same key on the same attempt, so
  re-runs never stack. A comment on an earlier attempt is kept (#654): a --regrade
  adds the new attempt's comment beside it.
  --roster-csv <user_id,comment> posts comment-only BY user_id — the way to reach
  a NON-SUBMITTER (0 / no submission), whose empty submission object still takes a
  comment even though the file-keyed push can't see them.
  --default-comment <text> posts a fixed comment when a feedback file lacks a
  `## Comment to student` block (e.g. "See Mid Review for detailed feedback").

USAGE
  # 1. Validate path on the Test Student
  uv run python lib/tools/grader_push.py --challenge-dir grading/kc1 \\
    --assignment-id 12345 --test-user <test-student-uid>

  # 2. Mark the cohort reviewed (after eyeballing per-student files)
  uv run python lib/tools/grader_push.py --challenge-dir grading/kc1 \\
    --assignment-id 12345 --mark-reviewed

  # 3. Dry-run (always run this first; shows the plan)
  uv run python lib/tools/grader_push.py --challenge-dir grading/kc1 \\
    --assignment-id 12345

  # 4. Update grades in Canvas
  uv run python lib/tools/grader_push.py --challenge-dir grading/kc1 \\
    --assignment-id 12345 --update

GENERALIZED FROM: ds460-master/grading/push_grades.py
(commits 754c966..91a5113 + 8f7814b — round-1 and round-2 additions).
"""
from __future__ import annotations

import argparse

try:
    from _env_loader import force_utf8_console
except ImportError:
    def force_utf8_console() -> None:
        pass  # No-op if _env_loader not available
import csv
import json
import math
import os
import re
import sys
import time
from pathlib import Path
from _challenge_dir_guard import resolve_challenge_dir  # issue #44 FERPA guard
from _disclosure_tags import (
    DEFAULT_DISCLOSURE,
    DISCLOSURE_TAGS,
    INSTRUCTOR_WROTE,
    NOT_OWN_WORDS,
    OWN_WORDS_CHOICES,
    has_tag,
    shown,
)
from _typed_answer import typed_answer

import requests
from typing import Any, cast

from _update_flag import add_update_flag, note_old_flag  # --update / --push (#493)
import _json_report as _out  # --json: one JSON answer for programs (#1057)
import _canvas_retry as _cr  # retry through a dropped connection; never send a comment twice (#445, #605)
from _rubric_match import (  # by criterion name (#665)
    rubric_md_mismatches, rubric_grading_gaps, rubric_ratings, RUBRIC_GAPS_HEAD, RUBRIC_GAPS_FIX)
import _rubric_marks as rmarks  # each grade is the sum of its rubric marks (#666)
from _comment_block import (  # one reader for review and update (#681)
    comment_block, heading_in_code_note, headings_in_code,
    sections_after, unclosed_fence, unclosed_note)

try:
    from __toolbox_version__ import __version__
except ImportError:
    __version__ = "0.0.0+unknown"

from canvas_course_guard import enforce as guard_enforce

try:
    from _env_loader import load_env
    load_env()
except ImportError:
    pass

# --json: what a program is told, beyond the reasons every tool shares (#1057).
_REASONS = {
    "group_member": "The group shares one grade: this student gets what is sent to the member the group was graded on.",
    "group_not_sent": "The group shares one grade, and no grade is being sent for the member it was graded on.",
    "no_row": "They submitted and have no grade in Canvas, but aren't in the review sheet.",
    "already_sent": "This was sent in an earlier run, so nothing was sent now.",
    "already_graded": "Canvas already has a grade for this submission, so it was left alone.",
    "no_match": "No current student's submission in Canvas matches this row.",
    "no_grade": "The review sheet has no grade for this row.",
    "no_comment": "There is no comment to send.",
    "comment_unclosed": "A code block in the comment isn't closed.",
    "student_replied": "The latest comment is from the student, so this was left out.",
    "grade_held": "The grade is on hold: only the comment is sent.",
    "not_a_grade": "The review sheet has a placeholder, not a grade.",
    "grade_invalid": "The grade doesn't fit how the assignment is graded in Canvas.",
    "assignment_not_graded": "This assignment isn't graded in Canvas.",
    "outside_points": "The grade is outside the assignment's points in Canvas.",
    "would_lower": "This would lower the grade in Canvas.",
    "grade_cannot_compare": "The grade in Canvas and the new one can't be compared, so it was left alone.",
    "marks_not_confirmed": "The grade went in, but the rubric marks couldn't be confirmed. Check the rubric in SpeedGrader.",
    "marks_differ": "The grade was sent, but the grade or rubric marks in Canvas aren't the ones sent. Check it in SpeedGrader.",
    # warnings: about a change that is still sent
    "recent_comment": "Someone else commented on this submission recently.",
    "locked_resubmit": "The comment asks for a resubmission, but the assignment is locked.",
    "already_posted": "This submission is already posted, so the student sees the change at once.",
    "earlier_comment_removed": "The toolkit's earlier comment was deleted, to be replaced by this one.",
    "earlier_comment_unsure": "The toolkit's earlier comment may have been deleted. Check it in SpeedGrader.",
    # notices: about the whole run
    "group_members": "The group shares one grade: Canvas gives it, and the comment, to every member. Only the member the group was graded on is listed.",
    "grades_hidden": "The grades are in Canvas but not posted, so students can't see them yet.",
    "posting_unknown": "Canvas couldn't be read to tell whether students can see the grades.",
    "not_posted": "Posting the grades to students couldn't be confirmed. Check the Gradebook.",
    "still_submitted": "Canvas still shows some of these submissions as needing grading.",
    "still_manual": "No grade or comment was sent, but the assignment was left on manual posting.",
    # why nothing was sent
    "options_conflict": "Two of the options can't be used together.",
    "folder_not_found": "The grading folder wasn't found.",
    "prefix_unclear": "It isn't clear which comment files belong to this assignment.",
    "settings_missing": "The Canvas address, token or course isn't set up in this folder.",
    "assignment_missing": "No assignment was named.",
    "course_refused": "The course check refused this course.",
    "hold_failed": "The grades couldn't be held for review.",
    "review_sheet_missing": "The review sheet wasn't found.",
    "comments_file_unusable": "The file of comments wasn't found or has no usable rows.",
    "group_member_grade": "The group shares one grade, but a member has their own in the review sheet.",
    "group_setting_changed": "How this assignment grades groups changed in Canvas since the submissions were brought in.",
    "points_differ": "The points in the course folder and in Canvas don't match.",
    "rubric_incomplete": "The rubric in the grading folder can't be used for these grades.",
    "rubric_marks_differ": "Some rubric marks are missing or don't fit the grades.",
    "no_submission_column": "This assignment takes no submissions, so another tool updates its grades.",
    "nothing_ready": "No row is ready to send.",
    "review_needed": "The grades and comments need the instructor's review first.",
    "old_disclosure_tag": "A comment carries an outdated AI disclosure line.",
    "warnings_not_accepted": "The warnings weren't accepted, so the run stopped.",
    "not_confirmed_by_person": "The update wasn't confirmed.",
}

NUM_RE = re.compile(r"\d+")
_TIMEOUT = 30


def _req(method: str, url: str, **kwargs):
    """Every Canvas call goes through the shared retry rules (#445, #605): reads,
    updates and deletes retry through a dropped connection or a busy answer; a write
    passed safe_to_repeat=False raises _cr.UnsureWrite instead of being sent again."""
    return _cr.request(method, url, client=requests, **kwargs)


def require_typed_confirmation(prompt: str, expected: str) -> bool:
    """Human-attestation gate for a LIVE Canvas write. Returns True only when a
    human, at an interactive terminal, types `expected`.

    Refuses piped/redirected stdin. The HG-5 gate (#207) already refuses --yes so a
    human must type the word — but `input()` reads whatever is on stdin, so
    `echo push | grader_push … --push` satisfied it with NO human, defeating the
    whole point: the typed word attests the instructor is present, and a pipe is not
    a person (#241). `sys.stdin.isatty()` is False for a pipe/redirect/heredoc → the
    confirmation is being fed by a script (or an agent) → refuse. A real terminal →
    accept the typed word.

    This is the backstop for every confirmation below it in the flow: even a
    multi-line pipe (`printf 'locked\\ncollisions\\npush\\n' | …`) that satisfies the
    earlier acknowledgments dies here, because the final push gate demands a TTY.
    """
    if not sys.stdin.isatty():
        print(
            f"\n⛔ '{expected}' confirmation must be typed at an interactive terminal — "
            f"piped/redirected input (e.g. `echo {expected} | …`) is refused (HG-5, #241).\n"
            "   The typed word attests the instructor is present for the write; a pipe "
            "is not a person. Run the command yourself in a terminal and type it at the "
            "prompt — do not feed it on stdin.",
            file=sys.stderr,
        )
        return False
    return input(prompt).strip().lower() == expected


def _env_canvas() -> tuple[str, str, str]:
    tok = os.environ.get("CANVAS_API_TOKEN", "")
    cid = os.environ.get("CANVAS_COURSE_ID", "")
    base = os.environ.get("CANVAS_BASE_URL", "").rstrip("/")
    if base and not base.startswith("http"):
        base = "https://" + base
    return tok, cid, base


def comment_for(feedback_file: str) -> str:
    """Read the `## Comment to student` block from a per-student feedback file.

    The block ends at the next `##` or `#` heading (`###` stays in it), read by the
    same function grader_consensus uses for the review document (#681): it used to
    run to the end of the file, so a `## Grader notes` section after the comment
    reached the student while the instructor reviewed the comment without it.
    Headings inside a fenced code block don't end it."""
    p = Path(feedback_file)
    if not p.exists():
        return ""
    return comment_block(p.read_text(encoding="utf-8"))


_EMPTY_COMMENT_HINT = ("the comment is empty: its text is under a later heading. Use ### for "
                       "sections inside the comment (#681).")


def sections_after_comment(feedback_file: str) -> list[str]:
    """The `##`/`#` headings after the comment block: sections that are not sent to
    the student, named in the preview so a misplaced comment shows up (#681)."""
    p = Path(feedback_file)
    if not feedback_file or not p.exists():
        return []
    return sections_after(p.read_text(encoding="utf-8"))


def unclosed_fence_note(feedback_file: str) -> str:
    """Why a comment isn't sent when a code block in it is never closed, naming
    the sections it would have run into; '' otherwise (#727)."""
    p = Path(feedback_file)
    if not feedback_file or not p.exists():
        return ""
    swallowed = unclosed_fence(p.read_text(encoding="utf-8"))
    if not swallowed:
        return ""
    return f"not sent: {unclosed_note(swallowed)}"


def heading_in_code_warning(feedback_file: str) -> str:
    """A check-before-sending line when a code block in the comment holds a `##`
    line that looks like a section heading (#745); '' otherwise."""
    p = Path(feedback_file)
    if not feedback_file or not p.exists():
        return ""
    lines = headings_in_code(p.read_text(encoding="utf-8"))
    return heading_in_code_note(lines) if lines else ""


def row_comment(feedback_file: str, kind: str, default: str = "") -> str:
    """The comment for one row, disclosure tag added. None at all when a code block
    in it is never closed (#727): the default comment doesn't stand in, so the row
    is skipped and the instructor fixes the file and runs again."""
    if unclosed_fence_note(feedback_file):
        return ""
    return append_disclosure_tag(comment_for(feedback_file), kind) or default


def resolve_feedback_file(challenge: Path, feedback_file: str) -> str:
    """Resolve a `.review.csv` feedback_file path against the challenge dir (#228).

    Paths in `.review.csv` are challenge-relative (e.g. `feedback/KC2-ABC.md`), but
    `comment_for` / `extract_hold_token` do a bare `Path()` that resolves against CWD.
    Run from the repo root with `--challenge-dir grading/kc2`, that looked in
    `<root>/feedback/...`, found nothing, and returned an empty comment — so EVERY
    comment came back blank and only grades pushed (silent). The fix (9c0c906)
    prefixes the challenge dir; this consolidates the three call sites into one
    tested helper and adds passthrough for absolute paths and paths that already
    exist as-is (run from inside the challenge dir), so it never double-prefixes.
    """
    if not feedback_file:
        return feedback_file
    p = Path(feedback_file)
    if p.is_absolute() or p.exists():
        return feedback_file
    return str(challenge / feedback_file)


def is_already_graded(submission: dict) -> bool:
    """True if Canvas has ALREADY graded this submission (`graded_at` is set, or its
    rubric is filled in: #667, a filled rubric counts as an existing grade).

    The Andon trigger: Canvas APPENDS comments (never replaces), so pushing to an
    already-graded submission on a re-run stacks a second grader comment — 4
    comments/student were observed in the field. `graded_at` is the honest signal
    that this is not a first-time grade.
    """
    return bool(submission) and (submission.get("graded_at") is not None
                                 or bool(submission.get("rubric_assessment")))


def _parse_canvas_ts(ts):
    """Parse a Canvas ISO-8601 timestamp to a datetime, or None. Handles the `Z`
    suffix and mixed precision (fractional seconds), so comparisons are robust
    rather than relying on lexicographic string order."""
    if not ts:
        return None
    from datetime import datetime
    try:
        return datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return None


def classify_submission_state(submission: dict) -> str:
    """`ungraded` | `graded_current` | `resubmitted` | `rubric_filled` — from Canvas's
    own timestamps (`rubric_filled`: its rubric is filled in, with no grade; #667).

    `resubmitted` = graded, then a NEWER submission (`submitted_at > graded_at`):
    the ONLY state `--regrade` acts on ("never re-grade unless a late resubmission").
    This is the SINGLE definition of "resubmission" — grader_fetch_resubmissions.py's
    detector imports it too, so what the report flags is exactly what --regrade acts on.
    """
    if not is_already_graded(submission):
        return "ungraded"
    if submission.get("graded_at") is None:
        return "rubric_filled"  # #667: rubric filled in Canvas, no grade yet
    ga = _parse_canvas_ts(submission.get("graded_at"))
    sa = _parse_canvas_ts(submission.get("submitted_at"))
    if sa and ga and sa > ga:
        return "resubmitted"
    return "graded_current"


def regrade_gate(state: str, regrade: bool) -> tuple:
    """Duplicate-comment Andon + resubmission-only re-grade. Returns (allowed, reason).

    - `ungraded` -> allowed (first-time grade, the normal path).
    - graded, no `--regrade` -> REFUSED, so a re-run can never stack a 2nd comment.
    - `--regrade` + `resubmitted` -> allowed (the only re-grade path).
    - `--regrade` + `graded_current` -> REFUSED: already graded, no new submission —
      nothing to re-grade. Keeps re-grading tied to an actual resubmission.
    """
    if state == "ungraded":
        return True, ""
    if not regrade:
        if state == "rubric_filled":
            return False, ("its rubric is already filled in Canvas — pass --regrade to replace it "
                           "(default won't re-comment)")
        return False, "already graded — pass --regrade for resubmissions (default won't re-comment)"
    if state in ("resubmitted", "rubric_filled"):
        return True, ""  # rubric_filled: someone filled in the rubric with no grade (#667)
    return False, "already graded, no new submission — nothing to re-grade (--regrade is resubmission-only)"


def comments_to_supersede(ledger: list, pushable_keys) -> list:
    """Prior grader comments to delete before re-posting (--regrade supersede-not-
    stack). `ledger` = [(key, comment_id)] from `_read_comment_ledger`; return only
    entries whose key is being re-pushed now, so each resubmission ends with ONE
    fresh comment instead of a stacked pile.
    """
    keys = set(pushable_keys)
    return [(k, c) for (k, c) in ledger if k in keys]


def _attempt(value):
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _on_current_attempt(comment: dict, sub: dict) -> bool | None:
    """Whether a comment is on the submission's current attempt; None when it can't
    be told. Canvas records a comment's attempt only for some ways of commenting:
    comments sent through the API (as the toolkit sends them) come back with none, even
    on attempt 2 (seen on a local Canvas, #654). Then time decides: a comment made
    before the current attempt was turned in belongs to an earlier attempt."""
    old, now = _attempt(comment.get("attempt")), _attempt(sub.get("attempt"))
    if old is not None and now is not None:
        return old == now
    if not sub.get("submitted_at"):
        return True  # nothing turned in yet: the comment and the new one share that state
    made, turned_in = _parse_canvas_ts(comment.get("created_at")), _parse_canvas_ts(sub.get("submitted_at"))
    if made is None or turned_in is None:
        return None
    return made > turned_in  # a tie keeps the comment: a second one beats a lost one


def split_by_attempt(to_replace: list, uid_by_key: dict, subs_by_uid: dict | None):
    """Of the logged comments a run would replace, which are on the attempt the new
    comment goes on, and which are on an earlier one (#654). Returns (replace, keep):
    replace = [(key, comment_id)]; keep = [(key, comment_id, earlier: bool)], where
    earlier is False when it couldn't be told (kept to be safe).

    A regrade of attempt 2 keeps the comment on attempt 1; a comments-only update sent
    again on the same attempt still replaces (no stacking). `subs_by_uid` is
    {user_id: submission with submission_comments}, or None when Canvas couldn't be
    read: then nothing is replaced, since a second comment is better than a lost one.
    A logged comment Canvas no longer has is in neither list. Reads only each
    comment's id, attempt and time; nothing from it is printed."""
    if subs_by_uid is None:
        return [], [(k, c, False) for (k, c) in to_replace]
    replace, keep = [], []
    for key, comment_id in to_replace:
        uid = uid_by_key.get(key)
        sub = subs_by_uid.get(int(uid)) if uid is not None else None
        if sub is None:
            keep.append((key, comment_id, False))
            continue
        found = next((c for c in sub.get("submission_comments") or []
                      if str(c.get("id")) == str(comment_id)), None)
        if found is None:
            continue
        current = _on_current_attempt(found, sub)
        if current:
            replace.append((key, comment_id))
        else:
            keep.append((key, comment_id, current is False))
    return replace, keep


# Transparency disclosure (default, no opt-out): every AI-drafted feedback
# comment carries this tag so a student always knows the words were drafted by
# AI and reviewed by their instructor — never passed off as solely the
# instructor's own. Applied at send-time to the AI-drafted comment only; a
# manual default_comment (not AI-drafted) is left alone by callers.
# Vetted provenance tags, chosen per push by --disclosure (or $CANVAS_DISCLOSURE_
# DEFAULT). The tag should be HONEST about what actually produced the grade vs the
# comment: with the hybrid grader a deterministic script computes the grade and the
# AI only drafts the comment, so a flat "AI drafted" overstates the AI's role in the
# grade. Edit these strings in one place; they're student-facing.
# The tags themselves are in _disclosure_tags.py, which the safety hook reads too (#1163).
# Back-compat: modules/tests that import the single canonical tag still work.
DISCLOSURE_TAG = DISCLOSURE_TAGS[DEFAULT_DISCLOSURE]
_ALL_DISCLOSURE_TAGS = tuple(DISCLOSURE_TAGS.values())


def resolve_disclosure_kind(arg: str | None) -> str:
    """Pick the disclosure tag: explicit --disclosure wins, else
    $CANVAS_DISCLOSURE_DEFAULT (so a hybrid-heavy course sets it once in .env),
    else the built-in default. An unknown name falls back to the default rather
    than crashing a push — the printed banner shows what was actually used."""
    if arg == INSTRUCTOR_WROTE:  # on this run only, never from the course's setting (#1163)
        return arg
    kind = (arg or os.environ.get("CANVAS_DISCLOSURE_DEFAULT") or DEFAULT_DISCLOSURE)
    kind = kind.strip().lower()
    return kind if kind in DISCLOSURE_TAGS else DEFAULT_DISCLOSURE


def append_disclosure_tag(comment: str, kind: str = DEFAULT_DISCLOSURE) -> str:
    """Append the disclosure tag named `kind` to an AI/script-drafted comment.
    Empty -> unchanged (never invents a tag-only comment). Idempotent AND
    non-stacking: if the comment already ends with ANY vetted tag it's left as-is,
    so a re-push — or switching graders between runs — never doubles the tag. The
    instructor's own words (INSTRUCTOR_WROTE) get none."""
    if kind == INSTRUCTOR_WROTE or not comment or not comment.strip():
        return comment
    tag = DISCLOSURE_TAGS.get(kind, DISCLOSURE_TAGS[DEFAULT_DISCLOSURE])
    stripped = comment.rstrip()
    if any(stripped.endswith(t) for t in _ALL_DISCLOSURE_TAGS):
        return comment
    return f"{stripped}\n\n{tag}"


def strip_disclosure_tag(comment: str) -> str:
    """The comment without a trailing vetted disclosure tag (whichever kind), so the
    same words sent with an instructor tag and a TA tag compare equal (#453)."""
    text = (comment or "").rstrip()
    for t in _ALL_DISCLOSURE_TAGS:
        if text.endswith(t):
            return text[: -len(t)].rstrip()
    return text


# Deprecated disclosure-tag formats that predate the canonical DISCLOSURE_TAG.
# A feedback file carrying one of these was drafted/edited under an older
# convention; because it doesn't end with the canonical tag, append_disclosure_tag
# would STACK the canonical tag on top of the stale one at send-time — two tags in
# one comment. So the push is refused until the operator fixes it (issue #207).
DEPRECATED_DISCLOSURE_TAGS = (
    "_🤖 AI-drafted feedback, instructor-reviewed_",
    "🤖 AI-drafted feedback, instructor-reviewed",
    "_AI drafted, instructor reviewed_",          # underscore-wrapped canonical
    "🤖 Generated with Claude Code",
    "AI-generated feedback",
)


def find_deprecated_disclosure_tags(comment_files: list) -> list:
    """Issue #207: scan per-student comment files for deprecated disclosure-tag
    formats. Returns [(filename, deprecated_tag), ...] — empty if all are clean.

    The canonical tag is DISCLOSURE_TAG, appended automatically at send-time. A
    file carrying an older format would get the canonical tag stacked on top of
    the stale one, so the push refuses (override: --allow-bad-disclosure-tags)
    until the operator removes it. Files with only the canonical tag pass.
    """
    violations: list = []
    for fb in comment_files:
        p = Path(fb)
        try:
            content = p.read_text(encoding="utf-8")
        except OSError:
            continue
        for dep in DEPRECATED_DISCLOSURE_TAGS:
            if dep in content:
                violations.append((p.name, dep))
                break
    return violations


def resolve_prefix(arg: str | None, challenge_name: str, fbdir: Path) -> tuple:
    """The key prefix of this run's comment files: (prefix, message, stop) (#589).

    Each comment file is `feedback/<key>.md`, key = `<PREFIX>-<hash>`. The default
    prefix (the folder name, uppercased) can miss them: a folder named `S5_fa26`
    gives `S5-FA26` while the keys say `S5`, or the keys were made with a short
    `--prefix` (#596). Missing them is never harmless: the run is then treated as
    value-only, so the instructor confirms a review of grades alone, the
    consensus check is skipped, and edits to the comments don't re-lock the
    review, while the review sheet still sends those comments.

    So: no comment files, or some matching, keeps the prefix. Otherwise one shared
    prefix is used (with a note saying so); more than one, or a `--prefix` that
    matches none, stops the run naming what's there."""
    want = arg or challenge_name.upper().replace("_", "-")
    # A key ends in a hash (or, from older runs, a number): `all-comments.md` isn't one.
    found = sorted({f.stem.rsplit("-", 1)[0] for f in fbdir.glob("*-*.md")
                    if not f.name.startswith("_")
                    and re.fullmatch(r"[0-9A-Fa-f]{4,}", f.stem.rsplit("-", 1)[1])})
    if not found or any(fbdir.glob(f"{want}-*.md")):
        return want, None, False
    named = ", ".join(f"{x}-…" for x in found)
    if not arg and len(found) == 1:
        return found[0], (f"Comment files in {fbdir.name}/ are named {found[0]}-…, not "
                          f"{want}-…; using those (--prefix chooses another)."), False
    return want, (f"\n⛔ No comment files in {fbdir.name}/ are named {want}-…, but some are "
                  f"named {named}. Without the right prefix this run would be treated as value-only "
                  f"(grades with no comments) and its comments would skip review. Pass --prefix "
                  f"with the one this run sends (e.g. --prefix {found[0]}); a file there that "
                  f"isn't a comment can be moved out of {fbdir.name}/. "
                  f"Nothing was marked or changed."), True


def push_precheck(challenge: Path, fbdir: Path, prefix: str, reviewed: Path,
                  challenge_dir_arg: str) -> tuple:
    """Issue #213 (Fix 2): the required review gate as one testable checkpoint.

    cmd_push calls this before any Canvas write — defense in depth. The
    grade_guardian PreToolUse hook keeps an agent *in* grader_push.py; this keeps
    grader_push.py from pushing an un-reviewed or stale state. Returns
    (blockers, warnings), each a ready-to-print message; a non-empty `blockers`
    means refuse the push.
    """
    blockers: list = []
    warnings: list = []
    comment_files = list(fbdir.glob(f"{prefix}-*.md"))

    # 1. .reviewed marker must exist — the human attested review (#46).
    if not reviewed.exists():
        review_csvs = sorted(challenge.glob(".review*.csv"))
        if comment_files:
            surface = (f"   Review {fbdir}/_all_comments.md and the per-student "
                       f"{prefix}-*.md justifications,")
        elif review_csvs:
            surface = (f"   Review the .review*.csv files in {challenge}/ + "
                       f"{fbdir.name}/_gradebook_actuals.csv (value-only / human-graded path),")
        else:
            surface = (f"   Produce a review surface first (per-student {prefix}-*.md OR "
                       f".review*.csv), then review it,")
        blockers.append(
            "\n⛔ Review required before updating grades in Canvas.\n" + surface +
            "\n   then run:  uv run python lib/tools/grader_push.py --challenge-dir "
            f"{challenge_dir_arg} --mark-reviewed")
        return blockers, warnings  # staleness/consensus need .reviewed to exist

    # 2. .reviewed must not be stale — any review-surface edit after it re-locks (#46).
    rmt = reviewed.stat().st_mtime
    watch = (
        list(fbdir.glob(f"{prefix}-*.md"))
        + [fbdir / "_all_comments.md"]
        + list(challenge.glob(".review*.csv"))
        + [fbdir / "_gradebook_actuals.csv"]
        + [fbdir / "_marks.csv"]                     # rubric marks (#666)
    )
    stale = [p.name for p in watch if p.exists() and p.stat().st_mtime > rmt]
    if stale:
        blockers.append(
            f"\n⛔ {len(stale)} review-surface file(s) changed since you marked reviewed "
            f"(e.g. {stale[0]}). Re-review, then re-run --mark-reviewed.")

    # 3. Consensus presence (warning): AI-drafted work should carry _consensus.csv
    #    (#95 gates this at --mark-reviewed; surfaced here for visibility on
    #    --allow-single-pass runs).
    if comment_files and not (fbdir / "_consensus.csv").exists():
        warnings.append("No feedback/_consensus.csv — was this single-pass graded?")

    return blockers, warnings


# Issue #72: HOLD_<DIMENSION> grade-hold pattern (lifted from itm327's
# build_mid_letter_comments + push_mid_letter). When a per-student
# feedback file's top-of-file heading carries a trailing `· HOLD_<TOKEN>`
# marker, the push posts the qualitative comment but WITHHOLDS the grade
# write — the band may shift once the student replies with the missing
# self-reported value. Operator clears the marker (edit the heading) +
# re-runs to release the grade.
_HOLD_HEADING_RE = re.compile(
    r"^#+\s+.*?·\s*(HOLD_[A-Z][A-Z0-9_]*)\s*$",
    re.MULTILINE,
)


def extract_hold_token(feedback_file: str) -> str | None:
    """Return the first `HOLD_<DIMENSION>` token found in a top-of-file
    heading line (e.g. `# KC1-A1B2C3 · 4 · UPDATES · HOLD_HOURS`), or None
    if no hold is staged. Issue #72."""
    p = Path(feedback_file)
    if not feedback_file or not p.exists():
        return None
    # Only scan the first ~3 heading lines — the hold marker is at the top.
    head_lines: list[str] = []
    with p.open(encoding="utf-8") as f:
        for ln in f:
            if ln.strip().startswith("#"):
                head_lines.append(ln)
                if len(head_lines) >= 3:
                    break
    if not head_lines:
        return None
    m = _HOLD_HEADING_RE.search("\n".join(head_lines))
    return m.group(1) if m else None


# Issue #96: letter-grade ranking for the regression check. Standard US scale
# F → A+, no F+/F-/D+? edge cases. Most schools (and Canvas's letter_grade
# grading_type) use these 13 distinct strings; pull-back order is enforced via
# the integer rank. Two-character strings ("A-", "B+") are checked BEFORE
# single-character strings so "A-" doesn't get split as "A" + extra. The map
# is case-insensitive at lookup time.
# A bare number ("2.5") or percent ("62.5%") as Canvas accepts it for posted_grade.
_NUMERIC_GRADE_RE = re.compile(r"[+-]?(?:\d+\.?\d*|\.\d+)%?")

_LETTER_GRADE_RANK: dict[str, int] = {
    "F":  0,
    "D-": 1, "D": 2, "D+": 3,
    "C-": 4, "C": 5, "C+": 6,
    "B-": 7, "B": 8, "B+": 9,
    "A-": 10, "A": 11, "A+": 12,
}

# Pass/fail strings Canvas returns for the `pass_fail` grading_type. "C" /
# "I" / "P" / "F" single-char aliases are NOT included here — those collide
# with letter grades. Canvas's actual API returns the spelled-out forms.
_PASS_FAIL_RANK: dict[str, int] = {
    "incomplete": 0,
    "complete":   1,
}


def normalize_grade(value: object) -> tuple[str, float | None]:
    """Issue #96: classify a grade value for regression comparison.

    Returns one of:
      ('empty',   None)  — None, "", "-", "EX" (excused; treated as empty for
                            comparison so a first grade isn't blocked, but
                            callers should still surface excused → graded
                            transitions explicitly).
      ('numeric', float) — int, float, or numeric string (incl. "92%" / "3.5").
      ('letter',  int)   — recognized letter grade (case-insensitive); rank is
                            integer 0–12 per _LETTER_GRADE_RANK.
      ('pass_fail', int) — "complete" / "incomplete" (case-insensitive); rank
                            0 or 1.
      ('unknown', None)  — anything else (e.g. a custom rubric tag, a partial
                            string). Callers MUST halt on this rather than
                            silently allow — a grade we can't classify is a
                            grade we can't direction-check.

    The rank is the second tuple element for the three orderable classes;
    higher rank = better grade. For mixed-class comparison (e.g. existing is
    letter, new is numeric) the caller should treat the comparison as
    'mismatch' and halt regardless of rank.
    """
    if value is None:
        return "empty", None
    s = str(value).strip()
    if s == "" or s == "-" or s.upper() == "EX":
        return "empty", None
    # Numeric (incl. "92%" with trailing percent)
    try:
        cleaned = s.rstrip("%").strip()
        n = float(cleaned)
        return "numeric", n
    except (TypeError, ValueError):
        pass
    # Letter grade — uppercase normalization
    upper = s.upper()
    if upper in _LETTER_GRADE_RANK:
        return "letter", float(_LETTER_GRADE_RANK[upper])
    # Pass/fail — lowercase normalization
    lower = s.lower()
    if lower in _PASS_FAIL_RANK:
        return "pass_fail", float(_PASS_FAIL_RANK[lower])
    return "unknown", None


def regression_check(existing: object, new: object) -> str:
    """Issue #96: compare a new grade against the student's current Canvas
    grade. Returns one of:

      'first_fill' — existing is empty (None / "" / "-" / "EX"); pushing a
                     new grade is fine.
      'ok'         — same class; new rank >= existing rank (raise or hold).
      'regression' — same class; new rank <  existing rank (LOWERING).
                     The caller refuses unless --allow-lower was passed.
      'mismatch'   — different classes (letter vs numeric, etc.) — can't
                     direction-check safely; refuse + ask operator.
      'unknown'    — at least one of existing/new is 'unknown' class; refuse
                     + ask operator (a grade we can't classify is a grade we
                     can't direction-check).

    Note: 'first_fill' includes the EX → graded transition. That's
    arguably worth surfacing distinctly later, but for v1 it's not a
    regression (no earned grade is being lowered)."""
    ec, er = normalize_grade(existing)
    nc, nr = normalize_grade(new)
    if nc == "unknown" or ec == "unknown":
        return "unknown"
    if ec == "empty":
        return "first_fill"
    # By this point existing has a known orderable class and rank. If new is
    # empty/None we treat it as a non-push (the push loop will skip rows with
    # no grade anyway) — mark as 'mismatch' to surface rather than allow.
    if nc == "empty":
        return "mismatch"
    if ec != nc:
        return "mismatch"
    assert er is not None and nr is not None  # guaranteed by class != 'empty'/'unknown'
    if nr < er:
        return "regression"
    return "ok"


# Issue #99: sentinel patterns that should HOLD a row rather than push it.
# Operators have historically blanked `final_grade` in the .review.csv to
# "hold" a row, but the push code falls back to `recommended_score` — which
# often contains a placeholder string like `(held)`. On pass_fail
# assignments Canvas silently coerces any non-"complete" string to
# `incomplete` (score 0.0), turning a hold into a wrong fail.
_SENTINEL_KEYWORDS: set[str] = {
    "held", "hold", "not graded", "ungraded", "skip", "skipped",
    "pending", "n/a", "na", "tbd", "todo",
}
_SENTINEL_PAREN_RE = re.compile(r"^\((.+)\)$")


def direction_check(existing_grade: object, existing_score: object, new: object,
                    entered_score: object = None) -> tuple[str, float | None]:
    """regression_check, comparing points when the grade can't be (#588, #596).

    Canvas returns a grading scheme's tier ("Building") or a letter ("Solid",
    "B") as `grade`, with the points kept separately. Against new points that
    grade is 'unknown' or 'mismatch', so every row was refused and `--regrade`
    updated nothing. When the current grade is a tier or a letter and the new
    value is a plain number of points, the points in Canvas are compared instead:
    `entered_score`, the points before any late deduction (a new grade is points
    before it too, L43), or `score` when Canvas gives no entered score. Not a
    percent ("90%" isn't points) and not complete/incomplete, which keeps its own
    scale. Returns (verdict, the points compared, or None when it compared grades)."""
    rc = regression_check(existing_grade, new)
    if rc not in ("unknown", "mismatch") or str(new).strip().endswith("%"):
        return rc, None
    ec, _ = normalize_grade(existing_grade)
    nc, nr = normalize_grade(new)
    if ec not in ("unknown", "letter") or nc != "numeric" or nr is None or not math.isfinite(nr):
        return rc, None
    raw: Any = entered_score if entered_score is not None else existing_score
    try:
        points = float(raw)
    except (TypeError, ValueError):
        return rc, None
    if not math.isfinite(points):
        return rc, None
    return ("regression" if nr < points else "ok"), points


def validate_grade_for_grading_type(grade: str | None, grading_type: str | None) -> tuple[str, str]:
    """Issue #99: validate a posted_grade against the assignment's
    grading_type BEFORE the PUT. Canvas accepts arbitrary strings and
    silently coerces them — e.g. `"(held)"` on a pass_fail assignment
    becomes `incomplete` with score 0.0. This validator refuses the push
    instead of letting the coercion happen.

    Returns one of:
      ('ok',           '')                — grade is legal; push proceeds
      ('sentinel',     <text>)            — recognized placeholder (held /
                                             blank / parenthesized note);
                                             treat as explicit hold, not a
                                             push
      ('invalid',      <text>)            — not a legal grade for this
                                             grading_type; refuse + surface
      ('not_graded',   <text>)            — assignment grading_type is
                                             `not_graded`; no posts allowed
      ('unknown_type', <text>)            — unrecognized grading_type;
                                             proceed without validation
                                             (don't block on
                                             unfamiliar configurations)

    The caller maps these to skip/halt/proceed behaviors.
    """
    s = (grade or "").strip()
    if not s:
        return "sentinel", "blank grade"
    # Sentinel — anything in parens is suspicious (operator notation)
    if _SENTINEL_PAREN_RE.match(s):
        return "sentinel", f"parenthesized sentinel {s!r}"
    if s.lower() in _SENTINEL_KEYWORDS:
        return "sentinel", f"sentinel keyword {s!r}"

    gt = (grading_type or "").lower().strip()
    if not gt:
        return "unknown_type", "no grading_type captured from assignment metadata"
    if gt == "not_graded":
        return "not_graded", (
            "assignment grading_type=not_graded; Canvas accepts no grades here. "
            "If grading is intended, change the assignment's grading_type in Canvas."
        )
    if gt == "pass_fail":
        if s.lower() in {"complete", "incomplete", "pass", "fail"}:
            return "ok", ""
        return "invalid", (
            f"{s!r} is not a valid pass_fail grade "
            "(expected: complete / incomplete / pass / fail)"
        )
    if gt in {"points", "percent", "gpa_scale"}:
        try:
            float(s.rstrip("%").strip())
            return "ok", ""
        except (ValueError, TypeError):
            return "invalid", (
                f"{s!r} is not numeric — grading_type={gt} requires a number"
            )
    if gt == "letter_grade":
        if s.upper() in _LETTER_GRADE_RANK:
            return "ok", ""
        # On a letter_grade assignment Canvas reads a bare number as POINTS and
        # "NN%" as a percentage, then maps the score through whatever grading
        # scheme is attached (the default one or a custom one such as
        # grading_scheme_setup.py's performance-tiers preset). Refusing numbers
        # made every custom-scheme assignment un-pushable (#417). Regex, not
        # float(): float() would let "nan" / "inf" through.
        if _NUMERIC_GRADE_RE.fullmatch(s):
            return "ok", ""
        return "invalid", (
            f"{s!r} is not a recognized letter grade "
            "(F / D- / D / D+ / C- / C / C+ / B- / B / B+ / A- / A / A+) "
            "or a number / percent (read as points / %)"
        )
    return "unknown_type", f"unrecognized grading_type {gt!r}; proceeding without validation"


def points_problem(grade: str | None, grading_type: str | None, points_possible) -> str | None:
    """Why a grade falls outside the points Canvas sets for the assignment, or None.
    Points come from Canvas, never from config or the AI (maintainer rule): a number
    on a points or letter-grade assignment must be 0 to points_possible, a percentage
    0 to 100. Other grades (complete/incomplete, letters) aren't points."""
    s = (grade or "").strip()
    gt = (grading_type or "").lower().strip()
    if gt not in {"points", "percent", "letter_grade", "gpa_scale"}:
        return None
    if not _NUMERIC_GRADE_RE.fullmatch(s):
        try:
            float(s.rstrip("%").strip())
        except ValueError:
            return None                      # a letter or a word: not points
        return f"{s!r} isn't a plain number, so it can't be checked against the points"
    value = float(s.rstrip("%").strip())
    if s.endswith("%") or gt == "percent":
        return None if 0 <= value <= 100 else f"{s} is outside 0 to 100%"
    try:
        top = float(points_possible)
    except (TypeError, ValueError):
        return "the assignment has no points set in Canvas, so a points grade can't be checked"
    return None if 0 <= value <= top else f"{s} is outside 0 to {top:g}, the assignment's points in Canvas"


def rubric_disagreement(meta: dict) -> str | None:
    """When the assignment grades with its rubric, the rubric's total must equal the
    assignment's points; otherwise which one dictates the grade is unclear."""
    if not meta.get("use_rubric_for_grading") or meta.get("rubric_points") is None:
        return None
    pp = meta.get("points_possible")
    if pp is None:
        return None
    try:
        a, r_ = float(pp), float(meta["rubric_points"])
    except (TypeError, ValueError):
        return None
    if a == r_:
        return None
    return (f"the assignment is worth {a:g} point{'s' if a != 1 else ''} but its grading "
            f"rubric totals {r_:g}. "
            "Make them match in Canvas, then run this again")


def rubric_gaps_before_sending(challenge: Path, lock_state: dict) -> list[str]:
    """#665: the check run when submissions were downloaded, run again before
    sending: on an assignment that grades from its Canvas rubric, RUBRIC.md must
    match that rubric with ratings for every criterion. Other assignments: []."""
    if not lock_state.get("use_rubric_for_grading"):
        return []
    return rubric_grading_gaps(challenge / "RUBRIC.md", lock_state.get("rubric") or [])


def truncate_comment_preview(text: str | None, limit: int = 240) -> str:
    """Issue #98: produce a one-line truncated preview of a comment for the
    `--skip-if-student-replied` skip-print. Newlines collapse to single
    spaces (the goal is a one-line skim surface). Past `limit`, the tail
    is replaced with `…` so the preview always fits within `limit` chars.

    `text` is expected to be already FERPA-scrubbed (the caller pulls it
    from the deidentify_submission_comments output — the same scrub
    pipeline as the #62 collision guard). This helper does NOT scrub; it
    only truncates and normalizes whitespace.
    """
    snippet = (text or "").replace("\n", " ").replace("\r", " ").strip()
    if len(snippet) > limit:
        snippet = snippet[: limit - 1] + "…"
    return snippet


def submitted_without_a_row(subs: list[dict], rows: list[dict], mirrors: list[dict],
                            group_context: dict | None, going: set) -> list[tuple[int, str]]:
    """(user ID, reason) for students who submitted, have no grade in Canvas, and aren't in
    the review sheet (#1099). In a group that shares one grade, a member whose grade is
    `going` (user IDs) covers them all; one whose grade isn't leaves them all without."""
    have = {resolve_user_id(r.get("submission_file", ""), subs) for r in [*rows, *mirrors]}
    covered, waiting = set(), set()
    if group_context and not group_context.get("grade_group_students_individually"):
        for uid, ctx in (group_context.get("user_to_group") or {}).items():
            members = set(ctx.get("member_user_ids") or [])
            if going & members:
                covered.add(int(uid))
            elif have & members:
                waiting.add(int(uid))
    have |= covered
    return sorted((int(s["user_id"]), "group_not_sent" if int(s["user_id"]) in waiting else "no_row")
                  for s in subs if s.get("user_id") is not None and int(s["user_id"]) not in have
                  and s.get("submitted_at") and s.get("workflow_state") != "graded"
                  and s.get("grade") in (None, "") and s.get("score") is None)


def why_member_left_out(rep: str, not_sent: dict[str, str], going: set) -> str:
    """The reason for a member who has no row of their own to send, from what happens to the
    member their group was graded on (`rep`, a key)."""
    if rep in going:
        return "group_member"
    why = not_sent.get(rep, "")
    return why if why in ("already_sent", "already_graded") else "group_not_sent"


def print_left_out(left_out: list[tuple[str, str]]) -> None:
    """Every row this run won't send, by code or user ID, under a plain reason (#1099)."""
    if not left_out:
        return
    print(f"\nLeft out: {len(left_out)}")
    by_reason: dict[str, list[str]] = {}
    for ident, code in left_out:
        by_reason.setdefault(code, []).append(ident)
        _out.left_out(ident, code)
    for code, ids in by_reason.items():
        print(f"  - {len(ids)}: {_REASONS[code]} {', '.join(ids)}")


def is_group_mirror_row(row: dict) -> bool:
    """Issue #100: a .review.csv row is a 'group mirror' if its
    `group_mirror_of` column is non-empty — it's not the representative
    submitter for its group; in shared-grade mode, the rep's push
    distributes the grade + comment to this row's student automatically.
    """
    return bool((row.get("group_mirror_of") or "").strip())


def filter_group_mirror_rows(
    rows: list[dict], group_context: dict | None
) -> tuple[list[dict], list[dict]]:
    """Issue #100: on a shared-grade group assignment, split rows into
    (kept, dropped). Mirrored rows whose operator didn't override the
    grade (blank `final_grade`) are dropped — Canvas distributes the
    rep's grade + comment via `comment[group_comment]=true`. Mirrored
    rows where the operator HAS set `final_grade` are kept, and the caller
    refuses them (#677: Canvas gives any member's grade to the whole group).

    On individual-grade mode or non-group assignments, dropped is
    always empty and rows pass through unchanged.
    """
    if not group_context:
        return rows, []
    if group_context.get("grade_group_students_individually"):
        return rows, []
    kept: list[dict] = []
    dropped: list[dict] = []
    for r in rows:
        if not is_group_mirror_row(r):
            kept.append(r)  # rep row (or non-group row, in mixed contexts)
            continue
        # Mirrored row: a grade typed for it is kept so the caller can refuse it (#677)
        final = (r.get("final_grade") or "").strip()
        if final:
            kept.append(r)  # refused by the caller (#677)
        else:
            dropped.append(r)  # Canvas distributes from the rep


    return kept, dropped


def consensus_gate_status(fbdir: Path) -> tuple[str, list[Path]]:
    """Issue #95: consensus-presence + freshness check.

    Returns one of:
      ('ok', [grader_csvs])      — _consensus.csv exists and is at-or-newer than the
                                   newest _grader*.csv. Push may proceed.
      ('missing', [grader_csvs]) — _consensus.csv does not exist in fbdir.
      ('stale', [grader_csvs])   — _consensus.csv exists but is older than the
                                   newest _grader*.csv (a grader pass was re-run
                                   after consensus; rerun consensus).

    Callers should bypass this check entirely when --allow-single-pass is set.
    The grader_csvs list is returned for the error message regardless of status.
    """
    consensus = fbdir / "_consensus.csv"
    grader_csvs = sorted(fbdir.glob("_grader*.csv"))
    if not consensus.exists():
        return "missing", grader_csvs
    if grader_csvs:
        newest_grader_mtime = max(g.stat().st_mtime for g in grader_csvs)
        if consensus.stat().st_mtime < newest_grader_mtime:
            return "stale", grader_csvs
    return "ok", grader_csvs


class _Lean(dict):
    """A submission with only the fields fetch_submissions keeps. Reading another one is an
    error, not an empty value: a due date it had dropped once read as "no due date" (#880)."""

    def get(self, key, default=None):
        if key not in self:
            raise KeyError(f"fetch_submissions doesn't keep {key!r}: add it there")
        return super().get(key, default)


def fetch_submissions(base: str, cid: str, headers: dict, aid: str,
                      include_comments: bool = False) -> list[dict]:
    """All submissions for the assignment.

    Default: returns lean {user_id, id, grade, score, graded_at, submitted_at,
    workflow_state} per submission. `grade` is the displayed string ("3.5" /
    "B+" / "complete" / None); `score` is the numeric value (float or None) —
    both needed for the issue #96 regression check. `graded_at` / `submitted_at`
    / `workflow_state` drive the duplicate-comment Andon (already-graded gate)
    and the resubmission classifier.

    If `include_comments`, paginates with include[]=submission_comments
    and returns the full Canvas submission payloads (each dict has a
    `submission_comments` list of raw comments — caller MUST pass that
    list through grader_deidentify_comments.deidentify_submission_comments
    before logging anywhere). Issue #62 collision-guard uses this path.
    """
    subs: list[dict] = []
    page = 1
    while True:
        params: dict[str, object] = {"per_page": 100, "page": page}
        # #667: a filled rubric counts as an existing grade, so read it too.
        params["include[]"] = (["rubric_assessment", "submission_comments"]
                               if include_comments else "rubric_assessment")
        r = _req("GET",
            f"{base}/api/v1/courses/{cid}/assignments/{aid}/submissions",
            headers=headers, params=params, timeout=_TIMEOUT)
        r.raise_for_status()
        batch = r.json()
        if not batch:
            break
        if include_comments:
            subs += batch
        else:
            subs += [
                _Lean({
                    "user_id": s["user_id"],
                    "id": s["id"],
                    "excused": s.get("excused"),
                    "grade": s.get("grade"),
                    "score": s.get("score"),
                    "entered_score": s.get("entered_score"),  # before any late deduction
                    "entered_grade": s.get("entered_grade"),  # as entered, for a re-send (#627)
                    "late": s.get("late"),
                    # Duplicate-comment Andon + resubmission classifier: graded_at set
                    # = Canvas already graded this; submitted_at > graded_at = resubmission.
                    "graded_at": s.get("graded_at"),
                    "submitted_at": s.get("submitted_at"),
                    "cached_due_date": s.get("cached_due_date"),  # due for this student (#880)
                    "workflow_state": s.get("workflow_state"),
                    "attempt": s.get("attempt"),  # a new comment goes on it (#654)
                    # #603, L51: a submission already posted shows a new grade or
                    # comment at once, whatever the posting policy.
                    "posted_at": s.get("posted_at"),
                    "rubric_assessment": s.get("rubric_assessment"),  # #667
                })
                for s in batch
            ]
        page += 1
    return subs


# Issue #61: by default, the push surface excludes the Test Student (always)
# and inactive/withdrawn/completed/rejected enrollments. The default Canvas
# /submissions endpoint surfaces all three — easy footgun if you don't
# filter. `--include-inactive` reverts to the unfiltered behavior for the
# rare intentional case.
def fetch_active_filter(
    base: str, cid: str, headers: dict,
) -> tuple[set[int], dict[int, str], int | None]:
    """Return (active_user_ids, inactive_user_id_to_state, test_student_id).

    - active_user_ids: StudentEnrollment with state in {active, invited}.
      These are the rows safe to push to by default.
    - inactive_user_id_to_state: StudentEnrollment with state in
      {inactive, completed, rejected}. Surfaced in the excluded report so
      the operator sees who got dropped and why.
    - test_student_id: the course's `student_view_student` user_id, or None
      if the API doesn't expose one. ALWAYS excluded by default.
    """
    active_set: set[int] = set()
    inactive: dict[int, str] = {}

    # Issue #67: follow Canvas's `Link: rel="next"` header instead of
    # blindly incrementing page numbers. Several Canvas endpoints return
    # HTTP 400 (not an empty list) when you ask for a page beyond the
    # last — `/enrollments` is one. Cohorts <= per_page hit this every
    # call.
    url: str | None = f"{base}/api/v1/courses/{cid}/enrollments"
    initial_params: list[tuple[str, object]] | None = [
        ("per_page", 100),
        ("type[]", "StudentEnrollment"),
        ("state[]", "active"), ("state[]", "invited"),
        ("state[]", "inactive"), ("state[]", "completed"),
        ("state[]", "rejected"),
    ]
    while url:
        r = _req("GET",
            url, headers=headers,
            params=initial_params if "?" not in url else None,
            timeout=_TIMEOUT,
        )
        r.raise_for_status()
        batch = r.json() or []
        for e in batch:
            uid = e.get("user_id")
            state = (e.get("enrollment_state") or "").lower()
            if uid is None:
                continue
            uid = int(uid)
            if state in {"active", "invited"}:
                active_set.add(uid)
            elif state in {"inactive", "completed", "rejected"}:
                # Don't downgrade if the user is also enrolled actively elsewhere
                if uid not in active_set:
                    inactive[uid] = state
        link = r.headers.get("Link", "")
        m = re.search(r'<([^>]+)>;\s*rel="next"', link)
        url = m.group(1) if m else None
        initial_params = None  # subsequent pages are pre-parameterized in the next URL

    test_id: int | None = None
    tr = _req("GET",
        f"{base}/api/v1/courses/{cid}/student_view_student",
        headers=headers, timeout=_TIMEOUT,
    )
    if tr.status_code < 400:
        try:
            test_id = int(tr.json().get("id"))
        except (TypeError, ValueError, AttributeError):
            test_id = None

    if test_id is not None:
        active_set.discard(test_id)
        inactive.pop(test_id, None)
    return active_set, inactive, test_id


# ---------------------------------------------------------------------------
# Issue #62 — pre-push comment-collision guard
#
# Before posting a comment that could contradict / duplicate / overwrite a
# human grader's recent activity, peek at the existing submission_comments
# thread for each pushable row. Surface collisions through the FERPA-safe
# de-id layer (issue #65) — author_name never reaches grader_push state.
# ---------------------------------------------------------------------------

def _parse_iso(s: str | None):
    """Datetime-or-None for collision-window comparisons. Operates in UTC."""
    from datetime import datetime, timezone
    if not s:
        return None
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d


# Issue #63 part 1: availability awareness. The pushable comment text is
# scanned for resubmit-style language; if the assignment's lock_at has
# passed (or unlock_at hasn't), pushing such guidance creates instructions
# students literally cannot act on. Pattern list is conservative — false
# positives (a benign mention of "redo") are cheap (one extra warning);
# false negatives (a real "resubmit using the template" slipping past) are
# the actual harm.
_RESUBMIT_PATTERNS = [
    r"\bresubmit\b",
    r"\bre-?submit\b",
    r"\bre-?upload\b",
    r"\bupload\s+again\b",
    r"\bsubmit\s+again\b",
    r"\bredo\b",
    r"\bre-?do\b",
    r"\btry\s+again\b",
    r"\bnew\s+template\b",
    r"\bright\s+template\b",
    r"\bwrong\s+template\b",
    r"\bwrong\s+file\b",
    r"\bnew\s+version\b",
    r"\bright\s+version\b",
    r"\bwrong\s+version\b",
    r"\bcorrect\s+version\b",
]
_RESUBMIT_RE = re.compile("|".join(_RESUBMIT_PATTERNS), re.IGNORECASE)


def fetch_assignment_lock_state(
    base: str, cid: str, headers: dict, aid: str, now=None,
) -> dict:
    """Return {'locked_now', 'lock_at', 'unlock_at', 'reason'}.

    locked_now is True if (a) lock_at is in the past, or (b) unlock_at is
    in the future. reason is a short human string. Reads /assignments/:aid
    once; cheap."""
    from datetime import datetime, timezone
    if now is None:
        now = datetime.now(tz=timezone.utc)
    r = _req("GET",
        f"{base}/api/v1/courses/{cid}/assignments/{aid}",
        headers=headers, timeout=_TIMEOUT,
    )
    r.raise_for_status()
    a = r.json() or {}
    lock_at = a.get("lock_at")
    unlock_at = a.get("unlock_at")

    def _iso(s):
        if not s:
            return None
        try:
            d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except ValueError:
            return None
        return d.replace(tzinfo=timezone.utc) if d.tzinfo is None else d

    lock_dt = _iso(lock_at)
    unlock_dt = _iso(unlock_at)
    locked_now = False
    reason = ""
    if lock_dt is not None and now > lock_dt:
        locked_now = True
        reason = f"lock_at={lock_dt.date()} has passed"
    elif unlock_dt is not None and now < unlock_dt:
        locked_now = True
        reason = f"unlock_at={unlock_dt.date()} is in the future"
    return {"locked_now": locked_now, "lock_at": lock_at, "unlock_at": unlock_at,
            "reason": reason,
            # Issue #99: capture grading_type from the same /assignments/:aid
            # call so the push loop can validate posted_grade against it
            # before the PUT (Canvas otherwise silently coerces invalid
            # strings to wrong grades — e.g. "(held)" → incomplete on
            # pass_fail).
            "grading_type": a.get("grading_type") or "",
            # Issue #268: submission_types drives the No-Submission boundary —
            # value grades on a No-Submission column belong in grader_standing.
            "submission_types": a.get("submission_types") or [],
            # Points come from Canvas: the assignment's points, and its rubric's when
            # one is attached (maintainer rule). Read in the same call.
            "points_possible": a.get("points_possible"),
            "use_rubric_for_grading": bool(a.get("use_rubric_for_grading")),
            # #677: the group setting as Canvas has it now, against the one recorded
            # when the submissions were brought in.
            "group_category_id": a.get("group_category_id"),
            "grade_group_students_individually": bool(a.get("grade_group_students_individually")),
            "rubric_points": (((a.get("rubric_settings") or {}).get("points_possible"))
                              if (a.get("rubric_settings") or {}).get("points_possible") is not None
                              else (sum(float(c.get("points") or 0) for c in a["rubric"])
                                    if a.get("rubric") else None)),
            # #667: ids and ratings too, to send the rubric marks with the grade.
            "rubric": rubric_criteria(a)}


def rubric_criteria(a: dict) -> list[dict]:
    """The assignment's rubric criteria, as read from /assignments/:aid, with what
    sending marks needs: id, name, points, range flag, and each rating's id, name
    and points (#667; grade corrections use it too, #668)."""
    return [{"description": c.get("description") or "", "points": c.get("points"),
             "id": c.get("id"),
             "criterion_use_range": bool(c.get("criterion_use_range")),
             "ratings": [{"id": r.get("id"), "description": r.get("description"),
                          "points": r.get("points")}
                         for r in c.get("ratings") or []]}
            for c in a.get("rubric") or []]


def is_no_submission_assignment(submission_types) -> bool:
    """True if the assignment takes NO online student submission — a No-Submission /
    on-paper / not-graded column (e.g. a 'Your Grade' standing column). grader_push is
    keyed on submission FILES; value grades on these belong in grader_standing. Unknown
    / unfetched (empty) → False, so a failed metadata fetch never blocks a real push."""
    types = {str(t).strip() for t in (submission_types or []) if str(t).strip()}
    if not types:
        return False
    return types.issubset({"none", "on_paper", "not_graded"})


def comment_has_resubmit_language(text: str) -> bool:
    """True if `text` contains any resubmit-style instruction pattern."""
    if not text:
        return False
    return bool(_RESUBMIT_RE.search(text))


def collision_warnings_for_submission(
    deid_comments: list[dict], *, window_days: int, now=None,
) -> tuple[list[dict], dict | None]:
    """Return (recent_other_author_comments, latest_comment_overall).

    - recent_other_author_comments: rows from `deid_comments` whose
      author_role is NOT 'self' AND whose created_at is within
      `window_days`. These are the comments grader_push warns about
      before posting (the operator may be duplicating / contradicting).
    - latest_comment_overall: the most-recent comment in the thread by
      created_at, regardless of role. Used by --skip-if-student-replied
      (if this is role='self', the student has already replied — skipping
      avoids noise on a thread where the student already acted).
    """
    from datetime import datetime, timedelta, timezone
    if now is None:
        now = datetime.now(tz=timezone.utc)
    cutoff = now - timedelta(days=window_days)

    others_recent: list[dict] = []
    latest: dict | None = None
    latest_dt = None
    for c in deid_comments or []:
        dt = _parse_iso(c.get("created_at"))
        if dt is None:
            continue
        if c.get("author_role") != "self" and dt >= cutoff:
            others_recent.append(c)
        if latest_dt is None or dt > latest_dt:
            latest = c
            latest_dt = dt
    return others_recent, latest


def without_own_tagged(others: list[dict]) -> list[dict]:
    """On a regrade, the comments to warn about without the toolkit's own (#651): a
    staff comment ending with a disclosure tag is one the toolkit sent (the earlier
    attempt's comment, kept since #654), not someone else's. Every other staff
    comment, such as one typed by hand in SpeedGrader, is still warned about."""
    return [c for c in others
            if not (c.get("author_role") != "self"
                    and any((c.get("scrubbed_text") or "").rstrip().endswith(t)
                            for t in _ALL_DISCLOSURE_TAGS))]


def resolve_user_id(filename: str, subs: list[dict]) -> int | None:
    """Match the Canvas download filename's numeric IDs to a submission (user_id [+ submission_id])."""
    nums = set(NUM_RE.findall(filename))
    cand = [s for s in subs if str(s["user_id"]) in nums]
    if len(cand) == 1:
        return cand[0]["user_id"]
    cand2 = [s for s in cand if str(s["id"]) in nums]
    return cand2[0]["user_id"] if len(cand2) == 1 else None


def load_roster_comments(path: Path, challenge: Path, own_words: bool = False) -> list[tuple[str, str]]:
    """Read (user_id, comment) pairs from a --roster-csv. Columns: `user_id` (or `id`)
    plus either `comment` (inline text) or `comment_file` (a challenge-relative path to
    a .md with a `## Comment to student` block). Rows missing a user_id or any comment
    text are dropped. Pure — no network — so it's unit-testable. With own_words, a comment
    from a feedback file, or one that has a tag, is refused (#1163)."""
    import csv as _csv
    out: list[tuple[str, str]] = []
    with path.open(encoding="utf-8") as fh:
        for row in _csv.DictReader(fh):
            uid = (row.get("user_id") or row.get("id") or "").strip()
            comment = (row.get("comment") or "").strip()
            cfile = (row.get("comment_file") or "").strip()
            if own_words and ((cfile and not comment) or has_tag(comment)):
                raise ValueError(NOT_OWN_WORDS)
            if cfile and not comment:
                fpath = resolve_feedback_file(challenge, cfile)
                comment = comment_for(fpath).strip()
                fence_note = unclosed_fence_note(fpath) or heading_in_code_warning(fpath)
                if uid and fence_note:
                    print(f"  user_id={uid}: {fence_note}")
                left_out = sections_after_comment(fpath)
                if uid and left_out:
                    print(f"  user_id={uid}: not sent to the student (after the comment): "
                          f"{', '.join(left_out)}")
                    if not comment:
                        print(f"  user_id={uid}: {_EMPTY_COMMENT_HINT}")
            if uid and comment:
                out.append((uid, comment))
    return out


_CANT_TELL_POSTED = ("\n⚠️  Couldn't read the submissions from Canvas, so I can't tell which "
                     "students see these comments at once (already posted).")


# How a .push_log.md line names its assignment: the wording since 2.12.4, or the older one.
_LOGGED_ON = "(?:pushed to|updated on) assignment"


def roster_users_logged(text: str, assignment_id) -> set:
    """User ids the push log records a comment by user id for, on this assignment.

    One challenge folder's log can hold several assignments (#954), so a comment
    on another assignment never counts. The line is `- roster-UID: comment ID
    updated on assignment AID`; the older wording from before 2.12.4 is read too."""
    return set(re.findall(
        rf"^- roster-(\S+): comment \S+ {_LOGGED_ON} {re.escape(str(assignment_id))}\b",
        text, re.M))


def push_roster_comments(args, base, cid, headers, challenge, disclosure_kind, hold=None) -> int:
    """--roster-csv: post comment-only to students BY user_id — reaches non-submitters
    (a 0 / no-submission student whose empty submission object still accepts a comment).
    The file-keyed push can't see them (no submission file → no .review.csv row). Grade
    untouched; disclosure tag applied; the grade_guardian pop-up gates the write (it's a
    comment update with --update). Idempotent: a user the log records for this assignment
    is skipped unless --force, so re-runs don't stack a second comment.

    `hold` makes the review hold. It's skipped when every submission is already posted: a
    comment there shows at once whatever the policy, and the switch to manual posting
    would only keep later grades from students (#936)."""
    path = Path(args.roster_csv)
    if not path.is_file():
        _out.refuse("comments_file_unusable")
        print(f"⛔ --roster-csv not found: {path}", file=sys.stderr)
        return 1
    try:
        pairs = load_roster_comments(path, challenge, disclosure_kind == INSTRUCTOR_WROTE)
    except ValueError as exc:
        if str(exc) != NOT_OWN_WORDS:
            raise
        _out.refuse("options_conflict")
        print(exc, file=sys.stderr)
        return 1
    if not pairs:
        _out.refuse("comments_file_unusable")
        print(f"⛔ no (user_id, comment) rows in {path} — need a `user_id` column and a "
              "`comment` or `comment_file` column.", file=sys.stderr)
        return 1
    log = challenge / ".push_log.md"
    already: set[str] = set()
    if log.is_file() and not args.force:
        already = roster_users_logged(log.read_text(encoding="utf-8"), args.assignment_id)
    todo = [(u, c) for u, c in pairs if u not in already]
    skipped = len(pairs) - len(todo)
    tail = (f", {skipped} already logged on this assignment (--force to re-post)"
            if skipped else "")
    print(f"Roster comment-only update → assignment {args.assignment_id}: "
          f"{len(todo)} to post{tail}.")
    for uid, comment in todo:
        print(f"  [OK] user_id={uid}  comment=\"{truncate_comment_preview(comment)}\"")
    ids = {}  # --json: a student can be in the file twice, once for each comment
    for number, (uid, _comment) in enumerate(pairs):
        # The column is typed: anything but a number could be a name, so it isn't repeated
        name = f"roster-{uid}" if str(uid).isdecimal() else f"row-{number + 1}"
        ids[number] = _out.change(name, "comment",
                                  reason="already_sent" if uid in already else None)
    todo_ids = [ids[n] for n, (u, _) in enumerate(pairs) if u not in already]
    if not todo:
        _out.preview_ready()
        print("Nothing to post.")
        return 0
    # #603: under the review hold, name the students who'll see this at once anyway
    # (a placeholder 0 posted earlier makes a non-submitter's submission posted).
    posted_uids: set = set()
    unread = False
    if grades_held(args, base, cid, headers, args.assignment_id):
        try:
            by_uid = {str(s["user_id"]): s for s in
                      fetch_submissions(base, cid, headers, args.assignment_id)}
            posted_uids = set(posted_ids((u, by_uid.get(str(u))) for u, _ in todo))
            note_already_posted([f"user_id={u}" for u in sorted(posted_uids)], sent=False)
            for ident, (u, _) in zip(todo_ids, todo):
                if u in posted_uids:
                    _out.warn(ident, "already_posted")
        except requests.RequestException:
            unread = True
            print(_CANT_TELL_POSTED)
    all_posted = {u for u, _ in todo} <= posted_uids
    if all_posted:
        print("The assignment's posting policy stays as it is: every one of these is already posted.")
    print(shown(disclosure_kind))
    if disclosure_kind != INSTRUCTOR_WROTE:
        print("If the instructor wrote these words, run it with --disclosure instructor: no tag is added.")
    if not args.update:
        _out.preview_ready()
        print("\nDry run — nothing written. Once the instructor approves this, run it with --update --yes.")
        return 0
    if not args.yes and not require_typed_confirmation(
            f"\nType 'update canvas' to send {len(todo)} comment(s) to LIVE course {cid}: ", "update canvas"):
        _out.refuse("not_confirmed_by_person")
        print("Aborted.")
        return 1
    if hold and not all_posted:
        if not hold():
            return 1
        if _HOLD.get("switched"):
            print("   Later grades on this assignment are held too, until you post them. To put "
                  f"automatic posting back: grader_post_policy.py --assignment-id {args.assignment_id} "
                  "--restore --apply.")
    _out.applying()
    posted = there = 0
    this_run: set = set()  # a student can be in the file twice
    sent_uids: list = []
    outcomes = RunOutcomes()  # #605
    comments_before: dict | None = None
    try:
        comments_before = {
            str(s["user_id"]): [c.get("comment") or "" for c in s.get("submission_comments") or []]
            for s in fetch_submissions(base, cid, headers, args.assignment_id, include_comments=True)
            if s.get("user_id") is not None}
    except requests.RequestException:
        print("⚠️  Couldn't read the comments already on these submissions. A comment "
              "whose reply is lost will be reported as Unsure, not sent again.")
    refused_stop = False
    with log.open("a", encoding="utf-8") as lg:
        for ident, (uid, comment) in zip(todo_ids, todo):
            if refused_stop or outcomes.stopped:
                outcomes.not_tried.append(f"user_id={uid}")
                continue
            body = {"comment[text_comment]": append_disclosure_tag(comment, disclosure_kind)}
            before = copies_before(comments_before, str(uid), body["comment[text_comment]"])
            if before and str(uid) not in this_run and not args.force:
                # An earlier run sent it and lost Canvas's answer, so the log doesn't have it.
                print(f"  user_id={uid} already has this comment; not sent again (--force to send it).")
                _out.ended(ident, _out.DONE, "found_in_canvas")
                there += 1
                continue
            this_run.add(str(uid))
            was_sent = _HOLD.get("sent", False)
            _HOLD["sent"] = True  # from here a write may have landed: keep the review hold (#604)
            _out.sending(ident)
            outcome, info, answered = send_once(base, cid, headers, args.assignment_id, uid,
                                                body, before=before)
            _json_outcome(ident, outcome, answered)
            if outcome in ("refused", "busy", "no answer"):
                _HOLD["sent"] = was_sent  # Canvas didn't take it: nothing landed
            resp = (cast(requests.Response, info)
                    if outcome in ("sent", "refused", "busy") else None)
            why = f"HTTP {resp.status_code}" if resp is not None else str(info)
            outcomes.record(f"user_id={uid}", outcome, why, answered=answered)
            if outcome in ("sent", "confirmed"):
                if outcome == "confirmed":
                    new_id = info
                    print(f"  user_id={uid}: Canvas didn't answer; confirmed by reading it back")
                else:
                    try:
                        assert resp is not None  # outcome "sent" carries the response
                        sc = (resp.json() or {}).get("submission_comments") or []
                        new_id = (sc[-1] if sc else {}).get("id")
                    except (ValueError, TypeError):
                        new_id = None
                print(f"  commented user_id={uid} (grade untouched)")
                lg.write(f"- roster-{uid}: comment {new_id} updated on assignment "
                         f"{args.assignment_id} (grade untouched)\n")
                posted += 1
                sent_uids.append(uid)
            else:
                say_outcome(f"user_id={uid}", outcome,
                            f"{why}: {resp.text[:120]}" if outcome == "refused" and resp is not None else why)
                if outcome == "refused":
                    print(f"\n⛔ Canvas refused user_id={uid}. STOP (P-003). Investigate "
                          "before running it again.")
                    refused_stop = True
    print(f"\nSent {posted}/{len(todo)} roster comment(s). Logged to {log}."
          + (f" {there} already had theirs." if there else ""))
    note_already_posted([f"user_id={u}" for u in sent_uids if u in posted_uids], sent=True)
    if unread and sent_uids:
        print(_CANT_TELL_POSTED)
    return 1 if outcomes.report() else 0


# Issue #63 part 2: retract previously-pushed comments. Comment ids are
# captured in .push_log.md on every comment push (one line per push:
# `- <KEY>: comment <ID> updated on assignment <AID>`, or `pushed to
# assignment` before 2.12.4 — both are read). --retract reads
# that ledger for THIS assignment, optionally scoped to --retract-keys,
# and DELETEs each via the comments API. The ledger is updated with a
# retract line so a subsequent re-push has a clean slate.
_PUSH_LOG_COMMENT_RE = re.compile(
    r"^- (\S+): comment (\d+) (?:pushed to|updated on) assignment (\S+)", re.M
)
_PUSH_LOG_RETRACT_RE = re.compile(
    r"^- (\S+): comment (\d+) retracted from assignment (\S+)", re.M
)


def _read_comment_ledger(log: Path, assignment_id: str) -> list[tuple[str, int]]:
    """Return [(key, comment_id)] for every still-active comment recorded
    against `assignment_id`. A 'retracted' line cancels the matching push."""
    if not log.exists():
        return []
    text = log.read_text(encoding="utf-8")
    pushed = [(k, int(cid)) for k, cid, aid in _PUSH_LOG_COMMENT_RE.findall(text)
              if aid == str(assignment_id)]
    retracted = {(k, int(cid)) for k, cid, aid in _PUSH_LOG_RETRACT_RE.findall(text)
                 if aid == str(assignment_id)}
    return [(k, c) for (k, c) in pushed if (k, c) not in retracted]


def keys_pushed_in_log(text: str, assignment_id) -> set:
    """Keys the per-assignment push log records a grade push for.

    The line is `- KEY: grade <before> → <grade> updated on assignment AID`
    (since 2.12.4), `… pushed to assignment AID` (v0.60.0 to 2.12.3), or
    `- KEY: grade <grade> pushed to assignment AID` (before v0.60.0).
    Comment, HELD and comment-only lines are not grade pushes."""
    return set(re.findall(
        rf"^- (\S+): grade (?:\S+ → )?\S+ {_LOGGED_ON} {re.escape(str(assignment_id))}\b",
        text, re.M))


def already_pushed(key: str, pushed_keys: set, args) -> bool:
    """Skip a key the log says was already pushed, on a default push only.

    --force re-pushes on purpose. --comments-only and --regrade re-use keys that
    are already in the log and carry their own guard (supersede, the
    resubmission gate), so the log does not block them."""
    if args.force or getattr(args, "comments_only", False) or getattr(args, "regrade", False):
        return False
    return key in pushed_keys


def _resolve_uid_from_log_or_subs(
    base: str, cid: str, headers: dict, aid: str, key: str, subs: list[dict],
) -> int | None:
    """Best-effort uid resolution for retract. The push log has the key but
    not the uid; we need the uid for the DELETE URL. Strategy: scan the
    challenge's review.csv if present, otherwise fall back to the user
    passing keys + we look up by matching submission filenames."""
    # The grade log line is `- KEY: grade GRADE updated on assignment AID`.
    # That also doesn't carry the uid. So we rebuild from the submissions
    # listing + the keymap-aware filename match.
    # For retract, this is best-effort: if we can't resolve, we report and skip.
    return None  # delegated to caller via subs-and-keymap match


def _retract_main(base: str, cid: str, headers: dict, args,
                  log: Path, prefix: str) -> int:
    """--retract entry. DELETEs previously-pushed comment ids for this
    assignment (scope: all keys in the ledger, or --retract-keys subset)."""
    # Read the comment ledger first — fail fast if there's nothing to retract.
    ledger = _read_comment_ledger(log, str(args.assignment_id))
    if args.retract_keys:
        wanted = {k.strip() for k in args.retract_keys.split(",") if k.strip()}
        ledger = [(k, c) for (k, c) in ledger if k in wanted]
    if not ledger:
        _out.preview_ready()
        print(f"Nothing to retract for assignment {args.assignment_id}"
              f"{' (no matching keys in --retract-keys)' if args.retract_keys else ''}.")
        return 0

    # Map key → user_id via the assignment's submission list + the
    # challenge's keymap (.keymap.json holds key→filename; resolve_user_id
    # matches filename to uid via the numeric ids embedded in Canvas-format
    # filenames).
    import json as _json
    challenge = resolve_challenge_dir(args.challenge_dir, verb="retracting from")
    keymap_file = challenge / ".keymap.json"
    keymap = (_json.loads(keymap_file.read_text(encoding="utf-8")).get("map", {})
              if keymap_file.exists() else {})
    subs = fetch_submissions(base, cid, headers, args.assignment_id)
    key_to_uid: dict[str, int | None] = {
        k: resolve_user_id(fname, subs) for k, fname in keymap.items()
    }

    # canvas_course_guard: retract IS a write — gate it.
    if args.update:
        with _out.refusing("course_refused"):
            guard_enforce(base, headers, cid, mode="write", allow_override=args.allow_enrolled,
                          grading=True)

    print(f"Retract plan for assignment {args.assignment_id} "
          f"({len(ledger)} comment(s) recorded):")
    rows_to_delete: list[tuple[str, int, int]] = []  # (key, uid, comment_id)
    for key, comment_id in ledger:
        uid = key_to_uid.get(key)
        _out.change(f"{key}/{comment_id}", "take back a comment", reason="no_match" if uid is None else None)
        if uid is None:
            print(f"  [SKIP] {key} comment={comment_id}  (uid not resolvable from .keymap.json)")
            continue
        rows_to_delete.append((key, uid, comment_id))
        print(f"  [OK]   {key} comment={comment_id} → DELETE /submissions/{uid}/comments/{comment_id}")

    if not args.update:
        _out.preview_ready()
        print(f"\nDry run — nothing deleted. Re-run with --update to actually retract.")
        return 0
    if not rows_to_delete:
        _out.refuse("nothing_ready")
        print("\nNothing to delete after resolution.")
        return 1
    if not args.yes:
        if not require_typed_confirmation(
                f"\nType 'retract' to delete {len(rows_to_delete)} comment(s) on LIVE course {cid}: ",
                "retract"):
            _out.refuse("not_confirmed_by_person")
            print("Aborted.")
            return 1

    _out.applying()
    retracted = 0
    failed: list[str] = []
    with log.open("a", encoding="utf-8") as lg:
        for key, uid, comment_id in rows_to_delete:
            _out.sending(f"{key}/{comment_id}")
            unsure_before = _cr.WRITES["unsure"]
            try:
                resp = _req("DELETE",
                    f"{base}/api/v1/courses/{cid}/assignments/{args.assignment_id}"
                    f"/submissions/{uid}/comments/{comment_id}",
                    headers=headers, timeout=_TIMEOUT,
                )
            except requests.RequestException as e:  # no answer, after the retries (#605)
                landed_maybe = _cr.WRITES["unsure"] > unsure_before
                say_outcome(f"{key} comment={comment_id}", "unsure" if landed_maybe else "no answer",
                            type(e).__name__)
                failed.append(f"{key}/{comment_id}")
                _out.ended(f"{key}/{comment_id}", _out.UNSURE, "connection_dropped")
                continue
            # A delete that landed before its reply was lost comes back "not found" when
            # it's retried: the comment is gone, so that counts as taken back (#605).
            if resp.status_code < 400 or resp.status_code == 404:
                gone = " (already gone)" if resp.status_code == 404 else ""
                print(f"  retracted {key} comment={comment_id}{gone}")
                lg.write(f"- {key}: comment {comment_id} retracted from assignment "
                         f"{args.assignment_id}\n")
                retracted += 1
                _out.ended(f"{key}/{comment_id}", _out.DONE)
            else:
                code = resp.status_code
                _out.ended(f"{key}/{comment_id}", *(
                    # an earlier try got no answer, so it may have landed
                    (_out.UNSURE, "connection_dropped") if _cr.WRITES["unsure"] > unsure_before else
                    (_out.NOT_DONE, "canvas_busy") if code in (429, 503) else
                    (_out.NOT_DONE, "canvas_refused") if code < 500 else (_out.UNSURE, "not_confirmed")))
                print(f"  ERROR {key} comment={comment_id}: {resp.status_code} {resp.text[:120]}")
                failed.append(f"{key}/{comment_id}")
                if 400 <= resp.status_code < 500:
                    print(f"\n⛔ 4xx on {key}. STOP (P-003). Don't retry blindly. "
                          f"Investigate, then re-run; ledger updates only on success.")
                    break

    print(f"\nRetracted {retracted}/{len(rows_to_delete)}.")
    if failed:
        print(f"Failed: {failed}")
        return 2
    return 0


def posted_ids(pairs) -> list:
    """The ids (a key or a user id, as the tool shows them) whose submission is already
    posted. `pairs` is (id, submission dict or None). A new grade or comment on a posted
    submission shows to the student at once, whatever the posting policy (L51, #603)."""
    return [i for i, s in pairs if (s or {}).get("posted_at")]


_PLAIN_NUMBER = re.compile(r"^\s*-?\d+(?:\.\d+)?\s*$")


def grade_landed(sub: dict | None, entered) -> bool:
    """True when Canvas holds the grade that was sent. A number is held against the
    score as entered, before any late deduction (L43); anything else (a letter,
    complete, "92%") against the grade as entered."""
    sub = sub or {}
    if _PLAIN_NUMBER.match(str(entered)):
        current = sub.get("entered_score", sub.get("score"))
    else:
        current = sub.get("entered_grade") or sub.get("grade")
    have, want = normalize_grade(current), normalize_grade(entered)
    if "unknown" in (have[0], want[0]):
        return False  # a grade it can't classify can't be confirmed (#605)
    return have[0] == want[0] and (have[0] == "empty" or have[1] == want[1])


def _copies(sub: dict, text: str) -> list:
    return [c for c in sub.get("submission_comments") or []
            if (c.get("comment") or "").strip() == text.strip()]


def copies_before(comments_before: dict | None, uid, text: str) -> int | None:
    """How many copies of `text` the student's submission had before the run, or None
    when that wasn't read (the read failed, or the student wasn't in it): a lost
    comment is then Unsure, never confirmed by counting (#605)."""
    if comments_before is None or uid not in comments_before:
        return None
    return sum(1 for c in comments_before[uid] if c.strip() == str(text).strip())


def say_outcome(label, outcome: str, why) -> None:
    """One plain line for a write that wasn't done, the code after it (#460, #605)."""
    if outcome == "busy":
        print(f"  Not done {label}: Canvas was still busy after several tries ({why}).")
    elif outcome == "no answer":
        print(f"  Not done {label}: Canvas didn't answer after several tries ({why}).")
    elif outcome == "unsure":
        print(f"  Unsure {label}: Canvas didn't answer, and reading it back couldn't "
              f"confirm it ({why}). Not sent again.")
    elif outcome == "refused":
        print(f"  Not done {label}: Canvas refused it ({why}).")


def read_submission(base: str, cid: str, headers: dict, aid, uid,
                    include: str = "submission_comments") -> dict:
    r = _req("GET", f"{base}/api/v1/courses/{cid}/assignments/{aid}/submissions/{uid}",
             headers=headers, params={"include[]": include}, timeout=_TIMEOUT)
    r.raise_for_status()
    return r.json() or {}


def send_once(base: str, cid: str, headers: dict, aid, uid, data: dict, *,
              before: int | None) -> tuple[str, object, bool]:
    """Send one student's grade and/or comment exactly once (#605, #445).

    A comment sent twice is added twice (L50), so the write is never sent again.
    `before` is how many copies of this comment's text the submission had before
    (None if that couldn't be read). Returns (outcome, info, answered), where
    `answered` is False when Canvas gave no answer at all:
      "sent"       answered; info is the response
      "refused"    a 4xx; info is the response
      "busy"       still 429/503 after the retries: Canvas didn't take it
      "no answer"  the connection was never made, after the retries
      "confirmed"  no answer or a server error, then read back and found;
                   info is the new comment's id (or None for a grade only)
      "unsure"     no answer or a server error, and not confirmed by reading back
    """
    try:
        resp = _req("PUT", f"{base}/api/v1/courses/{cid}/assignments/{aid}/submissions/{uid}",
                    headers=headers, data=data, timeout=_TIMEOUT, safe_to_repeat=False)
    except _cr.UnsureWrite:
        resp = None
    except requests.RequestException as e:  # never connected, after the retries
        return "no answer", type(e).__name__, False
    answered = resp is not None
    if resp is not None:
        if resp.status_code < 400:
            return "sent", resp, True
        if resp.status_code in (429, 503):
            return "busy", resp, False
        if resp.status_code < 500:
            return "refused", resp, True
    grade = data.get("submission[posted_grade]")
    text = data.get("comment[text_comment]")
    if text is not None and before is None:
        return "unsure", "the comments before couldn't be read", answered

    def look():
        sub = read_submission(base, cid, headers, aid, uid)
        if grade is not None and not grade_landed(sub, grade):
            return None
        if text is None:
            return {"id": None}
        found = _copies(sub, text)
        return found[-1] if len(found) > before else None
    found = _cr.settle(look)
    if found:
        return "confirmed", found.get("id"), answered
    return "unsure", "not found by reading it back", answered


class RunOutcomes:
    """Done / Not done / Unsure / Not tried for one run (glossary: Changing Canvas).
    The run stops after 3 calls in a row with no answer or busy. A refusal, a call
    Canvas answered (even with a server error), or a write confirmed by reading it
    back starts the count again (#606's rule, #605; as the accommodation tools)."""
    NO_ANSWER_LIMIT = 3

    def __init__(self):
        self.done, self.confirmed, self.unsure = [], [], []
        self.not_done: list[tuple[str, str]] = []
        self.not_tried: list[str] = []
        self.streak = 0

    def record(self, key, outcome: str, why: str = "", *, answered: bool = True) -> None:
        if outcome in ("sent", "confirmed"):
            self.done.append(key)
            if outcome == "confirmed":
                self.confirmed.append(key)
        elif outcome == "unsure":
            self.unsure.append(key)
        else:
            self.not_done.append((key, why or outcome))
        no_answer = outcome in ("busy", "no answer") or (outcome == "unsure" and not answered)
        self.streak = self.streak + 1 if no_answer else 0

    @property
    def stopped(self) -> bool:
        return self.streak >= self.NO_ANSWER_LIMIT

    def report(self) -> bool:
        """Print the four lists; True when anything wasn't done."""
        extra = f" ({len(self.confirmed)} confirmed by reading it back)" if self.confirmed else ""
        print(f"Done: {len(self.done)}{extra}.")
        if self.not_done:
            print("Not done: " + ", ".join(f"{k} ({why})" for k, why in self.not_done) + ".")
        if self.unsure:
            print("Unsure (Canvas didn't answer, and reading it back couldn't confirm it): "
                  + ", ".join(map(str, self.unsure))
                  + ". Check each in SpeedGrader before running it again: a comment sent "
                  "twice shows twice.")
        if self.not_tried:
            why = ("Canvas didn't answer 3 times in a row, so the run stopped" if self.stopped
                   else "the run stopped")
            print(f"Not tried ({why}): " + ", ".join(map(str, self.not_tried)) + ".")
        return bool(self.not_done or self.unsure or self.not_tried)


def grades_held(args, base: str, cid: str, headers: dict, aid) -> bool:
    """Whether what this run sends is meant to stay hidden until grades are posted, so
    already-posted students need naming (#603). The default review hold makes it so;
    --post posts everything at the end anyway. --publish-now only skips making a review
    hold: an assignment already on manual posting (or one Canvas didn't answer for)
    still holds grades, so it reads the policy."""
    if getattr(args, "post", False):
        return False
    if not getattr(args, "publish_now", False):
        return True
    return assignment_posts_manually(base, cid, headers, aid) is not False


def note_already_posted(ids: list, *, sent: bool) -> None:
    """Name each already-posted submission before the write and after it (#603). The
    run still sends to them: the review was done before sending. But neither a review
    hold nor a manual posting policy hides a change to a posted submission."""
    if not ids:
        return
    names = ", ".join(str(i) for i in ids)
    if sent:
        print(f"\n⚠️  {len(ids)} went to a submission already posted, so those students "
              f"can see the change now: {names}.")
    else:
        print(f"\n⚠️  {len(ids)} of these submission(s) are already posted, so the student "
              "sees a new grade or comment at once; holding grades (manual posting) can't hide it: "
              f"{names}.")


def assignment_posts_manually(base: str, cid: str, headers: dict, assignment_id) -> bool | None:
    """True if the assignment uses a MANUAL posting policy. Under manual posting,
    grades written via the API are ENTERED but not released — `posted_at` stays null,
    students can't see them, and the gradebook reads 'needs grading' (issue #199).
    Verified on Canvas: the push payload is correct; the posting policy is the gate.
    None when Canvas can't be read: a failed read is never a "no" (#580, #604)."""
    try:
        r = _req("GET", f"{base}/api/v1/courses/{cid}/assignments/{assignment_id}",
                         headers=headers, timeout=_TIMEOUT)
        if r.status_code < 400:
            return bool(r.json().get("post_manually"))
    except (OSError, ValueError) as e:  # network (requests errors subclass OSError) or bad JSON
        print(f"(note: could not read the posting policy — {e})", file=sys.stderr)
    return None


def report_posting(manual: bool | None, *, updated: int, aid) -> None:
    """After an update, tell the instructor whether students can see what was sent."""
    if manual is None:
        _out.notice("posting_unknown")
        print(f"\n⚠️  Couldn't read the assignment's posting policy from Canvas, so I can't "
              f"tell whether students can see the {updated} grade(s) just updated. Check the "
              "assignment in SpeedGrader or the Gradebook.")
    elif manual:
        _out.notice("grades_hidden")
        print(f"\n📝 {updated} grade(s) are ENTERED but NOT posted — students can't see them "
              "yet. Review in SpeedGrader, then post grades: "
              f"grader_post_policy.py --assignment-id {aid} --release --apply "
              "(or the Gradebook 'Post grades' action). To drop the review hold instead: "
              "--restore --apply.")


def post_assignment_grades(base: str, cid: str, headers: dict, assignment_id) -> tuple[bool, str]:
    """Release entered grades to students via the GraphQL `postAssignmentGrades`
    mutation — the same action as the Gradebook 'Post grades' button (Canvas has no
    REST endpoint for it). Returns (ok, human-readable detail)."""
    query = ("mutation ($a: ID!, $go: Boolean) { postAssignmentGrades("
             "input: {assignmentId: $a, gradedOnly: $go}) "
             "{ progress { _id state } errors { message } } }")
    try:
        r = _req("POST", f"{base}/api/graphql", safe_to_repeat=True,  # posting twice is harmless
                 headers=headers,
                          json={"query": query, "variables": {"a": str(assignment_id), "go": True}},
                          timeout=_TIMEOUT)
        payload = (r.json() or {}).get("data", {}).get("postAssignmentGrades") or {}
        errs = payload.get("errors")
        if r.status_code < 400 and not errs:
            prog = payload.get("progress") or {}
            return True, f"(progress {prog.get('_id')}, {prog.get('state')})"
        return False, f"HTTP {r.status_code}: {errs or r.text[:120]}"
    except (OSError, ValueError) as e:  # network (requests errors subclass OSError) or bad JSON
        return False, str(e)


def post_after_update(base: str, cid: str, headers: dict, aid) -> bool:
    """--post after updating grades (grader_push, grader_standing, grader_correct): post them if the
    assignment posts manually. A policy Canvas didn't answer for is never "automatic"
    (#580, #613): say so and don't post. Returns False when grades that should be
    posted weren't: the policy couldn't be read, or Canvas didn't post them."""
    manual = assignment_posts_manually(base, cid, headers, aid)
    if manual is None:
        _out.notice("not_posted")
        print("⚠️  Couldn't read the assignment's posting policy from Canvas, so grades "
              "weren't posted. The grades that went through were updated; check the "
              "assignment in the Gradebook, and post them there if they're still held.",
              file=sys.stderr)
        return False
    if not manual:
        return True
    ok, detail = post_assignment_grades(base, cid, headers, aid)
    if ok:
        print(f"  posted grades: {detail}")
    else:
        _out.notice("not_posted")
        print(f"⛔ Canvas didn't post grades ({detail}). The grades are updated but still "
              "held; post them in the Gradebook.", file=sys.stderr)
    return ok


def after_update_posting(args, base: str, cid: str, headers: dict, updated: int,
                         sent_grades_posted: int) -> bool:
    """After an update: with --post, post grades (post_after_update says plainly when it
    couldn't, #618); otherwise say whether students can see what was sent. Returns
    False when --post was asked for and grades that should be posted weren't."""
    if args.post:
        return post_after_update(base, cid, headers, args.assignment_id)
    manual = assignment_posts_manually(base, cid, headers, args.assignment_id)
    if manual is None:  # a failed read is never "no" (#580)
        report_posting(None, updated=updated, aid=args.assignment_id)
    elif updated - sent_grades_posted:  # already-posted grades were named above (#603)
        report_posting(manual, updated=updated - sent_grades_posted, aid=args.assignment_id)
    return True


# #596, #604: a review hold this run made, dropped if the run ends before sending anything.
_HOLD: dict = {}


@_cr.stops_plainly
def main() -> int:
    _HOLD.clear()
    with _out.running("grader_push.py", _REASONS):
        try:
            return _main()
        finally:
            _drop_unused_review_hold()


_RESULTS = {"sent": (_out.DONE, None), "confirmed": (_out.DONE, "found_in_canvas"),
            "refused": (_out.NOT_DONE, "canvas_refused"), "busy": (_out.NOT_DONE, "canvas_busy"),
            "no answer": (_out.NOT_DONE, "canvas_busy")}


def _json_outcome(ident: str, outcome: str, answered: bool, reason: str | None = None) -> None:
    """--json: how one send_once ended."""
    result, code = _RESULTS.get(outcome) or (
        _out.UNSURE, "not_confirmed" if answered else "connection_dropped")
    _out.ended(ident, result, (reason or code) if result == _out.DONE else code)


def _json_grade(grade: str) -> str | None:
    """--json: a grade, or None for anything else typed there, which could hold a name."""
    return grade if normalize_grade(grade)[0] not in ("unknown", "empty") else None


def grade_problem(grade: str, existing: dict, grading_type: str, points_possible,
                  allow_lower: bool) -> str | None:
    """--json: the reason the sending loop won't send this grade, in its order; None when
    it will."""
    status, _ = validate_grade_for_grading_type(grade, grading_type)
    refused = {"sentinel": "not_a_grade", "invalid": "grade_invalid", "not_graded": "assignment_not_graded"}
    if status in refused:
        return refused[status]
    if points_problem(grade, grading_type, points_possible):
        return "outside_points"
    verdict, _ = direction_check(existing.get("grade"), existing.get("score"), grade,
                                 existing.get("entered_score"))
    if verdict == "regression":
        return None if allow_lower else "would_lower"
    return "grade_cannot_compare" if verdict in ("mismatch", "unknown") else None


def _hold_for_review(args, base: str, cid: str, headers: dict) -> bool:
    """Hold the assignment on manual posting, so what's sent stays hidden from students
    until the instructor posts it. False when it couldn't: nothing may be sent then."""
    from grader_post_policy import SWITCHED, ensure_review_hold
    held_ok, held_msg = ensure_review_hold(base, cid, headers, args.assignment_id, ".canvas")
    if not held_ok:
        _out.refuse("hold_failed")
        print(f"⛔ Could not hold grades for review: {held_msg}. Nothing was written. "
              "Fix the cause, or re-run with --publish-now to post straight to students.",
              file=sys.stderr)
        return False
    if held_msg.startswith(SWITCHED):  # this run made the review hold
        _HOLD.update(switched=True, base=base, cid=cid, headers=headers,
                     aid=args.assignment_id, state_dir=".canvas")
    print(f"📝 Review hold: {held_msg}.")
    return True


def _drop_unused_review_hold() -> None:
    """#596 part 3: the review hold switches the assignment to MANUAL posting before
    the run's other checks, so a run they stop (a refused regrade, a review gate, a
    crash) left the switch behind for the instructor to put back by hand. Once any
    grade or comment has been sent the review hold stays: hidden is the safe side.
    Deleting comments (taking back, replacing) shows students nothing new, so it
    doesn't count as sent."""
    h = dict(_HOLD)
    _HOLD.clear()
    if not h.get("switched") or h.get("sent"):
        return
    from grader_post_policy import drop_unused_review_hold
    try:
        ok, msg = drop_unused_review_hold(h["base"], h["cid"], h["headers"], h["aid"], h["state_dir"])
    except Exception as e:  # noqa: BLE001 — report it; the record stays for --restore
        ok, msg = False, str(e)
    if ok:
        print("✓ No grade or comment was sent to Canvas, so the assignment is back to "
              "posting grades automatically, as it was before this run.")
    else:
        _out.notice("still_manual")
        print(f"⚠️  No grade or comment was sent to Canvas, but switching the assignment back to "
              f"automatic posting didn't work ({msg}). It's still on manual posting: "
              f"grader_post_policy.py --assignment-id {h['aid']} --restore --apply "
              "switches it back.", file=sys.stderr)


def _main() -> int:
    force_utf8_console()  # Fix issue #123 — Windows cp1252 console crash

    ap = argparse.ArgumentParser(description="Update grades and comments in Canvas (LOCAL, gated).",
        # Whole flags only: grade_guardian matches them by name, so `--upd` must not
        # reach Canvas as --update without the instructor's pop-up (#493).
        allow_abbrev=False)
    ap.add_argument("--version", action="version", version=f"canvas-toolbox {__version__}")
    ap.add_argument("--challenge-dir", required=True,
                    help="Convention base path (e.g. grading/kc1). Holds .review.csv, feedback/, etc.")
    ap.add_argument("--assignment-id",
                    help="Canvas assignment id (required for --update / dry-run / --test-user)")
    ap.add_argument("--review", default=".review.csv",
                    help="Review sheet path, relative to --challenge-dir. Use distinct sheets per output "
                         "in multi-output assignments. Default: .review.csv")
    ap.add_argument("--prefix", default=None,
                    help="Key prefix for the feedback files to gate on (auto-invalidate mtime check). "
                         "Default: uppercased basename of --challenge-dir, or, if no comment file "
                         "matches that, the one prefix the comment files in feedback/ share.")
    add_update_flag(ap, action="store_true",
                    help="Actually write to Canvas (default: dry-run). Refuses without --mark-reviewed.")
    ap.add_argument("--post", action="store_true",
                    help="After updating grades in Canvas, post grades via the Gradebook 'Post "
                         "grades' action (GraphQL postAssignmentGrades). Needed when the assignment "
                         "uses a MANUAL posting policy — otherwise grades are entered but hidden "
                         "from students and read as 'needs grading' (issue #199).")
    ap.add_argument("--publish-now", action="store_true",
                    help="Skip the default review-first draft: do NOT hold the assignment on "
                         "MANUAL posting, so grades and comments are student-visible the "
                         "moment they are written (on an AUTOMATIC-policy assignment). "
                         "Without this flag --update holds first; post grades with "
                         "grader_post_policy.py --release --apply after reviewing in SpeedGrader.")
    ap.add_argument("--yes", action="store_true",
                    help="Skip the terminal confirmation prompt — honored on ALL paths, "
                         "including the AI-drafted (LLM-comment) --mark-reviewed / --update "
                         "path (#264). The human gate is no longer a terminal keystroke "
                         "but the grade_guardian 'ask' permission prompt on the Canvas write; the "
                         "agent shows the review surface in-chat and the instructor "
                         "approves in a reply, then clicks the prompt.")
    ap.add_argument("--allow-enrolled", action="store_true",
                    help="Not needed to grade a course with students (#967); overrides a can't-check refusal only on the instructor's explicit say-so.")
    ap.add_argument("--test-user", type=int,
                    help="Validate the API path: send ONE sample grade+comment to this user_id "
                         "(e.g. Canvas's Test Student).")
    ap.add_argument("--grade",
                    help="Grade to use with --test-user (default: the assignment's full points in Canvas; "
                         "any grade is checked against them).")
    ap.add_argument("--mark-reviewed", action="store_true",
                    help="Confirm you've reviewed all comments + scores. Required before --update. "
                         "Auto-invalidates if any comment file changes after.")
    ap.add_argument("--force", action="store_true",
                    help="Re-send keys already in the per-assignment log, .push_log.md (default: skip keys already sent).")
    ap.add_argument("--default-comment", default="",
                    help="Comment to send when a row's feedback file has no '## Comment to student' block "
                         "(e.g. a short line for a completion-only output).")
    ap.add_argument("--grade-only", action="store_true",
                    help="Send the grade with NO comment (e.g. the consequential layer in a multi-output flow).")
    ap.add_argument("--comments-only", action="store_true",
                    help="Send comments with NO grade change — add or FIX feedback on ALREADY-GRADED "
                         "work without touching the grade. Bypasses the regrade gate (you're not "
                         "re-grading) and replaces the earlier comment for the same key on the same "
                         "attempt (deletes the old, sends a fresh one) so re-runs never stack. Still requires the grade_guardian "
                         "pop-up. Mutually exclusive with --grade-only.")
    ap.add_argument("--roster-csv",
                    help="Send comment-only to students BY user_id — a CSV with a `user_id` column "
                         "plus a `comment` (inline) or `comment_file` (path) column. Reaches "
                         "NON-SUBMITTERS (a 0 / no-submission student the file-keyed run can't see, "
                         "since they have no submission file). Grade untouched; still gated by the "
                         "guardian pop-up; idempotent (a logged user is skipped unless --force).")
    ap.add_argument("--disclosure", default=None, choices=OWN_WORDS_CHOICES,
                    help="Which provenance tag to append to drafted comments: "
                         "'ai' (AI drafted the grade + comment), 'hybrid' (a script "
                         "computed the grade, AI drafted the comment), 'script' "
                         "(script graded, no AI in the comment), 'instructor' (the instructor "
                         "wrote the words: no tag; only with --roster-csv). Default: 'ai', or "
                         "$CANVAS_DISCLOSURE_DEFAULT if set.")
    ap.add_argument("--include-inactive", action="store_true",
                    help="Issue #61: by default the students updated exclude Canvas's Test Student + "
                         "inactive/withdrawn/completed/rejected enrollments. Pass this flag for the "
                         "rare intentional case (e.g. posting a final grade to a student who withdrew).")
    ap.add_argument("--no-collision-check", action="store_true",
                    help="Issue #62: SKIP the comment-collision guard that runs before comments are sent. By default, grader_push "
                         "checks each row it is about to send for existing submission_comments and warns if any "
                         "comment from a different author exists within --collision-window-days. The "
                         "guard runs through the FERPA-safe deid layer (#65) — no author_name reaches "
                         "console. --grade-only runs always skip the check (no comment risk).")
    ap.add_argument("--collision-window-days", type=int, default=14,
                    help="Issue #62: how many days back the collision guard looks. Default: 14.")
    ap.add_argument("--skip-if-student-replied", action="store_true",
                    help="Issue #62: if the LATEST comment in a thread is from the student (author "
                         "role 'self'), drop that row from the plan — the student has already "
                         "responded to prior feedback; new comments here add noise.")
    ap.add_argument("--allow-collisions", action="store_true",
                    help="Issue #62: bypass the collision-confirmation prompt. The plan still prints "
                         "the warnings; this flag just skips the explicit 'type collisions to confirm' "
                         "interactive step.")
    ap.add_argument("--no-lock-check", action="store_true",
                    help="Issue #63: skip the availability-aware warning. By default, grader_push "
                         "fetches the assignment's lock_at + unlock_at and warns if a comment "
                         "contains resubmit-style language (resubmit / redo / use the new "
                         "template / wrong file / etc.) while the assignment is locked or has not "
                         "yet unlocked — students can't act on the guidance.")
    ap.add_argument("--allow-locked-resubmit", action="store_true",
                    help="Issue #63: bypass the lock-check confirmation. The warnings still print; "
                         "this flag just skips the interactive 'type locked to confirm' step.")
    ap.add_argument("--retract", action="store_true",
                    help="Issue #63: DELETE previously sent comments for this assignment via "
                         "/courses/:cid/assignments/:aid/submissions/:uid/comments/:cid. Reads the "
                         "tracked comment_ids from .push_log.md (recorded automatically every time "
                         "comments are sent). Use --retract-keys to scope. WRITE path — same gates apply "
                         "(--mark-reviewed not required for retract; canvas_course_guard still "
                         "enforces; default is dry-run unless --update is also passed).")
    ap.add_argument("--retract-keys", default=None,
                    help="Issue #63: comma-separated list of keys to retract (default: all keys "
                         "for this assignment in .push_log.md). Has no effect without --retract.")
    ap.add_argument("--no-hold-tokens", action="store_true",
                    help="Issue #72: ignore `· HOLD_<DIM>` markers in per-student feedback "
                         "headings. By default, a heading like '# KEY · 4 · UPDATES · HOLD_HOURS' "
                         "causes grader_push to SEND the comment but WITHHOLD the grade write "
                         "(student must reply with the missing self-reported value first). "
                         "Pass this flag for cohorts where the convention doesn't apply.")
    ap.add_argument("--allow-single-pass", action="store_true",
                    help="Issue #95: explicit opt-out from the 3-pass consensus gate. By default, "
                         "--mark-reviewed refuses to mark an LLM-graded run reviewed unless "
                         "feedback/_consensus.csv exists AND is at least as fresh as the newest "
                         "feedback/_grader*.csv (so the consensus reflects the current grader "
                         "passes, not a stale prior run). Pass this flag for the rare intentional "
                         "case (e.g. a calibration cohort already gated by --mark-calibrated, or "
                         "a one-off where the operator has explicitly accepted single-pass risk).")
    ap.add_argument("--allow-bad-disclosure-tags", action="store_true",
                    help="Issue #207: explicit opt-out from the disclosure-tag validator. By "
                         "default, grader_push refuses to send comments when a per-student comment file "
                         "carries a deprecated disclosure tag (an older emoji/underscore format), "
                         "because the canonical tag would get stacked on top of it at send-time. "
                         "Pass this flag to send anyway (rare; the stale tag stays in the "
                         "student-visible comment).")
    ap.add_argument("--regrade", action="store_true",
                    help="Re-grade RESUBMISSIONS only (submitted_at > graded_at). Default "
                         "REFUSES any already-graded submission so a re-run never stacks a "
                         "second grader comment (Canvas appends, never replaces — the "
                         "4-comments-per-student bug). --regrade admits ONLY genuine "
                         "resubmissions (not unchanged already-graded work), and supersedes "
                         "the prior grader comment (deletes it, then sends ONE) instead of "
                         "stacking. Grade value updates as normal.")
    ap.add_argument("--auto-fix-workflow", action="store_true",
                    help="Issue #226: after updating grades in Canvas, if a grade just sent is still "
                         "workflow_state 'submitted' (Canvas didn't transition — common after a "
                         "resubmission), idempotently send the SAME grade again to force "
                         "'submitted' -> 'graded'. Never changes a grade value.")
    ap.add_argument("--allow-lower", action="store_true",
                    help="Issue #96: explicit opt-out from the regression-direction gate. By "
                         "default, grader_push refuses to LOWER an existing non-empty Canvas grade "
                         "(numeric / letter / pass-fail aware). A regression skips the row and "
                         "logs '[REGRESSION] uid X: existing → new'. Raising a grade or filling "
                         "an empty grade is unaffected. Pass this flag when a re-grade legitimately "
                         "needs to lower (e.g. an academic-integrity reversal). The bypass is "
                         "logged per row so the audit trail shows the intentional regrade.")
    ap.add_argument("--json", action="store_true",
                    help="Print the preview, the result or the refusal as JSON, for a program to "
                         "read; the messages go to stderr. Rows by code, no comment text.")
    args = ap.parse_args()
    note_old_flag()
    if args.json and args.mark_reviewed:
        ap.error("--json is for a preview or an update, not --mark-reviewed")
    _out.start(args.json)
    _out.about(assignment_id=args.assignment_id)
    if args.comments_only and args.grade_only:
        _out.refuse("options_conflict")
        print("⛔ --comments-only and --grade-only are opposites — pick one.", file=sys.stderr)
        return 1
    disclosure_kind = resolve_disclosure_kind(args.disclosure)
    if disclosure_kind == INSTRUCTOR_WROTE and not args.roster_csv:
        _out.refuse("options_conflict")
        print("⛔ --disclosure instructor is only for the instructor's own words to named students "
              "(--roster-csv). These comments come from the AI grader's feedback files, so they "
              "keep their disclosure tag. Nothing was sent.", file=sys.stderr)
        return 1

    challenge = resolve_challenge_dir(args.challenge_dir, verb="updating grades in Canvas from")
    if not challenge.is_dir():
        _out.refuse("folder_not_found")
        print(f"--challenge-dir {challenge} does not exist.", file=sys.stderr)
        return 1
    fbdir = challenge / "feedback"
    # #589: the retract and class-list comment paths don't read comment files.
    prefix, prefix_msg, prefix_stop = resolve_prefix(args.prefix, challenge.name, fbdir)
    if prefix_stop and not (args.retract or args.roster_csv):
        _out.refuse("prefix_unclear")
        print(prefix_msg, file=sys.stderr)
        return 1
    if prefix_msg and not prefix_stop:
        print(prefix_msg)
    reviewed = challenge / ".reviewed"

    # --- mark-reviewed mode (no Canvas call) ---
    # Issue #46: detect value-only / human-graded mode (no per-student comment
    # files exist — typical for the dual-push pattern's value-only output, or
    # any TA-graded run where the instructor only posts the consequential
    # number). Switch the review surface to .review*.csv + _gradebook_actuals.csv
    # instead of pointing at _all_comments.md + per-student .md files that
    # don't exist.
    if args.mark_reviewed:
        comment_files = list(fbdir.glob(f"{prefix}-*.md"))
        review_csvs = sorted(challenge.glob(".review*.csv"))
        actuals = fbdir / "_gradebook_actuals.csv"

        if comment_files:
            # LLM-comment run — original messaging
            n = len(comment_files)

            # Issue #95: consensus-presence + freshness gate. An LLM-graded run
            # without _consensus.csv (or with a stale one that predates the
            # newest _grader*.csv) means the 3-pass consensus protocol either
            # never ran or doesn't reflect the current grader output. Refuse
            # unless the operator explicitly opted out via --allow-single-pass.
            # Bypass on calibration runs is implicit: the .calibrated marker
            # already gates --bulk; --single calibration cohorts hit a
            # different review surface and aren't this path.
            if not args.allow_single_pass:
                gate, grader_csvs = consensus_gate_status(fbdir)
                if gate == "missing":
                    print(f"\n⛔ {fbdir.relative_to(challenge)}/_consensus.csv is missing.",
                          file=sys.stderr)
                    print("   The 3-pass consensus protocol either never ran or "
                          "its output was deleted.", file=sys.stderr)
                    print(f"   Found {len(grader_csvs)} grader pass(es): "
                          f"{[g.name for g in grader_csvs]}", file=sys.stderr)
                    print("   Fix: run `uv run python lib/tools/grader_consensus.py "
                          f"--challenge-dir {args.challenge_dir}` (after producing the "
                          "missing passes; grader_grade --bulk runs 3 by default).",
                          file=sys.stderr)
                    print("   Bypass (rare; logged): re-run with --allow-single-pass "
                          "to accept the risk.", file=sys.stderr)
                    return 1
                if gate == "stale":
                    print(f"\n⛔ {fbdir.relative_to(challenge)}/_consensus.csv is "
                          f"older than the newest _grader*.csv — stale consensus.",
                          file=sys.stderr)
                    print("   A grader pass was re-run after consensus was computed. "
                          "Re-run consensus so it reflects the current passes.",
                          file=sys.stderr)
                    print("   Fix: `uv run python lib/tools/grader_consensus.py "
                          f"--challenge-dir {args.challenge_dir}`", file=sys.stderr)
                    print("   Bypass: --allow-single-pass.", file=sys.stderr)
                    return 1
            else:
                print(f"⚠️  --allow-single-pass: skipping the consensus-presence/freshness gate "
                      f"for {fbdir.relative_to(challenge)}/. "
                      "Single-pass grading bypasses the inter-rater-reliability check.")

            print(f"You are confirming you reviewed all {n} comments + scores in {fbdir}/")
            print(f"(the overall {fbdir}/_all_comments.md and each per-student {prefix}-*.md justification).")
        elif review_csvs:
            # Value-only / human-graded run — point at the actual review surface
            print(f"You are confirming you reviewed the value-only grades to send for {fbdir.parent.name}:")
            # Issue #74: don't rebind the loop var as `csv` — that shadows
            # the module import and crashes the main push path further down.
            for rcsv in review_csvs:
                print(f"  • {rcsv.name}  ({rcsv.stat().st_size} bytes)")
            if actuals.exists():
                print(f"  • {actuals.relative_to(challenge)}  (reconcile evidence)")
            print("\n  (No per-student comment files in this run — this is the "
                  "value-only / human-graded path. The mtime auto-invalidation "
                  "gate will watch these CSV files instead of comment .md files.)")
        else:
            # Neither comment .md files nor .review*.csv — operator may have
            # skipped reidentify. Refuse loudly so they don't accidentally
            # mark-reviewed an empty review surface.
            print(f"\n⛔ Nothing to review. Neither comment files ({prefix}-*.md) "
                  f"nor .review*.csv exist in {challenge}/.", file=sys.stderr)
            print("   Run grader_consensus + grader_reidentify first to produce "
                  "a review surface.", file=sys.stderr)
            return 1

        # Chat-approval model (#264): --yes is HONORED on the AI-drafted path.
        # The human-in-the-loop no longer happens as a terminal keystroke here
        # (that dead-ended non-technical faculty at a shell). Instead the agent
        # shows the review surface in the conversation, the instructor approves in
        # a reply, and the agent runs --mark-reviewed --yes. The .reviewed marker
        # is a staleness guard (#46), not the attestation; the hard human gate is
        # the grade_guardian 'ask' permission prompt on the --update write.
        if not args.yes and not require_typed_confirmation("\nType 'reviewed' to confirm: ", "reviewed"):
            print("Not marked.")
            return 1
        reviewed.write_text("reviewed\n", encoding="utf-8")
        print(f"Marked reviewed -> {reviewed}. You can now run --update.")
        return 0

    tok, cid, base = _env_canvas()
    for var, val in (("CANVAS_API_TOKEN", tok), ("CANVAS_BASE_URL", base), ("CANVAS_COURSE_ID", cid)):
        if not val:
            _out.refuse("settings_missing")
            print(f"Missing {var} in .env", file=sys.stderr)
            return 1
    headers = {"Authorization": f"Bearer {tok}"}
    _out.about(course_id=cid)

    if not args.assignment_id:
        _out.refuse("assignment_missing")
        print("--assignment-id is required to update Canvas, dry-run or test.", file=sys.stderr)
        return 1

    # canvas_course_guard: a course with students is expected for grades (#967)
    if args.update or args.test_user is not None:
        with _out.refusing("course_refused"):
            guard_enforce(base, headers, cid, mode="write", allow_override=args.allow_enrolled,
                          grading=True)

    # Review-first draft is the default: hold the assignment on MANUAL posting so what
    # we write is visible in SpeedGrader but hidden from students until released
    # (grader_post_policy.py --release). Fails closed if the policy can't be read.
    # Comments by user id make it themselves, only when a comment needs hiding (#936).
    review_first = args.update and args.test_user is None and not (args.publish_now or args.post)
    if review_first and not args.roster_csv and not _hold_for_review(args, base, cid, headers):
        return 1

    # --- roster-keyed comments (#269): reach students BY user_id, incl. non-submitters ---
    # The file-keyed .review.csv path can't see a student with no submission; this posts
    # comment-only straight to /submissions/<user_id>. Grade untouched; guardian pop-up gates it.
    if args.roster_csv:
        return push_roster_comments(
            args, base, cid, headers, challenge, disclosure_kind,
            hold=(lambda: _hold_for_review(args, base, cid, headers)) if review_first else None)

    # --- one-shot Test Student validation ---
    if args.test_user is not None:
        # The grade comes from the assignment's points in Canvas, never a fixed number.
        try:
            tmeta = fetch_assignment_lock_state(base, cid, headers, args.assignment_id)
        except requests.RequestException:
            _out.refuse("canvas_unreachable")
            print("⛔ Couldn't read the assignment from Canvas, so its points can't be "
                  "checked. Nothing was sent.", file=sys.stderr)
            return 2
        pp = tmeta.get("points_possible")
        grade = args.grade or (f"{float(pp):g}" if pp is not None else "")
        bad = points_problem(grade, tmeta.get("grading_type"), pp) if grade else \
            "the assignment has no points set in Canvas"
        if bad:
            _out.refuse("outside_points")
            print(f"⛔ Test grade not sent: {bad}.", file=sys.stderr)
            return 2
        comment = "" if args.grade_only else (
            "Test comment from the grading tool — please ignore. "
            "Validating that grade + comment are sent correctly (grader_push.py).")
        print(f"TEST update → course {cid}, assignment {args.assignment_id}, user {args.test_user}")
        print(f"  grade={grade}")
        print(f'  comment={chr(34)+comment+chr(34) if comment else "(none — grade only)"}')
        _out.change("test-user", "grade" if args.grade_only else "grade and comment", expected=_json_grade(grade))
        if not args.update:
            _out.preview_ready()
            print("\nDry run — nothing written. Once the instructor approves this, run it with --update --yes.")
            return 0
        if not args.yes:
            if not require_typed_confirmation(
                    f"\nType 'update canvas' to write to user {args.test_user} on LIVE course {cid}: ",
                    "update canvas"):
                _out.refuse("not_confirmed_by_person")
                print("Aborted.")
                return 1
        data: dict[str, str] = {"submission[posted_grade]": grade}
        if comment:
            data["comment[text_comment]"] = comment
        # Sent once, like every grade-and-comment write (#605): no before-count here,
        # so a lost reply is Unsure rather than sent again.
        _out.applying()
        _out.sending("test-user")
        outcome, info, _answered = send_once(base, cid, headers, args.assignment_id,
                                             args.test_user, data,
                                             before=None if comment else 0)
        _json_outcome("test-user", outcome, _answered)
        if outcome == "sent":
            sent = cast(requests.Response, info)
            j = sent.json()
            print(f"  OK — status {sent.status_code}; submission.grade now = {j.get('grade')}")
            return 0
        if outcome == "confirmed":
            print("  OK — Canvas didn't answer; confirmed by reading it back")
            return 0
        why = (f"HTTP {cast(requests.Response, info).status_code}"
               if outcome in ("refused", "busy") else info)
        say_outcome(f"user {args.test_user}", outcome, why)
        return 2

    review = challenge / args.review
    if not review.exists():
        _out.refuse("review_sheet_missing")
        print(f"No {review} — run grader_reidentify.py first, then set final_grade column.",
              file=sys.stderr)
        return 1

    # idempotency: keys already in the per-assignment push log are skipped unless --force.
    log = challenge / ".push_log.md"
    _logtext = log.read_text(encoding="utf-8") if log.exists() else ""
    pushed_keys = keys_pushed_in_log(_logtext, args.assignment_id)

    # Issue #63 retract mode: parse the per-assignment comment-id log and
    # DELETE matching submission_comments. Runs BEFORE the normal push
    # plan-build so the operator can retract + re-push in two passes.
    if args.retract:
        return _retract_main(base, cid, headers, args, log, prefix)

    rows = list(csv.DictReader(review.open(encoding="utf-8")))

    # Issue #100: read group_context from .fetch_log.json (written by
    # grader_fetch on group assignments). Used below to filter mirror
    # rows (shared-grade mode → Canvas distributes from the rep) and
    # to set comment[group_comment]=true on rep pushes.
    group_context: dict | None = None
    fetch_log_path = challenge / ".fetch_log.json"
    if fetch_log_path.exists():
        try:
            fl = json.loads(fetch_log_path.read_text(encoding="utf-8"))
            group_context = fl.get("group_context")
        except (json.JSONDecodeError, OSError):
            group_context = None

    # Filter mirror rows for shared-grade group assignments. Rows whose
    # operator left final_grade blank get dropped (Canvas distributes
    # the rep's grade); rows where the operator set final_grade are
    # refused below (#677).
    is_shared_group_mode = bool(
        group_context and not group_context.get("grade_group_students_individually")
    )
    dropped_mirror_rows: list[dict] = []
    if is_shared_group_mode:
        rows, dropped_mirror_rows = filter_group_mirror_rows(rows, group_context)
        if dropped_mirror_rows:
            _out.notice("group_members")
            print(f"Issue #100: {len(dropped_mirror_rows)} mirrored group-member "
                  f"row(s) dropped from the plan (shared-grade mode — Canvas "
                  f"distributes the representative's grade + comment to them).")
        # #677: Canvas gives a grade sent for any member to the whole group
        # (grade_student grades every member unless the assignment grades students
        # individually), so a member's own grade would regrade the group. Refused.
        own = [r for r in rows if is_group_mirror_row(r) and (r.get("final_grade") or "").strip()]
        if own and not args.comments_only:
            _out.refuse("group_member_grade")
            print("\n⛔ On this assignment the group shares one grade, and Canvas gives a grade "
                  "sent for any member to the whole group. These members have their own grade "
                  "in the review sheet, so nothing was sent:", file=sys.stderr)
            for r in own:
                print(f"   {r.get('key')} (in the group of {r['group_mirror_of'].strip()}): "
                      f"{r['final_grade'].strip()}", file=sys.stderr)
            print("   To give them the group's grade, clear their grade in the review sheet. To "
                  "give them a different grade, the assignment has to grade students "
                  "individually in Canvas (a setting for every group); after that, bring the "
                  "submissions in again from Canvas so the grading folder knows, and grade each member. "
                  "A changed review sheet needs a new review; then run this again.", file=sys.stderr)
            return 2

    # Issue #100: build a key → row lookup so the push loop can check
    # `group_mirror_of` (for setting comment[group_comment]=true on rep
    # rows in shared-grade mode).
    key_to_row: dict[str, dict] = {r.get("key", ""): r for r in rows}

    subs = fetch_submissions(base, cid, headers, args.assignment_id)

    # Issue #61: default-exclude Test Student + inactive/withdrawn enrollments.
    excluded_test: list[int] = []
    excluded_inactive: list[tuple[int, str]] = []
    if not args.include_inactive:
        active_set, inactive_map, test_id = fetch_active_filter(base, cid, headers)
        kept: list[dict] = []
        for s in subs:
            sid = int(s["user_id"])
            if test_id is not None and sid == test_id:
                excluded_test.append(sid)
                continue
            if sid in inactive_map:
                excluded_inactive.append((sid, inactive_map[sid]))
                continue
            if sid not in active_set:
                # Not Test Student, not currently inactive — but also not an
                # active StudentEnrollment (could be observer / designer / a
                # dropped enrollment not yet propagated). Skip and report.
                excluded_inactive.append((sid, "no_active_student_enrollment"))
                continue
            kept.append(s)
        subs = kept

    _skip_n = sum(already_pushed(k, pushed_keys, args) for k in pushed_keys)
    extra = (f"; {_skip_n} already sent (skip unless --force)" if _skip_n else "")
    print(f"Assignment {args.assignment_id}: {len(subs)} Canvas submissions, "
          f"{len(rows)} review rows{extra}\n")

    # Issue #96: index existing Canvas grades by uid for the regression gate.
    # fetch_submissions now includes `grade` (display string) + `score` (numeric)
    # per row. The push loop looks up by uid to print before → after and refuse
    # silent regressions (lower-direction grade writes).
    existing_by_uid: dict[int, dict] = {
        int(s["user_id"]): {"grade": s.get("grade"), "score": s.get("score"),
                            "entered_score": s.get("entered_score"),
                            "graded_at": s.get("graded_at"),
                            "submitted_at": s.get("submitted_at"),
                            "workflow_state": s.get("workflow_state"),
                            "attempt": s.get("attempt"),
                            "posted_at": s.get("posted_at"),
                            "rubric_assessment": s.get("rubric_assessment")}
        for s in subs if s.get("user_id") is not None
    }

    # Surface what was filtered so the operator sees it BEFORE the plan.
    if excluded_test or excluded_inactive:
        print(f"  excluded by default (issue #61; pass --include-inactive to keep):")
        if excluded_test:
            print(f"    Test Student:           user_id={excluded_test[0]} (1 row)")
        if excluded_inactive:
            by_state: dict[str, list[int]] = {}
            for xuid, state in excluded_inactive:
                by_state.setdefault(state, []).append(xuid)
            for state in sorted(by_state):
                ids = by_state[state]
                preview = ", ".join(str(u) for u in ids[:5])
                more = f", +{len(ids) - 5} more" if len(ids) > 5 else ""
                print(f"    {state:<22} user_ids=[{preview}{more}]  ({len(ids)} row{'s' if len(ids) != 1 else ''})")
        print()

    # Issue #72: scan the comment-file headings once for HOLD_<DIM> markers
    # (e.g. '# KEY · 4 · UPDATES · HOLD_HOURS'). Held rows post the comment
    # but WITHHOLD the grade write until the operator clears the token.
    hold_by_key: dict[str, str] = {}
    if not args.no_hold_tokens and not args.grade_only:
        for r in rows:
            ff = resolve_feedback_file(challenge, r.get("feedback_file", "") or "")  # #228
            if not ff:
                continue
            hold_tok = extract_hold_token(ff)
            if hold_tok:
                hold_by_key[r.get("key", "")] = hold_tok

    plan = []
    why_not: dict[str, str] = {}  # --json: why a row won't be sent
    regrade_skipped = 0
    for r in rows:
        key = r.get("key", "")
        grade = (r.get("final_grade") or "").strip() or (r.get("recommended_score") or "").strip()
        # Issue: feedback_file paths in .review.csv are relative to challenge dir,
        # but comment_for() uses Path() relative to CWD. Resolve them here.
        feedback_file = resolve_feedback_file(challenge, r.get("feedback_file", ""))  # #228
        comment = "" if args.grade_only else row_comment(
            feedback_file, disclosure_kind, args.default_comment)
        uid = resolve_user_id(r.get("submission_file", ""), subs)
        done = already_pushed(key, pushed_keys, args)
        # Duplicate-comment Andon + resubmission-only re-grade: default refuses any
        # already-graded submission; --regrade admits ONLY resubmissions (not
        # unchanged already-graded work). Canvas appends comments; re-runs stack them.
        _sub_state = classify_submission_state(
            existing_by_uid.get(uid, {}) if uid is not None else {})
        gate_ok, gate_reason = regrade_gate(_sub_state, args.regrade)
        if args.comments_only:
            # Comments-only: no grade needed, and the regrade gate (already-graded)
            # does not apply — we're adding/fixing feedback, not re-grading. Supersede
            # (below) deletes any prior grader comment so re-runs never stack.
            ok = bool(comment and uid) and not done
        else:
            ok = bool(grade and uid and (comment or args.grade_only)) and not done and gate_ok
        plan.append((key, uid, grade, comment, ok))
        hold = hold_by_key.get(key)
        fence_note = "" if args.grade_only else unclosed_fence_note(feedback_file)
        if done:
            mark, why = "done", "  (already sent)"
            why_not[key] = "already_sent"
        elif fence_note:
            mark, why = "SKIP", "  (a code block in the comment isn't closed)"
            why_not[key] = "comment_unclosed"
        elif not gate_ok and not args.comments_only:
            regrade_skipped += 1
            mark, why = "SKIP", f"  ({gate_reason})"
            why_not[key] = "already_graded"
        elif hold:
            mark, why = "HOLD", f"  ({hold} — comment will be sent; grade withheld)"
        elif ok:
            mark, why = "OK ", ""
        else:
            if args.comments_only:
                reason = "no match" if not uid else "no comment"
            else:
                reason = "no match" if not uid else "no grade" if not grade else "no comment"
            mark, why = "SKIP", f"  ({reason})"
            why_not[key] = reason.replace(" ", "_")
        # FERPA-safe console: key, grade, matched?, comment preview — NO names
        print(f"  [{mark}] {key}: grade={grade or '—'}  matched={'yes' if uid else 'NO'}  "
              f"comment=\"{comment[:50].replace(chr(10), ' ')}…\"{why}")
        if not args.grade_only:
            if fence_note:
                print(f"        {fence_note}")
            elif comment and (warn := heading_in_code_warning(feedback_file)):
                print(f"        {warn}")
            left_out = sections_after_comment(feedback_file)
            if left_out:
                print(f"        not sent to the student (after the comment): {', '.join(left_out)}")
                if not comment_for(feedback_file):
                    print(f"        {_EMPTY_COMMENT_HINT}")

    if regrade_skipped:
        print(f"\n⛔ {regrade_skipped} row(s) SKIPPED — already graded in Canvas. Default mode "
              "never re-comments/re-grades (Canvas APPENDS comments; re-runs stack them — the "
              "4-comments-per-student bug). Pass --regrade to update grades on resubmissions/corrections.")
        print("   To ADD or FIX comments on already-graded work WITHOUT changing the grade, "
              "use --comments-only (supersede-safe; grades untouched).")

    # ---- Issue #63 part 1: availability awareness ------------------------
    # ---- Issue #99: grading_type capture for posted_grade validation -----
    # Both checks read /assignments/:aid; one fetch serves both. Lifted out
    # of the lock-check conditional because #99's validator needs
    # grading_type even on --grade-only / --no-lock-check pushes (those are
    # the most coercion-prone: a sentinel string on a pass_fail assignment
    # silently became `incomplete` in the DS 250 lived incident).
    locked_resubmit_keys: list[tuple[str, str]] = []
    lock_state: dict = {}
    try:
        lock_state = fetch_assignment_lock_state(base, cid, headers, args.assignment_id)
    except requests.RequestException as e:
        why = _cr.why_unread(e)
        if not args.comments_only:
            # Points come from the assignment in Canvas; without it no grade can be checked.
            _out.refuse("canvas_unreachable")
            print(f"⛔ Couldn't read assignment {args.assignment_id} from Canvas ({why}), so "
                  "its points can't be checked. Nothing was sent. Try again in a few minutes.",
                  file=sys.stderr)
            return 2
        print(f"WARN: couldn't read the assignment from Canvas ({why}); lock-state checks "
              "disabled.", file=sys.stderr)
        lock_state = {"locked_now": False, "grading_type": "", "submission_types": []}
    # #677: the group setting the grading folder was brought in with must still be
    # Canvas's. Switched to one grade per group since, every member's row would be sent
    # and the last one sent would set the whole group's grade.
    if "group_category_id" in lock_state and not args.comments_only:
        shared_now = bool(lock_state["group_category_id"]) and \
            not lock_state["grade_group_students_individually"]
        if shared_now != is_shared_group_mode:
            now = ("gives each group one grade" if shared_now
                   else "grades each student on their own")
            _out.refuse("group_setting_changed")
            print(f"⛔ In Canvas this assignment now {now}, which isn't how it was when the "
                  "submissions were brought in. Nothing was sent. Bring the submissions in "
                  "again from Canvas so the grading folder matches, then run this again.",
                  file=sys.stderr)
            return 2
    grading_type = (lock_state.get("grading_type") or "").strip()
    marks_by_key: dict[str, dict] = {}  # #667: the rubric marks sent with each grade
    if not args.comments_only:
        problems = []
        why = rubric_disagreement(lock_state)
        if why:
            problems.append(why)
        problems += rubric_md_mismatches(challenge / "RUBRIC.md", lock_state.get("rubric") or [])
        if problems:
            _out.refuse("points_differ")
            print("\n⛔ Points come from the assignment and its rubric in Canvas, and these "
                  "don't match. Nothing was sent:", file=sys.stderr)
            for p in problems:
                print(f"   - {p}", file=sys.stderr)
            print("   Fix it in Canvas, or bring the Canvas rubric in again with "
                  "grader_rubric_fetch.py (move the old RUBRIC.md aside first).", file=sys.stderr)
            return 2
        gaps = rubric_gaps_before_sending(challenge, lock_state)
        if gaps:
            _out.refuse("rubric_incomplete")
            print(RUBRIC_GAPS_HEAD.format(done="Nothing was sent"), file=sys.stderr)
            for g in gaps:
                print(f"   - {g}", file=sys.stderr)
            print(RUBRIC_GAPS_FIX, file=sys.stderr)
            return 2
        # #666: on an assignment graded from its rubric, each grade is the sum of the
        # student's rubric marks (feedback/_marks.csv, which the review can change).
        if rmarks.marks_required(challenge / "RUBRIC.md", lock_state):
            explicit = {(r.get("key") or "") for r in rows if (r.get("final_grade") or "").strip()}
            rubric = rubric_ratings(challenge / "RUBRIC.md")

            def _held(g):
                return bool(_SENTINEL_PAREN_RE.match(g.strip())) or g.strip().lower() in _SENTINEL_KEYWORDS
            plan, marks_problems, marks_notes = rmarks.marks_for_sending(
                plan, explicit, fbdir / rmarks.MARKS_FILE, rubric, held=_held)
            # #667: the marks go to Canvas with the grade, so students see them in the
            # rubric. Not with a held grade: a held row sends its comment only.
            sending = {k for k, _u, g, _c, ok in plan
                       if ok and not _held(g) and k not in hold_by_key}
            if sending and not marks_problems:
                marks, _ = rmarks.read_marks(fbdir / rmarks.MARKS_FILE, rubric)
                marks_by_key, marks_problems = rmarks.canvas_marks(
                    {k: m for k, m in marks.items() if k in sending}, lock_state.get("rubric") or [])
            if marks_problems:
                _out.refuse("rubric_marks_differ")
                print("\n⛔ This assignment grades from its rubric in Canvas, so each grade is the "
                      "sum of the student's rubric marks, and these don't fit. Nothing was sent:",
                      file=sys.stderr)
                for p in marks_problems:
                    print(f"   {p}", file=sys.stderr)
                if any("[rubric_marks_unmatched]" in p for p in marks_problems):
                    print("   A rating or criterion in RUBRIC.md isn't named as it is in the "
                          "Canvas rubric. " + RUBRIC_GAPS_FIX.strip(), file=sys.stderr)
                else:
                    print("   Each graded student needs a mark for every criterion in "
                          f"feedback/{rmarks.MARKS_FILE}; to change a grade, change the marks "
                          "(clear the grade typed in the review sheet, or make it the marks' sum).",
                          file=sys.stderr)
                return 2
            for note in marks_notes:
                print(f"  [MARKS] {note}")
            for k in sorted(marks_by_key):
                print(f"  [MARKS] {k}: {marks_by_key[k]['shown']}")

    # Submission-type boundary (#268): grader_push is keyed on submission FILES. A
    # No-Submission column (e.g. "Your Grade") has none — its value grades belong in
    # grader_standing (roster-keyed, no regrade gate). This is the wrong-tool wall an
    # agent otherwise hits as the regrade gate, then thrashes toward --force / the API.
    # Comments CAN attach to any submission object, so --comments-only is still allowed.
    if not args.comments_only and is_no_submission_assignment(lock_state.get("submission_types")):
        st = lock_state.get("submission_types")
        _out.refuse("no_submission_column")
        print(f"\n⛔ Assignment {args.assignment_id} is a No-Submission column "
              f"(submission_types={st}). grader_push is for submission-based work; value "
              "grades on a No-Submission / 'Your Grade' column belong in grader_standing "
              "(roster-keyed, no regrade gate).", file=sys.stderr)
        print("   Use:  grader_standing.py --csv <user_id,grade> --assignment-id "
              f"{args.assignment_id} --update", file=sys.stderr)
        print("   (To send COMMENTS to this column instead, re-run with --comments-only.)",
              file=sys.stderr)
        return 1
    # The resubmit-language check is still gated by the flags; only the
    # underlying fetch was lifted.
    if not args.no_lock_check and not args.grade_only and lock_state.get("locked_now"):
        for r in rows:
            key = r.get("key", "")
            feedback_file = resolve_feedback_file(challenge, r.get("feedback_file", ""))  # #228
            comment = row_comment(feedback_file, disclosure_kind, args.default_comment)
            if comment and comment_has_resubmit_language(comment):
                locked_resubmit_keys.append((key, comment))
    # ---- end availability + grading-type metadata -----------------------

    # ---- Issue #62: pre-push comment-collision guard --------------------
    # Only run when comments will actually be posted. --grade-only pushes
    # are objective + safe (per the issue: "the grade is safe; qualitative
    # comments cause harm"). --no-collision-check opts out explicitly.
    collisions: dict[str, dict] = {}
    # Issue #98: stash the deid'd latest comment alongside the key so the
    # skip-print can surface its scrubbed text inline (operator triage of
    # benign "I resubmitted" replies vs. unanswered questions in one pass).
    student_replied_latest: dict[str, dict] = {}
    if not args.no_collision_check and not args.grade_only and any(p[4] for p in plan):
        try:
            # Lazy import — keeps grader_push standalone if a vendoring user
            # ships the toolkit without the comments adapter for some reason.
            from grader_deidentify_comments import (
                build_role_map,
                deidentify_submission_comments,
                read_known_names,
            )
        except ImportError as e:
            print(f"WARN: collision guard disabled — couldn't import grader_deidentify_comments "
                  f"({e}). Re-run with --no-collision-check to silence.", file=sys.stderr)
        else:
            full_subs = fetch_submissions(base, cid, headers, args.assignment_id,
                                          include_comments=True)
            full_by_uid = {int(s["user_id"]): s for s in full_subs if s.get("user_id") is not None}
            role_map = build_role_map(base, headers, cid)
            namesfile = challenge / ".known_names.txt"
            roster = read_known_names(namesfile)  # without its "#" header (#984)

            for key, uid, _grade, _comment, ok in plan:
                if not ok or uid is None:
                    continue
                sub = full_by_uid.get(int(uid))
                if not sub:
                    continue
                deid_list = deidentify_submission_comments(
                    sub.get("submission_comments") or [],
                    owner_user_id=uid,
                    role_map=role_map,
                    roster=roster,
                )
                others, latest = collision_warnings_for_submission(
                    deid_list, window_days=args.collision_window_days)
                if args.regrade:
                    others = without_own_tagged(others)
                if others:
                    collisions[key] = {"others": others, "latest": latest}
                if latest is not None and latest.get("author_role") == "self":
                    student_replied_latest[key] = latest

    if locked_resubmit_keys:
        print(f"\n  ⚠️  availability guard (issue #63): assignment is locked "
              f"({lock_state.get('reason', 'unknown')}); {len(locked_resubmit_keys)} comment(s) "
              f"contain resubmit-style language students can't act on:")
        for key, comment in locked_resubmit_keys[:5]:
            snippet = comment.replace("\n", " ").strip()
            if len(snippet) > 80:
                snippet = snippet[:77] + "…"
            print(f"    [{key}] \"{snippet}\"")
        if len(locked_resubmit_keys) > 5:
            print(f"    … +{len(locked_resubmit_keys) - 5} more")
        print("    Fix: extend the assignment's lock_at in Canvas, OR retract resubmit guidance "
              "from these rows' feedback files before --update.")

    if collisions:
        print(f"\n  ⚠️  comment-collision guard (issue #62; window={args.collision_window_days}d):")
        for key in sorted(collisions):
            info = collisions[key]
            print(f"    [{key}] {len(info['others'])} recent comment(s) from non-self authors:")
            for c in info["others"][:3]:
                snippet = (c.get("scrubbed_text") or "").replace("\n", " ").strip()
                if len(snippet) > 80:
                    snippet = snippet[:77] + "…"
                print(f"        role={c.get('author_role'):<10} created_at={c.get('created_at')}  "
                      f"comment_id={c.get('comment_id')}  text=\"{snippet}\"")
            if len(info["others"]) > 3:
                print(f"        … +{len(info['others']) - 3} more in window")

    if args.skip_if_student_replied and student_replied_latest:
        print(f"\n  --skip-if-student-replied: dropping {len(student_replied_latest)} row(s) where "
              f"the latest comment is from the student:")
        # Issue #98: surface the de-identified latest comment inline so the
        # operator can triage benign "I resubmitted" replies vs. unanswered
        # questions without a separate grader_deidentify_comments pass. The
        # `latest` dict is already FERPA-scrubbed (it came from
        # deidentify_submission_comments above).
        for k in sorted(student_replied_latest):
            latest_c = student_replied_latest[k]
            snippet = truncate_comment_preview(latest_c.get("scrubbed_text"))
            created = latest_c.get("created_at", "")
            print(f"    [{k}] role=self {created}: \"{snippet}\"")
        plan = [(k, u, g, c, (ok and k not in student_replied_latest))
                for (k, u, g, c, ok) in plan]
    # ---- end collision guard --------------------------------------------

    pushable = [p for p in plan if p[4]]
    extra2 = (f" ({_skip_n} already done, skipped)" if _skip_n else "")
    print(f"\n{len(pushable)}/{len(plan)} ready to send to Canvas{extra2}.")
    not_sent: list[tuple[str, str]] = []
    for key, uid, grade, comment, ok in plan:  # --json: every row, by code
        comment_only = args.comments_only or key in hold_by_key
        in_canvas = (existing_by_uid.get(int(uid)) or {}) if uid else {}
        problem = None if comment_only else grade_problem(
            grade, in_canvas, grading_type, lock_state.get("points_possible"), args.allow_lower)
        code = None if ok else why_not.get(key) or (
            "student_replied" if key in student_replied_latest else "no_match" if not uid
            else "no_comment" if not comment else "no_grade")
        now_grade = in_canvas.get("grade")
        if code or problem:
            not_sent.append((key, cast(str, code or problem)))
        _out.change(
            key, "comment" if comment_only else "grade and comment" if comment else "grade",
            before=None if now_grade in (None, "") else str(now_grade),
            expected=None if comment_only else _json_grade(grade),
            reason=code or problem or (None if comment or not comment_only else "no_comment"))
        if ok and key in hold_by_key:
            _out.warn(key, "grade_held")
        if ok and key in collisions:
            _out.warn(key, "recent_comment")
    for key, _comment in locked_resubmit_keys:
        _out.warn(key, "locked_resubmit")
    why_by_key = dict(not_sent)
    going = {p[0]: p[1] for p in plan if p[0] not in why_by_key
             and (args.comments_only or p[0] not in hold_by_key)}
    not_sent += [(r.get("key", ""), why_member_left_out(
        (r.get("group_mirror_of") or "").strip(), why_by_key, set(going)))
        for r in dropped_mirror_rows]
    if not args.comments_only:
        not_sent += [(f"user_id {u}", why) for u, why in submitted_without_a_row(
            subs, rows, dropped_mirror_rows, group_context if is_shared_group_mode else None,
            {u for u in going.values() if u})]
    print_left_out(not_sent)
    # #603: under the review hold, name the students who'll see this at once anyway.
    holding = grades_held(args, base, cid, headers, args.assignment_id)
    posted_keys = set(posted_ids(
        (p[0], existing_by_uid.get(int(p[1]))) for p in pushable if p[1] is not None)) \
        if holding else set()
    note_already_posted(sorted(posted_keys), sent=False)
    for key in posted_keys:
        _out.warn(key, "already_posted")
    if hold_by_key:
        by_tok: dict[str, int] = {}
        for tok in hold_by_key.values():
            by_tok[tok] = by_tok.get(tok, 0) + 1
        print(f"  {sum(by_tok.values())} held (issue #72; comment sent, grade withheld): "
              f"{', '.join(f'{k}={v}' for k, v in sorted(by_tok.items()))}")
    if not args.update:
        _out.preview_ready()
        print("Dry run — nothing written. Re-run with --update to send to Canvas.")
        return 0
    if not pushable:
        _out.refuse("nothing_ready")
        print("Nothing to send to Canvas.")
        return 1

    # --- REQUIRED REVIEW GATE (issue #213 Fix 2: push_precheck) ---
    # Issue #46: .reviewed must exist AND be fresh — the watch list is the union
    # of every review surface (comment files, _all_comments.md, .review*.csv,
    # _gradebook_actuals.csv); any of them post-dating the marker re-locks. Now
    # consolidated into one testable checkpoint (push_precheck) that cmd_push runs
    # before any Canvas write.
    pc_blockers, pc_warnings = push_precheck(challenge, fbdir, prefix, reviewed, args.challenge_dir)
    for w in pc_warnings:
        print(f"  ⚠  {w}")
    if pc_blockers:
        _out.refuse("review_needed")
        for b in pc_blockers:
            print(b)
        return 1

    # --- HG-5, chat-approval model (#264) ---
    # Per-student comment files mark the AI-drafted (LLM-comment) path. --yes is now
    # HONORED here: the agent shows the comments + old→new grades IN THE CONVERSATION,
    # the instructor approves in a reply, and the write goes out. The hard human gate
    # moved UP to the grade_guardian PreToolUse hook, which forces an 'ask' permission
    # prompt on this --update — the instructor's in-chat click is the attestation.
    # #207's terminal keystroke dead-ended non-technical faculty at a shell; the
    # guardian prompt replaces it without ever sending them to a terminal.
    ai_comment_files = list(fbdir.glob(f"{prefix}-*.md"))

    # Issue #207: refuse deprecated disclosure-tag formats before writing. A stale
    # tag would get the canonical DISCLOSURE_TAG stacked on top of it at send-time.
    tag_violations = find_deprecated_disclosure_tags(ai_comment_files)
    if tag_violations and not args.allow_bad_disclosure_tags:
        _out.refuse("old_disclosure_tag")
        print(f"\n⛔ {len(tag_violations)} feedback file(s) carry a deprecated disclosure "
              f"tag (issue #207).", file=sys.stderr)
        for fname, dep in tag_violations:
            print(f"     {fname}: {dep[:40]}", file=sys.stderr)
        print(f"   The selected tag is {DISCLOSURE_TAGS[disclosure_kind]!r} "
              f"(--disclosure {disclosure_kind}; appended automatically at send-time).",
              file=sys.stderr)
        print("   Fix: remove the stale tag from those files, or pass "
              "--allow-bad-disclosure-tags to override.", file=sys.stderr)
        return 1

    if locked_resubmit_keys and not args.allow_locked_resubmit and not args.yes:
        pushable_set = {p[0] for p in pushable}
        affected = [k for k, _ in locked_resubmit_keys if k in pushable_set]
        if affected:
            print(f"\n⚠️  {len(affected)} row(s) to send ask the student to resubmit/redo while "
                  f"the assignment is locked ({lock_state.get('reason', 'unknown')}).")
            if typed_answer("Type 'locked' to acknowledge + continue: ").strip().lower() != "locked":
                _out.refuse("warnings_not_accepted")
                print("Aborted (lock guard).")
                return 1

    if collisions and not args.allow_collisions and not args.yes:
        pushable_with_collisions = sorted(k for k in collisions if k in {p[0] for p in pushable})
        if pushable_with_collisions:
            print(f"\n⚠️  {len(pushable_with_collisions)} row(s) to send have a comment collision "
                  f"(see warnings above). Re-read those before continuing.")
            if typed_answer("Type 'collisions' to acknowledge + continue: ").strip().lower() != "collisions":
                _out.refuse("warnings_not_accepted")
                print("Aborted (collision guard).")
                return 1

    if not args.yes:
        held_count = sum(1 for p in pushable if hold_by_key.get(p[0]))
        if args.comments_only:
            body_summary = f"{len(pushable)} comments (grades untouched)"
        elif held_count:
            body_summary = (f"{len(pushable) - held_count} grades + comments + "
                            f"{held_count} held (comment-only)")
        else:
            body_summary = f"{len(pushable)} grades + comments"
        print(f"\nThis writes {body_summary} to the LIVE course {cid}.")
        if not args.grade_only:
            print(shown(disclosure_kind))
        if not require_typed_confirmation("Type 'update canvas' to confirm: ", "update canvas"):
            _out.refuse("not_confirmed_by_person")
            print("Aborted.")
            return 1

    _out.applying()
    # Replace a comment: delete our own earlier logged comment for the rows we're about
    # to send again, when it's on the same attempt the new one goes on, so comments
    # never stack on one attempt. A comment on an earlier attempt is kept (#654): a
    # regrade adds the new attempt's comment beside it. Best-effort + logged; a missing
    # prior (fresh clone / no ledger) is a no-op. Only our own logged comment_ids are
    # touched — never student/TA comments.
    if (args.regrade or args.comments_only) and not args.grade_only:
        supersede = comments_to_supersede(
            _read_comment_ledger(log, str(args.assignment_id)), {p[0] for p in pushable})
        if supersede:
            uid_by_key = {p[0]: p[1] for p in pushable}
            try:
                subs_by_uid = {int(s["user_id"]): s for s in fetch_submissions(
                    base, cid, headers, args.assignment_id, include_comments=True)
                    if s.get("user_id") is not None}
            except requests.RequestException:
                subs_by_uid = None
                print("\n⚠️  Couldn't read the comments already in Canvas, so no earlier "
                      "comment is deleted this run; a student may see two comments instead "
                      "of one replaced.")
            supersede, kept = split_by_attempt(supersede, uid_by_key, subs_by_uid)
            for k_key, _k_id, earlier in kept:
                if earlier:
                    print(f"  Keeping {k_key}'s comment on the earlier attempt; the new one "
                          "goes beside it.")
                elif subs_by_uid is not None:
                    print(f"  Keeping {k_key}'s earlier comment: I couldn't tell which "
                          "attempt it's on, so it isn't deleted.")
        if supersede:
            print(f"\n♻️  Replacing {len(supersede)} earlier comment(s) on the same attempt, "
                  "so comments don't stack:")
            with log.open("a", encoding="utf-8") as lg:
                for s_key, s_comment_id in supersede:
                    s_uid = uid_by_key.get(s_key)
                    if s_uid is None:
                        continue
                    unsure_before = _cr.WRITES["unsure"]
                    try:
                        resp = _req("DELETE",
                            f"{base}/api/v1/courses/{cid}/assignments/{args.assignment_id}"
                            f"/submissions/{s_uid}/comments/{s_comment_id}",
                            headers=headers, timeout=_TIMEOUT)
                    except requests.RequestException as e:  # no answer, after the retries
                        _out.warn(s_key, "earlier_comment_unsure")
                        print(f"  (replace note: {s_key} comment {s_comment_id} not deleted — "
                              f"Canvas didn't answer ({type(e).__name__}); the new one will "
                              "still be sent)")
                        continue
                    if resp.status_code < 400 or resp.status_code == 404:
                        _out.warn(s_key, "earlier_comment_removed")
                        print(f"  Replaced {s_key}'s earlier comment ({s_comment_id}).")
                        lg.write(f"- {s_key}: comment {s_comment_id} superseded (regrade) on "
                                 f"assignment {args.assignment_id}\n")
                    else:
                        if resp.status_code >= 500 or _cr.WRITES["unsure"] > unsure_before:
                            _out.warn(s_key, "earlier_comment_unsure")
                        print(f"  Couldn't delete {s_key}'s earlier comment, so the new one "
                              f"goes beside it (comment {s_comment_id}, Canvas answered "
                              f"{resp.status_code}).")

    pushed = 0
    pushed_uids: set = set()  # #226: verify workflow_state transition after push
    sent_posted: list[str] = []  # #603: sent to a submission already posted
    marks_unconfirmed: list[str] = []  # #667: rubric marks that didn't read back as sent
    sent_grades_posted = 0       # ...of which grades (seen at once, not held)
    held = 0
    commented = 0            # --comments-only: comment posted, grade untouched
    regressions_skipped = 0
    grade_type_skipped = 0
    outcomes = RunOutcomes()  # #605: Done / Not done / Unsure / Not tried
    refused_stop = False      # P-003: a refusal stops the run; the rest is Not tried
    # #605: the comments each target already has, so a write whose reply is lost can
    # be read back for one more copy than before. None when that can't be read: a
    # lost comment is then Unsure, never sent again.
    comments_before: dict | None = None
    if any(p[3] for p in pushable):
        try:
            comments_before = {
                int(s["user_id"]): [c.get("comment") or "" for c in s.get("submission_comments") or []]
                for s in fetch_submissions(base, cid, headers, args.assignment_id, include_comments=True)
                if s.get("user_id") is not None}
        except requests.RequestException:
            print("⚠️  Couldn't read the comments already on these submissions. A comment "
                  "whose reply is lost will be reported as Unsure, not sent again.")
    with log.open("a", encoding="utf-8") as lg:
        for key, uid, grade, comment, _ in pushable:
            # Issue #72: held rows post the qualitative comment but
            # WITHHOLD the grade write. --comments-only makes EVERY row behave that
            # way (comment posts, grade untouched) — reusing the hold path so the
            # grade-type + regression checks are skipped and only the comment is sent.
            hold_token = hold_by_key.get(key)
            comment_only_row = bool(hold_token) or args.comments_only

            # Issue #99: grading_type validator. Pre-PUT check that the grade
            # is legal for the assignment's grading_type — refuses sentinels
            # like "(held)" / "not graded" / blanks that Canvas would
            # otherwise silently coerce (e.g. on pass_fail, a non-"complete"
            # string becomes incomplete + score 0.0). Skipped for held rows
            # (those withhold the grade write anyway) and for --grade-only=False
            # rows with no grade (legitimate comment-only / hold-token rows).
            if not comment_only_row:
                gv_status, gv_reason = validate_grade_for_grading_type(grade, grading_type)
                if gv_status == "sentinel":
                    print(f"  [HOLD] {key}: {gv_reason} — treating as held (no grade sent)")
                    lg.write(f"- {key}: grade-type-hold uid={uid} grade={grade!r} {gv_reason} "
                             f"on assignment {args.assignment_id}\n")
                    grade_type_skipped += 1
                    continue
                if gv_status == "invalid":
                    print(f"  ⛔ [INVALID-GRADE] {key}: uid={uid}: {gv_reason} — refusing to send")
                    lg.write(f"- {key}: grade-type-invalid uid={uid} grade={grade!r} {gv_reason} "
                             f"on assignment {args.assignment_id}\n")
                    grade_type_skipped += 1
                    continue
                out_of_range = points_problem(grade, grading_type, lock_state.get("points_possible"))
                if out_of_range:
                    print(f"  ⛔ [OUTSIDE-POINTS] {key}: uid={uid}: {out_of_range} — refusing to send")
                    lg.write(f"- {key}: grade-outside-points uid={uid} grade={grade!r} "
                             f"{out_of_range} on assignment {args.assignment_id}\n")
                    grade_type_skipped += 1
                    continue
                if gv_status == "not_graded":
                    print(f"  ⛔ [NOT-GRADED] {key}: {gv_reason}")
                    lg.write(f"- {key}: grade-type-not_graded uid={uid} {gv_reason} "
                             f"on assignment {args.assignment_id}\n")
                    grade_type_skipped += 1
                    continue
                # 'unknown_type' falls through with a one-time warning so the
                # push isn't blocked on unfamiliar grading types.
                if gv_status == "unknown_type":
                    # Print once per push, not per row, by stashing on the
                    # locals — cheap deduplication.
                    if not getattr(main, "_grade_type_warned", False):
                        print(f"  ⚠️  grading_type {grading_type!r} not recognized — "
                              f"posting grades without per-row validation. ({gv_reason})")
                        main._grade_type_warned = True  # type: ignore[attr-defined]

            # Issue #96: regression gate (numeric / letter / pass-fail). Skip
            # for HELD rows (those don't write the grade). Skip when --allow-lower
            # is set (logged inline so the bypass is auditable).
            existing = existing_by_uid.get(uid, {}) if uid is not None else {}
            existing_grade = existing.get("grade")
            before_repr = (str(existing_grade)
                           if existing_grade is not None and str(existing_grade) != ""
                           else "—")
            rc, points = direction_check(existing_grade, existing.get("score"), grade,
                                         existing.get("entered_score"))
            # Printed only: the grading log keeps one word for the grade before.
            before_shown = before_repr if points is None else f"{before_repr} ({points:g} pts)"
            if not comment_only_row:
                if rc == "regression" and not args.allow_lower:
                    print(f"  ⛔ [REGRESSION] {key}: uid={uid}: {before_shown} → {grade}  "
                          f"— refusing to LOWER (pass --allow-lower to permit)")
                    lg.write(f"- {key}: regression-blocked uid={uid} grade {before_repr} → {grade} "
                             f"on assignment {args.assignment_id} (--allow-lower not set)\n")
                    regressions_skipped += 1
                    continue
                if rc == "mismatch":
                    print(f"  ⛔ [MISMATCH] {key}: uid={uid}: existing={before_repr} new={grade} "
                          f"— grade types differ; cannot direction-check. Skipped (review manually).")
                    lg.write(f"- {key}: regression-mismatch uid={uid} existing={before_repr} "
                             f"new={grade} on assignment {args.assignment_id} (manual review required)\n")
                    regressions_skipped += 1
                    continue
                if rc == "unknown":
                    print(f"  ⛔ [UNKNOWN-CLASS] {key}: uid={uid}: existing={before_repr} new={grade} "
                          f"— can't classify grade. Skipped (review manually).")
                    lg.write(f"- {key}: regression-unknown uid={uid} existing={before_repr} "
                             f"new={grade} on assignment {args.assignment_id} (manual review required)\n")
                    regressions_skipped += 1
                    continue
                if rc == "regression" and args.allow_lower:
                    print(f"  ⚠️  --allow-lower: {key}: uid={uid}: {before_shown} → {grade}  "
                          f"(intentional regression)")

            data = {}
            if comment_only_row:
                if not comment:
                    # Comment-only with no comment is nonsensical — the whole
                    # point is the qualitative note. Skip rather than
                    # silently posting nothing.
                    label = f"HOLD {hold_token}" if hold_token else "comments-only"
                    _out.ended(key, _out.NOT_DONE, "no_comment")
                    print(f"  SKIP {key}: {label} but no comment to send")
                    continue
                data["comment[text_comment]"] = comment
            else:
                data["submission[posted_grade]"] = grade
                if comment:
                    data["comment[text_comment]"] = comment
                # #667: the rubric marks with the grade. On a shared group grade Canvas
                # gives the representative's rubric to the whole group, as it does the grade.
                data.update((marks_by_key.get(key) or {}).get("fields") or {})
            # Issue #100: on shared-grade group assignments, set
            # comment[group_comment]=true for REP rows (where
            # group_mirror_of is empty) so Canvas distributes the
            # comment to all group members. (A mirrored member's own
            # grade is refused before this, #677.)
            if is_shared_group_mode and comment:
                row_meta = key_to_row.get(key, {})
                if not (row_meta.get("group_mirror_of") or "").strip():
                    data["comment[group_comment]"] = "true"
            # #654: name the attempt the comment is on, so Canvas records it (left
            # blank, an API comment has no attempt). Not on a group comment: the
            # group's members can be on different attempts.
            attempt_now = _attempt(existing.get("attempt"))
            if comment and attempt_now and "comment[group_comment]" not in data:
                data["comment[attempt]"] = str(attempt_now)
            if refused_stop or outcomes.stopped:  # only rows that passed their checks
                outcomes.not_tried.append(key)
                continue
            was_sent = _HOLD.get("sent", False)
            _HOLD["sent"] = True  # from here a write may have landed: keep the review hold (#604)
            text = data.get("comment[text_comment]")
            # A shared-grade group comment lands on every member's submission, so counting
            # copies can't tell whose landed: never confirm one that way (#605).
            assert uid is not None  # pushable rows need a uid (`ok` in the plan)
            before = (0 if text is None else None if is_shared_group_mode
                      else copies_before(comments_before, int(uid), text))
            _out.sending(key)
            outcome, info, answered = send_once(base, cid, headers, args.assignment_id, uid,
                                                data, before=before)
            _json_outcome(key, outcome, answered, "grade_held" if hold_token else None)
            if outcome in ("refused", "busy", "no answer"):
                _HOLD["sent"] = was_sent  # Canvas didn't take it: nothing landed
            resp = (cast(requests.Response, info)
                    if outcome in ("sent", "refused", "busy") else None)
            why = (f"HTTP {resp.status_code}" if resp is not None else str(info))
            outcomes.record(key, outcome, why, answered=answered)
            if outcome == "confirmed":
                print(f"  {key}: Canvas didn't answer; confirmed by reading it back")
            if outcome in ("sent", "confirmed"):
                if key in posted_keys:
                    sent_posted.append(key)
                    sent_grades_posted += 0 if (hold_token or args.comments_only) else 1
                if hold_token:
                    print(f"  held {key}: {hold_token} (comment sent; grade {grade} withheld)")
                    lg.write(f"- {key}: HELD {hold_token} for assignment "
                             f"{args.assignment_id} (grade {grade} withheld)\n")
                    held += 1
                elif args.comments_only:
                    print(f"  commented {key}: comment sent (grade untouched)")
                    lg.write(f"- {key}: comment-only posted to assignment "
                             f"{args.assignment_id} (grade untouched)\n")
                    commented += 1
                else:
                    print(f"  sent {key}: {before_shown} → {grade}")
                    lg.write(f"- {key}: grade {before_repr} → {grade} updated on assignment "
                             f"{args.assignment_id}\n")
                    pushed += 1
                    if uid is not None:
                        pushed_uids.add(int(uid))
                    sent_marks = (marks_by_key.get(key) or {}).get("fields")
                    if sent_marks:
                        # #667: read the rubric back; Canvas's answer to the update doesn't carry it.
                        try:
                            back = read_submission(base, cid, headers, args.assignment_id, uid,
                                                   include="rubric_assessment")
                            off = rmarks.marks_landed(sent_marks, back.get("rubric_assessment"),
                                                      lock_state.get("rubric") or [])
                            # Canvas sets the grade to the rubric's sum, so marks that landed
                            # partly can change the grade: check it too.
                            if not grade_landed(back, grade):
                                now_score = back.get("entered_score", back.get("score"))
                                off.append(f"the grade in Canvas is {'—' if now_score is None else now_score}, "
                                           f"not {grade} (Canvas sets it from the rubric)")
                            unread = None
                        except requests.RequestException as e:
                            off, unread = None, type(e).__name__
                        if unread:
                            marks_unconfirmed.append(key)
                            _out.ended(key, _out.UNSURE, "marks_not_confirmed")
                            print(f"  Unsure {key}: the grade went in, but the rubric marks "
                                  f"couldn't be read back from Canvas ({unread}).")
                        elif off:
                            marks_unconfirmed.append(key)
                            _out.ended(key, _out.UNSURE, "marks_differ")
                            print(f"  Not done {key}: the grade went in, but the rubric marks "
                                  f"in Canvas aren't the ones sent: {'; '.join(off)}.")
                        else:
                            print(f"    rubric marks in Canvas: {marks_by_key[key]['shown']}")
                            lg.write(f"- {key}: rubric marks updated on assignment "
                                     f"{args.assignment_id}\n")
                # Issue #63: capture the new comment_id (if any) so --retract
                # can DELETE it later. Canvas's PUT response includes
                # submission_comments[] — pick the LAST entry as the one we
                # just appended (ordered ASC by created_at).
                if comment:
                    if outcome == "confirmed":
                        new_id = info  # the comment found by reading it back (#605)
                    else:
                        try:
                            assert resp is not None  # outcome "sent" carries the response
                            sc_list = (resp.json() or {}).get("submission_comments") or []
                            new_comment = sc_list[-1] if sc_list else None
                            new_id = (new_comment or {}).get("id")
                        except (ValueError, TypeError):
                            new_id = None
                    if new_id is not None:
                        lg.write(f"- {key}: comment {new_id} updated on assignment "
                                 f"{args.assignment_id}\n")
            else:
                say_outcome(key, outcome,
                            f"{why}: {resp.text[:120]}" if outcome == "refused" and resp is not None else why)
                if outcome == "refused":
                    # P-003 stop on a refusal — surface and stop rather than retry blindly
                    print(f"\n⛔ Canvas refused {key}. STOP (P-003). Don't retry blindly. "
                          f"Investigate, then re-run; the grading log skips what was done.")
                    refused_stop = True
    summary_line = (f"Sent {commented}/{len(pushable)} comments (grades untouched)"
                    if args.comments_only else f"Updated {pushed}/{len(pushable)} in Canvas")
    if held:
        summary_line += f"; held {held} (comment sent; grade withheld — clear the HOLD_<DIM> token + re-run)"
    if regressions_skipped:
        summary_line += (f"; {regressions_skipped} regression/mismatch row(s) skipped "
                         f"(see [REGRESSION] / [MISMATCH] / [UNKNOWN-CLASS] above; "
                         f"--allow-lower forces a regression through, manual review needed for the others)")
    if grade_type_skipped:
        summary_line += (f"; {grade_type_skipped} grade-type row(s) skipped "
                         f"(see [HOLD] / [INVALID-GRADE] / [OUTSIDE-POINTS] / [NOT-GRADED] above)")
    print(f"\n{summary_line}. Logged to {log} (keyed, gitignored).")
    incomplete = outcomes.report()
    if marks_unconfirmed:
        print("Rubric marks not confirmed: " + ", ".join(marks_unconfirmed) + ". Their grades "
              "went in; check each one's rubric in SpeedGrader before running it again.")
        incomplete = True
    note_already_posted(sent_posted, sent=True)

    # Issue #199: a MANUAL posting policy ENTERS grades but does not release them —
    # posted_at stays null, students can't see them, and the gradebook reads "needs
    # grading". The push payload is correct (verified on Canvas); the posting policy
    # is the gate. Detect it so hidden grades are never silently shipped as done.
    post_checked = (after_update_posting(args, base, cid, headers, pushed, sent_grades_posted)
                    if pushed and args.update else True)

    # Issue #226: a resubmission-after-grading can leave workflow_state stuck at
    # "submitted" even though the grade posted (Canvas doesn't always transition on
    # re-apply). Verify the pushed rows and, with --auto-fix-workflow, idempotently
    # re-post the SAME grade to force "submitted" -> "graded" (never a new grade).
    if pushed and args.update and pushed_uids:
        try:
            from grader_audit_workflow import find_stuck_submissions, grade_to_resend, repost_grade
            time.sleep(2)  # let Canvas process the writes
            fresh = fetch_submissions(base, cid, headers, args.assignment_id)
            stuck = [s for s in find_stuck_submissions(fresh)
                     if s.get("user_id") is not None and int(s["user_id"]) in pushed_uids]
            fixed = 0
            if stuck:
                print(f"\n⚠️  #226: {len(stuck)} grade(s) just sent are still "
                      "workflow_state 'submitted' (Canvas didn't transition — common after a "
                      "resubmission).")
                if args.auto_fix_workflow:
                    # #627: only on-time ones here; a late one is checked against the
                    # current late policy by grader_audit_workflow before anything is sent.
                    on_time = [s for s in stuck if not s.get("late") and grade_to_resend(s)]
                    for s in on_time:
                        resend = grade_to_resend(s)  # never None: on_time filtered on it
                        if resend is not None and repost_grade(
                                base, cid, headers, args.assignment_id, s["user_id"],
                                resend).status_code < 400:
                            fixed += 1
                    print(f"   ✓ sent the existing grade again for {fixed}/{len(stuck)} to force "
                          "the transition.")
                    if len(on_time) < len(stuck):
                        print(f"   {len(stuck) - len(on_time)} late one(s) left alone: run "
                              f"grader_audit_workflow.py --assignment-id {args.assignment_id} "
                              "--fix, which checks the late policy first.")
                else:
                    print("   Fix: uv run python lib/tools/grader_audit_workflow.py "
                          f"--assignment-id {args.assignment_id} --fix --allow-enrolled "
                          "(or re-run with --auto-fix-workflow).")
            if fixed < len(stuck):
                _out.notice("still_submitted")
        except Exception as e:  # noqa: BLE001 — verification is advisory; must never fail the push itself (reported)
            print(f"\n(note: #226 workflow-state verify skipped — {e})")

    if incomplete or not post_checked:  # listed above (#605); grades not posted (#618)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())

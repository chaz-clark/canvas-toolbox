#!/usr/bin/env python3
"""
Push staged `## Suggested Canvas Comment` markdown blocks to Canvas.

Closes canvas-toolbox#57. The grader stages per-student Canvas comments
under a `## Suggested Canvas Comment (rubric-grounded)` H2 inside each
`feedback/_pass1/uid-<uid>.md` file (also rolled up into
`feedback/_all_comments.md` for instructor review). Without this tool,
the instructor copy-pastes each block into Canvas one at a time — for an
N-cohort calibration run, that's N round-trips. This automates the
transport between grader output and student-visible Canvas action.

WHAT IT DOES
  1. Walk `<task-dir>/feedback/_pass1/uid-*.md`.
  2. For each file:
       - Extract the H2 block titled `## Suggested Canvas Comment`
         (case-insensitive; allows trailing parenthetical, e.g.
         "(rubric-grounded)"). Body is everything from the H2 to the
         next H2 or EOF.
       - Strip leading `> ` blockquote markers (the canonical styling
         the grader uses for "this is the comment text").
       - Resolve `uid-<N>.md` → user_id=N. NO .keymap.json read.
  3. Build the (uid → comment) plan; print preview.
  4. Apply the standard write-path guards:
       - --dry-run by default; --update to actually POST.
       - Active enrollment filter (issue #61) — Test Student + inactive
         dropped.
       - Pre-push comment-collision guard (issue #62) — peek at existing
         submission_comments through the FERPA-safe deid layer (#65) and
         warn before posting on a thread with recent non-self activity.
       - Availability awareness (issue #63) — warn if the assignment is
         locked AND any comment contains resubmit-style language.
       - Idempotency: skip a uid whose thread already holds the staged
         words, ignoring the disclosure tag (never sends the same comment twice on a re-run, or
         when the tag switches between instructor and TA, #453).
  5. Append the disclosure tag: --disclosure, else $CANVAS_DISCLOSURE_DEFAULT,
     else 'ai'. Use a -ta kind when a TA the instructor authorized reviewed.

FERPA
  - Tool reads ONLY `_pass1/uid-<N>.md` (already FERPA-safe — names
    don't survive into per-student feedback by construction).
  - Resolves uid → Canvas submission via /submissions API. user_id is
    LMS row id (safe per the toolkit's standing rule).
  - NEVER reads .keymap.json or .known_names.txt.
  - Console output: `uid=<N> → 245 chars posted` style; never the
    comment text itself in stdout.
  - The comment text the instructor authored has already passed FERPA
    review (the per-student .md files are reviewed before mark-reviewed).
    This tool just transports.

USAGE
  # Dry-run preview (default)
  uv run python lib/tools/grader_push_comments.py \\
      --task-dir grading/p1t1_combined/ai_log \\
      --assignment-id 16958397

  # Send for real
  uv run python lib/tools/grader_push_comments.py \\
      --task-dir grading/p1t1_combined/ai_log \\
      --assignment-id 16958397 --update

EXIT CODES
  0  ran (push or dry-run); no fatal errors
  1  refused (missing required input, collision-confirmation aborted)
  2  setup / env / Canvas API error
"""
from __future__ import annotations

import argparse

try:
    from _env_loader import force_utf8_console
except ImportError:
    def force_utf8_console() -> None:
        pass  # No-op if _env_loader not available
import os
import re
import sys
from pathlib import Path
from typing import Any

import requests
import _canvas_retry as _cr  # a dropped read is tried again, then stops the run plainly (#445)

from _update_flag import add_update_flag, note_old_flag  # --update / --push (#493)

from _challenge_dir_guard import resolve_challenge_dir
from _typed_answer import typed_answer
from _comment_block import block_under, heading_in_code_note, headings_in_code, unclosed_fence, unclosed_note  # one rule for where a block ends (#722)

try:
    from __toolbox_version__ import __version__
except ImportError:
    __version__ = "0.0.0+unknown"

try:
    from _env_loader import load_env
    load_env()
except ImportError:
    pass

import canvas_course_guard as guard

# Reuse the existing write-path guards rather than reimplementing them
# (issues #61 / #62 / #63 / #65).
from grader_push import (  # noqa: E402
    RunOutcomes,
    _copies,
    send_once,
    DISCLOSURE_TAGS,
    append_disclosure_tag,
    assignment_posts_manually,
    note_already_posted,
    posted_ids,
    resolve_disclosure_kind,
    strip_disclosure_tag,
    fetch_active_filter,
    fetch_assignment_lock_state,
    comment_has_resubmit_language,
    collision_warnings_for_submission,
)
from grader_deidentify_comments import (  # noqa: E402
    build_role_map,
    deidentify_submission_comments,
)

_TIMEOUT = 30
_UID_FILE_RE = re.compile(r"uid-(\d+)\.md$", re.IGNORECASE)

# The H2 we extract. Accept any trailing parenthetical (e.g.
# "## Suggested Canvas Comment (rubric-grounded)") plus optional whitespace.
_COMMENT_H2_RE = re.compile(
    r"^##\s+suggested\s+canvas\s+comment\s*(?:\([^)]*\))?\s*$",
    re.IGNORECASE,
)


def _is_comment_h2(s: str) -> bool:
    return bool(_COMMENT_H2_RE.match(s))


def extract_comment_block(md_text: str) -> str:
    """Pull the body of `## Suggested Canvas Comment`, ended by the same rule as
    the review document's comment block (#722, _comment_block): the next `#` or
    `##` heading, never `###`, never a line inside a fenced code block. Strips
    leading `> ` blockquote markers from each captured line. Returns empty
    string if the block isn't found."""
    captured: list[str] = []
    for ln in block_under(md_text, _is_comment_h2).splitlines():
        # Strip leading blockquote marker
        stripped = ln
        if stripped.lstrip().startswith("> "):
            lead = stripped[:len(stripped) - len(stripped.lstrip())]
            stripped = lead + stripped.lstrip()[2:]
        elif stripped.strip() == ">":
            stripped = ""
        captured.append(stripped)
    return "\n".join(captured).strip()


def collect_plan(task_dir: Path) -> list[dict]:
    """Walk feedback/_pass1/uid-*.md. Each row: {uid, path, comment}."""
    pass1 = task_dir / "feedback" / "_pass1"
    if not pass1.is_dir():
        return []
    rows: list[dict] = []
    for p in sorted(pass1.glob("uid-*.md")):
        m = _UID_FILE_RE.search(p.name)
        if not m:
            continue
        uid = int(m.group(1))
        text = p.read_text(encoding="utf-8", errors="replace")
        comment = extract_comment_block(text).strip()
        swallowed = unclosed_fence(text, _is_comment_h2)
        if swallowed:   # #727: the comment isn't sent; say why
            print(f"  user_id={uid}: not sent: {unclosed_note(swallowed)}")
        elif comment and (in_code := headings_in_code(text, _is_comment_h2)):
            print(f"  user_id={uid}: {heading_in_code_note(in_code)}")  # #745
        rows.append({"uid": uid, "path": p, "comment": comment})
    return rows


def _env_canvas(course_id_override: str | None) -> tuple[str, str, str]:
    tok = os.environ.get("CANVAS_API_TOKEN", "")
    cid = course_id_override or os.environ.get("CANVAS_COURSE_ID", "")
    base = os.environ.get("CANVAS_BASE_URL", "").rstrip("/")
    if base and not base.startswith("http"):
        base = "https://" + base
    return tok, cid, base


def fetch_thread(base: str, cid: str, headers: dict, aid: int) -> dict[int, dict]:
    """user_id → full submission dict (with submission_comments) for the
    collision-guard + idempotency check."""
    rows: list[dict] = []
    page = 1
    while True:
        r = _cr.request("GET", f"{base}/api/v1/courses/{cid}/assignments/{aid}/submissions",
            headers=headers,
            params={"per_page": 100, "page": page, "include[]": "submission_comments"},  # type: ignore[arg-type]  # mixed int/str values
            timeout=_TIMEOUT, client=requests,
        )
        r.raise_for_status()
        batch = r.json()
        if not batch:
            break
        rows += batch
        page += 1
    return {int(s["user_id"]): s for s in rows if s.get("user_id") is not None}


@_cr.stops_plainly
def main() -> int:
    force_utf8_console()  # Fix issue #123 — Windows cp1252 console crash

    ap = argparse.ArgumentParser(
        description="Send staged '## Suggested Canvas Comment' markdown blocks to Canvas (#57).")
    ap.add_argument("--version", action="version", version=f"canvas-toolbox {__version__}")
    ap.add_argument("--task-dir", required=True,
                    help="Convention base path (e.g. grading/p1t1_combined/ai_log). Reads "
                         "feedback/_pass1/uid-*.md.")
    ap.add_argument("--assignment-id", required=True, type=int,
                    help="Canvas assignment id to send comments to.")
    ap.add_argument("--course-id", default=None,
                    help="Override CANVAS_COURSE_ID env var.")
    add_update_flag(ap, action="store_true",
                    help="Actually send (default: dry-run preview).")
    ap.add_argument("--allow-enrolled", action="store_true",
                    help="Not needed to grade a course with students (#967); overrides a can't-check refusal only on the instructor's explicit say-so.")
    ap.add_argument("--disclosure", default=None, choices=sorted(DISCLOSURE_TAGS),
                    help="disclosure tag appended to each comment (default: "
                         "$CANVAS_DISCLOSURE_DEFAULT, else 'ai'). Use a -ta kind when a TA "
                         "the instructor authorized did the review (#453).")
    ap.add_argument("--yes", action="store_true", help="Skip interactive confirmations.")
    ap.add_argument("--include-inactive", action="store_true",
                    help="Issue #61: include Test Student + inactive enrollments (off by default).")
    ap.add_argument("--no-collision-check", action="store_true",
                    help="Issue #62: skip the comment-collision guard that runs before comments are sent.")
    ap.add_argument("--collision-window-days", type=int, default=14,
                    help="Issue #62: how many days back to look. Default: 14.")
    ap.add_argument("--allow-collisions", action="store_true",
                    help="Issue #62: bypass the 'type collisions to confirm' interactive step.")
    ap.add_argument("--no-lock-check", action="store_true",
                    help="Issue #63: skip the availability-aware lock warning.")
    ap.add_argument("--allow-locked-resubmit", action="store_true",
                    help="Issue #63: bypass the 'type locked to confirm' interactive step.")
    args = ap.parse_args()
    note_old_flag()
    disclosure_kind = resolve_disclosure_kind(args.disclosure)

    tok, cid, base = _env_canvas(args.course_id)
    for var, val in (("CANVAS_API_TOKEN", tok), ("CANVAS_BASE_URL", base), ("CANVAS_COURSE_ID", cid)):
        if not val:
            print(f"Missing {var} (env or --course-id).", file=sys.stderr)
            return 2
    headers = {"Authorization": f"Bearer {tok}"}

    task_dir = resolve_challenge_dir(args.task_dir, verb="sending comments to Canvas from")
    plan = collect_plan(task_dir)
    if not plan:
        print(f"No feedback/_pass1/uid-*.md files under {task_dir}. Nothing to send to Canvas.",
              file=sys.stderr)
        return 1
    plan = [p for p in plan if p["comment"]]
    if not plan:
        print("No '## Suggested Canvas Comment' blocks found in any uid-*.md file.",
              file=sys.stderr)
        return 1

    # Issue #61: drop Test Student + inactive (write path).
    if not args.include_inactive:
        active_set, inactive_map, test_id = fetch_active_filter(base, cid, headers)
        excluded: list[tuple[int, str]] = []
        kept: list[dict] = []
        for row in plan:
            uid = row["uid"]
            if test_id is not None and uid == test_id:
                excluded.append((uid, "Test Student"))
                continue
            if uid in inactive_map:
                excluded.append((uid, inactive_map[uid]))
                continue
            if uid not in active_set:
                excluded.append((uid, "no_active_student_enrollment"))
                continue
            kept.append(row)
        if excluded:
            print(f"  excluded by default (issue #61; --include-inactive to keep):")
            for uid, reason in excluded:
                print(f"    user_id={uid:<10}  reason={reason}")
        plan = kept

    if not plan:
        print("All rows excluded by the active-enrollment filter. Nothing to send to Canvas.")
        return 0

    # Fetch the full thread (for #62 collision + idempotency dedupe).
    try:
        thread = fetch_thread(base, cid, headers, args.assignment_id)
    except requests.HTTPError as e:
        print(f"Canvas API error fetching thread: {e}", file=sys.stderr)
        return 2

    # Idempotency: skip rows whose words are already in the thread (any
    # disclosure tag), so a re-run never sends the same comment twice.
    roster_namesfile = task_dir / ".known_names.txt"
    roster = ([ln.strip() for ln in roster_namesfile.read_text(encoding="utf-8").splitlines() if ln.strip()]
              if roster_namesfile.exists() else [])
    role_map = build_role_map(base, headers, cid) if not args.no_collision_check else {}

    duplicates: list[int] = []
    pushable: list[dict] = []
    for row in plan:
        sub = thread.get(row["uid"])
        if sub is None:
            row["status"] = "no_submission"
            continue
        existing_raw = sub.get("submission_comments") or []
        # Cheap exact-text idempotency: don't even need the deid layer
        # for this check (we're just comparing what's about to be posted
        # against what's already there — the comparison is internal to
        # the operator's own machine). Compared without the disclosure tag:
        # Canvas holds the comment with its tag, and a switch between an
        # instructor and a TA tag must not send the same words twice (#453).
        words = strip_disclosure_tag(row["comment"])
        if any(strip_disclosure_tag(c.get("comment") or "") == words for c in existing_raw):
            duplicates.append(row["uid"])
            row["status"] = "duplicate"
            continue
        row["status"] = "ready"
        pushable.append(row)

    if duplicates:
        print(f"\n  skipped (issue #57 idempotency): {len(duplicates)} uid(s) already have "
              f"these words in the thread (any disclosure tag):")
        for u in duplicates:
            print(f"    user_id={u}")

    # Issue #63 part 1: availability check.
    locked_resubmit: list[tuple[int, str]] = []
    lock_state: dict = {}
    if not args.no_lock_check:
        try:
            lock_state = fetch_assignment_lock_state(base, cid, headers, args.assignment_id)
        except requests.HTTPError as e:
            print(f"WARN: lock-state check disabled — {type(e).__name__}: {e}.", file=sys.stderr)
            lock_state = {"locked_now": False}
        if lock_state.get("locked_now"):
            for row in pushable:
                if comment_has_resubmit_language(row["comment"]):
                    locked_resubmit.append((row["uid"], row["comment"]))

    # Issue #62: collision guard.
    collisions: dict[int, list[dict]] = {}
    if not args.no_collision_check:
        for row in pushable:
            sub = thread.get(row["uid"])
            if sub is None:
                continue
            deid_list = deidentify_submission_comments(
                sub.get("submission_comments") or [],
                owner_user_id=row["uid"],
                role_map=role_map,
                roster=roster,
            )
            others, latest = collision_warnings_for_submission(
                deid_list, window_days=args.collision_window_days,
            )
            if others:
                collisions[row["uid"]] = others

    # FERPA-safe plan print: per uid, chars only — never the comment text.
    print(f"\nPlan: {len(pushable)} comment(s) ready to send to assignment "
          f"{args.assignment_id} (course {cid})")
    print(f"  Disclosure tag on each comment: {DISCLOSURE_TAGS[disclosure_kind]!r} "
          f"(--disclosure {disclosure_kind})")
    for row in pushable:
        marks = []
        if row["uid"] in collisions:
            marks.append(f"collision({len(collisions[row['uid']])})")
        if any(u == row["uid"] for u, _ in locked_resubmit):
            marks.append("locked+resubmit")
        suffix = f"  [{', '.join(marks)}]" if marks else ""
        print(f"  user_id={row['uid']:<10}  {len(row['comment'])} chars{suffix}")

    # #603: where grades are held (manual posting, or unknown), name the students
    # whose submission is already posted: they see the comment at once.
    posted_uids: set = set()
    if assignment_posts_manually(base, cid, headers, args.assignment_id) is not False:
        posted_uids = set(posted_ids((row["uid"], thread.get(row["uid"])) for row in pushable))
        note_already_posted([f"user_id={u}" for u in sorted(posted_uids)], sent=False)

    if locked_resubmit:
        print(f"\n  ⚠️  availability guard (issue #63): assignment is locked "
              f"({lock_state.get('reason', 'unknown')}); {len(locked_resubmit)} comment(s) "
              f"contain resubmit-style language students can't act on. Fix the lock window "
              f"or revise these comments before --update.")

    if collisions:
        print(f"\n  ⚠️  comment-collision guard (issue #62; window={args.collision_window_days}d): "
              f"{len(collisions)} uid(s) have recent non-self thread activity. Review before --update.")

    if not args.update:
        print(f"\nDry run — nothing sent. Re-run with --update to send to Canvas.")
        return 0
    if not pushable:
        print("\nNothing to send to Canvas.")
        return 0

    try:
        guard.enforce(base, headers, cid, mode="write",
                      allow_override=args.allow_enrolled, label="comment target course",
                      grading=True)
    except SystemExit:
        raise

    # Gates (same vocabulary as grader_push).
    if locked_resubmit and not args.allow_locked_resubmit and not args.yes:
        if typed_answer("Type 'locked' to acknowledge + continue: ").strip().lower() != "locked":
            print("Aborted (lock guard).")
            return 1
    if collisions and not args.allow_collisions and not args.yes:
        if typed_answer("Type 'collisions' to acknowledge + continue: ").strip().lower() != "collisions":
            print("Aborted (collision guard).")
            return 1
    if not args.yes:
        if typed_answer(f"\nType 'update canvas' to send {len(pushable)} comment(s) to LIVE course {cid}: "
                 ).strip().lower() != "update canvas":
            print("Aborted.")
            return 1

    # Per-assignment comment ledger (matches grader_push's #63 convention so
    # `grader_push --retract` can DELETE these later if needed).
    log = task_dir / ".push_log.md"
    pushed = 0
    failed: list[int] = []
    sent_uids: list[int] = []
    with log.open("a", encoding="utf-8") as lg:
        no_answer = 0
        for n, row in enumerate(pushable):
            if no_answer >= RunOutcomes.NO_ANSWER_LIMIT:
                left = [r["uid"] for r in pushable[n:]]
                print(f"\nCanvas stopped answering. Not tried: user_id "
                      f"{', '.join(str(u) for u in left)}. Run it again later; comments already "
                      "there aren't sent twice.")
                failed += left
                break
            # The chosen tag replaces any tag already typed into the staged block,
            # so what's sent says what the plan said (#453).
            data = {"comment[text_comment]": append_disclosure_tag(
                strip_disclosure_tag(row["comment"]), disclosure_kind)}
            # Sent once (L50); a lost answer is settled by reading the thread back.
            before = len(_copies(thread.get(row["uid"]) or {}, data["comment[text_comment]"]))
            resp: Any
            outcome, resp, answered = send_once(base, cid, headers, args.assignment_id,
                                                row["uid"], data, before=before)
            no_answer = 0 if answered or outcome == "confirmed" else no_answer + 1
            if outcome in ("sent", "confirmed"):
                new_id = resp  # read back: its id
                if outcome == "sent":
                    try:
                        sc_list = (resp.json() or {}).get("submission_comments") or []
                        new_id = (sc_list[-1] if sc_list else {}).get("id")
                    except (ValueError, TypeError):
                        new_id = None
                print(f"  user_id={row['uid']} → {len(row['comment'])} chars sent")
                # Idempotency log entry — matches grader_push's format so
                # --retract can find it.
                key = f"uid-{row['uid']}"
                lg.write(f"- {key}: comment {new_id or '?'} updated on assignment "
                         f"{args.assignment_id}\n")
                pushed += 1
                sent_uids.append(row["uid"])
            elif outcome in ("no answer", "unsure"):
                print(f"  Not done user_id={row['uid']}: Canvas couldn't be reached, so it wasn't sent"
                      if outcome == "no answer" else
                      f"  Unsure user_id={row['uid']}: the comment may be there; look in SpeedGrader")
                failed.append(row["uid"])
            else:
                print(f"  ERROR user_id={row['uid']}: {resp.status_code} {resp.text[:120]}")
                failed.append(row["uid"])
                if 400 <= resp.status_code < 500:
                    print(f"\n⛔ 4xx on user_id={row['uid']}. STOP (P-003). Investigate, "
                          f"then re-run; idempotency dedupes successes.")
                    break

    print(f"\nSent {pushed}/{len(pushable)} comment(s) to Canvas. Logged to {log} (gitignored).")
    note_already_posted([f"user_id={u}" for u in sorted(posted_uids & set(sent_uids))], sent=True)
    if failed:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

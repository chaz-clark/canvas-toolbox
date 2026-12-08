#!/usr/bin/env python3
"""
submit_on_behalf.py — Submit assignment files on behalf of students via Canvas API.

THE SLACK/EMAIL SUBMISSION PROBLEM
  Students DM files via Slack or email them instead of submitting through Canvas:
  - "I couldn't figure out how to submit"
  - "The assignment was closed"
  - "I had technical issues"

  Result: instructor has files in Downloads/ or Slack, but they're not in Canvas.
  Manual fix: Open SpeedGrader, upload on behalf of each student (slow, tedious).

WHAT THIS TOOL DOES
  Automates the "submit on behalf of student" workflow via Canvas API:
  1. Upload file to Canvas (get file_id)
  2. POST submission with file_id and student user_id
  3. Canvas marks as submitted, triggers grading notifications
  4. Audit trail shows "submitted by instructor on behalf of student"

PII-FREE LOOKUP
  --deid-code S-68BC40    looked up in grading/.deid_master.csv
  --user-id 123456        bare Canvas user_id (for testing)

USAGE — dry-run by default (use --apply to actually submit)
  # Preview: submit essay.pdf for student S-68BC40 on assignment 12345
  uv run python lib/tools/submit_on_behalf.py \\
    --deid-code S-68BC40 \\
    --assignment-id 12345 \\
    --file ~/Downloads/essay.pdf

  # Actually submit (triggers grading notification)
  uv run python lib/tools/submit_on_behalf.py \\
    --deid-code S-68BC40 \\
    --assignment-id 12345 \\
    --file ~/Downloads/essay.pdf \\
    --apply

  # Submit with a comment
  uv run python lib/tools/submit_on_behalf.py \\
    --deid-code S-68BC40 \\
    --assignment-id 12345 \\
    --file ~/Downloads/essay.pdf \\
    --comment "Submitted via Slack on student's behalf due to Canvas access issue" \\
    --apply

REQUIRES in .env: CANVAS_API_TOKEN, CANVAS_BASE_URL, CANVAS_COURSE_ID

HOW IT WORKS (GraphQL proxy submission)
  The REST `POST .../submissions` endpoint is a general grading call: it respects
  the assignment lock date and records no proxy submitter, so it is rejected
  (403/400) on a locked assignment — that is NOT an institutional block, it is
  the wrong endpoint. This tool uses Canvas's actual "Submit on behalf of student"
  feature instead:
  1. Upload the file INTO the student's submission files
     (.../assignments/{id}/submissions/{user_id}/files) so it is student-owned.
  2. Call the GraphQL `createSubmission` mutation with `studentId` — its presence
     flips the call into a proxy submission that checks the proxy-submission
     permission, skips the lock, and stamps `proxySubmitter` (your name) as the
     in-Canvas evidence. Works on locked / past-due assignments with no date change.

  PREREQUISITE: your role needs the "proxy submission" permission in the course's
  account. Group assignments upload to /groups/{group_id}/files instead (the
  mutation is identical).

NOTIFICATIONS (when submission succeeds)
  This triggers Canvas's standard submission workflow:
  - Assignment appears in SpeedGrader "Needs Grading"
  - Shows in instructor To Do list
  - Submission is stamped "submitted by [you] on behalf of [student]"
  - Timestamps show actual submission time
"""
from __future__ import annotations

import argparse
from _write_flag import add_write_flag  # #585: flags that change Canvas
import csv
import os
import sys
from pathlib import Path

import requests

import _canvas_retry as _cr  # retry through a dropped connection; never re-send an unsure create (#445)
from canvas_course_guard import enforce as _course_guard  # set for an intervention (#475)

try:
    from _env_loader import force_utf8_console
    force_utf8_console()
except ImportError:
    pass


_DEFAULT_MASTER = Path("grading/.deid_master.csv")
_TIMEOUT = 30


class Unsure(Exception):
    """A submission or comment whose reply was lost, and that the read-back
    couldn't confirm. It was not sent again (#445)."""


def _req(method: str, url: str, **kwargs):
    """Every Canvas call goes through the retry rules (#445). A create (POST)
    whose reply was lost raises _cr.UnsureWrite and is never sent again."""
    return _cr.request(method, url, client=requests, **kwargs)


def _lost(r) -> bool:
    """No reply (r is None), or a server error that isn't Canvas's "busy": the
    write may have landed, so it's read back rather than sent again (#445)."""
    return r is None or (r.status_code >= 500 and r.status_code not in _cr._RETRY_STATUS)


# ---------------------------------------------------------------------------
# Pure helpers
# ---------------------------------------------------------------------------

def resolve_deid_to_user_id(deid_code: str, master_path: Path = _DEFAULT_MASTER) -> int:
    """Look up Canvas user_id from deid_code.

    Reads ONLY the user_id column (sortable_name is never read).
    """
    if not master_path.exists():
        raise FileNotFoundError(
            f"deid master not found at {master_path}. "
            f"Build it first with: "
            f"uv run python lib/tools/build_deid_master.py"
        )
    target = deid_code.strip().upper()
    with master_path.open(encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            if row["deid_code"].strip().upper() == target:
                return int(row["user_id"])
    raise KeyError(
        f"deid_code {deid_code!r} not found in {master_path}. "
        f"Did you rebuild the master after a roster change?"
    )


# ---------------------------------------------------------------------------
# Canvas API
# ---------------------------------------------------------------------------

def upload_file_to_student_submission(
    base_url: str,
    course_id: str,
    assignment_id: int,
    user_id: int,
    file_path: Path,
    token: str
) -> int:
    """Upload a file INTO the student's submission files and return the file_id.

    Canvas file upload is a 3-step process:
    1. POST to get upload URL and parameters
    2. POST file to upload URL
    3. Confirm upload (returns file object with ID)

    The endpoint (.../submissions/{user_id}/files) is what scopes the attachment
    to the STUDENT's context — the proxy-submission mutation rejects a file from
    the instructor's own files, so uploading to /courses/{id}/files would not
    work. The instructor's grading permission authorizes this upload.

    Dropped connections (#445): asking for a slot creates nothing, so it's
    retried. The file send is retried from a new slot, without on_duplicate=
    overwrite (that could replace a file of the student's own with the same name,
    e.g. from an earlier attempt). So a send that had landed may leave an extra
    copy in the student's files that is never submitted — the same as running it
    again by hand, and that copy can't be found to reuse.

    Returns:
        Canvas file_id (integer)
    """
    headers = {"Authorization": f"Bearer {token}"}

    if not file_path.exists():
        raise FileNotFoundError(f"File not found: {file_path}")

    def slot() -> tuple[str, dict]:
        # Step 1: Request upload URL, scoped to the student's submission files
        r = _req(
            "POST",
            f"{base_url}/api/v1/courses/{course_id}/assignments/{assignment_id}"
            f"/submissions/{user_id}/files",
            headers=headers,
            data={
                "name": file_path.name,
                "size": file_path.stat().st_size,
                "content_type": "application/octet-stream",
            },
            timeout=_TIMEOUT, safe_to_repeat=True,
        )
        r.raise_for_status()
        info = r.json()
        return info["upload_url"], info["upload_params"]

    # Step 2: Upload file to Canvas storage (retried from a new slot, #445)
    upload_response = _cr.send_file(slot, file_path, file_path.name,
                                    "application/octet-stream", client=requests,
                                    timeout=_TIMEOUT * 2)  # File uploads can be slow
    upload_response.raise_for_status()

    # Step 3: Confirm upload (returns file object)
    file_data = upload_response.json()

    # Canvas returns file ID in the response
    if "id" in file_data:
        return file_data["id"]

    # Some Canvas instances return a location to GET the file object
    if "location" in file_data:
        confirm_response = _req("GET", file_data["location"], headers=headers,
                                timeout=_TIMEOUT)
        confirm_response.raise_for_status()
        return confirm_response.json()["id"]

    raise ValueError(f"Unexpected upload response format: {file_data}")


_PROXY_SUBMIT_MUTATION = (
    "mutation ProxySubmit($assignmentId: ID!, $studentId: ID!, $fileIds: [ID!]!) {"
    "  createSubmission(input: {"
    "    assignmentId: $assignmentId,"
    "    submissionType: online_upload,"      # GraphQL enum — intentionally UNQUOTED
    "    studentId: $studentId,"              # presence of studentId = proxy submission
    "    fileIds: $fileIds"
    "  }) {"
    "    submission { _id attempt submittedAt state proxySubmitter }"
    "    errors { attribute message }"
    "  }"
    "}"
)


def read_submission(base_url: str, course_id: str, assignment_id: int, user_id: int,
                    token: str) -> dict:
    """The student's submission with its comments: the before-and-after the
    read-back compares (#445). Raises if Canvas can't be asked."""
    r = _req("GET", f"{base_url}/api/v1/courses/{course_id}/assignments/{assignment_id}"
                    f"/submissions/{user_id}",
             headers={"Authorization": f"Bearer {token}"},
             params={"include[]": "submission_comments"}, timeout=_TIMEOUT)
    r.raise_for_status()
    return r.json()


def _comment_count(submission: dict, text: str) -> int:
    return sum(1 for c in submission.get("submission_comments") or []
               if (c.get("comment") or "").strip() == text.strip())


def add_submission_comment(
    base_url: str,
    course_id: str,
    assignment_id: int,
    user_id: int,
    comment: str,
    token: str,
    before: int = 0,
) -> str:
    """Attach an instructor comment to the student's submission.

    The proxy-submission mutation takes no comment, so this is a separate REST
    call on the now-existing submission (authorized by the grading permission).
    A repeated PUT adds a second comment, so it's never sent twice (#445): a lost
    reply is settled by reading the comments back for one more copy of this text
    than the `before` count. Returns "sent" or "confirmed by reading it back";
    raises Unsure if it can't be confirmed.
    """
    try:
        r = _req("PUT", f"{base_url}/api/v1/courses/{course_id}/assignments/{assignment_id}"
                        f"/submissions/{user_id}",
                 headers={"Authorization": f"Bearer {token}"},
                 data={"comment[text_comment]": comment},
                 timeout=_TIMEOUT, safe_to_repeat=False)
    except _cr.UnsureWrite:
        r = None
    if not _lost(r):
        r.raise_for_status()
        return "sent"
    if _cr.settle(lambda: _comment_count(read_submission(
            base_url, course_id, assignment_id, user_id, token), comment) > before):
        return "confirmed by reading it back"
    raise Unsure("the comment may or may not have been added")


def submit_on_behalf(
    base_url: str,
    course_id: str,
    assignment_id: int,
    user_id: int,
    file_id: int,
    comment: str | None,
    token: str,
    before: dict | None = None,
) -> dict:
    """Submit an assignment on behalf of a student via the GraphQL proxy path.

    The REST `POST .../submissions` endpoint is a general grading call: it
    respects the assignment lock date and does NOT record a proxy submitter, so
    it is rejected (403/400) on a locked assignment. The real "Submit on behalf
    of student" feature is the GraphQL `createSubmission` mutation — passing
    `studentId` flips it into a proxy submission, which checks the proxy-submission
    permission (not the normal submit right), skips the lock, and stamps
    `proxySubmitter` as the in-Canvas evidence. `file_id` must already live in the
    student's submission files (see upload_file_to_student_submission).

    A resend would make a second attempt, so the mutation is never sent twice
    (#445). A lost reply (or a server error) is settled by reading the student's
    submission back: done only if a new attempt (past `before`'s) carries this
    file; otherwise Unsure. The comment follows the same rule.

    Returns:
        The `submission` object from the mutation (carries `proxySubmitter`),
        with "comment" set to how the comment went ("sent", "confirmed by
        reading it back") when one was given.
    """
    before = before or {}
    try:
        r = _req(
            "POST", f"{base_url}/api/graphql",
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            json={
                "query": _PROXY_SUBMIT_MUTATION,
                "variables": {
                    "assignmentId": str(assignment_id),
                    "studentId": str(user_id),
                    "fileIds": [str(file_id)],
                },
            },
            timeout=_TIMEOUT,
        )
    except _cr.UnsureWrite:
        r = None
    if _lost(r):
        submission = _settle_submission(base_url, course_id, assignment_id, user_id,
                                        token, file_id, before.get("attempt") or 0)
    else:
        r.raise_for_status()
        body = r.json()
        if body.get("errors"):  # transport/schema-level GraphQL errors
            raise RuntimeError(f"GraphQL error: {body['errors']}")
        result = body["data"]["createSubmission"]
        if result.get("errors"):  # mutation-level validation errors (e.g. permission)
            raise RuntimeError(f"createSubmission rejected: {result['errors']}")
        submission = result["submission"]
    if comment:
        # The submission has gone through: a comment that fails must never be
        # reported as a failed submission (a second try would be a second attempt).
        try:
            submission["comment"] = add_submission_comment(
                base_url, course_id, assignment_id, user_id, comment, token,
                before=_comment_count(before, comment))
        except Unsure:
            submission["comment"] = "unsure"
        except requests.RequestException as exc:
            submission["comment"] = f"not added ({exc})"
    return submission


def _settle_submission(base_url: str, course_id: str, assignment_id: int, user_id: int,
                       token: str, file_id: int, old_attempt: int) -> dict:
    """After a lost reply: read the student's submission back (P-LL6, L50) and
    count it done only if a new attempt carries this file. The proxy submitter
    isn't read, so it's left out ("confirmed" says how this was known). Raises
    Unsure otherwise."""
    def landed():
        s = read_submission(base_url, course_id, assignment_id, user_id, token)
        ok = ((s.get("attempt") or 0) > old_attempt
              and file_id in [a.get("id") for a in s.get("attachments") or []])
        return s if ok else None
    s = _cr.settle(landed)
    if not s:
        raise Unsure("the submission may or may not have gone through")
    return {"_id": s.get("id"), "attempt": s.get("attempt"), "submittedAt": s.get("submitted_at"),
            "state": s.get("workflow_state"), "proxySubmitter": None, "confirmed": True}


def get_assignment(base_url: str, course_id: str, assignment_id: int, token: str) -> dict:
    """Fetch assignment details from Canvas."""
    headers = {"Authorization": f"Bearer {token}"}
    r = _req(
        "GET", f"{base_url}/api/v1/courses/{course_id}/assignments/{assignment_id}",
        headers=headers,
        timeout=_TIMEOUT,
    )
    r.raise_for_status()
    return r.json()


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> int:
    ap = argparse.ArgumentParser(
        description="Submit assignment files on behalf of students (Slack/email submissions)",
        epilog=(
            "Common workflow: Student Slacks file → you save to Downloads/ → "
            "run this tool to submit it in Canvas on their behalf."
        ),
    )

    # Student identification (PII-free)
    id_group = ap.add_mutually_exclusive_group(required=True)
    id_group.add_argument("--deid-code", help="Student deid code (e.g., S-68BC40)")
    id_group.add_argument("--user-id", type=int, help="Canvas user_id (testing only)")

    # Assignment identification
    ap.add_argument(
        "--assignment-id",
        type=int,
        required=True,
        help="Canvas assignment ID",
    )

    # File to submit
    ap.add_argument(
        "--file",
        type=Path,
        required=True,
        help="Path to file to submit (e.g., ~/Downloads/essay.pdf)",
    )

    # Optional comment
    ap.add_argument(
        "--comment",
        help="Submission comment (e.g., 'Submitted via Slack on student behalf')",
    )

    # Execution control
    add_write_flag(ap, "--apply",
        action="store_true",
        help="Actually submit (without this, dry-run preview)",
    )

    ap.add_argument(
        "--master",
        type=Path,
        default=_DEFAULT_MASTER,
        help=f"deid master path (default {str(_DEFAULT_MASTER)!r})",
    )

    args = ap.parse_args()

    # Shared loader: .env (any depth) plus the ~/.canvas credential store, so the
    # token is found the same way every other tool finds it.
    try:
        from _env_loader import load_env
        load_env()
    except ImportError:
        pass

    # Resolve student user_id
    if args.deid_code:
        try:
            uid = resolve_deid_to_user_id(args.deid_code, args.master)
            print(f"Resolved {args.deid_code} → user_id {uid}")
        except (FileNotFoundError, KeyError) as e:
            print(f"ERROR: {e}", file=sys.stderr)
            return 1
    else:
        uid = args.user_id
        print(f"Using user_id {uid}")

    # Load Canvas credentials
    base_url = os.getenv("CANVAS_BASE_URL", "").rstrip("/")
    # Ensure base_url has a scheme (some .env files omit https://)
    if base_url and not base_url.startswith(("http://", "https://")):
        base_url = f"https://{base_url}"
    course_id = os.getenv("CANVAS_COURSE_ID", "")
    token = os.getenv("CANVAS_API_TOKEN", "")

    if not all([base_url, course_id, token]):
        print(
            "ERROR: Missing Canvas credentials. Set in .env:\n"
            "  CANVAS_BASE_URL=https://byui.instructure.com\n"
            "  CANVAS_COURSE_ID=123456\n"
            "  CANVAS_API_TOKEN=...",
            file=sys.stderr,
        )
        return 1

    # The course guard, set for an intervention (#475): a course with students
    # enrolled is the normal target; a folder above several courses still refuses.
    _course_guard(base_url, {"Authorization": f"Bearer {token}"}, course_id,
                  mode="write" if args.apply else "read", per_student=True)

    # Validate file exists
    file_path = args.file.expanduser().resolve()
    if not file_path.exists():
        print(f"ERROR: File not found: {file_path}", file=sys.stderr)
        return 1

    # Fetch assignment details
    print(f"\nFetching assignment {args.assignment_id}...")
    try:
        assignment = get_assignment(base_url, course_id, args.assignment_id, token)
        print(f"Assignment: {assignment['name']}")
    except requests.RequestException as e:
        print(f"ERROR: couldn't read the assignment from Canvas. Nothing was submitted. "
              f"({e})", file=sys.stderr)
        return 1

    # Preview mode
    if not args.apply:
        print("\n[DRY RUN] Would perform these actions:")
        print(f"  1. Upload file: {file_path.name} ({file_path.stat().st_size} bytes)")
        print(f"  2. Submit on behalf of user {uid}")
        print(f"     Assignment: {assignment['name']} (ID {args.assignment_id})")
        if args.comment:
            print(f"     Comment: {args.comment}")
        print("\nRe-run with --apply to execute.")
        return 0

    # What the student's submission looks like now, so a lost reply can be
    # settled by comparing (#445). Read before anything is sent.
    try:
        before = read_submission(base_url, course_id, args.assignment_id, uid, token)
    except requests.RequestException as e:
        print(f"ERROR: couldn't read the student's submission from Canvas. Nothing was "
              f"submitted. ({type(e).__name__})", file=sys.stderr)
        return 1

    # Apply mode: Upload into the student's submission files, then proxy-submit
    print(f"\nUploading {file_path.name} into the student's submission files...")
    try:
        file_id = upload_file_to_student_submission(
            base_url, course_id, args.assignment_id, uid, file_path, token
        )
        print(f"  ✓ Uploaded (Canvas file_id: {file_id})")
    except Exception as e:
        print(f"  ✗ Upload failed: {e}. Nothing was submitted; running it again is safe "
              f"(an unsubmitted copy of the file may be left in the student's files).",
              file=sys.stderr)
        return 1

    print(f"\nSubmitting on behalf of user {uid} (GraphQL proxy)...")
    try:
        submission = submit_on_behalf(
            base_url,
            course_id,
            args.assignment_id,
            uid,
            file_id,
            args.comment,
            token,
            before=before,
        )
    except Unsure:
        print("  Unsure: Canvas's reply was lost, or it answered with a server error, and "
              "the submission couldn't be confirmed. Check the student's submission in "
              "SpeedGrader before running it again: if it went through, running it again "
              "would make a second attempt.", file=sys.stderr)
        print(f"  The file was uploaded{'; the comment wasn' + chr(39) + 't sent' if args.comment else ''}.",
              file=sys.stderr)
        return 1
    except Exception as e:
        print(f"  ✗ Submission failed: {e}", file=sys.stderr)
        print(
            "\nFile was uploaded but submission failed. "
            "You may need to submit manually in SpeedGrader.",
            file=sys.stderr,
        )
        return 1
    print(f"  ✓ Submitted (attempt {submission.get('attempt', '?')}, id {submission.get('_id', 'N/A')})")
    print(f"     Submitted at: {submission.get('submittedAt', 'N/A')}")
    print(f"     State: {submission.get('state', 'N/A')}")
    if submission.get("confirmed"):
        print("     Submission confirmed by reading it back: a new attempt with this file "
              "(the proxy submitter wasn't read)")
    else:
        print(f"     Proxy submitter (evidence): {submission.get('proxySubmitter', 'N/A')}")
    if args.comment and str(submission.get("comment", "")).startswith("not added"):
        print(f"  The submission went through, but the comment wasn't added: "
              f"{submission['comment'][10:]}. Add it in SpeedGrader (don't submit again).",
              file=sys.stderr)
        return 1
    if args.comment and submission.get("comment") == "unsure":
        print(f"  Unsure: the comment's reply was lost and it couldn't be confirmed. Check "
              f"the submission's comments in SpeedGrader before adding it again (a second "
              f"try would add a second copy).", file=sys.stderr)
        return 1
    if args.comment:
        print(f"     Comment added ({submission.get('comment')}): {args.comment}")
    print("\n✓ Submission complete! Assignment now appears in SpeedGrader.")

    return 0


if __name__ == "__main__":
    sys.exit(main())

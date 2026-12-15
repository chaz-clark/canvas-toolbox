#!/usr/bin/env python3
"""
grader_fetch_resubmissions.py — Detect and report Canvas resubmissions needing grading.

Part of the canvas-toolbox generic grader skill (v1.7.12+). See:
  - grading_readme.md (faculty-facing pipeline)
  - lib/agents/canvas_grader.md (agent-facing pipeline)
  - lib/agents/knowledge/grader_knowledge.md (FERPA two-zone architecture)

WHY THIS EXISTS
  Canvas marks submissions as "needs grading" when a student resubmits AFTER
  receiving a grade. This happens when:
    - Student receives "incomplete" or low grade
    - Student fixes issues and resubmits
    - Canvas detects submitted_at > graded_at → "needs grading" flag

  Problem: These resubmissions are easy to overlook because:
    1. They already have a grade (so don't show as "ungraded")
    2. Canvas's needs_grading_count includes them but doesn't explain WHY
    3. No built-in "show me resubmissions" filter in Canvas UI

  Real-world impact: in one course, 21 resubmissions across 10
  assignments went unnoticed for weeks because only new/ungraded submissions
  were being checked. This tool prevents that.

WHAT IT DOES
  1. Queries Canvas Submissions API for a course or specific assignment
  2. Identifies submissions where:
     - submitted_at > graded_at (resubmitted after grading), OR
     - submitted but never graded (graded_at is null)
  3. Generates a review report with:
     - User IDs (no names — FERPA Zone 2)
     - Submission timestamps
     - Current grade status
     - SpeedGrader links for review
  4. Optionally scans ALL assignments with needs_grading_count > 0

OUTPUT
  Markdown file: `resubmissions_report_<assignment_id>.md` or
                 `resubmissions_report_all.md`

  Contains:
    - Summary table of resubmissions by assignment
    - Per-student breakdown
    - SpeedGrader URLs for instructor review
    - Grade decision template (JSON format for grader_push.py)

FERPA / SECURITY BOUNDARY
  * Output files use user_id only (Canvas internal DB ID, not directory info)
  * No student names in filenames, console output, or reports
  * SpeedGrader links are safe (require Canvas login + instructor role)
  * Review reports are FERPA Zone 2 compliant

WORKFLOW (with grader_push.py)
  1. Fetch resubmissions:
       python grader_fetch_resubmissions.py --course-id 415322 --all

  2. Review submissions in Canvas SpeedGrader (links in report)

  3. Create grades JSON:
       {
         "assignment_id": 16858475,
         "grades": [
           {"user_id": 12345, "grade": "complete", "comment": "Good work."}
         ]
       }

  4. Push grades with AI disclosure (v1.7.12+):
       python grader_push.py --grades-file grades.json

USAGE
  # Check specific assignment
  python grader_fetch_resubmissions.py \\
    --course-id 415322 \\
    --assignment-id 16858475

  # Check all assignments with needs_grading_count > 0
  python grader_fetch_resubmissions.py \\
    --course-id 415322 \\
    --all

  # Output to specific directory
  python grader_fetch_resubmissions.py \\
    --course-id 415322 \\
    --all \\
    --output-dir grading/resubmissions

DESIGN NOTES
  * Queries submissions API (not gradebook) for real-time status
  * Handles Canvas's inconsistent needs_grading_count (reports actual state)
  * No auto-grading (manual review required for resubmissions)
  * Compatible with grader_push.py for grade submission
"""

import os
import sys
import argparse
import requests
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Dict

import _canvas_retry as _cr  # retry through a dropped connection (#445)

try:
    from _env_loader import load_env  # the course's .env and the token file (#462)
    load_env()
except ImportError:
    pass

# Single source of truth for "is this a resubmission" — shared with the
# grader_push.py --regrade gate so detection and the re-grade action agree.
from grader_push import classify_submission_state

class CanvasReadError(Exception):
    """A read from Canvas failed, so the check can't say what needs grading (#855)."""


def normalize_base_url(base: str) -> str:
    """The Canvas address as the other tools take it: `https://` added when missing (#855)."""
    base = (base or '').strip().rstrip('/')
    if base and not base.startswith('http'):
        base = 'https://' + base
    return base


def get_canvas_config():
    """The Canvas token and address, from the token file or the course's .env."""
    token = os.getenv('CANVAS_API_TOKEN')
    if not token:
        print("No Canvas token is set up on this computer, so nothing was checked. "
              "(CANVAS_API_TOKEN; cb_enter_token.py --popup saves one.)", file=sys.stderr)
        sys.exit(1)
    return token, normalize_base_url(os.getenv('CANVAS_BASE_URL', ''))


def _get_all(url: str, headers: dict, params: dict | None = None):
    """Every page of a Canvas list (a page-one-only read missed students and
    assignments past the 100th, #855); raises CanvasReadError on any failure."""
    out: list = []
    params = {**(params or {}), 'per_page': 100}
    try:
        while url:
            response = _cr.request('GET', url, headers=headers, params=params, timeout=30,
                                   client=requests)
            response.raise_for_status()
            page = response.json()
            if not isinstance(page, list):
                return page
            out.extend(page)
            url = (getattr(response, 'links', None) or {}).get('next', {}).get('url')
            params = None  # the next link carries them
    except (requests.exceptions.RequestException, ValueError) as e:
        raise CanvasReadError(str(e)) from e
    return out


def fetch_assignment_info(course_id: int, assignment_id: int, headers: dict, base_url: str) -> Dict:
    """Fetch assignment name and metadata."""
    return _get_all(f'{base_url}/api/v1/courses/{course_id}/assignments/{assignment_id}', headers)


def fetch_resubmissions(course_id: int, assignment_id: int, headers: dict, base_url: str) -> List[Dict]:
    """
    Fetch all resubmissions for an assignment.

    Returns submissions where:
    - submitted_at > graded_at (resubmitted after grading), OR
    - submitted but never graded (graded_at is null)
    """
    url = f'{base_url}/api/v1/courses/{course_id}/assignments/{assignment_id}/submissions'
    # #667: with the rubric, so a rubric filled in with no grade is reported as --regrade sees it.
    submissions = _get_all(url, headers, {'include[]': 'rubric_assessment'})
    resubmissions = []

    for s in submissions:
        submitted_at = s.get('submitted_at')
        if not submitted_at:
            continue  # no real attempt to review

        # SINGLE definition of "resubmission" — shared with grader_push.py's
        # --regrade gate (classify_submission_state), so what this report flags is
        # exactly what --regrade will act on. Timestamp-based, so it also catches
        # resubmissions whose workflow_state is stuck at "graded" (issue #226).
        state = classify_submission_state(s)
        if state == 'resubmitted':
            reason = 'Resubmitted after grading'
        elif state == 'ungraded':
            reason = 'Never graded'
        elif state == 'rubric_filled':
            reason = 'Rubric filled in, no grade yet'
        else:  # graded_current — already graded, no newer submission
            continue

        resubmissions.append({
            'user_id': s['user_id'],
            'submitted_at': submitted_at,
            'graded_at': s.get('graded_at'),
            'current_grade': s.get('grade'),
            'workflow_state': s.get('workflow_state'),
            'attempt': s.get('attempt'),
            'reason': reason,
        })

    return resubmissions


def get_assignments_needing_grading(course_id: int, headers: dict, base_url: str) -> List[Dict]:
    """Fetch all assignments with needs_grading_count > 0."""
    assignments = _get_all(f'{base_url}/api/v1/courses/{course_id}/assignments', headers)

    needs_grading = []
    for a in assignments:
        count = a.get('needs_grading_count', 0)
        if count > 0:
            needs_grading.append({
                'id': a['id'],
                'name': a['name'],
                'needs_grading_count': count,
                'due_at': a.get('due_at'),
                'points_possible': a.get('points_possible')
            })

    return needs_grading


def generate_report(course_id: int, assignment_id: int, assignment_name: str,
                   resubmissions: List[Dict], base_url: str) -> str:
    """Generate Markdown report for instructor review."""

    timestamp = datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')

    report = f"""# Resubmissions Needing Grading

**Assignment**: {assignment_name} ({assignment_id})
**Course ID**: {course_id}
**Generated**: {timestamp}
**Resubmissions Found**: {len(resubmissions)}

---

## Summary

This assignment has {len(resubmissions)} resubmission(s) where students submitted AFTER receiving a grade.
Canvas marks these as "needs grading" but they require manual review.

"""

    if not resubmissions:
        report += "✅ No resubmissions found. All submissions are up to date.\n"
        return report

    report += "## Resubmissions\n\n"

    for r in resubmissions:
        report += f"""### user_id {r['user_id']}

- **Reason**: {r['reason']}
- **Submitted**: {r['submitted_at']}
- **Last graded**: {r['graded_at'] or 'NEVER'}
- **Current grade**: {r['current_grade'] or 'None'}
- **Attempt**: {r['attempt']}
- **SpeedGrader**: {base_url}/courses/{course_id}/gradebook/speed_grader?assignment_id={assignment_id}&student_id={r['user_id']}

"""

    report += """---

## Next Steps

1. **Review each submission** using the SpeedGrader links above
2. **Determine new grades** based on the resubmission
3. **Create grades JSON** for grader_push.py:

```json
{
  "assignment_id": """ + str(assignment_id) + """,
  "assignment_name": \"""" + assignment_name + """\",
  "grades": [
"""

    for i, r in enumerate(resubmissions):
        comma = "," if i < len(resubmissions) - 1 else ""
        report += f"""    {{"user_id": {r['user_id']}, "grade": "complete", "comment": ""}}{comma}
"""

    report += """  ]
}
```

4. **Update grades in Canvas** with AI disclosure (v1.7.12+):
   ```bash
   python grader_push.py --grades-file grades.json
   ```

---

**FERPA — AI-readable**: This report uses user_id only (no names).
**Canvas-Toolbox**: v1.7.12+ compatible
"""

    return report


def main():
    parser = argparse.ArgumentParser(
        description='Detect Canvas resubmissions needing grading',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Check specific assignment
  python grader_fetch_resubmissions.py --course-id 415322 --assignment-id 16858475

  # Check all assignments with needs_grading_count > 0
  python grader_fetch_resubmissions.py --course-id 415322 --all

  # Custom output directory
  python grader_fetch_resubmissions.py --course-id 415322 --all --output-dir grading/resubmissions
        """
    )

    parser.add_argument('--course-id', type=int, required=True,
                       help='Canvas course ID')
    parser.add_argument('--assignment-id', type=int,
                       help='Specific assignment ID to check')
    parser.add_argument('--all', action='store_true',
                       help='Check all assignments with needs_grading_count > 0')
    parser.add_argument('--output-dir', type=str, default='.',
                       help='Output directory for reports (default: current directory)')
    parser.add_argument('--base-url', type=str,
                       help='Canvas address (default: CANVAS_BASE_URL from the token file or .env)')

    args = parser.parse_args()

    if not args.assignment_id and not args.all:
        parser.error('Must specify either --assignment-id or --all')

    # Get Canvas API config
    token, base_url = get_canvas_config()
    if args.base_url:
        base_url = normalize_base_url(args.base_url)
    if not base_url:
        print("No Canvas address is set up, so nothing was checked. "
              "(CANVAS_BASE_URL in the token file, or --base-url.)", file=sys.stderr)
        sys.exit(1)
    try:
        _check(args, headers_for(token), base_url)
    except CanvasReadError as e:
        # #855: a failed read never reads as "nothing to grade".
        print("Couldn't read the course from Canvas, so this did NOT check what needs "
              f"grading. Nothing was changed. ({e})", file=sys.stderr)
        sys.exit(2)


def headers_for(token: str) -> dict:
    return {'Authorization': f'Bearer {token}', 'Content-Type': 'application/json'}


def _check(args, headers: dict, base_url: str) -> None:
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    total_resubmissions = 0

    if args.all:
        print(f"Fetching all assignments with ungraded submissions (course {args.course_id})...")
        assignments = get_assignments_needing_grading(args.course_id, headers, base_url)

        if not assignments:
            print("No assignments found with needs_grading_count > 0")
            return

        print(f"\nFound {len(assignments)} assignments to check:\n")

        for a in assignments:
            print(f"Checking: {a['name']} ({a['id']})...")
            resubmissions = fetch_resubmissions(args.course_id, a['id'], headers, base_url)

            if resubmissions:
                total_resubmissions += len(resubmissions)
                print(f"  ✓ {len(resubmissions)} resubmission(s) found")

                report = generate_report(args.course_id, a['id'], a['name'], resubmissions, base_url)
                report_file = output_dir / f"resubmissions_{a['id']}_{a['name'].replace(' ', '_').replace(':', '')[:50]}.md"
                report_file.write_text(report)
                print(f"  → Report: {report_file}")
            else:
                print(f"  • No resubmissions")

            print()

        print(f"Total resubmissions across all assignments: {total_resubmissions}")
        print(f"Reports saved to: {output_dir}/")

    else:
        # Single assignment
        assignment_info = fetch_assignment_info(args.course_id, args.assignment_id, headers, base_url)
        assignment_name = assignment_info['name']

        print(f"Checking: {assignment_name} ({args.assignment_id})...")
        resubmissions = fetch_resubmissions(args.course_id, args.assignment_id, headers, base_url)

        if resubmissions:
            print(f"\n✓ Found {len(resubmissions)} resubmission(s):")
            for r in resubmissions:
                print(f"  - user_id {r['user_id']}: {r['reason']}")

            report = generate_report(args.course_id, args.assignment_id, assignment_name,
                                   resubmissions, base_url)
            report_file = output_dir / f"resubmissions_{args.assignment_id}_{assignment_name.replace(' ', '_').replace(':', '')[:50]}.md"
            report_file.write_text(report)
            print(f"\nReport: {report_file}")
        else:
            print("\n• No resubmissions found")

    print("\nDone.")


if __name__ == '__main__':
    main()

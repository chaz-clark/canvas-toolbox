#!/usr/bin/env python3
"""
fix_group_override_recalc.py — Force Canvas to recalculate assignment overrides
when they're not applying correctly.

WHY THIS EXISTS
  Canvas doesn't always automatically trigger SubmissionLifecycleManager.recompute_users_for_course
  when overrides are created or modified via the REST API.

  Two common scenarios:

  1. **Group membership changes via API**: Remove/re-add a user to a Canvas group via REST API
     (DELETE /groups/:id/memberships/:membership_id then POST /groups/:id/memberships)
     → Assignment overrides for that group don't apply to the user

  2. **Student accommodations via API**: Apply individual student overrides via accommodation tools
     (student_late_accommodation.py, student_quiz_time_extension.py, apply_sas_accommodations.py)
     → Override is created but sometimes doesn't take effect immediately

  The Canvas UI handles recalculation automatically, but bare API calls don't always trigger it.

THE FIX
  "Touch" the assignment override by performing a no-op PUT (re-set the same values).
  This triggers Canvas's assignment_override_updated event and forces recalculation.

  For a given group OR student:
  1. Find all assignments that have overrides targeting the group/student
  2. For each override, perform a no-op PUT (re-set the same values)
  3. This triggers Canvas's internal recalculation logic
  4. The user can now submit

USAGE
  # Fix overrides for a specific group
  uv run python lib/tools/fix_group_override_recalc.py \\
    --course-id 123456 \\
    --group-id 234567

  # Fix overrides for a specific student
  uv run python lib/tools/fix_group_override_recalc.py \\
    --course-id 123456 \\
    --student-id 900003

  # Check what overrides would be updated (dry run)
  uv run python lib/tools/fix_group_override_recalc.py \\
    --course-id 123456 \\
    --student-id 900003 \\
    --dry-run

REQUIRES in .env: CANVAS_API_TOKEN, CANVAS_BASE_URL

WHEN TO USE THIS
  Use this tool as a "force refresh" when:
  - An accommodation was applied but the student still can't submit
  - A group override exists but members can't access the assignment
  - You changed group membership via API and overrides aren't working
  - Any scenario where an override should work but doesn't

  This is a safe troubleshooting tool - it only touches existing overrides,
  never creates new ones, and preserves all values.

INTEGRATION WITH ACCOMMODATION TOOLS
  This tool is designed to work AFTER accommodation tools have been used:
  - student_late_accommodation.py
  - student_quiz_time_extension.py
  - apply_sas_accommodations.py

  If accommodations are applied but still not working, run this tool to
  force Canvas to recalculate.

IMPLEMENTATION NOTE (v1.5.1+)
  This tool uses a dispatcher pattern to choose between Rust and Python implementations:

  **Rust (recommended)**: 10-100x faster (5-10 min → 5-15 sec for 100+ assignments)
    - Uses concurrent HTTP requests (tokio + reqwest)
    - Install via: cb-init --with-rust
    - Or manually: cd lib/tools/fix_override_recalc_rs && cargo build --release

  **Python (fallback)**: Automatic fallback when Rust binary not available
    - Sequential HTTP requests (slower but reliable)
    - No additional setup required
    - Same functionality, just takes longer

  The tool automatically detects which implementation is available and uses the
  fastest one. If Rust binary is missing, it warns you and falls back to Python.
  It also asks the binary its version and uses it only if it matches
  _RUST_VERSION: a binary is built once per machine, so one built from older
  source (before the #506/#518 fixes to paging and to the touch) is never run.
"""

import argparse
import os
import subprocess
import sys
from pathlib import Path

from canvas_course_guard import enforce as _course_guard  # set for an intervention (#502)

# It re-saves overrides on every run; --dry-run only lists them (grade_guardian
# doesn't ask for that preview, see PREVIEW_FLAGS there).
WRITES_ON_EVERY_RUN = True

try:
    from _env_loader import load_env
    load_env()
except ImportError:
    # Fallback if _env_loader isn't available
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Force Canvas to recalculate assignment overrides",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    # Mutually exclusive: group OR student
    target = ap.add_mutually_exclusive_group(required=True)
    target.add_argument("--group-id", type=int, help="Canvas group ID")
    target.add_argument("--student-id", type=int, help="Canvas student user ID")

    ap.add_argument("--course-id", type=int, required=True, help="Canvas course ID")
    ap.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would be updated without making changes",
    )

    args = ap.parse_args()

    # Get env vars
    base_url = os.environ.get("CANVAS_BASE_URL", "").rstrip("/")
    if base_url and not base_url.startswith(("http://", "https://")):
        base_url = f"https://{base_url}"

    token = os.environ.get("CANVAS_API_TOKEN", "")

    if not base_url or not token:
        print(
            "ERROR: CANVAS_BASE_URL and CANVAS_API_TOKEN must be set in .env",
            file=sys.stderr,
        )
        return 2

    # The course guard, before the Rust or the Python version starts (#502). This
    # tool takes --course-id on the command line, so the out-of-folder check is
    # the one that matters: a mistyped id refuses, CB_COURSE_SWITCH allows it.
    # Set for an intervention: a course with students is the normal target. A
    # --group-id run changes several students' dates, not one, but it's the same
    # kind of targeted change, and this tool has no --allow-enrolled: without
    # per_student every course with students would be refused.
    _course_guard(base_url, {"Authorization": f"Bearer {token}"}, str(args.course_id),
                  mode="read" if args.dry_run else "write", per_student=True)

    rust_dir = Path(__file__).parent / "fix_override_recalc_rs"
    rust_bin = rust_dir / "target" / "release" / "fix-override-recalc"
    ok, why = rust_binary_ok(rust_bin)
    if ok:
        cmd = [str(rust_bin), "--course-id", str(args.course_id),
               "--base-url", base_url, "--token", token]
        if args.group_id:
            cmd.extend(["--group-id", str(args.group_id)])
        elif args.student_id:
            cmd.extend(["--student-id", str(args.student_id)])
        if args.dry_run:
            cmd.append("--dry-run")
        try:
            return subprocess.run(cmd, check=False).returncode
        except KeyboardInterrupt:
            print("\nInterrupted by user", file=sys.stderr)
            return 130

    if why == "isn't built":
        print("Using the Python version (the faster Rust version isn't built).", file=sys.stderr)
    else:
        print(f"Using the Python version: the faster Rust version here {why}. The agent "
              f"can rebuild it with `cargo build --release` in {rust_dir}.", file=sys.stderr)
    from _fix_group_override_recalc_python import run_python_fallback

    return run_python_fallback(
        course_id=args.course_id,
        base_url=base_url,
        token=token,
        student_id=args.student_id,
        group_id=args.group_id,
        dry_run=args.dry_run,
        quiet=False,
    )

# The Rust source's version this toolkit trusts (Cargo.toml's `version`; a test
# keeps the two equal). Bump both whenever the Rust code's behaviour changes.
_RUST_VERSION = "0.2.0"


def rust_binary_ok(rust_bin: Path) -> tuple[bool, str]:
    """(True, "") only if the binary exists and reports _RUST_VERSION; otherwise
    (False, why). A binary built before #518 has the paging and touch bugs, and
    rebuilding is the only way an existing install gets the fixed source."""
    if not rust_bin.exists():
        return False, "isn't built"
    try:
        r = subprocess.run([str(rust_bin), "--version"], capture_output=True,
                           text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, f"couldn't be run ({exc})"
    words = r.stdout.split() if r.returncode == 0 else []
    version = words[-1] if words else ""
    if version != _RUST_VERSION:
        return False, (f"was built from older source (version {version or 'unknown'}; "
                       f"this toolkit needs {_RUST_VERSION})")
    return True, ""


if __name__ == "__main__":
    sys.exit(main())

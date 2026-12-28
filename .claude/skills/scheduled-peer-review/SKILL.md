---
name: scheduled-peer-review
description: Set up and validate the opt-in GitHub Actions scheduler for deterministic Canvas group peer-review pairing.
---

# Scheduled peer-review pairing

**Goal:** peer reviewers are paired on time each week without anyone starting it, and never in a
real course before the instructor has seen it work.

This is an advanced-user deployment. It installs a course-owned GitHub Actions
workflow that periodically runs `peer_review_schedule.py`, which gates the
configured local-time window and delegates Canvas work to the existing,
idempotent `peer_review_assign.py` tool.

## Is a schedule what they need?

- **Pair reviewers once, now:** no schedule. `peer_review_assign.py` pairs each student with
  everyone in their group, so it gives 2 reviews each only in groups of 3.
- **A set number of reviews from anyone in the class:** Canvas does that itself, on a date, with
  the assignment's own peer review setting (the `course-build` skill).
- **Groupmates, every week, for one assignment:** this skill.

## The trial run comes first, always

A schedule adds reviews to a real class with nobody watching, and they have to be removed by
hand. So before it's switched on, the instructor sees a preview from that course: how many
reviews, for which assignment and group set. "Skip the testing" or "I trust you" doesn't
replace it. Say so, and offer to run the preview now: it changes nothing.

## Ownership boundary

- Canonical tools, examples, and this skill live in `canvas-toolbox`.
- The concrete workflow belongs in the course folder at
  `.github/workflows/peer-review-sync.yml`.
- The course schedule belongs at `.canvas/peer-review-schedule.yml`.
- Do not install either automatically through `cb_flatten` or `cb_update`.
- Canvas credentials belong in GitHub Actions secrets. The course ID may be a
  repository variable; never commit a token.

## Setup

1. Confirm the course folder is a flat-layout install of the toolkit and that
   `lib/tools/peer_review_assign.py` is present.
2. Copy `scaffold/peer-review-schedule.yml.example` to
   `.canvas/peer-review-schedule.yml` and set the assignment/group set, term
   window, lock time, and `America/Denver` (or the course's actual IANA zone).
3. Copy `scaffold/peer-review-sync.yml.example` to
   `.github/workflows/peer-review-sync.yml`.
4. Authenticate the GitHub CLI for the course folder's GitHub repository, then use
   the secret-safe helper from the course folder:

   ```text
   uv run python lib/tools/github_actions_setup.py --repo OWNER/COURSE
   uv run python lib/tools/github_actions_setup.py --repo OWNER/COURSE --apply --yes
   ```

   The helper reads only `CANVAS_API_TOKEN`, `CANVAS_BASE_URL`, and
   `CANVAS_COURSE_ID`. The course ID comes from `.env` only; the token and the
   Canvas address come from `.env`, or from the token file (`~/.canvas/config`)
   when `.env` leaves them blank, which is the usual case since 2.18.0. It
   writes the first two as repository secrets and the course ID as a repository
   variable. It never prints secret values, and its preview says which file
   each value comes from. Without `--apply --yes`, it only previews.
5. Run the workflow manually with `apply` unchecked and verify the counts.
6. Validate against a real Canvas sandbox. Only then, and once the instructor has seen the
   preview from their own course and said yes, set `allow_enrolled: true`
   for an enrolled production course and enable the schedule.

## Safety properties

- The schedule only previews by default.
- The local lock time is evaluated with `zoneinfo`; the GitHub cron is only a
  polling cadence, so DST changes do not require editing the workflow.
- Runs outside the configured window or before the lock time are no-ops.
- Pairing writes remain idempotent and read-back verified through
  `peer_review_assign.py`.
- The scheduler prints counts/status only; it does not print student names or
  submission contents.
- A non-zero tool result fails the GitHub job and surfaces through GitHub's
  normal notification/history mechanisms.
- The setup helper never uses `gh secret set --env-file .env`; it allowlists
  the three expected keys so unrelated `.env` values cannot be uploaded.

## Known limits

- **Scheduled workflows stop quietly.** GitHub only runs `schedule:` triggers from the
  default branch, and disables them in a public repository after 60 days with no repo
  activity. A stopped schedule produces no failure to notify you about — check the
  Actions tab before each peer-review window.
- **Verified so far (sandbox, no enrolled students):** the in-window preview delegates
  and prints counts only; a run outside the window is a no-op that exits 0; an unknown
  assignment fails the job with exit 2. **Not yet verified:** real pairing under the
  scheduler, which needs enrolled students (see `canvas_api_lessons_learned.md` L25).
  Do that preview on your own course before enabling the schedule.

<!-- canvas-toolbox:tools (generated from agent-packages/*/manifest.yaml by package_catalog.py: edit the manifests, not this table) -->
## Tools for this kind of work

What each tool does for the course, how it changes Canvas (from the course folder, directly, or in another course), and whether it asks the instructor first every time (a tool that changes Canvas asks before each change).

| Tool | What it does | How it changes Canvas | Asks first, every time |
|---|---|---|---|
| `github_actions_setup.py` | Copies the course's Canvas connection settings into its GitHub repository, so scheduled peer-review pairing can run there. | doesn't | yes |
| `peer_review_schedule.py` | Checks whether a scheduled peer-review pairing is due, and pairs reviewers when it is. | directly in Canvas | yes |
<!-- /canvas-toolbox:tools -->

<!-- GENERATED by lib/tools/generate_adapters.py from skills/scheduled-peer-review/SKILL.md — do not edit this copy directly; edit the canonical file and regenerate. schema_version: 1 -->

# ADR-004: One approval for an exact course-content plan

**Status:** accepted
**Date:** 2026-12-23
**Spec:** #1027

## Context

A course redesign can require many related Canvas operations. Asking for approval once
per operation creates approval fatigue, while allowing arbitrary repeated writes after
one yes would weaken the existing course-write safeguards. The instructor wants one
review of the full plan and one approval for that exact plan, including quiz and
non-quiz course-content operations.

## Decision

- If the instructor has no plan, the agent asks focused planning questions and offers
  recommendations. It presents the course, exact actions and targets, dependencies,
  expected before/after state, validation, read-back checks, door, and blast radius
  together before asking for one approval.
- `canvas_change_plan.py` accepts a YAML plan bound to the active course ID. The agent
  previews the whole plan and its SHA-256, then applies only when the instructor has
  approved and the same hash is supplied.
- The first release renders exact operations for updates to one course-folder file and
  quiz assignments to Canvas Sections. Course-file hashes bind content changes to the
  reviewed plan. Quiz assignments to individual students, Blueprint-wide updates,
  direct assignment-date overrides, grading, student interventions, external writes,
  and other Course Design writers stay on their existing workflows.
- The runner invokes each existing writer with its exact argument list, in order, and
  never calls the Canvas API itself. Each writer retains its course guard, validation,
  and read-back behavior. The runner stops at the first failure, reports later steps as
  not tried, and saves a timestamped result log beside the plan.
- In Codex automatic mode, one approved runner command establishes short-lived passes
  for the exact child invocations in the hash-checked plan. Each pass is consumed once;
  an absent hook, mismatched argument, changed course switch, or expired plan stops the
  write.

- Each writer tells the runner how its change ended: done, not done or unsure
  (`_change_result.py`, #1053). Only the writer can say done. A writer that stops without
  saying is not done if it sent Canvas nothing, and unsure otherwise. The runner stops at
  the first change that isn't done.

## Consequences

- One instructor approval covers a reviewed plan of course-content operations.
- A plan file changed after preview cannot run with the old approval hash.
- Each run leaves a timestamped JSON record beside the plan with the reviewed plan,
  hash, and per-operation results.
- If an operation fails, earlier operations may already be complete. The runner stops,
  reports each attempted operation, and does not retry; the agent must read Canvas back
  before deciding whether any retry is safe.
- The plan runner is a new Canvas writer, so its manifest declaration and write flag
  stay checked against the same registries as other writers.
- This is a two-way door in code, with a wide blast radius because it coordinates
  existing Canvas writers. The plan file, hash check, existing writer gates, exact
  Codex passes, and stop-on-failure behavior limit the effect to reviewed operations.

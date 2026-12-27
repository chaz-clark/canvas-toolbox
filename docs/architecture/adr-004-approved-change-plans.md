# ADR-004: One approval for an exact course-content plan

**Status:** accepted; its scope is widened by [ADR-005](adr-005-new-quizzes-in-a-plan.md)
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
- The yes may come before the plan's file is written (#1056): when the instructor saw every
  change in full and said to go ahead, the agent writes the file, previews it, and applies
  it only if the preview shows those same changes. Anything different needs a new yes,
  except leaving out a change nothing else depends on, which is reported as not done.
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
- The preview reads each item in Canvas and keeps a fingerprint of it in
  `.canvas/plans/<plan hash>.json` (#1054). Applying reads them all again before anything
  is sent, and refuses the whole plan if one changed. The first fingerprint stands: a
  second preview of the same file doesn't replace it, so going ahead takes a changed plan
  and a new yes.
- Applying a stopped plan again reads Canvas first and sends only what isn't there. What's
  there is decided by comparing Canvas with the plan and with what the plan put there.
  Fingerprints are kept per item, not per change, and saved after every step, so several
  changes to one quiz keep their order and a run that is cut off can continue.
- After a dropped connection the change is read back: there is done, the reviewed version
  is not done, and anything else stays unsure and is never sent again by that plan. When
  Canvas answered and took only part, the change is unsure too, but what landed is known,
  so applying again sends the rest.
- Question banks are the exception: Canvas can only export one, which is slow, so the
  writer checks it when its turn comes.

## Consequences

- One instructor approval covers a reviewed plan of course-content operations.
- A plan file changed after preview cannot run with the old approval hash.
- Each run leaves a timestamped JSON record beside the plan with the reviewed plan,
  hash, and per-operation results.
- If an operation fails, earlier operations may already be complete. The runner stops,
  reports each attempted operation, and does not retry. The same approved plan can be
  applied again; it reads Canvas first.
- A plan must be previewed on this computer, while Canvas can be read, before it's applied.
- The plan runner is a new Canvas writer, so its manifest declaration and write flag
  stay checked against the same registries as other writers.
- This is a two-way door in code, with a wide blast radius because it coordinates
  existing Canvas writers. The plan file, hash check, existing writer gates, exact
  Codex passes, and stop-on-failure behavior limit the effect to reviewed operations.

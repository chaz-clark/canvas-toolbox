---
name: audit
description: Use for READ-MOSTLY analysis of a Canvas course's design quality — one-command health checks (course_audit), structural checks after updating Canvas (course_quality_check), the 8-framework instructional-design audit stack, rubric quality/coverage, and blueprint exception reports. Load this when the task is "check / audit / report on" a course's structure or instructional design. (For Title IV engagement / unofficial-withdrawal compliance, use the `title-iv` skill instead.)
---

# Audit

**Goal:** the instructor knows what is worth fixing in the course, most important first, and
decides what happens to each finding. Nothing in the course changes during an audit.

Analyze course structure, instructional-design quality, and Title IV engagement.
These tools mostly **read**; they surface problems, they don't apply fixes.

> The **constitution** (AGENTS.md) binds you: local-only files (FERPA) are never read, and
> reports containing student names are written OUTSIDE the repo (see Title IV below).

**Findings go on the board, not into the void.** When an audit surfaces something worth
fixing, log it as a card in the course's `IMPROVEMENTS.md` (the `improve` skill) with
`src: audit <date>` — so it's tracked to *done*, not filed in a one-off report and
forgotten. An audit's real output is a prioritized set of cards.

**Then ask before changing anything.** Once the cards are logged (in the Backlog), offer:
"Before I change anything, a few planning questions about what the audit found. Now,
or later?" On a yes, load the `planning-interview` skill; it also covers "go ahead and
fix them", which leads to one plan for those fixes. Later leaves the cards in the
Backlog for the next time the board comes up. Don't make a change on a card the
instructor hasn't decided.

**Findings already decided on the board need no questions.** Offer the plan instead: "You've
already decided these. Shall I write out the fixes I can make now, for you to approve?"
Either offer is the only question an audit ends with. A question about the toolkit (an
update, say) waits until the fixes are done or they say later, so their yes answers this one.

## Structural + quality audits

| Task | Tool |
|---|---|
| One-command pre-semester health check (rubrics / CLOs / syllabus / workload) | `course_audit.py --course-id <id>` |
| Structural audit after updating Canvas (duplicates, floating items, date windows) | `course_quality_check.py` |
| Rubric quality + coverage | `rubric_quality_audit.py` |
| Exceptions when Course Sections are updated from the Blueprint (items silently skipped in a Course Section) | `blueprint_exception_report.py` |

Validate the audit **baseline** before proposing a redesign — check
`.canvas/audit/<course_id>.json`. Ground pedagogical findings in the knowledge
base and cite the framework used.

## Institutional outcomes (`OUTCOMES.md`)

A course can keep its institution's learning outcomes, and which of its course outcomes
serve each, in `OUTCOMES.md` at the course root. Never in the toolkit: an institution's
outcomes are its facts, and stay in the course folder.

- **Creating it:** the first time, confirm with the instructor, then copy
  `OUTCOMES.template.md` from this skill to `OUTCOMES.md` at the course root.
- **Filling the institutional outcomes:** from text or a page the instructor pastes.
  Give each a label (`I1`, `I2`, …) and keep its wording exactly as given.
- **Suggesting links:** read the course outcomes (Canvas's outcomes, or the syllabus's
  list) and suggest which institutional outcomes each serves, from the wording. Write
  each as a row with status `suggested`, naming the course outcome by its title (or its
  text, for a syllabus outcome).
- **Confirming:** ask in planning-interview rounds (the `planning-interview` skill), one
  question per course outcome with its suggested links as the recommendation; "yes"
  confirms. Change the row's status to `confirmed`, or fix its labels to what the
  instructor says. Only `confirmed` links count; a skipped one stays `suggested`.

**The alignment audit then reports each institutional outcome** (when `OUTCOMES.md` is
there): the course outcomes, assignments and rubric criteria behind it. One with no
confirmed link is *not served by this course*: information, not a problem. One that is
linked but that no rubric criterion assesses is a **gap**: log it as an audit card, so
it goes through the planning interview like any finding. A link to a course outcome the
audit can't find (a renamed title, say) is listed too; fix the title in the file.

The file has two tables with fixed columns; if the toolkit can't read it, it says which
row and stops. A *kind of outcome* (`outcome_kinds.json`) is different: a keyword
category the outcome-wording audit looks for, not one of the institution's outcomes.

## The 8-framework instructional-design stack

Audits score against: Cognitive Load, Hattie 3-Phase, Three Domains, BYUI Taxonomy
Explorer, Experiential Learning, Designer Thinking, Course Design Language, and the
Toyota A3. References live in [`lib/agents/knowledge/README.md`](../../lib/agents/knowledge/README.md).

## Title IV engagement → a separate skill

The last-date-of-engagement / unofficial-withdrawal audit
(`course_engagement_audit.py`) is **federal-compliance** work with its own stakes and
vocabulary — it lives in the **`title-iv`** skill, not here. Load that skill for
"who stopped participating", UW/UF, R2T4, or last-date-of-attendance work.

## Quick command map

| Ask | Command |
|---|---|
| "Audit the course" / "health check" | `course_audit.py --course-id <id>` |
| "That check doesn't apply to this course" | add `--skip syllabus,workload` (names: rubric_coverage, rubric_quality, syllabus, clo_quality, and with `--full` course_alignment, learning_model, formative_variety, grading_structure, grading_load, workload). Accessibility can't be skipped. Say which checks were skipped whenever you report the verdict. |
| "Check quality after updating Canvas" | `course_quality_check.py` |
| "Check the rubrics" | `rubric_quality_audit.py` / `rubric_coverage_audit.py` |

<!-- canvas-toolbox:tools (generated from agent-packages/*/manifest.yaml by package_catalog.py: edit the manifests, not this table) -->
## Tools for this kind of work

What each tool does for the course, how it changes Canvas (from the course folder, directly, or in another course), and whether it asks the instructor first every time (a tool that changes Canvas asks before each change).

| Tool | What it does | How it changes Canvas | Asks first, every time |
|---|---|---|---|
| `accessibility_audit.py` | Checks the course's content for accessibility problems against WCAG 2.1 AA. | doesn't | no |
| `blueprint_exception_report.py` | Lists each Course Section's Blueprint exceptions. | doesn't | no |
| `clo_quality_audit.py` | Checks how well the course's learning outcomes are written. | doesn't | no |
| `content_representation_audit.py` | Lists whose sources the course content draws on, for the instructor to review, without scoring them. | doesn't | no |
| `course_alignment_audit.py` | Checks that outcomes, rubric criteria and activities line up, and which of the institution's outcomes the course serves. | doesn't | no |
| `course_audit.py` | Runs the course health checks in one pass and reports what to look at. | doesn't | no |
| `course_map_build.py` | Builds a course map and schedule document from the course in Canvas. | doesn't | no |
| `course_quality_check.py` | Checks the course for duplicate items and dates outside the term after Canvas is updated, and fixes the safe ones. | directly in Canvas | yes |
| `formative_variety_audit.py` | Shows the balance of formative and summative assignments across the course. | doesn't | no |
| `grading_load_audit.py` | Estimates whether grading takes more than three quarters of the instructor's time on the course. | doesn't | no |
| `grading_structure_audit.py` | Checks that the course's assignment groups, weights and points add up. | doesn't | no |
| `learning_model_audit.py` | Checks that each module includes every phase of the course's learning model. | doesn't | no |
| `rubric_coverage_audit.py` | Finds assignments that have no rubric or a rubric that doesn't fit them. | doesn't | no |
| `rubric_quality_audit.py` | Checks how well each rubric's criteria and ratings are written. | doesn't | no |
| `rubric_recommender.py` | Suggests a rubric built from the course's learning outcomes for each assignment that has none, and can create it in Canvas. | directly in Canvas | yes |
| `sandbox_rubric_fixtures.py` | Fills a sandbox course with known rubric examples to check the rubric audits against. | directly in Canvas | yes |
| `syllabus_audit.py` | Checks the syllabus for the parts it should have. | doesn't | no |
| `workload_audit.py` | Shows how student workload is spread across the weeks of the term. | doesn't | no |
<!-- /canvas-toolbox:tools -->

<!-- GENERATED by lib/tools/generate_adapters.py from skills/audit/SKILL.md — do not edit this copy directly; edit the canonical file and regenerate. schema_version: 1 -->

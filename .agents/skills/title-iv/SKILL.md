---
name: title-iv
description: Use for federal Title IV source review and the Canvas course-activity screening report (course_engagement_audit), cached snapshots (update_title_iv_snapshot), and AI-engagement classification. Load this when the task mentions Title IV, R2T4, unofficial withdrawal, last date of attendance/engagement, or "who stopped participating." Institutional withdrawal and aid decisions require the full record and responsible office review.
---

# Title IV engagement & unofficial-withdrawal compliance

**Goal:** the instructor and the aid office get an accurate list of who to look into. The toolkit
never says who has withdrawn.

Federal financial-aid compliance (34 CFR 668.22 / R2T4): inspect available course
activity as one input to institutional withdrawal review. This is a **compliance**
domain, not a general course audit. Canvas records can miss in-person attendance,
synchronous participation, and instructor contact; the tool reports screening groups
and never determines withdrawal status, an exemption, or whether R2T4 is required.
The registrar/financial-aid office reviews the full institutional record and makes
those determinations.

> The **constitution** (AGENTS.md) binds you: named reports are written OUTSIDE the
> repo (never a cloud-synced or git-tracked path), and console output is
> de-identified (user_id, never names).

## Before the report

1. **The right course.** If this folder is a practice, Master or Blueprint course, say so and ask
   the instructor to open the Course Section's folder: a course without students answers nothing.
2. **The date.** Ask which date the aid office gave. With none, say you'll use the course's end date.

**About one student** ("do I have to report them?"), even when they want one word: "No, not on
missing work alone. The aid office or registrar decides, from attendance and messages too." Then
offer the report.

**Names:** in the report on the instructor's computer, never in chat. Offer it, with counts and
user IDs here. An enrollment marked inactive isn't the same as a student who stopped participating.

## The classifier — `course_engagement_audit.py`

Groups enrolled students for review:

- **Could not be checked** — Canvas didn't return this student's submissions, or any of the
  course's discussions. It isn't inactivity: run the report again before saying anything about them.
- **No qualifying Canvas activity found** — no assignment submission, quiz attempt,
  or discussion activity was returned by checked endpoints, regardless of score. This
  does not establish that the student never attended.
- **Canvas activity before cutoff** — a screening prompt for review against
  institutional attendance records and policy.
- **Canvas activity on/after cutoff** — does not establish course completion or that
  an exemption applies.
- **Inactive/completed enrollment** — excluded by default. When `--include-inactive`
  is used, they are listed in their own section at the end, in none of the groups or counts
  above: some may be official withdrawals, so never present them as possible unofficial ones.
  Canvas status alone does not establish whether withdrawal processing is complete.

## Key behaviors

- **Screening cutoff auto-derives from Canvas.** No `--uf-date`? It uses the course's Canvas
  end date, falling back to the term end date (`--uf-date end` / `term-end` / an
  explicit `YYYY-MM-DD`). The resolved date + its source print in the header, so the
  screening date and its source are shown in the report.
- **Say what's missing with the result:** discussions the report couldn't read, and deleted
  posts, neither of which count. Posts in group discussions do count.
- **Inactive students are excluded by default.** `--include-inactive` adds inactive
  and completed enrollments for review; their Canvas state does not establish whether
  an institutional withdrawal process is complete.
- **FERPA output discipline:** re-identification happens only when generating the
  report. A temporary Markdown source is rendered to a PDF in `~/Downloads/`, then
  removed; the PDF is opened in the default viewer. Never copy it into the repo or a
  cloud-synced folder. The named report lists Canvas activity and enrollment state;
  it contains no scores or grade-based categories.

```
course_engagement_audit.py                       # cutoff = Canvas course end date
course_engagement_audit.py --uf-date 2026-07-25  # explicit cutoff
course_engagement_audit.py --include-inactive    # include inactive/completed enrollments for review
```

## Supporting tools

- `update_title_iv_snapshot.py` — fetch + cache the canonical Title IV snapshot for a
  course (the reference state a report is computed against).
- `ai_engagement_classifier.py` — pluggable engagement-taxonomy over a student↔AI
  transcript, for courses that count AI-tutor interaction as academically related
  activity.

## Regulatory note

The 2026-2027 FSA Handbook is the current source set reviewed on 2026-12-22. It
includes the rules effective 2026-07-01, including a new Full Refund Withdrawal
Exemption and updated attendance-related determination requirements. Refresh the
source snapshots and check the then-current handbook before relying on rule details;
do not use the Canvas classifier as a compliance decision.

<!-- canvas-toolbox:tools (generated from agent-packages/*/manifest.yaml by package_catalog.py: edit the manifests, not this table) -->
## Tools for this kind of work

What each tool does for the course, how it changes Canvas (from the course folder, directly, or in another course), and whether it asks the instructor first every time (a tool that changes Canvas asks before each change).

| Tool | What it does | How it changes Canvas | Asks first, every time |
|---|---|---|---|
| `ai_engagement_classifier.py` | Sorts a student's AI chat transcript into engagement categories from a swappable taxonomy. | doesn't | no |
| `course_engagement_audit.py` | Finds each student's last date of academic engagement and reports who may be an unofficial withdrawal or unofficial fail. | doesn't | no |
| `update_title_iv_snapshot.py` | Saves the current federal Title IV sources the engagement audit cites. | doesn't | no |
<!-- /canvas-toolbox:tools -->

<!-- GENERATED by lib/tools/generate_adapters.py from skills/title-iv/SKILL.md — do not edit this copy directly; edit the canonical file and regenerate. schema_version: 1 -->

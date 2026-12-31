---
name: course_engagement_audit_knowledge
version: "1.0"
last_updated: 2026-12-22
description: The Title IV course-activity screening report — groups Canvas records for institutional withdrawal review.
skill_type: knowledge
shape: reference
scope: "Title IV sources and limits of the Canvas course-activity screening report, the Downloads-folder FERPA pattern, and re-verification cadence. Out of scope: withdrawal determinations and the financial-aid office's R2T4 calculation."
consumed_by:
  - canvas_grader.md
  - canvas_course_expert.md
companion_json_deprecated: "2026-07-16 - authored as YAML frontmatter (JSON purge convention)"
provenance:
  sources:
    - "34 CFR 668.22 and the 2026-2027 FSA Handbook; sources reviewed 2026-12-22"
runtime_strategy: read_at_runtime
metadata: { knowledge_id: course_engagement_audit_knowledge }
---

# Course Engagement Audit — Title IV last-date-of-engagement classifier

> Reference. A Canvas course-activity screening report that groups available activity around an operator-provided cutoff. It does not classify a federal withdrawal or establish a student's complete attendance record.

**Used by:** [`canvas_grader.md`](../canvas_grader.md), `canvas_course_expert.md`, anyone running term-end UW/UF reporting.

**Companions:**
- [`grader_knowledge.md §1`](grader_knowledge.md) — FERPA two-zone architecture + NEW third tier (Downloads-folder named reports)
- [`../tools/course_engagement_audit.py`](../../tools/course_engagement_audit.py) — the audit tool
- [`../tools/update_title_iv_snapshot.py`](../../tools/update_title_iv_snapshot.py) — refreshes the cached Title IV sources
- [`sources/title_iv/`](sources/title_iv/) — local snapshots of the canonical Title IV sources (auditable provenance)

**Scope:** the limits of the Canvas activity screening groups, the Downloads-folder FERPA pattern, and re-verification cadence. Out of scope: institutional withdrawal determinations and the financial aid office's R2T4 calculation.

_**Title IV sources reviewed:** 2026-12-22. **Next review:** 2027-06-26 (or sooner if DOE issues new R2T4 / distance-ed guidance). This is a source and wording review, not an institutional legal determination._

---

## 1 — Why this exists

When an eligible Title IV recipient withdraws, 34 CFR 668.22 and the current FSA Handbook govern the institution's withdrawal determination and any required R2T4 calculation. Applicability, dates, exemptions, and deadlines depend on the facts and institutional requirements. The Canvas report is a screening aid; it cannot establish those facts or make those determinations.

Without this tool, the BYUI faculty workflow is: trawl SpeedGrader + Discussions + Quizzes for 30-200 students at term-end, manually note each one's last engagement date, then forward to the financial aid office. Term-end load is real; the audit removes it.

---

## 2 — What counts as academic engagement (Title IV definitions)

Per the [2026-2027 FSA Handbook Vol 2 Ch 2](sources/title_iv/fsa-2026-2027-vol2-ch2.md) and [Vol 5 Ch 1](sources/title_iv/fsa-2026-2027-vol5-ch1.md), and the [Jan 2025 Federal Register final rules](sources/title_iv/federal-register-2025-01-03-final-rules.md) (90 FR 470; effective July 1, 2026):

> "Academic engagement" = **Active participation by a student in an instructional activity** related to the student's course of study.

### ✅ Counts (distance-ed examples DOE cites)

- Submitting an assignment
- Submitting a quiz / taking a quiz attempt
- Contributing to an online discussion (posts + replies)
- Initiating contact with a faculty member to ask a course-related question

### ❌ Does NOT count

- **Logging into Canvas** — login alone is not sufficient evidence of academic attendance ([Vol 2 Ch 2](sources/title_iv/fsa-2026-2027-vol2-ch2.md))
- **Viewing a page** — passive consumption is not engagement
- **Canvas `last_activity_at`** — this field includes page views; not Title IV-compliant for R2T4 documentation
- **Academic counseling / advising** — explicitly removed from the list of academically related activities in the new R2T4 final rules

Synchronous class participation with interaction and instructor-student interaction may also be relevant, and are not represented by the Canvas endpoints below. A failing grade by itself does not establish withdrawal or determine an exemption.

### Operational limits of the audit

The tool computes `last_engagement` as the **MAX timestamp** across three data sources Canvas explicitly exposes:

| Source | Canvas API endpoint | Timestamp field |
|---|---|---|
| Assignment submissions | `/courses/:cid/students/submissions` | `submitted_at` |
| Quiz submissions | `/courses/:cid/students/submissions` (graded quizzes appear here) | `submitted_at` |
| Discussion posts and replies | `/courses/:cid/discussion_topics/:tid/view` (`/entries` leaves replies out), and the same under `/groups/:gid` for each of the course's groups | `created_at` + `updated_at`, unless someone else made the edit |

`last_activity_at` from the enrollment record is **deliberately excluded** because it can include passive page views and logins. Conversely, absence of the Canvas events listed here does not prove that a student never attended: deleted posts, in-person attendance, synchronous participation outside Canvas, and instructor contact may be missing. The report counts the discussions it couldn't read. Treat the output as a prompt to review institutional records, not as a complete attendance record or compliance determination.

---

## 3 — The activity screening groups

The named report groups active Canvas enrollments using Canvas activity dates only. Names are never shown beside scores or grade-based categories. These are **screening labels**, not federal withdrawal classifications:

| Bucket | Definition | What the institution does |
|---|---|---|
| **Could not be checked** | Canvas didn't return the student's submissions, or any of the course's discussions, and nothing else shows activity on or after the cutoff | Run the report again, or look at the student in Canvas. It says nothing about their activity. |
| **No qualifying Canvas activity found** | No assignment submission, quiz attempt, or discussion activity was returned by the checked endpoints, regardless of score | Check attendance and other institutional records. Canvas absence alone does not mean never attended. |
| **Canvas activity before cutoff** | Latest checked Canvas activity is before the operator-provided date | Review the cutoff and full institutional attendance record with the responsible office. |
| **Canvas activity on/after cutoff** | Latest checked Canvas activity is on/after the operator-provided date | Does not establish completion, withdrawal exemption, or that R2T4 is unnecessary. Review the underlying record. |

The 2026-2027 Handbook describes a Full Refund Withdrawal Exemption with multiple conditions, including treating the student as never attended in institutional records, returning Title IV funds and credit balances, refunding institutional charges, and cancelling the resulting student balance. The Canvas report cannot determine whether those conditions are met. The Handbook also updates attendance-related withdrawal determination requirements; consult the current rule and institutional process rather than relying on a single course cutoff.

The faculty operator provides the **screening cutoff date** — it groups records for institutional review. It is not a date after which a student is presumed withdrawn. Institutions may use different rules, but the tool does not encode them:
- The midpoint of the term (for institutions using the midpoint as the default withdrawal date)
- Two weeks before the term end (institution-specific policy)
- The last day classes were synchronously meeting

The cutoff is an operator-provided screening parameter, not a federal safe harbor or an automatic withdrawal date. The institution's responsible office must apply its current policy and the student's full record.

---

## 4 — The Downloads-folder pattern (FERPA tier 3)

This audit writes a **named report outside the repo**. It uses the third tier of FERPA discipline:

| Tier | Where names live | What's there | Example |
|---|---|---|---|
| 1 | **Cloud / AI zone** | NO names — opaque keys only | Grader sees `KC1-A1B2C3`, never the student's name |
| 2 | **Local repo, gitignored** | Names allowed, but never committed; never read by AI | `.fetch_log.json`, `.known_names.txt`, `submissions_raw/<prefix>_<uid>.<ext>` |
| 3 | **Outside the repo entirely** | Named reports the AI must never touch | Rendered PDF in `~/Downloads/` |

The audit's flow:

1. Process **keyed** end-to-end (user_id, not name)
2. Console output is **keyed-only** (counts only; no names hit the terminal)
3. At the very last step, the audit looks up `user_id → name` from the in-memory enrollment data
4. A Markdown source is held only in a temporary directory, rendered to PDF, and removed. The named PDF is saved to `~/Downloads/` and opened in the default viewer.

**Defense in depth:** the audit refuses to write the named report inside `cwd` even if the operator passes `--out` with a path inside the repo. The error message names the FERPA tier 3 pattern + points at `grader_knowledge.md §1`.

**Why this matters:** the LLM running canvas-toolbox has filesystem access scoped to the repo's working directory (per Claude Code / Cursor / Continue.dev defaults). It does NOT have access to `~/Downloads/` (or it shouldn't — verify per IDE / extension). The named report physically lives outside the LLM's read surface.

**Operator discipline:** **don't copy the Downloads report back into the repo**, don't sync it to a cloud folder that the IDE indexes, don't paste its contents into an agent prompt. If the report needs to be shared with the financial aid office, share it directly from Downloads (email attachment, institutional file-sharing, etc.) — never via the repo.

---

## 5 — Title IV source provenance + re-verification

The source catalog in [`update_title_iv_snapshot.py`](../../tools/update_title_iv_snapshot.py) caches current CFR, FSA Handbook, and Federal Register references in [`sources/title_iv/`](sources/title_iv/). The 2026-2027 FSA Handbook Volumes 2 and 5 were available by this review; the old note below claiming the current handbook had not yet been published was stale.

| Source id | What | Snapshot refresh date |
|---|---|---|
| `cfr-668-22` | 34 CFR 668.22 — Treatment of Title IV funds when a student withdraws (Cornell Law) | ~42k |
| `fsa-2026-2027-vol5-ch1` | FSA Handbook Vol 5 Ch 1 — General Requirements for Withdrawals + R2T4 | refreshed 2026-12-22 |
| `fsa-2026-2027-vol5-ch2` | FSA Handbook Vol 5 Ch 2 — Steps in R2T4 Calculation Part 1 | refreshed 2026-12-22 |
| `fsa-2026-2027-vol5-ch3` | FSA Handbook Vol 5 Ch 3 — R2T4 Case Studies Part 1 | refreshed 2026-12-22 |
| `fsa-2026-2027-vol2-ch2` | FSA Handbook Vol 2 Ch 2 — Program Eligibility, Written Arrangements, and Distance Education | refreshed 2026-12-22 |
| `federal-register-2025-01-03-final-rules` | Federal Register 90 FR 470 (2025-01-03) — Distance Ed + R2T4 final rules (effective 2026-07-01) | refreshed 2026-12-22 |

The manifest at [`sources/title_iv/_manifest.json`](sources/title_iv/_manifest.json) records each source's URL + fetched_at + content sha256 — auditable provenance.

### When to re-run `update_title_iv_snapshot.py`

| Trigger | Why |
|---|---|
| The "next review" date stamp above passes | Annual sanity check |
| DOE issues new R2T4 / distance-ed guidance | Material rule change |
| A new FSA Handbook year is published (typically summer) | Switch the catalog and claims to the newly published current edition |
| The audit produces unexpected activity groups | Check the Canvas records and refresh current sources if a rule question is involved |

The script reports **NEW / UNCHANGED / UPDATED / SUSPICIOUS** per source on each run. UNCHANGED means content is byte-identical to the last cached version (sha256 match); no token cost.

### What to do if a source is SUSPICIOUS

- Means: fetched response was suspiciously short (under 5000 chars); usually an anti-scraping shell or a moved-page redirect
- The script keeps the prior good snapshot + logs the failed attempt in the manifest
- Manual review: open the URL in a browser, confirm it still resolves, update `_SOURCES` in the script if the URL moved

---

## 6 — Faculty workflow (end-to-end)

```bash
# 1. (Optional) refresh the Title IV sources if it's been a while
uv run python lib/tools/update_title_iv_snapshot.py

# 2. Run the audit with the faculty's screening cutoff date
uv run python lib/tools/course_engagement_audit.py \
  --uf-date 2026-04-15

# 3. The rendered report opens in the default PDF viewer.
#    The console output has no names or named file path.
```

The agent recognizes natural-language prompts for step 2 (canvas_grader spec language):
- *"Run a UW check on this course"*
- *"Last participation report"*
- *"Engagement audit for term end"*
- *"Which students have no qualifying Canvas activity?"*

All of these invoke `course_engagement_audit.py`.

---

## 7 — Anti-patterns (what this tool will NOT do)

1. **It will NOT use `last_activity_at`** from the enrollment record. That field includes page views and login times; not Title IV-compliant.
2. **It will NOT report the R2T4 calculation itself.** That's the financial aid office's job (their software has the disbursement amounts; this tool doesn't). The audit surfaces activity records for institutional review.
3. **It will NOT write the named report inside the repo.** Hard refusal with a pointer to FERPA tier 3.
4. **It will NOT print names to the console.** Activity-group counts only.
5. **It will NOT silently use stale Title IV rules.** The date stamp at the top of this file + the snapshot manifest are the freshness signals; re-verify per the cadence in §5.

---

## Quick-reference: the audit in one paragraph

The audit reads active student enrollments, assignment submissions, quiz attempts, and discussion activity from Canvas and groups all listed enrollments by activity date only. The named PDF contains no score column or grade-based category. The data can miss in-person attendance and other participation, and it cannot determine withdrawal status, exemptions, or an R2T4 obligation. Opted-in inactive enrollments receive the same activity grouping and remain labeled with their Canvas enrollment state. Names are added only at report generation. The Markdown source is temporary and the rendered PDF is saved in `~/Downloads/` and opened in the default viewer. Federal sources were reviewed 2026-12-22; refresh snapshots and re-verify annually or whenever DOE issues new guidance.

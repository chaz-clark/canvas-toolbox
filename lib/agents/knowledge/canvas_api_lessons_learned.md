---
name: canvas_api_lessons_learned
version: '1.0'
last_updated: '2026-07-16'
description: 'The 18 Canvas REST API behaviors the canvas-toolbox discovered through production use — behaviors Canvas does NOT document, documents incorrectly, or where the documented behavior diverges from observed behavior. Each lesson cost real time '
skill_type: knowledge
shape: reference
scope: 'Behaviors Canvas exhibits that are NOT in Canvas''s own documentation, OR that contradict it. The 16 footguns the canvas-toolbox has hit and defended against in production, plus cross-cutting patterns that bake the defenses into new tools. Out of scope: documented Canvas behavior (lives in canvas_api_knowledge.md); speculative behaviors not yet reproduced.'
consumed_by:
- canvas_course_expert.md
- canvas_schedule_auditor.md
- canvas_semester_setup.md
- canvas_blueprint_sync.md
- canvas_content_sync.md
- canvas_new_course_setup.md
provenance:
  sources:
  - 'GitHub issues capturing each empirical finding: #25 (vendored-tool drift + module_settings_sync de-hardcoding + clear-quirk), #26 (Page idempotent upsert), #27 (startup safety guard), #28 (Blueprint exception report), #29 (Page-level integrity audit).'
  - 'Production incidents: ITM-327 (4× page duplication; L12 + L15 amplification), W01 (lock-state-only body reversion observed 2026-05-20; L14).'
  - 'Defending tools in lib/tools/: canvas_pages.py, canvas_course_guard.py, blueprint_exception_report.py, blueprint_orphan_pages.py, module_settings_sync.py, canvas_quiz_questions.py, course_quality_check.py, canvas_sync.py.'
  - 'Defending agents: canvas_semester_setup.md, canvas_new_course_setup.md.'
  - AGENTS.md External System Lessons table — migrated here 2026-05-21; AGENTS.md retains a pointer.
companion_json_deprecated: 2026-07-16 - consolidated into YAML frontmatter (JSON purge convention)
runtime_strategy: read_at_runtime
metadata:
  knowledge_id: canvas_api_lessons_learned
---

# Canvas API — Lessons Learned (Empirical Companion)

> Reference. The 18 Canvas REST API behaviors the canvas-toolbox discovered through production use — behaviors Canvas does NOT document, documents incorrectly, or where the documented behavior diverges from observed behavior. Each lesson cost real time before becoming a lesson. Paired with [`canvas_api_knowledge.md`](canvas_api_knowledge.md) (the Canvas-documented-only half).

**Sources** (canvas-toolbox empirical only):
- GitHub issues that captured each finding: #25 (vendored-tool drift + module_settings_sync de-hardcoding + clear-quirk), #26 (Page idempotent upsert), #27 (startup safety guard), #28 (Blueprint exception report), #29 (Page-level integrity audit).
- Production incidents that drove each fix: ITM-327 (4× page duplication across master/blueprint/sections via stale `.env` + non-idempotent writes), W01 (lock-state-only body reversion observed 2026-05-20).
- Defending tools in `lib/tools/`: `canvas_pages.py`, `canvas_course_guard.py`, `blueprint_exception_report.py`, `blueprint_orphan_pages.py`, `module_settings_sync.py`, `canvas_quiz_questions.py`, `course_quality_check.py`, `canvas_sync.py`, `canvas_semester_setup.md` agent.
- AGENTS.md External System Lessons table (now migrated here; AGENTS.md retains a pointer).

**Used by:** `canvas_course_expert.md`, `canvas_schedule_auditor.md`, `canvas_semester_setup.md`, `canvas_blueprint_sync.md`, `canvas_content_sync.md`, `canvas_new_course_setup.md`

**Companions:** [`canvas_api_knowledge.md`](canvas_api_knowledge.md) (the Canvas-docs companion — always read both together), `canvas_rubrics_api_survey.md` (not in the repo) (rubric-specific gotchas in the wider survey form), `pages_api_survey.md` (not in the repo) (page-specific gotchas in survey form), [`rubrics_knowledge.md`](rubrics_knowledge.md), [`outcomes_quality_knowledge.md`](outcomes_quality_knowledge.md).

**Scope**: Behaviors Canvas exhibits that are NOT in Canvas's own documentation, OR that contradict it. Covers (a) the 18 footguns the toolkit has hit and defended against, (b) the audit indicators that surface these footguns in real courses, (c) the tool-author checklist that bakes the defenses into new code. Out of scope: documented Canvas behavior (lives in [`canvas_api_knowledge.md`](canvas_api_knowledge.md)).

**Provenance**: Each fact in the frontmatter's `provenance.sources` cites the issue / commit / incident where the lesson was discovered, and the in-repo tool that now defends against it. No facts here have a Canvas-authored citation — by design, this file documents what Canvas does NOT document.

_Last updated: 2026-06-01_

> **Version note:** v0.1, untested as a knowledge file (though every individual lesson IS exercised against production via the defending tools). Per the canvas-toolbox `0.x` convention, this file is not catalogued in [`knowledge/README.md`](README.md) until promoted to v1.0. Not yet wired into consuming agents' `cross_references.knowledge_files[]`.

---

## Why This File Exists

Canvas's REST API is not a clean abstraction over Canvas's data model — it's a thin wrapper over the Ruby controllers that back the web UI. Several "obvious" REST operations either go through unexpected paths, accept-but-ignore parameters that look like they work, or silently misbehave on the second-most-common case. Treating Canvas's docs as complete leads to silent data corruption (Page duplication, Blueprint sync skips, decorative rubrics) that surfaces weeks or months later.

This file is the project's institutional memory of those behaviors. Every fact here has a defending tool in `lib/tools/`; if the lesson is documented but the defense is missing, that's a bug.

**Read alongside [`canvas_api_knowledge.md`](canvas_api_knowledge.md):** that file tells you what Canvas's docs say to do. This file tells you what actually happens.

---

## The 19 Lessons

Each lesson follows the same structure: **what Canvas does** (the behavior), **why it matters** (the failure mode), **how the toolkit handles it** (the defense), and **provenance** (issue / commit / incident).

### L1 — Module prerequisites silently fail with JSON payload

**What Canvas does:** `PUT /api/v1/courses/:id/modules/:mid` with a JSON payload setting `module[prerequisite_module_ids]` returns 200 OK but does NOT actually set the prerequisite. The response looks successful.

**Why it matters:** The gating chain between sprints silently breaks. Students reach later sprints without completing earlier ones. The instructor cannot diagnose from the UI because Canvas displays the prerequisite as set in some views and unset in others.

**How the toolkit handles it:** Form-encoded payload: `data={"module[prerequisite_module_ids][]": id}`. Setting it as form-encoded (not JSON) makes Canvas actually persist the prerequisite.

**Provenance:** `module_settings_sync.py` policy layer (#25 Part 2). Discovered during ITM-327 series.

### L2 — Module published state is form-encoded too

**What Canvas does:** a module is published with `module[published]`, and its items go with it. `PUT /courses/:id/modules/:id` reads only that field. It ignores `module[workflow_state]` and still answers 200. A module's JSON has `published`, never a `workflow_state`. Publishing or unpublishing a module does the same to everything in it, unless `module[skip_content_tags]` is true.

**Why it matters:** this lesson taught `module[workflow_state]` until 3.2.11. A Blueprint update printed OK for each module and changed none, and the Blueprint copy recorded every module as published. Sending `published` alone would have published reserve quizzes.

**How the toolkit handles it:** `_module_state.py` builds the change with the skip, and checks the module read back. `blueprint_sync.py` and `course_mirror.py` use it.

**Provenance:** local Canvas, 2026-12-30; `context_modules_api_controller.rb` (`update`). Issue #1128.

### L3 — Semester due-date updates fail without `lock_at: null` and `unlock_at: null`

**What Canvas does:** `PUT /quizzes/:id` with only `due_at` set returns 400 when the quiz retains a prior-semester `lock_at` or `unlock_at` window. Canvas's docs don't surface this constraint.

**Why it matters:** Reading Quizzes (the common Classic Quiz pattern) carry prior-semester availability windows that don't auto-clear. A semester roll that updates only `due_at` produces a wall of 400s for every reading quiz.

**How the toolkit handles it:** Always send all three together when rolling dates forward:

```python
data = {"quiz[due_at]": new_due, "quiz[lock_at]": None, "quiz[unlock_at]": None}
```

**Provenance:** `canvas_semester_setup.md` agent + sync tools. Discovered during early semester-roll work.

### L4 — `late_policy` PATCH returns 403 for instructor tokens

**What Canvas does:** `PATCH /api/v1/courses/:id/late_policy` returns 403 even with a teacher-token that carries `manage_grades`. Canvas requires admin-level scope for the operation.

**Why it matters:** Tools cannot programmatically configure missing-submission and late-submission policies. The new-course setup flow has to break for manual UI configuration.

**How the toolkit handles it:** `canvas_new_course_setup.md` agent documents the manual step (Canvas Settings → Gradebook). Admin-token holders can automate.

**Provenance:** `canvas_new_course_setup.md` agent runbook.

### L5 — Classic quiz `points_possible` may show 0 after question push

**What Canvas does:** adding questions with `POST /quizzes/:id/questions` doesn't show in the quiz's
`points_possible` right away. While a new quiz is unpublished, `points_possible` and
`question_count` stay empty. Publishing it fills both in, on the quiz and on its gradebook column,
with nothing else sent (sandbox, 2026-12-27: questions worth 1, 1 and 2 gave 4 points).

**Why it matters:** empty points on an unpublished quiz aren't a failed update. On a quiz that was
already published when its questions changed, check the points in Canvas before students submit:
that case wasn't tested, and an earlier version of this lesson saw 0 in the gradebook.

**How the toolkit handles it:** it doesn't send points for a quiz; Canvas works them out from the
questions (L26).

**Provenance:** `canvas_quiz_questions.py`, `canvas_shell_create.py --publish`.

### L6 — Classic quizzes have two IDs

**What Canvas does:** Documented — Canvas's quiz docs DO describe the two-ID pattern (covered in `canvas_api_knowledge.md` D3). The lesson here is what the toolkit had to do to handle it.

**Why it matters:** Audit tools comparing module references to assignment dates naively report false "not in module" positives — they look up the quiz_id in the assignments table and miss the assignment_id mapping.

**How the toolkit handles it:** Maintains a `quiz_id ↔ assignment_id` index per course; resolves both directions before flagging.

**Provenance:** `course_quality_check.py`.

### L7 — Discussions use `todo_date`, not `due_at`

**What Canvas does:** An ungraded discussion takes `todo_date`; a graded one takes its assignment's `due_at`, and Canvas refuses a `todo_date` on it (#998). Documented date semantics (covered in `canvas_api_knowledge.md` D5). The lesson is that the toolkit had to learn this through 400 errors before reading the docs.

**Why it matters:** `PUT /discussion_topics/:id` with `due_at` either no-ops silently or returns a confusing 400.

**How the toolkit handles it:** Discussion-specific date handling in `canvas_sync.py`.

**Provenance:** `canvas_sync.py` Discussion path.

### L8 — NewQuiz / ExternalTool items use a separate REST surface

**What Canvas does:** New Quizzes (formerly Quizzes.Next) is a separate **LTI 1.3 tool**, not part of the core Canvas REST API (`/api/v1/`). In the core API a New Quiz surfaces only as an **Assignment shell** with `submission_types == ["external_tool"]`: the assignment *metadata* (title, points, due dates, module placement) is REST-addressable, but the quiz *body* (questions/items, settings, stimulus) lives in the New Quizzes engine, exposed through a **separate API at `/api/quiz/v1/`**. Classic Quizzes, by contrast, is fully REST-addressable (`/api/v1/courses/:id/quizzes` + `quiz_questions`), which is why Classic content syncs cleanly and New does not. (LTI integration is documented in `canvas_api_knowledge.md` D4; this lesson is the empirical sync consequence.)

**Current status (verified 2026-09-23):** The toolkit pulls a read-only sidecar of a New Quiz's settings + items (`_pull_new_quiz_sidecar` → `quiz_engine: new_quiz`). Current Canvas documentation also describes quiz CRUD and QuestionItem CRUD under `/api/quiz/v1`. The sandbox probe `new_quiz_crud_probe.py` successfully created an unpublished quiz, created and read back a true/false QuestionItem, updated both resources, and deleted both. Production sync remains unimplemented; do not treat the probe as proof that arbitrary course migrations are safe until local mapping and full fixture coverage exist.

**Why it matters:** Both the module shell and the assignment shell sync, and the API reports success, so the operation *looks* clean — but the item body lands **empty** in the target: students see a module entry / assignment with no quiz behind it. The failure is silent; nothing errors.

**Detection signal:** The toolkit classifies an assignment as `NewQuiz` when `submission_types == ["external_tool"]` (`canvas_sync.py:674`). That plus `ExternalTool`, `ExternalUrl`, and the sub-header types form `NO_PUSH_TYPES`.

**How the toolkit handles it today:** Sync scripts **warn-and-skip** anything in `NO_PUSH_TYPES` with a pre-write warning; `course_quality_check.py` flags the resulting empty/floating items afterward. Read-only New Quiz content is preserved in the sidecar for backup/inspection, not re-pushed. Until a sanctioned writer and sandbox CRUD verification land, Canvas's own server-side machinery — **content migration / course copy / blueprint association** — remains the supported cross-course path. `course_mirror.py` explicitly notes New Quiz content must be set manually in Canvas.

**Provenance:** `canvas_sync.py` (`_get_new_quiz` → `/api/quiz/v1/`, `_pull_new_quiz_sidecar`, NewQuiz detection at :674), `blueprint_sync.py` / `course_mirror.py` (`NO_PUSH_TYPES`, warn-and-skip), `course_quality_check.py` (post-sync flag).

**Prevalence (rising, Instructure-wide):** New Quizzes is no longer a niche opt-in. Instructure enables New Quizzes **by default for all users on 2026-07-01** and **enforces it 2026-08-15** (Classic Quizzes phased out, no announced EOL). Some institutions flipped early (e.g. BYUI: every course, Winter 2026). Consequence: the L8 sync gap now affects a fast-growing share of courses, not an edge case — the warn-and-skip path will fire far more often. (Source: Instructure Community "New Quizzes Native Integration | Q1 2026"; BYUI EdTech-2026 post → `pre_knowledge/byui_learning_teaching/byui_edtech_2026.md`.)

### L9 — Workaround: `GET /assignments?include[]=rubric` works for student tokens

**What Canvas does:** `GET /api/v1/courses/:id/rubrics` requires `manage_rubrics` (teacher-token); returns 403 for student tokens. This permission boundary IS documented. The lesson is the discovered workaround.

**Why it matters:** Student-token-safe audit tools cannot list rubrics by the documented path.

**How the toolkit handles it:** `GET /api/v1/courses/:id/assignments?include[]=rubric` returns each assignment's rubric criteria inline and works for student tokens. Per-assignment iteration replaces the rubric list. Does NOT return RubricAssociation metadata (`use_for_grading`, `purpose`); for those, teacher-token + `/rubric_associations` is required.

**Provenance:** `course_quality_check.py:588-594` (`--alignment` audit).

### L10 — Empty modules are a sync artifact

**What Canvas does:** When all items in a module are NewQuiz / ExternalTool, the module shell syncs but lands empty in the target (L8 cascade).

**Why it matters:** Students see a module label with nothing in it. Looks like a content gap, is actually a sync-skip side effect.

**How the toolkit handles it:** Sync scripts pre-warn the operator; `course_quality_check.py` flags post-sync.

**Provenance:** `course_quality_check.py` default structural mode.

### L11 — Blueprint migration reports `workflow_state: completed` even when items silently skipped

**What Canvas does:** `GET /api/v1/courses/:bp/blueprint_templates/default/migrations/:mid` returns `state: completed` regardless of per-section `exceptions[].conflicting_changes`. Per-section migration-details endpoint records the actual skips. The migration-level state does NOT.

**Why it matters:** Trusting `completed` produces a false "sync worked" signal. **Real incident: ITM-327 S2 skipped 51 of 80 items with migration state `completed`.** No operator alert; discovered weeks later when content drift was reported.

**How the toolkit handles it:** Read the subscriber-side migration-details endpoint per associated course. Group exceptions by `conflicting_changes` type; emit PASS / WARN / FAIL per type. `content` and `deleted` exceptions → FAIL (resync after locking the item). `points`, `state`, `settings` → WARN. `due_dates`, `availability_dates` → PASS.

**Provenance:** `blueprint_exception_report.py` (#28).

### L12 — A stale `.env` can silently point a write-capable tool at the wrong course

**What Canvas does:** `CANVAS_COURSE_ID` / `MASTER_COURSE_ID` / `BLUEPRINT_COURSE_ID` are env vars the toolkit reads. Canvas's API has no notion of "is this the right kind of course for this operation?" — a write to an enrolled section or a Blueprint child course succeeds at the Canvas level but does the wrong thing.

**Why it matters:** Combined with non-idempotent writes, this amplifies catastrophically. **Real incident: ITM-327 produced 4× page duplication across master/blueprint/2 sections — the same page POSTed in each course where `CANVAS_COURSE_ID` happened to be pointed at the time, with Canvas's title-collision auto-suffix (see L15) creating `page-2` / `page-4` / `page-5`.**

**How the toolkit handles it:** Startup safety guard before any write — `canvas_course_guard.enforce()` GETs `?include[]=total_students` + `/blueprint_subscriptions`, hard-stops (`sys.exit(2)`) when the target is enrolled (`total_students > 0`) or a Blueprint child (non-empty subscriptions), unless `--allow-enrolled` is passed.

**Provenance:** `canvas_course_guard.py` (#27). Wired into `canvas_sync.py`, `course_mirror.py`, `blueprint_sync.py`, `course_quality_check.py`.

### L13 — Canvas's UI sync creates `-N` slug orphan Pages

**What Canvas does:** When a Blueprint sync re-pushes a locked Page into a section that previously deleted its copy, Canvas creates a new page at `slug-2` (or `-N` for repeated cycles) carrying the canonical content — but does NOT update the unsuffixed slug the module item still points at.

**Why it matters:** Silent split between *content* (the new `-N` page) and *navigation* (the module item still pointing at the unsuffixed slug). Students follow the module link and see stale section-local content; the canonical material exists but is unreachable from navigation. Section-side delete of either is blocked while the master is locked (403).

**How the toolkit handles it:** Detection via 5-point fingerprint: (1) A's slug ends in `-N`, B's doesn't; (2) same title; (3) A's body hash matches blueprint's canonical; (4) B's body hash differs from blueprint's canonical; (5) A is NOT linked from any module item, B IS. Cleanup path is unlock → PUT canonical body onto unsuffixed slug → DELETE `-N` orphan → re-lock (deferred to Phase 2 per #29 ticket).

**Provenance:** `blueprint_orphan_pages.py` Detector A (#29 Phase 1, read-only).

### L14 — Canvas's lock-state-only sync can silently revert section page bodies

**What Canvas does:** A locked Page in a section can be overwritten with a body hash that **never** existed in the blueprint's revision history. Migration reports `state: completed` with zero exceptions. **This directly contradicts Canvas's published documentation** ("Changed content will always overwrite the existing content in the associated courses for all locked objects").

**Why it matters:** The strongest reversion signal — section page body has no provenance in any blueprint revision. Likely cross-section contamination via the master-link. Observed deterministically on 2026-05-20 (incident W01) on the lock-state-only sync path (a Blueprint UI sync that carried only lock-state metadata changes, no body diffs).

**How the toolkit handles it:** Flag section pages whose body has no provenance in blueprint's `revisions[]` history. **Operator warning printed when this fires:** do NOT run a Blueprint UI sync that only carries lock-state metadata changes (no body diffs). Sync only when intentional body edits exist on the blueprint — that is the safer path.

**Provenance:** `blueprint_orphan_pages.py` Detector B (#29 Phase 1). Underlying behavior reproduced and documented 2026-05-20.

### L15 — Canvas auto-suffixes a Page URL on title collision

**What Canvas does:** `POST /api/v1/courses/:id/pages` with a title that already exists on another page in the same course silently creates a second page at `…-2` / `-4` / `-5`. Canvas's docs don't surface this as a hazard for programmatic clients.

**Why it matters:** Repeated non-idempotent pushes (each `canvas_sync --push` re-POSTs every page) duplicate the same page on every run. Combined with L12 (stale `.env` pointing at multiple courses), this is the root cause of the ITM-327 4× duplication.

**How the toolkit handles it:** Title-existence check before any POST. `canvas_pages.upsert_page()` flow: (1) GET `/courses/:id/pages?search_term=<title>` and filter exact-match client-side; (2) if 1 match → PUT to update; (3) if 0 matches → POST to create; (4) if >1 match → route to manual review (don't guess). `page_in_module()` guards the module-item link to prevent duplicate links to the same canonical page.

**Provenance:** `canvas_pages.py` (#26).

### L16 — Clearing a module-item completion requirement needs the whole object blanked

**What Canvas does:** `PUT /api/v1/courses/:id/modules/:mid/items/:iid` with `data={"module_item[completion_requirement][type]": ""}` returns `400 Invalid completion requirement type`. Canvas's docs describe how to SET a completion requirement but not how to CLEAR one.

**Why it matters:** Tools that manage completion requirements need both set and clear paths. The naive empty-string for `[type]` doesn't work.

**How the toolkit handles it:** Clear the whole object: `data={"module_item[completion_requirement]": ""}` (blank the entire field). Setting still uses `data={"module_item[completion_requirement][type]": "must_submit"}`.

**Provenance:** `module_settings_sync.py` (#25).

### L17 — Blueprint `asset_type` vocabulary differs between two endpoints

**What Canvas does:** The same conceptual asset is named in **two different vocabularies** depending on the Blueprint endpoint. `unsynced_changes` (pre-sync) returns **lowercase snake_case** (`wiki_page`, `assignment`, `assignment_group`, `quizzes::quiz`); `migration-details` (post-sync, the `ChangeRecord.asset_type`) returns **Rails CamelCase class names** (`WikiPage`, `Assignment`, `Quizzes::Quiz`, `DiscussionTopic`, `ContextExternalTool`). Neither set matches the other, and a lookup table built for one silently misses on the other.

**Why it matters:** A map keyed for migration-details (CamelCase) returns `None` for every `unsynced_changes` value, and vice-versa — a silent miss, not an error. (#37: `blueprint_presync_check --suggest-locks` punted every lock to "do it in the UI" because it reused #28's CamelCase `ASSET_TYPE_MAP` against snake_case `unsynced_changes` values.) Conveniently, the **`unsynced_changes` snake_case values are already the `restrict_item` `content_type` values** (`wiki_page`→`wiki_page`, `assignment`→`assignment`), so no translation is needed there — only `quizzes::quiz`→`quiz` and `context_external_tool`→`external_tool` need normalizing.

**How the toolkit handles it:** `blueprint_presync_check.py` keeps its own snake_case `_LOCKABLE_CONTENT_TYPE` map (passthrough + the two qualified-name normalizations) instead of importing #28's CamelCase map; `blueprint_exception_report.py` keeps its CamelCase `ASSET_TYPE_MAP` for migration-details. Two endpoints, two maps — don't share one.

**Provenance:** `blueprint_presync_check.py` (#36/#37), `blueprint_exception_report.py` (#28).

### L18 — Canvas does NOT update / strip `data-api-*` enrichment when an `<a href>` is later swapped

**What Canvas does:** When a user (or the API) inserts a link to a Canvas-internal resource into a Page/Assignment/Quiz/Discussion description, Canvas auto-injects `data-api-endpoint="…/api/v1/courses/{id}/{type}/{id}"` and `data-api-returntype="Page|Assignment|Quiz|Discussion|…"` attributes on the `<a>` tag. If the `href` is later swapped (to a different Canvas resource OR to an external URL like `video.byui.edu/media/t/…`), Canvas leaves the original `data-api-*` attributes in place — they do **not** track the new `href`.

**Why it matters:** The link **clicks** correctly (browsers follow `href`, not `data-api-*`), so the bug is invisible at first glance. But:
- Canvas's hovercard/preview UI uses `data-api-endpoint` — it will try to fetch and render the **old** target (e.g. preview a discussion when the link now points at a Kaltura video).
- Audit tools reading `data-api-endpoint` (vs `href`) misreport where a link points — false positives for "still references the old thing" even when the visible link is correct.
- Description hashes / diffs become noisy — the metadata residue makes "is this content current?" hard to answer.

**Provenance incident (#42):** ITM 327 Lab 1/2 walkthrough `href` swap (2026-06-03). The cleanup was a second PUT that regex-stripped the orphan `data-api-endpoint` + `data-api-returntype` attributes. Same residue propagated through Blueprint sync to two live sections before cleanup.

**How the toolkit handles it:** Shared stdlib helper `lib/tools/_link_metadata.py` — `strip_stale_link_metadata(html) → (normalized_html, count)`. Idempotent. Detection rule: parse `href` and `data-api-endpoint` into canonical `(course_id, resource_path)` form; if they disagree (different resource, different course, or `href` is external) → strip both `data-api-*` attributes. Matching pairs are left untouched. Read-only companion `find_stale_link_metadata(html) → [findings]` powers an opt-in `course_quality_check.py --link-metadata` audit. Writer-side wire-in (auto-normalize on every PUT through `blueprint_sync.py` / `course_mirror.py`) is the planned follow-up after the opt-in audit validates the detector on real fleet data.

**Provenance:** `_link_metadata.py` + `course_quality_check.py --link-metadata` (#42). Companion `lib/tests/test_link_metadata.py` covers the matching-pair / stale / external-href / idempotency / multi-anchor cases.

---

### L19 — "Submit on behalf of student" is a GraphQL mutation, not the REST `/submissions` endpoint

**What Canvas does:** `POST /api/v1/courses/:id/assignments/:aid/submissions` (with `submission[user_id]`) is a *general grading* call — it respects the assignment's lock date and records no proxy submitter, so on a locked/past-due assignment it is rejected (403, sometimes 400). This looks like an institutional block but is the **wrong endpoint**. The actual "Submit on behalf of student" feature is the GraphQL `createSubmission` mutation (`POST /api/graphql`): passing **`studentId`** flips the call into a *proxy submission*, which is authorized by the **proxy-submission permission** (not the normal submit right), **skips the lock**, and stamps **`proxySubmitter`** (the instructor's name) as in-Canvas evidence. `submissionType: online_upload` is a GraphQL **enum — unquoted**.

**Why it matters:** This is the sanctioned way to submit a Slack/emailed file for a student after an assignment locks, with no date changes and a clean audit trail — exactly the accommodation case `submit_on_behalf.py` exists for. The REST 403 previously read as "BYU-I disabled it," sending the toolkit down a manual-SpeedGrader workaround; the real fix was the endpoint.

**The two-step gotcha:** the mutation's `fileIds` must point at an attachment that lives in the **student's** submission files. Upload to `.../assignments/:aid/submissions/:user_id/files` (the instructor's grading permission authorizes it); a file from the instructor's own `/courses/:id/files` is **rejected** by the mutation. Group assignments upload to `/groups/:group_id/files` instead — mutation identical.

**How the toolkit handles it:** `lib/tools/submit_on_behalf.py` — `upload_file_to_student_submission()` (student-scoped 3-step upload) → `submit_on_behalf()` (the `createSubmission` proxy mutation, checks both transport-level and mutation-level `errors`, returns the `submission` incl. `proxySubmitter`). `--comment` is a separate REST call on the now-existing submission (the mutation takes none). Dry-run by default; `--apply` to execute.

**Provenance:** endpoint verified against the live BYU-I instance + Canvas source by the Canvas admin (2026-07-13); the browser Gradebook "Submit for Student" button fires this exact call. Prerequisite: proxy-submission permission enabled in the account (now on for all courses). Relates to L4 (instructor-token 403 on the wrong endpoint).

---

### L20 — Grades pushed under a MANUAL posting policy are entered but HIDDEN, not "stuck"

**What Canvas does:** `PUT .../submissions/:user_id` with `submission[posted_grade]` sets the grade and transitions `workflow_state` to `graded` correctly — but if the assignment's posting policy is **manual** (`post_manually: true`), the grade is **not released**: `posted_at` stays `null`, the student can't see it, and the gradebook reads **"needs grading."** This looks like a workflow_state bug but is the posting policy. `submission[workflow_state]` is **not** a settable parameter — Canvas ignores it — so "force the state to graded" fixes are a no-op. Verified on the sandbox: the *identical* `posted_grade` call leaves `posted_at` set under an automatic policy and `null` under a manual one. Not so for a submission that was already posted before the policy went manual: it stays posted (L51).

**Why it matters:** a bulk API grading run against manual-posting assignments (e.g. pass/fail Core Tasks) leaves every grade entered-but-invisible — it reads as done to the script and as "needs grading" to the instructor. The naive "fixes" (a null→value double-PUT, or setting `workflow_state`) don't *post* the grade; only posting does.

**The fix:** release grades with the GraphQL `postAssignmentGrades` mutation (`POST /api/graphql`) — the same action as the Gradebook "Post grades" button; there is no REST endpoint for it. `postAssignmentGrades(input: {assignmentId, gradedOnly: true})`. Detect the condition by reading the assignment's `post_manually`, or a pushed submission's `posted_at == null` while `grade` is set. Setting the posting policy itself via API is still only a feature request (canvas-lms#2517); posting after the fact is the supported path.

**How the toolkit handles it:** `lib/tools/grader_push.py` — after a push, `assignment_posts_manually()` checks the policy; if manual it warns that grades are entered-but-hidden, and `--post` releases them via `post_assignment_grades()` (the GraphQL mutation). Never auto-posts without the flag (posting is student-facing).

**Provenance:** issue #199 (DS460 run — grades across pass/fail sprints read "needs grading", 2026-07-15); root cause + fix reproduced end-to-end on sandbox 427808 (2026-07-16): auto policy posts, manual policy hides, `postAssignmentGrades` releases. Canvas dev docs confirm `workflow_state` is a response-only field.

### L21 — Page `todo_date` needs `student_todo_at` sent in the same PUT

**What Canvas does:** `PUT /courses/:course_id/pages/:url` with `wiki_page[todo_date]` alone returns `200` and echoes the *old* value back — the write silently no-ops. Sending `wiki_page[todo_date]` **and** `wiki_page[student_todo_at]` together in the same payload (both set to the same ISO timestamp) persists correctly. This mirrors the Canvas UI, which only exposes `todo_date` behind an "Add to student to-do" checkbox — the checkbox state is `student_todo_at`, and Canvas appears to require both fields present to accept the write.

**Why it matters:** a first attempt at bulk-fixing Page to-do dates (M119 Fall 2026 semester date migration, 65 pages) looked like a genuine platform limitation — the toolkit's existing `_push_page` never sent `todo_date` at all, and a same-shaped PUT with only `todo_date` also silently failed, matching the "Canvas refuses every write" assumption. It was only a real limitation for the field *alone*; the companion field was the missing piece.

**The fix:** `_push_page_todo_date(page_url, todo_date)` in `canvas_sync.py` sends both fields together. Clearing has its own gotcha (below).

**Clearing gotcha:** a JSON `null` for both fields also returns `200` and *also* silently no-ops — Canvas leaves the stale date in place. Confirmed by re-GET after a batch run reported 64/64 "success": two pages meant to be cleared (no real class day that week) still showed their old spring-semester `todo_date`. An **empty string** (`""`) for both fields is what actually clears it. `_push_page_todo_date` converts `todo_date=None` to `""` before sending — callers still pass `None` to mean "clear."

**How the toolkit handles it:** `--set-todo-dates FILE` (new CLI flag) batch-applies a JSON `{page_url: iso_date_or_null}` mapping via `cmd_set_todo_dates`, gated by the same `--allow-enrolled` startup guard as `--push`.

**Provenance:** M119 Fall 2026 date migration handoff (2026-09-15); confirmed on live course 425166 against `w01-monday-class-prep-reminder` (set) and `w14-friday-class-prep-reminder` (clear) — `todo_date` alone, and `null` for clearing, both left the field unchanged on re-GET despite a `200` response; `student_todo_at` alongside a real value, and empty string for clearing, both persisted.

### L22 — `peer_reviews=true` is accepted on quiz, discussion and paper assignments; only `external_tool` refuses it

**What Canvas does:** the Assignments docs say `peer_reviews` only applies when `submission_types` excludes `external_tool`, `discussion_topic`, `online_quiz` and `on_paper`. In practice `POST /courses/:cid/assignments` with `peer_reviews=true` stored `true` for `online_quiz`, `discussion_topic` and `on_paper`, and returned `false` only for `external_tool`. A create with `peer_reviews=true` + `anonymous_peer_reviews=true` + `automatic_peer_reviews=false` on an `online_text_entry` assignment round-trips all three flags (unpublished by default; `peer_review_count` and `intra_group_peer_reviews` come back `null` / `false`).

**Why it matters:** a tool that trusts the echoed `peer_reviews` flag would report success on an assignment type where peer review does not actually work in the UI. Whether Canvas honours the stored flag on those types was not tested.

**How the toolkit should handle it:** a peer-review setup tool creates `online_text_entry` / `online_upload` assignments only and refuses other `submission_types` itself rather than reading the echo.

**Provenance:** sandbox 427808 probe, 2026-09-21 (issue #331).

### L23 — Peer-review creation needs a real second student; the submission id exists before anything is submitted

**What Canvas does:** an unsubmitted student already has a placeholder submission — `GET /assignments/:aid/submissions/:user_id` returns an `id` with `workflow_state: unsubmitted`. `POST .../submissions/:submission_id/peer_reviews` then behaved as follows: instructor as reviewer → `404 The specified resource does not exist`; the submission's own author as reviewer → `400 {"base": "Create failed"}`. The reviewer must be a different enrolled student. `DELETE` for a review that does not exist → `404`.

**Why it matters:** an instructor cannot be assigned as a peer reviewer this way, and self-review is refused, so `peer_review_assign` must skip self (as the issue says) and only pair enrolled students. Whether a review can be created against an *unsubmitted* submission was **not** resolved — the sandbox has one student, so the only failures seen were the reviewer-side ones above.

**Provenance:** sandbox 427808 probe, 2026-09-21. Open: repeat with two students.

### L24 — Peer rubric assessments are invisible on the submission; read them from the rubric

**What Canvas does:** `POST /courses/:cid/rubric_associations/:id/rubric_assessments` with `rubric_assessment[assessment_type]=peer_review` succeeds for an instructor (`assessor_id` = the instructor) and does **not** change the submission score (stayed `null`). Reading back: `GET .../submissions/:user_id?include[]=rubric_assessment` and `include[]=full_rubric_assessment` return only the `grading` assessment — with no grading assessment they return `null`. `GET /courses/:cid/rubrics/:rid?include[]=assessments&style=full` also returns only `grading`. The peer assessments come from `GET /courses/:cid/rubrics/:rid?include[]=peer_assessments&style=full`, each with `assessment_type: peer_review`, `assessor_id`, `artifact_id` (the submission) and per-criterion `data`. A point value that matches no rating comes back with `description: "No details"` and a `null` rating id. `use_for_grading=false` on the rubric association is accepted and honoured.

**Why it matters:** the peer-review list endpoint carries no scores (D7), so `peer_review_summary` must aggregate from the rubric's `peer_assessments`, joined to reviewees by `artifact_id` → submission → `user_id`. Anything reading only the submission will report peer ratings as missing.

**One assessment per assessor per submission:** a second `peer_review` assessment by the same assessor on the same submission **replaces** the first — two posts of different scores left one peer assessment (the later scores), not two. A summary's `n_peer` therefore counts distinct reviewers, and re-posting is an edit, not an addition.

**Provenance:** sandbox 427808 probe, 2026-09-21. Not yet confirmed: what a reviewee sees, and whether anonymity hides `assessor_id` from students — both need a second student.

### L25 — Group-assignment and peer-review fields behave identically on self-signup and teacher-assigned group sets

**What Canvas does:** `group_category_id`, `peer_reviews`, `anonymous_peer_reviews`, `intra_group_peer_reviews` and `grade_group_students_individually` all round-trip on `POST /courses/:cid/assignments`, with the same result against a teacher-assigned set (`self_signup: null`) and a self-signup set (`self_signup: enabled`, `group_limit`). Automatic mode round-trips too: `automatic_peer_reviews=true` + `peer_review_count=2` + `peer_reviews_assign_at` (after `due_at`). `PUT` with only `group_category_id` on an existing individual assignment returned `200` and set it (on an assignment with no submissions or overrides; the docs' "must be set at creation for overrides" was not exercised). `intra_group_peer_reviews=true` is also *stored* on an assignment with no `group_category_id` — the docs describe it as group-assignment-only, so a stored flag proves nothing about effect. `assign_unassigned_members` with `sync=true` returns `200` with an empty body when nobody is unassigned.

**Why it matters:** a peer-review tool can treat a group set as an opaque source of membership. It should not branch on how the set was populated. `GET /group_categories/:id/users` and `.../groups` are the read surface either way.

**Sandbox limits:** the Test Student is not listed among a group set's users (`unassigned=true` returned 0), and a `POST /groups/:id/memberships` returned `403` on both set types — the token's `/courses/:id/permissions` showed `manage_groups: false` (also `add_student_to_course`, `manage_students`, and account-level `manage_user_logins` all false), so the 403 is a permission gap, not proof about the Test Student. Real membership, per-group submissions, and actual pairing behavior (does automatic mode skip your own group, what `intra_group_peer_reviews` really changes) are still **unverified** and need enrolled fake students.

**Provenance:** sandbox 427808 probe, 2026-09-21.

### Group sets (also verified 2026-09-21)

`POST /courses/:cid/group_categories` with `self_signup=enabled`, `create_group_count=1`, `group_limit=4` returned `200` and echoed `self_signup` and `group_limit`; `GET /group_categories/:id/users?unassigned=true` returned `200`. Deleting the category removed its groups.

### L26 — Quiz `points_possible` is derived from questions, not settable at creation

**What Canvas does:** `POST /courses/:cid/quizzes` with `quiz[points_possible]` in the
payload returns `201` and echoes back the value in-memory, but a follow-up `GET` shows
`points_possible: null` — the field is ignored. An assignment created the same way
(`POST /courses/:cid/assignments` with `assignment[points_possible]`) DOES persist the
value exactly as sent. A Classic Quiz's points are the sum of its questions' points;
with no questions yet (a fresh shell), there is nothing to sum, and the field cannot be
pre-set to a target value the way an assignment's can.

**Why it matters:** a tool that creates a quiz shell and trusts the `201`/its own
echoed payload for `points_possible` would report success on a field that silently
didn't take. `canvas_quiz_questions.py` is the tool that actually determines a quiz's
points, by adding questions with their own point values.

**How the toolkit handles it:** `canvas_shell_create.py` still accepts
`points_possible` in a quiz draft (harmless to send, and Canvas doesn't reject it) but
does not claim it as verified, and tells the operator directly: sent, but won't take
effect until questions are added via `canvas_quiz_questions.py`.

### L27 — Assignment Groups API rejects the wrapped-key payload shape every other object type here uses

**What Canvas does:** `POST /courses/:cid/assignment_groups` with a body wrapped in an
`"assignment_group"` key — `{"assignment_group": {"name": ..., "group_weight": ...}}`,
the same shape that works for quizzes, assignments, pages, and modules — returns `200`
but silently ignores every field sent, creating a group named "Assignments" with
`group_weight: 0`. The same request sent FLAT — `{"name": ..., "group_weight": ...}`,
no wrapper key — creates the group exactly as asked. Discussion Topics (L-none, but see
`_push_discussion()` in `canvas_sync.py`) is the only other endpoint in this project
that takes a flat body; every other object type wraps.

**Why it matters:** the wrapped-key convention was assumed to generalize from
quiz/assignment/page/module (verified in #349, #351) to assignment groups without
checking — and `sync_to_new.py`'s `create_assignment_group()`, shipped as part of the
whole-course-clone tool, had carried this exact bug, untested, since it was written.
Caught only because `canvas_shell_create.py` reads every create back and verifies the
title before reporting success — a `200` was not proof the write landed as asked, same
principle as L26, different failure shape (wrong values on a *different* object,
not a null on the one sent).

**How the toolkit handles it:** `canvas_shell_create.py`'s `build_assignment_group_payload()`
sends the flat shape. `sync_to_new.py`'s `create_assignment_group()` was fixed
alongside this finding (#351), with a regression test (`test_sync_to_new.py`) pinning
it. **Do not assume a payload wrapper convention generalizes across Canvas object
types without a sandbox read-back — verify per endpoint.**

**Provenance:** sandbox 427808 probe, 2026-09-23 (issue #349) — an assignment and a
quiz created via the identical code path, same field, only the assignment's value
read back correctly.

---

### L28 — New Quiz `quiz_settings.filters.ips` writes silently no-op; `multiple_attempts`/`result_view_settings` need per-field expansion

**What Canvas does:** `PATCH /api/quiz/v1/courses/:cid/quizzes/:id` with
`quiz[quiz_settings][multiple_attempts][...]` or
`quiz[quiz_settings][result_view_settings][...]` sent as individually-expanded,
form-encoded sub-keys (one key per nested field, e.g.
`quiz[quiz_settings][multiple_attempts][max_attempts]=3`) writes and reads back
correctly — confirmed for every sub-key both objects can return. But
`quiz[quiz_settings][filters][ips]`, tried as a form bracket-list
(`filters][ips][]=<ip>`), a JSON array, and a JSON string, all return `200` with the
value silently dropped — `GET` afterward always reads back `"ips": []`.
`filter_ip_address` (the sibling boolean toggle) writes correctly by itself; only the
IP list is affected.

**Why it matters:** `_pull_new_quiz_sidecar()` stores the full `GET` response
verbatim, so an instructor who edits `multiple_attempts`/`result_view_settings`/
`filters.ips` in a pulled sidecar and pushes would previously see ALL of it silently
no-op (none were in the settings whitelist). Now that the whitelist covers the first
two, an instructor editing `filters.ips` specifically would still see a silent no-op
— worth flagging because it's the one field in this group that no encoding gets to
stick, not a whitelist gap.

**How the toolkit handles it:** `_push_newquiz_content()` in `canvas_sync.py` expands
`multiple_attempts` and `result_view_settings` into individually-keyed form fields
and includes `filter_ip_address`. `filters.ips` is deliberately left out of the push
whitelist — pushing it would report success while silently discarding the value,
which is worse than the pre-existing no-op-with-a-log-line the whole function already
uses for genuinely unsupported cases.

**Provenance:** sandbox probe, 2026-09-23 (issue #364) — created an unpublished
sandbox quiz, PATCHed all three field groups with several encodings each, read the
quiz back after each attempt.

---

### L29 — Hot-spot media upload is a two-step presigned-URL flow, not a direct POST

**What Canvas does:** `GET /api/quiz/v1/courses/:cid/quizzes/:quiz_id/items/media_upload_url`
(no query params required — `content_type`/`filename` params are accepted but don't
change the response shape) returns `{"url": "<presigned S3 PUT URL>"}`. The URL
carries `X-Amz-Expires=120` — **a 2-minute window** to `PUT` the actual file bytes to
that S3 URL before it expires. The uploaded object's URL (the S3 URL minus its query
string) is presumably what a hot-spot item's `interaction_data` then references, but
that second half — referencing a REAL uploaded media asset from an item payload —
is still untested.

**Why it matters:** this endpoint isn't mentioned in either knowledge file, so a
naive hot-spot implementation would look for a single upload endpoint and not find
one. The 2-minute expiry also means the upload step can't be deferred — request the
URL immediately before the PUT, not as a separate prep step.

**How the toolkit handles it:** not yet consumed by any tool — `sandbox_new_quiz_fixtures.py`
has a hot-spot fixture (#366) that round-trips correctly, but it uses a placeholder
`image_url`, not a real asset from this endpoint. Documented here so the next person
wiring up real hot-spot media doesn't have to rediscover the endpoint or its expiry.

**Provenance:** sandbox probe, 2026-09-23 (issue #364) — `GET` against an unpublished
sandbox quiz with no items, three param variations, all returning the same presigned
URL shape.

---

### L30 — New Quiz `student_analysis` report job reports `completed` on a file that was never written

**What Canvas does:** `POST /api/quiz/v1/courses/:cid/quizzes/:id/reports` with
`{"quiz_report": {"report_type": "student_analysis", "includes_all_versions": true}}`
returns `201` with a `progress` object. Polling `GET /api/v1/progress/:id` reaches
`workflow_state: completed` at `completion: 100.0`, with a `results.url` pointing to
a real-looking inst-fs-hosted `student_analysis.csv` (signed URL, real `file_name`).
But fetching that URL returns `200 text/csv` whose body is the literal JSON string
`{"errors":["The specified resource does not exist"]}` — the export was never
actually generated. Confirmed against a quiz with a real Test Student submission, so
it isn't a missing-submission problem. The alternative flat (unwrapped) body shape
`{"report_type": "student_analysis", "format": "csv"}` was also tried — that returns
a clean `400 {"message": "invalid quiz report type"}` regardless of submission
state, so it isn't the fix either.

**Why it matters:** `grader_fetch_nq_responses.py` is the only path this toolkit has
for per-student New Quiz item responses (New Quizzes don't expose them any other
way). This bug blocks that path entirely, with no client-side workaround found —
the request is correct and Canvas's own job pipeline is misreporting success.

**How the toolkit handles it:** nothing to defend against client-side — this is
filed upstream as **instructure/canvas-lms#2663**. `grader_fetch_nq_responses.py`'s
docstring points here and at that issue. Revisit when the upstream issue gets a
response, or opportunistically any time Canvas ships New Quiz Reporting API changes
(no announcement should be assumed — just try `grader_fetch_nq_responses.py` again
against a real submission).

**Secondary finding, possibly related:** after this report job ran, `DELETE
/api/quiz/v1/courses/:cid/quizzes/:id` started returning `502 Bad Gateway` for that
same quiz, which had deleted cleanly before the report ran. `DELETE
/api/v1/courses/:cid/assignments/:id` (the classic Assignments endpoint) worked as a
workaround and fully removed both the quiz and its assignment shell.

**Provenance:** sandbox probe, 2026-09-23 (issue #364, filed upstream as
instructure/canvas-lms#2663) — real Test Student submission via Canvas Student View,
full request/poll/download trace captured, both body shapes tried.

---

## Cross-Cutting Patterns

These are the toolkit conventions that bake defenses against the 20 lessons into every new tool.

### P-LL1 — Form-encoded for nested writes (defends L1, L2, L16, L46)

Default to `application/x-www-form-urlencoded` for any write that uses the nested `parent[child]` parameter shape. JSON works for flat objects; for anything nested, form-encoded is the safer path (except L65: `only_visible_to_overrides` must go as a JSON boolean). Canvas's docs say either works (U2 in `canvas_api_knowledge.md`); empirically, several endpoints accept-but-no-op on JSON.

### P-LL2 — Date writes always send `due_at` + `lock_at` + `unlock_at` (defends L3)

Even when only changing `due_at`, send all three with explicit null for the others if not setting them. Pre-empts the 400-on-stale-window failure mode.

### P-LL3 — Idempotent writes via title-existence check (defends L15, prevents L12 amplification)

Every create must check title-existence first. Reference: `canvas_pages.upsert_page()`. Generalize the pattern to any resource where Canvas auto-suffixes on collision.

### P-LL4 — Startup safety guard for writes (defends L12)

Every write tool wires in `canvas_course_guard.enforce()` before any mutation. Read tools call it advisory-only. A write tool's preview passes `mode="preview"`, which prints the question to ask the instructor before anyone approves anything (#1164). A tool that writes an intervention for one student (an accommodation, marking work Excused, a submission on their behalf) passes `per_student=True`: a course with students enrolled is its normal target, so it gets an advisory, while the wrong-folder check still refuses (#475). The session-scope check reads the same environment the tool takes its course from, so for a tool that reads `CANVAS_COURSE_ID` it can't fail. `fix_group_override_recalc` takes `--course-id` instead, so there the check does refuse a course outside the folder (#502). It passes `per_student=True` for a `--group-id` run as well: that changes a group's dates rather than one student's, but it's the same targeted change, and the tool has no `--allow-enrolled`. `blueprint_section_hide` alone passes `hide_only=True`: a Blueprint's Course Section gets an advisory, because updates keep that setting (L70, #1128).

### P-LL5 — Plan-first, apply-second with explicit confirmation (defends every L)

Operations that modify Canvas emit a plan; require explicit operator confirmation; THEN apply. `--plan` default / `--apply` confirmation-gated. Reference: `module_settings_sync.py`. Pre-empts amplification of any of the 16 by giving the operator a chance to abort.

### P-LL6 — Post-write verification (defends L5, L11, L48, L49, L50, L65)

After any write, GET the affected resource and verify the change took. L5 (quiz points_possible) and L11 (Blueprint migration silent skips) both require post-write reads to detect. `blueprint_exception_report.py` is the post-write reader for Blueprint sync.

### P-LL7 — Polite throttling and pagination (universal hygiene)

Use `per_page=100` for list reads (U1 in canvas_api_knowledge). Add request timeouts (the toolkit uses 20-30s). Don't hammer Canvas — every tool here paginates and respects `Retry-After` headers when they appear.

**Canvas says "slow down" with a 403, not a 429, by default (#574).** Canvas's request throttle (`app/middleware/request_throttle.rb`) is a leaky bucket per token (high-water mark 600 cost units, draining 10 a second by default). Over it, Canvas answers `403 Forbidden (Rate Limit Exceeded)` with `X-Rate-Limit-Remaining: 0.0`, and 429 only where the school has turned on `request_throttle.send_429_response`. Every answer carries `X-Rate-Limit-Remaining` and `X-Request-Cost`. `_canvas_retry` treats that 403 as a 429 (pause and retry; a create is sent again, since the throttle refuses before handling it); any other 403 is a permission refusal. Seen on a real school instance (2026-12-05): a full read-only refresh of a 12-module course, sequential, ~72 s, met no slow-down answers and no dropped connections.

---

## Audit Indicators

When these signals appear in audit output, route to the indicated lesson + defending tool:

| Signal | Lesson | Tag emission | Defending tool |
|---|---|---|---|
| Page exists at `slug-N` (N ≥ 2) with unsuffixed slug carrying stale body | L13 | `page_orphan: true` | `blueprint_orphan_pages.py` Detector A |
| Section page body has no provenance in blueprint revisions | L14 | `page_reversion: true` + operator warning | `blueprint_orphan_pages.py` Detector B |
| Module item exists but `content_id` 404s | L8 | `floating_item: true` | `course_quality_check.py` |
| Module without items (or only NewQuiz/ExternalTool items) | L10 | `empty_module: true` | `course_quality_check.py` |
| Quiz with `points_possible: 0` after question push | L5 | `quiz_points_drift: true` | `canvas_quiz_questions.py` |
| An override closes before the assignment's own Until, or covers every student | L54 | `⚠ closes before the assignment's own Until` / "apply to no one" | `assign_to_report.py`, `assign_to_dates.py` |
| Target course `total_students > 0` and write tool invoked | L12 | `guard_blocked: true` | `canvas_course_guard.py` |
| Blueprint migration `state: completed` with non-empty `exceptions[]` | L11 | `migration_silent_skip: true` | `blueprint_exception_report.py` |
| Multiple pages with same title in one course | L15 | `page_duplicate: true` | `course_quality_check.py --files` |
| Module prerequisite chain shows as set in JSON GET but doesn't gate | L1 | `module_prereq_broken: true` | `module_settings_sync.py` |
| Module-item completion requirement won't clear | L16 | `module_item_clear_failed: true` | `module_settings_sync.py` |

---

## Quick Reference for Tool Authors

When building a new Canvas-touching tool, run through this checklist:

1. **Read both knowledge files first.** `canvas_api_knowledge.md` for what Canvas's docs say; this file for what Canvas actually does. Identify which lessons apply.
2. **Token scope.** Decide teacher vs student token. Document. If write tool, teacher token + safety guard. If read tool and student-token-safe paths exist, prefer them (L9 workaround pattern).
3. **Encoding.** Any nested parameter (`module[...]`, `quiz[...]`, `rubric[criteria][...]`)? Default to form-encoded (P-LL1) (except L65: `only_visible_to_overrides` must go as a JSON boolean).
4. **Idempotency.** Will your operation run repeatedly? Title-existence check (P-LL3).
5. **Safety guard.** Write tool? Wire in `canvas_course_guard.enforce()` (P-LL4).
6. **Date writes.** Always send the trio (P-LL2).
7. **Plan + confirm + apply.** Never silently mutate (P-LL5).
8. **Post-write verification.** GET the affected resource and verify (P-LL6).
9. **Pagination + throttling.** `per_page=100`, follow Link rel="next" (P-LL7).
10. **Exit codes.** 0 = no findings / write applied. 1 = findings (audit) or recoverable error. 2 = configuration / cannot run.
11. **`--version` flag.** Import `__version__` from `lib/tools/__toolbox_version__.py` (#25 Part 1).
12. **Audit indicators.** If your tool detects a new failure mode, add it to the Audit Indicators table above and update the corresponding lesson's provenance.

---

## Out of Scope

- **Canvas-documented behavior** — lives in [`canvas_api_knowledge.md`](canvas_api_knowledge.md).
- **Instructional-design theory** — lives in the other knowledge files (`outcomes_quality`, `rubrics`, `assessments`, etc.).
- **Speculative footguns.** This file is empirical only. Suspected-but-unverified Canvas behaviors don't get a lesson here until reproduced.

---

## Pairs With

- [`canvas_api_knowledge.md`](canvas_api_knowledge.md) — always read both. This file is meaningless without its companion's documented baseline.
- [`rubrics_knowledge.md`](rubrics_knowledge.md) — L9 + the rubric-specific lessons in `canvas_rubrics_api_survey.md` (not in the repo) feed the audit tags this file emits.
- [`outcomes_quality_knowledge.md`](outcomes_quality_knowledge.md) — the alignment chain that walks the API surface uses both documented patterns (parent file) and the workaround patterns documented here.

### L31 — Quiz `question_count` and `points_possible` don't reflect essay questions

**What Canvas does:** on a classic quiz built entirely of `essay_question` items (a `graded_survey` reflection quiz, 4–7 questions each), `GET /courses/:cid/quizzes` reports `question_count: 0` and leaves `points_possible` at the `1.0` set when the shell was created, while `GET /courses/:cid/quizzes/:id/questions` lists every question. Stable for more than 24 hours, so it is not cache lag. Best guess, unconfirmed against Canvas docs: the denormalised fields count only auto-scorable question types.

**Why it matters:** `question_count == 0` is not proof a quiz is empty. `course_quality_check` used it alone and flagged valid essay-only quizzes as empty shells. Any tool deciding emptiness should read the `/questions` list.

**Provenance:** found in course 425166 (M119), issue #359; fixed by confirming zero counts against `/questions` in `course_quality_check`.

### L32 — New Quiz create ignores `assignment_group_id`; a PATCH sets it

**What Canvas does:** `POST /api/quiz/v1/courses/:cid/quizzes` with `quiz[assignment_group_id]=<id>` returns `200` and creates the quiz in the course's default group ("Assignments"), whatever id was sent. `PATCH /api/quiz/v1/courses/:cid/quizzes/:id` with the same form field returns `200` and moves it — read back via `GET /courses/:cid/assignments/:id` → `assignment_group_id`.

**Ids are strings:** the New Quiz API returns `assignment_group_id` as a string (`"2383715"`), unlike `/api/v1` where it is an int — a lookup keyed by the int id silently misses.

**Why it matters:** a tool that creates a New Quiz and sets its group in the create payload silently lands every quiz in the default group, with no error. `sync_to_new.py` creates, then PATCHes.

**Provenance:** sandbox 427952, cloning the 427808 DS 250 sandbox, issue #367. Create then read-back showed the default group; the PATCH fixed it.

### L33 — Classic quiz `published` must be in the quiz PUT; unpublish is refused once students have submitted

**What Canvas does:** `PUT /courses/:cid/quizzes/:id` with `quiz[published]=true|false` publishes or unpublishes. A mirror that pushes only description/title/points/time/attempts and leaves `published` out returns `200` and changes nothing. Unpublishing a quiz with student submissions is rejected: `"Can't unpublish if there are student submissions"`.

**Why it matters:** `canvas_sync --push` printed `OK` for a `"published": true` edit in a quiz JSON while the quiz stayed unpublished; students got "access denied". Read the quiz back (`GET /courses/:cid/quizzes/:id` → `published`) before reporting a publish as done.

**Provenance:** found in course M119, issue #411; fixed in `_push_quiz`, which now sends `published` and names the unpublish refusal distinctly.

### L34 — A dropped connection does not mean the write failed

**What happens:** during long tasks the connection to Canvas sometimes drops. A `POST` that times out or loses its connection may have already been committed server-side. Create endpoints (announcements, assignments, pages) are not idempotent, so re-sending creates a duplicate.

**Why it matters:** a retry loop that simply re-runs the request double-posts announcements and duplicates assignments. Resuming a batch from the start repeats every item already done.

**Defence:** after any ambiguous failure, read back state (match by title) before re-issuing; resume only items verified as missing; bound retries, then report done / not done / unsure. Since 2.15.0 `lib/tools/_canvas_retry.py` does the tool side (#445): reads and updates are retried through a dropped connection; a create that may have reached Canvas is never sent again and is reported as unsure. `canvas_sync` uses it, and `sync_to_new` too since 2.15.1, which also reads what the target course already has and reuses a same-titled item instead of creating it again, so a re-run continues where a dropped run stopped. Other tools move to it one at a time. Checked on a local Canvas through a proxy that cut the reply to a create: Canvas made it once, the toolkit didn't resend it.

**Provenance:** field reports from faculty training, issue #445.

### L35 — An override date you leave out isn't overridden

**What Canvas does:** a per-student assignment override applies only the dates it sends. Leave `assignment_override[lock_at]` out and the override's JSON has no `lock_at` key: the assignment's own Until date still applies to that student. Send it as an empty value to mean "no Until date".

**Why it matters:** `student_late_accommodation` left `lock_at` out on purpose, believing Canvas read it as none. The override was listed on the assignment, so it looked right, but the student stayed locked out: their submission was refused (HTTP 403). Instructors saw accommodations "added correctly but not recognized", and fixing them by hand in Assign To worked because the tray sends the Until date empty.

**The same holds for a PUT.** Every overridden date must be sent again, with a null one sent empty, and every student id as its own field. On a local Canvas, a touch that left out a late grace's null Until date put the assignment's Until date back, and one form key per student id kept only the last, so the PUT removed the other students (#506).

**Provenance:** issue #505 (fixed in 2.13.4). Checked with a real student account on a local Canvas, and as the Test Student on a hosted sandbox.

### L36 — The overrides list ignores `?page=`

**What Canvas does:** `GET /courses/:cid/assignments/:id/overrides` returns the same overrides for `page=1`, `2`, `3`, `50` or `500`, with no `Link: next` header.

**Why it matters:** a loop that counts pages until one comes back empty never ends once an assignment has any override. `force_recalc_for_student` hung for 15+ minutes this way (likely the "10+ minute hangs" in `docs/research/accommodation-recalc-findings.md`). Follow the `Link` header instead of counting pages.

**Provenance:** DS 250 sandbox, 2026-11-25; issue #506. Fixed in 2.14.1: `_override_recalc_helper`, the group recalc tool's Python version and `student_late_accommodation.list_overrides` follow the Link header. The Rust version (`fix_override_recalc_rs`) was fixed in 2.14.6 (#518), and the wrapper runs a binary only if it reports the fixed source's version. Assignments, quizzes, discussion topics and modules were probed the same way and do honor `?page=`.

### L37 — A module's Lock until date wins over a student's override

**What Canvas does:** an item in a module that opens later stays locked for a student whose own override gives an earlier Available from. Read as the student, the item has the override's `unlock_at`, but `locked_for_user: true` and `lock_info.context_module` names the module. This is the same whether the override was saved through the overrides API or `date_details` (the Assign To tray's API). Canvas has no per-student date on a module.

**Why it matters:** a tool that gives a student early access reports OK, and the override shows on the page, but the student can't open the item. A module whose prerequisites the student hasn't finished stays locked the same way, which can defeat late grace for a student who is behind. Canvas has **no per-student dates on a module**: a module override (`PUT /courses/:id/modules/:id/assignment_overrides`) takes only `student_ids`, `course_section_id` and `group_id`, never a date (`module_assignment_overrides_controller.rb`). Since 2.14.2, `student_late_accommodation` reads the student's module state (`GET /modules?student_id=…`, which gives `state`, `unlock_at` and `prerequisite_module_ids`) and warns before writing.

**Provenance:** DS 250 sandbox and a local Canvas with real student accounts, 2026-11-25/26; issue #508.

### L38 — New Quizzes accommodations can't be read back, and "successful" isn't proof

**What Canvas does:** extra time and attempts on New Quizzes go through `POST /api/quiz/v1/courses/:cid/quizzes/:assignment_id/accommodations` (JSON array, `extra_time` in minutes). The response lists `successful` and `failed`, and a 200 can contain failures. There is no GET for accommodations, and the classic `/quizzes/:id/extensions` endpoint doesn't apply to New Quizzes.

**Why it matters:** a 200 with the student under `successful` still showed the base time limit when the student had no attempt left. Once an extra attempt was added, the student saw the extra time and the timer began with it. Check `failed` on every response, and confirm in Moderate or as the student. The Assign To tray won't take the Test Student, but this API does. `extra_attempts` is the **total** of extra attempts, not an addition: sending 1 again to a student who already had 1 gave no new attempt; sending 3 did. `student_quiz_time_extension` writes these from 2.14.0.

**Provenance:** DS 250 sandbox, fixture New Quiz, Test Student, 2026-11-26; issue #513.


### L39 — A read in the Teacher role applies students' overrides to an assignment's dates

**What Canvas does:** `GET /courses/:cid/assignments/:id` and `GET /courses/:cid/assignments` default to `override_assignment_dates=true`. For an instructor (the Teacher role), the dates that come back can be a student's override, not the assignment's own: with one student's late grace on an assignment, its `lock_at` read as null; with `override_assignment_dates=false` it read as the assignment's own Until date.

**Why it matters:** a tool that builds one student's override from those dates copies another student's. `student_late_accommodation` gave a reschedule no Until date after another student's late grace, and gave late grace another student's moved Due date. Read with `override_assignment_dates=false` whenever the dates will be written somewhere. When **one student's** dates are what matter, read `GET /users/:user_id/courses/:course_id/assignments` instead: each assignment comes back with that student's own dates (their override's, else the assignment's), and an assignment not given to them isn't listed (checked on a local Canvas; `exempt_by_date` uses it since 2.14.5, #523).

**Since 2.42.9 (#894)** every tool gets this without asking: `_everyone_card.install()`, run by `_env_loader`, adds `override_assignment_dates=false` to every GET of a course's assignments or assignment groups that doesn't set it itself (`/users/:uid/courses/:cid/assignments` is left alone). Before it, a refresh from Canvas recorded one student's late-grace card as the assignment's own dates (local Canvas, 2026-12-15, with an admin's token and with a teacher's alike: Due Jan 10 and no Until instead of Due Nov 29, Until Nov 30), and a later update would have sent them to everyone. A Classic Quiz's own read (`GET /quizzes/:id`) already returns the Everyone card. A graded discussion's read (`GET /discussion_topics/:id`) gives one student's dates in its `assignment`, and `override_assignment_dates=false` doesn't change that: read the discussion's `assignment_id` through `/assignments/:id` (`blueprint_sync` does since 2.42.9).

**Provenance:** DS 250 sandbox and a local Canvas with two real student accounts, 2026-11-26; issue #521, fixed in 2.14.4.


### L40 — A student sees new override dates at once; the stored Due date waits for a job

**What Canvas does:** after an override is written, through the overrides API or `date_details` (the Assign To tray's API) alike, the student's own view of the assignment (Due, Until, `locked_for_user`) shows the new dates immediately. The Due date Canvas stores on the student's submission (`cached_due_date`, which the gradebook's late and missing marks use) changes only when the `SubmissionLifecycleManager#recompute` job runs. Both paths queue the same job; `date_details` adds `Assignment#run_if_overrides_changed!`. A Classic Quiz time extension (`extra_time`) applies to the next attempt at once, with no job.

**Why it matters:** the two write paths behave the same, so saving in Assign To doesn't avoid the wait. When the job queue is slow, a student can submit before their new Due date and still be marked late until the job runs. The toolkit's "force recalc" touch only queues the same job. Checked on a local production-mode Canvas with the job worker stopped: the student's dates changed at once, the stored Due date stayed old for 30+ seconds, and it updated within 45 seconds of starting the worker. A development-mode Canvas runs this job inline (`delay_if_production`), so it can't show the wait.

**Provenance:** local Canvas (production mode) with real student accounts, 2026-11-26; issue #509.


### L41 — A course copy duplicates a target's own same-titled items, but not its own earlier copy

**What Canvas does:** a content migration (`course_copy_importer`) into a course that has its own content adds everything again: a module or assignment with the same title as one already there now appears twice. Copying the **same** source course again into a course that holds an earlier copy of it doesn't duplicate: Canvas updates the items it copied before. The target's import history (`GET /courses/:id/content_migrations`) records each completed copy's `settings.source_course_id`.

**Why it matters:** `canvas_sync --migrate-from` into a course that wasn't empty silently mixed in duplicates. Since 2.15.2 it refuses a target that has content, unless that content came from an earlier copy of the same course. A read that fails refuses too, because an error must never look like an empty course.

Copying only some items follows the same rule, item by item (L69).

**Provenance:** local Canvas, 2026-11-27; issue #456.

### L42 — An upload's file is real only after its redirect; resending it with overwrite replaces it

**What Canvas does:** a file upload has three steps. First, `POST /courses/:id/files` asks for an upload slot. Second, the file is sent to the slot's `upload_url`. On a local Canvas, that send is answered with a redirect to `/api/v1/files/:id/create_success`, and the file appears in the course only once the redirect is followed. Hosted Canvas may store files elsewhere and answer the send with the file directly; that wasn't checked. Either way, a dropped connection can come before or after the file exists. A slot asked for with `on_duplicate=overwrite` (Canvas's documented upload option) replaces a file of the same name in the same folder instead of adding `name-1`; the replacement gets a new file ID.

**Why it matters:** a connection that drops during the send can leave either nothing or a finished file, and the tool can't tell which. Before 2.15.4, `canvas_sync --upload` reported "failed" in both cases, even when the file was in Canvas. Sending again with the same file handle would send an empty file, because the handle had already been read. `_canvas_retry.send_file` asks for a new slot and reopens the file for each attempt. Because the slot says overwrite, a resend after a send that landed leaves one file.

**Provenance:** local Canvas, 2026-11-28; issue #445.

### L43 — A late grade sent again gets the current late policy; a changed policy isn't applied to a waiting submission

**What Canvas does:** sending a grade (`posted_grade`) to a late submission applies the course's late policy as it is **now**: the deduction is worked out again from `seconds_late` and the current percent, interval and minimum. Sending the submission's `score` (already deducted) deducts again; sending its `entered_score` (the score before the deduction) keeps the grade, as long as the policy hasn't changed. Changing the late policy doesn't update a New Quiz submission that is waiting (`pending_review`): it keeps the deduction it was scored with until a grade is sent. A New Quiz with an essay or file-upload question leaves the whole submission waiting, and no API scores one New Quiz question. A course that never had a late policy answers `GET /courses/:id/late_policy` with 404.

**Why it matters:** clearing a New Quiz stuck in To-Do means sending a grade. Sending `score` would take the late deduction twice. Sending `entered_score` can still change the grade when the policy was changed after the quiz was scored: in the sandbox, a 1-point attempt scored at 0.5 under 25% a day dropped to 0 under 50%. Since 2.16.0, `grader_quiz_clear_pending` works out the grade the current policy would give before writing, leaves the student unchanged when it differs, and checks the grade Canvas returns after writing.

**Provenance:** local Canvas (entered 8, 3 off: sending 8 again stayed 5, sending 5 dropped to 2) and the DS 250 sandbox (a New Quiz with a 0-point essay), 2026-11-28 to 2026-11-29; Canvas source `app/models/late_policy.rb` and `app/controllers/late_policy_controller.rb`; issue #427.

### L44 — A new grading rubric association replaces an assignment's old one

**What Canvas does:** an assignment has one grading rubric. Creating a rubric with a grading association to an assignment (`POST /courses/:id/rubrics` with `rubric_association[...]`), or adding a grading association to an existing rubric (`POST /courses/:id/rubric_associations`), moves the assignment onto the new rubric: the old rubric's association for that assignment is gone, and the old rubric stays on its other assignments unchanged. A rubric left with no associations is deleted: it disappears from the course's rubric list and `GET /rubrics/:id` answers 404.

**Why it matters:** moving some assignments off a shared rubric needs no separate detach step. `rubric_clone_without_criterion` creates the copy on the first assignment, associates the rest, then reads every assignment back to confirm which rubric each shows. Running it again looks for its copy by title and reuses it; if Canvas has deleted the copy because nothing used it any more, a new one is made, so there is never a second live copy.

**Provenance:** DS 250 sandbox, 2026-11-29: three fixture assignments sharing one rubric; after the two writes above, the original rubric listed only the assignment that wasn't moved. Issue #425.

---

### L45 — Sending the same peer review pairing twice gives back the same pairing

**What Canvas does:** `POST /courses/:id/assignments/:aid/submissions/:sid/peer_reviews` with the same `user_id` (reviewer) a second time, sent after the first had finished, answers 200 with the existing pairing (the same id), and the assignment's peer review listing still shows it once. Two requests sent at the same time were not tested.

**Why it matters:** running `peer_review_assign` again after a dropped connection can't double a pairing, even one whose reply was lost. Within a run it still doesn't send a pairing again after a lost reply, since the first request may still be running on Canvas: the read-back at the end shows whether it landed.

**Provenance:** local Canvas (fake data), 2026-11-30: an assignment with peer reviews on, two fake students' submissions, the same pairing sent twice — both answers carried id 1, and the listing held one pair. Issue #445.

---

### L46 — A JSON `false` for `submission[excuse]` is ignored; form-encoded `false` unexcuses

**What Canvas does:** `PUT /courses/:id/assignments/:aid/submissions/:uid` with the JSON body `{"submission": {"excuse": false}}` answers 200 and leaves the submission excused (the answer's `excused` is still `true`). The same value sent form-encoded, `submission[excuse]=false` (or `0`), unexcuses it. JSON `true` and form `true` both excuse. Another case of P-LL1.

**Why it matters:** `exempt_by_date --undo` sent the JSON form, so it never unexcused anything; it reported each as "still excused" because it checks the answer. It now sends both values form-encoded.

**Provenance:** local Canvas (fake data), 2026-11-30: a fake student's submission, the five bodies above sent in turn (JSON `true` by `exempt_by_date` before the change, the others directly) and read back after each. Issue #445.

---

### L47 — The course's students/submissions list pages by bookmark: `page=2` answers 400

**What Canvas does:** `GET /courses/:id/students/submissions?student_ids[]=…&page=2` answers 400 with "Invalid page; please restart iteration and follow `next` links". Its Link header gives bookmark URLs (`page=first`, then `page=bookmark:…`), not page numbers.

**Why it matters:** a loop asking for `page=1, 2, 3…` fails on the second request for any student with a submission. `exempt_by_date --undo` did that, so it stopped before changing anything; it now follows the `next` link, as the toolkit's other list reads do (P-LL7).

**Provenance:** local Canvas (fake data), 2026-11-30: `page=1` returned 29 submissions and Link headers with `page=first`; `page=2` returned the 400 above. Issue #445.

---

### L48 — A Classic Quiz extension sets the values; sending it again doesn't add to them

**What Canvas does:** `POST /courses/:id/quizzes/:qid/extensions` with `quiz_extensions[][user_id]` and `[extra_time]`, `[extra_attempts]`, `[manually_unlocked]` sets those values on the student's quiz submission. The same values sent twice left one row with them unchanged (10 and 1, not 20 and 2), and smaller values sent next replaced them (10 and 2, then 5 and 1). They read back from `GET /courses/:id/quizzes/:qid/submissions` (`quiz_submissions[].extra_time`, `.extra_attempts`, `.manually_unlocked`), unlike New Quizzes (L38). `[extend_from_end_at]` doesn't show there: the submission's `end_at` didn't move for a student without an attempt in progress.

**Why it matters:** running `student_quiz_time_extension` again can't stack extra time. Within a run, a Classic extension whose reply was lost still isn't sent again: the student's quiz submission is read back after 5 and 20 seconds, and the extension counts as done only if everything it set shows there (P-LL6). With `--extend-from-end-at`, which can't be read back, a lost reply stays unsure.

**Provenance:** local Canvas (fake data), 2026-11-30: a fake student on a 30-minute Classic Quiz; the same extension sent twice, then smaller values, then `manually_unlocked`, read back after each; then a run of the tool with the extension's reply cut by a proxy, which read back 30 minutes. Issue #445.

---

### L49 — Canvas keeps one override per student per assignment; a second is refused

**What Canvas does:** `POST /courses/:id/assignments/:aid/overrides` with `assignment_override[student_ids][]` for a student who is already in an override on that assignment answers 400 with `assignment_override_students: "already belongs to an assignment override"` (`type: taken`), and nothing is created. Sent twice in a row for the same student, the first made the override (201) and the second was refused.

**Why it matters:** a late-grace or reschedule override sent again can't make a second override for the student. `student_late_accommodation` still doesn't send one again after a lost reply: it reads the assignment's overrides back after 5 and 20 seconds (P-LL6) and counts it done only if this run's override is there: its title and dates, for this student alone. The refusal is also how `--apply` finds an override the student already has (#511).

**Provenance:** local Canvas (fake data), 2026-11-30: a fake student on an assignment with no overrides, the same override sent twice, then deleted; then a run of the tool with the override's reply cut by a proxy, which read back one override. Issue #445.

---

### L50 — A submission comment sent twice is added twice; a proxy submission can be read back

**What Canvas does:** `PUT /courses/:id/assignments/:aid/submissions/:uid` with `comment[text_comment]` adds a comment each time it's sent: the same body sent twice left two identical comments. A proxy submission (GraphQL `createSubmission` with `studentId`) shows up in `GET …/submissions/:uid`: its top-level `attempt` goes up by one and its `attachments` carry the uploaded file (`include[]=submission_history` lists every attempt).

**Why it matters:** a comment write is not an update, so it must never be retried blindly, whatever its HTTP method: `_canvas_retry` treats PUT as safe to repeat unless told otherwise (`safe_to_repeat=False`). `submit_on_behalf` never sends the comment or the submission twice: after a lost reply it reads the submission back and counts the comment done only if there is one more copy of its text than before, and the submission only if a new attempt carries this file (P-LL6).

**Provenance:** local Canvas (fake data), 2026-11-30: the same comment PUT twice on a fake student's submission, two comments, both deleted. A hosted sandbox course, its Test Student, 2026-11-30: two `submit_on_behalf` runs with the submission's and then the comment's reply cut by a proxy; the first was confirmed from the top-level `attempt` and `attachments`; Canvas then showed attempts 1 and 2 and two comments, one per run; the probe assignment was deleted. The local Canvas has no proxy submissions. Issue #445.

---

### L51 — A submission already posted stays posted: a manual posting policy doesn't hide later grades or comments on it

**What Canvas does:** posting is per submission, not per grade. Once a submission is posted (`posted_at` set, by an automatic policy or by posting), switching the assignment to a manual policy doesn't unpost it. A resubmission keeps the same `posted_at`, and a new grade or comment written to it afterwards shows to the student at once. Under the same manual policy, a submission never posted stays hidden, as L20 says. The policy's hidden count (`count_hidden_graded`) counts only the second kind.

**Why it matters:** a review hold is promised to keep what a run sends hidden until the instructor posts grades. For a regrade over a grade students have already seen, or over a placeholder 0 posted earlier, that promise is false: the new grade and the AI-drafted comment reach the student immediately, and the status used to say nothing about them.

**How the toolkit handles it (2.21.17, #603):** `grader_push` (under the review hold), `grader_correct` and `grader_push_comments` (when the assignment posts manually, or the policy can't be read) read each target submission's `posted_at` before writing. They name every already-posted one, by key or user id, in the preview and again after sending, and they still send: the review was done before sending. `grader_push` leaves already-posted grades out of its "entered but not posted" count. `grader_post_policy --status` counts already-posted submissions, whatever their grading state (a resubmission over a posted grade reads `submitted`). Hiding them first is not done.

**Provenance:** issue #603 (a hosted course: `grader_push --comments-only` and `grader_correct` under a hold reached students whose placeholder 0 was posted weeks earlier). Reproduced on the local Canvas (fake data), 2026-11-30, assignment 134: fake student 2 graded 1/4 under an automatic policy (posted), resubmitted, the assignment switched to manual with `grader_post_policy --hold`, then graded 3/4 with a comment via `grader_correct`. Reading as the student showed 3 and the new comment, with `posted_at` unchanged. Fake student 3, first graded during the hold, saw no score and no comment. `--status` reported 1 hidden. Issue #596 part 3.

---

### L52 — A new Classic Quiz shows correct answers unless told not to; quiz feedback needs the `_html` fields

**What Canvas does:** `POST /courses/:id/quizzes` turns `show_correct_answers` on when the request doesn't name it, whatever the quiz it was copied from did. On a quiz question, the plain feedback fields (`correct_comments`, `incorrect_comments`, `neutral_comments`, per-answer `answer_comments`) are shown escaped, so HTML in them reaches students as literal tags; the `*_comments_html` and `answer_comments_html` fields are shown formatted.

**Why it matters:** a quiz rebuilt through the toolkit from one that hides answers would show students the answers after they submit, and formatted feedback would arrive as raw markup.

**How the toolkit handles it (2.27.21, #749, #750):** `canvas_shell_create` sends `show_correct_answers`, `shuffle_answers` and `scoring_policy` when a quiz draft names them and compares each with what Canvas returns, stopping with a plain message if one wasn't kept. It refuses a scoring policy on a one-attempt quiz before creating anything (Canvas's API docs say the policy applies only when `allowed_attempts` isn't 1; not checked live). `canvas_quiz_questions --update` sends the `_html` feedback fields alongside the plain ones.

**Provenance:** chapmjs, PR #464 (2026-11-17), on a hosted course: a Classic Quiz created with `show_correct_answers: false` read back false, and 29 questions sent with HTML feedback read back intact.

### L53 — Editing an assignment's rubric link turns grading from the rubric off, for that assignment only

**What Canvas does:** `PUT /courses/:id/rubric_associations/:association_id` with the link's own `rubric_id`, `association_id`, `association_type=Assignment`, `purpose=grading` and `use_for_grading=false` keeps the same link (same rubric, same id) and turns "Use this rubric for assignment grading" off: the assignment then reads `use_rubric_for_grading: false`. Another assignment on the same rubric has its own link and keeps grading from it.

**Why it matters:** when a rubric is out of date, a corrected score the ratings can't add up to needs grading from the rubric off. Editing the existing link does it; adding a link (`POST`, L44) would move the assignment onto a rubric instead. `rubric_grading_off` edits only the existing link, checks the setting in Canvas afterwards, and counts the students with marks before and after.

**Provenance:** DS 250 sandbox, 2026-12-15: two fixture assignments sharing one rubric; after the edit on one, it read `use_rubric_for_grading: false` and the other still read `true`. The sandbox had no marked work, so marks surviving the edit is checked by the tool on each run rather than proven here. Issue #871.

---

### L54 — An override's dates win, and Canvas accepts an Until before the due date

**What Canvas does:** an override (a section's, a group's, some students') sets dates that replace the assignment's own for the students in it. A section override covering every student, as a course copy or date shift can carry over, leaves the assignment's own dates to no one: `PUT /assignments/:id` with a new `lock_at` changes nothing students get. Separately, Canvas accepts an Until (`lock_at`) before the due date on an assignment or an override (200, no error), so the work closes before it's due.

**Why it matters:** "the assignment's Until is X" is not "students can work until X". Read the overrides with the assignment (`include[]=overrides`, `override_assignment_dates=false`, L39) before saying work is open, and change the overrides' dates too. A tool setting an Until has to refuse one before the due date itself.

**How the toolkit handles it:** `assign_to_report` shows each override and marks one closing before the assignment's own Until; `assign_to_dates` sets the new Until on the assignment and every override that sets one, refuses an Until before a due date (inherited ones too), and reads the change back.

**Provenance:** a course, 2026-12-15: 16 external-tool assignments read open by their own Until, while a carried-over section override covering every student closed them a week earlier. Local Canvas, 2026-12-15: `PUT` of an assignment's `lock_at` before its `due_at`, and of an override's, both returned 200 and kept the dates. Issues #885, #886.

---

### L55 — A file in a student's own files opens for the instructor only with its link's verifier

**What Canvas does:** a file a student uploads to their own files and links in an answer (rich content: `/users/:id/files/:fid/download?verifier=…`) belongs to the student, not the course. `GET /api/v1/files/:fid` with the instructor's token answers 403; with the link's `verifier` (or `location`) parameter it answers 200 and returns a download `url`. A file-upload quiz question's file opens without one, and its ids can come nested in `submission_data` (`"attachment_ids": [["44"]]`).

**Why it matters:** a tool downloading files linked in student work has to keep each link's `verifier` and send it, and read the ids in either shape; otherwise the files are refused or skipped. The verifier opens the file for anyone holding it: never print or write it.

**How the toolkit handles it:** `grader_fetch.quiz_answer_file_access` keeps each Canvas file link's `verifier` / `location`; `fetch_answer_files` sends it and reads nested ids flat; `render_quiz_markdown` replaces any verifier left in an answer's text. Other submission text (an online entry's body) isn't scrubbed of one yet.

**Provenance:** a course, 2026-12-15: 23 of 23 quiz answer files refused (403). Local Canvas, 2026-12-15, a fake teacher's own token (an admin opens every file, so it can't show this): 403 without the verifier, 200 with it; Canvas's `AttachmentHelper#access_allowed` reads `params[:verifier]`, then `params[:location]`. Issue #891.

---

### L56 — A Classic question bank can be read with a token but not changed

**What Canvas does:** `GET /api/v1/question_banks?context_type=Course&context_id=:id` lists a course's banks, and `GET /api/v1/question_banks/:id/questions` (paged) returns each question in the quiz-question shape (`question_text`, `answers`, comments). A teacher's token reads both. `GET /api/v1/courses/:cid/quizzes/:qid/groups` lists a quiz's question groups wrapped as `{"quiz_groups": [...]}`, each with the `assessment_question_bank_id` it draws from. A question is changed only through the page route Canvas's own screens use (`PUT /courses/:cid/question_banks/:bid/assessment_questions/:id`). Canvas takes an access token only on `/api/` routes (`AuthenticationMethods#load_pseudonym_from_access_token`), so that route answers 422 and changes nothing. No API or GraphQL route writes a bank question. Canvas's export of one bank (`select[assessment_question_banks][]`) gives the same QTI file each time; its import keys (`ident`) and `bank_context_uuid` differ only between courses. A bank imported from that export exports again with whole-number points written as decimals (`1` → `1.0`).

A bank can be imported, though. A content export with `select[assessment_question_banks][]=<id>` (not in Canvas's API docs, but honoured by `ContentExport#export_object?`) holds only that bank, in Canvas's own QTI, plus course-settings files with nothing in them. Imported back with `canvas_cartridge_importer`, it becomes a new bank with the same name, and every question type, answer and weight comes back; the one change is that a lone wrapping `<p>` is dropped. The export names the bank and each question by a key made from the bank (`CC::CCHelper#create_key`), the same on every export, and the imported bank keeps those keys as its `migration_id`s. An import updates a bank already holding the key, so importing a second export of the same bank would change the first import instead of making a new bank. A short-answer question's answers sit in `<varequal>`, not `<mattext>`. The import needs Canvas's QTI converter (`vendor/QTIMigrationTool`). A quiz group can't be pointed at another bank (`PUT` takes only name, pick count and points), so the group is made again on the new bank and the old one removed.

**Why it matters:** a broken link in a banked question can be found by a tool but must be fixed in Canvas, by the instructor. A fix in the bank reaches every quiz whose question group draws from it, the next time a student starts the quiz, with no quiz to save: Canvas picks a bank's questions when an attempt starts (`AssessmentQuestionBank#select_for_submission`) and brings an older quiz copy of a question up to date (`QuizQuestion#update_from_assessment_question!`). A quiz's own question is a separate copy, kept in Canvas's "Unfiled Questions" bank too, and a fix in a bank doesn't change it. Canvas updates that Unfiled copy only while it's tied to the quiz question (`AssessmentQuestion#editable_by?`), so it can keep the old text after the quiz is fixed. A quiz's group can draw from a bank outside the course (an account's bank); the bank list for the course doesn't include it.

**How the toolkit handles it:** `question_bank_find.py` reads every bank (and any outside bank a quiz draws from, if the account can) and every Classic Quiz's own questions and groups, finds text in them as stored and as a student reads it (`&amp;` as `&`), marks an Unfiled Questions hit as a quiz's copy, and links to the bank or quiz in Canvas for the fix; `--replace-with` shows each change before and after with a link opening the question (`#question_<id>_question_text`, the form Canvas's own import warnings use); `--save` writes the banks to `canvas-copy/question_banks/`, which a refresh leaves. It changes nothing in Canvas. `question_bank_update.py` imports a corrected copy of a bank under new keys (so a second fix of the same bank can't change the first copy), refusing an export holding anything but the bank and empty settings, and moves its quizzes (L57, L58). A bank the course folder keeps (`canvas_sync --pull-banks`, `<bank>.bank.xml`) is sent by an update the same way, from the edited file (`question_bank_update.package_with`). The new bank is read back by exporting it and comparing each question with the file, numbers as numbers and a lone wrapping `<p>` ignored (`_question_banks.differing`), before any quiz moves (#1002). A new bank is made the same way from a bank file written by hand, in a course file holding only it (`_question_banks.new_package`, #1115). Canvas adds `original_answer_ids` to each question on export, so the comparison ignores that field, and it lists a bank's questions by name, so the order is ignored too.

**Provenance:** a course, 2026-12-15: a broken dataset link in a banked coding-challenge question, fixed by hand. Local Canvas, 2026-12-16, a fake bank and a quiz drawing from it: both reads worked with a fake teacher's token, and the page route answered 422 with the question unchanged. Local Canvas, 2026-12-17: banks of 2 to 11 questions across 7 types exported and imported back (all matching but the dropped `<p>`); the imported bank's `migration_id` read the same as the original bank's export key; a second fix of the same bank under new keys made a new bank and left the earlier copies unchanged. Issue #888. Local Canvas, 2026-12-18: a 105-question fake bank exported twice gave byte-identical QTI files; imported back and exported again, every question's points read `1.0` where the original read `1` (#1002). Not yet checked on a hosted Canvas: an older one may not have the groups list (the tool then says so), and whether its imports have the QTI converter.

---

### L57 — A published Classic Quiz gives students a saved copy; the API rebuilds it only when publishing an unpublished quiz

**What Canvas does:** what a student gets from a published Classic Quiz is its stored `quiz_data`, built when the quiz is published (`Quiz#generate_quiz_data_on_publish`, run only when `workflow_state` changes to `available`). For a group drawing from a bank, it stores the bank's id. Changing the quiz's questions or groups through the API afterwards marks it as having unpublished changes (`Quiz#unpublished_changes?`, which the API doesn't return), but students keep getting the saved copy. `PUT /api/v1/courses/:cid/quizzes/:id` with `quiz[published]=true` on a quiz that's already published changes nothing (the state doesn't change). Canvas's own Save on the quiz page rebuilds it (`QuizzesController#update` calls `generate_quiz_data`), but that's a page route an access token can't reach (L56). Through the API, the only rebuild is unpublishing then publishing, and Canvas refuses to unpublish once a student has submitted (`Quiz#can_unpublish?`). `quiz[published]` sent as a form under a JSON content type is ignored: the quiz stays published with its old copy (L1).

**Why it matters:** a tool that changes a published quiz's questions or groups (say, moving a group to another bank) hasn't changed what students get until the quiz is rebuilt. For a quiz no student has taken, the tool can unpublish and publish it. For a quiz students have taken, the instructor has to open it in Canvas and click Save. Until then, its group still draws from the bank stored in the saved copy, so that bank mustn't be deleted.

**How the toolkit handles it:** `question_bank_find --replace-with` steers a bank fix to the bank itself, which needs no rebuild (L56). `question_bank_update` moves quizzes to a corrected bank. It unpublishes and publishes each quiz no student has taken, checking Canvas's answer to each step, because the API doesn't report unpublished changes. It names each taken quiz the instructor must save in Canvas before the old bank may be deleted. If the quiz can't be read back as published, it says first that the quiz may be unpublished. A quiz moved twice before being saved still draws from the bank before both moves, so each old bank stays until its quizzes are saved (#888). An update from a quiz's questions file does the same after its questions land (`_quiz_rebuild.py`, shared): it rebuilds a quiz no student has taken, and names one students have taken to save in Canvas (#996). So does `canvas_quiz_questions --update` (#905). The unpublish and publish are form-encoded (L1).

**Provenance:** local Canvas, 2026-12-17, a fake quiz drawing from a fake bank: after moving its group to another bank through the API, its saved copy still drew from the old bank, and `quiz[published]=true` left it unchanged. Read in Canvas's source: `Quiz#generate_quiz_data_on_publish`, `Api::V1::Quiz#update_api_quiz`, `QuizzesController#update`, `Quiz#can_unpublish?`. Issue #888. Local Canvas, 2026-12-18 (#996): an unpublish sent under a JSON content type left a published fake quiz unchanged; sent form-encoded, the quiz was rebuilt and its `quiz_data` held the edited question.

---

### L58 — The API's position for a Classic Quiz question isn't where the question is

**What Canvas does:** `GET /api/v1/courses/:cid/quizzes/:qid/questions` lists the quiz's questions in their real order (by position, then id), but each one's `position` field is copied from the question's saved data (`Api::V1::QuizQuestion#question_json` writes every `question_data` field over the stored row). That saved value is empty for a question made through the API, and a reorder never updates it (`QuizQuestion.update_all_positions!` writes only the stored row). A group's `position` is its own, and right. `POST /quizzes/:id/reorder` numbers the items it's given 1, 2, 3… and leaves the rest alone (`Quizzes::QuizSortables#reorder!`), and it takes any question it's given out of its group. Canvas's own export of the quiz (`select[quizzes][]=<id>`) lists the quiz's top-level questions and groups in the order students get them, under `<section ident="root_section">` in `non_cc_assessments/*.xml.qti`.

**Why it matters:** a tool that sorts a quiz's items by the API's `position` to put a group back in its place can move the quiz's questions instead: an empty position sorts last, and a stale one sorts wrong. Canvas then shows the quiz in that order.

**How the toolkit handles it:** `question_bank_update.py` reads the order from Canvas's export of the quiz, matching its questions to the list's order and its groups to their positions, and stops if the names don't agree. It sends only top-level items to the reorder, then reads the groups back to check each sits where it should (#888).

**Provenance:** local Canvas, 2026-12-17: a fake quiz with questions q1, q2, q3 and groups A, B between them read `position: null` for every question while Canvas held 1, 3 and 5, before and after a reorder; its export listed q1, A, q2, B, q3, and moving both groups kept that order. Read in Canvas's source: `Api::V1::QuizQuestion#question_json`, `QuizQuestion.update_all_positions!`, `Quizzes::QuizSortables`, `CC::Qti::QtiGenerator`. Issue #888.

---

### L59 — A Classic Quiz group always draws at random, in a random order

**What Canvas does:** a question group in a Classic Quiz picks its questions at random every attempt, and the questions it picks come out in a random order. A group drawing from a bank picks with `ORDER BY RANDOM() LIMIT n`, then shuffles what it picked (`AssessmentQuestionBank#select_for_submission`); a group holding its own questions shuffles them and takes the first n (`QuizQuestionBuilder::GroupPool#draw`). There's no setting for a sequential draw, and Classic Quizzes have no "shuffle questions" setting at all: `quiz[shuffle_answers]` shuffles each question's answers only, never the questions, and skips true/false, matching and fill-in-multiple-blanks; a matching question's right-hand side is always shuffled. What the API can set on a group: `quiz_groups[][pick_count]`, `quiz_groups[][question_points]`, and `quiz_groups[][assessment_question_bank_id]`, which only a create takes; an update drops it (L56). A group's place in the quiz is fixed (`POST /quizzes/:id/reorder` with `order[][type]=group`), as is every question placed in the quiz itself. A bank never hands out a question already placed in the quiz itself, and a `pick_count` larger than the bank repeats questions.

**Why it matters:** "make the bank's questions sequential" can't be done with a group. The only fixed order is questions placed in the quiz itself, in order (`question[position]` on create), which are the quiz's own copies: a later fix to the bank doesn't reach them.

**How the toolkit handles it:** nothing sets a draw order. `question_bank_update` keeps each group's `pick_count` and points as it moves the group to a corrected bank (#888).

**Provenance:** read in Canvas's source on a local Canvas, 2026-12-17: `assessment_question_bank.rb` (`select_for_submission`), `quiz_question_builder.rb` and `quiz_question_builder/group_pool.rb`, `quiz_groups_controller.rb` (create versus update params), `quizzes_api_controller.rb`; no `shuffle_questions` anywhere in Classic Quizzes. Checked with Canvas's own code: building a fake quiz's questions five times (a group picking 2 of a 3-question bank, then a question placed in the quiz) gave [55, 54], [55, 56], [56, 54], [54, 56], [54, 56] for the group, with the placed question last every time.

---

---

### L60 — A question bank's question list gives its next page as a bare path

**What Canvas does:** `GET /api/v1/question_banks/:id/questions` builds its `Link` header from `api_v1_question_bank_questions_path` (`AssessmentQuestionBanksController#questions`), a path, not a full address: `</api/v1/question_banks/14/questions?page=2&per_page=100>; rel="next"`. Canvas's other lists (`/courses/:id/quizzes` and the rest) give full addresses.

**Why it matters:** a tool that follows `rel="next"` as it comes asks `requests` for `/api/v1/...` and gets `MissingSchema` on page 2. That means any bank with more questions than one page holds (over 100 at `per_page=100`). A small bank never shows it.

**How the toolkit handles it:** `question_bank_find._get_all` (also used by `question_bank_update`) resolves the next link against the page it came from (`urljoin`). Any new reader of these lists should do the same.

**Provenance:** a real course on 2.42.29, where every run of `question_bank_find` failed with `MissingSchema` (#934). On a local Canvas, 2026-12-17, `per_page=1` on a bank's questions gave a path-only `Link` header, while `/courses/:id/quizzes` gave full addresses. Read in Canvas's source: `assessment_question_banks_controller.rb` (`api_v1_question_bank_questions_path`), `Api.paginate` / `build_links_hash`.

---

### L61 — Choosing a course's grading scheme: a 200 that may change nothing, and 0 is Canvas's default

**What Canvas does:** `PUT /api/v1/courses/:id` with `course[grading_standard_id]` answers 200 in every case below, and the course's `grading_standard_id` can stay as it was:
- **An id this course can't use** (not in `GradingStandard.for(@course)`) is ignored.
- **The account setting `restrict_grading_scheme_editing_to_admins`** removes both `grading_standard_id` and `grading_standard_enabled` from a teacher's request.
- **A course on Canvas's own default scheme** reads `grading_standard_id: 0` (`Course#grading_standard_enabled=` sets `||= 0`). Sending null alone doesn't clear it, because Canvas sees no change to make.
  - To clear: send null with `grading_standard_enabled: false`.
  - To choose the default: send null with `grading_standard_enabled: true`.

**Why it matters:** an update that trusts the 200 records a scheme Canvas doesn't have, and the instructor finds out when grades display wrong.

**How the toolkit handles it:** `canvas_sync._push_course_scheme` sends the right pair for null and 0 and reads the course back. A mismatch is "not done", and a failed read-back is "unsure" (#949). `grading_scheme_setup` also reads the course back, from Canvas rather than the course folder.

**Provenance:**
- **On a local Canvas** (fake course 29, 2026-12-17): id 99999 answered 200 and the course kept no scheme; null, 0 and 4 each read back as sent with the pairs above.
- **From Canvas's source:** the admin-only setting and the `||= 0` behaviour (`courses_controller.rb#update`, `Course#grading_standard_enabled=`). The admin-only setting was not tested.


### L62 — Module settings: three more 200s that change nothing, and one that clears

**What Canvas does:** `PUT /api/v1/courses/:id/modules/:mid` and `…/items/:iid` answer 200 in each case below, and the setting isn't what was sent:
- **A prerequisite on a module that isn't earlier** is dropped (`ContextModule#validate_prerequisites` keeps only lower positions).
- **`module[requirement_count]`** ("complete one" is 1, "complete all" is null) is read only when `requirement_count_api_enabled?`, which is `horizon_course?`. In an ordinary course the API can't switch a module between "complete all" and "complete one"; only Canvas's own module settings page can.
- **A graded requirement (`must_submit`, `min_score`, `min_percentage`) on an ungraded item** (a page, a link, a text header) is dropped by `validate_completion_requirements`. The item's earlier requirement is cleared too, so a page set to `must_view` ends with none.
- **`min_score` without a score** is dropped.
- **An unknown type** is the one case refused: 400 "Invalid completion requirement type".

**Why it matters:** a tool that trusts the 200 reports a prerequisite chain or a requirement students don't have. The graded-requirement case also removes a requirement that was there.

**How the toolkit handles it:** an update sends a module's settings from its `_module.json` (#956). It doesn't send a later module as a prerequisite, a graded requirement on an item Canvas doesn't show as graded (no `points_possible` in the item's `content_details`), or a missing score, and says why ("Not tried"). It reads the module back, so "complete one" is reported as "Not done". `module_settings_sync` claimed a requirement-mode fix it couldn't make (#958).

**Provenance:**
- **On a local Canvas** (fake course 29, 2026-12-17): each case above, with `must_view`, `must_mark_done`, `must_contribute`, `min_score` and `min_percentage` kept as sent, clearing a requirement by blanking the whole object (L16), and clearing prerequisites with a blank `module[prerequisite_module_ids]`.
- **From Canvas's source:** `context_modules_api_controller.rb#update`, `Course#requirement_count_api_enabled?`, and `ContextModule#validate_prerequisites` and `#validate_completion_requirements`.

### L63 — A course end date is kept only when the course limits students to its dates

**What Canvas does:** `PUT /api/v1/courses/:id` with `course[start_at]`, `course[end_at]` and `course[restrict_enrollments_to_course_dates]=false`, from a teacher token, answered 200. The start date was kept, and `end_at` came back `null`, clearing an end date the course already had. The same PUT with `restrict_enrollments_to_course_dates=true` kept both.

**Why it matters:** the account setting `prevent_course_availability_editing_by_teachers` also makes Canvas answer 200 and keep nothing. The account setting keeps the old end date; this clears it. When only the end date is dropped and cleared, the Teacher role can set dates, and the fix is the course's own setting, not a Canvas admin.

**How the toolkit handles it:** `canvas_sync`'s `_push_course_dates` reads the dates back. When only `end_at` wasn't kept, Canvas now has none, and the course doesn't limit students to its dates, it says to set `restrict_enrollments_to_course_dates` to true in `_course.json`. Any other date not kept still points to the account setting. After the send it records what Canvas now holds for each field it sent, so the cleared end date isn't later called a change made in Canvas (#992).

**Provenance:** on a local Canvas (fake course 29, 2026-12-18), two updates of `_course.json` through `canvas_sync`, read back with `GET /courses/29`. Issue #992.

### L64 — A Classic Quiz answer's fields come back under other names than Canvas reads

**What Canvas does:** `GET /api/v1/courses/:cid/quizzes/:qid/questions` returns each answer's fields as `text`, `html`, `weight`, `comments`, `comments_html`; a matching answer's as `left`, `right`, `left_html`; a numerical answer's as `exact`, `margin`, `approximate`, `precision`, `start`, `end`. Creating or updating a question (`POST`/`PUT …/questions[/:id]`) reads them through `app/models/quizzes/quiz_question/answer_parsers/*.rb`:
- **`answer_text` or `text`**, `answer_html` or `html`, **`answer_weight` or `weight`** (a multiple-dropdowns answer: `answer_weight` only).
- **Feedback: `answer_comment` or `comments`, `answer_comment_html` or `comments_html`.** The plural `answer_comments` that Canvas's API docs give is ignored, so the answer is saved with no feedback and the request still succeeds.
- **Matching: `answer_match_left`, `answer_match_right`, `answer_match_left_html` only.** `left` and `right` are ignored.
- **Numerical: `answer_exact`, `answer_error_margin`, `answer_approximate`, `answer_precision`, `answer_range_start`, `answer_range_end` only.** `numerical_answer_type` and `blank_id` keep their names.
- **An answer's `id` is kept** when it's sent with the answer; Canvas reads `id` or `answer_id`. So is a matching answer's `match_id`.
- **A matching question:** its answers hold no weight (`answer_weight` is dropped), each answer's `text` is a copy of its left side, and its `matches` list is rebuilt on every update, with new ids for the distractors (`matching_answer_incorrect_matches`).

**Why it matters:** a tool that sends an answer the way Canvas returned it, or the way the docs spell its feedback, loses the feedback, the matching pairs or the numeric answer without an error.

**How the toolkit handles it:** a questions file uses the names Canvas reads (`_quiz_questions.py`), and an update sends those. Its read-back doesn't compare `matches`, or a field Canvas doesn't hold for that question. `canvas_quiz_questions` sends `answer_comment` and `answer_comment_html`, and reads either spelling from a file (#999). Files written by 2.42.51 use the plural and the returned numeric names; they're read as aliases (#996).

**Provenance:** on a local Canvas (fake course 29, 2026-12-18), an answer sent with `answer_comments` read back with empty `comments`; sent with `answer_comment`, it read back. The parsers were read in that Canvas's source: `multiple_choice.rb`, `matching.rb`, `numerical.rb`, `fill_in_multiple_blanks.rb`, `multiple_dropdowns.rb`, `missing_word.rb`, `essay.rb`. Issues #996, #999.

### L65 — An assignment update with a due date assigns the work to everyone, even when the date is unchanged

**What Canvas does:** `PUT /api/v1/courses/:cid/assignments/:aid` with a non-blank `assignment[due_at]`, on an assignment assigned only to the students in its Assign-to cards (`only_visible_to_overrides: true`), turns that setting off unless the same update sends `only_visible_to_overrides: true` too. It does so even when the due date sent is the one Canvas already has. The update answers 200. An update with no due date, or a blank one, leaves the setting alone. A Classic Quiz update (`PUT …/quizzes/:id`) keeps it only when the quiz itself holds the setting too (L67).

**Why it matters:** a quiz or assignment assigned to no one, with no Assign-to cards, is assigned to every student after an update that changed only its description, because the update sends the dates the file holds, unchanged.

**How the toolkit handles it:** `canvas_sync`'s `_put_assignment` (used for an assignment, a Classic Quiz's dates and a New Quiz's dates) reads the assignment first whenever it sends dates. When the setting is on, it sends `only_visible_to_overrides: true` with the update, as a JSON boolean, and reads it back; if Canvas then shows it off, the file is reported Not done, and if the read-back fails, Unsure. If Canvas can't be read first, nothing is sent (Not tried). A New Quiz's settings update (`PATCH /api/quiz/v1/…`) also carries its dates, so when it was assigned only to its Assign-to cards it is read back after that update too.

**Provenance:** observed 2026-12-23 on a live Master course with no students. 17 Classic Quiz reserve versions had been set with `quiz_assign_to.py --clear --apply` (read back: `only_visible_to_overrides` true, no overrides). `canvas_sync.py --update` then sent 22 quiz files whose only change was the description. After a refresh, `assign_to_report.py` showed the 15 reserves with dates as assigned to everyone, no overrides; the 2 whose dates were all null stayed hidden. Cause, from Canvas's source (`instructure/canvas-lms`, `lib/api/v1/assignment.rb`, `update_api_assignment` → `handle_only_visible_to_overrides!`, read 2026-12-23 at commit `2c4207c`): it returns early unless `params["due_at"].present?` and the flag is on; then `visibility_unchanged = params["only_visible_to_overrides"] == assignment.only_visible_to_overrides`, and `should_reset = !visibility_unchanged || (!dates_unchanged && !param_only_visible)`. A missing parameter is `nil`, never equal to `true`, so the flag is reset whatever the dates. The form-encoded string `"true"` doesn't equal `true` either, so the setting must go as a JSON boolean. `lib/api/v1/quiz.rb` (`update_api_quiz`) has no such reset. Confirmed live on 2026-12-23, on the same course: one reserve assigned only to its Assign-to cards, with no overrides, was updated with only an invisible description change (a trailing space). The update reported OK, and `assign_to_report.py` afterwards still showed it assigned only to the students in its overrides.

### L66 — A module item's position is Canvas's own number, not its place in the module

**What Canvas does:** `module_item[position]` (on create and update) and the `position` it returns are described as 1-based, but removing an item can leave a gap in the numbers and nothing closes it: four items can read 1, 3, 5, 6. Sending `position` puts the item at that number and shifts the ones between.

**Why it matters:** in a module with gaps, "put it third" sent as `3` can land it second, and Canvas answers 200.

**How the toolkit handles it:** `module_item_move.py` and `canvas_shell_create.py` count places in the order Canvas lists the items, send the number of the item now in that place (for the end of another module, the last number plus one), and read the module back to compare the order (#1114).

**Provenance:** local Canvas, 2026-12-29, in a transaction that was undone: six text headers, two deleted, then moved and inserted. Source: `gems/acts_as_list/lib/active_record/acts/list.rb`, `insert_at`.

### L67 — Classic Quiz question groups: a delete takes its questions, and republishing a quiz can assign it to everyone

**What Canvas does:**
- `PUT …/quizzes/:id/questions/:id` with `question[quiz_group_id]` moves a question into that group and keeps its id. With a null group it changes nothing: a question can't be taken out this way.
- `DELETE …/quizzes/:id/groups/:id` answers 204 and deletes every question in the group.
- A group made without a `pick_count` picks 0. A new group goes at the end of the quiz.
- Any save of a quiz, even one that changes only its title, or renaming or publishing its module item (moving it doesn't), copies its own `only_visible_to_overrides` over its assignment's (`Quiz#update_assignment`). A quiz limited to its Assign-to cards on the assignment alone (quiz `false`, assignment `true`) is assigned to everyone by it. Set on the quiz, or in Assign To, both hold it and it stays.

**Why it matters:** removing a group from a quiz can lose questions the instructor kept, and getting students a changed question can show a hidden quiz to the whole course.

**How the toolkit handles it:** an update from the questions file moves questions first, reads the quiz again, and removes a group only when none of the file's questions is still in it (#1115). `_quiz_rebuild` reads the assignment first and sends the limit with the unpublish when only the assignment has it; if the assignment can't be read, the quiz isn't republished and the next update tries again. An ordinary update reads it first too and sends the setting with the quiz (`canvas_sync`; `blueprint_sync` and `course_mirror` through `_assign_to_limit.py`, for assignments as well, L65); if Canvas can't be read, that item isn't sent, nor published in its module. `canvas_api_tool`'s module item change sets the limit on the quiz first, and `assign_to_dates` sends it with an assignment's dates (as JSON, L65).

**Provenance:** local Canvas, 2026-12-29, fake quizzes with file upload questions, hidden three ways, each with and without a due date. Source: `quiz_questions_controller.rb` (`update`), `quiz_group.rb`, `quiz.rb`.

### L68 — A token can read its own expiry date

**What Canvas does:** `GET /api/v1/users/self/user_generated_tokens` lists the user's tokens, each with `expires_at` (null when it never expires) and `visible_token`, its first 5 characters and `...`. Nothing says which one made the request.

**Why it matters:** a token that expires stops work partway, and until then Canvas gives no sign.

**How the toolkit handles it:** `cb_secure_token.token_expiry` finds the saved token in the list by those first characters. No match, or more than one, and nothing is said. `update_reminder --session-start` warns within a week.

**Provenance:** local Canvas and a hosted one, 2026-12-29. Source: `access_token.rb` (`visible_token`), `lib/api/v1/token.rb`.

### L69 — A course copy of chosen items updates them in place, but leaves some changes behind

**What Canvas does:** `POST /courses/:id/content_migrations` with `course_copy_importer`, a `source_course_id` and `select` (`{"quizzes": [ids], "pages": [page ids], …}`) copies only those items.

- An item an earlier copy brought is updated in place and keeps its id. Copying again adds nothing. An item with the same title that no copy brought gets a second copy.
- Links are rewritten to the target's items, even to items not chosen, and linked files come along. Course settings and the syllabus aren't touched.
- `GET …/content_migrations/:id/asset_id_mapping` lists every item this pair of courses shares, from this copy and earlier ones: the source's id, then the target's. It holds after a rename.
- A new item isn't put in a module, and can land in a new "Imported Assignments" group.
- Not carried over: a question taken out of the source's quiz, a cleared date, unpublishing. After the old question is deleted in the target, copying the quiz again sets its points and question count right, also for students.

**Why it matters:** it's the only API that brings a Classic Quiz's questions and groups to another course as they are.

**How the toolkit handles it:** `blueprint_copy.py` finds each item's copy in the mapping, copies, sets what was left behind, and compares every item with the Master's (#1122).

**Provenance:** local Canvas, 2026-12-29, fake courses. Not checked with New Quizzes.

### L70 — Any copy assigns hidden work to everyone, and so does the Blueprint's update of a Course Section

**What Canvas does:** an item assigned to no one, or only through its Assign-to cards (`only_visible_to_overrides`), arrives assigned to everyone: in a course copy, and the first time a Blueprint updates a Course Section, though it stays hidden in the Blueprint. Assign-to cards aren't copied. Hidden by hand in the target, it stays hidden through later copies and updates, also when its dates or publishing change. An unpublished item arrives unpublished. For a page or an ungraded discussion only `GET …/date_details` says it's hidden: lists leave it out. A module assigned to some students shows them the hidden work in it: `date_details` lists the module's cards too (`context_module_id`). Canvas's lists mark an item that came from the Blueprint (`is_master_course_child_content`); reading one quiz doesn't. An item the Blueprint locks can still be assigned to no one in a Course Section.

**Why it matters:** a reserve quiz or a make-up exam shows to a whole Course Section.

**How the toolkit handles it:** `blueprint_copy.py` hides each such item again right after the copy, and names them before the Course Sections are updated, with the safe order: unpublished in the Blueprint (`blueprint_publish.py`), update, hide in each Course Section (`blueprint_section_hide.py`), publish, update again. `blueprint_sync.py --update` and `blueprint_copy.py` don't publish an item that's unpublished and hidden in the Blueprint (#1128). `canvas_sync --migrate-from` copies a whole course and doesn't do this.

**Provenance:** local Canvas, 2026-12-29: assignments and Classic Quizzes in a Blueprint and one Course Section; pages and discussions in a course copy only; module cards and locked items, 2026-12-30.

### L71 — Updating from the Blueprint deletes a Course Section's Assign-to cards when the item's dates are locked

**What Canvas does:** when an item's due dates or availability dates are locked in the Blueprint, and an update brings a change to that item (an edit, or the lock itself), Canvas deletes every Assign-to card on it in the Course Section: a retake's, and a student's accommodation. It answers `completed` and names nothing. The item stays published, and stays assigned to no one if it was. Unlocked, or with only its content or points locked, the cards stay, and so does its published state, also when it's unpublished, or assigned to everyone, in the Blueprint. An update that brings no change to the item leaves the cards. A quiz in either course's list says what's locked: `master_course_restrictions`.

Two more, for changing a card: a `PUT` clears every date that isn't sent along, and its answer can still list a student it just took off. For a Classic Quiz a student has started but not submitted, the assignment says `has_submitted_submissions: false` and `unpublishable: true`: only the quiz's own `unpublishable` and `GET …/quizzes/:id/submissions` (`untaken`) show it.

Canvas remembers for 5 minutes which quizzes a student can see, so a card added or removed can take that long to work: the student can still start a quiz taken back. `GET …/quizzes` as a student can stay out of date longer, until some quiz in the course is changed (a save that changes nothing doesn't count).

**Why it matters:** a student silently loses a retake, or their later due date.

**How the toolkit handles it:** `blueprint_section_assign.py` warns before giving a retake whose dates are locked, sends a card's dates each time, and never takes back a quiz a student has started (#1132). The tools for accommodations don't check for it.

**Provenance:** local Canvas, 2026-12-30, Classic Quizzes in a Blueprint and one Course Section, and Canvas's own `assignment_importer.rb`.

---

### L72 — A Classic Quiz's attempts come newest first, and its question list leaves out drawn questions

**What Canvas does:** in `GET /courses/:id/assignments/:aid/submissions?include[]=submission_history`, a Classic Quiz's `submission_history` lists attempt 2, then attempt 1. Each entry's `id` is the quiz submission's id, not the submission's, and the top level has no `submission_data`. `GET /courses/:id/quizzes/:qid/questions` lists only the quiz's own questions: a quiz that draws from a bank gives `[]`. With `quiz_submission_id` and `quiz_submission_attempt` it lists the questions that attempt got, with the ids `submission_data` uses.

**Why it matters:** taking the last entry reads a student's oldest answers, so a retake is graded on the first try. A drawn question shows as "Question 1" with no text.

**How the toolkit handles it:** `grader_fetch.newest_quiz_attempt` picks by attempt number, and `fetch_quiz_questions(drawn_for=…)` reads the drawn questions (#934).

**Provenance:** local Canvas, 2026-12-30, a quiz drawing 2 of a bank's 105 questions, taken twice by one fake student and once by another.

---

### L73 — A course's own dates close nothing unless it limits students to them

**What Canvas does:** which dates let students take part comes from one place: the section's, when it has `restrict_enrollments_to_section_dates`; else the course's, when it has `restrict_enrollments_to_course_dates`; else the term's (`EnrollmentDateBuilder#build`). `GET /api/v1/courses/:id` still returns `start_at` and `end_at` when they limit no one. The term comes with `include[]=term`. A term can hold other dates for students, which only account admins can read.

**Why it matters:** "when does my course close?" answered from `end_at` alone can be wrong, or "never" for a course that follows its term. Work whose Until is none closes then.

**How the toolkit handles it:** `course_dates.py` says the date, time, time zone and where it comes from; `assign_to_report.py` adds it when an Until is none (#932).

**Provenance:** read in Canvas's source on a local Canvas, 2026-12-30: `lib/canvas/builders/enrollment_date_builder.rb`.

---

### L74 — Removing a module with its own Assign to gives its work to everyone

**What Canvas does:** a module can have its own Assign to (`GET` or `PUT /api/v1/courses/:cid/modules/:id/assignment_overrides`), which limits the work in it without changing each item: the assignment reads `only_visible_to_overrides: false` and `visible_to_everyone: false`. `DELETE /api/v1/courses/:cid/modules/:id` removes the module, keeps the work, and takes that limit away, so every student gets the work. Other modules lose it as a prerequisite. Deleting an assignment's last override leaves `only_visible_to_overrides: true`: it's assigned to no one.

**Why it matters:** removing an old module can show hidden work to a whole class.

**How the toolkit handles it:** `module_remove.py` refuses a module with its own Assign to (#1031). `assign_to_student_cards.py` says when work will be assigned to no one (#991).

**Provenance:** local Canvas, 2026-12-30, fake course: an assignment in a module assigned to one fake student was visible to that student only; after the module was deleted, both students saw it.

---

### L75 — Switching how a group assignment is graded keeps the grades already given

**What Canvas does:** on an assignment with a group set, `grade_group_students_individually` decides whom a grade reaches. While it's `false`, a grade (and its rubric marks) sent for one member is given to the whole group, except a member who is excused; Canvas may finish the others a little later. `PUT /api/v1/courses/:cid/assignments/:id` can switch it either way, for every group on the assignment. Grades already given stay as they are both ways: after switching back, members can still hold different grades until the next one is sent.

**Why it matters:** a correction for one student can quietly change four others, and switching back doesn't bring the group to one grade again.

**How the toolkit handles it:** `grader_correct.py` stops and offers both choices: the whole group, or switch and correct one student; then it reads every grade back (#953). `grader_push.py` refuses a member's own grade on a shared group grade (#677).

**Provenance:** local Canvas, 2026-12-30, fake group of two, switched on and off with grades in place, and once with an excused member.

---

## References

Full provenance per fact in the frontmatter's `provenance.sources` — each lesson cites its discovery issue, the production incident (if any), and the defending tool.

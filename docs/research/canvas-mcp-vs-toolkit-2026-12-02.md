# Instructure's Canvas MCP compared with canvas-toolbox

**Date:** 2026-12-02
**Research Context:** A side-by-side, from primary sources only, of Instructure's official Canvas MCP server (as described by its public setup guide and tool catalog) and this toolkit (v2.21.31): what each can read and change in Canvas, how each signs in, how each guards a change, how each handles student data, and what neither source answers. Facts only; the decision is being made elsewhere.

**How to read the citations.** Short keys are defined in [Sources](#sources). `T:749` means line 749 of the MCP tool catalog; `C:` paths are Canvas source files read in a local open-source Canvas container (late-November 2026 build); bare `lib/…` paths are this repo. **Inference** marks anything reasoned rather than read. **Tested 2026-12-02** marks results from a hands-on test against that local Canvas, not re-run for this document.

---

## Summary

- **They overlap on course content and dates, and nowhere else.** The MCP catalog lists 141 tools (61 read-only, 80 that change Canvas) [T, counted from each tool's `readOnly` flag]. None of them writes a grade, a submission comment or a posting policy. None touches Blueprint courses, and none calls GraphQL. Its three submission tools only read [T:725, T:797, T:973]. The scope list has no write to any submissions URL [S:39, S:72, S:77]. The toolkit's main work is the part the MCP leaves out: grades and comments (7 grade/comment writers plus a posting-policy tool), Blueprint and Course Section copies, and a course folder that holds the course's source of truth [`agent-packages/grading/manifest.yaml`; `lib/tools/canvas_sync.py:7-9`].
- **They sign in differently.** The MCP uses OAuth through a developer key that a root-account admin creates. Each user signs in, and the AI client holds the result [KS:22, CC:363]. The toolkit uses a personal access token that the instructor pastes into a password popup. It is saved to `~/.canvas/config`, and the AI is blocked from reading that file [`lib/tools/cb_enter_token.py:2-18`; `lib/tools/grade_guardian.py:387-399`]. Canvas's OAuth page says apps used by many people "MUST use OAuth". It also says asking another user to make a token and enter it into your app breaks API policy [D-OAUTH]. *Whether that applies to a local tool each instructor runs with their own token is an open question.*
- **A key with enforced scopes cannot reach GraphQL**, the route the toolkit uses for posting policy, posting grades and submitting on a student's behalf. That includes the key the MCP guide tells admins to make (Enforce Scopes on) [KS:24]. A scope for `/api/graphql` is not a valid scope at all [C:lib/token_scopes.rb:169-184; C:app/models/developer_key.rb:734-741]. Even if it were, a scoped token may reach only the root `Query` type, so no mutations [C:lib/authentication_methods.rb:135-142].
- **Neither can be limited to one course by Canvas.** A scope like `url:GET|/api/v1/courses/:course_id/…` matches any course id [C:app/models/access_token.rb:361]. The toolkit adds its own check that refuses a write to a course this course folder's `.env` doesn't declare [`lib/tools/canvas_course_guard.py:83-122`]. Nothing in the MCP sources describes such a limit, and several MCP tools work across courses by design [T:181, T:157].
- **The MCP's guard on a change is a flag. The toolkit's is a sequence.** The MCP marks tools that change Canvas "so AI assistants can ask for confirmation first" [P1], and some descriptions warn "not idempotent" [T:245, T:277, T:309]. The toolkit adds a Preview by default, a Permission prompt (Claude Code only), a course check, a Read back after no answer, and logs kept in the course folder.
- **Student names reach the AI through the MCP by design.** Its tools find students by name and return names, emails and contact details [T:541, T:1021, T:741]. The toolkit de-identifies submissions before the AI sees them and blocks the AI from reading name-bearing local-only files. That protection is built and enforced locally, and part of it holds only in Claude Code.

---

## Comparison table

| Dimension | Instructure Canvas MCP | canvas-toolbox |
|---|---|---|
| Where it runs | Hosted by Instructure: `https://<tenant>.maple.<region>.core.inseng.io/mcp`, 7 regions [ST:6-14, ST:100-111] | Local Python tools run from the course folder via `uv run` [AGENTS.md "Always run via `uv run`"] |
| Which Canvas | Only `*.instructure.com` / `*.beta.instructure.com` [ST:46] | Any `CANVAS_BASE_URL` [`lib/tools/canvas_sync.py:79-82`] |
| Read | 61 read tools across 19 areas [T] | Full course mirror plus submissions, gradebook, rubrics, quiz responses, engagement [`agent-packages/*/manifest.yaml`, effect `read`] |
| Change content | Pages, assignments, modules, discussions, New Quiz edits, rubrics, groups, sections [T] | Pages, assignments, discussions, quizzes (Classic and New), modules, syllabus, files, outcomes, rubrics, grading schemes [`lib/tools/canvas_sync.py:34-39, 826-836`; manifests] |
| Grades / comments / posting | **None** (0 write tools; no submissions write scope) [T, S] | Yes: 7 grade/comment writers + `grader_post_policy` (GraphQL) [`agent-packages/grading/manifest.yaml`] |
| Blueprint | None [T:845 "Do not use this tool to list blueprints"] | `blueprint_sync`, `course_mirror`, Blueprint checks [`lib/tools/blueprint_sync.py:2-30`] |
| Messaging | Inbox (10 tools) and announcements (4) [T] | None found (no `conversations` calls in `lib/tools/`, by grep) |
| Enrollments / sections | Create enrollments, bulk enroll (admin), create/update/delete sections [T:197, T:157] | Reads enrollments only [`lib/tools/peer_review_assign.py:358`] |
| GraphQL | None [T; S has no graphql scope] | 3 tools [`lib/tools/grader_post_policy.py:126,147`; `lib/tools/submit_on_behalf.py:321`] |
| Sign-in | OAuth via admin-created developer key, public (PKCE) or private client [KS:22-25, F:39-43] | Personal access token in `~/.canvas/config`, owner-only [`lib/tools/cb_enter_token.py:2-18, 77`] |
| AI sees credential? | Guide says never paste tokens; client holds them [CI:40, CC:363] (*inference* that the model never sees them) | Blocked by hook for Read and shell, Claude Code only [`lib/tools/grade_guardian.py:387-403`] |
| Preview | None described (no "preview"/"dry run"/"confirm" in any description) [T, keyword search] | Default on most writers; Write flag needed [glossary "Preview"; `lib/tools/grader_post_policy.py:30`] |
| Permission prompt | Change tools "flagged"; asking is up to the client [P1] | Claude Code hook asks for every write run of 34 tools; chat yes elsewhere [`lib/tools/grade_guardian.py:1067-1096`; AGENTS.md:188-196] |
| No answer / retry | Not described; descriptions warn some creates aren't idempotent [T:245] | Updates retried; creates never re-sent unless certainly unsent; else Unsure + Read back [`lib/tools/_canvas_retry.py:1-31`] |
| One course | Not limited; scopes match any course [C:access_token.rb:361] | Writes refused outside the course folder's courses [`lib/tools/canvas_course_guard.py:102-122`] |
| Audit trail | Not described in the sources; Canvas page views record the developer key [C:app/controllers/application_controller.rb:2103] | `.canvas/push_log.md`, `.push_log.md` per assignment, `blueprint_log.md` [`lib/tools/canvas_sync.py:86-107`; `lib/tools/grader_push.py:57-63`] |
| Student data to AI | Names, emails, contact details returned by tools [T:1021, T:741] | De-identified before the AI; local-only files blocked [`skills/ferpa-deid/SKILL.md:3,26`; AGENTS.md:61-160] |

---

## 1. What each can read and change

### Instructure Canvas MCP: tools by area

Counted from `tools.generated.json` (catalog date 2026-09-29 [T:2]). "Read/Change" is the catalog's own `readOnly` flag.

| Resource (catalog's name) | Total | Read | Change | Notes |
|---|---|---|---|---|
| module | 22 | 5 | 17 | Create/update/delete modules and items, publish all, relock, module overrides [T:1093] |
| assignment | 19 | 6 | 13 | 9 of the 13 change dates or overrides (set, shift, copy across courses [T:181], per-student [T:1045], batch [T:101]) |
| group | 15 | 4 | 11 | Groups, group sets, differentiation tags [T:5] |
| quiz | 14 | 5 | 9 | New Quiz edit/delete, questions, bulk settings; Classic: list, statistics, extension, copy question [T:685, T:749, T:189] |
| conversation | 10 | 3 | 7 | Canvas Inbox [T:1029] |
| rubric | 9 | 4 | 5 | Create/update/delete rubrics and associations [T:1125] |
| course | 8 | 7 | 1 | Only change is a course export; reads syllabus and settings [T:589, T:605] |
| discussion | 8 | 4 | 4 | |
| user | 8 | 8 | 0 | Find by name, roster with email, profile with contact details [T:541, T:1021, T:741] |
| page | 5 | 2 | 3 | Create, duplicate, update [T:309, T:1109] |
| announcement | 4 | 2 | 2 | Create/update, delete [T:301] |
| enrollment | 4 | 2 | 2 | Create course enrollments, bulk enroll (admin) [T:197, T:157] |
| section | 3 | 0 | 3 | Batch create/update/delete [T] |
| submission | 3 | 3 | 0 | Read only [T:725, T:797, T:973] |
| outcome | 3 | 3 | 0 | Results, rollups, groups [T:621] |
| account | 2 | 2 | 0 | Admin only |
| file | 2 | 1 | 1 | List and **delete**; no upload [T:829, T:389] |
| content | 1 | 0 | 1 | Migrate Classic Quiz to New Quizzes [T:997] |
| external | 1 | 0 | 1 | Create external tool [T:253] |
| **Total** | **141** | **61** | **80** | |

Areas the brief asked about that the MCP catalog **does not cover** (keyword search of every title and description):
- **Grades and submission comments:** no tool writes either; "comment" appears in no tool. The scope list's only submissions entries are GETs [S:39, S:72, S:77].
- **Posting policy / posting grades:** none.
- **Syllabus:** read only, through Get Detailed Course Information [T:589]. There is no `PUT /api/v1/courses/:id` in the scopes; the only course-level entry is `url:GET|/api/v1/courses/:id` [S:74].
- **Course settings, assignment groups:** read only [T:605, T:789].
- **New Quiz creation:** no create tool, and the scopes have no `POST /api/quiz/v1/courses/:course_id/quizzes` [S]. No Classic Quiz create/edit either.
- **File upload:** none.
- **Blueprint:** none; a template tool says not to use it for blueprints [T:845].
- **GraphQL:** none, and no GraphQL scope [S].
- **Draft submission comments:** not reachable. REST leaves drafts out (`comments_excluding_drafts_for`) [C:app/models/submission.rb:2966-2973; C:lib/api/v1/submission.rb:136,141]. GraphQL has `includeDraftComments` [C:app/graphql/types/submission_comment_filter_input_type.rb:43], but a scoped key can't reach it (section 2).

The catalog's roles are labels, not enforcement: "Availability depends on your Canvas permissions and developer-key scopes. Roles describe intended use, not access enforcement." [TT:34]. Requests run "as the person who's signed in, with their existing Canvas role" [P1; F:15, F:95].

**Catalog and scope list are not in step (inference from dates).** The tool catalog is dated 2026-09-29 [T:2]. The scope list was generated 2026-11-04 and is marked `"status": "unreviewed"` [S:3-4]. The admin page shows "Scope list awaiting Maple review. Do not use this list to create a production key." while the list is unreviewed [KS:24; `scopeManifestReady()` in `src/scopes.ts:10-17`]. The FAQ says the list "is approved for production" [F:59]. The sources contradict each other here.

### canvas-toolbox: tools by area

From the three agent-package manifests: 36 tools are `approval: always` (they change Canvas) and the rest are `approval: none` (read or local only). From `grade_guardian.CANVAS_WRITERS` (34 commands; `canvas_pages` is a shared module and `grader_push` has its own checkpoints) [`lib/tools/grade_guardian.py:1067-1096`].

| Area | Read | Change | Source |
|---|---|---|---|
| Pages, assignments, discussions, quizzes, modules | Full mirror into the course folder | `canvas_sync --update` (updates existing items), `canvas_shell_create` (creates) | `lib/tools/canvas_sync.py:34-42`; `lib/tools/canvas_shell_create.py:2-9` |
| Classic Quizzes | Yes | Questions: `canvas_quiz_questions` | `lib/tools/canvas_quiz_questions.py:4` |
| New Quizzes | Yes (`/api/quiz/v1`) | Settings and items through `canvas_sync --update` | `lib/tools/canvas_sync.py:447-451`; `skills/course-build/SKILL.md:170-174` |
| Syllabus | Yes | `PUT /courses/:id course[syllabus_body]` | `lib/tools/canvas_sync.py:770, 826-836` |
| Files | Yes | `canvas_sync --upload` | `lib/tools/canvas_sync.py:2913` |
| Course settings / dates | Yes | Course dates, read back after the write | `lib/tools/canvas_sync.py:255-265` |
| Grading scheme | Yes | `grading_scheme_setup` (read back) | `lib/tools/grading_scheme_setup.py:2-25` |
| Outcomes | Yes | `clo_catalog_import --write` | `lib/tools/clo_catalog_import.py:2-8` |
| Rubrics | Yes | `rubric_recommender --apply`, `rubric_clone_without_criterion` | course-design manifest |
| Dates and overrides (per student) | Yes | `student_late_accommodation`, `student_quiz_time_extension`, `apply_sas_accommodations`, `exempt_by_date`, `submit_on_behalf` | `agent-packages/student-support/manifest.yaml` |
| Grades and comments | Submissions, gradebook, history | `grader_push`, `grader_standing`, `grader_correct`, `grader_push_comments`, `grader_letter_comments`, `grader_audit_workflow --fix`, `grader_quiz_clear_pending` | `agent-packages/grading/manifest.yaml`; AGENTS.md:170-183 |
| Draft comments | **Not read** (no `includeDraftComments` in `lib/tools/`, by grep) | n/a | |
| Posting policy / post grades | Yes | `grader_post_policy` (GraphQL `setAssignmentPostPolicy`, `postAssignmentGrades`) | `lib/tools/grader_post_policy.py:2-40, 118-150` |
| Blueprint / multi-course | Blueprint state, unsynced changes | `blueprint_sync` writes the Blueprint course from the Master; `course_mirror` | `lib/tools/blueprint_sync.py:2-30`; `lib/tools/blueprint_presync_check.py:28` |
| Messaging / announcements | No | No (only the home-page announcements setting) | `lib/tools/blueprint_sync.py:588-590` |
| Enrollments / sections / groups | Read | Peer-review assignment only | `lib/tools/peer_review_assign.py:358`; student-support manifest |
| GraphQL | | 3 tools | `lib/tools/grader_post_policy.py:126,147`; `lib/tools/submit_on_behalf.py:300-321` |

*I found no toolkit tool that starts Canvas's own Blueprint sync to Course Sections* (grep for Blueprint migration writes found only the read tools `blueprint_presync_check` and `blueprint_exception_report`). The `course-build` skill describes updating Course Sections from the Blueprint and its pitfalls [`skills/course-build/SKILL.md:3, 175-176`].

---

## 2. Signing in

### Canvas MCP

- **Who sets it up:** an admin, "In the Canvas root account, open Account → Developer Keys … + API Key" [KS:22]. Users then follow the client instructions their admin gives them [F:91-95].
- **Key settings the guide prescribes:** Client Type Public (no secret, PKCE required) or Confidential with "Token Exchange" [KM:90-91; F:39-43]. Allowed Audiences set to the Instructure-hosted MCP URL [KS:42-48]. **Enforce Scopes: checked**, with the per-tool scope list pasted in (121 entries: 58 GET, 32 POST, 14 PUT, 14 DELETE, 2 PATCH, plus `https://sso.canvaslms.com/all-client-scopes`) [KS:24; S:6-127].
- **Where credentials live:** the private-key secret goes "in a trusted secrets manager" and only into the approved client [KS:17; F:55]. "Each user authorizes access separately; the organization does not distribute shared Canvas tokens." [CC:363]. Instructure states: "We don't store sign-in tokens or sessions." [P1]. The guide itself "never request[s] or store[s]" secrets or tokens [F:19].
- **Does the AI see the token?** The guide says not to paste tokens or add authorization headers by hand [CI:40], and the Claude Code private-key setup uses a masked secret prompt "so it is not included in command history" [CC:87]. *Inference:* in MCP's OAuth design the client program holds the token and the model does not; no MCP source states this for every client.
- **Token life:** Canvas access tokens last 1 hour, and the refresh token is not rotated [D-OAUTH]. Users "may need to sign in again after credentials expire or access is revoked" [F:95].
- **Canvas-side checks confirmed in source.** Only `S256` PKCE is supported [C:lib/canvas/oauth/pkce.rb:25]. A public client may skip the secret only on grant types that allow it [C:lib/canvas/oauth/grant_types/base_type.rb:38]. `client_type` is public or confidential [C:app/models/developer_key.rb:34-35, 96, 149-155]. The public API docs don't mention PKCE [D-OAUTH, D-ENDP].

### canvas-toolbox

- **Who sets it up:** the instructor. A popup asks for the token and checks it with Canvas. The token is saved to `~/.canvas/config` with owner-only permissions (`os.chmod(path, 0o600)`) [`lib/tools/cb_enter_token.py:2-18, 77`]. The token is "never asked for in chat" [AGENTS.md:310-318].
- **What's in the token file:** only `CANVAS_API_TOKEN` and `CANVAS_BASE_URL`. A course id there is ignored on purpose so a missing `.env` can't inherit another course [`lib/tools/_env_loader.py:64-78`].
- **Does the AI see it?** `grade_guardian` blocks Read and shell access to `~/.canvas/config`. For `.env` it blocks shell display only [`lib/tools/grade_guardian.py:387-406`]. This is a Claude Code hook. AGENTS.md describes no equivalent block for other AI tools (AGENTS.md:188-196 covers asking in chat, not reading).
- **What the token can do (inference):** a user-generated token belongs to Canvas's default developer key [C:app/models/access_token.rb:36, 50]. A key without enforced scopes allows every GraphQL type [C:lib/authentication_methods.rb:135-142]. So the token carries everything the instructor can do in Canvas, in every course they teach. **Tested 2026-12-02:** a token from a key with no scope limits could query GraphQL, including `commentsConnection(includeDraftComments: true)`.
- **Policy text.** "Applications in use by multiple users MUST use OAuth to obtain tokens." Asking "any other user to manually generate a token and enter it into your application is a violation of" Canvas's API policy [D-OAUTH]. Developer keys on Canvas Cloud "are issued by the admin of the institution" [D-OAUTH].

### What enforced scopes do to GraphQL (affects any OAuth path, MCP or toolkit)

- A scope must be one of `TokenScopes.all_scopes` [C:app/models/developer_key.rb:734-741]. Those come only from routes matching `/api/v1`, `/api/sis`, `/api/quiz/v1` or file download [C:lib/token_scopes.rb:169-184]. `/api/graphql` is routed separately [C:config/routes.rb:36], so it can't be a scope. **Tested 2026-12-02:** saving one failed with "Scopes cannot contain url:POST|/api/graphql".
- A token from a scoped key on any path without a matching scope raises `AccessTokenScopeError` [C:lib/authentication_methods.rb:116-133], answered "Insufficient scopes on access token." [C:app/controllers/application_controller.rb:2282]. **Tested 2026-12-02:** 401 on `POST /api/graphql`.
- Even past that, a scoped key may reach only the root `Query` type, "any other type is forbidden" [C:lib/authentication_methods.rb:135-142; C:app/graphql/types/application_object_type.rb:31]. *Inference:* no mutations, so the toolkit's posting-policy, post-grades and on-behalf-submission paths could not run through a scoped key.
- Scope paths replace `:segments` with `[^/]+` [C:app/models/access_token.rb:361], so no scope can name one course.
- Changing scopes affects existing tokens: removing a scope invalidates tokens issued before; adding one doesn't [D-KEYS]. **Tested 2026-12-02:** deleting a key made its token return 401 at once.

---

## 3. Guarding a change

| Guard | Canvas MCP | canvas-toolbox |
|---|---|---|
| Preview | None described in any tool description (searched "preview", "dry", "confirm": 0 hits) [T] | Most writers show what would change unless given a Write flag; e.g. `grader_post_policy` "Dry-run by default; --apply writes" [`lib/tools/grader_post_policy.py:30`]; `grader_push` retract [`lib/tools/grader_push.py:65`]; `canvas_sync --rebind/--migrate-from` [`lib/tools/canvas_sync.py:2910-2912`]. `canvas_sync --update` itself has no preview; `--status` lists changed files [`lib/tools/canvas_sync.py:2896-2897`] |
| Permission prompt | "Actions that change or delete things are flagged, so AI assistants can ask for confirmation first." [P1]. Whether the client asks is the client's choice (*inference*) | Claude Code hook asks for every write run of a `CANVAS_WRITERS` tool, in plain words [`lib/tools/grade_guardian.py:1067-1096, 1316-1350`]. Other AI tools: a plain yes in chat [AGENTS.md:192-196]. Limits stated by the hook itself: fails open on internal error; nothing prompts in bypass-permissions mode; regex "is not a semantic firewall" [`lib/tools/grade_guardian.py:42-58`] |
| Block on direct writes | Not applicable (the server is the only path) | Denies hand-written Canvas grade/comment writes in Bash, Write and Edit [`lib/tools/grade_guardian.py:13-27`] |
| Human review of AI grades | n/a (no grade writes) | `--mark-reviewed` before `--update`, voided if a comment changes; hold hidden by default [`lib/tools/grader_push.py:22-30`; `lib/tools/grader_post_policy.py:24-28`] |
| Read back after writing | Not described | Course dates, grading scheme, posting policy, on-behalf submissions read back [`lib/tools/canvas_sync.py:255-265`; `lib/tools/grading_scheme_setup.py:20-25`; `lib/tools/grader_post_policy.py:30-31`; `lib/tools/submit_on_behalf.py:308-311`] |
| No answer / retry | Not described. Descriptions flag non-idempotent creates [T:245, T:277, T:309] and "atomic" batch calls [T:101] | Updates retried up to 4 times; a create is resent only if Canvas certainly never got it, otherwise Unsure, then Read back by title after 5 s and 20 s [`lib/tools/_canvas_retry.py:1-31, 41-45`]; grade runs skip keys already logged for that assignment [`lib/tools/grader_push.py:33-35`] |
| One course | Not described. Tools copy dates between courses [T:181], link rubrics to "multiple courses" [T], list deadlines across courses [T] | Course check refuses writes to courses outside this course folder's `.env`, to enrolled published courses without `--allow-enrolled`, and to Blueprint children; a check it can't make is refused [`lib/tools/canvas_course_guard.py:1-35, 83-122`] |
| Wrong-folder guard | n/a | Refuses when opened above several course folders [`lib/tools/canvas_course_guard.py:125-132`] |
| Audit trail | Not described in the sources. Canvas records the developer key on each page view [C:app/controllers/application_controller.rb:2103; C:app/models/page_view.rb:285-289] (*inference:* MCP calls are attributable to the MCP key in Canvas page views) | `.canvas/push_log.md` per update [`lib/tools/canvas_sync.py:86-107`]; per-assignment `.push_log.md` with comment ids, used for retract [`lib/tools/grader_push.py:57-63`]; `.canvas/blueprint_log.md` [`lib/tools/blueprint_sync.py:17`]. These live in the course folder, not in Canvas |
| Test Student / inactive | n/a | Grade updates skip Test Student and inactive enrollments by default [`lib/tools/grader_push.py:38-41`] |
| Irreversible actions | Several delete tools say "irreversible" [T:357, T:389] | Deletions of New Quiz items need an opt-in setting [`skills/course-build/SKILL.md:172-173`] |

---

## 4. Student names and data reaching the AI (FERPA)

### Canvas MCP

- **Tools are built around names.** "Find Student in Course by Name … Use this to find a student ID when you only know their name" [T:541]. "Search Course Roster … Returns user profile information (name, email, avatar)" [T:1021]. "Get User Profile Information … including name, bio, avatar, and contact details" [T:741]. "Find Recipients … Returns recipient IDs, names" [T:533]. Example prompts use student first names, e.g. "exclude Jane and Marcus" [T:10].
- **Student work and results:** submissions [T:725, T:797, T:973], outcome results per student [T:621], Classic Quiz "student analysis" [T:685], and roster "per-student performance context" [T:717] all go back to the AI client.
- **What the sources say about privacy:** the guide asks contributors to redact "student records" from issue reports [RM:7; F:29]. Instructure's post asks "how does it fit with FERPA, GDPR, and your existing data policies?" without answering [P1]. Neither post makes a compliance claim [P1, P2].
- *Inference:* whatever a tool returns enters the AI vendor's context under that vendor's terms. No MCP source describes de-identification, filtering or retention on the MCP service.

### canvas-toolbox

- **Local-only files are kept from the AI (by rule, plus the Claude Code hook):** the de-id map, roster, keymaps, fetch logs, review CSVs, grader sheets and raw submissions [AGENTS.md:61-72]. A course can add its own patterns [AGENTS.md:73-81]. `grade_guardian` blocks Read and shell reads of them [`lib/tools/grade_guardian.py:29, 176-177`], and a pre-push hook blocks git pushes of them [AGENTS.md:83-89].
- **De-identified before the AI:** `grader_fetch` de-identifies submissions automatically, scrubbing display and preferred names, and prints "keys + counts ONLY" [`skills/ferpa-deid/SKILL.md:3, 26, 38-40`; `lib/tools/grader_fetch.py:38, 60, 225`].
- **Output rule:** refer to students by code; "a name never appears beside a score, a rubric criterion, a grade band, or a standing" [AGENTS.md:105-118, 153-154].
- **Honest limits (from the sources):** these are instructions plus a Claude Code hook. The hook is regex-based and fails open [`lib/tools/grade_guardian.py:45-58`]. Named working files (`_computed_grades.csv` etc.) may be read [AGENTS.md:96-103]. Three past incidents are recorded [AGENTS.md:160-164]. *Inference:* de-identified submission text still reaches the AI, and a student's own name inside free text depends on the scrubber catching it (`grader_name_leak_check` exists for that [grading manifest]).

---

## Gaps on each side

### Canvas MCP (from its catalog and scope list)
1. No grade, submission-comment or posting-policy writes; no draft comments [T; S].
2. No Blueprint tools, no syllabus or course-settings write, no assignment-group write, no New Quiz or Classic Quiz creation, no file upload [T; S:74].
3. No GraphQL, and its prescribed key (Enforce Scopes) can't be given one [KS:24; C:lib/token_scopes.rb:169-184].
4. No Preview, Read back, retry rule, one-course limit or audit trail described [T; P1].
5. Hosted Canvas only (`*.instructure.com`) [ST:46]; needs a root-account admin to create and enable the key [KS:22; F:11].
6. Scope list marked unreviewed, which contradicts the FAQ's "approved for production" [S:4; F:59; KS:24].
7. Student names, emails and contact details flow to the AI by design [T:541, T:1021, T:741].

### canvas-toolbox
1. Uses a personal token, against Canvas's OAuth guidance for multi-user apps [D-OAUTH] (*applicability open*). The token carries all the instructor's rights in every course (*inference*, section 2).
2. Protections that need a harness (Permission prompt, credential and local-only read blocks) are Claude Code only; other AI tools rely on chat and instructions [AGENTS.md:188-196; `lib/tools/grade_guardian.py:42-58`].
3. No inbox messaging, announcements, enrollment, section or group-set management (none found in `lib/tools/`, by grep).
4. `canvas_sync --update` has no Preview of its own; `--status` lists files, not the exact changes [`lib/tools/canvas_sync.py:2896-2897`].
5. Draft comments not read, though its token type could (**Tested 2026-12-02**, unscoped key).
6. Audit logs are local files in the course folder, not in Canvas [`lib/tools/canvas_sync.py:86-107`].
7. No tool found that starts Canvas's own Blueprint sync to Course Sections (grep; see section 1).

---

## Open questions (no primary source answers these)

1. **MCP server behaviour.** The server code is not in the public repo (its `apps/` holds `canvas-mcp` (the setup guide), `nutritionfacts`, `roadmap`, `site`). How does it retry after no answer, and does it de-duplicate creates? Does it log tool calls, and who can read those logs? How long does it keep anything?
2. Are the catalog's `readOnly` flags sent to clients as MCP tool annotations, and which clients actually ask before a change tool runs? [P1 says "flagged", not how]
3. What does the `https://sso.canvaslms.com/all-client-scopes` scope grant? Is `url:POST|/api/v1/oauth2/introspect` a call the MCP service makes on the user's token? [S:7, S:127]
4. Will the MCP add grade, comment or posting-policy tools? With Enforce Scopes on, the posting-policy and post-grades paths (GraphQL-only, per `lib/tools/grader_post_policy.py:39-40`) could not be added without a Canvas change (*inference*).
5. Does a locally run tool, used by each instructor with their own token, count as "your application" under Canvas's API policy [D-OAUTH]? The toolkit's sources don't address it.
6. The Canvas docs say `urn:ietf:wg:oauth:2.0:oob` is the only supported redirect for native apps [D-ENDP]. **Tested 2026-12-02:** local Canvas refused it for a new key and accepted `http://127.0.0.1:<port>/callback`. The authorize step's code accepts OOB [C:lib/canvas/oauth/provider.rb:22, 57-58], so the refusal comes from another layer that wasn't traced.
7. How does the MCP behave for a TA with limited rights, or across Course Sections linked to a Blueprint? The sources say only that Canvas permissions apply [F:15].
8. Does the MCP service see, or pass on, data beyond the tool result (for example the user's other courses through Get Session Context [T])?
9. Whether an admin can trim the scope list per tool to make a read-only MCP key, and whether the service tolerates a reduced list. P1 says "Admins decide whether AI assistants can only read information in Canvas or also make changes" but doesn't say how.

---

## Sources

**Instructure Canvas MCP setup guide**: `github.com/instructure/instructure.ai`, `apps/canvas-mcp/`, latest commit touching it `600e2ab` (2026-11-12), read with `gh api repos/instructure/instructure.ai/contents/<path>`:
- **T**: `src/help/tools.generated.json` (141 tools; catalog 2026-09-29)
- **S**: `src/scopes.generated.json` (generated 2026-11-04, status `unreviewed`)
- **F**: `src/help/faqs.json` · **CI**: `src/help/common-issues.json`
- **ST**: `src/state.ts` · **KS**: `src/admin/key-settings.ts` · **KM**: `src/admin/key-settings-model.ts`
- **TT**: `src/help/tools.ts` · **CC**: `src/clients/curated/claude-code.ts` (status validated, testedAt 2026-10-17, line 380) · **RM**: `readme.md`
- Also read: `src/scopes.ts`, `src/admin/config.ts`, `src/admin/server-details.ts`, `src/clients/curated/` listing

**Instructure Community** (the HTML pages render no body without JavaScript, so they were read through the forum's public API, `community.instructure.com/api/v2/discussions/<id>`):
- **P1**: https://community.instructure.com/en/instructure/discussion/667483/mcp-explained-how-ai-assistants-can-connect-and-work-in-your-tools (2026-10-19)
- **P2**: https://community.instructure.com/en/discussion/666665/canvas-mcp (2026-07-22; post type "pdlc-experimentation", recruiting closed)

**Canvas API docs**:
- **D-OAUTH**: https://canvas.instructure.com/doc/api/file.oauth.html
- **D-ENDP**: https://canvas.instructure.com/doc/api/file.oauth_endpoints.html
- **D-KEYS**: https://canvas.instructure.com/doc/api/file.developer_keys.html
- **D-GQL**: https://canvas.instructure.com/doc/api/file.graphql.html ("GraphQL endpoint permissions mirror permissions for the REST API"; says nothing about scoped keys)

**Canvas source (C:)**, read only in the local `canvas-web` container at `/opt/canvas` (Gemfile.lock dated 2026-11-23): `lib/authentication_methods.rb`, `app/models/access_token.rb`, `app/models/developer_key.rb`, `lib/token_scopes.rb`, `lib/canvas/oauth/pkce.rb`, `lib/canvas/oauth/provider.rb`, `lib/canvas/oauth/grant_types/base_type.rb`, `app/graphql/types/application_object_type.rb`, `app/graphql/types/submission_comment_filter_input_type.rb`, `app/models/submission.rb`, `lib/api/v1/submission.rb`, `app/controllers/application_controller.rb`, `app/models/page_view.rb`, `config/routes.rb`

**This repo** (v2.21.31): `AGENTS.md`; `agent-packages/{course-design,grading,student-support}/manifest.yaml`; `lib/tools/grade_guardian.py`, `canvas_course_guard.py`, `_canvas_retry.py`, `_env_loader.py`, `cb_enter_token.py`, `canvas_sync.py`, `grader_push.py`, `grader_post_policy.py`, `submit_on_behalf.py`, `grading_scheme_setup.py`, `blueprint_sync.py`, `blueprint_presync_check.py`, `canvas_shell_create.py`, `canvas_quiz_questions.py`, `clo_catalog_import.py`, `grader_fetch.py`, `peer_review_assign.py`; `skills/course-build/SKILL.md`, `skills/ferpa-deid/SKILL.md`; `knowledge/glossary.md`

**Hands-on test (Tested 2026-12-02)**: local open-source Canvas, late-November 2026 build; results as recorded in the session that commissioned this note, not re-run here.

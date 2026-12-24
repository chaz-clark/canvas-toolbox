---
name: canvas-toolbox-agents
description: The always-on rules for every session (FERPA, Canvas writes, one course per session, and more) and the index of operating-mode skills.
version: "0.2"
author: chaz-clark
license: MIT
metadata:
  repo: canvas-toolbox
  spec-source: Make-AI-Agents/make_AGENTS
---

# Canvas Toolbox

A Canvas LMS course-management toolkit — mirrors live Canvas courses to local files,
audits structure against an 8-framework instructional-design stack, and applies
instructor-approved changes via the Canvas REST API.

**This is**: a toolkit for managing Canvas courses as code (mirror, edit, audit,
update Canvas), an 8-framework audit engine, and a multi-course orchestration system.
Tool-agnostic (any LLM tool that reads AGENTS.md); built for BYU-Idaho but
institution-agnostic.

**This is NOT**: a Canvas replacement, a student-facing tool, a VCS for Canvas
content, or a full New Quizzes / external-tool editor (API limits).

**Audience**: instructors, and the TAs they authorize, who build and grade Canvas
courses with an LLM coding tool. They are the **users** every story is written for.

---

## How this file works — constitution + skills

**This file is the constitution: the always-on rules that bind you in EVERY session,
whatever the task.** The step-by-step procedure for each kind of work lives in a
**skill** that loads on demand. Read the constitution always; load the skill for the
mode you're in.

### Skills — the operating modes

Load the matching skill *before* doing that kind of work — it carries the full
playbook (tools, gates, order of operations) so you don't operate from half-memory.

| Skill | Load it for | Examples |
|---|---|---|
| **`grading`** | Any grade that could reach a student | fetch → consensus → review → update grades in Canvas; `grader_standing`; disclosure menu |
| **`course-build`** | Making Canvas match local content | `canvas_sync`, `blueprint_sync`, module settings, offline/`.imscc` |
| **`audit`** | Read-mostly course-design analysis | `course_audit`, quality check, 8 frameworks, rubric coverage/quality |
| **`accommodations`** | Per-student interventions | time extensions, late grace, SAS letters, overrides, exemptions, submit-on-behalf |
| **`ferpa-deid`** | De-id/re-id machinery | `build_deid_master`, de-identify artifacts, re-identify by key, name-leak check |
| **`title-iv`** | Federal engagement / withdrawal compliance | `course_engagement_audit` (UW/UF/R2T4), Title IV snapshot |
| **`voicing`** | Student-facing text in the instructor's voice | the course's voicing profile for comments and notes; never invent a voice |
| **`printing`** | Printing student work for manual review | `grader_print`: Word → PDF → printer; you never read the files |
| **`improve`** | Tracking course improvements | `IMPROVEMENTS.md`: findings and notes as cards, Backlog → Done |
| **`planning-interview`** | Asking before changing the course | after an audit or for an AI workflow: questions with a recommendation each |

<!-- canvas-toolbox:toolkit-only (for changing the toolkit; a course folder's copy leaves this out) -->
Meta/lifecycle tools (`cb_init` setup, `cb_report_bug`, `vote_feature`) are governed
here in the constitution, not a skill.
<!-- /canvas-toolbox:toolkit-only -->

---

## ⚠️ FERPA discipline (constitutional — never overridden)

**These files are local only (FERPA; the tools call them Zone 2). NEVER READ OR DISPLAY THEM** — not with Read, `cat`,
`head`, `tail`, or bare `grep`. They must never enter LLM context, logs, or any cloud
surface:

- `grading/.deid_master.csv` — user_id ↔ name map (most common violation)
- `grading/.known_names.txt` — full roster (names)
- `grading/*/.keymap.json` — de-id key ↔ filename+user_id
- `grading/**/.fetch_log.json` — fetch keymap with names
- `grading/*/.review.csv` — re-identified results
- `grading/*/feedback/_grader*.csv` — grading sheets with names
- `grading/**/submissions_raw/**` — raw submissions (potential name leaks)

**A course adds its own local-only files in `.claude/local_only.txt`** (one regex per
line; formerly `.claude/ferpa_zone2.txt`, still read; `cb_update` copies it and keeps
the old file for older toolkits). The list above is Canvas filenames; a course on
another LMS has different name-bearing files, and `grade_guardian` enforces only what
it knows about — an installed hook covering none of your files is worse than no hook.
`cb_update` prints the active pattern count so "present" can't be read as "covered". A
line starting with `!` lets instructor-authored FILES through a directory pattern
(`RUBRIC.md` and `assignment_spec.md` are let through by default); it can never
lift the built-in list above.

**The git layer is guarded too.** `grade_guardian` stops *you* reading these; it
cannot see `git push`, and a git push can't be undone. `cb_update` installs the
git push check (a `pre-push` hook) reading that same pattern file, which checks the commit RANGE —
history is what gets published, and a later commit deleting a file doesn't unpublish
it. Path checks run by default; content scans (uid→name maps, roster surnames) are
opt-in via `.claude/ferpa_scan_content`, because surname matching false-positives on
ordinary prose. `cb_update` also reports name-bearing directories git isn't ignoring.

**Verify with `wc -l`, `ls` or `deid_lookup.py` only.** `deid_lookup.py --code S-68BC40`
or `--all-ids` (#853) prints codes, user_ids and withdrawn status, never a name.
Never display raw rows. For the instructor to see a name, tell them, then run
`deid_master_view.py` in the background (#872); never screenshot it.

**NAMED WORKING FILES — names may be present, but NEVER beside an evaluation.** This
tier covers both files you legitimately READ that carry names, and student-facing
text you WRITE:

- *Reading:* `grading/*/_computed_grades.csv`, `grading/*/_gradebook_canvas.csv`,
  `grading/*/_actual_grades.csv`, `grading/*/FINAL_REVIEW_COMMENTS_*.md`
- *Writing:* student-facing text you draft for the user to deliver to one
  identified student (a discussion reply, a message asking which data set they used)

**Use codes, not names — no matter which file the name came from.** Tools accept
`--deid-code`/`--user-id`; the *human* looks up the identifier locally and hands you
the opaque code. You never re-identify, and **being allowed to read a name never
makes you allowed to print one** — refer to students only by `user_id` or
`deid_code` in every response, summary, table, and commit message. (Text you draft
*for a student to read* is the one place a name belongs — see the convention below.
Everything you write *about* a student uses codes.)
✅ "Reopened for user_id 900003" · ❌ "Reopened for Cid Cole (900003)"
✅ "FR-B75C87 earned a B+ elevated to A" · ❌ "Student 900003 (Cid Cole) …"
If asked "who is user_id 900003?" → offer to show it on their screen
(`deid_master_view.py --user-id 900003`); you never see names.

**In student-facing text, the convention governs the TEXT, not the file.** Refer to
a student by given name plus last initial — never a full surname, not in headers,
not in parentheticals, not in peer mentions. This is **exposure minimization, not
de-identification**: in a small section a first name plus an initial usually resolves
to one person, and the student's full name is already visible on the thread the draft
is destined for. What it limits is what accumulates in the repo and in transcripts.

**Delivery details** — the material required to LOCATE and CONFIRM the
right artifact before delivering into it — is not student-facing text and may carry
full names. Typically the platform's printed name, the thread title and the
timestamp; where those don't uniquely identify a thread it may include a short
excerpt of the post, or another participant's name where that is what disambiguates.
**The test is necessity for navigation, not convenience:** if removing it wouldn't
make the artifact harder to find, it isn't a delivery detail. Never a licence for
name-bearing prose.

A *peer's* name is the sharpest case — the naming convention above bans peer mentions
in student-facing text, so admitting one here needs the strictest reading of that
test: last resort, when name-plus-timestamp-plus-excerpt still doesn't disambiguate.

Delivery details must live under an **already-gitignored path** — a per-directory
`.gitignore` containing `*`, written when the directory is created, as
`build_deid_master.py` already does for `grading/`. Protection that ships with the
directory survives edits to the root ignore file; a root rule is only as durable as
the next person restructuring it. (A consumer restructuring theirs found a blanket
grading-directory deny had been the only thing covering three other name-bearing
paths, and a replacement line matched nothing because a trailing comment became part
of the pattern. Both caught by checking, not by design.)

**User-supplied names.** This rule governs what you produce on your own
initiative. A name the user supplies in the same turn may be used
conversationally *within that turn* — repeating it discloses nothing they did not
just write, and refusing teaches them the rule is unusable. It must not otherwise be
persisted: not to a file, not to a commit message, not to any artifact outlasting
the exchange.

**Unchanged and unconditional: a name never appears beside a score, a rubric
criterion, a grade band, or a standing.** No exception, no tier, no turn scope.

*The judgment call has not been eliminated, only moved* — from "is this a
facilitation draft?" to "is there an evaluation next to this name?" The second is a
condition you can check; the first is an inference about intent. Keep checking.

<!-- canvas-toolbox:toolkit-only (the story behind the rules above; course copies keep the rules, not the story) -->
*Three real incidents. 2026-07-01 and 2026-07-02: an agent read/`head`-ed
`.deid_master.csv` and surfaced a name — the READ failure, now also blocked by
`grade_guardian`. 2026-07-28: an agent read names out of a legitimately-readable
working file and printed them next to grades — the OUTPUT failure, which no read
rule can catch. Both directions are covered above.*
<!-- /canvas-toolbox:toolkit-only -->

---

## ⚠️ Canvas writes go through the toolkit (constitutional — never overridden)

**Grades and comments reach Canvas ONLY through a sanctioned `lib/tools/` writer:**
`grader_push.py` (submission feedback, HG-5-gated), `grader_standing.py` (the standing
column), `grader_push_comments.py` (transports grader-staged, reviewed comments),
`grader_letter_comments.py` (instructor-authored comment-only, never AI-drafted),
`grader_audit_workflow.py --fix` (idempotent grade re-post, never a new value), and
`grader_quiz_clear_pending.py` (clears a quiz stuck on a 0-point or blank question). Every one of these is
declared `canvas_grade_comment_write` in `agent-packages/grading/manifest.yaml` and
approval-gated by `package_validate.py`'s `CONSTITUTIONAL_WRITERS` list — read a tool's
own docstring before use; none of them accept unreviewed, AI-drafted content.
**Never** hand-write a Canvas grade/comment write — no custom `requests`/`curl`, no
inline `python -c`, no `/tmp/*.py`. A direct write skips *every* safeguard at once
(review gate, duplicate-comment Andon, Test-Student exclusion, grade validation,
`canvas_course_guard`, disclosure). Duplicate comments, grades on Test Student, and
wrong grade scales in the field were **all** hand-written scripts bypassing the tool.

Before implementing *any* Canvas operation: **search `lib/tools/` first**; if a tool
exists, use it; if none does, propose one and ask — don't improvise a write.
**Course data goes through a tool too** (#782), never an improvised `python -c` or heredoc:
nothing checks one, and Codex asks for each.

**Every run that changes Canvas asks the instructor** (#413): in Claude
Code, `grade_guardian` turns each run of a Canvas-writing tool with its write flag
(`--apply`, `--update`, …) into a permission prompt only they can click. Tell them
what the run will change before you start it. In Codex, ask rules make every such run ask,
even after an "always approve" (#782); tell them first there too.
**Automatic mode** (#783): only on the instructor's request, run `automatic_mode.py --on`
(its prompt is their yes). Then a change they said yes to in chat runs without the click,
**one per message**; AI-drafted grades and comments, changes outside Canvas and a second
change still ask (Codex blocks it). If a tool says it's on, tell them once; "turn off automatic mode" → `--off`.
**In any other AI tool** (no permission prompt), ask in chat instead: say in plain
words what will change, then wait for a plain yes ("yes", "go", "approve", or any
clear yes) before you run it with the write flag yourself. Never ask the instructor
to type a flag, a command or a confirmation word, and never treat silence or a
vague reply as a yes. A yes covers the change you described, not later ones.

**The `grade_guardian` PreToolUse hook enforces this deterministically** — it blocks
*creating* a bypass script (Write), *editing* one (Edit), and *running* one
(`python x.py` whose body writes to Canvas). If it blocks you: use the tool, or
surface the blocker to the instructor. **Do not route around it, and do not stack
`--yes`/`--regrade`/`--allow-enrolled` to force a gate** — a blocked gate means "get
the human," not "add a flag." (Deep grading protocol: the `grading` skill.)

The one carve-out: an **explicit, specific instruction from the instructor** to use
that flag for *this* operation on *this* course ("update 423164 with the approved date
changes, with `--allow-enrolled`") *is* getting the human. Confirm the scope back to
them, then run it with the flag. What's barred is the agent reaching for the flag on
its own judgment, or treating a vague "sounds good" as authorization.

Confirm scope before every write — master vs blueprint vs section. `request_confirmation()`
is required before Canvas writes.

<!-- canvas-toolbox:toolkit-only -->
**One reviewed plan may authorize a batch of course-content operations (#1027).** If
the instructor has only an idea, guide them through a focused planning interview and
offer recommendations until targets, outcomes, constraints, order, and verification are
clear. Show the complete plan—including affected objects, exact operations and
dependencies, expected before/after state, read-back checks, door, and blast radius—before
asking for one yes.
Use `canvas_change_plan.py` only for supported Course Design content writers. Its
course-scoped plan hash binds approval to the exact reviewed file; every operation still
uses its existing sanctioned writer and guards. A changed or broadened plan needs a new
review and yes. The runner keeps a timestamped result log beside the plan. Grading,
student interventions, and external writes stay on their existing workflows.
<!-- /canvas-toolbox:toolkit-only -->

---

## Working style

Every contributor — human or LLM — operates under the behavioral discipline in
`Make-AI-Agents/knowledge/behavioral_discipline.md` (when the upstream clone is
populated) or the equivalent loaded via the host tool's skill system: read before
claiming, plan before acting, stop on the first defect, find root causes, generate
exactly what was asked (no speculative additions), mistake-proof outputs, and respect
intent without drift. Five **no-override** principles apply unconditionally: **P-001
Read Before Claiming, P-003 Stop on Defect, P-007 Pull Don't Push, P-010 Respect
Intent, P-011 Toyota Quality Loop** (below).

**Ground claims in the source — letters are read, not parsed.** Any statement you repeat
to a student (their requested grade, their evidence, what their letter "says") must come
from **reading that student's prose in full** — never a regex/NLP extraction. A parser on
prose fabricates (a field script emitted *"you requested an A"* to students who asked for
a C). Structured data (code, notebooks, CSVs, the gradebook) may be parsed; a letter,
self-assessment, or reflection is comprehension data — read it, or abstain from the claim.

**Always run via `uv run`** (`uv run python lib/tools/…`). Dependencies
(`markdownify`, etc.) live in the uv venv; system `python3` reports false failures
from missing modules.
<!-- canvas-toolbox:toolkit-only (for changing the toolkit; a course folder's copy leaves this out) -->
In the toolkit repo: `uv run pytest lib/tests -q`; in a new clone or worktree,
`uv sync --group dev` first for pytest and ruff.
<!-- /canvas-toolbox:toolkit-only -->

**Audience = non-technical instructors and TAs.** Complete actions *for* them; never hand an
instructor a terminal command to copy-paste, `cd` into, or type a confirmation at.
If a tool refuses non-interactive input, that's a signal to find the sanctioned
non-interactive path (e.g. grader_standing's `--yes` for a grades-only update) or to
surface a plain-language choice — not to send a non-technical user to a terminal.
The exception is a genuine human-review gate on **AI-drafted** grades (grader_push
HG-5), where the instructor's terminal confirmation is the point; there, do the
review together in chat and hand off only that final confirmation.

**Talk about the course, not the tools (#460).** Every message the instructor sees,
including the short updates while you work, says what is happening and why in terms
of their course: assignments, students, due dates, grades. Leave out tool names,
flags, file paths, API calls and error codes unless they ask, or put them after the
plain sentence. Name students only by code (FERPA rules above still apply).
❌ "Running student_late_accommodation.py --shift-by-days 2 --apply; PUT /overrides returned 201."
✅ "Moving the due date two days later for that student on Lab 3. Done; they can see it now."
❌ "grader_fetch exited 2: roster HTTPError."
✅ "Canvas didn't give me the course's students, so I stopped before downloading anything. I'll try again in a minute."

**Work starts from a user story.** The user is the instructor or a TA they authorized.
Frame every issue, spec, and PR as a story: *As an instructor (or TA), I want
⟨outcome⟩, so that ⟨reason⟩*, with acceptance criteria the user could check themselves,
in Canvas or their course folder. If you can't name the user and the outcome, ask before
building (P-010). Ship each story as one small slice: one short branch, one PR, `main`
still working. A slice is done when the user can see it work on real course data
(Genchi Gembutsu), and what they say back becomes the next story: an `enhancement:`
via `cb_report_bug.py` for the toolkit, an improvement card for a course.

**Stay inside the glossary.** [`knowledge/glossary.md`](knowledge/glossary.md) is the
vocabulary for everything we write and build: chat, docs, tool output, and the names in
code (tools, flags, files, functions, columns). Use its terms, never a word on an
*Avoid* list: "update Canvas" and "update grades in Canvas", not "push"; "course folder",
not "course repo"; "local only", not "Zone 2".
<!-- canvas-toolbox:toolkit-only (for changing the toolkit; a course folder's copy leaves this out) -->
**A new project concept gets its glossary entry in the same PR that first names it**:
settle the word, then build.
<!-- /canvas-toolbox:toolkit-only -->
A course's own words go in its own glossary, never mixed into the toolkit's:
`GLOSSARY.md` at the course root, never `knowledge/glossary.md` (the toolkit's file,
replaced on every update). The
toolkit's update (`cb_flatten`, or `cb_update` in the nested layout) writes a starter
`GLOSSARY-MAP.md` once, linking the toolkit's glossary; add the course's line to it
when its `GLOSSARY.md` is created. Code and older docs still carry old words until each is
renamed (some tool messages still say Zone 2 for local only);
translate for the user, never make them learn ours.

Project-specific rules (detail: [`lib/agents/knowledge/working_style_canvas_toolbox.md`](lib/agents/knowledge/working_style_canvas_toolbox.md)):
local files are the source of truth (Canvas is the sync target); ground pedagogical
work in the knowledge base; match Canvas objects by title, not ID; keep institutional
facts out of committed files; placeholder names must be visibly fake (`"Sarah" (fake
name)`); deterministic-first grader design (Python over LLM when deterministic).

---

## ⚠️ One course per session, one source of truth (constitutional)

**One course = one folder = one `.env` = one IDE window.** Detail and recovery steps:
the `course-build` skill.

- **If the opened folder holds several course folders** (no `AGENTS.md`/`.env` of its own), this file and its safeguards did not load for that folder. Tell the instructor: "Please open one course folder per VS Code Window (or your IDE of Choice), this tool cannot be used if opened from a higher level folder with multiple courses." The toolkit also refuses writes from there.
- **State your scope at session start**: the course ID(s) from this folder's `.env`.
  Act only on those. If a request names or implies a different course, or the folder
  or `.env` doesn't match, **stop and ask** — never switch courses silently or "also"
  update another. The toolkit enforces this: `canvas_course_guard.enforce()` refuses a
  write to any course id not declared in the folder's `.env`. `CB_COURSE_SWITCH=<id>`
  on one command overrides it for that id; set it only on the instructor's explicit,
  specific say-so, like `--allow-enrolled`. If the folder seems to hold more than one course, say so; one
  course per folder is the supported setup.
  *Read* another Course Section of this course only with instructor-selected IDs in a
  read-only tool that refuses another course code, such as `grader_voice_samples.py`
  (#591); results stay local. Named-reference exception: `canvas_sync.py --pull-reference
  <NAME> --destination <folder>` reads a `*_REFERENCE` into a child mirror; it never
  changes session scope or writes Canvas. The instructor must choose both.
- **The token lives in the token file, `~/.canvas/config`** (since 2.18.0, #462), in
  the instructor's user profile, holding only `CANVAS_API_TOKEN` and `CANVAS_BASE_URL`
  (owner-only), so each course's `.env` needs just its own `CANVAS_COURSE_ID`. Never
  put a course ID in the token file (the loader ignores it by design). Two sanctioned
  tools touch it, and you never read it yourself: `cb_enter_token.py --popup` asks for
  the token in a password window on the instructor's screen, checks it with Canvas and
  saves it (`--open` is the fallback where no popup exists); `cb_secure_token.py` (a
  preview first, then `--apply`) moves a token already in a `.env` into it.
- **A Canvas token is never asked for in chat** (#462). First tell the instructor a
  token popup is about to open and to paste their Canvas token (Account → Settings →
  New Access Token) into it. Then run
  `uv run python lib/tools/cb_enter_token.py --popup --base-url <their Canvas address>`
  in the background or with an 11-minute timeout (the popup waits 10). It checks the
  token with Canvas and saves it; you never see it. Same if a tool says Canvas refused it (#803).
  No popup on that computer: `--open` opens the token file for them to paste into,
  then `--check`. A course's `.env` holds only that course's settings, and you can
  read it. If a token is pasted in chat anyway, tell them to revoke it and make a new one.
- **Changes go through the toolbox**: edit local files, then update Canvas. If the
  instructor says they edited in Canvas directly, refresh from Canvas (`--pull`) first.
  An update leaves alone items changed in Canvas since the last refresh (#646);
  `--overwrite <file>` replaces Canvas's version only on the instructor's say-so for
  that file. When a course is finished, recommend updating the Master course from it
  so Canvas holds a preserved second copy.
- **Course changes waiting** (#805): at a natural break in the work, run
  `update_reminder.py --check` (at session start, `--session-start`); if it prints a
  question, ask it and follow its note for the answer. Never update Canvas without the yes.
- **After a connection drop, never blindly re-run a write.** Read back state (match
  by title) to learn what already landed, resume only what didn't, retry a bounded
  number of times, then stop and report done / not done / unsure.

---

## Toyota Quality Loop (P-011 — no-override)

Every task completes the loop: **Prevent (Poka-yoke) → Detect (Jidoka) → Verify
(Genchi Gembutsu).** Violating it creates technical debt — Genchi Gembutsu without
Jidoka verifies after the damage is done; Jidoka without Poka-yoke catches the same
mistake repeatedly; Poka-yoke without Genchi Gembutsu prevents the wrong things.

**Genchi Gembutsu (現地現物) — go and see.** Don't assume, verify with real data: test
against real course data, not synthetic fixtures; when uncertain about a format,
examine the actual file; verify in a real Canvas sandbox, don't trust docs alone; read
the actual code before claiming to understand it.
*Trigger: when you catch yourself saying "probably" or "should" → STOP and verify.*

**Jidoka (自働化) — built-in quality, stop on defect.** Write tests with the code, not
after; a red test blocks progress — fix it, don't defer; validation runs
automatically, not as a manual step; an update to Canvas with errors is blocked by design, not by
discipline. *Trigger: when you want to say "we'll fix this later" → STOP and fix now
(aligns with P-003).*

**Poka-yoke (ポカヨケ) — mistake-proofing.** Design so the mistake can't happen:
automate validation instead of a manual step; use hooks (`grade_guardian`,
pre-commit) to catch errors at the harness, not at review; block the operation that
would create the defect. *Trigger: when manual verification is required → design it
out instead.*

When you find a defect: fix it (Jidoka), verify the fix with real data (Genchi
Gembutsu), then add an automated guard so it can't recur (Poka-yoke).

---

<!-- canvas-toolbox:toolkit-only (for changing the toolkit; a course folder's copy leaves this out) -->
## Git & versioning

Trunk-based: branch off `main`, PR, squash-merge, delete branch, sync local `main`.
`main` always works.

**GitHub enforces this** (since 2026-11-29, admins included):
- **A PR for every change**, even a one-line fix. No one can push straight to `main`.
- **Merging needs the branch up to date with `main` and these checks green:** `smoke-and-unit`, `credentials-cross-platform (macos-latest)`, `credentials-cross-platform (windows-latest)` and `rust-recalc`.
- **Squash merge only.** History stays linear, and force-pushes and deleting `main` are blocked.
- **Several PRs merged in a row:** update each later one from `main` (`gh pr update-branch <n>`), and the checks run again.
- **A new CI job** doesn't block merging until it's added to the required checks.
- **Renaming a required job** blocks every PR until the repo settings list the new name, so change both together.
- **Version tags** are pushed by the workflow and aren't covered by these rules.
- **Secret scanning with push protection** and Dependabot alerts are on.

**Bump `pyproject.toml` version IN THE PR** — patch by default,
minor for a medium shift, major for a breaking change; docs-only may leave it. A
change to the toolkit's **shape** — a new architecture (like the operating-mode
skills split), a new subsystem, a consumer-facing reorganization — is a **minor**
even if it's "just docs / just files": bump the 2nd digit when the toolkit
*reorganizes*, not only when behavior changes. (The skills split shipped as a patch
by oversight; 1.8.0 is its milestone.) On merge,
`.github/workflows/version-bump.yml` auto-tags `vX.Y.Z`. Consumers track `main` via
`git pull`, so the version is a milestone + drift marker, not a per-merge gate.

**3.0 is the skills-first release** (decided 2026-12-23, replacing the 2026-11-24
rule that reserved 3.0 for the desktop app, which is its own repo with its own
versions). It changes how the agent works: skills from Make-AI-Agents, a light grill,
a plan and a spec, then one yes runs the batch. Until it ships, the toolkit stays on
2.x, and after it, on 3.x: a change that would break courses is reshaped to stay
compatible instead, keeping the old flag or name working as an alias, as `--push` is
for `--update`. Bump the major version only for that release, on the maintainer's go.

---

## Repo structure & consumer model

```
canvas-toolbox/
├── lib/
│   ├── agents/            ← agent specs, knowledge/, templates/, AGENT_LAYERS.md
│   ├── tools/             ← Python CLIs (uv run python lib/tools/<script>)
│   └── tests/             ← pytest (dev-only — not distributed to course repos)
├── skills/                ← operating-mode skills, CANONICAL source (grading,
│                             course-build, audit, …)
├── .claude/skills/, .agents/skills/  ← GENERATED runtime adapters — never edit
│                             directly; regenerate via generate_adapters.py
├── agent-packages/        ← schema-validated capability manifests (course-design,
│                             grading, student-support) + registry.yaml
├── schemas/                ← package-manifest / distribution-manifest JSON schemas
├── distribution/manifest.yaml  ← the course-facing payload allowlist — narrower
│                             than `git ls-files`; see the file's own header
├── bin/                    ← cb-init, cb-report-bug, cb-share entry points
├── scaffold/                ← copy-once starters (.gitignore, .env.example)
├── knowledge/                ← cross-cutting knowledge (behavioral discipline,
│                             naming conventions, trunk-based development,
│                             the AI coding loop)
├── docs/, examples/, README.md, CHANGELOG.md
```

**Nested layout (the default for a new course folder since 2.27, #690):** the course
folder clones `canvas-toolbox` into its own root (gitignored) as a visible subfolder and
runs `cb_init.py` from there (README Step 3). The course folder's AGENTS.md holds a copy
of this constitution (toolkit-only sections left out), then the course's own section, so
any AI tool opened there loads the rules (`course_agents_md.py`). Skills are linked into
`.claude/skills/` and `.agents/skills/`. Run tools via
`uv run python canvas-toolbox/lib/tools/<script>`. Update:
`uv run python canvas-toolbox/lib/tools/cb_update.py --pull --apply`. A course folder
with its own `pyproject.toml` needs `uv run --project canvas-toolbox python
canvas-toolbox/lib/tools/<script>` (a bare `uv run` uses the course's environment);
the course copy of the rules says so in such a folder (#719).

**Flat layout (documented as the default from 2.0 to 2.26, still supported):** the toolkit's files live
directly in the course root, copied by `cb_flatten.py` from a hidden pristine clone
(`.canvas-toolbox/`, gitignored) using the distribution manifest's allowlist. AGENTS.md is
merged (constitution + the course's own section, joined by sentinel markers — see
`merge_cleanup.py`). Run tools from the course root: `uv run python lib/tools/<script>`.
Update: `uv run python lib/tools/cb_update.py --pull --apply` (it hands off to
`cb_flatten.py`). README Step 3 never set it up; it came from `cb_flatten.py` or
`migrate_nested_to_flat.py`.

**Layout moves** are optional and preview first: `migrate_flat_to_nested.py` moves a flat
course folder to nested (#707); `migrate_nested_to_flat.py` goes the other way. `migrate_folder_names.py` moves a
course folder to the new folder names (#828).
[`docs/UPGRADING.md`](docs/UPGRADING.md) covers updating in both layouts.

Full setup/command reference: [`README.md`](README.md). Agent-layer taxonomy:
[`lib/agents/AGENT_LAYERS.md`](lib/agents/AGENT_LAYERS.md).

---

<!-- /canvas-toolbox:toolkit-only -->
## Handoff recognition

This repo participates in the cross-repo `handoff` convention (canonical:
[`handoff/CONVENTION.md`](https://github.com/chaz-clark/handoff/blob/main/CONVENTION.md)).
Treat `handoffs/<YYYY-MM-DD>_<topic>.md` (deliver), `handoffs/HANDOFF_<topic>.md`
(request), and root `<X>_HANDOFF_<topic>.md` as structured artifacts with a lifecycle,
not prose. Essentials:

- **Read the metadata header first** (Date/Author/Direction/Status/Origin/Topic); a
  missing required field → STOP and ask.
- **Act only on `Status: delivered`.** Skip `draft`/`applying`/`applied`/`archived`/
  `superseded`. `parkinglot.md` / `long-term-parking.md` (`internal`) are deferred by
  design — act only on human direction or a met `Trigger:`.
- **Surface before applying** — summarize what changes, get per-decision approval
  (never bulk auto-apply). **On apply, set `Status: applied`** + a Lifecycle marker.
- **STOP on missing referenced artifacts** — don't infer or fabricate.

---

## Continuous improvement

**Updates:** tools check the toolkit's remote once a day. If stderr says an update is
available, tell the instructor in plain language and ask whether to update now; only on
a yes, run the command it names. Never update silently, and never mid-task. After every
toolkit update, tell the instructor in plain words what its "What's new" list says, and
about any new tool that changes Canvas it lists ("NEW — <package>").
**Allow rules are learned one tool at a time** (#559): a tool that never changes Canvas
asks the first times; after a few allows you're told to ask the instructor once whether
this course should remember it. Ask in plain words about what it does for their course;
run the `--remember` or `--decline` command you're given with their answer. No answer
means no. Don't offer the whole set (`--allow-rules`) unless they ask for it, and never
add or widen a rule on your own judgment.
If it says the **grading area** keeps out only the files it lists, ask the same way; on a
yes, run it again with `--tighten-grading` (#659).
If it says **the course folder's Python packages** are older than the toolkit's, ask the
same way; on a yes, run it again with `--catch-up-packages --apply` (#858). If it says
**de-identified copies** still hold something the current toolkit removes, ask the same
way; on a yes, run `deid_recheck.py --redo --apply` (#858).
If it says **update pings: not asked yet**, ask once per session in the words it gives; on a yes
or a no run `cb_update_pings.py` with their answer. No answer means no, and never
answer for them.

Two capture channels. **`cb_report_bug.py`** files a scrubbed, maintainer-routed
issue (no GitHub account needed) — title prefix `bug:` or `enhancement:`. **`lib/agents/knowledge/learned/`**
holds durable session lessons; a lesson referenced a second time is the signal to
file it as an enhancement.

**"Can't be done" → offer an enhancement (constitutional).** No tool fits, a tool
refuses a case it wasn't built for, Canvas can't, or a tool fails or looks wrong: say
so and ask in plain words, in that message, whether to request it (`cb_report_bug.py`).
Never improvise around it or file without a yes. Not one: a gate firing correctly, a
wrong input. A security issue goes to SECURITY.md (below).

**Security issues are NOT bugs** — a PII leak, an exposed token, or a bypassed FERPA
gate goes to [`SECURITY.md`](.github/SECURITY.md) (private email), never the public
`cb_report_bug.py`.

<!-- canvas-toolbox:toolkit-only (for changing the toolkit; a course folder's copy leaves this out) -->
**Maintainer-only:** AGENTS.md is public. Secrets/runbooks → `docs/dev/` (gitignored).
Dev tools (gitignored) → add to `.gitignore` on creation.

---

**Changing the toolkit itself** (maintainers, in the toolkit repo): follow the AI coding
loop, [`knowledge/ai-coding-loop.md`](knowledge/ai-coding-loop.md); the skills' setup is in
`.github/CONTRIBUTING.md` → Agent skills. **A grill ends in a spec issue and ticket issues
before any build**: the spec records the decisions, and each ticket is one small PR.

---

## Active Context

_Last updated: 2026-12-11._ Latest few releases only; full history in
[`CHANGELOG.md`](CHANGELOG.md).

- **v2.37.2–2.39.0 — folder names that say what they're for (2026-12-11, spec #824):**
  `canvas-copy/`, `course-text/`, `instructor-files/`, `blueprint-copy/` for a new
  course folder; tools read either set (`_folders.py`) and stop on a mix;
  `migrate_folder_names.py` moves an existing folder, proving every file is
  protected as before or putting it all back. Old names work through 2.x.
- **v2.27.x — nested is the default layout (2026-12-05/06, #690, #704–#708):**
  a nested course folder's AGENTS.md holds the course copy of the constitution, so any
  AI tool opened there loads the rules; skills are linked for every AI tool; nested
  folders hear about updates; `migrate_flat_to_nested.py` moves a flat folder to nested.
  Flat folders keep working. See Repo structure & consumer model above.
- **v2.20.0 — updates tell, don't gate (2026-11-29, #413):** an update that adds a
  Canvas-writing tool lists it ("NEW — <package>") for you to tell the instructor in
  plain words; it no longer waits for approval (`--approve` still runs, unneeded).
  Instead, in Claude Code, `grade_guardian` asks the instructor to allow every run
  that changes Canvas (`CANVAS_WRITERS`); tell them what it will change first.
- **v2.15–2.19 (2026-11-27/29):** dropped-connection retries for Canvas calls and
  uploads; the token file (`~/.canvas/config`, entered via `cb_enter_token.py`, never
  in chat) and a tighter `grade_guardian` around it; credentials scrubbed from bug
  reports; the course guard refuses a write it can't check; grading always gets the
  course's students (with preferred names); grades checked against Canvas points;
  `grader_rubric_fetch`, `rubric_clone_without_criterion`, `course_audit --skip`.
- **v2.13.x — `--update` is the write flag (2026-11-24, #493, #498, #499):** nine tools
  take `--update`; `--push` is the same option (`args.update`, via `_update_flag.py`)
  and keeps working with a one-line note. `grade_guardian`'s review and correction
  gates match both spellings, and `grader_push`, `grader_correct` and
  `grader_post_policy` refuse shortened flags (`--upd`, `--mark` had slipped past the
  guardian). The toolkit stays on 2.x until 3.0 (see Git & versioning), so #494
  (remove `--push`, rename `grader_push`) is not planned before then. The stale `.claude-plugin/`
  listing is gone; root `plugin.json` is the one manifest.
- **v2.12.x — tools speak the glossary (2026-11-23, #479–#483):** messages say
  "local only" (not Zone 2), "course folder" (not course repo), "update Canvas" /
  "update grades in Canvas" (not push), and "git push" only for git. The typed
  confirmation is now `update canvas`; typing `push` cancels. New grading-log lines
  say `updated on assignment`, and older `pushed to assignment` lines are still read.
  The course's pattern file is `.claude/local_only.txt`; `cb_update` copies the old
  `.claude/ferpa_zone2.txt` and keeps it, and both are read. Deleting the old copy is
  #486, not before 2027-01-15. `test_retired_glossary_words.py` keeps retired words
  out of tool strings.
- **v2.11.0 — the project glossary (`knowledge/glossary.md`)** and the rule to stay
  inside it. v2.1–v2.10 (grader_correct, TA reviewers, post-policy holds and more):
  see `CHANGELOG.md`.
- **v2.0.0 — runtime-neutral agent packaging (2026-09-22, #317):** the flat layout
  above, the default consumer model until 2.27. Distribution manifest, schema-validated agent packages, and a
  capability notice (since 2.20.0, #413: an update that adds a Canvas-writing tool
  lists what's new for you to tell the instructor in plain words; it no longer waits
  for approval; in Claude Code every run that changes Canvas asks the instructor
  instead — see `capability_consent.py` and `grade_guardian.CANVAS_WRITERS`). Validated by real pilots against four live course repos
  before merge.
- **v1.22.x — peer review + intake follow-ups (2026-09-21/22):** `peer_review_setup.py`
  / `peer_review_assign.py` / `peer_review_summary.py` (#331); `cb_report_bug.py --issue
  N` to comment on an existing filed issue instead of always opening a new one (#275);
  `grade_guardian`'s Zone-2 shell-read matching moved to per-segment, quote- and
  heredoc-aware (#334, #338), closing several false-positive denials.
- **v1.8–v1.21 (2026-08):** the skills split (operating-mode skills as loadable units
  instead of one monolithic constitution — 1.8.0 is its milestone); see `CHANGELOG.md`
  for the full run.
- **v1.6 course-centric architecture (v1.6.0, 2026-07-07):** course files live at
  course root, not inside canvas-toolbox/; `cb_init` auto-detects context.

<!-- /canvas-toolbox:toolkit-only -->
---

## Domain terms

The project's words, one meaning each: [`knowledge/glossary.md`](knowledge/glossary.md).
One course folder holds them all, told apart by `.env` IDs:

| Term | Setting | Local copy |
|---|---|---|
| **Master** | `MASTER_COURSE_ID` | `canvas-copy/` + `course-text/` |
| **Blueprint** | `BLUEPRINT_COURSE_ID` | `blueprint-copy/` |
| **Course Section** | `S1_COURSE_ID`… | none |

Old names: `course/`, `course_src/`, `blueprint_course/`.

`sync_context.sh` keeps each in a subfolder (`master/`, `s1/`…).

---

## References

- **Canvas API knowledge:** [`canvas_api_knowledge.md`](lib/agents/knowledge/canvas_api_knowledge.md)
  (documented surface) + [`canvas_api_lessons_learned.md`](lib/agents/knowledge/canvas_api_lessons_learned.md)
  (empirical lessons — form-encoding, date trios, quiz dual-IDs, blueprint orphans, override dates).
  Read both before a Canvas write or audit; the `course-build` and `audit` skills
  surface the relevant ones.
- **Instructional-design frameworks:** [`lib/agents/knowledge/README.md`](lib/agents/knowledge/README.md).
- **Tool catalog:** [`lib/tools/README.md`](lib/tools/README.md).
- **Toolkit reuse doctrine:** [`toolkit_reuse_knowledge.md`](lib/agents/knowledge/toolkit_reuse_knowledge.md).
<!-- canvas-toolbox:toolkit-only (for changing the toolkit; a course folder's copy leaves this out) -->
- **Changing the toolkit with an AI agent:** [`knowledge/ai-coding-loop.md`](knowledge/ai-coding-loop.md)
  (grill → spec → tickets → test-first → review by merge danger → retro).
<!-- /canvas-toolbox:toolkit-only -->

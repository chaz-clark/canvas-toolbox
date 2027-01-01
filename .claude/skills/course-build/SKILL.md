---
name: course-build
description: Use for building and syncing Canvas course CONTENT — mirroring a course to/from local files (canvas_sync --pull / --update / --build), updating the Blueprint from the Master and Course Sections from the Blueprint (blueprint_sync), module prerequisites/completion settings (module_settings_sync), multi-course orchestration, and offline (.imscc) editing. Load this when the task is "make Canvas match the course folder" or "update the Blueprint and Course Sections" — NOT grading and NOT read-only auditing.
---

# Course Build (CI / sync)

**Goal:** the course in Canvas matches what the instructor approved, and nothing they made
is lost. Work on the course folder, then update Canvas with the approved changes.

## Read more only when you need it

| When | Read first |
|---|---|
| **Several changes in one plan**, or new Classic Quizzes: writing, previewing, running or resuming the plan | [plans.md](references/plans.md) |
| **Module** prerequisites, completion settings or a module's name | [modules.md](references/modules.md) |
| **Creating, placing, publishing, hiding or moving** an item, or choosing who sees a quiz | [new-and-moved-items.md](references/new-and-moved-items.md) |
| **Different versions of a question** for each student, or a quiz that picks questions at random (question groups) | [question-groups.md](references/question-groups.md) |
| **A new question bank**, or a quiz that draws from one | [question-banks.md](references/question-banks.md) |
| A run that **isn't a plan** ended **Not done** or **Unsure**, or Canvas stopped answering | [after-a-dropped-connection.md](references/after-a-dropped-connection.md) |
| **Copying items from the Master to the Blueprint**, a quiz with its questions included | [copy-to-blueprint.md](references/copy-to-blueprint.md) |
| **Work assigned to no one** (reserve quizzes, retakes) before Course Sections are updated from the Blueprint | [hidden-work.md](references/hidden-work.md) |
| **Quiz points, New Quizzes, external tools, the late policy**, or updating Course Sections from the Blueprint **again** | [canvas-limits.md](references/canvas-limits.md) |
| The course comes as an **`.imscc` file**, with no connection to Canvas | [offline.md](references/offline.md) |

> The **constitution** (AGENTS.md) binds you: confirm scope before any write, and
> Canvas writes go through the toolkit (never a hand-rolled API call). This skill is
> the content-sync *how*.

> **More than one change, or one with choices left open** ("build three quizzes", "clean up
> week 1", "move these dates and…")? Load the `planning-interview` skill now, before you edit
> any file. It decides what to ask and how to show the plan; this skill is how the plan runs.

## Core principle: the course folder is the source of truth

The course folder is authoritative; **Canvas is the target.** Refresh from Canvas to
mirror it, edit locally, update Canvas to apply. Canvas has no version history — the local
files + git are your history.

**This holds only if changes are made through the toolbox.** Faculty who also edit
in Canvas by hand break the chain. The rule for the instructor, in plain language:

1. **Preferred:** make changes locally (or ask the agent to) and update Canvas. Canvas stays
   in step with the local files.
2. **If they edited in Canvas anyway:** refresh from Canvas (`canvas_refresh.py`)
   *before* any local edit or update. An update leaves alone any item changed in
   Canvas since the last refresh and says so (Not tried), rather than erasing the Canvas
   edit (#646). It replaces Canvas's version only with `--overwrite <file>`, and only
   when the instructor says so for that file.
   A full refresh moves a page's Markdown in `course-text/` to `.canvas/removed/` when
   its item is gone from Canvas (#672), and lists Markdown it didn't write that has no
   item in Canvas (as `--status` does) without touching it. Tell the instructor which
   pages moved, and ask about the listed ones; never delete them yourself.
   If the course folder has changes not yet in Canvas, a full refresh run by you stops,
   lists those files and changes nothing (#921). Ask the instructor which should win:
   their changes (update Canvas with them first) or Canvas's version (run the refresh
   again with `--discard-local`, which replaces the course folder's changes). Run
   `--discard-local` only on their yes for this refresh.
3. **Preserve it:** once the course is in its final state, update the **Master** course
   from it (and the Blueprint from the Master, via `blueprint_sync`). The Master is a
   preserved second copy in Canvas; the course folder stays the source of truth. A course
   lives in two places, and neither is the live Course Section students are using.

**An item's dates are the Everyone card's (#894).** In the course folder, an
assignment's or quiz's `due_at` / `unlock_at` / `lock_at` are its own dates: the
Everyone card. Its `assign_to` (written by each refresh, a graded discussion's too)
says who the Everyone card is for, gives its dates (`everyone_card_dates`; a graded
discussion's file has no others), and lists every other Assign-to card (a section's, a
group's, some students') with its kind, student count and only the dates it sets: a
date it leaves out is the Everyone card's, one set to null is none (a late grace with
no Until has no Until). No `assign_to` means its cards weren't read (an ungraded quiz,
a refresh before 2.42.10, or a read that failed), not that there are none. Read it before
saying when work is due or open: a student in another Assign-to card gets that card's
dates. An update never sends `assign_to`, and an Assign-to card added in Canvas since
the refresh doesn't stop the update.

**A class change edits the Everyone card; an accommodation is its own Assign-to card.**
A change for the whole class (a new due date, a later Until for everyone) goes on the
Everyone card: edit the item's dates in the course folder and update Canvas. The files keep
dates in UTC (`2026-09-20T05:59:00Z` is Sep 19, 11:59 PM Mountain time): say them in the
time zone the course is set to in Canvas, and name it. The other
Assign-to cards keep their own dates; say so, and if the instructor wants them moved
too, `assign_to_dates.py` changes every card (it never makes a student's earlier).
A change for one student or a few is never a class change: it's their own Assign-to
card, made with the accommodations tools, never the Everyone card. Never report one
Assign-to card's dates as the class's: "due Jan 10" for the class, when only one
student's card says Jan 10, is the mistake this rule exists for.

**Don't let changes sit (#805).** At a natural break in the work (a module's edits
finished, a step of the plan done), run `update_reminder.py --check`; at the start of a
session, `update_reminder.py --session-start`, which asks again about changes an earlier
"not yet" left waiting. If course changes are waiting that the instructor hasn't been
asked about, it prints the question to ask, naming the items and the course; ask it
in one plain sentence that a plain yes answers (never a menu of answers to type back),
and follow its note for the answer (not yet quiets it until more changes arrive;
no more reminders turns it off for this course, and "remind me again" is
`update_reminder.py --on`). When you ask the instructor in your own words whether to
update Canvas with waiting changes, run `update_reminder.py --asked` too, so the
end-of-turn reminder doesn't ask them a second time. It covers what an update would
send: changed items and the course's home page, syllabus, dates and late policy, not a new page with no item in
Canvas yet or a deleted file (`--status` lists those; mention them yourself). It never
updates Canvas itself: a yes runs the update the usual way.

## One approval for a reviewed course redesign plan

When an instructor asks for several related course-content changes, load the
`planning-interview` skill: it says what to ask, how to show the plan, and what counts as
the one yes. First look for a plan or spec they already have. Don't start Canvas changes
while a decision is still open.

How the plan is written and run is in [plans.md](references/plans.md): read it before you
write one. These hold whichever tool you use:
- Refresh from Canvas, write the plan, preview it, and show all of it: every change, and
  every quiz question with its answers.
- The yes covers exactly that plan. A changed plan or file needs a new yes.
- New quizzes are created **unpublished**. Publishing is its own line, only if asked for.
- Tell the instructor how each change ended: **done**, **not done** (and why), or
  **unsure**. Never send an unsure change again to find out.
- **If a plan stops partway, ask again.** Say what's done and what isn't, fix the cause, and
  get a yes before you run the same plan again.
- Grades, comments and changes for one student never go in a plan.

## One course per session

**One course = one folder = one `.env` = one IDE window.** At session start, read
the course IDs in `.env` (`grep -o '^[A-Z0-9_]*_COURSE_ID=[0-9]*' .env`, or in
PowerShell `Select-String -Path .env -Pattern '_COURSE_ID='`, never the whole
file: it can hold the token), state which course ID(s) are in scope, and act on nothing else.

- A request that names or implies another course, or a working folder or `.env`
  that doesn't match: **stop and ask.** Do not switch, and do not "also" update the
  other course.
- **Making a second course match this one:** when the instructor asks for it and that course's ID is in
  this folder's `.env`, work from this folder. List every change first: refresh this course
  (`canvas_refresh.py`), then `course_mirror.py --pull` and `--preview`. Updating it needs its own yes.
  The tool reaches only the course in `MASTER_COURSE_ID`, and can't fill a course from scratch: if it
  says nothing matches, tell the instructor that. Never use it for a Blueprint or a Course
  Section (they get their updates through `blueprint_sync.py`), and never change `.env` to point it at
  another course: stop and ask.
- The instructor may explicitly name a read-only course reference in a `*_REFERENCE`
  setting. Refresh it only with `canvas_sync.py --pull-reference <NAME> --destination
  <folder>` into a separate child mirror. This never changes the primary course ID;
  the course guard refuses Canvas writes from inside the reference mirror.
  What it reads stays local, and the session's own course doesn't change.
- **Reading another Course Section of this course:** only with IDs the instructor chose, in a
  read-only tool that refuses a different course code (#591), such as `grader_voice_samples.py`.
- A folder that appears to hold several courses' config: tell the instructor it is
  unsupported and that each course needs its own folder and window.
- The Canvas token lives in the **token file**, `~/.canvas/config`, in the user
  profile with `CANVAS_API_TOKEN` and `CANVAS_BASE_URL` only (owner-only; `_env_loader`
  reads it as a fallback). Each course keeps its own `CANVAS_COURSE_ID` in that
  folder's `.env`. A course ID in the token file is ignored on purpose, so a repo with
  a missing `.env` can't inherit the last-configured course. To enter a token, tell the instructor
  the token popup is opening, then run `cb_enter_token.py --popup --base-url <address>`
  in the background or with an 11-minute timeout (they paste it into the popup; it's
  checked and saved); where no popup exists, `--open`, then
  `--check`. To move one already in a `.env`, `cb_secure_token.py` (preview, then
  `--apply`). Never read the token file, and never ask for a token in chat.
- Opened from a folder that contains several courses: stop and tell the instructor to open one course folder per window. `enforce()` refuses writes from there.
- Enforced: a write to a course id not declared in this folder's `.env` exits 2
  (reads only warn). `CB_COURSE_SWITCH=<id>` overrides it for one command; use it only
  when the instructor explicitly names that course.
- This is the soft layer on top of `canvas_course_guard`; restate course + target
  (Master / Blueprint / Course Section) before every write.
- What the course check refuses (v2.0.x): a course with students is refused without the
  instructor's plain yes to the question its preview prints, but one that is still **unpublished** goes ahead with a
  note (students can't see it yet). A **Blueprint child** course is refused even when
  unpublished: a change there can be overwritten when it's updated from the Blueprint.
  A per-student change (an accommodation) gets a note instead of a refusal, and so does
  assigning the Blueprint's hidden work to no one (`blueprint_section_hide.py`), which updates keep,
  and giving a hidden retake to chosen students (`blueprint_section_assign.py`).

## Dropped connections

Canvas calls sometimes drop, especially in long tasks. A request that dropped may
have already succeeded.

1. **Never blindly re-run a write** (creating an announcement, assignment, page).
   First read back state, matching by title, to see whether it landed.
2. Resume only the steps verified as not done. Never replay a whole batch.
3. Retry transient failures a bounded number of times with a pause, then **stop and
   report** instead of looping.
4. Prefer the local-first flow (refresh from Canvas, edit, update Canvas) so most work never touches the
   live API.
5. End an interrupted task with a plain done / not done / unsure summary.

**One stop rule for every tool that changes Canvas (#606):** a run stops after 3 calls
in a row get no answer, or are still busy after their retries. A refusal is an answer:
it never counts toward the stop, and a change Canvas answers (done or refused) starts
the count again. A read that answers doesn't, since Canvas can take reads and still not
take changes. The run then reports **Done**, **Not done**, **Unsure** and **Not tried**
(glossary: Changing Canvas). What to do about each is in
[after-a-dropped-connection.md](references/after-a-dropped-connection.md).

## The multi-course model

All of these live in one course folder, told apart by the IDs in its `.env`. A course
folder made before 2.38 uses the old folder names (`course/`, `course_src/`,
`course_ref/`, `blueprint_course/`) until it's moved; every tool reads either set, and
`migrate_folder_names.py` moves it (a preview first, then on the instructor's yes):

| Term | What | `.env` id | Local copy |
|---|---|---|---|
| **Master** | Template course where authoring happens | `MASTER_COURSE_ID` | `canvas-copy/` (Canvas's copy) and `course-text/` (pages as Markdown); which to edit: "Which file to edit" below, for the course `CANVAS_COURSE_ID` names |
| **Blueprint** | The Canvas Blueprint the Course Sections are updated from (online programs) | `BLUEPRINT_COURSE_ID` | `blueprint-copy/`, written by the Blueprint update |
| **Course Section** | Live per-semester course (S1, S2…) | `S1_COURSE_ID`, … | none: updated from the Blueprint in Canvas |

To keep a refreshed copy of each course apart, `sync_context.sh` runs the update tool
for one of them, by name (`master`, `blueprint`, `s1`, `s2`, …), in its own subfolder
(`master/`, `blueprint/`, `s1/`, …) holding its own `canvas-copy/`, `course-text/`
and `.canvas/`; it reads the course ID from the course folder's `.env`. Since 2.37.1 it
works in a nested course folder too.

A sandbox course is a separate course, so it gets its own course folder.

**Confirm scope before every write**: Master vs Blueprint vs Course Section. A stale
`.env` can silently target the wrong course (Canvas API lesson L12); `canvas_course_guard`
defends against it, but naming the target explicitly is on you.

## Tools

> **`--update` is the write flag** (since 2.13.0, #493). `--push` is its old spelling:
> it still works and prints a one-line note. Write `--update`.
> Give `canvas_sync.py --update` a `--summary "<one line>"` for the change log, so it
> asks nothing in the terminal (#798).
>
> **Name every item before you ask** (#816). Run `canvas_refresh.py --status` first and tell
> the instructor each page or assignment the update will send, then ask. For one item,
> give its path as `--status` shows it (`canvas-copy/<folder>/<file>.html` or `.json`); a
> folder's whole name sends every changed item in it. A name that fits more than one item
> sends nothing and lists them. A yes covers what you named: in automatic mode it runs without a
> click, so an update that sends more than you named sends it unasked. If a tool says
> automatic mode is on, tell the instructor once; "turn off automatic mode" is
> `toolkit_settings.py --set automatic-mode off`.

**Which file to edit.** Only a page is built from its Markdown.

| Item | Edit | Then |
|---|---|---|
| Page | its `.md` in `course-text/` | `canvas_sync.py --build`, then update Canvas |
| Assignment, Classic Quiz, discussion | its `.json` in `canvas-copy/` (the text is `description` or `message`) | update Canvas |
| A Classic Quiz's questions and question groups | its `.questions.json` in `canvas-copy/`; for groups, read [question-groups.md](references/question-groups.md) first | update Canvas |
| New Quiz | its `.newquiz.json` in `canvas-copy/` (the text is `instructions`); its dates are in the `.json` | update Canvas |
| Syllabus | `canvas-copy/syllabus.html` | update Canvas |

The `.md` beside an assignment, quiz or discussion is a reading copy: an edit there never
reaches Canvas.

| Task | Tool |
|---|---|
| Mirror one course (refresh/update/build) | `canvas_refresh.py` / `canvas_sync.py --update` / `--build` |
| Master → Blueprint propagation | `blueprint_sync.py`. It stops if anything it would send has changes not yet in the Master course: update that first |
| Validate a blueprint sync | `validate_blueprint_sync.py` + `blueprint_exception_report.py` |
| Module prerequisites / completion | `module_settings_sync.py` |
| Keep assignments open, or move a due date: set the Until, the due date or both on them AND every override | `assign_to_dates.py --title-prefix "2 --" --until 2026-12-17` (preview) → `--apply`; `--due` alone leaves Until as it is, a graded discussion too; a student's or group's date never gets earlier; `--only-later` keeps every later date; `--remove-whole-course-override` drops an override covering everyone; same `--allow-enrolled` rule |
| Fix a question bank through the course folder | `canvas_sync.py --pull-banks` writes `question_banks/<bank>.bank.xml` for each bank the quizzes draw from; edit it, then `--update` imports it as a new bank, moves the quizzes, and lists the old bank to delete once taken quizzes are saved (#1002) |
| Fix text in a question bank the course folder doesn't keep: import a corrected copy, move the quizzes to it | `question_bank_update.py --bank-id <id> --find "<old>" --replace-with "<new>"` (preview) → `--apply`; a taken quiz still needs Save in Canvas, and the old bank stays until then (L57); same `--allow-enrolled` rule |
| Find text (a broken link) in question banks and quizzes, and save the banks (read-only) | `question_bank_find.py --find "<text>" [--replace-with "<new>"] [--save]` |
| Who an assignment is assigned to, and each override's dates (read-only) | `assign_to_report.py --assignment-id 1,2` / `--module "<title>"` / `--title-prefix "2 --"` |
| Create a custom grading scheme, optionally attach it to assignments | `grading_scheme_setup.py --preset performance-tiers [--assignment-ids 1,2] --apply` (or `--title ... --tiers ...`) |
| Change an existing assignment's peer-review settings (on, how many each, anonymous, when reviews are assigned) | edit `peer_reviews`, `automatic_peer_reviews`, `peer_review_count`, `anonymous_peer_reviews`, `peer_reviews_assign_at` in its file in the course folder, then `canvas_sync.py --update <file> --summary "<one line>"`. A refresh writes them only for a peer-reviewed assignment (a manual one has no count or assign date). `"peer_reviews": true` turns it on, only for a text entry or file upload assignment (L22); `false` turns it off, and removing the fields leaves Canvas's alone. Canvas moves an assign date that isn't after the due date to the due date. A graded discussion's peer review isn't in its file (#979) |
| Create a peer-review assignment + peer rubric (unpublished) | `peer_review_setup.py --title ... --criteria "Prepared?:yesno;Effort:1-5" --apply` — a course with students: ask the question its preview prints; a plain yes to it is enough for `--allow-enrolled`, for that change only |
| Make a group set with random groups, or give late students a group (counts only, never names) | `group_set_random.py --name "<new set>" --size 5` (preview; the size is a maximum) → `--apply --preview-code <the code it prints>`; `--add-unplaced` for an existing set moves nobody already placed (add `--size` if groups have a maximum: ask when the preview says the biggest group grows). To keep past groupmates apart, show the instructor `--list`, ask which sets count, and give each with `--apart-from "<set>"`; then say how many pairs repeat. Same `--allow-enrolled` rule |
| Pair group members as peer reviewers of each other (counts-only output) | `peer_review_assign.py --title ... --group-set-id N --apply` — same `--allow-enrolled` rule; re-run after late submissions or group changes |
| Remove a criterion from a shared rubric for some assignments only | `rubric_clone_without_criterion.py --rubric-id N --drop "<criterion>" --move <aid>,<aid>` (preview) → `--apply`; same `--allow-enrolled` rule as above. Refuses an assignment that already has rubric scores. |
| Report per-student peer rating averages (read-only, user_id-keyed, no names) | `peer_review_summary.py --title ... [--csv out.csv]` |
| Multi-course wrapper | `sync_context.sh` |
| Close everything that never closes, at the end of the term | `assign_to_dates.py --only-without-until --until <date>` (preview) → `--apply`: every published assignment with no Until; dates already set stay |
| Structural audit after updating Canvas | `course_quality_check.py` *(then hand off to the `audit` skill)* |

**Always run `course_quality_check.py` after updating Canvas** to catch duplicates, floating
items, and date-window problems the write may have introduced.

## Canvas API write lessons that bite content sync

The full catalog is [`lib/agents/knowledge/canvas_api_lessons_learned.md`](../../lib/agents/knowledge/canvas_api_lessons_learned.md).
The ones that matter here:

- **Module prerequisites are FORM-ENCODED, not JSON** (L1): a JSON payload silently no-ops.
  Publishing a module also publishes everything in it, unless Canvas is told to skip that (L2).
- **Date writes need the `due_at`/`lock_at`/`unlock_at` trio** (L3); an ungraded
  discussion uses `todo_date`, not `due_at` (L7). A graded one has a due date: set it with
  `assign_to_dates.py --due`.
- **Rename a module or change its settings in its `_module.json`**, then update Canvas and
  refresh. A rename in the Master doesn't reach the Blueprint by itself. Read
  [modules.md](references/modules.md) first.
- **Updating Course Sections from the Blueprint again can undo changes made in a Course
  Section's pages, and leave duplicate pages** (L13, L14). Say so before the yes, and read
  [canvas-limits.md](references/canvas-limits.md).

New items are created **unpublished** and matched by **title**, never by ID: check that none
has that title first. Publish only after the instructor has checked it. After moving an
item, refresh from Canvas. The steps are in
[new-and-moved-items.md](references/new-and-moved-items.md).

Assigning a quiz to some sections or students **adds** to who has it now: anyone assigned
before still is. Check the preview's list before the yes.

Adding content is a **two-step** operation (course item + module item) — a page/
assignment isn't visible to students until it's also a module item.

## Quick command map

| Ask | Command |
|---|---|
| "Refresh the course from Canvas" | `canvas_refresh.py` (one item: `canvas_refresh.py <file>`). It only reads Canvas. If the course folder has changes that aren't in Canvas yet it stops: ask which should win, and use `canvas_sync.py --pull` only when they say Canvas's version. |
| "Refresh a named reference Master into its own folder" | Set a named `*_REFERENCE` course ID in `.env`, then run `canvas_sync.py --pull-reference <NAME> --destination <folder>`. This reads Canvas into a separate local mirror and never changes the session's primary course ID or writes to Canvas. |
| "Update Canvas with my changes" | `canvas_sync.py --update --summary "<one line: what changed>"` |
| "Update the Blueprint from the Master" | `blueprint_sync.py` |
| "Make my other course match this one" | `course_mirror.py --pull`, then `--preview`: it lists every change and what can't be sent. Show that before asking, then `--update` |
| "Keep the reserve quizzes hidden", "unpublish these in the Blueprint" | `blueprint_publish.py` |
| "Hide the reserve quizzes in my Course Sections" | `blueprint_section_hide.py` |
| "Give these students the retake", "take the retake back from this student" | `blueprint_section_assign.py`, in a Course Section that gets updates from the Blueprint |
| "Copy this quiz / this module to the Blueprint", "what's missing from the Blueprint?" | `blueprint_copy.py` |
| "Give the Blueprint's module its new title" | `blueprint_copy.py --rename-module "<the Master's title>"` |
| "Fix module prerequisites" | `module_settings_sync.py` |
| "Fix the broken link in a quiz question" | `question_bank_find.py --find "<old link>" --replace-with "<new link>"`: for each match it shows where it is, the text before and after, and a link that opens the question in Canvas. No Canvas API changes a bank question, so give the instructor those changes to make there; one change in the bank reaches every quiz drawing from it the next time a student starts it, with no quiz to save (#888). Offer this first. If the instructor wants it done for them, `question_bank_update.py` imports a corrected copy and moves the quizzes, but each quiz students have taken must then be saved in Canvas (L57) |
| "A student can't see / open an assignment" | `assign_to_report.py` first: an override's dates win over the assignment's own, so its own Until isn't when students' work closes |
| "When does my course close?", or before moving dates for a new term | `course_dates.py`: the date, time and time zone, and whether it's the course's or the term's |
| "Get last term's course ready to copy", after a course copy, or at the end of a term | offer `assign_to_student_cards.py`: it lists each Assign-to card besides the Everyone card; `--apply` removes the ones for individual students, which can't be brought back |
| "Remove this old module" | `module_remove.py --module "<exact title>"`: the work in it stays in the course; refresh afterwards |
| "Keep these open through Wednesday night" | `assign_to_dates.py ... --until <date>`: changing only the assignment's own Until (as `canvas_sync` does) leaves an override's earlier Until in place |

<!-- canvas-toolbox:tools (generated from agent-packages/*/manifest.yaml by package_catalog.py: edit the manifests, not this table) -->
## Tools for this kind of work

What each tool does for the course, how it changes Canvas (from the course folder, directly, or in another course), and whether it asks the instructor first every time (a tool that changes Canvas asks before each change).

| Tool | What it does | How it changes Canvas | Asks first, every time |
|---|---|---|---|
| `assign_to_dates.py` | Sets the Until date, the due date or both on chosen assignments and on every override, through the course folder for an assignment it holds, so the dates students get are the ones asked for. | directly in Canvas | yes |
| `assign_to_report.py` | Shows who each assignment is assigned to and the dates each override gives, counting students, never naming them. | doesn't | no |
| `assign_to_student_cards.py` | Lists every Assign-to card besides the Everyone card, counting students, and removes the students' cards before a course is used for a new term. | directly in Canvas | yes |
| `blueprint_copy.py` | Copies chosen items from the Master to the Blueprint with Canvas's course copy, a Classic Quiz's questions and question groups included, and reads each one back. | in another course | yes |
| `blueprint_orphan_pages.py` | Finds pages left duplicated or broken in Course Sections after they were updated from the Blueprint, and repairs them. | directly in Canvas | yes |
| `blueprint_presync_check.py` | Checks that the Blueprint's items are locked as expected before Course Sections are updated from it. | doesn't | no |
| `blueprint_publish.py` | Unpublishes chosen items in the Blueprint, or every item assigned to no one, and publishes them again later. | in another course | yes |
| `blueprint_section_assign.py` | Gives hidden retake quizzes to chosen students in a Blueprint's Course Section, then publishes them, or takes one back from a student who hasn't started. | in another course | yes |
| `blueprint_section_hide.py` | Assigns the Blueprint's hidden work to no one in its Course Sections, where Canvas's first update assigns it to everyone. | in another course | yes |
| `blueprint_sync.py` | Updates the Blueprint so it matches the Master's course folder. | in another course | yes |
| `canvas_change_plan.py` | Applies one reviewed plan of supported course-content changes in order, stopping at the first failure. | directly in Canvas | yes |
| `canvas_pages.py` | Keeps an update of the Blueprint or a second Canvas course from creating a duplicate page. | in another course | yes |
| `canvas_quiz_questions.py` | Adds questions to a new Classic Quiz, or replaces or lists a quiz's questions from a questions file, briefly unpublishing a published one no student has taken. | directly in Canvas | yes |
| `canvas_refresh.py` | Refreshes the course folder from Canvas, or lists its changes that aren't in Canvas yet; it only reads Canvas. | doesn't | no |
| `canvas_shell_create.py` | Creates an assignment, quiz, page or discussion that isn't in Canvas yet, places one in modules, or publishes it (through the course folder when it has the item). | directly in Canvas | yes |
| `canvas_sync.py` | Refreshes the course folder from Canvas, or updates Canvas from it, leaving alone anything changed in Canvas since the last refresh. | from the course folder | yes |
| `cb_snapshot.py` | Saves one dated zip of the course, Canvas's export plus the course folder, that Canvas can restore from. | directly in Canvas | yes |
| `clo_catalog_import.py` | Reads the course's learning outcomes from the institution's catalog and creates them as outcomes in Canvas. | directly in Canvas | yes |
| `content_fetch.py` | Reads a page or module as a student would see it, with answer keys left out. | doesn't | no |
| `course_dates.py` | Says when the course opens and closes to students, and whether that comes from the course or its term. | doesn't | no |
| `course_homepage_build.py` | Builds the course home page from a schedule file into the course folder, and updates Canvas with it. | from the course folder | yes |
| `course_mirror.py` | Makes a second Canvas course match this course folder, matching items by title. | in another course | yes |
| `export_imscc.py` | Exports the course from Canvas as a Common Cartridge file. | directly in Canvas | yes |
| `grader_quiz_mirror.py` | Copies New Quizzes as unpublished Classic Quizzes so each student's answers can be read for grading. | directly in Canvas | yes |
| `grading_scheme_setup.py` | Creates a grading scheme in Canvas and reads it back; makes it the course's scheme through the course folder. | directly in Canvas | yes |
| `group_set_random.py` | Makes a group set with random groups, keeping past groupmates apart if asked, or adds students without a group to one. | directly in Canvas | yes |
| `imscc_adjust_dates.py` | Moves every date in a Common Cartridge file by a number of days, for a new term. | doesn't | no |
| `imscc_record.py` | Writes the course folder's edits back into its Common Cartridge file. | doesn't | no |
| `module_item_move.py` | Moves a module item to another place in its module or to another module, or takes it out of its module while its content stays in the course. | directly in Canvas | yes |
| `module_remove.py` | Removes one whole module from a course, while the work in it stays in the course. | directly in Canvas | yes |
| `module_settings_sync.py` | Sets module prerequisites and requirements through the course folder; for another course, directly. | directly in Canvas | yes |
| `module_structure_diff.py` | Shows where the Blueprint's and the Master's module prerequisites and requirements differ. | doesn't | no |
| `new_quiz_crud_probe.py` | Checks, in a sandbox course, that a New Quiz can be created, read, changed and removed. | directly in Canvas | yes |
| `offline_import.py` | Brings a Common Cartridge export into the course folder for editing offline. | doesn't | no |
| `peer_review_assign.py` | Makes each group member a peer reviewer of their groupmates on an individual assignment. | directly in Canvas | yes |
| `peer_review_setup.py` | Creates a peer-reviewed assignment with a rubric for the ratings. | directly in Canvas | yes |
| `question_bank_find.py` | Finds text (a broken link, say) in the course's question banks and quizzes, shows the quizzes drawing from each bank, and saves the banks to the course folder. | doesn't | no |
| `question_bank_update.py` | Fixes text in a question bank by importing a corrected copy and moving the quizzes drawing from it to the copy. | directly in Canvas | yes |
| `quiz_assign_to.py` | Limits a published Classic Quiz to selected students or sections, or removes all Assign To targets so nobody can see it. | directly in Canvas | yes |
| `rubric_clone_without_criterion.py` | Changes a shared rubric for some assignments only, by giving them a copy without one criterion. | directly in Canvas | yes |
| `sandbox_new_quiz_fixtures.py` | Adds or removes a sample New Quiz in a sandbox course for testing. | directly in Canvas | yes |
| `sync_to_new.py` | Builds a new Canvas course from this course folder, for a new term or when the old course is gone. | in another course | yes |
| `toolkit_settings.py` | Shows and changes how the toolkit behaves in this course: automatic mode, automatic updates, update reminders and update pings. | doesn't | yes |
| `update_reminder.py` | Asks whether to update Canvas when course changes are waiting in the course folder. | doesn't | no |
| `validate_blueprint_sync.py` | Checks that the Course Sections match the Blueprint after they were updated from it. | doesn't | no |
| `validate_imscc.py` | Checks a Common Cartridge file for problems Canvas would skip without saying so on import. | doesn't | no |
<!-- /canvas-toolbox:tools -->

<!-- GENERATED by lib/tools/generate_adapters.py from skills/course-build/SKILL.md — do not edit this copy directly; edit the canonical file and regenerate. schema_version: 1 -->

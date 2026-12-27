---
name: course-build
description: Use for building and syncing Canvas course CONTENT — mirroring a course to/from local files (canvas_sync --pull / --update / --build), updating the Blueprint from the Master and Course Sections from the Blueprint (blueprint_sync), module prerequisites/completion settings (module_settings_sync), multi-course orchestration, and offline (.imscc) editing. Load this when the task is "make Canvas match the course folder" or "update the Blueprint and Course Sections" — NOT grading and NOT read-only auditing.
---

# Course Build (CI / sync)

Manage Canvas course content as code: mirror to local files, edit locally, and update
Canvas with the approved changes through the Canvas REST API.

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
2. **If they edited in Canvas anyway:** refresh from Canvas (`canvas_sync.py --pull`)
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
Everyone card: edit the item's dates in the course folder and update Canvas. The other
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
while a decision is still open. This section is how the plan runs.

For supported course-design operations, save the reviewed plan as YAML in the course
folder, with quotes around every text: a colon in a title ("W02 Practice: Mean") breaks the
file without them. The format is:

```yaml
version: 1
title: "Week 1 redesign"
course_id: "1234"
door: two-way
blast_radius: "Course content in the Master course."
operations:
  - id: week-1-quiz
    summary: "Limit the Week 1 quiz to the intended audience"
    depends_on: []
    tool: quiz_assign_to.py
    args: ["--title", "Week 1 Quiz", "--section-id", "456", "--apply"]
    source_sha256: ""   # for a course-folder file: that file's SHA-256
    before: "The quiz is assigned to Everyone"
    expected: "Only that section can access the quiz"
    validate: "Read back that the quiz is visible only to its Assign To overrides"
    verify: "Read the quiz assignments back from Canvas"
```

Refresh the course from Canvas first, then write the plan. Preview it, show its complete details and the exact operation derived from each
writer's arguments, then after the instructor's yes run it with the previewed SHA-256.
If they already said yes to these same changes written out in full (`planning-interview`),
preview, check it shows exactly those, and run it without asking again.
Each dependency must refer to an earlier operation. A plan supports updates to exact
course-folder files, quiz assignments to Canvas Sections (not individual students), and new
Classic Quizzes (below). Each file's hash is part of the plan, so changing a file after review needs
a new preview and approval. Date changes in assignment files travel with that file.
The runner executes operations in order and stops at the first one that isn't done. Each
writer keeps its course guard and validation. Tell the instructor how each change ended,
in the runner's words: **done**, **not done** (and why), or **unsure**. The preview also
reads each item in Canvas: sort out anything it marks "In Canvas now" before you ask for
the yes. If an item changes in Canvas after that, the whole plan is refused and nothing is
sent. Refresh, update the plan to match, and ask for a new yes.

**New Classic Quizzes in a plan (#1055).** Put all the quizzes the instructor wants in one
plan, so one yes covers them. Each quiz takes two files in the course folder, a draft
(`"kind": "quiz"`; the settings are in `canvas_shell_create.py`'s own docstring) and its
questions (`{"questions": [...]}`, the format in `canvas_quiz_questions.py`, each with its own
`question_name`), and two or three operations:

```yaml
  - id: make-week-2-quiz
    tool: canvas_shell_create.py
    args: ["--draft", "drafts/week-2-quiz.json", "--module-id", "456789", "--apply"]
  - id: fill-week-2-quiz
    depends_on: [make-week-2-quiz]
    tool: canvas_quiz_questions.py
    args: ["--add", "drafts/week-2-questions.json", "--title", "Week 2 Quiz", "--apply"]
  - id: publish-week-2-quiz        # only if the instructor asked for students to see it
    depends_on: [make-week-2-quiz, fill-week-2-quiz]
    tool: canvas_shell_create.py
    args: ["--publish", "quiz", "--title", "Week 2 Quiz", "--apply"]
```

Every operation needs the other fields shown above; `source_sha256` is the draft's or the
questions file's, and `""` for publishing. Quizzes are created unpublished: say so, and list
publishing separately when you ask for the yes. Show the instructor every question the
preview lists, not just the count. Afterwards, refresh the course from Canvas so the course
folder has the new quizzes.

**If a plan stopped partway**, tell the instructor what's done and what isn't, fix the
cause, and with their yes run the same plan again with the same SHA-256. It reads Canvas
first and sends only what isn't there. It reads an unsure change back too;
if it still can't tell, look at that item in Canvas together, and never send it again to
find out. The runner saves the
reviewed plan, its hash, and every operation's result in a timestamped JSON file beside
the plan; `--json` prints the preview or the result for a program. Grading, student interventions, and writes outside Canvas stay in
their own workflows.

## One course per session

**One course = one folder = one `.env` = one IDE window.** At session start, read
`.env`, state which course ID(s) are in scope, and act on nothing else.

- A request that names or implies another course, or a working folder or `.env`
  that doesn't match: **stop and ask.** Do not switch, and do not "also" update the
  other course.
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
  instructor's explicit say-so, but one that is still **unpublished** goes ahead with a
  note (students can't see it yet). A **Blueprint child** course is refused even when
  unpublished: a change there can be overwritten when it's updated from the Blueprint.
  A per-student change (an accommodation) gets a note instead of a refusal.
- `module_settings_sync`'s `--yes` skips only its typed confirmation; the course check
  still runs (2.7.2). In the course folder for its course, `--apply` writes the plan
  into each matched module's `_module.json` and updates Canvas with it (#957). It
  stops first, sending nothing, if those modules have settings changes not yet in
  Canvas, if they were changed in Canvas since the last refresh, or if the folder
  doesn't keep their settings yet (refresh first). A module whose update didn't fully
  land gets Canvas's settings back in its file. It writes directly, and says why, for
  the Blueprint or a Course Section, for modules the folder can't hold (two sharing a
  folder, or a prerequisite title two modules share), and for renaming items
  (`--rename-match`; refresh afterwards). "Complete one" -> "complete all" is made in
  Canvas except in Canvas Career courses; the plan says so (#958).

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
(glossary: Changing Canvas). The tools below count calls, or items for the ones that
send several calls per item; the rule is the same.

`canvas_sync` does steps 1–3 itself since 2.15.0 (#445). It retries a read or an
update through a dropped connection, printing one "trying again" line per pause. It
never re-sends a create that may have reached Canvas. Its closing lines tell you what to say:
- **"Not done: N file(s)"**: those updates didn't go through. They stay marked as changed, and
  an update is safe to repeat, so running the update again sends only those.
- **"Unsure: N create(s)"**: Canvas may have made them before the connection dropped.
  Check Canvas (match by title) before running them again, or they may be duplicated.

Since 2.15.4, a file upload (`canvas_sync --upload`, and `sync_to_new` when it uploads
from local files) also sends the file again after a dropped connection. Canvas replaces
the earlier copy (same name, same folder), so a file never appears twice.

Since 2.21.1, `blueprint_sync --update` (master → blueprint) also retries through a
dropped connection and ends with **"Not done"** and **"Unsure"** lists, but its Unsure
advice differs from `canvas_sync`'s: **both lists are safe to run again** as they are.
Its only creates are a new page and its link into a module. When a reply to one is
cut, it looks for it (the page by title, the link in its module) after 5 and 20 seconds
instead of sending it again, and the next run looks first too, so nothing is made
twice. It follows the stop rule above, and lists what it didn't try.

Since 2.21.2, the peer review tools do the same. `peer_review_setup` looks for a
create whose reply was cut (the assignment by title, the rubric on the assignment)
instead of sending it again; on **Unsure** the same command is safe to run again.
`peer_review_assign` doesn't send a pairing again after a lost reply; its closing line
counts what's in Canvas from a read-back. It stops after 3 pairings in a row get no
answer, and says so if it couldn't read the pairings back. Running it again is always
safe: existing pairs are skipped, and Canvas gives back the same pairing (L45).

Since 2.21.3, `grading_scheme_setup` does the same. Canvas can't edit a scheme, so a
create whose reply was cut is looked for by title, never sent again; on **Unsure**
the same command is safe to run again. If it can't check for an existing scheme, or
can't count the scored work on an assignment it was asked to attach, it stops before
changing anything that depends on that check.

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
> **Name every item before you ask** (#816). Run `canvas_sync.py --status` first and tell
> the instructor each page or assignment the update will send, then ask. For one item,
> give its path as `--status` shows it (`canvas-copy/<folder>/<file>.html` or `.json`); a
> folder's whole name sends every changed item in it. A name that fits more than one item
> sends nothing and lists them. A yes covers what you named: in automatic mode it runs without a
> click, so an update that sends more than you named sends it unasked. If a tool says
> automatic mode is on, tell the instructor once; "turn off automatic mode" is
> `automatic_mode.py --off`.

**Which file to edit.** Only a page is built from its Markdown.

| Item | Edit | Then |
|---|---|---|
| Page | its `.md` in `course-text/` | `canvas_sync.py --build`, then update Canvas |
| Assignment, Classic Quiz, discussion | its `.json` in `canvas-copy/` (the text is `description` or `message`) | update Canvas |
| A Classic Quiz's questions | its `.questions.json` in `canvas-copy/` | update Canvas |
| New Quiz | its `.newquiz.json` in `canvas-copy/` (the text is `instructions`); its dates are in the `.json` | update Canvas |
| Syllabus | `canvas-copy/syllabus.html` | update Canvas |

The `.md` beside an assignment, quiz or discussion is a reading copy: an edit there never
reaches Canvas.

| Task | Tool |
|---|---|
| Mirror one course (pull/update/build) | `canvas_sync.py --pull` / `--update` / `--build` |
| Master → Blueprint propagation | `blueprint_sync.py` |
| Validate a blueprint sync | `validate_blueprint_sync.py` + `blueprint_exception_report.py` |
| Module prerequisites / completion | `module_settings_sync.py` |
| Keep assignments open: set the Until (and due) date on them AND every override | `assign_to_dates.py --title-prefix "2 --" --until 2026-12-17` (preview) → `--apply`; a student's or group's date never gets earlier; `--only-later` keeps every later date; `--remove-whole-course-override` drops an override covering everyone; same `--allow-enrolled` rule |
| Fix a question bank through the course folder | `canvas_sync.py --pull-banks` writes `question_banks/<bank>.bank.xml` for each bank the quizzes draw from; edit it, then `--update` imports it as a new bank, moves the quizzes, and lists the old bank to delete once taken quizzes are saved (#1002) |
| Fix text in a question bank the course folder doesn't keep: import a corrected copy, move the quizzes to it | `question_bank_update.py --bank-id <id> --find "<old>" --replace-with "<new>"` (preview) → `--apply`; a taken quiz still needs Save in Canvas, and the old bank stays until then (L57); same `--allow-enrolled` rule |
| Find text (a broken link) in question banks and quizzes, and save the banks (read-only) | `question_bank_find.py --find "<text>" [--replace-with "<new>"] [--save]` |
| Who an assignment is assigned to, and each override's dates (read-only) | `assign_to_report.py --assignment-id 1,2` / `--module "<title>"` / `--title-prefix "2 --"` |
| Create a custom grading scheme, optionally attach it to assignments | `grading_scheme_setup.py --preset performance-tiers [--assignment-ids 1,2] --apply` (or `--title ... --tiers ...`) |
| Change an existing assignment's peer-review settings (on, how many each, anonymous, when reviews are assigned) | edit `peer_reviews`, `automatic_peer_reviews`, `peer_review_count`, `anonymous_peer_reviews`, `peer_reviews_assign_at` in its file in the course folder, then `canvas_sync.py --update <file> --summary "<one line>"`. A refresh writes them only for a peer-reviewed assignment (a manual one has no count or assign date). `"peer_reviews": true` turns it on, only for a text entry or file upload assignment (L22); `false` turns it off, and removing the fields leaves Canvas's alone. Canvas moves an assign date that isn't after the due date to the due date. A graded discussion's peer review isn't in its file (#979) |
| Create a peer-review assignment + peer rubric (unpublished) | `peer_review_setup.py --title ... --criteria "Prepared?:yesno;Effort:1-5" --apply` — enrolled course needs `--allow-enrolled`, only on the instructor's explicit say-so |
| Pair group members as peer reviewers of each other (counts-only output) | `peer_review_assign.py --title ... --group-set-id N --apply` — same `--allow-enrolled` rule; re-run after late submissions or group changes |
| Remove a criterion from a shared rubric for some assignments only | `rubric_clone_without_criterion.py --rubric-id N --drop "<criterion>" --move <aid>,<aid>` (preview) → `--apply`; same `--allow-enrolled` rule as above. Refuses an assignment that already has rubric scores. |
| Report per-student peer rating averages (read-only, user_id-keyed, no names) | `peer_review_summary.py --title ... [--csv out.csv]` |
| Multi-course wrapper | `sync_context.sh` |
| Structural audit after updating Canvas | `course_quality_check.py` *(then hand off to the `audit` skill)* |

**Always run `course_quality_check.py` after updating Canvas** to catch duplicates, floating
items, and date-window problems the write may have introduced.

## Canvas API write lessons that bite content sync

The full catalog is [`lib/agents/knowledge/canvas_api_lessons_learned.md`](../../lib/agents/knowledge/canvas_api_lessons_learned.md).
The ones that matter here:

- **Module prerequisites & published state are FORM-ENCODED, not JSON** (L1, L2) —
  a JSON payload silently no-ops.
- **Module settings go through the course folder** (#956): each module's `_module.json`
  holds its `prerequisites` (module titles), `require_sequential_progress`,
  `requirement_mode` and each item's `completion_requirement`. Change them there, and
  the course's update sends them and reads them back. Canvas answers 200 and drops a
  later module as a prerequisite, a graded requirement on an ungraded item, and
  "complete one" in most courses (L62), so the update doesn't send the first two
  ("Not tried", with the reason) and reports the third as "Not done". `--pull
  <module>/_module.json` brings one module's settings back from Canvas.
- **Rename a module through the course folder**: change `"title"` in its `_module.json`
  and update Canvas (`canvas_sync.py --update <module folder>/_module.json`). The
  status check lists it as `[Module title]`. The update sends it after every module's
  settings, reads it back, and says Done / Not done / Unsure / Not tried. It isn't
  tried when another module has that title or would get the same folder name, or when
  the module was renamed in Canvas since the last refresh (`--overwrite` on the
  instructor's say-so). Afterwards refresh the course (`canvas_sync.py --pull`): the
  refresh moves the module's folders in the Canvas copy and the course text to the
  name the new title gives, files and all, as it does for a module renamed in Canvas.
  Then run `course_quality_check.py`. A prerequisite in another module's file may
  name the module by its new title in the same update, and a chain of renames (Week 2
  to Week 3, Week 1 to Week 2) goes through one update and one refresh.
  A rename in the Master doesn't reach the Blueprint: updating the Blueprint from the
  Master finds each module by title and skips one it can't find. No tool renames the
  Blueprint's module yet (the Blueprint copy is `blueprint_sync`'s, which doesn't send
  titles), so rename it in Canvas, or offer to request that as an enhancement. Then
  refresh the Blueprint copy (`blueprint_sync.py --pull`) before updating the
  Blueprint from the Master (`blueprint_sync.py --update`).
- **Date writes need the `due_at`/`lock_at`/`unlock_at` trio** (L3); discussions use
  `todo_date`, not `due_at` (L7).
- **`late_policy` PATCH is admin-only** — 403 for teacher tokens (L4).
- **Classic quizzes have two IDs** (`quiz_id` + `assignment_id`); `points_possible`
  reads 0 until questions are sent (L5, L6). A quiz's `grading_type` is stored on
  its linked Assignment: shell creation sets it there, and quiz updates in the course
  folder carry it through `assignment_id`.
- **NewQuiz / ExternalTool items use a separate REST surface** (L8) — the toolkit
  pulls `.newquiz.json` sidecars and `--update` writes their settings and question
  items back (on by default; `CANVAS_SYNC_ALLOW_NEWQUIZ_WRITE=false` opts out,
  deletions need `CANVAS_SYNC_ALLOW_NEWQUIZ_DELETE=true`). Stimulus/Bank/BankEntry
  items are read-only.
- **Updating Course Sections from the Blueprint again can spawn `-N` slug orphan Pages
  and silently revert a Course Section's page bodies** (L13, L14) — `blueprint_orphan_pages.py` detects both.
- **Page title collisions auto-suffix** `-2`/`-4` (L15).

Adding content is a **two-step** operation (course item + module item) — a page/
assignment isn't visible to students until it's also a module item.

New items are created **unpublished** and matched by **title**, never by id (#349):
`canvas_shell_create` makes one, `--place` puts it in modules, and `--publish` publishes
it once the instructor has checked it (2.21.15). When the course folder has the item
(after a refresh), `--publish` marks it published there and sends it with the course's
update (#920). It stops if the course folder has changes to the item that Canvas doesn't
have yet: update Canvas with those first, so students see what the instructor checked.
An item the course folder doesn't have yet (or a New Quiz) is published in Canvas
directly, and the run says so.

For a published Classic Quiz, `quiz_assign_to.py --title "Exact title" --clear`
previews and removes its current overrides, then keeps `only_visible_to_overrides`
on so nobody becomes assigned. Add repeatable `--student-id` or `--section-id` values
to assign selected students or sections later; existing overrides stay in place.
It stops only if Canvas lists Differentiated Assignments as a course feature that is
turned off; Canvas retired that switch in 2016, so it is normally not listed and Assign
To is always on. Every run previews the course and quiz, and `--apply` reads the
visibility, publication state, and targets back from Canvas.

To move an item to another module, `module_item_move.py --title "Exact item title"
--from-module "Module title or ID" --to-module "Module title or ID"` (optionally
`--position N`); `--remove` instead takes it out of the module and leaves its content in
the course. It stops unless exactly one item has that title in that module, and
`--apply` reads back where the item is. Updating Canvas from the course folder doesn't
change which module an item is in, so refresh from Canvas (`canvas_sync.py --pull`)
afterwards, then run `course_quality_check.py`.

## Offline mode (v1.7)

Tools read Canvas's copy, `canvas-copy/` (from `canvas_sync --pull` or `offline_import` of a
`.imscc`) and run identically online/offline. Offline, the `.imscc` is what goes back
to Canvas; `canvas-copy/` is the working folder. `imscc_record` patches your edits there back
into the sidecar `.imscc` faithfully (quiz questions / files / LTI preserved
byte-for-byte) for re-import via the Canvas UI.

## Quick command map

| Ask | Command |
|---|---|
| "Refresh the course from Canvas" | `canvas_sync.py --pull` |
| "Refresh a named reference Master into its own folder" | Set a named `*_REFERENCE` course ID in `.env`, then run `canvas_sync.py --pull-reference <NAME> --destination <folder>`. This reads Canvas into a separate local mirror and never changes the session's primary course ID or writes to Canvas. |
| "Update Canvas with my changes" | `canvas_sync.py --update --summary "<one line: what changed>"` |
| "Update the Blueprint from the Master" | `blueprint_sync.py` |
| "Fix module prerequisites" | `module_settings_sync.py` |
| "Fix the broken link in a quiz question" | `question_bank_find.py --find "<old link>" --replace-with "<new link>"`: for each match it shows where it is, the text before and after, and a link that opens the question in Canvas. No Canvas API changes a bank question, so give the instructor those changes to make there; one change in the bank reaches every quiz drawing from it the next time a student starts it, with no quiz to save (#888). Offer this first. If the instructor wants it done for them, `question_bank_update.py` imports a corrected copy and moves the quizzes, but each quiz students have taken must then be saved in Canvas (L57) |
| "A student can't see / open an assignment" | `assign_to_report.py` first: an override's dates win over the assignment's own, so its own Until isn't when students' work closes |
| "Keep these open through Wednesday night" | `assign_to_dates.py ... --until <date>`: changing only the assignment's own Until (as `canvas_sync` does) leaves an override's earlier Until in place |

<!-- canvas-toolbox:tools (generated from agent-packages/*/manifest.yaml by package_catalog.py: edit the manifests, not this table) -->
## Tools for this kind of work

What each tool does for the course, how it changes Canvas (from the course folder, directly, or in another course), and whether it asks the instructor first every time (a tool that changes Canvas asks before each change).

| Tool | What it does | How it changes Canvas | Asks first, every time |
|---|---|---|---|
| `assign_to_dates.py` | Sets the Until (and due) date on chosen assignments and on every override, through the course folder for an assignment it holds, so the dates students get are the ones asked for. | directly in Canvas | yes |
| `assign_to_report.py` | Shows who each assignment is assigned to and the dates each override gives, counting students, never naming them. | doesn't | no |
| `blueprint_orphan_pages.py` | Finds pages left duplicated or broken in Course Sections after they were updated from the Blueprint, and repairs them. | directly in Canvas | yes |
| `blueprint_presync_check.py` | Checks that the Blueprint's items are locked as expected before Course Sections are updated from it. | doesn't | no |
| `blueprint_sync.py` | Updates the Blueprint so it matches the Master's course folder. | in another course | yes |
| `canvas_change_plan.py` | Applies one reviewed plan of supported course-content changes in order, stopping at the first failure. | directly in Canvas | yes |
| `canvas_pages.py` | Keeps an update of the Blueprint or a second Canvas course from creating a duplicate page. | in another course | yes |
| `canvas_quiz_questions.py` | Adds questions to a new Classic Quiz, or replaces or lists a quiz's questions, from a questions file in the course folder. | directly in Canvas | yes |
| `canvas_shell_create.py` | Creates an assignment, quiz, page or discussion that isn't in Canvas yet, places one in modules, or publishes it (through the course folder when it has the item). | directly in Canvas | yes |
| `canvas_sync.py` | Refreshes the course folder from Canvas, or updates Canvas from it, leaving alone anything changed in Canvas since the last refresh. | from the course folder | yes |
| `cb_snapshot.py` | Saves one dated zip of the course, Canvas's export plus the course folder, that Canvas can restore from. | directly in Canvas | yes |
| `clo_catalog_import.py` | Reads the course's learning outcomes from the institution's catalog and creates them as outcomes in Canvas. | directly in Canvas | yes |
| `content_fetch.py` | Reads a page or module as a student would see it, with answer keys left out. | doesn't | no |
| `course_homepage_build.py` | Builds the course home page from a schedule file into the course folder, and updates Canvas with it. | from the course folder | yes |
| `course_mirror.py` | Makes a second Canvas course match this course folder, matching items by title. | in another course | yes |
| `export_imscc.py` | Exports the course from Canvas as a Common Cartridge file. | directly in Canvas | yes |
| `grader_quiz_mirror.py` | Copies New Quizzes as unpublished Classic Quizzes so each student's answers can be read for grading. | directly in Canvas | yes |
| `grading_scheme_setup.py` | Creates a grading scheme in Canvas and reads it back; makes it the course's scheme through the course folder. | directly in Canvas | yes |
| `imscc_adjust_dates.py` | Moves every date in a Common Cartridge file by a number of days, for a new term. | doesn't | no |
| `imscc_record.py` | Writes the course folder's edits back into its Common Cartridge file. | doesn't | no |
| `module_item_move.py` | Moves a module item to another module, or takes it out of its module while its content stays in the course. | directly in Canvas | yes |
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
| `update_reminder.py` | Asks whether to update Canvas when course changes are waiting in the course folder. | doesn't | no |
| `validate_blueprint_sync.py` | Checks that the Course Sections match the Blueprint after they were updated from it. | doesn't | no |
| `validate_imscc.py` | Checks a Common Cartridge file for problems Canvas would skip without saying so on import. | doesn't | no |
<!-- /canvas-toolbox:tools -->

<!-- GENERATED by lib/tools/generate_adapters.py from skills/course-build/SKILL.md — do not edit this copy directly; edit the canonical file and regenerate. schema_version: 1 -->

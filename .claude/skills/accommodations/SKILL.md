---
name: accommodations
description: Use for per-student interventions in Canvas — SAS/disability accommodations, quiz time extensions, late-work grace, assignment/date exemptions, group-override recalculation, and submitting on a student's behalf. All are keyed by an opaque --deid-code or --user-id the INSTRUCTOR supplies (you never look up the name). Load this when the task is "give student X extra time / late grace / an override / an exemption", NOT grading and NOT course content.
---

# Accommodations & student interventions

**Goal:** the student gets exactly what the instructor decided, on their own dates, and nobody
else's dates or grades change.

Per-student operational actions an instructor directs: accommodations, extensions,
grace, overrides, exemptions. These write to Canvas and are always **instructor-
initiated for a specific student**.

> The **constitution** (AGENTS.md) binds you: the instructor looks up the student
> in the local `.deid_master.csv` and hands you ONLY the opaque `deid_code` or
> numeric `user_id`. You use it as-is — **no re-identification, never a name.**

## The identity contract

Every tool here accepts `--deid-code <S-XXXXXX>` or `--user-id <n>` directly. You do
**not** read `.deid_master.csv` to "look up" the student: it's local only, and reading it
is a FERPA violation. If the instructor says "give Ada (fake name) a time extension," ask
them for Ada's deid_code or user_id; you never resolve the name yourself. If they don't know it,
offer to open the student list on their own screen (`deid_master_view.py`, in the background) so
they can copy it to you; in Canvas, it's the number after `/users/` on the student's page.

Output discipline: ✅ "Applied 1.5× time for deid_code S-68BC40" · ❌ "…for Ada."

## Tools

| Intervention | Tool |
|---|---|
| Quiz time extension (e.g. 1.5× / 2× on timed quizzes) | `student_quiz_time_extension.py --deid-code <code> --multiplier 1.5 --all-timed --apply` — covers Classic Quizzes and New Quizzes. The number is the whole time: "time and a half" is 1.5, double time is 2. Tell the instructor the minutes the preview shows ("30 minutes becomes 45") before asking for their yes. Above 2, ask them whether that number is right; only then add `--confirm-multiplier <the same number>`. Canvas can't be asked whether a New Quiz accommodation applied: confirm on the quiz's Moderate page or in Student View, once the student has an attempt available |
| Time extension or extra attempt on one New Quiz | `student_quiz_time_extension.py --deid-code <code> --new-quiz-id <assignment id> --multiplier 1.5 [--extra-attempts 1] --apply` (no `--manually-unlock` / `--extend-from-end-at`: Classic Quizzes only) |
| Extra quiz attempt / manual unlock (one quiz) | `student_quiz_time_extension.py --deid-code <code> --quiz-id <id> --extra-attempts 1 [--manually-unlock] [--extend-from-end-at <min>] --apply` — Canvas can't delete a classic submission; check the quiz's score-keeping policy (highest vs latest) to know whether the old attempt still counts |
| What extra time and attempts a student already has | `student_quiz_time_extension.py --deid-code <code> --check` (every quiz, or one with `--quiz-id`) — only looks. New Quizzes, and time counted from a quiz's end date, can't be checked: say so, never "missing" |
| Late-work grace / reopen past-due assignments | `student_late_accommodation.py --deid-code <code> --from-days-ago 14 --apply` |
| SAS / disability-office accommodation dispatcher (processes letters) | `apply_sas_accommodations.py --apply` |
| Exempt a student from an assignment by date | `exempt_by_date.py …` |
| Excuse one student from specific assignments | `exempt_by_date.py --user-id <id> --assignment-ids <id>[,<id>] --apply` — refuses the Test Student, an inactive student, or someone not in the course (#443) |
| Student can't submit / override not taking effect / force recalc | `fix_group_override_recalc.py --course-id <id> --student-id <id>` |
| Submit an artifact on a student's behalf | `submit_on_behalf.py …` |

## Discipline

- **An accommodation is its own Assign-to card (#894).** Extra time or a late grace for
  one student, or a few, is a new Assign-to card on the assignment for just them, never
  a change to the Everyone card (the class's dates) or to a card other students share.
  `student_late_accommodation` already works this way: each student gets their own
  card, and a shared card is left as it is (#510, #511). If the instructor means the
  whole class, it's a class change, not an accommodation: the course-build skill
  (edit the Everyone card). When you report what changed, give the student's dates and
  the class's separately; never one card's dates as the class's.
- **A `[WARN]` about a module means the student still won't see the change.** A module that opens later wins over an earlier Available from, and a module whose prerequisites the student hasn't finished stays locked (lesson L37). Canvas has no per-student module dates, so tell the instructor the two options the tool names: change the module's Lock until date for everyone, or move the item. The line "the student needs to finish …" names where a chain of locked modules starts. The change is still written; it takes effect when the module unlocks.
- **`--apply` is the write gate.** Every tool defaults to a preview; nothing reaches
  Canvas until `--apply`. Preview first, confirm the target student + change, then apply.
  The preview says when the student isn't in this course (#1098): stop, and ask which course
  they're in (usually a Course Section, not the Master).
  In Claude Code the run asks the instructor (a permission prompt saying what changes for
  one student, never named). In any other AI tool, say in plain words what will change and
  wait for a plain yes in chat before running it with `--apply` (2.20.1).
- **`canvas_course_guard` runs, set for an intervention** (#475), in `exempt_by_date`,
  `student_late_accommodation`, `student_quiz_time_extension` and `submit_on_behalf`.
  The course the student is enrolled in (often a Blueprint-child Course Section) is
  the normal target, so it
  proceeds with no `--allow-enrolled`. When the course has students it prints one
  line naming the course and its enrollment: read it before you report the change. No
  line means the course has no students (likely the wrong course: stop and ask). If
  the guard couldn't check the course with Canvas, it refuses and nothing is changed
  (since 2.17.1, #535): try again in a few minutes. Since 2.21.9 (#445) it tries 4
  times first, so one dropped connection no longer stops the run; when Canvas is down
  that can take up to about 1½ minutes per read before it gives up (a preview too). It **refuses** `--apply` from a
  folder opened above several courses. These tools write to `CANVAS_COURSE_ID`; never
  set it on the command line to reach another course.
  `fix_group_override_recalc` runs it too (#502), for a student or a group. It
  writes on a plain run (`--dry-run` previews), so a plain run is the guarded write.
  It takes `--course-id` on the command line, so the guard also **refuses** a course
  outside this folder's `.env`; `CB_COURSE_SWITCH=<id>` is only for the instructor's
  explicit say-so.
- **Dropped connections** (since 2.21.6, #445): `exempt_by_date` retries each excusal,
  and one that still gets no answer is read back: if that fails too, it's listed as
  **Unsure** (it may have landed; check the gradebook), not as not done. It stops after
  3 assignments in a row get no answer, and ends with **Not done**, **Unsure** and
  **Not tried** lists by assignment: tell the instructor which, and that running the
  same command again is safe. `--undo` works since 2.21.6; before, it stopped on Canvas's
  paging or left the work excused (lessons L46, L47).
- **Quiz time extensions and dropped connections** (since 2.21.7, #445):
  `student_quiz_time_extension` never sends an extension twice. A Classic Quiz
  extension whose reply was lost is read back from the student's quiz submission and
  counts as done only if everything it set shows there (lesson L48: an extension sets
  the values, so running it again can't stack time); one with `--extend-from-end-at`
  can't be read back. A New Quiz accommodation can't be read back at all (L38). Either
  way, an unconfirmed one is listed as **Unsure**: tell the instructor to check that
  quiz's Moderate page, or open it in Student View, before running it again. A read that fails
  stops the run with "Nothing was changed"; after 3 quizzes in a row get no answer it
  stops and lists what it didn't try. **Before trying an interrupted change again, run
  `--check` (#1085)** and tell the instructor, quiz by quiz, what is done, not done or
  unsure; then send only what's missing.
- **Late grace and dropped connections** (since 2.21.8, #445):
  `student_late_accommodation` never sends an override twice. One whose reply was lost
  is read back from the assignment's overrides and counts as done only if this run's
  override is there (its dates, for this student alone). An older override found
  instead is handled as when Canvas refuses a second one (#511): repaired, skipped or
  already in place. Not found: **Unsure**, so tell the instructor to check the
  student's dates in that assignment's Assign to. Running it again can't make a second
  override (lesson L49: Canvas keeps one per student per assignment). A `--remove`
  whose reply was lost and that comes back "not found" was removed. If the course's
  assignment list can't be read, the run stops with "Nothing was changed"; an
  assignment it can't read is not done, and after 3 in a row with no answer the run
  stops and lists what it didn't try.
- **Submitting on a student's behalf and dropped connections** (since 2.21.10, #445):
  `submit_on_behalf` never sends the submission or the comment twice (a second
  submission is a second attempt in the student's record; a second comment is a second
  copy, lesson L50). A lost reply is settled by reading the student's submission back.
  If it can't be confirmed it says **Unsure**: tell the instructor to check the
  student's submission (or its comments) in SpeedGrader before running it again. If
  it says the submission went through but the comment wasn't added, add the comment in
  SpeedGrader; don't submit again. A file upload whose reply was lost is sent again,
  which may leave an extra, unsubmitted copy in the student's files, the same as
  running it again would.
- **Canvas write lessons that bite here:** overrides + due-date changes need the full
  `due_at`/`lock_at`/`unlock_at` trio, and a group override sometimes needs a forced
  recalc before Canvas honors it (`fix_group_override_recalc.py`).

## Quick command map

| Ask | Command |
|---|---|
| "Give student X 1.5× on all quizzes" | `student_quiz_time_extension.py --deid-code <code> --multiplier 1.5 --all-timed --apply` |
| "Let student X submit late" | `student_late_accommodation.py --deid-code <code> --from-days-ago 14 --apply` |
| "Process the SAS letters" | `apply_sas_accommodations.py --apply` |
| "Student X still can't submit" | `fix_group_override_recalc.py --course-id <id> --student-id <id>` |

<!-- canvas-toolbox:tools (generated from agent-packages/*/manifest.yaml by package_catalog.py: edit the manifests, not this table) -->
## Tools for this kind of work

What each tool does for the course, how it changes Canvas (from the course folder, directly, or in another course), and whether it asks the instructor first every time (a tool that changes Canvas asks before each change).

| Tool | What it does | How it changes Canvas | Asks first, every time |
|---|---|---|---|
| `apply_sas_accommodations.py` | Applies the accommodations in a student's accessibility letter to the course's quizzes and assignments. | directly in Canvas | yes |
| `exempt_by_date.py` | Excuses one student from the assignments due before a date, or from the ones named. | directly in Canvas | yes |
| `fix_group_override_recalc.py` | Makes Canvas recalculate due date overrides that aren't reaching students. | directly in Canvas | yes |
| `student_late_accommodation.py` | Lets one student submit late on the assignments the instructor chooses. | directly in Canvas | yes |
| `student_quiz_time_extension.py` | Gives one student a time extension on timed quizzes. | directly in Canvas | yes |
| `submit_on_behalf.py` | Submits files for a student who couldn't submit them. | directly in Canvas | yes |
<!-- /canvas-toolbox:tools -->

<!-- GENERATED by lib/tools/generate_adapters.py from skills/accommodations/SKILL.md — do not edit this copy directly; edit the canonical file and regenerate. schema_version: 1 -->

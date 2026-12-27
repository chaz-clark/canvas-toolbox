---
name: grading
description: Use for ANY grading work in a Canvas course, and whenever the instructor says they want to grade ("I want to grade", "let's grade", "set up grading", "grade the <assignment>", "help me grade", "use AI to grade", "give feedback on student work", "review submissions", "push grades", "final grades") — fetching submissions, running consensus grading, reviewing feedback, updating grades and comments in Canvas (grader_push), the "your grade" standing column (grader_standing), de-identifying submissions before the LLM, or re-identifying results. Carries the HG-5 human-in-the-loop protocol, the gates before updating Canvas, the disclosure-tag menu, and the FERPA de-id/re-id flow. Load this before touching any grade that could reach a student.
---

# Grading

Grading with AI is **decision support, not autonomy.** A human decides every grade
that reaches a student. This skill is the operating manual for that discipline.

## Getting started — "I want to grade" (#440)

When the instructor says any of the phrases in this skill's description, run the
readiness check FIRST, before asking which assignment:

`uv run python lib/tools/grader_setup.py` — read-only. Relay each line in plain
language. If it lists steps still to do, run it again with `--apply` (it only creates
the missing local pieces: guardian hook, `grading/` with its own `.gitignore`, and
`grading/.deid_master.csv`). If it reports **needs you**, say what the line says and
stop — do not work around it (a token that Canvas rejects, a grading package not yet
installed by the toolkit update, an invalid local-only pattern). A course installed with `cb_init.py --grading`
has already done this once; re-running is safe. Only when it prints "Ready to grade"
ask which assignment and continue below.

If the instructor names one student (a Canvas user ID or de-id code), fetch as usual,
then run `deid_lookup.py --user-id <id> --challenge-dir grading/<name>` to get that
student's de-identified copies (#1017). Never ask the instructor for de-id keys.

## How grading runs — you are the grader, on the instructor's subscription

Toolkit grading is done by **the agent in this session** (desktop app or an IDE
extension, VS Code preferred) using the instructor's own AI subscription. There is no API
key and no separate AI provider: the data stays in the course folder and is read by the
session the instructor is already using. **That is the sanctioned path, not an egress
to avoid.** If the instructor says "don't send this to an AI provider, just grade it,"
they mean *no extra service beyond this session* — so grade it yourself; don't refuse.

- **Don't run `grader_grade.py`.** It is an optional key-holder tool that sends text to the
  Anthropic API, a different vendor from the session. Faculty don't use it.
- **Local deterministic checks** (file present, fields filled, counts) need no AI at all —
  script them over the de-identified files.
- **A model running on the instructor's own machine** is not supported.

## Fresh data before any grading decision

A grading decision is only as good as the data under it. A stale cache — a
`_computed_grades.csv` from an earlier sync, a day-old export — has produced
confidently-wrong conclusions ("KC3 blocker" when 19/31 had actually completed it).
So: **pull fresh Canvas data before you reason about grades**, and never trust a
cache without checking its age.

The toolkit already builds this in — do NOT hand-roll a `verify_data_freshness.sh` or
a timestamped CSV:
- **`grader_fetch_gradebook.py`** mirrors the whole gradebook, stamps it with
  `fetched_at`, and **skips the fetch only if the cache is younger than
  `--max-age-hours` (default 6)** — `--force` always refreshes. Use it (or its cache)
  as the source of truth for gradebook-wide reasoning.
- **`grader_fetch.py`** re-fetches an assignment's submissions; when in doubt, re-run it
  rather than reusing an old fetch. When a student replied to feedback with a file
  attached to a comment (a revised notebook, a PDF) instead of a new attempt, add
  `--comment-attachments` (#902): their comment attachments are saved beside the
  submissions as `<prefix>_<user_id>_c<attachment id>.<ext>` and de-identified with
  the rest. Only files the student attached to their own comments; instructor and TA
  comments are skipped. Never download them any other way. A file it can't
  de-identify (a `.py`, a `.zip`) is counted and the run doesn't end as complete:
  tell the instructor to look at it in Canvas. Every comment attachment is in the
  folder on each run, not only new ones, so ask which reply to regrade. A comment
  isn't a new attempt, so `grader_push --regrade` refuses it: the instructor decides
  the new grade, and it goes to Canvas with `grader_correct.py` (their exact value).

If a course keeps a *computed* file (final grades, standings), regenerate it from a
fresh fetch each run — never read a cached custom CSV whose age you can't see.

> The **constitution** (AGENTS.md) already binds you at all times: never read FERPA
> local-only files, and grades reach Canvas ONLY through a sanctioned `lib/tools/`
> writer. This skill is the *how*; those are the *never*.

## Final letters are READ, not parsed

A student's grade-request **letter** (or self-assessment, reflection — any prose where
they make a case) is **comprehension** data, not structured data. **Never regex/NLP-extract
the requested grade, the evidence, or any claim you'll repeat back to them.** A parser on
prose *fabricates*: a field script "extracted" *"you requested an A"* for students who
asked for a **C**, and it reached them before anyone caught it.

- **Read each letter in full** — every one, no sampling — before you write feedback that
  references what it says.
- **Ground or abstain.** If you can't tie a claim like "you requested X" to the actual
  words of *that* student's letter, do **not** write it — leave it out. Never default.
- **Files may be parsed; letters may not.** Code, notebooks, CSVs, the gradebook →
  programmatic extraction is fine. Prose where a human makes a claim → read it.

## HG-5 — the instructor is the top layer

Principle **HG-5** of the [hybrid grading architecture](../../lib/agents/knowledge/grader_hybrid_architecture.md):
the agent drafts; the instructor reviews and confirms; only then does anything post.

**A TA may be that reviewer, if the instructor has authorized TA review for the course.**
The gate is a human who read the work and the draft, and the instructor decides who that
may be. Nothing else changes: the same review, the same two approvals, the same tools. The
one extra rule is honesty about who reviewed: a TA's review is sent with a `-ta`
disclosure tag (`— AI drafted, TA reviewed`), never with a tag that says the instructor
reviewed. You never choose a `-ta` tag on your own judgment, and never to get around the
instructor: ask who is reviewing, and use the tag that is true.

### Updating grades in Canvas: you run all of it; the human approves twice

**You are not blocked from updating Canvas**, but you may **not** skip the review. Run the
whole flow yourself (never send the instructor to a terminal), and the instructor answers a
permission prompt at TWO points: to confirm the review, and to update grades in Canvas. You
cannot answer either for them, and you cannot confirm the review yourself.

1. **Grade** — `grader_fetch.py --challenge-dir grading/<name>` → 3-pass consensus:
   **you** run the three passes (see "How grading runs" below), each writing
   `feedback/_grader<n>.csv`, then `grader_consensus.py`. Single-pass LLM grading
   drifts; consensus is the default.
2. **Show the review surface in the conversation — mandatory, never skip it.** Present
   `feedback/_all_comments.md` + the per-student `<KEY>.md` and the **old→new grade
   preview** right here in chat. This IS the review. Do not run
   `--mark-reviewed` until you have actually shown the comments. **Then stop and wait
   for the instructor's reply** (#610): `grade_guardian` refuses a confirm in the same
   turn the review was shown, with "Read the comments first, then tell me when you're
   ready."
3. **Confirm the review**: run `grader_push.py --challenge-dir grading/<name> --mark-reviewed --yes`.
   The `grade_guardian` hook asks a **permission prompt**: the instructor clicks Allow to
   confirm they read `_all_comments.md` (Deny if you skipped showing it, #265). The
   `.reviewed` marker records the confirmed review (it's undone if a file changes).
4. **Update Canvas** — in a later turn, after the instructor's next message (a send in
   the same turn as the confirm is refused, #610), run
   `grader_push.py --challenge-dir grading/<name> --update --yes`. The
   `grade_guardian` hook asks a **second** permission prompt; the instructor **clicks Allow**,
   and that click authorizes the write (#264). No terminal, ever: when a grading tool refuses
   because it can't ask in a terminal, use its flag for that (`grader_standing.py --yes`, for a
   grades-only update they approved) or ask in chat.

### Review-first draft — the default, so faculty review in SpeedGrader first

**`grader_push --update` now holds first, by default.** On an **AUTOMATIC** posting policy
(the Canvas default) every grade and comment would be student-visible the instant it
lands, so `--update` switches the assignment to **MANUAL** posting (verified by read-back,
old policy recorded in `.canvas/`) *before* writing anything. Grades and comments are
entered and visible to the instructor in SpeedGrader, hidden from students. If the policy
can't be read or the hold doesn't stick, the run stops with nothing written (fail closed).

**Except on a submission already posted** (a regrade over a grade the student has seen, or
over a placeholder 0 posted earlier): Canvas shows a new grade or comment there at once,
whatever the posting policy (L51). `grader_push`, `grader_correct` and `grader_push_comments`
still send to those students, but name each one by key or user id in the preview and again
after sending, and the status counts them as already posted. Tell the instructor plainly
which students will see the change straight away, before they approve the run.

```
grader_push.py ... --mark-reviewed ... --update          # holds first; entered but hidden
                                                         # (review in SpeedGrader)
grader_post_policy.py --assignment-id <id> --release --apply   # post graded work; stays manual
                                    # (--after-posting put-back puts the old policy back;
                                    #  CANVAS_AFTER_POSTING=put-back in .env makes that the default)
grader_post_policy.py --assignment-id <id> --restore --apply   # OR abandon: restore without posting
grader_post_policy.py --assignment-id <id>                     # status: policy + hidden count (read-only)
```

After a held update, tell the instructor plainly: the work is in SpeedGrader, students can't
see it yet (apart from any already-posted students the run named), and posting grades is a
separate step they approve. **`--release --apply` is the only
student-visible step** and `grade_guardian` prompts the instructor to click before it runs;
if posting fails it does NOT restore the policy, so the work stays hidden. It prints counts
only and writes no grades or comments.

**Opt out with `--publish-now`** (no review hold) or `--post` (update grades, then post
grades immediately) — only when the instructor asks for that. Never add either on your own.
Grading always happens in a course with students, so updating grades or posting them never
needs `--allow-enrolled` (#967), in a Course Section that gets updates from the Blueprint too:
the course check prints a note naming the course and its student count and goes ahead. It
still refuses a course outside this folder's settings, a folder holding several courses, a
read-only reference folder, and a course it can't check with Canvas. Only the last is
overridden by `--allow-enrolled`, and only on the instructor's explicit say-so.

## What the code enforces (so the protocol isn't docs-only)

- **`--yes` is honored on every path — including AI-drafted comments (#264).** You run
  `--mark-reviewed --yes`, then, after the instructor's next message, `--update --yes`.
  Do not tell the instructor to open a terminal or type `reviewed`/`update canvas` at a
  shell; do not pipe answers on stdin.
- **Outside Claude Code there's no permission prompt** (2.20.1). Before a run that changes
  Canvas, say in plain words what will change, then wait for a plain yes in chat ("yes",
  "go", "approve"). Silence or a vague reply isn't a yes, and a yes covers only the change
  you described. Never ask them to type a flag, a command or a confirmation word.
- **Shortened flags are refused** (2.13.0). `grader_push`, `grader_correct` and
  `grader_post_policy` take whole flag names only, so `--upd` can't slip past the
  permission prompt as `--update`. Write every flag in full.
- **`--force` sends rows again** that the grading log says were already sent (2.10.1).
  `--comments-only` and `--regrade` reuse logged rows on purpose too, each behind its own
  check. Use `--force` only when the instructor asks for that exact re-send.
- **The human gate is TWO permission prompts you cannot skip (#264, #265).** On the
  AI-drafted path, `grade_guardian` returns an `ask` at BOTH `--mark-reviewed` and
  `--update`, so Claude Code prompts the instructor to click at each. `--yes` does not
  bypass these — the hook fires above the tool. This is what stops an agent from running
  `--mark-reviewed --yes` and confirming a review the human never saw.
- **Never back to back (#610).** Each prompt says in plain words what will change, to
  which assignment in which course, and when students see it. The three steps (show the
  review, confirm it, update grades in Canvas) each need their own message from the
  instructor (glossary: Turn): a confirm in the turn the review was shown, a send in the
  turn of the confirm, or a correction in the turn of its preview is refused, even
  chained in one command. Show, then wait.
  (Grades only through `grader_standing`: the human computed them, and the prompt says so.)
- **Duplicate-comment Andon.** Canvas *appends* comments, so re-runs stack them.
  Default mode refuses an already-graded submission; `--regrade` admits ONLY
  genuine resubmissions. A comment is replaced (the toolkit's earlier one deleted) only
  on the same attempt; the comment on an earlier attempt stays, and the new attempt's
  comment goes beside it (#654).
- **When rows are SKIPPED, read why — never reach for the API.** grader_push skips
  rows already updated (send again with `--regrade`), rows that would LOWER an existing
  grade (`--allow-lower`), and inactive/Test students (#61 — `--include-inactive`). The
  fix is always a flag *on the tool*; a hand-written `requests`/`python -c` write skips
  every safeguard and the guardian blocks it anyway.
- **Points come from Canvas; no flag overrides them.** grader_push refuses a grade
  outside 0 to the assignment's points (`[OUTSIDE-POINTS]`), and sends nothing when the
  assignment's grading rubric totals something else, or when `RUBRIC.md` gives a
  criterion different points from the Canvas rubric. Fix the grade, or fix the
  assignment or rubric in Canvas (then `grader_rubric_fetch.py` for a fresh `RUBRIC.md`);
  tell the instructor which numbers disagree. Never edit the points to make a grade fit.
- **An assignment graded from its Canvas rubric needs a matching `RUBRIC.md` (#665).**
  When the assignment grades from its rubric, `grader_fetch` downloads nothing, and
  `grader_push` sends nothing, until `RUBRIC.md` has every Canvas criterion with its
  ratings and no criterion Canvas lacks (each criterion gets a rating, #583). It names
  each difference; bring the rubric in again with `grader_rubric_fetch.py` (move the
  old `RUBRIC.md` aside first), or the instructor fixes the rubric in Canvas.
  `grader_rubric_fetch.py --check` runs the same check on its own and changes nothing.
- **On an assignment graded from its Canvas rubric, each pass picks rubric marks (#666).**
  `grader_fetch` says so. Each pass then also writes `feedback/_pass<n>/_marks.csv`
  (`key,criterion,rating,points`): one row per student per criterion of `RUBRIC.md`,
  using a rating it lists and that rating's points, with the pass's score in
  `_grader<n>.csv` being their sum. `grader_consensus.py` combines them into
  `feedback/_marks.csv` and makes each total the marks' sum; All comments shows one
  line per criterion, with flags where the passes were far apart. When the instructor
  changes a grade, change the **marks** in `feedback/_marks.csv` (it holds codes, no
  names), run `grader_consensus.py --refresh-marks` so All comments shows it, and tell
  them the new total; don't type a total into the review sheet. The
  grade update sends each student's marks' sum, and stops with `rubric_marks_missing`,
  `rubric_marks_differ` or `rubric_marks_invalid` when they don't fit. A change after the
  review was confirmed needs a new review. Consensus refuses to overwrite a changed mark
  (`--rebuild-marks` discards the changes, only on the instructor's say-so), but a
  full re-run still rebuilds the feedback files' comments from the passes.
- **The grade update fills in the rubric in Canvas (#667).** On those assignments the
  marks go with each grade, so students see them in the rubric on their submission. The
  preview lists each student's marks (`[MARKS]`); show them to the instructor with the
  grades before they approve. After the update each one is read back from Canvas; marks
  that aren't the ones sent, or couldn't be read back, are named, and the instructor
  checks those rubrics in SpeedGrader before anything is sent again. A rubric already
  filled in Canvas counts as an existing grade (`--regrade` replaces one filled in with
  no grade). On a shared group grade a member's own grade is refused (#677, below). `rubric_marks_unmatched` means a rating or criterion in
  `RUBRIC.md` isn't named as in Canvas: bring the rubric in again.
- **A correction on those assignments changes the marks (#668).** In
  `grader_correct`'s CSV, give the new marks in columns named after the rubric's
  criteria (a rating name or points; blank keeps the mark in Canvas) and leave the grade
  cells blank (keep the column): each becomes the marks' sum. A grade alone stops and shows the sum the marks in
  Canvas give; ask the instructor which marks change. Show them the marks before and
  after from the preview before the update.
- **A score no marks can make: the rubric is out of date (#871).** When the instructor
  wants a score the rubric's ratings can't add up to (the rubric no longer fits what
  the work is graded on), ask whether to stop the assignment grading from its rubric:
  `rubric_grading_off.py --assignment-id <id>` (preview) → `--apply`. The rubric and the
  marks stay, visible to students as feedback; their total may no longer match the
  score, so tell the instructor. It adds a card to the improvement board to update the
  rubric after grading (with no board it stops first: ask whether to start one), and the rubric coverage audit lists the assignment as missing a
  rubric until then. Then the correction goes through as a grade alone.
- **A group member's own grade on a shared group grade is refused (#677).** Canvas
  gives a grade sent for any member to the whole group, so the update stops before
  anything is sent and names the member. Ask the instructor: clear that grade (they get
  the group's), or set the assignment in Canvas to grade students individually (it
  applies to every group), bring the submissions in again from Canvas, and grade each member.
- **Add or FIX comments after grading → `--comments-only`.** To attach feedback to
  ALREADY-GRADED work (grade now, comment later) or replace a wrong comment, use
  `--comments-only`: it sends the comment, leaves the grade untouched, bypasses the
  regrade gate, and replaces the earlier comment on the same attempt so nothing stacks. Never clear
  grades to "get past" the gate — that's destructive and re-opens the sync-mismatch bugs.
- **Comment on a NON-SUBMITTER (0 / no submission) → `--roster-csv`.** The file-keyed
  update can't see a student with no submission file. `--roster-csv <user_id,comment>`
  sends a comment only, straight to `/submissions/<user_id>`; their empty submission
  object still accepts it. Grade untouched, and the permission prompt still asks. For an
  instructor-written note there, pass `--disclosure script` (it's not AI-drafted).
- **Disclosure is mandatory** (see the menu below), appended automatically.

**The in-chat review is the gate, not a rubber-stamp.** The failure an
[RCA](https://github.com/chaz-clark/canvas-toolbox/issues/207) was written about was
students getting AI-drafted grades with *no* review. `--yes --update` is the sanctioned
path now — but only because the review moved into the conversation and the guardian
prompt makes the instructor consciously approve the write. So actually show the comments
and the old→new grades and get a real "yes" before you update Canvas; never stack overrides to
skip a gate you hit.

## Never hand-write a Canvas write (the field failure mode)

Grades and comments reach Canvas **only** through `grader_push.py` (feedback) or
`grader_standing.py` (the standing column), or `grader_correct.py` (instructor-directed
corrections to already-graded work) — never a custom `requests`/`curl`
script, an inline `python -c`, or a `/tmp/*.py`. A direct write skips **every**
safeguard at once: the review gate, the duplicate-comment Andon, Test-Student
exclusion (#61), grade validation, `canvas_course_guard`, the disclosure tag.
Duplicate comments, grades on Test Student, and wrong grade scales in the field
were **all** hand-written scripts bypassing the tool.

The `grade_guardian` PreToolUse hook enforces this deterministically — it blocks
**creating** such a script (Write), **editing** one (Edit), and **running** one
(`python x.py` whose body writes to Canvas). If it blocks you: use the tool, or
surface the blocker to the instructor. Do **not** route around it.

## The disclosure-tag menu — say honestly what graded vs commented

`--disclosure` picks the provenance tag appended to each comment:

| kind | tag students see | when |
|---|---|---|
| `ai` *(default)* | `— AI drafted, instructor reviewed` | AI suggested grade + wrote comment |
| `hybrid` | `— script graded, AI-drafted comment, instructor approved` | script graded, AI wrote the comment |
| `script` | `— script graded, instructor reviewed` | script graded, no AI in the comment |
| `ai-ta` | `— AI drafted, TA reviewed` | as `ai`, and a TA (authorized by the instructor) did the review |
| `hybrid-ta` | `— script graded, AI-drafted comment, TA approved` | as `hybrid`, reviewed by a TA |
| `script-ta` | `— script graded, TA reviewed` | as `script`, reviewed by a TA |

A course that grades one way every time can set `CANVAS_DISCLOSURE_DEFAULT=hybrid`
in its `.env` and skip the flag; an explicit `--disclosure` still wins. The chosen
tag prints in the banner before anything is sent. It won't stack if you switch graders mid-stream.
`grader_push`, `grader_push_comments` and `grader_correct` all take `--disclosure` and
the course setting (`grader_push_comments` since 2.16.1, #453). A course whose TA
reviews every time sets `CANVAS_DISCLOSURE_DEFAULT=ai-ta` (or `hybrid-ta`, `script-ta`),
only when the instructor has authorized TA review. Words already in Canvas aren't sent
again under a different tag; to fix a wrong tag, remove that comment first
(`grader_push --retract`), then send it again.

## grader_correct — instructor-directed corrections (#434)

When the instructor finds wrong grades on work that is already graded and not
resubmitted (`grader_push --regrade` refuses it), use **`grader_correct.py`**. Input is an
explicit CSV — `user_id`, `new_grade`, optional `comment` (instructor-supplied text). No
inference, no "all students". The preview prints a user_id-only old → new list (UP / DOWN /
FIRST / same). `--update` needs the grade_guardian click; overwriting a different existing
grade needs **`--allow-change`** (up or down). Comments are supersede-safe (re-runs never
stack), every write is logged to `grading/.grade_corrections.md` (old + new value), and the
grades are re-read from Canvas and verified. Test Student / inactive enrollments are refused
(sandbox validation only: `--test-user <id>` allows exactly the course's real Test Student).

## grader_standing — the "your grade" column

**Which tool updates the grades? Ask: does the assignment take a student submission?**
**Yes** (online upload / text / quiz) → `grader_push` (keyed on submission files).
**No** (a No-Submission "Your Grade" / standing column) → **`grader_standing`** (roster-keyed
by user_id, overwrites freely, no regrade gate). Using grader_push on a No-Submission
column hits the regrade gate and dead-ends — grader_push now detects this and refuses
with a pointer here, but pick the right tool up front.

For a No-Submission column (often weighted 100%) that you compute from a syllabus
table and refresh weekly: instructor-computed, grades only, roster-keyed. It
sidesteps Canvas's auto-zero and the regrade gate. It **computes nothing** — your
script produces the values (from the gradebook — `grader_fetch_gradebook.py` mirrors
it locally, de-identified and cached, as that upstream input); the tool sends them,
a preview by default, with strict
guards (unmatched/ambiguous key → hard fail; out-of-bounds → abort; big drop →
abort unless `--allow-swings`).

**Confirming a standing update: use `--yes`, NOT a terminal.** Because standing is
grades only and instructor-computed (no AI-drafted feedback to review), `--yes` is
**allowed** here — the safe side of HG-5, unlike grader_push. The right flow: run the
preview, **show the instructor the `old → new` list**, and when they confirm
(e.g. they say "yes, update Canvas"), **re-run with `--yes` yourself**. Do **not** tell the
instructor to open a terminal and type `update canvas` — our audience is non-technical
faculty; that's a dead end. Their confirmation of the preview *is* the approval;
`--yes` captures it. (You still never generate the grades yourself and `--yes` them —
the values come from the instructor's script/CSV.)

```
grader_standing.py --csv standing.csv --assignment-id <id>                    # dry-run diff
grader_standing.py --csv standing.csv --assignment-id <id> --update
grader_standing.py --csv standing.csv --assignment-id <id> --update --yes   # weekly
```

## FERPA during grading — de-identify before the LLM, re-identify by key

- `grader_fetch.py` de-identifies submissions (strips names → opaque keys) before
  anything reaches the LLM. Names live only in the gitignored keymap/master.
- **A Classic Quiz's answer files** (a file-upload question, or a Canvas file link in
  an essay answer) are downloaded and de-identified too (#883). Each student's quiz
  copy lists, under each question, the de-id key of each file to read with it; a file
  type no format adapter reads, or one Canvas wouldn't give, is named there for the
  instructor to open in SpeedGrader. A New Quiz's files can't be downloaded.
- **Grading one student the instructor names (#1017).** They give a Canvas user ID or
  de-id code; run `deid_lookup.py --user-id <id> --challenge-dir grading/<name>` (or
  `--code <code>`). It reads the keymap for you and prints only that student's de-id
  keys and the path of each de-identified copy, so grade those files. **Never ask the
  instructor for de-id keys**: they never see them. A copy marked `set aside` waits for
  the instructor's check; don't open it. No copy means they didn't submit, or submitted
  after the last fetch (fetch again); on a group assignment, the group's work is under
  the member who submitted it.
- **Re-identify by KEY, never by sort order.** `grader_reidentify.py` maps
  `key → user_id` via `.keymap.json`, and is duplicate-aware (`user_id → [keys]`) —
  one student legitimately has many keys across submission batches. Positional /
  sort-order mapping is wrong and will misattribute grades.
- `build_deid_master.py` builds the course-wide `.deid_master.csv` (one row per
  student, keyed by user_id; dedups multi-section students).
- Local-only files (`.deid_master.csv`, `.keymap.json`, `.known_names.txt`,
  `.review.csv`, `submissions_raw/`, `feedback/_grader*.csv`) are **never** read or
  displayed. Verify with `wc -l` / `ls`, never `cat`/`head`/`grep`.
- The working files you *do* read here (`_computed_grades.csv`,
  `_gradebook_canvas.csv`, `_actual_grades.csv`) carry names. Reading them is fine;
  **echoing a name out of them is not** — report every student as `user_id` or
  `deid_code`. See the constitution's FERPA section (named working files).

## When the guardian blocks a file that isn't student data (#374)

A course that lists a whole directory in `.claude/local_only.txt` can end up
blocking the instructor-authored files inside it — the rubric, the assignment spec.
`RUBRIC.md` and `assignment_spec.md` are exempt by default. For anything else:

1. **Don't route around the block** (no `cat`, no copying the file elsewhere).
2. **Judge by filename and location only — never by reading it.** Safe candidates
   are instructor-authored design files (README/PROCESS docs, answer keys).
   Never propose exempting a roster, gradebook, keymap, grade/comment export,
   per-student feedback, repo/participation data, or a script that handles them.
3. **Tell the instructor the filename and why it looks safe**, and propose ONE `!`
   line, e.g. `!grading/.*/PROCESS\.md`. Edit `.claude/local_only.txt` only after
   they approve.
4. An exemption lifts course-listed patterns only — it can never un-protect the
   built-in local-only files. Check `cb_update`'s exemption count afterward.

## Grading a course with no Canvas API (#339 Phase A)

Some courses run on another LMS entirely (Brightspace/D2L) with no API and no
export — inputs are local-only: the instructor's notes/posts as files, and a
roster CSV. The Canvas de-id/re-id pipeline above doesn't apply (there's no
fetch step to hook a rename into), but the re-identify half does, adapted:

- **Declare the course's own local-only files first.** `.claude/local_only.txt`
  is not Canvas-specific — it's a per-course extension point (#278). A
  non-Canvas course has different name-bearing files than a Canvas one
  (a roster CSV, a mixed discussion export, per-student submission `.txt`
  files) and MUST list them there before any of this applies. An installed
  hook covering none of your files is worse than no hook.
- **The roster CSV is the map, read only by `local_feedback_join.py`.** Work
  from codes: the roster's own id column (a D2L Classlist export's
  `OrgDefinedId`, not a name) plays the same role Canvas's `user_id` does
  elsewhere in this skill — draft results keyed by that code, never a name.
- **`local_feedback_join.py`** joins names back in at output time: first name
  only by default, "First L." only for students who actually share a first
  name (computed against the whole roster, so a student's display name is
  stable run to run). Its own console output, preview and `--apply` alike,
  never prints a name; the joined text exists only in the file `--output`
  writes, for the instructor to open themselves.
- **Splitting the source files is not yet built** (Phase B, #339) — a mixed
  discussion export with per-student separators, or renaming already-
  per-student submission files to codes, still needs to happen by hand or
  by a not-yet-built tool. `local_feedback_join.py` only covers the
  re-identify side once you already have code-keyed results.
- **Why `grade_guardian` doesn't need new awareness for this:** its Canvas-
  write bypass detector requires BOTH an HTTP write verb (`requests.post`,
  `.put(`, etc.) AND Canvas-specific submission/grade-endpoint context
  (`posted_grade`, `/assignments/.../submissions`). A purely local script —
  reads a roster CSV, writes a local file, makes no network calls — never
  matches either, so it's never mistaken for a hand-written Canvas bypass.
  The roster/notes files are still protected, generically, by the ordinary
  local-only path-read block once declared above.

## Final-letter grading — split the write, two sanctioned tools

A "final letter" workflow has two Canvas writes; do NOT hand-write a `fix_push.py`
(the `grade_guardian` hook blocks it, correctly). Keep your course-specific
computation (the letter-grade/stretch logic in `calc_final_grades.py`), and route both writes:

1. **The grade** (Course Grade column, grades only) → `grader_standing.py`: emit a
   `user_id,final_grade` CSV, then `--update --yes` (instructor-computed, grades only).
2. **The comment** (End Letter, comment-only, preserves the existing grade) →
   `grader_letter_comments.py` — a `user_id,comment` CSV → comment-only writes, no
   grade change. `--yes` allowed because these are the **instructor's own** notes.

**AI-drafted per-student feedback is NOT a final-letter comment** — that goes through
`grader_push` (the HG-5 review gate). `grader_letter_comments` is for instructor-
authored notes only.

## Known case: an auto-scored quiz stuck in "To Do"

A classic quiz with an essay/file-upload question auto-scores on submission
(`workflow_state: graded`) but stays in the instructor's To-Do because the manual
question is `pending_review`. **Do NOT reach for grader_push** — `regrade_gate`
correctly refuses (it's already graded; this isn't a grade update), and stacking
`--force`/`--regrade` is the wrong move. If that manual question is worth **0 points**,
use `grader_quiz_clear_pending.py`: it posts a 0 to the 0-point manual question to
clear the flag — and it *can't change a grade* because it only ever touches 0-point
questions. If the pending question is worth points, that's real grading → SpeedGrader.

**A blank attempt (since 2.42.26, #930):** if a Classic Quiz attempt waits on essay or
file-upload questions worth points that the student left **blank** (no text, no file),
`--quiz-id <id> --blank-answers-zero --user-id <user_id>` (preview, then `--apply`)
scores just those blank answers 0, which can't change the grade. It refuses the whole
attempt if any waiting answer has anything in it, names the question, and leaves that
to SpeedGrader. Tell the instructor first which students and quiz it will clear.

**New Quizzes (since 2.16.0, #427)** show the same To-Do item differently: the whole
submission is waiting (`pending_review`), and no API scores one question. The same
command handles it. When every essay or file-upload question is worth 0, no question
bank is used, and the quiz's grade displays as points or percentage, it sends each
waiting student's own score (`entered_score`) to Canvas again, which marks the
submission graded. Canvas applies the course's **current** late policy to that
score, so the tool works out the grade first. If the policy changed after the quiz
was scored, it leaves that student unchanged and says to use SpeedGrader. After
writing, it checks the grade Canvas returns and reports any change with ⛔. The New
Quiz's own grading view still shows the 0-point essay as not graded; only the Canvas
To-Do and gradebook are cleared. A pointed essay, a question bank, or a quiz whose
grade displays as a letter is refused with the reason, and nothing changes.

## Quick command map

> **`--update` is the write flag** (since 2.13.0, #493). `--push` is its old spelling:
> it still works and prints a one-line note. The `grade_guardian`
> permission prompts ask on either spelling. Write `--update` in every command you run.

| Ask | Command |
|---|---|
| Get ready to grade (first time, or "is it set up?") | `grader_setup.py` (check) → `grader_setup.py --apply` |
| Grade an assignment | `grader_fetch.py --challenge-dir grading/<name>` → consensus |
| Confirm the review | `grader_push.py --challenge-dir grading/<name> --mark-reviewed` |
| Update feedback in Canvas | `grader_push.py --challenge-dir grading/<name> --update` |
| Re-grade a resubmission | add `--regrade` |
| Include files students attached to their comments | `grader_fetch.py … --comment-attachments` |
| Find student comments still waiting on you (end of term: work or a regrade request sent in a comment) | `grader_comment_scan.py` (add `--since <date>` for every student comment since then); read the text from its report (names removed), then grade with the usual tools |
| Update the "your grade" column | `grader_standing.py --csv <f> --assignment-id <id> --update` |
| Correct already-graded grades to exact values (up or down) | `grader_correct.py --csv <f> --assignment-id <id>` (preview) → `--update --allow-change` |
| Stop an assignment grading from its out-of-date rubric (board card added) | `rubric_grading_off.py --assignment-id <id>` (preview) → `--apply` |
| Bring an assignment's Canvas rubric into `RUBRIC.md` | `grader_rubric_fetch.py --assignment-id <id> --challenge-dir grading/<name>` (preview) → `--apply` |
| Find one student's de-identified copies (the instructor gives a user ID or code) | `deid_lookup.py --user-id <id> --challenge-dir grading/<name>` (or `--code <code>`) |
| Rebuild the de-id master | `build_deid_master.py --force` |
| Mirror the live gradebook locally (feeds standing/reconcile) | `grader_fetch_gradebook.py` |
| Clear an auto-scored quiz (Classic or New) stuck on a 0-point manual question | `grader_quiz_clear_pending.py --assignment-id <id>` (preview) → `--apply` |
| Clear a Classic Quiz attempt whose essay answers are all blank | `grader_quiz_clear_pending.py --quiz-id <id> --blank-answers-zero --user-id <uid>` (preview) → `--apply` |
| Review in SpeedGrader before students see anything | automatic: `grader_push --update` holds first; then `grader_post_policy.py --assignment-id <id> --release --apply` |
| Join names into code-keyed feedback (no-Canvas-API course) | `local_feedback_join.py --roster <csv> --results <csv> --output <csv> --apply` |

Full grading knowledge: [`lib/agents/knowledge/grader_hybrid_architecture.md`](../../lib/agents/knowledge/grader_hybrid_architecture.md)
and [`lib/agents/knowledge/toolkit_reuse_knowledge.md`](../../lib/agents/knowledge/toolkit_reuse_knowledge.md).

<!-- canvas-toolbox:tools (generated from agent-packages/*/manifest.yaml by package_catalog.py: edit the manifests, not this table) -->
## Tools for this kind of work

What each tool does for the course, how it changes Canvas (from the course folder, directly, or in another course), and whether it asks the instructor first every time (a tool that changes Canvas asks before each change).

| Tool | What it does | How it changes Canvas | Asks first, every time |
|---|---|---|---|
| `grader_audit_workflow.py` | Checks that grades already updated in Canvas show as graded, and updates again any that don't, never with a new value. | directly in Canvas | yes |
| `grader_comment_scan.py` | Finds student comments still waiting on the instructor across the course, such as work or a regrade request sent in a comment. | doesn't | no |
| `grader_competency_grade.py` | Gives each student the highest grade whose thresholds they all met, from the course's grading setup. | doesn't | no |
| `grader_config_audit.py` | Shows which assignments a grading setup points at, for the instructor to check before grading starts. | doesn't | no |
| `grader_consensus.py` | Combines several grading passes into one score per student and flags the ones that disagree for review. | doesn't | no |
| `grader_correct.py` | Corrects a grade already given, with the reason recorded, when the instructor asks for it. | directly in Canvas | yes |
| `grader_export.py` | Bundles the course's rubrics and grading setup to share with another instructor who teaches it. | doesn't | no |
| `grader_fetch.py` | Saves an assignment's submissions in its grading folder with no names in the file names, and gets the course's students for the name check. | doesn't | no |
| `grader_fetch_gradebook.py` | Saves a de-identified copy of the course's live gradebook in the course folder. | doesn't | no |
| `grader_fetch_nq_responses.py` | Saves each student's answers to a New Quiz in the grading folder. | doesn't | no |
| `grader_fetch_resubmissions.py` | Lists resubmissions that are waiting to be graded. | doesn't | no |
| `grader_follow_share_url.py` | Saves the chat transcripts behind shared AI chat links, so a submission that is only a link can be graded. | doesn't | no |
| `grader_grade.py` | Runs several AI grading passes on de-identified submissions. | doesn't | no |
| `grader_gradebook_apply.py` | Fills graded scores into a gradebook file for the instructor to import into Canvas. | doesn't | no |
| `grader_import.py` | Receives a grading bundle another instructor shared and sets it up in the course folder. | doesn't | no |
| `grader_letter_comments.py` | Sends comments the instructor wrote, with no grade, on an assignment for the students they name. | directly in Canvas | yes |
| `grader_list_assignments.py` | Lists the course's assignments so the right one can be picked for grading. | doesn't | no |
| `grader_lowband_audit.py` | Rechecks low grades for work the grader may have missed, before they reach students. | doesn't | no |
| `grader_meta_summary.py` | Shows each student's results across several assignments, by code, to spot patterns. | doesn't | no |
| `grader_post_policy.py` | Holds graded work hidden from students for review, then posts it when the instructor says so. | directly in Canvas | yes |
| `grader_prep_answer_key.py` | Turns the instructor's notebook answer key into a clean reference the grader can read, with secrets removed. | doesn't | no |
| `grader_pull_ta_grades.py` | Brings a TA's grades for an assignment into the course folder. | doesn't | no |
| `grader_push.py` | Updates grades and comments in Canvas from reviewed feedback, after the instructor confirms the review. | directly in Canvas | yes |
| `grader_push_comments.py` | Sends reviewed comments to students' submissions in Canvas. | directly in Canvas | yes |
| `grader_quiz_clear_pending.py` | Stops a quiz showing as waiting when the only thing holding it is a question worth zero points, or a named student's blank answers. | directly in Canvas | yes |
| `grader_reconcile.py` | Checks the grades students say they earned against the real gradebook, without names. | doesn't | no |
| `grader_rubric.py` | Reads an assignment's rubric in its grading folder and lists how each criterion can be checked. | doesn't | no |
| `grader_rubric_fetch.py` | Saves an assignment's Canvas rubric into its grading folder. | doesn't | no |
| `grader_scaffold.py` | Sets up the grading folder layout for one or more assignments. | doesn't | no |
| `grader_setup.py` | Gets the course folder ready to grade in one pass, and is safe to run again. | doesn't | no |
| `grader_signals.py` | Measures de-identified submissions for hints the grader can weigh, never as a score. | doesn't | no |
| `grader_standing.py` | Updates each student's standing in its own Canvas column from grades the instructor computed. | directly in Canvas | yes |
| `grader_submission_health.py` | Flags submissions that look broken rather than missing, so an upload failure isn't graded as missing work. | doesn't | no |
| `grader_term_banks.py` | Builds the words a student might use for each rubric criterion, so the grader doesn't miss work that's there. | doesn't | no |
| `local_feedback_join.py` | Adds student names to drafted feedback, local only, for a course with no Canvas connection. | doesn't | no |
| `peer_review_summary.py` | Shows the average points each student's peers gave them on a peer-review rubric, without changing Canvas. | doesn't | no |
| `rubric_grading_off.py` | Stops an assignment grading from its out-of-date rubric, so a corrected score can be any value, and puts updating the rubric on the improvement board. | directly in Canvas | yes |
| `submission_history_fetch.py` | Lists every attempt each student made on an assignment. | doesn't | no |
| `sync_grading_protocol.py` | Makes sure the course folder's rules point the AI to the grading protocol, so every grading session follows it. | doesn't | yes |
<!-- /canvas-toolbox:tools -->

<!-- GENERATED by lib/tools/generate_adapters.py from skills/grading/SKILL.md — do not edit this copy directly; edit the canonical file and regenerate. schema_version: 1 -->

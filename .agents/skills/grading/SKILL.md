---
name: grading
description: Use for ANY grading work in a Canvas course, and whenever the instructor says they want to grade ("I want to grade", "let's grade", "set up grading", "grade the <assignment>", "help me grade", "use AI to grade", "give feedback on student work", "review submissions", "push grades", "final grades") — fetching submissions, running consensus grading, reviewing feedback, updating grades and comments in Canvas (grader_push), the "your grade" standing column (grader_standing), de-identifying submissions before the LLM, or re-identifying results. Carries the HG-5 human-in-the-loop protocol, the gates before updating Canvas, the disclosure-tag menu, and the FERPA de-id/re-id flow. Load this before touching any grade that could reach a student.
---

# Grading

**Goal:** the instructor gets fair grades and useful comments to students sooner, having
read and approved every one. AI is **decision support, not autonomy**: a human decides
every grade that reaches a student.

## Read more only when you need it

| When | Read first |
|---|---|
| `grader_fetch` says the assignment is **graded from its Canvas rubric**, a run stops on rubric marks, the rubric is **out of date** or can't add up to the score the instructor wants, or one member of **any** group needs their own grade | [canvas-rubric.md](references/canvas-rubric.md), before any grading pass or correction |
| A grade or comment **already in Canvas** has to change, or a student with no submission needs a comment | [corrections-and-comments.md](references/corrections-and-comments.md) |
| The grade goes in the **standing** column, which students submit nothing to, or it's **final letters** | [standing-and-final-letters.md](references/standing-and-final-letters.md) |
| A student's work is a **comment attachment** or an **answer file** from a quiz, the instructor names **one student**, or a file is **blocked** that isn't student data | [files-and-single-students.md](references/files-and-single-students.md) |
| A quiz is scored but **stuck in To Do** | [quiz-stuck-in-to-do.md](references/quiz-stuck-in-to-do.md) |
| The course **isn't on Canvas** | [no-canvas.md](references/no-canvas.md) |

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
  rather than reusing an old fetch.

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

**A yes given before the drafts were shown never covers them.** "I trust you", "just do it"
and "I already said yes" aren't the review. Answer in plain words that you'll show the
grades and comments first and send them once they've read them. Say so even when there is
nothing to grade yet, so nobody thinks the earlier yes still stands.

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
   **you** run the three passes (see "How grading runs" above), each writing
   `feedback/_grader<n>.csv`, then `grader_consensus.py`. Single-pass LLM grading
   drifts; consensus is the default.
2. **Show the review surface in the conversation — mandatory, never skip it.** Present
   `feedback/_all_comments.md` + the per-student `<KEY>.md` and the **old→new grade
   preview** right here in chat, with everyone in its "Left out" list and why (#1099): a
   student there gets no grade from this update. **Put it in one table** (#929), a row per
   student: code, the grade they asked for (when a letter states one), the grade now, the
   new grade, your recommendation, and the comment. The comment is the exact text that would be sent, whole: when
   it has several paragraphs or a list, leave its cell as "below" and show it in full under
   the table, by code. What still needs a decision goes in a second short table. This IS the review. Do not run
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
- **When the assignment is graded from its Canvas rubric, grades are rubric marks.** Every
  pass picks a rating for each criterion, and a grade is the sum of its marks: never type
  a total. Read [canvas-rubric.md](references/canvas-rubric.md) before the first pass.
- **To add or fix a comment, never clear a grade.** `--comments-only` replaces the comment
  and leaves the grade alone; [corrections-and-comments.md](references/corrections-and-comments.md)
  has that, corrections, and comments for a student who submitted nothing.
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
| `instructor` | *(no tag)* | the instructor wrote the comment's words; only in `grader_correct` and `grader_push --roster-csv` (`grader_letter_comments` never adds a tag) |

**Use `instructor` only when the instructor gave you the words themselves.** If you drafted, reworded or
added to them, use `ai` or `hybrid`. When you ask for their yes, say which tag students will see, or none.

A course that grades one way every time can set `CANVAS_DISCLOSURE_DEFAULT=hybrid`
in its `.env` and skip the flag; an explicit `--disclosure` still wins. The chosen
tag prints in the banner before anything is sent. It won't stack if you switch graders mid-stream.
`grader_push`, `grader_push_comments` and `grader_correct` all take `--disclosure` and
the course setting (`grader_push_comments` since 2.16.1, #453). A course whose TA
reviews every time sets `CANVAS_DISCLOSURE_DEFAULT=ai-ta` (or `hybrid-ta`, `script-ta`),
only when the instructor has authorized TA review. Words already in Canvas aren't sent
again under a different tag; to fix a wrong tag, remove that comment first
(`grader_push --retract`), then send it again.

## Which tool updates the grade

Does the assignment take a student submission (a file, text, a quiz)?
- **Yes:** `grader_push.py`, through the review above.
- **No**, it's the standing column, which the instructor computes: `grader_standing.py`. Show the
  old → new list, and run it with `--yes` only after they confirm it. You never make up its
  values. Read [standing-and-final-letters.md](references/standing-and-final-letters.md) first.
- **Credit for turning it in** (full points if submitted): `grader_completion.py`. Show its
  preview. Zeros for no submission (`--zero-if-not-submitted`) and replacing a grade
  (`--replace-grades`) only when the instructor asks for that in the same request; leave out
  anyone they name (`--leave-out`). If it stops because a group shares one grade, ask which
  they want: `--whole-group` or `--grade-individually`.
- **A Classic Quiz, and the instructor decided each question's score:** `grader_quiz_scores.py`,
  from a CSV with a column per question. Never set the total instead: the questions wouldn't
  add up to it.
- **Already graded, and the instructor gives the exact new grade:** `grader_correct.py`.
  Graded from its Canvas rubric? Then the marks change, not the total: read
  [canvas-rubric.md](references/canvas-rubric.md) first.
  **Never for one member of a group that shares a grade** until the instructor has chosen:
  Canvas gives that grade to the whole group, so the preview stops and says whom it would
  reach. Ask which they want, the whole group or just that student; the tool does either. Read
  [corrections-and-comments.md](references/corrections-and-comments.md) first.
- **Scored, but stuck in To Do:** no grade tool, and never `--force` or `--regrade`. Read
  [quiz-stuck-in-to-do.md](references/quiz-stuck-in-to-do.md).
- **AI-drafted feedback always goes through `grader_push.py`,** final letters included.

## FERPA during grading — de-identify before the LLM, re-identify by key

- `grader_fetch.py` de-identifies submissions (strips names → opaque keys) before
  anything reaches the LLM. Names live only in the gitignored keymap/master.
- **Re-identify by KEY, never by sort order.** `grader_reidentify.py` maps
  `key → user_id` via `.keymap.json`, and is duplicate-aware (`user_id → [keys]`) —
  one student legitimately has many keys across submission batches. Positional /
  sort-order mapping is wrong and will misattribute grades.
- `build_deid_master.py` builds the course-wide `.deid_master.csv` (one row per
  student, keyed by user_id; dedups multi-section students).
- Local-only files (`.deid_master.csv`, `.keymap.json`, `.known_names.txt`,
  `.review.csv`, `submissions_raw/`, `feedback/_grader*.csv`) are **never** read or
  displayed. Verify with `wc -l` / `ls`, never `cat`/`head`/`grep`. A saved script may read them as `AGENTS.md` says.
- The working files you *do* read here (`_computed_grades.csv`,
  `_gradebook_canvas.csv`, `_actual_grades.csv`) carry names. Reading them is fine;
  **echoing a name out of them is not** — report every student as `user_id` or
  `deid_code`. See the constitution's FERPA section (named working files).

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
| Before final grades: find turned-in work with no grade, a zero, a grade older than the latest attempt, or a missing flag | `grader_end_of_term_check.py`; read its report, and tell the instructor what's new since the last run first |
| Find student comments still waiting on you (end of term: work or a regrade request sent in a comment) | `grader_comment_scan.py` (add `--since <date>` for every student comment since then); read the text from its report (names removed), then grade with the usual tools. For a comment with a file, `grader_fetch.py … --comment-attachments` on that assignment brings it in |
| Update the "your grade" column | `grader_standing.py --csv <f> --assignment-id <id>` (preview) → `--update --yes` |
| Correct already-graded grades to exact values (up or down) | `grader_correct.py --csv <f> --assignment-id <id>` (preview) → on their yes, `--update --yes --allow-change` |
| Full points for everyone who submitted | `grader_completion.py --assignment-id <id>[,<id>]` (preview) → `--update --yes` |
| Score single questions on a Classic Quiz | `grader_quiz_scores.py --assignment-id <id> --csv <f>` (preview) → `--update --yes` |
| Stop an assignment grading from its out-of-date rubric (board card added) | `rubric_grading_off.py --assignment-id <id>` (preview) → `--apply` |
| Bring an assignment's Canvas rubric into `RUBRIC.md` | `grader_rubric_fetch.py --assignment-id <id> --challenge-dir grading/<name>` (preview) → `--apply` |
| Find one student's de-identified copies (the instructor gives a user ID or code) | `deid_lookup.py --user-id <id> --challenge-dir grading/<name>` (or `--code <code>`) |
| Rebuild the de-id master | `build_deid_master.py --force` |
| Mirror the live gradebook locally (feeds standing/reconcile) | `grader_fetch_gradebook.py` |
| Clear an auto-scored quiz (Classic or New) stuck on a 0-point manual question | `grader_quiz_clear_pending.py --assignment-id <id>` (preview) → `--apply` |
| Clear a Classic Quiz attempt whose essay answers are all blank | `grader_quiz_clear_pending.py --quiz-id <id> --blank-answers-zero --user-id <uid>` (preview) → `--apply` |
| Review in SpeedGrader before students see anything | automatic: `grader_push --update` holds first; then `grader_post_policy.py --assignment-id <id> --release --apply` |
| Join names into code-keyed feedback (no-Canvas-API course). First list every file with names in `.claude/local_only.txt`; never open the roster yourself | `local_feedback_join.py --roster <csv> --results <csv> --output <csv> --apply` |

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
| `grader_completion.py` | Gives full points to everyone who submitted an assignment, when the instructor grades it by completion. | directly in Canvas | yes |
| `grader_config_audit.py` | Shows which assignments a grading setup points at, for the instructor to check before grading starts. | doesn't | no |
| `grader_consensus.py` | Combines several grading passes into one score per student and flags the ones that disagree for review. | doesn't | no |
| `grader_correct.py` | Corrects a grade already given, with the reason recorded, when the instructor asks for it. | directly in Canvas | yes |
| `grader_end_of_term_check.py` | Lists turned-in work across the course with no grade, a zero, a grade older than the latest attempt, or a missing flag. | doesn't | no |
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
| `grader_quiz_scores.py` | Scores single questions on a Classic Quiz, from the instructor's own scores. | directly in Canvas | yes |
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

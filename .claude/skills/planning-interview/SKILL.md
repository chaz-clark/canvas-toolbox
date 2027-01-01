---
name: planning-interview
description: Use when the instructor wants SEVERAL changes to the course, or one that needs decisions first — "build three quizzes for week 2", "redesign week 1", "go ahead and fix them", "fix what the audit found" — and turn it into a few questions (only those that change the result, each with your recommended answer), one plan, and one yes. Also use AFTER an audit logs its findings as cards on the course's board, before any of those changes is made — when the audit or improve skill offers "a few planning questions", when the instructor says "ask me about the findings / let's go through the audit / what should we change", or before moving an audit card to Ready. Also load it when the instructor asks for help setting up an AI workflow — "help me set up AI grading", a grading setup, an AI-use policy, a new kind of assignment, "how should I use AI for …" — and ask before building it. The changes made to the course are the ones the instructor decided, not ones you guessed. Not for grades, comments, or a change for one student.
---

# Planning interview

**Goal:** the instructor says what they want, answers only what matters, sees one plan,
and says yes once. They own every decision about the course, and most decisions don't
have one right answer. So ask first, briefly, and write down what they chose so the next
session doesn't have to ask again.

> The **constitution** (AGENTS.md) binds you: FERPA rules apply (cards, questions and
> plans never name students), and any change to Canvas still asks the way it always does.

## The flow

1. **Read before asking.** Look in the course folder for the answer first. Never ask
   something the instructor already said or the course already shows.
2. **Questions, only if an answer would change the result.** A clear request goes straight
   to the plan. "Use your recommendations for everything else" settles every open choice:
   don't ask about them, list them in the plan as what you chose.
   So do findings already decided on the board, even when they said "ask me the questions":
   say they're decided and show the plan in that reply.
3. **One plan**, in the same reply as the last thing it needed. Once they've asked for the
   changes, never end a reply with "shall I make a plan?". (After an audit they only asked
   for a check, so offering the plan there is right.)
4. **One yes**, then run all of it.
5. **Report** each change, then offer what's left over to the board.

## When

- **After an audit:** the `audit` skill logs its findings as cards in the Backlog, then
  offers: "Before I change anything, a few planning questions about what the audit
  found. Now, or later?" Later leaves the cards in the Backlog; offer again the next
  time the board comes up. Never start one in the middle of other work.
- **Before an audit card moves to Ready:** an audit card can't move to Ready until the
  instructor has answered its question. Cards the instructor or a handoff added aren't
  held back; those were already decided.
- **When the instructor asks for several changes at once**, with or without an audit: the
  flow above. No card is needed for work that starts now, unless a TA is asking (below).
- **When the instructor asks for help setting up an AI workflow** (a grading setup, an
  AI-use policy, a new kind of assignment): before building anything, ask what they
  want in the same rounds, each question with your recommendation. Start from what the
  workflow is for and who it affects (students, TAs, grades), then the choices that
  follow from those answers.

## How to ask

Work in rounds. A round is every question you can ask now without guessing at an
answer you haven't heard yet; a question that depends on another in the same round
waits for the next one.

- **Ask as few questions as the decisions need.** There is no fixed number: some rounds
  need 3, others 5 or 7. Group related cards into one question ("Three rubrics have
  no criterion for outcome 2 — add one to each?").
- **Every question carries your recommended answer**, worded so "yes" accepts it.
- **Ground the recommendation in the knowledge base** where one applies and say which
  idea it rests on ("backwards design: assess what the outcome claims"). Where none
  applies, say plainly it's a judgment call.
- **Talk about the course** (assignments, outcomes, rubrics, due dates), not tools,
  files or flags.

Number the questions so the instructor can answer them by number:

```
**Q1 — Lab 3's rubric doesn't assess outcome 2.** Lab 3 is where students practice
it, but no criterion checks it. Backwards design: assess what the outcome claims.
➡️ Add a 5-point criterion for outcome 2 to Lab 3's rubric.
```

What the instructor can say:

- **"yes"**: accept the recommendation.
- **"use your recommendations"**: accept every recommendation in the round, and any
  question that would have come after it.
- **"skip"**: leave that card in the Backlog, unanswered.
- **anything else**: their own answer. Ask a follow-up only if it's genuinely unclear.

Silence or a vague reply is not an answer; leave that card unanswered.

## Recording the answer

The answer goes on the card itself, as an indented line under it, in `IMPROVEMENTS.md`:

```
- **[C-014] Rubric for Lab 3 doesn't assess outcome 2** — src: audit 2026-12-10 · size S · risk low
  - decided: add a criterion for outcome 2, 5 pts — why: it's the main skill in Lab 3 · by instructor · 2026-12-10
```

- **What** was chosen, **why** (their reason, or the recommendation's when they said
  yes), **who** answered by role, and the date. Never a person's name.
- **`by instructor`**: the card is decided and can move to Ready.
- **`by TA (needs instructor)`**: a TA answered. Record it, but the card stays in the
  Backlog until the instructor confirms; then change it to `by instructor`.
- A **skipped** card gets no line.

There is no separate decision log: the board is the record.

**For AI-workflow help there is no audit card to write on, so make one:** a card with
`src: user` and the date, its `decided:` line holding what was chosen and why, straight
to Ready (the instructor decided it, so it isn't held back). One card per workflow;
group the round's answers on its `decided:` line, or add a line per decision when
there are several.

```
- **[C-021] AI feedback drafts for Lab reports** — src: user 2026-12-10 · size M · risk med
  - decided: AI drafts feedback, instructor reviews every comment before it reaches students; rubric scores stay the instructor's — why: keep the human in the loop on grades · by instructor · 2026-12-10
```

## The plan

List every change so the instructor can judge it as a whole: the item by its name in the
course, what it says now, and what it will say. New text, and every question of a new quiz
with its answers, is shown in full.

**A plan line is a change, not something to look into.** "Review the 8 critical findings" or
"start on the rubrics" can't be approved or finished. Looking is read-only, so do it now,
before you ask: open the items, find the exact words, and write each fix out ("Week 4
Reading Quiz: the link 'click here' becomes 'Reading Quiz 4 instructions'"). When there's
more than fits one plan, plan the most important fixes you can write out now, and name what
stays on the board.

**From findings to plan lines**, before you show the plan:

1. Run the check that names the items, not the summary: `accessibility_audit.py` lists each
   link and heading with its assignment or page. For the syllabus, read the syllabus file.
2. Open each item's file in the course folder and find the words. Drop a finding the file
   shows is wrong (the section is already there), and say so. Leave test items out.
   Which file to edit is in `course-build` ("Which file to edit").
3. Write each fix as its new words. A fix you can't write out now isn't in this plan.

**One open question never holds back the plan.** Leave that fix out, ask for what it needs
under the plan ("I need your disclaimer wording to add that section"), and show the rest now.

Link text, headings, image descriptions, syllabus text and dates can usually be written out
now. Rubrics, moving points around and linking outcomes need choices for each assignment:
they stay on the board for a plan of their own.

```
**Plan: 9 changes in DS 250**
1. Week 2 Reading Quiz: the link "here" becomes "Project 0 reading".
2. Week 4 Reading Quiz: the link "here" becomes "Project 1 reading".
…
9. Syllabus: add a Disclaimers section after Late Work: "Dates may change; I'll announce …"

Students see these as soon as they're in Canvas; nothing new is published. Each can be
changed back. I'll do them in this order and read each one in Canvas afterwards.
Not in this plan: rubrics, and the points in the last two weeks. They stay on your board.
The syllabus overview the check said was missing is already there.

Shall I make these 9 changes?
```

A plan always has:

- **What could go wrong**, in plain words: who sees the changes and when, whether they can be
  undone, what depends on what, and that you'll read each one back in Canvas. (These are the
  door, blast radius, order and read-back checks the plan's file needs.)
- **Publishing is its own line** ("Students will see Quiz 1"). New quizzes are created
  unpublished, and publishing is in the plan only if they asked for it.
- **What you chose for them**, in a line or two, when they left choices to you.
- **What this yes doesn't cover:** a change the plan can't run in one go is listed apart, to
  be asked on its own when its turn comes. Grades, comments, changes for one student and
  updates of the Blueprint are never in the plan.

**In a course with students** the plan's preview says how many there are, once, and gives the
question to end with. Ask exactly that, instead of the question below; when the reply also has
planning questions, get those answered first. A plain yes covers every change in the plan except
publishing and what waits for it, and then you add `--allow-enrolled` when you apply it. The
preview lists the changes that yes leaves out: each is asked in its own message, in order, once
the plan is done. Say in the plan that you'll ask then, but don't ask yet: a plain yes would
answer both questions.

End with one question a plain yes answers. When the reply also has questions, word it for
both: "Yes to my recommendations and these 9 changes?" Then "yes" accepts both, and the
work starts.

**When you ask questions, show the plan your recommendations lead to in the same reply**,
under them: "If you take all of these, I'll make these changes: …". Then what they say
next can be the yes:

- **"Use your recommendations, then go ahead and fix them"**: that's the yes to the plan
  just shown. Do all of it now, in this reply: edit the files, preview, and run it. Don't
  show the plan again, don't ask again, and don't stop after another look at the course.
- **"Use your recommendations"** alone settles the questions, not the plan: ask for its yes
  in one line.
- **A different answer** changes the plan. Show the changed plan in this reply, and ask for
  one yes.
- **"Go ahead and fix them" before any plan was shown** (right after an audit, say): take
  your recommendation for every finding you can fix, show that plan now, and ask for one yes.
  They've already told you to go; don't start a round of questions instead, unless an
  answer would really change the plan. Their yes decides those cards: write each one's
  `decided:` line.

A yes covers exactly the changes they saw. If the work turns out to need anything else, or
the preview shows something different from what you showed them, stop and show the new plan.

**If a TA is answering**, their yes doesn't start the plan. Show the plan, and record it for
the instructor: `by TA (needs instructor)` on each card, or one new card for work that has
none. Say it's ready for the instructor to approve, and don't ask the TA to update Canvas.

## Running it

The `course-build` skill's `references/plans.md` has the plan's format, which changes it can run together, and how
to preview it. Prepare the files and preview before you ask when you can, so what you show
is exactly what will run. Copy dates and times from the preview, which gives them in the
instructor's time: the course files keep them in UTC, so "Sep 20" there can be Sep 19. Then run `update_reminder.py --asked` as you show the plan, for a
TA too, so the end-of-turn reminder doesn't ask about those files a second time. When the yes came with the answers, prepare the files, preview,
check that the preview matches what they said yes to, and run it. The AI tool may show its
own Allow prompt for the run; say it's for the plan they approved, and don't ask in chat too.

**A problem with one item doesn't stop the rest.** Found while preparing (an assignment that
is in two modules, words that aren't there any more), leave that one out, run the others
they approved, and report it as not done with the reason. Leaving a line out needs no new
yes unless another line depends on it; adding or changing one always does.

Then say how each change ended: **done**, **not done** (and why) or **unsure**. Don't call
the work finished while one isn't done.

**What's left over goes to the board, if they want it.** Findings not fixed, changes not
done, ideas that came up: name them in one sentence and ask once whether to add them to
the improvement board (the `improve` skill). A finding that already has a card stays on
it: move the finished ones to In Review and leave the rest where they are.

## After the round

Say in a sentence or two what was decided and which cards moved to Ready. Then the plan for
them follows in the same reply, unless the instructor only wanted to decide. When a step of
what was decided is finished and it changed course files that the plan didn't send, that's a
natural break: run `update_reminder.py --check` and ask what it prints.

<!-- GENERATED by lib/tools/generate_adapters.py from skills/planning-interview/SKILL.md — do not edit this copy directly; edit the canonical file and regenerate. schema_version: 1 -->

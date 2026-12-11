---
name: planning-interview
description: Use AFTER an audit logs its findings as cards on the course's board, and before any of those changes is made — ask the instructor what they want done about each card, a round of questions at a time, each with your recommended answer, and record the answers on the cards. Load it when the audit or improve skill offers "a few planning questions", when the instructor says "ask me about the findings / let's go through the audit / what should we change", or before moving an audit card to Ready. Also load it when the instructor asks for help setting up an AI workflow — "help me set up AI grading", a grading setup, an AI-use policy, a new kind of assignment, "how should I use AI for …" — and ask before building it. The changes made to the course are the ones the instructor decided, not ones you guessed.
---

# Planning interview

After an audit, the AI could just start fixing what it found. It shouldn't: the
instructor owns every decision about the course, and a finding rarely has one right
fix. A **planning interview** asks them first, briefly, and writes down what they chose
so the next session doesn't have to ask again.

> The **constitution** (AGENTS.md) binds you: FERPA rules apply (cards and questions
> never name students), and any change to Canvas still asks the way it always does.

## When

- **After an audit:** the `audit` skill logs its findings as cards in the Backlog, then
  offers: "Before I change anything, a few planning questions about what the audit
  found. Now, or later?" Later leaves the cards in the Backlog; offer again the next
  time the board comes up. Never start one in the middle of other work.
- **Before an audit card moves to Ready:** an audit card can't move to Ready until the
  instructor has answered its question. Cards the instructor or a handoff added aren't
  held back; those were already decided.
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
- **"use your recommendations"**: accept every recommendation in the round.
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

## After the round

Say in a sentence or two what was decided and which cards moved to Ready. Then the
usual board rules apply (the `improve` skill): pull from the top of Ready, and any
change to Canvas still asks the instructor first. When a step of what was decided is
finished and it changed course files, that's a natural break: run
`update_reminder.py --check` and ask what it prints.

<!-- GENERATED by lib/tools/generate_adapters.py from skills/planning-interview/SKILL.md — do not edit this copy directly; edit the canonical file and regenerate. schema_version: 1 -->

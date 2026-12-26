# ADR-005: New Classic Quizzes in one approved plan

**Status:** accepted
**Date:** 2026-12-26
**Spec:** #1047 (ticket #1055)

## Context

ADR-004's plan covered updates to existing course files and assigning quizzes to Course
Sections. Building a week's quizzes still asked the instructor once per quiz and again per
set of questions, after they had agreed to the whole set.

## Decision

- A plan may also create a Classic Quiz, add its questions, and publish it. Each is its own
  line and runs its existing writer: `canvas_shell_create.py --draft`,
  `canvas_quiz_questions.py --add`, `canvas_shell_create.py --publish quiz`.
- New quizzes are always created unpublished. Publishing is never implied: it is a separate
  line that says students will see the quiz.
- The draft and the questions file are bound by their SHA-256, and the preview lists the
  quiz's settings and every question in full: all its answers, which are correct, and its
  feedback. The yes covers what will be made and not only its title.
- `--add` is new because the tool's `--update` deletes every question first. `--add` never
  deletes. It works on one unpublished quiz found by exact title, skips a question already
  there, and stops if the quiz holds a question that isn't in the file.
- A question already there counts only if its name, words, points and answers are the
  file's. HTML is compared by the words and images it shows, because Canvas may tidy it.
  Each question in the file needs its own name.
- Creates are never repeated blindly. After a dropped connection the quiz or its questions
  are read back, and running the plan again adds only what is missing, in order.
- Each new title is used once per plan, and a line that uses a new quiz must depend on the
  line that creates it. A new quiz can't be published before its questions are added.
- Publishing a quiz the plan didn't make is bound to its settings and questions as they
  were in the preview; if either changed since, the plan is refused.

## Out of scope

New Quizzes, question groups and banks, other new items (pages, assignments, discussions),
and publishing anything but a Classic Quiz stay on their own workflows.

## Consequences

- Three quizzes with questions take one yes.
- A new quiz isn't in the course folder until the next refresh, so later edits start with one.
- A quiz with a title Canvas already uses, but different settings, refuses the plan.
- If a quiz is published outside the plan before its questions are added, the plan stops.
- Two-way door until something is published; the publish line is the one students notice.

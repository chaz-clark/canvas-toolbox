# Standing and final letters

**Read this when** the grade goes in a column students submit nothing to, or the instructor is finishing final letters.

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
grader_standing.py --csv standing.csv --assignment-id <id> --update --yes   # weekly
```

## Final-letter grading — split the write, two sanctioned tools

A "final letter" workflow has two Canvas writes; do NOT hand-write a `fix_push.py`
(the `grade_guardian` hook blocks it, correctly). Keep your course-specific
computation (the letter-grade/stretch logic in `calc_final_grades.py`), and route both writes:

1. **The grade** (Course Grade column, grades only) → `grader_standing.py`: emit a
   `user_id,final_grade` CSV, then `--update --yes` (instructor-computed, grades only).
2. **The comment** (End Letter, comment-only, preserves the existing grade) →
   `grader_letter_comments.py` — a `user_id,comment` CSV → comment-only writes, no
   grade change. `--yes` allowed because these are the **instructor's own** notes. For one
   student, on any assignment, write no file: `--user-id <id> --comment '<their words>'`.

**AI-drafted per-student feedback is NOT a final-letter comment** — that goes through
`grader_push` (the HG-5 review gate). `grader_letter_comments` is for instructor-
authored notes only.

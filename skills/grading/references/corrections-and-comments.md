# Correcting grades and comments already in Canvas

**Read this when** a grade or comment that is already in Canvas needs to change, or a student who submitted nothing needs a comment.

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

## Comments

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
  If every one of those students' work is already posted, the assignment's posting setting
  stays as it is; otherwise the run holds it for review first, and later grades stay hidden too
  until they're posted.

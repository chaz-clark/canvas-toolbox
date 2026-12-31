# Correcting grades and comments already in Canvas

**Read this when** a grade or comment that is already in Canvas needs to change, or a student who submitted nothing needs a comment.

## grader_correct — instructor-directed corrections (#434)

When the instructor finds wrong grades on work that is already graded and not
resubmitted (`grader_push --regrade` refuses it), use **`grader_correct.py`**. Input is an
explicit CSV — `user_id`, `new_grade`, optional `comment` (instructor-supplied text). No
inference, no "all students". The preview prints a user_id-only old → new list (UP / DOWN /
FIRST / same). After their yes, run it with `--update --yes` (one click); overwriting a different existing
grade needs **`--allow-change`** (up or down). Comments are supersede-safe (re-runs never
stack), every write is logged to `grading/.grade_corrections.md` (old + new value), and the
grades are re-read from Canvas and verified. Test Student / inactive enrollments are refused
(sandbox validation only: `--test-user <id>` allows exactly the course's real Test Student).

**When each group shares one grade (#953),** Canvas gives a correction for one member to the
whole group. The preview names the members it would reach and stops. Ask the instructor which
they want, then preview that one:

- **The whole group gets the grade:** `--whole-group`. The preview lists every member by user
  ID; one yes covers them. A comment goes only to the student in the file.
- **Just this student:** `--grade-individually`. It first switches the assignment to grading
  each student individually. Say plainly that this applies to **every** group on the
  assignment, not only theirs. Then it corrects only the students in the file, and says if any
  other grade changed.

If a correction fails after the switch, say that the assignment now grades individually and
offer to switch it back: `--back-to-group-grade` (preview, then `--update --yes`; no `--csv`). Grades
already given stay as they are both ways (L75). Before grading that assignment again from the
grading folder, bring its submissions in again.

## Comments

- **Add or FIX comments after grading → `--comments-only`.** To attach feedback to
  ALREADY-GRADED work (grade now, comment later) or replace a wrong comment, use
  `--comments-only`: it sends the comment, leaves the grade untouched, bypasses the
  regrade gate, and replaces the earlier comment on the same attempt so nothing stacks. Never clear
  grades to "get past" the gate — that's destructive and re-opens the sync-mismatch bugs.

- **One comment in the instructor's own words, no grade change →** `grader_letter_comments.py
  --assignment-id <id> --user-id <id> --comment '<their words>'`: no file to write, no tag. Posting
  it always asks. **Single quotes:** in double quotes the shell changes `$` and backticks ("$50"
  goes out as "0"). Words with an apostrophe go in double quotes if they have no `$`, backtick,
  `\` or `!`; otherwise use its `--csv`. Check that the preview is word for word what they gave you.

- **Comment on a NON-SUBMITTER (0 / no submission) → `--roster-csv`.** The file-keyed
  update can't see a student with no submission file. `--roster-csv <user_id,comment>`
  sends a comment only, straight to `/submissions/<user_id>`; their empty submission
  object still accepts it. Grade untouched, and the permission prompt still asks. For an
  AI-free note to one student, the command above works here too; for several in the instructor's
  own words, pass `--disclosure instructor`: no tag is added.
  If every one of those students' work is already posted, the assignment's posting policy
  stays as it is; otherwise the run holds it for review first, and later grades are held too
  until they're posted.

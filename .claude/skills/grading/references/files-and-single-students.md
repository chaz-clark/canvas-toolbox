# Files, one student, and blocked files

**Read this when** a student sent work as a comment attachment or an answer file from a quiz, the instructor names one student, or the guardian blocks a file that isn't student data.

## Files attached to comments

When a student replied to feedback with a file
attached to a comment (a revised notebook, a PDF) instead of a new attempt, run
`grader_fetch.py` with `--comment-attachments` (#902): their comment attachments are saved beside the
submissions as `<prefix>_<user_id>_c<attachment id>.<ext>` and de-identified with
the rest. Only files the student attached to their own comments; instructor and TA
comments are skipped. Never download them any other way. A file it can't
de-identify (a `.py`, a `.zip`) is counted and the run doesn't end as complete:
tell the instructor to look at it in Canvas. Every comment attachment is in the
folder on each run, not only new ones, so ask which reply to regrade. A comment
isn't a new attempt, so `grader_push --regrade` refuses it: the instructor decides
the new grade, and it goes to Canvas with `grader_correct.py` (their exact value).

## Answer files and one student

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

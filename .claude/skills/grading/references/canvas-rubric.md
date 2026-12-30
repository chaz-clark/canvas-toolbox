# Grading from the Canvas rubric

**Read this when** `grader_fetch` says the assignment is graded from its Canvas rubric, a run stops with a `rubric_marks_…` message, the rubric is out of date, or one group member needs a grade of their own.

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
  To correct one member's grade already in Canvas, `grader_correct.py` can make that switch: read
  [corrections-and-comments.md](corrections-and-comments.md).

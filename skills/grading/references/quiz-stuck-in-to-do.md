# A quiz stuck in "To Do"

**Read this when** a quiz is scored but still shows in the instructor's To Do.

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

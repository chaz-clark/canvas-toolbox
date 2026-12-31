# Running one approved plan

**Read this when** the instructor wants several changes and you are writing, previewing, running or resuming the plan.

For supported course-design operations, save the reviewed plan as YAML in the course
folder, with quotes around every text: a colon in a title ("W02 Practice: Mean") breaks the
file without them. The format is:

```yaml
version: 1
title: "Week 1 redesign"
course_id: "1234"
door: two-way
blast_radius: "Course content in the Master course."
operations:
  - id: week-1-quiz
    summary: "Limit the Week 1 quiz to the intended audience"
    depends_on: []
    tool: quiz_assign_to.py
    args: ["--title", "Week 1 Quiz", "--section-id", "456", "--apply"]
    source_sha256: ""   # for a course-folder file: that file's SHA-256
    before: "The quiz is assigned to Everyone"
    expected: "Only that section can access the quiz"
    validate: "Read back that the quiz is visible only to its Assign to overrides"
    verify: "Read the quiz assignments back from Canvas"
```

Refresh the course from Canvas first, then write the plan. Preview it, show its complete details and the exact operation derived from each
writer's arguments, then after the instructor's yes run it with the previewed SHA-256.
If they already said yes to these same changes written out in full (`planning-interview`),
preview, check it shows exactly those, and run it without asking again.
Each dependency must refer to an earlier operation. A plan supports updates to exact
course-folder files, quiz assignments to Canvas Sections (not individual students), and new
Classic Quizzes (below). Each file's hash is part of the plan, so changing a file after review needs
a new preview and approval. Date changes in assignment files travel with that file.
The runner executes operations in order and stops at the first one that isn't done. Each
writer keeps its course guard and validation. Tell the instructor how each change ended,
in the runner's words: **done**, **not done** (and why), or **unsure**. The preview also
reads each item in Canvas: sort out anything it marks "In Canvas now" before you ask for
the yes. If an item changes in Canvas after that, the whole plan is refused and nothing is
sent. Refresh, update the plan to match, and ask for a new yes.

**New Classic Quizzes in a plan (#1055).** Put all the quizzes the instructor wants in one
plan, so one yes covers them. Each quiz takes two files in the course folder, a draft
(`"kind": "quiz"`; the settings are in `canvas_shell_create.py`'s own docstring) and its
questions (`{"questions": [...]}`, the format in `canvas_quiz_questions.py`, each with its own
`question_name`), and two or three operations:

```yaml
  - id: make-week-2-quiz
    tool: canvas_shell_create.py
    args: ["--draft", "drafts/week-2-quiz.json", "--module-id", "456789", "--apply"]
  - id: fill-week-2-quiz
    depends_on: [make-week-2-quiz]
    tool: canvas_quiz_questions.py
    args: ["--add", "drafts/week-2-questions.json", "--title", "Week 2 Quiz", "--apply"]
  - id: publish-week-2-quiz        # only if the instructor asked for students to see it
    depends_on: [make-week-2-quiz, fill-week-2-quiz]
    tool: canvas_shell_create.py
    args: ["--publish", "quiz", "--title", "Week 2 Quiz", "--apply"]
```

Every operation needs the other fields shown above; `source_sha256` is the draft's or the
questions file's, and `""` for publishing. Quizzes are created unpublished: say so, and list
publishing separately when you ask for the yes. Show the instructor every question the
preview lists, not just the count. Afterwards, refresh the course from Canvas so the course
folder has the new quizzes.

**If a plan stopped partway**, tell the instructor what's done and what isn't, fix the
cause, and with their yes run the same plan again with the same SHA-256. It reads Canvas
first and sends only what isn't there. It reads an unsure change back too;
if it still can't tell, look at that item in Canvas together, and never send it again to
find out. The runner saves the
reviewed plan, its hash, and every operation's result in a timestamped JSON file beside
the plan; `--json` prints the preview or the result for a program. Grading, student interventions, and writes outside Canvas stay in
their own workflows.

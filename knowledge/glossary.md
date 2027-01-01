# Canvas Toolbox

The words this toolkit uses for managing Canvas courses as code: mirroring, building,
grading, auditing, and protecting student data. One agreed meaning per word, so people,
agents, and code say the same thing.

## Language

### People

**User**:
The person using the toolkit: an instructor or a TA. Name the role only where it changes what happens.
_Avoid_: Operator, reviewer, approver, admin

**Instructor**:
The teacher of record, who owns every decision about the course and authorizes what a TA may do.
_Avoid_: Professor, faculty

**TA**:
A user the instructor has authorized to act on the course, such as reviewing grades before they reach students.
_Avoid_: Grader, assistant

**Canvas user ID**:
Canvas's number for an account; in this toolkit it always identifies a student, never the user.
_Avoid_: User (for a student), user number

**Test Student**:
Canvas's built-in fake student, used by Student View; never a real student.
_Avoid_: Test user, dummy student

**Sandbox course**:
A Canvas course for trying things out, with no real students, only the Test Student. Changing it changes nothing a student sees.
_Avoid_: Dev course, test course (alone)

**Practice Canvas**:
A Canvas a maintainer runs on their own computer, with made-up courses and students, to try a tool before a release (`scripts/practice_canvas.py`). No instructor's course is on it.
_Avoid_: Local Canvas, test server, test course

### Courses and copies

**Master**:
The template course where authoring happens.
_Avoid_: Template, dev course

**Blueprint**:
The Canvas Blueprint course that Course Sections are cloned from in online programs.
_Avoid_: Parent course

**Course Section**:
One live, per-semester Canvas course that students are enrolled in (S1, S2, …); it holds one or more Sections.
_Avoid_: Section course, offering, live course, shell

**Section**:
Canvas's standard meaning: a group of enrollments inside one course. A course can hold several, and Sections can be merged.
_Avoid_: Canvas section, Course Section (for this)

**Source of truth**:
The local course files; Canvas is the target they sync to, never the reverse.

**Mirror**:
The local copy of something in Canvas (a course's content, a gradebook, a quiz), kept as files.
_Avoid_: Snapshot, export, backup

**Named course reference**:
A course ID stored under a named `*_REFERENCE` setting, refreshed into a separate local mirror for comparison. It is read-only and never changes the session's primary course ID.
_Avoid_: Secondary course, alternate write target

**Course snapshot**:
One dated zip of a course at a moment: Canvas's own export of the course plus the mirror, saved in the course folder's `snapshots/` folder, which git ignores. It never holds local-only files. The mirror itself is not a snapshot.
_Avoid_: Backup, archive, export (for the zip)

**Refresh from Canvas**:
Bringing the mirror up to date with what is in Canvas now, with `canvas_refresh.py`, which only reads Canvas. The older flag for it is `--pull`.
_Avoid_: Pull (in prose), download, fetch

**Full refresh**:
A refresh from Canvas of the whole course that read everything Canvas lets this person see. The course index keeps when the last one finished (`last_full_refresh`), beside the last update that sent something (`last_update`). Refreshing one item, or a refresh that couldn't read one, isn't a full refresh (#1039).
_Avoid_: Full pull (in prose), complete sync

**Update Canvas**:
Making a Canvas course match the local course files. The tools' flag for it is `--update`; it was `--push` before 2.13.0, and `--push` still works.
_Avoid_: Push, content push, sync (alone), upload, deploy

**Update Course Sections from the Blueprint**:
Carrying content and settings from Master → Blueprint → Course Sections.
_Avoid_: Blueprint sync, propagate

**Copy to the Blueprint**:
Bringing chosen items from the Master to the Blueprint with Canvas's own course copy, a Classic Quiz's questions included. Updating the Blueprint changes only the text, settings and dates of items it already has.
_Avoid_: Migrate, import, selective copy

**Blueprint exception**:
A Course Section's local change to content the Blueprint locks.
_Avoid_: Exception (unqualified), override

**New Quiz**:
A quiz in Canvas's newer engine, New Quizzes, which runs as an external tool. The toolkit updates its settings and questions; stimulus and item-bank items stay read-only.
_Avoid_: NewQuiz (in prose), quiz engine 2

**Classic Quiz**:
A quiz in Canvas's original engine, Classic Quizzes, which the toolkit can read and write.
_Avoid_: Old quiz, legacy quiz

**Question bank**:
A Classic Quizzes store of questions in a course; a quiz's question group can draw questions from it, so a fix in the bank reaches every quiz drawing from it. The toolkit can read and search banks (`question_bank_find`). It can't change a bank's question in place, because Canvas has no API for that (L56). It can import a corrected copy and move the quizzes to it (`question_bank_update`), and make a new bank from a file in the course folder (#1115). A New Quizzes item bank is a different thing.
_Avoid_: Quiz bank, question pool

**Question group**:
A set of questions in a Classic Quiz from which Canvas picks some at random for each student, each worth the group's points. It holds its own questions, or draws from a question bank. A group with its own questions can be made, changed and removed in the quiz's questions file (#1115).
_Avoid_: Quiz group (students have groups too), pool, random block

**Questions file**:
A Classic Quiz's questions, in a file beside the quiz's own file in the course folder (`<quiz>.questions.json`). A refresh writes it, and an update sends the questions edited in it, each keeping its id. A questions file written by hand is kept unless it matches Canvas's questions or the instructor asks for Canvas's (#996).
_Avoid_: Question sidecar, quiz JSON

**Bank file**:
A Classic question bank in the course folder, as Canvas's own export of it (`question_banks/<bank>.bank.xml`), which the instructor edits. A refresh writes it only when asked for banks (`--pull-banks`), for the banks this course owns that its quizzes draw from. A bank file edited since that refresh, or written by hand, is kept unless the instructor asks for Canvas's. An update sends an edited bank file as a new bank with the same name, moves the quizzes to it, and leaves the old bank to delete once taken quizzes are saved (#1002). A bank file written in the course folder for a bank Canvas doesn't have makes a new bank (#1115). Not the per-question search copies `question_bank_find --save` writes beside it.
_Avoid_: Bank export, QTI file

### Changing Canvas

The words for how every tool that changes Canvas checks first, asks, and says what happened.

**Update reminder**:
The AI's question, at a natural break in the work or at the start of a session, whether to update Canvas with course changes waiting in the course folder, naming them. "Not yet" quiets it until more changes arrive; "stop reminding me" turns it off for that course. A reminder, not a gate: the update still asks as usual.
_Avoid_: Sync reminder, push reminder, nag

**Preview**:
What a tool that changes Canvas does unless told to make the change: it shows what would change, and changes nothing.
_Avoid_: Dry run

**Approved course-content plan**:
One complete list of related course-content changes the instructor has reviewed and approved together. It names affected objects, exact actions and targets, dependencies, expected before/after state, validation, and read-back checks. Approval applies only to that unchanged plan; changing an action or target requires a new review and approval; leaving out a change nothing else depends on doesn't.
_Avoid_: Bulk approval, blanket approval

**Course check**:
The check, before any change to Canvas, that the course belongs to this course folder and whether students are enrolled in it. A change it can't check is refused.
_Avoid_: Course guard (in prose), safety check

**Write flag**:
The option that makes a tool change Canvas instead of previewing: usually `--update`, in some tools `--apply`.
_Avoid_: Write gate

**Permission prompt**:
What a run that changes Canvas, or changes something outside Canvas and this computer, waits on: in Claude Code, a prompt only the instructor can click; in Codex, a prompt the course's ask rules raise; in any other AI tool, a plain yes in chat after being told what will change. With automatic mode on, a change the instructor authored skips the click, one per turn, unless it sends a comment without a label. It says in plain words what will change, where, and when students see it. Two never come in the same turn.
_Avoid_: Pop-up, guardian ask, grade update gate

**Automatic mode**:
A per-course switch the instructor turns on with a permission prompt: a change to Canvas they said yes to in chat then runs without the click, one per turn. AI-drafted grades and comments, comments sent without a label as the instructor's own words, changes outside Canvas, and a second change in the same turn still ask (in Codex, a second change is blocked with a note to ask in chat, since Codex's hooks can't ask).
_Avoid_: Auto mode (that's Claude Code's own setting), auto-approve, YOLO mode

**Toolkit settings**:
How the toolkit behaves in a course, as the instructor chose: automatic mode, automatic updates, checks without asking, update reminders and update pings. `toolkit_settings.py` shows them all, on or off and since when, and changes one. Not the course's own settings in Canvas (its dates, its late policy).
_Avoid_: Course settings (for these), preferences, config

**Automatic updates**:
A per-course switch the instructor turns on with a permission prompt: a small toolkit update then installs at the start of a session without asking, and they hear what's new. A bigger version, or one that adds a tool that changes Canvas or something outside it, still asks. An update that can't be done puts every file back as it was and is tried again next session.
_Avoid_: Auto-update, silent update

**Ask rules**:
The Codex rules a toolkit update writes into a course folder that uses Codex (`.codex/rules/canvas-toolbox-asks.rules`), one for every tool that changes Canvas or something outside it and for turning on a toolkit setting that loosens a safeguard, so each run of one waits on a permission prompt even after an "always approve". A plain preview doesn't, once checks run without asking in the course. Rewritten whole by each toolkit update and by turning automatic mode or automatic updates on or off; while it's on (and Codex runs its hook), the tools it covers get allow rules instead, which run them outside Codex's sandbox without asking, limited by the hook to one change per message. Otherwise the opposite of allow rules.
_Avoid_: Prompt rules, Codex guard

**Trusted folder (Codex)**:
A folder the instructor told Codex to trust, kept in Codex's own settings, not the course folder. Until Codex trusts a course folder it ignores the folder's own Codex settings, ask rules and hooks, so the course's safeguards are off; the session-start check says so in Codex. A trusted parent folder doesn't count; a folder in a git repository follows the repository's main folder unless it has its own answer.
_Avoid_: Approved folder, allowed folder, safe folder

**Change outside Canvas**:
A run that changes something that isn't Canvas or this computer, such as copying the course's Canvas connection settings into its GitHub repository settings. Declared `external_write` in an agent package; it always waits on a permission prompt, even with automatic mode on.
_Avoid_: Outside-service write, external write (in prose)

**Turn**:
Everything the AI does between two of the instructor's messages. Showing the review, confirming the review and updating grades in Canvas each need their own turn, so each comes after the instructor has read and replied.
_Avoid_: Step (for this), round (for a turn)

**Saved report**:
A report about the toolkit that the instructor agreed to send and that couldn't go yet. A later session sends it. One that may have arrived, or is over 14 days old, is asked about first.
_Avoid_: Pending report, queued report (in prose)

**No answer**:
Canvas not replying at all: a dropped connection or a timeout. The change may or may not have landed.
_Avoid_: Error (alone), failure, timeout (in prose)

**Busy**:
Canvas asking the tool to slow down, or being briefly unavailable.
_Avoid_: Rate limited (in prose), throttled, down

**Refused**:
Canvas saying no to a change: it didn't make it.
_Avoid_: Failed, error (alone), rejected

**Read back**:
Looking in Canvas for a change after no answer, instead of sending it again.
_Avoid_: Settle, verify (alone), re-check (for a change in Canvas)

**Done**:
A change the run made and Canvas confirmed, by its answer or by reading it back.
_Avoid_: Complete (for a change), completed, success

**Not done**:
A change Canvas refused, or that reading back showed never landed.
_Avoid_: Incomplete (for a change), not completed, failed

**Unsure**:
A change that may have landed and couldn't be confirmed by reading it back; check Canvas before sending it again.
_Avoid_: Unknown, UNSURE, maybe

**Change plan**:
A file listing several course changes the instructor reviews together and approves with one yes; in a course with students, publishing is asked in its own message, once the rest is done. Each ends as done, not done (one that was not tried counts here, with the reason) or unsure.
_Avoid_: Batch, script, job

**JSON report**:
What a tool with `--json` prints for a program to read: each change by a stable id, ready or not, then done, not done or unsure, with a reason as a code and plain words.
_Avoid_: Machine output, API response, scraping

**Fingerprint**:
A short code made from what Canvas holds for an item, kept to tell whether it changed since.
_Avoid_: Hash (in prose), checksum, snapshot

**Not tried**:
A change the run never sent: it stopped first, or a check before sending found the item changed in Canvas or couldn't read it.
_Avoid_: Skipped (for this), pending, held back

**Left out**:
A student or review-sheet row that a grade update won't send, listed with the reason in its preview, before anything is sent. A member of a group that shares one grade is left out but still gets the grade, from the member it was graded on. Not tried is about a change that was going to be sent.
_Avoid_: Skipped, dropped, excluded

**Nothing to change**:
A page waiting to be sent that turns out the same as Canvas's: an earlier build only rebuilt it from course text nobody edited (#856). The update doesn't send it and puts Canvas's page back in the course folder, so it isn't waiting any more.
_Avoid_: Skipped (for this), no-op

**Changed in Canvas**:
An item Canvas holds differently from the last refresh, for example edited in Canvas since then. An update leaves it alone (Not tried) unless the instructor names it with `--overwrite`, which replaces Canvas's version.
_Avoid_: Drift, conflict (alone), stale (for Canvas's copy)

### Canvas

Canvas's own words, as Canvas shows them to instructors and TAs. When Canvas's screen and
its data use different names, the screen's name wins. Section, New Quiz, Classic Quiz,
Override, Excused, Test Student and Canvas user ID are under their topics.

**Course**:
One Canvas course, with its own content, people, and gradebook.
_Avoid_: Class, shell

**Term**:
The academic period a course belongs to, such as Fall 2026; its dates can limit when students take part.
_Avoid_: Semester (for the Canvas object), session

**Published**:
Visible to students. A course, module, or item can each be published or unpublished.
_Avoid_: Live (for content), visible, released

**Hidden work**:
Published work that's assigned to no one, or only to the students on its Assign-to cards, such as a reserve quiz for a retake. In Canvas it isn't assigned to Everyone.
_Avoid_: Secret, restricted, locked (for this)

**Concluded**:
A course past its end date, read-only for students: nothing more can be submitted.
_Avoid_: Archived, closed, ended

**Enrollment**:
One person's place in a course or section, with a role.
_Avoid_: Registration, roster entry

**Inactive enrollment**:
A student's enrollment that is inactive, concluded or withdrawn. Grade updates leave these students out unless told otherwise.
_Avoid_: Dropped (unless they dropped), former student

**Role**:
What an enrollment may do: Teacher, TA, Student, Designer, or Observer.
_Avoid_: Permission level

**Teacher**:
Canvas's role name for an instructor. Say "instructor" in prose; say "Teacher" only when naming the Canvas role.
_Avoid_: Teacher in prose

**Group set**:
A set of student groups made for one purpose, such as project teams.
_Avoid_: Group category, team set

**Past groupmates**:
Students who were in a group together in a group set the instructor names. New random groups keep them apart as far as possible, and the preview says how many pairs still repeat.
_Avoid_: Previous teammates, collisions

**Preview code**:
What a preview of random groups prints, such as 4821-3fa9. Given back with the go-ahead, it makes exactly the groups the preview counted, or stops if the class changed since.
_Avoid_: Seed

**One grade per group**:
How a group assignment is graded unless Canvas's "Assign grades to each student individually" is on: a grade sent for any member goes to the whole group, except a member who is excused. The setting covers every group on the assignment. Switching it either way leaves the grades already given as they are.
_Avoid_: Mirrored grade

**Student View**:
Canvas's preview of a course as a student sees it.
_Avoid_: Preview mode, act as student

**Module**:
An ordered collection of module items that sets the path through a course. In the course folder each module has a folder, named from its title, holding its `_module.json`. Changing the title there renames the module in Canvas at the next update, and the refresh after it moves the module's folders to the name the new title gives.
_Avoid_: Unit, week (as the Canvas object), folder

**Module item**:
An entry in a module that points to content (a page, assignment, quiz, discussion, file, link, or text header); it is not the content itself.
_Avoid_: Content (for the entry), link

**Text header**:
A label inside a module that groups the items under it.
_Avoid_: Subheader, divider

**Prerequisite**:
A module a student must complete before the next one opens.
_Avoid_: Gate, unlock rule

**Requirement**:
What a student must do with a module item (view it, mark it done, submit, or reach a score) for its module to count as complete.
_Avoid_: Completion rule, completion requirement

**Requirement mode**:
Whether a student must meet all of a module's requirements or just one; Canvas's module settings call it "Complete all" or "Complete one". In a module's settings file it is `requirement_mode`, `"all"` or `"one"`.
_Avoid_: Completion mode, requirement count

**Page**:
Ungraded course content, written in Canvas's editor.
_Avoid_: Wiki page, content page

**Syllabus**:
The course's syllabus page, which Canvas pairs with a list of the course's dated work.
_Avoid_: Course outline

**Assignment**:
Work Canvas tracks in the gradebook. Graded quizzes and graded discussions are assignments underneath.
_Avoid_: Task, challenge, homework

**Assignment group**:
A named group of assignments in the gradebook, such as Projects, which can carry a share of the final grade.
_Avoid_: Category, bucket

**Discussion**:
A topic students reply to in threads; it may be graded.
_Avoid_: Forum, board

**Announcement**:
A message posted to everyone in a course.
_Avoid_: News, broadcast

**External tool**:
A third-party tool that opens inside Canvas; New Quizzes is one.
_Avoid_: LTI (in prose), plugin, integration

**Due**:
When work is due.
_Avoid_: Deadline

**Available from**:
When students can first open the work.
_Avoid_: Unlock date, start date, open date

**Until**:
When the work closes to students; after it, they can't submit.
_Avoid_: Lock date, close date, end date

**To-do date**:
The date an ungraded page or discussion shows on students' to-do lists.
_Avoid_: Due (for ungraded items)

**Submission**:
One student's (or group's) turned-in work for one assignment, across all their attempts.
_Avoid_: Upload, turn-in, artifact

**Answer file**:
A file a student attached to a Classic Quiz answer (a file-upload question) or linked in an essay answer. `grader_fetch` downloads it with the quiz and de-identifies it like any submission; the student's quiz copy names it by de-id key under its question.
_Avoid_: Quiz attachment, upload

**Comment attachment**:
A file a student attached to their own comment on a submission (a revised notebook sent as a reply) rather than as a new attempt. `grader_fetch --comment-attachments` downloads it beside the submissions, keyed by user_id, and de-identifies it like any submission. An instructor's or TA's attachment isn't one.
_Avoid_: Comment file, reply file, feedback file

**Comment**:
A note on a submission, from the instructor, a TA, or the student. A comment is sent; posting is only for grades.
_Avoid_: Feedback (for the Canvas object), post (a comment)

**Attempt**:
One try within a submission; turning work in again makes a new attempt.
_Avoid_: Version, resubmission (for the try itself)

**Missing**:
Canvas's mark for work past due with nothing submitted.
_Avoid_: Zero, not turned in

**Late policy**:
A course setting that takes points off late work automatically, or gives missing work a set grade.
_Avoid_: Penalty

**Gradebook**:
The course's grid of students and assignments, with every grade.
_Avoid_: Grade book, grade sheet

**SpeedGrader**:
Canvas's screen for grading one student's submission at a time.
_Avoid_: Grader (for the screen)

**Rubric**:
A set of criteria, each with ratings worth points, attached to an assignment to score it.
_Avoid_: Scoring guide, checklist (a course checklist is not a rubric)

**Criterion**:
One row of a rubric: one thing being judged.
_Avoid_: Dimension, category, requirement (that's a module's)

**Rating**:
One level within a criterion, worth a number of points.
_Avoid_: Band, level

**Rubric marks**:
The rating picked for each criterion of a rubric for one student. On an assignment that grades from its rubric in Canvas, the grade is their sum, and a grade changes by changing a mark.
_Avoid_: Criterion scores, rubric assessment (Canvas's API name)

**Out-of-date rubric**:
A rubric that no longer fits what its assignment is graded on. Grading from it is turned off so grading can go on, and a card on the course's board says to update it after grading; until then the rubric coverage audit lists the assignment as missing a rubric. A rubric that doesn't grade by design, such as a peer-review rubric, isn't one.
_Avoid_: Decorative rubric (the audit's older word for any rubric that doesn't grade), stale rubric, unused rubric

**Outcome**:
A learning goal tracked across assignments through rubrics.
_Avoid_: Objective, competency (unless the course names it so)

**Course outcome**:
One of the learning outcomes a course states for itself, in Canvas's outcomes or its syllabus. Also called a CLO (course learning outcome); say the words to instructors, with the acronym in brackets the first time.
_Avoid_: CLO (alone), course objective

**Institutional outcome**:
One of the learning outcomes an institution expects its courses to serve. Also called an ILO (institutional learning outcome). A course keeps its institution's in `OUTCOMES.md` at its root, with links from the course outcomes that serve each; only links the instructor confirmed count.
_Avoid_: ILO (alone), university outcome, kind of outcome (that's a keyword category)

**Kind of outcome**:
A category of learning outcome an institution expects its courses to address, such as character and values, or learning how to learn. The course lists its kinds in `outcome_kinds.json` in the course folder; the toolkit has no built-in list.
_Avoid_: Outcome type, outcome category

**Display grade as**:
How an assignment's grade appears: points, percentage, letter grade, complete/incomplete, or GPA scale.
_Avoid_: Grading type, grade format

**Grading scheme**:
The scale that turns a percentage into a letter grade.
_Avoid_: Grade scale, letter scale, grading standard (Canvas's API name for it)

**Letter grade**:
One named row of a grading scheme: a letter, or a word such as "Solid".
_Avoid_: Tier, grade name

**Posting policy**:
Whether an assignment's grades show to students as soon as they're entered (automatic) or only once posted (manual). A manual policy doesn't hide a submission that was already posted.
_Avoid_: Muting, mute, release policy

**Posted**:
A submission whose grade and comments students can see. Once posted, it stays posted: a later grade or comment on it shows at once, whatever the posting policy.
_Avoid_: Released, published (for grades)

**Peer review**:
One student reviewing another's submission, assigned per submission.
_Avoid_: Peer grading, peer feedback (for the assignment)

### Changing the toolkit

The words for how the toolkit itself is changed (the AI coding loop).

**Spec**:
A written record of one change's user story and every decision already made about it, including what is out of scope.
_Avoid_: Plan, design doc, requirements

**Ticket**:
One small, demoable slice of a spec, with the tickets that block it; it fits one fresh session.
_Avoid_: Task, story (for the slice), improvement (that's a course's)

**Tracer bullet**:
A ticket cut as a thin slice through every layer, so it works end to end on its own.
_Avoid_: Spike, vertical slice

**Merge danger**:
What a change risks if it's wrong: a one-way or two-way door, plus its blast radius.
_Avoid_: Risk level, severity

**One-way door**:
A change that is hard or impossible to undo: a published release, a Canvas write, a deletion, a message sent, anything made public.
_Avoid_: Breaking change (unless it is one)

**Blast radius**:
What could break, and for whom, if a change is wrong.
_Avoid_: Impact

**Two-question review**:
Two reviewers in fresh contexts, one asking whether a change follows the repo's written rules (Standards), the other whether it does what was asked (Spec).
_Avoid_: Code review (alone), approval

**Review finding**:
One thing a reviewer reports, tied to a rule or a spec line; a lead to check, not a verdict.
_Avoid_: Finding (that's an audit's), comment (that's Canvas's), issue

**UX reviewer**:
A reviewer in a fresh context for a change to anything a person sees. It opens each changed view and state, at the sizes and themes the project documents, before it gives a verdict; a read of the code alone is not a UX review.
_Avoid_: Design review, QA (alone)

**Codex conversation test**:
A replay of an instructor's messages in Codex, on throwaway copies of a sandbox course folder with changes to Canvas blocked, that counts how often the instructor is asked or made to click.
_Avoid_: Harness, eval, baseline (that's one run's counts)

**Skill test**:
The same short conversations run with a skill and with it taken out, in Claude Code and Codex, to see whether the skill makes the difference it's meant to. Each has a note saying what the right move is; one is always a request where the right move is to do nothing or refuse.
_Avoid_: Eval, benchmark, A/B test

**Pretend instructor**:
The script that answers permission prompts in a Codex conversation test or a skill test: it allows toolkit runs, whose changes are blocked, and turns down anything that could reach Canvas another way.
_Avoid_: Clicker, mock user, auto-approver

### Toolkit and installation

**Toolkit**:
canvas-toolbox itself: the shared tools, skills, and constitution every course folder runs.
_Avoid_: Toolbox (in prose), framework, library

**Setup**:
Getting a folder ready to use the toolkit (`cb_init.py`): installs what it runs on, writes the course's settings, checks the Canvas token, and refreshes the course from Canvas. Started with `bin/cb-init` (Mac/Linux) or `bin/cb-init.cmd` (Windows), which install uv first on a new computer. Safe to run again.
_Avoid_: Launcher, installer (that's uv's)

**Toolkit update**:
Bringing a course folder's toolkit to its newest version.
_Avoid_: Update (alone), upgrade

**Course folder's Python packages**:
The Python packages a course folder with its own `pyproject.toml` installs for itself, pinned in its own `uv.lock`, apart from the toolkit's. A toolkit update names the ones the toolkit also uses that are older than the toolkit's, and on the instructor's yes brings them up to the toolkit's versions (`--catch-up-packages`).
_Avoid_: Packages (alone: an agent package is something else), dependencies (in prose), upgrade

**Course folder**:
One course's own folder (a git repository underneath): one course, one folder, one settings file, one editor window.
_Avoid_: Course repo, consumer repo, consumer

**Starter folder**:
The small folder an instructor can download to begin a new course folder, when their AI tool can't open the setup page (README, Step 3). It holds one `AGENTS.md`; typing `setup` in it installs everything, and the toolkit's rules then replace that text (#1111). In the toolkit it's `starter/`; each release carries it as `canvas-toolbox-starter.zip`.

**Canvas copy**:
Canvas's own copy of the course in the course folder, as HTML (`canvas-copy/`, formerly `course/`): what a refresh writes and an update sends. For a page, don't edit it; edit the course text. An assignment, quiz, discussion or the syllabus is edited here. Its `question_banks/` folder is the exception: its bank files are written by `--pull-banks` or by hand and an update sends them (see Bank file), and the search copies `question_bank_find --save` puts there are never sent (#888). Its `homepage.html` may also be written by the home page builder (`course_homepage_build`), from the schedule; an update sends it like a refreshed one, making it the front page if Canvas has none, and a refresh keeps it until then (#912). A course folder uses the new folder names or the old ones, never both (#824).
_Avoid_: `course/` (the old name), course mirror

**Course text**:
The course's pages as Markdown, where the instructor and the AI edit (`course-text/`, formerly `course_src/`); built into the Canvas copy before an update.
_Avoid_: `course_src/` (the old name), source folder, Markdown mirror

**Page frame**:
What a Canvas page holds around its text that the course text can't: a stylesheet link at the top (an institution's global stylesheet, say) and the `<div>`s wrapping the whole page (a theme's classes). A build keeps it, and leaves a page whose course text wasn't edited exactly as Canvas has it; an update doesn't send a page an older build stripped of it (#856).
_Avoid_: page wrapper, page chrome

**Instructor files**:
The instructor's own files kept with the course, such as answer keys, drafts, teaching notes, templates and helper scripts (`instructor-files/`, formerly `course_ref/`). A course update never sends them.
_Avoid_: `course_ref/` (the old name), reference folder

**Blueprint copy**:
The Blueprint's copy of the course in the course folder (`blueprint-copy/`, formerly `blueprint_course/`), written by the Blueprint update. Don't edit it.
_Avoid_: `blueprint_course/` (the old name), Blueprint mirror

**Flat layout**:
The older install shape, where the toolkit's files are copied directly into the course folder from a pristine clone. Still works and updates the same way; a layout move takes it to nested.

**Nested layout**:
The default install shape for a new course folder, where the toolkit is a visible subfolder of the course folder (`canvas-toolbox/`), and the course folder's AGENTS.md holds a copy of the constitution, then the course's own section, so any AI tool opened there loads the rules.
_Avoid_: Legacy mode

**Layout move**:
Switching a course folder from one layout to the other: flat to nested (`migrate_flat_to_nested.py`) or nested to flat (`migrate_nested_to_flat.py`). Optional; both layouts keep working. A preview first, then the change on the instructor's yes.
_Avoid_: Upgrade, conversion

**Folder-name move**:
Moving an existing course folder's folders to the new names (`migrate_folder_names.py`, #828): the Canvas copy, the course text, the instructor files and the Blueprint copy, with each folder's git history, the course's own ignore and local-only choices, and the folder paths recorded in `.canvas/`. It checks afterwards that git and the local-only check treat every file as before, and puts everything back if not. Optional; the old names keep working. A preview first, then the move on the instructor's yes.
_Avoid_: Rename (alone)

**What's new**:
The list a toolkit update prints of what changed for an instructor since the course folder's last toolkit update, from `docs/WHATS_NEW.md`: new options, new skills, changed behavior, and anything to do. Fixes are counted, not listed. The AI passes it on in plain words.
_Avoid_: Release notes, changelog (that's `CHANGELOG.md`)

**Update ping**:
The anonymous note an update sends the toolkit's maintainer when a course folder's toolkit version changes: the old and new version, Mac/Windows/Linux, flat or nested, and the computer ID. Sent only after the instructor says yes, once per computer (`cb_update_pings.py`); never names, courses or students.
_Avoid_: Telemetry, analytics, tracking

**Computer ID**:
The random number an update ping carries, so the maintainer can count computers. Made only when the instructor says yes, deleted when they say no, and tied to nothing else.
_Avoid_: User ID, install ID, device ID

**Pristine clone**:
The hidden, untouched copy of the toolkit inside a flat-layout course folder, used only as the update source.
_Avoid_: Hidden clone, cache

**Distribution manifest**:
The allowlist of toolkit files that reach a course folder.
_Avoid_: Payload list, file list

**Agent package**:
A named bundle of toolkit capability (course design, grading, student support) with a declared list of what it can do.
_Avoid_: Plugin, module

**Tool summary**:
One plain sentence about what a tool does for the course, with no tool or flag names, kept in the tool's agent package entry. With the skill that owns the tool, it's what an agent picks a tool by and what the catalog and other programs show.
_Avoid_: Tool description (for this field), docstring

**Canvas route**:
How a tool that changes Canvas does it, kept in its agent package entry (`canvas_route`, #814): the update from the course folder, which sends its copy of Canvas content to this course (`folder`); the course folder sent to another course, such as the Blueprint (`other_course`); or any other change, made by the tool itself even from a file it reads (`direct`), with one sentence on why the update can't make it, such as rubrics, grades or a change for one student. It tells an agent whether a change is made by editing the course folder and updating Canvas, or by running the tool, and each skill's tool table shows it.
_Avoid_: API route, write path, channel

**Capability notice**:
What a toolkit update shows when an agent package can now do more (a new tool that can change Canvas or something outside Canvas, a new credential): a plain summary the agent passes on to the instructor. Since 2.20.0 (#413) it no longer waits for approval; instead, in Claude Code, every run that changes Canvas asks the instructor to allow it.
_Avoid_: Capability consent (the old approval step), permission, opt-in

**Allow rules**:
Entries in a course folder's `.claude/settings.json` (and, for Codex, `.codex/rules/canvas-toolbox-checks.rules`) that let toolkit tools which never change Canvas run without a permission prompt. After the instructor has allowed three such runs in a course, the agent asks once whether all of them may run there without asking; a toolkit update then covers new ones too. The same yes lets plain previews by the tools that can change Canvas, and their few other runs that never change it, run without a prompt, decided run by run and not by a rule. Added only on the instructor's yes, and removed when they take it back; never for a tool that changes Canvas (those get ask rules instead, except in Codex while automatic mode is on), for the update itself (only automatic updates, once the instructor turned them on, run without asking), for printing, or for a tool that writes into another course folder.
_Avoid_: Whitelist, auto-approve

**Course glossary**:
A course's own words, kept in `GLOSSARY.md` at its course folder's root, apart from the toolkit's glossary.
_Avoid_: Local glossary, custom glossary

**Glossary map**:
`GLOSSARY-MAP.md` at a course folder's root: lists the toolkit's glossary and the course glossary. Written once by the toolkit's update, then the course's to edit: add the course's line when its `GLOSSARY.md` is created.
_Avoid_: Glossary index

**Constitution**:
The always-on rules in AGENTS.md that bind every session whatever the task.
_Avoid_: System prompt, policy

**Toolkit-only section**:
A part of the constitution only for changing the toolkit (how it's built, versioned and tested, and maintainer notes), marked so a course folder's copy of the constitution leaves it out.
_Avoid_: Maintainer section, dev notes

**Skill**:
A loadable playbook for one operating mode (grading, course build, audit, …).
_Avoid_: Mode file, agent

**Sprint**:
A few related bugs or enhancements to the toolkit, each a user story, built together and shipped as one version, ending with a retro. (Tests named `test_sprint…` are older and unrelated.)
_Avoid_: Spike, iteration, milestone

**Builder skill**:
A skill for changing the toolkit itself (grilling, spec, tickets, review, retro…): an unchanged copy from another project, kept in `builder-skills/` and never offered in a course folder.
_Avoid_: Dev skill, heavy skill

**Runtime adapter**:
A generated copy of the skills in the folder a particular AI tool reads; never edited by hand.
_Avoid_: Adapter (unqualified)

**Handoff**:
A dated, structured file passing work between repos or sessions, with a status that controls whether it may be acted on.
_Avoid_: Note, memo

### Student data (FERPA)

**AI-readable**:
Material with names replaced by codes, safe for the AI and the cloud: de-identified work, de-id codes or keys, grades without names.
_Avoid_: Zone 1, safe zone

**Local only**:
Material that links students to their names; it stays on this computer and is never shown to the AI, written to a log, or sent to the cloud.
_Avoid_: Zone 2, PII files, restricted

**Local-only list**:
`.claude/local_only.txt` in a course folder: the course's own patterns for local-only files, one per line, added to the toolkit's built-in list. A line starting with `!` lets an instructor-authored file through.
_Avoid_: Zone-2 file, ferpa_zone2.txt, exempt (for a `!` line)

**Git push check**:
The check before a git push that refuses to send local-only files, or a private folder's history to a public repo.
_Avoid_: FERPA pre-push guard, pre-push hook (in prose)

**Named working file**:
A file that may contain names and that the AI may read, under one rule: a name never appears beside a grade.
_Avoid_: Zone 2-adjacent, semi-restricted

**De-id master**:
The course-wide record of every enrolled student, linking each to their de-id code. It is local only.
_Avoid_: Roster, key file

**De-id code**:
A student's single stable, opaque, course-wide identifier (e.g. `S-68BC40`), safe to say to an agent.
_Avoid_: De-id key, deid code, student code, anonymous ID

**De-id key**:
An opaque label for one student's submission within one batch; a student has a different key in every batch.
_Avoid_: De-id code, token, alias

**Keymap**:
The local-only record linking each de-id key back to its student, used to re-identify a batch.
_Avoid_: Key file, lookup

**De-identify**:
Replacing names and identity in student work with de-id keys before anything reaches an LLM.
_Avoid_: Anonymize, scrub (for the whole process)

**Re-identify**:
Mapping keyed results back to students locally, by key and never by row order.
_Avoid_: Unmask, de-anonymize

**Format adapter**:
The de-identifier for one file type (Word, PDF, notebook, …).
_Avoid_: Adapter (unqualified), parser

**Name leak**:
A real name that survived de-identification.

**Token file**:
`~/.canvas/config` in the instructor's user profile: the Canvas token and Canvas address, shared by every course folder, owner-only, and never read by the AI. Tools load it in-process; `cb_enter_token.py --popup` puts the token there.
_Avoid_: Global file, global config, credential file, settings file (that's the course's `.env`)

**De-id master window**:
The read-only window `deid_master_view.py` opens on the instructor's own screen, showing the de-id master with a search box, so they can see who a code belongs to. They can copy a row's user ID or de-id code from it, never a name. The AI never sees it, and never takes a screenshot while it's open.
_Avoid_: Roster viewer, name lookup, popup (that's the token's)

**Token popup**:
The small password window `cb_enter_token.py --popup` opens on the instructor's own screen, where they paste their Canvas token; the script checks it and saves it to the token file. The AI never sees it.
_Avoid_: Password box, dialog, token window

**Credential**:
Anything that grants access: a Canvas token, an API key, a password or a private key. Never sent in a bug report or share; shown as `[REDACTED-CREDENTIAL]`.
_Avoid_: Secret, token (alone, for any credential)

**Known-names list**:
`.known_names.txt` in a grading folder: the names de-identification removes. It is local only. `grader_fetch` fills it with every student in the course, by full name and by the name they go by in Canvas; an instructor can add nicknames by hand.
_Avoid_: Roster (for this file), names file

**De-id re-check**:
Checking every grading folder's de-identified copies with the current name check, once after each toolkit update that changes the way names are removed (`deid_recheck.py`). Counts only. On the instructor's yes it de-identifies just the flagged copies again from their downloads, keeping every de-id key and every other copy.
_Avoid_: Rescan, re-scrub

**Set-aside folder**:
`submissions_deid/_REVIEW/`: where a format adapter puts a file it can't safely de-identify alone, for the instructor or TA to check before grading.
_Avoid_: Quarantine, review queue

**Student-facing text**:
Anything written for one identified student to read; refers to them by given name and last initial only.
_Avoid_: Message (alone), output

**Delivery details**:
The minimum identifying detail the user needs to find and confirm the right place to deliver student-facing text; never prose.
_Avoid_: Operator-facing scaffolding, context, notes

### Grading

**Grading area**:
The course folder's `grading/` folder: it holds every grading folder, and nothing in it goes into git except its own `.gitignore` and the voicing profile. Every install and toolkit update makes sure it's there.
_Avoid_: Grading folder (that's one assignment's), grading dir

**Grading folder**:
The local working folder for grading one assignment, inside the grading area. The tools' flag for it is `--challenge-dir`, an old name.
_Avoid_: Challenge dir, challenge (for an assignment), assignment dir

**Feedback file**:
One student's local file in the grading folder, named by de-id key, holding their grade and the comment to send.
_Avoid_: Comment file, per-student file

**All comments**:
The one file in the grading folder (`feedback/_all_comments.md`) that gathers every student's comment, grade and rubric marks by de-id key, for reading in the review.
_Avoid_: Review file, review surface

**Consensus grading**:
Grading the same work in three independent passes and reconciling them, instead of trusting one pass.
_Avoid_: Multi-pass, ensemble

**Hybrid grading**:
Routing each rubric criterion to the cheapest method that can check it reliably (script before LLM), with a human on top.
_Avoid_: Mixed grading

**Review gate**:
The rule that no AI-drafted grade or comment reaches a student until the instructor, or a TA they authorized, has read the work and the AI-drafted text, then approved twice. Its principle number is HG-5.
_Avoid_: Approval step, human-in-the-loop (alone)

**AI-drafted**:
Written by the AI and not yet reviewed: a grade or comment it wrote.
_Avoid_: Draft (alone, for this), suggested, proposed

**Review**:
The instructor, or a TA they authorized, reading every AI-drafted grade and comment before students can see them: in the tool before sending, or in SpeedGrader while they are held (a submission already posted can't be held).
_Avoid_: Review surface, check (alone)

**Review before sending**:
Reviewing in the tool, then sending grades and comments as final, so students see them once sent. The tools' flag for skipping the review hold is `--publish-now`.
_Avoid_: Final mode, post now, publish now

**Confirm the review**:
The first of the review gate's two approvals when reviewing before sending: the instructor or TA says they read every AI-drafted grade and comment. Changing a feedback file afterwards undoes it.
_Avoid_: Attest, self-attest, mark reviewed

**Review sheet**:
The local-only file of re-identified grades and comments that a grade update sends from. It is never what is shown in chat.
_Avoid_: Review surface, review file

**Confirmation phrase**:
What an instructor types at a terminal to approve a live grading write: `update canvas`. A pipe or script typing it is refused. It was `push` before 2.12.4; typing that now cancels.
_Avoid_: Push word, magic word

**Update grades in Canvas**:
Sending reviewed grades and comments to students' submissions in Canvas. Whether students see them yet depends on the posting policy and on whether the submission was already posted.
_Avoid_: Push, grade push, upload, post (that's Post grades)

**Grades only**:
An update that sends grades and no comment, whether the comments were left out on purpose or never written.
_Avoid_: Value-only, grade-only (in prose)

**Comments only**:
An update that sends comments and leaves grades as they are, to add or fix feedback on work already graded.
_Avoid_: Comment-only push, feedback-only

**Grade by completion**:
Giving full points to every student who submitted an assignment, whatever they wrote (`grader_completion.py`). A student who submitted nothing is left alone, and gets a zero only when the instructor asks for that.
_Avoid_: Participation grade, auto-grade, check-off

**End-of-term check**:
A read-only list of turned-in work that needs a look before final grades: not graded, scored 0, incomplete or blank, graded before the latest attempt, or marked missing (`grader_end_of_term_check.py`). What's new since the last run comes first.
_Avoid_: Sweep, grade audit

**Question score**:
The points one question of a Classic Quiz has for one student. Question scores add up to the attempt's total, so an instructor's own score for a question goes on the question (`grader_quiz_scores.py`), not on the total.
_Avoid_: Partial grade, item score

**Already graded**:
A submission Canvas shows as graded, with no newer attempt. A grade update skips it unless it is a regrade or a grade correction.
_Avoid_: Already pushed, done (for this)

**Replace a comment**:
Sending a new comment and deleting the toolkit's earlier one for the same student on the same attempt, so comments never stack. A comment on an earlier attempt is kept.
_Avoid_: Supersede

**Take back a comment**:
Deleting a comment the toolkit sent.
_Avoid_: Retract (in prose), unsend, delete (alone)

**Held grade**:
A grade entered in Canvas but hidden from students, on a submission not yet posted, because the assignment's posting policy is manual, whoever set it that way.
_Avoid_: Draft (alone), draft grade, hidden grade, unposted grade

**Review hold**:
The switch to a manual posting policy that a grade update makes before sending, so what it sends is held until the instructor posts grades, except on a submission already posted. It is recorded, so the posting policy can be put back. The tools' flag for it is `--hold`.
_Avoid_: Draft mode, draft (alone), hold (alone, for this switch)

**Post grades**:
Making an assignment's held grades visible to students, as Canvas's Post grades action does. After a review hold, the assignment stays on a manual posting policy, so grades sent later are held too, unless the instructor (or the course's setting) chooses to put the posting policy back. The tools' flag for it is `--release`.
_Avoid_: Release, released, publish

**Drop the hold**:
Ending a review hold without posting grades: the posting policy goes back to what it was before. The tools' flag for it is `--restore`.
_Avoid_: Restore, abandon, undo

**Grade kept back**:
One student's grade left unsent while their comment goes out, until they reply with what's missing. A feedback file asks for it with a `HOLD_<…>` marker in its heading.
_Avoid_: Hold (alone), withheld grade, held grade (that's a sent one)

**Lower a grade**:
An update that would replace a grade in Canvas with a smaller one. Refused unless the instructor says so for that run.
_Avoid_: Regression, downgrade

**Grading log**:
The local record (`.push_log.md` in the grading folder) of what each update sent to Canvas, per assignment and de-id key; a key already in it is not sent again unless the instructor says so.
_Avoid_: Push log

**Disclosure tag**:
The line appended to a comment sent to Canvas, saying truthfully what graded it, who drafted it, and who reviewed it. A comment the AI drafted always has one; words the instructor wrote themselves have none.
_Avoid_: Provenance tag, AI label, signature, sign-off

**Standing**:
A student's running overall grade, sent by the instructor to a no-submission column students see as "Your Grade."
_Avoid_: Your-grade column, running total, current grade

**Update standing in Canvas**:
Sending each student's standing to that column.
_Avoid_: Standing push, push

**Waiting**:
Submitted work that Canvas says still needs grading.
_Avoid_: Ungraded, needs grading, pending, queue

**Late submission**:
Work Canvas marks as turned in after its due date.
_Avoid_: Late (for work that is only slow to be graded)

**Grade correction**:
An instructor-directed change to a grade already in Canvas, with the old and new value recorded.
_Avoid_: Regrade (that's re-grading a resubmission), fix

**Regrade**:
Grading a resubmission again.
_Avoid_: Correction

**Andon**:
A built-in stop that halts a run when something is wrong (e.g. a comment would be sent twice), rather than letting it continue.
_Avoid_: Warning, check (alone)

**Voicing profile**:
The written description of the instructor's feedback voice, which all AI-drafted student-facing text follows: one instructor layer true in every course, and a course layer holding only what differs in that course (its level, openers, assignment shapes). The course layer wins on a conflict.
_Avoid_: Tone guide, persona, style, voice profile

**Voice samples**:
The instructor's own feedback comments from Course Sections they taught, with every name removed and every comment carrying a disclosure tag left out, gathered to draft or refine a voicing profile. Local only.
_Avoid_: Training data, corpus, comment dump

### Per-student interventions

**Intervention**:
Any change to one student's dates, limits, or requirements that the instructor directs.
_Avoid_: Exception, adjustment

**Accommodation**:
An intervention a disability-services letter entitles a student to.
_Avoid_: Intervention (when the letter is the source), SAS (alone)

**Time extension**:
More time on timed quizzes, as a multiplier of the whole time: "time and a half" is 1.5, double time is 2. More than 2 is sent only after the instructor confirms that number.
_Avoid_: Extra time, extension (alone)

**Late grace**:
Letting one student submit after the due date by removing the Until date for them; the work still shows as late.
_Avoid_: Late accommodation, reopen, late pass

**Reschedule**:
Moving one student's Available from, Due and Until dates by the same number of days.
_Avoid_: Shift, extension (alone), late grace (that keeps the due date)

**Assign to**:
Canvas's setting for who gets an assignment: everyone, or only the students in its overrides, with each override's dates. `assign_to_report.py` shows it, counting students.
_Avoid_: Visibility, differentiation

**Assign-to card**:
One box in Canvas's "Assign to" for an assignment: the Everyone card, or an override (a section's, a group's, some students'). Say "Assign-to card": a bare "card" is a card on the improvement board.

**Everyone card**:
The assignment's own dates under "Assign to": what every student not in an override gets. A class change edits the Everyone card; a student's accommodation is always its own override, a new Assign-to card. One Assign-to card's dates are never the class's: the toolkit reads the Everyone card with `override_assignment_dates=false` (L39, #894).
_Avoid_: Base dates, default dates

**Override**:
A set of dates on an assignment that applies to one student, a section, a group, or the whole course instead of the assignment's own; Canvas sets it under "Assign to". A section's override covering every student, or the whole course's, leaves the assignment's own dates to no one (`assign_to_dates.py --remove-whole-course-override` removes one). An unassign override takes the work away from the students in it. Not the word for getting past a check: say what is allowed, as the `--allow-*` flags do.
_Avoid_: Exception

**Excused**:
Canvas's mark (EX in the gradebook) for a student who doesn't have to do an assignment; it doesn't count toward their grade.
_Avoid_: Exemption, exempt, waiver

### Compliance (Title IV)

**Engagement**:
Academically related activity: a submission, quiz attempt, or discussion entry. Logging in is not engagement.
_Avoid_: Attendance, activity, participation

**Last engagement date**:
The date of a student's most recent engagement; the regulation calls it the last date of academically related activity.
_Avoid_: Last date of attendance, LDA, last login

**Unofficial withdrawal (UW)**:
A student whose last engagement falls before the UF date.
_Avoid_: Dropout, ghost

**Unofficial fail (UF)**:
An unofficial withdrawal with a failing grade, which makes the student a candidate for a federal-aid return calculation.
_Avoid_: F, fail

**Never participated**:
An enrolled student with no engagement on record.
_Avoid_: No-show

### Course improvement

**Improvement**:
One thing to fix, try, or revisit in a course, kept as a card on the course's board.
_Avoid_: Ticket, issue, task, finding (once it's logged)

**Board**:
A course's improvement backlog, with columns Backlog → Ready → In Progress → In Review → Done.
_Avoid_: Kanban, backlog (for the whole board)

**Finding**:
Something an audit observed; it becomes an improvement when logged.
_Avoid_: Issue, defect

**Planning interview**:
The AI's questions to the instructor before it changes the course, in rounds, each with its recommended answer, so "yes" accepts it; then one plan they approve with one yes. After an audit, the answers go on the improvement's card.
_Avoid_: Grill, grilling (the maintainers' word for changing the toolkit), interview (alone), survey

**Round**:
The planning-interview questions asked together, each one answerable without waiting on another's answer.
_Avoid_: Batch, step

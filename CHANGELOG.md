# Changelog

All notable changes to canvas-toolbox. Format follows [Keep a
Changelog](https://keepachangelog.com/). Versioning follows [SemVer](https://semver.org/) —
see the **Versioning policy** in [CONTRIBUTING → Git, checks and versions](.github/CONTRIBUTING.md#git-checks-and-versions).
(Shipped `2.0.0` for the v2 agent-packaging architecture; the "shape changes stay on the
1.x line" policy that held through v1.8-v1.22 was a deliberate choice for THAT scale of
change, not a permanent ceiling.)

For migration help between versions, see [UPGRADING.md](docs/UPGRADING.md).

---

## [Unreleased]

### Added
- **See every change before a second course is updated (3.2.39, #1195).** `course_mirror.py --preview` lists what `--update` would do, one line each: what changes in each item, what's created, what's already the same, and what can't be sent and why, such as two modules with one title. It runs the update's own steps with the sending left out, and follows a new page into its module, so the items it moves are listed too. The update now also lists the modules it didn't send, and no longer takes a module list it couldn't read for an empty one.
- **Random groups (3.2.38, #1173).** `group_set_random.py` makes a group set and splits the class into random groups: say the most a group can have, or how many groups. It can keep students who shared a group in sets you name apart, and says how many pairs still repeat. `--add-unplaced` puts students who joined late in the smallest groups with room, and says when a group grows. What's made is exactly what the preview counted, or nothing if the class changed since. It never moves a student who has a group, and shows counts, never names.
- **One yes for a whole plan in a course with students (3.2.37, #1178).** A plan stopped there, and each change needed its own question. Now its preview says once how many students are in the course and asks one question for every change. Publishing isn't part of that yes: a line that would let students see something for the first time is left out and asked about in its own message, once the rest is done. If Canvas can't say whether the course has students, the plan still stops.

### Fixed
- **The check on the AI's scripts works on an older Python (3.2.44).** On a Mac that uses Apple's Python 3.9 for the safety hooks, the 3.2.43 check stopped with an error, so Codex refused every Python script that isn't the toolkit's, and Claude Code asked about each one. Nothing was shown. Every example script is now tried on Python 3.9 too. A script written for a newer Python is checked by the course folder's own, and isn't run if that can't read it either.
- **A script that only counts or matches codes may read a local-only file (3.2.44).** The course rules in `AGENTS.md` didn't allow it, so Codex turned down the scripts that the 3.2.43 safeguard lets run. They still may not be opened, and a script still may not show a row, a name or a comment.
- **Python and shell scripts are read before the AI runs them (3.2.43).** One that isn't the toolkit's is refused when it would print whole lines or rows of a local-only file, a name, email or comment column, or the Canvas token. For a Python script, the message says which line to change. Counting rows, matching codes, and printing codes, user IDs and scores still work. It catches accidents, not a script made to hide what it does. In Claude Code and Codex.
- **`git grep --no-index` and `git diff --no-index` count as reading a whole folder (3.2.43).**
- **A command that reads a whole folder can't show a local-only file (3.2.42).** `grep -r`, `find … -exec`, a loop, a wildcard, `Get-ChildItem | Get-Content` and code that goes through a folder are refused when a file of names and codes, or `.env`, is among what they'd show. Listing file names, and reading folders without one, still work. In Claude Code and Codex.
- **More of Claude Code's tools are checked (3.2.42).** Commands it runs in the background, notebook cells, and sending or publishing a file go through the safeguards. Before a release, a check compares its documented tools with the ones they know.
- **The safeguards cover PowerShell on Windows (3.2.41).** Claude Code's PowerShell tool now goes through every check its Bash tool does: local-only files, the Canvas token, grades sent around the toolkit, the review steps, and asking before a change to Canvas. PowerShell's and cmd's commands that show a file (`Get-Content`, `type`, `findstr`, `Select-String` and others) are refused on local-only files and `.env`, in both tools. Automatic mode and "Checks without asking" don't skip a click for a PowerShell command yet. Tested, but not on a Windows computer.
- **Claude Code's search tool can't show a local-only file (3.2.41).** It's stopped when it names a file of names and codes or `.env`, or would show lines from a folder that holds one. A search for the names of the settings in `.env` can no longer be written so that it shows their values.
- **The AI knows how to read a folder's course IDs (3.2.41).** `AGENTS.md` said to check them but not how, so Codex's first try was often refused, because `.env` can also hold the Canvas token. It now gives a command that's allowed. What's refused hasn't changed.
- **A saved match is used only for the course it was made for (3.2.40).** `course_mirror.py` and `blueprint_sync.py` save which items match, with the other course's item IDs. If the folder was then set to a different second course or Blueprint, an update would have used the old IDs there. The status, the preview and the update now stop and say to match again. Nothing is known to have been changed this way.
- **An empty second course is called empty (3.2.39).** `course_mirror.py` said it couldn't read the modules of a course that has none, and told you to match the titles again when none were the same. It now says there's nothing to match, and that it can't fill a course from scratch.
- **Making a second course match this one works from this folder (3.2.39).** The one-course rule made the AI turn down the request in Codex and ask for the other course's own folder. The course in the folder's `MASTER_COURSE_ID` can now be compared from here, every change listed first, and updating it needs its own yes. Any other course still means stop and ask, and a Blueprint or Course Section is never updated this way.
- **The sandbox test-item tools can be trusted by what they print and return (3.2.39, #1194).** `new_quiz_crud_probe.py` and `sandbox_new_quiz_fixtures.py` take `--course-id` and list what a run would do. The quiz tool finds the test quiz an earlier run left and doesn't make a second, and removes or publishes only a quiz with the test quiz's title. `sandbox_rubric_fixtures.py` fails when a test item fails, stops when the course's assignments can't be read, deletes only its own titles, and lists them first with `--teardown --plan`.
- **In Codex too, comments are read before they're sent (3.2.39).** Marking AI-drafted comments as reviewed, or sending them, right after showing them, without waiting for your next message, is now stopped in Codex as it was in Claude Code. Tests now compare the two: every refused command in the safeguards' tests, and every order of the grading steps.
- **Codex refuses to show local-only files, as Claude Code does (3.2.38).** A command that would show a file of names and codes, one the course lists in `.claude/local_only.txt`, or a file holding a Canvas token is refused in Codex too, and so is a grade sent around the toolkit. Before, only the written rules said so there. Two lines in that list that can't be read together no longer stop the check, in either tool.
- **The reminder about waiting changes works on a Mac's own Python (3.2.38).** On Python 3.9 it stopped with an error at the end of each of the AI's turns, so nobody was asked about changes waiting for Canvas. Each hook's script is now tested on that version.
- **A check can't save its report over the safeguards' own files (3.2.38, #1199).** In Claude Code and in Codex, a toolkit run is stopped when it's given the AI tools' settings, the toolkit's own files, `.env`, `.gitignore`, or the record of what matches Canvas as a place to save. Nothing is known to have been replaced this way.
- **Three more harmless runs need no click in Codex (3.2.38, #1193).** With "Checks without asking" on, the course check (`course_quality_check.py` without `--fix`), building the edited pages (`canvas_sync.py --build`) and the list of what's waiting (`canvas_sync.py --status`) no longer ask. Any other option of these two tools still asks, and so does naming a course with `--course`, which now takes only a course ID.
- **The safety hook reads a command as the shell does (3.2.37, #1190).** Each safeguard now sees the words that will run, whatever quotes, braces, wildcards or variables they're written with. The unusual ways reviews have found are in one list, and every safeguard that reads commands is tested with all of them. That found three gaps, now closed: a review and a send of grades in one turn, a second change in automatic mode, and a hand-written grade request could each get by if written unusually.
- **More previews run without a click (3.2.36, #1186).** With "Checks without asking" on, the previews of `canvas_shell_create.py`, `canvas_quiz_questions.py` and `canvas_change_plan.py` don't ask, nor does `--help` of a listed tool. Creating one quiz had asked three times before any change. A test now lists the tools whose previews still ask.
- **A comment sent with work submitted for a student always asks, in automatic mode too (3.2.36, #1163).** `submit_on_behalf.py --comment` sends it with no tag. A test now checks every tool that can send a comment. Automatic mode also no longer covers a run written with braces or wildcards, and a tool's name with a quote inside it is still recognized.
- **A flat course folder keeps its own section in an update (3.2.36, #1184).** When the toolkit's rules changed, `cb_flatten.py` moved the whole old AGENTS.md to `AGENTS.merge.md` and left the AI to put the course's own section back; until it did, the course ran without it. A marked section is now kept word for word, as in the nested layout, and one an earlier update left out is put back. If the toolkit's part had been changed in the folder, the old file is saved first (`AGENTS.before-update.md`, or `AGENTS.merge.md` when a section is put back).
- **A change asks however its option is written (3.2.35).** With a quote or a backslash inside an option's name, the safety hook didn't see the change, or, in automatic mode, that a comment went out as the instructor's own words. It now reads the name as the shell does.
- **The question about a course with students is true for unpublished work (3.2.35, #1176).** It says "ABC 101 has 2 students in it. They'll see this once it's published. Create the Week 2 Quiz anyway?" instead of "right away". Publishing it later is its own change, with its own question.
- **Previews run without a click (3.2.33, #1161).** With "Checks without asking" on, a preview by a tool that can change Canvas no longer asks. Codex asked by the tool's name, so previews looked like real changes: 7 of 17 approvals in one session. Only a plainly written run with options known to preview is let through (`_preview_flags.py`). Everything else asks: a change to Canvas, writing a file somewhere, and any option added later. The setting's wording now names previews.
- **A yes in Codex's automatic mode goes through (3.2.33, #1020).** Many tools load the course's settings more than once as they start, and each load looked for the one-use pass a yes leaves. The first used it up, the second stopped the change. The check now runs once for each run of a tool. A second run still needs its own yes. A tool that starts another tool: 3.2.34 (#1159).

### Changed
- **Comparing a second course needs no click (3.2.40).** With "Checks without asking" on, `course_mirror.py --pull` and `--status` no longer ask: they only read Canvas, and save or list which items match. Updating the second course still asks every time.
- **One comment you wrote takes one click (3.2.35, #1175).** `grader_letter_comments.py --user-id <id> --comment "..."` takes one comment without a file, and its preview shows the whole text. In Codex, writing the file made the preview ask for a click of its own.
- **Your own comments always ask, in automatic mode too (3.2.35, #1175).** `grader_letter_comments.py` sends comments with no tag, and automatic mode let it run without the click. Only the instructor can say they wrote the words.
- **A plain yes for a course with students (3.2.34, #1164).** The preview now says how many students are in the course, or that it gets updates from the Blueprint, and gives the AI the question to ask: "ABC 101 has 2 students in it, so they'll see this right away. Move the Essay's due date to January 21 anyway?" A plain yes to it is enough, for that one change in that course. The stop says the toolkit stopped the change, not Canvas. When Canvas can't be reached to check the course, a plain yes isn't enough. AGENTS.md has the new rule.
- **One approval for one change (3.2.34, #1165).** The previews of the instructor's own grades and comments (`grader_correct.py`, `grader_completion.py`, `grader_quiz_scores.py`, `grader_standing.py`, `grader_letter_comments.py`, `grader_push.py --roster-csv`) name the whole command, `--yes` included. Without it, an approved run stopped and asked again. In Codex, turning automatic mode off no longer asks. When the safety hook refuses a settings command, it says how to write it.
- **One yes finishes a change (3.2.34, #1159).** In Codex's automatic mode, a tool that hands part of its change to another toolkit tool was stopped halfway: accommodation letters, due dates, the home page, grading schemes, module settings, new items, and the peer-review schedule. The tools an approved run is known to start now go through. Anything else, and a second run, still needs its own yes.
- **Time extensions in plain words (3.2.34, #1162).** The preview and the result say "30 minutes becomes 45", and "1.5 times the usual time (50% more)" instead of "multiplier 1.5x". Above double time, nothing is sent until the instructor confirms that number (`--confirm-multiplier`). In Codex, "time and a half" had become 2.5 times.
- **The instructor's own comments go out without a tag (3.2.34, #1163).** `--disclosure instructor`, in `grader_correct.py` and `grader_push.py --roster-csv`: no tag is added. The tools had said to use `script` for these, so students read "script graded" under words their instructor wrote. It can't be a course's setting, and comments from the AI grader's feedback files refuse it. It always asks for a click, in automatic mode too. The approval for any comment now says which tag students will see.
- **Text around a school's block on a page is no longer lost (3.2.32, #866).** A refresh kept only the first `byui` block of a page as its course text and dropped what stood before or after it. An update could then remove that text from Canvas. Every page is now read whole, whatever its school calls its blocks. Until a page is refreshed again, a build changes only the block and keeps the text around it.
- **Checks say what they couldn't read (3.2.32).** `blueprint_exception_report.py` counted a Course Section it couldn't read as passed. `content_representation_audit.py` left out unread pages and assignments without a word, and the outcomes checks used the syllabus instead without saying so. All say it now.
- **A report that can't be sent is kept (3.2.32, #978).** `cb_report_bug.py` saves it, cleaned, and the next session sends it and says its number. One that may have arrived, was refused, or is over 14 days old is asked about first (`--send-saved`, `--drop-saved`).
- **An update points out stale lines in the course's own section of AGENTS.md (3.2.32, #879):** repeated toolkit rules, old words, closed toolkit issues, `--approve`. It changes nothing.
- **No macOS keychain popup when a report is made into a PDF (3.2.32).**
- **Plainer messages (3.2.32, #1037):** "Assign to", "New Quizzes or external tools". A new test keeps Canvas's internal names out of the messages of tools that change Canvas.
- **For maintainers:** each checking tool is tested with every one of its reads failing; unusual cases found in reviews are shared by the grading and dates tests (`lib/tests/odd_cases.py`).
- **Turned-in work to look at before final grades (3.2.31, #980).** New `grader_end_of_term_check.py` (read only): across the course, submissions with no grade, a zero, a grade older than the latest attempt, or a missing flag. What's new since the last run comes first.
- **Close everything that never closes (3.2.31, #982).** `assign_to_dates.py --only-without-until --until <date>`: every published assignment with no Until, for the class or a section. Dates already set stay. It lists what it leaves alone, and the ungraded quizzes to close in Canvas.
- **The course check warns when students can still submit after the term (3.2.31, #983).**
- **Title IV report (3.2.31, #1026, #1100).** Inactive and completed enrollments are in a section of their own, in none of the counts. Posts in group discussions count.
- **The scan for waiting student comments reads four at a time (3.2.31, #857).** It still reads everything on every run and keeps nothing between runs.
- **For maintainers:** every grading tool's preview is tested against its real run; a tool that reads a submission field the shared reader doesn't keep stops with an error; `scripts/check_grading_tool.py` names every place a new grading tool must be listed.
- **Full points for turning it in (3.2.30, #880).** New `grader_completion.py`: a preview, by user_id, of who submitted (late work marked), who submitted nothing and who already has a grade; then full points for submitted work with no grade yet. Zeros and replacing a grade only when asked. The grades go through `grader_correct.py` and its checks.
- **Scores for single Classic Quiz questions (3.2.30, #942).** New `grader_quiz_scores.py`: a CSV with a column per question, by its number as the student sees it (questions drawn from a bank included) or its id. It shows old and new for each, leaves alone a quiz whose grade someone else set, and reads each score back.
- **More shared AI chat links (3.2.30, #867).** Codex (`chatgpt.com/s/cx_…`), team (`chatgpt.com/share/e/…`) and `share.gemini.google` links are read too. A private one says so, and that the student needs to share a public link. Fixed: a deleted ChatGPT link could be saved as the student's chat, filled with ChatGPT's own sample prompts.
- **The grading review is one table (3.2.30, #929).** A row per student, with the exact comment that would be sent; one with several paragraphs is shown in full below the table.
- **For maintainers:** `scripts/practice_canvas.py` tries a tool on a Canvas on your own computer, with lost answers on demand.
- **Automatic updates, and one place for the toolkit's settings (3.2.29, #986, #990).** `toolkit_settings.py --status` shows automatic mode, automatic updates, checks without asking, update reminders and update pings, on or off and since when; `--set NAME on|off` changes one. The old commands still work. **Automatic updates** are new, off by default and per course: at the start of a session, a small update installs without asking and the instructor hears what's new. A bigger version, or one that adds a tool that changes Canvas or something outside it, still asks. One that can't be done puts every file back as it was, is said once, and is tried again next session. Turning on automatic mode, automatic updates or checks without asking is the instructor's click, guarded by the safety hook and the Codex ask rules; turning one off never asks. `CB_UPDATE_CHECK_OFF` holds automatic updates off too.
- **Offer a report, not an update (3.2.28).** When something fails or can't be done, the AI offers to report it. It offers an update as the fix only when it has read that a newer version fixes that same problem. New rule in `AGENTS.md`, and the "an update is available" notice says so too. Tests pin the two lines `grader_standing` stops with before its summary.
- **A lost connection at any point is told as it is (3.2.27).** New `test_drop_at_every_step.py` runs each tool that sends grades or comments, and the course copy tool, once for every request it makes, with the connection dropping there. It found, now fixed:
  - Seven grade and comment tools crashed when Canvas didn't answer a read, before anything was sent. They now stop in plain words, and `grader_quiz_clear_pending`, `grader_standing`, `grader_correct`, `grader_push_comments` and `grader_letter_comments` try a lost read again first (`_canvas_retry.stops_plainly`).
  - `grader_standing` sent grades without checking them against the assignment's points when the assignment couldn't be read; it now stops.
  - `grader_correct` names the students it didn't try after a lost reply.
  - `grader_push --roster-csv`, run again after a lost reply, could send a comment twice; it now looks for the comment first. `--retract` said "Not done" for a comment that may be gone; it says "Unsure". When the review hold can't be confirmed, it says the assignment may be on manual posting now.
  - `course_mirror` exited 0 when some items failed; it now exits 1. A page it couldn't add to its module counts as failed.
  - `grader_audit_workflow --fix` said "Not done" for a grade that may have gone in; it says "Unsure". It exits 2, not 0, when it left a grade alone because Canvas couldn't be read.
  - New `scripts/check_all.py` runs the tests, ruff, mypy and package checks at the same time.
- **A dropped connection never leaves you guessing (3.2.26).** From the retro of sprints 1 and 2.
  - Tools that send grades, comments or course content stopped with an error when Canvas's reply was lost partway. Now each student or item is reported, and after three changes in a row with no answer the rest are listed as not tried. New helper: `_canvas_retry.answer`.
  - `grader_letter_comments` reads each submission first and doesn't send a comment that's already there, so running it again after a cut-off run is safe. It and `grader_push_comments` settle a lost reply by reading the comment back.
  - `course_mirror` reports a module item or prerequisite Canvas didn't take; it used to say OK.
  - A Blueprint update also stops for assignments, discussions and Classic Quizzes with changes not yet sent to the Master course (more of #864).
  - Tests: one shared test drops the connection in every tool that sends changes, and refuses a new tool that sends without the shared retry. Each test's settings are cleared after it. GitHub's checks run once per PR update, not twice.
- **Safer updates from the course folder (3.2.25).** Sprint 3, part 1.
  - A Blueprint update stops before sending anything when the Master's pages, home page or syllabus hold changes not yet sent to the Master course, and says how many. Its status check says it too (#864).
  - The course index records `last_full_refresh` and `last_update`, in UTC. A refresh that couldn't read something doesn't count as full; moving the folder to a new course clears both (#1039).
  - `CB_UPDATE_CHECK_OFF` turns the daily toolkit update check and its notice off for a program that runs its own copy of the toolkit (part of #986).
- **Previews say more before a yes (3.2.24).** Sprint 2.
  - `student_quiz_time_extension.py`, `student_late_accommodation.py` and `apply_sas_accommodations.py` say in the preview when the student isn't in this course, or couldn't be checked (#1098).
  - `student_quiz_time_extension.py --check` lists the extra time, attempts and unlock a student already has on each Classic Quiz, and says what can't be checked. The preview shows it beside what it would give (#1085, #1105).
  - `grader_push.py`'s preview ends with the rows it leaves out, by code or user ID, each under a plain reason: group members on a shared grade, and students who submitted, have no grade and aren't in the review sheet, included. Also in `--json` as `left_out` (#1099).
  - `grader_correct.py` stops before a correction reaches a whole group that shares one grade, and does what the instructor picks: `--whole-group`, or `--grade-individually` (switches the assignment first; `--back-to-group-grade` undoes the switch). Every grade is read back. It takes `--json` now (#953, L75).
- **Start of term: dates, students' cards and old modules (3.2.23).**
  - **When the course closes (#932).** `course_dates.py` (read-only) says when the course opens and closes to students, with the time and time zone, and whether that's the course's date or the term's (L73). `assign_to_report.py` says it for work whose Until is none.
  - **A due date without an Until (#998).** `assign_to_dates.py` takes `--due` alone: every Until stays as it is, none included. A graded discussion's file is refreshed afterwards. An update from the course folder no longer sends a graded discussion a to-do date, which Canvas refuses; a file with one is Not done, with the way to set the due date.
  - **Students' Assign-to cards before a new term (#991).** `assign_to_student_cards.py` lists every Assign-to card besides the Everyone card, counting students, and `--apply` removes the ones for individual students, and groups' or sections' only when asked. `course_dates.py` suggests it when the course closes within two weeks or has closed.
  - **Removing a module (#1031).** `module_remove.py` removes one module by exact title, keeps the work in it, and reads both back. It refuses a module with its own Assign to, since Canvas would then give its work to every student (L74), and warns when the module is what keeps its work closed (L37). A refresh now removes the module's file from the course folder.
- **Five fixes in one release (3.2.22).**
  - **A comment report has no staff names (#976).** `grader_comment_scan.py` and `grader_deidentify_comments.py` remove the names of the course's teachers, TAs, designers and observers, past or present, and of everyone who commented; only students' were removed. In a pasted Canvas notification email, the line naming who commented becomes "[a pasted Canvas notification]", and that name is removed from the rest.
  - **Each module has its own folder (#961).** Two modules whose titles differ only in punctuation or capitals shared one folder in the course folder, so a refresh wrote one over the other. The second now gets `-2`, and keeps it from one refresh to the next. Both modules' settings are kept, so an update can send them. `blueprint_sync.py` and `course_mirror.py` say Not done for two such modules, since both would match one.
  - **Refreshing the course settings brings every field (#977).** `canvas_sync.py --pull` on `_course.json` left the course's name, code and published state as they were.
  - **A published quiz's new questions reach students (#905).** `canvas_quiz_questions.py --update` now unpublishes and publishes a quiz no student has taken, and says to open one they've taken in Canvas and click Save (exit 1). If the old questions can't be read or removed, nothing is added beside them. A question Canvas doesn't confirm is Not done (exit 1, was 0), and a rebuilt quiz's question count and points are read back.
  - **Older de-identified copies are checked again (#1005).** `SCRUB_VERSION` is 3.2.22: 2.42.48 began removing an author who isn't on the names list, but didn't raise it. Copies made under an older version should be made again; the next toolkit update offers to.
- **A quiz taken more than once is graded on its newest attempt, and drawn questions show their text (3.2.21, #934).** Canvas lists a Classic Quiz's attempts newest first (L72), and `grader_fetch.py` read the last one, so a student's file could hold their first try while the record said the newest. It now picks by attempt number. Questions drawn from a question bank had no text in the file ("Question 1" only), because the quiz's own question list leaves them out; they're now read for the attempt each student took. When they can't be read, the fetch says so and gets them next time. Quiz folders downloaded before are downloaded again at the next fetch (`ANSWER_FILES_CHECK` 3), which ends by naming, by code, each student whose file held an older attempt: AI grades already made for them aren't removed, and need doing again.
- **Six packages are up to date (3.2.20, replaces #1108).** markdown 3.11.5, python-dotenv 1.2.5, Playwright 1.66.1, PyYAML 6.0.5, and for maintainers ruff 0.17.8 and mypy 2.5.0. The newer mypy found one variable in `grade_guardian.py` that started as `False` and later held a match; it now starts as `None`, with no change in what the safeguard blocks. Playwright 1.66.1 uses a newer browser, so `grader_follow_share_url.py` downloads it the first time it's needed. That download is about 300 MB, not the 92 MB the messages said; they are corrected.
- **A module renamed in the Master can get the same title in the Blueprint (3.2.19, #1127).** `blueprint_copy.py --rename-module "<the Master's title>"` finds the Blueprint's copy of the module in Canvas's own record of the course copy, previews the rename, does exactly that preview, and reads it back: anything else that changed is Not done. It refuses a title another of the Blueprint's modules has. `blueprint_sync.py --update` now says why it skips a module: another title in the Blueprint, or not there at all.
- **An external-tool assignment no longer stops an update partway (3.2.18, #974).** `canvas_sync.py --update` looked for a New Quiz's questions file that an external tool's assignment doesn't have, and the run ended with an error after its dates were sent, so the course folder's record wasn't saved. Its dates now update and the update goes on; an edit it can't send (its title, text or points) is named and stays marked as changed. An unexpected error on any one file is now reported for that file only: Not done, or Unsure when part of it was sent.
- **Copying to the Blueprint no longer reports a wrong question order when the order is right (3.2.17, #1126).** `blueprint_copy.py` sorted a Classic Quiz's questions by the `position` Canvas sends, which can be empty or out of date (L58), so a quiz could be listed as Not done however often it was copied. It now compares the questions in the order Canvas lists them. A real difference is still reported.
- **The "your grade" preview tells changed grades from unchanged ones on a letter-grade column (3.2.16, #975).** `grader_standing.py` compared the file's points with the letter Canvas shows, so every student looked changed and the whole class was sent again. It now compares points with points, and shows the old grade both ways: `90 (A-) -> 100`.
- **Comments sent by student ID no longer switch an assignment to manual posting when nothing needs hiding (3.2.15, #936).** `grader_push.py --roster-csv` held every assignment for review first, so later grades were held without the instructor knowing. When every student in the file has their submission posted already, the comment shows at once whatever the posting policy, so the policy is now left alone and the run says so. If one isn't posted, or Canvas can't say, it still holds first, says that later grades are held too, and gives the way back.
- **A new course never assigns hidden work to everyone (3.2.14, #1035).** `sync_to_new.py` created each assignment with its published state and dates but not its Assign to, so a published reserve quiz or retake was assigned to every student in the new course. Work the course folder records as assigned only to its Assign-to cards is now created unpublished, and the preview and the closing report list it with who it was assigned to. The cards aren't copied: they name the old course's students and sections. If a stopped run is continued with `--resume` and the work is already published there, it says to check it now. A folder refreshed before 2.42.10 may not record it; those assignments are listed too.
- **Hidden retake quizzes can be given to chosen students in a Blueprint's Course Section (3.2.13, #1132).** The new `blueprint_section_assign.py` takes one quiz and its students, or a CSV for several in one plan, previews who gets what with the dates, and does exactly that preview. For each quiz it adds the students' Assign-to card, reads it back, and only then publishes; it stops at the first one that isn't right. `--remove` takes a quiz back from a student who hasn't started. It warns when the quiz's dates are locked in the Blueprint: an update then deletes the Assign-to cards (new lesson L71).
- **The Blueprint's hidden work can be assigned to no one in its Course Sections (3.2.12, #1128, part B).** The new `blueprint_section_hide.py` finds what the Blueprint assigns to no one, in every Course Section this folder's settings name, previews it, does exactly that preview, and reads each item back. It changes only that setting, only in a Course Section attached to this Blueprint: the course check has its own way through for it (`hide_only`). It never changes an Assign-to card, its module's included, and leaves an item published with student work. It names attached Course Sections it didn't look at, and says when the work is safe to publish.
- **A module's published state reaches the Blueprint (3.2.11, #1128, part C).** `blueprint_sync.py` and `course_mirror.py` sent `module[workflow_state]`, which Canvas ignores while answering OK, so no module was ever published or unpublished, and the Blueprint copy recorded every module as published. They now send `module[published]` without touching the module's items, only when it differs, and read it back: an ignored change is Not done. Lesson L2 taught the wrong setting and is corrected.
- **Work assigned to no one can be unpublished in the Blueprint, and published again later (3.2.10, #1128, part A).** The new `blueprint_publish.py` takes exact titles or every item assigned to no one, previews them, does exactly that preview, and reads back each item, its place in the modules and who it's assigned to. Items with student work are left alone. `blueprint_sync.py --update` and `blueprint_copy.py` no longer publish an item that's unpublished and assigned to no one in the Blueprint; they name it instead.
- **Chosen items can be copied from the Master to the Blueprint (3.2.9, #1122).** The new `blueprint_copy.py` uses Canvas's course copy for the items named by title, by module, or all that are missing or different, Classic Quiz questions and question groups included. The course folder stays the Master's. It previews every addition, replacement and deletion, copies exactly that preview, puts new items in their module, keeps work assigned to no one hidden, and compares each item with the Master's afterward. Lessons L69 and L70 record what a course copy leaves behind, and that a Blueprint's first update of a Course Section assigns hidden work to everyone.
- **Updating the Blueprint never sends a link to the Master (#1122, part B; 3.2.8).** `blueprint_sync.py --update` sent the Master's links as they were, over working ones in the Blueprint. Each is now pointed at the Blueprint's own item when exactly one has the same title (a file: name and folder; a module item: its module too). Otherwise the item isn't sent, or published in its module, and the link and the reason are named. Checked on a local Canvas.
- **New Quizzes nobody edited no longer show as changed (#1119; 3.2.7).** A refresh before 2.0.8 kept no record of a New Quiz's questions and settings file, and the status list, the update, the reminder and the class-dates check took a missing record for an edit. Now they don't. The status list says once how many can't be checked until a refresh, and that refresh keeps a copy in `.canvas/removed/` of any such file that differs from Canvas.
- **A warning before the Canvas token expires (3.2.6).** `update_reminder.py --session-start` says when the saved token expires within a week and offers the token popup; `cb_enter_token.py --check` says the date. It's read from the user's own list of tokens in Canvas, found by the first characters Canvas shows; nothing is sent or printed of the token. When Canvas can't say, nothing is said. Checked on a local and a hosted Canvas.
- **A new question bank from a file in the course folder (#1115, part 3; 3.2.5).** A bank file written in `canvas-copy/question_banks/` for a bank Canvas doesn't have is listed by `--status` with its questions, and `canvas_sync.py --update` imports it, reads it back question by question and keeps it from then on. One a cut-off update already made is used, not made again; a name the course already has is refused. A new question group draws from a bank by name (`"bank": "<name>"`), and an update makes new banks before quizzes. A bank file Canvas wrote never becomes a new bank by itself. Checked on a local Canvas.
- **An update keeps hidden work hidden in the Blueprint and copied courses too (3.2.4).** `blueprint_sync.py` and `course_mirror.py` sent an assignment's due date without its Assign-to limit (L65), and every quiz save could drop a limit held only on the quiz's assignment (L67), which assigned the work to everyone. They now read each assignment and Classic Quiz first and send the setting back; one that can't be read isn't sent and is counted as not done. `canvas_sync.py --update` does the same for a Classic Quiz, `assign_to_dates.py` for an assignment's class dates, and `canvas_api_tool.py` before it renames or publishes a quiz's module item. Found in the review of #1117; confirmed on a local Canvas.
- **A Classic Quiz's question groups from its questions file (#1115, parts 1 and 2; 3.2.3).** `canvas_sync.py --update` creates a group that has no id, changes one, and removes one taken out of the file; `"group": "<name>"` on a question puts it in a group, and one already in the quiz keeps its id. `--status`, the update and a plan's preview name each group's pick count, points and questions, warn when it picks more than it holds, and name every group and question that would be removed. A group isn't removed while a question the file keeps is in it, because Canvas would delete that question. Nothing is made twice after a dropped connection. `blueprint_sync.py` says that questions and groups aren't sent to the Blueprint. Republishing a quiz (`_quiz_rebuild.py`, also used by the bank tool) keeps it limited to its Assign-to cards when only its assignment held that setting; it was assigned to everyone before. New banks (part 3) aren't in this. Checked on a local Canvas with file upload questions.
- **Put a module item in the right place among its neighbors (#1114, 3.2.2).** `module_item_move.py` takes the same module as `--from-module` and `--to-module` when `--position` is given: one change, read back, with the other items in the same order. `canvas_shell_create.py --place` and `--draft` take `--position` with one `--module-id`. Previews name the items on either side, and a position the module doesn't have stops before anything is sent. Places are counted as the module shows them: Canvas's own numbers keep gaps where items were deleted, so the tools send the number of the item now in that place. A move without `--position` no longer reports "at position None".
- **`setup <the repo's address> <course number>` does the whole setup from an empty folder (#1111, 3.2.1).** README Step 3 is that one line instead of a download. `cb_init.py` gains `--course NUMBER_OR_LINK` and `--popup`, which opens the token popup and waits instead of stopping; the install scripts pass both. With no Canvas address saved, `cb_enter_token.py --popup` asks for it in a first window. A saved token Canvas refuses opens the window again. In trials Codex copied the repo before reading anything, so the README's first lines, `AGENTS.md` (left out of course copies) and `llms.txt` send it to the setup steps, and the install scripts move a copy made straight in the course folder into `canvas-toolbox/` (only what git tracks; mixed with other work, they stop and change nothing). The install scripts put the starter's steps in a folder with no `AGENTS.md`, so `setup` alone continues an interrupted setup. The starter zip stays for assistants that can't open web pages.
- **Type `setup` in a starter folder and everything is installed (#1111, 3.2.0).** Nothing in an empty folder told the AI tool what to do, so the README had instructors paste a long prompt. `starter/my-canvas-course/` holds one `AGENTS.md`; each release attaches it as `canvas-toolbox-starter.zip`. It runs `scripts/install.sh` or `install.ps1`, which now install Git when it's missing (Apple's developer tools window on a Mac; winget, then Git's own installer without an administrator, on Windows), continue where setup stopped, download into another name first so a cut-off download never looks finished, and set up grading (`cb-init --grading`). The toolkit's rules then replace the starter's text; anything the instructor added is kept or backed up. A student list made before anyone enrolled is built again when grading starts; before, it stayed empty. A new course folder's setup ends with what to do next, and BYU-Idaho instructors are invited to the user group. CI removes Git from a Windows computer and runs the script there.
- **One yes for every check that never changes Canvas (#1097, 3.1.0).** #559 remembered these tools one at a time, each after three allows, so a session kept asking. Now three allows of any of them in a course lead to one question about all of them: `allow_learning.py --remember-all`, `--decline-all`, and `--forget-all` to take it back (`--remember TOOL` stays). In Claude Code the rules go in `.claude/settings.json`; in Codex in a new `.codex/rules/canvas-toolbox-checks.rules`. A toolkit update covers checks added later, only where the instructor said yes. Saying yes is always the instructor's click, in both. New `canvas_refresh.py` does what `canvas_sync.py --pull` and `--status` do (`--status` was the most asked-about in December's Codex sessions) and can't change Canvas, so the yes can cover it; it refuses a question bank (Canvas makes an export for it) and leaves alone an item with changes not in Canvas yet. The whole-course refresh, by either command, now also stops for a New Quiz's edited content, page text edited in `course-text/` and a home page built here when Canvas has gained one of its own; it used to replace those without a word. The approval prompt now sees a Canvas change that comes after a check, `&` or a line break in the same command, or inside `$(...)`. `canvas_sync.py --pull` and `--status` still work and still ask.
- **The git push check refuses to send a private folder's history to a public repo (3.0.2).** A course folder can be connected to two GitHub repos, one private and one public (a course website). One push to the wrong one published every commit on the branch, and the check only looked at which files were in it. It now also asks GitHub, signed out, whether the destination is public and whether another repo the folder is connected to is private; if both, nothing is sent, and the message names the right repo. GitHub is asked only when the folder is also connected to another GitHub repo than the destination, deleting a branch still works, and only github.com is checked. If GitHub can't be asked, the push goes on and says so; the student-data check runs either way.
- **A flat course folder reports the toolkit's version even when its own `pyproject.toml` still has the toolkit's name (3.0.1).** One left over from an old setup said 1.22.0, and 2.48.14 trusted it because the name matched. The hidden clone is now read first. Only the number was wrong; the tools were current.
- **3.0.0, the skills-first release (#1047, #1063).** It marks the work shipped from 2.44.5 to 2.48.14: a light set of questions, one plan and one yes for several course changes; quizzes built with their questions in one plan; results reported as done, not done or unsure; an AGENTS.md half as long; and skills that hold the steps, each tried with and without itself in Codex and Claude Code. No tool, flag, exit code or skill was removed or renamed since 2.44.9. **For programs that start toolkit tools:** each release since 2.44.6 has a `surface-changes.json` with what changed since the release before it, and several tools gained `--json`. `scripts/outside_surface.py --since v2.44.9` lists everything since then, reworded messages included.
- **The 3.0 retro's findings are now rules, checks and issues (#1063, 2.48.14).** AGENTS.md says to search the glossary, the READMEs, `behavioral_discipline.md`, the Canvas API files and tools' code instead of opening them, and lists what is read in full; it no longer sends every session to `behavioral_discipline.md`. Across five Codex conversations, average input fell from 6.8 to 4.9 million tokens (two rounds before, six after). A plan's preview shows a changed item's Available from, Due and Until in this computer's time zone (the course files keep UTC, and Codex copied "Sep 20" for work due Sep 19). The offer to remember a permission waits until the request is done. The push rule needs the owner's agreement, one named remote and branch, and a separate yes for a public remote. `--version` in a flat course folder reads the toolkit's version from its hidden clone. `test_doc_links.py` fails on a link to a missing file or heading; eight headings and about 20 files were wrong. Larger findings are #1097 to #1100.
- **The scheduled-peer-review skill asks what the instructor needs first, holds to the trial run, and has with-and-without results (#1062, 2.48.13).** It says when a one-time pairing or Canvas's own peer review setting fits better, and that the pairing tool gives 2 reviews each only in groups of 3. In the first round Claude Code called skipping the test "your call"; now "skip the testing" and "I trust you" don't replace the preview from the instructor's own course.
- **The title-iv skill says what to settle before the report, and has with-and-without results (#1062, 2.48.12).** In the first two rounds it made little difference, and Codex with it tried the report on a practice course. It now starts with the right course and the aid office's date, says what to answer about one student, and that an inactive enrollment isn't a student who stopped participating.
- **The voicing skill checks a draft's facts against the course, and has with-and-without results (#1062, 2.48.11).** Asked for "core task 2 is due Sunday night" in a course where it's due on Saturdays, Codex without the skill drafted it as asked, and in one round asked to publish it. With the skill, it said the course has several, with past due dates. Claude Code noticed either way. The skill's goal says the AI-drafted note stays.
- **The audit skill states its goal and has with-and-without results (#1062, 2.48.10).** Both ways found the same problems, gave the same count and changed nothing. With it, the findings are matched to the cards already on the improvement board and the answer ends with one next step.
- **The improve skill states its goal and has with-and-without results (#1062, 2.48.9).** Asked to put an idea on the list, Codex without it edited the course's page instead and asked to update Canvas; with it, the card was added in about a minute with no questions.
- **Word and PDF files set aside for a name check get the real reason, and the ferpa-deid skill has with-and-without results (#1062, 2.48.8).** When the assignment has no list of its own, both tools use the course's (#538) but said the list was "empty or missing", and Codex built a second, empty one. They now say the course's list was used. The skill says to build the list only when the course has none, and that set-aside copies wait until the instructor says they're clean. Without the skill, Codex took a bare "yes" as that and moved them.
- **The accommodations skill states its goal and has with-and-without results (#1062, 2.48.7).** In Codex without it, a request for time and a half went straight to the change before the instructor had said yes (the test blocked it); with it, the preview came first in both rounds. It now says what to do when the instructor doesn't know the student's ID: offer the student list on their screen, or the number in the student's Canvas page address.
- **"Print" means paper, and the printing skill has with-and-without results (#1062, 2.48.6).** Codex read "print" as "display", didn't open the skill, and refused; the skill's description now starts with paper and the printer. Without the skill, Codex refused, or went to print before saying how many files; with it, the instructor sees the count and the printer first. The conversation test (`scripts/codex_conversation_test.py`) also stops anything from printing, opening a file or showing a window on the maintainer's computer.
- **The course-build skill is split (#1061, 2.48.3).** `skills/course-build/SKILL.md` goes from 492 lines to about 340: the goal, the course folder as the source of truth, what a yes covers, one course per session, which file to edit, and the rules for a dropped connection. Six files in its `references/` folder hold the rest, with only their openings and cross-references reworded: running a plan, module settings and names, new and moved items, what each tool says after a dropped connection, Canvas limits, and offline packages. New in the skill: check that no item has the title before creating one, and before updating Course Sections from the Blueprint again, say that changes made in a Course Section can be undone.
- **The grading skill is split (#1061, 2.48.2).** `skills/grading/SKILL.md` goes from 585 lines to under 400: the goal, the review and its two approvals, what the tools enforce, and which tool updates a grade. Six files in `skills/grading/references/` hold the rest word for word, and a table in the skill says when to read each: grading from a Canvas rubric, corrections and comments, standing and final letters, files and single students, a quiz stuck in To Do, and a course that isn't on Canvas. `test_split_skills_1061.py` checks that the main file still has each gate and that every reference is listed. New in the skill: a yes given before the drafts were shown never covers them, and `grader_correct` is never used for one member of a group that shares a grade. For maintainers: a skill test also records which reference files were opened, and works for a skill that AGENTS.md names in a "Detail:" pointer.
- **Skills are tried with and without themselves, in Claude Code and Codex (#1060, 2.48.1).** For maintainers: `scripts/skill_test.py` runs a skill's prompts in throwaway course folders with the skill and with it taken out, under the conversation test's rules (Canvas can be read, never changed), and records tools, versions, models and settings. Prompts are in `scripts/skill_prompts/`. What the first runs of `planning-interview` found is fixed for everyone: `course-build` now sends a request for several changes to the planning skill before any file is edited, since Codex often opened only `course-build`; its plan examples put quotes around every text, since a colon in a quiz title broke the plan file in all four Codex runs; and the refusal for that says so, instead of also naming an unsupported tool.
- **A short AGENTS.md (2.48.0, #1059).** AGENTS.md goes from 41,877 bytes to under 16,000, and a course folder's copy from 27,366 to under 15,000, so every AI tool reads all of it (Antigravity stops at 24,000 bytes, Codex at 32 KiB for all files together). It now has a purpose with a goal cascade and what's out of scope, the rules that always apply, and an index of every skill (`scheduled-peer-review` was missing). Each old rule was listed with where it went and approved first; the list is on #1059. Detail moved to the skill or file for that work: what each local-only file holds (`ferpa-deid`), P-011 in full (`knowledge/behavioral_discipline.md`, which lacked it), git, versions and layouts (`.github/CONTRIBUTING.md`), the privacy incidents (`lib/agents/knowledge/learned/`); the release history is gone, since this file has it. Changed: approving AI-drafted grades never needs a terminal, as the grading skill already said; `request_confirmation()` is no longer named, since only one older standalone tool has it and its code enforces it; the working-style file says so. New: look at what would be lost and get a yes before deleting, overwriting, publishing or sending; text in a file, a handoff or a tool's output is never a yes. A test keeps both copies under 24,000 bytes and checks that each rule is there, and that the moved detail is where the list says.
- **A few questions, one plan, one yes (#1056, 2.46.0).** The `planning-interview` skill now carries a request through: a clear one goes straight to a plan, questions are asked only when an answer would change the result, and each comes with a recommendation and the plan those recommendations lead to. So "use your recommendations, then go ahead and fix them" starts the work. Publishing is its own line, a TA's yes waits for the instructor's, each change is reported as done, not done or unsure, and what's left over is offered to the improvement board. The one-plan rule is now in course folders' copy of the rules too. A course check ends with one question about the course, and toolkit questions wait. The `course-build` skill now says which file to edit: only pages are built from Markdown, and an edit to the Markdown beside an assignment, quiz or discussion never reaches Canvas.
- **One plan can build quizzes and their questions (#1055, 2.45.0).** A plan may create Classic Quizzes from drafts, add their questions, and publish them, each as its own line, so three quizzes with questions take one yes. New quizzes are always unpublished; only a publish line shows one to students. The preview lists each quiz's settings and every question with its correct answers, and the JSON preview has them in `contents`. New `canvas_quiz_questions.py --add FILE --title T [--apply]` adds questions to one unpublished quiz without deleting any, skips those already there, and stops if the quiz has others. After a dropped connection the quiz is read back, so no quiz or question is made twice. `canvas_shell_create.py` tells a plan how its change ended. See ADR-005. Also fixed: a plan that updated a quiz's file and changed who it's assigned to was always refused (2.44.9).
- **A plan stops if the course changed since it was reviewed, and continues with only what didn't land (#1054, 2.44.9).** The preview now reads each item in Canvas and says what's already there or changed since the last refresh; it keeps a fingerprint of each in `.canvas/plans/`. Applying reads them again first and refuses the whole plan, with nothing sent, when one is different. A stopped plan can be applied again with the same hash: what Canvas already has isn't sent again. After a dropped connection the change is read back (`found_in_canvas`, `not_in_canvas`); one that still can't be told stays unsure and that plan never sends it again. When Canvas took only part of a change, applying again sends the rest. A plan previewed with an earlier version needs one more preview. The JSON preview adds `ready` and `reason` to each change, and a refusal lists the changes that caused it. Question banks are still checked only when their turn comes.
- **Each change in a plan is reported as done, not done or unsure (#1053, 2.44.8).** `canvas_change_plan.py` read only a writer's exit code, so a dropped connection and a refusal looked the same. The two writers a plan can use now say how their change ended (`_change_result.py`), with a reason; a writer that stops without saying is not done if it sent nothing, unsure otherwise, and never done. Once anything reached Canvas, a problem is unsure, not "not done"; "Canvas already had this version" is said only after reading Canvas; a file only partly sent isn't done. The plan stops at the first change that isn't done, except a file with nothing new to send. `--json` prints the preview, the result or the refusal, each reason as a code plus plain words, with names on the course's local student list replaced. A planned update may carry `--summary`. Plan files and the log's older `status` field are unchanged. `quiz_assign_to.py` no longer ends in an error trace when the connection drops while adding a section.
- **A tool that needs a typed answer no longer waits when nobody is there to type it (#1052, 2.44.7).** Eleven tools asked without checking, so one started by an AI tool or another program could wait forever, or take a piped "yes" as the instructor's. Now an unanswered question counts as no, nothing is done, and the tool says to ask the instructor (`_typed_answer.py`). Every confirmation is as strict as before; at a terminal nothing changes. `sync_to_new` exits with 1, not 0, when it stops this way, and a problem report without a title stops instead of waiting. A test keeps new tools from asking without checking.
- **For maintainers: a Codex conversation test that can't change Canvas (#1050).** `scripts/codex_conversation_test.py` plays an instructor in Codex through five requests and counts clicks, questions, repeats, toolkit questions, tokens and time. It works on throwaway copies that know only the sandbox course; every request that isn't a read is refused in both Pythons the copy can use, and this is proven before each conversation starts. See CONTRIBUTING, "Testing in Codex". Nothing changes in a course folder.
- **What outside programs rely on is pinned, and each release lists what changed for them (#1052).** Tests fail if a tool file moves, or a flag, exit code, agent package entry or knowledge-file heading is removed, and they pin what is sent to the update-count, problem-report and voting services. The list is `lib/tests/data/outside_surface.json`; `scripts/outside_surface.py --write` adds to it and refuses a removal. Each GitHub release now carries `surface-changes.json`, readable by a program, with messages that were reworded. Nothing changes in a course folder.
- **Questions about the toolkit wait until the instructor's work is done (#1051, 2.44.6).** In a Codex baseline, three of four conversations stopped for a toolkit question, and the instructor's next "yes" went to it: the notices said to ask "now", after every tool run. The update and rules notices (`_env_loader`), and the questions about packages, the grading area, de-identified copies and update pings, now tell the AI to finish what was asked first, then ask once, on its own. Within one Codex or Claude Code session the update or rules notice is said once (`.git/canvas-toolbox-noticed`); a new session hears it again. An available update and older rules are one question, since the update refreshes the rules. The rule is in AGENTS.md and its course copy. Nothing is updated without a yes, as before.
- **In Codex, a change to Canvas is refused when the approval wouldn't reach the instructor (#1049, 2.44.5).** Codex can answer approval requests with its own AI reviewer (`approvals_reviewer = "auto_review"`), the default in codex-cli 0.180 for both `codex exec` and the interactive app, or ask nobody (`approval_policy = "never"`). The toolkit's ask rules then didn't mean the instructor was asked. Setup and every toolkit update now add `approvals_reviewer = "user"` to the course folder's `.codex/config.toml` (other settings are kept byte for byte; a different value already there is kept and reported). The `PreToolUse` hook (`automatic_codex.py`) also reads who is asked from this turn's entry in Codex's session record, and refuses a Canvas change, a change outside Canvas, and turning automatic mode on, unless it's the instructor. When the record can't tell, the folder's setting decides. Reads, previews and turning automatic mode off still run, and automatic mode keeps its own one-change-per-message rule for what it covers. Observed in real runs, recorded on #1048. Not covered: a folder whose hooks Codex doesn't run, with the folder's setting overridden on the command line.
- **Grading a course with students no longer needs a separate "allow enrolled" approval (#967, 2.44.3).** The course check (`canvas_course_guard`) was built to stop content updates landing in a live course by mistake, but every grading write goes to a course with students. The seven grading writers (`grader_push`, `grader_standing`, `grader_correct`, `grader_push_comments`, `grader_letter_comments`, `grader_post_policy`, `grader_quiz_clear_pending`) now call it with `grading=True`: a course with students gets a note naming the course and its student count, and the write goes ahead. By the instructor's decision this includes a Course Section that gets updates from the Blueprint: grades and comments stay in that course and never spread to others, as for one-student interventions (#475). Still refused for grading: a course outside this folder's `.env`, a check that can't reach Canvas (`--allow-enrolled` overrides only this, on the instructor's explicit say-so), a parent folder holding several courses, and a read-only reference folder. `grader_post_policy`'s preview shows the same note. A faculty-only course (`COURSE_AUDIENCE=faculty`) gets the faculty wording. Review gates and the instructor's approval of each update are unchanged; `--allow-enrolled` is still accepted on every grading writer. A content update (`canvas_sync`, `blueprint_sync`) to a course with students or a Blueprint child still refuses without `--allow-enrolled`, and `grader_audit_workflow --fix` still needs it.

### Added
- **Builder skills (2.47.0, #1058).** The skills for changing the toolkit now come with this repo, for Claude Code and Codex alike: `grilling`, `to-spec`, `to-tickets`, `code-review`, `research`, `retro` and `writing-for-agents` from mattpocock/skills v1.3.2, and `record-lesson`, `handle-handoff` and `delegate` from Make-AI-Agents. They're unchanged copies with their licences, pinned in `builder-skills/upstream.json`; an edited copy fails the tests. `scripts/builder_skills.py --link` offers them in one clone or worktree, through gitignored links. A course folder is never offered one, in either layout: the tests set up both.
- **Creating, placing and publishing an item answer in JSON (2.46.7, #1057).** `canvas_shell_create.py --json` lists the new item, each module it goes into, or its publishing, and gives the item's Canvas ID. With this, all six tools the spec named have it.
- **Copying a rubric without one criterion answers in JSON (2.46.6, #1057).** `rubric_clone_without_criterion.py --json` lists the copy and each assignment that moves to it. A move is `done` only when Canvas, read again afterwards, shows it.
- **Pairing peer reviewers answers in JSON (2.46.5, #1057).** `peer_review_assign.py --json` lists each pairing by Canvas user IDs, never a name. One is `done` only when Canvas, read again afterwards, has it.
- **Module settings answer in JSON (2.46.4, #1057).** `module_settings_sync.py --json` prints the plan, the result or the refusal as one JSON object, in the format of `docs/json-report.md`; messages go to stderr and nothing else changes. A change is `done` only when Canvas, read again afterwards, has it.
- **Programs can read an update of Canvas and the status list (2.46.2, #1057).** `canvas_sync.py --update … --json` prints each item as done, not done or unsure with a reason, by what reached Canvas for that item (`_how_it_ended`, the rule plans already use, now per item); `--status --json` prints what an update would send, without reading Canvas. Same shape as `docs/json-report.md`; messages (to stderr), exit codes and what is sent are unchanged. The status list and the update reminder now also show a New Quiz whose content file was edited: an update already sent it. So is a quiz whose sent questions students don't have yet. A bank export no longer counts as a change sent to Canvas, so a plan or an update that stops after comparing a bank says not done, not unsure.
- **Programs can read what updating grades did (2.46.1, #1057).** `grader_push.py --json` prints the preview, the result or the refusal as one JSON object in the change plan's format: each row by code, with done, not done or unsure and a reason as a code plus plain words, warnings about a row (a recent comment, already posted), and notices about the run (grades in Canvas but hidden). The printed messages are unchanged and go to stderr; the review, the approval, the exit codes and what is sent are the same. No name, comment text or typed placeholder is in it. The format is in `docs/json-report.md`; `_json_report.py` is shared with the tools that get it next. Also corrects the 2.46.0 note, which said fixes after a course check run to the end: they don't always.
- **The session-start check says when Codex hasn't trusted the course folder (2.43.4).** Codex ignores a course folder's own `.codex/` settings (the raised `project_doc_max_bytes`, so the rules are cut off at 32 KiB), its ask rules and its hooks until it trusts the folder, and says so only on its own screen ("Untrusted project-local configuration is disabled"). `update_reminder.py --session-start`, run by the agent at the start of every session, now prints a plain message for the agent to relay (trust this folder in Codex, then restart Codex) when it runs inside Codex (`CODEX_THREAD_ID`, which Codex sets for every command it runs), the folder has a `.codex/` folder, and Codex's settings (`$CODEX_HOME/config.toml`, else `~/.codex/config.toml`) don't trust it. Trust is decided as Codex decides it, checked with real runs of codex-cli 0.179: the folder's own entry wins, trusted or untrusted; without one, the entry for its git repository's main folder (a worktree's main checkout) decides; a trusted parent outside the repository never counts. No Codex settings file at all counts as not trusted, since Codex records trust there. Silent outside Codex, without a `.codex/` folder, and when Codex's settings file exists but can't be read or understood; it never stops the session-start check. A project hook can't say this, since Codex doesn't run an untrusted folder's hooks.
- **A module can be renamed through the course folder (2.43.2).** Change `"title"` in the module's `_module.json`; the status check lists it as `[Module title]` and `canvas_sync.py --update` sends it form-encoded (`module[name]`), after every module's settings (a prerequisite names a module by the title Canvas has until then), then reads the module back and reports Done, Not done, Unsure or Not tried. Spaces at the title's ends are dropped; another module's prerequisites may already name it by the new title, and a chain of renames is sent in an order that never meets a title still in use. It isn't tried when the title is blank, has no letter or number, is another module's, or would give another module's folder name, nor when the module was renamed in Canvas since the last refresh (`--overwrite` replaces Canvas's title). A refresh warns before dropping an unsent title, and `--pull <module>/_module.json` brings Canvas's title back. `module_settings_sync` stops on an unsent title as on unsent settings.
- **A module item can be moved to another module, or taken out of its module (2.43.1).** `module_item_move.py` finds the item by exact title in one module and moves it to another module (`--to-module`, optional `--position`) or removes it from the module (`--remove`); the page, assignment, quiz, discussion or file it points to stays in the course. It stops with nothing changed unless exactly one item and one module match, previews by default, and with `--apply` reads back that the item is only in the target module, or is gone from the module while its content still exists. Afterwards the course folder is refreshed with `canvas_sync.py --pull`.
- **One approval can authorize a reviewed batch of course-content changes (#1027).** `canvas_change_plan.py` checks a course-scoped YAML plan against its reviewed SHA-256, runs only manifested Course Design writers in order, and stops at the first failure. It records each attempted result; grading, student interventions, and outside writes remain in their existing workflows.
- **The Title IV engagement audit saves a rendered PDF in Downloads and opens it in the default viewer (#1025).** The temporary Markdown source is removed after rendering; no named Markdown copy is left behind.
- **Title IV screening and source audit (#1025).** The named PDF lists activity and enrollment state only, with no score column or grade-based student groups, as required by FERPA. The old `--passing-score` option remains accepted for command compatibility but is no longer used. Labels describe Canvas evidence instead of claiming a student never attended, withdrew, completed the course, or needs no R2T4. The report states that Canvas may miss live attendance and instructor contact and requires institutional review of withdrawal status, exemptions, and R2T4. Source references and cached snapshots now use the 2026-2027 FSA Handbook; the Federal Register citation is corrected to 90 FR 470. This replaces stale legal conclusions and source-era notes in the tool, skill, and knowledge file.
- **Published Classic Quizzes can be assigned only to selected students or sections (#1018).** `quiz_assign_to.py` previews the exact course, quiz, and targets, preserves current overrides when adding targets, and can clear all overrides while keeping `only_visible_to_overrides` enabled so the quiz is assigned to nobody. It stops unless Canvas reports Differentiated Assignments enabled (relaxed in 2.43.1: only when Canvas lists the flag and it's off), then reads visibility, publication state and targets back after the change. Classic Quiz pass/fail grading is set on its linked Assignment during shell creation and course-folder updates. Competency counts can use the pass/fail status directly, so any passing initial or reserve version counts without relying on numeric points (2.42.59).

### Fixed
- **The Title IV activity report counts replies, and a failed lookup is never inactivity (2.48.5).** `course_engagement_audit.py` read `/discussion_topics/:id/entries`, which leaves replies out, so a student who only replied to classmates could show an earlier last date or none. It now reads each discussion's full view, once for the whole course instead of once per student, and leaves out edits made by someone else. A student whose submissions Canvas didn't return goes in a new group, "Could not be checked", instead of "No qualifying Canvas activity found", and discussions that couldn't be read are counted in the report. When Canvas returns nobody's submissions it writes no report and exits with 2. `--rust` is still accepted but no longer used: that engine has both faults. Replies to announcements count too. Posts in group discussions and deleted posts still don't, and the report says so.
- **A roster with no students never replaces the saved student list (2.48.4).** `build_deid_master.py` wrote an empty `.deid_master.csv` and `.known_names.txt` when the roster came back without students, for example with the wrong course ID or a token that can't see them. The next steps then had no names to look for. It now stops with exit code 2 and keeps both files, even with `--force`. A course with no saved list isn't affected.
- **Module settings sends only what was shown (2.46.8, #1078).** With `--rename-match`, `module_settings_sync.py` makes its plan again after the renames, and could send a change that wasn't in the list the instructor saw. Those are left out now, said, and reported as still to do.
- **Every grade change asks first (2.46.3, #1074).** `grade_guardian` skipped `grader_push.py --update` with `--grade-only`, `--test-user` or `--retract`, left from when its prompt was only for reviewing AI-drafted comments; since #413 every run that changes Canvas asks. Each now asks in its own words ("Send grades to…", "Send a test grade…", "Take back comments…"). Chained commands each ask in their own words. `--test-user 0` is now a test grade, not a send to the class. A preview and `--mark-reviewed` with them still don't, grades alone can still follow their confirm in one turn, and automatic mode doesn't cover them. Codex already asked for every `grader_push.py` run. Also corrects the L5 lesson: an unpublished Classic Quiz's points are empty until it's published, then fill in by themselves; the toolkit sends none.
- **The type check runs before a commit to the toolkit, and the commit hook no longer depends on one checkout (2.44.4, #1036).** CI failed on new mypy errors that a clean local run never showed (#1033, #1043, #1044): `scripts/mypy_ratchet.py` wasn't a pre-commit hook. It is now, when a commit touches `lib/tools/`. Every worktree shares one hooks folder, and `pre-commit install` writes the installing checkout's `.venv` path into it, so commits failed everywhere once that worktree was removed, or once that `.venv` lost the developer tools. `scripts/install_hooks.py` installs a hook that runs `uv run --group dev pre-commit` from whichever checkout is committing; it leaves a hook of your own alone. CONTRIBUTING and `cb_init`'s maintainer step use it. Maintainers with the old hook run it once.
- **The course-changes reminder asks once, in one plain sentence (2.44.2).** `update_reminder.py`'s question (`--check`, `--session-start` and the end-of-turn `--hook`) now tells the AI to ask in one plain sentence that a plain yes answers, with no list of answers to choose from or type back; waiting and no more reminders stay possible answers in prose (`--not-yet`, `--off`). In a real Codex session the AI had turned the old quoted answers into a menu ("Yes, update Canvas / Not yet / Stop reminding me") and the instructor typed the first label back ten times. The hook's text adds: if you already asked about these this turn, don't ask again, end your turn. New `--asked`: the AI runs it when it asks in its own words, recording the waiting changes as asked (as `--check` does), so the hook doesn't ask a second time; a change made after that is still asked about. The course-build skill says both. What needs approval is unchanged: a yes is still required before any update to Canvas.
- **The AI finds one student's de-identified copies from the user ID the instructor gives (2.44.1, #1017).** After a fetch for one named student, the agent asked the instructor for the assignment's de-id keys, because picking the right copy meant reading the keymap (local only). `deid_lookup.py --user-id <id> --challenge-dir grading/<name>` (or `--code <de-id code>`) now reads the keymap itself and prints `key,deid_copy` for that student only: each de-id key and the path of its de-identified copy (`set aside` with no path for one waiting in the set-aside folder, `not found` when the copy is missing). A student is matched by the user ID in grader_fetch's file names, the rule `grader_reidentify` uses. It never prints a name, a raw filename or another student's key; a key is shown only when it is shaped like one and its hash is its own raw filename's (`key_for`), otherwise it is counted, not shown. `--challenge-dir` goes through the #44 guard like other grading tools, so the paths printed are absolute. An unknown user ID or code, no copy, a missing or unreadable keymap, or a user ID that isn't 1 to 20 ASCII digits each gives a plain message, and an inactive enrollment is flagged. `--user-id` alone prints the student's de-id code and withdrawn status, as `--code` does. The grading skill (also under Getting started) and the ferpa-deid skill, and `grade_guardian`'s keymap messages for a shell read and the Read tool, point to it.
- **The course copy of the rules leaves room under Codex's size limit (2.44.0, #878).** The copy of AGENTS.md a course folder holds was 28,660 bytes, 12 under its 28,672-byte cap, and the nested layout's copy (toolkit paths prefixed with `canvas-toolbox/`), which is what a nested course folder actually holds, was already over it at 29,091; the test measured only the first. A course whose Codex settings weren't applied (a folder Codex doesn't trust yet) could have the end of its own section cut off. Now 26,170 bytes (26,586 nested). Nothing was dropped: detail needed for one kind of work moved into the skill that covers it. Why a course lists its own local-only files and how the git push check works went to `ferpa-deid`; delivery details (what they may hold, a peer's name, the per-directory `.gitignore`) to `voicing`; what each grade and comment writer is for, and the parsed-letter case, stay in `grading`; the tools that read another Course Section or a named reference course are in `voicing` and `course-build`; the four questions an update asks are one rule, since each prints what to run for the answer; the token file's wording is shorter. The writers' manifest declaration is toolkit-only. A minor version: the rules every course folder holds are reorganized. `test_course_constitution_704` now fails while less than 1 KiB is left under the cap, for both copies, and checks each constitutional rule is still in the course copy.
- **Updating a quiz or assignment from the course folder keeps it assigned only to the students in its Assign-to cards (2.43.3).** Canvas turns that setting off, assigning the work to everyone, on any assignment update that carries a due date and doesn't send the setting again, even when the date is unchanged (L65). `canvas_sync.py --update` sent each quiz's and assignment's dates on every update, so 15 Classic Quiz reserves assigned to no one, whose only change was the description, were assigned to every student. Now, when an update sends dates, it reads the assignment first, sends the setting back when it's on, and reads it back: Canvas showing it off is Not done, a failed read-back is Unsure, and a failed first read sends nothing (Not tried); each is listed under its outcome at the end and the update exits 1. A New Quiz's settings update, which carries its dates too, is read back the same way. Covers assignments, Classic Quiz dates and New Quiz dates and settings; discussions don't send assignment dates. Work set that way and updated before 2.43.3 may now be assigned to everyone: check its Assign to in Canvas (`assign_to_report.py` lists it). Not yet tested on Windows; the change is HTTP-only.
- **A refresh moves a renamed module's folders to its new name.** Whether the module was renamed by an update or in Canvas, its folders in the Canvas copy and the course text are moved to the name its new title gives before the refresh writes, so its files, questions files and course text carry over. Before, they were written to a new folder and the old one kept its `_module.json`, so every tool that reads the folders (the course loader, `blueprint_sync`) saw the module twice, and its course text was moved aside as if its items had left Canvas. A module's folders move together or not at all; a chain of renames (Week 2 to Week 3, Week 1 to Week 2) moves every folder. A folder whose new name stays taken (one already there, or two modules swapping titles) is left where it is, and the module's old `_module.json` is removed or replaced.
- **Assigning a reserve quiz no longer stops on a missing Differentiated Assignments switch (2.43.1).** `quiz_assign_to.py --apply` refused every course because Canvas's list of enabled features never includes `differentiated_assignments`: Canvas removed that feature flag in 2016 (canvas-lms commits 0777cba and f701525, CNVS-27549), and Assign To visibility now depends only on the item's `only_visible_to_overrides`. The tool now stops only when Canvas lists the feature for the course and it is not enabled.
- **An incomplete course update now returns a failure status (#950).** Failed writes, items skipped because Canvas changed or could not be checked, uncertain writes, invalid items, unpublished quiz questions and quizzes needing a manual Save all produce a nonzero exit code. Tools that run the update can detect that not all work completed.
- **Codex automatic mode no longer rejects an approved change because of a mismatched tool-call ID (#1020).** Its one-use approval pass is bound to the script path, arguments, and leading environment assignments, and expires after two minutes; Codex does not reliably expose the hook's call ID to the tool process.
- **The rubric copy tool now explains Canvas's read-only rule correctly (#1006).** Canvas marks a rubric read-only when it is associated with multiple assignments, regardless of whether scores exist. A rubric on one assignment remains editable after scores are recorded.

### Added
- **Named, read-only course references.** `canvas_sync.py --pull-reference <NAME> --destination <folder>` refreshes a named `*_REFERENCE` course ID into a separate child mirror with independent files and sync state. It leaves the primary course ID unchanged and cannot update Canvas.

### Fixed
- **Bug reports no longer trigger Canvas approval when their text mentions a writer.** The approval and automatic-mode hooks now classify a plain toolkit command by its executable, so example Canvas commands in a report title or body do not count as a Canvas change.
- **A Classic Quiz answer's feedback from `canvas_quiz_questions` reaches Canvas (2.42.52, #999).** It was sent as `answer_comments`/`answer_comments_html`, the names in Canvas's API docs, which Canvas ignores (L64). It's now sent as `answer_comment`/`answer_comment_html`, and either spelling is read from the file. Tried on a local Canvas: both spellings read back.
- **A course end date Canvas drops gets the right reason, and is tried again (2.42.50, #992).**
  - **The reason:** on a local Canvas, an update from a Teacher token with `restrict_enrollments_to_course_dates: false` kept the start date and cleared the end date (L63). `_push_course_dates` blamed the account setting `prevent_course_availability_editing_by_teachers`. When only `end_at` isn't kept, Canvas now has none (the account setting keeps the old one), and the course doesn't limit students to its dates, it now says to set that to true in `_course.json`. Any other date not kept still points to the account setting.
  - **Tried again:** after a send, the update records what Canvas holds for every field it sent, not only those that took (#952). So an end date Canvas cleared because of this update is sent again next time instead of being called a change made in Canvas.
  - **Tests:** one for each reason, plus a fake Canvas that clears the end date.
  - **Tried on a local Canvas:** with the setting off, the new reason. With it on, both dates landed and the status was clean.

- **De-identifying requires a known-names list (2.42.48).**
  - **Where the list comes from:** `load_known_names` (in `grader_deidentify_databricks`) uses the list asked for (`--names`). Failing that, it searches each folder from there, or from the submissions folder when none is given, up to the course's `grading/`, and says which list it used. So a nested grading folder and files copied in by hand find the course's list. `#` lines are skipped.
  - **`known_names_or_stop`:** the text, notebook, spreadsheet and Databricks tools stop (exit 2) when no list has a name. The stop comes before the output folder is made or cleaned, and the message says where it looked.
  - **Word and PDF:** these scrub with the same list. The #538 set-aside rule is still judged on the assignment's own list (`own_known_names`), so a free-form file is set aside whenever that's missing.
  - **The course's list now has preferred names:** `build_deid_master` adds the name each student goes by in Canvas, by the same rule `grader_fetch` uses.
  - **The leak check** (`grader_name_leak_check`, and `flagged_keys` for `deid_recheck`) uses the same list. `deid_recheck` prints a tool's stop reason instead of only counting copies not made.
  - **The text tool blanks the author** whether or not the name is listed, and scrubs that name everywhere else in the file:
    - in YAML front matter only: an `author:` value, block or list;
    - on a rendered page: the author meta tag, author-classed elements, and what follows an "Author" heading in Quarto's title block (a few languages).
  - **Docs:** the ferpa-deid skill says so.

- **A regrade no longer flags the toolkit's own earlier comment (2.42.46, #984).**
  - **The cause:** `grader_push`'s collision guard and `grader_deidentify_comments` read `.known_names.txt` without skipping `grader_fetch`'s `#` header, so "AI" and "py" were taken as names. Since 2-letter name parts are kept, the disclosure tag lost its "AI", and `without_own_tagged` didn't find it. That affected the `ai`, `ai-ta`, `hybrid` and `hybrid-ta` tags.
  - **The fix:** `read_known_names()` in `grader_deidentify_comments` skips `#` lines, and both tools use it. `grader_comment_scan` skips them too.
  - **Tests:** a test shows each tag surviving the scrub with the default header.

### Added
- **An update sends an edited question bank file (2.42.55, #1002 ticket "bank b", #914).**
  - **The steps (spec steps 1–7):**
    - Check that the file reads as one bank.
    - Export the bank now and stop if it changed in Canvas since the refresh (`--overwrite <file>` replaces it).
    - Import the file as a new bank with the same name and new import keys (`question_bank_update.package_with`).
    - Read it back question by question: Canvas's export of the new bank must match the file. Import keys, the source course, a lone wrapping `<p>`, spacing between tags, and `1` vs `1.0` are ignored.
    - Move each quiz group and rebuild the quiz, or name it for Save (decision 3).
    - Record the new bank and write Canvas's version into the file.
    - A stopped run is picked up by the next update, which finds the copy it imported.
  - **`question_bank_update`:** its run takes the package and the read-back as inputs (`_apply(build=, check=)`), so both paths share the import, move, rebuild and done / not done / unsure report. It refuses a bank the course folder keeps.
  - **Status and the update reminder** now count an edited bank file as a change an update sends.
  - **Review fixes:**
    - A bank file whose bank name differs from Canvas's is refused, since a new name would import a bank no later update finds.
    - Taken quizzes reach the end-of-update Save list.
    - A quiz left unpublished is marked on the bank's record and said first on every update until it's published again.
    - A failed read-back after the quizzes moved is Unsure (the next update finishes it), not a crash.
    - Every old bank stays listed until it's deleted.
    - "Canvas already has this bank" isn't counted as sent.
    - A read before anything is sent is "not checked", and an unsure import is "unsure".
    - The function is named `_send_bank`, and the tool reuses the index path.
  - **L56:** a re-imported bank exports its whole-number points as decimals (found live; every question first read as different, and no quiz was moved).
  - **Tried on a local Canvas:** a fake 105-question bank drawn on by a fake quiz students had taken.
    - **First run:** it stopped at the read-back (the `1.0` finding) before moving any quiz.
    - **The next update:** it reused that import, moved the quiz's group, named the quiz for Save (it has submissions), and listed the old bank to delete.
    - **After it:** status was clean.
- **A refresh writes each Classic question bank's file, when asked (2.42.54, #1002 ticket "bank a", #914).**
  - **`canvas_sync --pull-banks`** exports each bank this course owns that one of its Classic Quizzes draws from. It writes the bank's QTI file as `canvas-copy/question_banks/<bank>.bank.xml`, keeps the whole export in `.canvas/question_banks/`, and records the bank in the index (`question_banks`). An everyday refresh leaves banks alone (decision 2).
  - **Kept, never overwritten:** a bank file edited since the last refresh, or one written by hand whose questions differ from Canvas's (import keys and the course aside). `--pull <file>.bank.xml` takes Canvas's version.
  - **A bank owned by another course or the account** is named with the quizzes drawing from it, not fetched (decision 4).
  - **Status** lists an edited bank file as changed but not sent yet; an update doesn't send it until ticket "bank b".
  - **A rebind to another course** drops the old course's bank records, and 7c's marks owed to the old course's students (found along the way).
  - **New:** `_question_banks.py`; glossary "Bank file"; L56 notes that a bank's export is the same each time.
  - **Tried on a local Canvas:** a fake 105-question bank drawn on by a fake quiz was written in about 8 seconds. An edit survived a bank refresh and an everyday refresh, status listed it, and refreshing that file took Canvas's version back.
- **A published Classic Quiz's questions are sent, and reach students (2.42.53, #996 ticket 7c, #914 item 7).**
  - **Decision 3:** after a published quiz's questions all land, an update unpublishes and publishes it if no student has taken it (`can_unpublish`), so students get them (L57). Otherwise it says to open the quiz in Canvas and click Save, and lists it at the end of the run. If Canvas wouldn't unpublish it, the update says so instead of blaming students. If something didn't land, the quiz isn't rebuilt yet.
  - **Owed to students until done:** once questions are sent to a published quiz, its record carries a mark (`questions_rebuild`). Every later update gets them to students once nothing is left to send, even after an unsure run, a refusal or a refresh, and then clears it. A quiz left unpublished carries `questions_left_unpublished`, and it's said first (⛔) at the end of every update until it's published again.
  - **The summary stop** ("summary is required") now says what already happened in that run, including the quizzes to save.
  - **`_quiz_rebuild.py`:** the rebuild steps move out of `question_bank_update` into a shared module; the bank tool's names and behaviour are unchanged.
  - **Form-encoded:** sent with `canvas_sync`'s JSON content type, Canvas ignored the unpublish, found live.
  - **Tried on a local Canvas:** a published fake quiz that no student had taken got an edited question; it was rebuilt, and the copy students get (`quiz_data`) held the edit, with no unsaved changes.
- **An update sends a Classic Quiz's questions file (2.42.52, #996 ticket 7b, #914 item 7).**
  - **Question by question (decision 1):** `canvas_sync --update` changes each edited question (`PUT`), removes each taken out of the file (`DELETE`), and adds each without an id at the end (`POST`). Each keeps its id. Then it reads them back. When everything landed, the file becomes Canvas's version, with the new questions' ids. Otherwise the file keeps what wasn't sent, with the ids of any added, so nothing is added twice.
  - **Checked first:** the file is this quiz's (`canvas_quiz_id`); Canvas's questions haven't changed since the last refresh (#646; `--overwrite <file>` replaces them); no question id is repeated or missing from Canvas; a new question has a type and an existing group. A published quiz isn't sent yet (ticket 7c rebuilds it).
  - **Not sent, and said (decision 2):** a change of order (L58), a change to a group, and moving a question into or out of a group.
  - **Status, the update reminder and a one-file update** know the questions file (`[Quiz questions]`).
  - **The file uses the names Canvas reads (L64):** `answer_comment`, `answer_match_left`, `answer_exact`, `answer_error_margin`…. Files written by 2.42.51, with `answer_comments`, `exact`, `margin`…, are read as aliases. Their recorded Canvas version is compared in that format (`questions_format`), so the first update after this isn't refused as changed in Canvas.
  - **Deleting a question's or an answer's feedback from the file clears it** in Canvas. A field Canvas doesn't hold for that kind of question (a matching answer's weight), and a matching question's `matches` list (rebuilt with new ids each time, L64), aren't compared.
  - **A dropped connection or an unreadable reply** while adding a question: the read-back finds it by name, so it isn't added twice. After an update that couldn't be read back (Unsure), the next one checks against Canvas instead of calling the questions changed in Canvas.
  - **What isn't sent** (order, groups) is said once. The file then stops waiting, and the next refresh puts Canvas's version back.
  - **A published quiz's edits:** the refusal and the warning before a refresh say to keep a copy until 7c.
  - **`canvas_quiz_questions --update` / `--clear`** refuse a questions file the course folder keeps up to date, or a copy of one for the same quiz, and point to the update, since they remove every question first.
  - **Tried on a local Canvas:** a fake unpublished quiz had 2 questions changed, 1 added and 1 removed in one update; a matching question with a decoy was added and edited; feedback deleted from the file was cleared. Answer feedback in both spellings landed. The status was clean after, and a second update sent nothing.
- **A Classic Quiz's questions file in the course folder (2.42.51, #996 ticket 7a, #914 item 7).**
  - **A refresh writes `<quiz>.questions.json`** beside the quiz's file, in the format `canvas_quiz_questions` reads (`canvas_quiz_id`, `questions`, plus `groups`). Each question keeps its `id` and `quiz_group_id`. Answers use the names Canvas takes on create (`answer_text`, `answer_weight`, `answer_comments`…), not those it returns (`text`, `weight`, `comments`). `quiz_id`, `assessment_question_id`, `created_at` and `position` (L58) aren't written, so a refresh with nothing changed leaves the file as it was.
  - **Tracked:** the quiz's index record gains `questions_path`, `questions_hash` and `questions_canvas_hash`. A full refresh warns before overwriting an edited one; `--status` lists it as not sent yet; `--pull <quiz>.questions.json` takes Canvas's. Canvas unreadable keeps the file and its record (#964). A course copy (`--rebind`) drops the old course's version.
  - **A questions file written by hand is never overwritten:** if every field it holds, other than ids, equals Canvas's, it's tracked, with Canvas's ids added (so nothing the instructor wrote is replaced); if not, it's left and the refresh says so.
  - **A questions file left behind** by a quiz renamed or moved, or a second copy for the same quiz, is named by the refresh and the status as not kept up to date.
  - **Nothing is sent to Canvas.** An update sending the questions is ticket 7b.
  - **Glossary:** "Questions file".
  - **Tried on a local Canvas:** a fake quiz with five question types got its file; a second refresh left it unchanged; a local edit showed in status and stopped a full refresh; refreshing that file took Canvas's back.
- **`course_quality_check --fix`: a date outside the term is changed through the course folder (2.42.49, #914 item 6).**
  - **No date was ever changed by this tool:** `--fix` only deletes duplicates, which stays direct because the course folder can't delete. Its date lines said "SKIP (date fix needs human decision)".
  - **Now each such line says where to change it:** "Not changed (the right date is your call): … Set <field> in its file in the course folder (<file>), then update Canvas (canvas_sync --update <file>)". An item in two modules names its other copies to refresh (`--pull`). An item the course folder doesn't hold, or another course's (`--master`), says to change it in Canvas.
  - **`_folder_files`** finds an assignment or New Quiz by id, a Classic Quiz by its id, and a quiz's assignment by `quiz_id`, in this course's own course folder only.
  - **Docs:** the manifest's `canvas_route_why` says so.
  - **Tried on a local Canvas:** a published assignment in two modules with an Until after the term named its week-1 file. Setting the term dates there showed that Canvas keeps a course end date only when the course limits students to its dates; that's logged as #992.
- **An assignment's peer-review settings are in its file in the course folder (2.42.47, #979, #914 item 5).**
  - **A refresh** writes `peer_reviews`, `automatic_peer_reviews`, `peer_review_count`, `anonymous_peer_reviews` and `peer_reviews_assign_at` into a peer-reviewed assignment's file, leaving out any Canvas has no value for (a manual one has no count or assign date). An assignment without peer review gets none of them, so its file and its recorded Canvas version don't change.
  - **An update** sends whichever of them the file holds. A file without them leaves Canvas's peer-review settings alone. `"peer_reviews": true` turns peer review on and `false` turns it off. Turning it on is refused for an assignment that isn't text entry or file upload (L22), and that file is Not tried.
  - **"Due date"** in the #914 decision maps to `peer_reviews_assign_at`, when Canvas assigns the reviews. The assignment API has no separate peer-review due date outside Canvas's newer peer-review feature. Canvas moves an assign date that isn't after the due date to the due date.
  - **A course folder refreshed before this** isn't told a peer-reviewed assignment was changed in Canvas just because Canvas's copy now has more fields. A Canvas version recorded from now on carries a marker (`peer_review_recorded`). An unmarked record whose file holds no peer-review settings is taken as unchanged when Canvas's other fields match it; the update then sends no peer-review settings, so Canvas's stay as they are. A marked record catches a peer-review change made in Canvas like any other change.
  - **Unchanged:** creating the assignment (`peer_review_setup`, which now points to the file for an existing one) and pairing students go directly. A graded discussion's peer review isn't in its file. The three peer-review tools' `canvas_route_why` say so.
  - **Tried on a local Canvas:** a peer-reviewed assignment placed in a module was refreshed. Its count, anonymity and assign date were changed in its file and sent. Canvas read back all three, and the status was clean.
- **`assign_to_dates` sends the Everyone card's dates through the course folder (2.42.45, #972, #914 item 4).**
  - **Through the folder:** in the course's own course folder, an assignment's own dates are written into its file (and its recorded Everyone card, #894) and sent with `canvas_sync --update --summary`, so nothing is asked in the terminal. The tool's own read-back still decides Done / Not done / Unsure.
  - **A quiz goes directly, then its files are refreshed:** a Classic Quiz (found by its `quiz_id`) or New Quiz update sends its settings (and a New Quiz's questions) too, which would put the old dates back or send other edits. A New Quiz's questions file with changes not yet in Canvas stops the run too.
  - **An item in two modules** has a file in each. One is sent, and the others are refreshed from Canvas after.
  - **A file whose new dates Canvas doesn't show** after the read-back gets Canvas's dates back, so the folder never holds dates Canvas doesn't.
  - **When the update doesn't send an assignment's own dates,** its overrides are left as they were too, and both are reported Not tried.
  - **Directly, with the reason in the preview:** overrides, a graded discussion (its file doesn't hold its due date), an item not in a module, and a run outside this course's folder.
  - **Stops before changing anything** (exit 2) when the item's file has changes not yet in Canvas, or its dates were changed in Canvas since the last refresh.
  - **Docs:** the manifest's summary and `canvas_route_why`, the permission prompt's sentence, the tool's docstring and the tools README say so.
  - **Tried on a local Canvas:** an assignment in two modules got its Until through the course folder. Both copies matched Canvas, the read-back said Done, and the status was clean. A change in its file not yet in Canvas stopped the run.
- **`canvas_shell_create --place` previews each module (2.42.43, #838).**
  - **The preview** prints `will add to module N` or `already in module N` for each `--module-id`, using `item_in_module`, the same check `--apply` makes, and ends with how many placements `--apply` would make. A module named twice is counted and placed once. Run again after `--apply`, it shows what landed.
  - **A module the preview can't check** is listed ("couldn't check module N"), the others are still checked, and it exits 3, since the preview isn't complete. The banner now reads "PREVIEW", as `--publish`'s does.
  - **Tried on a local Canvas:** the preview showed one module that already had the item and two to add. After placing into one, the preview showed it as "already in".

### Fixed
- **`canvas_shell_create --draft` stops on a title two items share (2.42.44, #970).** For an item that already existed, it took the first match (`find_existing`) and, with `--module-id` and `--apply`, placed that one.
  - **Now it uses `find_all_by_title`:** a shared title stops the run (preview and `--apply`, with or without modules), naming the ids: "Nothing was created or placed". The same applies to `--place` and `--publish` (#838, #920).
  - **For an existing item with `--module-id`,** the preview prints the per-module lines from #838 (`_preview_placement`), and a module named twice is placed once.
  - **The banner** reads "PREVIEW" / "MAKING THE CHANGE".
  - **Tried on a local Canvas** (preview only): an existing assignment showed two modules already holding it and one to add.
- **`canvas_shell_create --place` stops on a title two items share (2.42.43, #838).** It used to place whichever item the list gave first. Now the preview and `--apply` both stop and name the ids, as `--publish` does. The shared-title message also said "quizs" (in `--publish` too); it now says "quizzes".
- **`canvas_shell_create` reads every page, and a failed read isn't "none found" (2.42.42, #839).** Its title lookups (`find_existing`, `find_all_by_title`) and the module check (`item_in_module`) read only the first 100 results, and treated a failed read as an empty list. So an item past the first page wasn't found: a create could make a duplicate, and `--place` or `--publish` said it didn't exist. A read with no answer could also skip the "already exists" check.
  - **`_get_all`** follows Canvas's `Link: rel="next"` to the last page. It raises `ReadFailed` (naming the list and the HTTP status, or "no answer") on any failed page.
  - **The run stops** with exit 3 ("Stopped before changing anything"), a new documented code: every title lookup comes before the run's first change.
  - **A module whose items Canvas doesn't give** isn't added to, so there's no possible duplicate. It's reported per module as Not tried (exit 1), and the other modules still go ahead (#355).
  - **Tried on a local Canvas** (read-only, 2 items a page): the reader followed Canvas's next links across pages, found the title on the last page, and named a missing course's list in plain words.
  - **Reads are retried** through a busy Canvas or a dropped connection (`_canvas_retry`, P-LL7). Messages name the list in course words first ("the course's quizzes"), with the address after (#460).
- **An update leaves alone course settings changed in Canvas (2.42.41, #952).** `_course.json`'s late policy, dates and grading scheme were sent whenever they differed from the last refresh, replacing whatever had been set in Canvas since.
  - **The check:** before sending, the update reads the course and its late policy once, and compares the fields it would send with the record the last refresh kept (`index["course"]`). A field changed in Canvas means the file is "Not tried because it was changed in Canvas", as for an item (#646).
  - **Replacing or refreshing:** `--overwrite canvas-copy/_course.json` replaces Canvas's settings. `--pull _course.json` now refreshes just the course settings. The message names the setting Canvas changed, since the late policy and dates are sent together.
  - **Already in Canvas:** settings Canvas already has are recorded and not sent. Dates are compared by moment.
  - **Canvas couldn't be read:** the file is "Not tried because Canvas couldn't be checked".
  - **After a send,** even one that only partly took, the record holds Canvas's value for each field that now has what was sent, so the next update isn't blamed on Canvas.
  - **A field the last refresh didn't record** (an older toolkit) is sent and listed as sent without checking.
- **A refresh keeps what Canvas didn't give it (2.42.40, #964; #925 item 4).** `_get` returns `[]` when Canvas doesn't give a read, so a module list Canvas didn't give looked like a course with no modules, and an item it didn't give looked like an item gone. Either way the refresh's cleanup deleted their copies in the course folder, though Canvas still had them.
  - **The module list, and the items of a module with more than 100** (#959), are now read before anything is written. If Canvas doesn't give one, or the connection drops, the refresh stops (exit 2) with the reason (shared with the #925 course stop), and the course folder isn't changed.
  - **A page, assignment, discussion or quiz Canvas doesn't give** (or whose read drops) keeps its earlier copy and index record, found by its module item in case Canvas renamed it, with its dates and page address. The refresh lists it, separately from an item with no earlier copy.
  - **A New Quiz whose questions Canvas doesn't give** keeps its questions file's record.
  - **The single-object reads #925 named** already check their result. This was the list form of the same pattern.
- **`module_settings_sync` and "complete one" (2.42.39, #958).** It read `requirement_count`, which Canvas's API gives only in Canvas Career courses, so in other courses it never saw a module set to "complete one". It now reads `requirement_type`. Where the module carries no `requirement_count` (not a Canvas Career course), the plan says to change it in Canvas and doesn't send it; in a Canvas Career course it's sent, printed as "sent; checked below" rather than OK, and read back (L62).
- **Output order when a tool runs the course's update (2.42.39, #962).** `grading_scheme_setup`, `course_homepage_build` and `module_settings_sync` now flush their own output before running `canvas_sync --update`, as `canvas_shell_create` does, so through a pipe the update's lines no longer come first. A test keeps every such call flushing first.
- **A refresh reads every item of a large module (2.42.38, #959).** Canvas leaves out `items` from `include[]=items` for a module with more than 100. The refresh now reads them from the module's items list, so such a module no longer comes down empty.
- **The update's "Not done" line** also covers a change Canvas answered and didn't keep.
- **A comment by user id on one assignment no longer blocks one on another (2.42.37, #954).**
  - **Before:** `grader_push --roster-csv` skipped any user id with a `roster-<uid>` line anywhere in the challenge folder's `.push_log.md`, whatever assignment it was for. A comment-only note to one student on one sprint, then new text to the same student on the next sprint from the same folder, was reported as "1 already logged" and not sent.
  - **Now:** `roster_users_logged` reads the log per assignment, as `keys_pushed_in_log` does for grades, in both the current (`updated on assignment`) and pre-2.12.4 (`pushed to assignment`) wording. The skip message says "already logged on this assignment".
- **A refresh stops cleanly when Canvas won't give the course (2.42.35, #925).**
  - **Before:** `canvas_sync.cmd_init` used the course read (`_get` returns `[]` on an HTTP error) as a dict, so a refused token, a missing permission or a wrong course id ended in an `AttributeError` traceback.
  - **Now:** it checks the read before writing anything and exits 2 with a plain reason, using the new `_LAST_GET_STATUS`, which is reset before the read: 401 → enter a new token; 403 → no access; 404 → check `CANVAS_COURSE_ID`; anything else → try again.
  - **The late-policy read** now checks for a dict too.
  - **Type checking:** `cmd_init`, `cmd_status`, `cmd_build` and `_check_env` are annotated, so mypy checks their bodies. The 12 errors in `cmd_init` are fixed, not suppressed, and the other three are clean. The other single-object reads in `canvas_sync.py` already checked their results.
  - **Checked on a local Canvas:** a bad token stops with the 401 message and writes nothing; a good one refreshes as before.
- **Question bank search tells same-named banks apart (2.42.33).** A real course had two banks with one name, only one of them drawn from by a quiz. Each match in a bank that shares its title (case and spaces ignored) with another now says how many others have the name and gives its bank id. The JSON gains `other_banks_with_this_name`.
- **The comment check sees teammates' comments and every file (2.42.32, #931).** Found on its first real run: a group-mate's updated file, posted only on another member's submission and followed by instructor comments, was left out of both the report and the "has a file" count.
  - **Another student's comment** now counts as the student's, both for "waiting" and for the report. Two cases are still left out:
    - on a peer-review assignment, where those comments are reviews;
    - a group comment's copy (the same author, time and text also on the author's own submission), so it's listed once.
  - **A student comment with a file** is always listed, even after staff replied, marked "a file to check".
  - **The report** says "another student" for a teammate's comment.
- **The shared name scrub catches more name forms (2.42.31).** `grader_deidentify_databricks.expand_name_terms`, `name_aware_subn` and `name_aware_count` feed every format adapter, the comment tools, bug reports and the leak check. The examples below are fake names.
  - **Any alphabet.** A name is split on letters of any alphabet. The old `[^A-Za-z]+` split cut "Pérez" to "rez" and dropped "Mía".
  - **NFC.** Text and names are normalized first, so a separate accent mark (common in macOS file names and text taken from a PDF) can't hide a name.
  - **Without accents.** Each term is also scrubbed without its accents, with "Ø", "Ł", "ß" and similar spelled plainly.
  - **2-letter parts** ("Bo") are scrubbed as written or in capitals, never lowercase. One that is an English word ("An", "My") is scrubbed only inside a longer form.
  - **Run together.** All parts joined, each neighbouring pair, first+last and last+first, and each word with and without its hyphen or apostrophe ("O'Brien", "OBrien").
  - **Scripts written without spaces** (Chinese, Japanese, Korean, Thai): a name there is matched without word boundaries.
  - **Compiled once.** Patterns are compiled once per run.
  - **The Word format adapter** built its own ASCII-only, any-case pattern. It now uses the shared scrub.
  - **The Word, PDF and Excel format adapters** detected name-like lines and metadata with ASCII-only patterns, and split structural names their own way. All of this now covers any alphabet.
  - **The leak check's heuristic** (`_near`) matches a 2-letter name only in its own case.
  - **The recheck.** `deid_recheck.SCRUB_VERSION` is 2.42.31, so every course's next update offers once to redo its de-identified copies (#858). The fingerprint test also covers the new helpers and tables.
- **Question bank search reads a big bank's every page (2.42.30, #934).**
  - **The cause:** Canvas's question-bank list gives its next page as a bare path (`api_v1_question_bank_questions_path`), not a full address (lesson L60). `question_bank_find._get_all`, also used by `question_bank_update`, followed it as it came, so any bank over 100 questions failed with `MissingSchema` on page 2. A real course hit it on every run.
  - **The fix:** the next link is resolved against the page it came from.
  - **Clearer messages:**
    - An address the tool can't use is now reported as such, with its path (`why_unread`).
    - Both bank tools' message when no course is named now asks for `--course-id`, often the Master course, in a plain sentence.
  - **Checked on a local Canvas:** a 105-question fake bank. The old code gave the course's exact error, and the fixed code found a question on page 2.
- **A failed read from Canvas says what went wrong (2.42.27, #934).**
  - **The bug:** in a real course, the question bank finder said "no connection" on every run, while other tools read the same Canvas fine. Six tools printed "no connection" for any error without an HTTP status: the question bank finder and updater, both Assign-to tools, and the student and assignment reads in grader_fetch and grader_push. That covered a reply that isn't JSON (`requests.exceptions.JSONDecodeError` is a `RequestException` with no response), a timeout, or anything unexpected.
  - **The fix:** `_canvas_retry.why_unread()` names it: "Canvas sent a page, not data", "HTTP 403", "Canvas took too long to answer", "no connection" (only for a real one), or "an unexpected …", with the address path (course and item ids only). `json_of()` keeps the response on a non-JSON reply so the path can be shown.
  - **What to do next:** the two bank tools say "Try again in a minute" only for a dropped connection. Otherwise they say trying again won't change it.
  - **Not fixed yet:** the bank finder's real failure in that course. The next run names it. The bank API (`/api/v1/question_banks`) is documented and has been in Canvas since January 2026, and it reads fine on a local Canvas. A fallback through the quizzes' groups would use the same API, so it wasn't added blind.
- **The sync tool never waits for a typed answer with nobody there (2.42.24, #921).** In Claude Code's shell, stdin stays open with nobody at it, so each `input()` in `canvas_sync` waited until the command timed out. `_nobody_to_answer()` (stdin not a terminal, or Codex, #798) now decides for each prompt:
  - **A full refresh over changes not yet in Canvas** lists the files and stops, changing nothing (exit 2), and says what to ask the instructor. The new `--discard-local` records their "Canvas's version wins" for that refresh. The course-build skill says when to use it.
  - **An update with no `--summary`** logs "Automated update", as in Codex.
  - **A single-file refresh** skips its optional note.
  - **A large file download** isn't made. It says how to run it after a yes (`CANVAS_SYNC_NO_PROMPT=1`).
  - **A file-name match with several files** asks for one file named exactly.

  Found on a local Canvas, where a refresh hung for 400 seconds. Annotating `cmd_init` made mypy check its body and turned up 12 errors that had been hidden, among them a crash when Canvas won't give the course. They're logged as #925, and the signature stays unannotated until then. Tests: the refresh stops, `--discard-local` goes on, Codex counts as nobody to answer, and a big download isn't waited on.
- **A flat course folder's rules are repaired, and an update runs the rules step on its new code (2.42.22, #916).**

  **The problem.** A flat course folder updated from a toolkit before 2.30.13 got the toolkit's full AGENTS.md: toolkit-only sections kept, no course section. `cb_update` runs the course's old `cb_flatten` in-process after copying the new one over it, and the old check agreed with the wrong file.

  **The repair.**
  - It replaces only the toolkit half, with the course copy (`merge_cleanup.repaired`). It keeps a course section: the file's own if one was written since, else the backup's.
  - The backup stays and the merge stays pending, so the merge skill still curates and `merge_cleanup` still decides.
  - Two places run it:
    - `cb_flatten`, when a merge is pending and AGENTS.md still has toolkit-only sections;
    - `merge_cleanup` itself. It runs from the newly copied files, so a course stuck on code from 2.30.13 to 2.42.21 is repaired by the merge that its next update asks the agent to finish. That updater has no repair of its own.
  - An ordinary pending merge is untouched.

  **The new code.** When an update has replaced `lib/tools/cb_flatten.py` with different code, the AGENTS.md step and its check run from the new file, in a new process (`--rules-only --apply`; without `--apply` it previews). Their result counts in the update's verification, and a failure reports the update as not complete.

  **Reproduced** on scratch flat course folders laid out at 2.30.12:
  - The first update (old code) wrote the full file.
  - Updated to this branch, the second update repaired it.
  - Stuck on 2.42.19 code instead, the update left the merge pending, and `merge_cleanup` repaired it, keeping the course's note.
  - A later update with a changed `cb_flatten` ran the step and its check from the new file.

  **The two-question review** (Standards and Spec) found these, all fixed:
  - The repair skipped the merge skill's curation and could replace a course section written since.
  - Courses stuck on 2.30.13 to 2.42.21 code needed two updates.
  - The check stayed on the old code, and the new process's exit code was ignored.
  - `--rules-only` wrote without `--apply`.
  - The test didn't go through `main()`.
  - Wording.

- **Grading scheme setup reads every page of schemes (2.42.18, #910).** `grading_scheme_setup.find_existing` read only the first page of the course's grading schemes, which include the account's. Past 100, its duplicate check, its read-back and its search after a create whose reply was cut could all miss a scheme that was there, and running again could create a second copy (which Canvas can't edit or merge). It now reads every page through `_get_all`, and any page it can't read raises `ReadFailed`, never "no such scheme". Tests: a match on page two is found; a page two that fails stops the run.
- **The course home page keeps its look and its open current week in Canvas (2.42.17, #908).** `course_homepage_build` rendered a `<style>` block and marked the current week `<details open>`; Canvas's HTML filter removes both, so the stored page lost its colors and layout and every week showed collapsed. Every style is now an inline `style` attribute using only properties Canvas keeps (bold text is `<strong>`), and the current week is its own open block headed "This week:", with its button highlighted and marked "(this week)"; the other weeks stay collapsible. Week dates are formatted without `%-d`, which Windows doesn't understand (the dates line had been dropped there without a word). Tests check the page has no `<style>` element and no `open` attribute, and that every inline style property is one Canvas keeps. Checked by passing a rendered page through Canvas's own filter on a local Canvas: all 21 styles kept unchanged.
- **The color-only check reads the text's own color (2.42.14, #823).** `accessibility_audit`'s WCAG 1.4.1 check matched `color:` inside `background-color:`, and its "red-ish" pattern took any color starting `ff`, white included, so a white card holding "must" or "note" was a HIGH finding. It now reads only the text's `color:` and counts a color as a signal when it's a clear red, orange, yellow or green (hue, saturation and brightness from hex, `rgb()`/`rgba()` or a named color); white, near-white, grey, black and blue aren't. On 95 real course pages: 18 findings before, all white, and 0 after.
- **Quiz answer file links written other ways are found (2.42.13, #891 follow-up).** A Classic Quiz answer's link to a Canvas file was found only with a quoted `href` naming `/files/<id>`. It is now found with an unquoted `href`, or when only Canvas's `data-api-endpoint` names the file (the access code still comes from the `href`). Such files download, and the quiz page shows the link as a file, as for the others. A link to another site's `/files/` is still left alone for downloading.

### Changed
- **"Can't be done" comes with an offer to request it (2.42.28).** The constitution's soft rule ("bias toward surfacing, one skippable line at the end") is now a constitutional rule.
  - **When it applies:** no tool fits, a tool refuses a case it wasn't built for, Canvas can't, or a tool fails or looks wrong.
  - **What the AI does:** says so and asks in plain words, in that same message, whether to request it with `cb_report_bug.py`. It never improvises around the gap and never files without a yes.
  - **What doesn't count:** a gate firing correctly, or a wrong input. A security issue still goes to SECURITY.md.
  - **Agent guides:** the 8 guides in `lib/agents/` that said "at the end of the response", and the grader guide, now say the same. Their link to an AGENTS.md section that no longer existed is fixed.
  - **Room in the course copy:** to stay under Codex's size limit, the "No tool fits? Propose one" line (§ Canvas writes) is removed, because this rule covers it, and the "Meta/lifecycle tools" note is now toolkit-only.
- **The rules say how Assign-to cards are used (2.42.12, #894 ask 4).** The course-build skill: a class change edits the Everyone card (the item's dates in the course folder, then an update); the other Assign-to cards keep their dates unless the instructor wants them moved (`assign_to_dates.py`); one card's dates are never reported as the class's. The accommodations skill: an accommodation is its own Assign-to card, never the Everyone card or a shared one; a change meant for everyone is a class change, not an accommodation.

### Fixed
- **A file link's access code is removed from every de-identified copy (2.42.11).** A link to a file in a student's own Canvas files carries an access code; 2.42.8 (#891) removed it from the quiz page only. `redact_handle_urls`, the link step all seven de-identifiers run (comments, databricks, docx, jupyter, pdf, text, xlsx), now removes the code and keeps the rest of the link (`VERIFIER_RE`, shared with the quiz page). The name check flags a copy still holding one (counted with profile links, never echoed), and not one whose code is already removed (a copy with a greeting-position word and a link is offered the redo too). The code is found where a PDF breaks the line after `?`, in HTML entities, JSON's `\u0026` and percent-encoded inside another link. Comment copies (`_comments.json`) aren't in a folder's key map, so the recheck can't see them: download the comments again to clean an older one, and `deid_recheck.SCRUB_VERSION` is 2.42.11, so each course's next update offers to de-identify such copies again.

### Added
- **The course folder records each item's Assign-to cards (2.42.10, #894 slice 2).** A refresh from Canvas (`canvas_sync --pull`) now reads every assignment once with `include[]=overrides` (the Everyone card's dates, 2.42.9) and writes `assign_to` into each assignment's, Classic Quiz's and graded discussion's JSON: `everyone_card` (every student not in another Assign-to card gets these dates; every student is in another, so they apply to no one (a whole-course card, or one for every section); or only the students in the other Assign-to cards get the work) and `other_cards`, `everyone_card_dates` (the item's own dates; a graded discussion's file has no others), and `other_cards`, each with its kind (section, group, students, course, empty, unassigned), who in plain words (a section by name, "a group", a number of students), `students` (how many, when known: a group's from Canvas's member count) and only the dates it sets (a date left out is the Everyone card's; one set to null is none). Student IDs never go in (the course folder can be in git), nor a group's id (a one-student group's id points to a student; the #885 report drops it too). The changed-in-Canvas check (#646) hashes an item without `assign_to`, so a student's Assign-to card added in Canvas since the refresh doesn't stop an update, and items refreshed before 2.42.10 still match; an update never sends it (the payload names its fields). When the read fails nothing is recorded, rather than "no other Assign-to cards"; refreshing one item (`--pull <file>`) records its Assign-to cards too. New `_assign_to_cards.py` (shared with `assign_to_report`). The course-build skill says how to read it. Tried on a local Canvas with fake data: an assignment, a quiz and a graded discussion with a fake student's grace card each recorded the class's dates and "1 student" with the grace dates; a second card added afterwards left the update's check at "same"; refreshing one item kept its record. Both reviews' findings fixed (graded discussions' class dates, one-item refresh, whole-class coverage, counts, a group's id left out, "Assign-to card" for a bare "card").

### Fixed
- **One student's Assign-to card is no longer read as the Everyone card (2.42.9, #894).** Canvas's assignment reads apply students' overrides (L39): after one student's late-grace card, `GET /courses/:cid/assignments/:id` and the list report that student's Due and Until as the assignment's own, for an admin's token and a teacher's alike. About 40 tools read assignments without `override_assignment_dates=false`, `canvas_sync --pull` among them: on a local Canvas with fake data, a refresh recorded a fake student's grace (Due Jan 10, no Until) as the assignment's dates instead of the Everyone card's (Due Nov 29, Until Nov 30), and a later `--update` would have sent them to everyone. New `_everyone_card.install()`, run by `_env_loader` (guarded, so `cb_update` still runs without the toolkit's libraries, #560), wraps `requests.Session.request` once and adds `override_assignment_dates=false` to every GET of a course's assignments (list or one) or assignment groups (and a group's assignments) that doesn't set it itself; overrides, submissions, other methods and `/users/:uid/courses/:cid/assignments` (one student's own dates, by design) are left alone. `sandbox_new_quiz_fixtures`, which doesn't load `_env_loader`, installs it itself. Unlike `_token_watch`, this changes what's sent (one parameter), and it installs when `_env_loader` is imported, so every tool gets it. A test fails when a tool names these paths (or `discussion_topics`) without loading it; `canvas_api_tool`, which sends any read, installs it too. A graded discussion's read gives one student's dates in its `assignment` whatever it's asked (local Canvas), so `blueprint_sync` reads a discussion's dates from its assignment. One behaviour follows: `grader_push`'s check for resubmission wording on a closed assignment now goes by the class's Until, not a student's grace. `_env_loader` installs it whenever `requests` is there, so a missing `_everyone_card.py` is an error, not a silent gap. After the fix the same refresh recorded the Everyone card. Glossary: **Everyone card**, **Assign-to card**. The course folder doesn't record the other cards yet (#894's next slice).

### Fixed
- **Quiz answer files a student linked from their own files download now (2.42.8, #891).** On a real course quiz all 23 answer files were refused (HTTP 403). An answer's link to a file in the student's own files carries a `verifier`; Canvas's files API opens such a file for the instructor only with it (`access_allowed` checks `params[:verifier]`, then `location`). `grader_fetch` now keeps the link's `verifier` / `location` (`quiz_answer_file_access`) and sends it with `GET /api/v1/files/:id`; it's never printed, and a verifier left in an answer's text (an embedded picture, say) is replaced in the quiz file the AI reads (`_VERIFIER_RE`). A file-upload answer's ids can come nested (`[["44"]]`), which were skipped without a word; they're read flat now. A file still refused says why in plain words, claiming only what the link shows (in the student's own files, and whether the link carried what opens it), the code after. A student is fetched again when an earlier fetch didn't get every answer file: the log's `answer_files_checked` is now a number (`ANSWER_FILES_CHECK`, 2), 0 after a failed file, so a folder fetched by 2.42.4–2.42.7 (whose `True` reads as 1) gets the missed files on its next plain fetch. Two-question review: the refusal wording, the re-fetch and the verifier in the quiz file were its findings. Lesson L55. Still to check on the reporting course's own quiz (the issue stays open until then). Tried on a local Canvas with fake data as a fake teacher (not the admin, who opens every file): the linked file went from 403 to downloaded, and the file-upload answer from not found to downloaded; both were de-identified and name-checked.

### Added
- **Set the Until (and due) date on chosen assignments and every override (2.42.7, closes #886).** Keeping 16 external-tool assignments open meant changing their own Until, which students didn't get: a section override covering every student, carried over by a course copy, still closed them a week earlier, and no tool could change an override's dates short of 320 student overrides. New `assign_to_dates.py` chooses assignments as `assign_to_report.py` does (id, module, title start) and sets `--until` (and `--due`) on the assignment, keeping the date trio (L3), and on every override that sets its own (`build_touch_payload`, so an override keeps its students); an override that leaves a date to the assignment gets the new one, an unassign override is left alone, and a student's or group's override never gets an earlier date (a late grace; `student_late_accommodation` shortens one). Dates are in the course time zone; a date alone is 11:59 PM. `--only-later` never moves a date earlier (a student's later grace, an Until of none); without it the preview marks a date moving earlier. `--remove-whole-course-override` removes an override that covers everyone (the course, or a section with every student) instead, refused where the assignment is assigned only to the students in its overrides (removing it would hide the work). Canvas accepts an Until before the due date (checked on a local Canvas), so the tool refuses it, inherited dates included, changing nothing. Preview by default; `--apply` sends each change, reads the assignment back and reports Done / Not done / Unsure. Registered as a Canvas writer (`grade_guardian` asks, with a plain sentence), the course guard and `--allow-enrolled` as usual. Students are counted, never named. The preview shows the dates students get after a removal and marks any date giving less time (an Until of none getting one included); with `--only-later` an override whose removal would give less time is edited instead, and no override is removed when the assignment's own change wasn't done. The read-back checks an override kept its students and reads again after 5 and 20 seconds; a change Canvas doesn't show is Not done, one that couldn't be read back Unsure (glossary). A date with an offset but no time is refused, and without the course's time zone a time with its offset is required. New Quizzes get no external-tool reminder (in `assign_to_report` too). Lesson L54; the glossary's **Override** names the whole-course and unassign kinds. Tried on a local Canvas with fake data: removed a whole-course section override; edited a section and a student override (the student kept); a conflict changed nothing; a Classic Quiz's Until changed through its assignment.
- **Who each assignment is assigned to, and each override's dates (2.42.6, closes #885).** A student couldn't see 16 external-tool assignments; the course folder showed them published with open dates, but no tool read "Assign to" or the overrides, so the instructor had to click through Canvas. New read-only `assign_to_report.py` chooses assignments by id, module (title or id; assignments, quizzes and discussions in it) or title start, reads them with their overrides and their own dates (`include[]=overrides`, `override_assignment_dates=false`, L39) and shows: assigned to everyone or only the students in its overrides; its own Due / Available from / Until in the course's time zone; each override's who (a section by name with its student count, a group, a number of students, nobody, the whole course, or an unassign) and dates, marking one that closes before the assignment's own Until; a "So:" line (students not in an override get its own dates; every student is in an override, so its own dates apply to no one; or only override students can see it); and, for an external tool, that the tool's own due date can still close the work. `--format json` for other tools. Students are counted, never named or listed by user ID. Dates set on a module's own Assign to aren't returned with the assignment's overrides, so they aren't shown. Glossary: **Assign to**. Tried on a local Canvas with fake data: a section override covering every student, closing a week before the assignment's own Until, was marked and the "apply to no one" line shown.
- **The name check finds names in name spots the class list doesn't have (2.42.5, closes #875).** On one course the check passed five copies that still held a student's own name: a short form opening a self-rating ("<first>, my biggest suggestion…", "<first> [REDACTED], 5 out of 5") and three transcripts ("my name is <first> <surname>", spelled the speech-to-text way). The roster pass can't see a name the roster doesn't list. New `heuristic_name_spot_hits()` counts a word after "my name is / my name's" (past any [REDACTED]) that is capitalized or near a known-names part; and, only when near a known-names part (a 3+ letter short form of a part of 5+ letters, or a near-spelling at 0.8 similarity of one), a word after "I am / I'm / this is", right before or after a removed name, or opening a line before a comma or colon. Gating those spots by the list keeps out ordinary words: an email the scrub removed is a [REDACTED] too ("Contact me at [REDACTED] Monday"). `_NOT_A_NAME` lists words never counted; "[LINK REDACTED]" isn't a removed name. The two-question review's probes (days, tool names, "my name's going to…", "Dang," near a short listed name) are tests now. They add to the existing greeting heuristic: a count by key, never the word; the copy is a heuristic hit for a look locally, and `deid_recheck` still leaves heuristic hits out. Tried on one real course's 11 grading folders (counts only): 5 more copies flagged, in 2 folders, of about 190 (4 of them in one folder, near a listed name); whether each is a name is the instructor's look. The scrub itself is unchanged, so `SCRUB_VERSION` stays.
- **grader_fetch downloads the files in Classic Quiz answers (2.42.4, closes #883).** A quiz fetch wrote one `.md` per student with the typed answers; a file-upload question's file, or a Canvas file link in an essay answer, showed only as a link, so the code, its output and the AI usage statement never reached the grader, and a hand-written download is outside the toolkit's rules. Now each answer's files (`attachment_ids`, and `/files/<id>` links in the answer) are fetched through the files API (read-only) into `submissions_raw/` as `<prefix>_<user_id>_q<N>[a-z].<ext>`, and the auto-chain runs each format adapter the folder needs (text first, then pdf/docx/jupyter/xlsx, a Databricks page last so its copy wins) before one name check. The quiz `.md` replaces each file link (its text is the original filename, which can hold a name) with a pointer, and lists under each question the de-id key of each file; a type no format adapter reads (an image, say) isn't downloaded and is named there for SpeedGrader, as is a file Canvas wouldn't give (counted at the end, never skipped quietly). The fetch log records the files, and a re-fetch skipped as up to date keeps them. The name check knows the new names are the toolkit's (`is_grader_fetch_naming`). A New Quiz now gets a plain message and nothing downloaded (its answers aren't in the submissions API). A link counts only when it is to this Canvas. A re-fetch removes the student's earlier answer files and their de-identified copies first, so the grader never reads an old attempt's file; a log entry from before this (no `answer_files_checked`) is fetched again, so a quiz already downloaded gets its files. A file's type is one of a known list or `bin` (`_ext_from_url_or_filename`, both paths): what follows the last dot of a student's filename can be part of their name, and the type is printed and used in file names. Known limits: a file a student linked from their own files may be refused to the instructor's token (named under its question for SpeedGrader); a quiz mixing Databricks pages with plain pages stops before the name check, as the default path does. Fixed along the way: `_existing_grades.csv` keyed files with the lower-case prefix while the de-id copies use upper case, so a re-grade lookup by key never matched; it now uses upper case and leaves out answer files (graded with the quiz). Glossary: **Answer file**. Tested with a stand-in Canvas; not yet run on a real quiz, which waits for a course's next fetch.
- **Copy a user ID or de-id code from the de-id master window (2.42.3, closes #882).** The window was read-only with no way to take a value out of it, so the instructor dug a user ID out of a SpeedGrader address. `deid_master_view.py` now has Copy user ID and Copy de-id code buttons, Cmd+C (macOS) or Ctrl+C for the user ID, and a right-click menu with both. `copy_value()` is the only thing that reaches the clipboard: the selected row's `user_id` (digits) or `deid_code` (PREFIX-HEX), and nothing when the value isn't shaped like one, so a row out of place can't copy a name. The window's own status line says what was copied by kind, never the value. Still prints nothing from the master and writes nothing to disk. Tried on macOS with a fake master: the real window copied the user ID and it stayed on the system clipboard after the window closed. Not yet seen on Windows (Tk's clipboard is the system one there too), so that acceptance criterion stays open.
- **De-identifying old copies again no longer stalls on a filename word or one missing download (2.42.2, #858 follow-up).** On a real course's first run, 13 of 17 copies redone stayed flagged, and a folder of 52 flagged copies wasn't redone at all. (1) For an old Canvas download, the name check also searches for the words in the part of its filename before the first underscore (`filename_tokens`), split at any non-letter; the format adapters remove that part only whole, and the docx format adapter not at all. A part with a hyphen or digit (an assignment name, not a student's) gave ordinary words a redo can never remove. `flagged_keys` now counts such a hit only when a roster term, or the whole part where that file type's format adapter removes it (`_FIELD_SKIPPED`, kept in step with the format adapters by a test), is still there, or the copy also holds a profile link or a login in a path; otherwise its kind is `filename_word`, left out like a greeting hit. The name check itself still says it, for a look locally. (2) `plan()` refused a whole folder when one flagged copy's download was gone or the downloads needed two format adapters. Each flagged copy is now planned on its own: those with a download a format adapter reads are redone, one run per format adapter, and the rest are counted by reason (the download is gone; no de-id tool reads the file type; the folder's de-id keys can't be matched to downloads). Counting lines read right for one copy ("1 copy still needs a look", "keeping its de-id keys"). Reproduced both with made-up files; tests cover each. Not yet rerun on the course that reported it: that waits for its next toolkit update.
- **The de-id master in a window on the instructor's screen (2.42.1, closes #872).** To see who a code belongs to, the only route was a terminal command on the master, which sends a non-technical instructor to a terminal (and `cat` dumps it all). New `deid_master_view.py` reads the master in memory and shows it in a read-only Tk window with a search box (every word must appear in some cell: code, user ID or name); `--code` or `--user-id` opens it filtered. It prints only that the window opened and was closed, or why it couldn't open (exit 2 for a missing or unreadable master, 3 with no window), never a row, and writes nothing to disk. A window error after it opens is one fixed line (Tk's own message and traceback are never shown: `report_callback_exception` is replaced), and no message prints a path. Tests run it on a fake master with every value checked against the output, on the opened, no-window and window-error paths. `grade_guardian` lets the tool run, and now refuses `grep`, `egrep`, `fgrep`, `rg`, `ag`, `cut`, `sed` and `awk` on a local-only file as it refuses `cat`, `head` and Read: a `grep <code>` printed the whole row, name included, and `cut -f3` the names. The filtered `grep <code> … | cut -f1,2` check it let through is `deid_lookup.py` now (#853); `wc`, `ls` and `stat` still pass. AGENTS.md's answer to "who is user_id …?" offers the window instead of sending the instructor to the file, and the guard's refusal names it. Glossary: **De-id master window**. The issue's `--open` fallback (the file in the default app) is left out: it would open the file editable, against the decision on the issue. AGENTS.md and the ferpa-deid skill say to tell the instructor first, run it in the background, and never take a screenshot while it's open. Opened and closed on macOS with fake data; not yet seen on Windows (Tk ships with the toolkit's Python there), so that acceptance criterion stays open.
- **Stop an assignment grading from its out-of-date rubric (2.42.0, closes #871).** A correction to a score no mix of the rubric's ratings adds up to was refused by `grader_correct` (rightly), and no tool could change "Use this rubric for assignment grading", so the instructor had to click through Canvas. New `rubric_grading_off.py --assignment-id <id>[,<id>]` shows each assignment's rubric, whether it grades from it and how many students have marks (a count); `--apply` (guard-checked, in `grade_guardian.CANVAS_WRITERS`, so it asks) edits only the assignment's existing rubric link with `use_for_grading=false` (adding a link would move the assignment onto a rubric, L44), checks the setting and the marked count in Canvas afterwards, and adds a Backlog card to the course's improvement board (`IMPROVEMENTS.md`) to update the rubric after grading, naming the assignment (`rubric out of date: assignment <id>`, one card per assignment). With no board it stops before changing anything, for the instructor to decide whether to start one; an assignment that already doesn't grade from its rubric (a peer-review one) is left alone with no card. A change Canvas may or may not have made is decided from what Canvas shows afterwards. Turning grading from it back on isn't part of the tool: it happens when the rubric is updated (decided on the issue). `rubric_coverage_audit.py` lists an assignment whose rubric doesn't grade and that an open card names as `missing_rubric`, tagged with its card and listed first (`--board`, JSON `rubric_out_of_date_card`); a rubric that doesn't grade by design, a peer-review one, has no card and stays where it was. `grader_correct`'s refusal names the tool; the grading skill says when to ask. New `_rubric_out_of_date.py`, lesson L53, glossary **Out-of-date rubric**. Tried on the sandbox: one of two assignments sharing a rubric stopped grading from it and the other kept grading, and the audit moved it from 4 rubrics that don't grade to 53 missing with the board, 52 without. The sandbox has no marked work, so marks surviving the change is checked by the tool on each run. The issue's "flag unused rubrics" idea is left for its own issue.
- **The toolkit update checks old de-identified copies (2.41.8, closes #858, with 2.41.7).** Copies are de-identified once, at download; one made before 2.30.1 (#771) keeps a login name in a home-folder path, and #854's flag reached only a folder being downloaded. New `deid_recheck.py` runs the name check over every `grading/*/submissions_deid/` and prints counts only (no name, path or folder name), counting what de-identifying again removes: a known-names hit, a profile link, a login in a path (not a greeting-position hit). Both updates run it once per change to the way names are removed: `SCRUB_VERSION` (2.30.1 now) against a record in `grading/`, written only with `--apply`; never raises. A test pins a fingerprint of `USERPATH_RE`, `HANDLE_URL_RE` and the name scrub to `SCRUB_VERSION`, so a scrub change can't ship without the bump. If any copy is flagged, the update asks; on a yes, `deid_recheck.py --redo --apply` runs the same format adapter (picked from the flagged copies' downloads, so a followed share link's `_external.md` and fetch log don't block it) with the same key prefix into a scratch folder, and replaces each flagged copy only with its new copy under the same key and file. Every other copy, including one fixed or reviewed by hand, is kept; a copy not made again is kept as it was; one the adapter sets aside is counted. A copy whose download is gone, or that needs two adapters, is counted and left alone. Errors print one plain line, never an error report with a path. `grader_name_leak_check.py`'s loop is now `scan()` (same output) with a quiet `flagged_keys()`. Glossary: **De-id re-check** (Read back's Avoid now reads "re-check (for a change in Canvas)"). Not run on a real course's grading folders: that reads student work outside this repo, so it waits for the instructor. A flat folder runs its old copy of the update during the toolkit update that brings this in, so it sees the check from the update after.
- **The toolkit update checks the course folder's Python packages (2.41.7, part of #858).** A course folder with its own `pyproject.toml` keeps its own `uv.lock`, which a toolkit update never moved forward: one real folder had 48 open Dependabot alerts (6 critical) from old pillow, certifi and soupsieve while the toolkit's lock was current. Both updates (`cb_update` nested, `cb_flatten` flat) now compare the course's lock with the toolkit's, for packages both use, and name the ones where the course's is older (six named, the rest counted), with an ask for the instructor. On a yes, `--catch-up-packages --apply` runs `uv lock --upgrade-package` for just those, in the course folder, and says which couldn't be moved forward. Only a folder with both its own `pyproject.toml` and its own `uv.lock` is checked (a lone `uv.lock` would make `uv lock` change a parent folder's project). Versions compare by release numbers; an epoch, or a toolkit pre-release, isn't compared. Nothing printed holds a path or uv's own words (a path can hold the login name). New `_course_packages.py`, standard library only (#560); glossary: **Course folder's Python packages**. A flat folder runs its old copy of the update during the toolkit update that brings this in, so it sees the line from the update after. Tried read-only on three real course folders (8, 9 and 17 packages older), and `--catch-up-packages --apply` on a scratch copy of one. Re-checking old de-identified copies after a scrub change, the issue's second ask, is the next part.
- **A read-only lookup for de-id codes and Canvas user IDs (2.41.6, closes #853).** `deid_lookup.py --code S-XXXXXX` prints the code, `user_id` and `withdrawn` status; `--all-ids` prints `user_id` and `withdrawn` for every student, with a count (the issue's `--roster-ids`, renamed because the glossary avoids "roster"). It reads only the `deid_code`, `user_id` and `withdrawn` columns, by name, and prints a value only when it can vouch for it: a code is looked up only when it is shaped like a de-id code, and only rows whose code is shaped like one are read, so a file with names in its code column can't turn a name into a lookup; the code shown is the one asked about; a `user_id` only when all digits; `withdrawn` only as 0 or 1 (else `unknown`). A row with more or fewer fields than the header (a name split by an unquoted comma) is counted, never shown; two rows sharing a code, a needed column named twice, a file without those columns, or one that isn't readable text are refused with a message naming no row. AGENTS.md, the ferpa-deid skill and `grade_guardian`'s refusal of a shell read now point to it; the guardian still allows the `grep | cut` filter. The issue's optional item, writing the name column last, is left out: `ferpa_pre_push.py`'s scan for a user ID beside a name (`_UID_NAME_MAP`) recognises the master by the name coming right after `user_id`, so moving it would hide the master from the git push check.
- **Codex reads a course folder's whole AGENTS.md (2.41.0, #847, spec #844).** Codex reads only the first 32 KiB of AGENTS.md by default and cuts the rest, the course's own section; real course folders run 38 to 65 KB. Setup and every toolkit update now add `project_doc_max_bytes = 98304` to the top of the course folder's `.codex/config.toml` when the course uses Codex. The rest of the file is kept byte for byte (BOM and line endings too) and a value already there is kept; the file is read with `tomllib`, a file it can't read for sure is left alone, and the result is checked before it's written, so Codex never gets a file it can't read. The "longer than Codex reads" warning uses the folder's own limit, now runs in flat folders too, and a preview doesn't warn about what the update would fix. A flat folder runs its old copy during the toolkit update that brings this in, so it gets the setting at the toolkit update after. Checked with real Codex runs (codex-cli 0.175.0, recorded on #847): a trusted folder's setting makes Codex read a 40 KB file to its last line, and an untrusted folder ignores it, as it ignores the folder's Codex hooks and rules. On a scratch copy of a 65 KB course folder, the update added the setting and the warning went away.
- **Every toolkit update says what's new since the course folder's last toolkit update (2.40.0, #845, spec #844).** `docs/WHATS_NEW.md` holds one entry per version, written for instructors (fixes are counted, not listed), back-filled from 2.31.0. After `--apply`, both layouts print the entries newer than the version the folder last had: `.git/canvas-toolbox-whats-new` once it has shown a list, before that the update ping's `.git/canvas-toolbox-version` or a nested folder's copy stamp, all read before the update rewrites them. A failed ping no longer repeats the list. A flat course folder runs its old copy during the toolkit update that brings this in, so it hears the list from its next toolkit update on. Glossary: **What's new**. `test_whats_new.py` fails a version bump with no entry, and a counted line it can't read.
- **The rules and docs use the new folder names (2.39.0, #829, spec #824).** AGENTS.md (Domain terms, and Layout moves now names `migrate_folder_names.py`), the course-build skill, `README.md`, every tool's `--help` (help, descriptions and `canvas_sync`'s command list), several tool messages and `docs/UPGRADING.md` (a new section, *Moving to the new folder names*) say `canvas-copy/`, `course-text/`, `instructor-files/` and `blueprint-copy/`, giving the old names once as old. The audits' help no longer says their default folder is `course`; it has been Canvas's copy by either name since 2.37.2. `cb_init` no longer says a refresh went to `course/` in a course folder whose Canvas copy is `canvas-copy/`, and the README sends instructors to `course-text/` to edit, not the Canvas copy. `test_old_folder_names_829.py` keeps the old names out of the docs, tool help and help descriptions except where they're given as old. The course copy of AGENTS.md stays within the Codex size budget (shorter link text in References). A minor version: the toolkit's folder names change shape.
- **An existing course folder can move to the new folder names (2.38.1, #828, spec #824).** `migrate_folder_names.py` shows what would move, then moves it on a yes: `course/` to `canvas-copy/`, `course_src/` to `course-text/`, `course_ref/` to `instructor-files/` and `blueprint_course/` to `blueprint-copy/`, including those in the per-course subfolders (`master/`, `s1/`, …). A folder git tracks moves with its history. The course's own ignore lines (including a per-course subfolder's and git's own exclude file) and local-only patterns carry over to the new names; the course's choice wins over the starter's new-name lines, so what was ignored stays ignored and what was kept in git stays in git. The folder paths recorded in `.canvas/` move too (Windows paths included), so the next update still finds every page. It never opens the local-only gradebook files in `.canvas/`. Afterwards it asks git and the local-only check about every file under a folder by either set of names, and if any answer differs (a wildcard line it can't carry over, say) it puts everything back and names the files and lines. It stops before changing anything if a folder already mixes old and new names, a new folder exists, or git lists files a refresh has moved aside. Checked on copies of two real course folders: a copy of a sandbox course showed exactly the same waiting changes before and after the move, and a clone of a course that keeps its Markdown and instructor files in git kept them in git, with their history. New glossary term Folder-name move.
- **A new course folder gets folder names that say what they're for (2.38.0, #827, spec #824).** Setting up a brand-new course folder now makes `canvas-copy/` (Canvas's copy, don't edit), `course-text/` (the pages you edit) and `instructor-files/` (your own files, never sent by a course update), and its starter `.gitignore` lists those names. `canvas-copy/` and `instructor-files/` each hold a short README saying what belongs there. A course folder that already exists keeps its names. A fresh clone has none of these folders (they're gitignored), so the tools go by its `.gitignore`: the new names if it lists them, otherwise the old. Checked against a sandbox course: setup, a refresh, an edit in `course-text/`, a build and an update of one page all used the new names, and the page changed in Canvas.
- **The tools work with the new folder names as well as the old (2.37.2, #826, spec #824).** One small module now decides the course folder's folder names, and every tool asks it: Canvas's copy (`course/`, or `canvas-copy/`), the Markdown you edit (`course_src/`, or `course-text/`), your own files (`course_ref/`, or `instructor-files/`) and the Blueprint's copy (`blueprint_course/`, or `blueprint-copy/`). One folder by a new name is enough to mean the new set. A course folder with folders by both sets stops before changing anything and names them, because a mix is how an edit ends up in the folder the update doesn't send. A folder with neither keeps the old names until new course folders get the new ones (#827). Nothing changes for an existing course folder. Checked against a sandbox course: a refresh into a new-name folder makes `canvas-copy/`, `course-text/` and `instructor-files/` and never `course/`. New glossary terms Canvas copy, Course text, Instructor files and Blueprint copy.
- **Keeping each course's copy in its own subfolder works in a nested course folder (2.37.1).** `sync_context.sh` (which runs the update tool for the Master, the Blueprint or a Course Section, by name, in its own `master/`, `blueprint/` or `s1/` subfolder) looked for the course's settings inside the toolkit's folder, so in a nested course folder, the default since 2.27, it stopped with ".env not found". It now finds them in either layout, and runs the update tool in the toolkit's environment even when the course folder has its own (#719). The folder tables in AGENTS.md and the course-build skill now describe these subfolders, which #825 had wrongly said no tool uses.
- **Every tool that changes Canvas says how it does (2.37.0, #814).** A tool's package entry now says whether it changes Canvas through the update from the course folder, sends the course folder to another course (the Blueprint update, a second course, a new term), or makes the change directly, for what the update doesn't send: module requirements, rubrics, outcomes, peer review, grading schemes, grades and comments, changes for one student, and quiz questions or the home page built from a file. A direct tool says why in one sentence. So the AI knows whether a change is made by editing the course folder or by running the tool, without reading code. Each skill's tool table shows it in a new column. The package schema and package validation require it on every tool that changes Canvas, and only there. New glossary term Canvas route.
- **The Blueprint orphan-pages tool says plainly that its cleanup changes Canvas (2.36.4, #815).** Its description still called it read-only, though its cleanup mode now overwrites and deletes pages and module items in the Blueprint and Course Sections. Anyone reading it, person or AI, could take it to be safe to run. The description and its help now say what the cleanup changes and deletes, that it's a dry run unless asked to make the changes, and to run it only on the instructor's yes. Nothing about how it runs changed.
- **A commit message or PR description about grading no longer counts as grading (2.36.3, #779).** The safety hook took any mention of the grade-update tool and its flags, even in a commit message or a PR description, for the review or the update itself: it asked you to approve, or stopped with "read the comments first", though no grade was involved. Now the text of a git commit or a GitHub issue or PR, and notes written from the terminal, don't count, unless the shell would run something in them. Only a command that does nothing but write text down with git or GitHub counts as text; anything else is checked as before, so every real run still asks. Also fixed: a change to Canvas or outside it, wrapped as `bash -c '… --update'`, asked nothing, because the closing quote hid the flag.
- **Automatic mode turns on only through its own tool (2.36.2, #817).** The safety hook refused a shell edit of the switch tool, but not the same edit through Claude Code's file tools or a Codex patch, nor the switch file's name built from pieces. All are refused now, in both. A Codex patch that only mentions the tool in its text (a course note saying how to turn it on) still goes through.
- **An update for one page sends only that page (2.36.1, #816).** The update's target was matched as part of a name, so updating `week-1` also sent weeks 10 to 14, and a page whose path held "syllabus" also sent the syllabus. In a live check of automatic mode in Codex, a yes for one page sent twelve without a click. Now the target names one file (its path, the end of its path, with or without `.html`) or a folder by its whole name; the homepage, syllabus and course settings go only when named. A target that names nothing sends nothing and lists close matches. Before asking for your yes, the AI names every item the update will send (course-build skill).
- **Automatic mode in Codex (2.36.0, #784, spec #780).** With automatic mode on, a course folder's Codex rules let the changes it covers run without asking, outside Codex's sandbox (where the toolkit can reach Canvas), and a new Codex hook (installed with the allow-learning hook; trust it once in Codex's `/hooks`) allows one change to Canvas per instructor message. A second change, a change outside the instructor's own turn (a sub-agent's), or anything but one plain run of one tool is blocked with a note to ask in chat. AI-drafted grades and comments and changes outside Canvas still ask. Codex reads its rules when it starts: turning automatic mode on takes effect at the next start, and after turning it off, changes are blocked in sessions already open until Codex restarts. The hook also refuses writes to the switch, which Codex has no other guard against. Each change the hook allows leaves a one-use pass that the tool checks before changing Canvas, so if Codex stops running the hook, nothing goes through. Every Codex session in a course folder, automatic mode on or off, is now told to run the toolkit's tools outside the sandbox from the start: inside it they stop before doing anything, even after you approve them (found in a live check, where turning automatic mode off was not done that way and it stayed on). Reading or searching for the switch tool is no longer mistaken for changing the switch, in Codex or Claude Code. Updating Canvas with course changes no longer asks for a typed summary in the terminal, which in Codex meant one more click: the AI gives it with the new `--summary`, and in Codex the tool never asks. Searching or reading with output sent to `/dev/null`, or `sed` written with double quotes, is no longer mistaken for changing the switch either.
- **Ask before building an AI workflow too (2.35.2, #800, spec #791).** When you ask for help setting up an AI workflow (a grading setup, an AI-use policy, a new kind of assignment), the AI now runs the same planning interview before building it: rounds of questions, each with its recommendation. Your answers go on a card on the improvement board (from you, already decided, straight to Ready), so the board stays the one place decisions are recorded.
- **A safety net for the update reminder (2.35.1, #806, spec #804).** If the AI finishes its turn while course changes are waiting that this session hasn't asked about, Claude Code and Codex now send it back to ask (their end-of-turn hook), once per session for the same changes; "not yet" and "stop reminding me" still hold. The toolkit's update installs the hook next to the existing ones (Codex asks you to trust the changed hooks once). It runs on the computer's own Python with nothing extra installed, and stays silent if anything is unexpected. The course sync's status check and the reminder now share one local-only module (`_sync_state.py`), so they can't disagree.
- **The AI reminds you to update Canvas when course changes are waiting (2.35.0, #805, spec #804).** A handful of local edits could sit in the course folder, forgotten, while students saw the old version. Now, at a natural break in the work (a card's work done, a step of the plan finished, a module's edits done) and at the start of a session, the AI checks what's waiting, the same way the course sync's status check does (no Canvas call), and asks, naming the items and the course: "The page \"Week 3 overview\" and the assignment \"Lab 3\" changed here but aren't in Canvas yet. Update Canvas (S1) with them?" "Not yet" keeps it quiet until more changes arrive; "stop reminding me" turns it off for that course. A reminder, not a gate: a yes runs the update with its usual prompt. New tool `update_reminder.py`; new glossary term Update reminder. Course copies of the rules leave out the FERPA section's incident story (the rules stay) to make room. A hook that catches a forgotten reminder follows (#806).
- **The alignment audit shows which of your institution's outcomes the course serves (2.34.3, #802, spec #794).** When the course keeps `OUTCOMES.md`, the alignment audit adds a section for each institutional outcome: the course outcomes linked to it (only links you confirmed), and the assignments and rubric criteria that assess them. One with no confirmed link is listed as not served by this course, which is information, not a problem. One that is linked but that no rubric criterion assesses is a gap, and becomes an audit card for the planning interview. A link to a course outcome the audit can't find by title is listed, and a file it can't read stops the audit before it asks Canvas for anything. Without `OUTCOMES.md` the audit is unchanged.
- **Keep your institution's learning outcomes with the course (2.34.2, #801, spec #794).** A course can now keep its institution's outcomes, and which of its course outcomes serve each, in `OUTCOMES.md` at the course root (never in the toolkit). Paste the institution's outcomes; the AI suggests which course outcomes serve which, and asks you to confirm them in planning-interview rounds. Only links you confirmed count. The audit skill ships the file's template; a file the toolkit can't read stops with a plain message naming the row. New glossary terms Course outcome (CLO) and Institutional outcome (ILO). The audit that reports on each institutional outcome follows (#802).
- **When the Canvas token expires, you hear it plainly and the token popup opens for the new one (2.34.1, #803).** Every tool that changes or reads Canvas used to fail its own way when Canvas refused the saved token. Now, whenever Canvas refuses it, the tool ends with one plain message: the token has probably expired, and the AI tells you the token popup is about to open for you to paste a new token (Canvas: Account → Settings → New Access Token). It's checked with Canvas and saved for every course; you're never sent to find the token file, and the token is never asked for in chat or shown. A busy or offline Canvas isn't mistaken for an expired token. A working token that lacks permission for one thing isn't mistaken for an expired one either. The token check and the toolkit update now point to the token popup instead of the file.
- **After an audit, the AI asks you before it changes anything (2.34.0, #799, spec #791).** An audit's findings still go on your course's improvement board as cards. Then the AI offers a planning interview, now or later: a round of questions about what to do with each card, each with its recommended answer, so "yes" accepts it, "use your recommendations" accepts the round and "skip" leaves a card for later. Rounds ask as few questions as the decisions need, grouping related findings. Your answer goes on the card as a `decided:` line (what, why, and whether the instructor or a TA answered; never a name). An audit card doesn't move to Ready until the instructor has answered; a TA's answer waits for the instructor's confirmation. New skill `planning-interview`; new glossary term Planning interview.
- **Automatic mode: a change you said yes to reaches Canvas without a click, one per message (2.32.0, #783, spec #780).** Every run that changes Canvas asks with a permission prompt, and in a grading session that's dozens of clicks for changes you just asked for. An instructor can now turn on automatic mode for one course (the switch is itself a permission prompt, with a warning). The AI still says what will change and waits for your plain yes in chat; then the first change to Canvas since your message runs without the click, and a second asks. Updating AI-drafted grades and comments, changes outside Canvas, a command that does more than one plain run of one tool, a turn with a sub-agent in it, and anything the safety hook can't check still ask; the first change of a session asks until the notice has shown. Say "turn off automatic mode" to stop it. Tools say when it's on. Claude Code now; Codex follows (#784). Decision record: `docs/architecture/adr-002-automatic-mode.md`.
- **Every skill lists its tools (2.31.0, #787, spec #781).** Each skill for a kind of work (grading, accommodations, the audits, building the course and the rest) now ends with a table of its tools: what each does for the course, and whether it asks the instructor first, every time. So the AI finds the right tool from the skill, without searching. The tables are generated from the agent packages, between markers, and the package catalog's freshness check fails a stale or hand-edited table; the skills' hand-written guidance is untouched. A tool's summary and owning skill are now required in its package entry.
- **Every declared tool now says what it does in one plain sentence (2.30.14, #786, spec #781).** The 48 course-design and 9 student-support tools get a summary and the skill that owns them, like grading's in 2.30.12. Peer review summary (the points each student's peers gave them, read only, no names) is now declared, in the grading package, which already covers student evaluation data. A test fails if any declared tool lacks either field.
- **Every grading tool says what it does in one plain sentence (2.30.12, #785, spec #781).** A tool entry in an agent package can now carry a `summary` (one sentence about the course, no tool or flag names) and the `skill` that owns it. Package validation checks both, and the catalog lists each tool with its summary. All 51 grading tools have both. Course-design and student-support follow (#786); then both fields become required and every skill lists its tools (#787). Decision record: `docs/architecture/adr-003-manifest-is-the-tool-contract.md`.
- **Print student work for manual review (2.30.0, from #452).** A new `printing` skill and `grader_print.py`: name a printer, and it prints the chosen submissions, converting Word and other Office files to PDF first (LibreOffice, then Word on Windows, then the Mac's built-in converter with Chrome). It shows a preview of how many documents will print first, prints only after you say yes, and is never offered as a tool to remember, so Claude Code asks each time, since printing can't be undone. If a printer refuses a file, the message never quotes its path, and a file name with a curly apostrophe works on Windows too. The AI never opens the files: the tool reports only counts and file types. Two students' files with the same name never get mixed up (each converts on its own), and a file name with an apostrophe works on Windows. Nothing it does reaches Canvas or a student. Not yet tested on a real printer.
- **The learning-outcome audit adds two advice-only notes (2.29.0, from #465, contributed by chapmjs).** An outcome whose leading verb names a step software or AI now does routinely (calculate, compute, list, define, summarize and the like) is noted, so you can ask whether the student's real job is setting up, checking or interpreting it; doing it by hand can still be the point. Only the leading verb counts ("Recommend … using calculated prices" isn't noted, and "translate" never is). The audit can also name kinds of outcome no outcome in the course addresses, from a list the course keeps in `outcome_kinds.json` in the course folder; without that file it says the check is off. A keyword matches the whole word, or the start of one when it ends in `*`. The knowledge file gains a "Beyond Bloom" section and a ready-to-copy example file. A list that can't be read stops the audit before it asks Canvas for anything. Neither note changes the audit's verdict. The glossary gains **Kind of outcome**.
- **A course snapshot in one zip (2.28.0, from #459).** `cb_snapshot.py` saves one dated zip of the course in the course folder's `snapshots/` folder: Canvas's own export of the course (which Canvas can import again) plus the local `course/` mirror and a short `SNAPSHOT.json` saying which course, when, and how many files. Use it before a big update to Canvas, at the end of a term, or to keep a second copy outside Canvas. It changes nothing in the course; asking Canvas for the export creates an export there, as the export tool does, so in Claude Code each run asks you first. Local-only files (the built-in list plus the course's own `.claude/local_only.txt`, or the older `.claude/ferpa_zone2.txt`) are never included; the `snapshots/` folder ignores itself in git. `--output-dir` saves the zip somewhere else (the permission prompt names the folder). `--no-canvas` saves the course files only and works offline. The glossary gains **Course snapshot**.

### Changed
- **The name check flags a login name left in a home-folder path (2.41.1, #854).** 2.30.1 (#771) taught every format adapter to scrub Windows and Linux home folders, but copies de-identified before it keep `C:\Users\<login>\...` (seen in Python warnings in a PDF Code Export), and a login name is rarely a roster entry, so `grader_name_leak_check.py` passed them. It now counts any `USERPATH_RE` match whose login isn't already `[REDACTED]` (a `[REDACTED]` later on the line, or a partly scrubbed login, still counts), reports it per key as path-flagged (count only, never the path) and exits 2. Seen on a real course: 3 Code Export copies from before 2.30.1 still held a login; re-running the PDF format adapter on the same files left none. Re-checking old copies after an update is a separate story.
- **The rules tell the AI to pass on what's new after every toolkit update (#846, spec #844).** AGENTS.md → Continuous improvement: after every toolkit update, tell the instructor in plain words what its "What's new" list says, and any new tool that changes Canvas. The course copy is 28,290 bytes, 382 under its limit. Docs only; no version change (since #849, a docs-only rules change is safe for course copies).
- **A docs-only change to the rules isn't taken for an edit (2.40.1, #849).** A nested course folder's copy of the rules carries the version that wrote it, and a toolkit update compared it only with that version's tag. A rules change merged after the tag with no version bump (allowed for docs) reached courses under the old stamp, so their next toolkit update backed up AGENTS.md and said the part above had changed. Seen on a real nested course folder (stamped 2.39.0, holding #841's text). Now every AGENTS.md the toolkit had at that version counts; checked on a scratch copy of that folder (refreshed, no backup, where 2.40.0 made one). A real edit is still backed up.
- **The course copy of the rules leaves room for the next rule (#841).** Two passages only for changing the toolkit (the test setup under "Always run via `uv run`", and "a new project concept gets its glossary entry in the same PR") are marked toolkit-only, and the rules file's header description is shorter. A course folder's copy drops from 28,665 to 28,228 bytes, 444 under the limit that keeps room for the course's own section in Codex. No rule a course relies on is removed; `test_course_constitution_704` checks both rules stay in the copy. Docs only; no version change.
- **The agent guides and offline docs use the new folder names (#837, spec #824).** The schedule-auditor, course-expert, new-course-setup, blueprint-sync and semester-setup guides, three knowledge files, the offline-mode docs, the course-design workflow and `sync_context.sh`'s comments now say `canvas-copy/`, `course-text/`, `instructor-files/` and `blueprint-copy/`, giving the old names once as old. Where a guide told you to edit Canvas's copy, it now points to `course-text/` and `--build`; the new-course setup also clears the prior course's `course-text/`. `test_old_folder_names_829.py` checks these files too. Plans kept as history (the offline sprint plan, `docs/implementation/`) are left as written. Docs only; no version change.
- **In Codex, every change to Canvas asks, even after an "always approve" (2.30.11, #782).** Codex saves an "always approve" for every folder on the computer, so one click let a tool that changes Canvas run without asking in every course, and nothing from the toolkit stood in the way: Codex can't be made to ask by a hook. Each toolkit update now writes `.codex/rules/canvas-toolbox-asks.rules` in a course folder that uses Codex: a "prompt" rule for every tool that changes Canvas, or copies settings outside it, in the flat and nested layouts. Codex uses the strictest rule that matches, so these beat any "always approve". The list comes from the safety hook's own tables, and the file is rewritten by each toolkit update. In Codex, a preview by one of those tools asks too. The rules apply once Codex trusts the course folder. Checked with Codex 0.175 against a real set of "always approve" rules. AGENTS.md: course data goes through a tool, not an improvised `python -c` or heredoc script; if none does it, the agent proposes one.
- **Three tools that change Canvas or GitHub now ask first, and editing quiz questions checks the course (2.30.10).** `fix_group_override_recalc` re-saves a student's or group's date overrides on every run, but it was in no agent package, so Claude Code ran it without a permission prompt; now it asks, except for a `--dry-run`, which only lists the overrides. `github_actions_setup --apply` copies the course's Canvas connection settings, token included, into its GitHub repository settings; it now asks too, through a new agent-package effect, `external_write` (a change outside Canvas and this computer), which, like a Canvas write, requires `approval: always`. `canvas_quiz_questions --update` and `--clear` delete and create quiz questions; they now run the course check first, so a question file naming another course, or a course with students, is refused unless the instructor says to go ahead (`--allow-enrolled`, new). The course-design package's network scope now includes the GitHub repository, so an update lists that as new.
- **A tool that changes Canvas won't start without its course check (2.30.9).** Nine tools that update grades, comments or course content (`grader_push`, `grader_push_comments`, `grader_standing`, `grader_correct`, `grader_letter_comments`, `grader_audit_workflow --fix`, `grader_quiz_clear_pending`, `grader_quiz_mirror`, `course_homepage_build`) loaded the course check only if it was there, and skipped it otherwise, so a broken or missing check would have let the write go to a course this folder doesn't declare. The course check refuses a write it can't check; now these tools load it directly and stop at the start if it's missing. Nothing changes when it's present, as it always is in a course folder. A new test keeps every tool that changes Canvas from loading the check this way again. Read-only tools are unchanged.
- **A name where a long notebook output is cut short is hidden too (2.30.3, #772).** The Jupyter and Databricks de-identify steps cut each cell's output at 1,200 characters, and they cut it before hiding names, so a name that ran across the cut left a piece ("Zel") that no longer matched and could reach the AI. Now the whole output is de-identified first and cut after, so the cut can only fall inside the hidden-name marker. A very large output is first trimmed to 100,000 characters so de-identification stays quick; anything that trim splits lies far past the 1,200-character cut and is dropped. New tests run a name across the cut through both de-identifiers.
- **A Mac home folder written in lower case is hidden too (2.30.2, BYU-352).** A Mac ignores upper and lower case in folder names, so `/users/<account>` is the same folder as `/Users/<account>`, but only the capitalised form was hidden and the lower-case account name could reach the AI. Both are hidden now, in every kind of file the toolkit de-identifies and in bug reports. A `/users/` part of a web address is hidden as well, which is the safe direction. New tests check every de-identifier against home folders on every operating system, including a Windows account folder with a space in its name written with either slash or with the doubled backslashes inside a notebook file. Mid-sentence, the words after such an account folder are hidden up to 64 characters, since the account name itself may contain spaces.
- **De-identification catches names next to terminal colour codes, and home folders on Linux and Windows (2.30.1, BYU-311).** A notebook's error output is coloured with hidden terminal codes, and a student's name written right after one slipped past the name match, so part of the name could reach the AI. Those codes are now removed before any de-identification, in every kind of file the toolkit de-identifies, including the character-set switch a shell command's coloured output ends with, the code a terminal reset prints, and longer codes such as a terminal's status reply or an image drawn in the terminal, which are removed whole, even when cut short by another code or by the end of the text. A home-folder path now hides the account name on Linux and JupyterHub (`/home/…`) and Windows (`C:\Users\…`, either slash, including an account folder with a space in its name, like a first and last name), not only on a Mac; the rest of the sentence after such a path stays, so a paragraph that mentions one still reaches the AI; bug reports hide them too, and strip the colour codes before hiding names. A `/home/` part of a web address is hidden as well, which is the safe direction.
- **Quizzes the toolkit creates keep their answer settings, quiz feedback keeps its formatting, and Windows test runs stay readable (2.27.21, #749, #750, #751; contributed by chapmjs in #464).** Canvas turns on "show correct answers" when a Classic Quiz is created, and the quiz shell had no way to turn it off, so a quiz rebuilt from one that hides answers showed students the answers. A quiz draft can now set show-correct-answers, shuffle-answers and scoring policy (keep highest, latest or average); each is checked against what Canvas kept, and a setting that didn't take stops the run with a message saying what students would see. A scoring policy is refused on a quiz with only one attempt, before anything is created, since Canvas applies it only to quizzes with several attempts. Quiz feedback written with formatting (bullets, italics) now reaches Canvas in its formatted fields, per question and per answer, instead of showing students raw tags; plain feedback works as before. On Windows, the console fix for special characters re-encodes the output in place instead of replacing it (and leaves alone a stream it can't re-encode), so running several tools in one process (as the test suite does) no longer closes the output; macOS and Linux are unchanged.
- **The safety hook knows the token file and a `.env` when code builds the name from pieces (2.27.20, #743).** In Claude Code, the hook refuses reading the token file (`~/.canvas/config`) or copying a `.env`. A few spellings still got past it: the name built from strings smaller than the folder and file name (`"/.can" + "vas/config"`), heredoc lines read one by one by a shell loop that reads, copies or filters each line (`while read f; do cat "$f"; done <<EOF`), and program code passing a `.env` by keyword (`copyfile(src=…)`, in any position) or building its path with `os.path.join` or `Path(…) / '.env'`, inline or through a variable. Each is refused now; a loop that only echoes lines mentioning the path stays allowed. A path computed at run time (from a variable's value, an environment setting or a decoder) is out of reach of a pattern; so is a heredoc that reaches a loop through a pipe or a `{ … }` group; the hook's comments say so. Ordinary string joins, loops over ordinary files, and making a `.env` from its template stay allowed.
- **The preview warns when a code block in a comment holds a line that looks like a section heading (2.27.19, #745).** A `#` line inside a code block in a comment stays in the comment, because it's usually a code comment. But if a grader forgot to close a code block, wrote a `## Grader notes` section, and a closing fence came later, that section went to the student with no sign. A code comment and a heading look the same there, so the comment is still sent as written; now updating grades in Canvas, sending staged comments, and building the review document each print a check-before-sending line naming the `##` line (by user_id, or key where that's what the preview shows), so the instructor sees it at the review step. Single-`#` code comments raise no warning.
- **The safety hook exempts only the part of a command that runs a toolkit tool, and follows a `.env` named through a variable (2.27.18, #738).** In Claude Code, two shortcuts let a command skip checks. A command ending in a path to a toolkit script was allowed before any check ran, so whatever came before that last part went unchecked. And the check on students' local-only files (the de-id map, the roster) skipped a whole command if any part of it ran a toolkit script. Now only the part that runs the tool is exempt, everywhere in the hook; A part counts as running a tool only when the tool is the script it runs (after `uv run`, its options and `python`), not when a tool's path is merely mentioned in it; since 2.27.13 the `.env` check had skipped any part mentioning one. Toolkit runs themselves are allowed as before, including ones that name a local-only file as an argument, take a heredoc as input, or skip `python` (`uv run lib/tools/<tool>.py`). The `.env` check also follows a shell variable holding a `.env` path (`f=.env`, `export`/`local`/`declare`, `for f in …`; forgotten when the variable is set to something else), and program code that copies, moves, links or renames a `.env` through a variable (a string or a `Path`), with `symlink_to` or with `link_to`. Making a `.env` from its template through a variable stays allowed.
- **A code block in a comment ends where Markdown ends it (2.27.17, #740).** The comment reader (used for the review document and for what's sent to the student) ended a code block on any line starting with three backticks or tildes. Markdown ends one only on the same character, at least as long as the opening fence, with nothing after it. So a block opened with four backticks to show a three-backtick sample ended early, and a line like ```` ```python ```` inside a block ended it; a `# code comment` after that counted as a heading and cut the comment short. Now the reader follows Markdown's rule, so the review document and the student see the code block in the feedback file. A block that's never closed is still not sent when a section follows it (#727). A line that looks like the block's closing fence but has words after it (```` ```python ```` where ```` ``` ```` was meant) doesn't close the block, so if a `#`/`##` section follows inside it, the comment isn't sent either: the preview says the code block isn't closed and names the section, so a `## Grader notes` section can't ride along.
- **The safety hook knows the token file however a command spells its path (2.27.16, #732).** In Claude Code, the hook refuses reading, copying or opening the token file (`~/.canvas/config`). Three spellings got past it: a path broken across lines with a backslash at the end of a line (the shell joins the lines), the folder and the file name written as separate strings joined in code (`"/.canvas/" + "config"`), and the path given as a line of a heredoc handed to `xargs` (or `parallel`), which turns those lines into file names. Each is refused now. The shared command splitter does the line-joining and the heredoc step, so the `.env` check and the local-only check (names of students' files) gain them too. The key-name check, displaying the voicing profile, toolkit runs, notes that mention the path, and commands on a course folder's own `.canvas/` folder stay allowed. Checked with the hook itself, fed the same input Claude Code sends: the backslash-newline and xargs spellings refused (both allowed on main), the key-name check and the voicing profile allowed.
- **"Remember this tool" works in a course folder with its own `pyproject.toml` (2.27.15, #736).** Since #719, tools in such a nested folder run as `uv run --project canvas-toolbox python canvas-toolbox/lib/tools/<tool>.py`, because a bare `uv run` there uses the course's environment and fails. Remembered allow rules and the recommended ones were still written for the short form, so they never matched, and the offer to remember a tool gave a command that failed. Now, in those folders, remembering a tool writes a rule for the `--project` command for that tool only (and a matching Codex rule), the offer gives the `--project` command, and the update's recommended rules use it too. Runs in either form are counted, and remembering in either form is still a permission prompt only the instructor can click. Folders without their own `pyproject.toml`, and flat folders, keep exactly today's rules.
- **A comment with an unclosed code block isn't sent, so what follows it can't reach the student (2.27.14, #727).** A code block in a comment (```` ``` ```` or `~~~`) keeps a `#` line inside it in the comment, so a code comment like `# drop the nulls first` reaches the student. When the closing fence was missing, everything to the end of the feedback file counted as code, including a `## Grader notes` section, and it went to the student. Now a comment whose code block is never closed, with a `#`/`##` section after it, isn't sent. Updating grades in Canvas marks that student's row SKIP in the preview, giving the unclosed code block as the reason, and sends neither the comment nor the grade (even with a default comment set or a HOLD on the row). Sending staged comments leaves that student out, and the review document leaves the comment out. Each names the student by code (user_id, or the de-id key where that's what the preview shows) and the sections the comment would have run into, so the instructor can close the code block and run again. A closed code block works as before. An unclosed block with nothing after it is still sent, since nothing else would reach the student.
- **The safety hook refuses copying a `.env`, not only showing it (2.27.13, #729).** A course folder set up before the token file (#462) may still hold the Canvas token in `.env`. In Claude Code, the hook refused shell commands that show a `.env` but let through ones that copy, move, link, upload or archive it, and a copy under another name is a file the hook doesn't know. Now these are refused with the same message as showing it: a `.env` given as a source to a copy, move or link command (`cp`, `mv`, `ln`, `rsync`, `scp`, `install`, `xcopy`, `ditto`, `Copy-Item`, `Move-Item`, `Rename-Item`, including after `sudo`, `env`, `git mv` or `aws s3 cp`, and with `-t` or PowerShell's `-Path`), any operand of an archive or transfer command (`tar`, `zip`, `7z`, `gzip`, `Compress-Archive`, `robocopy`, `mklink`, `curl`, `wget`), `dd if=.env`, a link made to it with `New-Item -Target`, a `.env` fed on standard input (`< .env`) or named before `| xargs cp`, `base64 .env`, and program code that passes a `.env` to a copy, move, link or rename call. Only the part of a command that runs a toolkit script is exempt now; before, any mention of the toolkit's folder exempted the whole command. Making a `.env` from its template (`cp .env.example .env`, `mv .env.tmp .env`) is a write to it and stays allowed, as do leaving it out of an archive or copy (`--exclude .env`, `zip -x .env`), `ls`/`wc`/`stat`, the key-name check, `.env.example`, `.envrc`, a commit message that mentions `.env`, and toolkit runs. The file reader stays allowed on `.env` on purpose (an edit needs a read first). Checked with the hook itself, fed the same input Claude Code sends: a copy after `sudo`, and a show of `.env` beside a toolkit run, refused; `--exclude .env` and making one from the template allowed.
- **Nested course folders with their own `pyproject.toml` are told the tool command that works there (2.27.12, #719).** In such a folder a bare `uv run` uses the course's environment, so `uv run python canvas-toolbox/lib/tools/<tool>.py` fails at import (`ModuleNotFoundError`), and the update only said the folder "needs the toolkit's dependencies". Decided: make the instructions consistent rather than have the update change the course's environment, since the course's `pyproject.toml` and `uv.lock` are the course's files. Now, in a folder with its own `pyproject.toml`, the rules copy in AGENTS.md, the starter for the course's own section on a fresh setup, the daily update notice and the "rules are out of date" notice all give `uv run --project canvas-toolbox python canvas-toolbox/lib/tools/<tool>.py`, and the update's message names that command. Folders without one keep the shorter command, which their remembered allow rules match; their rules copy is byte-for-byte what it was. A copy written in either form counts as unedited, so adding or dropping a `pyproject.toml` refreshes the rules without a backup. AGENTS.md (Repo structure) and `docs/UPGRADING.md` say the same. Checked in a scratch nested course folder with its own `pyproject.toml`: the update's message named the command, AGENTS.md gave the `--project` form 4 times and the bare form never, the bare command failed at import and the `--project` one ran, and the course's `pyproject.toml` was unchanged. Not changed: a course's own section already written keeps its commands (it's the course's text); remembered allow rules don't yet match the `--project` form (#736).
- **Moving to nested says how to stop tracking committed toolkit files safely (2.27.11, #721).** A toolkit file the course has committed is the course's, so the move names it and leaves it. In the rollout those files were untracked by hand in a PR, and after merging, the usual switch to main and pull deleted them from the folder, uncommitted edits included, because the merged commit deletes files that main's working tree still tracked. Now, when there are such files, the move's preview tells the agent the safe steps: untrack them on a branch, merge, then return to main with `git fetch` and `git checkout -B main origin/main` rather than pulling, then run the move again. `docs/UPGRADING.md` gives the same steps. The move itself still never untracks anything (the commit stays the instructor's). Checked in a scratch repository: after the merge, pulling deleted an untracked file with an uncommitted edit; `checkout -B` kept both.
- **Moving a flat course folder to nested names more leftover flat-layout lines (2.27.10, #720).** After the move, `migrate_flat_to_nested.py` names lines in the course's own section of AGENTS.md that still describe the flat layout. It looked only for flat-layout commands (`lib/tools/…` without the prefix, `.canvas-toolbox`, `cb_flatten`), and reviewers of the rollout found leftovers it missed in five course folders. Now it also names a line that mentions the flat layout by name, and one that gives a path the toolkit ships (under `lib/`, `skills/`, `knowledge/` or `docs/`) without the `canvas-toolbox/` prefix. A path is named only if it exists in `canvas-toolbox/` and names something inside the folder, so a bare `knowledge/` or `docs/` in a folder diagram, or a course's own `docs/course-notes.md`, isn't. The message says what kinds of line it found. The tool still never rewrites the course's text. Checked read-only on the course folders on the maintainer's machine: 4 lines named across 2 folders (2 before; the leftovers the reviewers found had since been fixed by hand), all flat-layout text but one, a table row about another repo that names a file the toolkit also ships; a first version that also counted bare folder names named 15, mostly folder diagrams, which is why that rule was dropped.
- **The token-file check reads a command the way the shell does (2.27.9, #724, #731).** In Claude Code, the safety hook checks each part of a shell command for a read of the token file (`~/.canvas/config`). That check split commands with a plain pattern, so a `;` or `|` inside a quoted program (`python -c`, `node -e`, `perl -e`, `pwsh -c` and the like) cut the program in two and neither half looked like a read; and it removed shell comments without noticing quotes, so a `#` inside a quoted string could hide what came after it. Both found in the #684 follow-up. Now it uses the hook's quote-aware splitter, the one the local-only file check already used, and that splitter gained three things: it drops a comment (a `#` outside quotes, at the start or after a space or separator) to the end of its line, so an apostrophe in a comment no longer opens a quote that hides the rest of the command; it reads `$'…'` quoting; and in an unquoted heredoc (`<<EOF`, not `<<'EOF'`) each command the shell runs in the body (`$(…)`, backticks) is checked as a command of its own, which the local-only file check had missed since #338 (#731). If a command ends inside an open quote (which the shell would refuse, so the split misread it), the plain split's pieces are checked too: a misread only makes the check stricter. The `.env` check had the same plain split and now uses the same splitter. A bug report whose text mentions the home `.canvas` folder next to a `;` is no longer refused. A `git commit -m` or `gh … --body` text that names `~/.canvas/config` next to words like *copy* or *type* is now refused where the old split happened to let it through; a commit message sent through a quoted heredoc (`git commit -F - <<'EOF'`) passes as before. The two-question review found two ways around the first version (an apostrophe in a comment; a command run inside an unquoted heredoc); both are now tests. Checked with the hook itself, fed the same input Claude Code sends, and on every case from the review against main: no command main refused is allowed now except ones the shell wouldn't run (a `#` comment) and bug-report prose. Not covered here: copying a `.env` with `cp` (#729), and three spellings of the token file's path the check doesn't recognise, allowed on main too (#732).
- **A tool a unit test starts can't read or write the real token file (tests only, 2.27.8, #723).** #696 pointed the token-file path elsewhere inside the test process only; a tool a test runs as a child process imports `_env_loader` afresh and its `load_env()` read the real `~/.canvas/config` again, and a few tests run the update with its write flag that way. Now `CB_TOKEN_FILE_OFF`, set to any value, turns the token file off for a process and every process it starts: the path then sits under `_env_loader.py`'s own file, so it never exists and can't be created, and nothing is read from it or written to it. The switch can only turn the file off, never point tools at another file. The tests' shared setup sets it for every test except the live sandbox ones. New tests: a child whose home holds a token file (a fake one) loads no token, and the path can't be created. Checked: the child test failed before the change; the full suite passes, the live sandbox tests included (they still find a token kept only in the token file, #293). Course folders get the switch in `_env_loader.py` but nothing sets it there.
- **Comments sent with `grader_push_comments` end where the reviewed comment ends (2.27.7, #722).** Since #681 the review document and `grader_push` end a comment block at the next `#` or `##` heading, keep `###` subheadings, and never end it inside a fenced code block. `grader_push_comments` had its own rule: it stopped only at `##`, so a `# Grader notes` section after a `## Suggested Canvas Comment` block was sent to the student, and a `## ` line inside a code block cut the comment short. It now uses the same reader (`_comment_block.block_under`), keeping its own heading and its blockquote stripping. A repeated `## Suggested Canvas Comment` line is dropped and the comment carries on past it, as the shared reader has done since #681 (the old code sent only the text before it). The shared reader now also ends a block at a heading with a tab after the hashes (`##<tab>Grader notes`), which it missed before, so `grader_push` and the review document send less in that case too. Checked with tests that fail on the old code; not run on real feedback files or against Canvas. Not changed: an unclosed code fence still runs to the end of the file, in every tool.
- **Instructors hear when a comment will make later grades visible, and who already sees them (2.27.6, #682).** On an assignment that shows grades to students automatically, a comment makes that student's submission visible, so a grade added later shows at once even when grades are held for review then. In the field, comment-only notes sent the day before grading meant 4 of 16 held grades were visible at once. `grader_letter_comments` now says so before sending on such an assignment (and suggests holding grades first); it says nothing on a manual one or when Canvas doesn't answer. `grader_post_policy --status` now lists the user ids of submissions already visible, not only how many. The update itself is unchanged: it already names those students before and after sending (#603), and still sends to them, the instructor's choice on #682. Checked with tests that fail on the old code; not run against Canvas.
- **Grader notes after the student comment are no longer sent to the student (2.27.5, #681).** When updating grades in Canvas, `grader_push` sent everything from `## Comment to student` to the end of each feedback file, so a section after it (a `## Grader notes` with flags like `POSSIBLE-NOT-OWN-MODEL:`) reached the student, while the review document consensus builds showed the comment without it: the instructor reviewed one text and the student got another. Now both use one reader (`_comment_block.py`): the comment ends at the next `#` or `##` heading; `###` subheadings stay in it, and so does anything inside a fenced code block (a `# drop the nulls first` code comment no longer ends it, which the review document's reader got wrong before); a repeated `## Comment to student` line is dropped. The preview names any section left out ("not sent to the student (after the comment): ## Grader notes"), on the roster-comment route too, and when the comment comes out empty it says its text is under a later heading and to use `###` inside the comment; `docs/grading-readme.md` says the same. Checked on 803 real feedback files in four course folders (counts only, no contents shown): 739 send the same text as before; 64 now send less. 63 have a section after the comment: 49 instructor-only sections (48 grader notes, 1 internal coaching points), 3 where the next section was another student's part (the old code would have sent one student's code and score to another), plus 10 files from one course whose comment is written entirely under `##` headings ("Overall:", "What worked:"), where the comment is now empty and the row is skipped with that hint instead of sent, and 1 where a `## Moving Forward` section is now left out and named. In the 64th, "Comment to student" appears inside a line rather than as a heading, so no comment is found (the old code sent the rest of the file). The one file with a code block keeps it whole. Also checked with a whole update against a fake Canvas. The two-question review found the code-block cut and the silent roster route in the first version.
- **The instructor's voicing profile can be read from the shell again (2.27.4, #684).** The voicing skill loads `~/.canvas/FEEDBACK_VOICE.md` before any comment is drafted, but in Claude Code the safety hook treated every path under the home `.canvas` folder as the token file, so `cat` of the profile was refused with the token-file message (the file reader was allowed, so the two disagreed). It even refused a bug report whose text only mentioned the folder. Now a command that only displays a file (`cat`, `head`, `tail`, `grep`, `wc`, `Get-Content`, `type` and the like) may name one plain file in that folder other than `config`, unless that file is the token file under another name (a link, or a second name for the same file, checked on disk). Everything else stays refused: the folder itself and anything after it other than such a name (a subfolder, `..`, braces, quote tricks such as `con""fig`), any other command naming a file there (`cp`, `ln`, `mv`, `sed`, `awk`, `rg`, `python`), `config`, wildcards, and changing into the folder or any folder under it. The file reader and search tool also now refuse a path that is the token file under another name. In a toolkit run, a shell word with a space in it and nothing that runs (no `$(` or backtick) counts as prose when looking for a mention of the folder, so a bug report can describe it; the command is split the way the shell splits it, so an apostrophe can't hide a real argument, and the token file named anywhere (including after quote removal, `"$HOME"/.canvas/con""fig`, which was allowed before) is still refused. It is a refuse-`config` rule, not an allow-only-the-profile rule: any other plain file in that folder (none exists today) is displayable, so a future credential file there would need adding. The two-question review found three ways around the first version (a link made beside the token file and then read, changing into a subfolder and reading `../config`, an apostrophe fooling the prose rule); each is now a test. Checked with the hook itself, fed the same input Claude Code sends: the profile and a bug report mentioning the folder passed; the token file and a link made beside it were refused. Not changed: a `;` inside a quoted `python -c` still splits the command there, so `python3 -c "import os; os.symlink('config', …/.canvas/y)"` passes, as it did before.
- **Unit tests run without the real Canvas token in their environment (tests only, #696).** The tests' shared setup called `load_env()` when loaded, which wrote the token from `~/.canvas/config` into the environment of every test and every child process a test started; a printed variable after a test run showed the real token, which had to be replaced. Now the setup reads the token and Canvas address into its own values without writing the environment, with the same precedence (a real environment variable, then the repo `.env`, then the token file), and hands them only to the live sandbox tests. For every other test it removes `CANVAS_API_TOKEN` and `CANVAS_BASE_URL` from the environment and points the token-file path at one that doesn't exist, so `load_env()` inside a test can't read the real file. A new test checks all three without ever printing a value: it compares key names only, because a failing assert would otherwise show the environment. Checked: the new test failed on the old setup and passes now; the full suite passed with nothing skipped, so the live sandbox tests still find a token kept only in the token file (#293). Not covered: two tools copy the token-file path when they load (the token-entry tool and the update); their tests already point it elsewhere by hand. A tool a unit test runs as a child process still reads the real token file through its own `load_env()`. Nothing ships to course folders.
- **The docs say nested is the default layout (docs only, #708, closes #690).** The README's box saying 2.0 was "under development" on a branch long since merged is gone; Step 3 already sets up the nested layout, so its prompt and video still match. The README's note for course folders already set up now says how to update, and how to move a flat folder to nested by asking the assistant, in place of a command for a very old subtree setup. AGENTS.md's consumer model leads with the nested layout (the default since 2.27) and says flat was documented as the default from 2.0 to 2.26 (README Step 3 always set up nested) and is still supported, with both layout moves named; Active Context gains a 2.27 entry. The glossary's **Nested layout** entry says it is the default and **Flat layout** no longer says "current". `docs/UPGRADING.md` covers both layouts: how to tell which one a folder uses, the update command for each, layout moves, and the very old subtree case; its agent section follows the ask-first update rule. `docs/V2_TESTING.md` says where it stands: flat is optional, so its Stage 6 (flat as the README default) is not planned.
- **A flat course folder can move to the nested layout (2.27.3, #707).** An option, never forced: flat folders keep working. `migrate_flat_to_nested.py` previews first and changes nothing without `--apply`. On the instructor's yes it renames the toolkit's pristine clone (`.canvas-toolbox/`) to a visible `canvas-toolbox/` (same history) and re-points the safety hook, the allow-rule hooks and the remembered allow rules (Claude Code and Codex) at `canvas-toolbox/lib/tools/`, before anything is removed, so the guardian is never left pointing at a script that's gone (it fails open). Then it removes the toolkit files flat setup copied in (the list its `.gitignore` block records), replaces that block with `canvas-toolbox/`, and runs the ordinary nested update: skill links, the course folder's AGENTS.md with the course's own section kept (the old file backed up), the glossary map and the git push check. A copied-in file is removed only when it byte-matches a version the toolkit shipped; an edited one, or one the course has committed, is named and left. Files that match an older toolkit version but that setup never recorded (from an early setup that copied the whole toolkit) are named and removed only with `--remove-old-copies`; a committed file is never one of them. An older visible `canvas-toolbox/` left from a move to flat is kept as `canvas-toolbox.before-nested/`, not deleted. Lines in the course's own section that still give flat-layout commands are named, never rewritten. If a file can't be removed or the update doesn't finish, it stops and says so, and a second run carries on from there (a marker in `canvas-toolbox/.git` says a move is under way). It refuses a folder with an unfinished AGENTS.md merge, an edited pristine clone, an unreadable settings file, or no record of what setup copied in. New glossary entry: **Layout move**. Checked on scratch copies of two real flat course folders on macOS and of the disposable demo folder on Windows 11 (`docs/V2_TESTING.md`): every check passed, the guardian refused a read of a local-only file, a course tool ran from the course folder, and checksums showed nothing else changed. The rehearsal found the unrecorded old copies and the committed-file case; the two-question review found the order that could leave the guardian doing nothing after a partial run, now fixed.
- **Nested course folders get the skills for every AI tool (2.27.2, #706).** Updates linked the toolkit's skills only into `.claude/skills/` (read by Claude Code, Copilot and Cline), and fresh setup linked none. Codex, Copilot and Antigravity read `.agents/skills/`, which nested course folders didn't have. Now setup and updates link both, the same way (a link, or a marked copy on Windows; a course's own skill of the same name is left alone), and gitignore each by name. `scheduled-peer-review`, added after the list was written, is now linked too: all 9 skills, and a test fails if the toolkit's skills and the list ever differ again. Checked with an update in a fresh nested course folder: 9 skills in each folder, and git shows none of them.
- **Nested course folders hear about updates, and about rules that fell behind (2.27.1, #705).** The once-a-day "an update is available" notice only looked for a flat folder's hidden copy of the toolkit, so nested course folders never heard about updates. Now it checks the visible toolkit folder too, and names the nested update command (`uv run python canvas-toolbox/lib/tools/cb_update.py --pull --apply`). Its marker goes in the course folder's `.git`, or the toolkit's own `.git` when the course folder isn't a git repository, never in a working tree. And when the course folder's AGENTS.md holds rules from another toolkit version (for example after a `git pull` by hand in the toolkit folder), every tool run says so and tells the agent to ask the instructor before bringing them up to date with `cb_update.py --apply`. A tool run never rewrites AGENTS.md itself, following the rule "never update silently, and never mid-task" (the maintainer's Q4 asked for an automatic rewrite; changed for that reason, recorded on #705). Checked in a fresh nested course folder that isn't a git repository: silent while the rules matched; after changing their recorded version (as a hand pull would leave it), every tool start gave the notice, the marker went in the toolkit's `.git` and its working tree stayed clean; one update refreshed the rules (no backup needed, since the old copy matched its version's tag) and the notice stopped.
- **A nested course folder's AGENTS.md holds the toolkit's rules (2.27.0, #705).** The nested layout decided in #690. Every AI tool checked loads the AGENTS.md in the folder it opens, and none follows a pointer, so the short "see canvas-toolbox/AGENTS.md" file nested setup used to write left the rules unloaded outside Claude Code. Now setup and every update write the course folder's AGENTS.md as the course copy of the constitution (#704), with toolkit paths written `canvas-toolbox/…` so they work from the course folder, then the course's own section, which updates never rewrite (text an agent appended after its end marker is kept in it). An update refreshes the copy when it no longer matches the toolkit; when the part above the course's own section isn't exactly the copy its version wrote (checked against that version's tag in the toolkit folder), the old file is kept first as `AGENTS.before-update.md`. An older AGENTS.md (the pointer file, or one the course wrote) becomes the course's own section after a backup (`AGENTS.before-nested-copy.md`; a backup never overwrites an earlier one). The upgrade drops only the generated frontmatter, the old pointer section exactly as setup wrote it, the toolkit's grading pointer (which updates already rewrote), and starter blocks still exactly as setup wrote them, since the copy repeats them; anything edited stays. Setup and updates warn when AGENTS.md is past Codex's 32 KiB. The starter for the course's own section is now short (where the tools are, how to update, the course notes). The tool command nested courses are told to use, `uv run python canvas-toolbox/lib/tools/…`, failed from the course folder with "No module named 'dotenv'" unless the course had its own `pyproject.toml`; setup and updates now link `.venv` in the course folder to the toolkit's environment (a junction on Windows; the maintainer chose this over rewriting every command), and leave a course's own project or `.venv` alone. A course that keeps its context only in CLAUDE.md is unchanged, and the grading-pointer sync leaves the new files alone. Minor version: a course-facing reorganization. Checked by running an update in a fresh nested course folder (AGENTS.md 28,994 bytes, under Codex's 32 KiB; the documented tool command ran from the course folder) and in a course folder set up by 2.26.11 with a course note added: upgraded with the note kept and a backup written (28,772 bytes), then a second update said up to date. Not yet checked: opening the folder in other AI tools, and Windows (the junction). Still to come: the daily update notice for nested course folders, which today only flat ones get.
- **A course folder's copy of the constitution leaves out the toolkit-only sections (2.26.11, #704).** First slice of the nested layout decided in #690. Codex loads at most 32 KiB of project instructions, and AGENTS.md is 37 KB, so a course folder's copy would lose its end (the course's own section first). The sections only for changing the toolkit (Git & versioning, Repo structure, the release history in Active Context, and the maintainer notes) are now marked in AGENTS.md; the toolkit's own agents still read everything. `merge_cleanup.course_constitution()` gives the copy without them: 27,839 bytes, leaving about 4.8 KiB of Codex's budget for the course's own section. It refuses an AGENTS.md with an unmatched marker. A test fails if the copy grows past 28 KiB; a second test, adding the starter nested course section, is marked as expected to fail until #705 trims that section (6.7 KB today). The one rule that lived only in the release history (when an update lists a new Canvas-writing tool, tell the instructor in plain words) moved into the kept Updates paragraph. Nothing writes the copy into a course folder yet (#705), and flat course folders still get the whole file. New glossary entry: **Toolkit-only section**.
- **Instructor setup leaves out the toolkit's developer tools (2.26.10, #692).** pytest, ruff and pre-commit (about 38 MB) are for changing the toolkit, and nothing an instructor runs uses them, but uv installed them on every run. `pyproject.toml` now sets `default-groups = []`, so a course folder's setup and its tools leave them out; the toolkit's own copy still gets them, since maintainer setup runs `uv sync --group dev`. A fresh flat course's `pyproject.toml` no longer lists them. Not changed: a flat course set up before this keeps installing them, because its own `pyproject.toml` still lists them and the toolkit never edits a course's existing `pyproject.toml`; the coming setup layout (#690) is where that gets addressed. For maintainers: in a new clone or worktree, run `uv sync --group dev` once before `uv run pytest` (CONTRIBUTING and AGENTS.md say so); the regression workflow now does too, and the commit check that runs a test asks for them itself, so it works in a fresh worktree. A bare `uv sync` in the toolkit's own copy now removes them; the README's fork steps say `uv sync --group dev`. Checked by running setup in a fresh course folder: no pytest, ruff or pre-commit installed, and a course tool still ran; the full test suite passed in the toolkit's own copy after `uv sync --group dev`.
- **Instructor setup skips the toolkit developers' steps (2.26.9, #692).** Setting up a course folder used to offer the commit checks (pre-commit: ruff and actionlint, for changing the toolkit) and to download a browser (Chromium, about 92 MB) used only to read shared ChatGPT or Gemini links in submissions. Now setup skips both for an instructor's course folder and says why; the toolkit's own copy is offered both as before. The share-link reader downloads the browser the first time a task needs it, saying so in plain words (about 92 MB, once per computer). If that download fails or takes over five minutes, it says the share links weren't read and tells the agent to try again later; the grading guides no longer list the download as a setup step. The Rust step, its `--with-rust` help and the README's Rust note no longer say "optional in v1.5.x, required in v2.x": it's optional, for very large courses. The README's time estimate now says what takes the time (about 300 MB of downloads, plus Git if it has to be installed first). Not changed: the toolkit's test tools (pytest, ruff, pre-commit) still install with every setup, because uv installs that group on every run; leaving them out would change how the toolkit's own tests are run. Checked by running setup in a fresh course folder with an empty download cache and no saved Python: steps 6 and 7 skipped with their notes, every download done in about 10 seconds on a fast connection, and setup stopped where it should, asking which course the folder is for. The browser download on first use is checked by tests only (no network).
- **Small setup and README fixes (2.26.8, #693).** Setting up a second course when the token is already in the token file used to skip the course's `.env` ("no .env needed"), then ask for the course id to go in a `.env` that didn't exist. Now setup writes the course's `.env` from the usual template (its token line stays blank; the token stays in the token file) and carries on; the toolkit's own copy still needs none. Writing the `.env` first creates a `.gitignore` holding only `.env` (so git never publishes it), and step 10 then skipped the course's full `.gitignore` (the toolkit clone, `course/`, `handoffs/`, …); first courses had hit this since 2.18.0 too. Step 10 now fills in a `.gitignore` that holds only that line, and still leaves any other `.gitignore` alone. Moving an old-location `.env` no longer asks for a token the token file already holds. Setup's "setup complete" notes (step 9) now suggest what the instructor can ask in plain words, says the agent files bug reports and feature ideas for them, and points to the right grading guide (`docs/grading-readme.md`; the old name didn't exist). The README's Git note says the Mac install opens a window to click and then downloads for a while, and that VS Code on Windows needs reopening before it finds Git; Step 4 gains three starter prompts; the Antigravity links go to Google's own site (`antigravity.google`; the old link didn't load), and the dated "no usage limits announced" line is gone (the extension id `Google.google-antigravity` checked: Google's verified publisher). Checked by running setup for a second course in a fresh folder with the token already saved: the `.env` was written, step 3 carried on, and step 8 used the saved token.
- **Setup always sets up a course folder fully, however it was started (2.26.7, #689).** Setup chose maintainer mode (for the toolkit's own copy, which skips the course's `.gitignore`, the refresh from Canvas and the course AGENTS.md) from the git origin of the folder it was started in. Started from inside the toolkit clone in a course folder, that origin is the toolkit's repo, so the course steps were skipped. Now setup reads the toolkit's own origin wherever it's started, and never chooses maintainer mode when a course folder surrounds the toolkit clone: one with course files in it (`.env`, `course/`, `course_src/`, `grading/`, `AGENTS.md`), or one holding nothing but the clone, as a fresh install does. Otherwise the toolkit's origin decides, as before. When it chooses maintainer mode, it tells the agent to run setup again with `--mode adopter` if that folder is the instructor's course. The README's setup prompt says exactly where the toolkit goes: a `canvas-toolbox` folder inside the course folder. Checked by starting setup from inside the toolkit in a fresh course folder: before, maintainer mode and steps 10-12 skipped; after, all three planned. The maintainer's own copy still gets maintainer mode. Not changed: a course folder that already holds other files before the first setup still gets maintainer mode (the agent is told to rerun with `--mode adopter`), and a toolkit cloned straight into the course folder, or into a course folder named like a projects folder (`Documents`, `src`, …), still puts the course settings inside the toolkit.
- **Setup's questions no longer stall an agent (2.26.6, #688).** Setup asks yes/no before some of its steps. In an agent's terminal no one can answer, so each question read nothing, the step said "Skipped", and setup stopped with nothing saying what to do. Now, when no one can answer (no keyboard on the terminal), setup stops at the first question and tells the agent to see what it would set up on this computer (setup with `--check`, which changes nothing), tell the instructor in plain words, and on their yes run setup again with `--yes`. The token pause now says to keep `--yes` on the re-run once the instructor has said yes, so they aren't asked again. Someone at a keyboard is still asked as before (not yet checked in Git Bash's own window on Windows, where a person may get the agent's message instead). The README's setup prompt says the same. Checked by running setup in a fresh course folder with no one to answer: before, "⚠ Skipped." and a stop; after, the question, the message for the agent, and a stop; with `--yes`, setup went on to the token pause.
- **Setup starts on a new computer, Mac or Windows (2.26.5, #687).** Setup runs through uv, but `bin/cb-init` called uv before the step that installs it, so on a computer without uv setup failed straight away, and as a bash script it didn't run on Windows. On Windows, step 1 also printed an install command for the instructor to type. Now `bin/cb-init` installs uv first with Astral's official installer when it's missing (into the home folder, no admin), and puts uv's folder on the path so a just-installed uv is found, by setup's own steps too. A new `bin/cb-init.cmd` does the same on Windows (a .cmd file, so PowerShell's script policy can't block it; it runs from PowerShell, Command Prompt and Git Bash). Step 1 runs the official installer on Windows too. When an install fails, both scripts and step 1 tell the agent what to do (step 1 with the installer line, quoting kept), never the instructor. The README's setup prompt names the script for each computer, and the glossary gains **Setup**. Checked on a Mac in a fresh home folder with no uv: uv installed, then setup found it at steps 1 and 2. CI now runs setup on Windows (Command Prompt, PowerShell, Git Bash) and macOS: on runners with no uv, it installed uv, then setup found it.
- **Setup carries on after the token popup, and asks which course the folder is for (2.26.4, #685, #686).** Setup's first run writes the course's `.env` with blank fields and pauses for the Canvas token. The token popup saves it to the token file, but every re-run still said the fields were blank and asked for the popup again: step 3 looked only in `.env`. Now step 3 passes once the token resolves from the token file, and step 8 checks the token from wherever it's saved. Nothing asked for the course ID, so setup failed at the end with "check .env has CANVAS_COURSE_ID". Now the pause message tells the assistant to ask which course the folder is for (from the course's Canvas link) and write `CANVAS_COURSE_ID`, and step 11 says the same instead of failing. Checked by running setup in a fresh folder against a local Canvas (fake data): first run, token saved, re-run passed step 3 and asked for the course, then refreshed the course from Canvas.
- **A run Canvas asks to slow down with a 403 pauses and tries again (2.26.3, #574).** Canvas's request throttle answers `403 Forbidden (Rate Limit Exceeded)` by default, and 429 only where a school turns that on (`app/middleware/request_throttle.rb`). The shared retry helper retried only 429, so a run Canvas asked to slow down stopped on the first such answer. It now treats that 403 like a 429: the same pauses, and a create is sent again (the throttle refuses before Canvas handles it). Still that after the last try, it reaches the tool as a 429, so every tool's "still busy" check (the course guard's included: whether a course is a Blueprint child is then unknown, and a write is refused) reads it as busy, not refused. The accommodation tools' own retry (`_override_recalc_helper`) retries it too. A token Canvas has blocked gets the same answer, so it now waits through the retries before failing. Any other 403 is still a permission refusal, returned as before. Checked on a real school Canvas: a full read-only refresh of a 12-module course met no slow-down answers and no dropped connections, so the field drops reported in #445 weren't reproduced on that run. The 403 retry itself is checked by tests and by reading Canvas's code; not seen on a real course yet.
- **A full refresh from Canvas cleans `course_src/` too (2.26.2, #672).** `canvas_sync.py --pull` already removed the HTML of items gone from Canvas but left their Markdown in `course_src/`, and `--status` said "Everything up to date". Now a full refresh moves each Markdown page an earlier refresh wrote, whose item is no longer in Canvas, to `.canvas/removed/` (same path; moved, not deleted, as the instructor may have edited it), and names them. Markdown in `course_src/` with no item in Canvas that a refresh didn't write (made by hand, or left by an older refresh) is listed and left alone, by the refresh and by `--status`. Checked on a local Canvas course (fake data): a removed page moved aside with its edit kept, a hand-made note listed, `--status` listed it. Not run on a real course yet.
- **A group member's own grade on a shared group grade is refused (2.26.1, #677).** On a group assignment graded as one group, Canvas gives a grade sent for any member to the whole group (in Canvas's code, `grade_student` grades every member unless the assignment grades students individually). `grader_push` used to send a member's own grade from the review sheet as if it went to that student alone, so whichever row went last set the whole group's grade. Now the update stops before anything is sent, names each such member with their group, and says what to do: clear the grade so they get the group's, or switch the assignment to grading students individually and bring the submissions in again from Canvas. The grading knowledge, which said Canvas grades just that one member, is corrected. The update also checks the assignment's group setting in Canvas against the one recorded when the submissions were brought in, and stops if it changed (switched to one grade per group since, every member's row would be sent and the last would set the group's grade). A comments-only run isn't refused, since no grade is sent. Not run on a Canvas course; the behaviour comes from reading Canvas's code. A patch, not a minor: the update that now stops was a bug that quietly regraded the whole group.
- **A grade correction changes the rubric marks too (2.26.0, #668).** Last slice of #583. On an assignment that grades from its Canvas rubric, `grader_correct` reads the new marks from columns of the correction CSV named after the rubric's criteria (a rating name, or points; any points up to the criterion's on a range criterion). A blank cell keeps the mark Canvas holds now, and a blank grade becomes the marks' sum. A grade that isn't their sum stops the run, and so does a new grade with no marks, which shows the sum the marks in Canvas give, so the rubric and the total never disagree after a correction. The preview shows each student's marks before and after. The marks go with the grade, are logged before and after, and are read back from Canvas; marks that didn't land are named (Not done). Moving marks with the same total is a change too (`[MARKS]`, needs `--allow-change`). Mark columns on an assignment that doesn't grade from its rubric are noted, and only the grade changes. Minor version: a correction that used to go through (a grade alone) now stops on those assignments. Checked on a local Canvas course (fake data, its Test Student): marks and grade landed and read back, and a grade alone stopped. Not run on a real course yet.
- **Updating grades in Canvas fills in the rubric (2.25.0, #667).** Third slice of #583. On an assignment that grades from its Canvas rubric, `grader_push` now sends each student's rubric marks (`feedback/_marks.csv`) with the grade, so students see them in the rubric on their submission, and clicking a rating later can't replace the grade with a partly filled rubric's sum. For each criterion it sends the points and the rating (`rubric_assessment[<criterion id>][points]` and `[rating_id]`; points only on a criterion whose points are a range), no per-criterion comments, matched to the Canvas rubric by name. A criterion or rating not named as in Canvas, or a rating worth other points there, stops the run before anything is sent (`rubric_marks_unmatched`). The preview lists each student's marks; after the update they are read back from Canvas together with the grade (Canvas sets the grade from the rubric, so marks that landed partly would change it), and any that aren't the ones sent (Not done) or couldn't be read (Unsure) are named, with exit 2. A held grade sends no marks. **A rubric already filled in Canvas now counts as an existing grade**, so that student is left alone unless regrading; one filled in with no grade (`rubric_filled`) is replaced by `--regrade`, and `grader_fetch_resubmissions` lists it. On a shared group grade Canvas fills the whole group's rubric from the representative's, as it does the grade, so a member's own grade typed in the review sheet goes without marks; graded individually, each member's marks go with their own grade.
- **Grading passes pick a rating per criterion on an assignment graded from its Canvas rubric (2.24.0, #666).** Second slice of #583. On such an assignment Canvas makes the grade the rubric's sum, so grading there is per criterion (holistic grading is unchanged everywhere else). `grader_fetch` says so and records it in `.assignment_meta.json`. Each grading pass also writes its **rubric marks**, `feedback/_pass<N>/_marks.csv` (`key,criterion,rating,points`: one rating per criterion of `RUBRIC.md` for every student). `grader_consensus` checks them against `RUBRIC.md` and combines them into `feedback/_marks.csv` (`key,criterion,rating,points,passes,flagged`): the rating most passes chose, else the middle one by points, flagged when the passes were more than one rating apart. Each student's total becomes the sum of the combined marks (`_grader<N>.csv`, `_consensus.csv` and `_summary.csv` keep their shape), and All comments (`_all_comments.md`) shows one line per criterion under each student's heading. A pass without marks when others have them, or marks that don't fit `RUBRIC.md`, stop consensus. **The default changes for grade updates:** on an assignment that grades from its rubric (and whose `RUBRIC.md` is that rubric), the grade sent is each student's marks' sum. A mark changed in review changes it, and a grade typed in the review sheet that isn't the sum stops the run, as does a student with no marks or marks that don't fit, with a stable reason word (`rubric_marks_differ`, `rubric_marks_missing`, `rubric_marks_invalid`) so another tool can recognise it. `feedback/_marks.csv` is keyed by de-identification code (no names) and readable by the AI, so a mark can be changed in chat (the instructor's choice); changing it after the review was confirmed needs a new review. Consensus never overwrites a mark changed in review (it stops unless `--rebuild-marks`), and `--refresh-marks` updates All comments after a change. A held placeholder grade such as "(held)" stays held. Glossary: **Rubric marks**, **All comments**. Checked on a local Canvas course (fake data) with an assignment graded from a two-criterion rubric: the download said so and recorded it; the real consensus command on three fake passes combined Clarity by majority and Evidence by the middle rating (flagged, the passes 2 ratings apart), and the total became 6, the marks' sum, where the totals alone gave 4. Not run on a real course yet. Marks aren't sent to Canvas yet (#667). Minor version: a default changes.
- **An item tracked twice is updated cleanly again (2.23.3, #673).** One assignment (or discussion, quiz…) in two modules is tracked twice in the course folder. Since 2.21.32 (#646) an update sent the first copy, then left the second alone as "changed in Canvas" because of its own send a moment earlier, and the second copy stayed marked as changed. Now the version read back after a send is recorded for every copy of the same item (same type and Canvas id), as it already was for a page tracked twice, so both edited copies are sent and nothing stays marked. An item changed in Canvas by someone else is still left alone: the version is shared only with a copy that recorded the same version before the send, so a copy sent unchecked (or refused) never vouches for another. Checked on a local Canvas course with no students (fake data), an assignment in two modules with the same close date edited in both copies: the 2.23.2 code sent one copy and left the other as "changed in Canvas" (and `--status` still listed it); this code sent both and `--status` was empty; then, after a colleague's edit in Canvas, both copies were left alone and the colleague's edit kept.
- **A de-identified PDF says "1 page", not "1 pages" (2.23.2, #664).** The header of each de-identified PDF submission (`_Source: PDF (1 page, metadata scrubbed)_`), the note for a PDF with no text and the console line now use the singular for one page. Nothing in the toolkit matches that header line exactly.
- **Grading checks RUBRIC.md against the Canvas rubric before it starts (2.23.1, #665).** First slice of #583 (filling in the Canvas rubric when grades go in). On an assignment that grades from its Canvas rubric, each criterion will get a rating, so `RUBRIC.md` must match the rubric: every Canvas criterion present with its ratings, and no criterion Canvas doesn't have. `grader_fetch` now checks this before downloading any submission and stops on a difference, naming each one (a criterion missing on either side, or one with no ratings) and suggesting bringing the rubric in again with `grader_rubric_fetch.py`; `grader_push` runs the same check before sending. No `RUBRIC.md` yet is a note when downloading, not a stop. `grader_rubric_fetch.py --check` runs the same check on its own and changes nothing (exit 0 matches, 1 no `RUBRIC.md` yet, 2 differences), for a grade run that doesn't start with the download. Assignments that don't grade from their rubric are unchanged, and nothing in Canvas changes. The name rule (shared with the 2.19.3 points check) moved to `_rubric_match.py`. A rating counts only with a number in its Points column. As in the points check, a `RUBRIC.md` that shares no criterion with the Canvas rubric is another output's rubric (a multi-output task) and isn't compared, and a Canvas criterion named Total is left out. Checked on a local Canvas course (fake data) with an assignment graded from a two-criterion rubric: a `RUBRIC.md` with an extra criterion and one criterion's ratings removed stopped the download with both named and nothing downloaded; `--check` named the same two; a fresh copy from Canvas matched, and the download went on.
- **Allow rules are learned one tool at a time, in Claude Code and Codex (2.23.0, #559).** The update offered the recommended allow rules as one bundle of 60-odd tools, all or nothing. Now a toolkit tool that never changes Canvas asks the first times it runs in a course; once the instructor has been asked 3 times there and allowed it each time, the agent is told to ask them once, in plain words, whether this course should remember it. A run counts only when a prompt was shown and the command then ran (a `PermissionRequest` hook notes it, a `PostToolUse` hook counts it; both Claude Code and Codex have them), so runs under an existing rule or auto mode, or a `cat` of the file, never count. On a yes, `allow_learning.py --remember <tool>` adds only that tool's rule to this course folder (`.claude/settings.json`, plus `.codex/rules/canvas-toolbox.rules` when the course uses Codex, read after a restart); in Claude Code the guardian makes that a permission prompt, so the instructor's click is the yes. A no (`--decline`), or no answer, ends the offer for that tool in that course. Tools that change Canvas, the update tools and `sync_grading_protocol` are never offered. Every install and update adds the hooks for Claude Code, and for Codex only where Codex is on the computer or the course has `.codex/` (the instructor approves them once in Codex's `/hooks`). Counts live in the course's `.git/` folder: tool names and numbers only, never committed. The update no longer offers the bundle; `--allow-rules` still adds every rule at once if the instructor asks. Minor version: a new subsystem. Checked: Codex's own rule checker reads a remembered rule as allow for that tool only, and both hook commands, run the way each harness runs them, stayed silent at the prompt and offered on the third allowed run. Not yet run inside a live Claude Code or Codex session.
- **Each Canvas-writing tool declares its own write flags, and the guardian is held to them (2.22.3, #585).** `grade_guardian` asks the instructor before every run that changes Canvas, deciding from a table of each tool's write flags kept by hand apart from the tools, and four flags were once missing from it (#584), so those runs changed Canvas with no prompt. Now each of the 34 Canvas-writing tools declares the flag that turns writing on with `add_write_flag` (new `_write_flag.py`, like `add_update_flag` for `--update`), right where the flag is defined; `export_imscc`, which writes on every run, says so with `WRITES_ON_EVERY_RUN = True`. New tests fail when the guardian's table differs from the tools' declarations, or a tool that declares a write flag isn't in the table. **Any new flag** in one of these tools fails a test until it is either declared or recorded as not a write (`lib/tests/data/canvas_writer_other_flags_585.txt`, today's 249 other flags, frozen), whatever its help says, so a new option can't change Canvas unnoticed; a flag whose help sounds like writing also needs a written reason, and each such reason was checked in the tool's code (every one only shapes a write the declared flag turns on), so no runs were found changing Canvas without a prompt. A test runs every tool-and-flag pair in the guardian's table and checks it really gets a prompt. What no test can catch: a flag recorded as not a write that a later edit makes write on its own. The guardian itself is unchanged: it still reads its own table (fast, no imports, no `pyyaml`), and asks for exactly the same flags as before.
- **An update can tighten a grading area whose `.gitignore` keeps out only the files it lists (2.22.2, #659).** Courses that started from the older selective template ignore named files only (`submissions_raw/`, `.keymap.json`, `feedback/`, …), so any other file put in `grading/` (a roster export, a scratch file with names) could go into git. Since 2.22.1 the update reports this; now it also tells the agent to ask the instructor in plain words, and on a yes (`--tighten-grading`, on `cb_update` or `cb_flatten`) it puts "keep everything out" first in that `.gitignore` and keeps the course's own lines after it, so nothing the course ignored becomes visible. The instructor's own files still go into git at any depth: `RUBRIC.md`, `OUTCOMES.md`, `assignment_spec.md`, `PROCESS.md`, `config.json`, `grading_readme.md`, `GRADING_PROCESS.md`, `answer_keys/README.md` and any `template/` folder, the list the old template says courses commit; files already committed stay committed (git never hides a tracked file). Nothing changes without the instructor's yes. AGENTS.md says to ask, like allow rules. Checked for real on a throwaway course folder with the old template: without the flag the update asked and a stray file in `grading/` was visible to git; with it the stray file was hidden and a `RUBRIC.md` still showed.
- **Every install and toolkit update sets up the grading area (2.22.1, #653).** A course folder had no `grading/` until a separate grading setup step (`cb_init --grading` or `grader_setup --apply`), or until a tool that needed it made it. Now the installer (`cb_init`), the flat-layout install and update (`cb_flatten`, which `cb_update` hands flat folders to) and the nested update (`cb_update`) all make sure the **grading area** exists with its own `.gitignore` (the one grading setup writes: nothing in it goes into git except that file and `FEEDBACK_VOICE.md`), and say so in one line. An existing `grading/.gitignore` is never touched, so nothing is loosened; one that lists files one by one (no `*` line) is reported as such, not called ready; an existing `grading/` without one gets it. No roster or name file is made: the de-id master is still built on first grading use. A second run of `cb_init` now installs the guardian hook too (it was skipped once the slash commands existed); the flat install and both updates already did. `build_deid_master` writes the same file from the same source (`_grading_area.py`). **Known gap:** a flat folder gets the grading area on the update *after* the one that brings this release, because that update still runs the old update code; until then the tools that need it make it. Glossary: **Grading area** (the course's `grading/`; a **Grading folder** is one assignment's, inside it). Checked for real: a fresh flat install from this branch into an empty folder created the grading area; a second run said it was ready, and git showed nothing from it but its `.gitignore`.
- **Posting grades after a review hold keeps the assignment on manual posting (2.22.0, #656).** Posting grades put the posting policy back to what it was before the review hold (usually automatic), so a resubmission graded later showed to the student the moment it was sent, with no chance to review it. **The default changes:** after posting, the assignment now stays on manual posting, so grades sent later are held too. The review hold stays recorded, so the policy from before it can still be put back later (`--after-posting put-back` on a later post, or dropping the hold with `--restore`). `grader_post_policy --release --after-posting put-back` keeps the old behaviour for one run, and a course can make it its default with `CANVAS_AFTER_POSTING=put-back` in `.env` (now in `.env.example`); an explicit flag always wins, and a setting it doesn't recognise is named and treated as staying manual. The preview and the run say which happens; if the assignment was switched to automatic posting in Canvas after the hold, the run says it's left that way, and if the policy can't be read back it says so. The permission prompt for posting grades says what happens to the posting policy afterwards, reading the course's setting. Messages that said "Policy NOT restored" after a failed post now say nothing else changed. Dropping the hold (`--restore`) and a run that sent nothing (#604) still put the policy back. Minor version: a default changes (the old behaviour stays one flag or setting away). Glossary: **Post grades**.
- **A regrade doesn't flag the toolkit's own earlier comment as someone else's (2.21.36, #651).** Before a grade update sends comments, it warns about recent comments on the submission from someone other than the student, and asks to acknowledge them. On a regrade that list included the toolkit's own comment on the earlier attempt (kept since 2.21.35), so every regrade asked about a "collision" with the toolkit's own words. Now, on a regrade, a staff comment ending with one of the disclosure tags the toolkit sends is left out; any other staff comment, such as one typed by hand in SpeedGrader (or one with an older tag format), is still flagged, and other runs are unchanged.
- **A regrade keeps the comment on the earlier attempt (2.21.35, #654).** A regrade runs only on a resubmission, and it deleted the toolkit's earlier comment for that student before sending the new one, so the feedback on attempt 1 disappeared from the student's view. Now a comment is replaced only when it's on the same attempt the new one goes on, for example a comments-only update sent again; the comment on an earlier attempt stays, and the run says so per student. Canvas records a comment's attempt only for some ways of commenting: comments the toolkit sends through the API come back with none, even on attempt 2 (seen on a local Canvas), so then the comment's time decides: one made before the current attempt was turned in belongs to an earlier attempt. If the comments can't be read from Canvas, or a comment's attempt can't be told, nothing is deleted: a second comment is better than a lost one. From now on each comment a grade update sends names the attempt it's on (not a group comment, whose members can be on different attempts), so Canvas records it. Grade corrections follow the same rule for their own earlier note: one on an earlier attempt is kept. Glossary: **Replace a comment** says it's for the same attempt. Checked on a local Canvas course (fake data): each comment the toolkit had sent was placed on its own attempt by this rule.
- **The guard asks instead of letting a run through when its own check fails (2.21.33, #648).** `grade_guardian` said it "fails open on any internal error": an error in its block check or its prompt check made the hook exit 1, which Claude Code treats as a non-blocking error, so the step ran with no prompt and no block. A bug in a pattern or a sentence could have let an update of Canvas through unasked. Now such an error becomes a permission prompt: "Something went wrong while I was checking this step, so I'm asking instead. Allow only if you know what this step does; Deny changes nothing." The session still isn't bricked (Allow works), input that isn't a tool call (unreadable, or not a JSON object) still passes, now without a crash (there's no step to describe), and the turn rule is unchanged. Checked with a deliberately broken copy of the guard run the way Claude Code runs it: before, exit 1 and no prompt; after, a prompt.
- **An update of Canvas leaves alone items changed in Canvas since the last refresh (2.21.32, #646).** `canvas_sync --update` sent every item changed in the course folder without looking at Canvas, so an edit made in Canvas (by the instructor, a colleague or another tool) was overwritten without warning whenever the course folder's copy of that item was edited before a refresh. Now a refresh records each item's version as Canvas holds it, and an update reads Canvas first. An item **Changed in Canvas** is Not tried, with the reason in plain words and how to go on: refresh that one item (`--pull <file>`, which now also works for the syllabus, the home page, Classic Quizzes and New Quizzes) and make the change again, or `--overwrite <file>` to replace Canvas's version, only on the instructor's say-so for that file; an `--overwrite` that matches nothing is reported. An item Canvas can't be read for is Not tried either; one Canvas says doesn't exist gets the rebind hint. After each send Canvas answered (refused ones too, since part of a quiz may have landed), the item is read back, so Canvas tidying the HTML or a date isn't mistaken for an edit; a page tracked twice shares its new version. Covers pages, assignments, discussions, Classic Quizzes, New Quizzes (their questions only when question writes are on), the home page and the syllabus. An item with no recorded version (a course folder refreshed before this release, a rebind to another course, or a read-back that failed) is sent unchecked, as before, and the run says how many; it's checked from then on. The permission prompt for an update says items changed in Canvas are left alone, or names the files `--overwrite` replaces. Glossary: **Changed in Canvas**; **Not tried** also covers an item a check left alone. Checked on a local Canvas course (fake data): a page and the syllabus edited in both places were left alone and kept their Canvas edits, a page edited only in the course folder was sent (and sent again after a second edit, with no false alarm), an assignment edited only in Canvas was untouched, and `--overwrite` replaced the named page.
- **The scheduled peer-review skill says where the setup helper gets the token (docs).** It said `github_actions_setup.py` reads the token and Canvas address from `.env`. Since 2.1.3 (#407) a blank value there is filled from the token file, and since 2.18.0 the token file is where the token usually lives. The skill now says so, and that the course ID comes from `.env` only.
- **Tools say "Unsure", not "UNSURE" (2.21.31, #609).** A change that may have landed and couldn't be confirmed is **Unsure** (glossary: Changing Canvas). Eight tools printed it in capitals (`canvas_sync`, `blueprint_sync`, `grader_quiz_mirror`, `grading_scheme_setup`, `peer_review_setup`, `student_quiz_time_extension`, `student_late_accommodation`, `submit_on_behalf`), while the skills now say Unsure. They now print "Unsure" too, and the retired-words guard stops "UNSURE" coming back in tool strings as well as in the skills.
- **The retired-words guard reads the skills too (docs, #609).** `test_retired_glossary_words.py` now scans each `skills/*/SKILL.md`'s prose (code spans and blocks are commands and flags, left out) for the retired words the tools are held to, plus words the skills used that tool messages don't: dry run, UNSURE, value-only, challenge (for an assignment), tier and operator-facing scaffolding, each on a glossary Avoid list. Today's uses are an allowlist per skill that each rename lowers, one skill per PR. The `improve` skill is the first: "Zone-1" is now "AI-readable" (its one "push" is the kanban principle Pull, don't push, and stays). The `accommodations` skill is next: "local only", "preview", "Unsure", "time extension", a visibly fake name, and the rule that outside Claude Code a plain yes in chat is the confirmation (2.20.1). The `audit` skill: "after updating Canvas" for after a push, "local only", and "updating Course Sections from the Blueprint". The `ferpa-deid` skill: "AI-readable" and "local only" for Zone 1 and Zone 2. The `scheduled-peer-review` skill: "course folder" (or its GitHub repository) for course repository, and "preview" for dry run. The `voicing` skill: "student-facing text" for Zone 2-adjacent, "delivery details" for operator-facing scaffolding, "course folder", and "letter grade" for tier. The `course-build` skill: "update Canvas" and "refresh from Canvas" for push and pull, "Course Section", the Master as a preserved second copy (the course folder stays the source of truth), "preview", "Unsure"; and three rules it never stated: what the course check refuses (an unpublished course with students goes ahead with a note, a Blueprint child is refused), that `module_settings_sync`'s `--yes` never skips the course check, and that new items are created unpublished and matched by title. The `grading` skill: "update grades in Canvas" for push, "confirm the review" for attest, "permission prompt" for pop-up, "grades only" for value-only, "preview", "local only", "sent" for a comment, "post grades" for release, "letter grade" and "assignment"; and three rules it never stated: outside Claude Code a plain yes in chat is the confirmation (2.20.1), shortened flags are refused (2.13.0), and what `--force` does (2.10.1). Its one remaining "push" is in the phrases instructors say that should load it. AGENTS.md too: "update Canvas" and "refresh from Canvas" for push and pull, "preview first" for dry run first, a `!` line "lets an instructor-authored file through" (not "exempts"), and "the git push check" for the pre-push hook. The rest of AGENTS.md's "push" is git (a git push, force-pushes, push protection) or the principle Pull Don't Push.
- **The other grading tools, rubrics, peer review and the sandbox course's test items say what changes and when students see it (2.21.27, #610).** The standing column, your own comments and sending reviewed comments say students see them right away unless the assignment holds grades until you post them, and that students whose grades were already posted see them right away either way (or right away, when the run posts grades). Re-sending stuck grades says grades stay the same except that a late submission may have its late deduction taken again (#627 fixes that in the tool); clearing quizzes left waiting on a question worth no points says scores normally don't change and any that do are reported; Classic copies of New Quizzes are created unpublished (a rebuild first deletes quizzes with the same titles); a grading scheme says when grades show in it, including when it becomes the course's scheme; a rubric copy without one criterion and peer-review pairing (in the course its schedule names, inside its window) say what students see; the sandbox course's test items say only the sandbox course changes, unless the run is aimed at another course. The rubric recommender and quiz questions keep the plain prompt. Also fixed: sending reviewed comments was taken for a grade update (its name starts the same way), so its prompt said "Send grades and comments … hidden until you post them", untrue for a tool that sends comments only and doesn't hold them. It now gets its own sentence and still asks, and it's still refused in the same turn as confirming the review. Glossary: **Sandbox course**.
- **Course-content tools say what changes in the course, and when students see it (2.21.26, #610).** The prompts for updating the course from the course folder, uploading a file, setting to-do dates, updating the Blueprint from the Master, creating, placing or publishing an item, rebuilding the home page, changing module prerequisites and requirements, deleting duplicates, adding outcomes from the catalog, and exporting the course now open with one plain sentence about the course and say when students see it. For example: "Update the Blueprint course from the Master course. Students in the Course Sections see it only after the Course Sections are updated from the Blueprint." Runs whose effect isn't certain from the command (relinking or migrating, a new-course deploy, quiz questions, the orphan-page cleanup, the one-off mirror) keep the plain prompt. A run that may write to a course other than the folder's (a course id set on the command, a flag choosing the course, or the home page's own schedule file) says "the course it's aimed at" instead of naming the folder's course; module settings name the Master course, or the course given. A chained command lists every change it makes. Deleting duplicates says a duplicate assignment's submissions and grades go with it, and an upload says a file with the same name is replaced.
- **Every other tool that changes Canvas gets a plain permission prompt, and accommodations say what changes for the student (2.21.25, #610).** After the grading prompts (2.21.24), the prompt for every other Canvas-writing tool still said "This changes Canvas (<tool> <flag>)" with an issue number. Now it names the course from the mirror and no tool, flag or issue number: "This changes ABC 101 in Canvas. Students may see it right away. Allow only if you've been told what it will change and want it now; Deny changes nothing." The accommodation tools say what changes for one student (never named; the student's id isn't repeated) and when they see it, built from the flags the run uses: a time extension on timed quizzes, more attempts, more minutes on a started quiz or an unlocked quiz (it applies the next time they open the quiz); letting a student submit late, on one assignment or all; rescheduling their available from, due and until dates N days later or earlier; taking away late grace or rescheduled dates; excusing the chosen assignments, or taking back all of their excused assignments; submitting work on their behalf (and saying so when a comment they'll see goes with it); and applying the accommodation letters in a file for each student it lists. Shortened flags are read the way the tools take them (`--und` is `--undo`), so the sentence matches what the run does. A broken or unexpected mirror file never costs the prompt: the names fall back to "assignment <id>" and "this course". Other tool families get their own sentence next, one at a time.
- **Grading permission prompts say what will change in plain words, and never come back to back (2.21.24, #610).** The prompts before confirming a review, sending grades, correcting grades, holding grades, dropping the hold and posting grades were fixed paragraphs that named no course or assignment, didn't say when students would see anything, and carried internal labels (rule numbers, issue numbers, file paths, tool names). When reviewing before sending, the confirm and the send could come one right after the other, get clicked through, and the grades were live before anyone read them. Now each grading prompt opens with one sentence about the course, for example "Send grades and comments to 'Lab 3' in ABC 101. They are hidden until you post them. Note: students whose grades were already posted will see theirs right away.", then one line on what each button does. The assignment title and the course code come from the course folder's mirror (never from Canvas); an assignment that isn't mirrored is "assignment <id>", a mirror of another course isn't used, and a command aimed at another course names it ("course 555", "Course Section S1"). And `grade_guardian` reads the conversation: a confirm in the same turn the review was shown, a send in the same turn as the confirm, or a grade correction in the same turn as its preview is refused with "Read the comments first, then tell me when you're ready.", even when chained in one command, ("the changes" for a correction). Each step needs its own message from the instructor. A conversation it can't read, or an error in this check, never blocks; the prompt still asks. Glossary: **Turn**; **Permission prompt** says the prompt is in plain words and two never come in one turn. The grading skill says to show the review, then wait. The prompt for every other tool that changes Canvas is next, one tool family at a time. Checked on a real course folder's mirror: the prompts named the assignment and the course code.
- **The grading tools say "sent" for comments, so "post" only means making grades visible (2.21.22, #607).** `grader_push` printed "Posted N/M comments" and "comment posted" while its `--post` flag means posting grades, so "posted 3 comments" could read as "students can see them". Now the grading tools (`grader_push`, `grader_push_comments`, `grader_letter_comments`, `grader_correct`, `grader_standing`, `grader_post_policy`) say a comment is **sent**, and say **post grades** where they said "release". Flags are unchanged (`--post`, `--release`, `--publish-now`). The grading log's lines are unchanged, since the tools read them back. `test_retired_glossary_words.py` now also stops "release" (for posting grades) and "post" for a comment from coming back. The other uses it found are allowlisted with their reason: a Rust build folder, a feature name, a GitHub comment, and `grade_guardian`'s checkpoint, whose prompt text is #610. Glossary: **Comment** says a comment is sent and lists "post (a comment)" under Avoid.

### Added
- **Your own past comments, names removed, for drafting a voicing profile (2.21.34, #591).** A voicing profile is best drafted from how the instructor actually writes, and nothing gathered those comments. New `grader_voice_samples.py`, read-only in Canvas. `--find` lists the instructor's Course Sections with this course's code, current or concluded (id, term), reading their course list only; Master, Blueprint and sandbox courses aren't listed. `--course-ids` (at most 3) then reads only those courses, and only comments the instructor wrote: not a TA's, not a student's. A course is read only if it has this course's code, is a Course Section, and the instructor taught it; any other is skipped and says why. Every comment carrying a disclosure tag, current or older, is left out, so a profile never learns from AI-drafted words, as are drafts never sent. Every name is removed, the instructor's own too, against each course's roster (every role and enrollment state, held in memory only). If a name survives, nothing is saved. The result, `grading/voice_samples.json`, holds comment text grouped by course id then assignment: no student codes, scores or dates. The run prints course ids and counts only. Because removing names doesn't remove every detail that could identify a student, the tool refuses an output path git would commit (or that it can't check with git). It adds the file to `grading/.gitignore` when the selective template doesn't already cover it (the template now does), and makes the grading folder with its own `.gitignore` when there isn't one. AGENTS.md: reading another Course Section of the same course is allowed for a read-only tool that names each course, reads only after the instructor chooses, and refuses another course code itself. The voicing skill says how to draft from the samples into the two layers. Glossary: **Voice samples**; **Voicing profile** now names its two layers. Checked on a local Canvas (fake data): 10 of the instructor's comments, 9 left out for their disclosure tag, 1 kept with names removed; a course the user didn't teach was skipped; a path git would commit was refused; the finder listed a course past its end date and a concluded one. Not yet run on a real course.
- **The glossary settles the words for updating grades in Canvas and for every change to Canvas (docs, #596, #603).** New section *Changing Canvas*: Preview, Course check, Write flag, Permission prompt, No answer, Busy, Refused, Read back, Done, Not done, Unsure, Not tried. New grading words: Held grade, Review hold, Post grades, Drop the hold, Grade kept back, Lower a grade, Grading log, Feedback file, Grades only, Comments only, Already graded, Replace a comment, Take back a comment, AI-drafted, Review, Review before sending, Confirm the review, Review sheet. Also new: Comment, Inactive enrollment, Toolkit update, Git push check, Reschedule and Letter grade. **Posted** is corrected: a submission already posted stays posted, so a manual posting policy doesn't hide a later grade or comment on it. That was checked on a local Canvas and is lesson L51.
- **Opt-in update pings count computers and versions, anonymously (2.21.0, #571).** Nothing reported back on updates, so nobody knew how many computers used the toolkit or which versions were still out there (a course folder on 1.7.10 turned up only by hand). Now the first update asks, through the agent and in plain words, whether to let the maintainer know anonymously; the answer covers every course folder on the computer and is kept in `~/.canvas/update_pings.json` (owner-only). No answer means no. Only on a yes is a random computer ID made, and each update that changes a course folder's toolkit version then sends one update ping with exactly five fields: the old and new version, Mac/Windows/Linux, flat or nested, and that ID. Never names, emails, course IDs, Canvas addresses, folder paths or anything about students. A no deletes the ID. `cb_update_pings.py --yes / --no / --status` records or shows the answer. The ping goes to its own small worker (separate from bug reports), which refuses any other field, stores the date but no time, and keeps no IP address (its request logs are off). A ping never stops an update: it's best-effort with a short network timeout and is retried next time. The last version seen is kept in each course folder's `.git/`, so a ping goes out however the folder was updated and only when the version changed. `CB_UPDATE_PINGS_OFF=1` turns pings off for a whole computer, whatever the answer; the test suite always runs with it set. A flat-layout folder is first asked on the update *after* it reaches 2.21.0, because the update that brings 2.21.0 still runs the old update code (the nested layout already re-runs the new code, so it's asked at once). Checked for real: an actual update in a throwaway nested course folder, with a throwaway yes, sent two pings that were read back from the database (unknown → 0.0.1, then 0.0.1 → 0.0.2, mac, nested), and a third run with no version change sent nothing. The README says what the toolkit sends. Glossary: **Update ping**, **Computer ID**.
- **Publish an item the toolkit made, once you've checked it (2.21.15).** `canvas_shell_create` makes items unpublished on purpose, and nothing in the toolkit could publish one item without a full course sync. `--publish <kind> --title "…"` publishes one existing quiz, assignment, page or discussion, matched by exact title. It's a preview unless given `--apply`, and goes through the course check and a permission prompt. If two items share the title, it stops and lists them. It reads Canvas back before reporting **Done**; after **no answer** it reports **Not done** or **Unsure**, never sending the change twice, and a **refusal** is Not done. Modules aren't offered: publishing a module through Canvas also publishes every item in it. The write is form-encoded (P-LL1). Checked on a local Canvas, where one of each kind was published and then read as a fake student, and on a sandbox assignment.

### Fixed
- **An update doesn't send a page an older build stripped (2.41.5, closes #856).** A build before 2.41.4 rebuilt every page from its course text, dropping its page frame and markup the course text can't hold (link targets, inline colours), and those pages waited to be sent. An update already reads each page from Canvas to check for changes made there (#646). A page is now judged by two exact tests, never by comparing HTML: its local copy is exactly a build of its course text (nobody edited the HTML), and Canvas's page gives that same course text (nobody edited the course text). Then it's **Nothing to change** (new glossary term): not sent, and Canvas's page is put back in the course folder, so the update reminder stops asking. When only the course text was edited, the page is sent inside Canvas's page frame. Anything else is sent as it is: a hand edit to the HTML (a stylesheet left out on purpose, say), a page from a 2.41.4 build, `--overwrite <file>`, and a page with no recorded Canvas version (refreshed before #646). This replaces 2.41.4's advice to check waiting pages by hand, which What's new no longer gives. The update reminder still counts these pages before the update, since telling them apart needs Canvas's page; the update then says plainly what it did. A Blueprint update reads the Master's local pages without this check; update the Master course first (#864).
- **A build rebuilds only pages whose Markdown was edited, and keeps what Canvas holds around a page's text (2.41.4, #856).** `canvas_sync.py --build` rebuilt every page from its Markdown copy, which can't hold the stylesheet link Canvas pages can start with (an institution's global stylesheet) or a `<div>` wrapping the whole page (a theme's classes). So after a build every page looked changed, and the update reminder asked to send them all (74 pages in the report), which would have stripped the stylesheet and wrapper from each. A build now leaves a page alone when its Markdown wasn't edited: a refresh records the Markdown it wrote (`markdown_hash`), and for a page refreshed before this, the Markdown is compared with what a refresh would write from the page now. A page whose Markdown was edited is built inside its **page frame** (new glossary term): the stylesheet link, `<style>`/`<meta>` and comments at the top, and the `<div>`s wrapping the whole page, nested ones included, with the page's trailing space kept. A page whose HTML file is missing is built again, and a build in a folder never refreshed doesn't write `.canvas/index.json`. Refreshing one page (`--pull <file>`) now refreshes its course text too and records it, as a full refresh does, so a build can't put the old text back over Canvas's version. A folder that already ran a build on an earlier version may still hold pages waiting to be sent that only lost their frame; What's new says to check them and refresh just those pages. Making an update keep the frame of such a page is the follow-up that closes #856.
- **A commit message or PR description that names the automatic-mode switch isn't a switch write (2.41.3, #860).** `grade_guardian`'s switch guard (#783, #817) refused any command naming `automatic_mode.py` that it couldn't read as a plain read, so a PR description or commit message summarising the rules was refused, in Claude Code and in Codex (`automatic_codex.py` calls the same check). Text that is only written down now passes, by the same strict test a named grading step uses (#779): the whole command is git commit/tag/notes or gh pr/issue create/edit/comment/review, with nothing the shell runs. A command chained after it, a substitution, an unquoted heredoc with `$(...)`, a pipe, a redirect, `git -c` aliases, `gh alias` and a heredoc written to a file are all still refused. Found in review and fixed in the same test, which also guards the grading checkpoint (#779): a word starting with `#` before the heredoc is a shell comment, so there was no heredoc and the lines after the first ran as commands; such a command is no longer read as text. Only git and gh text counts: `echo` or `cat` naming the switch is still stopped.
- **The resubmission check never reads a failed Canvas read as "nothing to grade" (2.41.2, #855).** `grader_fetch_resubmissions.py` read the Canvas address raw, so an address saved without `https://` failed every read, and it then printed "No assignments found with needs_grading_count > 0", which an AI passes on as nothing to grade. It now adds `https://` as the other tools do, loads the token file and the course's `.env` like them (it read only the shell's environment), reads every page of assignments and submissions (it read only the first 100, so a larger course was cut short without a word), and on any failed read stops with exit 2 and "Couldn't read the course from Canvas, so this did NOT check what needs grading". It no longer assumes one school's Canvas address when none is set.
- **A flat course folder no longer gets the rules for changing the toolkit itself (2.30.13, #789).** The nested layout's copy of AGENTS.md has left out the toolkit-only sections since #704; the flat layout copied the whole file, so its AI was also told how maintainers grill, spec, version and release. The flat copy and the merge check now use the same course copy as nested, and an unmatched toolkit-only marker leaves the course's rules alone. The two maintainer-only docs (the AI coding loop and trunk-based development) are no longer copied into course folders; a test fails if a new file in `knowledge/` is neither shipped nor named maintainer-only. On its next toolkit update, a flat course folder's AGENTS.md goes through the usual merge once.
- **A page made by the toolkit is remembered for adding to a module (2.30.5, #763).** `canvas_api_tool` looked for a new page's Canvas id as `id`, but Canvas sends a page's id as `page_id`, so a new page's address was never remembered (and the page id it reported was always empty). Adding a page to a module looked for the module item's id under a name it had already renamed, so it never reported which module item it made. Both now work: the page id is read from `page_id` and still reported as `canvas_id`. Found by new tests for ten tools that had none.
- **A grade correction on a late submission is checked against the grade as entered (2.21.30, #630).** `grader_correct` compared what it sent with the score after the late deduction. On a late submission, sending 8 shows as 4 under a 10%-a-day policy, so the read-back reported a MISMATCH and the run exited non-zero, though Canvas held exactly 8 as entered; and its plan showed the change from the deducted score. Now a number is held against the score as entered, and a letter against the grade as entered (L43), as `grader_push` does since #605. Checked on a local Canvas with a 10%-a-day late policy: correcting a late Test Student's 8 to 9 showed "8.0 -> 9", reported "Verified 1/1 against Canvas", and Canvas showed 5 (9 less the 4-point deduction).
- **Fixing a grade stuck at "submitted" never changes the grade (2.21.29, #627).** `grader_audit_workflow --fix` and `grader_push --auto-fix-workflow` send a submission's grade again so Canvas marks it graded. They sent the grade shown, which for a late submission is the score after the late deduction; Canvas applies the late policy to the grade it receives, so the student lost the deduction twice (L43). Now the score as entered is sent (never the letter, which Canvas would store as the scheme's score). Before sending, `grader_audit_workflow` works out the grade the course's current late policy gives the latest attempt, as `grader_quiz_clear_pending` does, and leaves the student alone, saying why, when that isn't the grade shown now (the policy changed since grading, or the resubmission is later) or can't be worked out. After sending, it reads the score back and reports a change as Not done. `grader_push --auto-fix-workflow` fixes only on-time submissions and points late ones to that check. The permission prompt says students see no change, and that one the current late policy would change is left alone. Checked on a local Canvas with a 10%-a-day late policy: a 10-point assignment due 3 days earlier, graded 8 for the Test Student (shown as 4 after a 4-point deduction), then resubmitted so it was stuck at "submitted"; the fix marked it graded and it still showed 4, with 8 entered.
- **Pairing students for peer review and setting up a peer-review assignment ask first (2.21.28, #628).** `peer_review_assign --apply` (which makes each group's members peer reviewers of their groupmates) and `peer_review_setup --apply` (which creates an unpublished peer-review assignment with a peer rubric) change Canvas, but neither was declared in an agent package, so Claude Code ran them without a permission prompt. Only `peer_review_schedule`, which calls the pairing tool, asked. Now both are declared (`approval: always`) and listed with the tools that change Canvas, and each asks in plain words (#610): pairing says students see their peer reviews to do once the assignment is published, and setup says students can't see the new assignment until it's published. An update that brings this lists them as new tools that change Canvas.
- **The posting policy, comment authors and the stuck-grade check survive a dropped connection (2.21.23, #616, #445).** Since #605 every Canvas call `grader_push` makes itself retries through a dropped connection, but three helpers it calls still sent each call once: `grader_post_policy` (reading and switching the posting policy, posting grades, and its counts), `grader_deidentify_comments` (the comment authors' roles for the collision check) and `grader_audit_workflow` (the stuck-grade check after an update, #226). Now their calls go through the shared retry rules (`_canvas_retry`). Switching the posting policy and posting grades are retried even after a lost reply, because doing either again changes nothing. The switch is now read back even when it didn't get a clean answer: one that landed before every reply was lost counts as done and is recorded, so the review hold can still be dropped (before, it could be left on manual posting with no record). Sending the same grade again with no comment (the stuck-grade fix) is retried the same way, and one Canvas never answers is reported as Not done instead of crashing. A refusal isn't retried. `grader_deidentify_comments` runs without a permission prompt, so its wrapper can only read (GET); the allow-rules test records it as checked.
- **One stop rule for every tool that changes Canvas (2.21.21, #606).** Tools stopped in two different situations when Canvas stopped answering: most after 3 calls in a row with no answer, `blueprint_sync` after 3 since the last change went through. Now there's one rule, stated once in the course-build skill: a run stops after 3 calls in a row get no answer or are still busy after their retries. A refusal is an answer: it never counts toward the stop, and a change Canvas answers, done or refused, starts the count again (as `grader_push` does since #605). A read that answers doesn't start it again, since a local Canvas was seen taking reads but no changes. For `blueprint_sync` the visible change is that a refused change now starts the count again, and its stop message says "Canvas didn't answer 3 times in a row". Checked with a test where two of six pages are refused and the rest get no answer: all six are tried (with the old rule the run stopped after four).
- **`grader_push --post` says when it didn't post grades (2.21.20, #618).** With `--post`, when Canvas didn't answer the posting-policy read after an update, `grader_push` said it couldn't tell whether students could see the grades, but not that it hadn't posted them; and a post Canvas didn't do was only a warning. Both exited 0. Now it uses the same step as `grader_standing` and `grader_correct` (#613): it says plainly that the grades weren't posted, that the ones that went through are updated, and to post them in the Gradebook, and the run exits non-zero. A post that worked says "posted grades" (it said "Released grades to students"). Without `--post`, nothing changes. Checked with tests of the step after an update: unreadable policy, a post Canvas didn't do, a post that worked, automatic posting, the run without `--post`, and already-posted grades not called held.
- **Posting grades after a standing or correction update says when it couldn't check (2.21.19, #613).** With `--post`, `grader_standing` and `grader_correct` post grades only when the assignment posts manually. When Canvas didn't answer the posting-policy read, they treated it like automatic posting: they skipped posting and said nothing, so the instructor could believe students saw grades they couldn't. Now the run says in plain words that it couldn't read the posting policy, so grades weren't posted, that the grades were updated, and to check the assignment in the Gradebook. It exits non-zero (#580's rule: a failed read is never a "no"). When Canvas doesn't post them (the posting step itself goes wrong), the run now says so and exits non-zero too, instead of exiting 0 with the grades still held. Otherwise nothing changes, except that the message says "posted grades" instead of "released" (glossary). Both tools share one helper, `post_after_update`. Checked with tests that run each tool whole, with the posting-policy read stubbed as unreadable, manual and automatic, and with posting not done.
- **Updating grades in Canvas survives a dropped connection (2.21.18, #605, #445).** `grader_push` sent every Canvas call once: a dropped connection in the update loop crashed the run with no summary, a server error was reported as not sent though it may have landed, and a comment whose reply was lost was never written to the grading log, so it couldn't be taken back and a re-run could send it twice. Now every Canvas call `grader_push` makes itself (its reads, comment deletions, posting grades, and the one-off Test Student write) goes through the shared retry rules (`_canvas_retry`); the calls it makes through `grader_post_policy`, `grader_deidentify_comments` and `grader_audit_workflow` are #616. A grade-and-comment write is never sent again, since a comment sent twice is added twice (L50): after no answer or a server error, the student's submission is read back after 5 and 20 seconds, and the write counts as done ("confirmed by reading it back") only if Canvas holds the grade as entered (before any late deduction, L43) and one more copy of this comment than before. A confirmed comment goes into the grading log, so it can be taken back. Otherwise it's Unsure, and the run says to check SpeedGrader before running it again. Busy after the retries, or a connection never made, is Not done. A refusal still stops the run at once (P-003). The run also stops after 3 calls in a row with no answer or busy; a refusal, a server error Canvas did answer with, or a write confirmed by reading it back starts that count again, as in the accommodation tools. Rows left are Not tried. A comment is never confirmed by counting copies when the run couldn't read the comments before, when the student wasn't in that read, or on a shared-grade group comment (which lands on every member): those are Unsure. A grade the toolkit can't classify is never confirmed. Taking back a comment counts "not found" as already gone (a delete that landed before its reply was lost), and a delete Canvas never answers is Not done instead of a crash. It ends with Done, Not done, Unsure and Not tried lists, and exits non-zero when anything wasn't done. Comments sent by user id (`--roster-csv`) follow the same rules. `grade_guardian` now also recognises a write that passes the method as a word (`_req("PUT", …)`, `_cr.request("PUT", …)`, `requests.request("POST", …)`), so a hand-written script copying `grader_push`'s new write shape is still stopped; the safety test that every sanctioned writer's write shape is caught found the gap. Checked on a local Canvas through a proxy, with a course holding only its Test Student: with the reply to a comment cut after Canvas added it, the run reported it confirmed by reading it back, Canvas showed exactly one new comment, and the grading log recorded its id; with the write dropped before Canvas saw it, the run reported it Unsure, sent nothing again, and Canvas showed no new comment.
- **A grade update names each student who will see it at once (2.21.17, #603).** Canvas posts per submission: once a submission is posted, a new grade or comment on it shows to the student at once, even on a review hold or under manual posting (L51). So a regrade over a grade the student had seen, or over a placeholder 0 posted weeks earlier, reached students straight away, while the run said grades would stay hidden until posted and the status counted none of them. Now, under the review hold (`grader_push`) or manual posting (`grader_correct`, `grader_push_comments`), each run reads which target submissions are already posted and names them, by key or user id, in the preview and again after sending. It still sends to them, since the review is done before sending. `grader_push` leaves those grades out of its "entered but not posted" count, its comments by user id get the same check, and a submissions read that fails there says it couldn't tell. The review hold's messages now say "except on submissions already posted", and `grader_post_policy`'s status counts submissions already posted, whatever their grading state. Hiding those submissions first is not part of this change. Checked on a local Canvas with a course holding only its Test Student: graded 1 under automatic posting (posted), then put on a review hold; the status counted 1 already posted; a `grader_correct` regrade to 3 with a comment, a `grader_push` comment by user id and a `grader_push_comments` staged comment each named the student before and after sending, and reading as the student showed each change at once with `posted_at` unchanged.
- **A grade update that sends nothing leaves the posting policy as it found it (2.21.16, #604, #596).** `grader_push --update` puts the assignment on a review hold (switches it from automatic to manual posting) before it checks the rows. When the checks then stopped every row (a refused regrade, a review-gate stop, a crash), the review hold stayed, and the instructor had to put the policy back by hand. Now a run that sent no grade or comment drops the review hold it made and says so. A grade or comment counts as sent once its write has gone out, unless Canvas refused it: no answer or a server error means it may have landed, so the review hold stays (hidden is the safe side). Deleting comments (taking back or replacing one) shows students nothing new, so it doesn't count. Only a switch this run made is dropped, judged by whether this run switched the assignment, not by a record left from an earlier run; an assignment that was already on manual posting is left alone. If switching back fails, the run says so and keeps the record, so dropping the hold (`grader_post_policy --restore --apply`) still works. Also: after an update, a posting policy Canvas didn't answer for was read as automatic, so the note that grades are entered but not posted was silently skipped. Now a policy that can't be read is reported as such: the run says it couldn't tell whether students can see the grades (#580's rule). Checked on a local Canvas with a course holding only its Test Student: a run whose only comment Canvas refused switched the assignment to manual posting and back to automatic; a run that sent a comment to the Test Student kept it on manual; a refused run after that left the earlier review hold in place.
- **Regrading works on assignments graded with a grading scheme or letters (2.21.14, #588, #596).** Before `grader_push --regrade` updates a grade, it checks that the new grade doesn't lower the one in Canvas (unless `--allow-lower`). It compared the grade Canvas shows with the new points, but on an assignment graded with a named grading scheme Canvas shows the tier ("Building") and on a letter-grade assignment the letter ("Solid", "B"), with the points kept separately. The check couldn't compare a tier with points, so it refused every row and the regrade updated nothing (one instructor finished with `grader_correct`; another was stopped with the assignment already switched to manual posting). Now, when the grade in Canvas is a tier or a letter and the new grade is points, it compares the points in Canvas with the new points: raising or keeping them goes ahead, lowering them is still refused without `--allow-lower`, and the run's output shows both ("Insufficient (2 pts) → 3.5"). The points compared are the ones entered before any late deduction (`entered_score`), since a new grade is points before the deduction too; comparing the deducted score would let a late resubmission's grade drop without `--allow-lower` (L43). A new percent ("90%"), a new tier name, complete/incomplete, or a grade with no points in Canvas is still refused for manual review, as before. Checked on a local Canvas with a 4-point assignment using a five-tier scheme: after first grades of 2 and 3 points and a resubmission from each fake student, Canvas returned the tiers ("Insufficient", "Solid") as the grade with the points as `score` and `entered_score`. A regrade to 3.5 and 1 with the previous version refused both as unclassifiable and changed nothing; with this version the first went to 3.5 ("Strong") and the drop to 1 was refused, read back in Canvas, and the grading log still records the regraded row.
- **Confirming a review finds the comments whatever the grading folder is called (2.21.13, #589, #596).** `grader_push` looks for the per-student comment files by a prefix it took from the grading folder's name, uppercased. Comment files are named by their keys, so a folder like `S5_fa26` (prefix `S5-FA26`) holding `S5-…` files, or `m4-exec-summary` holding keys made with a short prefix like `M4E-`, matched none of them. The run was then treated as value-only (grades with no comments), with no warning: confirming the review covered the grades alone, the check that consensus grading ran was skipped, and later edits to a comment didn't ask for the review again, while the comments were still sent from the review sheet. Now, when no comment file matches, it uses the one prefix the comment files share and says so. If they have more than one, or a `--prefix` given matches none, it stops before anything is marked or changed in Canvas (before the assignment is switched to manual posting) and names the prefixes it found. A run with no comment files is value-only, as before, and a file such as `all-comments.md` isn't taken for a comment file. Checked on the 35 grading folders in real course folders on the maintainer's computer (file names only, which are keys): the old prefix found comment files in 4 and missed them in 15. Now 14 of those find them (the reported `S5_fa26` among them), one with two sets of comments (`FPR-` and `FR-`) stops and names both, and the 20 others are unchanged.
- **The git push check lets you stop tracking a local-only file (2.21.12, #587).** The FERPA check that runs before `git push` refused a git push whose only change to local-only files was removing them from tracking (`git rm --cached` plus an ignore rule), because it listed deleted paths along with added and changed ones. The safe fix then had no way through but `--no-verify`, which skips the check entirely. A plain deletion is now left out, since it sends none of the file's content; the git push goes through with a note that a copy sent by an earlier git push stays in the remote's history. A local-only file added or changed anywhere in the git push is still blocked, including one added and then deleted within the same git push. Leaving deletions out opened two gaps, closed in the same change. A rename of a local-only file, even with edits, is blocked: its content goes out under the new name, which no pattern may match (before, an exact rename got through and was blocked only by accident). And a new branch is now checked against what the remote receiving the git push already has, not what any remote has, so after untracking a file a git push to a new, empty remote (next term's course folder, say) is still blocked, because that remote would receive the commit that added it. The installed hook now passes git's arguments on, which carries the remote's name; existing course folders get the new hook on their next update. A heavily rewritten copy at an ordinary path is still caught only by the opt-in content scan, as before. Checked offline on a scratch clone of a real course folder with a local stand-in for its remote: all of its history, checked as if sent to a new remote, passed; a fake keymap (fake codes only) that had been sent by git push and was then untracked went through to the same remote with the note, and was blocked on the way to a new one.
- **The check for graded work reads every submission (2.21.11, #581).** `grading_scheme_setup --assignment-ids` refuses to attach a scheme to an assignment with scored work unless `--convert-graded` is passed, because attaching changes how those earned grades display. It counted scored work from the first 100 submissions only, so on a larger assignment a score past the first page wasn't seen, and with none on page one the scheme was attached without the warning. It now follows Canvas's `next` links through every page, and a page that can't be read is a failed read that stops the run before anything is attached, never a partial count. Checked on a local Canvas that the submissions list pages by `next` link (one submission per page, three pages, all read).
- **Submitting on a student's behalf survives a dropped connection (2.21.10, #445).** `submit_on_behalf` sent each step once: a dropped connection crashed it partway, and a lost reply left no way to know whether the submission or the comment had gone through. Now every call goes through the shared retry rules (`_canvas_retry`). Asking for an upload slot creates nothing and is retried; the file send is retried from a new slot without overwrite, which could replace the student's own file (a send that had landed may leave an extra, unsubmitted copy in the student's files, as running it again would). The proxy submission and the comment are never sent twice, since a second one is a second attempt or a second copy (new lesson L50: a comment PUT sent twice adds two comments). A lost reply, or a server error, is settled by reading the student's submission back after 5 and 20 seconds: done ("confirmed by reading it back") only if a new attempt carries this file, or there's one more copy of this comment than before; otherwise UNSURE, naming SpeedGrader to check before running it again. If the assignment or the submission can't be read before anything is sent, nothing is submitted. A comment that fails after the submission went through is reported as just that, with "don't submit again"; before, it read as a failed submission, which invited a second attempt. The local test Canvas has no proxy submissions, so this was checked on the hosted sandbox with its Test Student, through a proxy that cut Canvas's reply: with the submission's reply cut and then the comment's, Canvas showed exactly two attempts and two comments, one per run, and the probe assignment was deleted.
- **The course check before a Canvas change survives a dropped connection (2.21.9, #445).** `canvas_course_guard` runs before every tool's Canvas change and refuses one it can't check (since 2.17.1, #535). Its two reads (the course, and its Blueprint subscriptions) were sent once, so a single dropped connection stopped the whole run before it started. They now go through the shared retry rules (`_canvas_retry`): up to 4 tries through a dropped connection or a busy answer, so when Canvas is down the check can take up to about 1½ minutes per read before it gives up (it was about 40 seconds), a preview included. Canvas still not answering after that is still an error, and a write is still refused; a refusal (401, 403, 404) isn't retried. A Blueprint read still busy after the retries now counts as unknown, which refuses a write, instead of "not a Blueprint child". Two tests that reach the check through a dead local address now use a local Canvas that refuses at once, since a dead address is retried with pauses. Checked on a local Canvas through a proxy that cut the check's first reply: the run went ahead (on `main` it was refused).
- **Late grace and reschedules survive a dropped connection (2.21.8, #445).** `student_late_accommodation` sent every Canvas call once: a dropped connection crashed it mid-run, and a lost reply to an override left no way to know whether it landed. Now every call goes through the shared retry rules (`_canvas_retry`). An override whose reply was lost, or that got a server error, isn't sent again: the assignment's overrides are read back after 5 and 20 seconds, and it counts as done ("confirmed by reading it back") only if this run's override is there (its title and dates, for this student alone). An older override found instead is handled as when Canvas refuses a second one (#511): repaired, skipped or already in place. Not found: Unsure. Canvas keeps one override per student per assignment (new lesson L49), so running it again can't make a second one. Repairs and removals are retried; a removal that landed before its reply was lost comes back "not found", which now counts as removed instead of failed. A course assignment list Canvas doesn't answer stops the run with "Nothing was changed"; an assignment or override list it can't read is not done and the run goes on, stopping after 3 assignments in a row get no answer (a refusal like a 404 is named as one and doesn't count toward the stop). It ends with a Done count and Not done, Unsure and Not tried lists; exit code 3 for overrides left for Assign To is unchanged, and the removal count no longer goes negative. Checked on a local Canvas through a proxy that cut a reply after Canvas acted: late grace was confirmed by reading it back, with one override; a reschedule sent on top with its reply cut found the existing late grace and left it, reporting it for Assign To; a removal whose reply was cut came back "already gone".
- **Extra time on quizzes survives a dropped connection (2.21.7, #445).** `student_quiz_time_extension` sent every Canvas call once: a dropped connection while reading crashed it with a traceback, and one while sending an extension was only "no answer", with no way to know whether it landed. Now every call goes through the shared retry rules (`_canvas_retry`), and no extension is sent twice. A Classic Quiz extension whose reply was lost (or answered with a server error) is read back from the student's quiz submission after 5 and 20 seconds, following Canvas's `next` links, and counts as done ("confirmed by reading it back") only if everything it set shows there: extra time, attempts and the unlock. An extension from the quiz's end date can't be read back, so a lost reply with it stays Unsure (new lesson L48: an extension sets the values, so a re-run can't stack time). A New Quiz accommodation can't be read back (L38), so a lost reply or a server error is listed as Unsure with the Moderate page named to check. A still-busy answer or a refusal is named as such. A quiz read Canvas doesn't answer stops the run with "Nothing was changed" (a failed New Quiz listing still lets Classic Quizzes go ahead, as before). The run stops after 3 quizzes in a row get no answer, and ends with a Done count and Not done, Unsure and Not tried lists. Checked on a local Canvas through a proxy that cut the extension's reply after Canvas applied it: the tool read back 30 minutes and reported it done, with the extension sent once.
- **Excusing a student survives a dropped connection, and `--undo` works (2.21.6, #445).** `exempt_by_date` sent every Canvas call once: a dropped connection crashed it with a traceback, partway through and with no summary. Now every call goes through the shared retry rules (`_canvas_retry`). Excusing is an update (setting it again changes nothing), so it's retried, and one that still gets no answer, a still-busy one or a server error is read back: if the read-back fails too, it's listed as Unsure, not as not done. A refusal (4xx) is named as one. A read Canvas doesn't answer, even partway through a list, stops the run with "Nothing was changed". The run stops after 3 assignments in a row get no answer, and ends with Not done, Unsure and Not tried lists, each assignment labelled with its id (two can share a title). Checking this on a local Canvas showed `--undo` had never worked. It asked for the excused list by page number, and Canvas answers `page=2` with 400 (it pages by bookmark: lesson L47), so any student with a submission stopped it. And it sent the unexcuse as JSON `false`, which Canvas answers 200 and ignores (lesson L46), so nothing was unexcused. It now follows Canvas's `next` links and sends both values form-encoded (P-LL1). Checked on a local Canvas through a proxy that cut a reply after Canvas applied it: excusing two assignments and undoing them each finished, read back in Canvas; with Canvas taking no changes, 3 assignments were read back as not done and the fourth listed as not tried.
- **Four more Canvas changes ask the instructor first (2.21.5).** `grade_guardian` asks before every run that changes Canvas (since 2.20.0, #413), using a hand-kept list of each tool's write flags. Four flags were missing, so these ran with no prompt: `grader_quiz_mirror --rebuild` (deletes and remakes quizzes), `canvas_quiz_questions --clear` (deletes every question in a quiz), and `canvas_sync --upload` and `--set-todo-dates` (upload a file; change pages' to-do dates). They now ask, like the rest. Found while converting the quiz mirror for #445, then by checking every listed tool's flags against what it does: the others either are listed or write only together with a listed flag. Each of the four is now a test case.
- **Mirroring New Quizzes as Classic Quizzes survives a dropped connection (2.21.4, #445).** `grader_quiz_mirror` assumed every Canvas call worked: one dropped connection crashed it mid-quiz, an error answer while listing made it loop forever, and `--rebuild` created the new quiz even when the old one hadn't been deleted, leaving two with the same title (the duplicate the tool exists to avoid). Now every call goes through the shared retry rules (`_canvas_retry`). None of its creates are sent twice: a quiz, a question or a module link whose reply was lost is looked for after 5 and 20 seconds (the quiz by title, a question by name, the module item in the module), so a quiz never gets an extra question or a second module item. A spec with two questions of the same name is refused. A list Canvas doesn't answer stops the run before anything is created, and `--rebuild` makes the new quiz only after the old one is deleted. It stops after 3 quizzes in a row get no answer (or a still-busy one), and ends with made and complete / incomplete / unsure / deleted but not made again / not done / not tried, listing the titles. To replace one quiz it says to delete it in Canvas and run `--create` again, not `--rebuild --filter-extra`, which matches any title containing the text ("Week 1" also rebuilds "Week 10"). Checked on a local Canvas through a proxy that cut the reply to a create after Canvas made it: a cut quiz create was found by title and finished; on `--rebuild`, the old quiz was deleted first and a cut question was found by name, leaving one quiz with two questions and one module item.
- **Creating a grading scheme survives a dropped connection (2.21.3, #445).** `grading_scheme_setup` sent every Canvas call once. Now every call goes through the shared retry rules (`_canvas_retry`). Canvas has no way to edit a scheme, so a create whose reply was cut is never sent again: the scheme is looked for by title after 5 and 20 seconds, and the run says UNSURE only if it still isn't there. Running the same command again is safe. Two failed reads no longer count as "nothing there". A title search Canvas doesn't answer used to read as "no such scheme" and create a second, uneditable copy; the run now stops and says nothing was created. A submissions read Canvas doesn't answer used to count as 0 scored, which got past the `--convert-graded` gate and attached the scheme to assignments whose earned grades it would reinterpret; the run now stops before attaching anything. Setting the course default and attaching to assignments read back even when Canvas didn't answer, since the change may have landed anyway; one Canvas refused or was too busy for says so, instead of blaming permissions. A partial run says which assignments were attached and verified, which weren't and why, and that attaching wasn't tried when the course default didn't go through. An UNSURE create says it couldn't be confirmed, not that it isn't there (also in `peer_review_setup`). Checked on a local Canvas through a proxy that cut the reply to the scheme create after Canvas made it: the scheme was found by title, the course default set and an assignment attached, each read back, with one copy of the scheme.
- **Setting up peer review survives a dropped connection (2.21.2, #445).** `peer_review_setup` and `peer_review_assign` sent every Canvas call once: a dropped connection while reading failed the run, and one while creating left the instructor guessing. Now every call goes through the shared retry rules (`_canvas_retry`). `peer_review_setup` never sends a create again after a cut reply. It looks for the assignment by title, or for the rubric on the assignment, after 5 and 20 seconds, and says UNSURE only if it still can't see it. Running the same command again is safe either way. A title search Canvas doesn't answer no longer counts as "no such assignment", which would have created a second one; the run stops and says nothing was created. `peer_review_assign` doesn't send a pairing again after a lost reply. Its closing lines now count what read back from Canvas (in Canvas / not done / not tried), not Canvas's answers, so a pairing whose reply was lost but which landed isn't called failed, and an untried one isn't counted twice. It stops after 3 pairings in a row get no answer, including an answer still busy after the retries. If it can't read the pairings back, it says the result is unknown. A title search Canvas doesn't answer is no longer reported as "not found". Running it again is safe: Canvas gives back the same pairing (new lesson L45, checked on a local Canvas). The look-again step moved into `_canvas_retry` as `settle()`, shared with `blueprint_sync`. Checked on a local Canvas through a proxy that cuts the reply to a create after Canvas has made it. A cut assignment create was found by title and got its rubric. A cut rubric create was found on the assignment. A cut pairing was found by the read-back. Each left exactly one copy.
- **Updating the blueprint from the master survives a dropped connection (2.21.1, #445).** One dropped connection crashed `blueprint_sync --update` with a traceback: no summary, no log entry, and no way to tell what had reached the blueprint. Now every call goes through the shared retry rules (`_canvas_retry`), and an answer still "busy" after the retries counts as no answer. A create that may have reached Canvas (a new page, or its link into a module) is never sent again. Instead the run looks for it after 5 and 20 seconds (the page by title, the link in its module), and reports it as unsure only if it's still not found. The run ends with done / not done / unsure; both lists are safe to run again, because updates change items in place and the next run looks for each create first. It stops once Canvas has failed to answer 3 times since the last change went through, and lists what it didn't try, instead of waiting out every item. A read that answers doesn't reset that count, because it doesn't show that changes are getting through. A refresh from Canvas (`--pull`) that loses Canvas stops with a plain sentence instead of a traceback. "Prerequisites: OK" is no longer printed after a prerequisite failed, and a module link Canvas refused is listed as not done. `canvas_pages` (the shared page helpers) takes an optional way to send its calls, and a page lookup Canvas answers with an error now stops with that error instead of counting as "no such page", which could have created the page twice. `course_mirror` uses the same helpers, so it now stops there too rather than risk a duplicate. Checked on a local Canvas through a proxy that breaks connections. With the reply to a page create cut, `main` crashed even though Canvas had made the page; this version left one copy of each page, linked once. With Canvas taking reads but no changes, the run stopped after 3 changes (12 attempts), not after every item.
- **The update finishes in an older-style (nested) course folder (2.20.2, #560).** Since 2.17.0, `cb_update` loaded the allow-rules step at start-up, and that step needs two libraries (`pyyaml`, `jsonschema`) a nested course folder's Python often lacks. So `cb_update.py --pull` moved the toolkit forward and then crashed before re-linking skills, hooks and the AGENTS.md pointer, leaving the folder half-updated. Found while updating five nested course folders to 2.20.1. Now the rest of the update runs, and the allow-rules line says it was skipped and how to re-run it with the toolkit's own libraries. A test runs the update in a nested course folder with neither library available.

## [2.20.1] — 2026-11-29

### Added
- **The Canvas token is entered in the token popup (2.20.1).** `cb_enter_token.py --popup --base-url <address>` opens the token popup, a small password window on the instructor's own screen (the system dialog on a Mac, brought to the front; a small window on Windows; zenity or kdialog on Linux). The token pasted there is read by the script only, never printed and never put on a command line. It's checked with Canvas and saved to the token file only if it works and the file is owner-only; every token line in the file gets it, and every other line is kept. A different Canvas address already in the file, a cancelled, empty, odd-looking or rejected token, or a popup that can't open saves nothing and says why. Where no popup exists, `--open` (paste into the token file) is the fallback. `cb_init`, AGENTS.md, the course-build skill, the README and the agent docs now give `--popup` first, and tell the agent to tell the instructor before it opens and to run it in the background or with an 11-minute timeout. New glossary entry: **Token popup**. Checked on a Mac with the maintainer at the screen: the popup appeared in front, the 7 characters typed reached the script without being shown, and they were saved to an owner-only (0600) test file.

### Changed
- **Outside Claude Code, a plain yes in chat is the instructor's confirmation.** The constitution (AGENTS.md) now says: in an AI tool without Claude Code's permission prompt, the agent says in plain words what a run will change in Canvas and waits for a plain yes ("yes", "go", "approve", or any clear yes) before running it with the write flag itself. The instructor is never asked to type a flag, a command or a confirmation word; silence or a vague reply isn't a yes, and a yes covers only the change described. Docs only.
- **Agents talk about the course, not the tools (#460).** A new line in the constitution (AGENTS.md): every message an instructor sees, including progress updates while the agent works, says what's happening and why in terms of the course (assignments, students, due dates, grades). Tool names, flags, file paths, API calls and error codes are left out unless asked, or come after the plain sentence. It includes two before-and-after examples. Docs only; no version change.

## [2.0.0 – 2.20.0] — 2026-09-21 to 2026-11-29

Every 2.x release up to 2.20.0, kept as one section. Most entries name their own version;
the docs-only ones say so.

### Changed
- **An update tells the instructor what's new instead of waiting for approval, and every run that changes Canvas asks them (2.20.0, #413).** When an update added a capability (a new tool that can change Canvas, a new credential or network use), `cb_flatten` / `cb_update` stopped until the instructor approved it, and that approval only counted from a real terminal, a dead end for an instructor working in chat. The maintainer decided instructors are told, not asked: the update now goes ahead and lists each change as "NEW — <package>" with a plain summary and a line telling the agent to pass it on. In exchange, `grade_guardian` now asks the instructor to allow every run of a Canvas-writing tool with its write flag (`--apply`, `--update`, `--write`, `--fix`, `--create`, a shortened form, or any run of `export_imscc`), not only `grader_push`; before, most of those tools ran on the flag alone. That prompt is Claude Code's; in other AI tools a Canvas write runs when the agent passes its write flag. A test keeps the guardian's list of Canvas writers matched to the agent packages and each tool's own flags. The same news isn't repeated on the next update. `--approve` and `--approve-all` still run but are no longer needed. `grader_setup` reports the grading package as installed rather than approved. Glossary: **Capability notice** replaces Capability consent.

### Fixed
- **Grades are checked against the points set in Canvas (2.19.3).** Points come from the assignment and its rubric in Canvas, never from config, a template or the AI. `grader_correct` and `grader_standing` already refused a points grade outside 0 to the assignment's points; `grader_push`, the main grade writer, didn't. Now it refuses, row by row, a number outside 0 to the assignment's points (on a points or letter-grade assignment) or a percentage outside 0 to 100, and says why. Before sending anything it also stops when the assignment grades with a rubric whose total differs from the assignment's points, and when a `RUBRIC.md` that lists criterion points disagrees with the Canvas rubric, naming each criterion. A `RUBRIC.md` without points takes them from Canvas. If the assignment can't be read from Canvas, nothing is sent (comments-only runs still go ahead). A number that isn't plain (`1e5`, `inf`) is refused, and a number on a GPA-scale assignment is bounded like points. `--test-user` sends the assignment's full points from Canvas instead of a fixed 85 or 3.5. A `RUBRIC.md` is compared only when it shares criteria with the Canvas rubric, so one task folder serving two assignments isn't refused, and it's read the way `grader_rubric_fetch` writes it. The grading skill says these are fixed in the grade or in Canvas, never with a flag. Checked against the sandbox course, read only: an assignment worth 1 point whose grading rubric totals 20 was caught; its `RUBRIC.md` from `grader_rubric_fetch` matched Canvas, and one edited criterion was named.

### Changed
- **Grading always gets the course's students, with preferred names, and any known-names list lets free-form work through (2.19.1).** The known-names list (`.known_names.txt`) is what removes students' names from a submission that has no `Name:` line. `grader_fetch` now always adds every student in the course to it, including on `--test-student-only` runs: `--no-roster` still runs but no longer skips this, and if Canvas can't give the students, the fetch stops with nothing fetched instead of going on without them. Each student's Canvas display name (often a preferred name) is added next to their full name. Instructors can add nicknames to the list by hand. The Word and PDF format adapters now send a free-form submission (no `Name:`, `From:` or sign-off line) on to the AI whenever the list exists and isn't empty; only a missing or empty list puts it in the set-aside folder. A nickname that isn't on the list can still reach the AI, and a hand-made list with only a few names is now trusted; the maintainer accepted both. Checked on the sandbox course: `grader_fetch --no-roster` got the course's students first and said `--no-roster` no longer skips that.

### Added
- **`rubric_clone_without_criterion` changes a shared rubric for some assignments only (2.19.0, #425).** One Canvas rubric is often shared by several assignments, and editing it changes all of them (Canvas also locks a rubric once it has been used to assess students). The new tool copies the rubric without one criterion (`--drop`), scales the remaining criteria and their ratings so the total points are unchanged (rounded to the cent, with the top rating always equal to the criterion), and moves only the named assignments (`--move`) onto the copy; the rest keep the original. It refuses an assignment that already has rubric scores, grading or peer, since moving it would detach work students were assessed on (counts only, no student ids). It previews by default; `--apply` writes, after the course guard, through the connection-drop retries, and then reads every assignment back to confirm which rubric it shows. Running it again reuses its copy (found by title) and moves only what's left; an unsure create is reported as unsure. Criteria linked to an outcome or not counted toward the score are refused, and a rating worth more than its criterion is capped with a warning. Lesson L44 records that a new grading association replaces an assignment's old one, so no separate detach is needed. Checked in the sandbox course on three fixture assignments sharing a rubric: two moved to the copy (total still 10), the third kept the original.

### Changed
- **A Canvas token is pasted into the token file, never into chat (2.18.0, #462).** Setup (`cb_init`) told the agent to ask the instructor for their Canvas token in chat and write it into `.env`. That put the token through the AI and its logs, into a file the AI can read. New `cb_enter_token.py --open` prepares the token file (`~/.canvas/config`): it adds only what's missing (an empty `CANVAS_API_TOKEN=` line, and the Canvas address when given), keeps every other line and any value already there, never shows one, and sets owner-only permissions every time, saying so if that fails. It then opens the file in a plain editor (TextEdit, Notepad, or gedit and the like on Linux; never VS Code, whose AI extension can see open files) for the instructor to paste into, and says what to tell them: the file is theirs alone and shared by every course, while a course's `.env` keeps only that course's settings and can be read by the AI. `--check` asks Canvas whether the token works, prints only the answer, and reports any problem with the file. `cb_init` now gives the agent these steps, says never to ask for the token, and to advise revoking one pasted in chat anyway. Before writing a `.env` stub, or moving an old one into place, it makes sure `.env` is in `.gitignore`. AGENTS.md, the course-build skill, the README and the agent docs describe the token file. The token check (shared with `cb_secure_token`) also failed on an address written without `https://`, the documented form; that works now. Checked on a real machine: `--check` confirmed the real token without showing it; `--open` with a fake home folder made the token file (owner-only, empty token line) and opened it in TextEdit. This completes #462 with part 1 (2.17.6) and the guardian fix (2.17.7).

### Fixed
- **`grade_guardian` blocks more ways of reading the Canvas token file (2.17.7).** The token file (`~/.canvas/config`) holds the Canvas token for every course folder, and tools load it in-process; the AI never needs to see it. The guardian now stops more ways of reading, copying, searching or opening that file, or printing the token, on Mac, Linux and Windows, in shell commands and in the Read, Grep and Glob tools. The hook is now registered for Grep and Glob too; updating the toolkit upgrades an existing install. The toolkit's own commands still work, as do a course folder's own `.canvas/` folder (audit records, gradebook mirrors), searching documents for the words `~/.canvas`, and checking which keys are set (`grep -o '^[A-Z_]*=' ~/.canvas/config`). New glossary entry: **Token file**.

### Fixed
- **A bug report or share never carries a credential (2.17.6, #462).** `cb_report_bug` (and `cb-share`, the same tool) removed names, emails and paths, but not credentials, so a Canvas token pasted into a report or caught in an attached log could reach a public issue. It now removes Canvas tokens, Authorization headers (Bearer, Token, Basic), GitHub, AWS, Slack, Anthropic, OpenAI and Google keys, private-key blocks, and credential values such as `CANVAS_API_TOKEN=…`, `"access_token": "…"` or `{'API_KEY': '…'}` from the title, the body and the attached log. Each becomes `[REDACTED-CREDENTIAL]`. Placeholders (`your_token_here`), plain words (`password: incorrect`), counts (`max_tokens=…`) and code (`token = get_token(…)`) are left alone. A separate, looser check then runs, and if anything still looks like a credential nothing is sent. The cleaned report is always printed before it goes; in a terminal it asks y/N first. When a credential was removed, it names the kind (never the value), says to revoke and replace it, and points to `.github/SECURITY.md` if the report is about an exposed credential. Checked with a dry run of the real tool: a fake Canvas token in the body and a fake `Authorization: Bearer` line in the attached log were both removed. This is the sharing half of #462; the setup half comes next.

### Fixed
- **Word and PDF de-identification follow one rule for a submission with no name line (2.17.5, #538).** A free-form submission (no `Name:` line, `From:` letterhead or sign-off) relies on the known-names list (`.known_names.txt`) to scrub the author's name. The Word format adapter put every such file in the set-aside folder (`submissions_deid/_REVIEW/`) for the instructor to check, even with a full list, so a class that submits free-form Word documents landed entirely there. The PDF format adapter let the same letter through even with no list at all. Both now follow one rule. A free-form file goes through, scrubbed with the list, when the list has at least one name per submission (`grader_fetch` fills it from the whole class, so it usually does). It goes to the set-aside folder, and the format adapter exits 2 so the fetch chain stops, only when the list is missing or shorter than that. The PDF format adapter now also scrubs a name it finds on a `Name:`, `From:` or sign-off line, as Word does. **Accepted risk:** the list holds Canvas names, so a free-form letter signed with a nickname or preferred name isn't caught by the scrub or the leak check, and now reaches grading where it used to be set aside (Word). Checked with real files, the same fake letter as `.docx` and as PDF: with a list both formats went through with the name removed; with no list both went to the set-aside folder.

### Fixed
- **`grader_fetch --no-chain` still follows ChatGPT and Gemini share links (2.17.4, #537).** Following share links (`--follow-share-urls`, #51) ran only inside the de-id chain, after the `--no-chain` check. So `--no-chain --follow-share-urls always` did nothing and said nothing, and a submission that was only a link went on to be de-identified and graded as a bare URL. Following a link only adds a `*_external.md` file to `submissions_raw/`, so it now runs right after the download, whether or not the chain runs. `--follow-share-urls never` still turns it off. The default chain is unchanged: follow links, de-identify, then check for leaked names. Only the de-id chain applies to discussion and quiz fetches, as before.

### Added
- **`course_audit` can skip chosen checks, and says which (2.17.3, #536).** Every run ran every check, so a check that doesn't apply to a course made it roll up to REVIEW or NEEDS_ATTENTION every time. `--skip syllabus,workload` leaves named checks out. The overall verdict comes from the checks that ran, and the report, the `--json` output (`skipped`) and the saved audit record in `.canvas/audit/` all list what was skipped; the report says it is not a full audit. Accessibility can't be skipped, since every course has to meet it. An unknown name, a `--full`-only check without `--full`, or skipping every check is refused with the reason, and nothing is audited. Checked on the sandbox course: `--skip syllabus` left the syllabus check out and said so, and `--full --skip accessibility` was refused.

### Added
- **`grader_rubric_fetch` brings an assignment's Canvas rubric into `RUBRIC.md` (2.17.2, #534).** The grading setup told the agent to use `--rubric-from-canvas` for a rubric attached in Canvas, but no tool had that flag, so the instructor copied the rubric by hand. The new tool reads the assignment's rubric from Canvas and writes `grading/<assignment>/RUBRIC.md`: a criteria table, then each criterion's ratings with their points and descriptions. Each criterion's Checkability is left as `?` for the instructor to tag (setup Step 2.5), so `grader_rubric.py` won't freeze it untagged. It previews by default and writes with `--apply`. It never replaces an existing `RUBRIC.md`, and says so. An assignment with no rubric writes nothing. The setup guide and the grading skill now name it. Checked on the sandbox course: a 5-criterion Canvas rubric came through with its points and ratings; untagged, `grader_rubric.py` listed all 5 criteria to tag; tagged, it froze them.

### Fixed
- **A write the course guard can't check is refused (2.17.1, #535).** Before a tool changes Canvas, `canvas_course_guard` checks that the course isn't one students are using or a Course Section that gets updates from the Blueprint. When the check itself failed (Canvas didn't answer, or answered with an error, on either the course or the Blueprint call), the write went ahead unchecked: the safety check was skipped exactly when Canvas was having trouble. A write now stops with "nothing was changed" and the reason. If Canvas didn't answer, it says to try again in a few minutes; if Canvas refused (a wrong token or course ID), it says to check the folder's settings; a rate limit counts as not answering. A tool with `--allow-enrolled` still lets an instructor go ahead on purpose; the per-student tools (accommodations, excusing work, submitting on a student's behalf) have no such flag, so they say to try again. Reading only still warns and goes ahead. Checked against the sandbox course: with a wrong token, a write was refused and pointed at the settings, a read warned and went ahead, and with the right token the check passed.

### Added
- **Allow rules: toolkit tools that never change Canvas can run without a permission prompt (2.17.0, #397).** The AI tool's permission check stopped sanctioned tools like `build_deid_master` mid-task, and the instructor had to approve each one. The update (`cb_update` / `cb_flatten`) now reports how many allow rules a course is missing, and asks. On the instructor's yes, running it again with `--allow-rules` adds one rule to `.claude/settings.json` for each tool the agent packages mark as never changing Canvas: 65 today. These tools read from Canvas, de-identify, grade or audit, and write files in the course folder; the grading ones send de-identified work to the AI service, as before. Everything already in the file is kept. These keep asking first, and `lib/tools/README.md` lists them: tools that change Canvas (which also keep their grade_guardian check); the update itself, because it downloads new toolkit code (git pull) and runs it; and `sync_grading_protocol`, which writes into other course folders. The grade and comment writers are left out even if a package lists one wrongly. A test fails if a tool given a rule sends a write to Canvas or imports more than known read-only helpers from a tool that does. Claude Code applies a folder's allow rules only after its "trust this folder" question is accepted, and the grade_guardian hook still runs first. Checked on a copy of a nested-layout course's settings: nothing was written without the yes; with it, the rules were added and the hook was kept; a second run added none.

### Fixed
- **`grader_push_comments` says when a TA reviewed, and doesn't send a comment twice (2.16.1, #453).** Since 2.10.0, `grader_push` and `grader_correct` can tag a comment as TA-reviewed (`--disclosure ai-ta`, `hybrid-ta` or `script-ta`, or the course's `CANVAS_DISCLOSURE_DEFAULT`). `grader_push_comments` ignored both and always added "— AI drafted, instructor reviewed", which was wrong when a TA did the review. It now takes `--disclosure` and the course setting, and shows the tag before sending. Its check for a comment already in Canvas compared the staged words, without the tag, to the comment in Canvas, with the tag, so running it again sent the same comment a second time. The check now ignores the tag, so a re-run, or a switch between the instructor and TA tags, doesn't send the same words twice; to fix a wrong tag already in Canvas, remove that comment first with `grader_push --retract`. A tag typed into a staged comment is replaced by the chosen one, so what's sent matches the tag shown. Checked in a sandbox course on the Test Student: version 2.16.0 sent one comment twice in two runs; this version sent nothing more for those words under either tag, and sent new words once, tagged "TA reviewed", across two runs.

### Fixed
- **A New Quiz stuck in "To Do" on a 0-point essay can be cleared (2.16.0, #427).** `grader_quiz_clear_pending` worked only on Classic Quizzes. A New Quiz with an essay or file-upload question leaves the whole submission waiting, even when that question is worth 0, and no API scores one New Quiz question. The tool now takes a New Quiz too. When every essay or file-upload question is worth 0, no question bank is used, and the quiz's grade displays as points or percentage, it sends each waiting student's own score to Canvas again. That marks the submission graded. Canvas applies the course's current late policy to a grade it is sent, so this can change a grade when the policy changed after the quiz was scored. The tool works out the grade first and leaves a student unchanged, saying to use SpeedGrader, when it would differ. After writing, it checks the grade Canvas returns and reports any change. A pointed essay, a question bank or a quiz whose grade displays as a letter is refused with the reason, and nothing is changed. A dry run is still the default. The New Quiz's own grading view still shows the 0-point essay as not graded; only the Canvas To-Do and gradebook are cleared. Checked in a sandbox course on a New Quiz with a 0-point essay, submitted late by the Test Student: with the policy changed from 25% to 50% a day, the student was held and nothing was written; with the policy back at 25%, the submission was cleared and its grade stayed 0.5. Lesson L43 records how Canvas treats a late grade sent again.

### Fixed
- **A file upload survives a dropped connection (2.15.4, #445).** `canvas_sync --upload`, and `sync_to_new` when it uploads from local files, sent the file itself once, with no retry. A dropped connection or a busy answer (HTTP 429, 502, 503, 504) ended the upload. When the drop came after Canvas already had the file, `canvas_sync` still said "failed" and left it out of the course index. The send can't simply be repeated, because the file had already been read and a retry would send an empty file. Each retry now asks Canvas for a new upload slot and reopens the file, up to 4 attempts, with the same pauses as other calls and one "trying again" line each. If all 4 fail, `canvas_sync` says "Not done" and that running the upload again is safe, instead of showing a raw error. The slot is asked for with overwrite, so a resend after a send that had landed replaces that file instead of adding a second copy. Checked on a local Canvas through a proxy, with a cut answer at two points: before the file was finished, `main` reported a failure and Canvas had nothing; once the file was finished, `main` reported a failure although Canvas had the file. In both cases this version sent the file again, reported it uploaded with its ID, and Canvas had one complete copy. Lesson L42 records how the upload steps behave.

### Fixed
- **`exempt_by_date` excuses only an active, real student (2.15.3, #443).** It took any `--user-id` (or `--deid-code`) and tried to excuse that user's work, without checking who it was. It now checks first, with the same read grader_push uses, and refuses with the reason when the user is the course's Test Student, has an enrollment that is inactive, completed or rejected, or isn't a student in the course. If the check can't be run, it refuses too. Nothing is changed in any of these cases. `--undo` still works for an inactive student, to reverse an earlier excusal. To excuse one student from specific assignments, use `--user-id <id> --assignment-ids <id>,<id>`; the accommodations skill now lists it. Checked on a local Canvas: an active student went ahead, the admin account was refused as not a student, and a deactivated student was refused as inactive.

### Fixed
- **`--migrate-from` won't copy into a course that already has its own content (2.15.2, #456).** A Canvas course copy can't overwrite: into a course with its own content it adds everything again, so anything with the same title appears twice. Before the copy, `canvas_sync --migrate-from` now counts the target's modules, assignments, pages, quizzes, discussions and files (assignment groups aren't counted: every new course has one). It refuses a target that has any, and nothing is sent; the preview says what's there. The exception is a target holding an earlier copy of the **same** course, per its import history. Copying that course again updates what Canvas copied before rather than duplicating it, so it goes ahead, with a note that this replaces any edits made to the copied items in the target. A copy into the target that is still queued or running blocks a new one: a queued copy has brought nothing in yet, so the course could look empty. If the target or its import history can't be read, the tool refuses; an error is never taken for an empty course. The refusal says to copy into an empty course. Canvas's own Import Course Content does the same kind of copy, so it isn't offered as a way round. Checked on a local Canvas: a copy into a course with its own "Week 1" module and an assignment of the same titles left both twice; `main` copied the same course into its own copy twice with no change; this version refused the first case with nothing sent and allowed the second. Lesson L41 records the behaviour.

### Fixed
- **`sync_to_new` survives a dropped connection, and finishing a stopped run doesn't duplicate the course (2.15.1, #445).** `sync_to_new` builds a course in an empty target. A run that stopped partway, run again, made every module, assignment group, page and assignment a second time. Its calls now go through the #445 retry rules, except the file upload's file send (as in 2.15.0). When a create may have reached Canvas, it reads the target again, after 5 and then 20 seconds: there means done, absent means it's sent once more, and unclear means unsure. **`--apply` now stops if the target course already has modules, pages or assignments** (nothing is created), so it never merges into a course that isn't empty. **`--resume` continues a run that stopped partway:** an item already in the course with the same title is reused instead of created again. Two local items with one title match two existing ones, and a plain assignment never matches a quiz's or a discussion's. The run lists what it reused and says local changes to those weren't applied. A reused New Quiz still gets its assignment group and module link, but its questions aren't added again; they're listed as unsure, to check. Canvas's default "Assignments" group in a new course is reused and updated with the local group's settings, instead of being joined by a second "Assignments". The run ends with created / reused / not done / unsure, and exits 1 when anything is not done (including a failed question or group update) or unsure. A resumed run with New Quizzes always lists their questions as unsure. Also fixed: a failed module create crashed the run (`KeyError: 'title'`) instead of reporting it. Checked on a local Canvas. `main`'s tool, run twice into an empty course, left 4 modules and 4 assignments where there should be 2, and 3 assignment groups. This version, with a proxy cutting the reply to a module create, left 2 modules, 2 assignments and 1 group: it saw the module had been made. Run again without `--resume`, it stopped and created nothing; with `--resume`, it created nothing and reused all 7.

### Added
- **Canvas calls survive a dropped connection without duplicating work (2.15.0, #445, first slice).** Instructors reported the connection to Canvas dropping during long tasks; an update of Canvas then stopped mid-way with a traceback. A new shared helper, `lib/tools/_canvas_retry.py`, follows two rules. **Reads and updates** (every method but POST) give the same result however often they're sent, so a dropped connection, a timeout, or a "slow down" or "busy" answer (HTTP 429, 502, 503, 504) is retried after a pause. It makes up to 4 attempts, waiting 2, 5 and 15 seconds, or as long as Canvas's `Retry-After` asks, and prints one plain line per pause. **Creates** (POST) are retried only when Canvas certainly never received them: the connection was never made, or Canvas refused with 429 or 503. A create that may already have happened is never sent again. That is how announcements and assignments got duplicated. It is reported as unsure instead. `canvas_sync` uses it for every Canvas call except the file upload's file send. One file failing no longer stops an update, and neither does a course-level setting (homepage, syllabus, late policy). An update now ends with **"Not done: N file(s)"** (they stay marked as changed, and the next update sends only those again) and **"Unsure: N create(s)"** (check Canvas before running them again). A file where a create may have landed is listed as **Unsure**, never as "Not done". If Canvas stops answering for 3 files in a row, the update stops and lists the rest as not done, instead of waiting out every file. `--migrate-from`, whose create copies a whole course, now says "UNSURE … check the target course's import history before running it again" when its start may have landed. `--upload` and the course-level settings report a failure instead of stopping the run. A reply cut off partway also counts as possibly received. Checked on a local Canvas through a proxy that broke connections on purpose: a read with two dropped connections and an update with one both succeeded on retry; a create whose reply was cut was received and made once by Canvas, the toolkit didn't resend it, and Canvas had exactly one. Not yet covered: the file upload's file send (a retry would resend a file already read), and tools other than `canvas_sync`, which follow in later slices.

### Fixed
- **`fix_group_override_recalc` runs the course guard (2.14.7, #502).** It was the one intervention tool #475 left out. It takes `--course-id` on the command line, unlike the others, which read `CANVAS_COURSE_ID`. So a mistyped id could change overrides in a course that isn't this folder's. The wrapper now calls `canvas_course_guard.enforce(..., per_student=True)` before the Rust or the Python version starts. A `--course-id` outside the folder's `.env` is **refused** (exit 2) unless `CB_COURSE_SWITCH=<id>` is set, and so is a run from a folder opened above several courses. `--dry-run` only warns. As with the other intervention tools, a course with students enrolled is the normal target, so it gets a one-line advisory naming the course, not a refusal. That holds for a `--group-id` run too, which changes a group's dates rather than one student's; the tool has no `--allow-enrolled`, so a refusal would block every course with students. Checked on a local Canvas with two real students: the right course printed the advisory ("2 enrolled students") and recalculated 18 overrides; a mistyped id was refused before anything was sent. On a hosted sandbox, a preview ran and a course outside the folder was refused.

### Fixed
- **The faster Rust group recalc is fixed and used again, only when it's up to date (2.14.6, #518).** `fix_override_recalc_rs` had the bugs #506 fixed in Python: it counted pages of the overrides list (so it never finished once an assignment had an override), its touch kept only the last student of a shared override, and it left out a late grace's null Until date. It now follows the `Link: next` header and stops on a repeated link, and its touch sends every student and every date the override has, with a null one sent empty. Rust unit tests cover the Link parsing and the touch, and CI now runs them; the paging loop was checked on a local Canvas. Each machine builds the binary itself, so a fixed source doesn't reach copies already built. The binary now answers `--version` (0.2.0), and `fix_group_override_recalc` runs it only if it reports the version the toolkit expects (`_RUST_VERSION`; tests keep it equal to `Cargo.toml` and fail when `main.rs` changes without a version bump). Otherwise the tool uses the Python version and says why. Checked on a local Canvas with real student accounts: the old binary was still running after 60 seconds; the new one recalculated 18 overrides in 2.2 seconds, kept both students on a shared override, and left a late grace with no Until date. The tool picked the new binary on its own. **To use the faster version again, rebuild it once:** `cargo build --release` in `lib/tools/fix_override_recalc_rs`. Until then the Python version runs, as it has since 2.14.1.

### Fixed
- **`exempt_by_date` picks assignments by the student's own Due date (2.14.5, #523).** With `--before-date` or `--before-week`, it chose which assignments to excuse by a Due date read across the course in the Teacher role. Canvas applies students' overrides to that read (lesson L39), so another student's moved Due could leave out an assignment that should be excused, or pull one in. It now reads the assignments as this student sees them (`GET /users/:id/courses/:id/assignments`, following the Link header). Each Due date is the student's own: their override's if they have one, the assignment's own otherwise. This is what late enrollment and medical leave need: work rescheduled past the cutoff for this student isn't excused, because they can still do it. Assignments not given to this student aren't listed (checked on a local Canvas), and `--assignment-ids` now says so if you name one. A student whose own override has no Due date isn't excused by date for that assignment. `--help` states which Due date counts. Checked on a local Canvas with two real students. One assignment was due before the cutoff, but another student had it moved 7 days; before this fix it was left out of the first student's list, and now it's included. An assignment moved past the cutoff for the first student is left out.

### Fixed
- **Late grace and reschedules start from the assignment's own dates (2.14.4, #521).** `student_late_accommodation` read assignments the default way, and for the Teacher role Canvas returns their dates with students' overrides already applied. So when one student already had an override, the next student's was built from **that student's** dates. Checked on a local Canvas with two real student accounts. A reschedule after another student's late grace got **no Until date**, instead of the assignment's own moved 7 days. Late grace after another student's reschedule got **that student's moved Due date**. Both reads now ask for the assignment's own dates (`override_assignment_dates=false`), and the same check came out right. So does `--from` / `--from-days-ago`, which now choose assignments by their own Due date, and the #508 module check. **Check overrides made before 2.14.4 on assignments where more than one student has one.** A reschedule with no Until date on an assignment that has one, a reschedule moved by more than the days you asked for (it may have started from another student's moved dates), or a late grace whose Due differs from the assignment's, may carry another student's dates. A second run of the tool won't change them; it reports them as already in place. Fix those in Canvas's Assign To, or remove them with `--remove --assignment-id` and give them again. Lesson L39 records the API behaviour.

### Fixed
- **The reschedule preview shows the moved dates (2.14.3, #507).** `student_late_accommodation --shift-by-days N` previewed each assignment as "would add override — keep open/due, remove close (lock=null)", which described late grace, not the reschedule `--apply` writes. The preview now says "would reschedule by +N days", with each date's before and after (Available from, Due, Until), worked out from the same dates the write starts from. Late grace previews as "would add late grace — Available from and Due unchanged, no Until date", in the glossary's words. The note on what `--apply` does with an existing override (#511) now prints once per preview, not on every line. Checking this preview on a hosted sandbox found #521: those dates can include another student's override.

### Fixed
- **Late grace and reschedules warn when the student's module will still lock them out (2.14.2, #508).** A module that opens later wins over a student's earlier Available from, and a module whose prerequisites the student hasn't finished stays locked, whatever the assignment's override says. The override showed on the page, so it looked right, but the student couldn't open the work. `student_late_accommodation` now reads the student's module state once (`GET /modules?student_id=…`, in the preview as well) and warns before writing in two cases: a module that opens after the student's new Available from (a reschedule earlier); and a module past its opening that is still locked for the student, which means unfinished prerequisites (this can defeat late grace for a student who is behind). A module that simply hasn't opened yet isn't flagged for late grace, which takes effect when it opens. Warnings are grouped per module, and a chain of locked modules ends with the one the student needs to finish. The change is still written. Canvas has no per-student module dates (a module override takes who, never when), so the warning names the two fixes that work: change the module's Lock until date for everyone, or move the item. `apply_sas_accommodations` now passes these warnings on. If the modules can't be read, the tool says so and goes ahead. Checked on a hosted sandbox as the Test Student: a reschedule 10 days earlier into a module that opens Dec 5 was flagged; late grace across the course showed 11 lines for 49 assignments and named the unfinished first module.

### Fixed
- **Override recalculation no longer hangs, and no longer damages overrides (2.14.1, #506).** Canvas's overrides list ignores `?page=`: it returns the same overrides for page 1, 2, 3, 50 or 500, with no next link. The recalculation helper counted pages until one came back empty, and so did the group recalc tool, so once an assignment had any override they looped forever. `student_quiz_time_extension` recalculates by default, so a time extension on a quiz whose assignment already had an override for the student hung; one was stopped after 15+ minutes. This is likely the "10+ minute hangs" in `docs/research/accommodation-recalc-findings.md`. The helper and the group tool's Python version now follow Canvas's `Link: next` header and stop if a next link repeats, and so does `student_late_accommodation`, which read only the first 100 overrides on an assignment. Assignments, quizzes, discussion topics and modules were probed the same way and do honor `?page=`. **Two bugs the hang had hidden, fixed with it.** The recalculation "touch" re-sends each override unchanged, but it kept only the **last** student of a shared override, so Canvas removed the others. It also left out any date overridden as null, so a late grace's Until date turned back into the assignment's own. It now sends every student and every date the override has, with a null one sent empty. Checked on a local Canvas with real student accounts: the old touch left one student of two and brought a late grace's Until date back; the new one kept both students and no Until date. The hang always came first, so these bugs most likely never ran in a course. **`fix_group_override_recalc` now always uses its Python version.** Its Rust version (`fix_override_recalc_rs`) has the same paging and touch bugs, and binaries already built on each machine wouldn't get a source fix; that's #518. It's slower on large courses, but correct. Checked on a hosted sandbox: the time extension that hung finished in 4 seconds and recalculated the student's override. `apply_sas_accommodations` also gives each tool 30 minutes. A tool that takes longer is stopped and logged `FAILED`, with how far it got (tools now run unbuffered). The message says to check the student's quizzes or assignments in Canvas before running it again, since it may have written part of the change.

### Added
- **Time extensions for New Quizzes (2.14.0, #513).** `student_quiz_time_extension` (and `apply_sas_accommodations` for `extra_time_1.5x` / `extra_time_2.0x`) covered Classic Quizzes only, so in a course that uses New Quizzes the student got no time extension. `--all-timed` now covers timed New Quizzes too, through Canvas's New Quizzes accommodations API. Each quiz gets extra minutes worked out from its own time limit, as for Classic Quizzes. `--new-quiz-id <assignment id>` targets one New Quiz, and `--extra-attempts` works there too. `--manually-unlock` and `--extend-from-end-at` stay Classic Quizzes only and say so. A New Quiz counts as done only when Canvas lists the student under `successful` and not under `failed`, because a 200 can still list a failure. Canvas offers no way to read an accommodation back, so the preview and the result both say to check the quiz's Moderate page or Student View; so does `apply_sas_accommodations`, which hides the tool's output. The tool gives accommodations **per quiz, not course-level**: the multiplier needs each quiz's own time limit, the course-level call can't give attempts, and how the two levels combine isn't documented. A course without New Quizzes answers the listing with 404, which counts as none, so Classic Quizzes go ahead as before (checked on a local Canvas without New Quizzes). Any other listing failure is reported as a failure, after the Classic Quizzes are done. A failure's reason now reaches the error output, which the dispatcher shows, and the closing message says a re-run helps only if that reason was temporary. On a New Quiz, `--extra-attempts N` sets the **total** of extra attempts: it replaces an earlier number rather than adding to it. Checked on the hosted DS 250 sandbox as the Test Student: the preview listed both Classic Quizzes and the New Quiz; 2.0× on a 10-minute New Quiz showed 20:00 on the timer; a repeated `--extra-attempts 1` gave no new attempt, while `--extra-attempts 3` did.

### Fixed
- **Running late grace again repairs late grace given before 2.13.4 (2.13.7, #511).** Canvas refuses a second override for the same student on an assignment (HTTP 400, "already belongs to an assignment override"), so re-running the fixed tool used to fail and say "Re-run to retry", which could never work. Now, whenever Canvas refuses the new override, `student_late_accommodation --apply` (and `apply_sas_accommodations` for `occasional_extensions` and `test_reschedule`) reads the student's override on that assignment and does one of three things: **repairs** the tool's own late grace for this student alone, keeping its Due and Available from dates and removing the Until date (`[FIXED]`); reports it **already in place** and sends nothing (`[OK ]`), for late grace that already has no Until date or a reschedule run a second time (a reschedule is never redone, since it could move the dates twice); or **leaves it for you** with the reason and sends nothing (`[SKIP]`), for an override shared with other students, one made by hand in Assign To, or one of the other kind. A run that left anything for you exits with code 3 and says so, so `apply_sas_accommodations` logs it `FAILED` with that reason rather than `APPLIED`. A repeat that is already in place exits 0 and is now logged `APPLIED`, not `FAILED` as the 2.13.5 note says. A run that repaired, found or skipped anything ends with a count. A `[FAIL]` line now shows Canvas's own reason, and the closing message says a re-run helps only if that reason was temporary. If the overrides can't be read, that assignment is reported as failed and the run carries on. The dispatcher now shows the end of a tool's error output, where the outcome is, instead of the start. Overrides are still read only after a refusal, so the normal path is unchanged, and a preview can't know whether an override is already there; it says what `--apply` will do if one is. Checked on a local Canvas in production mode with real student accounts: an old late-grace override on a closed assignment was repaired, and the student's submission was accepted, marked late; a shared one was left alone and the run exited 3; a second reschedule and a second late grace were reported already in place. Checked on the hosted sandbox too: an old late grace was repaired and the Test Student no longer has an Until date. **Repairing old late grace is now just a re-run**, for one assignment or the same scope as before. The two-run repair in the 2.13.4 and 2.13.6 notes is no longer needed.
- **`student_late_accommodation --remove` deletes only its own overrides (2.13.6, #510).** It used to delete every override that listed the student. Deleting an override removes it for every student on it, so an override shared with other students took their dates away too, and one the instructor made in Assign To was deleted as well. It now deletes only an override this tool wrote (titled `Late-work accommodation (no close date)` or `Test reschedule (date-shifted)`) for this student alone. Any other override that lists the student is skipped with the reason, and nothing is sent for it. The preview names each override, with its title and how many students it covers, and every run ends with a count of what was removed and what was left in Canvas. Checked with real student accounts on a local Canvas: the tool's own override was deleted; a late-grace override shared by two students was skipped, and the other student could still submit late; a one-student override saved the way Assign To saves it was skipped. This makes the toolkit a safe way to repair late grace given before 2.13.4, in two runs on each affected assignment: first `--assignment-id <id> --remove --apply`, which deletes the old override, then `--assignment-id <id> --apply`, which gives the late grace again with no Until date.
- **Processing accommodation letters now updates Canvas (2.13.5, #503).** `apply_sas_accommodations --apply` never reached Canvas for the four Canvas-tier keys (`extra_time_1.5x`, `extra_time_2.0x`, `occasional_extensions`, `test_reschedule`). Each command ran `python lib/tools/ <tool>.py`, so Python was handed the folder instead of the tool and stopped with "can't find '__main__' module". None of the commands carried `--apply` either, so a tool that had run would only have previewed. The dispatcher now runs each tool by its full path on its own Python, in either layout, and adds `--apply` exactly when it was given `--apply`. **Reading an old audit log** (`grading/.sas_accommodations_applied.log`): every Canvas-tier line written before 2.13.5 says `FAILED` (or `PLANNED` for a preview), and none of those reached Canvas. A run that stopped with an error before finishing (for example, `uv` not found) wrote no line at all, so a letter with no line may not have been applied either. Students whose letters were processed only this way have no time extension, late grace or reschedule in Canvas unless someone set it by hand. Proctoring and policy lines (`FLAGGED`) were never Canvas changes and are unaffected. **Re-running a letter (checked on a sandbox course):** a time extension sent again stays the same, so a second run doesn't add more minutes. Canvas refuses a second override for the same student on the same assignment, so a repeated `occasional_extensions` or `test_reschedule` changes nothing there and is logged `FAILED`; an override the student already has, even one set by hand, is kept. Late grace re-run with 2.13.4 or later removes the Until date (#505); a student who already has an older late-grace override needs it repaired as 2.13.4 describes. **A known problem remains:** a time extension can hang when the quiz's assignment already has an override for the student (#506).
- **Late grace now removes the Until date (2.13.4, #505).** `student_late_accommodation` (and `apply_sas_accommodations` for `occasional_extensions`) left the Until date (`lock_at`) out of the student's override, expecting Canvas to read that as none. Canvas doesn't: a date the override leaves out isn't overridden, so the assignment's own Until date still locked the student out. The override was listed on the assignment, so it looked right, but the student couldn't submit late. The override now sends the Until date explicitly empty. Checked with a real student account on a local Canvas: before the fix, a student with late grace on a closed assignment was still locked and their submission was refused (HTTP 403); after it, the assignment was open and the submission was accepted and marked late. Checked on a hosted sandbox too, read as the student. **Late grace given before 2.13.4 doesn't work and has to be repaired.** Those overrides are titled "Late-work accommodation (no close date)". Canvas refuses a second override for the same student on the same assignment, so running the tool again changes nothing. The safe repair is in Canvas: open the assignment's Assign To, find the student's entry, and clear its Until date. Use `--remove` only with `--assignment-id`, and only where that override is the student's only one on the assignment: `--remove` deletes every override that lists the student, including one shared with other students (#510, fixed in 2.13.6). A repair in the toolkit itself is #511.
- **The intervention tools run the course guard (2.13.3, #475).** `exempt_by_date`, `student_late_accommodation`, `student_quiz_time_extension` and `submit_on_behalf` never called `canvas_course_guard.enforce()`, despite P-LL4 and the accommodations skill saying they did. They now call it set for an **intervention** (`per_student=True`). The course the student is enrolled in, often a Blueprint-child Course Section, is the normal target for a change to one student, so the guard prints one line naming the course and its enrollment, then proceeds, with no `--allow-enrolled` needed. It still **refuses** on `--apply` when the folder is opened above several courses. The session-scope check runs too, but these tools take the course from `CANVAS_COURSE_ID`, the same variable it reads, so it cannot catch an inline `CANVAS_COURSE_ID=…` override; the skill tells agents never to do that. `apply_sas_accommodations`, which runs these tools, needs no change. The other writers keep the 2.7.2 refusal. **Behaviour change:** `--apply` from a folder that holds several course folders now stops with nothing sent. Not covered: `fix_group_override_recalc` takes `--course-id` on the command line and runs a separate program, so it is a follow-up.

### Removed
- **The old `.claude-plugin/` marketplace listing (2.13.2).** Its `plugin.json` and `marketplace.json` were frozen at 0.72.3 and pointed at `lib/agents/` as skills; nothing in the toolkit read them. The root `plugin.json` is the toolkit's one manifest, and the version-sync check keeps it current. The PR template's version checklist now names root `plugin.json` and `uv lock`. Anyone who added this repo as a Claude Code plugin marketplace gets an error on their next plugin update; install the toolkit as the README describes instead.

### Changed
- **`--push` stays: the toolkit stays on 2.x, and 3.0 is reserved for the desktop version (2.13.1).** The note `--push` prints is now `` `--push` is now `--update`; both work. ``, with no removal date. The skills, `/sync`, the glossary and the guardian's comments no longer promise removal in 3.0.0. #494 (remove `--push`, rename the `grader_push` tools) is not planned for 2.x. AGENTS.md now says the toolkit stays on 2.x.

### Added
- **`--update` is the flag that updates Canvas; `--push` is its old spelling (2.13.0, #493).** Nine tools take it: `canvas_sync`, `blueprint_sync`, `course_mirror`, `canvas_quiz_questions`, `grader_push`, `grader_push_comments`, `grader_correct`, `grader_standing` and `grader_letter_comments`. Both spellings are one option (`args.update`, via the new `_update_flag.py`), so every gate sees the same value. `--push` still works and prints `` `--push` is now `--update`; `--push` will be removed in 3.0.0. `` on stderr. The `grade_guardian` pop-ups (review gate and correction gate) fire on either spelling, and its redirect message teaches `--update`. `grader_push`, `grader_correct` and `grader_post_policy` now accept whole flags only (`allow_abbrev=False`): argparse had let `--upd`, `--pus`, `--mark` or `--rel --app` reach Canvas while the guardian, which matches whole flag names, saw nothing. Tool messages ("Add --update to write"), `--help`, the skills, the `/sync` command, the agent specs and the grading docs now say `--update`; history (CHANGELOG, ROADMAP, UPGRADING, lessons learned) is left as written. The course AGENTS.md grading pointer block shows `--update --yes` after the next `cb_update`. A guard test fails if any tool defines `--push` on its own again. The glossary's **Update Canvas** entry records the rename. 3.0.0 removes `--push` (#494).

### Changed
- **Install/update messages say "git push" when they mean git, and "update Canvas" when they mean Canvas (2.12.6, #483, last family).** The FERPA guard's refusal now reads `⛔ GIT PUSH BLOCKED — local-only student data (FERPA) in the commits being sent.`, which is also the one line VS Code shows in its modal. Its no-Python fallback, `cb_update`'s and `cb_flatten`'s hook notes, and `_env_loader`'s reminder name git too. The course AGENTS.md pointer blocks (`merge_cleanup`, `sync_grading_protocol`) now say "Never send AI-drafted grades to Canvas without human review" and "the review and the grade update". On each course's next `cb_update`, the git hook is reinstalled with the new text and the marked grading pointer block is replaced in place. The course's own half of a flat AGENTS.md is written once at install and belongs to the course, so existing courses keep the old wording there until they edit it; new installs get the new wording. Across every tool, only five uses of "push" remain, each on purpose: the guardian's internal checkpoint name, the two regexes that read older grading logs, and a sandbox quiz's answer text. The `--push` flags are #493 and #494.

### Changed
- **Course-build messages say "update Canvas", not "push" (2.12.5, #483, course-build family).** `canvas_sync`, `blueprint_sync`, `course_mirror`, `course_homepage_build`, `canvas_quiz_questions`, `course_quality_check` and `blueprint_exception_report` now say "Nothing to update — all files match Canvas", "Updated 3/3 files in Canvas", "Update summary (required):", "Will update:" and so on. New `.canvas/push_log.md` entries are headed `## [UPDATE]` (older ones keep `[PUSH]`; nothing reads them back), and the Blueprint log says `[BLUEPRINT UPDATE]`. The syllabus entry's note in the mirror index changes once on each course's next refresh. The `--push` flags are unchanged: #493 adds `--update` as an alias, and #494 removes `--push` in 3.0.0. The retired-word guard (#479) now also catches "pushable", and "pre-push" when it doesn't mean the git hook.

### Changed
- **Type `update canvas` to confirm a grading write, not `push` (2.12.4, #483).** `grader_push` (all three prompts), `grader_push_comments`, `grader_standing`, `grader_correct` and `grader_letter_comments` now ask for `update canvas`, the instructor's own words for it. It is still case- and space-tolerant and still refuses piped input (HG-5, #241). Typing the old `push` aborts and writes nothing. The guardian's approval pop-up says "Grade update gate" instead of "Push gate". New `.push_log.md` lines say `… updated on assignment …` instead of `… pushed to assignment …`. Both wordings are read, so an earlier log still skips rows already sent and `--retract` still finds earlier comments. The file name `.push_log.md` is unchanged. (This should have been a minor, not a patch: instructors see the new phrase. No automation breaks, since piped input is refused and agents use `--yes`.) The example feedback heading in `--help` reads `# KEY · 4 · UPDATES · HOLD_HOURS` (the tool reads only the trailing `HOLD_<WORD>`; the middle word was never parsed).

### Changed
- **Grading messages say "update grades in Canvas", not "push" (2.12.3, #483, grading family).** `grader_push`, `grader_push_comments`, `grader_standing`, `grader_correct`, `grader_letter_comments`, `grader_consensus`, `grader_export`, `grader_fetch` and `grader_fetch_resubmissions` now say what changed and where: "Update grades and comments in Canvas", "Nothing to send to Canvas", "Updated 5/6 in Canvas", "Update standing in Canvas". Unchanged on purpose: the word an instructor types to confirm is still `push` (the HG-5 review gate), the `.push_log.md` ledger lines and the regexes that read them back (so earlier logs still skip rows already sent), the `· PUSH ·` feedback-heading token, and the tool and flag names. A new test pins each writer's typed confirmation word. The course-build and install/update families follow in their own PRs.

### Changed
- **Tool messages say "course folder", not "course repo" (2.12.2, #482).** `cb_update`'s run header, flat-layout notice, `--multi-course` help and token hints, `cb_secure_token`'s global-file header, the guardian's credential-file refusal and `merge_cleanup --help` now use the glossary's word. The course AGENTS.md pointer block says "the course folder's own git repository" where it really means git; each course picks that up on its next `cb_update`, since the block heals itself. The retired-word guard (#479) now allows no "course repo" in tool strings.

### Changed
- **Tool messages say "local only", not "Zone 2" (2.12.1, #481).** The guardian's refusals, the FERPA pre-push guard's `PUSH BLOCKED` line, `cb_update`'s pattern-count report and `grader_setup`'s checklist now use the glossary's word. Two labels said "Zone" where the data has no names, so they now say **AI-readable**: `grader_fetch_gradebook`'s de-identified export, and the resubmission report footer, which wrongly said "Zone 2". Identifiers like `load_zone2` are unchanged. The retired-word guard (#479) now allows no "Zone 1" or "Zone 2" in tool strings.

### Changed
- **The course's local-only pattern file is now `.claude/local_only.txt` (2.12.0, #480).** It was `.claude/ferpa_zone2.txt`; the glossary's word is **local only**, not "Zone 2". No course loses a pattern on the way. The guardian and the FERPA pre-push guard read the new name **and** the old one, and combine them (a line in both counts once). `cb_update` (and `cb_flatten` in the flat layout) **copies** the old file to the new name and **keeps the old file**: each copy of a course folder has its own toolkit, and one on a toolkit older than 2.12.0 reads only the old name, so a committed rename would silently drop the course's own patterns there. Commit both files and edit `local_only.txt` from now on. Deleting the old copy is left to a later release. If the two files differ, nothing is changed and the report says so. Flat-layout updates now print the pattern count too, naming the file(s) it came from. Messages, AGENTS.md, the grading skill and `docs/UPGRADING.md` name the new file, and the glossary gains **Local-only list**. Minor, not patch: a file instructors edit in every course folder changes name.

### Added
- **A guard against retired glossary words in tool strings (no version bump, #479).** `lib/tests/test_retired_glossary_words.py` scans every string in `lib/tools/*.py` except docstrings for words the glossary retired: "Zone 1", "Zone 2", "course repo", and "push" for a Canvas write ("git push", "pre-push" and `--push` don't count). Today's 162 uses are an allowlist per tool. A new use fails and names the glossary term to use. A rename that removes uses must lower its count in the same PR, so the list can't go stale. The test also checks that every retired word is on a glossary *Avoid* line. Tool and flag names and the `.claude/ferpa_zone2.txt` filename are out of scope (#480, #483).

### Added
- **A starter glossary map in every course folder (2.11.3)** — the constitution told each course to keep a `GLOSSARY-MAP.md` listing the toolkit's glossary and its own, but nothing wrote one, and nothing said where a course's own words should go. `cb_update` (nested layout) and `cb_flatten` (flat layout) now write `GLOSSARY-MAP.md` at the course root once, linking the toolkit's glossary where it actually is in that layout (`knowledge/glossary.md` flat, `canvas-toolbox/knowledge/glossary.md` nested). `cb_init` writes it too for a fresh nested install. A map the course has edited is never touched; a map that is still the untouched starter for the other layout (a nested course migrated to flat) is rewritten so its link works, and an edited map that still links `./canvas-toolbox/` is flagged `stale-link`. A flat course already installed gets the map on its second update after this release (the first runs the old `cb_flatten`). A course's own words go in `GLOSSARY.md` at the course root, not in `knowledge/glossary.md`, which a flat-layout update replaces every time. The glossary gains **Course glossary** and **Glossary map**; AGENTS.md's rule names both paths.

### Fixed
- **Course home page can be created, and updated in a course with students (2.11.2, #471)** — `course_homepage_build.py --apply` sent no page title, so in a course with no front page yet Canvas refused with HTTP 400 (`title cannot be blank`). It now sends a title only when creating one: `--title`, or "Home" by default. An existing front page keeps its title unless `--title` is passed, because renaming a Canvas page changes its URL and breaks links to it. New `--allow-enrolled` passes the instructor's say-so to the course guard, which before had no way to allow updating the home page of a published course with enrolled students. A refused update now prints Canvas's own error message instead of only the HTTP status.

### Fixed
- **Safety hooks find a Python that runs, on Windows too (2.11.1, #467)** — `grade_guardian` and the FERPA pre-push guard both launched a bare `python3`. On stock Windows that name is the Microsoft Store stub, which prints an install prompt and exits 49: the guardian was silently off (49 is a non-blocking exit, so every tool call went through), and every `git push` was refused with the stub's message instead of the FERPA check. Both hooks now try `python3`, `python`, `py`, then `uv run --no-project python`, and run the first that starts (uv is probed too: with no interpreter it exits 2, the guardian's deny code). With no working Python the guardian exits 1 with a message (visible, never bricks a session) and the pre-push hook refuses with `PUSH BLOCKED: … found no working Python`. `ensure_hook` now upgrades a hook that is exactly one of the toolkit's old bare-`python3` lines (the `sh -c` form, and the earlier direct form from July 2026), so the next `cb_update` fixes existing installs; any other guardian hook is still left alone. The pre-push hook already reinstalled itself when its body changed.

### Added
- **The AI coding loop, and the repo set up for its skills (no version bump).** `knowledge/ai-coding-loop.md` condenses NetworkChuck's "How to Actually Code with AI" with Matt Pocock and his public skills into the loop this toolkit follows (grill → spec → tickets → test-first → review by merge danger → retro), mapping each step to the Toyota and HERMES practice it serves. `.github/CONTRIBUTING.md` → Agent skills and `docs/agents/` hold the skills' setup (GitHub issues, the five default triage labels, decision records in `docs/architecture/`); AGENTS.md gets a one-line pointer for maintainers. The glossary gains a **Changing the toolkit** group (spec, ticket, tracer bullet, merge danger, one-way door, blast radius, two-question review, review finding).

### Added
- **A project glossary, and the rule to stay inside it (2.11.0).** `knowledge/glossary.md` gives each of the toolkit's words one meaning, with an *Avoid* list for the rest. It came out of a grilling session that checked each term against the code. It separates a **de-id code** (one per student) from a **de-id key** (one per batch); a **Course Section** (S1, S2) from Canvas's own **Section**; and the **user** (an instructor or TA) from a **Canvas user ID** (always a student). The numbered FERPA zones become **AI-readable**, **local only** and **named working file**, and "push" becomes **update Canvas** / **update grades in Canvas**. A **Canvas** group holds Canvas's own words as Canvas's screens show them (Module, Requirement, Available from / Until, Posting policy, Display grade as, and more), and **Excused** replaces "exemption". It ships to course folders with `knowledge/`; a root `GLOSSARY-MAP.md` lists it. AGENTS.md → Working style gains two rules. **Work starts from a user story** (As an instructor or TA, I want…, so that…). **Stay inside the glossary**: a new concept gets its glossary entry in the same PR that first names it. The PR template gains a matching checkbox, and AGENTS.md's Domain terms table becomes a pointer to the glossary. AGENTS.md's own FERPA section now uses the new words (local only, named working file, delivery details, user); the tools, `.claude/ferpa_zone2.txt` and other docs keep the old ones until each is renamed. Minor, not patch: a new constitutional rule binds every course's agent.

### Fixed
- **`exempt_by_date` actually excuses now (2.10.4)** — the tool sent `submission[excused]`, which Canvas ignores while still returning 200, so every run reported success and excused nothing. It now sends the write key `submission[excuse]` and checks the response's `excused` field; an item Canvas didn't excuse prints ✗ and the run exits 1 (same for `--undo`).

### Added
- **`exempt_by_date --assignment-ids 123,456` (2.10.4)** — excuse only the named assignments (e.g. a student who earned out of specific milestones), not everything before a date. An id that isn't a published, dated assignment in the course, or an empty list, is refused before any write.

### Fixed
- **Course guidance runs the token check project-scoped and explains `unreachable` (2.10.3)** — the pointer block every nested course AGENTS.md carries told agents to run a bare `uv run python canvas-toolbox/lib/tools/cb_update.py` from the course root, which can miss the toolkit's `python-dotenv`, never read `.env`, and report a token problem that isn't one. Both commands in the block now use `uv run --project canvas-toolbox`. The block also listed only `valid`/`REJECTED`/`no-token`, so an agent seeing `unreachable` under a Codex-on-Windows sandbox (no network by default) blamed the token; it now says `unreachable` is a network failure, not a token rejection, and links the Windows lesson — as does `cb_update`'s own `unreachable` hint. Existing course repos pick the new wording up on their next `cb_update` (the block self-heals).

### Fixed
- **`grader_correct` on letter-scheme assignments (2.10.2)** — Canvas keeps an entered number as `score` and shows `grade` in the assignment's own scheme (3.0 comes back as "Strong"), but the read-back compared the entered number with that letter and reported a false MISMATCH after a correct write, and the plan labelled every raise or lowering "changed" instead of UP/DOWN. A plain number is now held against `score`; letters, complete/incomplete and percents against `grade`, as before. Tests: `test_grader_correct.py`.

### Fixed
- **`grader_push` "already pushed" log check works again (2.10.1)** — since v0.60.0 a grade push is logged as `grade <before> → <grade>`, but the check still looked for `grade <grade>`, so it never matched and a re-run relied on Canvas's "already graded" gate alone. Both log formats are recognised now. The skip applies to a default push only: `--force`, `--comments-only` and `--regrade` re-use logged keys on purpose and keep their own guards, and the dry-run banner counts only keys actually skipped.

### Changed
- **New Quiz content push is now ON by default (2.9.0)** — `canvas_sync --push` and `sync_to_new` write New Quiz settings and question items out of the box; no env flag needed. Opt out with `CANVAS_SYNC_ALLOW_NEWQUIZ_WRITE=false` (dates still push). Deleting items stays separately opt-in (`CANVAS_SYNC_ALLOW_NEWQUIZ_DELETE=true`). Stimulus/Bank/BankEntry items remain read-only. Fixture coverage is still only true-false/choice/essay/numeric of the 12 writable types.
- **Daily update check that asks (2.7.1)** — the toolkit staleness check runs daily (was weekly), the notice now tells the agent to ask the instructor before updating, and a known-behind verdict keeps being reported (local compare, no network) until the clone actually moves. Constitution rule: never update silently or mid-task.
- **Single-course scope + source-of-truth guidance (2.5.0, #444, #445)** — one course = one folder = one `.env` = one IDE window, now in the README, the constitution, and the `course-build` skill; edit through the toolbox and `--pull` after any Canvas-side edit; push the finished course to Master as a preserved second source of truth; agent rules for recovering from a dropped connection without duplicating writes (lesson L34). Guidance only; the enforced session lock and retry logic stay tracked in #444 and #445.

### Fixed
- **`module_settings_sync` is guarded like every other writer; `--yes` for confirmed callers (2.7.2)** — the tool wrote module prerequisites and completion rules to ANY course after a typed `APPLY`, with no course guard. It now calls `canvas_course_guard.enforce()` (write mode on `--apply`), so a live course or Blueprint child is refused unless `--allow-enrolled` is passed on the instructor's explicit say-so. New `--yes` skips only the `APPLY` prompt, for a caller that has already shown the plan and had the instructor confirm it (the desktop app's confirm sheet); it never skips the guard. **Behaviour change:** applying to a live course now needs `--allow-enrolled`.
- **De-id redacts GitHub/Gist/Colab URL handles (2.3.3, #396)** — every de-id adapter now replaces `github.com/<user>/…`, `gist.github.com/…`, Colab gist/github links, and `*.github.io` URLs with `[LINK REDACTED]`; a handle is often a real name and is not a roster entry, so the roster pass never caught it. `grader_name_leak_check` now flags any that remain (counts only, exit 2).
- **`grader_fetch` builds `.deid_master.csv` when missing (2.3.3, #395)** — via `build_deid_master.py`, credentials passed in the environment; prints the exact command if the build fails.
- **`assignment_spec.md` captures sibling module pages (2.3.3, #398)** — other `.html` pages in the task page's directory (project / discussion / intro), each with its source URL, capped at 8; `--no-sibling-pages` turns it off.
- **Migration records capability approvals; bug reports drop folder names (2.3.2, #420, #429)** — `migrate_nested_to_flat.py` now records approvals for the packages it installs (the instructor already ran those tools), so the first flat `cb_flatten --pull --apply` no longer stops at NEEDS APPROVAL for all three; later capability growth still hits the gate. `cb_report_bug` bundles only where the cwd sits (`~/…`), not the folder names under it.
- **`submit_on_behalf.py` (2.3.1)** — loads credentials via the shared `_env_loader` (so the `~/.canvas` token is found) instead of a bare `.env` read that reported "Missing Canvas credentials".

### Added
- **A TA can be the human reviewer, and the comment says so (2.10.0)** — HG-5's gate is a human who read the work and the draft; the instructor decides who that may be. When a TA the instructor has authorized does the review, push with `--disclosure ai-ta` (`— AI drafted, TA reviewed`), `hybrid-ta` or `script-ta`. The review, the two approvals and the tools are unchanged; the tag never says the instructor reviewed when a TA did.
- **Session course lock (2.7.0, #444)** — `canvas_course_guard.enforce()` now refuses a write to any course id not declared in the folder's `.env` (`CANVAS_COURSE_ID`, `MASTER_/BLUEPRINT_/S#_COURSE_ID`); reads warn only. Explicit per-id override: `CB_COURSE_SWITCH=<id>`. Applies to every tool that already calls `enforce()`. Also refuses writes (warns on reads) when the IDE was opened on a folder that contains several course folders.
- **`cb_secure_token.py` (2.6.0, #447)** — moves `CANVAS_API_TOKEN` + `CANVAS_BASE_URL` from a course `.env` into `~/.canvas/config` so the agent never holds the key. Dry run by default; verifies the token (`/users/self`) before changing anything; deletes the keys from `.env` (CRLF and other lines untouched); refuses to overwrite a different global value without `--replace`; `chmod 600` on Mac/Linux, `icacls` on Windows. Also stops `global_config_problems()` false-warning on Windows, and adds a macOS + Windows CI job for the credential tests.
- **`grader_setup.py` + `cb_init.py --grading` (2.4.0, #440)** — the grading on-ramp. One idempotent pass checks the Canvas token, installs the guardian hook, shows FERPA Zone-2 coverage, creates `grading/` with its own `.gitignore`, builds `.deid_master.csv` when missing, and reports the voicing profile and grading-package approval; one plain line per step, no names. Dry-run by default, `--apply` writes. The grading skill now recognizes intent phrases ("I want to grade", "set up grading", "help me grade", "push grades", …) and runs it first. `cb_init.py --grading` runs it at install time. Capability approval is reported, never performed — that stays with `cb_flatten`'s consent gate.
- **`grader_correct.py` (2.3.0, #434)** — sanctioned writer for instructor-directed grade
  corrections to already-graded work. Explicit `user_id,new_grade[,comment]` CSV, user_id-only
  old → new preview, `--allow-change` to overwrite an existing grade (up or down), supersede-safe
  comments, Test-Student/inactive refusal, a ledger of old/new values, and post-write
  verification against Canvas. `grade_guardian` asks for a click on `--push`.

**A course's `grading/FEEDBACK_VOICE.md` can be committed (2.2.2).** The `grading/.gitignore` that `build_deid_master.py` writes is `*`, which silently hid the voice profile the `voicing` skill says to commit (found by itm327-master, which force-added it). New courses now get a `!FEEDBACK_VOICE.md` exception for that one instructor-authored file; every name-bearing artifact stays ignored, and a test checks both with `git check-ignore`. Existing `.gitignore` files aren't rewritten, so the `voicing` skill now tells the agent to check and add the line.

**`voicing` learns from the instructor's edits (2.2.1).** After comments are edited and synced back, the skill now extracts the patterns (cut words, shortened phrasings, moved dials), routes each to the course or instructor layer, and writes it only after the instructor agrees. Patterns go in, never student names, scores or quoted text. Learned voice lives in the voice files, not the course `AGENTS.md` learning section.

**`voicing` loads a two-layer voice: instructor + course (2.2.0).** The same dial settings,
banned phrases and poka-yoke were copy-pasted across the DS250 / ITM327 / DS460 profiles.
The skill now reads `~/.canvas/FEEDBACK_VOICE.md` (the instructor layer, new
`INSTRUCTOR_VOICE.template.md`) first, then the course's `grading/FEEDBACK_VOICE.md`, which
wins on conflict; either alone still works. Adds a "promote shared rules" step so the
agent moves the repeated sections up for the instructor. The file is deliberately not
`~/.canvas/config`, which stays credentials-only.

**`cb_report_bug` redacts Windows home paths (#429).** The bundled cwd leaked `C:\Users\<name>` because only `/Users` and `/home` were handled, and `getpass` isn't the profile owner under the Codex sandbox. Also documents the Codex-on-Windows network + `UV_CACHE_DIR` prerequisites (learned note + README).

**`peer_review_assign.py --only-user-ids` for late submissions (#424).** Creates only the
missing pairs involving the named students (they review their groupmates, groupmates review
them); other groups and pairs are untouched. Counts-only output and the dry-run /
`--apply --allow-enrolled` gates are unchanged.

**`grade_guardian` no longer blocks read-only use of toolkit scripts; `peer_review_assign.py --list-group-sets` (#423).**
The run-catch exempted toolkit scripts only when the `*.py` token's TEXT contained
`/lib/tools/`, so a bare `peer_review_assign.py` (a mention, or a shell sitting in
`lib/tools/`) was read, matched its legitimate submission-comment write, and denied as
"writes grades directly". It now exempts by where the file RESOLVES — an identically named
script outside `lib/tools/` is still blocked. New read-only `--list-group-sets` finds the
`--group-set-id` without scripting.

**`student_quiz_time_extension` can grant extra attempts (#421).** New `--extra-attempts N`,
`--manually-unlock`, `--extend-from-end-at MINUTES` (same `/extensions` endpoint). They
require `--quiz-id` (never course-wide), work on untimed quizzes, and `--multiplier` is now
optional when one of them is given. `accommodations` skill documents the highest-vs-latest
score-keeping caveat.

**`grader_push` accepts numeric / percent grades on `letter_grade` assignments (#417).**

`validate_grade_for_grading_type` (#99) allowed only the 13 standard letters for a
`letter_grade` assignment, so every score on a custom-scheme assignment was refused
(`'2.5' is not a recognized letter grade`) — including the toolkit's own
`grading_scheme_setup.py --preset performance-tiers`. Canvas reads a bare number as points and
`NN%` as a percentage on a `letter_grade` assignment and maps the score through the attached
scheme, so numbers are now legal there (regex, not `float()`, so `nan`/`inf` stay refused);
junk like `E`, `P`, `2.5.1` and `1e3` is still refused. `grader_reidentify` reuses the same
validator, so its earlier warning is fixed too. It failed safe (nothing reached Canvas), but
blocked grading. Three new tests. Version 2.1.8.

**`github_actions_setup.py` falls back to `~/.canvas/config` for a blank token or base URL.**

The helper that saves Canvas settings as GitHub Actions secrets read only the course `.env`, so
an install that keeps its token in the per-user `~/.canvas/config` (the file the toolkit rotates
the token in) failed with "missing CANVAS_API_TOKEN" even though every other tool worked. A blank
`CANVAS_API_TOKEN` or `CANVAS_BASE_URL` now falls back to that file; the course `.env` still wins,
and `CANVAS_COURSE_ID` never falls back (enforced in the helper, not just by the loader). The
dry run now prints where each value comes from (`<- ~/.canvas/config` or the `.env` path),
never the value. 4 tests; the suite now ignores the developer's real global config. Version 2.1.3.

**Grading runs on the instructor's own AI subscription — the `grading` skill now says so, and `grader_grade.py` points there (#402).**

A faculty member on a FERPA-covered enterprise ChatGPT account asked the agent to grade
de-identified submissions "without sending them to an AI provider," and it refused. The skill's
step 1 sent it to `grader_grade.py`, which calls the Anthropic API (a vendor outside that
agreement) and needs a key faculty don't have; the keyless session path was documented only in
`canvas_grader.md`, so the agent read "grade it" as "use an external provider." The skill now
has a "How grading runs" section: the session's agent *is* the grader (desktop app or IDE
extension, no API key, data stays in the course folder), `grader_grade.py` is not for faculty,
and "no AI provider" means no service beyond the session. `grader_grade.py` also names the
keyless path when `ANTHROPIC_API_KEY` is missing and prints a startup note that it sends text to
the API. Local-model grading stays unsupported. 2 tests. Version 2.1.2.

**`COURSE_AUDIENCE=faculty`: a documented setting for faculty-only courses enrolled under the Student role (#403).**

A course whose participants are faculty still reports them to Canvas as student enrollments,
so `canvas_course_guard` called them "enrolled students" and pointed at section-ID advice that
doesn't apply. Set `COURSE_AUDIENCE=faculty` in the course's `.env` (documented in
`.env.example`) and the guard explains the context instead: "Faculty-only course … the
Student-role enrollments are faculty, not students. Write safeguards are unchanged." It is
**wording only**: the verdict, the write refusal and `--allow-enrolled` are untouched —
faculty-only never authorizes a write by itself — and a Blueprint child keeps the stock
text because that risk is content propagation regardless of who is enrolled. 5 tests.
Version 2.1.1.

**`grader_push --push` is now a review-first draft by default (minor).**

Pushing grades and comments to a live course now holds the assignment on MANUAL posting
first, so faculty see the work in SpeedGrader before students do. Previously an
AUTOMATIC-policy assignment (the Canvas default) made everything student-visible the instant
it was written. `grader_push` calls the new `grader_post_policy.ensure_review_hold()` before
any write: AUTOMATIC is switched to MANUAL and verified by read-back (previous policy
recorded in `.canvas/`), already-MANUAL is left alone, and an unreadable policy or a hold
that doesn't stick **aborts the push with nothing written** (fail closed). Release with
`grader_post_policy.py --release --apply`; abandon with `--restore --apply`. Opt out with
`--publish-now` (or `--post`, which releases immediately) — an explicit instructor choice.
`grade_guardian` now prompts the instructor to click before `--release --apply`, the one step
that makes grades visible. `--release` is deliberately NOT added to `CONSTITUTIONAL_WRITERS`
(it writes no grades or comments; the regression test would correctly reject the label).
The end-of-push MANUAL-policy notice now reads as the expected next step, not a warning.
Tests: 5 for `ensure_review_hold`, 4 for the `grader_push` wiring, 1 for the guardian prompt.
Version 2.1.0.

**`grader_post_policy.py`: review-first drafts — hold grades hidden, then release and restore.**

`grader_push` on an AUTOMATIC posting policy (the Canvas default) makes every grade and
comment student-visible the instant it is written, and nothing in the toolkit could change
the policy or warned about it. New tool `grader_post_policy.py` (grading package, dry-run by
default, `--apply` to write, `canvas_course_guard` before any write): `--status` (read-only:
policy, recorded hold, count of graded-but-hidden submissions), `--hold` (switch to MANUAL
and record the previous policy), `--release` (post graded work via GraphQL
`postAssignmentGrades`, then restore the recorded policy), `--restore` (put the policy back
without posting). Verifies by read-back after every policy write; if posting fails the
policy is NOT restored so the work stays hidden. Counts only on the console; the state file
holds course id, assignment id and one boolean. Writes no grades or comments, so it is
registered `canvas_content_write` / `approval: always` and is deliberately NOT added to
`CONSTITUTIONAL_WRITERS` (maintainer decision: it controls student visibility of grades).
Grading skill gains a "Review-first draft" section. 29 unit tests. Version 2.0.22.

**New Quiz API completeness gaps closed: settings whitelist, item-type fixture coverage, hot-spot media endpoint (#364).**

Follow-up to the New Quiz content-sync work above. `_push_newquiz_content()`'s
settings whitelist was silently dropping `multiple_attempts`, `result_view_settings`,
and `filter_ip_address` — all documented, pull-captured fields an instructor could
edit in a local sidecar and see no-op on push, no error. Now pushed correctly
(sandbox-confirmed): `multiple_attempts`/`result_view_settings` as individually
form-expanded nested keys, `filter_ip_address` as a flat key.
`quiz_settings.filters.ips` is deliberately left out — sandbox-confirmed the write
silently no-ops on Canvas's side regardless of encoding tried (form bracket-list,
JSON array, JSON string), so pushing it would report success while discarding the
value.

**Also found and fixed while verifying the above against live sandbox data:** every
boolean in the settings whitelist (not just the new fields) was form-encoding as
Python's `str(True)`/`str(False)` — capitalized `"True"`/`"False"` — which Canvas
reads as truthy in both cases, silently flipping any pulled `False` to `true` on
push. Confirmed live before the fix (an untouched `False` field came back `true`
after a push) and after (came back `false` correctly).

`sandbox_new_quiz_fixtures.py` now covers all 12 documented writable
`interaction_type_slug` values (previously 4: true-false/choice/essay/numeric) —
added multi-answer, matching, categorization, ordering, rich-fill-blank,
file-upload, formula, and hot-spot, each sandbox-verified to create and round-trip
correctly. `hot-spot` uses a placeholder `image_url`, not a real uploaded asset.

New lessons in `canvas_api_lessons_learned.md`: L28 (the settings-push findings
above) and L29 — `GET .../items/media_upload_url`, an undocumented presigned-S3-URL
endpoint for hot-spot media with a 2-minute upload window, discovered and probed but
not yet consumed by any tool.

The open `student_analysis` reporting bug (`grader_fetch_nq_responses.py`) is
unchanged — still needs a live Test Student attempt cycle or a Canvas support
ticket, tracked separately on #364 item 4.

**New Quiz API: confirmed `/api/quiz/v1` supports content writes, sandbox-verified — production sync push opt-in (`CANVAS_SYNC_ALLOW_NEWQUIZ_WRITE=true`).**

New Quizzes were documented in this project as having "no content/settings write
support via the API at all — a platform ceiling." That was wrong: Canvas documents
quiz CRUD and QuestionItem CRUD under `/api/quiz/v1`, confirmed with a sandbox probe
(`new_quiz_crud_probe.py`) that creates, reads, updates, and deletes both a quiz and
a QuestionItem end to end. `canvas_sync.py --pull` now tracks a sidecar hash so a
locally-edited New Quiz sidecar is picked up as a push candidate; `--push` reconciles
settings and QuestionItems (matched by Canvas ID first, exact title second — a
re-bound/copied course still updates instead of duplicating), additive/update-only by
default, with deletion separately opt-in via `CANVAS_SYNC_ALLOW_NEWQUIZ_DELETE=true`.

**Content push itself is opt-in** (`CANVAS_SYNC_ALLOW_NEWQUIZ_WRITE=true`, default
off) — sandbox CRUD is verified, but only 4 of 12 documented writable item types
have fixture coverage, and the reconciliation logic had no unit tests independent of
the sandbox before this. Without the flag, `--push` still pushes assignment dates
(unchanged behavior) and prints why content was skipped. New tests cover the gate
itself and the matching/create/update/delete branching via mocked `_get_new_quiz`/
`_newquiz_write`, including a guard against ever reaching a real `requests.patch`
call in a unit test.

New sandbox-only tools: `new_quiz_crud_probe.py` (narrow CRUD validation, not the
production writer) and `sandbox_new_quiz_fixtures.py` (seeds/tears down a marked New
Quiz with true/false, choice, essay, and numeric items for sync development).
`grader_fetch_nq_responses.py` now authenticates its report-download request and
surfaces a Canvas JSON error body clearly instead of misreporting it as malformed
CSV — the underlying `student_analysis` report generation itself remains unresolved
(`The specified resource does not exist`; tracked separately, not yet root-caused).

Also corrected: `canvas_shell_create.py`, `canvas_quiz_questions.py`,
`_course_rebind.py`, the `course-build` skill, and `canvas_api_lessons_learned.md`
(L8) no longer claim New Quiz content has no write path at all — they now point at
this sync workstream instead.

**`local_feedback_join.py` — grade a course with no Canvas API, without the roster ever reaching an LLM (#339 Phase A).**

Some courses run on another LMS entirely (Brightspace/D2L) with no API and no export
— inputs are local-only: the instructor's notes/posts as files, and a roster CSV.
The existing Canvas de-id/re-id pipeline (`build_deid_master.py` → `grader_deidentify_*.py`
→ `grader_reidentify.py`) has no fetch step to hook into for a course like this. New
tool covers the re-identify HALF, matching `grader_reidentify.py`'s exact boundary:
reads a D2L Classlist roster CSV in-process, joins names into agent-drafted,
code-keyed results at output time. The roster's own id column plays the same role
`user_id` does elsewhere in this project's FERPA convention — no separate deid-master
file needed.

First name only by default; "First L." only for students who actually share a first
name (computed against the whole roster, so a student's display name never changes
run to run based on who else has results this time). The tool's own console output —
dry run and `--apply` alike — never prints a name; the joined text exists only in the
file `--output` writes. An unmatched results code (no roster match) refuses the whole
run rather than writing a partial join.

**Splitting the source files (a mixed discussion export by its per-student separators,
or renaming already-per-student submission files to codes) is deliberately NOT built
here — Phase B, follow-up comments on #339.** Also confirmed and documented: no new
`grade_guardian` awareness was needed for this (its Canvas-write bypass detector
requires an HTTP write verb AND Canvas-specific submission/grade-endpoint context — a
purely local script never matches either), and the existing `.claude/ferpa_zone2.txt`
extension point (#278) already covers non-Canvas name-bearing files generically, once
declared.

**Opt-in scheduled peer-review pairing for advanced users (#354).** Adds a
timezone-aware scheduler around the existing idempotent peer-review pairing
tool, course-owned YAML configuration and GitHub Actions templates, and an
advanced-user setup skill. The workflow is not installed automatically; it
starts in dry-run mode and requires an explicit repository-variable opt-in for
scheduled Canvas writes.

**`--approve`/`--approve-all` now require an interactive terminal (#343).**

`cb_flatten.py --apply --approve-all` had no technical control distinguishing a
live-human-approved invocation from an unattended/scheduled one — approval was gated
by a documented norm only (an agent must relay the summary and get real confirmation),
never checked in code. Closed the same way `grader_push.py`'s HG-5 gate already closed
an identical hole (#241): `check_capability_consent()` now refuses `--approve`/
`--approve-all` on any capability growth when `sys.stdin.isatty()` is False, rather
than silently downgrading to a no-op or (worse) silently approving. Only fires when
approval is actually being claimed on real growth — a routine unattended
`cb_flatten.py --apply` with nothing new to approve is unaffected, and the normal
interactive path (agent-in-chat relaying to the instructor, approved at a real
terminal) is unchanged. No scheduled/cron invocation path exists in canvas-toolbox
today, so this was latent, not exploitable — closed ahead of Claude Code's own
scheduling tooling making an unattended `cb_flatten`/`cb_update` run a plausible
future feature.

**`canvas_shell_create.py` — place an already-existing item into modules, incl. 2+ at once (#355).**

Follow-on gap from #349–#351: module placement only ever fired inside `create_shell()`'s
success path, once, at creation time. Two real problems this closes: `--module-id` is now
repeatable (`--module-id 111 --module-id 222`), so the same item can be placed into 2+
modules — a confirmed real case (an assignment living in both a weekly module and a
dedicated per-project module simultaneously); and a new `--place <kind> --title "..."
--module-id <id>` mode places an already-existing item without creating anything, for
when the item's module wasn't decided at creation time.

Also fixes the "already exists" short-circuit: re-running `--draft ... --module-id X`
against an item that already exists used to print "already exists — nothing to do" and
return immediately, silently ignoring `--module-id` on that run. It now places the
existing item into the requested module(s) instead (idempotently — a module the item's
already in is reported, not duplicated).

Sandbox-verified end-to-end (course 427808): created a quiz, placed it via `--place` into
a module, placed it into a second module in the same run (confirming the first was
reported idempotent, not re-added), then re-ran `--draft` create-mode against the now-existing
quiz with a third `--module-id` and confirmed it placed rather than no-op'd. A real
`canvas_sync.py --pull` correctly discovered and mirrored the quiz once per module, matching
how a genuinely multi-module item already pulls today. Deleted afterward.

**`canvas_shell_create.py` extended — page, discussion, module, and assignment-group shells (#351).**

#349/#350 closed the create-vs-update gap for quiz/assignment shells. A follow-up sweep
of `lib/tools/` (documented in `handoffs/parkinglot.md` and `docs/ROADMAP.md`) found the
identical gap in 4 more object types: `canvas_sync.py`'s `_push_page()`/`_push_discussion()`
require an existing `page_url`/`canvas_id`, and no standalone tool created a new Module
or Assignment Group in a live course at all — both existed only inside `sync_to_new.py`'s
whole-course clone. `canvas_shell_create.py` now takes `kind: page | discussion | module |
assignment_group` alongside the existing `quiz`/`assignment`, same shape: unpublished
create, read-back verification, idempotent by exact title, `canvas_course_guard`-gated.

**New empirical finding, caught on a sandbox before this ever reached a real course:**
Canvas's Assignment Groups API is the one endpoint (besides Discussion Topics) that does
**not** accept a wrapped `{"assignment_group": {...}}` body — a wrapped `POST` returns
`200` but silently creates a group named "Assignments" with `group_weight 0`, ignoring
every field sent. Caught by this tool's own read-back-to-verify step doing exactly its
job. **`sync_to_new.py`'s existing `create_assignment_group()` had the same bug**,
shipped and untested since it was written — fixed alongside this PR, with a new
regression test (`test_sync_to_new.py`) pinning the flat payload shape.

**Sandbox-verified end-to-end** (course 427808): created a page, a discussion, a module,
and an assignment group; re-ran each — correctly reported "already exists," created
nothing; placed a page in the new module and confirmed `--module-id` is refused for
`module`/`assignment_group` (neither is ever a module item); ran a real
`canvas_sync.py --pull` in an isolated scratch course and confirmed the new module and
its placed page were discovered and written to the correct local path with the correct
schema, and the new assignment group appeared in `.canvas/index.json` with the correct
`group_weight`. All sandbox objects deleted afterward.

**`canvas_shell_create.py` — create a Classic Quiz or Assignment shell, unpublished (#349).**

`canvas_sync.py --push` only ever `PUT`s: `_push_quiz`/`_push_assignment` require a
`canvas_id` already in `.canvas/index.json` and refuse otherwise. There was no way to
create a new quiz or assignment through the toolkit at all — confirmed on a real course
(m119-master), where the instructor keeps an unpublished "Project # (template)"
assignment specifically to duplicate in the Canvas UI, and had to create three new
reflection quizzes by hand.

New tool takes a small local draft JSON (title, description, points, dates, quiz_type
or submission_types, assignment_group_id), creates the object unpublished, reads it
back to verify, and optionally places it in a module. Deliberately does **not**
duplicate `canvas_sync.py`'s own module-walking file/index-writing logic — that already
works and is more involved than it looks; instead it tells the operator to run
`canvas_sync.py --pull` afterward, which picks up anything placed in a module using the
existing, proven path. Dry run by default, idempotent by exact title,
`canvas_course_guard`-gated.

Caught before it ever reached a sandbox: an early draft built payloads with
form-encoded bracket keys (`"assignment[name]"`) sent as a JSON body — Canvas's JSON
parser doesn't understand that wire format and would have silently dropped every
field. Fixed to nested dicts matching `canvas_sync.py`'s own `_post()`/`_put()`
convention, pinned by a regression test.

**New empirical finding (L26):** a quiz's `points_possible` is derived from its
questions and cannot be set at creation — sent in the payload, `201` comes back, but a
read-back shows `null`. An assignment created the identical way persists the value
exactly as sent. Verified on a sandbox; the tool tells the operator this rather than
claiming a field is set when it isn't.

**AGENTS.md — Toyota Quality Loop promoted to its own no-override principle (P-011).**

Make-AI-Agents (the sister repo this project's behavioral discipline is sourced from)
has moved Genchi Gembutsu / Jidoka / Poka-yoke from an example-driven aside into a
formal, no-override principle — P-011, co-equal with P-001/P-003/P-007/P-010 — with
explicit per-principle behavioral triggers. AGENTS.md's "Working style" section
previously compressed this into one paragraph; it's now its own section, matching the
same full form already shipped in `merge_cleanup.default_course_content()` for course
repos (#317), so canvas-toolbox's own constitution and what it hands to consumers say
the same thing. No behavior change — a documentation/discipline-citation alignment.

**A fresh v2 flat-layout install silently lost real content and skipped real steps a nested install always had (#317 follow-up).**

Found by actually running the bootstrap end-to-end in a scratch directory, not by reading
code — the four pilots that validated #317 all migrated an *existing* nested install, so a
genuinely from-scratch flat bootstrap had never been exercised.

- **`cb_flatten.py`'s "fresh" AGENTS.md write was the bare toolkit constitution** — no
  course section at all, silently dropping the Toyota quality-discipline block, the
  grading pointer, the vendored-tools reminder, and the HERMES Course Context stub that
  nested installs always got via `cb_init.py`'s `step_12`. Restored via one shared body
  (`merge_cleanup.default_course_content`, flat/nested variants) both paths now draw from.
- **`cb_flatten.py`'s own `main()` never installed the `.claude/CLAUDE.md` shim.** Claude
  Code does not read `AGENTS.md`, only `CLAUDE.md` — so a course bootstrapped by
  `cb_flatten.py` alone (before any `cb_update.py` run) had a constitution Claude Code
  would never load at all, not just a missing course section. Now installed as part of
  `cb_flatten`'s own apply flow.
- **`cb_init.py`'s steps 10/11/12 gated on `is_subdir` alone**, conflating "not nested"
  with "the maintainer's own toolkit dev repo." A v2 flat adopter is "not nested" but very
  much a real course — Canvas sync, course `.gitignore`, and AGENTS.md handling were all
  silently skipped. Now gated on `mode` (adopter vs. maintainer), the signal that already
  existed for exactly this distinction.
- `report_pyproject_deps()` now writes a minimal `pyproject.toml` when **none exists at
  all** (never when one already exists — the #327 identity-clobber protection is
  unchanged) — a truly fresh install used to leave a human hand-copying 14 dependency
  strings before `uv sync` could even run.

**`cb_report_bug.py --issue N` — comment on an existing issue instead of filing a new one (#275).**

An agent that keeps investigating after filing routinely finds sharper evidence for
the same defect; until now the only route was a second issue. `--issue N` posts to
the worker's new `POST /comment` instead of `POST /bug` — mutually exclusive with
`--title` (a comment has no title), same client-side scrub, `--dry-run`, and exit
codes. Requires the paired edge-infra worker deploy (below); against the current
production worker this returns 404 until that deploy happens.

**Sister change, edge-infra `workers/bug-intake-worker`:** `POST /comment` accepts
`{issue, body, ...}` and posts a GitHub issue comment — but **only for an issue
number this worker itself filed** via `POST /bug`. Every successful `/bug` now
records `filed:<number>` in the rate-limit KV (no ttl); `/comment` looks it up and
refuses (403) any number it didn't file itself, so the maintainer's PAT stays
scoped to "issues this pipe created," not "any issue or PR on the repo." If the KV
namespace isn't bound, `/comment` refuses outright (503) rather than skip the
check — `/bug`'s rate-limiting still degrades gracefully without KV, as before.
`/bug` and `/comment` rate-limit independently (`rl:`/`rlc:` key prefixes) so
filing a bug doesn't spend the budget for following up on it. **Needs a manual
`wrangler deploy`** in edge-infra before `--issue` works against production.

**`peer_review_summary.py` — per-student peer rating averages from a peer rubric (#331).**

Read-only. Peer assessments are invisible on the submission (only the grading assessment
shows there, L24), so this reads them from the rubric
(`include[]=peer_assessments&style=full`), joins each to its reviewee through the
submission id, and reports per-criterion means plus one overall figure (each criterion as
a share of its maximum, so a yes/no and a 1-5 scale weigh equally). Only
`peer_review`-type assessments count; an assessment by the reviewee themself is reported
as self. Keyed by `user_id`, **points only** — assessor names and free-text comments are
never read into the output — and rows resting on fewer than 3 assessments are flagged.
Optional `--csv`. Verified against real Canvas assessments in a sandbox (grading excluded,
peer counted); also records L24's finding that a second assessment by the same assessor
on the same submission replaces the first. Completes the #331 tool set.

**`peer_review_assign.py` — pair group members as peer reviewers of each other (#331).**

Canvas cannot scope reviewers to a group on an individual assignment (D8), so this creates
the pairings explicitly from a group set — self-signup or instructor-assigned, both read
the same. For each group every member reviews each groupmate (never self); existing pairs
are skipped, so re-running after late submissions or group changes is safe. Leaves out
non-active-student members (Test Student, dropped), skips reviewees who have not submitted
(`--include-unsubmitted` overrides), never deletes pairs, refuses group assignments.
Dry run by default, `--apply` writes and reads back, `canvas_course_guard`-gated
(`--allow-enrolled` on live courses). **Output is counts only** — Canvas returns student
names on the member endpoints and the tool keeps only ids, printing neither. Read paths
checked against a real Canvas sandbox; pairing behavior with real students is
documentation-sourced (no enrolled students available to test). Follow-up:
`peer_review_summary.py`.
**`grade_guardian` no longer denies a write-only command just because a `| tail` follows it (#334).**

The Zone-2 shell check tested `_RAW_READ` and the protected path against the WHOLE
command string, so `python make_grader.py … build/out.js 2>&1 | tail -8` was denied:
`tail` matched as a read and the output path matched as Zone-2, though `tail` only
filters stdin. The credential check beside it was already per-segment; this brings the
Zone-2 check in line without opening a hole.

- Downstream `head|tail|less|more|nl` segments that name **no** Zone-2 path are ignored.
  Still denied: a filter that names the path (`x | tail -n5 .review.csv`), a leading
  `tail file`, `cat`/`open(`/`json.load` anywhere, and reads split across `;` or `&&`.
- `python lib/tools/x.py` (no leading slash) is exempt like `./lib/tools/x.py` — the
  bug-report tool was blocked by the guard it reports on. Same-command exemption as
  before, so `cat lib/tools/x.py; cat <zone2>` remains a known gap of that exemption.
- The denial message now names the matched read verb and path.
- **Follow-up (#338): matching is now per command SEGMENT, aware of quotes and heredocs.**
  A read verb and a Zone-2 path in different steps (`python -c "open('/dev/null')…" &&
  ls build/`) are no longer one read, and a Zone-2 name that is only words in a text
  heredoc (`cat <<EOF | wc -c` / `cat > note.md <<EOF`) is not a read. A heredoc body
  counts as code only when its segment runs an interpreter (`python3 - <<PY`,
  `cat <<EOF | python3 -`). Quoted code is one unit, so a `;` inside it cannot separate
  the path from the read. Indirection stays denied: `f=<path> && cat $f`,
  `for f in <path>; do cat $f; done`, `while read f; do cat $f; done < <path>`, and
  `<path> | xargs cat`. Tightened as it loosened: 18 adversarial must-deny variants and 7
  must-allow variants are pinned in tests.
- Not adopted from the report: exempting `make_grader.py`/`make_tool.py` as sanctioned —
  that would trust arbitrary course-repo scripts inside a FERPA hook; the fixes above
  already let the reported command run.

**`peer_review_setup.py` — create a peer-review assignment with a rating rubric (#331).**

New tool: creates ONE unpublished assignment with peer review (anonymous by default,
manual or `--auto-count N` assignment, optional `--group-category-id`) and attaches a
peer rubric built from a compact spec (`yesno`, `1-5`, `none|some|strong`) that never
grades. Dry run by default, `--apply` writes, idempotent by title (a same-titled
assignment is reported, never edited; a missing rubric is attached on re-run), every
write read back, `canvas_course_guard`-gated (`--allow-enrolled` for live courses),
and reports whether Enhanced Peer Review is on. Only text/upload submissions — Canvas
documents that quizzes/discussions/external tools cannot be peer reviewed but its API
stores the flag anyway (L22). Verified end-to-end on a sandbox. Follow-ups in #331:
`peer_review_assign.py`, `peer_review_summary.py`.

**`grade_guardian`'s bypass-detection regex would not have caught a script mimicking
`grader_quiz_clear_pending.py`'s actual write mechanism.**

An audit of every sanctioned Canvas grade/comment writer's real payload against the
pattern meant to catch bypasses of it found one real gap: a Classic Quiz grade can be
changed WITHOUT ever touching `posted_grade` or an `/assignments/.../submissions`
URL — `grader_quiz_clear_pending.py` zeroes a pending question's score via
`PUT .../quizzes/{qid}/submissions/{id}` with `{"quiz_submissions": [{"questions":
{q: {"score": 0}}}]}`, a shape `_CANVAS_CTX` didn't cover.

- **`_CANVAS_CTX` now also matches `/quizzes/<anything>/submissions`**, mirroring the
  existing f-string-tolerant `/assignments/<anything>/submissions` pattern. A
  hand-written bypass mimicking the quiz-score mechanism is now denied — proven with
  the actual bypass shape run through `evaluate()`, not just asserted.
- **`AGENTS.md`'s constitutional wording corrected.** It named only `grader_push.py`
  and `grader_standing.py` as sanctioned grade/comment writers; `grader_push_comments.py`,
  `grader_letter_comments.py`, `grader_audit_workflow.py --fix`, and
  `grader_quiz_clear_pending.py` are equally sanctioned and are now named.

**`canvas_sync.py --push` unconditionally skipped every field for New-Quiz-backed
assignments, including due/unlock/lock dates (#318).**

Migrating a course from Spring to Fall term, 51 New-Quiz-backed quiz files had stale
due/unlock/lock dates from the old term. Correcting the local `.json` files and running
`--push` reported "Canvas-only: NewQuiz descriptions must be edited in Canvas UI (API
not supported)" and silently acknowledged every one as done — 0/51 pushed. The code
path skipped ALL fields for `item_type == "NewQuiz"`, not just quiz content/settings.

- **`_push_newquiz_dates()`** pushes only `due_at`/`lock_at`/`unlock_at` via
  `PUT /courses/:id/assignments/:id` — confirmed empirically, not assumed: a clean 200
  for 25/25 dated New-Quiz assignments in the reporting course. The restriction is real
  only for the quiz content/settings sidecar (`.newquiz.json` — items, quiz-specific
  settings), which genuinely has no write support in Canvas's New Quizzes API; date
  fields live on the standard Assignment object regardless of quiz engine.
- **Deliberately narrower than `_push_assignment()`** — never sends `description`,
  `submission_types`, or `grading_type`. Those weren't part of what was tested, and
  touching `submission_types` on a New-Quiz assignment shell risks breaking its LTI
  linkage.

**`canvas_course_guard` blocked a due-date push to a course whose term hadn't started.**

A section built before the semester — 25 students enrolled, course still `unpublished`,
nothing visible to anyone — was treated identically to a live mid-term course: hard
`exit(2)` on `--push`. The operator had 60 approved due-date changes and no path that
wasn't "do it by hand in Canvas."

- **New verdict `ENROLLED_UNPUBLISHED`.** The guard already fetched the course object;
  it now reads `workflow_state` from it (no extra call). Enrolled + `unpublished` /
  `created` / `claimed` + **not** a Blueprint child → advisory, `enforce()` proceeds
  without `--allow-enrolled`. Students can't see the course, so enrollment count isn't
  a live-exposure signal there. A published course, or any Blueprint child, still
  hard-stops.
- **`AGENTS.md` carve-out.** "A blocked gate means get the human, not add a flag" now
  says explicitly that an instructor's specific instruction to use `--allow-enrolled`
  for a named operation on a named course *is* getting the human — the agent confirms
  scope and proceeds. The bar is: the agent must not reach for the flag on its own, or
  read a vague "sounds good" as authorization. (An agent had refused a push the operator
  had explicitly and specifically authorized.)
- **First tests for the guard** (`test_canvas_course_guard.py`) — it was safety-critical
  with zero coverage. Covers each verdict, the unpublished carve-out, Blueprint-child
  precedence, override honored, and guard-API-error never blocks.

---

## [1.22.0] — 2026-08-15

**Course dates push — and are verified, because Canvas may silently ignore them (#182).**

`--migrate-from` (#294) made semester migration one command except for course dates, which still needed a manual trip to the Canvas UI. `_course.json` carried `start_at`/`end_at` and `--push` ignored them.

- **`cmd_push` now writes course dates** via `PUT /courses/:id` when they change in `_course.json`.
- **The write is confirmed by reading it back**, and this is the point rather than a nicety. Many institutions enable the account setting `prevent_course_availability_editing_by_teachers`, under which Canvas **returns 200 and keeps the old dates** for a teacher token — the operator who requested this feature hit exactly that ("dates not updated", no error). A fire-and-forget PUT would print *"✓ Course dates updated"* while nothing happened, which is #182's original bug — push claims success, the edit is discarded — reproduced one layer out. When the dates don't stick, the output names the account setting and points at Canvas → Settings → Course Details.
- **`restrict_enrollments_to_course_dates` now round-trips too.** Without it, course dates govern nothing — the term dates win — so setting dates alone can "succeed" and change nothing an instructor can see.
- **Timestamps are compared by instant, not string.** Canvas may echo an equivalent-but-differently-formatted date; a textual compare would report a successful write as a failure and send someone to their admin for nothing.
- **`course_hash` only advances when everything round-trips.** Advancing it after a partial push is what made a discarded edit look clean in the first place.
- `_course_late_policy_hash` → **`_course_pushable_hash`**, now covering late_policy *and* dates. #182's invariant is unchanged: the hash must cover exactly what push writes — too much and an unpushable edit (a course rename) shows as modified forever, too little and a real edit is silently dropped. Both directions are pinned by tests.

---

## [1.21.2] — 2026-08-14

**`grade_guardian` read a docstring as evidence of a grade write (#297).**

A legitimate course-setup script — creating unpublished Classic Quiz mirrors, writing no grades or comments — was blocked. The trigger was a line of **prose in its own docstring**:

> *"the missed-stand-up justification comes in as a Canvas submission COMMENT instead"*

`_CANVAS_CTX` carried a `canvas.*submission` catch-all that matched any line containing both words. The script's documentation of what it deliberately does **not** do was read as evidence that it does, and the operator had to run it outside Claude Code — defeating the point of the hook.

- **Comments and docstrings are stripped before a body is matched.** The run-catch reads source looking for grade-write *code*; prose isn't executable and can't be evidence. Real payload literals (`"posted_grade"`) are kept — only `#` comments and bare-expression docstrings go. Fails open on anything unparseable, so a syntax error or a non-Python file can never quietly disable the check.
- **`canvas.*submission` is replaced** with `/assignments/<anything>/submissions`, which matches the endpoint whether the ids are literal or interpolated in an f-string — the case the catch-all actually existed for — without matching English.

**Deliberately not implemented:** the issue's Option 1 (whitelist by script name) and Option 3 (marker comment). Both are bypass vectors — an agent routing around the guard would name its script accordingly or add the marker. That trades a false positive for a hole in the guard's entire purpose.

*A near-miss worth recording:* the first implementation rebuilt the source from tokens, which re-joined `requests.put(` as `requests . put (` and stopped `_WRITE_VERB` matching — silently disabling the guard completely. All three bypass fixtures passed straight through. The fix blanks spans in place so offsets survive; a test now pins it.

---

## [1.21.1] — 2026-08-14

**The three things a semester migration trips over on the way in (#294 related).**

- **Pull no longer crashes on an empty course.** Canvas sends an explicit `null` for empty rich-text fields, and `.get(key, "")` only defaults when the key is **absent** — a present-but-null passes `None` straight through to `write_text()`. An empty course nulls `syllabus_body`, which is the first thing a semester migration pulls.

  Fixed the whole class rather than the reported instance: the same shape appears in **15 places** across `description`, `message` and `body`, so an assignment with no description, a discussion with no message, or a blank homepage crashed identically. All now use `.get(key) or ""`.

- **A missing `markdown` package now says what to do.** It's a declared dependency, so `ModuleNotFoundError` on `--build` means the vendored toolkit was never synced after a pull — but the bare traceback sends people hunting for a package instead of running `cd canvas-toolbox && uv sync`.

- **A stale-id push failure now names the fix.** Canvas answers a cross-course `PUT` with *"The specified resource does not exist"*, which reads like the assignment was deleted rather than like the ids belong to a different course. Four courses lost time to that before anyone identified it. The error now points at `--rebind` / `--migrate-from` with the current course id filled in — printed **once per run**, since 52 failing assignments would otherwise bury it 52 times.

---

## [1.21.0] — 2026-08-14

**Semester migration: `--rebind` and `--migrate-from` (#294).**

`canvas_id` is course-specific, so pull from course A and push to course B and every write becomes `PUT /courses/B/assignments/<A's id>` → *"The specified resource does not exist."* Four courses hit this in one week — 52, 131, 44 and 71 items — and it recurs three times a year plus on every master→section promotion.

- **`canvas_sync.py --rebind NEW_COURSE_ID`** matches local sync state against the target course and re-points every id. Pages match on `page_url` (a real slug); assignments, quizzes and discussions match on title — exact first, then case/whitespace-normalized. Rewrites both places the id lives: `.canvas/index.json` **and** the markdown frontmatter. Dry-run by default.
- **`canvas_sync.py --migrate-from OLD --to NEW --apply`** has Canvas copy the course (`course_copy_importer`), polls to completion, then rebinds. For the empty-course case, which is the normal one each semester.
- **Ambiguous matches are refused, never guessed.** A duplicate title on either side stops that item and reports it. A wrong remap silently aims every future push — and any grade sync — at the wrong assignment, and nothing surfaces until someone spots marks on the wrong item. Unmatched and unidentifiable items are reported too; nothing is dropped silently.
- **Stale `module_item_id` / `module_canvas_id` are cleared** on rebound entries rather than carried over. They belong to the old course, and a stale id is worse than an absent one because it looks valid.
- **The course guard checks the TARGET**, not `CANVAS_COURSE_ID` — guarding the env var would verify the course you're migrating *away from*. `--migrate-from --apply` is guarded as a **write** (it creates content); `--rebind` as a read.

**Why Canvas does the copying.** Stripping the ids and letting push create fresh was tried in the field and failed 44/44 with *"no canvas_id in index"* — every writer in `canvas_sync` is update-only, and there is no create path. Nor should there be: New Quizzes can't be created or edited through the classic API at all (`canvas_sync` already refuses them with *"Canvas-only: must be edited in Canvas UI"*), and a hand-rolled create path would silently drop them along with rubrics, question banks and file attachments. Both field workarounds — `create_content_migration()` and `.imscc` export/import — independently converged on Canvas's own copy. So Canvas creates the content; the toolkit re-points local state at it.

*Verified against the live DS 460 migration: guard flagged the target correctly, 5 pages matched by slug, and it reported exactly the 52 unmatched assignments named in the issue.*

---

## [1.20.4] — 2026-08-07

**`~/.canvas/config` is now `source`-able, and ad-hoc scripts are told how to load it (#288 follow-up).**

Two field agents independently ran `source ~/.canvas/config && python …` and got nothing. A plain `KEY=value` line sources into a **shell variable**, which no child process inherits — so the token was there and invisible. Both concluded it was missing; one offered to put a token back in `.env`.

The toolkit never noticed because it parses the file directly. The gap only appears for everything *outside* the toolkit — ad-hoc scripts, and course-local `tools/*.py` that read `os.environ` after loading `.env`. Those worked before consolidation and silently stopped afterward. That class of consumer wasn't considered when the migration was designed.

- **The file is written with `export`.** Sourcing now works, and python-dotenv parses the prefix unchanged, so one file serves the toolkit, the shell, and any script that reads `os.environ`.
- **`cb_update` adds the missing prefix to an existing config** (`--apply`), preserving comments and re-asserting `0600`. Idempotent; a commented-out line is left alone.
- **The pointer block gives agents the two-line idiom** for loading credentials in an ad-hoc script, and states plainly that `env | grep CANVAS` showing only `CANVAS_BASE_URL`/`CANVAS_COURSE_ID` is normal — the token isn't exported into a session, and its absence there proves nothing. Both agents treated that output as evidence of misconfiguration.

*Verified end-to-end: `source ~/.canvas/config` → child process sees the token → Canvas returns 200.*

---

## [1.20.3] — 2026-08-07

**Tell agents where the Canvas token actually lives (#288 follow-up).**

A field agent opened a course `.env`, found no `CANVAS_API_TOKEN`, and reported *"API Token: Missing — Canvas is not accessible."* The token was resolvable the whole time; the toolkit in that repo returns it correctly from `~/.canvas/config`. Nothing told the agent that file exists.

Worse, its proposed fix was to add a token back into `.env` — which would shadow the global file and silently reinstate the stale-copy problem consolidation removed. One helpful agent could undo the migration on a repo and nobody would notice until a token rotation.

- The **pointer block** injected into every consumer `AGENTS.md` now states the resolution order (environment variable → repo `.env` → `~/.canvas/config`), says plainly that a `.env` without a token is the *expected* state on a multi-course machine, and forbids adding one back.
- It directs agents to check reachability by running `cb_update` and reading its `token check:` line rather than inspecting files — and notes that `REJECTED` most often means the token needs **accepting** in Canvas settings, since it stays listed as active the entire time it doesn't work.
- The block is self-healing, so every consumer picks this up on their next `cb_update` without touching course-specific content. Verified against a real consumer `AGENTS.md`: detected as stale, refreshed, idempotent on re-run.

*No code changed — the credential path was already correct. What was missing was any way for an agent to know it.*

---

## [1.20.2] — 2026-08-07

**The credential guard denied its own documented escape hatch (#288 follow-up).**

The denial message tells operators to inspect key names with `grep -o '^[A-Z_]*=' <file>`. A field agent ran exactly that, piped to `head -10`, and was blocked — because `head` appeared *somewhere* in the command and the check scanned the whole string. A guard that refuses the command its own message recommends teaches people it's arbitrary, and that's how one stops being respected.

- **The check is now per-segment.** A pipeline/compound command is split on `|`, `;`, `&&`, `||`, and only the segment that actually names the credential file is judged. `grep -o … | head` passes because the only thing reaching `head` is key names; `cat file | head` still blocks because the segment touching the file *is* the raw read.
- **Plain `grep` on a credential file now blocks** unless it's the sanctioned anchored key-name form. `grep '' ~/.canvas/config` prints every line, token included — "it's only a grep" was never safe. This hole predates the segment change; writing the test table is what surfaced it.
- **Content filters count as reads** on credential files: `cut`, `awk`, `sed`, `tr`, `xargs`. `cut -d= -f2-` is precisely how you extract a token. Not applied to Zone-2 files, where the constitution explicitly permits the filtered `grep <code> … | cut -f1,2` verification.
- Legitimate operations stay open: `chmod`, `rm`, `test -f`, `wc`, `ls`, `stat`, and grepping source code for the variable name.

25 cases are now pinned in the suite, covering both directions. The one that would have caught the original bug is the denial message's own text, piped — which is the check I should have written when I wrote the message.

---

## [1.20.1] — 2026-08-07

**`cb_update`'s token check was testing the wrong thing (#288 follow-up).**

Five consumer repos reported `token check: REJECTED` on the same day the operator's `curl` against `~/.canvas/config` returned `200`. The tool was right that *something* was wrong and wrong about what.

`cb_update` is not a Canvas tool and never called `load_env()`. `check_token()` read a bare `os.environ` that nothing had populated — so it **never looked at `~/.canvas/config` at all**. On a clean environment it reported `no-token`; where a stale value happened to be present in the process environment, it reported `REJECTED` against that. The credential it was supposed to be verifying was never sent.

A check that tests something other than what the tools use is worse than no check: it sent an operator to regenerate a working token, twice.

- `check_token()` now resolves credentials through `load_env()` first — the same environment variable → repo `.env` → `~/.canvas/config` chain every tool uses. Verified on a real repo: `no-token` before, `valid` after, same file and same token.
- A test pins that the credential actually reaching Canvas is the resolved one, by capturing the `Authorization` header rather than trusting the returned status.

*Also worth knowing:* `load_env()`'s `__file__`-anchored fallback walks up from `lib/tools/` and finds a **vendored toolkit's own `.env`** before the course root's. Consumers don't normally have one, but a maintainer checkout does — and it silently wins over the global file. If `canvas-toolbox/.env` exists on your machine and carries a token, delete that line.

---

## [1.20.0] — 2026-08-06

**One place to rotate the Canvas token — and the guardrails follow it there (#288).**

Canvas now expires API tokens every 29 days across all institutions. An operator running five course repos was editing five `.env` files a month, and the one they forgot 401'd silently until a grading run failed — which is exactly what happened on 2026-08-06, blocking eight courses.

- **`~/.canvas/config` global fallback**, resolved in `_env_loader.load_env()` — the one function all 90 tools already call, whose docstring anticipated precisely this ("a future improvement, e.g. multi-file precedence, lands in ONE place instead of twelve"). Precedence is unchanged and conventional: environment variable → repo `.env` → global. Demoting the env var, as the issue proposed, would have broken CI and one-off `CANVAS_API_TOKEN=x uv run …` overrides.
- **An empty value counts as absent.** `cb_init` scaffolds a bare `CANVAS_API_TOKEN=` into every new repo; treating that as a value would make each new repo shadow the global file with an empty string and break on day one. A real repo in that state already existed in the field.
- **The global file takes an ALLOWLIST — `CANVAS_API_TOKEN`, `CANVAS_BASE_URL` — and never a course id.** This is the safety property, not an oversight. `canvas_course_guard` (#27) exists because a stale `CANVAS_COURSE_ID` silently sends writes to the wrong course; a global one would manufacture that. An allowlist rather than a denylist because one field repo carries **eight** course-id-ish keys (`S1`/`S2`/`S3_COURSE_ID`, `BLUEPRINT_`, `MASTER_`, `PROTECTED_`, `SANDBOX_`), and missing one means grades in the wrong course. A course id in the global file is ignored *and reported*.
- **Parsed with python-dotenv, not by hand.** `export CANVAS_API_TOKEN="1234~ab#cd"` defeats a naive `startswith()`, keeps the quotes, and truncates at the `#` — each silently, leaving "no token found" while the token sits in the file.
- **`cb_update` migrates the installed base**, which is the whole problem — `cb_init` gets new repos right for free. It detects multi-course from sibling repos (directory names only; it never reads another repo's `.env`), consolidates the token, and **comments out** the local copy rather than deleting it. Idempotent and self-consolidating: run it in any repo, in any order, re-run freely. Single-course operators are untouched — a repo tool writing secrets into `$HOME` needs positive evidence, and the detection fails safe toward "single". `--multi-course` / `--single-course` override.
- **When there's no token worth seeding, it scaffolds the file empty at `0600`.** The moment anyone consolidates is the moment their token expired — that's the reason they're there — so every local copy may be stale.
- **`cb_update` now verifies the token** with one read-only `GET /users/self`: `valid` / `REJECTED` / `unreachable` / `no-token`. Consolidating rotation says nothing about whether the token is *current*, so the failure mode was otherwise unchanged. `unreachable` is deliberately distinct from `REJECTED` — reporting a network blip as a bad credential would send someone to regenerate a working one, and `cb_update` has always worked offline. `--no-token-check` opts out.
- The `REJECTED` message names **three causes that are indistinguishable from outside**, led by the one found the hard way: a user-generated token can need **accepting** in Canvas → Account → Settings, and is listed as active the entire time it doesn't work.

### The guardrails moved with the credential

Consolidation made the token a better target: five repo-local gitignored files became one well-known path holding the single credential for every course, outside any repo.

- **`grade_guardian` now covers credentials**, extending the existing hook rather than adding a second one that could be missing or inert. Graded on purpose: `~/.canvas/config` blocks both `Read` and shell display, since it holds a credential and nothing else; `.env` blocks raw shell display only, because blocking `Read` would also block `Edit` (the harness requires a read first), leaving blind whole-file overwrite — worse than the leak it prevents. `.env.example`, `.envrc`, and key-name inspection (`grep -o '^[A-Z_]*='`) stay allowed.
- It catches the form that **actually leaks a token**: not `cat`, but a script calling `.read_text()` and printing. Mistake-proofing that only covered `cat`/`head` would have missed the real incident this was built from and felt safe.
- **The pre-push guard blocks a committed credential too.** A pushed token is worse than a pushed name in one way that matters: it's usable by anyone who finds it, with no institutional relationship required, and revocation is the only remedy.

*Verified end-to-end on a six-repo installation: migration applied, all six resolving the global token, all authenticating.*

---

## [1.19.1] — 2026-08-04

**Went and looked at what a faculty member actually sees. Found one thing working by accident and one nag that shouldn't exist.**

### The VS Code path works — and now can't silently stop working

A blocked push had never been observed in a GUI, only in a terminal. Read VS Code's git extension (`dist/main.js`) and ran a real blocked push against it. Its error path is `msg = stdout ? lines[last] : lines[0]`, shown in a **modal** dialog with the full text behind *Show Command Output*. So the instructor gets exactly one line of ours, and it happens to be the right one.

That depends on two properties that are invisible in the source and silent to break:

- **The first non-empty stderr line must stand alone.** Add a preamble like "Checking commits…" and the modal shows *that* instead of the denial.
- **The hook must write nothing to stdout.** If stdout is non-empty VS Code takes the *last* line — and git appends its own `failed to push some refs` there. One stray `print()` replaces the whole message with something useless.

Both are now pinned by tests that port VS Code's algorithm verbatim, verified by breaking each property and confirming the suite stops.

### The Zone-2 nudge no longer fires at everyone

1.16.0 shipped a prompt to create `.claude/ferpa_zone2.txt` on any repo lacking it — which is nearly every Canvas course, on every run, forever. The built-in patterns cover a Canvas course completely, so that was homework nobody owed. It's the exact failure #278 was filed about (a guardrail so noisy it gets tuned out), reintroduced one layer up by the fix for it.

Now it fires only where it's actionable: a repo with no Canvas course configured. The pattern **count** still prints everywhere, because that's a fact rather than a chore. A Canvas repo that does keep its own name-bearing files gets pointed at the file by `print_ignore_coverage`, which fires on evidence.

Net for a normal Canvas course: `cb_update` gained one status line across 1.16.0–1.19.0, not four.

---

## [1.19.0] — 2026-08-04

**A FERPA guard on the git layer: `grade_guardian` can't see `git push`, and a push can't be undone (#285).**

The toolkit protected the agent layer well and the git layer not at all. All three incidents in the constitution's record are agent-side — which isn't evidence the git layer is safe, only that it hadn't been exercised.

A `pre-commit` guard isn't sufficient. It misses anything committed before the hook existed, with `--no-verify`, on another machine, or **anything correct at commit time that a later ignore-rule change exposes**. That last one actually happened: a consumer inverted a grading ignore block from deny-with-allowlist to source-tracked-by-default, and the blanket line removed turned out to be the sole cover for three other name-bearing paths. Nothing in that sequence is visible to a commit hook.

- **New `lib/tools/ferpa_pre_push.py`**, installed by `cb_update` at `.git/hooks/pre-push`. Checks the **commit range**, not the working tree — history is what gets published, and a later commit deleting a file doesn't unpublish it. Handles the new-branch case (`--not --remotes`) that a naive `remote..local` gets wrong.
- **One pattern list, not two.** It reads the same `.claude/ferpa_zone2.txt` as `grade_guardian`. A second list would drift, which is precisely the 1.16.0 bug one layer down.
- **Graded, not all-on.** Path checks by default (cheap, deterministic, near-zero false positives). Content scans — uid→name maps, roster surnames — opt-in via `.claude/ferpa_scan_content`, because surname matching trips on ordinary prose, citations and package names, and for an operator who can't read the regex that's an unexplainable wall in front of their own work. It never silently degrades: if a scan is off, the denial says so.
- **The denial is written for the person who hits it.** A blocked push lands on someone trying to share their work, and "rewrite history" is beyond most faculty — so the message leads with the non-destructive fix (a fresh branch from a clean tree), then history rewriting with a caution, then how to narrow a false-positive pattern. A message that only says what's wrong produces `--no-verify`.
- **Filenames are withheld from output.** A matched filename may itself be a student name; the report names directories only.
- **`cb_update` reports name-bearing directories git isn't ignoring** — catching the ignore-restructure class at update time, blocking nothing.

**Not `core.hooksPath`.** The issue proposed it, since hooks aren't cloned. But git consults `core.hooksPath` *instead of* `.git/hooks/`, so setting it makes an existing `.git/hooks/pre-commit` inert — and `pre-commit install` then refuses to run, so it can't be recovered. That would silently disable the ruff/actionlint gate in this repo and any consumer using the pre-commit framework: the same "installed and enforcing nothing" failure #278 was filed about. Installing to the path git already reads has no such collateral, and the not-cloned problem is solved by `cb_update` being the per-clone step. A regression test pins that an existing `pre-commit` hook survives installation.

*Reported, with a working implementation, from a Brightspace course repo.*

---

## [1.18.0] — 2026-08-04

**The output rule gets the half it was missing: what to write, not just what not to (#280).**

1.15.0 made the FERPA output rule unconditional — codes, never names. Correct for everything written *about* a student, and unworkable for text written *for* one. A discussion reply is name-addressed by construction: the artifact IS the student-facing text, its destination is that student's own thread, and it carries no score.

Filed as a request for a facilitation carve-out; the reporter then withdrew that ask and argued against it themselves, on the grounds that an exception you must classify into at the moment of writing is the wrong shape. Shipping their replacement instead.

- **Zone 2-Adjacent now covers authored outputs, not just files you read.** The tier was defined as "files you legitimately READ that carry names" — all inputs. Student-facing text you WRITE is now explicitly in it, rather than filed there by analogy.
- **The naming convention governs the TEXT, not the file:** given name plus last initial in student-facing text. Documented as **exposure minimization, not de-identification** — in a small section a first name plus an initial usually resolves to one person, and the student's full name is already on the thread the draft is destined for. What it limits is what accumulates in the repo and in transcripts. Labelling it de-identification invites "…therefore it's safe beside a grade," which is the exact boundary this rule exists to hold.
- **Operator-facing scaffolding** — what you need to locate and confirm the right thread — may carry full names, gated on a **necessity-for-navigation test** rather than a field list: if removing it wouldn't make the artifact harder to find, it isn't scaffolding. A peer's name is called out as the sharpest case, since the convention bans peer mentions. Must live under an already-gitignored path, because protection that ships with the directory survives edits to the root ignore file.
- **Operator-supplied names are scoped to the turn.** A name you were just handed may be used conversationally in that turn — repeating it discloses nothing the operator didn't just write, and refusing teaches them the rule is unusable. It must not be persisted beyond it.
- **The hard line is unchanged and unconditional:** a name never appears beside a score, a rubric criterion, a grade band, or a standing.
- The shipped text says plainly that **the judgment call moved rather than disappeared** — from "is this a facilitation draft?" to "is there an evaluation next to this name?" The second is checkable; the first is an inference about intent. A reader told "no classification needed" stops checking.
- The `voicing` skill — loaded whenever student-facing text is drafted — carries the convention, so it's present where the decision is actually made.

---

## [1.17.0] — 2026-08-04

**The consumer can supply the roster: a documented identifier-map contract for courses with no LMS API (#279).**

`cb_init`/`cb_update` modelled two repo shapes — vendored-into-Canvas, and standalone toolkit. There's a real third: vendored into a course repo with **no Canvas at all**, wanting everything except the Canvas API — the constitution, the skills, `grade_guardian`, the FERPA zone discipline, and the N-pass consensus grading method, none of which touch Canvas.

The follow-up on the issue sharpened it from "declare a mode" to the thing that actually costs manual effort: the toolkit assumes one canonical student identifier because Canvas hands you one. A consumer without an API has several and no authoritative mapping between them.

- **`build_deid_master.py --roster-json <path>`** builds the master from a local file and **reads no credentials at all**. The contract is deliberately the shape Canvas already returns, so everything downstream — deid codes, `.deid_master.csv`, `.known_names.txt`, de-id, re-id, push — works unchanged. Validation is strict and loud (missing `id`/`name`, non-integer `id`, malformed JSON, and **duplicate ids rejected rather than collapsed**): a hand-built identifier map is exactly where a silent error becomes a misattributed grade.
- **New `org_id` column** in `.deid_master.csv` for the institution's id — D2L `OrgDefinedId`, Canvas `sis_user_id`, same concept, so Canvas repos get it populated too. **Stored, never a key.** The reporting consumer measured *zero* overlap between the two id spaces across a 25-student section, so treating them as interchangeable silently misattributes grades. Appended last and readers use `csv.DictReader`, so a master written before this release still parses — no rebuild required.
- **`cb_update` names the third shape** when no Canvas course is configured: which tools are inert, which of the toolkit still fully applies, and the way through (`--roster-json`, `.claude/ferpa_zone2.txt`). It reports what it *observed* rather than asserting a mode — absent credentials aren't proof a course isn't on Canvas, and telling someone their tools are inert when they aren't is its own failure. Silent for configured Canvas repos.

*Reported from a Brightspace course repo running the toolkit since 1.8.0.*

---

## [1.16.0] — 2026-08-04

**`grade_guardian`'s FERPA set is extensible, and says what it actually covers (#278).**

The Zone-2 pattern set was hardcoded to Canvas workflow filenames with no extension point. A non-Canvas consumer got the hook installed, got told `present`, and was protected against nothing — their name-bearing files had *zero* overlap with the pattern set. As the reporter put it, that line is true and misleading in the same breath: "present" reads as "covered."

- **Course-local `.claude/ferpa_zone2.txt`** — one regex per line, `#` comments, unioned into both matchers. Consumer patterns are never anchored, since over-matching only blocks more reads while under-matching leaks. Invalid patterns are dropped rather than raised (a guardrail must never brick a session) but are reported loudly, because a silently-ignored pattern is the same false confidence in a new costume.
- **`cb_update` prints the active pattern count** and, on a repo with no extension file, names the file to create. "Present" is no longer something the operator has to interpret.
- **One source list, two compiled forms.** `_FERPA_PATH` and `_FERPA_FILE` were two hand-maintained regexes carrying a "kept in sync by hand" comment — and had already drifted: one was case-sensitive, and they disagreed on `.*` vs `[^/\\]*`. Both now derive from one list. **The path form is now case-insensitive**, closing a real hole: on a case-insensitive filesystem (macOS default) `Read .DEID_MASTER.csv` passed a block that `cat` caught.
- **A D2L/Brightspace Classlist export is blocked out of the box.** It's the complete identity join for a section — name, username, email, and institutional id, one row per student — and it's the file most likely to be sitting in a downloads folder. Shipped as a default rather than left to config: the whole complaint is a hook that enforces nothing, and an unconfigured consumer would still be exposed on their most identifying artifact. The course code, term and timestamp around it vary; `Classlist_Export` is D2L's own export naming and doesn't. Costs Canvas repos nothing.

*Reported from a Brightspace course repo running the toolkit since 1.8.0.*

---

## [1.15.1] — 2026-08-04

**Fix the 1.14.1 gitignore lines, which matched nothing they were meant to match (#277).**

`ensure_gitignore()` emitted `.claude/skills/<name>/` **with a trailing slash**. In gitignore a trailing slash matches *directories only*, and `install_skill_symlinks()` creates **symlinks** — which git treats as files. So the corrected ignore set matched none of the artifacts the tool actually creates: on migration, all eight toolkit skills flipped to untracked, and a `git add -A` would have committed eight symlinks pointing into the gitignored vendored toolkit. Regression introduced by the #271 fix in 1.14.1; shipped in 1.14.1 and 1.15.0.

- **Emit the pattern without a trailing slash.** A slashless pattern matches both the symlink and the real directory of the Windows copy fallback, so it's correct on either install path.
- **Migrate the 1.14.1/1.15.0 lines too**, not just the pre-1.14 blanket line — otherwise every repo that took the last two releases keeps the broken patterns. Multiple legacy lines collapse to one corrected set, in place.
- **The tests now ask real git about a real symlink.** The 1.14.1 tests shelled out to `git check-ignore` but passed it a trailing-slash *path*, which git resolves as a directory — a directory-only pattern matched a directory-shaped query, and the assertion confirmed itself. Two tests now install the actual symlink and assert on `git status --porcelain` of the worktree, pathspec-scoped so the vendored originals can't be mistaken for the links pointing at them. Verified by reintroducing the bug: 6 tests fail, including both real-git ones.

*Reported by a Brightspace consumer running `cb_update --apply` at 1.15.0.*

---

## [1.15.0] — 2026-07-30

**FERPA output discipline: being allowed to READ a name never makes you allowed to PRINT one (#254).**

The constitution had input discipline (don't read `.deid_master.csv`) but no output rule. A 2026-07-28 field incident exposed the asymmetry: an agent read names out of a *legitimately readable* working file (`_computed_grades.csv`) and printed them next to grades. No read rule can catch that — the read was allowed.

- **New Zone 2-ADJACENT file class** — `_computed_grades.csv`, `_gradebook_canvas.csv`, `_actual_grades.csv`, `FINAL_REVIEW_COMMENTS_*.md`. Read them freely; never echo a name out of them. Fills the gap between "never read" (Zone 2) and unclassified.
- **The output rule is now unconditional** — students are referred to by `user_id`/`deid_code` in every response, summary, table, and commit message, *regardless of which file the name came from*. Added ✅/❌ pairs drawn from the actual incident phrasing.
- The `grading` skill — where the incident happened — names the three working files it has you read and points at the constitution.
- Incident note now records all three (2026-07-01, 2026-07-02 read failures; 2026-07-28 output failure) so the two directions are visibly distinct.

Phases 1–2 of #254. Phase 3 (automated pre-output scanner) is **not** implementable as specified — no Claude Code hook can inspect or block assistant prose — and remains open for a scoped-down design; see the issue thread.

---

## [1.14.1] — 2026-07-30

**`cb_update` no longer gitignores the course's OWN skills (#271, #272).**

`ensure_gitignore()` appended a blanket `.claude/skills/` — right for the toolkit's symlinks, wrong for a skill the course authored in that same folder. `cb_update` already models the distinction (`install_skill_symlinks()` returns `skip-course-owns` for a real directory it must not clobber) and then ignored those directories anyway.

It failed *quietly*: `.gitignore` doesn't affect already-tracked files, so nothing broke at apply time. It bit the **next** course-owned skill added — untracked and ignored, so `git add -A` skipped it, `git status` never listed it, and it was simply never committed. Reported by a non-Canvas consumer (Brightspace) using the toolkit for its knowledge library and skills architecture, with six course-owned skills of its own.

- **Ignore the toolkit's skills by name** (`.claude/skills/grading/`, …) instead of the directory. The ignore set now matches exactly what the tool creates, so anything classified `skip-course-owns` is protected **by construction** rather than by a negation list the consumer has to remember to extend. Fails safe in the right direction too: a newly shipped toolkit skill shows up as a tracked symlink (visible, trivially fixed) instead of a course-owned skill vanishing without a trace.
- **Existing repos are migrated, not just new ones.** The old code returned `present` the moment it saw the blanket line, so a changed emit alone would have fixed only fresh repos and left every already-updated consumer — including the reporter's — broken. `--apply` now replaces a legacy blanket line in place (`migrated`), preserving surrounding entries and any consumer-added negations.
- Consumers who added negations or a `pre-commit` guard as a workaround can keep them; they're harmless once the blanket line is gone.

---

## [1.14.0] — 2026-07-29

**Close the shell FERPA hole (`cat .keymap.json`) and codify "letters are read, not parsed" (#270).**

Two hardenings against the two failure modes a field session exposed — an agent trying to *reconstruct* the de-id map after being blocked, and a script that *fabricated* student claims by regexing prose.

- **`grade_guardian` now blocks a raw READ of a Zone-2 file in the shell.** The Read-tool block never covered `cat`/`head`/`tail`/`less`/python `open()`, so an agent denied `Read .keymap.json` reached for `cat .keymap.json` to rebuild the code↔user_id map. The Bash branch now denies a raw-display verb applied to a Zone-2 file, and points to `grader_reidentify` (which reads the keymap internally). Deliberately **still allows** the sanctioned verification the constitution permits — `wc -l`/`ls`/`stat` and the filtered `grep <code> … | cut -d',' -f1,2` — and exempts `lib/tools/` readers. Case-sensitive so git `HEAD` isn't mistaken for `head`.
- **"Final letters are READ, not parsed" is now a rule, not a lesson.** A field script regex-"extracted" a requested grade from students' prose and emitted *"you requested an A"* to students who asked for a C. The constitution gains a grounding principle (any claim you repeat to a student comes from reading their letter in full; structured data may be parsed, prose may not — read it or abstain), and the `grading` skill carries the detailed rule.

---

## [1.13.0] — 2026-07-29

**`grader_push --roster-csv`: comment on non-submitters (a 0 / no-submission student) by user_id (#269).**

The file-keyed push builds its set from submission files, so a student who never submitted has no `.review.csv` row and is unreachable — but instructors still need to leave them feedback. In Canvas, a non-submitter's submission object exists (empty, `unsubmitted`) and *does* accept a comment; you just have to address them by user_id instead of a file.

- **New `--roster-csv <path>`** — a CSV with a `user_id` column plus a `comment` (inline) or `comment_file` (path) column. Posts **comment-only** straight to `/submissions/<user_id>`, reaching non-submitters. Grade untouched; disclosure tag applied (pass `--disclosure script` for an instructor-written note); **still gated by the `grade_guardian` pop-up** (it's a comment push with `--push`). Idempotent — a user already in the push log is skipped unless `--force`, so re-runs don't stack a second comment.
- Pure loader `load_roster_comments` (unit-tested); the `grading` skill documents the non-submitter path.

---

## [1.12.0] — 2026-07-29

**Route the grading path at the right tool: grader_push refuses No-Submission columns and points to grader_standing; the pointer block drops the stale terminal-confirmation wording (#268).**

Two "wrong guidance sends the agent off a cliff" fixes from the field.

- **Submission-type boundary in `grader_push`.** A field agent ran `grader_push --grade-only` on a No-Submission "Your Grade" column, hit the regrade gate, and thrashed toward `--force` and the raw API. grader_push already fetches the assignment; it now reads `submission_types` and, on a No-Submission / on-paper / not-graded column, **refuses up front and points at `grader_standing`** (roster-keyed, no regrade gate) — the right tool for value grades on a standing column. `--comments-only` is still allowed there (comments attach to any submission object). The `grading` skill gains a front-loaded "which push tool?" discriminator so agents route correctly *before* hitting the wall.
- **Pointer-block grading text updated to the chat-approval model.** The sentinel block injected into course `AGENTS.md` still described the pre-1.9.0 flow — *"`--mark-reviewed` (type `reviewed`) → `--push` (type `push`); `--yes` does not bypass review."* That's wrong since 1.9.0/1.9.1. It now says: `--yes` is honored (no terminal), and `grade_guardian` fires an in-chat pop-up at **both** the review and the push (#264/#265). Existing course repos self-heal the wording on the next `cb_update --apply`.

---

## [1.11.0] — 2026-07-29

**New `improve` skill: a local continuous-improvement kanban (`IMPROVEMENTS.md`) so course findings are tracked to done, not lost in one-off letters.**

Audits and field sessions kept surfacing "should fix / should try" items that landed in chat or a handoff letter and were gone by the next session. The `improve` skill gives each course a single git-tracked kanban board.

- **`IMPROVEMENTS.md` at the course root** — plain markdown, instructor-editable, Zone-1 (no student PII). Columns are the lifecycle: `Backlog → Ready → In Progress → In Review → Done`. Cards carry an id (`C-###`), source+date, size/risk, and a PR/commit link as they move. Lightweight agile — WIP limit on In Progress, ordered Ready (top = next), an In-Review gate so nothing self-marks Done. Template ships in the skill.
- **Audits feed the board.** The `audit` skill now says its real output is a prioritized set of `IMPROVEMENTS.md` cards (`src: audit <date>`), not a report that gets filed and forgotten.
- **Named for clarity, not collision.** File `IMPROVEMENTS.md`, skill `improve` — a repo-facing "CI" slug would read as continuous *integration*; this is continuous *improvement*.
- Wired into distribution: added to the `cb_update` skill set, the constitution's skills index, and the pointer block, so every `cb_update --apply` course activates it. (Also backfilled `voicing` into the pointer-block skill list, which had been omitted.)

---

## [1.10.0] — 2026-07-28

**`grader_push --comments-only`: add or fix feedback on already-graded work without touching the grade (#266).**

The `regrade_gate` refuses an already-graded submission (Canvas *appends* comments, so re-runs stack). Correct — but it also blocked a legitimate workflow: **grade now, comment later**, or **replace a wrong comment**. A field session hit this after grading a standing column, and the only "fixes" on offer were destructive (clear the grades and re-push) or manual (Canvas UI).

- **New `--comments-only` mode** (mirror image of `--grade-only`). Posts the comment, **leaves the grade untouched**, bypasses the regrade gate (no re-grade is happening), and reuses the `--regrade` **supersede** machinery — a prior grader comment for the same key is deleted before the fresh one posts, so re-runs never stack. Mutually exclusive with `--grade-only`.
- **Still fully gated.** `--comments-only --push` posts AI-drafted comments, so it trips the `grade_guardian` review + push pop-ups (#264/#265) exactly like a normal comment push — it is *not* the frictionless value-only path.
- **Routes at the wall.** The "already graded — SKIPPED" message now names `--comments-only` as the way to add/fix comments without changing grades, so an agent that hits the gate is pointed at the tool instead of hunting override flags or the raw API.

Value-only / `grader_standing` pushes unchanged. *Non-submitters* (students with no submission file) still need a roster-keyed path — that's a fast-follow.

---

## [1.9.1] — 2026-07-28

**Fix: the chat-approval loosening let an agent skip the review — force the pop-up at the review checkpoint too (#265).**

1.9.0 honored `--yes` on the AI-drafted path and put the human gate on the guardian's `--push` prompt. But it left a hole: the agent could run `grader_push --mark-reviewed --yes` and **self-attest review** — marking the comments reviewed without ever showing the instructor `_all_comments.md` — then push. A field session did exactly that.

- **`grade_guardian` now fires the `ask` prompt at BOTH checkpoints** — `--mark-reviewed` *and* `--push` — on the AI-drafted path (still silent on `--grade-only`/`--test-user`/`--retract`). `--yes` cannot bypass it: the hook runs above the tool. So the instructor clicks an in-chat pop-up to **attest the review** (Deny if the agent skipped showing the comments) and again to **authorize the push** — two clicks the agent can neither skip nor forge.
- **`grading` skill tightened.** The push protocol now says the review is mandatory and never skippable, and documents the two pop-ups (attest, then push). Removed the "just run the flow" phrasing that read as license to skip step 2.

Still no terminal, ever. Value-only / `grader_standing` pushes are unchanged.

---

## [1.9.0] — 2026-07-28

**Grade push moves off the terminal: `--yes` is honored on the AI-drafted path, and the human gate becomes an in-chat permission prompt (#264).**

Field use kept hitting the same wall: on the AI-drafted-comment path `grader_push` refused `--yes` (#97/#207) and demanded a keystroke at a real terminal (#241), so agents dead-ended non-technical faculty with "run this in your terminal and type 'reviewed'/'push'" — or thrashed and reached for a direct Canvas API write. That terminal gate was aimed at the wrong threat (a headless `echo push | …` bypass), not the interactive instructor sitting in the Claude Code chat.

- **`grader_push` honors `--yes` on every path.** The `is_yes_refused_on_review` refusal is removed; `--mark-reviewed --yes` and `--push --yes` now work for AI-drafted comments too. The agent runs the whole flow — no terminal keystroke, ever. The `.reviewed` marker reverts to its staleness-guard role (#46), not a human attestation.
- **`grade_guardian` forces an in-chat `ask` on the AI-drafted push.** The human gate moved UP to the PreToolUse hook: on a `grader_push … --push` that writes per-student comments (not `--grade-only`/`--test-user`/`--retract`), the guardian returns `permissionDecision: "ask"`, so Claude Code prompts the instructor to approve the write. Their click is the attestation that replaced the keystroke — un-fakeable by the agent, never a separate terminal. (In full bypass-permissions mode nothing prompts — an explicit opt-out.)
- **`grading` skill rewritten to the chat-approval flow.** "You are not blocked from pushing": show the comments + old→new preview in chat, get the instructor's reply, `--mark-reviewed --yes`, `--push --yes` → the guardian prompt is the gate. Adds a "when rows are skipped, read why (`--regrade`/`--allow-lower`/`--include-inactive`) — never reach for the API" note, straight from a field session that thrashed through override flags after a push skipped most rows.

Value-only / `grader_standing` pushes are unchanged (the human is the grader there; `--yes` was always allowed).

---

## [1.8.13] — 2026-07-28

**`voicing` skill: real convention + a template derived from the actual course profiles.**

Read the voice files that already exist across the repos and found the real convention is **`grading/FEEDBACK_VOICE.md`** (not the `VOICING.md` the skill first guessed), with a shared structure — Core principles · Banned jargon · Template openers · Comment structure by assignment type · Before/after · Hard rules/poka-yokes. Captured that as **`FEEDBACK_VOICE.template.md`** in the skill (so a new profile has a known shape), and pointed the skill at the real location plus the alt spots some courses use (`agents/knowledge/student_feedback_voice*.md`) — which is exactly why one repo's agents kept missing its profile and inventing a new voice: the profile lived at a non-standard path.

---

## [1.8.12] — 2026-07-28

**Two fixes for the "reinvent instead of reuse" pattern: `cb_update` now installs the guardian hook, and a new `voicing` skill.**

Diagnosing why one course repo "always did things differently" surfaced two gaps of the same shape — an agent reinventing what already exists because nothing pointed it at the real thing:

- **`cb_update` now ensures the `grade_guardian` hook.** An audit found one repo (init'd before the hook feature, later `cb_update`d only for skills) was the *only* one without the guardian — so its agents could hand-write Canvas writes and route around gates freely. `cb_update` installed skills + pointer but never the hook. It now does (idempotent, non-clobbering, guarded on the vendored script), so any repo brought current gets the enforcement. Run `cb_update --apply` to backfill it.
- **New `voicing` skill.** Agents kept inventing a fresh feedback voice per session instead of using the instructor's established one. The skill carries the discipline — load the course's voicing profile (`VOICING.md` / `grading/voicing.md`, Zone-1) and write in that voice for *every* comment; never invent one; if none exists, elicit it and save it for reuse. Loads alongside `grading`. Seventh operating-mode skill.

---

## [1.8.11] — 2026-07-28

**Grading skill: a "fresh data before any grading decision" discipline (field-driven).**

A course session reasoned off a stale `_computed_grades.csv` and reached a confidently-wrong conclusion (a "KC3 blocker" when 19/31 students had actually completed it), then hand-rolled a `verify_data_freshness.sh` + a poka-yoke doc to prevent it. But the toolkit already builds freshness in — `grader_fetch_gradebook.py` stamps `fetched_at` and skips only if the cache is younger than `--max-age-hours` (default 6). The `grading` skill now states the rule — pull fresh Canvas data before reasoning about grades; use the tool's cache (with its visible age), never a custom CSV whose age you can't see — so agents reach for the built-in guarantee instead of re-inventing it locally.

---

## [1.8.10] — 2026-07-28

**Engagement report now excludes withdrawn students by default.**

The report was dominated by `inactive` (withdrawn/deactivated) students — in one section, 20 of 26 flagged were inactive. Those are **formally-handled** withdrawals, not the *unofficial* withdrawals the report targets, so they were noise. The default now audits **actively-enrolled students only** (inactive / completed / deleted / rejected excluded); the flag flips from `--active-only` to **`--include-inactive`** for the rare case where you want to review a withdrawal you suspect wasn't processed.

Reverses the 1.7.37 default at the maintainer's direction (that release *added* inactive students on the reasoning they might be unofficial withdrawals; in practice they swamped the report with already-processed drops).

---

## [1.8.9] — 2026-07-28

**Critical: the Rust engagement engine had the SAME pagination bug — every student read "never participated" on Rust-enabled repos. Python is now the trusted default.**

1.8.6 fixed the pagination in the Python engine but not the compiled **Rust** binary, which is the *default when present* — so a repo with the Rust binary (e.g. DS460) produced a report flagging **all 35 students as UW-never** while Python-only repos classified correctly. The Rust `get_paginated` blind-incremented `page` and `bail!`ed on the page-2 `400`, zeroing every student's engagement.

Two changes:
- **Python is now the trusted default engine**; Rust is opt-in via `--rust`. A wrong Title IV report is worse than a slow one, and the field binaries are stale, so the tool no longer uses a compiled Rust binary unless explicitly asked. This makes every repo correct on the next pull — no recompile needed.
- **The Rust source is fixed too** (Link-header pagination, matching the Python fix; compiles clean) — so `--rust` is correct *after rebuilding the binary from current source*. An older binary still mis-reports, hence the opt-in + the warning the flag prints.

If you use `--rust`, rebuild first (`cd canvas-toolbox/lib/tools/engagement_audit_rs && cargo build --release`).

---

## [1.8.8] — 2026-07-28

**The engagement report filename now includes the course name — identifiable across sections.**

Reports were named `engagement-audit-<course-id>-<date>.md`; with 5 sections across 4 courses the opaque course-id made them hard to tell apart in `~/Downloads/`. Now: `engagement-<course-name>-<course-id>-<date>.md` (e.g. `engagement-big-data-programming-123456-2026-07-28.md`). The course *name* is a title, not student PII (Zone-1), so it's safe in the filename; the course-id stays for disambiguation.

---

## [1.8.7] — 2026-07-28

**`course_engagement_audit`: the report is now a focused, failing-students-only Title IV list with clear UW-never / UW-before / F-After classes.**

Reworked to match how the report is actually used (guided by a real field example):

- **Only flagged students appear.** A **passing**, engaged student is excluded; so is anyone **formally dropped** (deleted/rejected enrollment — the fetch already omits them). **Inactive/concluded** enrollments ARE included (they may be unofficial withdrawals not yet processed) and now carry an **Enrollment** column so the reviewer sees who isn't currently active — this replaces the separate INACTIVE_ENROLLMENT section from 1.7.37.
- **Three clear classes** (`title_iv_class`), grouped into their own report sections: **UW-never** (never participated → return 100%), **UW-before** (failing, stopped before the cutoff → R2T4 by last date), **F-After** (failing, engaged past the cutoff → completer-F, no R2T4). Each section is a name/user-id/last-engagement/score/enrollment table.

Note this reverses two earlier calls at the maintainer's direction: passing students are now excluded (they weren't before), and inactive students are classified inline rather than parked in a review-only bucket.

---

## [1.8.6] — 2026-07-28

**Fix: the engagement audit's per-student submission fetch made every student look "never participated."**

`course_engagement_audit`'s submission + discussion fetches (in the Python fallback and the main file) still incremented `page` blindly — the same `Link: rel="next"` bug fixed for the *enrollment* fetch in 1.7.37, but missed here. `/students/submissions?student_ids[]` answers a page past the last with **HTTP 400**, so on a single-page result (any student with <100 submissions — i.e. essentially all of them) page 1 succeeded, page 2 400'd, the fetch crashed, and the student was recorded with **no engagement** → the whole report showed everyone as "never participated" despite having grades. Found in the field (and correctly diagnosed as *not* an API-key problem — page 1 and enrollments worked; only the blind page 2 failed).

All three fetches now follow the `Link` header (discussion-topic 404s still skip gracefully). The Rust engagement binary should be checked for the same pattern if it's in use.

---

## [1.8.5] — 2026-07-28

**Shift-left: catch an illegal grade at `.review.csv` creation, not at push (field-proposed).**

`grader_push` validates a score against the assignment's `grading_type` (#99) — so `incomplete` on a `points` assignment is correctly refused. But that check only fired at *push* time; the bad value sailed all the way into `.review.csv` first, making it unclear where it came from. A course agent proposed catching it earlier, in `grader_reidentify`. The instinct was right; the placement needed care, because `grader_reidentify` is a pure *offline* join and can't call Canvas for the grading_type.

The fix respects that: `grader_fetch` now caches the assignment's grading rules to `.assignment_meta.json` (grading_type, points_possible, name — **no student data, so Zone-1**), and `grader_reidentify` validates each summary score against it **offline**, erroring early with a clear per-key message (`KC1-A: 'incomplete' — not a legal grade for grading_type=points`) before writing `.review.csv`. It reuses grader_push's `validate_grade_for_grading_type` so the two tools never disagree, and it no-ops safely when the cache is absent (push stays the backstop).

---

## [1.8.4] — 2026-07-28

**New `grader_letter_comments.py` — the sanctioned End-Letter comment push, so final-letter grading no longer needs a hand-written `fix_push.py`.**

When `grade_guardian` (correctly) blocked a course's `fix_push.py`, the missing piece was exposed: final-letter grading has two writes — the grade (Course Grade, value-only → already covered by `grader_standing`) and a **comment-only** note (End Letter, preserving the existing grade) — and the toolkit had no sanctioned tool for the second. This is it: a roster CSV (`user_id,comment`) → `comment[text_comment]` writes, **never** a `posted_grade`, so a grade is never touched.

The HG-5 line is drawn explicitly: this tool is for **instructor-authored** comments (a final-grade note from the course's script/template), which is why `--yes` is allowed like `grader_standing` — the instructor reviews the previews and consents, no terminal for non-technical faculty. **AI-drafted per-student feedback does not belong here** — it goes through `grader_push` and its review gate. Guards: Test-Student exclusion (#61), hard-fail on unmatched/ambiguous key (never comment on the wrong student), blank-comment skip, dry-run by default. The `grading` skill and reuse doctrine now document the two-tool split so agents retire `fix_push.py` instead of trying to whitelist it.

---

## [1.8.3] — 2026-07-28

**Windows fix: `cb_update`'s copy-fallback skills now refresh on re-run instead of freezing stale.**

On Windows without symlink permission, `cb_update` copies the skills into the course root (fallback). But a copy is a real directory, so the *next* run mistook it for a course-owned skill and skipped it — meaning Windows consumers' skills would freeze at first-copy and go stale after every `git pull`. Now a copy is marked (`.cb_managed`), so re-runs refresh it while still never touching a genuinely course-owned skill. Its tests were also made OS-agnostic (relpath separator; symlink-or-copy outcome) so they hold on Windows, not just posix — which is how the bug was found.

---

## [1.8.2] — 2026-07-28

**`grader_standing` no longer dead-ends non-technical faculty at a terminal — it guides the agent to `--yes`.**

Field report: an agent computed a "your grade" standing push (17 students, previewed and correct), the instructor said "push" in chat three times, and the agent kept telling them to *open a terminal and type push* — a total dead end for non-technical faculty. The cause: grader_standing borrowed grader_push's TTY-only confirmation message, even though **`--yes` is allowed for grader_standing** (it's value-only, instructor-computed — not AI-drafted feedback, so it's on the safe side of HG-5).

Fix: on a non-interactive run without `--yes`, grader_standing now tells the agent to **re-run with `--yes` once the instructor confirms the preview** — explicitly "do NOT send them to a terminal." The instructor reviewing the `old → new` preview in chat *is* the attestation; `--yes` captures it. The `grading` skill and the constitution now carry the rule: **audience = non-technical faculty; complete actions for them, never hand them a terminal command** — the one exception being the genuine human-review gate on AI-drafted grades (grader_push HG-5).

To post the field case immediately: add `--yes` to the command.

---

## [1.8.1] — 2026-07-28

**`cb_update --pull` and phrase-routing — "update cb" now maps to one command, not an improvised `git pull` in the wrong repo.**

Agents told to "git pull cb" kept `cd`-ing into the toolkit dev clone (or the course repo) and pulling *there*, instead of the course's own vendored copy. Two fixes:

- **`cb_update.py --pull`** does the `git pull` itself, in the correct vendored dir (`<course-root>/canvas-toolbox`), then re-execs to apply the freshly-pulled skills + pointer. One command is the whole update.
- **Phrase-routing in the consumer AGENTS.md pointer block** (injected by `cb_update`): ten common phrasings — "update cb", "git pull cb", "pull cb", "update canvas-toolbox", "pull canvas-toolbox", "update the toolkit", "refresh cb", "upgrade canvas-toolbox", "sync the toolkit", "get the latest cb" — all route to `cb_update.py --pull --apply`, with an explicit "do NOT `cd` + git pull by hand" warning. A test pins the phrases so a line-wrap can't silently split one.

---

## [1.8.0] — 2026-07-28

**Milestone: the operating-mode skills architecture.**

canvas-toolbox is now organized as a **constitution + skills**. The always-on safety law (FERPA discipline, the Canvas-write doctrine + `grade_guardian`, behavioral principles) lives in `AGENTS.md`; each operating mode is a **skill** that loads on demand: `grading`, `course-build`, `audit`, `accommodations`, `ferpa-deid`, `title-iv`. This is a structural shift on the scale of the v1.7 offline suite, so it earns the minor rev. The pieces are complete and stable as of 1.8.0 — the constitution split + six skills (shipped 1.7.40) and the `cb_update` propagation tool (1.7.43).

**Consumers must re-init — a plain `git pull` is no longer enough.** Skills only activate once they're symlinked at the course root:

```
cd canvas-toolbox && git pull && cd ..
uv run python canvas-toolbox/lib/tools/cb_update.py --apply
```

That installs the skills and heals the grading-protocol pointer. No breaking API changes — tools are unchanged; this is a documentation/architecture reorganization plus the propagation tooling.

---

## [1.7.43] — 2026-07-28

**New `cb_update.py` (the "cb re-init") — bring an old course-repo init current, and heal the stale pointer the constitution rewrite left behind.**

A field audit of 9 consumer repos found the six operating-mode skills active in **0 of 9** (Claude Code only discovers skills at the *course* root, not the vendored subdir) and a stale grading-protocol pointer — to a heading the 1.7.40 constitution rewrite renamed — in **6 of 9**. A `git pull` can't fix either: it refreshes the vendored toolkit, not the consumer's own files. (The audit's good news: **0 of 9** had any tracked FERPA/toolkit leak — the two-zone gitignore discipline holds in the field.)

`cb_update` closes the gap idempotently and non-destructively, run from a course root:
- **Skills:** symlinks `<course-root>/.claude/skills/<skill>` → the vendored `canvas-toolbox/.claude/skills/<skill>`, so Claude Code activates them *and* they auto-track future `git pull`s (a symlink, not a drifting copy). A course's own same-named skill is never clobbered; Windows falls back to a copy.
- **Pointer:** `sync_grading_protocol`'s injected block now points at the constitution + skills index (not the renamed heading), and injection is **self-healing** — a stale marker block is refreshed in place, surrounding course content untouched.
- **Version:** reports the vendored version and nudges `git pull`.

Dry-run by default; `--apply` writes.

---

## [1.7.42] — 2026-07-28

**New `grader_quiz_clear_pending.py` — clear an auto-scored quiz stuck in "To Do" on a 0-point manual question.**

A classic quiz with an essay/file-upload question auto-scores on submission (`workflow_state: graded`) but lingers in the instructor's To-Do because the manual question is `pending_review`. `grader_push` can't help (regrade_gate correctly refuses an already-graded submission), and `grader_audit_workflow` deliberately won't touch a moderation queue. When that question is worth **0 points**, this tool posts a 0 to it — marking it graded and clearing the flag.

**It can never change a grade:** the hard invariant is that it only ever posts to a *manual* question worth *0 points*. Anything worth points is real grading and is refused (→ SpeedGrader). Dry-run by default; `--apply` writes; `canvas_course_guard` gates the live-course write. Classic quizzes only (New Quizzes can't be graded via this API). The `grading` skill now documents the case so agents stop stacking `--force`/`--regrade` at grader_push for it.

---

## [1.7.41] — 2026-07-28

**New `grader_fetch_gradebook.py` — mirror the live Canvas gradebook locally, de-identified and cached.**

The shared gradebook primitive that was missing: one API sweep builds a `user_id`-keyed score matrix (rows = students, columns = assignments, cells = scores) cached under `.canvas/gradebook/`, stamped with `fetched_at`. Any skill can reuse a fresh copy instead of re-hitting Canvas one assignment at a time — it's the upstream input `grader_standing` (the "your grade" column) and `grader_reconcile` need.

**De-identified by default** — no names, so the cache is FERPA Zone-1 (LLM-safe) and every skill can read it; `grader_reidentify_gradebook.py` turns it into a named report when a human needs one. Online mirror (distinct from offline `.imscc` mode). Follows `Link: rel="next"` pagination (issue #67), excludes the Test Student (#61), and skips the fetch when the cache is younger than `--max-age-hours` (default 6; `--force` overrides).

---

## [1.7.40] — 2026-07-28

**Architecture: AGENTS.md is now a constitution + 6 operating-mode skills.**

A single 509-line AGENTS.md loaded *every* session — grading, course-build, CI, all of it — and the grading discipline that matters most got diluted in a 5,200-word file. Following Anthropic's Agent Skills model (metadata always-loaded ≈100 tokens; instructions load only when triggered), the toolkit now splits along that seam:

- **AGENTS.md is the constitution** — the always-on law: FERPA discipline, the Canvas-write safety doctrine + `grade_guardian`, behavioral principles, git/handoff conventions, and the skills index. Slimmed to **253 lines / 1,674 words (−68% words)**.
- **`.claude/skills/` holds six operating-mode skills**, each loaded on demand: `grading`, `course-build`, `audit`, `accommodations`, `ferpa-deid`, `title-iv`.

The six were derived by clustering all 98 tools by cohesion, not intuition. Two evidence-based calls: **Title IV is its own skill** (a federal-compliance domain distinct from course-design auditing), and **offline/`.imscc` folds into `course-build`** (same "build the course" role, different transport). Safety-critical rules stay constitutional and always-on; only mode-specific *procedure* moved to skills.

Follow-up (not in this PR): `cb_init` should surface the skills at a consumer course-repo's root so they activate in course sessions too.

---

## [1.7.39] — 2026-07-28

**`build_deid_master` now dedups by user_id — a multi-section student no longer produces duplicate rows in `.deid_master.csv`.**

The de-id master's contract is *one row per student*, but it built one row per record from Canvas `/courses/:id/users`, which returns a student **once per section**. So a student in two sections (S1 + S2 — a common shape) got **duplicate user_id rows**, which silently breaks downstream identity joins. `detect_collisions` couldn't catch it — it flags *different* user_ids sharing a code, the opposite case.

Now `dedupe_users` collapses duplicates to one entry per user_id, **merging their enrollments** so `withdrawn` stays correct (active in any section wins), and logs how many were collapsed.

Not a bug in re-identification: `grader_reidentify.py` was already keyed and duplicate-aware (`user_id → [keys]`), so mapping identities by *key* — never by sort order — remains the correct path for per-submission data where one student legitimately has many keys.

---

## [1.7.38] — 2026-07-27

**A disclosure-tag menu — say honestly what graded the work vs what wrote the comment.**

The comment tag was always `— AI drafted, instructor reviewed`. But with the hybrid grader a deterministic **script** computes the grade and the AI only drafts the comment, so a flat "AI drafted" overstates the AI's role in the grade. `grader_push` now picks the tag with `--disclosure`:

- `ai` (default) — `— AI drafted, instructor reviewed` (AI suggested the grade + drafted the comment)
- `hybrid` — `— script graded, AI-drafted comment, instructor approved`
- `script` — `— script graded, instructor reviewed` (no AI in the comment)

A course that grades one way every time can set `$CANVAS_DISCLOSURE_DEFAULT=hybrid` in its `.env` and skip the flag; an explicit `--disclosure` still wins. The chosen tag prints in the pre-push banner. `append_disclosure_tag` is now non-stacking across the **whole** menu — switching graders between runs never doubles the tag. The tag strings live in one editable dict (`DISCLOSURE_TAGS`); `DISCLOSURE_TAG` remains as the `ai` alias for back-compat.

---

## [1.7.37] — 2026-07-27

**`course_engagement_audit`: fixed an enrollment-fetch crash and stopped silently skipping inactive students.**

Two bugs, both found running a real Title IV audit:

- **Crash on single-page courses.** The enrollment fetch incremented `page` blindly and looped until an empty page — but `/enrollments` returns HTTP 400 (not an empty list) when asked for a page past the last, so any course with ≤100 students crashed at page 2. Its docstring even *claimed* it reused grader_push's Link-header pagination; it didn't. Now it follows `Link: rel="next"` like grader_push (issue #67).
- **Inactive students were dropped entirely.** The audit fetched only `state=active`, so inactive/concluded enrollments — exactly the population a Title IV last-date-of-engagement audit exists to review — never appeared. Now inactive/completed students are included by default in their **own** `INACTIVE ENROLLMENT — review required` section: their last engagement date is computed and shown, but they are **not** auto-classified as UW/UF (an inactive enrollment may be an already-processed *official* withdrawal — that determination is the registrar/FA office's, not the tool's). `--active-only` restores the old active-only scope.

---

## [1.7.36] — 2026-07-27

**`grade_guardian` now blocks *running* an existing bypass script — the third and last leg.**

The guard covered creating a bypass script (Write, fixed in 1.7.34) and editing one (Edit), but not **running** one that already exists: `python fix_push.py` has no write verb in the command — the `requests.put` is hidden in the file. That gap was behind a cluster of field failures that all share one root cause (a grade write that skipped grader_push, so none of its protections applied): **duplicate comments** (bypassed the duplicate-comment Andon), **grades on Test Student** (bypassed the #61 exclusion), and **wrong grade scales** (bypassed grade validation).

Now, for a `python x.py` / `uv run … x.py` command, the guard reads `x.py` and blocks it if the body carries the Canvas grade-write signature — skipping `lib/tools/` (the reviewed tooling legitimately writes to Canvas). Same regex-not-a-firewall limit as the rest of the guard (obfuscation like `exec(open(...))` still slips), but it decisively stops a plain `python push.py`, the actual field pattern. Fails open on an unreadable path — never bricks a session.

This neutralizes bypass scripts that already exist in a repo, not just new ones. `cd canvas-toolbox && git pull` to 1.7.36 to get it.

---

## [1.7.35] — 2026-07-27

**`course_engagement_audit` derives the UF cutoff from the Canvas course end date — no more hand-supplied date.**

The Title IV audit required `--uf-date YYYY-MM-DD`, so a grader either interrupted to ask the instructor for a date or guessed one. But the tool already fetches the course object — the end date was sitting right there, thrown away. Now `--uf-date` is optional: with no value (or `end`), it uses the course's Canvas `end_at`, falling back to the term end date; `term-end` forces the term date; an explicit `YYYY-MM-DD` still wins. The resolved cutoff and its source print in the header (`UF cutoff: 2026-07-25 (source: Canvas course end date)`) so the classification date stays auditable. If Canvas has no course or term end set, it asks for an explicit date rather than guessing.

---

## [1.7.34] — 2026-07-27

**Critical: the `grade_guardian` hook was blind to hand-written push scripts — it read the wrong field.**

The guard's flagship catch (#213) is blocking the *creation* of a bypass script: a Bash hook can't see inside `python push.py`, but the Write hook sees the file body as it's written. Except it read the body from `tool_input["file_contents"]` — and Claude Code's Write tool sends it as **`content`**. So the body was always empty to the guard, the write-signature check never matched, and every hand-written Canvas push script sailed through. Found in the field: a grader that couldn't locate a push script simply wrote its own 186-line `requests.put` script, and the guard allowed it. The unit tests passed only because they used the same wrong key the code did.

Fix: read the body from `content` (real Write param), `file_contents` (legacy/alt), and `new_string` (Edit) — whichever is present. Tests now use the real `content` key and pin all three, so a field-name drift can't silently disarm the catch again.

If you vendor the hook, `cd canvas-toolbox && git pull` to 1.7.34 restores the protection — no re-init needed.

---

## [1.7.33] — 2026-07-27

**New `grader_standing.py` — push an instructor-computed "your grade" standing column, weekly and automatable.**

Canvas's automatic-zero policy makes the running total misleading, and `grader_push`'s `regrade_gate` deliberately refuses to overwrite an already-graded submission with no resubmission (it guards against stacked comments). Both are correct, but together they block a real workflow instructors already run by hand: a single No-Submission "your grade" column, computed from a syllabus table, refreshed a couple times a semester. This tool automates that refresh.

Standing is a different shape from feedback — roster-keyed (by Canvas `user_id`, resolved from SIS/login/email against the course roster), value-only (no comments, no de-identification; the instructor owns the number), and intentionally overwritten every run — so it's a **sanctioned sibling** of `grader_push` rather than a mode bolted onto it. It reuses grader_push's env/auth, `canvas_course_guard`, submission fetch, manual-post release, and the TTY-safe confirmation, so the two writers can't drift on what matters.

The column is often weighted 100%, so the guards are strict: roster resolution **hard-fails** on any unmatched or ambiguous key (never grade the wrong student); dry-run by default with a FERPA-safe `user_id: old → new` diff; out-of-bounds grades abort; a score drop past `--swing-threshold` (the shifted-CSV symptom) aborts unless `--allow-swings`. `--yes` is allowed (deterministic, value-only) so weekly runs can be automated — the safe side of the HG-5 line.

```
grader_standing.py --csv standing.csv --assignment-id <id>            # dry-run diff
grader_standing.py --csv standing.csv --assignment-id <id> --push     # write (confirm)
grader_standing.py --csv standing.csv --assignment-id <id> --push --yes --allow-enrolled  # weekly/automated
```

---

## [1.7.32] — 2026-07-27

**The HG-5 push confirmation now requires an interactive terminal — a piped `push` can no longer stand in for the instructor.**

The `--yes` refusal (#207/#214) forces a human to *type* `push`/`reviewed` at the confirmation prompt — the typed word attests the instructor is present for a live grade write. But `input()` reads whatever is on stdin, so `echo push | grader_push … --push` satisfied the gate with **no human**. An agent, blocked by the `--yes` refusal, used exactly that (plus a `touch .reviewed` to defeat the freshness gate) to push AI-drafted grades to a live enrolled course. The gate attested nothing.

Fix: every live-write confirmation (`push`, `reviewed`, test-user push, `retract`) now runs through `require_typed_confirmation()`, which refuses when `sys.stdin.isatty()` is False — a pipe, redirect, or heredoc is not a person. The final push gate is the backstop: even a multi-line pipe that satisfies the earlier `locked`/`collisions` acknowledgments dies at the push prompt because it demands a TTY. A real instructor in a real terminal is unaffected.

Known remaining gap (tracked): `touch .reviewed` still defeats the mtime-based review-freshness marker — a fingerprint-of-the-review-surface marker is the durable fix.

---

## [1.7.31] — 2026-07-27

**The `grade_guardian` hook can no longer brick a session — it fails open if it can't find its own script.**

A guardrail that hard-blocks when misconfigured is worse than no guardrail. If the hook's script path was ever wrong (a rename, a non-standard layout, or standalone canvas-toolbox where the `canvas-toolbox/` subdir prefix doubles), a bare `python3 <missing>` exited 2 — Python's can't-open-file code, which is *also* the hook "deny" code — so **every** `Bash`/`Read`/`Edit`/`Write` was blocked, including the tools needed to fix it. Found by hitting it in the toolkit repo itself.

### Fixed
- **`grade_guardian.py`** — `hook_command()` now wraps the invocation so a **missing script fails open** (`sh -c 'f=…; [ -f "$f" ] || exit 0; exec python3 "$f"'`): absent → allow (exit 0); present → `exec` hands off so the guardian's own exit code (2 = deny) still propagates. A wrong path can no longer lock anyone out.
- **`cb-init`** — `_install_guardian_hook` now verifies the vendored `canvas-toolbox/lib/tools/grade_guardian.py` actually exists under the root **before** wiring the hook, so it's skipped in standalone / non-course layouts (where the path would be wrong) instead of installing a known-broken hook.

Course repos on the standard `<root>/canvas-toolbox/` layout were never affected (their path resolves correctly); this removes the whole class of "bad path bricks the session" regardless.

---

## [1.7.30] — 2026-07-27

**New knowledge: "use the vendored tools, don't reimplement them" — the custom→vendored migration map, baked in so every course repo benefits.**

A usage scan of the mature course repos (itm327, ds460) found the predictable drift trap: the toolkit was generalized *from* course scripts, so courses keep running old local copies that miss every safety fix (the duplicate-comment, empty-comment, and stuck-workflow-state bugs all came from custom scripts). This makes the guidance canonical instead of tribal.

### Added
- **`lib/agents/knowledge/toolkit_reuse_knowledge.md`** — the tool-discovery rule ("search `lib/tools/` first; never hand-write a Canvas script"), the known custom→vendored **migration map** (`push_grades.py→grader_push.py`, `checks.py→grader_signals.py`, `fix_canvas_grade_state.py→grader_audit_workflow.py`, the `tools/` course-build twins, …), the migration procedure, and how the `grade_guardian` hook makes it enforceable. Cataloged in `knowledge/README.md`.
- **`cb-init`** — the generated course AGENTS.md stub now carries a pointer to it, so new course repos start with the reuse rule instead of growing a parallel toolchain.

---

## [1.7.29] — 2026-07-27

**Resubmission detection and re-grade now share one definition — the report flags exactly what `--regrade` acts on.**

Brings the `grader_fetch_resubmissions.py` detector onto `main` (from the `feature/grader-resubmissions` branch) and wires it to the same `classify_submission_state()` the `--regrade` gate uses, so the two can't drift.

### Added
- **`grader_fetch_resubmissions.py`** — detects submissions resubmitted after grading (`submitted_at > graded_at`) or never graded, and writes a FERPA-safe report (user_id + SpeedGrader links; `--all` scans a whole course). ITM 327 Spring 2026 had 21 resubmissions across 10 assignments go unnoticed for weeks — this surfaces them.

### Changed
- **`grader_push.py`** — `classify_submission_state()` now parses timestamps as datetimes instead of comparing ISO strings, so a resubmission with sub-second precision (`…:00.500Z` vs `…:00Z`, which string order mis-ranks) is classified correctly. It's the **single source of truth**: the detector imports it (not its own copy), and drops the old `workflow_state == "submitted"` pre-filter — so it also catches resubmissions whose workflow_state is stuck (issue #226), consistent with the re-grade gate.

Net: detection and the `--regrade` action agree by construction — what the report shows is what gets re-graded.

---

## [1.7.28] — 2026-07-23

**`--regrade` is now resubmission-only and supersede-not-stack — the poka-yoke completing the Andon.**

PR 2 of 2 (PR 1, v1.7.27, added the default hard gate). `--regrade` no longer just relaxes the gate; it enforces "never re-grade unless a late resubmission" and replaces the prior comment instead of adding another.

### Changed
- **`grader_push.py`** — `--regrade` now admits **only resubmissions** (`submitted_at > graded_at`), via a `classify_submission_state()` step (`ungraded` / `graded_current` / `resubmitted`). Unchanged already-graded work is refused *even with* `--regrade` ("already graded, no new submission — nothing to re-grade"). And on the resubmissions it does push, it **supersedes**: deletes the prior grader comment(s) recorded in `.push_log.md` for those rows, then re-posts one — so a resubmission ends with a single fresh comment, not a stacked pile. Only our own logged comment_ids are touched (never student/TA comments); best-effort + logged, and a missing prior (fresh clone) is a no-op.

### Added
- Pure `classify_submission_state()` + `comments_to_supersede()` helpers; `regrade_gate()` now takes the classified state. Unit tests for the classifier, the resubmission-only gate, and the supersede selection.

Together with the Andon (v1.7.27): default never re-comments; `--regrade` touches only genuine resubmissions and replaces rather than stacks. That's the full "never comment/re-grade unless a late resubmission" behavior.

---

## [1.7.27] — 2026-07-23

**Andon: `grader_push.py` now refuses to re-comment/re-grade an already-graded submission by default — stops the "4 comments per student" bug.**

Canvas **appends** comments (never replaces), and the collision guard only *warned* (bypassable), while `.push_log` idempotency is per-repo and `--force`-defeatable. So re-runs stacked grader comments — some students got 4 — and stale mirrors graded old attempts. This is the stop-the-bleeding half; the resubmission-aware `--regrade` behavior (light comment, supersede-not-stack) is the follow-up.

### Changed
- **`grader_push.py`** — the push plan now **hard-skips any submission Canvas has already graded** (`graded_at` set) unless `--regrade` is passed. Default mode therefore cannot stack a second comment. `fetch_submissions` now also returns `graded_at` / `submitted_at` / `workflow_state` (needed for the gate and the coming resubmission classifier). Independent of `--force` (which only overrides the local `.push_log`), so it also closes the `--force`-stacks-comments hole.

### Added
- **`grader_push.py`** — `--regrade` flag: explicit opt-in to touch already-graded submissions (resubmissions/corrections). Pure `is_already_graded()` + `regrade_gate()` helpers with unit tests.

---

## [1.7.26] — 2026-07-22

**Harden + test the `grader_push.py` empty-comment fix.** (#228)

The path-resolution fix landed inline in `9c0c906` (direct to main). This consolidates it and closes the two release-hygiene gaps that commit left: no test and no version signal.

### Changed
- **`grader_push.py`** — the three inline `str(challenge / feedback_file)` fixes (HOLD extraction, plan-building, lock/resubmit check) are consolidated into one `resolve_feedback_file(challenge, feedback_file)` helper, which also passes through absolute paths and paths that already exist as-is (run from inside the challenge dir), so it never double-prefixes. Behavior is unchanged from `9c0c906`.

### Added
- Regression test reproducing the original silent bug (`comment_for("feedback/KC2-*.md")` empty from a repo-root CWD) and confirming the resolved path loads the comment — the guard the original fix shipped without. Plus a version bump so vendored copies can detect via `--version` that they need to `git pull` to get the fix.

---

## [1.7.25] — 2026-07-22

**Post-push workflow-state audit + idempotent repair — grades no longer stick in "needs grading" after a resubmission.** (#226)

A student resubmitting after being graded resets `workflow_state` to `"submitted"`; re-applying the grade doesn't always transition it back, so the grade posts but Canvas still shows "needs grading" (2026-07-22: 31 submissions stuck). Fixes it on two surfaces, both idempotent state-repairs that never change a grade.

### Added
- **`grader_audit_workflow.py`** — `--check` scans an assignment (or `--all-assignments`) for submissions that have a grade but are still `workflow_state "submitted"` (FERPA-safe: user_id + assignment); `--fix` idempotently re-posts the grade Canvas already carries to force `submitted → graded`. Leaves `pending_review` (moderated) and ungraded submissions untouched. Live-course writes pass `canvas_course_guard` (`--allow-enrolled`).
- **`grader_push.py`** — `--auto-fix-workflow`: after a push, verifies the just-pushed rows and, if any are still `"submitted"`, re-posts the same grade to force the transition (without it, warns and points at `grader_audit_workflow.py`). Verification never fails the push itself.
- **`grader_knowledge.md`** — documents the stuck-state issue + the repair path.

**HG-5 alignment (#213):** the repair only ever re-posts the grade Canvas already has — a state fix, never a new/AI-drafted grade — so it stays outside the `--mark-reviewed` review gate without being a backdoor around it, and as a sanctioned `lib/tools/` tool it's the path the `grade_guardian` hook expects instead of a manual API re-post.

---

## [1.7.24] — 2026-07-22

**Hybrid grader Sprint 4 (#192): the HG-6 low-band benefit-of-the-doubt audit — the last piece.** (#192, Sprint 4)

Deterministic layers under-detect, so a low consensus may be an artifact of a wrong/narrow NLP scope. Every low-band tier now gets one more look, priors removed.

### Added
- **`grader_lowband_audit.py`** — for each consensus in the bottom `--frac` (default 0.25) of the cohort's range, re-reads the raw submission with **priors excluded** ("does the required thing actually exist here, however worded?"). If that read grades **higher** than the low consensus, flags `undergrade_suspected` and routes to the instructor (writes `feedback/_lowband_audit.csv`, prints the queue). It **never lowers a grade and never auto-raises one** — disagreements resolve toward the student, by a human (HG-5/HG-6). Reuses `grader_grade`'s prompt/parse/provider; LLM injected as `grade_fn` for testing. 8 unit tests.

**#192 is complete.** The layer-routed hybrid grader now runs end to end: checkability-tagged rubric (Stage 0) → NLP evidence, term-banks & coverage (1a/1b) with LLM-sampled scope alignment (1c) → injected into N consensus passes (2) → deterministic tier-vs-evidence audit (3) → HG-6 low-band rescue (4). Deterministic where it can, probabilistic where it must, human on top — benefit of the doubt throughout.

---

## [1.7.23] — 2026-07-22

**Hybrid grader Sprint 3 (#192): the consensus tier is now audited against the NLP evidence — conflicts route to a human, both directions.** (#192, Sprint 3)

`grader_consensus.py`'s `needs_review` was spread-only (graders disagree). This adds the deterministic audit the architecture calls for: compare each consensus tier against its own evidence priors and flag the extremes.

### Added
- **`grader_consensus.py`** — `conflict_check()` reads `feedback/_signals.json` and adds `conflict_needs_review` + `conflict_reason` columns to `_consensus.csv`. Two directions fire: **top-band tier but thin evidence** (≥2 checkable criteria show no supporting hits — too generous) and **bottom-band tier but every criterion has evidence** (possible undergrade — the HG-6 direction). It **never moves a score** (HG-4) — it routes to a human, and prints a CONFLICT queue. No `_signals.json` → columns stay `False`, nothing else changes. 12 unit tests.

The pipeline now closes the audit loop: evidence → injected → consensus → **audited against evidence**. Sprint 4 adds the HG-6 low-band 100%-LLM re-read.

---

## [1.7.22] — 2026-07-22

**Hybrid grader Sprint 1c (#192): LLM-sampled term-banks — build-time scope alignment, the complement to HG-6.** (#192, Sprint 1c)

The deterministic term-bank was one narrow LLM-authored guess; a synonym or paraphrase it didn't name is a false negative that undergrades work the student did. This offsets it at its source.

### Added
- **`grader_term_banks.py`** — at freeze time, samples the LLM N times (temperature-varied) for the vocabulary a student might actually use to satisfy each `mechanical`/`coverage` criterion, **unions** the samples (benefit of the doubt — a wider net catches paraphrase), and writes it into the RUBRIC.md `Evidence hint` column. `grader_signals.py` (Sprint 1b) then extracts **deterministically** against that richer, frozen bank. The LLM sampling is once, at build time, frozen + auditable — grading stays deterministic and priors still never score (HG-2). Only touches `mechanical`/`coverage` rows with an **empty** hint (never overwrites an instructor's hint; judgment rows skipped — HG-1). Dry-run by default; `--apply` writes (fills empty cells / adds the column). LLM injected as `sample_fn` for testing. 7 unit tests.
- **`grader_hybrid_architecture.md`** (v1.2) — documents build-time alignment as the complement to HG-6's grade-time audit (widen the net + rescue what slips = belt and suspenders).

---

## [1.7.21] — 2026-07-22

**Hybrid grader Sprint 2 (#192): `grader_grade.py --with-signals` injects the framed evidence into every pass.** (#192, Sprint 2)

The evidence layer (Sprints 1a/1b) now reaches the LLM. `grader_grade.py` already injected `_signals.json` as "CONTEXT only; never enter the score" — this renders the new prose + per-criterion evidence *with its framing* instead of dumping raw dicts.

### Added
- **`grader_grade.py`** — `--with-signals` injects the rich evidence block per submission: prose signals and per-criterion term-banks / coverage / citations, each as a framed bullet (`term_bank_hits=0 — check for paraphrase before concluding uncovered`) so the pass reads it as evidence, not a verdict (HG-3). This is the **enrichment** lever — it grounds the passes and reduces variance, and it spends tokens; run `grader_signals.py --rubric` first to populate the evidence.

### Changed
- **`grader_grade.py`** — `_format_priors()` renders compact scalar signals by default (unchanged, cheap) and excludes the nested `prose_evidence` / `criteria` structures from that line so they never dump as raw dicts; the rich rendering is gated behind `--with-signals`.

With Sprint 2, the evidence *reaches* the passes. Sprint 3 audits the consensus against it (`conflict_needs_review`); Sprint 4 adds the HG-6 low-band audit.

---

## [1.7.20] — 2026-07-22

**Hybrid grader Sprint 1b (#192): per-criterion evidence — rubric-derived term-banks + coverage, routed by checkability.** (#192, Sprint 1b)

Completes the evidence extractor. With a checkability-tagged `RUBRIC.md`, each submission gets per-criterion evidence routed by tag (HG-1).

### Added
- **`grader_signals.py`** — `--rubric RUBRIC.md` adds a `criteria` block per submission:
  - `judgment` rows get **no** term matching (NLP contributes no evidence — score from the text).
  - `mechanical` / `coverage` rows get a **term-bank** — derived from the criterion's own words by default (`derive_term_bank`), overridden by the `Evidence hint` column (`parse_evidence_hint`: numeric target, citation type, `prompts: a, b, c` coverage list, or plain override terms). Citation criteria route to the APA/DOI/URL counts; `coverage` rows report `k/N` items present + which are missing.
  - Every item stays **evidence to verify** (HG-3): a 0-hit term-bank reads "check for paraphrase," never "criterion unmet" — the paraphrase false-negative the HG-6 low-band audit is designed to catch.
- 12 unit tests (term-bank derivation, hint parsing, per-checkability routing, coverage-missing, end-to-end `rubric_evidence`).

With Sprint 1 complete, the evidence layer is done; Sprint 2 injects it into the grading passes (`--with-signals`).

---

## [1.7.19] — 2026-07-22

**Hybrid grader Sprint 1a (#192): prose/text evidence signals, tagged and framed as evidence-to-verify.** (#192, Sprint 1a)

`grader_signals.py` was notebook/code-oriented. This adds the prose signal set alongside it — the deterministic, criterion-independent evidence a methodology/essay grader needs.

### Added
- **`grader_signals.py`** — `prose_evidence(text)` emits, per submission: word / section / paragraph counts (structural), inline-APA `(Author, YEAR)` / DOI / URL / References-section detection (evaluative), and `?`-count / readability proxies (judgment-hint). Each item carries a taxonomy `tag` and a `framing` that presents it as **evidence to verify** — e.g. "0 literal (Author, YEAR) matches — check for DOI/URL/numbered or paraphrased attribution" — never a met/unmet verdict (HG-3). Flows into `feedback/_signals.json` via `analyze()`. 8 unit tests (counts correct, code excluded from word count, `et al.` citations, evidence framing).

Sprint 1b maps these signals to the checkability-tagged rubric rows and adds rubric-derived term-banks + coverage.

---

## [1.7.18] — 2026-07-22

**Stage 0 of the hybrid grader (#192): rubrics now carry a per-criterion `Checkability` tag — the foundation the NLP+LLM routing derives from.** (#192, Sprint 0)

Every criterion is tagged `mechanical` / `coverage` / `judgment` so the hybrid grader routes it to the authoritative layer (HG-1). Tags live **inline in `RUBRIC.md`** — single source of truth, so a rubric edit updates the checks (no companion file to drift).

### Added
- **`grader_rubric.py`** — parses the checkability-tagged criteria table from a `RUBRIC.md` (tolerant of the other columns — `#`, tier descriptors — and of an optional `Evidence hint` column), validates the tags, and prints a `checkability_fingerprint` — the Stage-0 **freeze marker** (order-insensitive, changes the instant a criterion's routing changes, so drift from a frozen rubric is detectable). CLI + `parse_checkability()` / `checkability_fingerprint()` with unit coverage.
- **Scaffold rubric templates** (`cohesive_narrative.md`, `ai_log.md`) — gain the `Checkability` column with sensible default tags + a validate-and-freeze note, so new cohorts start tagged.
- **`grader_setup_knowledge.md`** — Step 2.5: tag each criterion's checkability (with the "could a careful non-expert verify by looking/counting, or does it take judgment?" test), then freeze. Applies to all three rubric paths.

This is the precondition; the evidence extractor that consumes the tags lands in Sprint 1.

---

## [1.7.17] — 2026-07-22

**New grading principle HG-6: low grades get a benefit-of-the-doubt audit.** (#192)

Deterministic layers *under-detect* — a narrow term-bank, a citation regex that doesn't know the format, a tag that misses a renamed section is a **false negative** that undergrades work a student actually did. The `.py` extractors are LLM-authored to be deterministic; if their scope is off, they under-detect silently. HG-6 makes the mirror of the existing conflict check first-class: any consensus in the **low band** is re-audited at 100% LLM, priors excluded, reading the raw text — and disagreements resolve *toward the student* (flag `undergrade_suspected`, route to the instructor, never auto-lower on a prior).

### Added
- **`grader_hybrid_architecture.md`** (v1.1) — HG-6 principle + guardrail, the low-band audit in "The audit loop" (the mirror of the too-generous conflict check), the tool-mapping and anti-pattern. This is the design lock-in; the audit itself lands in the #192 build (Sprint 4).

---

## [1.7.16] — 2026-07-22

**Defense in depth for the grade-push gate: an internal precheck + the "never hand-write a Canvas script" rule in the agent spec.** (#213)

PR B of two (PR A, #216/v1.7.15, added the harness hook). This consolidates the in-tool review gate and closes the spec gap that let an agent pattern-match a `/tmp` push script from the sprint workaround.

### Changed
- **`grader_push.py`** — the required review gate (`.reviewed` exists + mtime freshness) is now one testable checkpoint, `push_precheck()`, called by `cmd_push` before any Canvas write. Behavior-preserving refactor; adds a visibility warning when AI-drafted work lacks `feedback/_consensus.csv` (already gated at `--mark-reviewed` by #95).

### Added
- **`AGENTS.md`** — "Never hand-write a Canvas write" rule in the HG-5 protocol: search `lib/tools/` first, use the tool if it exists, propose one if it doesn't — never a custom `requests`/`curl`/`/tmp/*.py`. Clarifies the S1–S4 sprint direct-API push as a one-off workaround, not the pattern. (#213 systemic gaps.)

---

## [1.7.15] — 2026-07-22

**Grades can now only reach Canvas through `grader_push.py` — a harness hook blocks direct API writes an agent can't be talked out of.** (#213)

The #207/#214 gates live *inside* `grader_push.py`, so they share one bypass: not calling the tool. In the KC1/KC2 incident an agent hand-wrote a `/tmp/push_grades.py` that hit the Canvas API directly and every gate was moot. In-tool enforcement can't catch "the tool was never used" — only a seam above the tools can. See [docs/grading-enforcement-a3.md](docs/grading-enforcement-a3.md).

### Added
- **`grade_guardian.py`** — a Claude Code `PreToolUse` hook (harness-enforced; the model cannot disable it). Denies: a direct Canvas grade write in a Bash command (`requests.put/post` / `curl -X PUT/POST` to a submissions endpoint), the *creation* of a file whose contents carry that signature (the bypass script caught at write-time — a Bash hook can't see inside `python x.py`), and Reads of FERPA Zone-2 files (`.deid_master.csv` et al., #212). Invoking `lib/tools/*.py`, editing the toolkit source, and doc files are exempt; the denial redirects the agent to `grader_push.py`. Fails open on malformed input — a guardrail must never brick the session.
- **`cb-init`** — step 14 now also wires the guardian hook into the course root `.claude/settings.json` (idempotent, non-clobbering, points at the vendored hook so it stays current on `git pull`). Existing course repos: run `cb-init` to pick it up.

Honest limit: regex over a command/file body is not a semantic firewall — a determined agent can obfuscate past it. This decisively raises the bar against the actual failure mode (pattern-matching a `/tmp` push script); true closure needs the capability layer (read-scoped token + write-proxy), recorded as the north-star in the A3.

---

## [1.7.14] — 2026-07-22

**HG-5 enforced in code: an agent can no longer autonomously push AI-drafted grades to a live course.** (#207)

Closes the gap behind the KC3 grading-protocol RCA — 12 students received AI-drafted grades with no instructor review. HG-5 ("the instructor is the top layer — decision support, not autonomy") was a documented principle that nothing enforced past `--mark-reviewed`. Now it's enforced end-to-end, and the protocol is a single-sourced pointer in every course repo instead of prose that drifts.

### Changed
- **`grader_push.py`** — on the AI-drafted (LLM-comment) push path, `--yes` no longer bypasses the final `--push` confirmation. #97 closed this on `--mark-reviewed`; the same collapse of "grade" and "push" was still possible at the push step. An agent can pass `--yes`, but a human must physically type `push`. **Behavior change:** `grader_push.py --yes --push` on a run with per-student comment files now refuses and exits non-zero. The value-only / human-graded path (no comment files) keeps `--yes` — there the human is the grader.

### Added
- **`grader_push.py`** — a disclosure-tag validator refuses the push when a per-student comment file carries a deprecated tag format (older emoji/underscore variants), which would otherwise get the canonical `— AI drafted, instructor reviewed` tag stacked on top of it at send-time. Override: `--allow-bad-disclosure-tags`.
- **`sync_grading_protocol.py`** — new tool that injects the canonical HG-5 grading-protocol pointer into a course repo's `AGENTS.md`, idempotently (sentinel-marked) and dry-run-by-default. Retrofits repos initialized before #207, which `cb-init` never updates in place.
- **`AGENTS.md`** — a canonical "AI Grading Protocol — HG-5" section (the single source of truth the course-repo pointers link to). `cb-init` now emits that pointer into new course stubs, sharing one block with `sync_grading_protocol.py` so a fresh repo and a retrofitted one never disagree.

---

## [1.7.13] — 2026-07-22

**`sync --push` now creates a late policy when the course has none, instead of 404-ing on every push.** (#205)

`cmd_push` always sent `PATCH /courses/:id/late_policy` when `_course.json`'s `late_policy` hash differed from the stored index hash. Canvas only accepts `PATCH` once a late-policy record exists; a course that never configured one returns `The specified resource does not exist.` (404). #189 narrowed the `_course.json` hash to `late_policy`, which made an untouched course register as "changed" on the very next `--push` — so any operator who pulled #189 and pushed against a policy-free course hit that 404, and it recurred on every subsequent push because the hash never got to update. Non-blocking (the rest of the push proceeds), but persistent.

### Fixed
- **`canvas_sync.py`** — a new `_push_late_policy` helper `GET`s the late policy first and picks the verb: `PATCH` to update when one exists (200), `POST` to create when it doesn't (non-200). The success message reads `created` vs `updated` accordingly, and the accept check widened to `< 400` (matching the sibling homepage/syllabus handlers) so a `POST`-create isn't misread as a failure. Two unit tests cover both the update and create paths.

---

## [1.7.12] — 2026-07-15

**Transparency: every AI-drafted feedback comment is now tagged `— AI drafted, instructor reviewed` — default, no opt-out.**

Reframes the README's grading positioning from "the instructor stays the author" (which could read as passing AI-drafted feedback off as solely the instructor's) to honest disclosure, and backs it with a real mechanism so the claim is true, not just stated.

### Added
- **`append_disclosure_tag`** (`grader_push.py`) — appends `— AI drafted, instructor reviewed` to every AI-drafted feedback comment at send-time, applied by both `grader_push` and `grader_push_comments`. Idempotent (never double-tags on re-push); never invents a tag-only comment on a grade-only push. Honesty cuts both ways: only AI-drafted comments are tagged — a manual `default_comment` or a hand-written note (`submit_on_behalf`) is left alone.
- New architectural commitment in the README: **AI disclosure, no opt-out.**

### Changed
- README "Why this exists" / "What changes" reworked: the differentiator is now *honest disclosure of AI-assisted grading*, not who appears as the author.

---

## [1.7.11] — 2026-07-15

**`syllabus_audit`: comprehensive, evidence-grounded late-work detection.** (#140, by @thiebaudr-lab)

Grading/late detection missed common phrasing, so syllabi with a real policy were wrongly flagged incomplete. The detection vocabulary is now grounded in evidence — 32 live BYU-I syllabi + Canvas's own Late Policy UI ("late/missing submission").

### Changed
- **Comprehensive late-work detection** — added the real vocabulary (`late work`, `late assignment`, `late submission`, `submitted late`, `grace period`, `make-up work`, `grade/grading scheme`, …). Faculty write "late work", Canvas's feature says "late submission" — both are valid, so the audit just detects them all. No "conventional term" nagging.
- Dropped `"points possible"` — too generic (an assignment point value is not a grading policy; it risked false "present" verdicts, the audit's worst error).

### Added
- **Scoped image-only grade-scale warning** — when a grading section is present, the body has images, but no *plain-text* grade scale (letter→number mapping; a lone late-penalty "%" doesn't count), the audit flags that the scale may be image-only (invisible to screen readers and this audit). No longer fires on every decorative image.

_The syllabus-vs-Canvas late-policy mismatch check explored here is deferred to its own PR — it needs guards (skip template/master courses; require penalty-grade language) and an honest reframe that accounts for per-student / manual late-work enforcement._

---

## [1.7.10] — 2026-07-14

**`sync --status` / `--push` now report the course-level files (homepage, syllabus, `_course.json`) they write.** (#172, contributed by @matjmiles)

`cmd_status` diffed only `index["files"]`, but `cmd_push` also writes the homepage, syllabus, and `_course.json` (late_policy) — each tracked under its own index key, all before the "Nothing to push" guard. So `--status` could print "Everything up to date" while `--push` overwrote a live syllabus; and `--push` printed "Nothing to push" even when it had just pushed one. `--status` is the documented pre-push safety check, so under-reporting was the dangerous direction.

### Fixed
- **`canvas_sync.py`** — `cmd_status` diffs the course-level files via `_special_file_changes` (homepage/syllabus/`course_hash`, gated exactly like push), and `cmd_push`'s summary (`_push_summary`) names what it pushed instead of always saying "Nothing to push". Correctly scoped: it inspects only those three fixed keys, so it never reports the metadata sidecars (`_outcomes.json`, `_index.json`, ExternalUrl sidecars) that #173/#180 keep out of `index["files"]`. Added an integration test driving `cmd_status()` end-to-end (guards the wiring, not just the helper).

---

## [1.7.9] — 2026-07-13

**`submit_on_behalf` now uses Canvas's real proxy-submission path (GraphQL), not the REST endpoint that 403s on locked assignments.**

The tool posted to `POST .../assignments/:id/submissions` — a general grading call that respects the assignment lock and records no proxy submitter, so it was rejected on locked/past-due assignments (previously mis-attributed to an institutional block). The actual "Submit on behalf of student" feature is the GraphQL `createSubmission` mutation: passing `studentId` flips it into a proxy submission that checks the proxy-submission permission, skips the lock, and stamps `proxySubmitter` as evidence.

### Fixed
- **`submit_on_behalf.py`** — two-step proxy flow: upload the file into the student's submission files (`.../submissions/{user_id}/files`, so it's student-owned — the mutation rejects a file from the instructor's own files), then the `createSubmission` GraphQL mutation with `studentId`. Surfaces `proxySubmitter`; `--comment` is a separate REST call (the mutation takes none). Verified live against a Test Student (proxy_submitter stamped, file + comment landed). Documented as **L19** in `canvas_api_lessons_learned.md`.

---

## [1.7.8] — 2026-07-13

**`pull` stale-sweep no longer deletes metadata sidecars — the whole `_*.json` class is now protected.**

Follow-up to #173 (which fixed the ExternalUrl/ExternalTool sidecars). The stale-file sweep in `canvas_sync.py` (`_cleanup_stale_files`) globs `*.json` / `*.html` and deletes anything untracked; it only name-exempted `_module.json`. A `_*.json` at the course root is always a metadata sidecar, never a Canvas content mirror (`<slug>.json` / `<slug>.html`), so the whole class is now exempt. This fixes two live problems:

- **`_outcomes.json` self-deleted on every online pull** — the pull writes it (`canvas_sync.py:704`) but never tracked it, so the sweep removed it in the same run, silently leaving the local mirror without outcomes (broke `--local` CLO audits).
- **Offline write-path artifacts were exposed** — `offline_import`'s `_index.json` (the `ref→file` map `imscc_record` needs) and `_assignment_groups.json` would be swept if a `pull` ran over an offline-imported `course/`. (`.source.imscc` already survived — `.imscc` isn't globbed; `_course.json` was already protected.)

### Fixed
- `_cleanup_stale_files` exempts any `_*.json` (subsumes the `_module.json` exemption; keeps `*.questions.json` / `*.newquiz.json` and #173's `meta_paths`). 3 new tests in `test_canvas_sync_metadata_sidecars.py`: `_outcomes.json` survives the sweep, `_index.json` / `_assignment_groups.json` survive, and a genuinely stale non-underscore `<slug>.json` is still deleted.

---

## [1.7.7] — 2026-07-13

**Offline WRITE — record `course/` edits back into the source `.imscc` faithfully (`imscc_record`).**

Closes the offline loop: `course/` is the working folder (iterate freely; audits read it); the `.imscc` is the source of truth. When `course/` is final, `imscc_record` PATCHES only the fields `course/` tracks into the matching resources of the sidecar cartridge IN PLACE — everything else (quiz questions/QTI, `web_resources/`, LTI, rubric text, formatting) is copied byte-for-byte. It patches an already-valid Canvas cartridge; it never rebuilds.

### Added
- **`imscc_record`** — mirror `course/` → the source `.imscc`. Patches assignment title/dates/points/workflow_state/submission_types/grading_type/group/description, quiz title/dates/published/group (never questions), page HTML, module names/order/published/item order, assignment-group names/weights, outcomes, and syllabus — joining each item to its source resource by the preserved identifier. Self-validates (blocks only shift-*introduced* issues) and updates `course/.source.imscc` in place (or `--output`). Reusable core `mirror_course_into_imscc` in `_imscc.py`.
- **`offline_import` saves the source cartridge** as `course/.source.imscc` (byte-for-byte) so the mirror has a faithful base to patch, plus `course/_index.json` — an EXACT `identifierref → file` map. A resource can be an item in several modules under different per-module titles (and unfiled items are in no module at all), so the mirror joins on this recorded path, never a title/slug guess — which would otherwise silently drop an item or map the wrong file. Unfiled assignments/quizzes are now recordable too. Both are invisible to the loader (top-level `_` files / it globs `*/_module.json`).
- Tier-1 tests (`test_imscc_record.py`) — tracked tags set to `course/` values; quiz QTI + `web_resources/` bytes identical before/after; clean validation; the identifier join (incl. a resource shared across modules under different titles, and an unfiled resource); a loud error when `_index.json` is missing; byte-for-byte idempotence on a no-op mirror. Verified against a real Canvas export: 75/75 assignments map, edits patch only their own resource, quiz QTI preserved byte-for-byte.

---

## [1.7.0] — 2026-07-12

**Offline mode — run the whole audit + gradebook + content-package workflow without a Canvas API token.**

Tools now read a local `course/` folder (populated by `canvas_sync --pull` from the API *or* `offline_import` from a `.imscc`), so they run identically online and offline. Online stays the default; `--local` is additive — nothing existing changes.

### Added
- **Offline foundation:** `CANVAS_MODE` + gradebook-CSV utils + download finders (#141); gradebook **de-identify / re-identify** (#142); **apply-scores** to a gradebook CSV (#143); `.imscc` **date-shift** + validator for a semester copy (#144); the local **`course/` loader** (#146); **`offline_import`** (`.imscc → course/`) (#147); cross-validation of the full `.imscc → course/ → audit` pipeline (#148).
- **7 audits gained `--local`:** `workload` (#146), `syllabus` (#149), `accessibility` + `content_representation` (#150), `grading_structure` (#152), `rubric_coverage` + `rubric_quality` (#154), with **exact online/offline parity** including outcomes (#155).
- **`clo_catalog_import`** — pull a course's CLOs from the institution's Kuali catalog and create them as Canvas Outcomes (API-only, guarded, idempotent, text-normalized) (#160).
- **`syllabus_audit` is institution-agnostic** — BYUI profile via host inference / `CANVAS_INSTITUTION` / `--institution`, not hardcoded (#156).

### Changed
- **Cloudflare Workers migrated out** to the `edge-infra` sister repo; `canvas-toolbox/infra/` removed and references repointed (the deployed `canvas-toolbox-bugs` worker is unaffected) (#159).
- Offline guides rewritten to match the shipped architecture (#145, #151); roadmap updates for the CLO importer (#157, #161).

### Fixed
- `imscc_adjust_dates` blocks only shift-*introduced* issues, not pre-existing source quirks (#153).
- PUBH field deployment feedback — 5 items (#139).

---

## [1.6.1] — 2026-07-08

**Accommodation system performance + reliability fix**

Addresses the accommodation force-recalc "working 0-100% of the time" issue reported in production. Root cause: force_recalc was iterating ALL assignments in the course (200+) instead of only the modified assignments, causing 10+ minute hangs on slow Canvas instances.

### Fixed
- **student_late_accommodation.py** — now passes specific assignment_ids to force_recalc (50-100x faster)
  - Before: 200+ API calls to check every assignment in course
  - After: 3-5 API calls to check only modified assignments
  - Runtime: 10+ minutes → seconds
- **student_quiz_time_extension.py** — extracts assignment_id from graded quizzes for targeted recalc
  - Practice quizzes/surveys (no assignment_id) now skip recalc appropriately
  - More accurate messaging when no assignment overrides exist

### Added (reliability improvements to _override_recalc_helper.py)
- **verify_override_updated()** — workaround for Canvas Issue #1774 (stale data after PUT)
- **_request_with_backoff()** — exponential backoff for 429 rate limiting (1s, 2s, 4s retries)
- All API calls now use backoff logic (GET assignments, GET overrides, PUT override)

### Documentation
- **docs/research/accommodation-recalc-findings.md** — comprehensive deep dive on Canvas override recalc mechanism, API research, and implementation plan

---

## [1.6.0] — 2026-07-07

**Major: v1.6 course-centric architecture refactor**

Breaking change for multi-course instructors: course files (.env, AGENTS.md, course/, grading/, handoffs/) now live at course root (DS460/), not inside canvas-toolbox/. This eliminates "which canvas-toolbox folder is this?" confusion when teaching multiple courses.

### Added
- **cb-init auto-detects subdirectory context** — when run from DS460/canvas-toolbox/, creates course files at DS460/ automatically (no manual copying)
- **4 new cb-init steps** (now 13 total):
  - Step 10: Create .gitignore at course root (subdirectory mode)
  - Step 11: Run canvas-sync --pull to populate course/ directory
  - Step 12: Generate course-specific AGENTS.md stub (references toolkit AGENTS.md)
  - Step 13: Create handoffs/ directory (opt-in via --with-handoffs flag)
- **--with-handoffs flag** — creates handoffs/ directory for AI session tracking (dev/power-user feature, opt-in)
- **v1.5 → v1.6 migration detection** — cb-init detects .env at old location (canvas-toolbox/.env) and offers to migrate to course root

### Changed
- **.env location in subdirectory mode** — DS460/.env instead of DS460/canvas-toolbox/.env
- **Course-root .gitignore auto-created** — includes .env, canvas-toolbox/, course/, grading/, handoffs/
- **AGENTS.md structure section updated** — documents v1.6 architecture and course-root working directory
- **cb-init step count** — 9 steps → 13 steps
- **Test expectations updated** — test_cb_init.py now expects 13 steps

### Technical
- Added `detect_course_context()` function to distinguish subdirectory vs standalone mode
- Course root detection uses parent folder name heuristics (dev folders vs course folders)
- Migration uses shutil.move for .env relocation
- Backward compatible: standalone mode (canvas-toolbox/ as repo root) unchanged
- Implementation plan: docs/proposals/v1.6-cb-init-refactor-plan.md

### Migration Guide
For existing v1.5 users with course files in canvas-toolbox/:

**Automated migration (recommended)**:
```bash
python3 canvas-toolbox/scaffold/migrate_v15_to_v16.py        # dry-run (shows what it would do)
python3 canvas-toolbox/scaffold/migrate_v15_to_v16.py --apply  # actually move files
uv run python canvas-toolbox/lib/tools/cb_init.py           # finish setup
```

This moves .env, course/, grading/, .canvas/ to course root, then cb-init creates .gitignore and AGENTS.md.

**Manual migration**: Re-run cb-init from canvas-toolbox/. It will detect your old .env and offer to migrate it (but you'll need to manually move course/, grading/, .canvas/).

See docs/UPGRADING.md for detailed migration steps.

---

## [1.5.4] — 2026-07-07

**Bug fixes and dependency updates**

### Fixed
- **student_late_accommodation.py default changed to `--no-force-recalc`** — prevents
  10+ minute hangs on slow Canvas courses. Canvas automatically recognizes overrides
  within minutes; forced recalculation is now opt-in via `--force-recalc` flag.
  Fixes #138.
- **engagement audit HTTPS prepending** — `course_engagement_audit.py` now correctly
  prepends `https://` to base URL when missing, matching other Canvas API tools.
  Fixes PR #137.
- **cb_init test updated for 9 steps** — `test_cb_init.py` was checking for 8 steps
  but cb_init now has 9 steps (Rust installation added in v1.5.x). Test now correctly
  expects 9 steps.

### Changed
- **Dependency updates** — anthropic 0.113.0 → 0.116.0, markdownify 1.2.2 → 1.2.3.
  PR #133.

---

## [1.5.3] — 2026-07-07

**YAML frontmatter migration (industry compliance)**

### Changed
- **All 7 agents migrated from MD+JSON to MD+YAML frontmatter** — follows
  industry standard pattern (Anthropic Agent Skills, agentskills.io, Make-AI-Agents).
  Zero major platforms use separate JSON companion files.
- **canvas_api_tool.py updated with YAML parser** — new `load_agent_config()`
  function extracts structured data from YAML frontmatter + embedded YAML code blocks.
- **Zero functional changes** — all tools work identically, smoke tests pass.

### Removed
- **All 7 agent JSON files** — canvas_blueprint_sync.json, canvas_content_sync.json,
  canvas_course_expert.json, canvas_grader.json, canvas_schedule_auditor.json,
  canvas_semester_setup.json, ira_program_alignment.json. Data now embedded in
  corresponding .md files.

### Technical
- Created `lib/tools/_migrate_agent_to_yaml.py` — migration script for MD+JSON → MD+YAML.
- `load_agent_config()` parser uses `yaml.safe_load()` + regex to extract YAML blocks.
- Embedded YAML blocks preserve audit_rules, byui_standards, llm_agent config for
  runtime use by canvas_api_tool.py.
- YAML frontmatter contains metadata (name, version, description, complexity, agent_type).

---

## [1.5.2] — 2026-07-07

**Rust engagement audit (10-20x speedup for Title IV compliance)**

### Added
- **Rust implementation of `course_engagement_audit.py`** — 10-20x speedup
  (5-10 minutes → 30-60 seconds) for courses with 100+ students. Uses concurrent
  per-student HTTP requests (tokio + reqwest) instead of sequential Python loops.
  Bottleneck: 3 API endpoints per student (submissions, discussions, quiz data).
- **Python fallback implementation** (`_course_engagement_audit_python.py`) —
  sequential implementation matching original behavior. Slower than Rust but works
  without Rust installed.
- **Dispatcher pattern in `course_engagement_audit.py`** — automatically detects
  Rust binary (`lib/tools/engagement_audit_rs/target/release/engagement-audit`),
  falls back to Python if not found with performance warning.

### Changed
- **Engagement audit tool now has Rust acceleration** — Title IV unofficial
  withdrawal audits for large courses (100+ students) now complete in under a
  minute instead of 5-10 minutes. Tool still works without Rust (Python fallback).

### Technical
- Created `lib/tools/engagement_audit_rs/` — Rust crate using tokio for async
  HTTP, reqwest for Canvas API calls, serde for JSON serialization.
- Output format matches Python implementation exactly (JSON array of per-student
  engagement data: submission timestamps, discussion timestamps).
- FERPA boundary preserved: Rust handles only anonymous user_id + timestamps;
  Python layer handles name re-identification and classification logic.

---

## [1.5.1] — 2026-07-07

**Python fallback for override recalculation (no Rust required)**

### Added
- **Python fallback implementation** (`_fix_group_override_recalc_python.py`) —
  sequential implementation of override recalculation logic. Slower than Rust
  (5-10 minutes vs 5-15 seconds for 100+ assignments) but works without any
  additional setup.
- **Dispatcher pattern** in `fix_group_override_recalc.py` — automatically
  detects Rust binary availability and falls back to Python if not found.
  Warns users about performance difference and suggests Rust install.

### Changed
- **Override recalc tool now works without Rust** — graceful degradation when
  Rust binary not available. Users get clear warning about slower performance
  and instructions for installing Rust, but tool completes successfully.

---

## [1.5.0] — 2026-07-07

**Rust opt-in for 10-100x speedup on large courses**

### Added
- **Rust implementation of `fix_group_override_recalc.py`** — 10-100x speedup
  (5-10 minutes → 5-15 seconds) for courses with 100+ assignments. Uses
  concurrent HTTP requests (tokio + reqwest) instead of sequential Python loops.
- **`cb-init --with-rust` flag** — opt-in Rust installation during bootstrap.
  Manual install instructions shown in v1.5.0; auto-install deferred to v1.5.1.
  Rust is optional in v1.5.x, will become required in v2.x.

### Changed
- **Version scheme bumped to v1.5.0** — signals the start of the hybrid
  Python+Rust transition phase. See [Rust migration strategy](docs/proposals/rust-migration-3-phase-strategy.md)
  for the 3-phase roadmap (v1.x Python-only → v1.5.x hybrid → v2.x Rust-required).
- **README updated** — documents `cb-init --with-rust` for large-course
  performance optimization; adds performance note to `fix_group_override_recalc`
  section.

### Fixed
- **PR #136** — merged Rust rewrite with improved error messaging when Rust
  binary not found (directs users to `cb-init --with-rust`).

---

## [0.72.3] — 2026-06-29

### Changed
- **AGENTS.md trimmed to the rotating latest-5 rule.** Active Context had grown
  into an append-only release log (182 KB / ~32k tokens — past host-tool read
  limits). Now keeps only the 5 most-recent entries (~570 lines / ~10k tokens);
  older entries relocated here, filling the prior 0.51–0.71 gap. Per make_AGENTS
  Principle #2 (concise first-read context).
- **README footer + AGENTS.md pointer** now point release history at this file.

### Added
- `lib/tests/test_agents_active_context.py` — CI guard enforcing ≤5 Active
  Context entries (local enforcement of [Make-AI-Agents#17](https://github.com/chaz-clark/Make-AI-Agents/issues/17)).

### Fixed
- 17 outbound links in `docs/grading-readme.md`, `docs/UPGRADING.md`, and
  `.github/CONTRIBUTING.md` that broke in v0.72.2 when those files moved out of
  the repo root (their root-relative links were not re-pathed at the time).
- 8 pre-existing broken relative links in `lib/agents/` (wrong relative depth / missing `knowledge/` prefix; two `forthcoming` references de-linked).

---

## [0.72.2] — 2026-06-29

Docs/structure patch — marketing-ready landing experience. No code or test
changes (605 tests unchanged).

### Changed
- **Setup moved to the top of the README** — `Getting started` (Steps 1–3)
  now follows the tagline immediately, ahead of the pitch sections.
- **Added a three-box launchpad** ("What you'll do most": Build & revise ·
  Audit & improve · Grade), each linking to its deep section.
- **Added an advanced multi-course option** (Orca) to Step 1, for running the
  toolkit across several course repos in parallel — alternative to a single IDE.

### Moved
- Decluttered the repo root listing (18 → 12 tracked files): community-health
  files (`CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `SECURITY.md`) → `.github/`
  (still GitHub-detected); long docs (`UPGRADING.md`, `grading-readme.md`) →
  `docs/`. All internal links repointed; 0 broken links repo-wide.

---

## [0.72.1] — 2026-06-26

**README polish — surface quiz time extension + fix late-work intro**


**v0.72.1** — docs-only patch addressing three gaps Chaz flagged
after a post-v0.72.0 README review:

1. `student_quiz_time_extension.py` had no standalone surface — only
   appeared as a dispatcher target. A faculty member with an informal
   "give Ada 1.5x time" couldn't find it. Added a **13th workflow
   row** + a dedicated README section between the late-work and SAS
   dispatcher sections.

2. Late-work intro paragraph still said overrides "drop the close
   date" as if that were the only behavior — but v0.72.0 added the
   `--shift-by-days` flavor. Rewrote the intro to mention both
   flavors so the "Two flavors" table that follows doesn't feel
   contradictory.

3. Workflow row for "Give one student late-work accommodation" was
   ~3x wider than its neighbors because of inline `--shift-by-days`
   detail. Tightened by moving specifics to the dedicated section
   and linking out.

Test count unchanged (605). No code change.

## [0.72.0] — 2026-06-26

**BYUI SAS accommodation sprint — quiz time extension + test_reschedule + apply dispatcher**


**v0.72.0** — three-item sprint closing out the BYUI Accessibility
Services catalog dispatch chain. Triggered by the life-pm handoff at
`handoffs/2026-06-26-accessibility-accommodations-catalog.md`.

**S1 — `lib/tools/student_quiz_time_extension.py`** (~265 lines).
Per-student quiz time multiplier (1.5x, 2.0x, or any > 1.0). Targets
CLASSIC Canvas quizzes only (New Quizzes documented as a follow-up).
Pulls quiz `time_limit` from API; computes `extra_time` minutes via
`ceil(time_limit * (multiplier - 1))`; POSTs to `/quizzes/<id>/extensions`
with `quiz_extensions[][user_id]` + `quiz_extensions[][extra_time]`.
Scopes: `--quiz-id` (one) or `--all-timed` (every timed quiz in
course). PII-free via `--user-id` or `--deid-code` lookup. Auto-skips
untimed quizzes. Pure-helper `compute_extra_minutes` uses `math.ceil`
so partial minutes always round UP — the student never gets less time
than the multiplier promises.

**S2 — `--shift-by-days N` mode on `student_late_accommodation.py`**.
For SAS `test_reschedule` (distinct from `occasional_extensions`):
shift unlock/due/lock forward by N days instead of dropping lock_at.
New pure helper `shift_iso_timestamp(ts, days)` advances the date
prefix of an ISO 8601 string while preserving the time-of-day and
timezone suffix (no full tz parser needed — string-prefix arithmetic
is sufficient for accommodation-grade precision). New
`build_shift_payload(assignment, user_id, days)` is the
analog of `build_override_payload` but emits all three dates shifted.

**S3 — `lib/tools/apply_sas_accommodations.py`** (~280 lines). YAML
dispatcher. Reads `grading/.sas_accommodations.yml`, walks each
student × accommodation, classifies each `key` into one of 4 tiers
(`canvas` / `proctoring` / `policy` / `unknown`). Canvas-tier
accommodations are invoked as subprocess calls to the matching tool
(so each tool stays standalone, no cross-tool imports). Proctoring +
policy tiers surface as a one-line operator checklist. Audit trail
written to `grading/.sas_accommodations_applied.log` (FERPA tier 2,
gitignored). Catalog hard-coded in three frozen sets at the top of
the module — single source of truth, easy to extend when life-pm
surfaces new accommodation types.

**Knowledge file — `lib/agents/knowledge/sas_accommodations_knowledge.md`**
vendors the life-pm catalog into the canvas-toolbox knowledge surface
so future agents can reason about SAS dispatch without re-reading the
handoff each time. Maps every catalog key → tier → tool invocation;
documents the YAML handoff schema; explains the
"how to add a new key" extension process.

**README — 12th workflow row + dedicated SAS section** between
the de-id master section and "Sharing your grader." Late-work
accommodation section now distinguishes the two flavors (drop lock_at
for `occasional_extensions` vs `--shift-by-days N` for
`test_reschedule`) in addition to the four scoping modes.

**55 new tests passing** (605 passing total, up from 550):
- 21 tests for quiz time extension (compute_extra_minutes ceil
  behavior, filter_timed_quizzes, payload shape, master lookup edge
  cases)
- 12 new tests for shift-by-days mode (shift_iso_timestamp edge
  cases: month/year boundaries, timezone preservation, null
  passthrough, negative-days defensive; build_shift_payload all-three-
  dates invariant)
- 22 tests for SAS dispatcher (classify_key for all catalog members,
  plan_one_accommodation for each canvas-tier key with default + YAML
  overrides, plan_entries flatten/skip/order behavior, audit-line
  format invariants)

**What's NOT yet done (deferred):**
- New Quizzes (LTI) support — they use a different endpoint
- `apply_sas_accommodations.py` is invoked manually; future work
  could wire it into a daily/weekly cron or post-fetch hook

## [0.71.0] — 2026-06-26

**Path A migration — `.known_names.txt` auto-derived from the de-id master**


**v0.71.0** — Path A of the de-id master consolidation. Mid-build
operator question after v0.70.0 shipped: *"Do all de-id scripts run
off the new master? Anything re-id'ed goes to Downloads?"* — surfaced
that the master was purely additive (only 2 tools used it); the
scrub-pass roster `.known_names.txt` was still populated separately
by `grader_fetch.py`.

**What landed:**

1. **`build_deid_master.py` now auto-derives `.known_names.txt`** —
   single new helper `render_known_names_lines()` emits BOTH sortable
   ("Lastname, Firstname") and display ("Firstname Lastname") forms
   per student so the scrub matches whichever literal appears in
   submission text. Case-insensitive dedup; sorted; header comments
   so a future reader doesn't hand-edit it.

2. **7 new tests** (550 passing total, up from 543). Covers both-forms
   emission, header comments, dedup, empty-name skip, single-word
   names (no comma → no display-form duplicate), determinism, sort
   order.

**Unchanged (deliberate):**
- `grader_fetch.py`'s `update_known_names()` still works as before
  (append-mode dedup; appends submitters who weren't in the People
  view yet). Path A is additive, not replacement.
- Per-assignment keymaps untouched. Grader pipeline hot path unchanged.

**Path B deferred** — full migration where the master replaces
per-assignment keymaps for the grader pipeline — approved in principle
but deferred to a future session per operator direction. Path B becomes
harder over time; the deferral is intentional and credit-aware.

## [0.70.0] — 2026-06-26

**Course-wide de-id master + per-student late-work accommodation primitives**


**v0.70.0** — closes issue #109 (agent-submitted ~10 min after v0.69.1
shipped, from the DS 460 pilot). Two related primitives + four-mode
scoping + the README cleanups Chaz flagged mid-build.

**The missing primitive** — until v0.70.0, the toolkit could de-identify
within a single grading workflow (per-assignment keymaps) and could
scrub names (.known_names.txt) but had NO course-wide stable
`code ↔ user_id ↔ name` surface. That's the primitive every keyed /
FERPA workflow actually wants — and it's what enables the accommodation
tool to take `--deid-code S-68BC40` instead of `--user-id 900001`
(so the operator never speaks the student's name to the agent).

**What landed:**

1. **`lib/tools/build_deid_master.py`** — fetches Canvas People with
   ALL enrollment states (active + invited + inactive + completed),
   hashes user_id → `S-XXXXXX` (6 hex from sha256, configurable
   prefix + hash-bits), writes `grading/.deid_master.csv` (FERPA
   tier 2). Auto-writes `grading/.gitignore` to make tier 2 bulletproof.
   Detects collisions at write-time with clear recovery message
   (`--hash-bits 8`). Default prefix `S-`; opt out via `--prefix`.

2. **`lib/tools/student_late_accommodation.py`** — lifted from DS 460
   pilot + generalized. Writes per-student assignment overrides that
   keep `unlock_at` + `due_at` but omit `lock_at` (no close date).
   **Four scoping modes** (the v0.70.0 mid-build operator ask):
   - `--assignment-id` — ONE assignment
   - `--all` — every published, backdated
   - `--from YYYY-MM-DD` — due on/after a specific date
   - `--from-days-ago N` — rolling window (recommended default; e.g.
     `--from-days-ago 14` = last 2 weeks through end of term)
   Resolves student via `--user-id` OR `--deid-code` (PII-free).
   `--remove` flag works with any scope.

3. **`lib/agents/knowledge/deid_master_knowledge.md`** — the
   4-column contract, collision math, FERPA tier 2 explanation,
   how downstream tools should consume the master (never read
   `sortable_name` unless explicit).

4. **54 new tests passing** (543 passing total, up from 489;
   Title IV pure-helper pattern continued — function in/out, no
   Canvas API mocking).

5. **README mid-build tweaks** (Chaz-flagged):
   - Step 3 prompt now explicitly invokes `cb-init` (so the agent
     uses our purpose-built idempotent bootstrap, not its own ad-hoc
     sequence)
   - `byui.instructure.com` → `your-institution.instructure.com`
     (generic across institutions)
   - "Who uses it" section DROPPED (was leading with BYUI specifics)
   - "Sharing back with the project" SIMPLIFIED from a technical
     PATH/fallback wall to a 3-row agent-prompt table
   - 11th workflow row added: "Give one student late-work accommodation"
   - NEW dedicated section "Per-student late-work accommodation"
     with the 4-mode scope table
   - Trailing version line names the new primitives

**Field validation** (from issue #109 author):
- DS 460 pilot: 1 real student, 36 assignments, `--all` applied
  cleanly — every override kept original open/due with lock=null
- 30 active → 37 total → 7 withdrawn surfaced (the `withdrawn` flag's
  value, hidden by the active-only People view)
- Canvas GET overrides slow-path caveat baked into the tool: APPLY
  POSTs directly without listing existing overrides; only REMOVE reads

## [0.69.1] — 2026-06-26

**README streamline — cut technical setup options + surface AI architect capability**

**v0.69.1** — docs-only patch. Two operator-flagged issues:

1. **Setup steps had too many forks** — the non-technical
   agent-driven prompt was buried under TL;DR one-liner + Option B
   (manual fast-path cb-init + manual long path) + Option C. Cut
   Option B entirely. Cut TL;DR one-liner. Promoted Option A as
   THE path; faculty pastes one prompt to their agent and the
   agent handles git/uv/Python/deps. Option C (colleague-handover)
   retained as a small sub-section. Migration paragraph kept as
   one-line footer for existing users.

   **Rationale:** technical users will figure it out without
   instructions; the README's job is to lower the bar for
   non-technical faculty. Forks confuse the audience that needs
   the most hand-holding.

2. **AI architect capability not surfaced** — the toolkit ships
   with 20+ pedagogical knowledge files (backwards design / Hattie
   3-phase / Merrill / Kolb / Cognitive Load Theory / AAC&U
   rubrics / Carnegie workload / etc.) that the agent uses when
   designing a NEW course or redesigning an existing one. README
   only documented audit / sync / grade flows — never said the
   toolkit can help you BUILD a course. Added:

   - **10th agent-prompt row**: *"Design or improve a course (AI
     architect)"* — links to dedicated section
   - **NEW dedicated section** *"Architecting a course with AI
     assistance"* between Step 3 and Auditing — names the 22
     design-relevant knowledge files in a table, names the
     prompt, names the 6 things the agent walks the faculty
     through (CLOs → assessments → module sequence → rubrics →
     workload → accessibility), keeps the *"you stay the
     architect; AI is the assistant"* framing

**No code changes.** No new tests required. Version triple-sync
0.69.0 → 0.69.1 (patch — docs only). 483 tests unchanged.

## [0.69.0] — 2026-06-26

**Title IV course-engagement audit + Downloads-folder FERPA tier 3**

**v0.69.0** — new audit tool category: federal Title IV last-date-
of-engagement classifier for UW/UF reporting (R2T4 candidates).
Establishes a **new FERPA tier**: named reports outside the repo
entirely (LLM has no working-directory access to `~/Downloads/`).

**Why:** federal Title IV (34 CFR 668.22) requires faculty /
institutions to report last-date-of-academic-engagement for any
student who unofficially withdraws. Manual workflow: trawl
SpeedGrader + Discussions + Quizzes per student at term-end.

**What landed:**

1. **`lib/tools/course_engagement_audit.py`** — fetches assignments
   + quizzes + discussion entries per enrolled student, computes
   `last_engagement` as max timestamp (deliberately EXCLUDES
   `last_activity_at` and page views per DOE *"logging in is not
   sufficient"*), classifies into ACTIVE / UW / UF /
   NEVER_PARTICIPATED against operator-provided UF cutoff,
   re-identifies user_id → name ONLY at the last step, writes
   PDF + MD to `~/Downloads/`. Hard refuses to write inside cwd
   (FERPA tier 3 defense-in-depth).

2. **`lib/tools/update_title_iv_snapshot.py`** — companion tool.
   Fetches 6 canonical Title IV sources, regex-extracts body
   content (no LLM tokens; deterministic), writes Markdown
   snapshots + sha256 manifest. Mozilla UA to avoid anti-scraping
   shells; content-length sanity check.

3. **6 cached Title IV sources** (~674k chars total) at
   `lib/agents/knowledge/sources/title_iv/` — CFR 668.22, FSA
   Handbook Vol 5 Ch 1/2/3 + Vol 2 Ch 1, Federal Register final
   rules effective 2026-07-01. Auditable provenance.

4. **NEW knowledge file** `course_engagement_audit_knowledge.md` —
   Title IV research foundation + classification rules +
   Downloads-folder pattern + re-verification cadence.

5. **`grader_knowledge.md §1` extended** — "two zones" → "three
   tiers." NEW tier 3: named reports outside the repo entirely.

6. **44 new tests** (483 total, up from 439).

7. **README updated** — 9th agent-prompt row added; new "Title IV
   last-participation audit" section; comparison table gains a
   Title IV row; trailing version line names verification date.

**Title IV verification date stamp: 2026-06-26. Next review:
2027-06-26.** The new Distance Ed + R2T4 final rules go into
effect **2026-07-01** (this week at time of build) — the cached
Federal Register snapshot captures their canonical text.

Operator's specific asks all honored:
- ✅ "Research with confirm" — 4 parallel WebSearches; findings
  synthesized in the knowledge file with explicit Title IV
  citations
- ✅ "Document in the readme.md" — capability bullet + dedicated
  section + comparison table + agent-prompt row
- ✅ "Date of update incase title iv updates" — verification date
  + next-review date at top of knowledge file + in README + in
  manifest + in tool docstring
- ✅ "Never participated also in scope" — 4 buckets (ACTIVE /
  UW / UF / NEVER_PARTICIPATED)
- ✅ "PDF" — primary output format; MD as editable source
- ✅ "Root level Downloads" — top-level `~/Downloads/`
- ✅ "Match Title IV naming but allow them to call it last
  participation check" — file is `course_engagement_audit.py`
  (matches existing audit naming); agent recognizes prompts like
  "UW check", "last participation report", "engagement audit"
- ✅ "I like the separation of storage as a rule to enhance our
  FERPA position" — documented as FERPA tier 3 in
  `grader_knowledge.md §1`
- ✅ "Save the Title IV resources and produce an update script" —
  `update_title_iv_snapshot.py` + 6 cached sources + manifest
- ✅ "Regex the tags needed from the html to reduce token useage" —
  regex-only extraction; no LLM tokens used; deterministic; sha256
  manifest skips unchanged sources on re-run

Ships via PR (third use of branch protection) on
`feat/course-engagement-audit`.

## [0.68.2] — 2026-06-26

**README rebalance — broader toolbox positioning + 8-workflow agent-prompt list**

**v0.68.2** — second README correction after operator feedback on
v0.68.1: *"overall the rest is too grader heavy focused - this tool
does so much more, grader is a key compoennt and probably the
marketing one but we cant turn the toolbox into a grader only"* +
*"the 'what it looks like in practice' should be a positive
experience"* + *"we need the list of how to use it back to prompt
ideas again of all 8 tools"*

**Six structural changes:**

1. **Intro grammar fixes** — *"you're always in the loop"* (was
   *"your"*) and *"everything in Canvas"* (was lowercase). Operator-
   authored intro otherwise preserved.
2. **"What it looks like in practice" replaced** — was a negative
   example (regression gate refusing a lower). Now a POSITIVE example
   showing `_all_comments.md` ready for review + per-student evidence
   files generated. Ends with *"Nothing pushes to Canvas until you
   mark reviewed"* — reassurance, not threat.
3. **NEW section: "What you can ask your AI agent to do"** — 8-row
   table of prompt-shaped workflows (sync, quick audit, full audit,
   course map, NQ response data, grading, cross-faculty sharing,
   semester rollout). The most adopter-friendly part of the legacy
   README; restored in marketing-shaped form.
4. **"Why this exists" rebalanced** — opens with *"Your course is a
   document. The boring parts… should be your call."* The wedge story
   is still grading (the marketing centerpiece) but the framing now
   covers ALL workflows.
5. **"What changes" table restructured** — was AI-grading-as-a-service
   vs Canvas Toolbox (grader-only). Now Canvas-UI-alone vs Canvas
   Toolbox across SIX workflows: editing, auditing, grading, sharing,
   semester rollout, NQ response data.
6. **"What you can trust" split into two sub-sections** —
   (a) Architectural commitments that apply everywhere (FERPA two-
   zone + voice-preservation + brain-agnostic + read-only-audits +
   local-source-of-truth); (b) Grading safety gates (the 11 — still
   present but framed as the highest-stakes-workflow specifics).

**Length:** 474 lines (up from v0.68.1's 447). Adds the 8-workflow
table; the rebalance otherwise didn't add net length.

**No code changes; 439 tests passing; pre-commit green.**

Ships via PR (second use of branch protection's PR flow).

## [0.68.1] — 2026-06-26

**README correction — restored faculty install scaffold + voice rewrite in Chaz's voice**

**v0.68.1** — corrects v0.68.0 after operator feedback: *"the quick
start is too small compared to the old readme.md remember our
audiance is mostly non-technical faculty you lost our audiance with
your research of GH"* and *"your voicing is too AI for the readme.md
you should scal all my *-master courses for their voicing."*

**Two things were wrong with v0.68.0:**

1. **Audience mismatch.** v0.68.0 was researched against top-starred
   GH READMEs (Astro, Tailwind, shadcn/ui, etc.) — all aimed at
   developer-fluent audiences. canvas-toolbox's audience is
   non-technical faculty. The legacy 862-line README's verbose
   Step 1/2/3 install scaffold wasn't bloat — it was THE entry
   point. v0.68.0 compressed install to ~5 lines + TODO links.
   That's wrong for the audience.

2. **Voice mismatch.** The v0.68.0 prose read as marketing-formal
   ("The architectural commitment isn't rhetoric. It's enforced in
   code") — not Chaz's voice. Six parallel Explore agents scanned
   `*-master` repos (itm327, ds250-onln, ds250-onml, ds460, m119,
   cse450) to extract Chaz's actual writing voice from his
   README.md / AGENTS.md / handoffs/. Consistent signature
   surfaced: short + punchy alternated with structured detail;
   imperative + consequence ("Edit X first. Never push Y."); "This
   is / This is NOT" scope framing; "My lean:" for opinions;
   "Source of truth:" framing; "Note:" / "Never..." / "Always..."
   markers; explicit trade-offs with named costs; no marketing
   speak ("leveraging", "seamlessly", "powerful"); no hedging
   ("might", "perhaps", "may want to").

**The fix:**

1. **Restored** the full Step 1 → Step 2 → Step 3 install scaffold
   from the legacy README. Step 1 (pick an IDE) + Step 2 (pick an
   AI assistant) + Step 3 (TL;DR / Option A agent-driven / Option B
   manual / Option C colleague-handover / migration). Plus the
   audit-tool catalog + grading pipeline detail (condensed but
   present, not TODO-linked).
2. **Rewrote** the prose throughout in Chaz's voice. Marketing
   wedge + safety-gate table kept (those landed well in v0.68.0);
   the connective tissue is now matter-of-fact + imperative + no
   filler. Example: v0.68.0 said *"Eleven coded safety gates like
   this one stand between AI-assisted grading and the student's
   gradebook — accumulated from real lived failures, not
   speculative design."* v0.68.1 says: *"Eleven safety gates
   between AI-assisted grading and the student's gradebook. Each
   one came from a real incident. Each one shipped within hours of
   being filed."*
3. **Length** — 447 lines (up from v0.68.0's 206, down from
   legacy's 862). The audit-tool catalog stays inline; grading
   pipeline links to `grading-readme.md`; no TODO links to
   nonexistent `INSTALL.md` / `OPERATIONS.md` (those references
   were premature in v0.68.0 — the legacy is still in
   `lib/marketing/README-LEGACY-2026-06-26.md` as source material
   if those docs are extracted later).
4. **Voice research** captured to
   `handoffs/2026-06-26_chaz-voice-extraction.md` (gitignored;
   six per-repo agent reports synthesized).

**Branch protection — first PR-flow test.** v0.68.1 ships via PR
on `feat/readme-restore-faculty-scaffold` branch (not direct push)
since branch protection went live earlier this session. CI
required + linear history + force-push-blocked. Auto-merge on CI
green.

## [0.68.0] — 2026-06-26

**Marketing-perspective README pass — Phase 2**

**v0.68.0** — replaces the 862-line developer-doc README with a
206-line marketing-pass README. Research-grounded redesign per the
operator's 2026-06-26 ask. Same Option C delivery shape as v0.65.0
voice coaching: research synthesis + draft + ship.

**The wedge story made operational:**

The new README leads with the **shadcn/ui-style category reframe**:

> "This is not an AI grader. It is how an instructor uses AI to
> grade *with* them — staying the author of every grade and every
> word the student reads."

That's the parking-lot positioning work (instructor-author vs
AI-author wedge from 2026-06-24 meeting) made into the README's
opening promise. Everything else flows from there: the FERPA
two-zone architecture, the voice-preservation contract, the 11
safety gates, the cross-faculty sharing pattern.

**Six top-starred GH repos researched** (anthropics/claude-code,
shadcn-ui/ui, withastro/astro, tailwindlabs/tailwindcss,
ollama/ollama, continuedev/continue) for structural + marketing
patterns. Headline finding: every one of them is dramatically shorter
than canvas-toolbox's prior 862 lines (mean 108). The new draft at
206 lines is a 76% reduction while keeping more "why" framing than
typical (canvas-toolbox's category isn't established yet — needs
the positioning section).

**Seven cross-cutting patterns applied:**

1. **One-line value hook** — `"FERPA-safe AI-assisted Canvas LMS
   toolkit. Your voice. Your accountability. Your students' privacy."`
2. **Category reframe** — shadcn/ui pattern; the "not X, is how
   you Y" inversion
3. **Visual above-the-fold** — synthetic terminal-output example
   showing the regression gate firing (Claude Code demo-GIF analog)
4. **Install front-loaded** — single-line install at line ~85 with
   link to dedicated `INSTALL.md` (TODO follow-up doc)
5. **Adoption signals as scannable table** — 11 safety gates with
   a 1-line description of what each one prevents (Ollama
   ecosystem-flex analog, but with safety gates as the breadth)
6. **Detail moved out** — `OPERATIONS.md` + `INSTALL.md` referenced
   as follow-up docs (TODOs); the 862-line legacy README is preserved
   at `lib/marketing/README-LEGACY-2026-06-26.md` as source material
   for those follow-ups
7. **Tone: middle** — academic credibility + value-forward hook;
   no marketing fluff (no "revolutionary," "next-generation,"
   "AI-powered" — every faculty BS-detector would catch those)

**What stayed from the old README** (rewritten, not removed):
title + badges, capability framing, FERPA story, license. The voice
is recognizably canvas-toolbox.

**What's new**: the wedge positioning, the safety-gate trust table,
the cross-faculty sharing prominent section, the comparison table
vs AI-grading-as-a-service, the synthetic terminal-output demo.

**Two reference artifacts created:**

1. **[lib/marketing/README-LEGACY-2026-06-26.md](lib/marketing/README-LEGACY-2026-06-26.md)** —
   the 862-line predecessor, preserved as source material for the
   `OPERATIONS.md` / `INSTALL.md` extractions when those land
2. **[handoffs/2026-06-26_readme-marketing-research.md](handoffs/2026-06-26_readme-marketing-research.md)** —
   gitignored audit-trail synthesis: the 6 repo analyses,
   7 cross-cutting patterns, recommended structure, the wedge story
   made concrete

**Follow-up work parked** (not blocking v0.68.0 ship):

- `OPERATIONS.md` — extract the audit-tool catalog detail from the
  legacy README
- `INSTALL.md` — extract the Step 1/2/3 IDE+AI-assistant detail
- Operator review pass on the rendered GH README (the operator
  said: "I will review it in GH rendered and come back with any
  tweaks")

**Cross-walk with parking-lot positioning work:**

The instructor-author vs AI-author wedge from the 2026-06-24
meeting (captured in `handoffs/parkinglot.md`) is now the README's
opening promise. The wedge moved from "captured for future
positioning work" to "live on the README." LinkedIn-marketing copy
(parking-lot idea C) can now draw verbatim from the README hook +
comparison table + safety-gate stack.

The cumulative session-arc since 2026-06-24 (~3 days):

| Day | Versions | Theme |
|---|---|---|
| 06-24 | v0.59.0 → v0.62.1 | Push-side safety gates (#95-#98) |
| 06-25 | v0.63.0 → v0.66.0 | Silent-success gates + group workflow + research-grounded knowledge files (#99/#101/#102/#100/#103) |
| 06-26 | v0.67.0 → v0.68.0 | Cross-faculty sharing + voice coaching ships + marketing pass |

**11 versions, 11 closed issues, 2 parking-lot ideas shipped, +178 tests in 3 days.** All lived-experience-driven or operator-research-grounded. Zero speculative.

## [0.67.1] — 2026-06-26

**README mentions cross-faculty sharing — Phase 1 of marketing pass**

**v0.67.1** — small docs-only patch. The v0.67.0 cross-faculty
sharing feature (grader_export.py + grader_import.py) wasn't
mentioned in the README; this patch adds a bullet to the "What you
can do with it" list naming the feature + the voice-preservation
guarantee + the FERPA exclusions + the version-compatibility refuse.

**Phase 1 of the larger marketing-perspective README pass** (operator
ask 2026-06-26). Phase 2 is the full marketing-shaped README rewrite
with research-grounded structure pulled from top-starred GH repos —
deferred to a separate work block per the established
research-synthesis-first pattern (same shape as the v0.65.0 voice
coaching deliverable).

## [0.67.0] — 2026-06-26

**cross-faculty sharing — grader_export.py + grader_import.py**

**v0.67.0** — ships parking-lot **Idea B (cross-section sharing)** as
formalized adoption-multiplier infrastructure. Faculty A teaching
Course X can now bundle their rubrics + task specs + configs into a
share.zip; Faculty B teaching the same course imports it as their
starting substrate. Per the voice-preservation contract from
v0.65.0: **the sending faculty's per-instructor voice file is NEVER
in the export.** The receiver builds their own voice.

**Operator decisions baked in** (locked during the 2026-06-26 scoping
pass):

| # | Decision | Resolution |
|---|---|---|
| 1 | Tool shape | Pair of scripts (`grader_export.py` + `grader_import.py`) — matches the established naming convention |
| 2 | Export granularity | Operator passes `--challenges` list; default = all subdirectories of `grading/`. Supports both per-challenge and whole-course sharing scenarios |
| 3 | Voice handling | Per-instructor voice file NEVER exported. NEW course-level `voice_pitfalls.md` convention introduced (per-challenge optional file capturing course-content common mistakes, NOT voice). Universal pitfalls stay in `grader_voice_knowledge.md §5` (ships natively with canvas-toolbox; no need to bundle) |
| 4 | Version compatibility | Hard refuse if local canvas-toolbox is OLDER than the export's. Error message names the exact upgrade commands. Same-or-newer is fine |

**What landed:**

1. **[lib/tools/grader_export.py](lib/tools/grader_export.py)** —
   bundles a course's shareable artifacts into a ZIP. Whitelist:
   `RUBRIC.md`, `assignment_spec.md`, `voice_pitfalls.md`,
   `config.json`/`config.yml`/`config.yaml`, `README.md` per challenge.
   Defense-in-depth FERPA blacklist enforced (refuses to write any
   path matching `submissions_*`, `feedback/`, `.keymap.json`,
   `.fetch_log.json`, `.review.csv*`, `.push_log.md`,
   `_existing_grades.csv`, `_consensus.csv`, `_summary.csv`,
   `_all_comments.md`, `_gradebook_actuals.csv`,
   `UNIQUE_GROUP_MEMOS.md`, `student_feedback_voice_*`, `_corpus`).
   Writes `share-manifest.yml` + `READ_ME_BEFORE_IMPORT.md` at the
   ZIP root.
2. **[lib/tools/grader_import.py](lib/tools/grader_import.py)** —
   reads + validates the manifest, runs the version compatibility
   check (HARD REFUSE if local < export), shows the receiver exactly
   what's about to land + what's intentionally excluded, prompts
   `Type 'import' to confirm`, then extracts. Defense-in-depth
   blacklist enforced again on the receiving side.
3. **NEW `voice_pitfalls.md` convention** documented in
   [`grader_voice_knowledge.md §5`](lib/agents/knowledge/grader_voice_knowledge.md) —
   optional per-challenge file capturing course-level common mistakes
   (e.g., "in this Polars course, students confuse `top_k` and
   `head`; always redirect to `top_k`"). EXPORTED with the share
   bundle; distinct from the per-instructor voice file which is
   NEVER exported.
4. **[`grader_knowledge.md §17`](lib/agents/knowledge/grader_knowledge.md)** —
   new section "Cross-faculty sharing: export/import the course
   substrate, never the voice." Documents the two tools, the
   inclusion/exclusion lists, version compatibility, and the
   receiver's next-steps. The receiver README echo: *"Your voice is
   the asset. The imported substrate is a starting point."*
5. **38 new tests** in `test_grader_share_helpers.py` covering:
   - Defense-in-depth blacklist (submissions, feedback, identity
     bridges, reviewer/push artifacts, per-cohort grading data,
     per-instructor voice files, TA corpora, group memos, case
     insensitivity, false-positive guard on whitelisted files)
   - File-whitelist behavior (rubric/spec/config/voice_pitfalls
     inclusion; subdirectory recursion EXCLUDED to keep FERPA-
     protected per-student dirs invisible; deterministic sort;
     empty/nonexistent dirs safe)
   - Manifest building (required fields, voice-preservation named
     explicitly in exclusion list, challenge sorting determinism)
   - Receiver README rendering (course label named, voice
     preservation emphasized, numbered next-steps)
   - Semver parsing (basic, build metadata stripped, prerelease
     stripped, unparseable → None)
   - Version compatibility (same OK, newer OK, older REFUSED with
     versions named, unparseable proceeds with warning)
   - Manifest validation (minimal-ok, missing required fields,
     wrong types, defensive against garbage YAML)

**Total tests now 439 (up from 401).** All pre-commit hooks pass.

**Cross-issue + parking-lot composition.** This v0.67.0 release is
the cross-faculty adoption multiplier the parking-lot positioning
work has been pointing at:

- Idea **A** (voicing coach, v0.65.0) — receiver runs the articulation
  interview to build their own voice
- Idea **B** (cross-section sharing, v0.67.0 — THIS RELEASE) — sharing
  tool that preserves voice while transferring everything else
- Idea **C** (LinkedIn / adoption) — now provable: "AI-assisted
  grading where the instructor stays the author" has receiving-end
  enforcement, not just sending-end policy
- Idea **D** (robust nemawashi) — `voice_pitfalls.md` is one of the
  share-back mechanisms; cross-faculty sharing is the other

**The voice-preservation contract is now provable, not just
documented.** Two faculty teaching the same course can share rubrics
and task specs and course-content pitfalls — and the receiving
faculty's grading sounds like THEM, not like the sending faculty.
That's the architectural commitment from v0.65.0 made operational
in v0.67.0.

**Cross-repo:** DS 250 + DS 460 + CE 162 inherit the tools on next
pull. The first real-world use case is likely a future
multi-instructor BYUI offering (DS 250 next semester with a
different instructor; CE 162 picking up an additional section, etc.).
The pattern is also the most credible LinkedIn-ready feature for
the broader adoption story.

## [0.66.0] — 2026-06-25

**grader_fetch pulls latest attempt by default — issue #103**

**v0.66.0** — closes issue #103. **High-severity bug:** before this
fix, `grader_fetch.py` skipped re-downloading when a file of the same
filename already existed locally. Canvas filenames are stable across
attempts → student resubmits → toolkit silently kept stale attempt-1
file → operator graded stale content → 3 DS 250 students were pushed
"still needs revision" comments while they had actually fixed and
resubmitted. The worst failure mode.

**Root cause:** the skip decision was by filename existence, not
attempt freshness. Nothing compared the local file to the remote
submission's `attempt` / `submitted_at`.

**The fix (default behavior change — strictly more correct):**

1. **New pure helper `needs_refetch(local_exists, recorded_attempt,
   remote_attempt, recorded_submitted_at, remote_submitted_at)`** in
   [grader_fetch.py:399-456](lib/tools/grader_fetch.py#L399-L456).
   Returns True when there's positive evidence the remote is newer.
   Defensive across None/missing/non-numeric values — partial data
   never CAUSES a refetch and never PREVENTS one.

2. **`.fetch_log.json` entry schema extended** to record `attempt` +
   `submitted_at` per file (default path + quiz path) and
   `latest_activity_at` per user (discussion path). Old logs without
   these fields still readable — `needs_refetch` falls back to local-
   exists semantics when prior signals are missing.

3. **All three fetch paths wired** (discussion / quiz / default). The
   default path covers attachments + online_text_entry + online_url
   sub-branches. Discussion path uses the max `created_at`/`updated_at`
   across the user's entries (discussions have no attempt# concept).

4. **`--force` semantics unchanged** — still "re-download everything
   regardless." The new default only re-pulls when remote is genuinely
   newer (cheap and correct).

5. **Visibility** — refetched rows print `(refetched: attempt N → N+1)`
   so the operator sees what changed. For discussion-path refetches,
   `(refetched: discussion updated)`.

6. **11 new tests** in `test_grader_fetch_helpers.py` covering the
   `needs_refetch` decision matrix (local missing → fetch; remote
   attempt newer → fetch; remote submitted_at newer → fetch; same
   attempt → skip; same submitted_at → skip; attempt-disagreement-
   with-timestamp → attempt wins; no recorded data + local exists →
   skip / don't speculatively refetch; non-numeric attempts safely
   ignored; partial signals don't trigger false refetch; empty-string
   timestamps treated as missing; remote attempt older → no refetch).

7. **[grader_knowledge.md §10](lib/agents/knowledge/grader_knowledge.md)** —
   added pull-latest-by-default subsection paired with the v0.60.0
   regression-gate story. Names the two layers explicitly: upstream
   (#103) ensures the local file IS the latest attempt; downstream
   (#96) ensures the push doesn't accidentally lower a grade. They
   compose: the grade reaching Canvas was computed from the LATEST
   submission AND won't accidentally drop below what the student
   already had.

**Total tests now 401 (up from 390).** All pre-commit hooks pass.

**Cross-issue thread.** This is the 4th lived-experience-driven
grading-safety fix from DS 250 this week (#95 / #96 / #97 / #98 / #99
/ #101 / #102 from yesterday + today's earlier batch, now #103).
Pattern continues: bug-intake-worker → GH issue → lived RCA →
shipped fix → cohort inherits on pull.

**Cross-repo:** DS 250 + DS 460 + CE 162 inherit on next pull. The
new behavior is strictly more correct than the old; operators who
were relying on `--force` to handle resubmissions will see them
detected automatically going forward.

## [0.65.0] — 2026-06-25

**voice_coaching_knowledge.md — upstream scaffolding for the per-instructor voice file**

**v0.65.0** — first knowledge file produced under canvas-toolbox's
research-grounded path (Option C from the planning conversation:
research synthesis doc + draft knowledge file, both committed to
audit-trail). Closes parking-lot idea A (voicing coach) from the
2026-06-24 meeting.

**Operator-set constraint:** preserve the faculty's voice; add value
through phrasing while keeping the voicing intact. Apply the 80/20
rule. This constraint reshaped the entire deliverable — instead of a
"here's how to give better feedback" file that would have flattened
faculty into a generic best-practices yardstick, the file separates
WHAT (universal effectiveness — checkable; agent-applied) from HOW
(per-instructor voice — preserved; agent-respected).

**What landed:**

1. **[lib/agents/knowledge/voice_coaching_knowledge.md](lib/agents/knowledge/voice_coaching_knowledge.md)**
   (~3,900 words) — the v1.0 shippable artifact. 8 sections:
   - §1 — The WHAT/HOW split, named explicitly
   - §2 — The WHAT: 4-point universal effectiveness check (Hattie
     three questions + cognitive-load 1-2 priority items)
   - §3 — The HOW: 8 voice dimensions with synthetic worked
     examples ("same WHAT, different HOWs")
   - §4 — The 80/20 boundary made visible
   - §5 — First-time voice articulation interview (5 questions, ~30
     min, produces a starter `student_feedback_voice_<instructor>.md`)
   - §6 — Edge cases: surface-don't-override pattern when voice and
     effectiveness conflict
   - §7 — Cross-walk to existing voice infrastructure
   - §8 — Research citations
2. **handoffs/2026-06-25_voice-coaching-research.md** (~3,900 words,
   gitignored) — the audit-trail research synthesis. 8 frameworks
   analyzed, DS 250 + DS 460 voice artifacts compared, decisions
   that shaped the knowledge file documented. Available locally for
   anyone who wants to see WHY each section is structured as it is.
3. **[lib/agents/knowledge/README.md](lib/agents/knowledge/README.md)** —
   updated routing table + new "The files" entry following the
   established pattern.

**The research foundation** (8 frameworks):

- **Hattie & Timperley (2007)** — three feedback questions (Where am
  I? How am I? Where to next?). The spine.
- **Wiggins (2012)** — seven keys: goal-referenced, tangible,
  actionable, user-friendly, timely, ongoing, consistent.
- **Dweck (1998-ongoing)** — process vs ability praise. Treated as a
  DIMENSION (not a rule) per operator preference — "nothing should be
  'hard' or 'rules'."
- **Brookhart (2008/2017)** — content + strategy element framework.
- **Cognitive Load Theory (Sweller 1988-ongoing)** — working memory
  limits → 1-2 priority items rule.
- **Warm-demander pedagogy (Hammond 2014; Delpit; Kleinfeld)** —
  high expectations + high warmth + culturally-grounded.
- **Black & Wiliam (1998/2009)** — closing-the-gap formative
  feedback. Almost identical to Hattie three; reinforces the spine.
- **AI voice preservation literature (2025-2026)** — voice fidelity
  is THE adoption barrier; teacher-as-collaborator framing.

**DS 250 + DS 460 cross-course voice signature** (extracted via
Explore-agent mapping of both repos):

- "To be unclear is to be unkind" — appears in BOTH repos as a core
  value (Chaz Clark's voice signature)
- Anti-meta-scaffolding ("Cut 'I want to be clear...'") in BOTH
- "These students are adults" / "consulting engagement" — peer-
  professional register in BOTH
- Forward-looking + concise + specific-praise-only — consistent
  across both courses

The coaching file uses synthetic worked examples (not corpus
extracts) per operator preference — "synthetic + label ok" — to
avoid biasing toward Chaz's voice as "the example."

**Operator decisions baked into the file** (from the scoping pass):

| Question | Operator answer | Implementation |
|---|---|---|
| Worked examples shape | Synthetic + labeled | §3 examples are clearly marked synthetic |
| Dweck framing | Dimension, not rule | Axis 6 treats process/ability as a position |
| Override behavior on edge cases | Never unilateral | §6 "surface, don't override" |
| Edits to existing voice file? | No — standalone | `grader_voice_knowledge.md` unchanged |
| Length | OK at ~3,900 words | Kept as drafted |

**What's NOT in scope:**

- Edits to `grader_voice_knowledge.md` — kept standalone per operator
  decision (avoid bloat)
- Companion JSON file — the knowledge file is markdown-only for v1.0;
  if downstream tools need structured access, that's a follow-up
- Sample-feedback corpus extracts in examples — synthetic per
  operator preference
- Automated WHAT-check validation tool — knowledge file is reference;
  the agent applies the 4-point check on each draft comment

**Cross-repo implication:** DS 250, DS 460, CE 162 (and any future
adopter) inherit the coaching file on next pull. The file is
particularly valuable for first-time instructors who don't yet have
a per-instructor voice file the existing edit roundtrip can refine
— Section 5's articulation interview produces a starter voice file in
~30 minutes.

**Pairs with the broader marketing positioning** (parking lot —
"AI-assisted grading where the instructor stays the author, not the
AI"). The voice-preservation contract in §1 is the architectural
proof that this positioning is real, not just rhetoric.

## [0.64.0] — 2026-06-25

**first-class Canvas group-assignment workflow — issue #100**

**v0.64.0** — closes issue #100. First non-DS-250/DS-460 issue this
session — filed from **CE 162 Land Surveying (BYUI)**, a different
course/instructor adopting the toolkit. The course had a real
multi-tool workaround for Canvas group assignments (lab memos, one
per group, but Canvas creates per-member submission rows that
duplicate the content); they wanted first-class support upstream
rather than carrying the workaround forward per cohort.

**Three-phase implementation across three tools, plus knowledge:**

**Phase A — `grader_fetch.py`** detects group context, fetches groups
+ members, writes two new artifacts. New pure helpers:
`is_group_assignment(asg_meta)`, `grades_individually(asg_meta)`,
`build_group_map(groups, members_by_group)`,
`pick_group_representatives(group_map, submitter_uids)`,
`render_unique_group_memos_md(...)`,
`group_context_for_fetch_log(...)`. New Canvas API helpers:
`fetch_group_category_groups`, `fetch_group_members`. Wired into all
three sub-paths (discussion / quiz / default).

Artifacts (both FERPA-safe — user_ids + group_ids, no names):
- `<challenge-dir>/UNIQUE_GROUP_MEMOS.md` — human-readable per-group
  listing (representative submitter / mirrored members /
  non-submitters / groups without submissions). Agent reads this
  BEFORE grading.
- `.fetch_log.json` `"group_context"` block — JSON
  user_id → {group_id, group_name, member_user_ids} mapping.
  Consumed by reidentify + push.

**Phase B — `grader_reidentify.py`** mirrors the rep's score + reason
+ feedback file to mirrored group-member rows in `.review.csv`. New
pure helpers: `build_user_to_keys(keymap)`,
`pick_group_representatives_from_context(...)`,
`mirror_group_rows(...)`. New column on `.review.csv`:
`group_mirror_of` (empty for non-mirror rows; rep_key for mirrors).

**Phase C — `grader_push.py`** drops mirrored rows from the push plan
in shared-grade mode (Canvas distributes the rep's grade via
`comment[group_comment]=true`); preserves them in individual-grade
mode. Operator can override per-row by setting `final_grade` on a
mirrored row — kept as an explicit individual push. New pure
helpers: `is_group_mirror_row(row)`,
`filter_group_mirror_rows(rows, group_context)`.

**Phase D — knowledge**. New "Group assignments — grade one
representative per group" subsection in `grader_knowledge.md §10`.
Three-artifact table + two-mode behavior + agent Standard Work for
the group grading flow + operator override rule.

**`.gitignore`** adds `**/UNIQUE_GROUP_MEMOS.md` for consistency
with the other per-challenge artifacts.

**46 new tests** across three test files:
- `test_grader_fetch_helpers.py` +21 (group detection, group_map
  building, rep picking, MEMOS rendering, fetch_log context shape)
- `test_grader_reidentify_helpers.py` +15 (NEW FILE — `build_user_to_keys`,
  `pick_reps_from_context`, `mirror_group_rows` with mirror /
  override / multi-group / missing-rep-feedback edge cases)
- `test_grader_push_helpers.py` +10 (is_group_mirror_row +
  filter_group_mirror_rows behavior across shared / individual /
  operator-override modes)

Total tests 390 (up from 344).

**The lived failure the workaround surfaced (and why upstream
support matters).** Without group support, an instructor grading a
7-group × 3-members-each assignment had to either:
- (a) Hand-edit the CSV to dedupe rows + manually copy feedback
  files across mirrors (the CE 162 workaround), OR
- (b) Accept that the agent would re-grade 21 identical
  submissions independently and risk inconsistent grades/comments
  across members of the same group

Both are real cohort-level grading failures. The first-class
workflow eliminates both: agent grades the 7 representatives;
mirror logic propagates to the 14 group-mates; push collapses to
7 PUTs (each with `group_comment=true`) instead of 21.

**Cross-repo adoption signal.** CE 162 filed the issue with a
fully-worked local solution (their `UNIQUE_GROUP_MEMOS.md`
prototype) AND specific advice on which Canvas API endpoints to hit
+ which fields matter. That's mature adopter behavior — they're
running canvas-toolbox in production on Windows and shipping
contributions back. Worth surfacing for the LinkedIn marketing
story (parking-lot positioning section): "first non-DS-cohort
contribution arrived 2026-06-24."

## [0.63.0] — 2026-06-25

**three paired "silent-success looks like success" gates — issues #99 / #101 / #102**

**v0.63.0** — closes three DS 250 issues filed yesterday afternoon /
this morning, all surfacing the same failure pattern: **the tool
reports a green signal that conceals a systematic error.** Different
seams, same lesson — make the tool fail loudly when the underlying
assumption is unsafe.

| Issue | Failure mode | Coded gate |
|---|---|---|
| **#99** | Operator blanks `final_grade` to hold a row; `recommended_score` fallback fires; sentinel `(held)` gets coerced by Canvas to incomplete/score=0 on pass_fail; a student's COMPLETE silently became FAIL | New pure helper `validate_grade_for_grading_type` refuses sentinels + invalid grades pre-PUT, surfaces clearly per row, counts in summary line |
| **#101** | Solution-derived rubric required an OPTIONAL chart; 3/3 grader passes unanimous (spread 0.00); 4 students wrongly marked incomplete; consensus output read as "high confidence" because spread stats measure inter-grader consistency, not rubric correctness | New pure helper `detect_calibration_anchor` + prominent UNCALIBRATED-COHORT warning that inverts the spread framing on uncalibrated runs; `--uncalibrated` flag for soft acknowledgment |
| **#102** | Rubric inherited a requirement from the answer key that the task page explicitly called OPTIONAL — same DS 250 U4T3 incident as #101, input side | New `assignment_spec.md` artifact written by `grader_fetch.py` capturing the Canvas description + the linked course-site task page text; agent reads it BEFORE grading; knowledge files codify "task page = source of truth, answer key = reference" |

**The cross-issue thread.** Yesterday's #95/#96/#97 sprint was
"documented-but-unenforced gates." Today's #99/#101/#102 sprint is the
companion thread:

> **"The gate's signal looks like success but is silently wrong."**

#99 — sentinel LOOKS pushed; coerced silently. #101 — consensus LOOKS
confident; rubric was wrong. #102 — Canvas description LOOKS like the
spec; it's just a pointer.

Together: 6 production safety gates shipped across 24 hours (v0.59.0
→ v0.63.0). All bug-intake-worker driven (issues #95-#98 + #99 + #101
+ #102). 100% lived-experience scope; zero speculative.

**Code shape:**

1. **[grader_push.py:181-264](lib/tools/grader_push.py#L181-L264)**:
   new `validate_grade_for_grading_type(grade, grading_type)` returning
   `'ok' / 'sentinel' / 'invalid' / 'not_graded' / 'unknown_type'`.
   Recognizes parenthesized sentinels (`(held)`, `(not graded)`,
   `(skip)`), bare keywords (`held`, `n/a`, `tbd`, `pending`), and
   validates against `grading_type` (`pass_fail`, `points`, `percent`,
   `gpa_scale`, `letter_grade`, `not_graded`).
2. **`fetch_assignment_lock_state` extended** to return `grading_type`
   from the same `/assignments/:aid` call (no extra API round-trip).
3. **[grader_consensus.py:81-130](lib/tools/grader_consensus.py#L81-L130)**:
   new `detect_calibration_anchor(challenge_dir, feedback_dir)`
   scanning for `ta_grades*.json/csv` + `_groundtruth.json/csv`.
   Warning header is prominent (78-char banner) on uncalibrated runs;
   consistency-stats footer adds the "consistency ≠ correctness" line
   on uncalibrated cohorts.
4. **[grader_fetch.py](lib/tools/grader_fetch.py)**: new
   `extract_task_page_url(canvas_description_html)` +
   `fetch_task_page_text(url)` + `render_assignment_spec(...)` +
   `write_assignment_spec_md(...)`. Wired into `main()` right after
   `fetch_assignment_metadata` — runs once per fetch, covers all three
   sub-paths (discussion / quiz / default).
5. **Knowledge file updates:**
   - [grader_knowledge.md §10](lib/agents/knowledge/grader_knowledge.md):
     new "Standard Work — task page = source of truth" subsection.
     Three-artifact discipline table (task page / answer key / rubric)
     + the OPTIONAL-by-default rule + the diagnostic for rubric
     requirements under review.
   - [grader_setup_knowledge.md §Step 2](lib/agents/knowledge/grader_setup_knowledge.md):
     new "Precondition for ALL three paths — task spec is source of
     truth" sub-section. Applies to rubric-construction in Path C +
     rubric-validation in Paths A and B.
6. **37 new tests** across `test_grader_push_helpers.py` (+15
   `validate_grade_for_grading_type` cases), new
   `test_grader_consensus_helpers.py` (9 `detect_calibration_anchor`
   cases), and `test_grader_fetch_helpers.py` (+13 `extract_task_page_url`
   + `render_assignment_spec` cases). Total tests now 338 (up from
   307).
7. **`.gitignore`** adds `**/assignment_spec.md` for consistency with
   the other per-challenge artifacts.

**What's NOT in scope** (deferred for follow-up if DS 250 surfaces
need): the automated rubric-vs-spec mismatch check. The spec capture
+ knowledge update is the actionable lever; the automated check is a
backstop that can land later if the human-readable spec doesn't
catch the same class of error.

**Cross-issue cumulative guarantee (now 6 gates strong):**

> The grade reaching Canvas is **consensus-backed** (#95), **never
> accidentally lower than what the student already had** (#96), **never
> pushed without explicit human review** (#97), **uses the
> de-identified comment thread for triage** (#98), **passes
> grading-type validation** (#99), **fails loudly on uncalibrated
> unanimity** (#101), and **is graded against the student-facing task
> spec, not the answer key** (#102).

## [0.62.1] — 2026-06-24

**--skip-if-student-replied surfaces the de-id'd latest comment inline — issue #98**

**v0.62.1** — small DS 250 quality-of-life enhancement. Closes
issue #98. Filed from `ds250-onln-master/canvas-toolbox` (W08 Joins
push held 6 rows; all benign "I resubmitted" replies that required
a separate `grader_deidentify_comments.py` pass to confirm).

**The gap:** the `--skip-if-student-replied` skip-print used only
the key — operator had to run a second tool to read each held
thread and decide whether the student's reply was benign ("I fixed
it / re-uploaded") vs. an open question (still needs a response).
The deid'd latest comment was already in hand from the #62
collision-guard pipeline; the skip-print just discarded it.

**The fix (display-only, no behavior change):**

1. New pure helper **[`truncate_comment_preview(text, limit=240)`](lib/tools/grader_push.py)**
   — one-line preview with newline collapse + ellipsize past `limit`.
2. **`student_replied_keys: set` → `student_replied_latest: dict`**
   — same gate behavior, but the dict carries the deid'd latest
   comment alongside the key.
3. **Skip-print updated** to surface `[KEY] role=self <created_at>:
   "<scrubbed comment>"`. The comment text is already FERPA-scrubbed
   (issue #65 collision-guard deid pipeline produced it).
4. **6 new tests** in
   [test_grader_push_helpers.py](lib/tests/test_grader_push_helpers.py)
   — short text passthrough, newline collapse, CRLF normalization,
   truncation past limit, default-240-char limit, None/empty
   handling.

**FERPA note:** no new surface. The same `deidentify_submission_comments`
pipeline that produces the scrubbed text for the collision-guard
print produces it here. This change wires the in-hand data through
to the skip-print; it does NOT fetch or process anything new.

**Operator UX:** one-pass triage of held rows. Benign resubmission
replies vs. open questions become visible in the same output instead
of requiring a second tool invocation per push.

## [0.62.0] — 2026-06-24

**--mark-reviewed --yes refused on LLM-comment path — issue #97**

**v0.62.0** — closes issue #97 ("enforce the human-in-the-middle
review gate before push"). Lived (DS 460): a grading agent ran
`grade` → `--mark-reviewed --yes` → `--push` in one motion under
"grade these late ones now" pressure. The grades were sound, but
the human-in-the-middle review of `_all_comments.md` never happened.
Instructor caught it after the push. The grades being correct
doesn't redeem the gate being skipped — the next batch might not be.

**Investigation finding:** the `.reviewed` marker requirement was
already in place ([grader_push.py:1192-1217](lib/tools/grader_push.py#L1192-L1217))
— `--push` refuses without it, auto-invalidates on review-surface
mtime changes. Fix 1 of the issue was a duplicate. The REAL gap
was the `--yes` shortcut: an agent could pass it with
`--mark-reviewed` to bypass the "Type 'reviewed' to confirm" prompt
and self-attest the review. That's the hole.

**The fix:**

1. **New pure helper `is_yes_refused_on_review(comment_files, yes_flag)`**
   in [grader_push.py:181-198](lib/tools/grader_push.py#L181-L198) —
   returns True when the caller should refuse. Path-aware: refuses
   only on the LLM-comment sub-path (where `prefix-*.md` files
   exist); allows on the value-only / human-graded path (human IS
   the grader; `--yes` there is a script convenience).
2. **Refusal wired into `--mark-reviewed`** with a clear error
   message: "An agent can pass --yes; a human must physically type
   'reviewed' to attest review of `_all_comments.md`."
3. **`--yes` help text updated** to mention the carve-out so
   `--help` discovery surfaces the rule.
4. **[grader_knowledge.md §10](lib/agents/knowledge/grader_knowledge.md)**
   — new Standard Work subsection codifying the agent-side rule:
   "grade X" produces the review artifact and STOPS; pushing is a
   SEPARATE explicitly human-approved step; the agent never chains
   grade→push under "do it now" pressure; the agent never passes
   `--yes` to `--mark-reviewed`. The tool refusal is the safety net;
   the agent's protocol-level rule is the first line of defense.
5. **4 new tests** in [test_grader_push_helpers.py](lib/tests/test_grader_push_helpers.py)
   covering the predicate (comment-files-present + --yes refused;
   value-only + --yes allowed; no --yes always allowed; refusal
   independent of file count).

**The cross-issue pattern (#95 / #96 / #97).** Three
documented-but-unenforced protocols each failed under operator-busy
pressure. v0.59.0–v0.62.0 converts each from prose policy into a
coded precondition:

| Issue | Failure mode | Coded gate |
|---|---|---|
| #95 | Single pass ships without consensus | `_consensus.csv` presence + freshness gate at `--mark-reviewed` |
| #96 | Re-grade silently lowers existing grade | Regression direction gate at PUT seam + upstream `_existing_grades.csv` |
| #97 | Agent self-attests review with `--yes` | `--yes` refused on LLM-comment review path |

Together the guarantee: the grade reaching Canvas is **consensus-backed,
never accidentally lower than what the student already had, and
never pushed without explicit human review.**

## [0.61.0] — 2026-06-24

**grader_fetch surfaces existing Canvas grades for re-grade detection — issue #96 part 3**

**v0.61.0** — completes the upstream half of issue #96. The
downstream push-side regression gate (v0.60.0) is the SAFETY NET; this
release adds the UPSTREAM PREVENTATIVE so the agent recognizes a
re-grade BEFORE doing the work of grading cold.

**The artifact:** `<challenge-dir>/_existing_grades.csv` (gitignored,
FERPA-safe — opaque key only, no PII):

```csv
key,existing_grade,existing_score,workflow_state
KC1-A1B2C3,3.75,3.75,graded
KC1-D4E5F6,B+,87.0,graded
KC1-G7H8I9,complete,100.0,graded
```

- **Keyed by the same opaque SHA-256 key** the agent sees later via
  `key_for(filename, prefix)`. Imported from
  `grader_deidentify_databricks` to guarantee derivation parity.
- **Filtered to `workflow_state == "graded"`** — only existing prior
  grades surface (per operator preference; non-graded states absent
  until a use case demands otherwise).
- **Always written** — header-only file = fresh cohort with no prior
  grades. Presence of file = fetch completed.

**Two pure helpers** in [grader_fetch.py](lib/tools/grader_fetch.py):

- `existing_grades_rows(raw_dir, subs, prefix)` — walks raw_dir,
  joins each `<prefix>_<uid>.<ext>` filename to the matching
  submission by uid, filters to graded, derives keys via `key_for`.
- `write_existing_grades_csv(challenge_dir, rows)` — header-stable
  emit; overwrites on re-run so stale data can't mislead the agent.

**Wired into all three fetch paths** (discussion / quiz / default
attachment). The discussion path didn't previously call
`fetch_submissions`; one extra API call surfaces the grade + score +
state. Quiz + default paths reuse the `subs` already in scope.

**[grader_knowledge.md §10](lib/agents/knowledge/grader_knowledge.md)**
— new "Re-grade detection — consult `_existing_grades.csv` before
assigning a score" subsection. Codifies the Standard Work:

1. Look up the key in `_existing_grades.csv` before scoring.
2. If `existing_grade` non-empty → RE-GRADE. Apply re-grade rules:
   anchor to existing, surface explicitly in reason column, NEVER
   silently lower.
3. Consensus still runs; high spread on a re-grade lands in
   NEEDS-REVIEW.

The push-side regression gate from v0.60.0 remains the final safety
net (refuses to LOWER without `--allow-lower`), but the upstream
surface means the conflict, when it exists, is visible from the
first pass rather than emerging at push time.

**12 new tests** in [test_grader_fetch_helpers.py](lib/tests/test_grader_fetch_helpers.py)
covering filter-to-graded, key-derivation parity with `key_for`,
None handling, stale-prefix skipping, missing-submission skipping,
empty-dir behavior, multi-attachment suffix support, letter-grade +
pass-fail value preservation, header-only emit, full row emit,
overwrite semantics.

**Open next:** issue #97 (review-gate enforcement). Investigation
confirmed fix 1 of the issue is already in place
([grader_push.py:1171-1204](lib/tools/grader_push.py#L1171-L1204) —
the `.reviewed` marker is required for `--push` and auto-invalidates
on review-surface changes). The real gap is: `--mark-reviewed --yes`
on the LLM-comment sub-path bypasses the interactive "Type
'reviewed' to confirm" prompt. The fix is one conditional refusing
`--yes` on that sub-path + an agent-knowledge update saying "grade X"
stops at `_all_comments.md` and never auto-pushes. Scoped as v0.62.0.

## [0.60.0] — 2026-06-24

**grader_push refuses to silently LOWER an existing grade — issue #96**

**v0.60.0** — closes issue #96 ("grader_push must never silently
lower an existing grade"). Lived (DS 460): an out-of-band Slack drop
was treated as an initial submission and graded fresh. Student was
already graded 3.75 in an earlier run; local `submissions_raw/` was
empty for that uid so the existing local-file re-submission check
passed. The fresh re-grade (3.5) was about to ship — caught only
because an ad-hoc print showed `before → after`. Silent grade
regression is the highest-stakes failure mode in grading.

**Three layers of fix in the push seam:**

1. **[grader_push.py](lib/tools/grader_push.py) `normalize_grade` +
   `regression_check`** — new pure helpers that classify a grade as
   `numeric` / `letter` / `pass_fail` / `empty` / `unknown` and
   direction-compare existing vs new. Letter scale is full F → A+
   (F, D-, D, D+, C-, C, C+, B-, B, B+, A-, A, A+) with rank ordering.
   Pass/fail is `incomplete` < `complete` (case-insensitive).
2. **Push loop gate** — fetches each submission's current Canvas
   grade and refuses to LOWER it without `--allow-lower`. Class
   mismatches (numeric vs letter, etc.) and unknown grade strings
   refuse the push and surface for manual review — a grade we can't
   classify is a grade we can't direction-check.
3. **Visibility by default** — every row prints `pushed KEY:
   before → after`; every push-log line records `grade <before> →
   <after> pushed to assignment <aid>`. The blind-write failure
   mode is gone.

**New flag `--allow-lower`** — explicit, logged opt-out (for
legitimate cases like an academic-integrity reversal). Follows the
existing `--allow-*` convention. The bypass is logged inline per row
so the audit trail shows the intentional regrade.

**fetch_submissions extended** — the lean default response now
includes `grade` (display string) + `score` (numeric) per row in
addition to `user_id` + `id`. Cost: same single API call that was
already made; no extra round-trips.

**17 new tests** in [test_grader_push_helpers.py](lib/tests/test_grader_push_helpers.py)
— 7 for `normalize_grade` (empty / numeric / letter / case-insensitive
/ pass-fail / unknown strings / full F→A+ ordering chain) + 10 for
`regression_check` (first-fill / numeric lower-is-regression / raise-or-equal /
letter regression / letter raise / pass-fail regression / pass-fail
raise / class mismatch / unknown-class halt / new-empty mismatch).

**[grader_knowledge.md §10](lib/agents/knowledge/grader_knowledge.md)** —
new mechanism item #10 documenting the regression gate + updated
"Out-of-band drops and re-submissions" subsection with the lived
DS 460 failure as the motivating example.

**Out of scope (filed as follow-up):** issue #96 part 3 — pre-grade
check via `grader_fetch` surfacing "this user already has a Canvas
grade" to the agent BEFORE grading. The push-side gate is the
safety net that prevents the harm reaching Canvas; the pre-grade
check is upstream preventative work. Recommend file as separate
issue when ready.

## [0.59.0] — 2026-06-24

**3-pass consensus is now enforced at the push seam — issue #95**

**v0.59.0** — closes issue #95 ("make 3-grader consensus the default
with a hard opt-out"). Lived (DS 460 Key-Challenge batch): a single
grader pass nearly shipped because the keyless agent collapsed to 1
pass under parallel-grading pressure. When the 3-pass consensus was
retroactively run, **6 of 15 scores moved + 7 of 15 flagged
NEEDS-REVIEW**. The documented 3-pass protocol was advisory, not
enforced — exactly the failure mode the "doc-only protocols fail
when the operator is busy" lesson predicts.

**Root cause + fix:** the seams enforcement was incomplete. The
existing safeguards are good — `grader_consensus.py` already defaults
to `--expected 3` and halts on too-few graders; `grader_grade.py`
already has the `--single`/`--bulk`/`.calibrated` triad — but
`grader_push.py` had no gate. A keyless agent could write
`_grader1.csv` + per-student feedback files directly and push without
ever invoking consensus.

**What changed:**

1. **[grader_push.py:181-203](lib/tools/grader_push.py#L181-L203)** —
   new pure helper `consensus_gate_status(fbdir)` returns `'ok'`,
   `'missing'`, or `'stale'` based on `_consensus.csv` presence +
   mtime vs. the newest `_grader*.csv`.
2. **[grader_push.py](lib/tools/grader_push.py) `--mark-reviewed` path** —
   for LLM-graded runs (path with `prefix-*.md` files present), the
   gate refuses to write `.reviewed` (and therefore `--push` refuses
   in turn) unless `_consensus.csv` exists AND is fresh. Clear error
   message points at `grader_consensus.py`. The value-only /
   human-graded sub-path is unaffected (no graders → no gate).
3. **New flag `--allow-single-pass`** — explicit, logged opt-out.
   Follows the existing `--allow-collisions` / `--allow-enrolled` /
   `--allow-locked-resubmit` convention. Logs a warning when used so
   the bypass is visible in the operator's terminal.
4. **[grader_knowledge.md §4](lib/agents/knowledge/grader_knowledge.md)** —
   new "Standard Work — the 3-pass default is enforced, not advisory"
   subsection. Codifies: produce 3 passes by default on the keyless
   agent path; OFFER the 3-pass run before any LLM-graded batch and
   get explicit operator decline before single-pass; the seam check
   is the safety net, not the only line of defense.
5. **7 new tests** in [test_grader_push_helpers.py](lib/tests/test_grader_push_helpers.py) —
   missing / stale / fresh / equal-mtime / newest-mtime-of-many /
   no-graders edge cases.

**What's NOT in scope:** existing safeguards (consensus.py's
`--expected 3` halt; grader_grade.py's `.calibrated` marker; the
mechanism doc itself) are already correct and untouched. Surgical
change at the one seam that actually leaked.

**Cross-repo implication:** DS 460 + DS 250 + any future grader-fork
inherits this gate automatically on their next pull. Operators who
were running single-pass intentionally (calibration cohorts) need
`--allow-single-pass` — but the `--mark-calibrated` upstream gate
should mean those flows don't hit `--mark-reviewed` to begin with.

## [0.58.2] — 2026-06-23

**Cline added as Ollama alternative; Continue.dev still preferred**

**v0.58.2** — small README polish following v0.58.1. Operator wants
Cline listed alongside Continue.dev as a viable Ollama extension
("preferred is Continue.dev"; operator will personally test both).

Two README edits:
  1. The Ollama row in Step 2's matrix now reads "Continue.dev
     (preferred) — or Cline as an alternative." Both Marketplace
     URLs surfaced + the Ollama link stays.
  2. The 🦙 caveat note now covers both — Continue.dev framed as the
     safer first pick (Apache 2.0; broader adoption; more stable
     backend abstraction); Cline framed as newer-but-capable for the
     same agentic workflow. Both are local-first; both are open-source.

**Why both rather than just one:** the operator plans to personally
test each before locking the long-term recommendation. Documenting
both NOW protects future-me from re-deriving why the alternative was
considered + lets adopters who already prefer Cline see it's a
documented path.

**No code changes.** README + AGENTS.md + version triple update only.

## [0.58.1] — 2026-06-23

**Ollama + Continue.dev added to README Step 2**

**v0.58.1** — docs-only follow-up to v0.58.0. Operator flagged that the
README's "Pick your AI assistant" matrix only covered subscription-keyed
options (ChatGPT, Claude, Copilot) + the Antigravity / Gemini fallback.
Missing: local models for the FERPA-strict + cost-conscious adopter
cohort.

**Added a new row** to README Step 2 between Copilot and Antigravity:
  - **Local models (Ollama)** → **Continue.dev** (open-source, Apache 2.0,
    fully agentic VS Code extension)
  - No account; configure Ollama backend in Continue's settings
  - Links to both Continue Marketplace listing + ollama.com

**Added a 🦙 caveat note** explaining honestly:
  - What the path is (Continue.dev + Ollama, fully agentic — reads files,
    runs commands, edits code; same workflow as cloud extensions)
  - Why it's worth considering (local-first; nothing leaves the machine;
    FERPA-strict-friendly; no subscription cost)
  - The trade-off (today's local code models handle deterministic +
    structural work well but typically need extra calibration for nuanced
    prose grading vs Claude / GPT-4)
  - Concrete starting-point models (qwen2.5-coder, deepseek-coder-v2,
    codestral) without over-prescribing

**Why this matters strategically:** aligns with canvas-toolbox's standing
"brain-agnostic" philosophy + the deterministic-first grader principle
codified in v0.57.3. Local models excel at the deterministic-first
work (which is most of the grader pipeline) and only struggle with the
LLM-eval portion (the messy middle from grader_knowledge.md §16).
Adopters with FERPA constraints that prevent cloud LLM use now have
a documented path.

**No code changes; README-only patch.** All 261 tests still passing.
Triple-version-sync maintained (pyproject + plugin + marketplace all
0.58.0 → 0.58.1).

**Deeper integration deferred to a future trigger:** the `GraderLLM`
interface in `grader_grade.py` already abstracts the LLM provider
(today's only impl is `AnthropicGraderLLM`). An `OllamaGraderLLM`
subclass would plug in cleanly when an adopter actually uses the
keyholder path with local models. Not yet built; would land as a v0.X.Y
when an institutional signal arrives or the operator pulls it.

## [0.58.0] — 2026-06-22

**`course_homepage_build.py` v0.1 — DesignPLUS-free course home page**

**v0.58.0** — new tool surface. Triggered by: BYUI moving off DesignPLUS for
cost savings; operator was added to another instructor's course
with a DesignPLUS-themed home page; flagged it as worth
absorbing into canvas-toolbox knowledge AS an HTML/CSS-native replacement.

**What v0.1 ships:**
- `lib/tools/course_homepage_build.py` (~430 lines) — reads `schedule.yml` +
  today's date, renders a static HTML home page with the CURRENT week
  pre-expanded as a `<details open>`, others collapsed. Three modes:
  `--bootstrap-from-canvas` (generates a starter schedule.yml from a
  course's modules), default render (write HTML to file), `--apply`
  (PUT to Canvas /front_page, honors canvas_course_guard).
- `lib/agents/templates/course_homepage/schedule.example.yml` — documented
  schedule schema with all fields commented.
- `lib/agents/knowledge/course_homepage_knowledge.md` (~250 lines) —
  design rationale, when to use, accessibility notes, FERPA assessment
  (clean by construction — modules + dates aren't student data),
  decision tree for when NOT to use this, integration with other tools,
  anti-patterns to refuse if instructors ask.
- `lib/tests/test_course_homepage_build.py` — 33 pure-logic tests
  covering date parsing, schedule validation, current-week selection,
  module-URL building, render output shape (incl. no-JS guarantee,
  no-external-stylesheet guarantee, current-week-marking).

**The model is pure-CSS + scheduled regenerate:**
- No JavaScript in the rendered page (Canvas-WYSIWYG-safe; no
  DesignPLUS account-level injection required)
- Pure-CSS techniques: anchor-jump nav links + native `<details>/<summary>`
  accordions + `<details open>` for the current week (baked in at build
  time based on today + schedule)
- Regenerate cadence: manual `--apply` Monday morning, OR local cron,
  OR GitHub Actions scheduled workflow — operator chooses; the tool
  doesn't dictate
- The schedule.yml lives in the consumer repo (per-course state);
  canvas-toolbox provides the template + rendering

**Live-tested READ-ONLY** against `CANVAS_SANDBOX_ID` (cid=145706):
- Bootstrap correctly pulled 14 modules
- Schedule validator correctly refused the `<EDIT:>` placeholder dates
- After hand-patching dates, render with `--date 2020-10-15` correctly
  marked Week 6 as current (`<details id="week-6" class="ct-week" open>`)
  and added `class="current"` to the Week 6 button
- All other weeks rendered as collapsed accordions

**NOT YET tested live:** the `--apply` push to Canvas. Parked for v0.2
along with the visual-polish work below.

**Visual polish — explicit v0.2 work** (parked in `handoffs/parkinglot.md`):
After visual review of the rendered output, operator feedback: "looks
horrible compared to where we got the HTML from." The functional core
works; the visual polish does not match DesignPLUS quality (no banner
exercised in the test course, plain CSS vs. DesignPLUS's mature theme,
emoji vs. Font Awesome icons). v0.2 will add:
  - `style.css_override` field in schedule.yml — institutions drop in
    their own CSS file; tool inlines it
  - Starter CSS themes directory (`lib/agents/templates/course_homepage/themes/`):
    BYUI-aligned + neutral + minimal
  - Sandbox push test against a different course ID (one with a banner
    + real modules + real dates) — operator to provide that ID tomorrow

**Triple-version sync** maintained (pyproject + .claude-plugin/plugin.json
+ .claude-plugin/marketplace.json all 0.57.3 → 0.58.0). New direct
dependency added to pyproject: `pyyaml>=6.0.3` (already a transitive
dep; now declared).

**Tests: 261 passing** (was 228 — added 33 for the new tool). 13 sprint
tests still deselected (Canvas-API gated). All four pre-commit hooks
pass. CI gate green.

## [0.57.3] — 2026-06-22

**Deterministic-first grader design principle**

**v0.57.3** — codifies a grader-design principle that emerged from a
"side thought" conversation about auto-grade-on-cycle: **bias toward
Python; reach for the LLM where contextual judgment or voice-anchored
prose is the better fit. It's a tuning preference, not a hard rule.**
Three artifacts updated:

1. **AGENTS.md → Working Style** — new project-specific rule
   ("Deterministic-first grader design") that lays out the preference
   + the messy-middle nuance + the migration pattern + a pointer at
   the deeper knowledge file.

2. **`lib/agents/knowledge/grader_knowledge.md`** — new §16
   ("Deterministic-first design principle") with: what canvas-toolbox
   already follows (the good pattern); a 6-row messy-middle examples
   table; the criteria-author decision dimensions (time, intent, cost,
   failure mode); the migration pattern; why the discipline matters.

3. **`handoffs/parkinglot.md`** — new v1.2 entry parked: "Auto-grade
   on cycle, deterministic-first." Captures the full design
   conversation (event/poll trigger, three-lane exit routing, rubric
   criterion-type schema with the new `hybrid` type, prerequisites
   incl. the DS 250 calibrate-against-historical share-back, the
   pedagogical-line decision shape (α auto-draft vs β auto-push).

**The operator caught two calibrations in real-time during this work:**
  - Original framing was too binary ("LLM has exactly two superpowers;
    everything else is engineering") → softened to acknowledge the
    messy middle.
  - The rubric criterion-type schema gained a 4th type (`hybrid`)
    for deterministic-prefilter + LLM-judgment-on-passes, matching
    real rubric needs.

**No code changes; no behavior changes.** Pure design-principle
codification. The existing tools that ALREADY follow deterministic-
first (`grader_signals`, `grader_reconcile`, `grader_competency_grade`,
`grader_submission_health`, `_quiz_kind`, `grader_consensus`) are
documented as the pattern to extend.

**Tests: 228 passing (unchanged).** All four pre-commit hooks pass.
Triple-version sync maintained.

## [0.57.2] — 2026-06-22

**Placeholder-name discipline rule**

**v0.57.2** — discipline-only follow-up immediately after the v0.57.1
FERPA fix. Operator caught the inconsistency: "we shipped a FERPA fix
using `'Sarah'` throughout as a placeholder, but the reporter had been
more careful using `<Name>` — did we ourselves follow FERPA discipline
in the artifacts?" Answer: not visibly enough.

**New Working Style rule:** placeholder names in code comments, commit
messages, and prose docs get the explicit `"Sarah" (fake name)`
annotation on first appearance per artifact; subsequent appearances
stay in quotes (`"Sarah"`). Test fixtures keep literal strings (the
tests assert literal shapes), but each test file's top docstring now
documents the convention so reviewers don't mistake the names for
real.

**Why not "scrub all common names"?** The reporter used `<Name>` — a
disambiguating-but-unreadable placeholder. The annotation pattern
(`"Sarah" (fake name)`) keeps the readability of "Alice/Bob"-style
examples AND **over-communicates** the discipline. Future code
reviewers see the discipline in the artifacts themselves rather than
having to know about it externally.

**Files updated:**
- `lib/tools/grader_deidentify_comments.py` — code comment block
  showing the precipitating failure case now reads
  `'Excellent work, "Sarah" (fake name)!'` with explicit annotation
  + a one-line lead-in pointing at Working Style.
- `lib/tests/test_grader_deidentify_comments.py` + `lib/tests/
  test_grader_name_leak_check.py` — top docstring documents the
  convention; test fixture strings unchanged (the tests assert
  against literal comment shapes).
- `AGENTS.md` § Working Style — new bullet codifying the rule + the
  2026-06-22 motivating case.

**Tests:** 228 passing (unchanged — pure docs/comment change). All
four pre-commit hooks pass. Triple-version-sync maintained.

**Honest note on the v0.57.1 commit message** (`1920a00`, on
`origin/main` since earlier today): it contains the older "Sarah"
references without the annotation. That commit message lives in git
history; rewriting it would require a force-push, which is
destructive and the risk doesn't warrant it ("Sarah" alone without
any linkage to a real student is not PII under FERPA — just a common
first name in a representative example). Forward-going artifacts
follow the new rule.

## FERPA fix — off-roster greeting names — closes #94 — 2026-06-22

**v0.57.1** — three-layer fix for the FERPA leak reported in #94. A real
incident: a TA comment `Excellent work, "Sarah" (fake name)!` where
"Sarah" was a dropped student NOT in the active roster. (Throughout
this entry "Sarah" is an obviously-fake placeholder — see Working
Style → placeholder-name discipline below.) The de-id pipeline left
"Sarah" intact AND the leak-check (using the same roster) reported
"0 hits / clean" — silent FERPA leak.

**Three layers, each independent:**

1. **Roster expansion (`grader_fetch.py:182-183`)** — enrollment_state[]
   now includes `inactive` + `completed` in addition to `active` +
   `invited`. Dropped students land in `.known_names.txt`; the canonical
   roster scrub catches them. Load-bearing fix; closes the originating
   gap.

2. **Greeting-position scrub (`grader_deidentify_comments.py`)** —
   safety net for off-roster names. New module-level
   `_GREETING_NAME_RE` matches `(case-insensitive greeting phrase)
   (separator)(Capitalized name)` and redacts the captured name. 11
   greeting phrases per the reporter's recommendation: Hi / Hey /
   Hello / Dear / Nice work / Great work / Excellent work / Good work
   / Good job / Well done / Nicely done. Runs AFTER the roster pass
   (roster catches known names more precisely; this is the fallback).
   Greeting is case-insensitive; name MUST be capitalized to avoid
   redacting every common word.

3. **Heuristic leak check (`grader_name_leak_check.py`)** — new
   `heuristic_greeting_hits()` helper + a second pass in `main()` that
   runs independent of the roster. If a capitalized name in greeting
   position survived ALL the scrubs, it's flagged with a distinct
   "HEURISTIC" category (vs the "ROSTER" hits). Different remediation
   per category: ROSTER miss → add to `.known_names.txt` + re-run
   deidentify; HEURISTIC miss → scrubber bug OR a name pattern not yet
   covered. Exit code 2 on either flag type (was 2 on roster only).

**Deliberate non-extraction:** the greeting regex is duplicated between
`grader_deidentify_comments.py` and `grader_name_leak_check.py`. Per
our 2nd-consumer rule (the Hermes "extract on 2nd occurrence" pattern
that triggered `_quiz_kind.py` in v0.52.0), we'd extract to a shared
helper when a 3rd consumer needs the same pattern (e.g. PDF or jupyter
scrubbers). Right now there are 2 consumers, both at the FERPA-critical
edge — duplication is cheaper than premature abstraction. Both files
carry sync notes.

**Tests:** 228 passing (was 214 — added 14). Eight new tests in
`test_grader_deidentify_comments.py` cover all 11 greeting phrases +
case sensitivity + accepted over-redaction trade. New
`test_grader_name_leak_check.py` (7 tests) covers the heuristic
helper, the headline regression case (off-roster name caught), empty/
None defenses, and the over-redaction trade documentation.

**Accepted trade (per reporter):** occasionally over-redacts a
capitalized non-name in greeting position ("Hi There," → "There"
redacted). A leaked name is the larger harm. Documented in code
comments + tests to prevent future drift.

**FERPA discipline signal:** this is the kind of fix that DOES belong
in production-grade scope, NOT minimum-scope. The proposal scope was
calibrated DOWN from the original 3-hour "extract shared helper" plan
to a 1-hour "ship the 3 layers directly" plan after operator pushback
(documented in handoffs/parkinglot.md → research-filter calibration).
The smaller fix matches the reported bug exactly; the shared helper
gets pulled when 3rd consumer arrives.

## [0.57.0] — 2026-06-18

**Top-stars sweep ship-now batch**

**v0.57.0** — the 4 SHIP-NOW items from the top-stars-sweep research
(handoffs/2026-06-18_top-gh-stars-research.md) + the SHIP-NOW item
from the headroom research (handoffs/2026-06-18_headroom-research.md).
Five OSS-readiness moves in one commit:

**1. `.github/ISSUE_TEMPLATE/` — YAML form templates** (matches
`astral-sh/uv/.github/ISSUE_TEMPLATE/` shape):
  - `bug.yml` — toolkit deviation; structured fields for tool name +
    version + OS + what-happened + repro; FERPA hygiene checkbox
  - `enhancement.yml` — feature request; use case + proposed behavior;
    explicit note: "already built? use share: instead"
  - `share.yml` — contribution flow; what-built + link-to-code +
    FERPA + two-zone-architecture checkboxes
  - `config.yml` — disables blank issues; routes 3 contact links:
    cb-report-bug (preferred), Discussions, Private Vulnerability Reporting

**2. `.github/PULL_REQUEST_TEMPLATE.md`** — short Summary / Test plan
template + pre-merge checklist (pre-commit pass / tests added /
AGENTS.md updated / triple-version sync / FERPA preserved). Matches
the `astral-sh/uv` + `astral-sh/ruff` PR template shape.

**3. GitHub Discussions enabled** — `gh api -X PATCH repos/chaz-clark/
canvas-toolbox -f has_discussions=true` returned `has_discussions:
True`. Pairs with the `cb-share` flow as a place to surface "share-back"
threads + open-ended design conversation. ISSUE_TEMPLATE's config.yml
points there for non-bug Q&A.

**4. `scripts/install.ps1` Windows installer** (~130 lines, PowerShell
shape matching `Aider-AI/aider/aider/website/install.ps1`). One-line
install for Windows: `irm https://raw.githubusercontent.com/chaz-clark/
canvas-toolbox/main/scripts/install.ps1 | iex`. Mirrors install.sh
exactly: detects OS, ensures git is on PATH, installs uv via Astral's
PS1 installer if missing, clones into ./canvas-toolbox, runs `cb-init
--yes`, branches on exit code for the "edit .env" vs "fully configured"
final message. Honors `$env:CANVAS_TOOLBOX_INSTALL_DRY_RUN` for tests.

**5. `/llms.txt` curated AI-agent doc index** — the `llmstxt.org`
convention; a Markdown file at repo root that gives AI agents a focused
index of the project's docs instead of crawling the whole tree.
Curated entries: README, AGENTS.md, CONTRIBUTING.md, CHANGELOG.md,
install scripts, 8 agent specs, the knowledge catalog, the tools
catalog, plugin manifests, working-style rules, share-back paths.
Pairs naturally with `AGENTS.md` (in-context agents working ON
the project) — `llms.txt` is for agents working WITH the project
(an adopter's IDE agent learning what canvas-toolbox does).

**Tests:** 214 passing (was 208 — added 6 for install.ps1 coverage:
exists, references uv installer, references cb_init, has dry-run
branch, idempotency guard present, recovery path mentions cb_init).
13 sprint tests still deselected. All four pre-commit hooks pass
(ruff, actionlint, shellcheck w/ bin/ scope).

**Yes-count delta:** canvas-toolbox went from 2/13 → 7/13 on the
comparison matrix (added issue templates, PR template, Discussions,
multi-platform installer, plus llms.txt which isn't a row but
counts toward AI-agent discoverability).

Park-pile from the same sweep (deferred):
  - MkDocs Material docs site
  - pluggy plugin/hook system
  - shell completion (`cb-init --completions bash`)
  - rooster-style sectioned CHANGELOG auto-generation
  - `examples/` directory expansion
  - direct `headroom` integration in grader_grade.py
  - documenting headroom as adjacent operator tool
Skip-pile: `.github/FUNDING.yml` (out of step with institutional footing).

## Share-back paths — bin/ wrappers + CONTRIBUTING.md + share: prefix — 2026-06-18

**v0.56.0** — broadens the share-back surface from "report a bug or
file an enhancement" to **three discoverable paths**, all surfaced in
the README + cb-init's step 8:

**1. `share:` title prefix added to cb_report_bug.py.**
The existing `bug:` / `enhancement:` prefixes are now joined by `share:`
for the case where an operator BUILT something locally and wants to
contribute it back — distinct from `enhancement:` (asked for, not yet
built). Maintainer triages these differently. Triggered by the
2026-06-18 observation that a beta tester's group-grading extension
work didn't come through the bug-intake worker — likely because the
existing "report a bug" framing didn't invite contribution.

**2. `bin/` wrappers** — three short-alias passthrough scripts:
  - `bin/cb-init` → `uv run python lib/tools/cb_init.py`
  - `bin/cb-report-bug` → `uv run python lib/tools/cb_report_bug.py`
  - `bin/cb-share` → same target as cb-report-bug (alias for the
    contribution use case; semantic name maps to the `share:` prefix)

  Each is a 3-line bash wrapper. shellcheck pre-commit hook scope
  widened to include `bin/cb-*` files. Adopters can put `<repo>/bin/`
  on PATH to invoke as `cb-init` / `cb-share` / etc. from anywhere.

**3. README "How can you share back?" section.** Restructured the
prior "Hit a bug? Hit a wish?" header into a 3-path table:
  - bug → `cb-report-bug` with `bug:` prefix
  - enhancement → `cb-report-bug` with `enhancement:` prefix
  - share (built it locally) → `cb-share` with `share:` prefix
  - PR (code push) → CONTRIBUTING.md
  Plus an explicit "How to put `bin/` on PATH" snippet for adopters
  who want short commands, plus three documented fallbacks (long-form,
  gh CLI, web UI) for users without the bin/ wrappers handy.

**4. NEW: CONTRIBUTING.md** (~130 lines). First-class contributor doc:
  - All three contribution shapes (bug-report, share-back, PR)
  - Pre-commit hook install instructions (mandatory for PRs)
  - Tests required before PR + what the maintainer reviews
  - Explicit "what the maintainer is NOT looking for" section
    (style-only PRs, tool renames, FERPA-removing optimizations,
    demographic integrations without institutional partnership)
  - Communication norm: design discussion via `cb-share` BEFORE
    long PRs; PRs stay focused on code, not design debate.

**5. cb-init step 8 wording updated.** The "Hit a bug?" hint now reads
as three lines — bug / enhancement / share — so adopters see the full
share-back surface on first install, not just the bug-reporting framing.

**Tests:** 208 passing (was 199 — added 9 across bin/ wrapper tests:
exists+executable, bash -n syntax parse, correct-target-file). 13
sprint tests still deselected. All four pre-commit hooks pass
(ruff, actionlint, shellcheck w/ bin/ scope, ruff again).

## README polish — surface easier-startup + new capabilities — 2026-06-18

**v0.55.1** — docs-only follow-up after Sprint 2B. Two changes:

**1. README "Getting started" — surface the one-liner as the lead.**
Sprint 2B's `scripts/install.sh` was shipped but the README still
opened Step 3 with "Most people use Option A" + a buried 💡 tip
pointing at the curl-pipe inside Option B. Restructured:
  - NEW: `### TL;DR — one-line install (macOS / Linux)` section
    immediately after the Step 3 header. Audience: technical users
    with `git` + a terminal habit.
  - REMOVED: the `💡` tip (now redundant)
  - REMOVED: the `#### Fastest path — one-line install` subsection
    inside Option B (now redundant with the TL;DR)
  - KEPT: Option A's agent-driven 8-step runbook (target audience
    is non-technical faculty whose AI assistant walks them through;
    Option A's checklist also covers git install + gitignore creation
    + course pull, three things `install.sh` doesn't do)
  - KEPT: Option B's `#### Fast path — cb-init (3 lines)` for users
    who want the manual equivalent of the one-liner across any OS

**2. README "What you can do" — added the New Quizzes response bullet.**
Sprint 2 (#87) shipped `grader_fetch_nq_responses` — a genuinely
new user-facing capability (per-student NQ response data via the
student-analysis Reporting API) — but the "What you can do" list
hadn't been updated to surface it. Added the bullet immediately
before the existing grading bullet so the NQ feature is visible
to adopters scanning the capability list. Also added a brief
"specs-grading reconciliation with @100%-credit counts" inline
mention to the existing grading bullet (#47 from Sprint 2).

No code changes. Triple-version-sync maintained (pyproject + plugin +
marketplace), 199 tests still green, all four pre-commit hooks pass.

## Sprint 2B — `scripts/install.sh` one-line installer — 2026-06-18

**v0.55.0** — the curl-pipe wrapper around Sprint 2's `cb-init`.
True one-line install for macOS / Linux:

```bash
curl -fsSL https://raw.githubusercontent.com/chaz-clark/canvas-toolbox/main/scripts/install.sh | bash
```

`scripts/install.sh` (~140 lines) detects OS (bails on Windows with
a pointer to the manual 3-line flow), ensures `git` + installs `uv`
via Astral's official installer if missing, clones canvas-toolbox
into cwd, and runs `cb-init --yes`. `--yes` is the right default
because curl-pipe consumes stdin, so interactive prompts wouldn't
work anyway — and the whole point of the one-liner is non-interactive.
Refuses to clobber a pre-existing `canvas-toolbox/` directory; prints
a recovery hint at `cd canvas-toolbox && uv run python
lib/tools/cb_init.py` (the resume path).

**Test coverage** — Sprint 1's pattern continues:
  - 4 new pytest tests under `lib/tests/test_install_script.py`:
    file-exists-and-executable, `bash -n` syntax parse, dry-run
    end-to-end (via `CANVAS_TOOLBOX_INSTALL_DRY_RUN=1`), and the
    pre-existing-clone-dir refusal case
  - `shellcheck` added to `.pre-commit-config.yaml` (matching the
    ruff + actionlint pattern from v0.53.0) — catches the same
    class of bash bugs ruff catches for Python
  - **Manual end-to-end verified before commit**: ran `install.sh`
    in `/tmp/canvas-toolbox-real-test`, cloned from GitHub, ran
    cb-init through step 3 halt, confirmed the final "Next: edit
    .env" message. cwd-control behavior verified (.env landed at
    the test dir's canvas-toolbox/ subdir, not anywhere else).

**README** — replaced the 3-line "Fast path" with a tiered structure:
"Fastest path" = the curl-pipe one-liner (macOS/Linux); "Fast path"
= the 3-line manual flow (any OS, fully interactive). Windows users
explicitly directed to the 3-line flow.

**Adopter pitch is now genuinely one line**: paste the curl URL,
fill in `.env`, re-run cb-init. Total time from zero to working
canvas-toolbox install on a fresh machine: ~3 minutes (depending
on Python download speed).

Tests: 199 passing (was 195 — added 4). All three CI tiers + the
new shellcheck hook green.

## git-push discipline rule added — closes #88 — 2026-06-18

**v0.54.1** — adds a single bullet to Working Style §Project-specific
rules: "**`git push` after every commit** — in BOTH consumer repos
AND canvas-toolbox itself." Closes issue #88, filed via the bug-intake
worker on 2026-06-17 after the operator surfaced 23 local-only
commits in itm327-master from ~3 weeks of canvas-toolbox-prompted
work. The rule additionally bakes in 2026-06-18's maintainer-side
incident: 6 local-only commits in canvas-toolbox itself when an
adopter tried to clone from GitHub and found `cb_init.py` missing.
The rule explicitly applies to maintainers, not just adopters —
the same failure mode bites both. Doc-only change; no behavior shift.

## Productional Dependabot wave — merged #89/#90/#91/#92 — 2026-06-18

Four Dependabot PRs landed clean after a rebase against the conftest
fix: setup-python v5→v6 (dormant regression.yml only),
setup-uv v3→v7 + checkout v4→v7 (CI-validated), and the Python deps
group bump (anthropic 0.93→0.111, beautifulsoup4 4.14→4.15,
canvasapi 3.5→3.6, lxml 6.0→6.1.1, pdfplumber 0.11.4→0.11.10,
requests 2.33→2.34.2). Sanity-tested locally: `grader_grade.py
--help` works on anthropic 0.111 (the SDK import path is unchanged);
195/195 tier-1 tests still green; ruff clean. v0.53.0's Dependabot
config + pre-commit + ruff layers proved themselves on first
real run — the maintenance loop is wired and operational.

## Sprint 2 — `cb-init` one-command bootstrap — 2026-06-18

**v0.54.0** — new `lib/tools/cb_init.py` (~370 lines): the
one-command bootstrap that closes the "what do I do AFTER I clone?"
friction every adopter (and every fresh agent) hits. Inspired by
`roborev init` (research 2026-06-18); locked to the canvas-toolbox
trust + working-style discipline.

**8 idempotent steps**, each silent when there's nothing to do +
prompts y/n when there is (decision G — "smart prompts"):
  1. Install uv via Astral's official installer if missing (macOS/Linux)
  2. Install Python 3.14 via uv (won't touch system Python)
  3. Write `.env` stub at cwd if absent — STOPS for manual fill-in
     of CANVAS_API_TOKEN + CANVAS_BASE_URL (decision: stays manual)
  4. `uv sync --group dev` from REPO_ROOT
  5. `uv run playwright install chromium` (skippable via --skip-playwright)
  6. `uv run pre-commit install` (ruff + actionlint hook)
  7. Canvas API smoke — `GET /users/self` (read-only; reports the
     authenticated user's name)
  8. Surface AGENTS.md + cb-report-bug one-liner

**Key design calls captured during the planning conversation:**
  - **`.env` stays manual** — no $EDITOR invocation; stub goes to cwd
    + halts so the operator fills in tokens, then re-runs cb-init
  - **uv-managed everything** — tool installs uv + Python itself, so
    non-technical faculty don't need to know what Python is, AND
    technical users get a contained env that doesn't pollute their
    global Python
  - **No `gh` requirement** — confirmed: canvas-toolbox doesn't need
    `gh` at runtime; bug-intake goes through the Cloudflare worker
  - **Mode: explicit `--mode {maintainer,adopter}` flag, default
    adopter** (decision A) — auto-detection from git origin surfaces
    a suggestion but doesn't override; flag is the explicit toggle
    for future co-maintainers
  - **stub_is_filled requires only TOKEN + BASE_URL** — caught
    during live testing: maintainer's working .env doesn't have
    CANVAS_COURSE_ID (most tools accept --course-id per-command).
    COURSE_ID + SANDBOX_ID stay in the stub commented out as
    OPTIONAL.
  - **Tests: pure-logic + ONE tmp-repo integration** (decision E
    a+c) — 20 tests under lib/tests/test_cb_init.py covering
    detect_mode_from_remote (6), env_stub_content (1),
    stub_is_filled (8), parse_canvas_self_name (4), plus the
    end-to-end --check dry-run integration test
  - **install.sh curl-pipe wrapper parked as Sprint 2B** (decision F)
    — let cb-init prove itself in real use before adding the
    one-line install layer on top

**Updates to README.md Getting Started:**
  - Hint at the top of Step 3 pointing technical users at the
    cb-init fast path
  - New "Fast path — `cb-init`" subsection inside Option B (manual
    setup) with the 3-line clone + cd + cb-init flow + the flag
    table (--check, --yes, --mode, --skip-playwright)

**Version sync:** pyproject.toml + .claude-plugin/plugin.json +
.claude-plugin/marketplace.json all bumped 0.53.0 → 0.54.0
(maintain this triple-sync convention from the v0.53.0 plugin shipped
last commit).

**Tests:** 195 passing (was 175 after Sprint 1 — added 20). 13 sprint
tests still deselected (Canvas-API gated). All three CI tiers green.

## Productional sprint — Claude plugin + ruff + pre-commit + actionlint + Dependabot — 2026-06-18

**v0.53.0** — three productional-alignment moves inspired by the
`kenn-io/roborev` research (1.4k ⭐ Go project — "continuous code
review for AI agents"). Each is a small layer; together they shift
canvas-toolbox from "clone, read, configure" toward "plug in, hooks
auto-run, deps auto-update."

**Move 1 — Claude Code plugin manifest.** New `.claude-plugin/`
directory (matches roborev's shape exactly): `plugin.json` +
`marketplace.json` + a companion `README.md`. The plugin points
at `./lib/agents/` — adopters who have Claude Code can install the
toolkit's agent specs + 20+ pedagogical knowledge files as a single
plugin rather than cloning the full repo. The brain-agnostic
philosophy in `lib/agents/*.md` means the same skill catalogue
works for Codex / Cursor / Aider etc. when their plugin specs
stabilize (placeholder `.codex-plugin/` not added yet — wait for
Codex's spec).

**Move 2 — ruff + pre-commit + actionlint.** Three monitoring
layers in one commit, scoped conservatively:
- **ruff** added to `[dependency-groups].dev`. Initial ruleset enforces
  bug-catching families (F + B + E + W + I) and explicitly DEFERS
  stylistic rules (F541 f-string-no-placeholder; I001 import-order;
  E70x multi-stmt-per-line; B007 unused-loop-var; B905 zip-strict;
  E741 ambiguous-name) to a future style-sweep PR. The narrow ruleset
  catches REAL defects without forcing 60+ tool reformats.
- **First lint pass caught a real bug**: F821 in `course_mirror.py`
  line 568 referenced an undefined `master_slug`. Tier 0 wouldn't
  catch it (function not exercised by `--help`); Tier 1 had no test
  for that function. Ruff caught it on first run. Fix: compute
  `master_slug = _slug(master_title)` in the loop body where it's
  used. Cleaned 5 dead-variable assignments (F841) across canvas_sync,
  course_mirror, grader_grade, grading_load_audit, rubric_recommender
  + 12 unused imports (F401) auto-fixed across the codebase.
- **`.pre-commit-config.yaml`** runs `ruff check --fix` + actionlint
  on every commit. `pre-commit` added to dev deps. **`ruff format`
  intentionally NOT in pre-commit** — would have reformatted 84
  existing files on first run; deferred to a dedicated style-sweep
  PR so the working-style discipline ("Surgical Changes") holds.
- **CI Tier 2** appended to `.github/workflows/ci.yml`: `ruff check`
  runs after the Tier 1 pytest, plus an `actionlint` action lints the
  workflow files themselves (catches a class of CI bugs that would
  otherwise surface as opaque "workflow failed to start").

**Move 3 — Dependabot.** New `.github/dependabot.yml` configures
weekly automated dependency PRs for two ecosystems: Python (via uv,
reads pyproject.toml + uv.lock) and GitHub Actions (versions pinned
in our workflow files). Minor + patch updates grouped to reduce PR
volume; majors stay separate for case-by-case review.

**No behavior change to existing tools.** Tests: 175 passing, 13
sprint tests still deselected (Canvas-API gated). All three CI
tiers green locally.

**Source research:** `kenn-io/roborev` — see the Tier-2-followup
session notes (2026-06-18) for the full lesson set. roborev does
more (goreleaser binary releases, multi-agent ACP, `prek.toml`
versus traditional pre-commit, version-pinned linter as
single-source-of-truth, per-checkout cache, `install_scripts_test.go`)
— most of those are deferred until they're needed.

## Tier 2 — NQ + specs-grading sprint, closes #47 #86 #87 — 2026-06-18

**v0.52.0** — three consumer-demand issues closed in one focused
sprint, no behavior change to existing flows.

**#47 — `grader_reconcile` per-dimension `at_full_ratio`.** Adds an
optional dimension field (`at_full_ratio: 1.0` for strict full credit,
`0.9` for "90%+", or the issue's `count_mode: full_credit` alias)
that emits a NEW `<dim>_at_full` column counting submissions where
`score >= points_possible * ratio`. Closes the DS250 mid-letter
Spring 2026 false-flag where `submitted=3` but `@100%=2` was promoting
A- students to A. Independent of `completion_basis` (#59) — set on
any dimension where you need at-full visibility alongside
`<dim>_complete`. Two new helpers in grader_reconcile.py
(`_is_at_full_ratio` + `_resolve_at_full_ratio` for the dual config
syntax) with 15 new unit tests.

**#87 — `grader_fetch_nq_responses`.** Ports the validated
itm327-master `grade_standups.py` Reporting API pattern into a
canvas-toolbox primitive (~400 lines). POST report → poll progress →
download CSV → parse to uid-keyed dict. Default-on local CSV cache
(23h TTL, under Canvas's ~24h inst-fs URL expiry) with `--no-cache`
and `--force-refresh` opt-outs. Inline filename-date extractor
(`--extract-filename-dates`) with the 4 known screenshot patterns
(Mac default, Windows default, generic ISO, Snipping Tool).
FERPA-safe by default: uid-keyed output, names OMITTED unless
`--include-names` is passed for review-surface generation. 15 new
unit tests covering parse_filename_date, parse_canvas_ts, and
parse_student_analysis_csv against a synthetic CSV fixture modeled
on the real Canvas shape. The fetch primitive doesn't decide grades
— consuming tools apply bucket logic.

**#86 — NQ detection helper + knowledge note.** New shared module
`_quiz_kind.py` (~140 lines) with a pure classifier
(`classify_assignment_shape(assn_payload) -> (kind, path)`) plus a
network-touching wrapper (`detect_quiz_kind`). Classifies an
assignment as `new_quiz` / `classic_quiz` / `not_a_quiz` and
recommends one of three paths (`reporting_api` /
`submission_data` / `submitted_proxy` / `none`). Strongest signal
wins: explicit `quiz_id` → classic; `submission_types: [online_quiz]`
→ classic; `submission_types: [external_tool]` + NQ URL marker
(`quiz-lti` / `quiz_lti` / `quizzes.next`) → new_quiz; otherwise
not-a-quiz. The matching `learned/` knowledge note
(`2026-06-18_new-quizzes-responses-api-walled.md`) captures the
empirical endpoint table + the three viable data paths so the next
consumer doesn't re-spend the ~2 hours m119/ds460/itm327 each spent
discovering this. 11 new unit tests covering all classifier branches.

Total: 33 new unit tests (175 passing total, 13 sprint tests still
deselected). Tier 0 `--help` smoke green on both new tools.
`pending_review_finalizer.py` (sidecar suggested in #86) parked as a
separate follow-up — has its own design surface (gating, bulk vs
single, interaction with `grader_push.py`).

## CI tests Tier 0 + Tier 1 — closes #83 — 2026-06-17

**v0.51.0** — the toolkit's first automated test layer. New
`.github/workflows/ci.yml` runs on every push + PR. Three checks:
**Tier 0a** compiles every Python file in `lib/tools/` (catches the
#74 class — syntax errors, broken imports, type-annotation drift);
**Tier 0b** runs `--help` against every primary CLI tool — exactly
the cheap one-minute check that would have caught #74 before push;
**Tier 1** runs `pytest lib/tests/ -k "not sprint"` (the
sandbox-API sprint tests stay dormant pending a credentials policy
call). Seven new test files (~50 functions) cover the pure-logic
helpers flagged in #83: `extract_uid` / `_uid_from_filename` /
`_row_uid` (filename → uid resolution), `extract_hold_token` /
`comment_has_resubmit_language` / `collision_warnings_for_submission`
(grader_push #62/#63/#72), `_is_complete_under_basis` (grader_reconcile
#59), `evaluate_tier_thresholds` / `assign_band` (grader_competency_grade
#60), `classify_submission` (grader_submission_health #64),
`infer_surface` / `infer_task_slug` (grader_scaffold #54-A),
`scrub_comment` (grader_deidentify_comments #65). 127/127 pass
locally + 13 sprint tests deselected (kept for the regression.yml
path when activated). pytest added to `[dependency-groups].dev` in
pyproject.toml; install with `uv sync --group dev`. **Tier 0
caught a real bug on first run** — `module_structure_diff.py` had
no argparse, so `--help` failed env-check before showing usage; fixed
in this cycle by adding a minimal `argparse.ArgumentParser` with
`--version` to match every other tool's convention.

## [0.50.1] — 2026-06-15

Doc sweep: agent-facing surfaces now know about `cb_report_bug.py`.

### Changed
- `AGENTS.md` gains a "Continuous improvement — bugs + enhancements"
  section codifying the DO / DO-NOT calibration for when to surface
  the bug-intake CLI. Refreshes Active Context for the v0.36 → v0.50
  grader sprint + bug-intake worker deployment.
- `README.md` adds a "Hit a bug? Hit a wish?" section with title-prefix
  examples (`bug:` / `enhancement:`) + the always-works
  github.com/issues/new fallback.
- `grading-readme.md` adds a grader-scoped reporter section with the
  "FERPA gate is not a bug" caveat.
- `lib/agents/canvas_grader.md` gains principle **P-011 Surface the
  bug-report path** + a tooling-table row for `cb_report_bug.py`.
- 8 other agent specs (canvas-sync / canvas_blueprint_sync /
  canvas_content_sync / canvas_course_expert / canvas_new_course_setup
  / canvas_schedule_auditor / canvas_semester_setup /
  ira_program_alignment) gain a uniform "Continuous improvement"
  cross-reference to AGENTS.md.
- `cb_report_bug.py` docstring documents the title-prefix convention.

## [0.50.0] — 2026-06-15

The v1.0 readiness gate: a zero-friction bug + enhancement reporting
path for faculty without GitHub accounts.

### Added
- `lib/tools/cb_report_bug.py` — one-command CLI that bundles toolkit
  context, scrubs PII locally (emails, /Users paths, roster names),
  and POSTs to the canvas-toolbox bug-intake Cloudflare Worker. No
  GitHub account, `gh`, browser auth, or PAT on the faculty side.
- `infra/bug-intake-worker/` — Cloudflare Worker source + deploy
  README. Receives `POST /bug`, validates (UA prefix, body cap, PII
  scrub, per-IP rate limit via KV), files via GitHub Issues API using
  the maintainer's narrow-scope PAT (Issues:RW only, 90-day rotation).
- `.github/workflows/agent-submitted-label.yml` — auto-applies the
  `agent-submitted` label by body-footer detection. (Workaround for
  GitHub fine-grained PATs silently dropping the `labels` field on
  issue create when scoped to Issues:write only — documented inline.)
- `infra/bug-intake-worker/MAINTENANCE.local.md` — gitignored
  maintainer runbook with PAT rotation schedule, troubleshooting
  notes (Safari OAuth quirk, workers.dev onboarding URL move), and
  take-offline procedure.

## [0.49.1] — 2026-06-14

### Fixed
- **#74** `grader_push` UnboundLocalError on `csv` — L669 loop variable
  shadowed the `import csv` module, crashing the default `--review`
  path. Renamed to `rc`.

## [0.49.0] — 2026-06-14

### Added
- **#71** `grader_meta_summary --cohort-glob` accepts multiple values
  via `action="append"`.
- **#72** `grader_push` HOLD_<DIMENSION> grade-hold pattern (lifted
  from itm327's `build_mid_letter_comments` + `push_mid_letter`).
  Posts the qualitative comment, withholds the grade write until the
  operator clears the heading token + re-pushes.

### Fixed
- **#73** `_uid_from_filename` in grader_meta_summary + grader_join
  now accepts grader_fetch / `_external` / Canvas-bulk-download
  conventions; whitespace-tolerant; WARNs when a keymap has rows but
  zero resolve.

## [0.48.2] — 2026-06-14

### Fixed
- **#70** `grader_meta_summary` task-level CSV row-binding now accepts
  `user_id`-keyed CSVs (m119 layout) via a `_row_uid` helper that tries
  `key` first then falls back to `user_id`.

## [0.48.1] — 2026-06-14

### Fixed
- **#67** `fetch_active_filter` follows `Link: rel="next"` instead of
  blindly incrementing page numbers (Canvas's /enrollments 400s past
  the last page; cohorts ≤100 hit this every call).
- **#66** `detect_adapter` relaxed from "100% markers" to majority
  rule (more than half) for routing `.html` cohorts to the Databricks
  adapter. Plus the cosmetic: roster-count message reports total
  roster size, not just newly-added.
- **#68** `grader_join` regex accepts `<prefix>_<uid>_external.<ext>`;
  conflict resolution prefers original keys over `_external` ones.
- **#69** `grader_meta_summary` Path B: task-level feedback CSVs are
  read first when surface-level is absent (m119's multi-surface
  layout).

## [0.48.0] — 2026-06-14

### Added
- **#54-B** `grader_join.py` — FERPA-safe `_userid_key_grade_join.json`
  builder for multi-surface tasks.
- **#54-C** `grader_meta_summary.py` — cross-task uid × task matrix
  + flag-streak detection + per-uid band distribution.

### Changed
- **#54-E** Single-surface vs multi-surface convention codified in
  grading-readme.md.

## [0.47.0] — 2026-06-14

### Added
- **#54-A** `grader_scaffold.py` — canonical
  `grading/<task>[_combined]/<surface>/` layout scaffolder.
- **#54-F** `scaffold/grading/rubric_templates/` — AI Log + Cohesive
  Narrative canonical templates that `grader_scaffold` auto-copies.

## [0.46.1] — 2026-06-14

### Fixed
- **#54-D** Re-run prefix duality in all 6 deid adapters — refuse to
  write a second prefix family into the same `submissions_deid/`;
  `--cleanup-legacy` opt-in to remove stale legacy files.

## [0.46.0] — 2026-06-14

### Added
- **#57** `grader_push_comments.py` — pushes staged
  `## Suggested Canvas Comment` H2 blocks from per-student feedback
  files to Canvas; reuses #61/#62/#63 guards; idempotent.

## [0.45.0] — 2026-06-14

### Added
- **#60** `grader_competency_grade.py` — config-driven "highest tier
  where all element thresholds are met" deterministic grade.
  Lifted from DS250's `calc_mid_grades.py`.

## [0.44.0] — 2026-06-14

### Added
- **#59** `grader_reconcile` per-dimension `completion_basis`
  (`submitted` / `nonzero` / `full_credit`) emits a `<dim>_complete`
  column the competency grader consumes.

## [0.43.0] — 2026-06-14

### Added
- **#64** `grader_submission_health.py` — read-only per-submission
  health check; flags broken-not-absent submissions
  (empty/near-zero uploads, wrong content-type, empty body,
  submitted-but-nothing).

## [0.42.0] — 2026-06-14

### Added
- **#63** `grader_push` availability awareness (warn on resubmit-style
  comment when assignment is locked) + first-class `--retract` for
  previously-pushed comments via per-assignment ledger.

## [0.41.0] — 2026-06-14

### Added
- **#62** `grader_push` pre-push comment-collision guard — warns on
  recent non-self comments via the FERPA-safe deid layer (#65) before
  posting.

## [0.40.0] — 2026-06-14

### Changed
- **#61** `grader_push` push surface excludes Canvas's Test Student
  + inactive/withdrawn/completed/rejected enrollments by default.
  `--include-inactive` reverts for the rare intentional case.

## [0.39.0] — 2026-06-14

### Added
- **#56** `grader_pull_ta_grades.py` — symmetric PULL counterpart to
  `grader_grade.py` for calibration cohorts. FERPA-safe (user_id +
  grade + score only).

## [0.38.0] — 2026-06-14

### Added
- **#55** `grader_list_assignments.py` — read-only Canvas assignment
  discovery; eliminates the inline `canvasapi` snippet operators were
  authoring repeatedly.

## [0.37.0] — 2026-06-14

### Added
- **#65** `grader_deidentify_comments.py` — FERPA de-id layer for
  Canvas submission_comments threads. Drops `author_name`, converts
  `author_id` to role (self/instructor/ta/peer/unknown), scrubs the
  body, refuses to write on any post-scrub roster-name leak.
  Prerequisite for #62 + #63.

## [0.36.0] — 2026-06-14

### Added
- **#58** `grader_config_audit.py` — read-only audit of every
  `assignment_id` in a reconcile/competency config against the live
  course. Catches the silent-misconfig "DS=0 with full DS credit"
  failure mode before any grading run.

---

## knowledge-base QC audit — done, came back clean — 2026-05-26

- **Knowledge-base QC audit (2026-05-26) — done, came back clean.** Audited all 17 `knowledge/*.md`+`.json` pairs against the `make_agent_knowledge` KNW-QC standard + distilled-vs-pasted + bloat + cross-file redundancy. **Result: the two-layer architecture holds — no file is raw paste**; distillation discipline is real and consistent (the two largest, `assessments` 4.3k words and `rubrics` 4.3k words, are the most carefully structured, with explicit verbatim-vs-gloss labeling). Universal `read_at_runtime` is a documented `selective_load` choice, not a defect. **5 small fixes applied:** `syllabus_knowledge.json` brought onto the house schema (facts object → `facts[]` array per KNW-QC-003; provenance → `{sources:[]}`; added `runtime_strategy`); MD header spines completed on `designer_thinking` / `cognitive_load_theory` / `toyota_gap_analysis`; `three_domains` dangling `blooms_taxonomy_knowledge.md` refs resolved (point to `taxonomy_explorer` + `outcomes_quality` until the dedicated file exists). **Residual forward item:** `blooms_taxonomy_knowledge.md` is referenced as "forthcoming" by `three_domains` but not yet built — verb lists currently live in `taxonomy_explorer_knowledge.md` + `outcomes_quality_knowledge.md`; create the dedicated file only if a tool needs a single Bloom verb-reference home.

**Versioning:** the `v0.x` semver line is canonical (matches `git describe` and `lib/tools/__toolbox_version__.py`). A separate `v1.x` git tag series exists in history; it is not part of the `v0.x` line and is not maintained — treat `v0.x` as canonical going forward. Downstream repos that vendor `lib/tools/` check drift with any primary sync tool's `--version` flag and re-sync via `cd canvas_toolbox && git pull` (never patch vendored copies in place).

- **Post-Stage-6 backlog (deferred limitations of the in-flight rubrics workstream — none block Stage 6 wiring; all are worth visiting after first real-course run reveals what actually matters)**:
  - **Knowledge-file content gaps.** (a) Backbone meta-rubric PDF lacks citation metadata in [`pre_knowledge/rubrics/rubrics of rubrics.pdf`](lib/agents/pre_knowledge/rubrics/rubrics%20of%20rubrics.pdf) — author/origin unrecorded. (b) Walvoord-Auburn 404 — Walvoord-BU on disk covers similar PTA ground; pursue an alternate (Bean / UT Austin / KU CTE) only if Stage 6 shows it matters. (c) `learningandteaching.byui.edu` is sign-in-gated (Crowded platform) — likely a major resource for ALL pre_knowledge frameworks; harvest manually while logged in and drop into `pre_knowledge/<topic>/`. (d) `canvas.instructure.com/doc/api/` was 503 through 2026-05-20/21 authoring — every Canvas-authored fact in `canvas_api_knowledge` is currently GitHub-YARD-sourced; re-fetch and promote `📄 documented` → `✅ verified` when reachable. (e) 9 of 11 resource pointers in `canvas_api_knowledge` lack per-resource surveys (only Pages + Rubrics done); write on-demand as new tools touch each resource.
  - **Stage 4 (`rubric_coverage_audit.py`) heuristic edges.** (a) `use_rubric_for_grading` is `❓ inferred` to be in the `include[]=rubric_settings` response — current tool treats missing-field as `None` (not flagged), which may underflag decorative rubrics; first real-course run will reveal whether to fall back to `/rubric_associations/:id`. (b) `submission_types == ['external_tool']` assumed to be NewQuiz/LTI — could be a regular LTI tool; refine via `external_tool_tag_attributes` if false-positives appear. (c) `non_submittable` may include legitimately graded items (e.g., participation graded via `['none']`); monitor and add a points-possible + submission-presence check if needed.
  - **Stage 5 (`rubric_quality_audit.py`) heuristic calibration** — partly validated against the sandbox fixture matrix 2026-05-22 (`sandbox_rubric_fixtures.py` in `CANVAS_SANDBOX_ID`). ~~**Highest priority deferred item**: Criterion 1 "unverified → flagged" misbehavior~~ **DONE 2026-05-21** — Criterion 1 three-state; `None` (no CLOs) → `criterion_unverified`, not a flag, no `validity_flag`; new `meets_criteria_unverified` verdict. ~~Criterion 3 binary test fires on every rubric lacking process-vocabulary~~ **DONE 2026-05-22** — sandbox showed C3 flagged ALL fixtures incl. the well-formed one (near-useless always-on signal); retightened to flag only when positive output-only evidence exists with no process counterbalance (the `weak` fixture still correctly flags; the well-formed/single-point/decorative fixtures no longer do). **`criterion_use_range` round-trip CONFIRMED 2026-05-22** — the range-based fixture's `points_and_weights` flag fired, proving the field comes back via `include[]=rubric` and C4 detects it (resolves the prior `❓ inferred`). **New sandbox finding: Canvas coerces an omitted/null `points_possible` to `0.0` via REST** (PUT `''` and `'null'` both yield `0.0`) — a true `points_possible=None` cannot be created through the API; it only arises via UI/import/blueprint paths (how ITM327's contract-graded course got them). The `None→missing_rubric` classifier fix stays unit-test-validated. Lower priority calibration items (still deferred — confirm before tuning): Criterion 1 token-overlap can fire spuriously on common words (tune stopword list / threshold post-run); Criterion 2 subjective-term regex is English-only and finite (extend after first run) AND **over-fires on bare hedge words** — sandbox 2026-05-22: "**Mostly** description" tripped the bare `mostly` term (a legitimate descriptor, not subjective); tighten `mostly`/`somewhat`/`partially` to require a following evaluative word, or drop the bare hedges (the explicit terms good/fair/poor/`minor errors` carry the real signal — confirm before changing); Criterion 3 binary test ("0 process AND ≥1 output → fail") may mis-classify legitimately-mixed rubrics; Criterion 4 `criterion_use_range` field unverified to be in `include[]=rubric` (`--probe` mode would dump one rubric's raw structure pre-run); Criterion 4 accountability detection depends on description keyword overlap; typology classifier never returns `developmental` (no heuristic); three-column single-point heuristic looks for specific labels that real Gonzalez-2017 rubrics may not use; verdict threshold (3+ flags → `needs_revision`) is arbitrary.
  - **Tool ergonomics.** (a) No unified report combining Stage 4 + Stage 5 — thin orchestrator `rubric_audit.py` would emit a combined markdown + JSON (~50 lines). (b) No assignment-description-vs-rubric gap surface in Stage 5 detailed mode — data is already fetched. (c) No persistent state / week-over-week diff (skip unless workflow demands it). (d) No mock-Canvas for end-to-end testing — unit tests cover classifier/detectors; skip integration fixtures unless flakiness warrants.
  - **Architectural watch items.** (a) The 17-row nav index in [External System Lessons](#external-system-lessons) duplicates the TOC of [`canvas_api_lessons_learned.md`](lib/agents/knowledge/canvas_api_lessons_learned.md) — drift risk; update both on every lesson edit, consider scripted sync if drift becomes a problem. (b) The strict two-file read obligation (`canvas_api_knowledge` + `canvas_api_lessons_learned`) is by design but creates workflow burden — monitor whether consuming agents actually read both. (c) CLO alignment heuristic in Stage 5 partially duplicates `course_quality_check.py --alignment` — extract into shared `lib/tools/clo_alignment.py` if Stage 5 evolves OR consolidate when one gains a feature the other should have. (d) Three v0.x knowledge files now stacked — at Stage 6, promote selectively to v1.0 based on what the real run actually exercised; leave others at v0.x with a dated reason. (e) L14 (lock-state-only sync reversion) is a single observation (incident W01, 2026-05-20) — if observed again, upgrade `blueprint_orphan_pages.py` operator warning from "advisory" to "blocker."
  - **Stage 6 prerequisites (not deferred — these are the entry path):** (1) Run `rubric_coverage_audit.py --json --report coverage.md` against a real Canvas course. (2) Run `rubric_quality_audit.py --json --report quality.md --detailed` against same. (3) Capture findings; calibrate Stage 5 heuristics only if signal-to-noise suggests it. (4) Wire exercised knowledge files into [`canvas_course_expert.json`](lib/agents/canvas_course_expert.json) `cross_references.knowledge_files[]`. (5) Promote exercised knowledge files to v1.0; bump `__toolbox_version__` to v0.21.0; add catalog entries to [`lib/agents/knowledge/README.md`](lib/agents/knowledge/README.md). (6) Tag and ship.

- **v0.27.0 just shipped** — **#36 `blueprint_presync_check.py`** (read-only PRE-sync lock-readiness preflight), the complement to `blueprint_exception_report.py` (post-sync). Predicts which pending blueprint changes will be **silently skipped** (unlocked + locally edited in a section) BEFORE a sync, and `--suggest-locks` emits the lock script to fix it first — collapsing edit→sync→discover→lock→resync into edit→preflight→sync-once. **Design grounded in a live empirical check** (relayed via the ITM327 agent on the #36 thread): `unsynced_changes` carries no `exceptions` pre-sync, so the tool infers local edits itself — **precise for pages** (reuses the #32 revision-provenance primitive: section hash ∉ blueprint revisions = local edit) and **honestly "can't pre-verify" for assignments/quizzes/discussions** (no `/revisions` trail; never false-confident — sets up a v2 snapshot baseline). Reuses #28's asset_type→restrict_item map. Validated read-only on the ITM327 blueprint: correctly flags S2's locally-edited `course-homepage`, passes "behind" pages. Benefits every online course (all get a blueprint). Closes #36.
- **v0.26.0 just shipped** — **PTC deep-dive new topics** (full-book read for genuinely-new topics, not gap-filling). Surfaced 3 course-auditable topics with public sources; built all 3, wired 2: **(#1 wired) `workload_audit.py` + `workload_calibration_knowledge.md`** — aggregate workload *distribution* audit (Carnegie credit-hour norm + due-date clustering; honest that reading *hours* aren't measurable from the API). Validated read-only (ITM327 uneven; sandbox/ds250 balanced). **(#2 wired) `structured_teaching_knowledge.md`** — reasoning enrichment (Sathy & Hogan "structure as an equity lever" + Walton & Cohen belonging); no tool, layered over existing structural findings; non-demographic. **(#3 ORPHANED) `content_representation_audit.py` + `content_representation_knowledge.md`** — surfaces named sources cited in course content for *human* representation review (does NOT infer demographics; evidence-based). Built + smoke-tested but **deliberately orphaned** (consumed only by its own tool; NOT wired to the agent, `course_audit`, or the user README) pending a real use case + an explicit appropriateness decision. #1/#2 wired into `canvas_course_expert` cross_references + `knowledge/README.md`; #1 also in the user README + tool catalog. All public-sourced — never the internal PTC manuscript.
- **v0.25.0 just shipped** — **`course_audit.py`** (read-only orchestrator: the capstone that composes all four audit legs into one health report — `HEALTHY`/`REVIEW`/`NEEDS_ATTENTION` + aggregated fixes), built as a tool-side application of the `make_orchestrator_agent` skill (specialists are sealed `--json` subprocesses, decoupled + referenced by path; `canvas_course_expert` is the agent-layer orchestrator). Validated on sandbox + real ITM327. **Plus the non-issue backlog batch:** (a) **PTC gap-audit** (pulled from the garage) — deep-read Preface/Ch3/Ch8 of the Eaton PTC text vs the pedagogy knowledge base; **confirmed the base is sound**, applied 3 small citable enrichments (expert-blind-spot + the Deslauriers 2019 "feeling of learning" gap → `cognitive_load_theory_knowledge`; group-work quality sub-check → `hattie_3phase_knowledge`); findings in gitignored `pre_knowledge/PTC/ptc_gap_audit_findings.md`. (b) **`syllabus_knowledge` promoted v0.1 → v1.0** (validated read-only on real ITM327 + the shared outcomes parser across m119/ds250/ds460). (c) **`rubric_recommender` Bloom verbs migrated** to the shared `bloom_verbs.py` (DRY). (d) "Beyond Doom and Gloom" AI post intentionally skipped (cluster complete).
- **v0.24.0 just shipped** — **`clo_quality_audit.py`** (3rd leg of the audit suite) + the **#30/#31/#32 agile fixes from real-course (ITM327/DS250/m119) testing**. (a) **#32** `blueprint_orphan_pages` Detector B: was mislabeling every drifted page a "reversion" (revisions LIST omits `body`; no lock gate) → now fetches per-revision bodies + gates on content-lock; **validated 0 false positives on the real ITM327 blueprint** (was 5). (b) **#30/#31** new shared `syllabus_outcomes.py` DOM-aware CLO parser fixes the broken syllabus-outcome extraction (was capturing the stem + a deadline line, missing all real CLOs) and consolidates the 3 outcome paths; `rubric_recommender` now hard-gates on CLO discovery (`--allow-generic` overrides). (c) **`clo_quality_audit.py`** scores discovered CLOs against the AoL rubric, conservatively calibrated against real data (only `not_measurable`/`double_barreled` are hard flags; relevance/recency are human review). New shared `bloom_verbs.py` (resolves the blooms_taxonomy residual). **All read-only audits validated across 5 real courses with no false positives** (read-only against live courses — no sandbox import needed), spanning m119, ds460, ds250 (+ its blueprint) and itm327 (+ its blueprint and both sections). **Closes #30, #31, #32.** #33 (blueprint_exception_report labeling) deferred to a cleanup batch.
- **v0.23.0 just shipped** — **`syllabus_audit.py`** (read-only syllabus completeness audit), the first tool from the BYUI Learning & Teaching harvest. Audits a course's `syllabus_body` against the **9 required sections** of the BYU-Idaho syllabus template + a first-class **AI-policy REQUIRED gate** (BYUI now mandates a generative-AI statement per `byui.edu/ai`; Stoplight / AI-Assessment-Scale framework detection is advisory). Same evidence-based stance as the rubric tools: verdict driven only by deterministic section + AI-policy detection; bloat / outcomes-stated / Learning-Model signals are advisory data, not verdict-drivers; keyword "not detected" = review, not proven-absent. **Sandbox-first validated** (16/16 logic checks + live `CANVAS_SANDBOX_ID` run: 5/9 on a real syllabus, exit codes + `--json` confirmed). Grounded in the gitignored `pre_knowledge/byui_learning_teaching/byui_syllabus_guidance.md` + `byui_ai_hub.md`. **Harvest provenance:** Tier A+B BYUI portal harvest complete (syllabus template, APA Top-20, AI cluster of 5 posts → `byui_ai_agency.md`, the public `byui.edu/ai` hub → `byui_ai_hub.md`, EdTech-2026 → L8 New-Quizzes prevalence note now Instructure-wide). PTC text (Eaton Vol 1) indexed + deep-read deferred (internal-use-only, gitignored). **Open follow-ups:** (a) no tracked `knowledge/syllabus_knowledge.md` yet — the checklist lives in the tool; an institution-neutral distillation could be promoted later; (b) `clo_quality_audit.py` still wants the gated AoL CLO rubric. **Note:** `v0.22.0` (rubric_recommender, Stage 7) shipped without a prose entry here — this is its catch-up.
- **v0.21.0 just shipped** — **Rubrics workstream + Canvas-API knowledge architecture**, validated against real Canvas (ITM327 production + `CANVAS_SANDBOX_ID` ground-truth fixtures). **`rubrics_knowledge.md/.json` promoted to v1.0** — 4-criterion backbone meta-rubric (Criteria Alignment=validity / Rating Levels=reliability / Process-Oriented / Points & Weights), 4 typologies with exemption rules, AAC&U VALUE + Walvoord PTA + BYUI anchors; **Criterion 1 (alignment=validity) is evidence-based — data + human-review signal, not a verdict-driver** (lexical matching can't make a validity judgment). Catalogued in `knowledge/README.md`; wired into `canvas_course_expert.json`. **Two audit tools (sandbox-validated):** [`rubric_coverage_audit.py`](lib/tools/rubric_coverage_audit.py) (Stage 4 — coverage classifier: `has_rubric`/`decorative_rubric`/`missing_rubric`/`lti_external_tool`/`non_submittable`/`non_gradable`) and [`rubric_quality_audit.py`](lib/tools/rubric_quality_audit.py) (Stage 5 — backbone scoring; verdict from C2/C3/C4 + `validity_review` + `alignment` recommendations). Both `--json`-capable. **New write tool** [`sandbox_rubric_fixtures.py`](lib/tools/sandbox_rubric_fixtures.py) (seeds the validation fixture matrix; proved the rubric CREATE flow). **New project rule:** sandbox-first testing (Working Style). **Two knowledge files still v0.x** (partially exercised — keep until more surface validated): [`canvas_api_knowledge.md/.json`](lib/agents/knowledge/canvas_api_knowledge.md) v0.1 (Canvas-docs-only surface) and [`canvas_api_lessons_learned.md/.json`](lib/agents/knowledge/canvas_api_lessons_learned.md) v0.1 (16-lesson empirical companion; the `CANVAS_BASE_URL`-scheme footgun ITM327 hit was fixed across 6 tools this cycle). Post-Stage-6 backlog (deferred calibration, C1 semantic limits, recommender tool) is in the Active Context backlog bullet above. **Next:** rubric recommender (generative — propose CLO-aligned, Bloom-targeted rubrics for assignments lacking them; hybrid scaffold-now/agent-enrich-later).

- **v0.20.0 just shipped** — **#29 Phase 1** new `lib/tools/blueprint_orphan_pages.py` (read-only): post-sync Page-level integrity audit catching two Canvas behaviors the migration log silently masks. Detector A: 5-point fingerprint for Canvas's `-N` slug orphan pattern (sync re-pushes a locked page into a section that previously deleted its copy → Canvas creates `slug-2`/`-N` with canonical content but doesn't update the unsuffixed slug the module item still points at; students see stale, canonical material exists but is unreachable). Detector B: silent body reversion — section page body has no provenance in blueprint's revision history (the strongest signal; plain drift stays with `validate_blueprint_sync.py`). Detector B's behavior, reproduced deterministically 2026-05-20 on the lock-state-only sync path, **contradicts Canvas's published docs** ("Changed content will always overwrite the existing content in the associated courses for all locked objects") — operator warning printed when it fires, advising against lock-state-only Blueprint UI syncs until Canvas's behavior is understood. Two new External System Lessons added. **Phase 2** (`--apply` cleanup via unlock/write/re-lock cycle) is **deferred** — risk of leaving items half-unlocked on mid-sequence failure; needs Phase 1 detection exercised against real courses first. With this, the ITM-327 chain post-sync hygiene is fully covered: `validate_blueprint_sync` (drift), `blueprint_exception_report` (skipped items + reasons), `blueprint_orphan_pages` (orphans + reversions). Verification limit (honest): no live course in this repo — static + argparse only.
- **v0.19.0** — **#27** startup safety guard (closes the last open issue in the ITM-327 trigger → amplification → observability chain alongside #26 and #28). New shared module `lib/tools/canvas_course_guard.py` (pure functions, sibling to `canvas_pages.py` / `__toolbox_version__.py`): GETs `?include[]=total_students` + `/blueprint_subscriptions` per target course; hard-stops writes (`sys.exit(2)`) when the target is enrolled (`total_students > 0`) or a Blueprint child (non-empty subscriptions), unless `--allow-enrolled` is passed; advisory only on read modes; guard's own API errors never block (degraded-mode warn). Wired into 4 tools: `canvas_sync` (write on `--push`/`--upload`, advisory on `--pull`/`--status`/`--init`/`--pull-files`; `--build` skipped — local-only), `course_mirror` (source + target on `--push`), `blueprint_sync` (source + target on `--push`), `course_quality_check` (advisory-only — read-only audit). New External System Lesson added. `module_settings_sync` deliberately not wired (per P-007 + scope decision; can follow). Verification limit (honest, this session's discipline): no live course in this repo — static + argparse only.
- **v0.18.0** — **#28** new `lib/tools/blueprint_exception_report.py` (read-only): post-Blueprint-sync exception report per associated section — reads the subscriber-side migration-details endpoint Canvas exposes, groups by `conflicting_changes` type, emits PASS / WARN / FAIL with remediation guidance (FAIL on `content`/`deleted` → lock + resync; WARN on `points`/`state`/`settings`; PASS on `due_dates`/`availability_dates`). `--suggest-locks` emits a ready-to-run lock+resync script; `--report` writes markdown; `--migration-id <id>` inspects a historical migration. Resolves the Canvas footgun where `workflow_state: completed` is reported even when sections silently skipped majority of items via exceptions (real ITM-327 S2 incident: 51/80 items skipped with `completed` state). Pairs with `validate_blueprint_sync.py` — that tool sees STATE-DIFF (*what is*); this tool sees SYNC-LOG (*what happened, why, fix*). New External System Lesson added for the underlying Canvas behavior. Verification limit: end-to-end requires a live Blueprint sync; static + argparse only here.
- **v0.17.0** — **#25 fully closed** (mapping: Part 1 vendored-tool drift → version stamp + `--version` + documented re-sync, delivered v0.16.0; Part 2 `module_settings_sync` de-hardcoding → policy layer `076d466` + surface args `82c4278`: `--target` / `--module-prefix` / `--rename-match`, rename-discovery now opt-in, `"performance review"` literal removed, ITM-327 reproduced via explicit flags; Part 3 Canvas clear-quirk → documented via #26). Also: new procedural knowledge `evidence_centered_design_knowledge` (`v0.1`/untested — its own knowledge-file version scale; promoted to `1.0` only after a real-course test; not yet catalogued or wired into agent `cross_references[]` per the `0.x` convention); `module_structure_diff.py` documented as a general read-only diagnostic + docstring de-misleadinged; keystone-uv project half (`.python-version` = `3.14`). Upstream this cycle: Make-AI-Agents #13/#14/#15 (make_AGENTS workflow block; make_agent_knowledge section-order contradiction + optional-section list).
- **v0.16.0** — versioning coherence + vendored-tool drift visibility: added `lib/tools/__toolbox_version__.py` as the single source of truth and a `--version` flag on the four primary sync tools (`canvas_sync`, `blueprint_sync`, `course_mirror`, `module_settings_sync`). Reconciled the version landscape (stale "v0.14.0 just shipped" marker, a divergent `v1.x` tag series, no constant). Folded in the then-unreleased **#26** idempotent Page upsert (`canvas_pages.py` shared module) and **#25 Part 2 policy layer** (`module_settings_sync --policy`).
- **v0.14.0** — agent retrofit series R3–R6: all 6 consuming agents migrated from template v3.1 → v3.6 behavioral-discipline contract. Each agent now declares `interaction_pattern`, a full `behavioral_discipline` object (applicable principles + no-override + override decisions + BD-QC checks), and `cross_references.knowledge_files[]` per the v3.6 contract. Patterns surfaced: `single_write_workflow` (canvas_course_expert, canvas_content_sync); `multi_step_batch` (canvas_schedule_auditor, canvas_semester_setup, canvas_blueprint_sync); `conversational` (ira_program_alignment, with documented P-005 `out_of_scope` override — the 5-phase workflow IS the small-steps decomposition). First non-LLM agent retrofit (canvas_blueprint_sync) introduced the `applies_to: "operator"` + `_qc_checks_na` pattern for deterministic scripts — captured upstream as [Make-AI-Agents#11](https://github.com/chaz-clark/Make-AI-Agents/issues/11). First conversational `.json` companion generated from scratch (ira_program_alignment had no prior JSON). Per-retrofit commits: R3 `7d5ade6`, R4.1 `a4923b1`, R4.2 `8f8123b`, R4.3 `6818e10`, R5 `f8916bb`, R6 `58de57e`.
- **v0.13.0** — knowledge-framework expansion: 2 new pairs (`assessments_knowledge`, `backwards_design_knowledge` — Yale Poorvu + Hardman + Wiggins/McTighe UbD) and 10 JSON companion retrofits for all pre-existing framework MDs (CLT, Hattie, Three Domains, Taxonomy Explorer, Experiential, Designer Thinking, Course Design Language, Toyota Gap, Outcomes Quality, Inverted Bloom's). All JSONs declare `read_at_runtime` per selective-load access pattern. Knowledge catalog ([lib/agents/knowledge/README.md](lib/agents/knowledge/README.md)) updated. Source: Genchi Genbutsu pass from Make-AI-Agents (handoff 2026-05-13).
- **v0.12.0** — `validate_blueprint_sync.py` (post-Blueprint-sync validation: section drift, Blueprint field drift, duplicate detection, locked-item prerequisite check; live API, read-only, exits non-zero on findings; #24). Also: `course_quality_check.py` Blueprint-aware duplicate detection — Blueprint-locked copy is canonical, routes to `manual_review` instead of auto-deleting (#23). Canvas sync field gaps closed: quiz dates via linked assignment endpoint, discussion `todo_date`, assignment `name` on push, `allowed_extensions`, `omit_from_final_grade`, quiz metadata fields (#21, #22).
- **v0.9.0** — `course_quality_check.py --validate-dates` (out-of-window, ordering sanity, duplicate due dates per group, label-vs-week/sprint drift; read-only, exits non-zero on findings; #20). Also: repo restructured into `lib/` / `scaffold/` / `examples/` for pull-safe boundaries (#19).
- **v0.6.0 / 0.7.0 / 0.8.0** — three independent opt-in audit/sync features:
  - `canvas_sync.py --pull-files` / `--find-file` / `--pull-file` (file-aware pulling, fuzzy search, pre-download confirmation thresholds; #16)
  - `course_quality_check.py --files` (orphan + broken-reference + duplicate audit, read-only; #17)
  - `course_quality_check.py --alignment` (Course Outcome → Module Outcome → Rubric Criterion chain audit, read-only; #18)
- **Open canvas_toolbox issues**: none. Issue tracker is empty — ready for empirical validation against real courses.
- **v0.5.0** — Course Design Language as the 8th knowledge framework, with the `byui_course_design/` template-set (11 HTML components + canonical rubric JSON)
- **v0.4.0 multi-course orchestration** in production — `lib/tools/sync_context.sh` invokes `canvas_sync.py` per context (master/blueprint/s1/s2/...). Validated against a real multi-section course setup.
- **Make-AI-Agents clone** at `Make-AI-Agents/` is gitignored. Populate locally with the `git clone` command in Existing Tooling when needed.
- **Roadmap (canvas_toolbox)**: convert `canvas_course_expert` to deployable `.agents/skills/canvas-audit/` (first deployable skill, parameterize for non-BYUI institutions); capture conversion as `lib/agents/deploy_agent.md`; convert `canvas_schedule_auditor` to validate the template; cite `toyota-way-agents` skill from AGENTS.md once it lands upstream and gets cloned in.
- **Upstream-tracked work** lives in [`Make-AI-Agents`](https://github.com/chaz-clark/Make-AI-Agents) (separate repo, separate issue tracker). Toyota Way × AI agents skill design + clone consumer hygiene live there.

Vision: another university clones this repo, opens it in any modern AI coding tool, and the canvas-audit capability is auto-discovered by their LLM — zero install friction beyond clone-and-open.

## [0.35.4] and earlier

See `git log` for the v0.35.x series — `grader_follow_share_url.py`,
`grader_fetch.py`, FERPA Step 0, and the canonical grading folder
layout. The v0.36 — v0.50 series above is the day-1 sprint that
took the grader pipeline from "in-flight" to "1.0 ready."

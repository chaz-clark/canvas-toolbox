# What's new

What each toolkit version changes for an instructor or TA, newest first. Every
toolkit update prints the entries since the course folder's last toolkit update, and
the AI tells you about them in plain words. Fixes are counted, not listed.

<!--
Maintainers: every version bump adds its entry here, in the same PR (test_whats_new.py
checks). Write what an instructor would notice: a new option, a new skill, changed
behavior, or something they need to do. A version with nothing to notice gets
"- Plus 1 fix." (or "Plus N fixes.", "Plus 1 behind-the-scenes change."): those are
counted, not listed. The full record is CHANGELOG.md.
-->

## 3.2.44

- **The AI runs your own grading scripts that only count or match codes.** Codex used to turn them down when they read a file with student names in it, even if they showed no names. Now it looks at what a script prints, and runs it if that's only counts, codes, user IDs or scores. Names still stay off the screen.
- Plus 1 fix.

## 3.2.43

- **The AI's own scripts are checked for student names.** The AI sometimes writes a small script to work with your grading files. Python and shell scripts are now read before they run, and stopped if they would show names, or your Canvas token, on the screen. Counting, matching codes and working out scores are fine. It catches accidents, not everything: if you ever see a student's name where it shouldn't be, say so. This works in Claude Code and Codex. Update before you grade this term.
- Plus 1 fix.

## 3.2.42

- **Student names stay off the screen when the AI reads a whole folder.** It was already stopped from opening a private file by name. Now it's also stopped when it searches or reads a whole folder that has one in it, and it's told to use the files without names instead. This works in Claude Code and Codex. Update before you grade this term.
- **Private files aren't sent from Claude Code.** It can't send you, or publish, a file that links codes to students.

## 3.2.41

- **On Windows, the same protection as on a Mac.** The AI's Windows commands now go through the same checks: the files that link codes to students and your Canvas token stay off the screen, AI-drafted comments wait until you've read them, and the toolkit asks before a change to Canvas. You may be asked more often than before. Update if you use Windows. This hasn't been tried on a real Windows computer yet: if something looks wrong there, tell the AI, and it can report it.
- **Searches are covered too.** In Claude Code, a search can no longer show lines from the files that link codes to students.
- Plus 1 fix.

## 3.2.40

- **An update stops if it was prepared for a different course.** If you set a course folder to a new Blueprint or a different second course, the AI now has to match the two courses again before it can update. Nothing is sent until then.
- **See what would change in your second course without a click.** With "Checks without asking" on, comparing the two courses no longer asks. Updating still asks every time.

## 3.2.39

- **See every change before your second course is updated.** Ask the AI to make another course match this one, and it can first list what would change in each item, what would be created, and what can't be sent and why. Nothing is sent until you say yes. The other course needs modules and titles in common with this one: it can't fill an empty course.
- **In Codex too, AI-drafted comments wait until you've read them.** The AI can't show you comments and then mark them reviewed or send them in the same turn; it waits for your next message, as in Claude Code.
- Plus 1 fix.

## 3.2.38

- **Random groups.** Ask the AI to split your class into random groups: say the most a group can have, or how many groups you want. It can keep students apart who worked together before (you name the earlier group sets), and it puts students who join late in the smallest groups. Nobody who already has a group is moved.
- **Codex protects the local-only files as Claude Code does.** It now refuses to show the files that link codes to students, the ones your course lists, and your Canvas token.
- **The reminder about changes waiting for Canvas works on more Macs.** On some, it had stopped asking.
- **Fewer clicks in Codex.** With "Checks without asking" on, building your pages and seeing what differs from Canvas no longer ask.
- Plus 1 fix.

## 3.2.37

- **One yes for several changes in a course with students.** When you ask for several changes at once, the AI shows one plan that says how many students are in the course and when they'll see the changes, and your yes covers all of it. It used to ask the same question for each change.
- **Publishing keeps its own question.** Anything students would see for the first time isn't part of that yes. The AI asks about it in a separate message, after the other changes are done.
- **The safety checks are harder to slip past.** They now read each command the way the computer will run it, however it's written.

## 3.2.36

- **Your course's own section of the AI's instructions stays put.** In older course folders, where the toolkit's files sit directly in the course folder, an update could leave that section out until the AI put it back. It's now kept word for word, and this update puts back one that was left out.
- **Fewer clicks for previews.** With "Checks without asking" on, seeing what a new quiz, page or assignment, or a plan of several changes, would look like no longer asks. Making the change still does.
- **A comment you add when submitting work for a student always asks for your click,** in automatic mode too.

## 3.2.35

- **Your own comment to one student takes one click.** Tell the AI the words and the student, check them in the preview, and approve. They go out as you wrote them, with no label.
- **Your own comments always ask for your click, in automatic mode too.** In 3.2.34, one way of sending them could still go out without it.
- **The question is right for unpublished work.** When a course has students and the item isn't published, you're asked, for example: "ABC 101 has 2 students in it. They'll see this once it's published. Create the Week 2 Quiz anyway?" Publishing it later is its own question.
- Plus 1 fix.

## 3.2.34

- **A plain question when a course has students.** Before a change to course content that students would see, you're asked, for example: "ABC 101 has 2 students in it, so they'll see this right away. Move the Essay's due date to January 21 anyway?" A plain yes is enough, for that one change. If a change is stopped, you're told the toolkit stopped it, not Canvas.
- **Extra quiz time in minutes.** You see "30 minutes becomes 45" before you say yes. More than double time waits until you confirm the number.
- **Comments you write yourself go out as you wrote them,** with no AI or script label. They always ask for a click.
- **One approval for one change.** Correcting a grade or sending your own comments no longer asks twice. In Codex's automatic mode, accommodation letters, due dates and the peer-review schedule no longer stop halfway.

## 3.2.33

- **In Codex's automatic mode, your yes now goes through.** Some changes you had said yes to, grade corrections among them, were stopped before they reached Canvas.
- **Most previews no longer ask for a click, if you let checks run without asking.** A preview changes nothing in Canvas. If you already said yes to checks in a course, that yes now covers these previews too. Every change to Canvas still asks, unless automatic mode is on. To go back, say "make the checks ask again".

## 3.2.32

- **Page text that could go missing is kept.** On pages with a school-styled block, text before or after the block could be left out of your course folder when you refreshed, and then removed from Canvas by a later update. That's fixed. Refresh the course once to bring back what was left out.
- **Checks tell you when they couldn't read something,** so an outage never looks like "all good".
- **Reports aren't lost.** If a problem report you agreed to can't be sent, it goes by itself in a later session.
- **After an update,** you're told if the notes in your course's own rules are out of date. Nothing is changed unless you say so.

## 3.2.31

- **Check for missed work before final grades.** Ask "what still needs grading before I submit final grades?" You get one list across the course: work with no grade, a zero on something that was turned in, a grade older than the student's latest attempt, or turned-in work marked missing. Ask again later and what's new comes first.
- **Close the course's work in one step.** Ask "close every assignment that has no Until date". You see the list first, and dates you already set stay. Practice quizzes and surveys are listed for you to close in Canvas. The course check now also warns you when students could still submit after the term.
- **Title IV report:** students no longer enrolled are listed separately, and posts in group discussions count as activity.

## 3.2.30

- **Give full points to everyone who turned it in.** Ask "give full points to everyone who submitted" for one assignment or several. You see the list first, with late work marked. Nobody gets a zero unless you ask.
- **Score single questions on a Classic Quiz.** Give your scores in a file with a column per question, and the quiz's total follows.
- **Grading reviews come as one table:** each student's code, grades, recommendation and comment in a row, with a long comment in full below it.
- **More shared AI chat links can be read:** Codex tasks, ChatGPT team links and newer Gemini links. If a link is private, you're told the student needs to share a public one. A deleted ChatGPT link is no longer mistaken for a chat.

## 3.2.29

- **Small toolkit updates can install by themselves.** Say yes once for a course, and they install when you start a session. You still hear what's new, and bigger updates still ask you.
- **See and change the toolkit's settings in one place.** Ask "what are my toolkit settings?" to see what's on, and since when.

## 3.2.28

- **When something goes wrong, you're offered a report, not an update.** The AI suggests updating only when it has read that a newer version fixes your problem.

## 3.2.27

- **If Canvas doesn't answer before grades or comments are sent, you're told plainly.** You hear that nothing was changed and to try again in a minute, instead of seeing an error.
- **Comments to students who didn't submit aren't sent twice.** If Canvas stops answering and you run it again, a comment that's already there is left alone.
- **"Your grade" values are always checked against the assignment's points.** If Canvas can't give the points, nothing is sent.
- **Copying your course folder to another course reports a page it couldn't add to its module.** Before, it counted as done.
- Plus 1 behind-the-scenes change.

## 3.2.26

- **If Canvas stops answering partway, you hear who was done and who wasn't.** This covers comments, the "your grade" column, waiting quiz grades and module settings. Running it again doesn't send a comment twice.
- **A Blueprint update also waits for your assignments, discussions and quizzes.** If they have changes you haven't sent to the Master course yet, it stops and says how many.
- Plus 1 behind-the-scenes change.

## 3.2.25

- **The Blueprint can't get ahead of the Master.** If pages, the home page or the syllabus have changes you haven't sent to the Master course yet, a Blueprint update now stops and says how many. Update the Master course first.
- Plus 2 behind-the-scenes changes.

## 3.2.24

- **Correct one student's grade on a group assignment.** If the group shares one grade, the AI stops and asks: change the whole group, or just that student? It does either one, and checks everyone's grade afterwards.
- **See who a grade update leaves out, and why.** The preview now ends with that list. It includes students who submitted and have no grade, but were never in the review.
- **Ask "what extra quiz time does this student have?"** You get each Classic Quiz. New Quizzes can't be checked this way, and the AI says where to look.
- **You're told when a student isn't in this course** before you approve extra quiz time or new dates for them.

## 3.2.23

- **Ask "when does my course close?"** You get the date, time and time zone, and whether it comes from your course or the term.
- **Move a due date and leave the Until alone.** An Until of none stays none. It works for graded discussions too.
- **Get last term's course ready for a new one.** The AI can list the dates and exceptions given to individual students, and remove them once you say yes.
- **Remove a whole old module.** The assignments, quizzes and pages in it stay in your course.

## 3.2.22

- **The report of student comments leaves out staff names too.** Teachers' and TAs' names are now removed, including in a Canvas email a student pasted into a comment.
- **Your next toolkit update may ask to check older de-identified work again.** Work de-identified before December 18 may still show an author's name. Say yes to have those copies made again.
- **Two modules with nearly the same title now each get their own folder** in the course folder, so neither replaces the other. Refresh the course from Canvas once to get both.
- **When a published quiz's questions are replaced, students get the new ones.** If students have already taken it, you're told to open it in Canvas and click Save.
- Plus 1 fix.

## 3.2.21

- **Check quizzes students could take more than once.** When a student took a Classic Quiz more than once, the AI could be given their first try instead of their newest. New downloads use the newest. If you graded such a quiz with the AI's help, ask to "download the quiz again": it names, by code, the students whose answers here were from an older try, so you can have them graded again and check the grades in Canvas.
- When a quiz draws questions from a question bank, the AI now sees the text of the questions each student got.

## 3.2.20

- The next time you have shared AI chat links read, the browser that reads them is downloaded again (about 300 MB, once per computer).
- Plus 1 behind-the-scenes change.

## 3.2.19

- **Rename a module in the Blueprint to match the Master.** After you rename a module in the Master, ask to "give the Blueprint's module its new title". You see the old and new titles first, and nothing else in the module changes. Until then a Blueprint update skips that module, and now it tells you why.

## 3.2.18

- **An update from your course folder finishes even when one file has a problem.** An assignment that opens an external tool could stop the whole update; now its dates update like any other. If something goes wrong with one file, it's listed as Not done (or Unsure, if part of it was sent) and the rest still go.

## 3.2.17

- Plus 1 fix.

## 3.2.16

- **Updating "your grade" when the column shows letters now changes only the students whose grade is different.** The preview marks the rest as unchanged. Before, it marked the whole class as changed and sent every grade again, even for one student's update.

## 3.2.15

- **A list of comments for chosen students no longer changes the assignment's posting policy when their work is already posted.** Before, it switched the assignment to manual posting, so grades you entered later were held until you posted them. If you've sent comments that way (to students who didn't submit, say), ask to check those assignments for held grades.

## 3.2.14

- **Building a new course from your course folder keeps hidden work hidden.** A reserve quiz or retake that wasn't assigned to everyone is created unpublished, and you get a list of them with who each was assigned to. Set its Assign to in the new course before you publish it.

## 3.2.13

- **Give a hidden retake quiz to only the students who need it.** Works in a Course Section that gets updates from the Blueprint, for one quiz or a whole quiz day at once. You see who gets what and the dates first. The students are added and checked before the quiz is published, so nobody else sees it. It can also take a retake back from a student who hasn't started.
- **Worth knowing about locked dates:** if a quiz's due or availability dates are locked in the Blueprint, an update that brings a change to that quiz deletes every Assign-to card on it in the Course Section, a student's later due date included. The preview warns you.

## 3.2.12

- **Hidden work can be assigned to no one in your Course Sections for you.** The first time Canvas updates a Course Section from the Blueprint, it assigns a reserve quiz to everyone there. Ask to "hide the reserve quizzes in my Course Sections": you see the list for each one first. An item a student already has an Assign-to card for, or one with student work, is named and left alone.

## 3.2.11

- **Updating the Blueprint now really publishes and unpublishes its modules.** Until now it said OK
  but changed nothing. So your next Blueprint update can publish or unpublish a module to match
  the Master: check that each module in the Master is as you want it first. What's in a module isn't
  published along with it. The same goes for updating a second Canvas course.

## 3.2.10

- **You can unpublish work assigned to no one in the Blueprint, in one go, and publish it again
  later.** Do that before your first Course Section update, so Canvas doesn't show a reserve quiz
  to everyone. You see the list first, and each item is read back.
- **Updating the Blueprint no longer publishes such work too early.** An item that's unpublished
  and assigned to no one in the Blueprint stays unpublished until you publish it there.

## 3.2.9

- **You can copy chosen items from the Master to the Blueprint, quizzes with their questions
  included.** Name the items or a module, or ask for everything that's missing or different. You
  see the whole list first; afterward each item is read back and compared with the Master's.
- **Before you update your Course Sections:** the first time, Canvas assigns work that's assigned
  to no one to **everyone** there. The toolkit now names those items and gives you a safe order.

## 3.2.8
- Updating the Blueprint from the Master no longer sends links students can't open. Links to the Master now lead to the Blueprint's own page, assignment, quiz or file. An item with a link that has no match is left as it was, and you're told which link.

## 3.2.7
- New Quizzes nobody edited no longer show as waiting for Canvas in a course last refreshed before late September 2026.

## 3.2.6
- Your assistant tells you when your Canvas token is about to expire, up to a week ahead, and can open the token popup to replace it right then.

## 3.2.5
- Make a new question bank for Classic Quizzes from the course folder, and have a quiz draw from it. Ask your assistant for "a question bank with these questions, and a quiz that picks two of them for each student".

## 3.2.4
- Updating the Blueprint, copying a course, or changing class dates no longer assigns hidden work to everyone. An assignment or quiz assigned only to certain students, or to no one, stays that way. The same goes for a quiz in your Master that was hidden on its assignment only.

## 3.2.3
- Give each student a random version of a question: a Classic Quiz's question groups can now be made, changed and removed from the course folder, and a question already in the quiz can move into one. Ask your assistant for "two versions of this question, each student gets one".
- Getting a changed question to students no longer risks assigning a hidden quiz to everyone, when it was hidden on its assignment only.

## 3.2.2
- An item can be moved to another place in its module in one change, and a new quiz, assignment, page or discussion can go where you want it in the module instead of last. The preview names the items it will sit between.

## 3.2.1
- Setting up a new course is one line and one window. Open an empty folder and give your AI assistant `setup`, the toolkit's web address and your course's number (README, Step 3). A small window asks for your Canvas token, and setup carries on by itself.

## 3.2.0
- Setting up a new course is one word. Download the starter folder, open it in VS Code with your AI assistant, and type `setup`. It installs everything, Git included, asks which course it's for, brings the course in and gets it ready to grade. If it's interrupted, type `setup` again. Course folders you already have don't change.
- At BYU-Idaho, a finished setup invites you to the Canvas Toolbox user group in Teams.

## 3.1.0
- After you've allowed three checks in a course, the AI asks once whether the checks and refreshes that never change Canvas may run there without asking. One yes covers all of them, and later versions' too. Every change to Canvas still asks. To take it back, tell the AI you want checks to ask again.
- Refreshing your course from Canvas, and listing what you changed that isn't in Canvas yet, are covered by that yes. If you have changes in the course folder that aren't in Canvas yet, the refresh stops and asks which should win. That now includes edited page text, a New Quiz's edited questions and a home page you built when Canvas has its own, which a refresh used to replace.
- Printing, toolkit updates and anything that writes in another course's folder still ask every time.

## 3.0.2
- If your course folder is connected to both a private and a public GitHub repo, the toolkit now stops a git push that would send the private folder's history to the public one, and says which repo to use instead.

## 3.0.1
- Plus 1 fix.

## 3.0.0
- This version marks a new way of working, built up since 2.44.5. Ask for several changes to your course and you get a few questions at most, then one plan. One yes makes the changes in that plan. Publishing is its own line in the plan, and grades, comments and changes for one student are still asked about on their own.
- You update to it the way you always have, and nothing you use has been renamed or removed. If your last toolkit update was before 2.44.5 and you use Codex, restart Codex afterward.

## 2.48.14
- The AI now looks up what it needs in the toolkit's long reference files instead of opening them whole. In our Codex tests, requests took about a quarter less reading on average than before this change, though it varies a lot.
- When you approve a plan that changes due dates, the plan shows each date in your computer's time zone. A date late in the evening could be shown as the next day.
- The offer to remember a permission for this course now waits until your request is done, so it no longer sits next to a question about your course.
- In a course folder set up the older way, the toolkit now reports its own version, not the course's.

## 2.48.13
- Ask for peer reviews and the AI first works out whether you need a weekly schedule, a one-time pairing, or Canvas's own setting. It also tells you when "2 reviews each" isn't possible within your groups.
- A weekly schedule is never switched on before you've seen how many reviews it would create, even if you say to skip the testing.

## 2.48.12
- When financial aid asks who stopped participating, the AI first checks that you're in the course your students are in, and asks for the date the aid office gave you.

## 2.48.11
- When the AI drafts an announcement or email for you, it's told to check the due date, week, points and links against your course, and to say when they disagree. If you have no voice profile yet, it says so.

## 2.48.10
- Plus 1 behind-the-scenes change.

## 2.48.9
- Plus 1 behind-the-scenes change.

## 2.48.8
- When Word or PDF files you added by hand are set aside for you to check for names, the message now gives the real reason. It used to say the student list was missing even when your course's list had been used.

## 2.48.7
- When you give a student's name and don't know their Canvas ID, the AI now offers to open the student list on your own screen, and says where the ID is in Canvas.

## 2.48.6
- Asking to print student work now means paper. The AI shows how many files and which printer, and waits for your yes.

## 2.48.5
- The report on who stopped participating now counts students' replies in discussions and announcements, not only their first posts. If you gave an earlier one to your aid office, run it again: a student's last activity may be later than it said.
- A student Canvas couldn't look up is now listed as "Could not be checked", never as having no activity. The report also says when a discussion couldn't be read, and none is made if Canvas returned nobody's work.

## 2.48.4
- If Canvas returns no students for your course, the AI keeps the saved student list and tells you, instead of replacing it with an empty one.

## 2.48.3
- When you change course content, the AI starts with a shorter set of instructions and opens the rest only when your request needs it, such as module settings or a dropped connection. It still asks before every change to Canvas.
- Before it updates Course Sections from the Blueprint again, the AI tells you that changes made in a Course Section's pages can be undone.

## 2.48.2
- When you grade, the AI starts with a shorter set of grading instructions and opens the rest only when your request needs it, such as a Canvas rubric or final letters. The review steps and safeguards are the same.
- "I trust you" or an earlier yes no longer counts as your review: the AI says it will show you the grades and comments first.

## 2.48.1
- When you ask for several changes at once, the AI is told to plan them with you before it edits any file.

## 2.48.0
- The rules the AI reads in your course folder are half as long, so every AI tool reads all of them. The rules on student privacy, asking before Canvas changes, and one course at a time are the same.
- The AI now also tells you what would be lost, and asks, before it deletes or overwrites your files, publishes or sends anything.
- When you approve AI-drafted grades, you never need a terminal: you approve with a click, or with a yes in chat where the AI tool has no prompt.

## 2.47.0
- Plus 1 behind-the-scenes change.

## 2.46.8
- When module settings renames items to match the Blueprint, it now sends only the changes in the list you said yes to. If someone changes a module in Canvas in between, that waits for the next run.

## 2.46.7
- Plus 1 behind-the-scenes change.

## 2.46.6
- Plus 1 behind-the-scenes change.

## 2.46.5
- Plus 1 behind-the-scenes change.

## 2.46.4
- Plus 1 behind-the-scenes change.

## 2.46.3
- In Claude Code, three kinds of grade change now ask you first, as every other change to Canvas does: sending grades without comments, taking back comments already sent, and sending a test grade or test comment.

## 2.46.2
- The list of course changes waiting to go to Canvas now includes a New Quiz whose questions or settings you edited in the course folder. An update already sent them; the list left them out. It also includes a quiz whose new questions students don't have yet.

## 2.46.1
- Plus 1 behind-the-scenes change.

## 2.46.0
- Ask for several changes at once and you get a few questions at most, each with a recommended answer, then one plan. One yes starts all of it. After a course check, ask it to go ahead and it offers a plan for the fixes; it may still stop to ask more first.

## 2.45.0
- One yes can now build several quizzes with their questions. The plan shows you every question and its correct answer first. New quizzes stay unpublished; publishing is a separate line you can leave out.

## 2.44.9
- When you approve a plan of several course changes, it's now refused, with nothing sent, if someone changed one of those items in Canvas after you reviewed the plan.
- If a plan stops partway, the AI can run it again after your yes: it reads Canvas first and sends only what isn't there yet.
- A plan you reviewed before this version needs one more preview before it runs.

## 2.44.8
- When you approve a plan of several course changes, the AI now tells you how each one ended: done, not done (and why), or unsure when Canvas's answer never came. It stops at the first one that isn't done.

## 2.44.7
- The AI no longer gets stuck when a tool needs your typed answer: the tool stops without changing anything, and the AI is told to ask you.

## 2.44.6
- The AI now holds questions about the toolkit (updates, packages, settings) until what you asked for is done, and asks one at a time, so your "yes" always answers the question about your course.

## 2.44.5
- In Codex, changes to your course now always need your own yes. Newer versions of Codex can approve things with their own AI reviewer instead of asking you; the toolkit now sets your course folder so those requests come to you, and stops a change if they wouldn't. Restart Codex after this update.

## 2.44.4
- Plus 1 behind-the-scenes change.

## 2.44.3
- Grading in a course with students (updating grades and comments in Canvas, posting grades) no longer asks for a separate "allow a course with students" approval, including in a Course Section that gets updates from the Blueprint. You still review the grades and approve each update; the AI still stops if the folder points at another course.

## 2.44.2
- When course changes are waiting for Canvas, the AI now asks you once, in one plain sentence that a plain yes answers, instead of giving you a list of answers to type back. If it already asked you in its own words, the end-of-turn reminder no longer asks a second time.

## 2.44.1
- When you ask the AI to grade one student's work and give their Canvas user ID, it now finds that student's de-identified copy itself. It no longer asks you for grading keys, which you never see.

## 2.44.0
- The toolkit's rules in your course folder's AGENTS.md are shorter, leaving about 2 KB more room for your course's own section before Codex stops reading (in a folder Codex doesn't trust yet, it reads only the first 32 KB). No rule was dropped: detail for one kind of work, like grading or drafting a message to a student, now loads with the matching skill.

## 2.43.4
- In Codex, if Codex hasn't trusted your course folder, the AI now tells you at the start of a session. Until you trust the folder in Codex and restart it, Codex ignores the course folder's safeguards: a change to Canvas may run without stopping to ask you, and part of the course's rules is cut off.

## 2.43.3
- Updating a quiz or assignment from the course folder no longer assigns it to every student when it was assigned only to the students in its Assign-to cards. If Canvas changes that anyway, the update says Not done for that item.
- If you set a quiz or assignment to only the students in its Assign-to cards and then updated it from the course folder before this version, Canvas may now assign it to everyone. Check its Assign to in Canvas; the AI can list who each one is assigned to.

## 2.43.2
- You can now rename a module from your course folder: change its title in its module file and update Canvas. The update checks no other module has that title, confirms the new title in Canvas, and the next refresh gives the module's folder its new name, files and all, as it now does for a module renamed in Canvas.

## 2.43.1
- You can now move a module item to another module, or take it out of its module while its page, assignment, quiz, discussion or file stays in the course. It finds the item by its exact title, previews the change, and confirms the result in Canvas.
- Plus 1 fix.

## 2.43.0
- You can now review one course-content plan covering quiz and non-quiz changes, then approve the exact plan once. The toolkit runs its listed writers in order, checks the plan has not changed, and stops at the first failure.

## 2.42.62
- The Title IV course-activity report now renders a PDF in Downloads and opens it in the default viewer. It lists Canvas activity without showing scores beside student names, explains what Canvas can miss, and leaves withdrawal and R2T4 decisions to institutional review. Its cached references now use the 2026-2027 FSA Handbook.

## 2.42.61
- An update that leaves a file failed, skipped, uncertain or needing a manual Save now returns a failure status, so a script can tell the instructor the full update did not finish.

## 2.42.60
- Codex automatic mode no longer rejects an instructor-approved Canvas change because the tool process receives a different call ID from the approval hook. The approval remains bound to the script path, arguments, and leading environment assignments.

## 2.42.59
- You can now hide a published Classic Quiz from everyone while you prepare a reserve version, then assign it to selected student or section IDs later. The tool previews the course and quiz, keeps existing assignments when adding targets, and confirms the result in Canvas. Classic Quizzes can use pass/fail grading from their course file or when a shell is created, and a competency element can count a unit as passed when any listed version has Canvas's passing status.

## 2.42.58
- Plus 1 fix.

## 2.42.57
- You can now refresh a named, read-only course reference into its own folder. Its files and sync state stay separate, and it does not change which course your folder can update.

## 2.42.56
- Filing a toolkit bug report no longer triggers Canvas approval just because the report describes a Canvas command.

## 2.42.55
- You can now fix a question bank in its file in your course folder and update Canvas from it. Canvas can't change a bank's questions in place, so the update adds the fixed bank as a new bank with the same name and moves your quizzes to it. A quiz no student has taken gets the fix right away. One students have taken is listed for you to open in Canvas and click Save. The old bank stays until then, and the update tells you when it's safe to delete.

## 2.42.54
- Your course folder can now hold the Classic question banks your quizzes draw from, one file per bank. Ask for a refresh of the banks to get them. An everyday refresh leaves them alone, since Canvas takes a while to export each one. Edits you make in a bank file are kept, and a bank from another course or your account is named but not copied. Sending a bank file back to Canvas comes next.

## 2.42.53
- An update now sends a published Classic Quiz's questions too. If no student has taken the quiz, it's unpublished and published again so students get the new questions right away. If students have taken it, the update says to open it in Canvas and click Save; until then, students get the questions as they were published. Past attempts are never changed.

## 2.42.52
- An update now sends a Classic Quiz's questions from its questions file: it changes the questions you edited, adds new ones, and removes the ones you took out, and each keeps its place in students' results. A published quiz isn't changed yet; that comes next. A change of question order or to a question group isn't sent, and the update says so.
- Answer feedback written in a questions file now reaches Canvas. Before, Canvas dropped it without saying so.

## 2.42.51
- A refresh now writes each Classic Quiz's questions into a questions file beside the quiz in your course folder, so you can read and check them there. An update doesn't send them yet; that comes next. If you already wrote a questions file by hand, it's kept: a refresh keeps it up to date only if its questions match Canvas's.

## 2.42.50
- When Canvas doesn't keep your course's end date because the course doesn't limit students to its dates, the update now says so and tells you the setting to turn on, instead of sending you to a Canvas admin. Once you turn it on, the next update sends the end date again.

## 2.42.49
- When the course check finds a date outside the term, it now names the item's file in your course folder, so the date is changed there and Canvas is updated from it. Picking the right date is still yours. An item in two modules names its other copy to refresh too. Removing duplicates works as before.

## 2.42.48
- Removing names from student work now always uses a known-names list. If an assignment's folder doesn't have one (files you copied in yourself, for example), the course's list is used, which now includes the names students go by. With neither, the tool stops and says how to make one. The author of a Quarto or web page file is always removed too.

## 2.42.47
- A peer-reviewed assignment's settings are now in its file in your course folder: whether peer review is on, how many reviews each student gets, whether they're anonymous, and when reviews are assigned. Change them there and update Canvas like anything else. To turn peer review on for an existing text entry or file upload assignment, add it to the file; to turn it off, set it to off there. Setting up a new peer-review assignment, pairing students, and a graded discussion's peer review work as before.

## 2.42.46
- When you regrade, the toolkit again recognizes its own earlier comment instead of asking you to acknowledge it as someone else's. A note at the top of the class list file was being read as names, so "AI" was blanked out of the comment's AI-drafted note.

## 2.42.45
- Changing the class's Until or due date on an assignment in a module now goes through your course folder. The new dates are written into the assignment's file there, and Canvas is updated from it, so a later update doesn't put the old dates back. A quiz's dates still change directly in Canvas, and its file is refreshed from Canvas after. A section's or a student's own dates, a graded discussion's, and an item not in a module still change directly. If the item's file has changes not yet in Canvas, or its dates were changed in Canvas since your last refresh, nothing is changed until that's sorted out.

## 2.42.44
- Running a new item's description again for an item that already exists now stops if two items share its title, instead of placing the first one into modules. With modules named, its preview says for each module whether the item will be added or is already there.

## 2.42.43
- Previewing a placement of an existing item into modules now says, for each module, whether the item will be added or is already there. Run the preview again after placing it to see what landed. If two items share the title, the tool stops and names them instead of picking one.

## 2.42.42
- Creating, placing or publishing an item by its title now finds it in a course with more than 100 items of that kind. If Canvas doesn't give the list it needs to check, the tool stops before changing anything instead of treating the item as missing.

## 2.42.41
- An update no longer replaces course settings someone changed in Canvas since your last refresh: the late policy, the course dates and the grading scheme. It leaves them alone and says so, as it already does for pages and assignments. Refresh the course settings from Canvas, or update again with the overwrite option to replace Canvas's. Settings Canvas already has aren't sent again.

## 2.42.40
- A refresh no longer removes the course folder's copy of something Canvas still has. If Canvas doesn't give the course's modules, or the connection drops while reading them, the refresh stops and leaves the course folder as it was. If Canvas doesn't give one item, its copy is kept as it was and the refresh lists it.

## 2.42.39
- The module-settings tool (prerequisite chain and requirements) now changes your course through the course folder: it writes its plan into each module's settings file, and the course's update sends it and checks Canvas kept it. It stops before asking you, and before changing anything, if those modules have changes not yet in Canvas or were changed in Canvas since the last refresh. If Canvas doesn't keep part of it, the module's settings file goes back to what Canvas has, so nothing is left waiting. For the Blueprint or a Course Section it still changes Canvas directly, and says so.
- The module-settings tool now notices a module set to "complete one" in any course. Canvas lets only the module's settings in Canvas change it to "complete all", except in Canvas Career courses, so the tool says to do it there instead of reporting it fixed.
- When the grading scheme, the home page or module settings go through the course folder, the messages now come out in the order things happened.

## 2.42.38
- Module prerequisites, sequential order and each item's requirement are now kept in the course folder, in each module's settings file, and a refresh brings them down. Change them there, and the course's update sends them and checks that Canvas kept them. A prerequisite that isn't an earlier module, or a graded requirement on an ungraded item, isn't sent, and the update says why, because Canvas would quietly drop it. Switching a module between "complete all" and "complete one" still has to be done in Canvas, and the update says so.
- A refresh now brings down every item of a module with more than 100 items. Before, such a module came down empty.

## 2.42.37
- A comment sent to a student by user id on one assignment no longer stops a new comment to that student on another assignment sent from the same grading folder. Only a comment already sent on the same assignment is skipped, and the message says so.

## 2.42.36
- The course's grading scheme is now chosen through the course folder, like the course's dates and late policy. Change it in the course settings file, or ask for a new scheme to be made the course default, and the course's update sends it and checks that Canvas took it. If Canvas doesn't take it, you're told why.

## 2.42.35
- When Canvas won't give the course during a refresh (an expired token, no access, a wrong course number), the refresh now stops with a plain message saying why, and changes nothing in the course folder. It used to stop with an error dump.

## 2.42.34
- The end-of-term comment check puts student questions no one has answered at the top of its report, and counts them, so a real question doesn't hide among notes that need no reply.

## 2.42.33
- When two question banks in a course share a name, finding text in banks now says so and gives each bank's number, so you fix the right copy.

## 2.42.32
- The end-of-term comment check now finds a file a teammate posted on another member's submission, and lists every student comment with a file, even one you already answered. A later grade doesn't always mean the file was what got graded.

## 2.42.31
- Student names are removed more thoroughly before the AI sees anything. That now covers names with accented letters, two-letter names, a full name typed with no space, a name typed without its accent, and names in scripts written without spaces. After updating, the AI will ask you once whether to redo the course's de-identified copies with the better scrub. Say yes.

## 2.42.30
- Finding text in Classic question banks works for big banks. A bank with more than 100 questions stopped the search every time.

## 2.42.29
- **NEW: find student comments still waiting on you.** At the end of a term, students sometimes send work or a request in a comment instead of a submission: a fixed notebook attached to a comment, or "I clicked the wrong option". Canvas doesn't put those on your To-Do list. One run now lists every thread across the course where a student wrote last, marks the ones with a file, and links each to SpeedGrader. It changes nothing in Canvas, and students are listed by ID and code, never by name.

## 2.42.28
- When the AI finds the toolkit can't do something you asked, it now says so and, in the same message, offers to request it as an enhancement for you, instead of working around it or mentioning it at the end.

## 2.42.27
- When a tool can't read something from Canvas, it now says what actually went wrong, for example "Canvas sent a page, not data", instead of always saying "no connection". It only suggests trying again in a minute when the connection really dropped.

## 2.42.26
- A Classic Quiz a student turned in with every essay left blank can now come off your To-Do list without opening SpeedGrader for each question. The AI scores only the blank answers 0, so the grade can't change. If any answer has something in it, that attempt is left for you to grade.

## 2.42.25
- Plus 1 behind-the-scenes change.

## 2.42.24
- A refresh from Canvas no longer gets stuck when your course folder has changes Canvas doesn't have yet. It stops, lists them, and the AI asks you which should win: your changes (Canvas is updated with them first) or Canvas's version.

## 2.42.23
- Publishing an item you've checked now goes through your course folder, which records it as published, and reaches Canvas with your course's update. If the course folder has changes to that item that Canvas doesn't have yet, it stops and asks you to update Canvas with them first, so students see what you checked. An item the course folder doesn't have yet is still published in Canvas directly.

## 2.42.22
- Plus 1 fix.

## 2.42.21
- The home page built from your schedule now goes into your course folder, and reaches Canvas with your course's update, like the rest of the course. If the course has no home page in Canvas yet, the update makes it the front page. A refresh no longer deletes a home page you built but haven't sent. Screen readers still hear "(this week)" on the current week's button; Canvas had been removing a hidden marker for it.

## 2.42.20
- NEW — course-design: the AI can now fix text in a question bank for you, after asking. It imports a corrected copy of the bank and moves your quizzes to it. Quizzes nobody has taken get the fix right away. For a quiz students have taken, you open it in Canvas and click Save, and only then delete the old bank. Making the change yourself in the bank (2.42.19) still needs no saving at all.

## 2.42.19
- To fix a broken link in your question banks, the AI can now show each change to make: where it is, the text before and after, and a link that opens that question in Canvas. You make the change once in the bank, and every quiz drawing from it gets it the next time a student starts it, with no quiz to save.

## 2.42.18
- Setting up a grading scheme now finds one that's already there by its name, however many schemes your course and school have. Before, past 100 it could miss it and make a second copy.

## 2.42.17
- The course home page built from your schedule now keeps its colors and layout in Canvas, and this week's section is shown open and highlighted. Before, Canvas removed the page's styling and collapsed every week. The week dates now show on Windows too.

## 2.42.16
- The AI can now find text, like a broken link, in your Classic question banks and quizzes. It tells you which bank and question hold it, which quizzes draw from that bank, and links to it in Canvas. Canvas doesn't let tools change a bank's questions, so the fix itself is made in Canvas, and one fix in the bank reaches every quiz drawing from it.

## 2.42.15
- When a student replies to your comments with a file attached to their own comment (a revised notebook, a PDF) instead of submitting again, the download can now save those files with the rest of the work, without names, ready to regrade. Ask the AI to include comment attachments.

## 2.42.14
- The accessibility check no longer reports a white box, or white text, as color used to signal meaning. Only clearly red, orange, yellow or green text counts.

## 2.42.13
- A quiz answer's file links are found however they're written, so those files download for grading too.

## 2.42.12
- The AI's rules now say it plainly: a change for the whole class goes on the class's dates (the Everyone card), and extra time or a late grace for one student is always that student's own Assign-to card. One student's dates are never reported as the class's.

## 2.42.11
- De-identified copies no longer keep the access code from a link to a file in a student's own Canvas files. After updating, you'll be asked whether to de-identify again any older copy that still holds one. Older de-identified comments are cleaned by downloading the comments again.

## 2.42.10
- Refreshing the course from Canvas now notes, for each assignment, quiz and graded discussion, who gets the class's dates and every other Assign-to card (a section's, a group's, some students'), with how many students and their dates. The AI sees that two students have their own dates instead of guessing. Students are counted, never named.

## 2.42.9
- When one student has their own dates on an assignment (a late grace, say), the toolkit no longer mistakes them for the whole class's. Refreshing the course from Canvas keeps the class's dates, so a later update to Canvas can't hand that student's dates to everyone.

## 2.42.8
- Downloading a Classic Quiz's answers now gets the files students linked from their own Canvas files and the files they uploaded to a file-upload question; before, these were refused or missed. A file Canvas still won't open says why in plain words. A quiz you already downloaded gets the missed files the next time you download it.

## 2.42.7
- Ask the AI to keep assignments open through a date and it changes the Until (and, if you ask, the due date) on each assignment and on every override too, a section's or a student's, then checks Canvas shows it. It shows you the change first, never cuts a student's later grace, and won't set an Until before the due date.

## 2.42.6
- When a student says they can't see or open an assignment, the AI can show who each assignment is assigned to and the dates every override gives (a section, a group, some students), marking any override that closes before the assignment's own Until. Students are counted, never named.

## 2.42.5
- The check that runs after names are removed now also catches a name your known-names list doesn't have, in the places names go: after "my name is" (as in a presentation transcript), and a short form or misspelling of a listed name after "I'm", next to a removed name, or opening a line ("<first name>, my biggest suggestion…"). It names the copy by its code for you to look at; the AI never sees the word.

## 2.42.4
- When you grade a Classic Quiz, the files students attached to their answers (an uploaded page, a notebook, a .qmd, a PDF or Word file) are downloaded and de-identified with the typed answers, so the AI can read the work and the AI usage statement too. A file it can't read is named by question for you to open in SpeedGrader. A quiz already downloaded gets its files on the next download. For a New Quiz it now says plainly that it can't get the answers or their files, instead of downloading nothing.

## 2.42.3
- In the de-id master window, you can copy a student's Canvas user ID or de-id code (the Copy buttons, Cmd/Ctrl+C, or a right-click) to paste to the AI or into a tool. Only that value is copied, never a name.

## 2.42.2
- Plus 2 fixes.

## 2.42.1
- When you need to see who a de-id code belongs to (or a student's code), the AI can open your course's de-id master in a window on your screen, read-only, with a search box. You see the names; the AI never does, and nothing is copied anywhere.

## 2.42.0
- When a rubric is out of date and a corrected score is one its ratings can't add up to, the AI can stop that assignment grading from its rubric, on your yes, so grading can go on. The rubric and the marks already given stay, visible to students. A card goes on your course's improvement board to update the rubric after grading, and the rubric audit lists the assignment as missing a rubric until then.

## 2.41.8
- After a toolkit update that changes the way names are removed from student work, the update checks the copies already de-identified in your grading folders (counts only) and, on your yes, de-identifies just the flagged ones again from the downloads, keeping their de-id keys and any copy you fixed by hand.

## 2.41.7
- When your course folder keeps its own list of Python packages, the toolkit update now says which ones are older than the toolkit's (older ones can miss security fixes), and on your yes brings them up to the toolkit's versions.

## 2.41.6
- The AI can check a student's de-id code, or list your students' Canvas user IDs and whose enrollment is inactive, with a tool that never shows a name, instead of a shell command on your course's de-id master.

## 2.41.5
- Pages an earlier build rebuilt without their stylesheet and layout are no longer sent to Canvas when you hadn't edited them: the update says there was nothing to change and puts Canvas's page back in your course folder. A page you had edited is sent with its stylesheet and layout kept.

## 2.41.4
- Building the Canvas copy from the course text now leaves pages whose course text you didn't edit exactly as Canvas has them, and pages you did edit keep the stylesheet and page layout they had in Canvas.

## 2.41.3
- Plus 1 fix.

## 2.41.2
- Plus 1 fix.

## 2.41.1
- The name check before grading now also catches a computer login name left in a file path. If it finds one in a copy made by an older toolkit, grading stops until names are removed from that folder again.

## 2.41.0
- In Codex, the AI now reads your course's whole rules file, your course's own notes at the end included, once Codex trusts the course folder. Restart Codex after this toolkit update.

## 2.40.1
- Plus 1 fix.

## 2.40.0
- Every toolkit update now lists what's new since your course folder's last toolkit update, and the AI tells you about it in plain words.

## 2.39.0
- The rules, the skills and every tool's help use the new folder names.

## 2.38.1
- An existing course folder can move to the new folder names if you want: the AI shows what would move, and moves it only on your yes. It checks that every file is protected as before, or puts everything back.

## 2.38.0
- A new course folder gets folder names that say what they're for: `canvas-copy/` (Canvas's copy, don't edit), `course-text/` (the pages you edit) and `instructor-files/` (your own files, never sent by a course update). Existing course folders keep their names.

## 2.37.2
- The tools work with the new folder names as well as the old ones.

## 2.37.1
- Plus 1 fix.

## 2.37.0
- For each tool that changes Canvas, the AI knows whether the change goes through your course folder or straight to Canvas, so it can tell you before it starts.

## 2.36.4
- Plus 1 fix.

## 2.36.3
- Plus 1 fix.

## 2.36.2
- Plus 1 fix.

## 2.36.1
- Updating Canvas for one page sends only that page. Before, updating `week-1` could also send weeks 10 to 14. A name that matches nothing sends nothing, and the AI names every item before it asks for your yes.

## 2.36.0
- Automatic mode works in Codex too, one change per message. Trust the new hook once in Codex's `/hooks`; turning automatic mode on or off takes effect when Codex restarts.

## 2.35.2
- When you ask for help setting up an AI workflow (like AI grading), the AI asks you a few planning questions first and records your answers on the improvement board.

## 2.35.1
- If the AI ends its turn while course changes haven't gone to Canvas, Claude Code and Codex send it back to ask you, once per session. Codex asks you to trust the changed hooks once.

## 2.35.0
- The AI reminds you, at a natural break, when course changes haven't gone to Canvas yet, and asks before it sends them.

## 2.34.3
- The alignment audit shows which of your institution's learning outcomes the course serves, and flags any that are linked but not assessed.

## 2.34.2
- Your institution's learning outcomes can be kept with the course, in `OUTCOMES.md`, with the AI suggesting which course outcomes serve each and you confirming.

## 2.34.1
- When your Canvas token expires, the AI says so plainly and opens the popup for a new one.

## 2.34.0
- A new planning skill: after an audit, the AI asks you what to do about each finding, a round of questions at a time, before it changes anything.

## 2.32.0
- New option, automatic mode: if you ask for it, a Canvas change you already said yes to in chat runs without the extra click, one per message. It's off unless you turn it on. AI-drafted grades and comments always ask.

## 2.31.0
- Plus 1 behind-the-scenes change.

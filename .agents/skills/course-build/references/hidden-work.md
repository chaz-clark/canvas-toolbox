# Work assigned to no one, and the Course Sections

**Read this when** the Blueprint has work assigned to no one (a reserve quiz, a retake, a make-up
exam) and its Course Sections are about to be updated, or some students need one of those quizzes.

The first time Canvas updates a Course Section from the Blueprint, it assigns that work to
**everyone** there, though it's still assigned to no one in the Blueprint (L70). Unpublished work
arrives unpublished. So keep to this order:

1. **Unpublish it in the Blueprint:** `blueprint_publish.py --unpublish --assigned-to-no-one`, or
   `--title "<exact title>"` for chosen items (repeatable). Show the instructor the whole preview
   and get their yes, then run the line it prints. Report each item it reads back.
2. **The instructor updates the Course Sections** in Canvas.
3. **In every Course Section, assign those items to no one:** `blueprint_section_hide.py`. It covers
   the Course Sections in this folder's settings (`--section S1` for one). Show the instructor the
   whole preview, naming each Course Section, get their yes, then run the line it prints. Later
   updates keep the change. Go on only when it says to publish next: it names what it left (an item
   with an Assign-to card, one published there with student work, or a published New Quiz) and any Course Section that
   isn't in the settings. The instructor does those in Canvas, in the item's Assign To: remove
   "Everyone", and leave a card a student already has.
4. **Publish it in the Blueprint:** the same tool with `--publish`. It leaves out what isn't
   published in the Master either.
5. The instructor updates the Course Sections again.

- An item with student work, and the home page, can't be unpublished. The preview names them.
- Until step 4, updating the Blueprint from the course folder leaves these items unpublished and
  says so. An item assigned to **everyone** isn't kept back: the next update publishes it again if
  it's published in the Master. The preview warns about those.
- **A module assigned to some students** shows them everything in it, also work assigned to no one.
  Step 3 names those items.
- **A Course Section that isn't published yet** shows students nothing. If none of them is, the
  instructor can update them, do step 3, and publish them after that: steps 1, 4 and 5 aren't
  needed.
- **A Course Section added later** gets this work assigned to everyone too. Keep that Course Section
  unpublished until step 3 is done there. Don't unpublish the work in the Blueprint again for it:
  that reaches the other Course Sections, where a student may be using it.

## Give a retake to chosen students

After a quiz day, in a Course Section that gets updates from the Blueprint, for Classic Quizzes:

1. Get the students as Canvas user IDs. The instructor looks up who is who on their own screen.
2. Preview: `blueprint_section_assign.py --section S1 --title "<exact title>" --student-id <id>`
   (repeatable). For several quizzes, one `--file`: a CSV in the course folder with the columns
   `title` and `student_id`, a row for each student, and `available_from`, `due` and `until` if
   their dates aren't the quiz's own.
3. Show the instructor the whole preview, get their yes, and run the line it prints. It adds the
   students, reads that back, and only then publishes.

- The next Blueprint update keeps the retake published and with those students, also after the quiz
  is edited in the Blueprint. **Unless its due or availability dates are locked there:** then an
  update that brings an edit deletes every Assign-to card on it (L71). The preview says so. Give the
  instructor the choice: unlock those dates in the Blueprint, or run this again after each update.
- A quiz that's still assigned to everyone is refused: hide it first (step 3 above).
- **Take it back** from a student who hasn't started: the same line with `--remove`. The quiz stays
  published; without a card nobody sees it. Canvas can take up to 5 minutes to give or take away a
  quiz, so a student could still start it in that time.

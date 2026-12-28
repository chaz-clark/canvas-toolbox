---
name: voicing
description: Use whenever you draft ANY student-facing text — grading comments, feedback, the "your grade" note, an announcement, an email. Load and apply the instructor's established VOICING PROFILE (their feedback tone/voice) so every comment sounds like them, not like a fresh AI voice each time. Never invent a new voice when a profile exists. Load this together with the `grading` skill before writing feedback.
---

# Voicing

**Goal:** everything a student reads sounds like their instructor, the same from one assignment to
the next. It doesn't hide that AI helped: the AI-drafted note stays (`grading`).

Student-facing text should sound like the **instructor**, consistently — the same
warmth, directness, and phrasing across every assignment. The failure this prevents:
an agent invents a *new* voice each session (or per assignment), so a student gets
feedback that reads differently every time and doesn't match the instructor's.

## The one rule

**Before drafting any student-facing comment, load the course's voicing profile and
write in that voice. Never make up a new one when a profile exists.**

## Check what it says

A due date, a week, points, a link: check each against the course before it goes in a draft, and
say when the course disagrees ("Core Task 2 is due Saturday there"). When there's no voicing
profile, say so with the draft, and offer to set one up.

## How to name the student in it

**Given name plus last initial — never a full surname**, not in headers, not in
parentheticals, not in peer mentions. This is student-facing text (constitution →
FERPA discipline): the artifact IS the student-facing text, so a name belongs in it,
but the convention limits what accumulates in the repo and in transcripts. It is
exposure minimization, **not** de-identification — a first name plus an initial
usually resolves to one person in a small section, so it never makes a name safe to
place beside a score, a rubric criterion, or a standing. That line is unconditional.

Delivery details in a working file (what you need to locate and confirm
the right thread before delivering into it) are not student-facing text and may carry
full names. The test is necessity for navigation, not convenience: if removing it
wouldn't make the artifact harder to find, it isn't a delivery detail. The rule is in
the constitution's FERPA section; the detail:

- **What they may hold.** Typically the platform's printed name, the thread title and
  the timestamp. Where those don't uniquely identify a thread, a short excerpt of the
  post, or another participant's name where that is what disambiguates.
- **A peer's name is the sharpest case.** The naming convention above bans peer
  mentions in student-facing text, so admitting one here needs the strictest reading
  of the test: last resort, when name-plus-timestamp-plus-excerpt still doesn't
  disambiguate.
- **Where they live.** Under an already-gitignored path: a per-directory `.gitignore`
  containing `*`, written when the directory is created, as `build_deid_master.py`
  already does for `grading/`. Protection that ships with the directory survives edits
  to the root ignore file; a root rule is only as durable as the next person
  restructuring it. (A course folder restructuring its ignore file found a blanket
  grading-directory deny had been the only thing covering three other name-bearing
  paths, and a replacement line matched nothing because a trailing comment became part
  of the pattern. Both caught by checking, not by design.)

## Find the profile — two layers

A voice has two parts, and they live in two places:

| Layer | Location | Holds |
|---|---|---|
| **Instructor** | `~/.canvas/FEEDBACK_VOICE.md` | What stays true across every course the instructor teaches: core principles, dial settings, banned jargon and phrases, the "never recite scores" and poka-yoke rules |
| **Course** | `grading/FEEDBACK_VOICE.md` | Only what differs for this course: comment shapes per assignment type, template openers, letter grade names, course-specific rules and examples |

**Load both, instructor first, then the course.** Where they conflict the **course wins**
— it overrides, it doesn't silently merge. If only one exists, use it alone: a course
profile that stands by itself (the DS250 / ITM327 / DS460 style) is still valid, so a
fresh clone or a TA on another machine isn't left without a voice.

The instructor layer is the instructor's own file in their home directory — never
committed to a course folder, and not a credential (that is `~/.canvas/config`, which you
never read). Neither layer is student PII, so both are safe to read.

Fallbacks when `grading/FEEDBACK_VOICE.md` is absent, in order:
1. `grading/tasks/feedback_voice*.md` or `agents/knowledge/student_feedback_voice*.md`
   — older/alt spots some courses used before the convention settled
2. A location the course `AGENTS.md` names (some courses point to their own)

**Is the course file tracked?** `grading/` is often fully gitignored on purpose — the
`.gitignore` that `build_deid_master.py` writes there is `*`, which also hides
`FEEDBACK_VOICE.md`. Check with `git check-ignore grading/FEEDBACK_VOICE.md`. If it is
ignored, add the single line `!FEEDBACK_VOICE.md` to `grading/.gitignore` (new courses get
it automatically) and commit the file. Never loosen anything else in that file — every
other entry guards a name-bearing artifact.

Read the files fully before you write. A course profile should not restate the instructor
layer — if you see the same rule in both, drop it from the course file.

## The standard structure

Profiles follow a shared skeleton (see `FEEDBACK_VOICE.template.md` in this skill) —
so once you know it, you can read any course's profile fast:

- **Core principles** — how feedback should read (second person, specific, short, …)
- **Banned jargon (hard rule)** — words/phrases that read as "AI"; NEVER use them
- **Template openers — keep them** — intentional frames to preserve, not "improve"
- **Comment structure (by assignment type)** — the shape per KC / milestone / review /
  final-letter: what to lead with, order, length, how to deliver criticism
- **Before / after** — "too AI" vs in-voice pairs (the sharpest signal)
- **Hard rules / poka-yokes** — non-negotiables (e.g. never blame a student for the
  course's own inconsistency)

Apply **all** of it. When the profile and a rubric conflict, the rubric governs *what*
you say; the profile governs *how* you say it.

## If there is no profile yet

Do **not** silently invent one. Instead:
1. Copy `FEEDBACK_VOICE.template.md` (in this skill) as the structure.
2. Fill it from the instructor — ask about tone, openers/closers, jargon they hate,
   how blunt to be — **and** from their existing edited comments if any are available.
   To gather those, see *Voice samples from earlier Course Sections* below.
3. Save it to **`grading/FEEDBACK_VOICE.md`** so every future comment reuses it — that's
   the whole point. Confirm the save with the instructor.

## Voice samples from earlier Course Sections

`lib/tools/grader_voice_samples.py` gathers the instructor's own past comments, names
removed, from Course Sections of this course they taught (current or concluded).
Read-only in Canvas.

1. `--find` lists the instructor's Course Sections with this course's code (id,
   current or concluded, term).
   Tell the instructor in plain words which you found; read nothing yet.
2. They choose, at most 3. Then `--course-ids <id,id>` reads only their own comments
   there (a course with another course code, or a Master, Blueprint or sandbox course,
   is not read), leaves out every comment with a disclosure tag, removes every name (theirs
   too), and saves `grading/voice_samples.json`: comment text grouped by course id,
   then assignment. No student codes, scores or dates. If a name survives, nothing
   is saved.
3. Read that file and draft from it. A pattern seen in **more than one** course is
   proposed for the instructor layer; one tied to this course's level or assignments
   goes to the course layer. Show the instructor each layer's additions and write
   each only once they agree.

An AI draft pasted by hand, or sent before disclosure tags existed, has no tag and
can't be spotted; courses taught before AI drafting began give the cleanest samples.
Over-removal is expected: a student named "Will" also removes the word "will".

## Promoting shared rules to the instructor layer

When an instructor has a profile and **no** `~/.canvas/FEEDBACK_VOICE.md` — or has two
or more course profiles repeating the same rules — offer to promote:

1. Copy `INSTRUCTOR_VOICE.template.md` to `~/.canvas/FEEDBACK_VOICE.md`.
2. Move into it the sections that read the same in every course (core principles, dial
   settings, banned jargon/phrases, universal hard rules). Show the instructor what
   moves; do it for them — don't hand them a dotfile to edit.
3. Delete those lines from the course file, leaving only what is course-specific.

Never promote a rule that names a course, letter grade, assignment type, or tool.

## Learn from edits

The voice is learned, not written once. After the instructor edits drafted comments and
the edits are synced back (the roundtrip in `grader_voice_knowledge.md` §4), do step 4
yourself — don't leave it for someone to remember:

1. Compare the drafts to the instructor's edited text and extract **patterns**: words they
   cut, phrasings they shortened, structure they always changed, a dial that moved.
2. Decide the layer for each:
   - Only makes sense for this course (a letter-grade frame, an opener, an assignment shape) →
     `grading/FEEDBACK_VOICE.md`.
   - Would hold in any course (a banned word, a tone shift) → `~/.canvas/FEEDBACK_VOICE.md`.
   - Unsure → the course file; when the same pattern shows up in a second course's
     edits, promote it (see above).
3. **Show the instructor each proposed addition and write it only once they agree.** The
   voice shapes what students read, so nothing is recorded silently.

Record the **pattern, never the evidence.** A voice file is committed or kept in a home
directory, so no student name, user_id, score or quoted student text goes into it — write
"cut 'leverage'", not the comment it came from. Learned voice belongs in the voice files,
not in the course `AGENTS.md` learning section, where it would be stranded in prose and
never reach the next comment.

## Where this plugs in

- **Grading feedback** (`grader_push` comments, `grader_letter_comments` End-Letter
  notes): draft in the profile's voice, then the usual review gate (HG-5) and update of grades in Canvas.
- The profile shapes *voice only* — it never changes a grade, a rubric score, or the
  HG-5 gate. Load the `grading` skill for those.

<!-- canvas-toolbox:tools (generated from agent-packages/*/manifest.yaml by package_catalog.py: edit the manifests, not this table) -->
## Tools for this kind of work

What each tool does for the course, how it changes Canvas (from the course folder, directly, or in another course), and whether it asks the instructor first every time (a tool that changes Canvas asks before each change).

| Tool | What it does | How it changes Canvas | Asks first, every time |
|---|---|---|---|
| `grader_voice_samples.py` | Collects the instructor's own past feedback comments, names removed, for drafting a voicing profile. | doesn't | no |
<!-- /canvas-toolbox:tools -->

<!-- GENERATED by lib/tools/generate_adapters.py from skills/voicing/SKILL.md — do not edit this copy directly; edit the canonical file and regenerate. schema_version: 1 -->

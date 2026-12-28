# Grading a course that isn't on Canvas

**Read this when** the course runs on another system and the work comes as local files.

## Grading a course with no Canvas API (#339 Phase A)

Some courses run on another LMS entirely (Brightspace/D2L) with no API and no
export — inputs are local-only: the instructor's notes/posts as files, and a
roster CSV. The Canvas de-id/re-id pipeline in the grading skill doesn't apply (there's no
fetch step to hook a rename into), but the re-identify half does, adapted:

- **Declare the course's own local-only files first.** `.claude/local_only.txt`
  is not Canvas-specific — it's a per-course extension point (#278). A
  non-Canvas course has different name-bearing files than a Canvas one
  (a roster CSV, a mixed discussion export, per-student submission `.txt`
  files) and MUST list them there before any of this applies. An installed
  hook covering none of your files is worse than no hook.
- **The roster CSV is the map, read only by `local_feedback_join.py`.** Work
  from codes: the roster's own id column (a D2L Classlist export's
  `OrgDefinedId`, not a name) plays the same role Canvas's `user_id` does
  elsewhere in this skill — draft results keyed by that code, never a name.
- **`local_feedback_join.py`** joins names back in at output time: first name
  only by default, "First L." only for students who actually share a first
  name (computed against the whole roster, so a student's display name is
  stable run to run). Its own console output, preview and `--apply` alike,
  never prints a name; the joined text exists only in the file `--output`
  writes, for the instructor to open themselves.
- **Splitting the source files is not yet built** (Phase B, #339) — a mixed
  discussion export with per-student separators, or renaming already-
  per-student submission files to codes, still needs to happen by hand or
  by a not-yet-built tool. `local_feedback_join.py` only covers the
  re-identify side once you already have code-keyed results.
- **Why `grade_guardian` doesn't need new awareness for this:** its Canvas-
  write bypass detector requires BOTH an HTTP write verb (`requests.post`,
  `.put(`, etc.) AND Canvas-specific submission/grade-endpoint context
  (`posted_grade`, `/assignments/.../submissions`). A purely local script —
  reads a roster CSV, writes a local file, makes no network calls — never
  matches either, so it's never mistaken for a hand-written Canvas bypass.
  The roster/notes files are still protected, generically, by the ordinary
  local-only path-read block once declared above.

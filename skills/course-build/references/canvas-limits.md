# Canvas limits that surprise people

**Read this when** a request touches quiz points, a New Quiz or external tool, the late policy, or Course Sections updated from the Blueprint again.

- **`late_policy` PATCH is admin-only** — 403 for teacher tokens (L4).
- **Classic quizzes have two IDs** (`quiz_id` + `assignment_id`); `points_possible`
  reads 0 until questions are sent (L5, L6). A quiz's `grading_type` is stored on
  its linked Assignment: shell creation sets it there, and quiz updates in the course
  folder carry it through `assignment_id`.
- **NewQuiz / ExternalTool items use a separate REST surface** (L8) — the toolkit
  pulls `.newquiz.json` sidecars and `--update` writes their settings and question
  items back (on by default; `CANVAS_SYNC_ALLOW_NEWQUIZ_WRITE=false` opts out,
  deletions need `CANVAS_SYNC_ALLOW_NEWQUIZ_DELETE=true`). Stimulus/Bank/BankEntry
  items are read-only.
- **Updating Course Sections from the Blueprint again can spawn `-N` slug orphan Pages
  and silently revert a Course Section's page bodies** (L13, L14) — `blueprint_orphan_pages.py` detects both.
- **Page title collisions auto-suffix** `-2`/`-4` (L15).

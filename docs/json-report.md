# JSON report

For anyone writing a program that reads what the toolkit did. With `--json`, a tool prints
one JSON object on stdout and nothing else; its usual messages go to stderr, unchanged.
Exit codes, reviews and approvals are the same with or without it.

Read this instead of the messages: their wording can change, and this format won't without
a new `version`. New codes and fields can be added, so ignore ones you don't know.

| Tool | Since |
|---|---|
| `canvas_change_plan.py` | 2.44.8 (its own kinds: `plan_preview`, `plan_result`, `plan_refused`) |
| `grader_push.py` | 2.46.1 |
| `canvas_sync.py` with `--update` or `--status` | 2.46.2 |
| `module_settings_sync.py` | 2.46.4 |
| `peer_review_assign.py` | 2.46.5 |
| `rubric_clone_without_criterion.py` | 2.46.6 |
| `canvas_shell_create.py` | 2.46.7 |
| `grader_correct.py` | 3.2.24 |

## Fields

- `version`: 1.
- `kind`:
  - `change_preview`: nothing was sent; this is what would be.
  - `change_result`: the run got past its checks; each change has a result.
  - `change_refused`: the run stopped before sending anything; `reason` says why.
- `tool`, and what it was about: `course_id`, `assignment_id`.
- `changes`: one for each change, in order.
  - `id`: stays the same between a preview and its result.
  - `action`, `before` and `expected`: what changes. `null` when there is no value or it isn't repeated here.
  - `ready` (preview and refusal): whether it would be sent.
  - `result` (result only): `done`, `not_done` or `unsure`. Unsure means look in Canvas before sending it again.
  - `reason`: `null`, or a `code` for programs and a `message` in plain words.
  - `warnings`: things to know about a change that is still sent, in the same form.
- `notices`: things to know about the whole run, in the same form.

If the run stops on a problem it didn't expect, such as a file that can't be read, the notice
`stopped_early` is there: changes it hadn't reached may not be listed.

If the options themselves are wrong, the tool prints its usual usage message and no JSON.

## Updating grades and comments (`grader_push.py`)

- `id` is the row's de-id key. With `--roster-csv` it is `roster-` and the
  Canvas user ID; when taking a comment back, the key, a slash and the comment's ID; for a
  test grade, `test-user`. A second row for the same student ends in `-2`.
- There is never a name or the text of a comment. `expected` is `null` when what
  was typed isn't a number, a letter, or a pass or fail.
- `done` with the reason `grade_held` means the comment was sent and the grade wasn't.
- When a group shares one grade, only the member it was graded on is listed, with the notice
  `group_members`: Canvas gives the grade and comment to the others too.
- `left_out` (3.2.24) lists every row or student that won't be sent: `id` and `reason`. It's there
  only when something is left out. A group member who gets the shared grade has the reason
  `group_member`, or `group_not_sent` when no grade is going to the group at all. A student who submitted, has no grade and isn't in the
  review sheet has `no_row`, and an `id` of `user_id ` and the Canvas user ID.
- Look for the notice `grades_hidden`: the grades are in Canvas, but students can't see them yet.

## Correcting grades (`grader_correct.py`)

- `id` is `user-` and the Canvas user ID. `group-setting` is the switch between one grade per
  group and one per student.
- The refusal `group_shared_grade`: each group shares one grade, so the correction would reach
  members who aren't in the file. `groups` lists each group's `group_id` and the `user_ids` it
  would reach. Only the students in the file are in `changes`, with the warning
  `group_shared_grade`; with `--whole-group`, every member it reaches is.
- A student Canvas already has right is listed with the reason `unchanged`.
- Look for the notices `grades_individually_now` and `other_grades_changed`.

## Updating Canvas from the course folder (`canvas_sync.py`)

- `id` is the file's path in the course folder. A module's title is a change of its own, with
  ` (title)` after the path. `before` and `expected` are always `null`.
- With `--status` the kind is `change_preview`. Canvas isn't read for it (the notice
  `canvas_not_read`), so an item can be `ready` here and still end `changed_in_canvas`.
- With `--update`, only changed items are listed. An empty list means there was nothing to send,
  unless the notice `stopped_early` is there.
- The notice `newquiz_edits_unknown`: some New Quizzes were last refreshed by an older version, so an
  edit to their questions or settings here isn't listed. Refresh the course first.
- `partly_landed` and `connection_dropped` are `unsure`: look in Canvas first.
- Look for `needs_save`, as a reason or a warning (students get the new questions once the quiz is saved in Canvas) and
  the notice `quiz_unpublished`.

## Module settings (`module_settings_sync.py`)

- `id` is made of Canvas's own IDs: `module-26/prerequisites`, `module-26/requirement-mode`,
  `module-26/item-50` for an item's requirement and `module-26/item-50/title` for a
  renamed item.
- `before` and `expected` are the module titles, the requirement (such as `must_submit`) or the
  title. `null` means none.
- `done` means Canvas was read afterwards and has it.
- `canvas_only` is never sent: someone has to change it in Canvas. The exit code can still be 0.
- With the notice `refresh_afterwards`, refresh the course from Canvas before editing the course folder.

## Pairing peer reviewers (`peer_review_assign.py`)

- `id` is two Canvas user IDs: `111-reviews-222`. There is never a name. `before` and `expected` are `null`.
- Pairs already in Canvas aren't listed. Running it again adds only what's missing.
- `done` means Canvas was read afterwards and has the pairing.
- `--list-group-sets` has no JSON.

## Copying a rubric without one criterion (`rubric_clone_without_criterion.py`)

- `id` is `rubric-copy` for the copy, and `assignment-` with the Canvas ID for each assignment
  that moves to it. `before` and `expected` are rubric titles.
- A copy an earlier run made is used again: then only the moves are listed, with the notice
  `copy_reused`. An assignment already on the copy isn't listed.
- A move is `done` when Canvas was read afterwards and the assignment shows the copy.

## Creating, placing or publishing an item (`canvas_shell_create.py`)

- `id` is `create`, `publish`, or `module-` with the Canvas ID of each module the item goes into.
- `item_id`, next to `course_id`, is the item's Canvas ID once there is one (for a page, its address).
- `not_done` with the reason `already_exists`: Canvas has an item with that title, which was left as
  it is. The exit code is 0, and the item is still put in the modules named.
- A new item is always unpublished. For `create` and `publish`, `done` means Canvas was read
  afterwards and has it. For a module, it means Canvas answered that the item was added.
  With `--position`, `expected` is the position, and `done` means Canvas was read afterwards and
  shows the item there; `place_unconfirmed` means it was added but isn't shown there.
- When publishing goes through the course folder, the course's update sends it, and `publish` is
  still the only change listed.

## Running the toolkit from another program

- **Update notices.** A tool run in a course folder checks once a day whether that folder's toolkit
  has an update, and says so on stderr. If your program runs its own copy of the toolkit, set
  `CB_UPDATE_CHECK_OFF` to any value in the environment of the tools it runs: no check, no notice.
  The instructor's own sessions still check. (Since 3.2.25.)
- **When the course folder was last refreshed.** `.canvas/index.json` holds two UTC times, in ISO
  format. `last_full_refresh` is the last refresh that got everything from Canvas; one that couldn't
  read an item doesn't change it, and neither does refreshing one item. `last_update` is the last
  time `canvas_sync.py --update` sent something, or may have. If `last_update` is later, refresh
  before relying on the course folder. Either can be missing. (Since 3.2.25.)

# Question groups in a Classic Quiz

**Read this when** students should get different versions of a question, or a quiz should
pick some of its questions at random.

A question group holds questions, and Canvas picks some at random for each student (#1115).
Edit the quiz's questions file in `canvas-copy/`, after a refresh. Example: the quiz's one
question becomes version A, and version B is added.

```json
"questions": [
  {"id": 501, "question_name": "Version A", "group": "Versions", "...": "the rest as it was"},
  {"question_name": "Version B", "question_type": "file_upload_question",
   "question_text": "<p>…</p>", "group": "Versions"}
],
"groups": [{"name": "Versions", "pick_count": 1, "question_points": 1}]
```

- A new group has no `id`. `question_points` is the points for each question picked; 0 is
  fine. The quiz is worth `pick_count` × `question_points` for that group.
- A question goes into a group, new or existing, with `"group": "<the group's exact name>"`. An
  existing question keeps its id. After the update the file holds Canvas's ids instead.
- `canvas_refresh.py --status` shows each group before the update: how many it picks, its points
  and its questions, and every group and question it REMOVES. Tell the instructor that, and get
  their yes, then update Canvas.
- To remove a group, take it out of `groups`, and take out its questions or put them in another
  group. Canvas deletes a group's questions with it, so the update stops if the file keeps one.
- A new group can draw from a question bank instead of holding questions, with
  `"bank": "<the bank's name>"`. A new bank: [question-banks.md](question-banks.md).
- A new group goes at the end of the quiz. Moving it, taking a question back out of a group, and
  changing which bank a group draws from are done in Canvas.
- A published quiz no student has taken is republished so students get the change. One students
  have taken is named: the instructor opens it in Canvas and clicks Save.
- Updating the Blueprint doesn't send questions or groups. Copy the quiz there:
  [copy-to-blueprint.md](copy-to-blueprint.md).

**A retake.** The draw doesn't remember earlier attempts, so a student can get the same version
twice (L59). Give the quiz and its retake separate groups, with no version in both.

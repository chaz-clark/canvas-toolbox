---
name: ferpa-deid
description: Use for the de-identification / re-identification WORKFLOW — building the course-wide de-id master, de-identifying submissions or a gradebook (docx/pdf/xlsx/jupyter/databricks/text/comments) before anything reaches the LLM, re-identifying keyed results back to students, and scanning for name leaks. Load this when preparing student artifacts for AI processing or turning keyed results back into a named report. The FERPA *discipline* (never read local-only files) is constitutional and always applies; this skill is the *how* of the de-id machinery.
---

# FERPA de-identification / re-identification

**Goal:** student work can be read by AI without anyone's name in it, and every result gets back
to the right student.

The machinery that lets student work be processed by an LLM without a name ever
reaching cloud context: strip identity → opaque keys → process → map keys back
locally.

> The **constitution** (AGENTS.md) is the law: the name-bearing files
> (`.deid_master.csv`, `.keymap.json`, `.known_names.txt`, `.review.csv`,
> `submissions_raw/`, `feedback/_grader*.csv`) are **local only (FERPA)** and are **never**
> read or displayed — verify with `wc -l`/`ls`, never `cat`/`head`/`grep` (a saved script
> may read them as `AGENTS.md` says). This
> skill runs the de-id tools; it never bypasses that rule.

| Local-only file | What it holds |
|---|---|
| `grading/.deid_master.csv` | user ID ↔ name (the one read by mistake most often) |
| `grading/.known_names.txt` | every student's name |
| `grading/*/.keymap.json` | code ↔ file name and user ID |
| `grading/**/.fetch_log.json` | what was downloaded, with names |
| `grading/*/.review.csv` | results turned back into names |
| `grading/*/feedback/_grader*.csv` | grading sheets with names |
| `grading/**/submissions_raw/**` | student work as submitted; names can be anywhere in it |

**Files you may read that hold names:** `grading/*/_computed_grades.csv`,
`_gradebook_canvas.csv`, `_actual_grades.csv` and `FINAL_REVIEW_COMMENTS_*.md`. Codes only in
what you write about them.

## AI-readable and local only

```
raw submissions (names) ──deidentify──▶ opaque keys ──▶ LLM / analysis
        ▲                                                     │
        └────────── reidentify (BY KEY, local) ◀──────────────┘
```

- **AI-readable:** de-identified keys + grades. Fine for the LLM and the cloud.
- **Local only (gitignored):** the keymap/master that links keys ↔ names.

## Building the master

`build_deid_master.py` builds the course-wide `.deid_master.csv` — **one row per
student**, keyed by `user_id`, with a stable opaque `deid_code = sha256(user_id)[:6]`.
It dedups multi-section students (a student in S1+S2 is otherwise returned twice) and
auto-derives `.known_names.txt` (the scrub roster). Run `--force` to refresh from
current enrollment. This is the identity surface every keyed tool and accommodation
consumes.

**The known-names list is required.** The de-id tools use the assignment's
`.known_names.txt` (`grader_fetch` writes it, with preferred names) and, when that's
missing or empty, the nearest one up to the course's `grading/.known_names.txt`
(`build_deid_master` writes it). The text, notebook, spreadsheet and Databricks tools
stop when there's none; Word and PDF set free-form files aside when the assignment has
no list of its own (#538). For files copied in by hand, the course's list does the job: build the
master first only when there isn't one (`wc -l grading/.deid_master.csv`), and never a second one in
the assignment's folder. Word and PDF copies with no "Name:" line then wait in the set-aside folder:
the instructor opens each on their own computer, and you move it for grading once they say it's clean. The
text tool also blanks the author (YAML front matter, a page's author) whether or not the
name is listed, and removes that name everywhere else in the file.

## Checking a code or the Canvas user IDs

`deid_lookup.py --code S-68BC40` says whether a code is in the master, and prints its
`user_id` and `withdrawn` status; `--user-id 900003` does the same from a Canvas user
ID. `deid_lookup.py --all-ids` prints every student's `user_id` and `withdrawn` status.
None ever prints a name, whatever the file holds, so use it instead of any shell
command on the master.

**One student's de-identified copies (#1017).** Add `--challenge-dir grading/<name>`
to `--user-id` or `--code`: it reads that assignment's keymap and prints only that
student's de-id keys, each with the path of its de-identified copy (`set aside` for one
waiting in the set-aside folder, which you don't open). Never a name, a raw filename or
another student's key. Use it whenever the instructor names one student to grade;
never ask them for keys.

## Showing the instructor who a code belongs to

When the instructor needs to see a name (who a code belongs to, or a student's code),
run `deid_master_view.py` in the background: it opens the master in a read-only window
on their screen with a search box, and prints only that it opened and was closed
(#872). `--code S-XXXXXX` or `--user-id N` opens it filtered to that student. Tell the
instructor the window is opening first. Never take a screenshot or read the screen
while it's open, and never ask them to tell you what it shows. On a computer that can't
show a window it says so and shows nothing. They can copy a row's user ID or de-id
code from it (Copy buttons, Cmd/Ctrl+C, right-click) to paste to you; only that value
goes on the clipboard, never a name (#882).

## De-identifying artifacts (before the LLM)

`grader_fetch.py` de-identifies submissions automatically, dispatching to the right
format adapter. The standalone adapters exist for direct/one-off use:

| Artifact | Tool |
|---|---|
| Word docs | `grader_deidentify_docx.py` |
| PDFs | `grader_deidentify_pdf.py` |
| Excel | `grader_deidentify_xlsx.py` |
| Jupyter notebooks | `grader_deidentify_jupyter.py` |
| Databricks exports | `grader_deidentify_databricks.py` |
| Plain text | `grader_deidentify_text.py` |
| Canvas submission comments | `grader_deidentify_comments.py` |
| A gradebook export | `grader_deidentify_gradebook.py` |

## Re-identifying results (BY KEY — never by sort order)

- `grader_reidentify.py` maps `key → user_id` via `.keymap.json`, and is
  **duplicate-aware** (`user_id → [keys]`): one student legitimately has many keys
  across submission batches (e.g. `final-review_*` + `fpr_*`). **Never** map by row
  position / sort order — that misattributes results. If two batches share user_ids,
  that's expected; the keymap disambiguates.
- `grader_reidentify_gradebook.py` re-identifies a de-identified gradebook.
- Re-identified output is local only: write it outside any cloud-synced or git-tracked
  path (e.g. `~/Downloads/`), never back into the repo.

## Verifying no leak

`grader_name_leak_check.py` scans keyed/de-identified artifacts for any name that
slipped through the scrub (against `.known_names.txt`). Run it before handing
de-identified material to the LLM if you're unsure the scrub was complete. It also
counts a word where a name goes (#875): after a greeting or "my name is", and a word
near a name on the known-names list (a short form, a transcript's spelling) after
"I'm", next to a removed name, or opening a line. Those are "heuristic" hits, by key, never
the word: the instructor looks at the copy locally and, if it's a name, adds it to
`.known_names.txt` and de-identifies again.

## Re-checking old copies (de-id re-check)

Copies are de-identified once, when work is downloaded. When a toolkit update changes
the way names are removed, older copies keep what it now removes. The toolkit update
runs `deid_recheck.py`'s check once per such change and prints counts only. If it
finds any, ask the instructor whether to de-identify those copies again; on a yes,
run `deid_recheck.py --redo --apply`. It remakes just the flagged copies from the
downloads with the same format adapter for each file type and the same key prefix,
so every de-id key, and grading already done, stays the same; every other copy,
including one fixed or reviewed by hand, is kept. A copy whose download is gone, or
whose file type no format adapter reads, is counted by reason and not changed:
download it again for grading. The rest of its folder is still redone. A word the
check finds that de-identifying again can't remove (a greeting-position name, or a
word split out of an old Canvas download's filename) isn't offered for a redo; the
name check at download still shows it, for a look locally.

## The course's own local-only files, and the git push check

The constitution's FERPA section holds the rule; this is the detail.

- **`.claude/local_only.txt`** (one regex per line) adds the course's own
  local-only files. It used to be `.claude/ferpa_zone2.txt`, which is still read;
  `cb_update` copies it and keeps the old file for older toolkits. The built-in
  list is Canvas filenames; a course on another LMS has different name-bearing
  files, and `grade_guardian` enforces only what it knows about. An installed hook
  covering none of your files is worse than no hook. `cb_update` prints the active
  pattern count so "present" can't be read as "covered".
- **A `!` line** lets instructor-authored FILES through a directory pattern
  (`RUBRIC.md` and `assignment_spec.md` are let through by default); it can never
  lift the built-in list. How to propose one: the `grading` skill (#374).
- **The git push check.** `grade_guardian` stops *you* reading these files; it
  cannot see `git push`. The git push check `cb_update` installs (a `pre-push` hook)
  reads the same pattern file and checks the commit RANGE: history is what gets
  published, and a later commit deleting a file doesn't unpublish it. Path checks run by default;
  content scans (uid→name maps, roster surnames) are opt-in via
  `.claude/ferpa_scan_content`, because surname matching false-positives on ordinary
  prose. It also refuses a git push to a public GitHub repo from a folder that is
  connected to a private one too. `cb_update` also reports name-bearing directories git isn't ignoring.

## Quick command map

| Ask | Command |
|---|---|
| "Rebuild the de-id master / student list" | `build_deid_master.py --force` |
| "Does this code exist? Whose user id is it? Did they withdraw?" | `deid_lookup.py --code S-XXXXXX` |
| "List the Canvas user IDs (and whose enrollment is inactive)" | `deid_lookup.py --all-ids` |
| "Grade this one student" (the instructor gives a user ID or code) | `deid_lookup.py --user-id <id> --challenge-dir grading/<name>` → their de-id keys and copies |
| "Who is this code? / What's this student's code?" (the instructor looks) | `deid_master_view.py [--code S-XXXXXX]`, in the background |
| "De-identify these submissions" | (usually automatic via `grader_fetch.py`) |
| "Turn the keyed results back into names" | `grader_reidentify.py --challenge-dir grading/<name>` |
| "Check nothing leaked a name" | `grader_name_leak_check.py …` |
| "Re-check every grading folder's de-identified copies" | `deid_recheck.py` (then `--redo --apply` on a yes) |

<!-- canvas-toolbox:tools (generated from agent-packages/*/manifest.yaml by package_catalog.py: edit the manifests, not this table) -->
## Tools for this kind of work

What each tool does for the course, how it changes Canvas (from the course folder, directly, or in another course), and whether it asks the instructor first every time (a tool that changes Canvas asks before each change).

| Tool | What it does | How it changes Canvas | Asks first, every time |
|---|---|---|---|
| `build_deid_master.py` | Builds the course's de-id master, the local-only file that pairs each student with a de-id code. | doesn't | no |
| `deid_lookup.py` | Checks a de-id code or Canvas user ID, lists the course's Canvas user IDs, or finds one student's de-identified copies for an assignment, and never shows a name. | doesn't | no |
| `deid_master_view.py` | Shows the de-id master in a read-only window on the instructor's screen, so they can see who a code belongs to, and prints nothing from it. | doesn't | no |
| `deid_recheck.py` | Checks every grading folder's de-identified copies after the way names are removed changes, and de-identifies the flagged ones again on the instructor's yes. | doesn't | no |
| `grader_deidentify_comments.py` | De-identifies the comment threads on submissions before the AI reads them. | doesn't | no |
| `grader_deidentify_databricks.py` | De-identifies Databricks notebook submissions and pulls out their content for grading. | doesn't | no |
| `grader_deidentify_docx.py` | De-identifies Word submissions before the AI reads them. | doesn't | no |
| `grader_deidentify_gradebook.py` | De-identifies a gradebook export so it can be shared or worked on offline. | doesn't | no |
| `grader_deidentify_jupyter.py` | De-identifies notebook submissions before the AI reads them. | doesn't | no |
| `grader_deidentify_pdf.py` | De-identifies PDF submissions before the AI reads them. | doesn't | no |
| `grader_deidentify_text.py` | De-identifies plain-text submissions before the AI reads them. | doesn't | no |
| `grader_deidentify_xlsx.py` | Describes each Excel submission's sheets, formulas and formatting, names removed, for the AI to grade against. | doesn't | no |
| `grader_join.py` | Joins the parts of a multi-part assignment by Canvas user ID, with any TA grades, into one AI-readable file with no names. | doesn't | no |
| `grader_name_leak_check.py` | Checks de-identified files for any student name that slipped through. | doesn't | no |
| `grader_reidentify.py` | Re-identifies grading results for the instructor's local-only review. | doesn't | no |
| `grader_reidentify_gradebook.py` | Re-identifies a de-identified gradebook file so the instructor can import it into Canvas. | doesn't | no |
<!-- /canvas-toolbox:tools -->

<!-- GENERATED by lib/tools/generate_adapters.py from skills/ferpa-deid/SKILL.md — do not edit this copy directly; edit the canonical file and regenerate. schema_version: 1 -->

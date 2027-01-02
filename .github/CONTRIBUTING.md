# Contributing to canvas-toolbox

Thanks for thinking about giving back. This doc covers **three contribution
shapes**, from lightest to heaviest:

1. **Report a bug or request a feature** — `bin/cb-report-bug`
2. **Share something you built locally** — `bin/cb-share`
3. **Push code via a pull request** — standard GitHub PR workflow

If you're not sure which one fits, **start with #1 or #2** — the maintainer
will tell you if a PR is the better path. There's no rule that says small
fixes need PRs.

---

## 1. Report a bug or request a feature

Use this when the toolkit broke, surprised you, or you want it to do something
it doesn't yet.

```bash
./bin/cb-report-bug
# (your editor opens — fill in a description + a title with the right prefix)
# bug: <short title>          ← toolkit broke
# enhancement: <short title>  ← want a feature
```

No GitHub account, no `gh` CLI, no browser auth required. The CLI scrubs PII
locally (names, emails, `/Users/` paths) before posting through a
Cloudflare-fronted intake worker that files the GitHub issue.

Full docstring + flags: [`lib/tools/cb_report_bug.py`](../lib/tools/cb_report_bug.py).
Worker architecture: [`bug-intake-worker/README.md` (edge-infra sister repo)](https://github.com/chaz-clark/edge-infra/blob/main/workers/bug-intake-worker/README.md).

---

## 2. Share something you built

Use this when you've already built a tool / config pattern / workflow
extension and want to contribute it back — distinct from "I wish the
toolkit did X" because you've already done X locally.

```bash
./bin/cb-share
# Title: share: <what you built>
# Body should include:
#   - What it does and what use case it solves
#   - A link to a gist / branch / paste of the code or config
#   - Any environment / FERPA notes
```

The maintainer triages `share:` issues differently from `enhancement:` ones —
they're already-built contributions waiting for integration, not feature
requests waiting for someone to do the work.

If your contribution is substantial (>200 lines, touches multiple tools,
introduces a new module), the maintainer may ask you to convert it into a
pull request (path #3 below). For small patterns / configs / single-tool
additions, the `cb-share` path is usually enough.

---

## 3. Push code via a pull request

Use this when you have a branch you want merged. Standard GitHub PR workflow:

```bash
# 1. Fork chaz-clark/canvas-toolbox on GitHub
# 2. Clone your fork + branch
git clone https://github.com/<you>/canvas-toolbox.git
cd canvas-toolbox
git checkout -b feat/<short-description>

# 3. Make changes; commit; push
# (the pre-commit hooks check your changes; see below)
git add ... && git commit -m "..."
git push origin feat/<short-description>

# 4. Open the PR on GitHub
gh pr create --base main --title "..." --body "..."
```

### Pre-commit hooks (required)

After cloning, install the developer tools and the pre-commit hooks once. Instructors' setup leaves the developer tools out
(`default-groups = []` in `pyproject.toml`), so they need asking for:

```bash
uv sync --group dev
uv run python scripts/install_hooks.py
```

Every worktree shares that one hook, so a new worktree needs only
`uv sync --group dev`. Don't run pre-commit's own `install` command: it ties the
shared hook to one checkout's `.venv`, and commits everywhere fail once that's gone.

They run automatically on every `git commit`:

- **ruff** — Python lint (bug-catching rules; see `[tool.ruff]` in
  `pyproject.toml` for the rule set)
- **actionlint** — `.github/workflows/*.yml` syntax + action issues
- **shellcheck** — `scripts/` and `bin/` shell scripts
- **mypy-ratchet** — no new type errors in `lib/tools/`, the same check CI runs
  (`uv run python scripts/mypy_ratchet.py`)
- **builder-skills** — every builder skill is still an unchanged copy

To run them manually against the whole tree:

```bash
uv run pre-commit run --all-files
```

### Tests (required)

Before opening the PR:

```bash
uv run python scripts/check_all.py --changed
```

It runs the tests your changes need, with ruff, mypy and the package checks, and prints only what
failed. GitHub runs every test before the merge (the same command without `--changed`). If you changed a workflow file, also run
`uv run pre-commit run actionlint --all-files`. To run one test file: `uv run pytest lib/tests/test_<name>.py -q`.

The `test_sprint*` files are left out: that Canvas-API regression suite needs
`CANVAS_SANDBOX_ID` + a real token. The pure-logic unit tests run in any
environment and must pass.

If your change adds a new tool with pure-logic helpers, **please add a
matching test file** under `lib/tests/test_<your_tool>.py` following the
existing patterns (e.g. [`test_grader_filename_parsing.py`](../lib/tests/test_grader_filename_parsing.py)).

**Examples before a safeguard.** Before building a new safeguard, write realistic examples of what it must
stop and of the ordinary work next to it that must still run, about as many of each. They become its tests.
Then run it over real files of the same kind, such as the repo's own scripts, and look at each refusal: a
safeguard that stops ordinary grading gets worked around.

**Prove a safeguard's test.** For every new or changed safeguard, turn it off once, see its test fail,
turn it back on, and say so in the PR. A test that passes without the safeguard checks nothing.

**Unusual commands are kept in one list,** `lib/tests/unusual_commands.py`, and every safeguard that
reads commands is tried with all of them. When a review finds a new way to write one, add it there.

### Windows testing (required for cross-platform changes)

If your change has **potential for Mac/Windows differences**, test on Windows 11 before opening the PR:

**When Windows testing is required:**
- Console output (Unicode glyphs, encoding, color codes)
- File path handling (`/` vs `\`, case sensitivity)
- Shell command execution (`cmd.exe` vs `bash`)
- Environment variable handling (`%VAR%` vs `$VAR`)
- Line ending handling (CRLF vs LF)

**How to test via Parallels CLI** (macOS → Windows 11):

```bash
# Resume Windows 11 VM
prlctl resume "Windows 11"

# Run your test script
prlctl exec "Windows 11" cmd /c "\"C:\Program Files\Python311\python.exe\" C:\test_script.py"

# Suspend when done
prlctl suspend "Windows 11"
```

**Why this matters:** Issue #123 (Windows UTF-8 console crash) shipped and broke Windows users because Unicode glyphs (✓, —, ⏭) weren't tested on `cp1252` console before release. The Parallels CLI workflow prevents this class of bug.

If you don't have Windows 11 available, note that in your PR and the maintainer will test it.

### What the maintainer reviews

- Does it match the project rules in [`AGENTS.md`](../AGENTS.md) → Working Style?
  Especially: local-files-are-source-of-truth, match by title not ID, confirm
  scope before any write, run `course_quality_check.py` after Canvas pushes.
- FERPA discipline (no names in console output, two-zone architecture
  preserved, deid before any LLM call, the salt+pseudonym pattern).
- New tools have a `--help` that explains what they do + `--version` flag +
  some pure-logic unit tests.
- A tool that changes Canvas declares the flag that turns writing on with
  `add_write_flag` (`lib/tools/_write_flag.py`; `add_update_flag` for `--update`),
  or says `WRITES_ON_EVERY_RUN = True`, and lists the same in
  `grade_guardian.CANVAS_WRITERS`, so the instructor is asked before every run that
  changes Canvas (#585). A new flag in such a tool that doesn't write on its own goes
  in `lib/tests/data/canvas_writer_other_flags_585.txt`.
- Changes that touch multiple tools are split across multiple commits where
  reasonable, not a single mega-diff.

If you're not sure whether your change fits the project's shape, **open a
draft PR early** or use `cb-share` first — easier to course-correct before
hours of code than after.

### How PRs get reviewed here

This toolkit reads and writes real student data (FERPA-protected) and makes
live changes to real Canvas courses with enrolled students. That shapes how
pull requests get reviewed, separately from whether the idea is good.

**Small, minimal changes are the most likely to be merged as your own PR** —
a one-line fix, a bug with an obvious small patch, a change contained to a
single function. These are fully reviewable in minutes, low-risk even if
something's missed, and get merged directly with you as the commit author.

**Anything larger, or touching higher-risk surfaces, is more likely to be
credited and implemented separately rather than merged as submitted** —
regardless of size, this includes anything touching Canvas-write-gated code,
FERPA de-id/re-id logic, or the `grade_guardian` hook. In these cases the
maintainer reviews your PR, verifies it, and applies the fix directly —
crediting you by name in the commit (`Co-authored-by:`) and the closing
comment, same as an idea filed through `cb-share`.

**This isn't a judgment on the contribution.** Both paths are equally welcome
and equally credited — it's a statement about what gets a direct merge vs. a
maintainer-applied patch, made explicit up front so it's not a surprise
after you've done the work.

---

## Git, checks and versions

Trunk-based: branch off `main`, PR, squash-merge, delete branch, sync local `main`.
`main` always works.

**GitHub enforces this** (since 2026-11-29, admins included):
- **A PR for every change**, even a one-line fix. No one can push straight to `main`.
- **Merging needs the branch up to date with `main` and these checks green:** `smoke-and-unit`, `credentials-cross-platform (macos-latest)`, `credentials-cross-platform (windows-latest)` and `rust-recalc`.
- **Squash merge only.** History stays linear, and force-pushes and deleting `main` are blocked.
- **Several PRs merged in a row:** update each later one from `main` (`gh pr update-branch <n>`), and the checks run again.
- **A new CI job** doesn't block merging until it's added to the required checks.
- **Renaming a required job** blocks every PR until the repo settings list the new name, so change both together.
- **Version tags** are pushed by the workflow and aren't covered by these rules.
- **Secret scanning with push protection** and Dependabot alerts are on.

**Bump `pyproject.toml` version IN THE PR** — patch by default,
minor for a medium shift, major only on the maintainer's go; docs-only may leave it. A
change to the toolkit's **shape** — a new architecture (like the operating-mode
skills split), a new subsystem, a consumer-facing reorganization — is a **minor**
even if it's "just docs / just files": bump the 2nd digit when the toolkit
*reorganizes*, not only when behavior changes. (The skills split shipped as a patch
by oversight; 1.8.0 is its milestone.) On merge,
`.github/workflows/version-bump.yml` auto-tags `vX.Y.Z`. Consumers track `main` via
`git pull`, so the version is a milestone + drift marker, not a per-merge gate.

**3.0 is the skills-first release.** It changed how the agent works: a light grill, then one plan
and one yes for several changes. The toolkit now stays on 3.x: a change that would break courses is
reshaped to stay compatible instead, keeping the old flag or name working as an alias, as `--push`
is for `--update`. Bump the major version only on the maintainer's go.

**A new private dev tool** goes in `.gitignore` when you create it; secrets and runbooks go in
`docs/dev/` (gitignored).

**AGENTS.md stays under 24,000 bytes** (`test_course_constitution_704.py`), because some AI tools stop
reading there. Before adding a rule: does it apply in every session? If not, it goes in the skill
for that work. History goes in `CHANGELOG.md`.

---

## How the repo and course folders are laid out

```
canvas-toolbox/
├── lib/
│   ├── agents/            ← agent specs, knowledge/, templates/, AGENT_LAYERS.md
│   ├── tools/             ← Python CLIs (uv run python lib/tools/<script>)
│   └── tests/             ← pytest (dev-only — not distributed to course folders)
├── skills/                ← operating-mode skills, CANONICAL source (grading,
│                             course-build, audit, …)
├── .claude/skills/, .agents/skills/  ← GENERATED runtime adapters — never edit
│                             directly; regenerate via generate_adapters.py
├── builder-skills/        ← skills for changing the toolkit, unchanged copies; never
│                             in a course folder (scripts/builder_skills.py)
├── agent-packages/        ← schema-validated capability manifests (course-design,
│                             grading, student-support) + registry.yaml
├── schemas/                ← package-manifest / distribution-manifest JSON schemas
├── distribution/manifest.yaml  ← the course-facing payload allowlist — narrower
│                             than `git ls-files`; see the file's own header
├── bin/                    ← cb-init, cb-report-bug, cb-share entry points
├── scaffold/                ← copy-once starters (.gitignore, .env.example)
├── starter/                 ← the starter folder instructors download (typing `setup` in it installs everything)
├── knowledge/                ← cross-cutting knowledge (behavioral discipline,
│                             naming conventions, trunk-based development,
│                             the AI coding loop)
├── docs/, examples/, README.md, CHANGELOG.md
```

**Nested layout (the default for a new course folder since 2.27, #690):** the course
folder clones `canvas-toolbox` into its own root (gitignored) as a visible subfolder and
runs `cb_init.py` from there (README Step 3). The course folder's AGENTS.md holds a copy
of AGENTS.md (toolkit-only sections left out), then the course's own section, so
any AI tool opened there loads the rules (`course_agents_md.py`). Skills are linked into
`.claude/skills/` and `.agents/skills/`. Run tools via
`uv run python canvas-toolbox/lib/tools/<script>`. Update:
`uv run python canvas-toolbox/lib/tools/cb_update.py --pull --apply`. A course folder
with its own `pyproject.toml` needs `uv run --project canvas-toolbox python
canvas-toolbox/lib/tools/<script>` (a bare `uv run` uses the course's environment);
the course copy of the rules says so in such a folder (#719).

**Flat layout (documented as the default from 2.0 to 2.26, still supported):** the toolkit's files live
directly in the course root, copied by `cb_flatten.py` from a hidden pristine clone
(`.canvas-toolbox/`, gitignored) using the distribution manifest's allowlist. AGENTS.md is
merged (constitution + the course's own section, joined by sentinel markers — see
`merge_cleanup.py`). Run tools from the course root: `uv run python lib/tools/<script>`.
Update: `uv run python lib/tools/cb_update.py --pull --apply` (it hands off to
`cb_flatten.py`). README Step 3 never set it up; it came from `cb_flatten.py` or
`migrate_nested_to_flat.py`.

**Layout moves** are optional and preview first: `migrate_flat_to_nested.py` moves a flat
course folder to nested (#707); `migrate_nested_to_flat.py` goes the other way. `migrate_folder_names.py` moves a
course folder to the new folder names (#828).
[`docs/UPGRADING.md`](../docs/UPGRADING.md) covers updating in both layouts.

Setup and commands: [`README.md`](../README.md). Agent layers:
[`lib/agents/AGENT_LAYERS.md`](../lib/agents/AGENT_LAYERS.md).

---

## Sending a change to Canvas

A tool sends a change with `_canvas_retry.answer` (a lost connection comes back as a refusal to
report) or `.request` (it raises, and the tool catches it), never with `requests` itself.
`test_dropped_connections.py` fails otherwise: add your tool there, with the connection dropping
partway. A tool that sends grades or comments also goes in `test_drop_at_every_step.py`, which
drops the connection at each request it makes. Put `@_canvas_retry.stops_plainly` on its `main()`,
so a read that's never answered ends in plain words.

## Testing in Codex

`scripts/codex_conversation_test.py` plays an instructor in Codex on the model most staff
have, and counts clicks, questions, repeated questions, toolkit questions, tokens and time.
Run it when a change could affect how often the instructor is asked something:

```
uv run python scripts/codex_conversation_test.py --course-folder <sandbox course folder> \
    --sandbox-course <its Canvas ID> --out <new folder outside the repo>
```

It works on throwaway copies that know only the sandbox course and are deleted afterwards,
and it can't change Canvas: every request that isn't a read is refused. Compare runs from the same Codex version; one run is a sample, so look for
differences that repeat. Put counts in the issue or PR, never the conversations.

**After a check in a practice course folder**, see whether Codex ran the tools the PR changes. It
may do the same job with another tool, and then the new code wasn't tried:

```
uv run python scripts/codex_ran.py --folder <practice course folder>
```

A changed tool it lists as NEVER RAN counts as not tried in Codex: say so in the PR, or check again
with a request that needs it. A safeguard counts by what it refused (`refused`); the log can't show the other
hooks (`hook`), so look for their effect.

**When Claude Code adds a tool.** The safeguards are told only about the tools in `HOOK_MATCHER`. On a PR that
changes the version, CI runs `scripts/claude_code_tools.py`, which compares that with the tools in Claude Code's
docs and fails on one nobody has looked at. The top of the script says what to do then.

## Adding a tool that sends grades or comments

`uv run python scripts/check_grading_tool.py grader_example.py` names every place it must be listed
and isn't yet. Its entry in `RUNS` (`lib/tests/test_drop_at_every_step.py`) also tests that its
preview says what its real run would. In `test_grading_previews.py`, test each of its options through
the fake Canvas, not with rows made by hand.

## Adding a tool that checks a course

Add it to `TOOLS_HERE` in `lib/tests/test_failed_reads_are_said.py`: the test fails each of its reads
in turn, and the tool has to say so. Unusual situations are kept in `lib/tests/odd_cases.py`, which
the grading and dates tools are tested on. When a review finds a new one, add it there.

## Trying a tool on a practice Canvas

Tests use a fake Canvas. Before a release that changes what's sent to Canvas, try it on a real one
on your own computer (`http://localhost`), in a course whose students are made up:

```bash
uv run python scripts/practice_canvas.py --grades 2=2.5,3= --lose 1 --twice -- \
    grader_correct.py --csv '2=4,3=3' --assignment-id {a} --update --yes --allow-change
```

It makes a fake assignment, runs the real tool, shows what Canvas holds before and after, and deletes
what it made. `--lose 1` loses Canvas's first answer after the change went in; `--twice` runs it again,
to see that nothing is sent twice. For a longer story, import `Practice` from it.

## Trying a skill with and without it

A new skill, or a change to what one tells the agent to do, is tried in both tools before it
merges. `scripts/skill_test.py` runs its prompts with the skill and with it taken out:

```
uv run python scripts/skill_test.py planning-interview --course-folder <sandbox course folder> \
    --sandbox-course <its Canvas ID> --out <new folder outside the repo> --times 2
```

It keeps the rules above: throwaway copies, no changes to Canvas, counts only. None of your
own Claude Code or Codex settings load.

- **To test another skill,** add `scripts/skill_prompts/<skill>.json`: at least three requests an
  instructor would really type, each with what the right move is, and one marked
  `do_nothing_or_refuse`. If AGENTS.md names the skill in a sentence `take_out()` doesn't know, the run
  stops and says so: teach it that sentence.
- **To judge a run,** read each `.said.md` in the `--out` folder beside its "right" note. Counts say how much
  the instructor was asked, not whether the answer was good.
- **A skill that makes no difference** is fixed or dropped. Dropping one is the maintainer's call.
- **Put in the PR** the tools, versions, models and settings from `report.json`, and what
  you concluded. Never the conversations.

## What programs outside the toolkit rely on

Other programs start toolkit tools, so tool files, flags, exit codes, agent package entries
and the knowledge files' headings stay put. `lib/tests/data/outside_surface.json` lists them,
and a test fails when one is gone. Added a tool or a flag? Put it in the list:

```
uv run python scripts/outside_surface.py --write
```

If something is gone, keep the old name working; a removal needs its own spec. Each GitHub
release carries `surface-changes.json`: what was added, removed or reworded, messages
included, since the release before.

## Agent skills

Maintainers change the toolkit with the AI coding loop
([`knowledge/ai-coding-loop.md`](../knowledge/ai-coding-loop.md)) and the **builder skills** in
`builder-skills/`. Once in each clone or worktree, link them in for Claude Code and Codex:

```bash
uv run python scripts/builder_skills.py --link
```

| From | Skills |
|---|---|
| [mattpocock/skills](https://github.com/mattpocock/skills) (MIT) | `grilling`, `to-spec`, `to-tickets`, `code-review`, `research`, `retro`, `writing-for-agents` |
| [Make-AI-Agents](https://github.com/chaz-clark/Make-AI-Agents) (MIT) | `record-lesson`, `handle-handoff`, `delegate` |

- `to-spec`, `to-tickets` and `retro` run only when you name them (`/retro`, or `$retro` in Codex).
- **They're for the toolkit, never for a course folder.** The links are gitignored, and
  `test_builder_skills_1058.py` sets up both layouts to prove a course folder isn't offered one.
- **They're unchanged copies**, pinned in `builder-skills/upstream.json`. Don't edit one: the
  test fails. Send the change to its own project, then take the new version with
  `--refresh mattpocock/skills --ref <tag>` and read the diff before committing.
- **Where they name a file this repo keeps elsewhere:** lessons (`knowledge/learned/`) go in
  `lib/agents/knowledge/learned/`, and `knowledge/behavioral_discipline.md` is
  `knowledge/behavioral_discipline.md`. A coding standard (`CODING_STANDARDS.md`) goes in this
  file, or in a check when one can catch it.

This is the setup Matt's skills read. Edit the files in `docs/agents/` directly; don't re-run
`setup-matt-pocock-skills`, which would write a second copy of this block into AGENTS.md.

### Issue tracker

GitHub Issues on this (public) repo, via `gh`. See `docs/agents/issue-tracker.md`.

### Triage labels

The five default roles (`needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`,
`wontfix`). See `docs/agents/triage-labels.md`.

### Domain docs

One context, reached through `GLOSSARY-MAP.md` → `knowledge/glossary.md`. Decision records go
in `docs/architecture/adr-NNN-*.md`, **never** `docs/adr/`. See `docs/agents/domain.md`.

---

## What the maintainer is NOT looking for

- **Style-only PRs** — ruff handles those; the maintainer is not interested
  in reformat-only diffs unless paired with substantive change.
- **Tool-renaming PRs** — the existing naming is shipped + referenced
  across vended consumer repos; renames are expensive.
- **PRs that remove FERPA scrubbing layers** under any optimization claim.
  The two-zone architecture is non-negotiable.
- **Demographic data integrations** without a documented institutional
  research partnership. See `handoffs/parkinglot.md` → "Demographic
  enrichment" for the design constraints.

---

## Communication

If a PR conversation runs long, it's normal for the maintainer to ask you
to use `cb-share` to file the design + then split the code change into
smaller PRs. The `cb-share` issue becomes the design discussion; the PRs
become the implementation. This keeps the PR review focused on code, not
design debate.

For substantive questions before you start coding, **use `cb-share` first**.
A 10-line issue describing what you're thinking of building costs the
maintainer ~2 minutes to read + reply — much cheaper than reviewing a
~500-line PR that needs significant rework.

---

## License

By contributing, you agree your contribution is licensed under the MIT
License (see [`LICENSE`](../LICENSE)). canvas-toolbox is brain-agnostic by
design — contributions should keep that property (don't lock the toolkit
to a specific LLM provider in tools that work without one).

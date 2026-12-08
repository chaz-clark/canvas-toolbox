# Nested or flat: which install layout a new course folder should get

**Date:** 2026-12-05
**Research Context:** The README's Step 3 sets up a NESTED course folder (a visible `canvas-toolbox/` clone, with a short course-root `AGENTS.md` that points at `canvas-toolbox/AGENTS.md`). `AGENTS.md` says FLAT (toolkit files copied to the course root from a hidden `.canvas-toolbox/` clone, one merged `AGENTS.md`) has been the default since 2.0. This document checks, from primary sources only, which instruction files, skills and hooks each AI tool that instructors use in VS Code loads automatically, and what each layout delivers in this repo's code (toolkit v2.26.8, commit `57a03f8`). It ends with a recommendation.

**How to read the citations.** Web sources are linked and were all read on 2026-12-05. These tools change fast, so treat every web claim as true on that date only. Repo citations are `path:line` at commit `57a03f8`. **Inference** marks anything reasoned from code or docs rather than stated or measured. **Docs silent** means the owning source does not say.

---

## Summary

- **Only flat gets the constitution loaded by each tool's own automatic mechanism.** Every tool checked loads a root `AGENTS.md` (or, for Claude Code, a `CLAUDE.md` that is linked to it) at session start. None of them follows a plain-words pointer such as "read `canvas-toolbox/AGENTS.md`" on its own. Claude Code's docs say so outright: with a pointer in words, "Claude sees `AGENTS.md` only if it decides to open the file" ([Claude Code memory](https://code.claude.com/docs/en/memory)). In nested, Codex, Antigravity, Continue and Cline never load the constitution automatically. Copilot and Cursor load it only once the agent works on files inside `canvas-toolbox/`.
- **Claude Code changed under the repo's feet.** Since v2.1.277 it reads `AGENTS.md` directly, and it expands `@path` imports inside both `CLAUDE.md` and `AGENTS.md` ([Claude Code memory](https://code.claude.com/docs/en/memory)). The repo's own knowledge file, measured on Claude Code 2.0.37, says the opposite on both points (`lib/agents/knowledge/agent_instruction_files_knowledge.md:32-34, 87, 96-98`). A one-line `@canvas-toolbox/AGENTS.md` import would make nested work for Claude Code, and only for Claude Code. That needs re-measuring before anything relies on it.
- **Flat has a size problem with Codex.** Codex loads at most 32 KiB of project instructions and cuts a file off at the remaining budget ([Codex AGENTS.md](https://learn.chatgpt.com/docs/agent-configuration/agents-md); `openai/codex` `codex-rs/core/src/agents_md.rs:163-173`). The toolkit's constitution alone is 36,994 bytes (584 lines). In a flat course, Codex stops partway through *Active Context* (around `AGENTS.md:518`). It drops *Domain terms*, *References* and the **whole course section**, which comes last. The FERPA, Canvas-write and one-course sections all fit inside the first 32 KiB.
- **No setup path builds a flat course from an empty folder today.** The README route, `install.sh` and `install.ps1` all build nested. `cb_flatten.py` can clone and flatten, but nothing runs it on a new folder. `cb_init.py` was not built to start flat either (details in §3.5). The v2 plan still lists "Make flat installation the default fresh-install path in `cb_init`" as not done (`docs/proposals/v2-agent-packaging-plan.md:181`). The v2 testing guide holds the README switch until a non-technical user passes Stage 6, and that stage is "Not ready" (`docs/V2_TESTING.md:25, 182-188`).
- **Hooks are the same in both layouts.** `grade_guardian` and the FERPA pre-push hook install at the course root in both. They watch the same tools and paths, and only the script path differs.
- **Recommendation:** make flat the README default, but not yet. First: (1) one setup entry point that builds flat from an empty folder, tested on a fresh Mac and a fresh Windows machine; (2) a shipped constitution well under 32 KiB, so the course section reaches Codex; (3) an update that doesn't need an AI-driven merge every time the toolkit's `AGENTS.md` changes; (4) a re-recorded Step 3 video. Until then, close nested's cheapest gaps. Details in §6.

---

## 1. What each tool loads automatically

### 1.1 Matrix

"Pointer followed?" asks whether a line in the root instruction file that names another file gets that file loaded **without the model deciding to open it**.

| Tool (VS Code) | Root `AGENTS.md` | `AGENTS.md` in a subfolder | `CLAUDE.md` | Skills folders | Pointer followed? | Hooks |
|---|---|---|---|---|---|---|
| **Claude Code** (extension and CLI share settings and memory) | Yes, v2.1.277+. Read only when no `CLAUDE.md`, `.claude/CLAUDE.md` or `CLAUDE.local.md` sits in the working folder or above [M] | Loaded once Claude opens a file in that subfolder with Read, if the subfolder has no `CLAUDE.md` of its own. *Inference:* only while `AGENTS.md` reading is on, so not when a root `CLAUDE.md` exists [M] | Yes. Working folder and every folder above load at launch. Subfolders load on demand [M] | `.claude/skills/` in the working folder and parents up to the repo root. `<subdir>/.claude/skills/` loads "the first time Claude reads or edits a file in that subdirectory" [SK]. `.agents/skills` not mentioned [SK]; measured as not found (`docs/architecture/adr-001-runtime-neutral-agent-packages.md:97`) | **`@path` imports: yes**, inside `CLAUDE.md` and `AGENTS.md`, up to 4 hops. No approval prompt unless the path leaves the working folder [M]. **Words: no** [M] | `.claude/settings.json` "from the session's primary working directory" [ST] |
| **OpenAI Codex** (CLI and extension) | Yes. Walks from the project root (the `.git` folder by default) down to the working folder. With no `.git`, the working folder only [CX]; `agents_md.rs:10-17` | Not loaded. The walk stops at the working folder [CX]; `agents_md.rs:15-18` | No. Other names only through `project_doc_fallback_filenames` [CX] | `.agents/skills` "in every directory from your current working directory up to the repository root"; symlinks followed [CXS]. `.claude/skills` not found (ADR-001:89) | No import syntax documented [CX] | `.codex/hooks.json`, "Trusted project" scope [CXH] |
| **GitHub Copilot** (VS Code, Copilot harness) | Yes: "`.github/copilot-instructions.md` or `AGENTS.md`" [VCI] | Yes: "Discovers `AGENTS.md` at the repository root, working directory, intermediate directories… along paths to files it works with" [VCI] | Copilot harness: not listed. Older Local harness: yes, `chat.useClaudeMdFile` default `true`, deprecated, removed February 2027 [VCS] | `.agents/skills`, `.github/skills`, `.claude/skills` (default of the deprecated `chat.agentSkillsLocations`) [VCS] | No. `chat.includeReferencedInstructions` default `false` [VCS]; "A link doesn't guarantee that the document's contents reach the model" [VCC] | Reads repo `.claude/settings.json`. "Sharing a hook file location does not establish runtime compatibility." Needs a trusted folder [VCH] |
| **Cursor** (see note) | Yes: "project root and subdirectories" [CU] | Yes: "automatically applied when working with files in that directory or its children" [CU] | Docs silent [CU] | Docs silent on that page [CU] | No: an `@file` mention tells the agent "where to look… The file's contents are not inlined" [CU] | Docs silent |
| **Google Antigravity** | Yes: `AGENTS.md`, `GEMINI.md` and `.agents/` in the workspace folder and parents up to the repo root [AG] | **No:** "doesn't search subfolders below the workspace folder… even when the agent reads files in that folder" [AG] | Docs silent [AG] | `.agents/skills/<name>/SKILL.md` [AG] | Docs silent [AG] | `.agents/hooks.json` [AG] |
| **Gemini Code Assist** (VS Code agent mode) | Docs silent on `AGENTS.md`; documents `GEMINI.md` only [GC] | `GEMINI.md` in "subdirectories of your working directory" [GC] | Docs silent | Docs silent | Docs silent | Docs silent |
| **Continue** | Yes, workspace root only, from source: `AGENTS.md`, `AGENT.md`, `CLAUDE.md`, applied always (`continuedev/continue` `core/config/markdown/loadMarkdownRules.ts:10-46`). Docs silent [CO] | Not loaded (root only, same source) | Listed as a fallback in source; see note | Docs silent [CO] | Docs silent | Docs silent |
| **Cline** | Yes: `AGENTS.md` listed as a "Standard format" [CL] | Docs silent [CL] | Docs silent [CL] | `.cline/skills/`, `.clinerules/skills/`, `.claude/skills/`; "enabled by default when discovered" [CLS] | Docs silent | Docs silent [CL, CLS] |

Source keys: [M] [Claude Code memory](https://code.claude.com/docs/en/memory) · [SK] [Claude Code skills](https://code.claude.com/docs/en/skills) · [ST] [Claude Code settings](https://code.claude.com/docs/en/settings) · [CX] [Codex AGENTS.md](https://learn.chatgpt.com/docs/agent-configuration/agents-md) (developers.openai.com/codex/guides/agents-md now redirects here) · [CXS] [Codex skills](https://learn.chatgpt.com/docs/build-skills) · [CXH] [Codex hooks](https://learn.chatgpt.com/docs/hooks) · `agents_md.rs` = [openai/codex `codex-rs/core/src/agents_md.rs`](https://github.com/openai/codex/blob/main/codex-rs/core/src/agents_md.rs), last changed 2026-11-23 · [VCI] [VS Code custom instructions reference](https://code.visualstudio.com/docs/agents/reference/custom-instructions-reference) · [VCC] [VS Code custom instructions](https://code.visualstudio.com/docs/copilot/customization/custom-instructions) · [VCS] [VS Code AI settings reference](https://code.visualstudio.com/docs/agents/reference/ai-settings) · [VCH] [VS Code hooks](https://code.visualstudio.com/docs/agent-customization/hooks) · [CU] docs.cursor.com/context/rules, which now redirects to [docs.grok.com/build/agents-window/rules](https://docs.grok.com/build/agents-window/rules) · [AG] [Antigravity customization discovery](https://antigravity.google/docs/customization-discovery) · [GC] [Gemini Code Assist agent mode](https://docs.cloud.google.com/gemini/docs/codeassist/use-agentic-chat-pair-programmer) · [CO] [Continue rules](https://docs.continue.dev/customize/deep-dives/rules) · [CL] [Cline rules](https://docs.cline.bot/features/cline-rules) · [CLS] [Cline skills](https://docs.cline.bot/features/skills).

### 1.2 Notes the table can't hold

- **Claude Code and the toolkit's shim.** Both layouts install `.claude/CLAUDE.md` as a link to the root `AGENTS.md`, or as a marked copy on Windows (`lib/tools/cb_update.py:186-229`). A `.claude/CLAUDE.md` counts as a `CLAUDE.md`, so Claude reads the shim and not `AGENTS.md` directly [M]. That works in flat. In nested it means Claude reads the **pointer stub** and nothing more. The docs list cases where Claude still can't read `AGENTS.md`: versions before 2.1.277, the built-in plugin turned off, and sometimes the first session after an upgrade [M]. That is a reason to keep some `CLAUDE.md`. But for Windows the docs advise "use the `@AGENTS.md` import instead" of a symlink [M]. The toolkit's Windows copy only refreshes when an update runs (`cb_update.py:220-229`), so an edit to the course section of `AGENTS.md` between updates never reaches Claude on Windows. *Inference from the code, not tested.*
- **The repo's own knowledge file is out of date on Claude Code.** `agent_instruction_files_knowledge.md` says Claude Code does not read `AGENTS.md` and that `@AGENTS.md` "does not expand at project level", measured on 2.0.37 (`:32-34, 78-98`). ADR-001 measured 2.1.270 (`docs/architecture/adr-001-runtime-neutral-agent-packages.md:41`), still before 2.1.277. Its "Nesting buries the file — disproved" finding (`:106-109`) was about whether *any* project `AGENTS.md` loaded. It does not test whether a pointer's *target* loads, which is the question here.
- **Codex truncates; it doesn't skip.** When a file is larger than the budget left, Codex runs `data.truncate(remaining)` and warns "Loaded only {remaining} of {size} bytes…" (`agents_md.rs:163-173`). The default is `32 * 1024` (`codex-rs/config/src/config_toml.rs`, `DEFAULT_PROJECT_DOC_MAX_BYTES`, found by code search). An untrusted project gets no project instructions at all (`agents_md.rs:67`).
- **Copilot's harnesses.** VS Code now separates a "Copilot" harness from a "Local" harness. The Local harness is deprecated and goes away in February 2027 [VCS]. The `chat.useAgentsMdFile` (default `true`), `chat.useNestedAgentsMdFiles` (default `false`) and `chat.useClaudeMdFile` settings apply to Local only [VCS]. Plan around the Copilot harness. Its nested-`AGENTS.md` wording ("along paths to files it works with") suggests on-demand loading but doesn't say so plainly [VCI].
- **Cursor's docs redirect.** docs.cursor.com/context/rules → cursor.com/docs/context/rules → docs.grok.com/build/agents-window/rules. That page calls the product "Grok Build" [CU]. I could not tell from primary sources what that means for the Cursor extension instructors install. Treat the Cursor row as unconfirmed.
- **Continue's loader** checks `AGENTS.md`, `AGENT.md`, `CLAUDE.md` in that order, but the `break` sits inside the loop body after the first check. *Inference from reading the code:* only `AGENTS.md` is ever tried (`loadMarkdownRules.ts:26-46`). Both layouts have a root `AGENTS.md`, so this doesn't change anything here.
- **Gemini Code Assist** is not the README's recommended Google route. The README points to the Antigravity extension (`README.md:70`). The Gemini Code Assist page itself recommends Antigravity CLI [GC]. Neither layout gives Gemini Code Assist the constitution unless a `GEMINI.md` is added.

---

## 2. The agents.md standard

From [agents.md](https://agents.md/), read 2026-12-05:

- **Nesting:** "Place another AGENTS.md inside each package." "Agents automatically read the nearest file in the directory tree, so the closest one takes precedence."
- **Conflicts:** "The closest AGENTS.md to the edited file wins; explicit user chat prompts override everything."
- **Format:** "AGENTS.md is just standard Markdown." There are no required fields.
- **Imports or references:** the standard says nothing about one `AGENTS.md` pulling in another file.
- **Size:** no guidance.
- **Supported tools listed:** Codex, Cursor, VS Code, the Copilot coding agent, Gemini CLI, Windsurf, and others. Claude Code, Cline, Continue and Antigravity are **not** on the list, though their own docs or source now read `AGENTS.md` (§1).

**What this means for nested.** The standard's nesting model is "closest to the *edited file* wins". It is built for a subproject's rules applying while you work *in* that subproject. A nested `canvas-toolbox/AGENTS.md` is in the wrong place for that model: the instructor works on course files at the root and in `course/` and `grading/`, never inside `canvas-toolbox/`. So even the tools that load nested files on demand (Claude Code, Copilot, Cursor) apply the constitution exactly where the course work isn't happening. Its content is also the toolkit repo's *own* `AGENTS.md`: maintainer sections such as *Git & versioning* and *Repo structure* sit next to the constitution.

---

## 3. What each layout gets in this repo

### 3.1 Instruction files

| | Nested (README route) | Flat (`cb_flatten.py`) |
|---|---|---|
| Course-root `AGENTS.md` | Stub written by `cb_init.py` step 12 (`lib/tools/cb_init.py:1019-1035`): frontmatter, a "See [canvas-toolbox/AGENTS.md]" link (`:1030`), then `default_course_content(flat=False)` (`lib/tools/merge_cleanup.py:113`). The constitution is pointed to in words, inside backticks (`lib/tools/sync_grading_protocol.py:45-50`), so it is not an import | Toolkit `AGENTS.md` verbatim, then a marked course section (`lib/tools/cb_flatten.py:799-831`; markers at `merge_cleanup.py:71-72`) |
| `.claude/CLAUDE.md` | Link to the stub (`cb_init.py:1044-1051`) | Link to the merged file (`cb_flatten.py:1173-1180`) |
| Constitution at session start | Claude Code: pointer only. Every other tool: pointer only, or on demand inside `canvas-toolbox/` (§1) | Every tool in §1 except Gemini Code Assist. Codex gets the first 32 KiB |
| Size | Stub is small | ≥ 36,994 bytes before any course content. `merge_cleanup.py` warns at 800 lines and fails at 1,200 (`:74-75`), calling 1,200 the "auto-include limit". None of the docs above names a 1,200-line limit. The limit that bites is Codex's 32 KiB |

### 3.2 Hooks

| | Nested | Flat |
|---|---|---|
| `grade_guardian` (PreToolUse) | `<course>/.claude/settings.json`, command `$CLAUDE_PROJECT_DIR/canvas-toolbox/lib/tools/grade_guardian.py` (`lib/tools/grade_guardian.py:1561-1562`). Installed by `cb_init` step 14 only if that script exists (`cb_init.py:1154-1198`, check at `:1168`), and by `cb_update` (`cb_update.py:313-339, 850`) | Same file, command `$CLAUDE_PROJECT_DIR/lib/tools/grade_guardian.py` (`toolkit_subdir=""`, `cb_flatten.py:730-760`) |
| What it watches | Matcher `Bash\|Write\|Edit\|Read\|Grep\|Glob` (`grade_guardian.py:1532`). Local-only path patterns are regexes that don't depend on where the toolkit lives (`:180-`), plus the course's `.claude/local_only.txt`, read from `CLAUDE_PROJECT_DIR` (`:207, 243`). The same in both layouts | Same |
| Missing script | Fails open, `exit 0` (`grade_guardian.py:1546-1548`) | Same |
| FERPA pre-push | `.git/hooks/pre-push` at the course root. Body runs `$(git rev-parse --show-toplevel)/canvas-toolbox/lib/tools/ferpa_pre_push.py` (`lib/tools/ferpa_pre_push.py:277`). Installed by `cb_update` only (`cb_update.py:875-884`). **A fresh `cb-init` doesn't install it** (no call in `cb_init.py`) | Same hook with an empty subdir (`cb_flatten.py:713-727`). Installed on every `cb_flatten --apply` |
| Course folder not a git repo | Neither layout runs `git init` on the course folder, and the README's empty folder isn't a repo. `ensure_pre_push_hook` then returns `no-git` (`ferpa_pre_push.py:303-304`) | Same |

**What the hooks cover outside Claude Code.** `grade_guardian` installs only into `.claude/settings.json`. Copilot reads that file's hooks [VCH], but VS Code says shared location ≠ compatibility. The hook's command line depends on `$CLAUDE_PROJECT_DIR`. *Inference:* if Copilot doesn't set that variable, the path becomes `/lib/tools/grade_guardian.py`, the file test fails, and the hook quietly allows everything (`grade_guardian.py:1561-1567`). This is the same in both layouts, so it doesn't decide the question, but it is worth measuring. The allow-learning hook also writes `.codex/hooks.json` when a `.codex/` folder exists (`lib/tools/allow_learning.py:300-306`).

### 3.3 Skills and runtime adapters

`generate_adapters.py` copies the canonical `skills/` into `.agents/skills/` and `.claude/skills/` in the **toolkit repo** (`lib/tools/generate_adapters.py:43-44`). All three trees are tracked (9 skills each).

| | Nested | Flat |
|---|---|---|
| Fresh `cb-init` | **No skills at the course root.** `cb_init.py` never creates them (it imports only the shim from `cb_update`, `:1047`). Claude Code can still pick up `canvas-toolbox/.claude/skills/` once it reads a file in that folder [SK] | Every tracked file under `skills/`, `.claude/skills/` and `.agents/skills/` is copied as real files (`distribution/manifest.yaml:41-49`; `cb_flatten.py:392-438`) |
| After `cb_update --apply` | `.claude/skills/<s>` symlinks into the clone, or marked copies on Windows (`cb_update.py:92-149`), for the **8** skills in `SKILLS` (`:88`). `scheduled-peer-review` is left out. **No `.agents/skills/` is ever made**, so Codex and Antigravity get no skills in nested | All 9, in both folders |
| Who sees them | Claude Code, Copilot, Cline (`.claude/skills`) | Claude Code, Copilot, Cline (`.claude/skills`); Codex, Copilot, Antigravity (`.agents/skills`) |

### 3.4 Updates

- **Nested, `git pull` by hand inside `canvas-toolbox/`:** tool code, the guardian and symlinked skills move at once. Windows skill copies and the shim copy don't, and pointer blocks and hooks aren't refreshed. That is the reason `cb_update` exists (`cb_update.py:1-26`).
- **Nested, `cb_update.py --pull --apply`:** checks clone health, runs `git pull --ff-only` in the clone, then restarts itself (`cb_update.py:791-808`). It then refreshes skill links, `.gitignore` lines, the shim, the pointer block, the guardian, allow rules, the local-only pattern file, pre-push and the token file. Its closing reminder still tells the agent to `cd canvas-toolbox && git pull` (`:953`).
- **Flat:** `cb_update.py` sees `.canvas-toolbox/` and hands off to `cb_flatten.main()` (`cb_update.py:761-786`). `cb_flatten --pull --apply` runs `git pull --ff-only` in the hidden clone (`cb_flatten.py:1043-1056`). It then resolves the allowlist (`:317`), copies and deletes files (`:392-438`; a course file that collides gets a `.pre-flatten-backup`), rewrites its exact-path `.gitignore` block, runs the `AGENTS.md` step, the hooks and the shim, and finishes with a verification report that exits 2 on any failure (`:1193-1200`). A plain `git pull` inside `.canvas-toolbox/` changes nothing at the course root until a flatten runs. The clone must stay pristine or the update refuses (`:381, 1032-1036`).
- **Cost of the flat `AGENTS.md` step on every update.** Whenever the toolkit half differs from the clone's `AGENTS.md`, the course file moves to `AGENTS.merge.md` and a bare constitution takes its place (`cb_flatten.py:776-831`). The agent is then told to curate the course content back in and run `merge_cleanup.py` (`:1127-1131`). No skill file carries that "merge skill": it is the printed instruction. Until the merge happens, the course section is out of the loaded file. Since 2026-11-01, 26 of 144 commits on `main` touched `AGENTS.md` (`git log --since=2026-11-01`). So in practice most updates would trigger a merge that needs AI judgment, even in a course that never edited its section.

### 3.5 Can anything build a flat course from an empty folder today?

**No.** The README route clones into `canvas-toolbox/` and runs `canvas-toolbox/bin/cb-init` (`README.md:93`). That makes `detect_course_context()` return nested (`cb_init.py:170-193`). `scripts/install.sh` and `install.ps1` also clone into `./canvas-toolbox` and run `cb_init.py --yes` from inside it (`scripts/install.sh:44, 137, 159`; `scripts/install.ps1:31, 97, 118`).

What a flat bootstrap would need, read from the code (none of this was run):

1. **Something has to clone and run the first flatten.** `ensure_clone()` can clone into `<course>/.canvas-toolbox` (`cb_flatten.py:377-385`), but `cb_flatten.py` must already be on disk to call it. The likely route: `git clone` into `.canvas-toolbox/`, then `uv run --project .canvas-toolbox python .canvas-toolbox/lib/tools/cb_flatten.py --course-root . --apply`. The hidden clone's own `.venv/` and `__pycache__/` are covered by the toolkit's `.gitignore` (`.gitignore:71-74`), so the pristine check should still pass. *Inference.* With no course `pyproject.toml`, flatten writes a minimal one (`cb_flatten.py:465-499`).
2. **Running `cb-init` from inside the hidden clone would go wrong.** `REPO_ROOT.name` would be `.canvas-toolbox`, so `detect_course_context()` treats the clone as the course root (`cb_init.py:180-182`). The `.env` and course files would land inside the clone and make it dirty. Setup has to run from the course root after the flatten.
3. **`cb_init` step 7 at a flat course root.** It runs `uv run pre-commit install` in `REPO_ROOT` (`cb_init.py:802-818`). In flat, that is the course folder, which the README route doesn't make a git repo. *Inference:* `pre-commit install` fails outside a repo, and a failed step stops setup (`cb_init.py:1312-1322`) unless the instructor declined the prompt. In nested the same step runs inside the toolkit clone, which is a repo.
4. **`cb_init` step 14 in flat** prints "grade-guardian hook skipped — no vendored canvas-toolbox/…" (`cb_init.py:1168-1172`), even though `cb_flatten` already installed the hook. That message is wrong in flat and could lead an agent to report the hook missing.
5. **Windows `.env` template (found by reading).** `scaffold/.env.example` is the repo's only tracked symlink (mode `120000`, target `../.env.example`). Flat writes the course `.env` stub from `course_root/scaffold/.env.example` (`cb_flatten.py:691`). Git on Windows checks a symlink out "as a plain text file unless `core.symlinks` is enabled" [M]. *Inference:* the flattened file would then hold the text `../.env.example`, and `env_stub_content()` would write that one line as the `.env` (it only falls back when the file is empty, `cb_init.py:267-293`). Nested reads the real `.env.example` at the clone root and isn't affected.

### 3.6 Migration for existing nested courses

`migrate_nested_to_flat.py` exists and has been rehearsed on macOS and Windows 11 (`docs/V2_TESTING.md:82-121`). Its order: a local clone of `canvas-toolbox/` into `.canvas-toolbox/` (`:180`), removal of the old skill symlinks and copies so the copy doesn't write through them (`:210`) and of the shim (`:237`), `cb_flatten`'s own sync and `AGENTS.md` step, replacement of a guardian hook that still points into `canvas-toolbox/` (`:264`), verification, and only on a separate `--finalize` the deletion of the old folder (`:332`; Windows read-only pack files handled at `:103`). `--rollback` covers both before and after finalize (`:363`). One real course folder checked for layout only, by listing its top level, is nested.

---

## 4. Risks and costs of switching the README to flat

| Risk | What breaks or costs | Evidence |
|---|---|---|
| No bootstrap | The README can't name a flat route today. Writing one means the clone, flatten and setup order plus fixes for §3.5 items 3–5 | §3.5; `v2-agent-packaging-plan.md:181` |
| The repo's own gate | `V2_TESTING.md` says the README switch waits until a non-technical user passes setup on fresh macOS and Windows. Stage 6 is "Not ready", and the table was last updated 2026-09-15 | `docs/V2_TESTING.md:14, 23-25, 182-188` |
| Contradicting docs either way | The README warns that 2.0 is "under development on `feat/v2-agent-packaging`" and not for installs (`README.md:15-20`). `AGENTS.md` calls flat the "current default" (`AGENTS.md:423`). The version is 2.26.8. One of the two is wrong whichever layout wins | as cited |
| Step 3 video | `README.md:91` links a video that shows the nested prompt. A flat prompt would contradict it until it is re-recorded | `README.md:91-93` |
| Codex 32 KiB | Flat Codex users lose the course section and the tail of the constitution, with only a warning in Codex | §1.2; `AGENTS.md` 36,994 bytes |
| Merge on most updates | Most updates swap the course section out until an AI merge runs and `merge_cleanup.py` passes | §3.4 |
| Windows | Symlinked skills don't apply in flat (real copies are made), which removes one Windows risk. Still open: the `.claude/CLAUDE.md` copy going stale between updates (§1.2), the `.env.example` symlink (§3.5), and Windows-only bugs already found once in this path (cp1252 decoding, read-only pack files; `V2_TESTING.md:97-109`). The `.gitattributes` `* text=auto` setting means CRLF checkouts on Windows. *Inference:* `merge_cleanup` compares text read in universal-newline mode on both sides, so line endings shouldn't break the byte-identical check | as cited; `.gitattributes:1-3` |
| Paths | Flat paths are shorter (no `canvas-toolbox/` prefix). No new long-path risk found | — |
| Course folder clutter | Flat puts ~280 toolkit files (all gitignored by exact path) next to course files. VS Code's file tree gets busier for a non-technical user. Nested shows one folder plus a second git repo in Source Control | `V2_TESTING.md:92`; `cb_flatten.py:226-275` |
| Existing nested courses | Nothing forces a move. `cb_update` keeps serving nested and hands flat to `cb_flatten`. Migration is one course at a time with `--finalize` as a separate step | §3.6; `cb_update.py:761-786` |
| Update route for instructors | Unchanged words: "update the toolkit" runs `cb_update.py --pull --apply` in both layouts (`AGENTS.md:429`). Flat adds the merge step | §3.4 |

---

## 5. What the evidence says about the maintainer's two reasons

1. **"Flat exists so the constitution is actually read."** Confirmed, and it holds more widely than the repo's own record says. In nested, no tool loads the constitution from a pointer in words. Four of the seven never load it automatically, and the other three only once the agent works inside `canvas-toolbox/` (§1, §2). In flat, every tool that reads a root `AGENTS.md` gets it, apart from Codex's truncation.
2. **"Nested keeps course files outside the toolkit for easy updates."** Partly true. Nested updates are a `git pull` plus a refresh. Flat updates are a pull plus a copy, and in practice an AI merge most times. But flat's hidden clone keeps the toolkit's git history apart from the course too (`cb_flatten.py` header, lines 15-24), and its exact-path `.gitignore` block keeps toolkit files out of the course's commits. The extra cost of flat updates comes from the merge step, not from the layout.

---

## 6. Recommendation

**Flat should become the default for new course folders, but switching the README now would ship a route that doesn't exist yet.** Do these first, in order:

1. **One setup entry point that builds flat from an empty folder.** Fix the step 7 behavior in a course folder that isn't a git repo, the step 14 message, and the `.env.example` symlink (§3.5). Then run the v2 guide's Stage 6 test on a fresh Mac and a fresh Windows machine.
2. **Fit the shipped constitution under Codex's 32 KiB with room for the course section.** The maintainer-only sections (*Git & versioning*, *Repo structure & consumer model*, *Active Context*; `AGENTS.md:366-442, 503-558`) are about developing the toolkit, not working in a course. *Active Context* is also where most `AGENTS.md` edits land. Moving them out of what courses receive shrinks the file and cuts merge churn at the same time. Because `merge_cleanup` requires the toolkit half to match the clone byte for byte, this means either trimming the toolkit's `AGENTS.md` itself or shipping a separate course-facing constitution file.
3. **Make an unchanged course section survive an update without an AI merge.** For example, re-splice the existing marked section onto the new constitution, and call for the AI merge only when the instructor asks or the gate fails.
4. **Re-record the Step 3 video**, and fix the README's "under development" box and `AGENTS.md`'s "current default" line in the same PR.

**Until then, keep the README on nested and close its cheapest gaps:**

- Have `cb-init` create the course-root skills (both `.claude/skills/` and `.agents/skills/`) and the pre-push hook, instead of waiting for the first `cb_update`.
- Turn the pointer into an import, `@canvas-toolbox/AGENTS.md`, outside backticks, for Claude Code. This helps only Claude Code. Measure it on the current version first, because the repo's earlier measurement contradicts the docs.

---

## 7. Open questions

1. **Claude Code, current version:** does `@canvas-toolbox/AGENTS.md` expand inside a course-root `AGENTS.md` or `.claude/CLAUDE.md`? Docs (2026-12-05) say yes; the repo measured no on 2.0.37. Would a one-line `.claude/CLAUDE.md` containing `@../AGENTS.md` beat the symlink-or-copy shim on Windows?
2. **Codex extension in VS Code:** does a course folder count as a trusted project? An untrusted project gets no `AGENTS.md` at all (`agents_md.rs:67`). Would a `.codex/config.toml` raising `project_doc_max_bytes` be honored for a trusted course, and is that a better fix than trimming?
3. **Copilot running `grade_guardian`:** Copilot reads `.claude/settings.json` hooks. Does it set `CLAUDE_PROJECT_DIR`, and does the guardian parse its payload? If not, the hook is quietly inert under Copilot in both layouts.
4. **Copilot nested `AGENTS.md`:** loaded only while working on files in that folder, or always? The docs' wording leans one way but doesn't say.
5. **Antigravity VS Code extension:** does it use the same discovery as the Antigravity app? Its page doesn't cover extensions.
6. **Cursor:** what the redirect of its rules docs to a "Grok Build" page means for the VS Code-family Cursor product instructors use.
7. **Cline:** whether it reads nested `AGENTS.md`, and whether it runs any hooks. The docs are silent on both.
8. **Git at the course root:** neither layout makes the course folder a repo, so the FERPA pre-push hook can't install on a fresh README setup in either layout. Should setup offer `git init` for the course folder? The README warns only against `git init` for the toolkit.

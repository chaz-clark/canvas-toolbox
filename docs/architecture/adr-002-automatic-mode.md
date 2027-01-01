# ADR-002: Automatic mode

**Status:** accepted  
**Date:** 2026-12-09  
**Spec:** #780 (decision 3) · **Tickets:** #783 (Claude Code), #784 (Codex)

## Context

Since 2.20.0 (#413), every run of a tool that changes Canvas asks the instructor with a permission prompt only they can click. That's the toolkit's main safeguard against an agent changing a course on its own judgment. In real use it costs a lot: one instructor's grading folder showed 48 prompts in a few sessions, every one of them a change they had just asked for in chat (grade corrections, letter comments, posting grades, quiz fixes). Clicking through that many prompts trains people to click without reading, which defeats the purpose. The instructor asked for an "automatic mode like other agents have, cautioned but can be turned on".

Options considered:
1. **Keep every click.** Safe on paper, but the clicks stop being read.
2. **Allow rules for Canvas-writing tools.** Rejected: a rule allows every run, with no limit and no tie to what the instructor said. (In Codex, #784 uses allow rules after all, but only behind a hook that limits them to one change per message and a pass the tool checks; see Consequences.)
3. **Automatic mode, scoped.** The instructor turns it on per course with a click. The hook then allows one Canvas change per instructor message, so each change still follows something the instructor said.

## Decision

Option 3.

- **Per course folder**, never computer-wide. The switch lives in the course's `.git/` folder. Turning it on is a permission prompt only the instructor can click, and it warns what it means. Turning it off needs no click. There's no expiry.
- **One Canvas-changing run per turn** (between two instructor messages). The agent still describes the change and waits for a plain yes in chat. The hook counts Canvas-changing runs since the instructor's last message in the conversation. The first runs without a click; a second, or a command with two changes, asks.
- **Fails closed.** Only one plain run of one toolkit tool can be allowed: no shell operators, loops, substitutions or redirects anywhere in the command, and nothing before the tool but `uv run` and its options. Only a message Claude Code marks as the human's starts a turn; a sub-agent's report, a reminder or a summary never does, and a transcript without those marks asks. A sub-agent or any other tool run in the turn means it asks, since that work isn't in the transcript the hook reads. The first change of a session asks until the "automatic mode is on" notice has shown up once.
- **Never covered:** updating AI-drafted grades and comments (grader_push's review and update steps, and sending staged comments), comments sent as the instructor's own words, with no disclosure tag (only they can say they wrote them; #1163, #1175), a change outside Canvas, turning the switch on, and anything the hook can't check, such as an unreadable conversation or an error in the check. These keep their prompt.
- **Everything else still runs:** the course check, the review gate, the never-back-to-back rule (#610), and every refusal.
- **The safety hook guards the switch:** a direct write to the switch file is refused, so only the tool, through the instructor's click, turns it on. A write using its name built from pieces is refused too, as is editing the switch tool or Codex's hook with any tool (#817). A text check is a speed bump, not a wall: an agent set on getting round it still could, and the rule that it never does stays in the constitution.
- **Every tool that loads the course settings says it's on**, so each session hears it and the agent tells the instructor.

## Consequences

- This relaxes "every run that changes Canvas asks with a click" for instructors who opt in. Once people rely on it, it's hard to take back; that's why this record exists.
- "One per message" depends on reading the conversation file, whose format Claude Code doesn't promise. If it can't be read, the change asks. The cost of a format change is more clicks, not silent changes.
- The agent's honesty in chat matters more: the hook confirms that the instructor wrote something, not what they agreed to. The AGENTS.md rule, "say what will change, wait for a plain yes", is what keeps the click and the yes the same thing.
- **Codex (#784)** uses the same switch. Its hooks can deny but not ask, so when the switch is on, the course's rules allow the tools automatic mode covers, and a hook (`automatic_codex.py`) allows one change per instructor message. It notes the turn id Codex gives the instructor's message (UserPromptSubmit) and denies a change in any other turn (a sub-agent's, or one it can't place), a second change in the turn, or anything but one plain run of one tool, with a reason telling the agent to describe the change and wait for a yes. It doesn't read Codex's conversation file, whose format changes between versions. Codex doesn't run grade_guardian, so the same hook refuses writes to the switch and its notes, and the shell commands grade_guardian's `shell_refusal` refuses: showing a local-only file or a token, saving over the safeguards' own files, a grade sent around the toolkit. Its check of the order of grading steps (`sequence_refusal`) runs only in Claude Code. **Why allow rules, not none (found in a live check on a sandbox course):** a run that no rule matches stays inside Codex's sandbox, where the toolkit can't open uv's package cache or reach Canvas, so nothing went through; Codex's allow rules run the command outside the sandbox without asking. **The trade-off:** an allow rule doesn't depend on the hook, so if the hook stopped running (untrusted later, its file moved, no Python), the covered tools would run unlimited. So each change the hook allows leaves a one-use pass for the exact tool invocation, good for two minutes, and every tool started by Codex with automatic mode on refuses a change without one. If the hook isn't running, nothing reaches Canvas. When the approved run hands part of its change to another toolkit tool (`STARTS`), it passes on a secret that works only for tools that run started and ends with it, so the tools it is known to start go through and nothing else does (#1159).
- **Every Codex session in a course folder is told to run the toolkit outside the sandbox** (SessionStart, on or off): even a run the instructor approves can stay in the sandbox and stop before doing anything. That's how, in the live check, turning automatic mode off first failed and left it on.
- **Who answers in Codex (#1049).** Codex can send approval requests to its own AI reviewer, or to nobody. So turning automatic mode on, and the changes it doesn't cover, are refused in Codex unless the request goes to the instructor. What automatic mode covers isn't asked about, so its own rule applies unchanged.
- Codex reads its rules only when it starts. Turning automatic mode on takes effect at the next start, which is harmless (Codex keeps asking until then). Turning it off would leave sessions already open with rules that don't ask, so the hook denies their changes to Canvas until Codex restarts.

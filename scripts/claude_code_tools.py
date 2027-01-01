#!/usr/bin/env python3
"""claude_code_tools.py: notice a Claude Code tool the safeguards don't know.

The safeguards (lib/tools/grade_guardian.py) are told about a call only when its tool is in
HOOK_MATCHER, so a new tool that runs commands or shows files would pass unchecked. This reads the
list of tools in Claude Code's public docs and fails when one is in neither HOOK_MATCHER nor
NO_CHECK. CI runs it on a PR that changes the version. When it fails: read what the new tool does,
then add it to the safeguards, or to NO_CHECK if it can't be pointed at a file of the course or
given a command to run.

If the docs can't be read, it says so and passes: a release doesn't wait for another site.

    uv run python scripts/claude_code_tools.py
"""
from __future__ import annotations

import re
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib" / "tools"))
from grade_guardian import HOOK_MATCHER  # noqa: E402

DOCS = "https://code.claude.com/docs/en/tools-reference.md"
# They ask, plan, schedule, message, look on the web or list things. Agent, Skill, Workflow and REPL
# start other tools, and each of those calls is checked by itself. LSP answers questions about code,
# TaskOutput shows what an already checked command printed, and ShareOnboardingGuide sends ONBOARDING.md only.
NO_CHECK = set("""
Agent AskUserQuestion CodeHost CronCreate CronDelete CronList EndConversation EnterPlanMode EnterWorktree
ExitPlanMode ExitWorktree ListAgents ListConnectors ListMcpResourcesTool ListPlugins ListSkills LSP McpEvents
propose_skills PushNotification ReadMcpResourceTool ReadNotifications RemoteTrigger REPL ReportFindings
ScheduleWakeup SearchMcpRegistry SearchPlugins SearchSkills SendFeedback SendMessage ShareOnboardingGuide Skill
SubagentHandback SuggestConnectors SuggestPluginInstall SuggestSkills TaskCreate TaskGet TaskList TaskOutput
TaskStop TaskUpdate TodoWrite ToolSearch WaitForMcpServers WebFetch WebSearch Workflow
""".split())


def tools(page: str) -> set[str]:
    """The names in the docs' table of tools: its first column."""
    table = re.search(r"^\| *Tool *\| *Description.*\n((?:\|.*(?:\n|$))+)", page, re.M)
    return set(re.findall(r"^\| *`(\w+)`", table.group(1), re.M)) if table else set()


def unknown(page: str) -> list[str]:
    return sorted(tools(page) - set(HOOK_MATCHER.split("|")) - NO_CHECK)


def main() -> int:
    try:
        request = urllib.request.Request(DOCS, headers={"User-Agent": "canvas-toolbox-docs-check"})
        with urllib.request.urlopen(request, timeout=30) as answer:
            page = answer.read().decode("utf-8", "replace")
    except OSError as exc:
        print(f"::warning::Claude Code's tools weren't compared: its docs didn't load ({type(exc).__name__}).")
        return 0
    if "Bash" not in tools(page):
        print(f"::error::The list of tools wasn't found in {DOCS}. Its layout changed: update tools() here.")
        return 1
    if new := unknown(page):
        print(f"::error::Tools the safeguards don't know: {', '.join(new)}. See {DOCS}, then the top of "
              "scripts/claude_code_tools.py.")
        return 1
    print(f"All {len(tools(page))} of Claude Code's tools are known to the safeguards.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

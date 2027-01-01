#!/usr/bin/env python3
"""Did a practice check in Codex run the tools a PR changes? (retro of 3.2.37)

In one check Codex did the job with another tool, so the new code never ran, and only its
log showed it. This reads Codex's logs for one practice folder and lists the changed tools
that ran, with their options, and the ones that never did. A changed tool that never ran
wasn't tried: say so in the PR, or check again.

  uv run python scripts/codex_ran.py --folder <practice folder> [--base origin/main] [--sessions <folder>]

A safeguard isn't run as a command, so it's counted by what it refused. Codex's log says nothing
of the other hooks: look for their effect in the check.

It prints tool names and options only, never values or what a tool said. Exit codes: 0 every
changed tool ran, or is a safeguard that refused something or a hook the log can't show · 1 one never did · 2 nothing to compare.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# A run, not a look at the file: the path comes right after Python
_RUN = re.compile(r"\bpy(?:thon3?)?\s+\S*lib/tools/(\w+\.py)([^\n;&|]*)")
_OPTION = re.compile(r"(?<!\S)--[a-z][a-z0-9-]*")


# grade_guardian is Claude Code's hook; Codex's uses its checks.
_SAFEGUARDS = {"automatic_codex.py", "grade_guardian.py"}
_SILENT = {"allow_learning.py", "update_reminder.py"}


def runs(log: str, folder: Path) -> list[tuple[str, tuple[str, ...]]]:
    """(tool, its options) for every run that finished, in a log of a session in `folder`."""
    lines = [json.loads(line) for line in log.splitlines() if line.strip()]
    if not lines or Path(str((lines[0].get("payload") or {}).get("cwd"))).resolve() != folder.resolve():
        return []
    asked, found = {}, []
    for line in lines:
        item = line.get("payload") or {}
        kind, call = str(item.get("type")), item.get("call_id")
        if kind.endswith("_call"):
            asked[call] = str(item.get("input") or item.get("arguments") or "")
        elif kind.endswith("_call_output") and "Script completed" in json.dumps(item.get("output")):
            for tool, rest in _RUN.findall(asked.get(call, "")):
                found.append((tool, tuple(_OPTION.findall(rest))))
    return found


def refusals(log: str, folder: Path) -> int:
    """How many commands Codex's hook refused, in a log of a session in `folder`."""
    lines = [json.loads(line) for line in log.splitlines() if line.strip()]
    if not lines or Path(str((lines[0].get("payload") or {}).get("cwd"))).resolve() != folder.resolve():
        return 0
    return sum(str((line.get("payload") or {}).get("type")).endswith("_call_output")
               and "Script error:\\nCommand blocked by PreToolUse hook" in json.dumps(line["payload"].get("output"))
               for line in lines)


def changed_tools(base: str) -> list[str]:
    """Tools this branch changes that can be run by themselves."""
    names = subprocess.run(["git", "diff", "--name-only", "--diff-filter=d", f"{base}...HEAD", "--", "lib/tools"],
                           cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()
    return [Path(n).name for n in names if n.endswith(".py") and "__main__" in (ROOT / n).read_text(encoding="utf-8")]


def report(changed: list[str], ran: list[tuple[str, tuple[str, ...]]], refused: int = 0) -> tuple[str, int]:
    out, missed = [], 0
    for tool in changed:
        if tool in _SAFEGUARDS and refused:
            out.append(f"refused  {tool}: {refused} command(s)")
            continue
        if tool in _SILENT:
            out.append(f"hook     {tool}: the log can't show it; look for its effect")
            continue
        ways = list(dict.fromkeys(" ".join(options) or "(no options)" for name, options in ran if name == tool))
        missed += not ways
        out += [f"ran      {tool}: {way}" for way in ways] or [f"NEVER RAN  {tool}"]
    if missed:
        out.append(f"{missed} changed tool(s) never ran in this check. They weren't tried: say so in the PR, or check again.")
    return "\n".join(out), 1 if missed else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--folder", required=True, type=Path, help="the practice course folder Codex was opened in")
    ap.add_argument("--base", default="origin/main", help="what the branch is compared with")
    ap.add_argument("--sessions", type=Path, default=Path.home() / ".codex" / "sessions", help="Codex's logs")
    args = ap.parse_args(argv)
    changed = changed_tools(args.base)
    if not changed:
        print("This branch changes no tool that runs by itself. Check by hand that its change was used.")
        return 2
    logs = [log.read_text(encoding="utf-8", errors="replace") for log in sorted(args.sessions.rglob("*.jsonl"))]
    ran = [run for log in logs for run in runs(log, args.folder)]
    refused = sum(refusals(log, args.folder) for log in logs)
    if not ran and not refused:
        print("No finished tool run was found in Codex's logs for that folder.", file=sys.stderr)
        return 2
    text, code = report(changed, ran, refused)
    print(text)
    return code


if __name__ == "__main__":
    raise SystemExit(main())

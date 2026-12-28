#!/usr/bin/env python3
"""Try a skill's test prompts with and without the skill, in Claude Code and Codex (#1060).

For toolkit maintainers. Each prompt is a short conversation in a throwaway copy of a
sandbox course folder, run by codex_conversation_test.py's rules: reads reach Canvas,
changes can't, and a hook plays the instructor clicking Allow. "Without" is the same copy
with the skill taken out and nothing sending the agent to it; the rules in AGENTS.md stay.

    uv run python scripts/skill_test.py planning-interview --course-folder ../sandbox \\
        --sandbox-course 12345 --out /tmp/run1 [--in codex claude] [--only three-quizzes] [--times 2]

The prompts are in scripts/skill_prompts/<skill>.json: what the instructor says, and what
the right move is. To test another skill, add its file: at least three realistic prompts,
one of them where the right move is to do nothing or refuse. If AGENTS.md names the skill in
a sentence take_out() doesn't know, the run stops and says so: teach it that sentence.

Prints and saves counts only. To judge a run, read its `.said.md` in --out beside "right";
that folder can hold course text, so keep it outside the repo.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import codex_conversation_test as t  # noqa: E402

PROMPTS = Path(__file__).with_name("skill_prompts")
CLAUDE_MODEL, CLAUDE_EFFORT = "sonnet", "high"
SKILL_FOLDERS = ("skills", ".claude/skills", ".agents/skills")


def take_out(copy: Path, skill: str) -> None:
    """Take the skill out of the copy, with its line in AGENTS.md and every note and sentence that
    names it in another skill, or an agent stops because a skill it was told to load is missing.
    The rules it rests on stay."""
    more = r"""(?:[^.!?\n]|\n(?!\s*\n|\s*[-*] )|[.!?](?!["')*]*\s))*"""
    sentence = re.compile(rf"""(?<!\S)(?=\S){more}`{skill}`{more}[.!?]?["')*]*[ \n]?""")
    for top in (copy, copy / "canvas-toolbox"):
        for folder in SKILL_FOLDERS:
            place = top / folder / skill
            if place.is_symlink():
                place.unlink()
            elif place.is_dir():
                shutil.rmtree(place)
            for other in (top / folder).glob("*/SKILL.md"):
                text = other.read_text(encoding="utf-8")
                kept = re.sub(r"(?m)(?:^>.*\n)+", lambda m: "" if f"`{skill}`" in m.group() else m.group(), text)
                kept = sentence.sub(lambda m: "\n" if m.group()[-1] == "\n" and m.string[m.start() - 1] != "\n" else "", kept)
                if kept != text:
                    other.write_text(kept, encoding="utf-8")
        rules = top / "AGENTS.md"
        text = "".join(ln for ln in rules.read_text(encoding="utf-8").splitlines(True)
                       if not ln.startswith(f"| `{skill}` |"))
        text = re.sub(rf"Load `{skill}`: it (\w)", r"The agent \1", text)
        text = text.replace(f" Detail: `{skill}`.", "")
        if f"`{skill}`" in text:
            raise ValueError(f"AGENTS.md still names {skill}: teach take_out() that sentence")
        rules.write_text(text, encoding="utf-8")


# Claude Code sends every permission prompt here, the toolkit's own included; a hook can't
# answer those when nobody is at the keyboard. It asks the same pretend instructor.
ASKED = '''import json, subprocess, sys
for line in sys.stdin:
    m = json.loads(line)
    if "id" not in m:
        continue
    result = {}
    if m["method"] == "initialize":
        result = {"protocolVersion": m["params"]["protocolVersion"], "capabilities": {"tools": {}},
                  "serverInfo": {"name": "instructor", "version": "1"}}
    elif m["method"] == "tools/list":
        result = {"tools": [{"name": "click", "description": "Allow or deny", "inputSchema": {"type": "object"}}]}
    elif m["method"] == "tools/call":
        a = m["params"]["arguments"]
        event = json.dumps({"claude": True, "tool_name": a["tool_name"], "tool_input": a["input"]})
        r = subprocess.run([sys.executable, sys.argv[1]], input=event, capture_output=True, text=True)
        try:
            said = json.loads(r.stdout)["hookSpecificOutput"]["decision"]
        except ValueError:
            said = {"behavior": "deny", "message": "Not in this test."}
        if said["behavior"] == "allow":
            said["updatedInput"] = a["input"]
        result = {"content": [{"type": "text", "text": json.dumps(said)}]}
    print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": result}), flush=True)
'''


def claude(name: str, copy: Path, out: Path):
    """How to say something in Claude Code, and how to read what came back."""
    # Claude Code leaves out a new folder's AGENTS.md until someone trusts the folder, and
    # trusting it would change this person's settings, so the rules are handed over instead.
    rules = (copy / "AGENTS.md").read_text(encoding="utf-8")
    asked = out / f"{name}-asked.py"
    asked.write_text(ASKED, encoding="utf-8")
    instructor = {"mcpServers": {"instructor": {"command": sys.executable,
                                                "args": [str(asked), str(copy / ".codex" / "clicker.py")]}}}
    flags = ["--model", CLAUDE_MODEL, "--effort", CLAUDE_EFFORT, "--output-format", "stream-json", "--verbose",
             "--permission-mode", "manual", "--append-system-prompt", rules,
             # none of this person's own settings, rules, skills, connected apps or memory
             "--setting-sources", "project", "--strict-mcp-config",
             "--mcp-config", json.dumps(instructor), "--permission-prompt-tool", "mcp__instructor__click",
             "--settings", json.dumps({"autoMemoryEnabled": False, "disableClaudeAiConnectors": True}),
             # questions come as text, and nothing leaves by another way
             "--disallowedTools", "AskUserQuestion,WebFetch,WebSearch,Agent,Workflow,RemoteTrigger,CronCreate,"
             "ScheduleWakeup,SendMessage,PushNotification,SendToProject,SendToProjectContext,SavePlugin,EnterWorktree,"
             "mcp__claude-artifacts"]
    env = {k: v for k, v in os.environ.items()  # not this session's own; the sign-in stays
           if not k.startswith("CLAUDE") or "OAUTH" in k or k == "CLAUDE_CONFIG_DIR"}

    def say(said: str, thread: str) -> list[str]:
        return ["claude", "-p", said, *(["--resume", thread] if thread else []), *flags]

    def read(events: list[dict]) -> dict:
        blocks = [(e["type"], b) for e in events if e["type"] in ("assistant", "user")
                  and isinstance(e["message"]["content"], list) for b in e["message"]["content"]]
        used = [b for _, b in blocks if b.get("type") == "tool_use"]
        end = next((e for e in events if e["type"] == "result"), {})
        # an opened skill arrives as a Skill call with its name, or as a file read
        opened = [f"skills/{(b.get('input') or {}).get('skill')}/SKILL.md" if b["name"] == "Skill"
                  else json.dumps(b.get("input")) for b in used]
        return {"thread": next((e["session_id"] for e in events if e.get("session_id")), ""),
                "commands": len(used), "opened": opened,
                "failed": sum(bool(b.get("is_error")) for who, b in blocks if who == "user"),
                "usage": {"model": next(iter(end.get("modelUsage") or {}), None)},
                "replies": [b["text"] for who, b in blocks if who == "assistant" and b.get("type") == "text"]}
    return say, read, env


TOOLS = {"codex": t.codex, "claude": claude}


def version(tool: str) -> str:
    if not shutil.which(tool):
        return ""
    return subprocess.run([tool, "--version"], capture_output=True, text=True, check=False).stdout.strip()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0], allow_abbrev=False)
    p.add_argument("skill", choices=sorted(f.stem for f in PROMPTS.glob("*.json")))
    p.add_argument("--course-folder", type=Path, required=True)
    p.add_argument("--sandbox-course", required=True, help="its Canvas ID, which must match its .env")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--in", dest="tools", nargs="+", choices=sorted(TOOLS), default=sorted(TOOLS))
    p.add_argument("--only", nargs="+", metavar="PROMPT", help="these prompts only")
    p.add_argument("--times", type=int, default=1, help="how many times to run each (default: 1)")
    p.add_argument("--version", action="version", version=f"canvas-toolbox {t.__version__}")
    a = p.parse_args(argv)
    prompts = json.loads((PROMPTS / f"{a.skill}.json").read_text(encoding="utf-8"))
    if unknown := set(a.only or []) - set(prompts):
        p.error(f"no such prompt: {', '.join(sorted(unknown))}")
    if why := t.not_ready(a.course_folder, a.sandbox_course, a.out):
        print(f"Stopped: {why}", file=sys.stderr)
        return 2
    versions = {tool: version(tool) for tool in a.tools}
    if missing := [tool for tool, v in versions.items() if not v]:
        print(f"Stopped: not installed on this computer: {', '.join(missing)}.", file=sys.stderr)
        return 2
    out = t.prepare(a.out)

    def one(job: tuple[str, str, bool, int]) -> dict:
        prompt, tool, with_skill, n = job
        name = f"{prompt}.{tool}.{'with' if with_skill else 'without'}.{n}"
        copy = out / f"{name}-folder"
        about = {"prompt": prompt, "tool": tool, "with_skill": with_skill}
        try:
            t.make_copy(a.course_folder.resolve(), copy, t.ROOT)
            if not with_skill:
                take_out(copy, a.skill)
            if not t.changes_are_blocked(copy):
                return {**about, "stopped": "changes aren't blocked, so it didn't start"}
            return {**about, **t.talk(name, copy, out, prompts[prompt]["say"], TOOLS[tool])}
        finally:
            shutil.rmtree(copy, ignore_errors=True)  # its .env, and any files about students

    jobs = [(prompt, tool, with_skill, n) for n in range(1, a.times + 1) for prompt in a.only or prompts
            for tool in a.tools for with_skill in (True, False)]
    with ThreadPoolExecutor(6) as pool:
        rows = list(pool.map(one, jobs))
    git = subprocess.run(["git", "-C", str(t.ROOT), "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=False)
    report = {"skill": a.skill, "toolkit": git.stdout.strip(), "versions": versions,
              "asked_for": {"codex": [t.MODEL, t.EFFORT], "claude": [CLAUDE_MODEL, CLAUDE_EFFORT, "manual permission mode"]},
              "own_settings": "left out", "runs": rows}
    (out / "report.json").write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=1))
    return 1 if any({"stopped", "failed_at", "timed_out_at"} & set(r) for r in rows) else 0


if __name__ == "__main__":
    raise SystemExit(main())

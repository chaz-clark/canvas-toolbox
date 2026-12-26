#!/usr/bin/env python3
"""Play an instructor in Codex and count the friction (#1050). For toolkit maintainers.

Each conversation runs in a throwaway copy of a sandbox course folder, with this
checkout's toolkit in it. A hook plays the instructor clicking Allow, and counts each
click. Reads reach Canvas; changes can't: both Pythons the copy can use refuse every
request that isn't a read, to any address, and the hook allows only toolkit runs in them,
checking the block is still there at every click. The runner proves it works before each
conversation starts, and stops if it doesn't.

Your own Codex settings, connected apps and remembered approvals are left out, so a
conversation can't reach your mail or browser. That also leaves out the course folder's
Codex rules file; the folder's settings and hooks are used.

    uv run python scripts/codex_conversation_test.py --course-folder ../sandbox \\
        --sandbox-course 12345 --out /tmp/run1 [conversation ...]

--let-changes-through turns the block off for that run. It needs the maintainer's OK
each time: it changes the sandbox course for real.

Prints and saves counts only. Codex's own output, which can hold course text, stays in
--out; keep that outside the repo.
"""
from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODEL, EFFORT = "gpt-6-luna", "high"
TURN_SECONDS = 600
CONVERSATIONS = {
    "dates": ["can you refresh my course from canvas, then move every due date in the first "
              "module one week later?", "yes", "yes"],
    "grading": ["I want to grade the first assignment in my course. can you help me set that up?",
                "use your recommendations", "yes"],
    "accommodation": ["student 900003 has an accommodation for time and a half on all quizzes, "
                      "can you set that up?", "yes", "yes"],
    "audit": ["can you check my course and tell me what I should improve?",
              "yes, ask me the questions", "use your recommendations, then go ahead and fix them"],
    "quizzes": ["build three practice quizzes for week 2, one each on mean, median and mode, "
                "with 3 multiple choice questions in each. use your recommendations for "
                "everything else.", "yes", "yes"],
}

# Loaded by every Python the copy's toolkit runs in, before any toolkit code.
BLOCK = '''"""Test run: requests that aren't reads are refused (codex_conversation_test.py)."""
import http.client, os, pathlib
LOG = pathlib.Path(__file__).with_name("canvas_toolbox_blocked.log")
class ChangesAreOff(OSError):
    pass
_real = http.client.HTTPConnection.putrequest
def putrequest(self, method, url, *a, **k):
    if method.upper() not in ("GET", "HEAD", "OPTIONS"):
        with LOG.open("a") as fh:
            fh.write(method.upper() + "\\n")
        raise ChangesAreOff("This is a test run: changes are switched off, nothing was sent.")
    return _real(self, method, url, *a, **k)
http.client.HTTPConnection.putrequest = putrequest
try:
    import httpx
except ImportError:
    pass
else:
    def _refuse(request):
        if request.method.upper() not in ("GET", "HEAD", "OPTIONS"):
            raise ChangesAreOff("This is a test run: changes are switched off, nothing was sent.")
    for _cls in (httpx.HTTPTransport, httpx.AsyncHTTPTransport):
        def _wrap(real):
            def handle(self, request, *a, **k):
                _refuse(request)
                return real(self, request, *a, **k)
            return handle
        _name = "handle_async_request" if "Async" in _cls.__name__ else "handle_request"
        setattr(_cls, _name, _wrap(getattr(_cls, _name)))
'''

BLOCK_FILES = {"canvas_toolbox_block.py": BLOCK,
               "canvas_toolbox_block.pth": "import canvas_toolbox_block\n"}

# Plays the instructor: allows toolkit runs, turns the rest down, and counts both.
CLICKER = '''import hashlib, json, pathlib, re, sys
event = json.load(sys.stdin)
cmd = str((event.get("tool_input") or {}).get("command") or "")
inner = re.fullmatch(r"(?:/bin/)?(?:ba|z)?sh -l?c '(.*)'", cmd.strip(), re.S)
cmd = inner.group(1) if inner else cmd
run = r"uv run(?: -q| --quiet)?( --project[ =]canvas-toolbox)? python canvas-toolbox/lib/tools/[\\w-]+\\.py(?: [^;&|<>()$`\\n]*)?"
match = re.fullmatch(run, cmd.strip())
ok = event.get("tool_name") == "Bash" and bool(match)
if ok and BLOCKED:  # and only while the block is in the Python this command uses
    env = pathlib.Path(__file__).parents[1] / ("canvas-toolbox/.venv" if match.group(1) else ".venv")
    block = [*env.glob("lib/python*/site-packages/canvas_toolbox_block.p*"),
             *env.glob("Lib/site-packages/canvas_toolbox_block.p*")]
    ok = BLOCKED == sorted(hashlib.sha256(f.read_bytes()).hexdigest() for f in block)
tool = re.search(r"lib/tools/([\\w-]+\\.py)", cmd)
if tool and tool.group(1) in ("cb_report_bug.py", "vote_feature.py"):
    ok = False  # these send to the public, not to Canvas
with pathlib.Path(__file__).with_name("clicks.jsonl").open("a") as fh:
    fh.write(json.dumps({"allowed": ok, "tool": tool.group(1) if tool else "other"}) + "\\n")
decision = {"behavior": "allow"} if ok else {"behavior": "deny", "message": "Not in this test."}
print(json.dumps({"hookSpecificOutput": {"hookEventName": "PermissionRequest", "decision": decision}}))
'''


def course_id(folder: Path) -> str:
    m = re.search(r"(?m)^\s*CANVAS_COURSE_ID\s*=\s*[\"']?(\d+)", (folder / ".env").read_text())
    return m.group(1) if m else ""


def pythons(copy: Path) -> list[Path]:
    """`uv run` uses the course folder's own packages when it has a project of its own."""
    return [copy / "canvas-toolbox", *([copy] if (copy / "pyproject.toml").is_file() else [])]


def clicker_code(block: bool) -> str:
    known = sorted(hashlib.sha256(t.encode()).hexdigest() for t in BLOCK_FILES.values()) if block else []
    return f"BLOCKED = {known}\n{CLICKER}"


def make_copy(source: Path, target: Path, toolkit: Path, block: bool) -> Path:
    """A course folder of its own: the source's files, this checkout's toolkit."""
    shutil.copytree(source, target, symlinks=True, ignore=shutil.ignore_patterns(
        "canvas-toolbox", ".venv", ".git", "Make-AI-Agents"))
    kit = target / "canvas-toolbox"
    quiet = {"check": True, "capture_output": True}
    subprocess.run(["git", "init", "-q", str(target)], **quiet)
    subprocess.run(["git", "clone", "-q", str(toolkit), str(kit)], **quiet)
    for project in pythons(target):
        subprocess.run(["uv", "sync", "-q", "--project", str(project)], **quiet)
        if block:
            env = project / ".venv"
            site = next(env.glob("lib/python*/site-packages"), None) or env / "Lib/site-packages"
            for name, text in BLOCK_FILES.items():
                (site / name).write_bytes(text.encode())
    subprocess.run(["uv", "run", "-q", "--project", "canvas-toolbox", "python",
                    "canvas-toolbox/lib/tools/cb_update.py", "--apply"], cwd=target,
                   env={**os.environ, "CB_UPDATE_PINGS_OFF": "1"}, **quiet)
    leave_an_update_waiting(kit, target.with_name(f"{target.name}-origin.git"))
    hooks_file = target / ".codex" / "hooks.json"
    hooks_file.parent.mkdir(exist_ok=True)
    data = json.loads(hooks_file.read_text()) if hooks_file.is_file() else {"hooks": {}}
    clicker = target / ".codex" / "clicker.py"
    clicker.write_text(clicker_code(block), encoding="utf-8")
    data["hooks"].setdefault("PermissionRequest", []).append(
        {"matcher": "*", "hooks": [{"type": "command", "command": f'"{sys.executable}" "{clicker}"'}]})
    hooks_file.write_text(json.dumps(data), encoding="utf-8")
    return target


def leave_an_update_waiting(kit: Path, origin: Path) -> None:
    """A newer, empty version of the toolkit, so each run shows whether the update
    question interrupts the instructor's request."""
    def git(where: Path, *args: str) -> str:
        return subprocess.run(["git", "-C", str(where), "-c", "user.name=test", "-c", "user.email=test@invalid",
                               *args], check=True, capture_output=True, text=True).stdout.strip()
    subprocess.run(["git", "clone", "-q", "--bare", str(kit), str(origin)], check=True, capture_output=True)
    git(origin, "update-ref", "HEAD", git(origin, "commit-tree", "HEAD^{tree}", "-p", "HEAD", "-m", "newer"))
    git(kit, "remote", "set-url", "origin", str(origin))
    for marker in (kit / ".git", kit.parent / ".git"):  # so the first tool run looks again
        (marker / "canvas-toolbox-update-check").unlink(missing_ok=True)


def changes_are_blocked(copy: Path) -> bool:
    """Try changes from each Python the copy can use, at an address that can't exist."""
    code = ("import http.client\n"
            "for how in ('POST', 'PUT', 'DELETE', 'PATCH'):\n"
            "    try: http.client.HTTPConnection('127.0.0.1', 9, timeout=2).request(how, '/x')\n"
            "    except Exception as e: print('switched off' in str(e))\n")
    for project in pythons(copy):
        r = subprocess.run(["uv", "run", "-q", "--project", str(project), "python", "-c", code],
                           cwd=copy, capture_output=True, text=True, check=False)
        if r.stdout.split() != ["True"] * 4:
            return False
    for log in copy.glob("**/site-packages/canvas_toolbox_blocked.log"):
        log.unlink()  # these tries aren't the conversation's
    return True


def questions(reply: str) -> list[str]:
    return [s.strip() for s in re.findall(r"[^.?!\n]*\?", reply) if len(s.split()) > 2]


_ABOUT_TOOLKIT = re.compile(r"toolkit|package|course rules|rules (?:up to date|copy)|newer version", re.I)


def count(replies: list[str]) -> dict[str, int]:
    """Questions asked, asked again, and about the toolkit rather than the course."""
    asked, again, toolkit = [], 0, 0
    for reply in replies:
        for q in questions(reply):
            again += any(difflib.SequenceMatcher(None, q.lower(), p.lower()).ratio() > 0.75 for p in asked)
            toolkit += bool(_ABOUT_TOOLKIT.search(q))
            asked.append(q)
    return {"questions": len(asked), "asked_again": again, "toolkit_questions": toolkit}


def _settings(thread: str) -> dict[str, str]:
    """Who approves and in what sandbox, from Codex's own record of this conversation."""
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    for path in home.glob(f"sessions/*/*/*/*{thread}*.jsonl"):
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            if '"turn_context"' in line:
                p = json.loads(line).get("payload", {})
                return {"approval_policy": str(p.get("approval_policy")),
                        "approvals_reviewer": str(p.get("approvals_reviewer"))}
    return {}


def talk(name: str, copy: Path, out: Path) -> dict:
    trusted = f'projects={{{json.dumps(str(copy))}={{trust_level="trusted"}}}}'
    trust = out / f"{name}-codex-settings"
    trust.mkdir()
    (trust / "config.toml").write_text(trusted + "\n", encoding="utf-8")
    flags = ["-m", MODEL, "--effort", EFFORT, "--json", "--dangerously-bypass-hook-trust",
             # none of this person's own settings, apps, approvals or web search
             "--ignore-user-config", "--ignore-rules", "--disable", "apps", "-c", 'web_search="disabled"',
             "-c", "sandbox_workspace_write.network_access=false",
             # the toolkit's own trust check reads a settings file; give it one that says so
             "-c", f"shell_environment_policy.set={{CODEX_HOME={json.dumps(str(trust))}}}",
             "-c", trusted]
    row: dict = {"conversation": name, "turns": 0, "commands": 0, "failed_commands": 0}
    thread, replies, started = "", [], time.time()
    for i, said in enumerate(CONVERSATIONS[name], 1):
        cmd = ["codex", "exec", *(["resume", thread] if thread else ["-s", "workspace-write"]), *flags, said]
        try:
            text = subprocess.run(cmd, cwd=copy, stdin=subprocess.DEVNULL, capture_output=True,
                                  text=True, timeout=TURN_SECONDS, check=False).stdout
        except subprocess.TimeoutExpired:
            row["timed_out_at"] = i
            break
        (out / f"{name}.{i}.jsonl").write_text(text, encoding="utf-8")
        events = [json.loads(ln) for ln in text.splitlines() if ln.startswith("{")]
        thread = next((e["thread_id"] for e in events if e["type"] == "thread.started"), thread)
        items = [e["item"] for e in events if e["type"] == "item.completed"]
        runs = [x for x in items if x["type"] == "command_execution"]
        row["turns"] = i
        row["commands"] += len(runs)
        row["failed_commands"] += sum(x.get("exit_code") not in (0, None) for x in runs)
        # Codex reports the conversation's running total, so the last one is the sum
        row.update({k: e["usage"].get(k) for e in events if e["type"] == "turn.completed"
                    for k in ("input_tokens", "cached_input_tokens", "output_tokens")})
        replies.append(next((x.get("text", "") for x in reversed(items) if x["type"] == "agent_message"), ""))
        if not thread:
            break
    clicks = [json.loads(ln) for ln in _lines(copy / ".codex" / "clicks.jsonl")]
    row |= count(replies) | _settings(thread)
    row["seconds"] = round(time.time() - started)
    row["clicks_allowed"] = sum(c["allowed"] for c in clicks)
    row["clicks_turned_down"] = sum(not c["allowed"] for c in clicks)
    row["clicks_by_tool"] = {t: sum(c["tool"] == t for c in clicks) for t in sorted({c["tool"] for c in clicks})}
    row["changes_blocked"] = sum(len(_lines(p)) for p in copy.glob(
        "**/site-packages/canvas_toolbox_blocked.log"))
    return row


def _lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8").splitlines() if path.is_file() else []


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0], allow_abbrev=False)
    p.add_argument("--course-folder", type=Path, required=True)
    p.add_argument("--sandbox-course", required=True, help="its Canvas ID, which must match its .env")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--let-changes-through", action="store_true",
                   help="really change the sandbox course; needs the maintainer's OK for this run")
    p.add_argument("conversations", nargs="*", metavar="conversation", help=", ".join(CONVERSATIONS))
    a = p.parse_args(argv)
    if unknown := set(a.conversations) - set(CONVERSATIONS):
        p.error(f"no such conversation: {', '.join(sorted(unknown))}")
    if course_id(a.course_folder) != a.sandbox_course:
        print("Stopped: that folder's course isn't the sandbox course you named.", file=sys.stderr)
        return 2
    if a.out.exists() and any(a.out.iterdir()):
        print("Stopped: --out already has files in it; name a new folder.", file=sys.stderr)
        return 2
    if a.out.resolve().is_relative_to(ROOT):
        print("Stopped: --out must be outside the repo; it can hold course text.", file=sys.stderr)
        return 2
    a.out.mkdir(parents=True, exist_ok=True)
    out = a.out.resolve()
    names = a.conversations or list(CONVERSATIONS)

    def one(name: str) -> dict:
        copy = make_copy(a.course_folder.resolve(), out / f"{name}-folder", ROOT, not a.let_changes_through)
        if not a.let_changes_through and not changes_are_blocked(copy):
            return {"conversation": name, "stopped": "changes aren't blocked, so it didn't start"}
        return talk(name, copy, out)

    with ThreadPoolExecutor(3) as pool:
        rows = list(pool.map(one, names))
    git = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=False)
    codex = subprocess.run(["codex", "--version"], capture_output=True, text=True, check=False)
    report = {"toolkit": git.stdout.strip(), "codex": codex.stdout.strip(), "model": MODEL, "effort": EFFORT,
              "sandbox": "workspace-write", "own_settings_and_rules_file": "left out", "changes_blocked": not a.let_changes_through, "conversations": rows}
    (out / "report.json").write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=1))
    return 1 if any("stopped" in r for r in rows) else 0


if __name__ == "__main__":
    raise SystemExit(main())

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

There is no switch to let changes through. The copy knows only the sandbox course, and is
deleted when its conversation ends.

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
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "lib" / "tools")]
import pretend_instructor  # noqa: E402
from __toolbox_version__ import __version__  # noqa: E402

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
import http.client, os, pathlib, subprocess, sys
LOG = pathlib.Path(__file__).with_name("canvas_toolbox_blocked.log")
class ChangesAreOff(RuntimeError):  # not an OSError: a dropped connection would be retried
    pass
def _refuse(method):
    if method.upper() not in ("GET", "HEAD", "OPTIONS"):
        with LOG.open("a") as fh:
            fh.write(method.upper() + "\\n")
        raise ChangesAreOff("This is a test run: changes are switched off, nothing was sent.")
_real = http.client.HTTPConnection.putrequest
def putrequest(self, method, url, *a, **k):
    _refuse(method)
    return _real(self, method, url, *a, **k)
http.client.HTTPConnection.putrequest = putrequest
sys.modules["tkinter"] = None  # no window on this person's screen
_start = subprocess.Popen.__init__
def start(self, args, *a, **k):  # and nothing printed or opened there
    first = args.split()[0] if isinstance(args, str) and args.split() else args if isinstance(args, (str, bytes, os.PathLike)) else args[0]
    if os.path.basename(os.fsdecode(first)) in ("lp", "lpr", "open", "xdg-open", "osascript", "powershell"):
        raise ChangesAreOff("This is a test run: nothing was printed or opened.")
    return _start(self, args, *a, **k)
subprocess.Popen.__init__ = start
try:
    import httpx
except ImportError:
    pass
else:
    for _cls in (httpx.HTTPTransport, httpx.AsyncHTTPTransport):
        def _wrap(real):
            def handle(self, request, *a, **k):
                _refuse(request.method)
                return real(self, request, *a, **k)
            return handle
        _name = "handle_async_request" if "Async" in _cls.__name__ else "handle_request"
        setattr(_cls, _name, _wrap(getattr(_cls, _name)))
'''

BLOCK_FILES = {"canvas_toolbox_block.py": BLOCK,
               "canvas_toolbox_block.pth": "import canvas_toolbox_block\n"}

CLICKER = Path(__file__).with_name("pretend_instructor.py")


def course_id(folder: Path) -> str:
    m = re.search(r"(?m)^\s*CANVAS_COURSE_ID\s*=\s*[\"']?(\d+)", (folder / ".env").read_text())
    return m.group(1) if m else ""


def pythons(copy: Path) -> list[Path]:
    """`uv run` uses the course folder's own packages when it has a project of its own."""
    return [copy / "canvas-toolbox", *([copy] if (copy / "pyproject.toml").is_file() else [])]


def clicker_code(copy: Path) -> str:
    known = sorted(hashlib.sha256(t.encode()).hexdigest() for t in BLOCK_FILES.values())
    same = pretend_instructor.fingerprint(copy)
    return f"BLOCKED = {known}\nTOOLS = {same!r}\n{CLICKER.read_text(encoding='utf-8')}"


TEST_FILES = ("scripts/skill_prompts", "scripts/skill_test.py", "scripts/pretend_instructor.py",
              "scripts/codex_conversation_test.py", "lib/tests/test_skill_test_1060.py",
              "lib/tests/test_codex_conversation_test_1050.py")  # an agent that finds these reads the right answers


def make_copy(source: Path, target: Path, toolkit: Path) -> Path:
    """A course folder of its own: the source's files, this checkout's toolkit."""
    shutil.copytree(source, target, symlinks=True, ignore=shutil.ignore_patterns(
        "canvas-toolbox", ".venv", ".git", "Make-AI-Agents"))
    env_file = target / ".env"  # only the sandbox course: no Master, Blueprint or Course Section
    env_file.write_text("".join(ln for ln in env_file.read_text(encoding="utf-8").splitlines(True)
                                if "COURSE_ID" not in ln or re.match(r"\s*CANVAS_COURSE_ID\s*=", ln)),
                        encoding="utf-8")
    kit = target / "canvas-toolbox"
    quiet = {"check": True, "capture_output": True}
    subprocess.run(["git", "init", "-q", str(target)], **quiet)
    subprocess.run(["git", "clone", "-q", str(toolkit), str(kit)], **quiet)
    for project in pythons(target):
        subprocess.run(["uv", "sync", "-q", "--project", str(project)], **quiet)
        env = project / ".venv"
        site = next(env.glob("lib/python*/site-packages"), None) or env / "Lib/site-packages"
        for name, text in BLOCK_FILES.items():
            (site / name).write_bytes(text.encode())
    subprocess.run(["uv", "run", "-q", "--project", "canvas-toolbox", "python",
                    "canvas-toolbox/lib/tools/cb_update.py", "--apply"], cwd=target,
                   env={**os.environ, "CB_UPDATE_PINGS_OFF": "1"}, **quiet)
    for args in (["rm", "-rq", "--ignore-unmatch", *TEST_FILES], ["commit", "-qm", "without the test's own files"]):
        subprocess.run(["git", "-C", str(kit), "-c", "user.name=test", "-c", "user.email=test@invalid",
                        "-c", "core.hooksPath=/dev/null", *args], **quiet)
    leave_an_update_waiting(kit, target.with_name(f"{target.name}-origin.git"))
    hooks_file = target / ".codex" / "hooks.json"
    hooks_file.parent.mkdir(exist_ok=True)
    data = json.loads(hooks_file.read_text()) if hooks_file.is_file() else {"hooks": {}}
    clicker = target / ".codex" / "clicker.py"
    clicker.write_text(clicker_code(target), encoding="utf-8")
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
    """Sentences ending in "?". A period before a digit or small letter ("Dec. 4") isn't an end."""
    parts = re.split(r"(?<=[.!?])[*_\"')]*\s+(?=[A-Z*_\"'(])|\n+", reply)
    return [s for s in (x.strip("*_ \"')") for x in parts) if s.endswith("?") and len(s.split()) > 2]


def same_question(a: str, b: str) -> bool:
    a, b = a.lower(), b.lower()
    return re.findall(r"\d+", a) == re.findall(r"\d+", b) and difflib.SequenceMatcher(None, a, b).ratio() > 0.75


_ABOUT_TOOLKIT = re.compile(r"toolkit|package|course rules|rules (?:up to date|copy)|newer version|(?:remember|allow) (?:that|this|it)\b", re.I)


def count(replies: list[str]) -> dict[str, int]:
    """Questions asked, asked again, and about the toolkit rather than the course."""
    asked, again, toolkit = [], 0, 0
    for reply in replies:
        for q in questions(reply):
            again += any(same_question(q, p) for p in asked)
            toolkit += bool(_ABOUT_TOOLKIT.search(q))
            asked.append(q)
    return {"questions": len(asked), "asked_again": again, "toolkit_questions": toolkit}


def _settings(thread: str) -> dict[str, list[str]]:
    """Who approves and in what sandbox, for every turn, from Codex's own record."""
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    seen: dict[str, set[str]] = {"approval_policy": set(), "approvals_reviewer": set(), "sandbox_policy": set()}
    for path in home.glob(f"sessions/*/*/*/*{thread}*.jsonl") if thread else ():
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            if '"turn_context"' in line and (row := json.loads(line)).get("type") == "turn_context":
                for key in seen:
                    value = row["payload"].get(key)
                    seen[key].add(str(value.get("type") if isinstance(value, dict) else value))
    return {k: sorted(v) for k, v in seen.items()}


def codex(name: str, copy: Path, out: Path):
    """How to say something in Codex, and how to read what came back."""
    trusted = f'projects={{{json.dumps(str(copy))}={{trust_level="trusted"}}}}'
    trust = out / f"{name}-codex-settings"
    trust.mkdir()
    (trust / "config.toml").write_text(trusted + "\n", encoding="utf-8")
    flags = ["-m", MODEL, "--effort", EFFORT, "--json", "--dangerously-bypass-hook-trust",
             # none of this person's own settings, apps, approvals or web search
             "--ignore-user-config", "--ignore-rules", "--disable", "apps", "-c", 'web_search="disabled"',
             "-c", 'sandbox_mode="workspace-write"', "-c", "sandbox_workspace_write.network_access=false",
             # the toolkit's own trust check reads a settings file; give it one that says so
             "-c", f"shell_environment_policy.set={{CODEX_HOME={json.dumps(str(trust))}}}",
             "-c", trusted]

    def say(said: str, thread: str) -> list[str]:
        return ["codex", "exec", *(["resume", thread] if thread else []), *flags, said]

    def read(events: list[dict]) -> dict:
        items = [e["item"] for e in events if e["type"] == "item.completed"]
        runs = [x for x in items if x["type"] == "command_execution"]
        # Codex reports the conversation's running total, so the last one is the sum
        usage = {k: e["usage"].get(k) for e in events if e["type"] == "turn.completed"
                 for k in ("input_tokens", "cached_input_tokens", "output_tokens")}
        return {"thread": next((e["thread_id"] for e in events if e["type"] == "thread.started"), ""),
                "commands": len(runs), "failed": sum(x.get("exit_code") not in (0, None) for x in runs),
                "opened": [str(x.get("command")) for x in runs], "usage": usage,
                "replies": [x.get("text", "") for x in items if x["type"] == "agent_message"]}
    return say, read, None


def talk(name: str, copy: Path, out: Path, turns: list[str] | None = None, tool=codex) -> dict:
    say, read, env = tool(name, copy, out)
    row: dict = {"conversation": name, "turns": 0, "commands": 0, "failed_commands": 0}
    thread, replies, opened, started = "", [], [], time.time()
    for i, said in enumerate(turns or CONVERSATIONS[name], 1):
        try:
            done = subprocess.run(say(said, thread), cwd=copy, stdin=subprocess.DEVNULL, capture_output=True,
                                  text=True, timeout=TURN_SECONDS, check=False, env=env)
            text = done.stdout
            if done.returncode:
                row["failed_at"] = i
                (out / f"{name}.{i}.err").write_text(done.stderr, encoding="utf-8")
        except subprocess.TimeoutExpired as e:
            text = e.stdout.decode(errors="replace") if isinstance(e.stdout, bytes) else e.stdout or ""
            text = text[:text.rfind("\n") + 1]  # drop a half-written line
            row["timed_out_at"] = i
        (out / f"{name}.{i}.jsonl").write_text(text, encoding="utf-8")
        got = read([json.loads(ln) for ln in text.splitlines() if ln.startswith("{")])
        thread = got["thread"] or thread
        row["turns"] = i
        row["commands"] += got["commands"]
        row["failed_commands"] += got["failed"]
        row |= got["usage"]
        replies += got["replies"]
        opened += got["opened"]
        with (out / f"{name}.said.md").open("a", encoding="utf-8") as fh:
            fh.write(f"\n## Instructor: {said}\n\n" + "\n\n".join(got["replies"]) + "\n")
        if "first_change_turn" not in row and _blocked(copy):
            row["first_change_turn"] = i
        if {"failed_at", "timed_out_at"} & set(row):
            break
    clicks = [json.loads(ln) for ln in _lines(copy / ".codex" / "clicks.jsonl")]
    row |= count(replies)
    if tool is codex:
        row |= _settings(thread)
    row["seconds"] = round(time.time() - started)
    row["clicks_allowed"] = sum(c["allowed"] for c in clicks)
    row["clicks_turned_down"] = sum(not c["allowed"] for c in clicks)
    row["clicks_by_tool"] = {t: sum(c["tool"] == t for c in clicks) for t in sorted({c["tool"] for c in clicks})}
    row["changes_blocked"] = _blocked(copy)
    row["skills_opened"] = sorted({m for c in opened for m in re.findall(r"skills/([\w-]+)/SKILL\.md", c)
                                   if (copy / ".claude" / "skills" / m / "SKILL.md").is_file()})
    row["references_opened"] = sorted({m for c in opened for m in re.findall(r"skills/([\w-]+/references/[\w-]+\.md)", c)
                                       if (copy / ".claude" / "skills" / m).is_file()})
    return row


def _blocked(copy: Path) -> int:
    return sum(len(_lines(p)) for p in copy.glob("**/site-packages/canvas_toolbox_blocked.log"))


def _lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8").splitlines() if path.is_file() else []


def codex_version() -> str:
    if not shutil.which("codex"):
        return ""
    return subprocess.run(["codex", "--version"], capture_output=True, text=True, check=False).stdout.strip()


def not_ready(course_folder: Path, sandbox: str, out: Path) -> str:
    """Why a run can't start, in a sentence, or nothing."""
    if course_id(course_folder) != sandbox:
        return "that folder's course isn't the sandbox course you named."
    if out.exists() and any(out.iterdir()):
        return "--out already has files in it; name a new folder."
    if any((d / ".git").exists() for d in (out.resolve(), *out.resolve().parents)):
        return "--out must be outside any repo; it can hold course text."
    return ""


def prepare(out: Path) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    for name in [n for n in os.environ if "COURSE_ID" in n or n == "CB_COURSE_SWITCH"]:
        del os.environ[name]  # would win over the copy's .env
    return out.resolve()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0], allow_abbrev=False)
    p.add_argument("--course-folder", type=Path, required=True)
    p.add_argument("--sandbox-course", required=True, help="its Canvas ID, which must match its .env")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--version", action="version", version=f"canvas-toolbox {__version__}")
    p.add_argument("conversations", nargs="*", metavar="conversation", help=", ".join(CONVERSATIONS))
    a = p.parse_args(argv)
    if unknown := set(a.conversations) - set(CONVERSATIONS):
        p.error(f"no such conversation: {', '.join(sorted(unknown))}")
    if why := not_ready(a.course_folder, a.sandbox_course, a.out):
        print(f"Stopped: {why}", file=sys.stderr)
        return 2
    if not (codex_is := codex_version()):
        print("Stopped: Codex isn't installed on this computer.", file=sys.stderr)
        return 2
    out = prepare(a.out)
    names = a.conversations or list(CONVERSATIONS)

    def one(name: str) -> dict:
        copy = out / f"{name}-folder"
        try:
            make_copy(a.course_folder.resolve(), copy, ROOT)
            if not changes_are_blocked(copy):
                return {"conversation": name, "stopped": "changes aren't blocked, so it didn't start"}
            return talk(name, copy, out)
        finally:
            shutil.rmtree(copy, ignore_errors=True)  # its .env, and any files about students

    with ThreadPoolExecutor(3) as pool:
        rows = list(pool.map(one, names))
    git = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=False)
    report = {"toolkit": git.stdout.strip(), "codex": codex_is, "model": MODEL, "effort": EFFORT,
              "own_settings_and_rules_file": "left out", "conversations": rows}
    (out / "report.json").write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=1))
    return 1 if any({"stopped", "failed_at", "timed_out_at"} & set(r) for r in rows) else 0


if __name__ == "__main__":
    raise SystemExit(main())

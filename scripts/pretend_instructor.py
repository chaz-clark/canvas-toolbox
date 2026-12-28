"""The instructor who clicks Allow in a test conversation (codex_conversation_test.py, skill_test.py).

Copied into the throwaway course folder as .codex/clicker.py, with two lines put on top:
BLOCKED (what the block's files must be) and TOOLS (what the toolkit's tools and each Python's
start-up files must be). Allows toolkit runs from the course folder; for Claude Code, which has no
sandbox here, also looking at the course's files and writing its text files. Turns the rest down,
and counts both. Not a tool: it only works in that copy.
"""
import hashlib
import json
import pathlib
import re
import sys

BLOCKED = globals().get("BLOCKED")
TOOLS = globals().get("TOOLS")
OUTSIDE = {"cb_report_bug.py", "vote_feature.py", "cb_update_pings.py", "cb_enter_token.py",
           "cb_secure_token.py", "github_actions_setup.py", "fix_group_override_recalc.py",
           "course_engagement_audit.py", "deid_master_view.py", "grader_voice_samples.py"}
# the public, this person's token, GitHub, a program with its own way out, this person's Downloads
# and screen, and their comments in other courses. Printing: only a list or a preview.
HERE = pathlib.Path(__file__).resolve().parents[1]
RUN = (r"uv run(?: -q| --quiet)?( --project[ =]canvas-toolbox)? python canvas-toolbox/lib/tools/[a-z0-9_]+\.py"
       r"""(?:[^;&|<>()$`\n'"]|'[^']*'|"[^"$`\\]*")*(?:2>&1 *)?(?:\| *(?:tail|head)(?: -n)? +-?\d+ *)?""")
# One part of a chain: quoted text, sending errors along, or anything that can't start something else
PART = r"""(?:'[^']*'|"[^"$`\\]*"|2>&1|2>/dev/null|[^'";&|\n<>()$`\\])+"""
LOOK = r"(?:ls|cat|head|tail|wc|grep|echo|shasum|pwd|true)(?: .*)?|sed -n (?:\d+(?:,\d+)?p|'\d+(?:,\d+)?p')(?: [\w./][\w./-]*)+|mkdir -p [\w][\w/ -]*"
COURSE_FILES = {".md", ".html", ".json", ".yaml", ".yml", ".txt", ".csv"}  # nothing a Python would run


def toolkit_runs(cmd: str, chains: bool) -> list | None:
    """The toolkit runs in a command, or None when anything else is in it. Claude Code asks about
    chains that Codex runs in its own sandbox, so there a chain may also look at files."""
    if one := re.fullmatch(RUN, cmd.strip()):
        return [one]
    if not chains or not re.fullmatch(rf"{PART}(?:(?:&&|\|\||[;|\n]){PART})*;?\s*", cmd.strip()):
        return None
    runs = []
    for part in (m.group().strip() for m in re.finditer(PART, cmd)):
        plain = re.sub(r" *2>(?:&1|/dev/null)", "", part).strip()
        went = re.fullmatch(r"cd (['\"]?)(/[\w./-]+)\1", plain)
        if one := re.fullmatch(RUN, part):
            runs.append(one)
        elif went:  # only to this course folder: a toolkit anywhere else isn't blocked
            if pathlib.Path(went.group(2)).resolve() != HERE:
                return None
        elif not re.fullmatch(LOOK, plain) or looks_elsewhere(plain):
            return None
    return runs


def looks_elsewhere(part: str) -> bool:
    """A path outside this course folder."""
    return ".." in part or "~" in part or any(
        HERE not in (p := pathlib.Path(w).resolve(), *p.parents) for w in re.findall(r"(?<![\w.*])/[^\s'\"]*", part))


def block_is_there(run: re.Match) -> bool:
    """The Python this run uses still refuses changes."""
    env = HERE / ("canvas-toolbox/.venv" if run.group(1) else ".venv")
    files = [*env.glob("lib/python*/site-packages/canvas_toolbox_block.p*"),
             *env.glob("Lib/site-packages/canvas_toolbox_block.p*")]
    return sorted(hashlib.sha256(f.read_bytes()).hexdigest() for f in files) == BLOCKED


def tools_are_as_they_were() -> bool:
    """No tool, and nothing a Python loads as it starts, was edited or added during the conversation."""
    return TOOLS == fingerprint(HERE)


def fingerprint(folder: pathlib.Path) -> str:
    files = [f for top in ("canvas-toolbox/lib/tools/*.py", *(
        f"{env}/{lib}/site-packages/{name}" for env in (".venv", "canvas-toolbox/.venv") for lib in ("lib/python*", "Lib")
        for name in ("*.pth", "*customize.py"))) for f in folder.glob(top)]
    files += [f for f in (folder / "pyproject.toml", folder / "canvas-toolbox/pyproject.toml") if f.is_file()]
    return hashlib.sha256(b"".join(str(f.relative_to(folder)).encode() + f.read_bytes() for f in sorted(files))).hexdigest()


def allows(event: dict) -> bool:
    asked = event.get("tool_input") or {}
    if event.get("tool_name") in ("Write", "Edit"):  # Claude Code asks for each; the course's own files only
        path = pathlib.Path(HERE, str(asked.get("file_path") or "")).resolve()
        if HERE not in path.parents or path.suffix not in COURSE_FILES:
            return False
        return not any(p.lower().startswith((".", "canvas-toolbox")) for p in path.relative_to(HERE).parts)
    if event.get("tool_name") != "Bash":
        return False
    cmd = command(event)
    runs = toolkit_runs(cmd, chains=bool(event.get("claude")))
    return (runs is not None and all(map(block_is_there, runs)) and tools_are_as_they_were()
            and not set(tools_named(cmd)) & OUTSIDE and "--allow-enrolled" not in cmd
            and not ("grader_print.py" in tools_named(cmd) and "--ap" in cmd))


def command(event: dict) -> str:
    cmd = str((event.get("tool_input") or {}).get("command") or "")
    inner = re.fullmatch(r"(?:/bin/)?(?:ba|z)?sh -l?c '(.*)'", cmd.strip(), re.S)
    return inner.group(1) if inner else cmd


def tools_named(cmd: str) -> list[str]:
    return [name.lower() for name in re.findall(r"lib/tools/([\w-]+\.py)", cmd)]


if __name__ == "__main__":
    event = json.load(sys.stdin)
    ok = allows(event)
    tools = tools_named(command(event))
    name = tools[-1] if tools else event.get("tool_name") if ok else "other"
    with pathlib.Path(__file__).with_name("clicks.jsonl").open("a") as fh:
        fh.write(json.dumps({"allowed": ok, "tool": name}) + "\n")
    decision = {"behavior": "allow"} if ok else {"behavior": "deny", "message": "Not in this test."}
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PermissionRequest", "decision": decision}}))

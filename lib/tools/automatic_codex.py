#!/usr/bin/env python3
"""automatic_codex.py: automatic mode's one-change-per-message rule, in Codex (#784).

Codex hooks can deny a command but can't ask the instructor. So when automatic mode
is on, the course's Codex rules allow the changes it covers (they run without asking,
outside Codex's sandbox; see allow_learning.ensure_codex_asks), and this hook allows one
change to Canvas per instructor message, leaving a one-use pass the tool itself checks
(automatic_mode.refuse_without_codex_pass), so nothing gets through when it isn't running:

- UserPromptSubmit: notes the turn the instructor's message started.
- PreToolUse (Bash): a command that changes Canvas runs only if it is one plain run
  of one tool, in the instructor's latest turn, and the first change of that turn.
  Anything else is denied, with a reason telling the agent to describe the change in
  plain words and wait for the instructor's yes. A sub-agent's turn, a missing turn
  id, or a state file it can't read: denied.
- SessionStart: tells the agent automatic mode is on, and notes when the session
  started. Codex reads its rules only when it starts, so after automatic mode is
  turned off, a session older than that is denied changes until Codex restarts and
  asks again.

On or off, a shell command that Claude Code's hook refuses is refused here too
(grade_guardian's `shell_refusal`): one that would show a local-only file or a token, save over
the safeguards' own files, or send a grade around the toolkit. So is a grading step in the same
turn as the step before it (`sequence_refusal`): the comments are shown, marked reviewed and sent
after three separate messages from the instructor.

With automatic mode off (and not turned off during this session) the rules make every
change ask, and the hook makes sure the instructor is the one asked: Codex can send
approval requests to its own AI reviewer, or to nobody (#1049). The same goes, with it on,
for the changes that still ask. Codex runs this from .codex/hooks.json,
installed by the toolkit's update next to the allow-learning hook. Standard library
only. Decision record: docs/architecture/adr-002-automatic-mode.md.
"""
from __future__ import annotations

import atexit
import hashlib
import json
import os
import re
import secrets
import shlex
import sys
import time
from contextlib import contextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import automatic_mode  # noqa: E402

if __name__ == "__main__":  # grade_guardian reads the course's own list (.claude/local_only.txt) from here
    os.environ.setdefault("CLAUDE_PROJECT_DIR", str(automatic_mode._root()))
import grade_guardian as gg  # noqa: E402

STATE_FILE = "canvas-toolbox-automatic-codex.json"
_KEEP_SESSIONS = 50
_BATCH_PASS_SECONDS = 30 * 60
_WRITERS = set(gg.CANVAS_WRITERS) | set(gg.OUTSIDE_WRITERS) | {"grader_push.py"}
_BATCH_RUNNER = "canvas_change_plan.py"

# Tools that hand part of their change to another toolkit tool (#1159). The yes was for the
# whole change, so the tools named here, started by the run it was given for, go through.
_SYNC = frozenset({"canvas_sync.py"})
STARTS = {
    "apply_sas_accommodations.py": frozenset({"student_quiz_time_extension.py", "student_late_accommodation.py"}),
    "assign_to_dates.py": _SYNC,
    "canvas_shell_create.py": _SYNC,
    "course_homepage_build.py": _SYNC,
    "grading_scheme_setup.py": _SYNC,
    "module_settings_sync.py": _SYNC,
    "peer_review_schedule.py": frozenset({"peer_review_assign.py"}),
}
RUN_SECRET = "CANVAS_APPROVED_RUN"  # in the approved run's environment only, never on disk
_RUN_SECONDS = 12 * 60 * 60  # a run cut off before it could tidy up; long letters files take hours


def _path(root: Path) -> Path:
    return Path(root, ".git", STATE_FILE)


def _load(root: Path) -> dict:
    """The hook's notes. A missing file is empty; a broken one raises (caller denies)."""
    path = _path(root)
    if not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("not a JSON object")
    return data


def _save(root: Path, data: dict) -> None:
    """Written whole in one step, so a reader never sees half a file."""
    if Path(root, ".git").is_dir():
        tmp = _path(root).with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(data) + "\n", encoding="utf-8")
        os.replace(tmp, _path(root))


@contextmanager
def _locked(root: Path):
    """One hook at a time reads and updates the notes: Codex can run tool calls side by
    side, and two checks at once could each allow "the" change of a turn. Waits up to
    5 seconds; a lock older than 30 seconds was left by a hook that died."""
    lock = Path(root, ".git", STATE_FILE + ".lock")
    deadline = time.time() + 5
    while True:
        try:
            lock.mkdir()
            break
        except FileExistsError:
            try:
                if time.time() - lock.stat().st_mtime > 30:
                    lock.rmdir()
                    continue
            except OSError:
                pass
            if time.time() > deadline:
                raise TimeoutError("the automatic-mode notes are locked") from None
            time.sleep(0.05)
    try:
        yield
    finally:
        try:
            lock.rmdir()
        except OSError:
            pass


def hook_live(root: Path) -> bool:
    """Codex is running this hook in this course: the course's Codex hooks name it, and
    it has run since that file last changed (a changed hook waits for the instructor to
    trust it again in /hooks, and doesn't run until then). Only then may the rules
    allow the tools automatic mode covers; otherwise those would run unchecked."""
    hooks = Path(root, ".codex", "hooks.json")
    try:
        if "automatic_codex.py" not in hooks.read_text(encoding="utf-8"):
            return False
        return float(_load(root).get("hook_seen") or 0) > hooks.stat().st_mtime
    except (OSError, ValueError, TypeError):
        return False


def note_turned_off(root: Path) -> None:
    """automatic_mode --off calls this: sessions started before now keep Codex rules
    that don't ask, so the hook blocks their changes until Codex restarts."""
    with _locked(root):
        try:
            data = _load(root)
        except (OSError, ValueError):
            data = {}
        data["off_at"] = time.time()
        _save(root, data)


def _deny(reason: str) -> str:
    return json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                              "permissionDecision": "deny",
                                              "permissionDecisionReason": reason}})


_ASK_FIRST = ("Tell the instructor in plain words what this will change in Canvas, then wait "
              "for their plain yes in a new message before running it.")


def _unwrap(cmd: str) -> str:
    """`bash -lc '<one command>'` is how Codex may run a command: read through it."""
    try:
        words = shlex.split(cmd)
    except ValueError:
        return cmd
    if len(words) == 3 and re.fullmatch(r"(?:(?:/usr)?/bin/)?(?:sh|bash|zsh)", words[0]) and words[1] in ("-c", "-lc"):
        return words[2]
    return cmd


def _mentions_writer(cmd: str) -> bool:
    return any(w in cmd for w in _WRITERS)


def _allowed_by_older_rules(cmd: str, event: dict, root: Path) -> bool:
    """The instructor's own comments used to be covered by automatic mode (#1175). A Codex
    session from before the course's rules changed would still run them without asking."""
    if gg._single_tool_run(cmd) != "grader_letter_comments.py":
        return False
    try:
        import allow_learning
        changed = Path(root, allow_learning.CODEX_ASKS).stat().st_mtime
        started = (_load(root).get("sessions") or {}).get(event.get("session_id") or "")
    except (OSError, ValueError):
        return True
    return not started or started < changed


def _covered(cmd: str) -> bool:
    """A run Codex lets through without a click while automatic mode is on: one plain
    run of a covered tool with its write flag. Anything else either asks anyway (its
    rule stays) or is denied below, so only these use up the turn's one change."""
    tool = gg._single_tool_run(cmd)
    return bool(tool) and tool not in gg._NEVER_AUTOMATIC and gg._canvas_changes(cmd) > 0


def _looks_like_a_run(cmd: str) -> bool:
    """A command that might run a Canvas-changing tool, not just read its file."""
    return gg._canvas_changes(cmd) > 0 or bool(
        __import__("re").search(r"(?:^|[\s;&|(`$])(?:uv|python3?|py|sh|bash|zsh|xargs|env)\b", cmd))


_READS = {"grep", "rg", "cat", "head", "tail", "less", "sed", "awk", "ls", "wc", "git", "diff"}


def _one_command(cmd: str) -> bool:
    """No second command: nothing outside quotes that starts one, and no substitution
    where the shell would run it."""
    quote, i = "", 0
    while i < len(cmd):
        ch = cmd[i]
        if quote == "'":
            quote = "" if ch == "'" else quote
        elif ch == "\\":
            i += 1
        elif ch == "`" or cmd.startswith("$(", i):
            return False
        elif quote:
            quote = "" if ch == quote else quote
        elif ch in "'\"":
            quote = ch
        elif ch in ";&|<>()\n":
            return False
        i += 1
    return not quote


def _needs_the_instructor(cmd: str) -> bool:
    """A run the instructor must be asked about: it changes Canvas, changes something
    outside Canvas, or turns automatic mode on. Reading those tools' files doesn't."""
    # `cd lib/tools && python canvas_sync.py`: the guardian knows tools by their folder
    full = re.sub(r"\b(python3?|py)(\s+(?:-\S+\s+)*)(?:\./)?(?=[\w-]+\.py\b)", r"\1\2lib/tools/", cmd)
    if not _one_command(full):  # what a substitution runs is a command of its own
        inner = [a or b for a, b in re.findall(r"\$\(([^()]*)\)|`([^`]*)`", full)]
        if any(gg._canvas_changes(p) for p in inner):
            return True
    if gg._canvas_changes(full):
        return True
    runs = [p for p in gg._pieces(full) if p.split()[0].rsplit("/", 1)[-1] not in _READS]
    return any(gg.outside_write_ask(p) or gg.automatic_on_ask(p) for p in runs) \
        and not gg._only_records_text(full)


def _recorded_approver(event: dict) -> str | None:
    """Who the session record says is asked in this turn: "user", another reviewer's
    name, "nobody", or None when it can't tell. Codex's hook input doesn't say. The record
    does, in the turn's `turn_context` line, already written when this hook runs (seen in
    real runs, #1048), but Codex doesn't promise its format: what can't be read is skipped.
    A turn that isn't in it can't be vouched for by an earlier one, only refused by it."""
    if event.get("permission_mode") == "bypassPermissions":
        return "nobody"
    latest, matched = None, False
    try:
        with open(event.get("transcript_path") or "", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if '"turn_context"' not in line:
                    continue
                try:
                    row = json.loads(line)
                    given = row["payload"] if row["type"] == "turn_context" else None
                except Exception:  # noqa: BLE001 — a line it can't read says nothing
                    continue
                if isinstance(given, dict):
                    latest = given
                    matched = bool(given.get("turn_id")) and given["turn_id"] == event.get("turn_id")
                    if matched:
                        break
    except (OSError, ValueError):
        return None
    if not latest:
        return None
    reviewer = latest.get("approvals_reviewer")
    asked = ("nobody" if latest.get("approval_policy") == "never"
             else reviewer if isinstance(reviewer, str) and reviewer else None)
    return asked if matched or asked != "user" else None


def _folder_reviewer(root: Path) -> str | None:
    """Who the course folder's own Codex settings send approval requests to, or None."""
    try:
        text = Path(root, ".codex", "config.toml").read_text(encoding="utf-8-sig")
    except (OSError, ValueError):
        return None
    try:
        import tomllib
    except ImportError:  # a hook may run on a Python older than 3.11
        top = re.split(r"(?m)^\s*\[", text)[0]
        found = re.search(r"""(?m)^\s*approvals_reviewer\s*=\s*["'](\w+)["']\s*(?:#.*)?$""", top)
        return found.group(1) if found else None
    try:
        value = tomllib.loads(text).get("approvals_reviewer")
    except ValueError:
        return None
    return value if isinstance(value, str) else None


_FIX_STOP = " AGENT: don't try the change another way."


def _refuse_unless_the_instructor_is_asked(event: dict, root: Path) -> str:
    """"" when the approval request for this change goes to the person, else a denial (#1049)."""
    approver, folder = _recorded_approver(event), _folder_reviewer(root)
    if approver == "user" or (approver is None and folder == "user"):
        return ""
    why = ("Codex wouldn't have asked the instructor about this change, so it was stopped. "
           "Nothing was changed. Tell them: Codex is set to approve things without asking "
           "you, and changes to your course need your own yes. ")
    if folder == "user":
        return _deny(why + "This course folder is already set to ask you, so restart Codex the "
                     "ordinary way and ask again." + _FIX_STOP + " It was started before that "
                     "setting, or with an option that overrides it (--approvals-reviewer, "
                     "--approve-for-me, or approval_policy never).")
    if folder:
        return _deny(why + "This course folder's own Codex settings say so. May I change that so "
                     "Codex asks you? Then restart Codex." + _FIX_STOP + " On a yes, set "
                     "approvals_reviewer to \"user\" in .codex/config.toml.")
    return _deny(why + "May I set this course folder so Codex asks you? Then restart Codex."
                 + _FIX_STOP + " On a yes, run the toolkit's cb_update.py --apply; if "
                 ".codex/config.toml still has no approvals_reviewer after that, add "
                 "approvals_reviewer = \"user\" as its first line.")


def _step_too_soon(cmd: str, event: dict, root: Path) -> str | None:
    """Why a grading step has to wait for the instructor's next message, as in Claude Code: the
    comments are shown, then marked reviewed, then sent, each after its own message (#610). The
    steps since the session's last message are kept by name in the hook's notes, which the next
    message clears (`handle`). A folder without .git has no notes: only steps in one command
    are seen there."""
    def refusal(earlier: list[str]) -> str | None:
        return gg.sequence_refusal("Bash", {"command": cmd}, None, earlier)
    steps = gg.grading_steps(cmd)
    if not Path(root, ".git").is_dir() or not (steps or refusal(list(gg._STEPS))):
        return refusal([])
    session = event.get("session_id") or ""
    try:
        with _locked(root):  # Codex can run two commands at once: check and note in one go
            data = _load(root)
            noted = dict(data.get("steps") or {})
            earlier = list(noted.get(session) or [])
            if why := refusal(earlier):
                return why
            if set(steps) - set(earlier):
                noted[session] = [*earlier, *steps]
                data["steps"] = dict(list(noted.items())[-_KEEP_SESSIONS:])
                _save(root, data)
    except (OSError, ValueError):  # TimeoutError is an OSError
        return ("The notes on which grading steps were done couldn't be read, so nothing was run. Tell the "
                "instructor, and try again after their next message.")
    return None


def _pre_tool(event: dict, root: Path) -> str:
    written = _unwrap(((event.get("tool_input") or {}).get("command") or "").strip())
    cmd = gg.plain_options(written)
    try:
        refusal = gg.shell_refusal(written) or gg.shell_refusal(cmd) or _step_too_soon(cmd, event, root)
    except Exception:  # noqa: BLE001 — Codex's hook can't ask, so a command it can't check is refused
        refusal = ("The safety check couldn't read this command, so nothing was run. "
                   "Write it more simply.")
    if refusal:
        return _deny(refusal)
    # A report's title/body can name a Canvas writer while describing a bug. If the
    # shell command is exactly one toolkit run, classify the executable, not words in
    # its arguments (otherwise cb_report_bug can consume the Canvas change allowance).
    # `_single_tool_run` intentionally rejects extra `lib/tools/` strings in
    # arguments. Bug report prose often includes a full example command, so identify
    # the leading toolkit executable independently for this early classification.
    try:
        words = shlex.split(cmd)
    except ValueError:
        words = []
    leading_tool = next((Path(w).name for w in words
                         if re.fullmatch(r"(?:[\w.-]+/)*lib/tools/[\w-]+\.py", w)), None)
    needs = _needs_the_instructor(cmd)
    on = automatic_mode.is_on(root)
    one_word_each = not gg.has_shell_words(written)
    if needs and not (on and one_word_each and _covered(cmd)):
        if refusal := _refuse_unless_the_instructor_is_asked(event, root):
            return refusal
    if on and needs and _allowed_by_older_rules(cmd, event, root):
        return _deny("The instructor's own comments always ask for their click now, and this Codex "
                     "session started before that. Nothing was changed. Ask them to restart Codex, "
                     "then send the comment again.")
    if leading_tool and leading_tool not in _WRITERS and _one_command(cmd):
        return ""
    if not _mentions_writer(cmd):
        return ""
    if not on:
        if not needs:
            return ""
        try:
            data = _load(root)
        except (OSError, ValueError):
            return ""  # off: the rules decide
        started = (data.get("sessions") or {}).get(event.get("session_id") or "")
        off_at = data.get("off_at")
        if off_at and (not started or started < off_at):
            return _deny("Automatic mode was turned off after this Codex session started, and "
                         "Codex reads its rules only when it starts. Ask the instructor to "
                         "restart Codex so every change to Canvas asks again; nothing was run.")
        return ""
    if event.get("agent_id") or event.get("agent_type"):
        return _deny("Automatic mode allows a change to Canvas only from the conversation "
                     "with the instructor, not from a sub-agent. " + _ASK_FIRST)
    if not one_word_each or gg._single_tool_run(cmd) is None:
        if not _looks_like_a_run(cmd):
            return ""
        return _deny("Automatic mode allows one plain run of one tool at a time: no other "
                     "commands, loops or substitutions alongside it. Run the tool on its own. "
                     + _ASK_FIRST)
    if not _covered(cmd):
        return ""  # a preview, or a change whose rule still asks the instructor
    if gg.own_words(cmd):  # #1163: only the instructor's click says they wrote the words
        return _deny("Automatic mode doesn't cover comments sent without a disclosure tag, as the "
                     "instructor's own words. Nothing was changed. Make the change without the "
                     "comment, then send the comment with grader_letter_comments.py --user-id "
                     "--comment, which asks for their click.")
    turn = event.get("turn_id") or ""
    with _locked(root):
        data = _load(root)
        if not turn or turn != data.get("human_turn"):
            return _deny("Automatic mode allows a change to Canvas only in reply to the "
                         "instructor's own message, and this one couldn't be matched to it. "
                         + _ASK_FIRST)
        if turn in (data.get("changed_turns") or []):
            return _deny("This would be a second change to Canvas since the instructor's last "
                         "message; automatic mode allows one. " + _ASK_FIRST)
        data["changed_turns"] = ((data.get("changed_turns") or []) + [turn])[-_KEEP_SESSIONS:]
        # The pass the tool itself checks before changing Canvas (review, #784): with
        # allow rules, it is what stops a change when this hook isn't running.
        tool = gg._single_tool_run(cmd)
        if tool is None:  # _covered() already ruled this out; keep the type and fail closed.
            raise ValueError("covered command has no single toolkit tool")
        tool_index = next(i for i, word in enumerate(words)
                          if re.fullmatch(r"(?:[\w.-]+/)*lib/tools/" +
                                          re.escape(tool), word))
        scoped_environment = {}
        for word in words[:tool_index]:
            match = re.fullmatch(r"([A-Za-z_][A-Za-z0-9_]*)=(.*)", word)
            if match:
                scoped_environment[match.group(1)] = match.group(2)
        data["pass"] = {"tool": tool, "path": words[tool_index],
                        "args": words[tool_index + 1:], "env": scoped_environment,
                        "course_switch": scoped_environment.get(
                            "CB_COURSE_SWITCH", os.environ.get("CB_COURSE_SWITCH")),
                        "at": time.time()}
        if tool == _BATCH_RUNNER:
            nonce = secrets.token_urlsafe(24)
            data["pass"]["batch_nonce"] = nonce
            data["batch_bootstrap"] = {"nonce": nonce,
                                       "args": words[tool_index + 1:],
                                       "at": time.time()}
        _save(root, data)
    return ""


def begin_approved_batch(root: Path, nonce: str, digest: str,
                         operations: list[dict], argv: list[str] | None = None) -> None:
    """Arm the exact child runs of a plan whose runner consumed its one-use hook pass."""
    given = list(sys.argv if argv is None else argv)
    args = given[1:] if given and Path(given[0]).name == _BATCH_RUNNER else given
    if "--apply" not in args or "--sha256" not in args:
        raise ValueError("The approved batch runner arguments could not be checked.")
    hash_index = args.index("--sha256")
    if hash_index + 1 >= len(args) or args[hash_index + 1] != digest:
        raise ValueError("The approved plan hash does not match the runner command.")
    with _locked(root):
        data = _load(root)
        bootstrap = data.get("batch_bootstrap") or {}
        if (bootstrap.get("nonce") != nonce or bootstrap.get("args") != args
                or time.time() - float(bootstrap.get("at") or 0) > _BATCH_PASS_SECONDS
                or not automatic_mode.is_on(root)
                or not os.environ.get("CODEX_THREAD_ID")):
            raise ValueError("The batch approval pass is missing or expired.")
        data.pop("batch_bootstrap", None)
        data["batch"] = {"nonce": nonce, "digest": digest, "operations": operations,
                         "index": 0, "at": time.time()}
        _save(root, data)


def consume_approved_batch(root: Path, nonce: str, tool: str, path: str, args: list[str],
                           course_switch: str | None) -> bool:
    """Consume the next exact writer invocation in an approved batch, once."""
    with _locked(root):
        data = _load(root)
        batch = data.get("batch") or {}
        operations = batch.get("operations") or []
        index = batch.get("index", -1)
        if (batch.get("nonce") != nonce or time.time() - float(batch.get("at") or 0)
                > _BATCH_PASS_SECONDS or not isinstance(index, int)
                or index < 0 or index >= len(operations)):
            return False
        operation = operations[index]
        if (operation.get("tool") != tool or operation.get("path") != path
                or operation.get("args") != args
                or operation.get("course_switch") != course_switch):
            return False
        index += 1
        if index == len(operations):
            data.pop("batch", None)
        else:
            batch["index"] = index
            data["batch"] = batch
        _save(root, data)
        return True


def _fingerprint(secret: str) -> str:
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


def note_approved_run(root: Path, tool: str, env) -> None:
    """The run the instructor said yes to has started (#1159). When it starts other tools,
    it gets a secret they inherit. The notes keep only its fingerprint and this process's
    number, and drop both when the run ends."""
    if tool not in STARTS:
        return
    secret = secrets.token_urlsafe(24)
    with _locked(root):
        data = _load(root)
        now = time.time()
        runs = {k: r for k, r in (data.get("runs") or {}).items() if now - float(r.get("at") or 0) <= _RUN_SECONDS}
        runs[_fingerprint(secret)] = {"tool": tool, "at": now, "pid": os.getpid()}
        data["runs"] = runs
        _save(root, data)
    env[RUN_SECRET] = secret
    atexit.register(end_approved_run, root, secret)


def started_by_approved_run(root: Path, tool: str, secret: str, parent: int | None = None) -> bool:
    """This tool was started by a run the instructor said yes to, and is one that run starts.
    The run itself has to be what started it; Windows can put a launcher in between, so
    there the secret, which ends with the run, decides."""
    with _locked(root):
        run = (_load(root).get("runs") or {}).get(_fingerprint(secret)) or {}
    parent = os.getppid() if parent is None else parent
    return (time.time() - float(run.get("at") or 0) <= _RUN_SECONDS
            and tool in STARTS.get(str(run.get("tool")), frozenset())
            and (os.name == "nt" or run.get("pid") == parent))


def end_approved_run(root: Path, secret: str) -> None:
    """The run is over: its secret opens nothing more."""
    try:
        with _locked(root):
            data = _load(root)
            if (data.get("runs") or {}).pop(_fingerprint(secret), None):
                _save(root, data)
    except (OSError, ValueError):
        pass  # it also runs out by itself


def end_approved_batch(root: Path, nonce: str) -> None:
    """Discard unused child passes after a plan completes or stops on an error."""
    with _locked(root):
        data = _load(root)
        batch = data.get("batch") or {}
        bootstrap = data.get("batch_bootstrap") or {}
        if batch.get("nonce") == nonce:
            data.pop("batch", None)
        if bootstrap.get("nonce") == nonce:
            data.pop("batch_bootstrap", None)
        _save(root, data)


def handle(event: dict, root: Path) -> str:
    """One hook event's output ("" for no decision)."""
    name = event.get("hook_event_name")
    if name == "PreToolUse":
        given = event.get("tool_input") or {}
        tool = event.get("tool_name") or ""
        # A tool that gives its input as "command" (apply_patch's patch) is read as
        # text, so a patch's file headers can be found (#817)
        text = (given.get("command") if tool == "Bash" or isinstance(given.get("command"), str)
                else json.dumps(given))
        text = str(text or "")
        if (gg._touches_switch(text, "Bash" if tool == "Bash" else "Write")
                or tool == "Bash" and gg._touches_switch(gg.plain_options(text), "Bash")):
            return _deny("The automatic-mode switch and its notes are changed only by "
                         "automatic_mode.py, on the instructor's request; nothing was run.")
        if tool != "Bash":
            return ""
        try:
            return _pre_tool(event, root)
        except Exception:  # noqa: BLE001 — a change it can't check is denied, on or off
            if automatic_mode.is_on(root):
                return _deny("The automatic-mode check couldn't run, so this change to Canvas "
                             "wasn't allowed. " + _ASK_FIRST)
            try:
                needs = _needs_the_instructor(str(given.get("command") or ""))
            except Exception:  # noqa: BLE001
                needs = _mentions_writer(str(given.get("command") or ""))
            return _deny("The check that the instructor is asked about this change couldn't "
                         "run, so nothing was changed. Tell the instructor, and restart Codex "
                         "before trying again.") if needs else ""
    if name not in ("UserPromptSubmit", "SessionStart"):
        return ""
    if event.get("agent_id") or event.get("agent_type"):
        return ""  # a sub-agent's prompt never starts the instructor's turn
    try:
        with _locked(root):
            try:
                data = _load(root)
            except (OSError, ValueError):
                data = {}
            data["hook_seen"] = time.time()
            if name == "UserPromptSubmit":
                data["human_turn"] = event.get("turn_id") or ""
                (data.get("steps") or {}).pop(event.get("session_id") or "", None)
            else:
                sessions = dict(data.get("sessions") or {})
                sessions[event.get("session_id") or ""] = time.time()
                data["sessions"] = dict(list(sessions.items())[-_KEEP_SESSIONS:])
            _save(root, data)
    except (OSError, TimeoutError):
        return ""
    if name == "SessionStart":
        try:  # the hook runs, so the rules may now allow what it covers (#784)
            import allow_learning
            allow_learning.ensure_codex_asks(root, True, automatic_mode._toolkit_subdir())
        except Exception:  # noqa: BLE001
            pass
        text = "\n\n".join(t for t in (automatic_mode.notice(root), _OUTSIDE_SANDBOX) if t)
        return json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart",
                                                  "additionalContext": text}})
    return ""


# Found live (#784): an approved run that asks can still run inside Codex's sandbox, where
# uv can't open its package cache and Canvas can't be reached; the run fails (the
# instructor's turn-off failed and automatic mode stayed on). Say so up front.
_OUTSIDE_SANDBOX = (
    "In this course folder, run the toolkit's tools (uv run ... lib/tools/<tool>.py) "
    "outside the sandbox: request escalated permissions for each run from the start. Inside "
    "it they can't open uv's package cache or reach Canvas, so they stop before doing "
    "anything, even after the instructor approves. If a run stops with uv's \"Could not "
    "acquire lock\", the tool never started: tell the instructor it wasn't done and run it "
    "again outside the sandbox. If a run that changes Canvas stops with any other error, it's "
    "unsure: read the change back from Canvas before running it again, and say what you'll "
    "re-run.")


def _root() -> Path:
    return automatic_mode._root()


def run_hook(stdin_text: str) -> str:
    root = _root()
    try:
        event = json.loads(stdin_text or "{}")
    except ValueError:
        event = None
    if not isinstance(event, dict):  # can't tell what it is: denied only while on
        return _deny("The automatic-mode check couldn't read this command. " + _ASK_FIRST) \
            if automatic_mode.is_on(root) else ""
    return handle(event, root)


if __name__ == "__main__":
    out = run_hook(sys.stdin.read())
    if out:
        print(out)

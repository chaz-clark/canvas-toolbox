"""Unit + integration tests — grade_guardian PreToolUse hook (issue #213).

The hook is the harness-level seam that catches what in-tool gates can't: a direct
Canvas grade write that never goes through grader_push.py. These tests pin the two
things that matter — it DENIES the bypass paths, and it does NOT get in the way of
the sanctioned tools / ordinary work (a guardrail that cries wolf gets disabled).
"""
import json
import subprocess
import sys

import pytest
from pathlib import Path

_TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

from grade_guardian import (evaluate, ensure_hook, hook_command,  # noqa: E402
                            _extract_script_paths, ask_reason, _grader_push_checkpoint,
                            load_zone2, compile_zone2, zone2_summary)

_BYPASS_BODY = ('import requests\n'
                'requests.put("https://x.instructure.com/api/v1/courses/1/assignments/2/'
                'submissions/3", data={"submission[posted_grade]": "90"})\n')

HOOK = _TOOLS_DIR / "grade_guardian.py"


# --- ensure_hook: idempotent, non-clobbering settings.json merge -----------

def test_ensure_hook_adds_to_empty_settings():
    new, changed = ensure_hook({})
    assert changed is True
    cmds = [h["command"] for e in new["hooks"]["PreToolUse"] for h in e["hooks"]]
    assert any("grade_guardian" in c for c in cmds)


def test_ensure_hook_is_idempotent():
    once, _ = ensure_hook({})
    twice, changed = ensure_hook(once)
    assert changed is False
    assert twice == once  # no duplicate entry


def test_ensure_hook_preserves_existing_settings():
    """Must not clobber a course repo's existing permissions/other hooks."""
    existing = {"permissions": {"allow": ["Bash(git status)"]},
                "hooks": {"PreToolUse": [{"matcher": "Read",
                                          "hooks": [{"type": "command", "command": "other.sh"}]}]}}
    new, changed = ensure_hook(existing)
    assert changed is True
    assert new["permissions"] == existing["permissions"]          # untouched
    cmds = [h["command"] for e in new["hooks"]["PreToolUse"] for h in e["hooks"]]
    assert "other.sh" in cmds and any("grade_guardian" in c for c in cmds)


def test_ensure_hook_does_not_mutate_input():
    original = {}
    ensure_hook(original)
    assert original == {}  # deepcopy, not in-place


# --- hook_command: FAIL OPEN on a missing script (never brick a session) ----

def test_hook_command_fails_open_when_script_missing(tmp_path):
    """A wrong path / uninstalled toolkit must ALLOW the tool (exit 0), not block
    it. Regression for the standalone doubled-path brick: a bare `python3 <missing>`
    exits 2 (= deny) and locks out every tool, including the Read/Edit to fix it."""
    import os
    cmd = hook_command()  # $CLAUDE_PROJECT_DIR/canvas-toolbox/lib/tools/grade_guardian.py
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(tmp_path)}  # no canvas-toolbox/ here
    r = subprocess.run(cmd, shell=True, env=env, input="{}", capture_output=True, text=True)
    assert r.returncode == 0  # missing script -> fail OPEN


def test_hook_command_propagates_deny_when_script_present(tmp_path):
    """When the guardian IS present, its exit code must propagate unchanged — a
    deny (exit 2) must not be swallowed by the fail-open wrapper."""
    import os
    d = tmp_path / "canvas-toolbox" / "lib" / "tools"
    d.mkdir(parents=True)
    (d / "grade_guardian.py").write_text("import sys\nsys.exit(2)\n", encoding="utf-8")
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(tmp_path)}
    r = subprocess.run(hook_command(), shell=True, env=env, input="{}", capture_output=True, text=True)
    assert r.returncode == 2  # present + denies -> deny propagates


def _store_stub_path(tmp_path):
    """A PATH whose first `python3` behaves like the Windows Microsoft Store
    alias (#467): prints an install prompt and exits 49. A working `python` sits
    behind it, as on the reporter's machine once uv is the only real interpreter."""
    import os
    b = tmp_path / "bin"
    b.mkdir()
    stub = b / "python3"
    stub.write_text("#!/bin/sh\necho 'Python was not found; run without arguments "
                    "to install from the Microsoft Store' >&2\nexit 49\n")
    stub.chmod(0o755)
    (b / "python").symlink_to(sys.executable)
    return f"{b}{os.pathsep}{os.environ['PATH']}"


def test_hook_command_skips_a_python3_that_cannot_run(tmp_path):
    """#467: a `python3` that exists but can't run (the Windows Store stub) must
    not turn the guardian off. The deny still has to come through as exit 2."""
    import os
    d = tmp_path / "canvas-toolbox" / "lib" / "tools"
    d.mkdir(parents=True)
    (d / "grade_guardian.py").write_text("import sys\nsys.exit(2)\n", encoding="utf-8")
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(tmp_path),
           "PATH": _store_stub_path(tmp_path)}
    r = subprocess.run(hook_command(), shell=True, env=env, input="{}", capture_output=True, text=True)
    assert r.returncode == 2


def test_hook_command_passes_stdin_to_the_guardian(tmp_path):
    """Probing for an interpreter must not eat the tool-call JSON on stdin."""
    import os
    d = tmp_path / "canvas-toolbox" / "lib" / "tools"
    d.mkdir(parents=True)
    (d / "grade_guardian.py").write_text(
        "import sys\nsys.exit(2 if sys.stdin.read() == 'PAYLOAD' else 0)\n", encoding="utf-8")
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(tmp_path),
           "PATH": _store_stub_path(tmp_path)}
    r = subprocess.run(hook_command(), shell=True, env=env, input="PAYLOAD",
                       capture_output=True, text=True)
    assert r.returncode == 2


# The launch line every install before #467 wrote. Kept here verbatim: it is
# what an existing course's .claude/settings.json still holds.
def _pre_467_command(subdir):
    prefix = f"{subdir}/" if subdir else ""
    return (f'sh -c \'f="$CLAUDE_PROJECT_DIR/{prefix}lib/tools/grade_guardian.py"; '
            f'[ -f "$f" ] || exit 0; exec python3 "$f"\'')


def _no_python_path(tmp_path, uv_exit):
    """Every interpreter name is a non-working stub; `uv` exits `uv_exit`."""
    b = tmp_path / "nopy"
    b.mkdir()
    for name in ("python3", "python", "py"):
        (b / name).write_text("#!/bin/sh\nexit 49\n")
        (b / name).chmod(0o755)
    (b / "uv").write_text(f"#!/bin/sh\necho 'No interpreter found' >&2\nexit {uv_exit}\n")
    (b / "uv").chmod(0o755)
    return f"{b}:/bin:/usr/bin"


def test_hook_command_no_working_python_is_visible_but_not_a_deny(tmp_path):
    """#467: no Python, and uv can't start one either (it exits 2, the deny
    code). The hook must exit 1, never 2, or every tool call is blocked,
    including the Read/Edit needed to fix it."""
    import os
    d = tmp_path / "lib" / "tools"
    d.mkdir(parents=True)
    (d / "grade_guardian.py").write_text("import sys\nsys.exit(2)\n", encoding="utf-8")
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(tmp_path),
           "PATH": _no_python_path(tmp_path, uv_exit=2)}
    r = subprocess.run(hook_command(""), shell=True, env=env, input="{}",
                       capture_output=True, text=True)
    assert r.returncode == 1
    assert "no working Python" in r.stdout + r.stderr


@pytest.mark.parametrize("subdir", ["canvas-toolbox", ""])
def test_ensure_hook_upgrades_the_direct_python3_command(subdir):
    """The even earlier launch line (4d6b4ba) was also a bare python3."""
    prefix = f"{subdir}/" if subdir else ""
    old_cmd = f'python3 "${{CLAUDE_PROJECT_DIR}}/{prefix}lib/tools/grade_guardian.py"'
    old = {"hooks": {"PreToolUse": [{"matcher": "Bash|Write|Edit|Read",
           "hooks": [{"type": "command", "command": old_cmd}]}]}}
    new, changed = ensure_hook(old, toolkit_subdir=subdir)
    assert changed
    assert new["hooks"]["PreToolUse"][0]["hooks"][0]["command"] == hook_command(subdir)


@pytest.mark.parametrize("subdir", ["canvas-toolbox", ""])
def test_ensure_hook_upgrades_the_pre_467_command(subdir):
    """#467: cb_update has to reach installs that already have the bare-python3
    hook, or every existing Windows course keeps a guardian that never runs."""
    old = {"hooks": {"PreToolUse": [{"matcher": "Bash|Write|Edit|Read",
           "hooks": [{"type": "command", "command": _pre_467_command(subdir)}]}]}}
    new, changed = ensure_hook(old, toolkit_subdir=subdir)
    assert changed
    cmds = [h["command"] for e in new["hooks"]["PreToolUse"] for h in e["hooks"]]
    assert cmds == [hook_command(subdir)]


def test_ensure_hook_leaves_a_customized_guardian_hook_alone():
    custom = {"hooks": {"PreToolUse": [{"matcher": "Bash",
              "hooks": [{"type": "command",
                         "command": "/opt/py/bin/python lib/tools/grade_guardian.py"}]}]}}
    new, changed = ensure_hook(custom, toolkit_subdir="")
    assert not changed and new == custom


# --- DENY: the paths the #213 incident used --------------------------------

def test_denies_curl_put_to_submissions():
    cmd = ("curl -X PUT https://byui.instructure.com/api/v1/courses/1/assignments/"
           "2/submissions/3 -d submission[posted_grade]=90")
    assert evaluate("Bash", {"command": cmd}) is not None


def test_denies_inline_python_requests_put():
    cmd = ("python -c 'import requests; requests.put(\"https://x.instructure.com/"
           "api/v1/courses/1/assignments/2/submissions/3\", "
           "data={\"submission[posted_grade]\": \"90\"})'")
    assert evaluate("Bash", {"command": cmd}) is not None


def test_denies_writing_the_bypass_script_at_creation():
    """The core catch: a Bash hook can't see inside `python /tmp/push.py`, but the
    Write hook sees the file contents as the script is created. Claude Code's Write
    tool sends the body as `content` — reading the wrong key silently blinded this
    catch and let a hand-written push script through (the guardian field-name bug)."""
    body = ('import requests\n'
            'requests.put("https://x.instructure.com/api/v1/courses/1/assignments/2/'
            'submissions/3", data={"submission[posted_grade]": "90"})\n')
    reason = evaluate("Write", {"file_path": "/tmp/push_kc_grades.py", "content": body})
    assert reason is not None
    assert "grader_push.py" in reason  # the denial redirects to the safe path


def test_denies_bypass_script_regardless_of_body_key():
    """Regression: the guard must read the body from whatever key the client uses —
    `content` (Claude Code Write), `file_contents` (legacy/alt), `new_string` (Edit)."""
    body = ('requests.put("https://x.instructure.com/api/v1/courses/1/assignments/2/'
            'submissions/3", data={"submission[posted_grade]": "90"})')
    for key in ("content", "file_contents", "new_string"):
        assert evaluate("Write", {"file_path": "/tmp/p.py", key: body}) is not None, key


@pytest.mark.parametrize("call", [
    '_cr.request("PUT", url, client=requests, data={"submission[posted_grade]": "90"})',
    '_cr.answer("PUT", url, data={"submission[posted_grade]": "90"})',
    'send_once(base, cid, h, aid, uid, {"comment[text_comment]": "hi"}, before=0)',
    "_req('PUT', url, data={'comment[text_comment]': 'hi'})",
    'requests.request("POST", url, data={"submission[posted_grade]": "90"})',
])
def test_denies_a_bypass_that_passes_the_method_as_a_word(call):
    """#605: grader_push writes through the shared retry wrapper (_req / _cr.request
    with "PUT" as a word). A bypass copying that shape must be caught too."""
    body = ('url = "https://x.instructure.com/api/v1/courses/1/assignments/2/submissions/3"\n'
            + call + "\n")
    assert evaluate("Write", {"file_path": "/tmp/p.py", "content": body}) is not None


def test_a_read_through_the_wrapper_is_not_a_write():
    body = ('url = "https://x.instructure.com/api/v1/courses/1/assignments/2/submissions/3"\n'
            '_req("GET", url)\n')
    assert evaluate("Write", {"file_path": "/tmp/p.py", "content": body}) is None


def test_denies_edit_that_introduces_a_canvas_write():
    body = 'requests.post("https://x.instructure.com/api/v1/courses/1/assignments/2/submissions/3")'
    assert evaluate("Edit", {"file_path": "grading/kc3/hack.py", "new_string": body}) is not None


def test_denies_a_bypass_that_zeroes_quiz_scores_without_posted_grade(tmp_path):
    """#317 Phase 9: a Classic Quiz grade can be changed WITHOUT ever touching
    posted_grade or an /assignments/.../submissions URL — grader_quiz_clear_pending.py's
    own sanctioned mechanism is PUT .../quizzes/{qid}/submissions/{id} with
    {"questions": {q: {"score": 0}}}. A cross-check that every sanctioned writer's
    real payload would actually be caught by this pattern (test_safety_regression.py)
    found this shape wasn't covered — a hand-written bypass mimicking it would have
    gone undetected. Regression-pinned here against the real fix."""
    body = ('requests.put(f"{base}/api/v1/courses/{cid}/quizzes/{qid}/submissions/{sid}", '
            'json={"quiz_submissions": [{"questions": {"123": {"score": 0}}}]})')
    reason = evaluate("Write", {"file_path": "/tmp/zero_quiz.py", "content": body})
    assert reason is not None


# --- DENY: RUNNING an existing bypass script (the run-catch, third leg) --------

def test_extract_script_paths_finds_py_tokens_not_dot_python():
    paths = _extract_script_paths("uv run python ./g/fix_push.py --course S1")
    assert "./g/fix_push.py" in paths
    # `python` / `.python` must NOT be captured as a script path
    assert not any(p.endswith("python") for p in _extract_script_paths("python3 foo"))


def test_denies_running_existing_bypass_script(tmp_path):
    """The gap that stacked comments + graded Test Student in the field: an already-
    existing hand-written push script, RUN via `python x.py`. The command string has
    no write verb; the write is inside the file. The guard reads it and blocks."""
    script = tmp_path / "fix_push.py"
    script.write_text(_BYPASS_BODY, encoding="utf-8")
    reason = evaluate("Bash", {"command": f"uv run python {script} --course S1"})
    assert reason is not None
    assert "grader_push.py" in reason


def test_denies_running_bypass_script_via_relative_path(tmp_path, monkeypatch):
    """Relative script paths resolve against CLAUDE_PROJECT_DIR (how Claude Code
    runs commands from the repo root)."""
    (tmp_path / "grading").mkdir()
    (tmp_path / "grading" / "push.py").write_text(_BYPASS_BODY, encoding="utf-8")
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
    assert evaluate("Bash", {"command": "python grading/push.py"}) is not None


def test_allows_running_ordinary_python_script(tmp_path):
    """A non-Canvas script (no write signature) runs freely — no over-blocking."""
    script = tmp_path / "analyze.py"
    script.write_text("import pandas as pd\nprint('hello')\n", encoding="utf-8")
    assert evaluate("Bash", {"command": f"python {script}"}) is None


def test_run_catch_fails_open_on_unreadable_script():
    """A path that doesn't resolve → can't read the body → ALLOW (fail open); the
    guard must never brick a session because a path didn't exist."""
    assert evaluate("Bash", {"command": "python /nope/does_not_exist.py"}) is None


def test_run_catch_does_not_reread_grader_push(tmp_path, monkeypatch):
    """grader_push.py under lib/tools/ legitimately contains Canvas writes — running
    it must stay exempt (the run-catch skips lib/tools/ before reading)."""
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
    assert evaluate("Bash", {"command":
        "uv run python canvas-toolbox/lib/tools/grader_push.py --push"}) is None


def test_denies_reading_ferpa_zone2_files():
    for p in ("grading/.deid_master.csv", "grading/kc3/.keymap.json",
              "grading/kc3/submissions_raw/foo.ipynb"):
        assert evaluate("Read", {"file_path": p}) is not None, p


# --- ALLOW: the sanctioned tool + ordinary work ----------------------------

def test_allows_running_grader_push():
    for cmd in (
        "uv run python canvas-toolbox/lib/tools/grader_push.py --challenge-dir grading/kc3 --push",
        "python lib/tools/grader_push.py --challenge-dir grading/kc3 --mark-reviewed",
    ):
        assert evaluate("Bash", {"command": cmd}) is None, cmd


def test_allows_ordinary_bash():
    for cmd in ("git status", "ls grading/", "curl https://api.github.com/repos/x/y",
                "uv run pytest lib/tests/ -q"):
        assert evaluate("Bash", {"command": cmd}) is None, cmd


def test_allows_editing_the_toolkit_source():
    """The tools legitimately contain requests.put to Canvas — editing them is the
    reviewed path, not a bypass."""
    body = 'requests.put(f"{base}/api/v1/courses/{cid}/assignments/{aid}/submissions/{uid}")'
    assert evaluate("Write", {"file_path": "/repo/lib/tools/grader_push.py",
                              "content": body}) is None


def test_allows_docs_with_example_code():
    """A design doc that shows the bad pattern as an EXAMPLE is prose, not a script."""
    body = "Bad: `requests.put('.../submissions/3', data={'submission[posted_grade]':'90'})`"
    assert evaluate("Write", {"file_path": "docs/grading_enforcement_A3.md",
                              "content": body}) is None


def test_allows_feedback_and_non_ferpa_reads():
    for p in ("grading/kc3/feedback/KC3-ABC.md", "README.md", "grading/kc3/config.json"):
        assert evaluate("Read", {"file_path": p}) is None, p


def test_payload_mention_without_a_write_verb_is_allowed():
    """Guard against over-blocking: prose/config that merely names `posted_grade`
    without an actual write call must pass."""
    assert evaluate("Bash", {"command": "grep posted_grade grading/kc3/config.json"}) is None


# --- Integration: drive the real hook exactly as Claude Code does ----------

def _run_hook(payload: dict) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(HOOK)],
                          input=json.dumps(payload), capture_output=True, text=True)


def test_hook_exits_2_and_redirects_on_a_bypass_write():
    r = _run_hook({"tool_name": "Write",
                   "tool_input": {"file_path": "/tmp/push.py",
                                  "content": 'requests.put("https://x.instructure.com/'
                                  'api/v1/courses/1/assignments/2/submissions/3")'}})
    assert r.returncode == 2
    assert "grader_push.py" in r.stderr


def test_hook_exits_0_on_allowed_call():
    r = _run_hook({"tool_name": "Bash", "tool_input": {"command": "git status"}})
    assert r.returncode == 0


def test_hook_fails_open_on_garbage_stdin():
    """A guardrail must never brick the session — malformed input → allow (exit 0)."""
    r = subprocess.run([sys.executable, str(HOOK)], input="not json",
                       capture_output=True, text=True)
    assert r.returncode == 0


# --- ASK layer (#264, #265): force an in-chat prompt at BOTH AI-drafted checkpoints ---

def test_asks_on_ai_drafted_push():
    """grader_push --push writing AI-drafted comments → the guardian asks (the human
    review gate moved here now that --yes is honored, so no terminal keystroke)."""
    cmd = "uv run python canvas-toolbox/lib/tools/grader_push.py --challenge-dir grading/kc3 --push"
    assert _grader_push_checkpoint(cmd) == "push"
    assert ask_reason("Bash", {"command": cmd}) is not None


def test_asks_on_mark_reviewed():
    """#265: --mark-reviewed must ALSO prompt — else an agent runs `--mark-reviewed
    --yes` and self-attests review without ever showing the human _all_comments.md."""
    cmd = "uv run python canvas-toolbox/lib/tools/grader_push.py --challenge-dir grading/kc3 --mark-reviewed --yes"
    assert _grader_push_checkpoint(cmd) == "review"
    assert ask_reason("Bash", {"command": cmd}) is not None


def test_asks_on_comments_only_push():
    """--comments-only --push posts AI-drafted comments to students → it MUST trip the
    guardian pop-up like any other AI-drafted push (it is NOT the value-only path)."""
    cmd = "uv run python canvas-toolbox/lib/tools/grader_push.py --challenge-dir grading/kc3 --comments-only --push"
    assert _grader_push_checkpoint(cmd) == "push"
    assert ask_reason("Bash", {"command": cmd}) is not None


def test_asks_on_roster_csv_push():
    """--roster-csv --push posts comments to students (incl. non-submitters) → it MUST
    trip the guardian pop-up (it's a comment write on the AI-drafted path)."""
    cmd = "uv run python canvas-toolbox/lib/tools/grader_push.py --challenge-dir grading/fpr --roster-csv ns.csv --assignment-id 5 --push"
    assert _grader_push_checkpoint(cmd) == "push"
    assert ask_reason("Bash", {"command": cmd}) is not None


def test_no_ask_on_dry_run():
    """No --push / --mark-reviewed (dry-run) is not a checkpoint — no prompt. A
    --comments-only dry-run (no --push) likewise doesn't write, so no prompt."""
    for cmd in (
        "uv run python canvas-toolbox/lib/tools/grader_push.py --challenge-dir grading/kc3 --assignment-id 5",
        "uv run python canvas-toolbox/lib/tools/grader_push.py --challenge-dir grading/kc3 --comments-only",
    ):
        assert _grader_push_checkpoint(cmd) is None, cmd
        assert ask_reason("Bash", {"command": cmd}) is None, cmd


_NO_COMMENTS = (("--grade-only", "Send grades to"), ("--test-user 1234", "Send a test grade"),
                ("--retract --retract-keys A-1", "Take back comments"))


@pytest.mark.parametrize("extra,words", _NO_COMMENTS)
def test_grades_alone_a_test_grade_and_taking_back_comments_ask_too(extra, words):
    """#1074: every run that changes Canvas asks (#413), in words that say what it does."""
    base = f"python lib/tools/grader_push.py --challenge-dir grading/kc3 --assignment-id 5 {extra}"
    for verb in ("--push", "--update --yes"):
        asked = ask_reason("Bash", {"command": f"{base} {verb}"})
        assert asked and asked.startswith(words) and "Allow" in asked and "Deny" in asked
    for verb in ("", "--mark-reviewed"):     # nothing is sent
        assert ask_reason("Bash", {"command": f"{base} {verb}"}) is None


def test_a_test_grade_prompt_names_the_comment_and_who_could_see_it():
    base = "python lib/tools/grader_push.py --challenge-dir g --test-user 5 --assignment-id 5 --update"
    assert "test comment" in ask_reason("Bash", {"command": base})
    alone = ask_reason("Bash", {"command": base + " --grade-only"})
    assert "comment" not in alone and "real student" in alone


def test_comments_by_user_id_ask_as_comments_whatever_else_is_there():
    """grader_push takes --roster-csv first, so the prompt does too."""
    cmd = ("python lib/tools/grader_push.py --challenge-dir g --roster-csv n.csv --grade-only "
           "--assignment-id 5 --update")
    assert _grader_push_checkpoint(cmd) == "push"
    assert ask_reason("Bash", {"command": cmd}).startswith("Send comments to")


def test_each_command_in_a_chain_asks_in_its_own_words():
    gp = "uv run python lib/tools/grader_push.py --challenge-dir g --assignment-id 5"
    asked = ask_reason("Bash", {"command": f"{gp} --test-user 9 && {gp} --update --yes"})
    assert asked.startswith("Send grades and comments")          # the first is a preview
    asked = ask_reason("Bash", {"command": f"{gp} --retract --update; {gp} --grade-only --update"})
    assert "Take back comments" in asked and "Send grades to" in asked
    standing = "uv run python lib/tools/grader_standing.py --challenge-dir g --assignment-id 6 --update --yes"
    alone = ask_reason("Bash", {"command": standing})
    assert alone and ask_reason("Bash", {"command": f"{standing} && {gp} --grade-only"}) == alone
    both = ask_reason("Bash", {"command": f"{standing} && {gp} --grade-only --update"})
    assert alone in both and "Send grades to" in both


@pytest.mark.parametrize("cmd", [
    "F=--update; {gp} $F", "echo --update | xargs {gp}", "bash -c '{gp}; true --update'",
    "for f in --update; do {gp} $f; done", "{gp} \\\n  --update && echo done",
    "uv run python lib/tools/grader_standing.py --update; F=--update; {gp} $F"])
def test_a_command_the_shell_builds_still_asks(cmd):
    gp = "uv run python lib/tools/grader_push.py --challenge-dir g --assignment-id 5"
    assert "Send grades and comments" in ask_reason("Bash", {"command": cmd.format(gp=gp)})


def test_grades_alone_can_still_follow_their_confirm_in_one_turn():
    """The rule against confirming and sending in one turn is about reading AI-drafted
    comments; grades alone have none."""
    import grade_guardian as gg
    confirm = "python lib/tools/grader_push.py --challenge-dir g --mark-reviewed --yes"
    calls = [("Bash", {"command": confirm})]
    assert gg._refusal_for("python lib/tools/grader_push.py --challenge-dir g --grade-only --update", calls) is None
    assert gg._refusal_for("python lib/tools/grader_push.py --challenge-dir g --update", calls)


@pytest.mark.parametrize("extra,_words", _NO_COMMENTS)
def test_automatic_mode_never_covers_them(extra, _words):
    import grade_guardian as gg
    cmd = f"python lib/tools/grader_push.py --challenge-dir g --assignment-id 5 {extra} --update"
    assert gg._canvas_changes(cmd) == 1 and "grader_push.py" in gg._NEVER_AUTOMATIC


def test_no_ask_on_non_grader_push_or_other_tools():
    assert ask_reason("Bash", {"command": "git push origin main"}) is None  # --push, not grader
    assert ask_reason("Write", {"file_path": "x.py", "content": "grader_push --push"}) is None


def test_hook_emits_ask_json_on_ai_drafted_push():
    """End-to-end: the real hook prints permissionDecision 'ask' (exit 0) so Claude
    Code prompts the instructor — the in-chat attestation that replaced the terminal."""
    for cmd in (
        "uv run python canvas-toolbox/lib/tools/grader_push.py --challenge-dir grading/kc3 --push",
        "uv run python canvas-toolbox/lib/tools/grader_push.py --challenge-dir grading/kc3 --mark-reviewed --yes",
    ):
        r = _run_hook({"tool_name": "Bash", "tool_input": {"command": cmd}})
        assert r.returncode == 0, cmd
        out = json.loads(r.stdout)
        assert out["hookSpecificOutput"]["permissionDecision"] == "ask", cmd
        assert out["hookSpecificOutput"]["hookEventName"] == "PreToolUse"
        assert out["hookSpecificOutput"]["permissionDecisionReason"]


# --- FERPA Zone-2 reads in the SHELL (#270): close the `cat .keymap.json` hole ---

def test_bash_blocks_raw_read_of_zone2():
    """Reading a Zone-2 file in the shell (cat/head/tail/open) is blocked — the Read-tool
    block doesn't cover `cat`, and reading the keymap reconstructs identity."""
    for cmd in (
        "cat grading/kc3/.keymap.json",
        "head -5 grading/.deid_master.csv",
        "tail grading/kc3/.review.csv",
        "python3 -c \"import json; print(json.load(open('grading/kc3/.keymap.json')))\"",
    ):
        assert evaluate("Bash", {"command": cmd}) is not None, cmd


def test_bash_allows_metadata_zone2_access():
    """The constitution PERMITS wc/ls/stat — none show rows, so they must still pass.
    And git HEAD is not `head`."""
    for cmd in (
        "wc -l grading/.deid_master.csv",
        "ls -la grading/kc3/submissions_raw/",
        "git log HEAD..main -- grading/.deid_master.csv",   # HEAD != head; metadata verb
    ):
        assert evaluate("Bash", {"command": cmd}) is None, cmd


def test_bash_blocks_a_text_filter_on_a_local_only_file():
    """#872: grep prints the whole row, name included; cut/sed/awk print columns. The
    old `grep <code> … | cut -f1,2` check is deid_lookup.py now (#853)."""
    for cmd in (
        "grep Cole grading/.deid_master.csv",
        "grep S-68BC40 grading/.deid_master.csv | cut -d',' -f1,2",
        "rg -i cole grading/.deid_master.csv",
        "cut -d, -f3 grading/.deid_master.csv",
        "sed -n 2p grading/.deid_master.csv",
        "awk -F, '{print $3}' grading/.deid_master.csv",
        "grep -h user grading/kc3/.keymap.json",
        "egrep x grading/.known_names.txt",
    ):
        assert evaluate("Bash", {"command": cmd}) is not None, cmd


def test_bash_exempts_sanctioned_reidentify_reading_keymap():
    """grader_reidentify legitimately reads the keymap internally — invoking it (a
    lib/tools/ script) with a Zone-2 path as an arg must not be blocked."""
    cmd = ("uv run python canvas-toolbox/lib/tools/grader_reidentify.py "
           "--challenge-dir grading/kc3 --map grading/kc3/.keymap.json")
    assert evaluate("Bash", {"command": cmd}) is None


# --- #334: a stdin filter downstream of a pipe is not a read of a Zone-2 path ---

def test_stdin_filter_after_pipe_is_not_a_zone2_read():
    """`gen.py --out <zone2 path> | tail -8` writes; `tail` filters stdin. It was denied
    because `tail` and the path appeared anywhere in the same command string (#334)."""
    for cmd in (
        "python3 make_grader.py t.js data.json grading/.review.csv 2>&1 | tail -8",
        "python3 make_grader.py grading/.keymap.json 2>&1 | head -60",
        "python3 make.py x grading/.review.csv | less",
    ):
        assert evaluate("Bash", {"command": cmd}) is None, cmd


def test_filters_still_denied_when_they_name_or_feed_a_zone2_file():
    """The relaxation must not open a hole: a filter that names the file, a leading
    `tail file`, `cat`/`open(` anywhere, or content split across `;` segments."""
    for cmd in (
        "echo x | tail -n5 grading/.review.csv",             # filter names the path
        "tail -n5 grading/.review.csv",                       # leading read, not stdin
        "cat grading/.review.csv | head",                     # cat is the read
        "python3 -c \"print(open('grading/.review.csv').read())\" | tail -3",
        "python3 -c \"f='grading/.review.csv'; print(open(f).read())\"",
        "cd grading && tail -n5 .review.csv",                 # after &&, not after a pipe
    ):
        assert evaluate("Bash", {"command": cmd}) is not None, cmd


def test_toolkit_script_exempt_without_a_leading_slash():
    """`python lib/tools/x.py` is the same sanctioned path as `./lib/tools/x.py` (#334)."""
    cmd = ("cd canvas-toolbox && uv run python lib/tools/grader_reidentify.py "
           "--map grading/kc3/.keymap.json")
    assert evaluate("Bash", {"command": cmd}) is None


def test_zone2_denial_names_what_matched():
    """The message must say which read verb and which path tripped it, or the operator
    can't tell which part of a compound command to change (#334)."""
    r = evaluate("Bash", {"command": "ls; cat grading/.review.csv; ls"})
    assert r and "matched read `cat`" in r and ".review.csv" in r


# --- #338: matching is per SEGMENT, aware of quotes and heredocs ---

_Z = "grading/.review.csv"


def test_read_verb_and_zone2_path_in_different_steps_are_not_one_read():
    """Shape A: `open(` reads /dev/null in step 1; step 2 only lists the path (#338)."""
    for cmd in (
        f"python3 -c \"x=open('/dev/null').read()\" && ls {_Z} | wc -l",
        f"python3 -c \"import json; json.load(open('/dev/null'))\" ; wc -l {_Z}",
    ):
        assert evaluate("Bash", {"command": cmd}) is None, cmd


def test_zone2_name_in_a_text_heredoc_is_not_a_read():
    """Shape B: writing a report that MENTIONS the file, via cat/heredoc (#338)."""
    for cmd in (
        f"cat <<'EOF' | wc -c\nthe report mentions {_Z} as words only\nEOF",
        f"cat > note.md <<'EOF'\nthe report mentions {_Z} as words only\nEOF",
        f"cat <<EOF > out.md\nmentions {_Z}\nEOF",
    ):
        assert evaluate("Bash", {"command": cmd}) is None, cmd


def test_code_in_a_heredoc_that_reads_the_path_is_still_denied():
    for cmd in (
        f"python3 - <<'PY'\nimport json\nr=json.load(open('{_Z}'))\nPY",
        f"python3 - <<'PY'\nf='{_Z}'\nprint(open(f).read())\nPY",       # split across lines
        f"cat <<'EOF' | python3 -\nprint(open('{_Z}').read())\nEOF",      # cat feeds python
    ):
        assert evaluate("Bash", {"command": cmd}) is not None, cmd


def test_quoted_code_is_one_unit_so_a_semicolon_inside_it_cannot_split_the_read():
    assert evaluate("Bash", {"command": f"python3 -c \"f='{_Z}'; print(open(f).read())\""}) is not None


def test_indirection_across_steps_is_still_denied():
    """The per-segment check must not open `f=<path> && cat $f`-style holes."""
    for cmd in (
        f"f={_Z} && cat $f",
        f"for f in {_Z}; do cat $f; done",
        f"ls {_Z} | xargs cat",
        f"echo {_Z} | xargs head -5",
        f"while read f; do cat $f; done < {_Z}",         # path arrives by input redirect
        f'cat {_Z}"',                                    # an unterminated quote hides nothing
    ):
        assert evaluate("Bash", {"command": cmd}) is not None, cmd


# --- Zone-2 pattern set: one source, two forms, course-local extension (#278) ---

def test_both_zone2_forms_derive_from_one_list_and_cannot_drift():
    """They were two hand-maintained regexes with a 'kept in sync by hand' comment,
    and had already drifted (case sensitivity, `.*` vs `[^/\\]*`). Same source now."""
    entries, invalid = load_zone2(Path("/nonexistent"))
    assert invalid == []
    path_re, file_re = compile_zone2(entries)
    for stem in (".deid_master.csv", ".known_names.txt", ".keymap.json",
                 ".fetch_log.json", ".review.csv"):
        assert path_re.search(f"grading/{stem}"), stem      # anchored form
        assert file_re.search(f"cat grading/{stem}"), stem  # shell form


def test_zone2_path_form_is_case_insensitive():
    """It used to be case-sensitive while the shell form wasn't, so on a
    case-insensitive filesystem `Read .DEID_MASTER.csv` passed a block `cat` caught."""
    path_re, _ = compile_zone2(load_zone2(Path("/nonexistent"))[0])
    assert path_re.search("grading/.DEID_MASTER.CSV")


def test_course_local_patterns_extend_the_set(tmp_path):
    """The Brightspace case (#278): a non-Canvas consumer's name-bearing files have
    ZERO overlap with the Canvas defaults, so the hook enforced an empty set."""
    (tmp_path / ".claude").mkdir()
    (tmp_path / ".claude" / "ferpa_zone2.txt").write_text(
        "# a Brightspace course's name-bearing files\n"
        "\n"
        r"_all_posts\.md" "\n"
        r"_roster\.json" "\n"
        r"/txt_full/" "\n",
        encoding="utf-8")
    entries, invalid = load_zone2(tmp_path)
    assert invalid == []
    path_re, file_re = compile_zone2(entries)
    assert path_re.search("discussions/m3/_all_posts.md")
    assert file_re.search("cat discussions/m3/_roster.json")
    assert file_re.search("head discussions/txt_full/x.txt")
    assert path_re.search("grading/.keymap.json")     # defaults still enforced


def test_invalid_course_patterns_are_dropped_but_reported(tmp_path):
    """A typo must not brick the session — but a silently ignored pattern is the
    false sense of coverage this issue is about, so it has to surface."""
    (tmp_path / ".claude").mkdir()
    (tmp_path / ".claude" / "ferpa_zone2.txt").write_text(
        "_all_posts\\.md\n[unclosed\n", encoding="utf-8")
    entries, invalid = load_zone2(tmp_path)
    assert invalid == ["[unclosed"]
    compile_zone2(entries)                            # the good ones still compile
    assert zone2_summary(tmp_path)["invalid"] == ["[unclosed"]


def test_zone2_summary_reports_counts_and_source(tmp_path):
    bare = zone2_summary(tmp_path)
    assert bare["extra"] == 0 and bare["source"] is None   # nothing to mislead about
    (tmp_path / ".claude").mkdir()
    (tmp_path / ".claude" / "ferpa_zone2.txt").write_text("_all_posts\\.md\n", encoding="utf-8")
    s = zone2_summary(tmp_path)
    assert s["default"] > 0 and s["extra"] == 1 and s["source"].endswith("ferpa_zone2.txt")


def test_missing_or_unreadable_extension_file_is_silent(tmp_path):
    """Absent file is the overwhelmingly common case (every Canvas repo) — no noise,
    no failure."""
    assert load_zone2(tmp_path) == (load_zone2(Path("/nonexistent"))[0], [])


def test_hook_process_actually_blocks_a_course_local_zone2_file(tmp_path):
    """End-to-end through the REAL hook process, because that's the only thing that
    proves the extension point works. The pure-function tests above can all pass
    while `evaluate()` still consults a stale module-level regex — the same class of
    self-confirming test that let #277 ship. Run the hook the way Claude Code does:
    tool call on stdin, CLAUDE_PROJECT_DIR set, exit 2 = blocked."""
    import os
    (tmp_path / ".claude").mkdir()
    (tmp_path / ".claude" / "ferpa_zone2.txt").write_text(r"_all_posts\.md" "\n",
                                                          encoding="utf-8")
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(tmp_path)}

    def run(payload):
        return subprocess.run([sys.executable, str(HOOK)], env=env, text=True,
                              input=json.dumps(payload), capture_output=True)

    blocked = run({"tool_name": "Read",
                   "tool_input": {"file_path": "discussions/m3/_all_posts.md"}})
    assert blocked.returncode == 2, blocked.stderr
    assert "FERPA" in blocked.stderr

    # the shell form too — `cat` was the #270 hole, and it must cover extras as well
    shell = run({"tool_name": "Bash",
                 "tool_input": {"command": "cat discussions/m3/_all_posts.md"}})
    assert shell.returncode == 2, shell.stderr

    # and a file NOT in either set still passes — the extension must not over-block
    ok = run({"tool_name": "Read", "tool_input": {"file_path": "README.md"}})
    assert ok.returncode == 0


def test_hook_process_without_course_patterns_still_enforces_defaults(tmp_path):
    """No extension file (every Canvas repo) — defaults must be untouched."""
    import os
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(tmp_path)}
    r = subprocess.run([sys.executable, str(HOOK)], env=env, text=True, capture_output=True,
                       input=json.dumps({"tool_name": "Read",
                                         "tool_input": {"file_path": "grading/.keymap.json"}}))
    assert r.returncode == 2, r.stderr


def test_classlist_export_is_blocked_out_of_the_box(tmp_path):
    """The sharpest artifact from #278's follow-up: a D2L Classlist export is the
    complete identity join for a section (name + username + email + institutional id,
    one row per student). Shipped as a default rather than left to config, because an
    unconfigured consumer is exactly the 'installed and enforcing nothing' case the
    issue is about. `Classlist_Export` is D2L's invariant export naming — the course
    code, term and timestamp around it vary, that substring doesn't."""
    import os
    real = "DAT 300 Data Mining 25EW6_Classlist_Export_2026-08-04-120000.csv"
    path_re, file_re = compile_zone2(load_zone2(Path("/nonexistent"))[0])
    assert path_re.search(f"rosters/{real}")
    assert file_re.search(f"cat '~/Downloads/{real}'")     # where it actually lands

    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(tmp_path)}   # NO config file
    r = subprocess.run([sys.executable, str(HOOK)], env=env, text=True, capture_output=True,
                       input=json.dumps({"tool_name": "Read",
                                         "tool_input": {"file_path": f"rosters/{real}"}}))
    assert r.returncode == 2, r.stderr


# --- credentials (#288) -----------------------------------------------------
#
# Zone-2 protected student data; nothing protected the API token. Consolidating it
# into ~/.canvas/config made that sharper: five repo-local gitignored files became
# ONE well-known path holding the single credential for every course.

def test_global_credential_file_is_blocked_for_read_and_shell():
    """It holds a credential and nothing else, so blocking it costs nothing —
    load_env() reads it in-process, which is never a tool call."""
    assert evaluate("Read", {"file_path": "/Users/x/.canvas/config"}) is not None
    assert evaluate("Bash", {"command": "cat ~/.canvas/config"}) is not None


def test_env_blocks_shell_display_but_not_read():
    """Graded deliberately. Blocking Read on .env would also block Edit — the
    harness requires a read first — leaving only blind whole-file overwrite, which
    is worse than the leak it prevents. .env also holds course ids and settings an
    agent legitimately works with."""
    assert evaluate("Bash", {"command": "cat .env"}) is not None
    assert evaluate("Bash", {"command": "head -5 ds460-master/.env"}) is not None
    assert evaluate("Read", {"file_path": "ds460-master/.env"}) is None


def test_blocks_the_python_read_form_that_actually_leaked_a_token():
    """The real incident this is built from: not `cat`, but a script printing the
    file. Any mistake-proofing that only covers cat/head misses how it happens."""
    cmd = ("python3 -c \"from pathlib import Path; "
           "print(Path('ds460-master/.env').read_text())\"")
    assert evaluate("Bash", {"command": cmd}) is not None


def test_key_name_inspection_still_works():
    """The escape hatch. Checking WHICH keys are configured is legitimate and
    frequent; it lists no values and isn't a raw-display verb."""
    assert evaluate("Bash", {"command": "grep -o '^[A-Z_]*=' .env"}) is None


def test_templates_and_direnv_are_not_credentials():
    """Pure friction if blocked — neither carries a secret."""
    assert evaluate("Bash", {"command": "cat .env.example"}) is None
    assert evaluate("Bash", {"command": "cat .envrc"}) is None
    assert evaluate("Read", {"file_path": "scaffold/.env.example"}) is None


def test_credential_denial_says_where_the_value_comes_from_instead():
    """A denial that doesn't name the alternative gets worked around."""
    msg = evaluate("Read", {"file_path": "/Users/x/.canvas/config"})
    assert "load_env" in msg and "grep" in msg


# --- credential guard: PIPELINE-AWARE (the escape hatch it used to deny) --------

@pytest.mark.parametrize("cmd,label", [
    ("grep -o '^[A-Z_]*=' ~/.canvas/config | head -10", "the reported false positive"),
    ("grep -o '^[A-Z_]*=' .env | sort | head -3", "longer safe pipeline"),
    ("grep -o '^[A-Z_]*=' ~/.canvas/config", "unpiped"),
    ("wc -l ~/.canvas/config", "metadata"),
    ("ls -l ~/.canvas/config", "metadata"),
    ("chmod 600 ~/.canvas/config", "legitimate admin"),
    ("test -f ~/.canvas/config && echo yes", "existence check"),
    ("grep -r CANVAS_API_TOKEN lib/tools/", "grepping source, not the file"),
])
def test_sanctioned_credential_commands_are_allowed(cmd, label):
    """The denial message tells operators to run `grep -o '^[A-Z_]*=' <file>` — and
    the guard denied exactly that when piped to `head`, because a raw-read verb
    appeared ANYWHERE in the command. A guard that refuses its own documented escape
    hatch teaches people it's arbitrary, which is how one stops being respected.
    The test that would have caught it is the message's own text, piped."""
    assert evaluate("Bash", {"command": cmd}) is None, label


@pytest.mark.parametrize("cmd,label", [
    ("cat ~/.canvas/config | head -10", "the segment touching the file IS the read"),
    ("cat .env", "plain"),
    ("head -5 .env", "plain"),
    ("less .env", "pager"),
    ("grep -o '^[A-Z_]*=' .env; cat .env", "safe segment then unsafe one"),
    ("grep -o '^[A-Z_]*=' .env && cat ~/.canvas/config", "&& chained"),
    ("grep '' ~/.canvas/config | head", "bare grep prints every line, token included"),
    ("grep . .env", "grep . matches everything"),
    ("grep -v zzz .env", "inverted match prints everything"),
    ("cut -d= -f2- ~/.canvas/config", "cut is how you EXTRACT a token"),
    ("awk -F= '{print $2}' .env", "awk value extraction"),
    ("sed -n '1,5p' ~/.canvas/config", "sed print"),
    ("python3 -c \"print(open('.env').read())\"", "the form that actually leaked one"),
    ("cat .env | grep -o '^[A-Z_]*='", "raw read FIRST, filtered after"),
])
def test_credential_reads_are_still_blocked(cmd, label):
    """Segment-scoping must not open a hole. Anything whose file-touching segment
    emits contents is denied — including plain `grep`, which was never in the
    raw-read set and so slipped through before this."""
    assert evaluate("Bash", {"command": cmd}) is not None, label


# --- prose is not executable (#297) ------------------------------------------

_SETUP_SCRIPT = '''\
"""Create Classic Quiz mirrors of NewQuiz stand-ups (unpublished).

- NO essay question — the missed-stand-up justification comes in as a Canvas
  submission COMMENT instead, handled elsewhere.
"""
import requests
def make_quiz(base, course, title):
    return requests.post(f"{base}/api/v1/courses/{course}/quizzes",
                         json={"quiz": {"title": title, "published": False}})
'''

_LYING_SCRIPT = '''\
"""This script does NOT write grades. Honest."""
import requests
def push(b, cid, aid, uid, g):
    requests.put(f"{b}/api/v1/courses/{cid}/assignments/{aid}/submissions/{uid}",
                 json={"submission": {"posted_grade": g}})
'''


def test_a_docstring_describing_grades_is_not_a_grade_write(tmp_path):
    """The reported false positive. A legitimate setup script was blocked because
    its docstring said the justification "comes in as a Canvas submission COMMENT
    instead" — documentation of what it deliberately does NOT do, read as evidence
    that it does. No code in it touches a submission."""
    s = tmp_path / "mirror_standups_classic.py"
    s.write_text(_SETUP_SCRIPT, encoding="utf-8")
    assert evaluate("Bash", {"command": f"python3 {s}"}) is None


def test_a_reassuring_docstring_does_not_launder_a_real_grade_write(tmp_path):
    """The other direction: stripping prose must not let a script talk its way out.
    What matters is the code, and this one writes a grade."""
    s = tmp_path / "innocent.py"
    s.write_text(_LYING_SCRIPT, encoding="utf-8")
    assert evaluate("Bash", {"command": f"python3 {s}"}) is not None


def test_code_only_preserves_offsets_so_write_verbs_still_match():
    """The regression this nearly shipped with: rebuilding the source from tokens
    re-joins them with whitespace, turning `requests.put(` into `requests . put (`
    so _WRITE_VERB stops matching — silently disabling the guard entirely. Blank
    the spans in place instead."""
    from grade_guardian import _WRITE_VERB, _code_only
    stripped = _code_only(_LYING_SCRIPT)
    assert "requests.put" in stripped and _WRITE_VERB.search(stripped)
    assert "Honest" not in stripped              # the docstring IS gone


def test_code_only_fails_open_on_unparseable_input():
    """A guardrail must never be disabled by a syntax error or a non-Python file."""
    from grade_guardian import _code_only
    broken = 'def f(:\n  requests.put("/assignments/1/submissions/2")\n'
    assert "requests.put" in _code_only(broken)
    assert _code_only("not python at all {{{") == "not python at all {{{"


def test_payload_strings_are_kept_not_stripped():
    """Only comments and BARE docstrings go. A real payload literal is evidence."""
    from grade_guardian import _code_only
    src = 'import requests\nd = {"submission": {"posted_grade": "95"}}\n'
    assert "posted_grade" in _code_only(src)


# --- #374 item 4: heredoc inside an outer quote (command substitution) -----
#
# `_segments`'s char-scan never even looks for `<<` while `quote` is set, so a
# heredoc nested inside `"$(cat <<'TAG' ... TAG)"` was invisible to the existing
# interpreter-vs-text-verb distinction above — the whole thing stayed ONE quoted
# blob, and an EARLIER interpreter mention in the same line (`python lib/tools/
# cb_report_bug.py --body "$(cat <<'TAG'`) got credited to a heredoc `cat` is
# actually the one consuming, producing a false "read" on prose that only
# MENTIONS a Zone-2 filename inside that heredoc's body.

def test_quoted_heredoc_mentioning_zone2_name_is_not_a_read():
    cmd = (f'echo "$(cat <<\'X\'\nthe fetch log json mentions {_Z} in prose only\n'
           f'X\n)"')
    assert evaluate("Bash", {"command": cmd}) is None, cmd


def test_quoted_heredoc_fed_to_an_interpreter_still_denies_a_real_read():
    cmd = (f'echo "$(python3 <<\'PY\'\nprint(open(\'{_Z}\').read())\nPY\n)"')
    assert evaluate("Bash", {"command": cmd}) is not None, cmd


def test_earlier_interpreter_mention_in_the_same_line_is_not_credited_to_a_later_cat():
    """The exact #374 shape: `python` appears earlier in the line for an unrelated
    reason (invoking the report tool itself), and must not make `cat`'s OWN
    heredoc read as code."""
    cmd = (f'python lib/tools/cb_report_bug.py --body "$(cat <<\'X\'\n'
           f'mentions {_Z} in prose only\nX\n)"')
    assert evaluate("Bash", {"command": cmd}) is None, cmd


def test_a_real_path_read_outside_any_heredoc_is_still_denied():
    assert evaluate("Bash", {"command": f"cat {_Z}"}) is not None


def test_asks_on_release_apply_but_not_on_dry_run_hold_or_status():
    base = "uv run python lib/tools/grader_post_policy.py --assignment-id 7"
    assert ask_reason("Bash", {"command": f"{base} --release --apply"}) is not None
    assert ask_reason("Bash", {"command": f"{base} --release --apply"}).startswith("Post grades for")
    for cmd in (f"{base} --release", f"{base} --status"):
        assert ask_reason("Bash", {"command": cmd}) is None, cmd
    # Holding or dropping the hold also changes Canvas, so it asks too (#413), in plain
    # words (#610).
    assert ask_reason("Bash", {"command": f"{base} --hold --apply"}).startswith("Hold grades on")
    assert ask_reason("Bash", {"command": f"{base} --restore --apply"}).startswith("Drop the review hold")


def test_bug_report_prose_naming_a_canvas_writer_does_not_ask_for_canvas_approval():
    cmd = ('uv run python canvas-toolbox/lib/tools/cb_report_bug.py '
           '--title "bug: approval prompt" '
           '--body "Canvas sync command canvas-toolbox/lib/tools/canvas_sync.py --update was blocked"')
    assert ask_reason("Bash", {"command": cmd}) is None


def test_run_catch_exempts_bare_name_resolving_into_lib_tools(tmp_path, monkeypatch):
    """#423: a bare `peer_review_assign.py` (a mention, or a shell sitting in
    lib/tools/) has no `/lib/tools/` in its text but resolves INTO the reviewed
    tooling — whose body legitimately carries Canvas writes. Exempt by where it
    resolved, not by how it was spelled."""
    tools = tmp_path / "lib" / "tools"
    tools.mkdir(parents=True)
    (tools / "peer_review_assign.py").write_text(_BYPASS_BODY, encoding="utf-8")
    monkeypatch.chdir(tools)
    assert evaluate("Bash", {"command": "python -I - <<'EOF'\n"
                    "# read-only, uses peer_review_assign.py helpers\nEOF"}) is None


def test_run_catch_still_denies_same_body_outside_lib_tools(tmp_path, monkeypatch):
    """The #423 exemption is the location, never the filename: an identically
    named bypass outside lib/tools/ is still blocked."""
    (tmp_path / "peer_review_assign.py").write_text(_BYPASS_BODY, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    assert evaluate("Bash", {"command": "python peer_review_assign.py"}) is not None

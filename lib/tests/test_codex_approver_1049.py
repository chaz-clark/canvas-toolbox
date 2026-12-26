"""#1049: a Canvas change in Codex is refused when the approval wouldn't reach the instructor.

Codex can send approval requests to its own AI reviewer (`auto_review`), the default in
codex-cli 0.180, or to nobody. The toolkit's update sets the course folder to send them to
the person, and the hook refuses a change when this turn's session record says otherwise
(observed in real runs, recorded on #1048). Fake data only.
"""
import json
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "lib" / "tools"
sys.path.insert(0, str(TOOLS))
import allow_learning as al  # noqa: E402
import automatic_codex as ac  # noqa: E402
import automatic_mode as am  # noqa: E402
import course_agents_md as c  # noqa: E402

SYNC = "uv run --project canvas-toolbox python canvas-toolbox/lib/tools/canvas_sync.py --update"
PUSH = "uv run python lib/tools/grader_push.py --assignment 5 --update"
OUTSIDE = "uv run python lib/tools/github_actions_setup.py --apply"
SWITCH_ON = "uv run python lib/tools/automatic_mode.py --on"


@pytest.fixture
def course(tmp_path):
    root = tmp_path / "course"
    (root / ".git").mkdir(parents=True)
    (root / ".codex").mkdir()
    return root


def _setting(course, text='approvals_reviewer = "user"\n'):
    (course / c.CODEX_CONFIG).write_text(text)


def _record(tmp_path, *turns):
    """A session record as Codex 0.180 writes it: (turn id, policy, reviewer) per turn."""
    path = tmp_path / "rollout.jsonl"
    rows = [{"type": "session_meta", "payload": {}}]
    for turn, policy, reviewer in turns:
        payload = {"turn_id": turn, "approval_policy": policy}
        if reviewer is not None:
            payload["approvals_reviewer"] = reviewer
        rows.append({"type": "turn_context", "payload": payload})
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    return str(path)


def _bash(root, cmd, record=None, turn="t1", mode="default"):
    out = ac.handle({"hook_event_name": "PreToolUse", "session_id": "s1", "tool_name": "Bash",
                     "tool_input": {"command": cmd}, "turn_id": turn, "permission_mode": mode,
                     "transcript_path": record}, root)
    return json.loads(out)["hookSpecificOutput"] if out else None


def _denied(out):
    return bool(out) and out["permissionDecision"] == "deny"


@pytest.mark.parametrize("cmd", [SYNC, PUSH, OUTSIDE, SWITCH_ON, f"bash -lc '{SYNC}'",
                                 f"cd course && {SYNC}",
                                 # chained behind a tool that changes nothing (review)
                                 f"uv run python lib/tools/cb_update.py && {SYNC}",
                                 f"uv run python lib/tools/grader_fetch.py --x 1 && {PUSH}",
                                 f"uv run python lib/tools/canvas_sync.py --status; {OUTSIDE}",
                                 f"uv run python lib/tools/cb_update.py \n{SYNC}",
                                 f"echo it\\'s; {SYNC}",
                                 f'uv run python lib/tools/cb_report_bug.py --body "$({SYNC})"',
                                 "uv run python lib/tools/github_actions_setup.py --appl",
                                 "cd lib/tools && uv run python canvas_sync.py --update",
                                 "cd lib/tools && python3 ./grader_push.py --update"])
def test_a_change_the_ai_reviewer_would_approve_is_refused(course, tmp_path, cmd):
    _setting(course)  # the record wins over the folder: a command-line option overrides it
    assert _denied(_bash(course, cmd, _record(tmp_path, ("t1", "on-request", "auto_review"))))


@pytest.mark.parametrize("cmd", [SYNC, PUSH, OUTSIDE, SWITCH_ON])
def test_a_change_the_instructor_will_be_asked_about_goes_on_to_ask(course, tmp_path, cmd):
    assert _bash(course, cmd, _record(tmp_path, ("t1", "on-request", "user"))) is None


@pytest.mark.parametrize("cmd", [SYNC, PUSH])
def test_a_change_nobody_would_be_asked_about_is_refused(course, tmp_path, cmd):
    record = _record(tmp_path, ("t1", "never", "user"))
    assert _denied(_bash(course, cmd, record))
    assert _denied(_bash(course, cmd, record, mode="bypassPermissions"))


def test_this_turns_entry_decides_not_an_earlier_one(course, tmp_path):
    record = _record(tmp_path, ("t0", "on-request", "user"), ("t1", "on-request", "auto_review"))
    assert _denied(_bash(course, SYNC, record))
    record = _record(tmp_path, ("t0", "on-request", "auto_review"), ("t1", "on-request", "user"))
    assert _bash(course, SYNC, record) is None


def test_a_turn_not_in_the_record_goes_by_the_latest_entry(course, tmp_path):
    record = _record(tmp_path, ("t0", "on-request", "auto_review"))
    assert _denied(_bash(course, SYNC, record, turn="t9"))


def test_an_earlier_turn_cant_vouch_for_this_one(course, tmp_path):
    record = _record(tmp_path, ("t0", "on-request", "user"))
    assert _denied(_bash(course, SYNC, record, turn="t9"))   # this turn's line isn't there
    _setting(course)
    assert _bash(course, SYNC, record, turn="t9") is None    # the folder's setting decides


@pytest.mark.parametrize("notes", ['{"sessions": 5, "off_at": 1}', "[]", "{not json"])
def test_broken_notes_never_let_an_unasked_change_through(course, tmp_path, notes):
    (course / ".git" / ac.STATE_FILE).write_text(notes)
    assert _denied(_bash(course, SYNC, _record(tmp_path, ("t1", "on-request", "auto_review"))))


def test_a_check_that_fails_stops_a_change_and_nothing_else(course, monkeypatch):
    def boom(*a):
        raise RuntimeError("fake")
    monkeypatch.setattr(ac, "_recorded_approver", boom)
    assert _denied(_bash(course, SYNC))
    assert _bash(course, "uv run python lib/tools/canvas_sync.py --status") is None


@pytest.mark.parametrize("record", [None, "missing.jsonl", "broken"])
def test_when_the_record_cant_tell_the_folders_own_setting_decides(course, tmp_path, record):
    if record == "broken":
        (tmp_path / "r.jsonl").write_text('{"type": "turn_context", "payl\n["turn_context"]\n')
        record = str(tmp_path / "r.jsonl")
    assert _denied(_bash(course, SYNC, record))
    _setting(course)
    assert _bash(course, SYNC, record) is None


def test_an_older_record_without_a_reviewer_goes_by_the_folders_setting(course, tmp_path):
    record = _record(tmp_path, ("t1", "on-request", None))
    assert _denied(_bash(course, SYNC, record))
    _setting(course)
    assert _bash(course, SYNC, record) is None


@pytest.mark.parametrize("text", [
    'approvals_reviewer = "auto_review"\n',
    '# approvals_reviewer = "user"\n',
    '[profiles.fake]\napprovals_reviewer = "user"\n',   # another section's setting
    'x = """\napprovals_reviewer = "user"\n"""\n',       # inside a longer text
])
def test_only_the_folders_own_top_level_setting_counts(course, text):
    _setting(course, text)
    assert _denied(_bash(course, SYNC))


@pytest.mark.parametrize("cmd", [
    "uv run python lib/tools/canvas_sync.py --pull",
    "uv run python lib/tools/canvas_sync.py --status",
    "uv run python lib/tools/automatic_mode.py --off",
    "uv run python lib/tools/automatic_mode.py --status",
    "ls grading",
    "grep -n -- --on lib/tools/automatic_mode.py",
    "rg -- --apply lib/tools/github_actions_setup.py",
    'uv run python lib/tools/cb_report_bug.py --title "bug: x" --body "canvas-toolbox/lib/tools/'
    'canvas_sync.py --update && it didn\'t ask"',
])
def test_reading_previewing_and_turning_automatic_mode_off_still_run(course, tmp_path, cmd):
    assert _bash(course, cmd, _record(tmp_path, ("t1", "on-request", "auto_review"))) is None


def _automatic(course):
    assert am.turn_on(course)
    (course / ".codex" / "hooks.json").write_text('{"hooks": {"x": "automatic_codex.py"}}')
    for name in ("SessionStart", "UserPromptSubmit"):
        ac.handle({"hook_event_name": name, "session_id": "s1", "turn_id": "t1"}, course)


def test_automatic_mode_keeps_its_own_rule_for_what_it_covers(course, tmp_path):
    _automatic(course)
    record = _record(tmp_path, ("t1", "on-request", "auto_review"))
    assert _bash(course, SYNC, record) is None      # nobody is asked: one per message instead
    assert _denied(_bash(course, SYNC, record))     # a second one in the turn


def test_with_automatic_mode_on_what_still_asks_must_reach_the_instructor(course, tmp_path):
    _automatic(course)
    assert _denied(_bash(course, PUSH, _record(tmp_path, ("t1", "on-request", "auto_review"))))
    assert _bash(course, PUSH, _record(tmp_path, ("t1", "on-request", "user"))) is None


@pytest.mark.parametrize("setting,fix", [
    (None, "set this course folder"),
    ('approvals_reviewer = "auto_review"\n', "change that"),
    ('approvals_reviewer = "user"\n', "restart codex the ordinary way"),
])
def test_the_refusal_is_plain_and_fits_what_is_wrong(course, tmp_path, setting, fix):
    if setting:
        _setting(course, setting)
    out = _bash(course, SYNC, _record(tmp_path, ("t1", "on-request", "auto_review")))
    tell = out["permissionDecisionReason"].split("AGENT:")[0]
    assert "nothing was changed" in tell.lower() and "restart codex" in tell.lower()
    assert fix in tell.lower()
    assert "--" not in tell and "auto_review" not in tell and ".toml" not in tell


# --- the folder's setting ----------------------------------------------------------------

@pytest.fixture
def codex(monkeypatch):
    monkeypatch.setattr(al, "uses_codex", lambda root: True)


def test_the_update_sends_the_folders_approvals_to_the_instructor(tmp_path, codex):
    assert c.ensure_codex_reviewer(tmp_path, False) == "would be added"
    assert not (tmp_path / c.CODEX_CONFIG).exists()
    assert c.ensure_codex_reviewer(tmp_path, True) == "added"
    assert c.ensure_codex_doc_limit(tmp_path, True) == "added"  # both settings live together
    data = tomllib.loads((tmp_path / c.CODEX_CONFIG).read_text())
    assert data == {"approvals_reviewer": "user", "project_doc_max_bytes": c.CODEX_DOC_LIMIT}
    assert c.ensure_codex_reviewer(tmp_path, True) == "present"
    assert ac._folder_reviewer(tmp_path) == "user"


def test_other_settings_are_kept_and_a_different_choice_is_reported(tmp_path, codex):
    (tmp_path / ".codex").mkdir()
    mine = 'model = "fake"\n\n[features]\nx = true\n'
    (tmp_path / c.CODEX_CONFIG).write_text(mine)
    assert c.ensure_codex_reviewer(tmp_path, True) == "added"
    assert (tmp_path / c.CODEX_CONFIG).read_text().endswith(mine)
    theirs = 'approvals_reviewer = "auto_review"\n'
    (tmp_path / c.CODEX_CONFIG).write_text(theirs)
    assert c.ensure_codex_reviewer(tmp_path, True) == "someone else"
    assert (tmp_path / c.CODEX_CONFIG).read_text() == theirs
    assert "refuse" in c.describe_codex_reviewer("someone else")


def test_a_course_without_codex_gets_no_setting(tmp_path, monkeypatch):
    monkeypatch.setattr(al, "uses_codex", lambda root: False)
    assert c.ensure_codex_reviewer(tmp_path, True) == "not used"
    assert not (tmp_path / ".codex").exists()


@pytest.mark.parametrize("tool", ["cb_init.py", "cb_update.py", "cb_flatten.py"])
def test_setup_and_every_update_add_it(tool):
    assert "ensure_codex_reviewer(" in (TOOLS / tool).read_text(encoding="utf-8")


def test_a_course_with_only_claude_md_gets_it_too():
    text = (TOOLS / "cb_update.py").read_text(encoding="utf-8")
    assert text.index("ensure_codex_reviewer(course_root") < text.index("fname, status = refresh_pointer(course_root")

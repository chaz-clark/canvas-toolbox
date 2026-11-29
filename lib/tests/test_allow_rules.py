"""Tests — recommended Claude Code allow rules for the toolkit's own local tools (#397).

The host's permission check stopped sanctioned tools that only read or write local
files (build_deid_master, for one), so a non-technical instructor had to approve each
one mid-task. The toolkit offers allow rules for exactly the tools its package
manifests mark `approval: none`, never a Canvas writer and never the update tools,
and adds them to .claude/settings.json only when the instructor agrees.
"""
import json
import re
import sys
from pathlib import Path

import yaml

TOOLS = Path(__file__).parent.parent / "tools"
sys.path.insert(0, str(TOOLS))
import _allow_rules as ar  # noqa: E402
import package_validate  # noqa: E402

ROOT = TOOLS.parent.parent
FLAT = "uv run python lib/tools/"


def _manifest_tools():
    for f in sorted((ROOT / "agent-packages").glob("*/manifest.yaml")):
        yield from yaml.safe_load(f.read_text())["tools"]


def _rule(name, prefix=FLAT):
    return f"Bash({prefix}{name} *)"


def test_rules_cover_the_local_tools_from_the_manifests():
    rules = ar.recommended_rules(ROOT, FLAT)
    assert _rule("build_deid_master.py") in rules       # the issue's example
    assert _rule("grader_fetch.py") in rules
    local = {t["command"] for t in _manifest_tools() if t["approval"] == "none"}
    assert len(rules) == len(local)


def test_no_canvas_writer_and_no_update_tool_gets_a_rule():
    rules = set(ar.recommended_rules(ROOT, FLAT))
    for t in _manifest_tools():
        if t["approval"] != "none":
            assert _rule(Path(t["command"]).name) not in rules, t["command"]
    for writer in package_validate.CONSTITUTIONAL_WRITERS:
        assert _rule(Path(writer).name) not in rules
    for name in ("cb_update.py", "cb_flatten.py", "cb_init.py"):
        assert _rule(name) not in rules                  # updates prompt on purpose


def test_an_update_tool_is_left_out_even_if_a_manifest_lists_it(tmp_path):
    pkg = tmp_path / "agent-packages" / "x"
    pkg.mkdir(parents=True)
    (pkg / "manifest.yaml").write_text(yaml.safe_dump({"tools": [
        {"command": "lib/tools/cb_flatten.py", "effect": "local_write", "approval": "none"},
        {"command": "lib/tools/grader_push.py", "effect": "read", "approval": "none"},
        {"command": "lib/tools/tool_a.py", "effect": "read", "approval": "none"},
    ]}))
    assert ar.recommended_rules(tmp_path, FLAT) == [_rule("tool_a.py")]


# A tool marked approval: none must not write to Canvas; a rule removes its prompt.
_CANVAS_WRITE = re.compile(r"requests\.(put|post|delete|patch)\(|method\s*=\s*[\"'](PUT|POST|DELETE|PATCH)",
                           re.I)
# Known, checked: asks Canvas to generate a quiz report; changes no content or grade.
_KNOWN_NON_CHANGING = {"lib/tools/grader_fetch_nq_responses.py": 1}


def test_no_tool_given_a_rule_calls_a_canvas_write():
    for t in _manifest_tools():
        if t["approval"] != "none":
            continue
        hits = len(_CANVAS_WRITE.findall((ROOT / t["command"]).read_text()))
        assert hits == _KNOWN_NON_CHANGING.get(t["command"], 0), (
            f"{t['command']} is approval: none but has {hits} Canvas write call(s)")


def test_nested_layout_rules_use_the_toolkit_folder():
    rules = ar.recommended_rules(ROOT, "uv run python canvas-toolbox/lib/tools/")
    assert _rule("build_deid_master.py", "uv run python canvas-toolbox/lib/tools/") in rules


# --- adding them, only with the instructor's yes ----------------------------

def _course(tmp_path, settings=None):
    if settings is not None:
        (tmp_path / ".claude").mkdir()
        (tmp_path / ".claude" / "settings.json").write_text(
            settings if isinstance(settings, str) else json.dumps(settings))
    return tmp_path


def _read(course):
    return json.loads((course / ".claude" / "settings.json").read_text())


HOOK = {"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [{"command": "guardian"}]}]}}


def test_without_a_yes_it_only_offers(tmp_path):
    course = _course(tmp_path, HOOK)
    status, n = ar.ensure_allow_rules(course, ROOT, FLAT, apply=True, agreed=False)
    assert status == "offer" and n > 0
    assert _read(course) == HOOK


def test_a_dry_run_writes_nothing(tmp_path):
    course = _course(tmp_path, HOOK)
    assert ar.ensure_allow_rules(course, ROOT, FLAT, apply=False, agreed=True)[0] == "would-add"
    assert _read(course) == HOOK


def test_with_a_yes_it_adds_the_rules_and_keeps_everything_else(tmp_path):
    mine = {**HOOK, "permissions": {"allow": ["Bash(git status)"], "deny": ["Bash(rm *)"]}}
    course = _course(tmp_path, mine)
    status, n = ar.ensure_allow_rules(course, ROOT, FLAT, apply=True, agreed=True)
    after = _read(course)
    assert status == "added" and n == len(ar.recommended_rules(ROOT, FLAT))
    assert after["hooks"] == HOOK["hooks"] and after["permissions"]["deny"] == ["Bash(rm *)"]
    assert after["permissions"]["allow"][0] == "Bash(git status)"
    assert _rule("build_deid_master.py") in after["permissions"]["allow"]
    # Running it again adds nothing.
    assert ar.ensure_allow_rules(course, ROOT, FLAT, apply=True, agreed=True) == ("present", 0)
    assert _read(course) == after


def test_a_settings_file_that_isnt_json_is_left_alone(tmp_path):
    course = _course(tmp_path, "{not json")
    assert ar.ensure_allow_rules(course, ROOT, FLAT, apply=True, agreed=True)[0] == "bad-json"
    assert (course / ".claude" / "settings.json").read_text() == "{not json"


def test_no_settings_file_yet_is_created(tmp_path):
    course = _course(tmp_path)
    assert ar.ensure_allow_rules(course, ROOT, FLAT, apply=True, agreed=True)[0] == "added"
    assert _rule("build_deid_master.py") in _read(course)["permissions"]["allow"]

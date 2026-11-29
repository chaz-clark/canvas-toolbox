"""Recommended Claude Code allow rules for the toolkit's own local tools (#397).

The host's permission check can stop a sanctioned tool that only reads or writes
local files (build_deid_master, for one), so the instructor has to approve each one
mid-task. This offers one allow rule per tool that the package manifests mark
`approval: none` (effect `read` or `local_write`). It never offers a rule for:

- a tool that writes to Canvas (`approval: always`), which keeps its prompt and
  its grade_guardian check;
- the update tools (cb_update, cb_flatten, cb_init), which pull new toolkit code and
  run it, so the prompt is the one enforced stop before an update.

The rules go into the course's .claude/settings.json only when the instructor has
said yes (`agreed`), and never overwrite what's there. A PreToolUse hook such as
grade_guardian still runs before an allowed command and can still block it.
"""
from __future__ import annotations

import json
from pathlib import Path

import yaml

from package_validate import CONSTITUTIONAL_WRITERS

# Updates pull new code from GitHub and run it: they prompt on purpose. The grade
# and comment writers are left out too, even if a manifest mislabels one.
NEVER_ALLOWED = ({"cb_update.py", "cb_flatten.py", "cb_init.py"}
                 | {Path(w).name for w in CONSTITUTIONAL_WRITERS})
_LOCAL_EFFECTS = {"read", "local_write"}


def recommended_rules(toolkit_root: Path, run_prefix: str) -> list[str]:
    """One `Bash(<run_prefix><tool> *)` rule per local-only tool in the manifests.
    `run_prefix` is how tools are run here: "uv run python lib/tools/" (flat) or
    "uv run python canvas-toolbox/lib/tools/" (nested)."""
    names = set()
    for f in sorted(Path(toolkit_root, "agent-packages").glob("*/manifest.yaml")):
        for tool in (yaml.safe_load(f.read_text(encoding="utf-8")) or {}).get("tools") or []:
            name = Path(tool.get("command") or "").name
            if (tool.get("approval") == "none" and tool.get("effect") in _LOCAL_EFFECTS
                    and name.endswith(".py") and name not in NEVER_ALLOWED):
                names.add(name)
    return [f"Bash({run_prefix}{name} *)" for name in sorted(names)]


def ensure_allow_rules(course_root: Path, toolkit_root: Path, run_prefix: str,
                       apply: bool, agreed: bool) -> tuple[str, int]:
    """(status, how many rules) for the course's .claude/settings.json:
      present    every recommended rule is already there
      offer      some are missing; ask the instructor (nothing written)
      would-add  the instructor agreed; dry run (nothing written)
      added      the instructor agreed; written
      bad-json   the settings file can't be read; left alone
      no-rules   no manifests found"""
    rules = recommended_rules(toolkit_root, run_prefix)
    if not rules:
        return "no-rules", 0
    path = Path(course_root, ".claude", "settings.json")
    try:
        settings = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    except (OSError, ValueError):
        return "bad-json", 0
    if not isinstance(settings, dict):
        return "bad-json", 0
    allow = (settings.get("permissions") or {}).get("allow") or []
    missing = [r for r in rules if r not in allow]
    if not missing:
        return "present", 0
    if not agreed:
        return "offer", len(missing)
    if not apply:
        return "would-add", len(missing)
    settings.setdefault("permissions", {})["allow"] = [*allow, *missing]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")
    return "added", len(missing)


def explain(status: str, n: int, flag_hint: str) -> list[str]:
    """Plain-language lines for the update report."""
    if status == "offer":
        return [f"  ↳ {n} toolkit tools that only read or write files in this folder can "
                "run without a permission prompt. Ask the instructor; on a yes, run the "
                f"update again with {flag_hint}. Tools that change Canvas and the update "
                "itself keep prompting."]
    if status in ("added", "would-add"):
        return [f"  ↳ {n} toolkit tools that only read or write files in this folder "
                "{} run without a permission prompt. Tools that change Canvas and the "
                "update itself still prompt.".format("now" if status == "added" else "would")]
    if status == "bad-json":
        return ["  ↳ .claude/settings.json isn't valid JSON, so it was left alone."]
    return []

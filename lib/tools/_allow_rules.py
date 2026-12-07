"""Recommended Claude Code allow rules for the toolkit's own local tools (#397).

The host's permission check can stop a sanctioned tool that never changes Canvas
(build_deid_master, for one), so the instructor has to approve each one mid-task.
This offers one allow rule per tool that the package manifests mark
`approval: none` (effect `read` or `local_write`): tools that read from Canvas,
de-identify, grade or audit, and write their results to files. The grading ones
send de-identified work to the AI service, as they always have. It never offers a
rule for:

- a tool that changes Canvas (`approval: always`), which keeps its prompt and its
  grade_guardian check;
- the update tools (cb_update, cb_flatten, cb_init), which download new toolkit code
  (git pull) and run it, so the prompt is the one enforced stop before an update;
- sync_grading_protocol, which writes into other course folders.

lib/tools/README.md ("Tools that always ask first") lists every tool left out.

The rules go into the course's .claude/settings.json only when the instructor has
said yes (`agreed`), and never overwrite what's there. A PreToolUse hook such as
grade_guardian still runs before an allowed command and can still block it.
"""
from __future__ import annotations

import json
from pathlib import Path

import yaml

from package_validate import CONSTITUTIONAL_WRITERS

# Updates download new code (git pull) and run it, and sync_grading_protocol writes
# into other course folders: they prompt on purpose. The grade and comment writers
# are left out too, even if a manifest mislabels one.
NEVER_ALLOWED = ({"cb_update.py", "cb_flatten.py", "cb_init.py", "sync_grading_protocol.py",
                  "grader_print.py"}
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


def status_label(status: str) -> str:
    """The update's one-word status, in words that don't suggest offering the bundle."""
    return {"offer": "learned one at a time (none added as a set)"}.get(status, status)


def explain(status: str, n: int, flag_hint: str) -> list[str]:
    """Plain-language lines for the update report."""
    keep = ("Tools that change Canvas, and the update itself, keep asking first "
            "(lib/tools/README.md lists them).")
    if status == "offer":
        # #559: not offered as a bundle any more; each tool asks the first times, then
        # the agent offers to remember that one tool for this course (allow_learning).
        return [f"  ↳ {n} toolkit tools that never change Canvas ask the first times; after "
                "a few allows the agent offers to remember each one for this course. Don't "
                f"offer these as a bundle; {flag_hint} adds them all at once only if the "
                f"instructor asks for that. {keep}"]
    if status in ("added", "would-add"):
        return [f"  ↳ {n} toolkit tools that never change Canvas "
                f"{'now' if status == 'added' else 'would'} run without a permission "
                f"prompt. {keep}"]
    if status == "bad-json":
        return ["  ↳ .claude/settings.json isn't valid JSON, so it was left alone."]
    return []

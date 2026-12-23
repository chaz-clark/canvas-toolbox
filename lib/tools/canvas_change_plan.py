#!/usr/bin/env python3
"""Apply one instructor-approved plan of course-content changes (#1027).

Plans are YAML files in the course folder. Each operation names one existing,
sanctioned course-design writer and its exact argument list. The runner validates the
whole plan before starting, executes operations in order, and stops on the first
failure. It never calls the Canvas API itself.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any

import yaml

import grade_guardian as gg
from _write_flag import add_write_flag

try:
    from _env_loader import force_utf8_console, load_env
    _COURSE_ENV = load_env()
except ImportError:  # pragma: no cover - installed toolkit always has the loader
    _COURSE_ENV = None

    def force_utf8_console() -> None:
        pass

TOOL_DIR = Path(__file__).resolve().parent
PLAN_KEYS = {"version", "title", "course_id", "door", "blast_radius", "operations"}
OPERATION_KEYS = {"id", "summary", "depends_on", "tool", "args", "before", "expected",
                  "validate", "verify"}
PLAN_WRITERS = {"canvas_sync.py", "quiz_assign_to.py", "assign_to_dates.py"}


def _course_root() -> Path:
    if _COURSE_ENV is None:
        raise ValueError("Could not locate this course folder's .env file.")
    return _COURSE_ENV.parent.resolve()


def _read_plan(path: Path, expected_hash: str | None = None) -> tuple[dict[str, Any], str]:
    root = _course_root()
    resolved = path.resolve()
    if not resolved.is_relative_to(root) or ".git" in resolved.relative_to(root).parts:
        raise ValueError("The plan must be a file in this course folder, outside .git.")
    raw = resolved.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if expected_hash and digest != expected_hash.lower():
        raise ValueError("The plan changed after review. Preview it again before applying it.")
    data = yaml.safe_load(raw)
    if not isinstance(data, dict) or set(data) != PLAN_KEYS:
        raise ValueError(f"The plan must contain exactly these fields: {', '.join(sorted(PLAN_KEYS))}.")
    if data["version"] != 1:
        raise ValueError("This plan version is not supported.")
    course_id = os.environ.get("CANVAS_COURSE_ID", "").strip()
    if not course_id or str(data["course_id"]) != course_id:
        raise ValueError("The plan's course_id must match this course folder's Canvas course.")
    if not isinstance(data["door"], str) or data["door"] not in {"one-way", "two-way"}:
        raise ValueError("door must be one-way or two-way.")
    for field in ("title", "blast_radius"):
        if not isinstance(data[field], str) or not data[field].strip():
            raise ValueError(f"{field} must be a non-empty string.")
    operations = data["operations"]
    if not isinstance(operations, list) or not operations:
        raise ValueError("operations must be a non-empty list.")

    allowed = _course_design_writers()
    ids: set[str] = set()
    for index, operation in enumerate(operations, start=1):
        if not isinstance(operation, dict) or set(operation) != OPERATION_KEYS:
            raise ValueError(f"Operation {index} must contain exactly: "
                             f"{', '.join(sorted(OPERATION_KEYS))}.")
        if not all(isinstance(operation[key], str) and operation[key].strip()
                   for key in ("id", "summary", "before", "expected", "validate", "verify")):
            raise ValueError(f"Operation {index} needs non-empty id, summary, "
                             "before, expected, validate, and verify text.")
        dependencies = operation["depends_on"]
        if not isinstance(dependencies, list) or not all(isinstance(item, str)
                                                         for item in dependencies):
            raise ValueError(f"Operation {operation['id']} needs a list of dependency IDs.")
        if operation["id"] in ids:
            raise ValueError(f"Operation id is repeated: {operation['id']}.")
        if operation["id"] in dependencies:
            raise ValueError(f"Operation {operation['id']} cannot depend on itself.")
        if any(dependency not in ids for dependency in dependencies):
            raise ValueError(f"Operation {operation['id']} may depend only on an earlier operation.")
        ids.add(operation["id"])
        tool = operation["tool"]
        args = operation["args"]
        if not isinstance(tool, str) or tool not in allowed or not isinstance(args, list) or not all(
                isinstance(arg, str) for arg in args):
            raise ValueError(f"Operation {operation['id']} must use a supported course-design writer "
                             "and a list of string arguments.")
        command = shlex.join(["python", f"lib/tools/{tool}", *args])
        if not gg.canvas_write_ask(command):
            raise ValueError(f"Operation {operation['id']} does not contain a recognized write action.")
        _render_action(tool, args)
    return data, digest


def _course_design_writers() -> set[str]:
    """Allow only manifested course-design Canvas content writers."""
    import yaml as _yaml

    manifest = TOOL_DIR.parent.parent / "agent-packages" / "course-design" / "manifest.yaml"
    data = _yaml.safe_load(manifest.read_text(encoding="utf-8"))
    manifested = {
        Path(tool["command"]).name for tool in data.get("tools", [])
        if tool.get("effect") == "canvas_content_write"
    }
    return manifested & set(gg.CANVAS_WRITERS) & PLAN_WRITERS


def _parse_options(args: list[str], valued: set[str], flags: set[str]) -> tuple[dict, set[str]]:
    values = {option: [] for option in valued}
    seen_flags: set[str] = set()
    index = 0
    while index < len(args):
        item = args[index]
        if item in flags:
            seen_flags.add(item)
            index += 1
        elif item in valued:
            if index + 1 >= len(args) or args[index + 1].startswith("--"):
                raise ValueError(f"{item} needs a value.")
            values[item].append(args[index + 1])
            index += 2
        elif any(item.startswith(option + "=") for option in valued):
            option, value = item.split("=", 1)
            values[option].append(value)
            index += 1
        else:
            raise ValueError(f"Unsupported operation argument: {item!r}.")
    return values, seen_flags


def _render_action(tool: str, args: list[str]) -> str:
    """Describe only operations whose exact targets can be derived from their args."""
    if tool == "canvas_sync.py":
        given = [arg for arg in args if arg != "--quiet"]
        if args.count("--quiet") > 1:
            raise ValueError("A planned course-folder update may use --quiet only once.")
        target = None
        if given and given[0] == "--update":
            if len(given) > 1:
                target = given[1]
            if len(given) > (2 if target is not None else 1):
                raise ValueError("A planned course-folder update may name one file or module only.")
        elif len(given) == 1 and given[0].startswith("--update="):
            target = given[0].split("=", 1)[1]
        else:
            raise ValueError("A plan can use course-folder updates only through canvas_sync.")
        if target and target.startswith("--"):
            target = None
        if not target or not Path(target).suffix:
            raise ValueError("A planned course-folder update must name one exact content file.")
        return f"Update Canvas from the course folder for the exact file {target!r}."

    if tool == "quiz_assign_to.py":
        if any(arg == "--student-id" or arg.startswith("--student-id=")
               for arg in args):
            raise ValueError("A course-content plan cannot target individual students.")
        values, flags = _parse_options(args, {"--title", "--section-id"},
                                       {"--clear", "--apply"})
        titles = values["--title"]
        sections = values["--section-id"]
        if len(titles) != 1:
            raise ValueError("A planned quiz assignment change needs one exact quiz title.")
        if "--apply" not in flags:
            raise ValueError("A planned quiz assignment change needs its write option.")
        if "--clear" in flags:
            if sections or flags != {"--clear", "--apply"}:
                raise ValueError("Clearing quiz assignments cannot include other targets.")
            return f"Clear all assignment targets from the published Classic Quiz {titles[0]!r}, leaving nobody assigned."
        if not sections:
            raise ValueError("A planned quiz assignment change needs at least one Canvas Section ID.")
        if flags != {"--apply"} or any(not value.isdigit() or int(value) < 1
                                       for value in sections):
            raise ValueError("A planned quiz assignment change may target Canvas Sections only.")
        return (f"Assign the published Classic Quiz {titles[0]!r} only to Canvas Section IDs "
                f"{', '.join(sections)}.")

    if tool == "assign_to_dates.py":
        valued = {"--assignment-id", "--until", "--due"}
        flags = {"--apply", "--only-later", "--remove-whole-course-override"}
        values, seen_flags = _parse_options(args, valued, flags)
        if len(values["--assignment-id"]) != 1:
            raise ValueError("A date plan must name assignment IDs explicitly.")
        assignment_ids = values["--assignment-id"][0].split(",")
        until = values["--until"]
        due = values["--due"]
        if (not assignment_ids or any(not item.isdigit() or int(item) < 1
                                      for item in assignment_ids)
                or len(until) != 1 or len(due) > 1):
            raise ValueError("A date plan needs exact assignment IDs, one Until date, and at most one Due date.")
        if "--apply" not in seen_flags:
            raise ValueError("A planned date change contains unsupported options.")
        date_part = f"Until {until[0]}" + (f" and Due {due[0]}" if due else "")
        later = "; only move dates later" if "--only-later" in seen_flags else ""
        remove = "; remove whole-course overrides" if "--remove-whole-course-override" in seen_flags else ""
        return (f"Set {date_part} for Canvas assignment IDs {', '.join(assignment_ids)}"
                f"{later}{remove}.")

    raise ValueError(f"{tool} has no exact course-content plan renderer.")


def _show_plan(data: dict[str, Any], digest: str) -> None:
    print(f"Plan: {data['title']}")
    print(f"Course: {data['course_id']}")
    print(f"Door: {data['door']}; blast radius: {data['blast_radius']}")
    print(f"SHA-256: {digest}")
    for index, operation in enumerate(data["operations"], start=1):
        print(f"\n{index}. {operation['summary']} [{operation['id']}]")
        print(f"   Operation: {_render_action(operation['tool'], operation['args'])}")
        depends = ", ".join(operation["depends_on"]) or "none"
        print(f"   Depends on: {depends}")
        print(f"   Before: {operation['before']}")
        print(f"   Expected: {operation['expected']}")
        print(f"   Validate: {operation['validate']}")
        print(f"   Verify: {operation['verify']}")


def _batch_operations(data: dict[str, Any]) -> list[dict[str, Any]]:
    return [{"tool": op["tool"], "path": str(TOOL_DIR / op["tool"]),
             "args": op["args"], "course_switch": os.environ.get("CB_COURSE_SWITCH")}
            for op in data["operations"]]


def run(path: Path, *, apply: bool, expected_hash: str | None = None) -> int:
    data, digest = _read_plan(path, expected_hash if apply else None)
    _show_plan(data, digest)
    if not apply:
        print("\nPreview only. Review this exact plan, then approve its SHA-256 before applying.")
        return 0

    root = _course_root()
    nonce = os.environ.get("CANVAS_APPROVED_BATCH_NONCE")
    if nonce:
        import automatic_codex as ac
        ac.begin_approved_batch(root, nonce, digest, _batch_operations(data))

    started_at = datetime.now(timezone.utc).isoformat()
    results: list[dict[str, Any]] = []
    exit_code = 0
    try:
        for operation in data["operations"]:
            command = [sys.executable, str(TOOL_DIR / operation["tool"]), *operation["args"]]
            try:
                result = subprocess.run(command, cwd=root, check=False)
                code = result.returncode
                error = None
            except OSError as exc:
                code = 127
                error = str(exc)
            results.append({"id": operation["id"], "summary": operation["summary"],
                            "tool": operation["tool"], "args": operation["args"],
                            "status": "completed" if code == 0 else "failed",
                            "exit_code": code, "error": error})
            if code:
                exit_code = code
                print(f"Stopped at {operation['id']} (exit {code}); later operations did not run.",
                      file=sys.stderr)
                break
    finally:
        if nonce:
            ac = sys.modules.get("automatic_codex")
            if ac:
                ac.end_approved_batch(root, nonce)

    attempted = {result["id"] for result in results}
    report = [{"id": operation["id"], "summary": operation["summary"],
               "tool": operation["tool"], "args": operation["args"],
               "status": "not_tried" if operation["id"] not in attempted else next(
                   result["status"] for result in results if result["id"] == operation["id"]),
               "exit_code": next((result["exit_code"] for result in results
                                  if result["id"] == operation["id"]), None),
               "error": next((result["error"] for result in results
                              if result["id"] == operation["id"]), None)}
              for operation in data["operations"]]
    log_path = path.with_name(
        f"{path.stem}.run-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S.%fZ')}.json")
    log = {"version": 1,
           "approval": {"reviewed_sha256": digest, "apply_invocation_started_at": started_at},
           "plan_sha256": digest, "started_at": started_at,
           "completed_at": datetime.now(timezone.utc).isoformat(), "plan": data,
           "operations": report}
    try:
        temp_path = log_path.with_suffix(log_path.suffix + ".tmp")
        temp_path.write_text(json.dumps(log, indent=2, ensure_ascii=False) + "\n",
                             encoding="utf-8")
        os.replace(temp_path, log_path)
    except OSError as exc:
        print(f"Plan run finished, but its result log could not be saved: {exc}",
              file=sys.stderr)
        exit_code = exit_code or 3

    print("\nPlan results:")
    for result in report:
        print(f"- {result['id']}: {result['status'].replace('_', ' ')}")
    print(f"Reviewable result log: {log_path}")
    return exit_code


def main(argv: list[str] | None = None) -> int:
    try:
        force_utf8_console()
    except NameError:  # pragma: no cover
        pass
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("plan", type=Path, help="reviewed YAML plan in the course folder")
    parser.add_argument("--sha256", help="the hash shown by the reviewed preview")
    add_write_flag(parser, "--apply", action="store_true", help="run the reviewed plan")
    args = parser.parse_args(argv)
    if args.apply and not args.sha256:
        parser.error("--apply requires the reviewed plan's --sha256")
    try:
        return run(args.plan, apply=args.apply, expected_hash=args.sha256)
    except (OSError, ValueError, yaml.YAMLError) as exc:
        print(f"Plan stopped before Canvas changes: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

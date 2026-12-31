#!/usr/bin/env python3
"""Apply one instructor-approved plan of course-content changes (#1027).

Plans are YAML files in the course folder. Each operation names one existing,
sanctioned course-design writer and its exact argument list. The runner validates the
whole plan before starting, executes operations in order, and stops on the first
failure. It never calls the Canvas API itself.

The preview reads every item it can in Canvas and keeps a fingerprint of each (#1054).
Applying reads them again before anything is sent: if one changed since the preview, the
whole plan is refused. A change Canvas already has isn't sent again, so applying a stopped
plan again continues with what's missing.

In a course with students, or a Course Section that gets updates from the Blueprint, the
preview says so once and gives the question to ask; a yes to it is --allow-enrolled (#1178).
It covers every change but publishing: a line that would let students see something for the
first time isn't sent, and is asked about on its own.
"""
from __future__ import annotations

import argparse
import contextlib
from datetime import datetime, timezone
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import yaml

import _change_result as _result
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
OPERATION_KEYS = {"id", "summary", "depends_on", "tool", "args", "source_sha256",
                  "before", "expected", "validate", "verify"}
PLAN_WRITERS = {"canvas_sync.py", "quiz_assign_to.py", "canvas_shell_create.py",
                "canvas_quiz_questions.py"}  # the last two for new Classic Quizzes (#1055)


class PlanError(ValueError):
    """Why a plan was refused: a code for programs, and plain words."""

    def __init__(self, message: str, code: str = "plan_invalid", blocked: dict | None = None):
        super().__init__(message)
        self.code = code
        self.blocked = blocked or {}  # change id -> reason code


def _course_root() -> Path:
    if _COURSE_ENV is None:
        raise PlanError("Could not locate this course folder's .env file.", "no_course_folder")
    return _COURSE_ENV.parent.resolve()


def _read_plan(path: Path, expected_hash: str | None = None) -> tuple[dict[str, Any], str]:
    root = _course_root()
    resolved = path.resolve()
    if not resolved.is_relative_to(root) or ".git" in resolved.relative_to(root).parts:
        raise PlanError("The plan must be a file in this course folder, outside .git.", "outside_course_folder")
    raw = resolved.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if expected_hash and digest != expected_hash.lower():
        raise PlanError("The plan changed after review. Preview it again before applying it.", "plan_changed")
    data = yaml.safe_load(raw)
    if not isinstance(data, dict) or set(data) != PLAN_KEYS:
        raise PlanError(f"The plan must contain exactly these fields: {', '.join(sorted(PLAN_KEYS))}.")
    if data["version"] != 1:
        raise PlanError("This plan version is not supported.", "unsupported_version")
    course_id = os.environ.get("CANVAS_COURSE_ID", "").strip()
    if not course_id or str(data["course_id"]) != course_id:
        raise PlanError("The plan's course_id must match this course folder's Canvas course.", "wrong_course")
    if not isinstance(data["door"], str) or data["door"] not in {"one-way", "two-way"}:
        raise PlanError("door must be one-way or two-way.")
    for field in ("title", "blast_radius"):
        if not isinstance(data[field], str) or not data[field].strip():
            raise PlanError(f"{field} must be a non-empty string.")
    operations = data["operations"]
    if not isinstance(operations, list) or not operations:
        raise PlanError("operations must be a non-empty list.")

    allowed = _course_design_writers()
    ids: set[str] = set()
    for index, operation in enumerate(operations, start=1):
        if not isinstance(operation, dict) or set(operation) != OPERATION_KEYS:
            raise PlanError(f"Operation {index} must contain exactly: "
                             f"{', '.join(sorted(OPERATION_KEYS))}.")
        if not all(isinstance(operation[key], str) and operation[key].strip()
                   for key in ("id", "summary", "before", "expected", "validate", "verify")):
            raise PlanError(f"Operation {index} needs non-empty id, summary, "
                             "before, expected, validate, and verify text.")
        dependencies = operation["depends_on"]
        if not isinstance(dependencies, list) or not all(isinstance(item, str)
                                                         for item in dependencies):
            raise PlanError(f"Operation {operation['id']} needs a list of dependency IDs.")
        if operation["id"] in ids:
            raise PlanError(f"Operation id is repeated: {operation['id']}.")
        if operation["id"] in dependencies:
            raise PlanError(f"Operation {operation['id']} cannot depend on itself.")
        if any(dependency not in ids for dependency in dependencies):
            raise PlanError(f"Operation {operation['id']} may depend only on an earlier operation.")
        ids.add(operation["id"])
        tool = operation["tool"]
        args = operation["args"]
        if not isinstance(tool, str) or tool not in allowed:
            raise PlanError(f"Operation {operation['id']} must use a supported course-design writer, "
                             f"not {tool!r}.", "unsupported_change")
        if not isinstance(args, list) or not all(isinstance(arg, str) for arg in args):
            raise PlanError(f"Operation {operation['id']}'s args must be a list of texts. Put quotes around each "
                             "one that has a colon or is only a number.", "unsupported_change")
        command = shlex.join(["python", f"lib/tools/{tool}", *args])
        if not gg.canvas_write_ask(command):
            raise PlanError(f"Operation {operation['id']} does not contain a recognized write action.", "unsupported_change")
        bound = _file_of(tool, args)
        if bound is not None:
            source_hash = operation["source_sha256"]
            if not isinstance(source_hash, str) or not re.fullmatch(r"[0-9a-f]{64}", source_hash):
                raise PlanError(f"Operation {operation['id']} needs the reviewed file's SHA-256.")
            source = (root / bound).resolve()
            if not source.is_relative_to(root) or not source.is_file():
                raise PlanError(f"Operation {operation['id']} must name one existing file in this course folder.", "file_missing")
            # An update may write Canvas's version back into the file it sent (new questions'
            # ids); that's this plan's own doing, not an edit after the review.
            own = _load_progress(root, digest)["files"].get(operation["id"])
            if hashlib.sha256(source.read_bytes()).hexdigest() not in (source_hash, own):
                raise PlanError(f"Operation {operation['id']}'s course file changed after review.", "file_changed")
        elif operation["source_sha256"] != "":
            raise PlanError(f"Operation {operation['id']} cannot bind a course file to this writer.", "plan_invalid")
        _render_action(tool, args)
    _check_new_quizzes(operations, root)
    return data, digest


def _file_of(tool: str, args: list[str]) -> str | None:
    """The course file a change sends, if it sends one; its content is part of the yes."""
    if tool == "canvas_sync.py":
        return _render_action(tool, args)
    option = {"canvas_shell_create.py": "--draft", "canvas_quiz_questions.py": "--add"}.get(tool)
    return _value(args, option) if option else None


def _value(args: list[str], option: str) -> str | None:
    """An option's value, written `--option value` or `--option=value`."""
    for index, arg in enumerate(args):
        if arg == option and index + 1 < len(args):
            return args[index + 1]
        if arg.startswith(option + "="):
            return arg.split("=", 1)[1]
    return None


def _new_quiz(operation: dict[str, Any], root: Path) -> dict[str, Any] | None:
    """The draft of a quiz this change creates."""
    path = _file_of(operation["tool"], operation["args"])
    if operation["tool"] != "canvas_shell_create.py" or path is None:
        return None
    import canvas_shell_create as sc
    draft = sc.load_draft(str(root / path))
    problems = sc.validate_draft(draft)
    if draft.get("kind") != "quiz":
        problems = ["a plan creates Classic Quizzes only (\"kind\": \"quiz\")"]
    if problems:
        raise PlanError(f"Operation {operation['id']}'s quiz can't be created: {'; '.join(problems)}.",
                        "invalid_value")
    return draft


def _questions_of(operation: dict[str, Any], root: Path) -> list[dict[str, Any]]:
    """The questions this change adds."""
    path = _file_of(operation["tool"], operation["args"])
    if operation["tool"] != "canvas_quiz_questions.py" or path is None:
        return []
    import canvas_quiz_questions as cqq
    try:
        data = json.loads((root / path).read_text(encoding="utf-8"))
    except ValueError:
        data = None
    problems = cqq.check_new_questions(data)
    if problems:
        raise PlanError(f"Operation {operation['id']}'s questions can't be added: {'; '.join(problems)}.",
                        "invalid_value")
    return data["questions"]


def _check_new_quizzes(operations: list[dict[str, Any]], root: Path) -> None:
    """Each new quiz has its own title, what uses it comes after it, and it's published
    only once its questions are in."""
    made: dict[str, str] = {}
    filled: set[str] = set()
    published: set[str] = set()
    for op in operations:
        draft, questions = _new_quiz(op, root), _questions_of(op, root)
        if draft:
            title = draft["title"].strip()
            if title in made or title in filled | published:
                raise PlanError(f"Operation {op['id']} creates a quiz that an earlier change already names.")
            made[title] = op["id"]
            continue
        title = (_value(op["args"], "--title") or "").strip()
        if op["tool"] not in ("canvas_shell_create.py", "canvas_quiz_questions.py"):
            continue
        maker = made.get(title)
        if maker and maker not in op["depends_on"]:
            raise PlanError(f"Operation {op['id']} uses the quiz that {maker} creates, so it must "
                            f"list {maker} in depends_on.")
        if questions:
            if title in published:
                raise PlanError(f"Operation {op['id']} adds questions to a quiz after it's published. "
                                "Put its publish line last.")
            filled.add(title)
        else:
            if maker and title not in filled:
                raise PlanError(f"Operation {op['id']} publishes a new quiz that has no questions.")
            published.add(title)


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
    values: dict[str, list[str]] = {option: [] for option in valued}
    seen_flags: set[str] = set()
    index = 0
    while index < len(args):
        item = args[index]
        if item in flags:
            seen_flags.add(item)
            index += 1
        elif item in valued:
            if index + 1 >= len(args) or args[index + 1].startswith("--"):
                raise PlanError(f"{item} needs a value.", "unsupported_change")
            values[item].append(args[index + 1])
            index += 2
        elif any(item.startswith(option + "=") for option in valued):
            option, value = item.split("=", 1)
            values[option].append(value)
            index += 1
        else:
            raise PlanError(f"Unsupported operation argument: {item!r}.", "unsupported_change")
    return values, seen_flags


def _render_action(tool: str, args: list[str]) -> str:
    """Describe only operations whose exact targets can be derived from their args."""
    if tool == "canvas_sync.py":
        given = [arg for arg in args if arg != "--quiet"]
        if "--summary" in given:  # the note for the course folder's log (#798)
            at = given.index("--summary")
            if len(given) < at + 2 or given[at + 1].startswith("--"):
                raise PlanError("--summary needs a value.", "unsupported_change")
            del given[at:at + 2]
        if args.count("--quiet") > 1:
            raise PlanError("A planned course-folder update may use --quiet only once.", "unsupported_change")
        target = None
        if given and given[0] == "--update":
            if len(given) > 1:
                target = given[1]
            if len(given) > (2 if target is not None else 1):
                raise PlanError("A planned course-folder update may name one file or module only.", "unsupported_change")
        elif len(given) == 1 and given[0].startswith("--update="):
            target = given[0].split("=", 1)[1]
        else:
            raise PlanError("A plan can use course-folder updates only through canvas_sync.", "unsupported_change")
        if target and target.startswith("--"):
            target = None
        if not target or not Path(target).suffix:
            raise PlanError("A planned course-folder update must name one exact content file.", "unsupported_change")
        return target

    if tool == "quiz_assign_to.py":
        if any(arg == "--student-id" or arg.startswith("--student-id=")
               for arg in args):
            raise PlanError("A course-content plan cannot target individual students.", "unsupported_change")
        values, flags = _parse_options(args, {"--title", "--section-id"},
                                       {"--clear", "--apply"})
        titles = values["--title"]
        sections = values["--section-id"]
        if len(titles) != 1:
            raise PlanError("A planned quiz assignment change needs one exact quiz title.", "unsupported_change")
        if "--apply" not in flags:
            raise PlanError("A planned quiz assignment change needs its write option.", "unsupported_change")
        if "--clear" in flags:
            if sections or flags != {"--clear", "--apply"}:
                raise PlanError("Clearing quiz assignments cannot include other targets.", "unsupported_change")
            return f"Clear all assignment targets from the published Classic Quiz {titles[0]!r}, leaving nobody assigned."
        if not sections:
            raise PlanError("A planned quiz assignment change needs at least one Canvas Section ID.", "unsupported_change")
        if flags != {"--apply"} or any(not value.isdigit() or int(value) < 1
                                       for value in sections):
            raise PlanError("A planned quiz assignment change may target Canvas Sections only.", "unsupported_change")
        return (f"Add Canvas Section IDs {', '.join(sections)} to the published Classic Quiz "
                f"{titles[0]!r}, preserving all existing assignment overrides.")

    if tool == "canvas_shell_create.py":
        values, flags = _parse_options(args, {"--draft", "--module-id", "--publish", "--title"}, {"--apply"})
        named = {option for option, found in values.items() if found}
        if "--apply" not in flags or any(len(values[o]) > 1 for o in ("--draft", "--publish", "--title")):
            raise PlanError("A planned new quiz needs one draft or title, and its write option.",
                            "unsupported_change")
        if named in ({"--draft"}, {"--draft", "--module-id"}):
            if not all(m.isdigit() and int(m) > 0 for m in values["--module-id"]):
                raise PlanError("--module-id takes a Canvas module's number.", "unsupported_change")
            where = f" and place it in module {', '.join(values['--module-id'])}" if values["--module-id"] else ""
            return f"Create the Classic Quiz in {values['--draft'][0]!r}, unpublished{where}."
        if named == {"--publish", "--title"} and values["--publish"] == ["quiz"]:
            return (f"PUBLISH the Classic Quiz {values['--title'][0]!r}, so students can see it. If this "
                    "plan doesn't list its questions, check them in Canvas first.")
        raise PlanError("A plan can create a Classic Quiz from a draft, or publish one by its exact title.",
                        "unsupported_change")

    if tool == "canvas_quiz_questions.py":
        values, flags = _parse_options(args, {"--add", "--title"}, {"--apply"})
        if flags != {"--apply"} or any(len(v) != 1 for v in values.values()):
            raise PlanError("Planned questions need --add with one file, --title and the write option.",
                            "unsupported_change")
        return (f"Add the questions in {values['--add'][0]!r} to the unpublished Classic Quiz "
                f"{values['--title'][0]!r}.")

    raise PlanError(f"{tool} has no exact course-content plan renderer.", "unsupported_change")


def _describe(operation: dict[str, Any]) -> str:
    action = _render_action(operation["tool"], operation["args"])
    if operation["tool"] == "canvas_sync.py":
        args = operation["args"]
        note = f" Note for the course folder's log: {args[args.index('--summary') + 1]!r}." \
            if "--summary" in args else ""
        return f"Update Canvas from the course folder for the exact file {action!r}.{note}"
    return action


_LABELS = {"title": "Title", "description": "Description", "quiz_type": "Kind",
           "time_limit": "Time limit (minutes)", "allowed_attempts": "Attempts",
           "show_correct_answers": "Students see the correct answers after submitting",
           "shuffle_answers": "Answers are shuffled", "scoring_policy": "Score kept",
           "assignment_group_id": "Assignment group (Canvas number)", "due_at": "Due",
           "unlock_at": "Available from", "lock_at": "Until", "grading_type": "Display grade as"}
_WORDS = {"assignment": "graded quiz", "practice_quiz": "practice quiz", "graded_survey": "graded survey",
          "pass_fail": "complete/incomplete", "percent": "percentage", "gpa_scale": "GPA scale",
          "keep_highest": "highest", "keep_latest": "latest", "keep_average": "average"}


def _setting(key: str, value: Any) -> str:
    """A quiz setting in the instructor's words, times in this computer's time zone."""
    from _plan_look import shown
    if key.endswith("_at"):
        with contextlib.suppress(ValueError):
            when = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            if when.tzinfo:
                return when.astimezone().strftime("%b %d, %Y, %I:%M %p %Z")
    if key == "description":
        return shown(value)
    if isinstance(value, bool):
        return "yes" if value else "no"
    if key == "allowed_attempts" and value == -1:
        return "unlimited"
    return _WORDS.get(str(value), str(value).replace("_", " ") if key == "grading_type" else str(value))


def _rest(item: dict[str, Any], used: set[str], indent: str) -> list[str]:
    """Every other field that is sent, so the preview leaves nothing out."""
    from _plan_look import shown
    return [f"{indent}{key.replace('_', ' ')}: {shown(value) if key.endswith('_html') else value}"
            for key, value in item.items() if key not in used and value not in (None, "", [])]


def _answer_line(kind: str, answer: dict[str, Any]) -> list[str]:
    from _plan_look import shown
    used = {"answer_weight", "answer_text", "answer_html", "blank_id"}
    text = shown(answer["answer_html"]) if answer.get("answer_html") else str(answer.get("answer_text") or "")
    if kind == "matching_question":
        used |= {"answer_match_left", "answer_match_right"}
        text = f"{answer.get('answer_match_left') or text} -> {answer.get('answer_match_right')}"
    elif kind == "numerical_question":
        used |= {"numerical_answer_type", "answer_exact", "answer_error_margin", "answer_range_start",
                 "answer_range_end", "answer_approximate", "answer_precision"} - {
                     k for k in ("answer_approximate", "answer_precision") if answer.get(k)}
        if answer.get("answer_exact") is not None:
            text = f"{answer['answer_exact']} (within {answer.get('answer_error_margin') or 0})"
        elif answer.get("answer_range_start") is not None:
            text = f"{answer['answer_range_start']} to {answer.get('answer_range_end')}"
        elif not answer.get("answer_approximate"):
            text = "NO NUMBER GIVEN"
    blank = f"[{answer['blank_id']}] " if answer.get("blank_id") else ""
    right = kind in ("matching_question", "numerical_question", "short_answer_question",
                     "fill_in_multiple_blanks_question", "calculated_question") or answer.get("answer_weight")
    return [f"   {'correct' if right else 'wrong'}: {blank}{text}", *_rest(answer, used, "      ")]


def _contents(operation: dict[str, Any], root: Path) -> list[str]:
    """All that a new quiz and its questions will hold, and a changed item's dates, so the
    yes covers what is sent."""
    from _plan_look import shown
    draft = _new_quiz(operation, root)
    if draft:
        import canvas_shell_create as sc
        sent = {**sc.build_quiz_payload(draft)["quiz"], "grading_type": draft.get("grading_type")}
        sent.setdefault("show_correct_answers", True)  # Canvas's default (L52)
        return [f"{label}: {_setting(key, sent[key])}" for key, label in _LABELS.items()
                if sent.get(key) not in (None, "")] + ["Points: the total of its questions"]
    lines: list[str] = []
    if operation["tool"] == "canvas_sync.py" and _render_action(
            operation["tool"], operation["args"]).endswith(".bank.xml"):
        import _question_banks as qb
        with contextlib.suppress(OSError):
            xml = (root / _render_action(operation["tool"], operation["args"])).read_text(
                encoding="utf-8", errors="replace")
            return [("New question bank: " if "bank_context_uuid" not in xml else "Question bank: ") + qb.describe(xml)]
        return []
    if operation["tool"] == "canvas_sync.py":  # the file keeps UTC, which can be a day off
        with contextlib.suppress(OSError, ValueError, AttributeError):
            item = json.loads((root / _render_action(operation["tool"], operation["args"])).read_text(encoding="utf-8"))
            lines += [f"{_LABELS[key]}: {_setting(key, item[key])}"
                      for key in ("unlock_at", "due_at", "lock_at") if item.get(key)]
            if "questions" in item:  # a Classic Quiz's questions file (#1115)
                import _folders
                import _question_banks as qb
                import _quiz_questions as qq
                path = _render_action(operation["tool"], operation["args"])
                index = json.loads((root / ".canvas" / "index.json").read_text(encoding="utf-8"))
                was = next((m.get("questions_outline") for m in index.get("files", {}).values()
                            if m.get("questions_path") == path), None)
                lines += [line[0].upper() + line[1:] for line in qq.group_lines(
                    item, was, qb.held(root / _folders.names(root)["canvas"], index))]
    if operation["tool"] == "canvas_quiz_questions.py":
        import _quiz_questions as qq
        for number, raw in enumerate(_questions_of(operation, root), start=1):
            q, kind = qq.payload(raw), raw["question_type"]
            start = len(lines)
            points = f"{q.get('points_possible', 1)} pt"
            lines.append(f"{number}. {shown(q['question_text'])} "
                         f"({kind.removesuffix('_question').replace('_', ' ')}, {points})")
            for answer in q.get("answers") or []:
                lines += _answer_line(kind, answer) if isinstance(answer, dict) else [f"   {answer}"]
            if kind not in ("essay_question", "file_upload_question", "text_only_question",
                            "calculated_question") and not any(
                                line.startswith("   correct") for line in lines[start:]):
                lines.append("   NO CORRECT ANSWER IS MARKED")
            lines += _rest(q, {"question_text", "question_type", "points_possible", "answers"}, "   ")
    return lines


def _without_names(value: Any, root: Path) -> Any:
    """The same data with any student name on the course's local lists replaced: the full
    name, or first and last, in either order."""
    patterns = []
    for path in (root / ".known_names.txt", *(root / "grading").rglob(".known_names.txt")):
        with contextlib.suppress(OSError):
            for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
                words = re.findall(r"[^\W\d_][\w'’-]*", line) if not line.startswith("#") else []
                if len(words) > 1:
                    patterns += [r"[\s,._-]+".join(map(re.escape, order))
                                 for order in (words, [words[-1], *words[:-1]],
                                               [words[0], words[-1]], [words[-1], words[0]])]
    if not patterns:
        return value
    names = re.compile(rf"(?<!\w)(?:{'|'.join(patterns)})(?!\w)", re.IGNORECASE)

    def clean(item: Any) -> Any:
        if isinstance(item, dict):
            return {k: clean(v) for k, v in item.items()}
        if isinstance(item, list):
            return [clean(v) for v in item]
        return names.sub("[student]", item) if isinstance(item, str) else item
    return clean(value)


def _reason(code: str | None) -> dict[str, str] | None:
    return {"code": code, "message": _result.REASONS[code]} if code else None


def _look(operations: list[dict[str, Any]], root: Path) -> dict[str, dict[str, Any]]:
    """What Canvas holds now for each change (#1054). Read-only: no write flag is passed.
    A change with no answer isn't in the result."""
    jobs: list[tuple[list[str], dict[str, list[str]]]] = []
    files: dict[str, list[str]] = {}
    for op in operations:
        if op["tool"] == "canvas_sync.py":
            files.setdefault(_render_action(op["tool"], op["args"]), []).append(op["id"])
        else:
            jobs.append(([op["tool"], *(a for a in op["args"] if a != "--apply")], {"quiz": [op["id"]]}))
    if files:
        jobs.append((["_plan_look.py", *files], files))
    found: dict[str, dict[str, Any]] = {}

    def ask(job: tuple[int, tuple[list[str], dict[str, list[str]]]]) -> None:
        number, (command, ids) = job
        answer = Path(folder) / f"{number}.json"
        env = {k: v for k, v in os.environ.items() if k != _result.ENV}
        with contextlib.suppress(OSError, ValueError):
            subprocess.run([sys.executable, str(TOOL_DIR / command[0]), *command[1:]], cwd=root,
                           check=False, stdout=subprocess.DEVNULL, env={**env, _result.LOOK: str(answer)})
            for key, seen in json.loads(answer.read_text(encoding="utf-8")).items():
                found.update({ident: seen for ident in ids.get(key, [])})

    with tempfile.TemporaryDirectory() as folder, ThreadPoolExecutor(4) as pool:
        list(pool.map(ask, enumerate(jobs)))
    return found


def _key(operation: dict[str, Any], seen: dict[str, Any] | None) -> str:
    """The Canvas item a change touches; two changes to one quiz share it."""
    return (seen or {}).get("item") or f"change:{operation['id']}"


def _check(operations: list[dict[str, Any]], seen: dict[str, dict[str, Any]],
           progress: dict[str, Any]) -> tuple[dict[str, str], list[str]]:
    """Why each change can't be sent now (id -> reason code), and the ids of those Canvas
    already has. `progress` holds what Canvas should have for each item: what it had when
    the plan was reviewed, or what this plan has put there since."""
    expected, blocked, there = progress["expected"], {}, []
    keys = {op["id"]: _key(op, seen.get(op["id"])) for op in operations}
    unfinished: set[str] = set()  # items an earlier change will still touch
    for op in operations:
        ident, now, key = op["id"], seen.get(op["id"]), keys[op["id"]]
        alone = list(keys.values()).count(key) == 1
        if now is None:
            blocked[ident] = "canvas_unreachable"
        elif now["there"] and alone:
            there.append(ident)
        elif ident in progress["finished"] and now["state"] and expected.get(key) == now["state"]:
            there.append(ident)
        elif now["problem"] == "item_not_found" and op["depends_on"]:
            pass  # an earlier change may make it; its writer checks
        elif (ident not in progress["finished"] and (now.get("part") or now["state"] == "absent")
              and (key in expected or f"change:{ident}" in expected)):
            pass  # a new quiz not made yet, or part of what this plan makes: it can go on
        elif now["problem"] and not (now["problem"] == "title_taken" and expected.get(key) == now["state"]):
            blocked[ident] = now["problem"]
        elif now["state"] is None:
            pass  # its writer checks it before sending
        elif key not in expected and f"change:{ident}" not in expected:
            blocked[ident] = "not_previewed"
        elif key in expected and expected[key] != now["state"]:
            blocked[ident] = "changed_since_plan"
        elif now["there"] and key not in unfinished:
            there.append(ident)
        if ident not in there:
            unfinished.add(key)
    return blocked, there


def _progress_path(root: Path, digest: str) -> Path:
    return root / ".canvas" / "plans" / f"{digest}.json"


def _load_progress(root: Path, digest: str) -> dict[str, Any]:
    empty: dict[str, Any] = {"expected": {}, "finished": [], "files": {}}
    try:
        data = json.loads(_progress_path(root, digest).read_text(encoding="utf-8"))
        return data if set(data) == set(empty) else empty
    except (OSError, ValueError, TypeError):
        return empty


def _save_progress(root: Path, digest: str, progress: dict[str, Any]) -> None:
    path = _progress_path(root, digest)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.with_suffix(".tmp").write_text(json.dumps(progress, indent=2), encoding="utf-8")
    os.replace(path.with_suffix(".tmp"), path)


def _after(operation: dict[str, Any], one: dict[str, Any], root: Path,
           progress: dict[str, Any], later: list[dict[str, Any]]) -> None:
    """Read Canvas after a change was sent: find an unsure one there or not, never by
    sending it again (#1054), and keep what this plan put there."""
    ident, code = operation["id"], (one["reason"] or {}).get("code")
    sent = _file_of(operation["tool"], operation["args"])
    if sent is not None:
        with contextlib.suppress(OSError):
            progress["files"][ident] = hashlib.sha256((root / sent).read_bytes()).hexdigest()
    if one["result"] == _result.NOT_DONE and code != "partly_sent":
        return
    now = _look([operation], root).get(ident)
    key = _key(operation, now)
    if now and one["result"] == _result.UNSURE:
        if now["there"] and code != "not_confirmed":
            one.update(status="completed", result=_result.DONE, reason=_reason("found_in_canvas"))
        elif now["state"] and now["state"] == progress["expected"].get(key):
            one.update(result=_result.NOT_DONE, reason=_reason("not_in_canvas"))
    if one["result"] == _result.DONE:
        progress["finished"].append(ident)
    # A connection that dropped leaves it unknown whose version Canvas has: not kept, so
    # this plan doesn't send that change again.
    if now and now["state"] and (one["result"] == _result.DONE or code in ("partly_landed", "partly_sent")):
        progress["expected"][key] = now["state"]
    if one["result"] == _result.DONE and operation["tool"] == "canvas_quiz_questions.py":
        # Its publish line is now for the quiz with these questions
        title = _value(operation["args"], "--title")
        same = [op for op in later if _value(op["args"], "--publish") and _value(op["args"], "--title") == title]
        for ident, now in _look(same, root).items():
            if now["state"]:
                progress["expected"][_key({"id": ident}, now)] = now["state"]


def _preview_json(data: dict[str, Any], digest: str, checks: dict[str, str | None],
                  root: Path, students: tuple[str, str] | None = None, question: str = "") -> dict[str, Any]:
    return {"version": 1, "kind": "plan_preview", "plan_sha256": digest,
            **({"about_the_course": students[0]} if students else {}),
            **({"question": question} if question else {}),
            **{k: data[k] for k in ("title", "course_id", "door", "blast_radius")},
            "changes": [{"id": op["id"], "action": _describe(op), "contents": _contents(op, root),
                         "ready": checks[op["id"]] in (None, "already_in_canvas"),
                         "reason": _reason(checks[op["id"]]),
                         **{k: op[k] for k in ("summary", "depends_on", "before", "expected",
                                               "validate", "verify")}}
                        for op in data["operations"]]}


def _students_here(course_id: str) -> tuple[str, str] | None:
    """What the plan's yes also has to answer in this course, or None (#1178)."""
    import canvas_course_guard as guard
    address = os.environ.get("CANVAS_BASE_URL", "").strip().rstrip("/")
    return guard.plan_question(address if address.startswith("http") else f"https://{address}", {
        "Authorization": f"Bearer {os.environ.get('CANVAS_API_TOKEN', '')}"}, course_id)


def _may_publish(operation: dict[str, Any], now: dict[str, Any] | None) -> bool:
    """Whether a change could let students see something for the first time. One nobody can
    tell counts as one that could."""
    if operation["tool"] in ("canvas_shell_create.py", "canvas_quiz_questions.py"):
        return _value(operation["args"], "--publish") is not None  # the rest stays unpublished
    if (_file_of(operation["tool"], operation["args"]) or "").endswith(".bank.xml"):
        return False
    return (now or {}).get("publishes") is not False


def _asks_alone(operations: list[dict[str, Any]], seen: dict[str, dict[str, Any]],
                there: list[str]) -> dict[str, str]:
    """The changes a plan's yes doesn't cover, and why: those that may publish something,
    and those that wait for one."""
    alone: dict[str, str] = {}
    for op in operations:
        if op["id"] in there:
            continue
        if _may_publish(op, seen.get(op["id"])):
            alone[op["id"]] = "asks_on_its_own"
        elif set(op["depends_on"]) & set(alone):
            alone[op["id"]] = "waits_for_publishing"
    return alone


def _question(students: tuple[str, str], operations: list[dict[str, Any]], alone: dict[str, str],
              there: list[str]) -> str:
    count = len([op for op in operations if op["id"] not in alone and op["id"] not in there])
    if not count:
        return ""
    return f"{students[0]} Make {'this change' if count == 1 else f'these {count} changes'} {students[1]}"


def _show_plan(data: dict[str, Any], digest: str, checks: dict[str, str | None], root: Path,
               students: tuple[str, str] | None = None) -> None:
    print(f"Plan: {data['title']}")
    print(f"Course: {data['course_id']}")
    if students:
        print(f"⚠️  {students[0]}")
    print(f"Door: {data['door']}; blast radius: {data['blast_radius']}")
    print(f"SHA-256: {digest}")
    for index, operation in enumerate(data["operations"], start=1):
        print(f"\n{index}. {operation['summary']} [{operation['id']}]")
        print(f"   Operation: {_describe(operation)}")
        for line in _contents(operation, root):
            print(f"     {line}")
        depends = ", ".join(operation["depends_on"]) or "none"
        print(f"   Depends on: {depends}")
        print(f"   Before: {operation['before']}")
        print(f"   Expected: {operation['expected']}")
        print(f"   Validate: {operation['validate']}")
        print(f"   Verify: {operation['verify']}")
        code = checks.get(operation["id"])
        if code:
            print(f"   In Canvas now: {_result.REASONS[code]}")


def _batch_operations(operations: list[dict[str, Any]], extra: list[str]) -> list[dict[str, Any]]:
    return [{"tool": op["tool"], "path": str(TOOL_DIR / op["tool"]),
             "args": [*op["args"], *extra], "course_switch": os.environ.get("CB_COURSE_SWITCH")}
            for op in operations]


def _run_one(operation: dict[str, Any], root: Path, folder: Path,
             quiet: bool, extra: list[str]) -> dict[str, Any]:
    """Start one writer and record how its change ended. Only the writer can say done."""
    said = folder / "result.json"
    said.unlink(missing_ok=True)
    command = [sys.executable, str(TOOL_DIR / operation["tool"]), *operation["args"], *extra]
    error = None
    try:
        code = subprocess.run(command, cwd=root, check=False, stdout=sys.stderr if quiet else None,
                              env={**os.environ, _result.ENV: str(said)}).returncode
        result, reason = _result.read(said)
    except OSError as exc:
        code, error = 127, str(exc)
        result, reason = _result.NOT_DONE, "could_not_start"
    return {"status": "completed" if code == 0 else "failed", "exit_code": code, "error": error,
            "result": result, "reason": _reason(reason)}


def run(path: Path, *, apply: bool, expected_hash: str | None = None,
        as_json: bool = False, allow_enrolled: bool = False) -> int:
    data, digest = _read_plan(path, expected_hash if apply else None)
    root, operations = _course_root(), data["operations"]
    seen, progress = _look(operations, root), _load_progress(root, digest)
    if not apply:
        # The first look at each item stands: once it changes in Canvas, this plan can't
        # run any more, and its new version needs a new yes.
        for op in operations:
            now = seen.get(op["id"])
            if now and (not now["problem"] or now["problem"] == "item_not_found"):
                progress["expected"].setdefault(_key(op, now), now["state"])
        _save_progress(root, digest, progress)
    blocked, there = _check(operations, seen, progress)
    checks: dict[str, str | None] = {op["id"]: blocked.get(op["id"]) for op in operations}
    checks.update(dict.fromkeys(there, "already_in_canvas"))
    students = _students_here(str(data["course_id"]))
    alone = _asks_alone(operations, seen, there) if students else {}
    checks.update({ident: code for ident, code in alone.items() if ident not in blocked})
    question = _question(students, operations, alone, there) if students else ""
    if not as_json:
        _show_plan(data, digest, checks, root, students)
    if not apply:
        if as_json:
            print(json.dumps(_without_names(_preview_json(data, digest, checks, root, students, question), root), indent=2,
                             ensure_ascii=False))
        elif blocked:
            print("\nPreview only. This plan can't be applied yet: sort out "
                  f"{', '.join(blocked)} first (see \"In Canvas now\").")
        else:
            print("\nPreview only. Review this exact plan, then approve its SHA-256 before applying.")
            if question:
                print("AGENT: end the plan with this question, and no option named:\n"
                      f"  {question}\n"
                      "A plain yes to it is enough for this plan in this course: then add --allow-enrolled "
                      "when you apply it.")
                from canvas_course_guard import PUBLISH_APART
                print(PUBLISH_APART)
            if alone:
                print(f"Not part of a yes to this plan: {', '.join(alone)} (see \"In Canvas now\"). Ask about "
                      "each on its own, in this order, after the plan is done.")
        return 0
    if blocked:
        listed = "".join(f"\n- {ident}: {_result.REASONS[code]}" for ident, code in blocked.items())
        raise PlanError(f"Nothing was sent.{listed}", next(iter(blocked.values())), blocked)

    to_send = [op for op in operations if op["id"] not in there and op["id"] not in alone]
    if students and to_send and not allow_enrolled:
        raise PlanError(f"Nothing was sent. Ask the instructor this first: {question} Only after a plain yes "
                        "to it, apply the plan again with --allow-enrolled.", "course_has_students")
    extra = ["--allow-enrolled"] if students else []
    nonce = os.environ.get("CANVAS_APPROVED_BATCH_NONCE")
    if nonce:
        import automatic_codex as ac
        ac.begin_approved_batch(root, nonce, digest, _batch_operations(to_send, extra))

    started_at = datetime.now(timezone.utc).isoformat()
    ended: dict[str, dict[str, Any]] = {
        ident: {"status": "completed", "exit_code": 0, "error": None, "result": _result.DONE,
                "reason": _reason("already_in_canvas")} for ident in there}
    ended.update({ident: {"status": "not_tried", "exit_code": None, "error": None, "result": _result.NOT_DONE,
                          "reason": _reason(code)} for ident, code in alone.items()})
    exit_code = 0
    try:
        with tempfile.TemporaryDirectory() as folder:
            for operation in to_send:
                ident = operation["id"]
                one = ended[ident] = _run_one(operation, root, Path(folder), as_json, extra)
                unsure = one["result"] == _result.UNSURE
                _after(operation, one, root, progress, to_send[to_send.index(operation) + 1:])
                with contextlib.suppress(OSError):  # not saved: a rerun asks for a new review
                    _save_progress(root, digest, progress)
                found = unsure and one["result"] == _result.DONE
                # A file with nothing new to send isn't a failure; the plan goes on
                fine = (one["result"] == _result.DONE
                        or (one["reason"] or {}).get("code") == "nothing_to_send")
                if (one["exit_code"] and not found) or not fine:
                    exit_code = one["exit_code"] or 1
                    print(f"Stopped at {ident} (exit {one['exit_code']}); "
                          "later operations did not run.", file=sys.stderr)
                    break
    finally:
        if nonce:
            active_codex = sys.modules.get("automatic_codex")
            if active_codex:
                active_codex.end_approved_batch(root, nonce)
    not_tried = {"status": "not_tried", "exit_code": None, "error": None,
                 "result": _result.NOT_DONE, "reason": _reason("not_tried")}
    report = [{"id": operation["id"], "summary": operation["summary"],
               "tool": operation["tool"], "args": operation["args"],
               **ended.get(operation["id"], not_tried)}
              for operation in data["operations"]]
    log_path = path.with_name(
        f"{path.stem}.run-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S.%fZ')}.json")
    log = {"version": 1,
           "approval": {"reviewed_sha256": digest, "apply_invocation_started_at": started_at},
           "plan_sha256": digest, "started_at": started_at,
           "completed_at": datetime.now(timezone.utc).isoformat(), "plan": data,
           "operations": report}
    saved = True
    try:
        temp_path = log_path.with_suffix(log_path.suffix + ".tmp")
        temp_path.write_text(json.dumps(log, indent=2, ensure_ascii=False) + "\n",
                             encoding="utf-8")
        os.replace(temp_path, log_path)
    except OSError as exc:
        print(f"Plan run finished, but its result log could not be saved: {exc}",
              file=sys.stderr)
        saved = False
        exit_code = exit_code or 3

    if as_json:
        print(json.dumps(_without_names(
            {"version": 1, "kind": "plan_result", "plan_sha256": digest,
             "course_id": data["course_id"], "log": log_path.name if saved else None,
             "changes": [{k: item[k] for k in ("id", "summary", "result", "reason")}
                         for item in report]}, root), indent=2, ensure_ascii=False))
        return exit_code
    print("\nPlan results:")
    for item in report:
        why = f" ({item['reason']['message']})" if item["reason"] else ""
        print(f"- {item['id']}: {item['result'].replace('_', ' ')}{why}")
    print(f"Reviewable result log: {log_path}")
    return exit_code


_QUOTES = ("Its format is wrong, often a colon in text without quotes. Put quotes around every title, "
           "summary and other text in it.")


def main(argv: list[str] | None = None) -> int:
    try:
        force_utf8_console()
    except NameError:  # pragma: no cover
        pass
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("plan", type=Path, help="reviewed YAML plan in the course folder")
    parser.add_argument("--sha256", help="the hash shown by the reviewed preview")
    add_write_flag(parser, "--apply", action="store_true", help="run the reviewed plan")
    parser.add_argument("--allow-enrolled", action="store_true",
                        help="the instructor said yes to the preview's question about a course with students")
    parser.add_argument("--json", action="store_true",
                        help="print the preview, the result or the refusal as JSON")
    args = parser.parse_args(argv)
    if args.apply and not args.sha256:
        parser.error("--apply requires the reviewed plan's --sha256")
    try:
        return run(args.plan, apply=args.apply, expected_hash=args.sha256, as_json=args.json,
                   allow_enrolled=args.allow_enrolled)
    except (OSError, ValueError, yaml.YAMLError) as exc:
        if args.json:
            code = (exc.code if isinstance(exc, PlanError) else
                    "plan_unreadable" if isinstance(exc, (OSError, yaml.YAMLError)) else "plan_invalid")
            words = (str(exc) if isinstance(exc, PlanError) else
                     f"The plan file can't be read. {_QUOTES}" if isinstance(exc, yaml.YAMLError) else
                     "The plan file can't be read.")
            print(json.dumps(_without_names(
                {"version": 1, "kind": "plan_refused", "reason": {"code": code, "message": words},
                 "changes": [{"id": ident, "reason": _reason(why)}
                             for ident, why in getattr(exc, "blocked", {}).items()]},
                _COURSE_ENV.parent if _COURSE_ENV else Path.cwd()), indent=2, ensure_ascii=False))
            return 2
        print(f"Plan stopped before Canvas changes: {exc}", file=sys.stderr)
        if isinstance(exc, yaml.YAMLError):
            print(_QUOTES, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

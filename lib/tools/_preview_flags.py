"""_preview_flags.py: the previews that may run without a click (#1161).

A tool that can change Canvas asks every time, by its name, in Codex. With "Checks without
asking" on, a preview by one of the tools below doesn't: a run written plainly, with
nothing but the flags listed here. They only choose what the preview shows (the accommodation
letters preview also adds "planned" lines to its own local log). Three tools have runs that
aren't previews but never change Canvas either (#1193): the course check, which writes its own
reports, canvas_sync, to build the edited pages or list what's waiting, and course_mirror, to
save or list which items match in a second course. Every other flag
asks, --help aside: one that writes, writes a file somewhere, skips a check or gets past one, and any flag
a tool gains later, until someone lists it here. A tool that isn't listed always asks.
Standard library only: a hook reads this.
"""
from __future__ import annotations

import re
from pathlib import Path

_STUDENT = "--user-id --deid-code"
_GRADES = "--csv --assignment-id --course-id --key-column"
_FLAGS = {
    "apply_sas_accommodations.py": "--file",
    "assign_to_dates.py": "--assignment-id --module --title-prefix --only-without-until --until --due "
                          "--only-later --remove-whole-course-override --course-id",
    "assign_to_student_cards.py": "--assignment-id --title-prefix --include-groups --include-sections --course-id",
    "canvas_change_plan.py": "--json",
    "canvas_quiz_questions.py": "--add --title --list --mode --json",
    "canvas_sync.py": "--build --status --json --quiet",
    "canvas_shell_create.py": "--draft --place --publish --title --module-id --position --course-id --json",
    "course_mirror.py": "--preview --pull --status",  # --pull saves only which items match
    "course_quality_check.py": "--master --blueprint --all --dry-run --files --alignment --validate-dates "
                               "--link-metadata",  # not --course: any course, and it names a file
    "exempt_by_date.py": f"{_STUDENT} --before-date --before-week --assignment-ids --undo",
    "grader_completion.py": "--assignment-id --course-id --leave-out --replace-grades --zero-if-not-submitted "
                            "--whole-group --grade-individually",
    "grader_correct.py": f"{_GRADES} --grade-column --comment-column --disclosure --allow-change --json "
                         "--whole-group --grade-individually --back-to-group-grade",
    "grader_letter_comments.py": f"{_GRADES} --comment-column --user-id --comment",
    "grader_push.py": "--challenge-dir --assignment-id --roster-csv --comments-only --grade-only --disclosure --json",
    "grader_push_comments.py": "--task-dir --assignment-id --course-id --disclosure",
    "grader_quiz_scores.py": "--csv --assignment-id --quiz-id --course-id",
    "grader_standing.py": f"{_GRADES} --grade-column --swing-threshold",
    "group_set_random.py": "--name --list --size --groups --add-unplaced --apart-from --preview-code --course-id",
    "module_item_move.py": "--title --from-module --to-module --remove --position --course-id",
    "module_remove.py": "--module --course-id",
    "question_bank_update.py": "--bank-id --find --replace-with --course-id",
    "quiz_assign_to.py": "--title --student-id --section-id --clear",
    "student_late_accommodation.py": f"{_STUDENT} --assignment-id --all --from --from-days-ago --shift-by-days --remove",
    "student_quiz_time_extension.py": f"{_STUDENT} --check --quiz-id --new-quiz-id --all-timed --multiplier "
                                      "--extra-attempts --manually-unlock --extend-from-end-at",
}
PREVIEW_FLAGS_ALLOWED = {tool: frozenset(flags.split()) for tool, flags in _FLAGS.items()}

# Tools whose preview names its file without a flag: `canvas_change_plan.py plan.yaml`.
_BY_FILE = {"canvas_change_plan.py"}
# Run with no flags at all, it only reads Canvas too (#1193).
_BARE = {"course_quality_check.py"}

# A command the shell and this check surely read alike: plain words, and values quoted
# whole. `--ap""ply`, `{--apply,}` and `--appl[y]` are all `--apply` to the shell. A quoted
# value never starts with a dash, so a quoted flag asks too.
_VALUE = r"""'(?!-)[^'\\]*'|"(?!-)[^"\\$`!]*\""""
_WORD = rf"(?:[A-Za-z0-9_./:,@+=-]+|(?:--[a-z][a-z-]*=)?(?:{_VALUE}))"
_PLAIN = re.compile(rf"{_WORD}(?: +{_WORD})*", re.ASCII)
_ONE_WORD = re.compile(_WORD, re.ASCII)
_PYTHON = ("python", "python3", "py")


def plain_preview(command: str, toolkit_subdir: str) -> str | None:
    """The tool's file name when the command is one plain preview, or another run listed above, run from this course's
    toolkit folder ("" in a flat course folder), else None."""
    if not _PLAIN.fullmatch(command):
        return None
    words = _ONE_WORD.findall(command)
    if words[:2] == ["uv", "run"]:
        words = words[2:]
        if toolkit_subdir and words[:2] == ["--project", toolkit_subdir]:
            words = words[2:]
        elif toolkit_subdir and words[:1] == [f"--project={toolkit_subdir}"]:
            words = words[1:]
    if len(words) < 2 or words[0] not in _PYTHON:
        return None
    script, args = words[1].removeprefix("./"), words[2:]
    tool = Path(script).name
    if tool not in PREVIEW_FLAGS_ALLOWED or script != f"{toolkit_subdir}/lib/tools/{tool}".lstrip("/"):
        return None
    if args == ["--help"]:
        return tool
    given = [w.partition("=")[0] for w in args if w.startswith("-")]
    if tool in _BY_FILE:
        if len(args) - len(given) != 1:
            return None
    elif tool == "canvas_sync.py":  # its options here take no value, so any other word asks
        if len(args) != len(given) or "=" in "".join(args) or not {"--build", "--status"} & set(given):
            return None
    elif not given and (args or tool not in _BARE):
        return None
    return tool if all(f in PREVIEW_FLAGS_ALLOWED[tool] for f in given) else None

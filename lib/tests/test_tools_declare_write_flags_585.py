"""Tests: tools declare their own write flags, and grade_guardian matches them (#585).

grade_guardian asks the instructor before every run that changes Canvas, deciding
from its table CANVAS_WRITERS. That table was kept by hand apart from the tools, and
four write flags were missing from it (#584). Now each Canvas-writing tool declares
the flag that turns writing on with `add_write_flag` (or `add_update_flag`), next to
the code; these tests fail when the guardian's table and the declarations differ,
and when a tool gains a flag whose help sounds like writing without either
declaring it or saying here why it doesn't change Canvas on its own.
"""
import ast
import re
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).parent.parent / "tools"
sys.path.insert(0, str(TOOLS))
import grade_guardian as gg  # noqa: E402

_DECL = re.compile(r"""add_write_flag\(\s*[\w.]+\s*,\s*((?:['"]--[\w-]+['"]\s*,\s*)+)""")
_EVERY_RUN = re.compile(r"^WRITES_ON_EVERY_RUN\s*=\s*True\b", re.M)


def declared(name):
    src = (TOOLS / name).read_text(encoding="utf-8")
    flags = set()
    for m in _DECL.finditer(src):
        flags |= set(re.findall(r"--[\w-]+", m.group(1)))
    if "add_update_flag(" in src:
        flags |= {"--update", "--push"}
    return flags


def _tools():
    return sorted(p.name for p in TOOLS.glob("*.py")
                  if not p.name.startswith("_") and p.name != "grade_guardian.py")


@pytest.mark.parametrize("name", sorted(gg.CANVAS_WRITERS))
def test_the_guardian_asks_for_exactly_the_flags_the_tool_declares(name):
    want = set(gg.CANVAS_WRITERS[name])
    assert want == declared(name), (
        f"{name}: grade_guardian.CANVAS_WRITERS lists {sorted(want)} but the tool declares "
        f"{sorted(declared(name))}. Declare write flags with add_write_flag and list "
        "the same flags in CANVAS_WRITERS.")


@pytest.mark.parametrize("name", sorted(gg.CANVAS_WRITERS))
def test_a_tool_with_no_write_flag_says_every_run_writes(name):
    every = bool(_EVERY_RUN.search((TOOLS / name).read_text(encoding="utf-8")))
    assert every == (gg.CANVAS_WRITERS[name] == ()), name


def test_every_tool_that_declares_a_write_flag_is_in_the_guardians_table():
    # add_update_flag counts too; grader_push has its own checkpoints in the guardian.
    writers = {n for n in _tools() if declared(n) or
               _EVERY_RUN.search((TOOLS / n).read_text(encoding="utf-8"))} - {"grader_push.py"}
    assert writers <= set(gg.CANVAS_WRITERS), sorted(writers - set(gg.CANVAS_WRITERS))


# --- a flag that sounds like writing must be declared, or listed here with why ------

_SOUNDS_LIKE_WRITING = re.compile(
    r"\b(write|writes|change|changes|create|creates|delete|deletes|remove|removes|upload|"
    r"uploads|send|sends|post|posts|publish|publishes|apply|applies|overwrite|replace|"
    r"replaces|clear|clears|mutate)\b", re.I)

# Flags that choose where or how, in any tool: writing still needs the declared flag.
_MODIFIERS = {"--allow-enrolled", "--course-id", "--target", "--assignment-id", "--title",
              "--yes", "--report", "--output", "--folder", "--test-user", "--save-local"}

# Tool-specific flags that only shape a write the declared flag turns on (checked in
# each tool's code, #585), or that write only to local files.
NOT_A_WRITE_ON_ITS_OWN = {
    ("canvas_quiz_questions.py", "--add"): "a preview unless --apply (#1055)",
    ("blueprint_orphan_pages.py", "--apply-write"): "needed with --apply; --apply is declared",
    ("assign_to_dates.py", "--remove-whole-course-override"): "what to do; done only with --apply",
    ("canvas_sync.py", "--summary"): "the change log's line; Canvas changes only with --update",
    ("canvas_sync.py", "--discard-local"): "with a refresh: Canvas's version replaces local files; nothing is sent to Canvas",
    ("canvas_sync.py", "--pull-reference"): "reads Canvas into a separate local mirror; never changes Canvas",
    ("canvas_shell_create.py", "--draft"): "the item to create; created only with --apply",
    ("canvas_shell_create.py", "--publish"): "what to publish; published only with --apply",
    ("canvas_sync.py", "--overwrite"): "with --update: which files to send anyway",
    ("fix_group_override_recalc.py", "--dry-run"): "the one run that doesn't write: it only lists the overrides",
    ("exempt_by_date.py", "--undo"): "takes excused status back only with --apply",
    ("grader_correct.py", "--post"): "posts only after --update sent grades",
    ("grader_standing.py", "--post"): "posts only after --update sent the standing",
    ("grader_post_policy.py", "--release"): "posts grades only with --apply",
    ("sandbox_rubric_fixtures.py", "--plan"): "lists what the run would create or delete; changes nothing",
    ("course_mirror.py", "--preview"): "lists what --update would change; sends nothing",
    ("group_set_random.py", "--preview-code"): "which preview --apply must match; changes nothing alone",
    ("peer_review_assign.py", "--only-user-ids"): "which pairs to create with --apply",
    ("student_late_accommodation.py", "--remove"): "deletes overrides only with --apply",
    ("student_quiz_time_extension.py", "--extra-attempts"): "granted only with --apply",
    ("student_quiz_time_extension.py", "--confirm-multiplier"): "lets --apply send more than double time; writes nothing alone",
    ("student_quiz_time_extension.py", "--check"): "only looks; refused with --apply",
    ("sync_to_new.py", "--resume"): "reuses items in a run that writes only with --apply",
    ("question_bank_update.py", "--find"): "the text to replace; replaced only with --apply",
    ("quiz_assign_to.py", "--clear"): "the requested removal; changes only with --apply",
    ("module_item_move.py", "--remove"): "removes only with --apply",
    ("module_remove.py", "--module"): "which module; removed only with --apply",
    ("assign_to_student_cards.py", "--include-groups"): "which cards; removed only with --apply",
    ("assign_to_student_cards.py", "--include-sections"): "which cards; removed only with --apply",
    ("blueprint_section_assign.py", "--plan"): "the previewed plan's code; changes only with --apply",
    ("blueprint_section_assign.py", "--remove"): "chooses taking a quiz back; changes only with --apply",
    ("blueprint_section_hide.py", "--plan"): "the previewed plan's code; changes only with --apply",
    ("blueprint_publish.py", "--plan"): "the previewed plan's code; changes only with --apply",
    ("blueprint_publish.py", "--publish"): "chooses publishing; changes only with --apply",
    ("blueprint_publish.py", "--unpublish"): "chooses unpublishing; changes only with --apply",
    ("blueprint_copy.py", "--plan"): "the previewed plan's code; copies only with --apply",
}


def _flags_with_help(src):
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.Call) and getattr(node.func, "attr", None) == "add_argument":
            names = [a.value for a in node.args if isinstance(a, ast.Constant)
                     and isinstance(a.value, str) and a.value.startswith("--")]
            h = next((k.value for k in node.keywords if k.arg == "help"), None)
            text = str(h.value) if isinstance(h, ast.Constant) else (ast.unparse(h) if h else "")
            for n in names:
                yield n, text


@pytest.mark.parametrize("name", sorted(gg.CANVAS_WRITERS))
def test_a_flag_that_sounds_like_writing_is_declared_or_explained(name):
    src = (TOOLS / name).read_text(encoding="utf-8")
    unexplained = [f for f, text in _flags_with_help(src)
                   if _SOUNDS_LIKE_WRITING.search(text) and f not in _MODIFIERS
                   and (name, f) not in NOT_A_WRITE_ON_ITS_OWN]
    assert not unexplained, (
        f"{name}: {unexplained} sound like they change Canvas. If one writes on its own, "
        "declare it with add_write_flag and add it to grade_guardian.CANVAS_WRITERS; if "
        "not, add it to NOT_A_WRITE_ON_ITS_OWN with why.")


def test_every_explained_flag_still_exists():
    for (name, flag) in NOT_A_WRITE_ON_ITS_OWN:
        assert flag in {f for f, _ in _flags_with_help((TOOLS / name).read_text())}, (name, flag)


# --- every flag in a Canvas-writing tool is classified, whatever its help says -------

BASELINE = Path(__file__).parent / "data" / "canvas_writer_other_flags_585.txt"


def _baseline():
    return {tuple(ln.split()) for ln in BASELINE.read_text(encoding="utf-8").splitlines()
            if ln.strip() and not ln.startswith("#")}


@pytest.mark.parametrize("name", sorted(gg.CANVAS_WRITERS))
def test_a_new_flag_must_be_declared_or_recorded_as_not_a_write(name):
    """A new write flag with plain help ("Set each due date…") or none would pass a
    keyword check; this one makes every new flag a deliberate choice (#585 review)."""
    have = {f for f, _ in _flags_with_help((TOOLS / name).read_text(encoding="utf-8"))}
    new = sorted(have - {f for (n, f) in _baseline() if n == name})
    assert not new, (
        f"{name}: new flag(s) {new}. If one changes Canvas on its own, declare it with "
        "add_write_flag and add it to grade_guardian.CANVAS_WRITERS; if not, add "
        f"'{name} <flag>' to {BASELINE.name}.")


def test_the_baseline_has_no_declared_write_flag_and_no_stale_line():
    for name, flag in _baseline():
        assert name in gg.CANVAS_WRITERS, f"{name} is no longer a Canvas-writing tool"
        assert flag not in declared(name), f"{name} {flag} is declared as a write flag"
        assert flag in {f for f, _ in _flags_with_help((TOOLS / name).read_text())}, (
            f"{name} {flag} no longer exists; remove its line")


def _value_for(flag):
    return "" if flag in ("--update", "--push", "--apply") else " x"


@pytest.mark.parametrize("name,flag", sorted(
    (n, f) for n, fs in gg.CANVAS_WRITERS.items() for f in (fs or ("",))))
def test_every_flag_in_the_table_really_asks(name, flag):
    """Pins behaviour, not only membership: each listed flag (or, for a tool that writes
    on every run, the bare run) gets a permission prompt."""
    cmd = f"uv run python lib/tools/{name} --assignment-id 7 {flag}{_value_for(flag) if flag else ''}"
    assert gg.ask_reason("Bash", {"command": cmd}), cmd


def test_the_helper_only_adds_the_argument():
    import argparse
    from _write_flag import add_write_flag
    ap = argparse.ArgumentParser()
    add_write_flag(ap, "--apply", action="store_true")
    assert ap.parse_args(["--apply"]).apply is True

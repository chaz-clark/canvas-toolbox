"""A tool that changes Canvas must not start without the course check.

The course check (canvas_course_guard) refuses a write it can't check (AGENTS.md, "One course per session").
A tool that wraps its import in `try/except ImportError: guard = None` and then
runs `if guard: guard(...)` skips the check instead of refusing, so a broken or
missing check would let the write through. Writers import it directly; this
test keeps the optional form from coming back.
"""
import ast
from pathlib import Path

TOOLS = Path(__file__).resolve().parent.parent / "tools"


def _func_name(call: ast.Call) -> str:
    f = call.func
    return f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else ""


def _writes_through_guard(tree: ast.Module) -> bool:
    """True if any call to the course check (or a local wrapper around it)
    can pass "write": as `mode="write"`, a plain argument, or one branch of
    `"write" if ... else "read"`."""
    for call in ast.walk(tree):
        if not isinstance(call, ast.Call):
            continue
        name = _func_name(call).lower()
        if "guard" not in name and "enforce" not in name:
            continue
        args = [*call.args, *(k.value for k in call.keywords)]
        if any(isinstance(n, ast.Constant) and n.value == "write"
               for a in args for n in ast.walk(a)):
            return True
    return False


def _guard_import_is_optional(tree: ast.Module) -> bool:
    """True if canvas_course_guard is imported inside a try whose ImportError
    handler sets a name to None."""
    for node in ast.walk(tree):
        if not isinstance(node, ast.Try):
            continue
        imports_guard = any(
            (isinstance(n, ast.ImportFrom) and n.module == "canvas_course_guard")
            or (isinstance(n, ast.Import) and any(a.name == "canvas_course_guard" for a in n.names))
            for n in node.body
        )
        if not imports_guard:
            continue
        for h in node.handlers:
            for stmt in h.body:
                if (isinstance(stmt, (ast.Assign, ast.AnnAssign))
                        and isinstance(stmt.value, ast.Constant) and stmt.value.value is None):
                    return True
    return False


def test_canvas_writers_import_the_course_guard_unconditionally():
    offenders = []
    for path in sorted(TOOLS.glob("*.py")):
        src = path.read_text(encoding="utf-8")
        if "canvas_course_guard" not in src:
            continue
        tree = ast.parse(src)
        if _writes_through_guard(tree) and _guard_import_is_optional(tree):
            offenders.append(path.name)
    assert offenders == [], (
        "These tools change Canvas but skip the course check if it fails to "
        f"import; import it directly instead: {offenders}"
    )


def test_writers_are_found_however_they_pass_write():
    for call in ('guard_enforce(b, h, c, mode="write")',
                 'enforce(b, h, c, "write" if apply else "read")',
                 'guard.enforce(b, h, c, mode="read" if dry else "write")',
                 '_course_guard(b, h, c, mode="write" if apply else "read")'):
        assert _writes_through_guard(ast.parse(call)), call
    assert not _writes_through_guard(ast.parse('guard_enforce(b, h, c, mode="read")'))


def test_the_test_scans_the_known_writers():
    found = {p.name for p in TOOLS.glob("*.py")
             if "canvas_course_guard" in (s := p.read_text(encoding="utf-8"))
             and _writes_through_guard(ast.parse(s))}
    for name in ("grader_push.py", "canvas_sync.py", "blueprint_sync.py",
                 "fix_group_override_recalc.py", "grader_standing.py"):
        assert name in found, name


def test_the_check_finds_the_optional_form():
    optional = (
        "try:\n    from canvas_course_guard import enforce as guard_enforce\n"
        "except ImportError:\n    guard_enforce = None\n"
    )
    annotated = (
        "try:\n    import canvas_course_guard as guard\n"
        "except Exception:\n    guard: object = None\n"
    )
    direct = "from canvas_course_guard import enforce as guard_enforce\n"
    assert _guard_import_is_optional(ast.parse(optional))
    assert _guard_import_is_optional(ast.parse(annotated))
    assert not _guard_import_is_optional(ast.parse(direct))

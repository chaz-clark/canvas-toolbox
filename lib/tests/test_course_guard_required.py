"""A tool that writes to Canvas must not start without the course guard.

The guard refuses a write it can't check (AGENTS.md, "One course per session").
A tool that wraps its import in `try/except ImportError: guard = None` and then
runs `if guard: guard(...)` skips the check instead of refusing, so a broken or
missing guard would let the write through. Writers import it directly; this
test keeps the optional form from coming back.
"""
import ast
from pathlib import Path

TOOLS = Path(__file__).resolve().parent.parent / "tools"


def _writes_through_guard(src: str) -> bool:
    return 'mode="write"' in src or "mode='write'" in src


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
                if (isinstance(stmt, ast.Assign) and isinstance(stmt.value, ast.Constant)
                        and stmt.value.value is None):
                    return True
    return False


def test_canvas_writers_import_the_course_guard_unconditionally():
    offenders = []
    for path in sorted(TOOLS.glob("*.py")):
        src = path.read_text(encoding="utf-8")
        if "canvas_course_guard" not in src or not _writes_through_guard(src):
            continue
        if _guard_import_is_optional(ast.parse(src)):
            offenders.append(path.name)
    assert offenders == [], (
        "These tools write to Canvas but skip the course guard if it fails to "
        f"import; import it directly instead: {offenders}"
    )


def test_the_check_finds_the_optional_form():
    optional = (
        "try:\n    from canvas_course_guard import enforce as guard_enforce\n"
        "except ImportError:\n    guard_enforce = None\n"
    )
    direct = "from canvas_course_guard import enforce as guard_enforce\n"
    assert _guard_import_is_optional(ast.parse(optional))
    assert not _guard_import_is_optional(ast.parse(direct))

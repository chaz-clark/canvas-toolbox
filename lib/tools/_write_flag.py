"""Where a tool says "this flag changes Canvas" (#585).

A Canvas-writing tool declares each flag that makes it write with `add_write_flag`,
right where the flag is defined. grade_guardian asks the instructor before any run
with a declared flag; its table (CANVAS_WRITERS) is checked against these
declarations by test_tools_declare_write_flags_585.py, so the decision lives next to
the code that writes and the guardian can't fall behind it. `add_update_flag`
(`--update`/`--push`) counts as a declaration too.

Declare the flag that turns writing on (`--apply`, `--update`, `--rebuild`), not the
flags that only shape a write once it's on.
"""


def add_write_flag(parser, *names, **kwargs):
    """`parser.add_argument(*names, **kwargs)`, marked as a flag that changes Canvas."""
    return parser.add_argument(*names, **kwargs)

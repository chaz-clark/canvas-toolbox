"""Ask for a typed answer, only when someone is there to type it (#1052).

A program or an AI tool that starts a tool can leave its input open with nobody at it, so
a bare input() waits forever. Then the answer is an empty one, which every caller treats
as no. A piped "yes" isn't a person either, so it isn't read (#241).
"""
import sys

NOBODY = ("No one is at a keyboard to answer that, so it counts as no. "
          "Ask the instructor, in plain words, before going on.")


def someone_there() -> bool:
    return bool(sys.stdin) and sys.stdin.isatty()


def typed_answer(prompt: str) -> str:
    if not someone_there():
        print(f"{prompt}\n{NOBODY}", file=sys.stderr)
        return ""
    try:
        return input(prompt)
    except EOFError:
        return ""

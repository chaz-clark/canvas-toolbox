"""Point out stale lines in the course's own section of AGENTS.md after an update (#879).

The toolkit's rules sit above that section and every update refreshes them; the section below
is the instructor's, and nothing refreshes it. This only says what looks stale. The AI asks
the instructor before changing any of it.
"""
from __future__ import annotations

import re
from pathlib import Path

ISSUES = "https://api.github.com/repos/chaz-clark/canvas-toolbox/issues/"
_LOOK_UP = 10  # issues, at most
_ALIKE = 0.6  # of a paragraph's word triples that the toolkit's rules hold too
_SHORT = 12  # words: a shorter paragraph is too little to call a copy
# Words the toolkit used before, and what it says now. Only those with no other everyday
# meaning in a course's notes: the glossary's Avoid lists also hold words like "step".
_OLD_WORDS = (
    (re.compile(r"\bzone[ -]?1\b", re.I), '"Zone 1" (now "AI-readable")'),
    (re.compile(r"\bzone[ -]?2\b", re.I), '"Zone 2" (now "local only")'),
    (re.compile(r"\bcourse repo\b", re.I), '"course repo" (now "course folder")'),
    (re.compile(r"(?<!git )(?<!-)\bpush(?:ed|es|ing)?\b(?=[^.\n]{0,40}\bCanvas\b)", re.I),
     '"push" to Canvas (now "update Canvas")'),
)
_TOOLKIT_ISSUE = re.compile(r"canvas-toolbox(?:/issues/|\s*(?:issue\s*)?#)(\d+)|toolkit(?:'s)?\s+(?:issue\s*)?#(\d+)", re.I)


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9_]+", text.lower())


def _triples(words: list[str]) -> set[tuple[str, ...]]:
    return {tuple(words[i:i + 3]) for i in range(len(words) - 2)}


def _closed(number: str, client=None) -> bool:
    """Whether a toolkit issue is closed. One that can't be looked up isn't called closed."""
    import requests
    try:
        r = (client or requests).get(ISSUES + number, timeout=4)
        got = r.json() if r.status_code == 200 else {}
    except (requests.RequestException, ValueError):
        return False
    return got.get("state") == "closed" and "pull_request" not in got


def stale(own: str, rules: str, closed=_closed) -> list[str]:
    """What looks stale in the course's own section, one plain line each."""
    out = []
    theirs = _triples(_words(rules))
    text = re.sub(r"<!--.*?-->", "", own, flags=re.S)
    for para in re.split(r"\n\s*\n|\n(?=\s*[-*] )", text):
        mine = _triples(_words(para))
        if len(_words(para)) >= _SHORT and len(mine & theirs) >= _ALIKE * len(mine):
            out.append(f'Repeats a rule the toolkit already gives: "{" ".join(para.split())[:80]}…"')
    out += [f"Old word: {says}" for word, says in _OLD_WORDS if word.search(text)]
    if "--approve" in text:
        out.append('Advice to use "--approve", which hasn\'t been needed for a long time')
    numbers = list(dict.fromkeys(a or b for a, b in _TOOLKIT_ISSUE.findall(text)))
    out += [f"Names toolkit issue #{n}, which is closed" for n in numbers[:_LOOK_UP] if closed(n)]
    return out


def note(course_root: Path) -> str:
    """What to print after an update; "" when nothing looks stale."""
    from merge_cleanup import COURSE_MARKER
    from course_agents_md import _split
    try:
        text = (Path(course_root) / "AGENTS.md").read_text(encoding="utf-8")
    except (OSError, ValueError):
        return ""
    if COURSE_MARKER not in text:
        return ""
    rules, own = _split(text)
    if not (found := stale(own, rules)):
        return ""
    return ("the course's own section of AGENTS.md has lines that look out of date:\n"
            + "\n".join(f"  - {line}" for line in found)
            + "\n  ↳ AGENT: change nothing yet. Once what they asked for is done, tell the instructor in "
              "plain words and ask whether to tidy that section. Show what would go, and keep anything "
              "that's theirs.")

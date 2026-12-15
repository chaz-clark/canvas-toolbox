"""The board card that marks an assignment's rubric out of date (#871).

When an assignment's rubric is out of date, `rubric_grading_off.py` turns
grading-from-rubric off so grading can go on, and adds a card to the course's
improvement board (`IMPROVEMENTS.md`, the `improve` skill) to update the rubric
after grading. The card is the one record: `rubric_coverage_audit.py` lists an
assignment as missing a rubric while its rubric doesn't grade and an open card
names it. A rubric that doesn't grade by design (a peer-review rubric) has no card,
so it stays in its own bucket.

A card names its assignment with `rubric out of date: assignment <id>`; a card in
the Done column no longer counts.
"""
from __future__ import annotations

import re
from pathlib import Path

BOARD = "IMPROVEMENTS.md"
_CARD_ID = re.compile(r"\[C-(\d+)\]")
_ID_AND_MARK = re.compile(r"\[(C-\d+)\].*?rubric out of date: assignment (\d+)\b")


def _sections(text: str):
    """(heading, lines) for each `## ` section, in order; the lines before the first
    heading come under heading ''."""
    out: list[tuple[str, list[str]]] = []
    head, lines = "", list[str]()
    for line in text.splitlines():
        if line.startswith("## "):
            out.append((head, lines))
            head, lines = line, []
        else:
            lines.append(line)
    out.append((head, lines))
    return out


def open_cards(board: Path) -> dict[int, str]:
    """{assignment id: card id} for each open card marking a rubric out of date.
    A missing or unreadable board means none."""
    text = _read(board)
    if text is None:
        return {}
    found: dict[int, str] = {}
    for head, lines in _sections(text):
        if "Done" in head:
            continue
        for line in lines:
            m = _ID_AND_MARK.search(line)
            if m:
                found.setdefault(int(m.group(2)), m.group(1))
    return found


def _read(board: Path) -> str | None:
    """The board's text with its own line endings, or None when it can't be read."""
    try:
        with open(board, encoding="utf-8", newline="") as f:
            return f.read()
    except (OSError, UnicodeDecodeError):
        return None


def board_ready(board: Path) -> bool:
    """Whether the board exists and has a Backlog column, so a card can be added."""
    text = _read(board)
    return text is not None and any(ln.startswith("## ") and "Backlog" in ln
                                    for ln in text.splitlines())


def add_card(board: Path, assignment_id: int, title: str, today: str) -> str | None:
    """Add a Backlog card to update the assignment's rubric, unless an open card
    already names it. Returns the card id (the existing one, or the new one), or None
    when the board doesn't exist or has no Backlog column, so nothing was added."""
    have = open_cards(board).get(int(assignment_id))
    if have:
        return have
    text = _read(board)
    if text is None:
        return None
    eol = "\r\n" if "\r\n" in text else "\n"
    lines = text.splitlines()
    start = next((i for i, ln in enumerate(lines)
                  if ln.startswith("## ") and "Backlog" in ln), None)
    if start is None:
        return None
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")),
               len(lines))
    while end > start + 1 and not lines[end - 1].strip():
        end -= 1
    nums = [int(n) for n in _CARD_ID.findall(text)]
    card = f"C-{(max(nums) + 1 if nums else 1):03d}"
    safe = " ".join(title.split()).replace("**", "")
    lines.insert(end, f"- **[{card}] Update the rubric on \"{safe}\" to match what it's graded "
                      f"on, then turn grading from it back on** — src: session {today} · size S "
                      f"· risk low · rubric out of date: assignment {int(assignment_id)}")
    with open(board, "w", encoding="utf-8", newline="") as f:
        f.write(eol.join(lines) + (eol if text.endswith("\n") else ""))
    return card

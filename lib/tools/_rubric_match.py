"""Matching a course's RUBRIC.md to the assignment's Canvas rubric, by criterion name.

Two checks share the name rule here:
- `rubric_md_mismatches`: criteria whose points differ (2.19.3, before sending grades).
- `rubric_grading_gaps` (#665): on an assignment that grades from its Canvas rubric,
  every criterion must be in RUBRIC.md with its ratings, and every RUBRIC.md
  criterion must be in Canvas, so the graders can pick a rating per criterion
  (#583). Run when submissions are downloaded and again before sending.

Standard library only.
"""
from __future__ import annotations

import re
from pathlib import Path

_POINTS_COL = ("points", "pts")
_UNESCAPED_PIPE = re.compile(r"(?<!\\)\|")
_CRITERION_COL = ("criterion", "criteria")


def _md_cells(line: str) -> list[str]:
    """A markdown table row's cells, splitting only on unescaped pipes."""
    return [c.strip() for c in _UNESCAPED_PIPE.split(line.strip().strip("|"))]


def _criterion_key(text) -> str:
    r"""A criterion name compared the way grader_rubric_fetch writes it: one line,
    single spaces, `\|` read as `|`, and an empty name as '—'."""
    flat = " ".join(str(text or "").replace("\\|", "|").split()).strip("* ").lower()
    return flat or "—"


def _criteria_rows(lines: list[str], need_points: bool):
    """(name, key, points cell or None) for each row of RUBRIC.md's criteria table:
    the first table whose header has a Criterion column (and a Points column when
    need_points). None when there is no such table."""
    for i, ln in enumerate(lines):
        cells = [c.lower() for c in _md_cells(ln)] if "|" in ln else []
        if not any(c in _CRITERION_COL for c in cells):
            continue
        has_points = any(c in _POINTS_COL for c in cells)
        if need_points and not has_points:
            continue
        ci = next(k for k, c in enumerate(cells) if c in _CRITERION_COL)
        pi = next((k for k, c in enumerate(cells) if c in _POINTS_COL), None)
        rows = []
        for row_ln in lines[i + 1:]:
            if "|" not in row_ln:
                break
            row = _md_cells(row_ln)
            if len(row) <= max(ci, pi or 0) or set(row[ci]) <= set("-: "):
                continue
            key = _criterion_key(row[ci])
            if key in ("total", "totals"):
                continue
            rows.append((row[ci].strip("* "), key, row[pi] if pi is not None else None))
        return rows
    return None


def rubric_md_mismatches(rubric_md: Path, canvas_rubric: list[dict]) -> list[str]:
    """Criteria whose points in RUBRIC.md differ from the Canvas rubric (by name).
    Only a RUBRIC.md whose criteria table has a Points column is compared; one
    without points takes them from Canvas. A RUBRIC.md that shares no criterion
    with the Canvas rubric is a different rubric (another output of the same task)
    and isn't compared."""
    if not canvas_rubric or not rubric_md.is_file():
        return []
    rows = _criteria_rows(rubric_md.read_text(encoding="utf-8").splitlines(), need_points=True)
    if rows is None:
        return []
    canvas = {_criterion_key(c["description"]): c["points"] for c in canvas_rubric}
    if not any(key in canvas for _, key, _ in rows):
        return []
    out = []
    for name, key, pts in rows:
        want = canvas.get(key)
        if want is None:
            out.append(f"{name!r} isn't a criterion of the Canvas rubric")
            continue
        m = re.search(r"-?\d+(?:\.\d+)?", pts)
        if not m:
            out.append(f"{name!r} has points {pts!r} in RUBRIC.md, not a number")
        elif float(m.group(0)) != float(want):
            out.append(f"{name!r} is {m.group(0)} in RUBRIC.md but {float(want):g} in Canvas")
    return out


_HEADING = re.compile(r"^#{2,6}\s+(.*?)\s*$")
_HEADING_NUMBER = re.compile(r"^\d+[.)]\s+")
_HEADING_POINTS = re.compile(r"\s*\([^()]*\bpoints?\)\s*$", re.IGNORECASE)


def _rated_criteria(lines: list[str]) -> set[str]:
    """Keys of the criteria that have a ratings table in RUBRIC.md: a heading naming
    the criterion (as grader_rubric_fetch writes it, `## 2. Name (5 points)`)
    followed, before the next heading, by a table with Rating and Points columns
    and at least one row with a number for its points."""
    rated: set[str] = set()
    current = None
    points_at = None          # the ratings table's Points column, once its header is seen
    for ln in lines:
        m = _HEADING.match(ln)
        if m:
            name = _HEADING_POINTS.sub("", _HEADING_NUMBER.sub("", m.group(1)))
            current, points_at = _criterion_key(name), None
            continue
        if current is None or "|" not in ln:
            continue
        cells = [c.lower() for c in _md_cells(ln)]
        if points_at is None:
            if "rating" in cells or "ratings" in cells:
                points_at = next((k for k, c in enumerate(cells) if c in _POINTS_COL), -1)
            continue
        # A rating is a row with a number in the Points column (a row of dashes, or a
        # stray line, isn't). A ratings table with no Points column can't be scored.
        if 0 <= points_at < len(cells) and re.fullmatch(r"-?\d+(?:\.\d+)?", cells[points_at]):
            rated.add(current)
    return rated


def rubric_grading_gaps(rubric_md: Path, canvas_rubric: list[dict]) -> list[str]:
    """Why RUBRIC.md can't be graded per criterion against the Canvas rubric (#665):
    a Canvas criterion missing from RUBRIC.md, a RUBRIC.md criterion missing from
    Canvas, or a criterion with no ratings. Empty when it can, when there is no
    Canvas rubric, or when RUBRIC.md doesn't exist yet (the caller says so). As in
    rubric_md_mismatches, a RUBRIC.md that shares no criterion with the Canvas rubric
    is another output's rubric (a multi-output task) and isn't compared. A Canvas
    criterion named Total is left out, as total rows are in RUBRIC.md."""
    if not canvas_rubric or not rubric_md.is_file():
        return []
    lines = rubric_md.read_text(encoding="utf-8").splitlines()
    rows = _criteria_rows(lines, need_points=False)
    if rows is None:
        return ["RUBRIC.md has no criteria table (a table with a Criterion column)"]
    canvas = {_criterion_key(c.get("description")): c.get("description") for c in canvas_rubric}
    canvas = {k: v for k, v in canvas.items() if k not in ("total", "totals")}
    mine = {key: name.replace("\\|", "|") for name, key, _ in rows}
    if not any(k in canvas for k in mine):
        return []
    out = [f"{canvas[k]!r} is in the Canvas rubric but not in RUBRIC.md"
           for k in canvas if k not in mine]
    out += [f"{mine[k]!r} is in RUBRIC.md but isn't a criterion of the Canvas rubric"
            for k in mine if k not in canvas]
    rated = _rated_criteria(lines)
    out += [f"{mine[k]!r} has no ratings in RUBRIC.md" for k in mine
            if k in canvas and k not in rated]
    return out


# What the instructor is told when rubric_grading_gaps finds something (both tools).
RUBRIC_GAPS_HEAD = ("\n⛔ This assignment grades from its rubric in Canvas, and RUBRIC.md "
                    "doesn't match it, so each criterion can't get a rating. {done}:")
RUBRIC_GAPS_FIX = ("   Bring the rubric in from Canvas again (move the old RUBRIC.md aside first, "
                   "then copy back any notes you want to keep), or fix the rubric in Canvas. "
                   "Then run this again. (Tool: grader_rubric_fetch.py.)")

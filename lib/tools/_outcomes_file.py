"""Read a course's OUTCOMES.md: its institution's outcomes and the links to them (#801).

The file lives at the course root, never in the toolkit (institutional facts stay out
of committed toolkit files). The instructor can edit it; the AI fills it from text they
paste and from links they confirm in a planning interview. Two markdown tables, under
two headings:

    ## Institutional outcomes
    | Label | Outcome |              Label: I1, I2, … (unique)
    ## Links
    | Course outcome | Institutional outcomes | Status |
                                     course outcome by its title (or its text, for a
                                     syllabus outcome); labels comma-separated;
                                     status: suggested or confirmed

Only confirmed links count. A `|` inside a cell is written `\\|`. Anything malformed
stops with OutcomesFileError, a plain message naming the file and the row, so the
audit never reports on a file it misread. The template is
skills/audit/OUTCOMES.template.md.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

FILE_NAME = "OUTCOMES.md"
STATUSES = ("suggested", "confirmed")
_LABEL = re.compile(r"^I\d+$")
_OUTCOMES_HEAD = ("label", "outcome")
_LINKS_HEAD = ("course outcome", "institutional outcomes", "status")


class OutcomesFileError(ValueError):
    """OUTCOMES.md can't be read as written; the message says where."""


@dataclass(frozen=True)
class Link:
    course_outcome: str
    labels: tuple[str, ...]
    status: str


@dataclass(frozen=True)
class Outcomes:
    institutional: dict[str, str]
    links: tuple[Link, ...]

    def confirmed(self) -> list[Link]:
        return [lk for lk in self.links if lk.status == "confirmed"]


def _cells(line: str) -> list[str]:
    body = line.strip()
    body = body[1:] if body.startswith("|") else body
    body = body[:-1] if body.endswith("|") and not body.endswith("\\|") else body
    return [c.replace("\\|", "|").strip() for c in re.split(r"(?<!\\)\|", body)]


def _table(text: str, heading: str, head: tuple[str, ...]) -> list[list[str]]:
    """The rows of the table under `## <heading>`, header and separator checked."""
    m = re.search(rf"^##\s+{re.escape(heading)}\s*$", text, re.M | re.I)
    if not m:
        raise OutcomesFileError(f'{FILE_NAME} has no "## {heading}" heading, so I stopped. '
                                f"Add it, with its table under it (see the template).")
    section = re.split(r"^##\s", text[m.end():], maxsplit=1, flags=re.M)[0]
    lines = [ln for ln in section.splitlines() if ln.strip().startswith("|")]
    want = " | ".join(h.capitalize() for h in head)
    if len(lines) < 2 or tuple(c.lower() for c in _cells(lines[0])) != head:
        raise OutcomesFileError(f'{FILE_NAME}: the table under "## {heading}" needs the '
                                f"columns | {want} |, so I stopped.")
    return [_cells(ln) for ln in lines[2:]]


def parse(text: str) -> Outcomes:
    institutional: dict[str, str] = {}
    for row in _table(text, "Institutional outcomes", _OUTCOMES_HEAD):
        label, outcome = (row + ["", ""])[:2]
        if not _LABEL.match(label):
            raise OutcomesFileError(f'{FILE_NAME}: "{label}" isn\'t a label like I1 or I2, '
                                    "so I stopped. Each institutional outcome needs one.")
        if label in institutional:
            raise OutcomesFileError(f"{FILE_NAME}: the label {label} is used twice, so I "
                                    "stopped. Give each institutional outcome its own.")
        if not outcome:
            raise OutcomesFileError(f"{FILE_NAME}: institutional outcome {label} has no text, "
                                    "so I stopped.")
        institutional[label] = outcome

    links: list[Link] = []
    seen: set[str] = set()
    for row in _table(text, "Links", _LINKS_HEAD):
        if len(row) != 3:
            raise OutcomesFileError(f'{FILE_NAME}: the link row "{row[0]}" needs three '
                                    "columns (course outcome, institutional outcomes, "
                                    "status), so I stopped.")
        course_outcome, labels_cell, status = row
        if not course_outcome:
            raise OutcomesFileError(f"{FILE_NAME}: a link row has no course outcome, so I "
                                    "stopped.")
        if course_outcome.lower() in seen:
            raise OutcomesFileError(f'{FILE_NAME}: "{course_outcome}" is listed twice under '
                                    "Links, so I stopped. Put all its labels on one row.")
        seen.add(course_outcome.lower())
        labels = tuple(lb.strip() for lb in labels_cell.split(",") if lb.strip())
        if not labels:
            raise OutcomesFileError(f'{FILE_NAME}: "{course_outcome}" links to no institutional '
                                    "outcome, so I stopped. Name at least one label, or "
                                    "delete the row.")
        for lb in labels:
            if lb not in institutional:
                raise OutcomesFileError(f'{FILE_NAME}: "{course_outcome}" links to {lb}, which '
                                        "isn't in the institutional outcomes table, so I stopped.")
        if status.lower() not in STATUSES:
            raise OutcomesFileError(f'{FILE_NAME}: "{course_outcome}" has status "{status}"; it '
                                    "must be suggested or confirmed, so I stopped.")
        links.append(Link(course_outcome, labels, status.lower()))
    return Outcomes(institutional, tuple(links))


def load(course_root: Path) -> Outcomes | None:
    """The course's outcomes file, or None when it has none."""
    path = Path(course_root) / FILE_NAME
    if not path.exists():
        return None
    return parse(path.read_text(encoding="utf-8"))

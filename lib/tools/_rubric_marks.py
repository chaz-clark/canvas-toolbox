"""Rubric marks: the rating picked for each criterion, per student (#666, part of #583).

On an assignment that grades from its Canvas rubric, each grading pass picks one
rating per criterion of RUBRIC.md for every student, and the grade is the sum of
the marks. The files, all keyed by de-identification code (no names, AI-readable):

  feedback/_pass<N>/_marks.csv   one per grading pass   key,criterion,rating,points
  feedback/_marks.csv            combined (consensus)   key,criterion,rating,points,passes,flagged

`criterion` and `rating` are the names in RUBRIC.md; `points` is the rating's points
(on a criterion whose points are a range, any points within the rating's range).
grader_consensus combines the passes per criterion: the rating most passes chose,
else the middle one by points (the lower middle one for an even count). A criterion
where the passes were more than one rating apart is flagged. The instructor changes
a mark in feedback/_marks.csv during review; the grade sent is the marks' sum.

Standard library only.
"""
from __future__ import annotations

import csv
from collections import Counter
from pathlib import Path

from _rubric_match import _criterion_key, rubric_ratings

MARKS_FILE = "_marks.csv"
PASS_COLUMNS = ["key", "criterion", "rating", "points"]
COMBINED_COLUMNS = ["key", "criterion", "rating", "points", "passes", "flagged"]


def pts(value: float) -> str:
    """4.0 → '4', 2.5 → '2.5'."""
    return f"{value:g}"


def _rating_key(text) -> str:
    return " ".join(str(text or "").split()).lower()


def _fits(rubric_crit: dict, rating: str, points: float) -> bool:
    """The rating is one of the criterion's, and the points are its points, or on a
    range criterion within its range (down to just above the next rating's)."""
    ratings = rubric_crit["ratings"]
    names = [_rating_key(r[0]) for r in ratings]
    if _rating_key(rating) not in names:
        return False
    i = names.index(_rating_key(rating))
    top = ratings[i][1]
    if not rubric_crit.get("range"):
        return points == top
    below = ratings[i + 1][1] if i + 1 < len(ratings) else None
    return points <= top and (points >= 0 if below is None else points > below)


def read_marks(path: Path, rubric: dict) -> tuple[dict, list[str]]:
    """Marks from one marks file, checked against RUBRIC.md's criteria and ratings.
    Returns ({key: {criterion key: (rating, points)}}, problems). A problem is a
    criterion or rating RUBRIC.md doesn't have, points that aren't the rating's, a
    criterion marked twice for one student, or a student missing a criterion."""
    marks: dict[str, dict] = {}
    problems: list[str] = []
    where = f"{path.parent.name}/{path.name}"
    with path.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        missing_cols = [c for c in PASS_COLUMNS if c not in (reader.fieldnames or [])]
        if missing_cols:
            return {}, [f"{where} has no {', '.join(missing_cols)} column"]
        for n, row in enumerate(reader, 2):
            key = (row.get("key") or "").strip()
            crit = _criterion_key(row.get("criterion"))
            rating = " ".join((row.get("rating") or "").split())
            if not key:
                continue
            if crit not in rubric:
                problems.append(f"{where} line {n}: {row.get('criterion')!r} isn't a criterion "
                                "of RUBRIC.md")
                continue
            try:
                points = float((row.get("points") or "").strip())
            except ValueError:
                problems.append(f"{where} line {n}: points {row.get('points')!r} isn't a number")
                continue
            if not _fits(rubric[crit], rating, points):
                problems.append(f"{where} line {n}: {rating!r} worth {pts(points)} isn't a rating "
                                f"of {rubric[crit]['name']!r} in RUBRIC.md")
                continue
            if crit in marks.setdefault(key, {}):
                problems.append(f"{where} line {n}: {key} has {rubric[crit]['name']!r} twice")
                continue
            exact = next(r[0] for r in rubric[crit]["ratings"]
                         if _rating_key(r[0]) == _rating_key(rating))
            marks[key][crit] = (exact, points)
    for key, got in sorted(marks.items()):
        lacking = [rubric[c]["name"] for c in rubric if c not in got]
        if lacking:
            problems.append(f"{where}: {key} has no mark for {', '.join(map(repr, lacking))}")
    return marks, problems


def combine(per_pass: dict[int, dict], rubric: dict) -> list[dict]:
    """Combine the passes' marks for every student all passes marked, criterion by
    criterion: the rating most passes chose (same rating and points), else the
    middle one by points (lower middle for an even count). Flagged when the
    passes were more than one rating apart. Rows in COMBINED_COLUMNS order."""
    order = sorted(per_pass)
    keys = sorted(set.intersection(*(set(per_pass[p]) for p in order))) if order else []
    rows = []
    for key in keys:
        for crit, info in rubric.items():
            picks = [per_pass[p][key][crit] for p in order]
            choice, n = Counter(picks).most_common(1)[0]
            if n < 2:
                choice = sorted(picks, key=lambda r: r[1])[(len(picks) - 1) // 2]
            names = [_rating_key(r[0]) for r in info["ratings"]]
            spots = [names.index(_rating_key(r)) for r, _ in picks]
            rows.append({"key": key, "criterion": info["name"], "rating": choice[0],
                         "points": pts(choice[1]),
                         "passes": " / ".join(f"{r} ({pts(p)})" for r, p in picks),
                         "flagged": "yes" if max(spots) - min(spots) > 1 else ""})
    return rows


def write_marks(path: Path, rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COMBINED_COLUMNS)
        w.writeheader()
        w.writerows(rows)


def totals(rows: list[dict]) -> dict[str, float]:
    out: dict[str, float] = {}
    for r in rows:
        out[r["key"]] = out.get(r["key"], 0.0) + float(r["points"])
    return out


def review_lines(rows: list[dict]) -> list[str]:
    """One line per criterion for All comments (_all_comments.md), under the student's heading."""
    out = []
    for r in rows:
        line = f"- {r['criterion']}: {r['rating']} ({r['points']})"
        if r.get("flagged"):
            line += f"  ⚑ the grading passes were more than one rating apart: {r['passes']}"
        out.append(line)
    return out


def marks_required(rubric_md: Path, assignment: dict) -> bool:
    """Marks are needed when the assignment grades from its Canvas rubric and
    RUBRIC.md is that rubric (shares a criterion with it; one that shares none is
    another output's, as in the rubric checks)."""
    if not assignment.get("use_rubric_for_grading"):
        return False
    canvas = {_criterion_key(c.get("description")) for c in assignment.get("rubric") or []}
    return bool(canvas & set(rubric_ratings(rubric_md)))


def marks_for_sending(plan: list[tuple], explicit_grade: set[str], marks_path: Path,
                      rubric: dict, held=lambda grade: False
                      ) -> tuple[list[tuple], list[str], list[str]]:
    """Before sending on an assignment that grades from its rubric: each grade sent
    is the sum of that student's marks in feedback/_marks.csv. Returns (plan with
    those grades, problems that stop the run, notes). Plan entries are
    (key, uid, grade, comment, ok); only ok entries are checked.
    Problems carry a stable reason word: rubric_marks_missing (no marks for the
    student, or none at all) or rubric_marks_differ (a grade typed in the review
    sheet that isn't the marks' sum). A grade from consensus that differs (a mark
    changed in review) follows the marks, with a note. A placeholder grade such as
    "(held)" (`held(grade)` is true) is left as it is, so it's still held."""
    marks: dict = {}
    problems: list[str] = []
    if marks_path.is_file():
        marks, read_problems = read_marks(marks_path, rubric)
        problems += [f"[rubric_marks_invalid] {p}" for p in read_problems]
    out, notes = [], []
    for key, uid, grade, comment, ok in plan:
        if not ok or held(grade):
            out.append((key, uid, grade, comment, ok))
            continue
        if key not in marks:
            problems.append(f"[rubric_marks_missing] {key}: no rubric marks for this student "
                            f"in feedback/{MARKS_FILE}")
            out.append((key, uid, grade, comment, ok))
            continue
        total = pts(sum(p for _, p in marks[key].values()))
        try:
            same = float(grade) == float(total)
        except ValueError:
            same = False
        if not same and key in explicit_grade:
            problems.append(f"[rubric_marks_differ] {key}: the grade in the review sheet is "
                            f"{grade}, but the marks add up to {total}")
        elif not same:
            notes.append(f"{key}: sends {total}, the sum of its marks (not {grade or '—'}, "
                         "the total before a mark was changed)")
            grade = total
        out.append((key, uid, grade, comment, ok))
    return out, problems, notes


def canvas_marks(marks: dict, canvas_rubric: list[dict]) -> tuple[dict, list[str]]:
    """The rubric marks as Canvas takes them with the grade (#667): for each student,
    the form fields `rubric_assessment[<criterion id>][points]` and, except on a
    criterion whose points are a range, `[rating_id]` (a range criterion's points
    can fall anywhere in a rating's range, and Canvas picks the rating from them).
    Marks only: no per-criterion comments. Matched to the Canvas rubric by criterion
    and rating name, as RUBRIC.md was written from it.
    `marks` is read_marks' {key: {criterion key: (rating, points)}}; `canvas_rubric`
    the assignment's criteria, each {"id", "description", "criterion_use_range",
    "ratings": [{"id", "description", "points"}]}.
    Returns ({key: {"fields": {...}, "shown": "Clarity: Clear (4); ..."}}, problems);
    a problem carries the reason word rubric_marks_unmatched."""
    by_key = {_criterion_key(c.get("description")): c for c in canvas_rubric}
    out: dict[str, dict] = {}
    problems: list[str] = []
    for key, got in sorted(marks.items()):
        fields: dict[str, str] = {}
        shown: list[str] = []
        for crit, (rating, points) in got.items():
            c = by_key.get(crit)
            if c is None or not c.get("id"):
                problems.append(f"[rubric_marks_unmatched] {key}: {crit!r} isn't a criterion "
                                "of the Canvas rubric")
                continue
            name = c.get("description") or crit
            field = f"rubric_assessment[{c['id']}]"
            fields[f"{field}[points]"] = pts(points)
            if not c.get("criterion_use_range"):
                r = next((r for r in c.get("ratings") or []
                          if _rating_key(r.get("description")) == _rating_key(rating)
                          and r.get("id")), None)
                if r is None:
                    problems.append(f"[rubric_marks_unmatched] {key}: {name!r} has no rating "
                                    f"{rating!r} in the Canvas rubric")
                    continue
                if r.get("points") is None or float(r["points"]) != points:
                    problems.append(f"[rubric_marks_unmatched] {key}: {name!r} rating {rating!r} "
                                    f"is worth {pts(float(r.get('points') or 0))} in Canvas, "
                                    f"not {pts(points)}")
                    continue
                fields[f"{field}[rating_id]"] = str(r["id"])
            shown.append(f"{name}: {rating} ({pts(points)})")
        out[key] = {"fields": fields, "shown": "; ".join(shown)}
    return out, problems


def marks_landed(sent: dict, assessment: dict | None, canvas_rubric: list[dict]) -> list[str]:
    """What didn't land, comparing the fields sent (canvas_marks' "fields") with the
    submission's `rubric_assessment` read back from Canvas ({criterion id: {"points",
    "rating_id"}}), named by criterion and rating as the instructor knows them.
    Empty when every criterion holds the points (and rating) sent."""
    assessment = assessment or {}
    crits = {str(c.get("id")): c for c in canvas_rubric}
    wanted: dict[str, dict] = {}
    for field, value in sent.items():
        crit_id, part = field[len("rubric_assessment["):-1].split("][")
        wanted.setdefault(crit_id, {})[part] = value

    def shown(crit: dict, mark: dict) -> str:
        if mark.get("points") in (None, ""):
            return "nothing"
        rating = next((r.get("description") for r in crit.get("ratings") or []
                       if str(r.get("id")) == str(mark.get("rating_id") or "")), None)
        p = pts(float(mark["points"]))
        return f"{rating} ({p})" if rating else f"{p} points"

    off: list[str] = []
    for crit_id, want in wanted.items():
        have = assessment.get(crit_id) or {}
        try:
            same = (have.get("points") is not None
                    and float(have["points"]) == float(want["points"]))
        except (TypeError, ValueError):
            same = False
        if "rating_id" in want:
            same = same and str(have.get("rating_id") or "") == str(want["rating_id"])
        if not same:
            crit = crits.get(crit_id, {})
            off.append(f"{crit.get('description') or crit_id} is {shown(crit, have)}, "
                       f"not {shown(crit, want)}")
    return off


def _range_rating(crit: dict, points: float) -> dict | None:
    """The rating a range criterion's points fall in: at or below its points, above
    the next rating's."""
    ratings = sorted(crit.get("ratings") or [], key=lambda r: float(r.get("points") or 0),
                     reverse=True)
    for i, r in enumerate(ratings):
        below = float(ratings[i + 1].get("points") or 0) if i + 1 < len(ratings) else None
        if points <= float(r.get("points") or 0) and (below is None or points > below):
            return r
    return None


def correction_marks(cells: dict[str, str], assessment: dict | None,
                     canvas_rubric: list[dict]) -> tuple[dict, list[str]]:
    """One student's marks for a grade correction (#668), for every criterion of the
    Canvas rubric: the CSV's cell where one is given, else the mark Canvas holds now.
    `cells` is {criterion key: cell} (blank cells left out); a cell is a rating name,
    or points: on a range criterion any points up to the criterion's, elsewhere a
    rating's points. `assessment` is the submission's rubric_assessment.
    Returns ({criterion key: (rating, points)}, problems), ready for canvas_marks."""
    assessment = assessment or {}
    marks: dict[str, tuple[str | None, float]] = {}
    problems: list[str] = []
    for c in canvas_rubric:
        key = _criterion_key(c.get("description"))
        name = c.get("description") or key
        ratings = c.get("ratings") or []
        cell = " ".join(str(cells.get(key) or "").split())
        if not cell:
            have = assessment.get(str(c.get("id"))) or {}
            if have.get("points") in (None, ""):
                problems.append(f"{name!r} has no mark in Canvas yet, so the CSV needs one")
                continue
            p = float(have["points"])
            r = next((r for r in ratings if str(r.get("id")) == str(have.get("rating_id") or "")),
                     None)
            if r is None and c.get("criterion_use_range"):
                r = _range_rating(c, p)
            elif r is None:  # points typed without a rating, or a rating since changed
                hits = [r for r in ratings if float(r.get("points") or 0) == p]
                r = hits[0] if len(hits) == 1 else None
            if r is None:
                problems.append(f"{name!r} holds {pts(p)} points in Canvas, which isn't one of "
                                "its ratings, so the CSV needs a mark for it")
                continue
            marks[key] = (r.get("description"), p)
            continue
        r = next((r for r in ratings if _rating_key(r.get("description")) == _rating_key(cell)),
                 None)
        if r is not None:
            marks[key] = (r.get("description"), float(r.get("points") or 0))
            continue
        try:
            p = float(cell)
        except ValueError:
            problems.append(f"{name!r} has no rating {cell!r} in the Canvas rubric")
            continue
        if c.get("criterion_use_range"):
            r = _range_rating(c, p) if 0 <= p <= float(c.get("points") or 0) else None
        else:
            hits = [r for r in ratings if float(r.get("points") or 0) == p]
            r = hits[0] if len(hits) == 1 else None
        if r is None:
            problems.append(f"{name!r} has no rating worth {pts(p)} in the Canvas rubric")
            continue
        marks[key] = (r.get("description"), p)
    return marks, problems


def marks_shown(marks: dict, canvas_rubric: list[dict]) -> str:
    """'Clarity: Clear (4); Evidence: Thin (2)', in the rubric's order."""
    names = {_criterion_key(c.get("description")): c.get("description") for c in canvas_rubric}
    return "; ".join(f"{names.get(k, k)}: {r} ({pts(p)})" for k, (r, p) in marks.items())

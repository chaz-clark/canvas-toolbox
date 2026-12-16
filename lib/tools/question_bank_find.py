#!/usr/bin/env python3
"""Find text in a course's Classic question banks and quizzes, and save the banks (#888).

A question in a Classic question bank isn't in the course folder, so a broken link in
one can't be found by searching it. This reads every question bank in the course and
every Classic Quiz's own questions, and for each search term shows:

  - each bank question that holds it, with a link to the bank in Canvas and the
    quizzes that draw questions from that bank (a fix in the bank reaches them);
  - each quiz's own question that holds it (its own copy: a fix in a bank doesn't
    change it).

--save also writes each bank to the course folder, one file per question:
  canvas-copy/question_banks/<bank>-<id>/<question id>.json (and _bank.json)
so the questions can be searched there too. A refresh from Canvas leaves them; run
--save again to bring them up to date.

Read-only: Canvas has no API that changes a bank's question (only the pages Canvas's
own screens use, which an access token can't reach), so a fix is made in Canvas; the
output links to each bank. New Quizzes' item banks aren't read.

  uv run python lib/tools/question_bank_find.py --find "fivethirtyeight/data"
  uv run python lib/tools/question_bank_find.py --find "old.csv" --find "http://" --save
  uv run python lib/tools/question_bank_find.py --save

EXIT CODES
  0  done (whether or not anything matched)    2  Canvas couldn't be read, or no ask
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import requests

try:
    from _env_loader import force_utf8_console, load_env
    load_env()
except ImportError:  # pragma: no cover
    def force_utf8_console() -> None:
        pass

import _canvas_retry as _cr
import _folders
from canvas_course_guard import enforce as guard_enforce
from grader_push import _env_canvas

try:
    from __toolbox_version__ import __version__
except ImportError:  # pragma: no cover
    __version__ = "0.0.0+unknown"

_TIMEOUT = 60
# The parts of a question a student sees, or the instructor wrote for them.
_TEXT_KEYS = ("question_text", "correct_comments_html", "incorrect_comments_html",
              "neutral_comments_html", "correct_comments", "incorrect_comments",
              "neutral_comments")
_ANSWER_KEYS = ("text", "html", "comments", "comments_html", "left", "right")


def _read(url: str, headers: dict, params: dict | None = None) -> requests.Response:
    """One GET, through the retry rules; the only call this tool sends."""
    r = _cr.request("GET", url, headers=headers, params=params, timeout=_TIMEOUT,
                    client=requests)
    r.raise_for_status()
    return r


def _get_all(url: str, headers: dict, params: dict | None = None) -> list:
    """Every page of a list."""
    out: list = []
    nxt: str | None = url
    while nxt:
        r = _read(nxt, headers, params)
        out += r.json()
        nxt = r.links.get("next", {}).get("url")
        params = None  # the next page's URL carries them
    return out


def read_banks(base: str, headers: dict, cid: str) -> list[dict]:
    """The course's question banks, each with its questions under "questions"."""
    banks = _read(f"{base}/api/v1/question_banks", headers,
                  {"context_type": "Course", "context_id": cid}).json()
    for b in banks:
        b["questions"] = _get_all(f"{base}/api/v1/question_banks/{b['id']}/questions",
                                  headers, {"per_page": 100})
    return banks


def read_quizzes(base: str, headers: dict, cid: str) -> tuple[list[dict], bool]:
    """The course's Classic Quizzes, each with its own questions and its question
    groups; and whether the groups could be read (an older Canvas has no list)."""
    api = f"{base}/api/v1/courses/{cid}"
    quizzes = _get_all(f"{api}/quizzes", headers, {"per_page": 100})
    groups_ok = True
    for q in quizzes:
        q["questions"] = _get_all(f"{api}/quizzes/{q['id']}/questions", headers,
                                  {"per_page": 100})
        q["groups"] = []
        if groups_ok:
            try:
                got = _read(f"{api}/quizzes/{q['id']}/groups", headers).json()
                q["groups"] = got.get("quiz_groups", []) if isinstance(got, dict) else got
            except requests.HTTPError as e:
                if getattr(e.response, "status_code", None) != 404:
                    raise
                groups_ok = False
    return quizzes, groups_ok


def searchable(q: dict) -> str:
    """A question's text, comments and answers, as one string to search."""
    parts = [str(q.get(k) or "") for k in _TEXT_KEYS]
    for a in q.get("answers") or []:
        parts += [str(a.get(k) or "") for k in _ANSWER_KEYS]
    return "\n".join(parts)


def find(term: str, banks: list[dict], quizzes: list[dict]) -> dict:
    """{"banks": [(bank, question, count, quizzes drawing)], "quizzes": [(quiz,
    question, count)]} for one term, case ignored."""
    pat = re.compile(re.escape(term), re.I)
    drawing: dict[int, list[tuple[dict, dict]]] = {}
    for qz in quizzes:
        for g in qz.get("groups") or []:
            if g.get("assessment_question_bank_id"):
                drawing.setdefault(int(g["assessment_question_bank_id"]), []).append((qz, g))
    out: dict[str, list] = {"banks": [], "quizzes": []}
    for b in banks:
        for q in b.get("questions") or []:
            n = len(pat.findall(searchable(q)))
            if n:
                out["banks"].append((b, q, n, drawing.get(int(b["id"]), [])))
    for qz in quizzes:
        for q in qz.get("questions") or []:
            n = len(pat.findall(searchable(q)))
            if n:
                out["quizzes"].append((qz, q, n))
    return out


def _name(q: dict) -> str:
    return q.get("question_name") or f"question {q.get('id')}"


def describe(term: str, found: dict, base: str, cid: str, groups_ok: bool) -> str:
    lines = [f'"{term}" (capitals ignored):']
    if not (found["banks"] or found["quizzes"]):
        return lines[0] + " not found in any question bank or quiz."
    for b, q, n, drawing in found["banks"]:
        lines.append(f'  Question bank "{b.get("title")}": question "{_name(q)}" '
                     f'({n} time{"s" if n != 1 else ""})')
        lines.append(f"    Fix it in Canvas: {base}/courses/{cid}/question_banks/{b['id']}")
        if drawing:
            lines.append("    Quizzes that draw from this bank (the fix reaches them): "
                         + "; ".join(f'"{qz.get("title")}" (group "{g.get("name")}")'
                                     for qz, g in drawing))
        elif groups_ok:
            lines.append("    No Classic Quiz draws from this bank.")
    for qz, q, n in found["quizzes"]:
        lines.append(f'  Quiz "{qz.get("title")}": its own question "{_name(q)}" '
                     f'({n} time{"s" if n != 1 else ""}): a copy, so a fix in a bank '
                     f"doesn't change it; fix it in the quiz")
        lines.append(f"    {base}/courses/{cid}/quizzes/{qz['id']}/edit")
    if not groups_ok:
        lines.append("  (This Canvas doesn't list a quiz's question groups, so the quizzes "
                     "drawing from each bank aren't shown.)")
    return "\n".join(lines)


def _slug(text: str | None) -> str:
    s = re.sub(r"[^\w\s-]", "", (text or "").lower())
    return re.sub(r"[-\s_]+", "-", s).strip("-")[:60] or "bank"


def save(banks: list[dict], root: Path) -> Path:
    """Write each bank under <canvas copy>/question_banks/, one file per question;
    a bank or question gone from Canvas is removed. Returns the folder."""
    top = root / _folders.folder("canvas", root) / "question_banks"
    top.mkdir(parents=True, exist_ok=True)
    keep: set[Path] = set()
    for b in banks:
        d = top / f"{_slug(b.get('title'))}-{b['id']}"
        d.mkdir(exist_ok=True)
        keep.add(d)
        meta = {k: b.get(k) for k in ("id", "title", "context_type", "context_id")}
        meta["question_count"] = len(b.get("questions") or [])
        (d / "_bank.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n",
                                      encoding="utf-8")
        ids = set()
        for q in b.get("questions") or []:
            ids.add(f"{q['id']}.json")
            (d / f"{q['id']}.json").write_text(
                json.dumps(q, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        for f in d.glob("*.json"):
            if f.name != "_bank.json" and f.name not in ids:
                f.unlink()
    for d in top.iterdir():
        if d.is_dir() and d not in keep and re.search(r"-\d+$", d.name):
            for f in d.glob("*.json"):
                f.unlink()
            if not any(d.iterdir()):
                d.rmdir()
    return top


def main(argv: list[str] | None = None) -> int:
    force_utf8_console()
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--version", action="version", version=f"canvas-toolbox {__version__}")
    ap.add_argument("--find", action="append", default=[],
                    help="text to look for, capitals ignored (repeat for more)")
    ap.add_argument("--save", action="store_true",
                    help="write each question bank to the course folder")
    ap.add_argument("--course-id", default=None, help="defaults to $CANVAS_COURSE_ID")
    ap.add_argument("--format", choices=("text", "json"), default="text")
    args = ap.parse_args(argv)
    args.find = [t.strip() for t in args.find]
    if any(not t for t in args.find):
        print("⛔ --find needs some text to look for.", file=sys.stderr)
        return 2
    if not (args.find or args.save):
        print("⛔ Say what to do: --find TEXT, --save, or both.", file=sys.stderr)
        return 2
    if args.save:
        _folders.check(".")
    tok, env_cid, base = _env_canvas()
    cid = args.course_id or env_cid
    if not (tok and base and cid):
        print("⛔ set CANVAS_API_TOKEN, CANVAS_BASE_URL, CANVAS_COURSE_ID (or --course-id).",
              file=sys.stderr)
        return 2
    headers = {"Authorization": f"Bearer {tok}"}
    guard_enforce(base, headers, cid, mode="read")
    try:
        banks = read_banks(base, headers, cid)
        quizzes, groups_ok = read_quizzes(base, headers, cid) if args.find else ([], True)
    except requests.RequestException as e:
        status = getattr(getattr(e, "response", None), "status_code", None)
        print(f"⛔ Canvas couldn't be read ({f'HTTP {status}' if status else 'no connection'}),"
              " so nothing was searched or saved. Try again in a minute.", file=sys.stderr)
        return 2
    n_q = sum(len(b["questions"]) for b in banks)
    print(f"{len(banks)} question bank(s), {n_q} question(s)"
          + (f"; {len(quizzes)} Classic Quiz(zes)" if args.find else "") + ".")
    if args.save:
        top = save(banks, Path("."))
        print(f"Saved to {top}/.")
    results = {t: find(t, banks, quizzes) for t in args.find}
    if args.format == "json":
        print(json.dumps({t: {
            "banks": [{"bank_id": b["id"], "bank": b.get("title"), "question_id": q["id"],
                       "question": _name(q), "count": n,
                       "quizzes": [{"quiz_id": qz["id"], "quiz": qz.get("title"),
                                    "group": g.get("name")} for qz, g in dr]}
                      for b, q, n, dr in r["banks"]],
            "quizzes": [{"quiz_id": qz["id"], "quiz": qz.get("title"), "question_id": q["id"],
                         "question": _name(q), "count": n} for qz, q, n in r["quizzes"]]}
            for t, r in results.items()}, indent=2, ensure_ascii=False))
    else:
        for t, r in results.items():
            print("\n" + describe(t, r, base, cid, groups_ok))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

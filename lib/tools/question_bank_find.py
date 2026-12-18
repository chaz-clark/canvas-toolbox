#!/usr/bin/env python3
"""Find text in a course's Classic question banks and quizzes, and save the banks (#888).

A question in a Classic question bank isn't in the course folder, so a broken link in
one can't be found by searching it. This reads every question bank in the course and
every Classic Quiz's own questions, and for each search term shows:

  - each bank question that holds it, with a link to the bank in Canvas and the
    quizzes that draw questions from that bank (a fix in the bank reaches them);
  - each quiz's own question that holds it (its own copy: a fix in a bank doesn't
    change it).

A quiz drawing from a bank outside the course (an account's bank) has that bank
searched too, or is named if it can't be read. Text is matched as written and as a
student reads it, so "a=1&b=2" finds a link stored as "a=1&amp;b=2". Canvas keeps a
copy of each quiz's own question in its "Unfiled Questions" bank, and that copy can
keep the old text after the quiz is fixed: the output says so.

--replace-with NEW (with one --find) is the guided fix: for each match it shows where
it is (the question text, an answer, a comment), the text around it before and
after, and a link that opens that question in Canvas. One change in the bank
reaches every quiz drawing from it the next time a student starts the quiz;
Canvas picks a bank's questions then (L56), so no quiz needs saving.

--save also writes the course's banks to the course folder, one file per question:
  canvas-copy/question_banks/<bank>-<id>/<question id>.json (and _bank.json)
so the questions can be searched there too. A refresh from Canvas leaves them; run
--save again to bring them up to date, which removes a bank or question Canvas no
longer has (only files the tool wrote: <question id>.json in a folder with a
_bank.json).

Read-only: Canvas has no API that changes a bank's question (only the pages Canvas's
own screens use, which an access token can't reach), so a fix is made in Canvas; the
output links to each bank. New Quizzes' item banks aren't read.

  uv run python lib/tools/question_bank_find.py --find "fivethirtyeight/data"
  uv run python lib/tools/question_bank_find.py --find "old.csv" --find "http://" --save
  uv run python lib/tools/question_bank_find.py --save
  uv run python lib/tools/question_bank_find.py --find "old.csv" --replace-with "new.csv"

EXIT CODES
  0  done (whether or not anything matched)
  2  Canvas couldn't be read, or neither --find nor --save was given
"""
from __future__ import annotations

import argparse
import html
import json
from urllib.parse import urljoin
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
_TEXT_KEYS = ("question_name", "question_text", "correct_comments_html", "incorrect_comments_html",
              "neutral_comments_html", "correct_comments", "incorrect_comments",
              "neutral_comments")
_ANSWER_KEYS = ("text", "html", "comments", "comments_html", "left", "right")


def _read(url: str, headers: dict, params: dict | None = None) -> requests.Response:
    """One GET, through the retry rules; the only call this tool sends."""
    r = _cr.request("GET", url, headers=headers, params=params, timeout=_TIMEOUT,
                    client=requests)
    r.raise_for_status()
    return r


def _get_all(url: str, headers: dict, params: dict | None = None,
             key: str | None = None) -> list:
    """Every page of a list (P-LL7); `key` unwraps a list Canvas sends inside an
    object, like {"quiz_groups": [...]}."""
    out: list = []
    nxt: str | None = url
    seen: set[str] = set()
    params = {"per_page": 100, **(params or {})}
    while nxt and nxt not in seen:
        seen.add(nxt)
        got = _read(nxt, headers, params)
        body = _cr.json_of(got)
        out += body.get(key, []) if key and isinstance(body, dict) else body
        # Canvas's question-bank lists give the next page as a bare path
        # (api_v1_question_bank_questions_path), not a full address: resolve it
        # against this page, or page 2 fails (lesson L60, #934).
        link = got.links.get("next", {}).get("url")
        nxt = urljoin(nxt, link) if link else None
        params = None  # the next page's URL carries them
    return out


def read_banks(base: str, headers: dict, cid: str) -> list[dict]:
    """The course's question banks, each with its questions under "questions"."""
    banks = _get_all(f"{base}/api/v1/question_banks", headers,
                     {"context_type": "Course", "context_id": cid})
    for b in banks:
        b["questions"] = _get_all(f"{base}/api/v1/question_banks/{b['id']}/questions",
                                  headers)
    return banks


def read_outside_banks(base: str, headers: dict, banks: list[dict],
                       quizzes: list[dict]) -> list[dict]:
    """The banks the quizzes draw from that aren't the course's own (an account's, or
    another course's): read if this account can, else kept with "unreadable"."""
    own = {int(b["id"]) for b in banks}
    out = []
    for bid in sorted({int(g["assessment_question_bank_id"]) for qz in quizzes
                       for g in qz.get("groups") or []
                       if g.get("assessment_question_bank_id")} - own):
        try:
            b = _cr.json_of(_read(f"{base}/api/v1/question_banks/{bid}", headers))
            b["questions"] = _get_all(f"{base}/api/v1/question_banks/{bid}/questions",
                                      headers)
        except requests.HTTPError as e:
            if getattr(e.response, "status_code", None) not in (401, 403, 404):
                raise
            b = {"id": bid, "title": None, "questions": [], "unreadable": True}
        b["outside"] = True
        out.append(b)
    return out


def read_quizzes(base: str, headers: dict, cid: str) -> tuple[list[dict], bool]:
    """The course's Classic Quizzes, each with its own questions and its question
    groups; and whether the groups could be read (an older Canvas has no list)."""
    api = f"{base}/api/v1/courses/{cid}"
    quizzes = _get_all(f"{api}/quizzes", headers)
    groups_ok = True
    for q in quizzes:
        q["questions"] = _get_all(f"{api}/quizzes/{q['id']}/questions", headers)
        q["groups"] = []
        if groups_ok:
            try:
                q["groups"] = _get_all(f"{api}/quizzes/{q['id']}/groups", headers,
                                       key="quiz_groups")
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
    parts += [str(m.get("text") or "") for m in q.get("matches") or []
              if isinstance(m, dict)]
    return "\n".join(parts)


def count(pat: re.Pattern, q: dict) -> int:
    """Matches in a question as stored and as a student reads it (entities like &amp;
    and &nbsp; turned into their characters), whichever finds more."""
    raw = searchable(q)
    shown = html.unescape(raw).replace("\xa0", " ")
    return max(len(pat.findall(raw)), len(pat.findall(shown)))


def find(term: str, banks: list[dict], quizzes: list[dict]) -> dict:
    """{"banks": [(bank, question, count, quizzes drawing)], "quizzes": [(quiz,
    question, count)]} for one term, case ignored."""
    pat = re.compile(re.escape(term), re.I)
    drawing: dict[int, list[tuple[dict, dict]]] = {}
    for qz in quizzes:
        for g in qz.get("groups") or []:
            if g.get("assessment_question_bank_id"):
                drawing.setdefault(int(g["assessment_question_bank_id"]), []).append((qz, g))
    # Banks that share a title, told apart by id so the instructor fixes the right one.
    def _title(b: dict) -> str:
        return (b.get("title") or "").strip().casefold()
    for b in banks:
        b["same_name"] = sum(1 for o in banks if o is not b and _title(o) == _title(b)
                             and _title(b))
    out: dict[str, list] = {"banks": [], "quizzes": [], "unread": [
        (b, drawing.get(int(b["id"]), [])) for b in banks if b.get("unreadable")]}
    for b in banks:
        for q in b.get("questions") or []:
            n = count(pat, q)
            if n:
                out["banks"].append((b, q, n, drawing.get(int(b["id"]), [])))
    for qz in quizzes:
        for q in qz.get("questions") or []:
            n = count(pat, q)
            if n:
                out["quizzes"].append((qz, q, n))
    return out


def _name(q: dict) -> str:
    return q.get("question_name") or f"question {q.get('id')}"


def is_unfiled(b: dict) -> bool:
    """Canvas's "Unfiled Questions" bank, where it keeps a copy of each quiz's own
    question (L56)."""
    return (b.get("title") or "").strip().lower() == "unfiled questions"


def bank_link(b: dict, base: str, cid: str) -> str:
    """The bank's page in Canvas: under its course, or its account."""
    ctx = (b.get("context_type") or "Course").lower() + "s"
    return f"{base}/{ctx}/{b.get('context_id') or cid}/question_banks/{b['id']}"


_COMMENT_LABELS = {"correct_comments": "the comment for a right answer",
                   "correct_comments_html": "the comment for a right answer",
                   "incorrect_comments": "the comment for a wrong answer",
                   "incorrect_comments_html": "the comment for a wrong answer",
                   "neutral_comments": "the general comment",
                   "neutral_comments_html": "the general comment"}
_ANSWER_PARTS = {"text": "", "html": "", "comments": " (its comment)",
                 "comments_html": " (its comment)", "left": " (left side)",
                 "right": " (right side)"}
_AROUND = 40  # characters of context shown on each side of a match


def _fields(q: dict) -> list[tuple[str, str]]:
    """(where, text) for each part of a question a fix could be in, in plain words."""
    out = [("the question's name", str(q.get("question_name") or "")),
           ("the question text", str(q.get("question_text") or ""))]
    seen_comment: set[tuple[str, str]] = set()
    for k, label in _COMMENT_LABELS.items():
        v = str(q.get(k) or "")
        if v and (label, v) not in seen_comment:
            seen_comment.add((label, v))
            out.append((label, v))
    for i, a in enumerate(q.get("answers") or [], 1):
        for k, part in _ANSWER_PARTS.items():
            v = str(a.get(k) or "")
            if v and not (k == "text" and a.get("html")):  # html wins when both are set
                out.append((f"answer {i}{part}", v))
    return out


def changes(term: str, new: str, q: dict) -> list[dict]:
    """Each place `term` is in the question, with the text around it before and after
    the change, as a student reads it (&amp; shown as &)."""
    pat = re.compile(re.escape(term), re.I)
    out = []
    for where, raw in _fields(q):
        shown = html.unescape(raw).replace("\xa0", " ")
        for m in pat.finditer(shown):
            s, e = max(0, m.start() - _AROUND), min(len(shown), m.end() + _AROUND)
            pre, post = ("…" if s else ""), ("…" if e < len(shown) else "")
            out.append({"where": where,
                        "before": pre + shown[s:e] + post,
                        "after": pre + shown[s:m.start()] + new + shown[m.end():e] + post})
    return out


def question_link(b: dict, q: dict, base: str, cid: str) -> str:
    """The bank's page in Canvas, opened at this question (Canvas's own link form)."""
    return f"{bank_link(b, base, cid)}#question_{q['id']}_question_text"


def _change_lines(term: str, new: str, q: dict) -> list[str]:
    out = []
    for c in changes(term, new, q):
        out.append(f'    In {c["where"]}: change "{c["before"]}"\n'
                   f'      to "{c["after"]}"')
        if re.search(r"<[a-zA-Z/]", c["before"]):
            out.append("      (shown as HTML: in Canvas's editor, use its HTML view, or "
                       "edit the link)")
    return out


def describe(term: str, found: dict, base: str, cid: str, groups_ok: bool,
             new: str | None = None) -> str:
    lines = [f'"{term}" (capitals ignored):']
    unread = ["  Not searched: " + "; ".join(f'"{qz.get("title")}"' for qz, _g in dr)
              + f" draw{'s' if len(dr) == 1 else ''} from a question bank outside this "
              "course that this account can't open, so its questions weren't searched."
              for _b, dr in found.get("unread", [])]
    if not (found["banks"] or found["quizzes"]):
        return "\n".join([lines[0] + " not found in any question bank or quiz.", *unread])
    for b, q, n, drawing in found["banks"]:
        where = " (outside this course)" if b.get("outside") else ""
        lines.append(f'  Question bank "{b.get("title")}"{where}: question "{_name(q)}" '
                     f'({n} time{"s" if n != 1 else ""})')
        if is_unfiled(b):
            lines.append("    Canvas's copy of a quiz's own question: fix it in the quiz "
                         "(listed below if it's still there). This copy can keep the old "
                         "text after the quiz is fixed.")
            continue
        if new is None:
            lines.append(f"    Fix it in Canvas: {bank_link(b, base, cid)}")
        else:
            lines.append(f"    Open it in Canvas: {question_link(b, q, base, cid)}")
            lines += _change_lines(term, new, q)
        if b.get("same_name"):
            k = b["same_name"]
            lines.append(f"    {k} other bank{'s' if k != 1 else ''} here "
                         f"{'have' if k != 1 else 'has'} this name too: this one is bank "
                         f"{b['id']}, the one the link opens.")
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
        if new is not None:
            lines += _change_lines(term, new, q)
    lines += unread
    if new is not None and any(not is_unfiled(b) for b, *_x in found["banks"]):
        lines.append("  Change each bank question once: every quiz drawing from the bank gets "
                     "it the next time a student starts the quiz, with no need to save the "
                     "quizzes. Students who already took a quiz keep the questions they had.")
    if not groups_ok:
        lines.append("  (This Canvas doesn't list a quiz's question groups, so the quizzes "
                     "drawing from each bank aren't shown.)")
    return "\n".join(lines)


def _slug(text: str | None) -> str:
    s = re.sub(r"[^\w\s-]", "", (text or "").lower())
    return re.sub(r"[-\s_]+", "-", s).strip("-")[:60] or "bank"


_QUESTION_FILE = re.compile(r"^\d+\.json$")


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
            if _QUESTION_FILE.match(f.name) and f.name not in ids:
                f.unlink()
    for d in top.iterdir():
        if d.is_dir() and d not in keep and (d / "_bank.json").is_file():
            for f in d.glob("*.json"):
                if _QUESTION_FILE.match(f.name) or f.name == "_bank.json":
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
    ap.add_argument("--replace-with", default=None, metavar="NEW",
                    help="with one --find: show each change to make, before and after, "
                         "with a link to the question (nothing is changed)")
    ap.add_argument("--save", action="store_true",
                    help="write each question bank to the course folder")
    ap.add_argument("--course-id", default=None, help="defaults to $CANVAS_COURSE_ID")
    ap.add_argument("--format", choices=("text", "json"), default="text")
    args = ap.parse_args(argv)
    args.find = [t.strip() for t in args.find]
    if any(not t for t in args.find):
        print("⛔ --find needs some text to look for.", file=sys.stderr)
        return 2
    if args.replace_with is not None and len(args.find) != 1:
        print("⛔ --replace-with goes with one --find: the text to replace.", file=sys.stderr)
        return 2
    if not (args.find or args.save):
        print("⛔ Say what to do: --find TEXT, --save, or both.", file=sys.stderr)
        return 2
    if args.save:
        _folders.check(".")
    tok, env_cid, base = _env_canvas()
    cid = args.course_id or env_cid
    if not (tok and base and cid):
        print("⛔ Which course? This course folder's settings don't name one for this tool, "
              "so nothing was read. Name the course whose banks to read with --course-id "
              "(often the Master course). (CANVAS_COURSE_ID; the token and address come from "
              "cb_enter_token.py --popup.)", file=sys.stderr)
        return 2
    headers = {"Authorization": f"Bearer {tok}"}
    guard_enforce(base, headers, cid, mode="read")
    try:
        banks = read_banks(base, headers, cid)
        quizzes, groups_ok = read_quizzes(base, headers, cid) if args.find else ([], True)
        outside = read_outside_banks(base, headers, banks, quizzes)
    except requests.RequestException as e:
        print(f"⛔ Canvas couldn't be read ({_cr.why_unread(e)}), so nothing was searched or saved. "
              f"{_cr.next_step(e)}", file=sys.stderr)
        return 2
    # In JSON form only the JSON goes to standard output, so it can be read as JSON.
    note = sys.stderr if args.format == "json" else sys.stdout
    n_q = sum(len(b["questions"]) for b in banks)
    print(f"{len(banks)} question bank(s), {n_q} question(s)"
          + (f"; {len(quizzes)} Classic Quiz(zes)" if args.find else "")
          + (f"; {len(outside)} bank(s) outside this course that quizzes draw from"
             if outside else "") + ".", file=note)
    if args.save:
        top = save(banks, Path("."))
        print(f"Saved to {top}/.", file=note)
    results = {t: find(t, banks + outside, quizzes) for t in args.find}
    new = args.replace_with
    if args.format == "json":
        print(json.dumps({"quiz_groups_listed": groups_ok, "results": {t: {
            "banks": [{"bank_id": b["id"], "bank": b.get("title"), "question_id": q["id"],
                       "question": _name(q), "count": n,
                       "outside_course": bool(b.get("outside")),
                       "other_banks_with_this_name": b.get("same_name", 0),
                       "copy_of_quiz_question": is_unfiled(b),
                       "link": (question_link(b, q, base, cid) if new is not None
                                else bank_link(b, base, cid)),
                       **({"changes": changes(t, new, q)} if new is not None else {}),
                       "quizzes": [{"quiz_id": qz["id"], "quiz": qz.get("title"),
                                    "group": g.get("name")} for qz, g in dr]}
                      for b, q, n, dr in r["banks"]],
            "quizzes": [{"quiz_id": qz["id"], "quiz": qz.get("title"), "question_id": q["id"],
                         "question": _name(q), "count": n,
                         "link": f"{base}/courses/{cid}/quizzes/{qz['id']}/edit",
                         **({"changes": changes(t, new, q)} if new is not None else {})}
                        for qz, q, n in r["quizzes"]],
            "not_searched_bank_ids": [b["id"] for b, _dr in r["unread"]]}
            for t, r in results.items()}}, indent=2, ensure_ascii=False))
    else:
        for t, r in results.items():
            print("\n" + describe(t, r, base, cid, groups_ok, new))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

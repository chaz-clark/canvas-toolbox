#!/usr/bin/env python3
"""Fix text in a Classic question bank: import a corrected copy and move quizzes to it (#888).

No Canvas API changes a bank's question (lesson L56), so this replaces the bank:

  1. Canvas exports just this bank, in its own format, so every question type comes
     back as Canvas wrote it.
  2. The text is replaced in that copy, and only there; the replacements must account
     for every question the text is in, or nothing is imported.
  3. The copy is imported as a new bank with the same name, and read back: every
     question must match the old bank's with the text replaced, or no quiz is moved.
  4. Each Classic Quiz drawing from the old bank gets the same group (name, how many
     it picks, points, place in the quiz) drawing from the new one. The quiz's order
     comes from Canvas's export of the quiz (L58), and the groups are read back.
  5. Canvas keeps giving students a published quiz as it was last saved (L57). One no
     student has taken is unpublished and published again so it's rebuilt; one students
     have taken must be opened in Canvas and saved, and the old bank kept until then.

A run that stops partway says what was done, what's unsure and what wasn't done.
Running it again picks up where it stopped: it finds the corrected bank the first run
imported (same name, every question reading as corrected) and uses it, and a quiz
group already added is used, not added again.

The old bank stays in Canvas (no API deletes one); the run ends with which quizzes to
save and the old bank's link, to delete once they're saved.

The guided fix (`question_bank_find --replace-with`, a change made once in the bank in
Canvas) needs no saving at all; use this when the instructor asks for it to be done
for them.

  uv run python lib/tools/question_bank_update.py --bank-id 9 --find "old.csv" --replace-with "new.csv"
  uv run python lib/tools/question_bank_update.py --bank-id 9 --find "old.csv" --replace-with "new.csv" --apply

Without --apply it only shows what would change. An enrolled course also needs
--allow-enrolled, after a plain yes to the question the preview prints.

EXIT CODES
  0  shown, or done             1  stopped partway: what was and wasn't done is printed
  2  nothing to do, a wrong ask, or Canvas couldn't be read before anything changed
"""
from __future__ import annotations

import argparse
import html
import io
import json
import re
import sys
import time
import uuid
import zipfile
from xml.etree import ElementTree
from xml.sax.saxutils import escape as _xml_escape
from xml.sax.saxutils import unescape as _xml_unescape

import requests

try:
    from _env_loader import force_utf8_console, load_env
    load_env()
except ImportError:  # pragma: no cover
    def force_utf8_console() -> None:
        pass

import _canvas_retry as _cr
import question_bank_find as qbf
from _sync_state import INDEX_PATH  # the course folder's index (#1002)
import _quiz_rebuild  # unpublish and publish, shared with canvas_sync (#996)
from _write_flag import add_write_flag  # #585: flags that change Canvas
from canvas_course_guard import enforce as guard_enforce
from grader_push import _env_canvas

try:
    from __toolbox_version__ import __version__
except ImportError:  # pragma: no cover
    __version__ = "0.0.0+unknown"

_TIMEOUT = 60
_WAIT_SECONDS = 600  # how long an export or import may take before the run stops
_XML_ENTITIES = {"&quot;": '"', "&apos;": "'"}


class Stop(Exception):
    """The run stops here; the message says what was and wasn't done."""


class Refused(Stop):
    """Canvas said no to an import, so it isn't still working on it (#1115)."""


# --- Canvas calls ---------------------------------------------------------------------

def _call(method: str, url: str, headers: dict, **kw) -> requests.Response:
    r = _cr.request(method, url, headers=headers, timeout=_TIMEOUT, client=requests, **kw)
    r.raise_for_status()
    return r


def _wait(url: str, headers: dict, done: tuple[str, ...], failed: tuple[str, ...],
          sleep=time.sleep) -> dict:
    """Read `url` until its workflow_state is one of `done` (returned) or `failed`."""
    waited = 0
    while True:
        got = _call("GET", url, headers).json()
        state = got.get("workflow_state")
        if state in done:
            return got
        if state in failed or waited >= _WAIT_SECONDS:
            kind = Refused if state in failed and "export" not in url else Stop
            raise kind(f"Canvas's {'export' if 'export' in url else 'import'} "
                       f"{'failed' if state in failed else 'took too long'} ({state}).")
        sleep(3)
        waited += 3


def _export(api: str, headers: dict, what: str, obj_id: int, sleep=time.sleep) -> bytes:
    """Canvas's own export of one bank or quiz (a course file holding only it)."""
    e = _call("POST", f"{api}/content_exports", headers, safe_to_repeat=True, data={
        "export_type": "common_cartridge", "skip_notifications": "true",
        f"select[{what}][]": str(obj_id)}).json()
    got = _wait(f"{api}/content_exports/{e['id']}", headers, ("exported",), ("failed",),
                sleep)
    url = (got.get("attachment") or {}).get("url")
    if not url:
        raise Stop("Canvas's export has no file to download.")
    return _call("GET", url, headers).content


def export_bank(api: str, headers: dict, bank_id: int, sleep=time.sleep) -> bytes:
    return _export(api, headers, "assessment_question_banks", bank_id, sleep)


def quiz_sequence(api: str, headers: dict, quiz_id: int) -> list[tuple[str, str]]:
    """The quiz's top-level items in the order students get them: ("question", name)
    or ("group", name), from Canvas's own export of the quiz. The API can't say: a
    question's position there comes from its saved data, which reordering the quiz
    doesn't change (L58)."""
    z = zipfile.ZipFile(io.BytesIO(_export(api, headers, "quizzes", quiz_id)))
    files = [n for n in z.namelist()
             if n.startswith("non_cc_assessments/") and n.endswith(".qti")]
    if len(files) != 1:
        raise Stop("Canvas's export of a quiz didn't hold the one quiz.")
    root = next((s for s in ElementTree.fromstring(z.read(files[0])).iter()
                 if s.tag.endswith("section") and s.get("ident") == "root_section"), None)
    if root is None:
        raise Stop("Canvas's export of a quiz has no list of its questions.")
    return [("question" if c.tag.endswith("item") else "group", c.get("title") or "")
            for c in root if c.tag.rsplit("}", 1)[-1] in ("item", "section")]


def import_package(api: str, headers: dict, data: bytes, name: str,
                   sleep=time.sleep) -> list[str]:
    """Import the course file; returns Canvas's warnings about it."""
    try:
        m = _call("POST", f"{api}/content_migrations", headers, data={
            "migration_type": "canvas_cartridge_importer", "pre_attachment[name]": name,
            "pre_attachment[size]": str(len(data))}).json()
    except requests.HTTPError as exc:
        if exc.response is not None and exc.response.status_code < 500:
            raise Refused(f"Canvas refused the import (HTTP {exc.response.status_code}).") from exc
        raise
    pa = m["pre_attachment"]
    up = _cr.request("POST", pa["upload_url"], data=pa.get("upload_params") or {},
                     files={"file": (name, data)}, timeout=_TIMEOUT, client=requests,
                     allow_redirects=False)
    if up.status_code in (301, 302, 303) and up.headers.get("Location"):
        _call("GET", up.headers["Location"], headers)
    elif up.status_code >= 400:
        kind = Refused if up.status_code < 500 else Stop
        raise kind(f"Canvas didn't take the bank's file (HTTP {up.status_code}).")
    _wait(f"{api}/content_migrations/{m['id']}", headers, ("completed",),
          ("failed", "pre_process_error"), sleep)
    issues = qbf._get_all(f"{api}/content_migrations/{m['id']}/migration_issues", headers)
    return [str(i.get("description") or "") for i in issues]


# --- the corrected copy ---------------------------------------------------------------

_MATTEXT = re.compile(r"(<mattext\b([^>]*)>)(.*?)(</mattext>)", re.S)
_ITEM_TITLE = re.compile(r'(<item\b[^>]*?\btitle=")([^"]*)(")')
_ITEM = re.compile(r"<item\b.*?</item>", re.S)
# What a student types for these is matched against <varequal> text; for the other
# types <varequal> holds an answer's id, never text.
_VAREQUAL = re.compile(r"(<varequal\b[^>]*>)([^<]*)(</varequal>)")
_TYPED_ANSWERS = ("short_answer_question", "fill_in_multiple_blanks_question")
_KEY = re.compile(r'<(?:objectbank|item)\b[^>]*?\bident="([^"]+)"')
_KEPT_SETTINGS = ("course_settings/canvas_export.txt", "course_settings/context.xml")


def _replace_text(value: str, is_html: bool, term: str, new: str) -> tuple[str, int]:
    """Replace `term` (as a student reads it, capitals ignored) in one text value."""
    forms = [term]
    if is_html and html.escape(term, quote=False) != term:
        forms.append(html.escape(term, quote=False))
    n = 0
    for form in forms:
        value, k = re.subn(re.escape(form), (html.escape(new, quote=False) if is_html
                                             else new).replace("\\", "\\\\"), value,
                           flags=re.I)
        n += k
    return value, n


def edit_bank_xml(xml: str, term: str, new: str) -> tuple[str, int, int]:
    """The bank's file with `term` replaced in every question's text, answers, comments
    and name. Returns (file, replacements, questions changed). Every other byte stays."""
    total = 0
    changed_items = 0

    def item(m: re.Match) -> str:
        nonlocal total, changed_items
        before = total

        def text(t: re.Match) -> str:
            nonlocal total
            raw = _xml_unescape(t.group(3), _XML_ENTITIES)
            out, n = _replace_text(raw, "text/html" in t.group(2), term, new)
            if not n:
                return t.group(0)
            total += n
            return t.group(1) + _xml_escape(out) + t.group(4)

        def plain(t: re.Match, quote: dict | None = None) -> str:
            nonlocal total
            out, n = _replace_text(_xml_unescape(t.group(2), _XML_ENTITIES), False, term, new)
            if not n:
                return t.group(0)
            total += n
            return t.group(1) + _xml_escape(out, quote or {}) + t.group(3)

        body = _MATTEXT.sub(text, _ITEM_TITLE.sub(lambda t: plain(t, {'"': "&quot;"}),
                                                  m.group(0), count=1))
        if any(f"<fieldentry>{t}</fieldentry>" in body for t in _TYPED_ANSWERS):
            body = _VAREQUAL.sub(plain, body)
        if total > before:
            changed_items += 1
        return body

    return _ITEM.sub(item, xml), total, changed_items


def _empty_setting(src: zipfile.ZipFile, name: str) -> bool:
    """A course-settings file that changes nothing on import: the export's note, its
    context, or a list with nothing in it (Canvas adds these to every export)."""
    if name in _KEPT_SETTINGS:
        return True
    if not name.endswith(".xml"):
        return False
    try:
        return len(ElementTree.fromstring(src.read(name))) == 0
    except ElementTree.ParseError:
        return False


def corrected_package(data: bytes, term: str, new: str, expect_questions: int) -> bytes:
    """Canvas's export of the bank, with the text replaced and new import keys. Stops if
    the export holds anything but the one bank, or the replacements don't reach exactly
    the questions the text is in.

    The keys: Canvas exports a bank under a key made from the bank, the same each time,
    and an import updates a bank already holding that key. Without new keys, fixing the
    same bank twice would change the first run's copy, which quizzes draw from."""
    src = zipfile.ZipFile(io.BytesIO(data))
    name = _the_bank(src)
    fixed, _n, items = edit_bank_xml(src.read(name).decode("utf-8"), term, new)
    if items != expect_questions:
        raise Stop(f'"{term}" was replaced in {items} question(s) of the exported bank, but '
                   f"it's in {expect_questions} of the bank's questions, so nothing was "
                   "imported. A question's text may be stored differently in the export.")
    return _rekeyed(src, name, fixed)


def package_with(data: bytes, xml: str) -> bytes:
    """Canvas's export of the bank with its bank file replaced by `xml` (a course
    folder's bank file, #1002) and new import keys; the same checks as above."""
    src = zipfile.ZipFile(io.BytesIO(data))
    name = _the_bank(src)
    if xml.count("<objectbank") != 1:
        raise Stop("The bank file doesn't hold exactly one bank, so nothing was imported.")
    return _rekeyed(src, name, xml)


def _the_bank(src: zipfile.ZipFile) -> str:
    """The export's one bank file; stops if it holds anything else."""
    names = [n for n in src.namelist() if not n.endswith("/")]
    banks = [n for n in names if n.startswith("non_cc_assessments/") and n.endswith(".qti")]
    other = [n for n in names if n not in banks and n != "imsmanifest.xml"
             and not (n.startswith("course_settings/") and _empty_setting(src, n))]
    if len(banks) != 1 or other:
        raise Stop("Canvas's export held more than the one bank"
                   f"{' (' + ', '.join(other[:3]) + ')' if other else ''}, so nothing was "
                   "imported.")
    if "<objectbank" not in src.read(banks[0]).decode("utf-8"):
        raise Stop("Canvas's export of the bank has no bank in it, so nothing was imported.")
    return banks[0]


def _rekeyed(src: zipfile.ZipFile, name: str, fixed: str) -> bytes:
    """The export with `fixed` as its bank file, under new import keys."""
    keys = {k: "g" + uuid.uuid4().hex for k in _KEY.findall(fixed)}
    pattern = re.compile("|".join(map(re.escape, sorted(keys, key=len, reverse=True))))

    def rekey(s: str) -> str:
        return pattern.sub(lambda m: keys[m.group(0)], s) if keys else s
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for info in src.infolist():
            if info.filename == name:
                z.writestr(zipfile.ZipInfo(rekey(info.filename), info.date_time),
                           rekey(fixed).encode("utf-8"), zipfile.ZIP_DEFLATED)
            elif info.filename == "imsmanifest.xml":
                z.writestr(info, rekey(src.read(info.filename).decode("utf-8")))
            else:
                z.writestr(info, src.read(info.filename))
    return out.getvalue()


# --- reading the new bank back --------------------------------------------------------

_NUMBERS = ("exact", "margin", "start", "end", "approximate", "precision")


def _shown(value) -> str:
    """Text as a student reads it, ignoring a wrapping <div>/<p> and the spacing
    between tags (Canvas's import drops a lone wrapping <p>: L56). Spacing inside text
    counts, so code that lost its indentation doesn't pass."""
    s = html.unescape(str(value or "")).replace("\xa0", " ").replace("\r\n", "\n")
    s = re.sub(r">\s+<", "><", s).strip()
    while True:
        m = re.fullmatch(r"<(div|p)>(.*)</\1>", s, re.S)
        if not m or re.search(rf"</?{m.group(1)}\b", m.group(2)):
            return s
        s = m.group(2).strip()


def _sub(value, term: str, new: str) -> str:
    return re.sub(re.escape(term), new.replace("\\", "\\\\"), _shown(value), flags=re.I)


def _num(v) -> float | None:
    try:
        return None if v in (None, "") else float(v)
    except (TypeError, ValueError):
        return None


def _view(q: dict, text) -> tuple:
    """Everything a question holds that a student sees or is scored by, each text value
    passed through `text`."""
    answers = tuple(
        (text(a.get("html") or a.get("text")), float(a.get("weight") or 0),
         text(a.get("comments_html") or a.get("comments")), text(a.get("left")),
         text(a.get("right")), a.get("blank_id"), tuple(_num(a.get(k)) for k in _NUMBERS))
        for a in q.get("answers") or [])
    return (q.get("question_type"), text(q.get("question_name")),
            float(q.get("points_possible") or 0), text(q.get("question_text")),
            *(text(q.get(k) or q.get(k[:-5])) for k in
              ("correct_comments_html", "incorrect_comments_html", "neutral_comments_html")),
            text(q.get("matching_answer_incorrect_matches")), answers)


def expected(q: dict, term: str, new: str) -> tuple:
    """What a question should read in the new bank."""
    return _view(q, lambda v: _sub(v, term, new))


def actual(q: dict) -> tuple:
    return _view(q, _shown)


def unmatched(old: list[dict], new_qs: list[dict], term: str, new: str) -> list[dict]:
    """The old bank's questions with no question in the new bank reading as expected."""
    pool = [actual(q) for q in new_qs]
    missing = []
    for q in old:
        want = expected(q, term, new)
        if want in pool:
            pool.remove(want)
        else:
            missing.append(q)
    # A question that came back wrong leaves its wrong copy in the pool: only what's
    # left beyond those is extra.
    extra = max(0, len(pool) - len(missing))
    return missing + [{"question_name": "(a question the old bank doesn't have)"}] * extra


def earlier_copy(base: str, headers: dict, cid: str, bank: dict, questions: list[dict],
                 term: str, new: str) -> dict | None:
    """A bank an earlier run imported and then stopped: the same name, and every
    question reading as the old bank's with the text replaced. Using it, a run after a
    stop finishes the job instead of importing another copy."""
    for b in qbf._get_all(f"{base}/api/v1/question_banks", headers,
                          {"context_type": "Course", "context_id": cid}):
        if b["id"] == bank["id"] or b.get("title") != bank.get("title"):
            continue
        qs = qbf._get_all(f"{base}/api/v1/question_banks/{b['id']}/questions", headers)
        if qs and not unmatched(questions, qs, term, new):
            return b
    return None


# --- moving the quizzes ---------------------------------------------------------------

def top_level_order(sequence: list[tuple[str, str]], questions: list[dict],
                    groups: list[dict]) -> list[tuple[str, int]]:
    """The ids of the quiz's top-level items in `sequence`'s order (quiz_sequence):
    its questions outside any group as Canvas lists them (by position), its groups by
    position. Never a question inside a group: Canvas's reorder would take it out of
    its group. Stops if the two readings don't agree."""
    qs = [q for q in questions if not q.get("quiz_group_id")]
    gs = sorted(groups, key=lambda g: (g.get("position") is None, g.get("position") or 0))
    kinds = [k for k, _n in sequence]
    if kinds.count("question") != len(qs) or kinds.count("group") != len(gs):
        raise Stop("Canvas's export of a quiz and its list of questions don't agree, so "
                   "its order wasn't changed.")
    next_q, next_g = iter(qs), iter(gs)
    out = []
    for kind, name in sequence:
        x = next(next_q if kind == "question" else next_g)
        shown = x.get("question_name" if kind == "question" else "name") or ""
        if shown and name and shown != name:
            raise Stop(f'Canvas\'s export of a quiz lists "{name}" where its list has '
                       f'"{shown}", so its order wasn\'t changed.')
        out.append((kind, x["id"]))
    return out


def _same_group(a: dict, b: dict) -> bool:
    def key(g: dict) -> tuple:
        return (g.get("name") or "", int(g.get("pick_count") or 1),
                float(g.get("question_points") or 0))
    return key(a) == key(b)


def _add_group(qurl: str, headers: dict, g: dict, new_bank: int, known: set) -> dict:
    """Make group `g` again, drawing from the new bank. A cut reply is settled by
    reading the quiz's groups back; it's never sent twice."""
    def look() -> dict | None:
        return next((x for x in qbf._get_all(f"{qurl}/groups", headers, key="quiz_groups")
                     if x["id"] not in known and _same_group(x, g)
                     and x.get("assessment_question_bank_id") == new_bank), None)
    try:
        made = _call("POST", f"{qurl}/groups", headers, data={
            "quiz_groups[][name]": g.get("name") or "",
            "quiz_groups[][pick_count]": str(g.get("pick_count") or 1),
            "quiz_groups[][question_points]": str(g.get("question_points") or 0),
            "quiz_groups[][assessment_question_bank_id]": str(new_bank)}).json()
    except _cr.UnsureWrite:
        found = _cr.settle(look)
        if not found:
            raise
        return found
    got = (made.get("quiz_groups") or [made])[0] if isinstance(made, dict) else {}
    if isinstance(got, dict) and got.get("id"):
        return got
    found = look()
    if not found:
        raise Stop("Canvas answered adding a group without saying which group it made.")
    return found


def move_quiz(api: str, headers: dict, quiz: dict, old_bank: int, new_bank: int,
              log) -> None:
    """Give each of the quiz's groups drawing from the old bank a twin drawing from the
    new one, in its place, then read the quiz back. `log` gets each step as it lands,
    so a stop partway says what's done. A twin an earlier, stopped run already added is
    used, not added again."""
    title, qurl = quiz.get("title"), f"{api}/quizzes/{quiz['id']}"
    groups = qbf._get_all(f"{qurl}/groups", headers, key="quiz_groups")
    questions = qbf._get_all(f"{qurl}/questions", headers)
    olds = [g for g in groups if g.get("assessment_question_bank_id") == old_bank]
    if not olds:
        return
    twins = [g for g in groups if g.get("assessment_question_bank_id") == new_bank]
    if any(not q.get("quiz_group_id") for q in questions):
        sequence = quiz_sequence(api, headers, quiz["id"])
    else:  # groups only: their positions are Canvas's own
        sequence = [("group", g.get("name") or "") for g in sorted(
            groups, key=lambda g: (g.get("position") is None, g.get("position") or 0))]
    order = top_level_order(sequence, questions, groups)
    for g in olds:
        twin = next((x for x in twins if _same_group(x, g)), None)
        if twin:
            twins.remove(twin)
        else:
            twin = _add_group(qurl, headers, g, new_bank, {x["id"] for x in groups})
            log(f'Added group "{g.get("name")}" drawing from the new bank to quiz "{title}".')
        _call("DELETE", f"{qurl}/groups/{g['id']}", headers)
        log(f'Removed the old group "{g.get("name")}" from quiz "{title}".')
        # The twin takes the old group's place; one an earlier run added leaves its own.
        order = [("group", twin["id"]) if e == ("group", g["id"]) else e
                 for e in order if e != ("group", twin["id"])]
        pairs: list[tuple[str, str]] = []
        for kind, i in order:
            pairs += [("order[][id]", str(i)), ("order[][type]", kind)]
        # The same order sent twice is the same order, so a cut reply may be resent.
        _cr.request("POST", f"{qurl}/reorder", headers=headers, data=pairs,
                    timeout=_TIMEOUT, client=requests, safe_to_repeat=True
                    ).raise_for_status()
    after = qbf._get_all(f"{qurl}/groups", headers, key="quiz_groups")
    where = {("group", x["id"]): x.get("position") for x in after}
    if (any(x.get("assessment_question_bank_id") == old_bank for x in after)
            or any(where.get(e, n) != n for n, e in enumerate(order, 1)
                   if e[0] == "group")):
        raise Stop(f'Quiz "{title}" doesn\'t read back as moved; check its question '
                   f"groups in Canvas: {qurl.replace('/api/v1', '')}/edit")
    if olds:
        log(f'Quiz "{title}" now draws from the new bank, each group in its place.')


class LeftUnpublished(Stop):
    """A quiz unpublished to rebuild it may not be published again."""


def rebuild(api: str, headers: dict, quiz: dict) -> bool | None:
    """Unpublish and publish a quiz no student has taken (L57); see _quiz_rebuild."""
    return _quiz_rebuild.rebuild(api, headers, quiz, LeftUnpublished)


# --- the plan -------------------------------------------------------------------------

def plan(bank: dict, questions: list[dict], quizzes: list[dict], term: str, new: str,
         earlier: dict | None = None) -> dict:
    def drawing_from(bank_id: int) -> list[dict]:
        return [qz for qz in quizzes if any(g.get("assessment_question_bank_id") == bank_id
                                            for g in qz.get("groups") or [])]
    hits = [(q, qbf.changes(term, new, q)) for q in questions]
    moving = drawing_from(bank["id"])
    already = [qz for qz in drawing_from(earlier["id"]) if qz not in moving] if earlier else []
    return {"bank": bank, "questions": questions, "hits": [(q, c) for q, c in hits if c],
            "quizzes": moving, "already": already, "earlier": earlier}


def _fate(qz: dict) -> str:
    if not qz.get("published"):
        return "it's unpublished, so nothing more is needed"
    if qz.get("can_unpublish"):
        return ("then unpublished and published again so students get it (no student has "
                "taken it); any other change to it not yet published reaches students too")
    return ("students have taken it, so you'll open it in Canvas and click Save before "
            "students get the change")


def describe(p: dict, base: str, cid: str) -> str:
    b = p["bank"]
    lines = [f'Question bank "{b.get("title")}" ({len(p["questions"])} question(s)):']
    for q, cs in p["hits"]:
        lines.append(f'  Question "{qbf._name(q)}":')
        for c in cs:
            lines.append(f'    In {c["where"]}: "{c["before"]}"\n      becomes "{c["after"]}"')
    if p["earlier"]:
        lines.append(f'An earlier run already imported a bank "{b.get("title")}" with these '
                     f'changes ({qbf.bank_link(p["earlier"], base, cid)}); the quizzes are '
                     "moved to it, and nothing is imported again.")
    else:
        lines.append(f'A new bank named "{b.get("title")}" gets every question, with these '
                     "changes; the old bank stays until you delete it.")
    if not p["quizzes"] and not p["already"]:
        lines.append("No Classic Quiz in this course draws from this bank, so no quiz is "
                     "moved.")
    for qz in p["quizzes"]:
        lines.append(f'  Quiz "{qz.get("title")}": moved to the new bank; {_fate(qz)}.')
    for qz in p["already"]:
        lines.append(f'  Quiz "{qz.get("title")}": already moved by an earlier run; '
                     f"{_fate(qz)}.")
    return "\n".join(lines)


def _why(e: Exception) -> str:
    if isinstance(e, Stop):
        return str(e)
    if isinstance(e, _cr.UnsureWrite):
        return ("the connection dropped while Canvas was adding something, so it wasn't "
                "sent again")
    if isinstance(e, requests.HTTPError):
        status = getattr(e.response, "status_code", None)
        return f"Canvas refused a step (HTTP {status})"
    if isinstance(e, requests.RequestException):
        return "the connection to Canvas dropped"
    return f"Canvas answered in a way this tool doesn't expect ({type(e).__name__}: {e})"


def _kept_by_course_folder(bank_id: int) -> str | None:
    """The course folder's file for this bank, if a refresh keeps one (#1002)."""
    try:
        index = json.loads(INDEX_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    for fp, m in (index.get("question_banks") or {}).items():
        if isinstance(m, dict) and m.get("canvas_bank_id") == bank_id:
            return fp
    return None


def main(argv: list[str] | None = None) -> int:
    force_utf8_console()
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--version", action="version", version=f"canvas-toolbox {__version__}")
    ap.add_argument("--bank-id", type=int, required=True, help="the question bank's id")
    ap.add_argument("--find", required=True, help="the text to replace, capitals ignored")
    ap.add_argument("--replace-with", required=True, metavar="NEW", help="the new text")
    add_write_flag(ap, "--apply", action="store_true",
                   help="change Canvas (without it, only shows what would change)")
    ap.add_argument("--allow-enrolled", action="store_true",
                    help="change a course with students: after a plain yes to the "
                         "question the preview prints, for this change only")
    ap.add_argument("--course-id", default=None, help="defaults to $CANVAS_COURSE_ID")
    args = ap.parse_args(argv)
    term, new = args.find.strip(), args.replace_with
    if not term:
        print("⛔ --find needs some text to replace.", file=sys.stderr)
        return 2
    # Text, not markup: a tag or an entity would be put in as text students read
    # literally. A link's address is text, so a link is changed by its address.
    if re.search(r"[<>]", term + new) or re.search(r"&(#\d+|#x[0-9a-f]+|\w+);", new, re.I):
        print("⛔ Give the text to replace as a student reads it, without HTML tags or "
              "codes like &nbsp;. To change a link, give its address (old.csv → new.csv).",
              file=sys.stderr)
        return 2
    kept = _kept_by_course_folder(args.bank_id)
    if kept:
        print(f"⛔ This course folder keeps that bank in a file ({kept}), so it isn't changed "
              "here: the file would no longer match Canvas. Make the change in that file "
              "and update Canvas from it.", file=sys.stderr)
        return 2
    tok, env_cid, base = _env_canvas()
    cid = args.course_id or env_cid
    if not (tok and base and cid):
        print("⛔ Which course? This course folder's settings don't name one for this tool, "
              "so nothing was changed. Name the course with --course-id (often the Master "
              "course). (CANVAS_COURSE_ID; the token and address come from "
              "cb_enter_token.py --popup.)", file=sys.stderr)
        return 2
    headers = {"Authorization": f"Bearer {tok}"}
    api = f"{base}/api/v1/courses/{cid}"
    guard_enforce(base, headers, cid, mode="write" if args.apply else "preview",
                  allow_override=args.allow_enrolled)
    try:
        bank = _call("GET", f"{base}/api/v1/question_banks/{args.bank_id}", headers).json()
        if bank.get("context_type") != "Course" or str(bank.get("context_id")) != str(cid):
            print("⛔ That question bank isn't this course's own, so it isn't changed here.",
                  file=sys.stderr)
            return 2
        questions = qbf._get_all(f"{base}/api/v1/question_banks/{args.bank_id}/questions",
                                 headers)
        # The quiz list carries published and can_unpublish (no student has taken it).
        quizzes, groups_ok = qbf.read_quizzes(base, headers, cid)
        earlier = earlier_copy(base, headers, cid, bank, questions, term, new)
    except requests.RequestException as e:
        print(f"⛔ Canvas couldn't be read ({_cr.why_unread(e)}), so nothing was changed. "
              f"{_cr.next_step(e)}", file=sys.stderr)
        return 2
    if not groups_ok:
        print("⛔ This Canvas doesn't list a quiz's question groups, so the quizzes drawing "
              "from the bank can't be found, and nothing was changed.", file=sys.stderr)
        return 2
    p = plan(bank, questions, quizzes, term, new, earlier)
    if not p["hits"]:
        print(f'"{term}" isn\'t in any question of bank "{bank.get("title")}"; '
              "nothing to change.")
        return 2
    print(describe(p, base, cid))
    if not args.apply:
        print("\nNothing was changed. Run again with --apply to do this.")
        return 0
    banks_url = f"{base}/api/v1/question_banks"
    return _apply(
        p, api, base, cid, headers,
        build=lambda: corrected_package(export_bank(api, headers, bank["id"]), term, new,
                                        len(p["hits"])),
        check=lambda nb: [qbf._name(q) for q in unmatched(
            p["questions"], qbf._get_all(f"{banks_url}/{nb['id']}/questions", headers),
            term, new)])


def _apply(p: dict, api: str, base: str, cid: str, headers: dict, build, check) -> int:
    """Import the bank `build()` makes, check it with `check(new bank)` (the names of
    questions that don't read as expected), move the quizzes and rebuild them. Shared
    by this tool and a course folder's bank file (#1002); `p["new_bank"]` is set once
    the new bank is in Canvas and read back."""
    bank = p["bank"]
    banks_url = f"{base}/api/v1/question_banks"
    done: list[str] = []
    to_save: list[dict] = []
    p["to_save"] = to_save  # for a caller's own end-of-run list (#1002)
    left = p["quizzes"] + p["already"]  # not yet finished
    unsure = ""     # what may or may not have happened, if the run stops now
    current: dict | None = None  # the quiz being moved
    ready = False   # the corrected bank is in Canvas and read back
    try:
        nb = p["earlier"]
        if nb:
            done.append("Used the corrected bank an earlier run imported "
                        f"({qbf.bank_link(nb, base, cid)}); nothing was imported again.")
        else:
            before = {b["id"] for b in qbf._get_all(
                banks_url, headers, {"context_type": "Course", "context_id": cid})}
            data = build()
            unsure = (f'Canvas may still finish importing the corrected bank as a new bank '
                      f'named "{bank.get("title")}". Look in the course\'s question banks: '
                      f"{base}/courses/{cid}/question_banks")
            issues = import_package(api, headers, data,
                                    f"question-bank-{bank['id']}-fixed.imscc")
            made = [b for b in qbf._get_all(banks_url, headers,
                                            {"context_type": "Course", "context_id": cid})
                    if b["id"] not in before and b.get("title") == bank.get("title")]
            if len(made) != 1:
                raise Stop(f"Canvas's import finished, but {len(made)} new bank(s) named "
                           f'"{bank.get("title")}" turned up, so no quiz was moved.')
            nb, unsure = made[0], ""
            done.append(f'Imported the corrected bank as a new bank "{nb.get("title")}" '
                        f"({qbf.bank_link(nb, base, cid)}).")
            for i in issues:
                done.append(f"  Canvas said about the import: {i}")
            missing = check(nb)
            if missing:
                raise Stop("The new bank doesn't read as expected for: "
                           + ", ".join(f'"{n}"' for n in missing)
                           + ". No quiz was moved; delete the new bank in Canvas "
                           f"({qbf.bank_link(nb, base, cid)}) once you've looked.")
        ready = True
        p["new_bank"] = nb
        for qz in list(left):
            current = qz
            link = f"{base}/courses/{cid}/quizzes/{qz['id']}/edit"
            unsure = (f'Quiz "{qz.get("title")}" was being moved when the run stopped; '
                      f"check its question groups in Canvas: {link}")
            move_quiz(api, headers, qz, bank["id"], nb["id"], done.append)
            unsure = ""
            if qz.get("published") and qz.get("can_unpublish"):
                rebuilt = rebuild(api, headers, qz)
                if rebuilt:
                    done.append(f'Published "{qz.get("title")}" again so students get it.')
                elif rebuilt is None:
                    done.append(f'"{qz.get("title")}" wasn\'t published again, because Canvas couldn\'t '
                                "be read to check who it's assigned to, so it needs saving in Canvas.")
                    to_save.append(qz)
                else:
                    done.append(f'Canvas wouldn\'t unpublish "{qz.get("title")}" (a student '
                                "may have started it), so it needs saving in Canvas.")
                    to_save.append(qz)
            elif qz.get("published"):
                to_save.append(qz)
            left.remove(qz)
            current = None
    except Exception as e:  # noqa: BLE001 - every stop is reported: done, unsure, not done
        if isinstance(e, LeftUnpublished):
            print(f"\n⛔ {e}")
            p["left_unpublished"] = (current, str(e))
        print("\nDone:" if done else "\nNothing was done.")
        for d in done:
            print(f"  {d}")
        if unsure:
            print(f"Unsure: {unsure}")
            p["unsure"] = unsure
        rest = [qz for qz in left if qz is not current or not unsure]
        if rest:
            print("Not done: " + ", ".join(f'quiz "{qz.get("title")}"' for qz in rest))
        print(f"⛔ Stopped: {_why(e)}.")
        if to_save:
            print("Moved quizzes students have taken still need saving in Canvas: "
                  + "; ".join(f"{qz.get('title')}: {base}/courses/{cid}/quizzes/{qz['id']}"
                              "/edit" for qz in to_save))
        if ready:
            print("Running this again picks up where it stopped: it uses the corrected bank "
                  "already imported and any group already added. Don't delete the old bank "
                  "yet.")
        return 1
    print("\nDone:")
    for d in done:
        print(f"  {d}")
    old = qbf.bank_link(bank, base, cid)
    if to_save:
        print("\nStudents have taken these quizzes, so Canvas keeps giving them each quiz "
              "as it was last saved (L57). Open each in Canvas and click Save to give them "
              "the new bank:")
        for qz in to_save:
            print(f"  {qz.get('title')}: {base}/courses/{cid}/quizzes/{qz['id']}/edit")
        print(f"Only after that, delete the old bank in Canvas: {old}")
    elif p["quizzes"] or p["already"]:
        print("Every Classic Quiz in this course now draws from the new bank. Delete the old "
              f"one in Canvas: {old}")
    else:
        print("No Classic Quiz in this course draws from the old bank; delete it in Canvas "
              f"when you no longer need it: {old}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

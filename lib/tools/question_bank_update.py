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
     it picks, points, place in the quiz) drawing from the new one.
  5. A published quiz gives students a saved copy (L57). One no student has taken is
     unpublished and published again so it's rebuilt; one students have taken must be
     opened in Canvas and saved, and the old bank kept until then.

The old bank stays in Canvas (no API deletes one); the run ends with which quizzes to
save and the old bank's link, to delete once they're saved.

The guided fix (`question_bank_find --replace-with`, a change made once in the bank in
Canvas) needs no saving at all; use this when the instructor asks for it to be done
for them.

  uv run python lib/tools/question_bank_update.py --bank-id 9 --find "old.csv" --replace-with "new.csv"
  uv run python lib/tools/question_bank_update.py --bank-id 9 --find "old.csv" --replace-with "new.csv" --apply

Without --apply it only shows what would change. An enrolled course also needs
--allow-enrolled, only on the instructor's say-so for this course.

EXIT CODES
  0  shown, or done             1  stopped partway: what was and wasn't done is printed
  2  nothing to do, a wrong ask, or Canvas couldn't be read before anything changed
"""
from __future__ import annotations

import argparse
import html
import io
import re
import sys
import time
import zipfile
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
            raise Stop(f"Canvas's {'export' if 'export' in url else 'import'} "
                       f"{'failed' if state in failed else 'took too long'} ({state}).")
        sleep(3)
        waited += 3


def export_bank(api: str, headers: dict, bank_id: int, sleep=time.sleep) -> bytes:
    """Canvas's own export of this one bank (a course file holding only it)."""
    e = _call("POST", f"{api}/content_exports", headers, data={
        "export_type": "common_cartridge", "skip_notifications": "true",
        "select[assessment_question_banks][]": str(bank_id)}).json()
    got = _wait(f"{api}/content_exports/{e['id']}", headers, ("exported",), ("failed",),
                sleep)
    url = (got.get("attachment") or {}).get("url")
    if not url:
        raise Stop("Canvas's export of the bank has no file to download.")
    return _call("GET", url, headers).content


def import_package(api: str, headers: dict, data: bytes, name: str,
                   sleep=time.sleep) -> list[str]:
    """Import the course file; returns Canvas's warnings about it."""
    m = _call("POST", f"{api}/content_migrations", headers, data={
        "migration_type": "canvas_cartridge_importer", "pre_attachment[name]": name,
        "pre_attachment[size]": str(len(data))}).json()
    pa = m["pre_attachment"]
    up = _cr.request("POST", pa["upload_url"], data=pa.get("upload_params") or {},
                     files={"file": (name, data)}, timeout=_TIMEOUT, client=requests,
                     allow_redirects=False)
    if up.status_code in (301, 302, 303) and up.headers.get("Location"):
        _call("GET", up.headers["Location"], headers)
    elif up.status_code >= 400:
        raise Stop(f"Canvas didn't take the corrected bank's file (HTTP {up.status_code}).")
    _wait(f"{api}/content_migrations/{m['id']}", headers, ("completed",),
          ("failed", "pre_process_error"), sleep)
    issues = qbf._get_all(f"{api}/content_migrations/{m['id']}/migration_issues", headers)
    return [str(i.get("description") or "") for i in issues]


# --- the corrected copy ---------------------------------------------------------------

_MATTEXT = re.compile(r"(<mattext\b([^>]*)>)(.*?)(</mattext>)", re.S)
_ITEM_TITLE = re.compile(r'(<item\b[^>]*?\btitle=")([^"]*)(")')
_ITEM = re.compile(r"<item\b.*?</item>", re.S)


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

        def title(t: re.Match) -> str:
            nonlocal total
            out, n = _replace_text(_xml_unescape(t.group(2), _XML_ENTITIES), False, term, new)
            if not n:
                return t.group(0)
            total += n
            return t.group(1) + _xml_escape(out, {'"': "&quot;"}) + t.group(3)

        body = _MATTEXT.sub(text, _ITEM_TITLE.sub(title, m.group(0), count=1))
        if total > before:
            changed_items += 1
        return body

    return _ITEM.sub(item, xml), total, changed_items


def corrected_package(data: bytes, term: str, new: str, expect_questions: int) -> bytes:
    """Canvas's export of the bank, with the text replaced. Stops if the export holds
    anything but the one bank, or the replacements don't reach exactly the questions
    the text is in."""
    src = zipfile.ZipFile(io.BytesIO(data))
    names = [n for n in src.namelist() if not n.endswith("/")]
    banks = [n for n in names if n.startswith("non_cc_assessments/") and n.endswith(".qti")]
    other = [n for n in names if n not in banks and n != "imsmanifest.xml"
             and not n.startswith("course_settings/")]
    if len(banks) != 1 or other:
        raise Stop("Canvas's export held more than the one bank, so nothing was imported.")
    xml = src.read(banks[0]).decode("utf-8")
    if "<objectbank" not in xml:
        raise Stop("Canvas's export of the bank has no bank in it, so nothing was imported.")
    fixed, n, items = edit_bank_xml(xml, term, new)
    if items != expect_questions:
        raise Stop(f'"{term}" was replaced in {items} question(s) of the exported bank, but '
                   f"it's in {expect_questions} of the bank's questions, so nothing was "
                   "imported. A question's text may be stored differently in the export.")
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for info in src.infolist():
            z.writestr(info, fixed.encode("utf-8") if info.filename == banks[0]
                       else src.read(info.filename))
    return out.getvalue()


# --- reading the new bank back --------------------------------------------------------

def _shown(value) -> str:
    """Text as a student reads it, ignoring a wrapping <div>/<p> and spacing (Canvas's
    import drops a lone wrapping <p>: L56)."""
    s = html.unescape(str(value or "")).replace("\xa0", " ")
    s = re.sub(r"\s+", " ", s).strip()
    while True:
        m = re.fullmatch(r"<(div|p)>(.*)</\1>", s, re.S)
        if not m or re.search(rf"</?{m.group(1)}\b", m.group(2)):
            return s
        s = m.group(2).strip()


def _sub(value, term: str, new: str) -> str:
    return re.sub(re.escape(term), new.replace("\\", "\\\\"), _shown(value), flags=re.I)


def _answer_view(a: dict) -> tuple:
    return (_shown(a.get("html") or a.get("text")), float(a.get("weight") or 0),
            _shown(a.get("comments_html") or a.get("comments")),
            _shown(a.get("left")), _shown(a.get("right")))


def expected(q: dict, term: str, new: str) -> tuple:
    """What a question should read in the new bank."""
    ans = tuple((_sub(a.get("html") or a.get("text"), term, new), float(a.get("weight") or 0),
                 _sub(a.get("comments_html") or a.get("comments"), term, new),
                 _sub(a.get("left"), term, new), _sub(a.get("right"), term, new))
                for a in q.get("answers") or [])
    return (q.get("question_type"), _sub(q.get("question_name"), term, new),
            float(q.get("points_possible") or 0), _sub(q.get("question_text"), term, new),
            *(_sub(q.get(k) or q.get(k[:-5]), term, new) for k in
              ("correct_comments_html", "incorrect_comments_html", "neutral_comments_html")),
            ans)


def actual(q: dict) -> tuple:
    return (q.get("question_type"), _shown(q.get("question_name")),
            float(q.get("points_possible") or 0), _shown(q.get("question_text")),
            *(_shown(q.get(k) or q.get(k[:-5])) for k in
              ("correct_comments_html", "incorrect_comments_html", "neutral_comments_html")),
            tuple(_answer_view(a) for a in q.get("answers") or []))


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


# --- moving the quizzes ---------------------------------------------------------------

def top_level_order(questions: list[dict], groups: list[dict]) -> list[tuple[str, int]]:
    """The quiz's top-level items as Canvas orders them (no position last): its own
    questions outside any group, and its groups. Never a question inside a group:
    Canvas's reorder would take it out of its group."""
    items = [("question", q["id"], q.get("position")) for q in questions
             if not q.get("quiz_group_id")]
    items += [("group", g["id"], g.get("position")) for g in groups]
    items.sort(key=lambda i: (i[2] is None, i[2] or 0))
    return [(kind, i) for kind, i, _p in items]


def move_quiz(api: str, headers: dict, quiz: dict, old_bank: int, new_bank: int) -> int:
    """Give each of the quiz's groups drawing from the old bank a copy drawing from the
    new one, in its place; returns how many groups moved."""
    qurl = f"{api}/quizzes/{quiz['id']}"
    groups = qbf._get_all(f"{qurl}/groups", headers, key="quiz_groups")
    moved = 0
    for g in [g for g in groups if g.get("assessment_question_bank_id") == old_bank]:
        made = _call("POST", f"{qurl}/groups", headers, data={
            "quiz_groups[][name]": g.get("name") or "",
            "quiz_groups[][pick_count]": str(g.get("pick_count") or 1),
            "quiz_groups[][question_points]": str(g.get("question_points") or 0),
            "quiz_groups[][assessment_question_bank_id]": str(new_bank)}).json()
        new_group = (made.get("quiz_groups") or [made])[0]
        order = top_level_order(qbf._get_all(f"{qurl}/questions", headers),
                                [x for x in groups if x["id"] != g["id"]] + [
                                    {**new_group, "position": g.get("position")}])
        _call("DELETE", f"{qurl}/groups/{g['id']}", headers)
        pairs: list[tuple[str, str]] = []
        for kind, i in order:
            pairs += [("order[][id]", str(i)), ("order[][type]", kind)]
        _call("POST", f"{qurl}/reorder", headers, data=pairs)
        groups = [x for x in groups if x["id"] != g["id"]] + [new_group]
        moved += 1
    return moved


class LeftUnpublished(Stop):
    """A quiz was unpublished to rebuild it and couldn't be published again."""


def rebuild(api: str, headers: dict, quiz: dict) -> bool:
    """Unpublish and publish a quiz no student has taken, so students get the moved
    groups (L57: Canvas rebuilds a quiz's saved copy only then, and the API doesn't
    report unpublished changes, so each step's answer is what's checked). False if
    Canvas wouldn't unpublish it (a student started it meanwhile): it stays published
    and needs saving in Canvas. Raises LeftUnpublished if it couldn't be published
    again, which the run reports first."""
    url = f"{api}/quizzes/{quiz['id']}"
    try:
        off = _call("PUT", url, headers, data={"quiz[published]": "false"}).json()
    except requests.HTTPError:
        off = {"published": True}
    if off.get("published"):
        return False
    for _attempt in range(2):
        try:
            if _call("PUT", url, headers, data={"quiz[published]": "true"}).json().get(
                    "published"):
                return True
        except (requests.RequestException, _cr.UnsureWrite):
            pass
    raise LeftUnpublished(
        f'Quiz "{quiz.get("title")}" was unpublished to rebuild it and Canvas wouldn\'t '
        f"publish it again, so students can't see it now. Publish it in Canvas right "
        f"away: {url.replace('/api/v1', '')}")


# --- the plan -------------------------------------------------------------------------

def plan(bank: dict, questions: list[dict], quizzes: list[dict], term: str,
         new: str) -> dict:
    hits = [(q, qbf.changes(term, new, q)) for q in questions]
    drawing = [qz for qz in quizzes for g in qz.get("groups") or []
               if g.get("assessment_question_bank_id") == bank["id"]]
    drawing = list({qz["id"]: qz for qz in drawing}.values())
    return {"bank": bank, "questions": questions, "hits": [(q, c) for q, c in hits if c],
            "quizzes": drawing}


def describe(p: dict, base: str, cid: str) -> str:
    b = p["bank"]
    lines = [f'Question bank "{b.get("title")}" ({len(p["questions"])} question(s)):']
    for q, cs in p["hits"]:
        lines.append(f'  Question "{qbf._name(q)}":')
        for c in cs:
            lines.append(f'    In {c["where"]}: "{c["before"]}"\n      becomes "{c["after"]}"')
    lines.append(f'A new bank named "{b.get("title")}" gets every question, with these '
                 "changes; the old bank stays until you delete it.")
    if not p["quizzes"]:
        lines.append("No Classic Quiz draws from this bank, so no quiz is moved.")
    for qz in p["quizzes"]:
        if not qz.get("published"):
            what = "moved to the new bank (it's unpublished, so nothing more is needed)"
        elif qz.get("can_unpublish"):
            what = ("moved to the new bank, then unpublished and published again so "
                    "students get it (no student has taken it)")
        else:
            what = ("moved to the new bank; students have taken it, so you'll open it in "
                    "Canvas and click Save before students get the change")
        lines.append(f'  Quiz "{qz.get("title")}": {what}.')
    return "\n".join(lines)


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
                    help="an enrolled course, only on the instructor's say-so")
    ap.add_argument("--course-id", default=None, help="defaults to $CANVAS_COURSE_ID")
    args = ap.parse_args(argv)
    term, new = args.find.strip(), args.replace_with
    if not term:
        print("⛔ --find needs some text to replace.", file=sys.stderr)
        return 2
    tok, env_cid, base = _env_canvas()
    cid = args.course_id or env_cid
    if not (tok and base and cid):
        print("⛔ set CANVAS_API_TOKEN, CANVAS_BASE_URL, CANVAS_COURSE_ID (or --course-id).",
              file=sys.stderr)
        return 2
    headers = {"Authorization": f"Bearer {tok}"}
    api = f"{base}/api/v1/courses/{cid}"
    guard_enforce(base, headers, cid, mode="write" if args.apply else "read",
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
    except requests.RequestException as e:
        status = getattr(getattr(e, "response", None), "status_code", None)
        print(f"⛔ Canvas couldn't be read ({f'HTTP {status}' if status else 'no connection'}),"
              " so nothing was changed. Try again in a minute.", file=sys.stderr)
        return 2
    if not groups_ok:
        print("⛔ This Canvas doesn't list a quiz's question groups, so the quizzes drawing "
              "from the bank can't be found, and nothing was changed.", file=sys.stderr)
        return 2
    p = plan(bank, questions, quizzes, term, new)
    if not p["hits"]:
        print(f'"{term}" isn\'t in any question of bank "{bank.get("title")}"; '
              "nothing to change.")
        return 2
    print(describe(p, base, cid))
    if not args.apply:
        print("\nNothing was changed. Run again with --apply to do this.")
        return 0

    done: list[str] = []
    to_save: list[dict] = []
    try:
        before = {b["id"] for b in qbf._get_all(f"{base}/api/v1/question_banks", headers,
                                                {"context_type": "Course", "context_id": cid})}
        data = corrected_package(export_bank(api, headers, bank["id"]), term, new,
                                 len(p["hits"]))
        issues = import_package(api, headers, data, f"question-bank-{bank['id']}-fixed.imscc")
        made = [b for b in qbf._get_all(f"{base}/api/v1/question_banks", headers,
                                        {"context_type": "Course", "context_id": cid})
                if b["id"] not in before and b.get("title") == bank.get("title")]
        if len(made) != 1:
            raise Stop(f"Canvas's import finished, but {len(made)} new bank(s) named "
                       f'"{bank.get("title")}" turned up, so no quiz was moved.')
        nb = made[0]
        done.append(f'Imported the corrected bank as a new bank "{nb.get("title")}" '
                    f"({bank_link(nb, base, cid)}).")
        for i in issues:
            done.append(f"  Canvas said about the import: {i}")
        new_qs = qbf._get_all(f"{base}/api/v1/question_banks/{nb['id']}/questions", headers)
        missing = unmatched(questions, new_qs, term, new)
        if missing:
            raise Stop("The new bank doesn't read as expected for: "
                       + ", ".join(f'"{qbf._name(q)}"' for q in missing)
                       + ". No quiz was moved; delete the new bank in Canvas "
                       f"({bank_link(nb, base, cid)}) once you've looked.")
        for qz in p["quizzes"]:
            n = move_quiz(api, headers, qz, bank["id"], nb["id"])
            done.append(f'Moved {n} question group(s) in quiz "{qz.get("title")}" to the '
                        "new bank.")
            if qz.get("published") and qz.get("can_unpublish"):
                ok = rebuild(api, headers, qz)
                done.append(f'  Published "{qz.get("title")}" again so students get it.'
                            if ok else f'  Canvas wouldn\'t unpublish "{qz.get("title")}" '
                            "(a student may have started it), so it needs saving in Canvas.")
                if not ok:
                    to_save.append(qz)
            elif qz.get("published"):
                to_save.append(qz)
    except (Stop, requests.RequestException, _cr.UnsureWrite) as e:
        if isinstance(e, LeftUnpublished):
            print(f"\n⛔ {e}")
        print("\nDone:" if done else "\nNothing was done.")
        for d in done:
            print(f"  {d}")
        why = str(e) if isinstance(e, Stop) else (
            "Canvas may or may not have taken the last change; it wasn't sent again"
            if isinstance(e, _cr.UnsureWrite) else
            f"Canvas didn't answer ({type(e).__name__})")
        print(f"⛔ Stopped: {why}. Read Canvas back before running this again.")
        if to_save:
            print("Moved quizzes that students have taken still need saving in Canvas: "
                  + "; ".join(f"{qz.get('title')}: {base}/courses/{cid}/quizzes/{qz['id']}/edit"
                              for qz in to_save))
        if any(d.startswith("Moved") for d in done):
            print("Don't delete the old bank yet: some quizzes may still draw from it.")
        return 1
    print("\nDone:")
    for d in done:
        print(f"  {d}")
    if to_save:
        print("\nStudents have taken these quizzes, so Canvas gives them a saved copy (L57). "
              "Open each in Canvas and click Save to give them the new bank:")
        for qz in to_save:
            print(f"  {qz.get('title')}: {base}/courses/{cid}/quizzes/{qz['id']}/edit")
        print(f"Only after that, delete the old bank in Canvas: {bank_link(bank, base, cid)}")
    else:
        print(f"Every quiz now draws from the new bank. Delete the old one in Canvas: "
              f"{bank_link(bank, base, cid)}")
    return 0


def bank_link(b: dict, base: str, cid: str) -> str:
    return qbf.bank_link(b, base, cid)


if __name__ == "__main__":
    raise SystemExit(main())

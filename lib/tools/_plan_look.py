#!/usr/bin/env python3
"""What Canvas holds now for the course-folder files a plan names (#1054). Read-only.

`canvas_change_plan.py` starts this before it sends anything, and again to settle a change
it's unsure of. For each file it answers with the item, a fingerprint of Canvas's version,
whether Canvas already has the file's content, and why the file can't be sent as things
stand. When Canvas already has it, the course folder's index records that.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import _canvas_retry as _cr
import _change_result as _result
import canvas_sync as cs
from _env_loader import force_utf8_console

# Its writer checks it. No "publishes" here: the plan then takes it that it might (#1178).
LATER = {"item": None, "state": None, "there": False, "problem": None}


def _publishes(kind: str, meta: dict, data: dict | None, published, text: str) -> bool:
    """Whether sending this file would publish what students can't see now (#1178). When
    Canvas doesn't say, it counts as publishing, which asks on its own."""
    if kind == "syllabus":
        return False
    if kind in ("Page", "homepage"):
        sends = kind == "homepage" or bool(meta.get("publish")) or meta.get("published", True)
    else:
        sends = bool(meta.get("publish")) or (data or {}).get("published", True)
        published = json.loads(text).get("published")
    return bool(sends) and published is not True


def _found(item: str, text: str, there: bool, changed: bool) -> dict:
    return {"item": item, "state": cs._text_hash(text), "there": there, "publishes": False,
            "problem": "changed_in_canvas" if changed and not there else None}


def _parts(html: str) -> list:
    """Every element and piece of text in order, spacing included (a code sample's counts)."""
    from bs4 import BeautifulSoup, Tag
    return [(len(list(node.parents)), node.name if isinstance(node, Tag) else type(node).__name__,
             node.attrs if isinstance(node, Tag) else str(node))
            for node in BeautifulSoup(html.replace("\r\n", "\n").strip(), "lxml").descendants]


def same_html(ours: str, canvas: str) -> bool:
    """The same HTML, but for the data-api- attributes Canvas adds to links."""
    mine, theirs = _parts(ours), _parts(canvas)
    if len(mine) != len(theirs):
        return False
    for (depth, name, a), (depth2, name2, b) in zip(mine, theirs):
        if isinstance(a, dict) and isinstance(b, dict):
            b = {k: v for k, v in b.items() if k in a or not k.startswith("data-api-")}
        if (depth, name, a) != (depth2, name2, b):
            return False
    return True


def shown(value, *, full: bool = True) -> str:
    """The words HTML shows, with a mark for each image; `full` adds where images and
    links point, which Canvas may rewrite."""
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(str(value or ""), "lxml")
    for img in soup.find_all("img"):
        what = img.get("alt") or img.get("src") or "no description"
        img.replace_with(f" [image: {what}] " if full else " [image] ")
    for link in soup.find_all("a") if full else []:
        link.append(f" [link: {link.get('href')}]")
    return " ".join(soup.get_text(" ").split())


def same_shown(ours: str, canvas: str) -> bool:
    """HTML that shows the same words and images, however Canvas tidied it (#1055)."""
    return shown(ours, full=False) == shown(canvas, full=False)


def same_fields(ours: dict, canvas: dict) -> bool:
    """Whether Canvas has every field the file gives. A field that can't be read counts
    as different, so nothing is called done on a guess."""
    for key, value in ours.items():
        if key not in canvas:
            if key in cs._PEER_REVIEW_FIELDS and not value:
                continue
            return False
        theirs = canvas[key]
        if key.endswith(("_at", "_date")):
            same = cs._norm_dt(value) == cs._norm_dt(theirs)
        elif key in ("description", "message"):
            same = same_html(value or "", theirs or "")
        else:
            same = value == theirs
        if not same:
            return False
    return True


def _with_assign_to(kind: str, meta: dict, text: str) -> dict:
    """Canvas's fields, with the Assign-to cards an update never sends: an edit to those
    in the file isn't in Canvas."""
    return cs._with_cards(json.loads(text), cs._read_assign_to_cards(cs.CANVAS_COURSE_ID),
                          cs._CARD_KINDS[kind], meta["canvas_id"]) or {}


def _item(fp: str, kind: str, meta: dict) -> dict:
    path, texts, changed, known, published = Path(fp), [], False, True, None
    data = cs._file_data(fp)
    for what, recorded in cs._version_checks(kind, meta):
        text = cs._canvas_text(what, meta)
        if text is None:
            return {**LATER, "problem": "canvas_unreachable"}
        texts.append(text)
        if not meta.get(recorded):
            known = False
        elif cs._text_hash(text) != meta[recorded] and not (
                recorded == "canvas_hash" and cs._recorded_before_979(kind, meta, text, data)):
            changed = True
    if kind in ("Page", "homepage"):  # an update of a page also sends whether it's published
        page = cs._get(f"/courses/{cs.CANVAS_COURSE_ID}/" + (
            "front_page" if kind == "homepage" else f"pages/{meta.get('page_url')}"))
        if not isinstance(page, dict):
            return {**LATER, "problem": "canvas_unreachable"}
        published = page.get("published")
        texts.append(str(published))
    untouched = (cs._file_hash(path) == meta.get("hash") and not meta.get("publish")
                 and not cs.newquiz_edited(meta))
    there = untouched and known and not changed
    if not there and kind != "NewQuiz" and not meta.get("publish"):
        there = (same_html(path.read_text(encoding="utf-8"), texts[0])
                 if kind in ("Page", "homepage", "syllabus")
                 else data is not None and same_fields(
                     data, _with_assign_to(kind, meta, texts[0]) if "assign_to" in data
                     else json.loads(texts[0])))
        if kind == "Page" and published != meta.get("published", True):
            there = False
        if there:
            meta["hash"], meta["canvas_hash"] = cs._file_hash(path), cs._text_hash(texts[0])
            cs._mark_recorded(kind, meta)
    item = {"Page": f"page:{meta.get('page_url')}", "homepage": f"page:{meta.get('page_url')}",
            "syllabus": "syllabus"}.get(kind, f"{kind}:{meta.get('canvas_id')}")
    return {**_found(item, "\n".join(texts), there, changed),
            "publishes": _publishes(kind, meta, data, published, texts[0])}


def _course(path: Path, index: dict) -> dict:
    now = cs._canvas_course_now()
    if now is None:
        return {**LATER, "problem": "canvas_unreachable"}
    data, rec = json.loads(path.read_text(encoding="utf-8")), index.get("course") or {}
    edited = cs._course_pushable_hash(path) != index.get("course_hash")
    keys = cs._course_fields_sent(data, edited, cs.scheme_changed(path, index))
    all_keys = cs._course_fields_sent(data, True, True)
    return _found("course", json.dumps({k: now.get(k) for k in all_keys}, sort_keys=True, default=str),
                  # an edit to something an update can't send isn't there
                  all(data[k] == rec.get(k) for k in data if k not in all_keys)
                  and bool(all_keys) and all(cs._course_same(k, data.get(k), now.get(k)) for k in all_keys),
                  any(k in rec and not cs._course_same(k, rec[k], now.get(k)) for k in keys))


def _module(path: Path, entry: dict) -> dict:
    titles = cs._module_titles({})
    mod, _ = cs._canvas_module(entry.get("canvas_id"))
    if titles is None or mod is None:
        return {**LATER, "problem": "canvas_unreachable"}
    raw = json.loads(path.read_text(encoding="utf-8"))
    now, title = cs._canvas_module_settings(mod, titles), cs.module_title(raw)
    return _found(f"module:{entry.get('canvas_id')}", json.dumps(
        # by id: another module's new title isn't a change to this one
        [{**now, "prerequisites": sorted(mod.get("prerequisite_module_ids") or [])}, mod.get("name")],
        sort_keys=True),
                  not cs.settings_differ(cs.module_settings(raw), now)
                  and title in (None, mod.get("name")),
                  cs.module_settings_changed(entry) and now != entry.get("settings"))


def _questions(path: Path, entry: dict) -> dict:
    now = cs._pull_quiz_questions(cs.CANVAS_COURSE_ID, entry.get("canvas_id"))
    if now is None:
        return {**LATER, "problem": "canvas_unreachable"}
    text = json.dumps(now, indent=2, default=str)
    plan = cs._qq.plan(json.loads(path.read_text(encoding="utf-8")), now)
    there = cs._qq.nothing_to_do(plan)
    recorded = entry.get("questions_canvas_hash") if entry.get("questions_format") == cs._qq.FORMAT else None
    return _found(f"questions:{entry.get('canvas_id')}", text,
                  # students not having them yet, or an unconfirmed add, isn't finished
                  there and not any(entry.get(k) for k in (cs._REBUILD_MARK, cs._HIDDEN_MARK,
                                                           "questions_unsure")),
                  bool(recorded) and cs._text_hash(text) != recorded)


def look(target: str, index: dict) -> dict:
    path = Path(target)
    course = cs.COURSE_DIR / "_course.json"
    if cs._names_file(str(course), target) and course.is_file():
        return _course(course, index)
    for entry in index.get("modules") or []:
        if isinstance(entry, dict) and cs._names_file(str(cs.module_file(entry)), target):
            return _module(cs.module_file(entry), entry)
    files = {fp: m for fp, m in index.get("files", {}).items() if isinstance(m, dict)}
    for meta in files.values():
        if meta.get("questions_path") and cs._names_file(meta["questions_path"], target):
            return _questions(path, meta)
    named = [(fp, str(m.get("type")), m) for fp, m in files.items() if m.get("type") in cs._VERSION_CHECKED]
    named += [(m["filepath"], kind, m) for kind in ("homepage", "syllabus")
              for m in [index.get(kind)] if isinstance(m, dict) and m.get("filepath")]
    named = [n for n in named if cs._names_file(n[0], target) and Path(n[0]).is_file()]
    if len(named) != 1:
        return dict(LATER)
    fp, kind, meta = named[0]
    return _item(fp, kind, meta)


def main(targets: list[str]) -> int:
    force_utf8_console()
    cs._check_env()
    cs._course_guard(cs.CANVAS_BASE_URL, cs._headers(), cs.CANVAS_COURSE_ID, "preview",
                     label="CANVAS_COURSE_ID")
    index, before = cs._load_index(), json.dumps(cs._load_index(), default=str)
    seen: dict = {}
    for target in targets:
        try:
            seen[target] = look(target, index)
        except _cr.requests.RequestException:
            break  # Canvas isn't answering: don't wait out every file
        except (OSError, ValueError, KeyError, AttributeError, TypeError):
            seen[target] = dict(LATER)  # a file its writer will explain
    for target in targets:
        seen.setdefault(target, {**LATER, "problem": "canvas_unreachable"})
    if json.dumps(index, default=str) != before:
        cs._save_index(index)
    _result.saw(seen)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

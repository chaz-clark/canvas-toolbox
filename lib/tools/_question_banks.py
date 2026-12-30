"""A Classic question bank's file in the course folder (#1002).

No Canvas API changes a bank's question (L56), so the course folder keeps Canvas's own
export of the bank: its QTI file, `canvas-copy/question_banks/<bank>.bank.xml`, which
the instructor edits. The whole export is kept in `.canvas/`, beside the course folder's index,
so an update can import the edited bank as Canvas wrote it. Canvas exports a bank the
same way each time, so comparing two exports says whether the bank changed in Canvas.
"""
from __future__ import annotations

import html
import io
import re
import uuid
import zipfile
from pathlib import Path
from xml.etree import ElementTree

from _quiz_questions import TYPES

SUFFIX = ".bank.xml"
FOLDER = "question_banks"  # beside question_bank_find --save's search copies
EXPORTS = Path(".canvas/question_banks")  # each bank's whole export

# Import keys, and the id of the course the bank was exported from: they differ
# between courses and between imports, never in what a student sees.
_IDENT = re.compile(r'\bident="[^"]*"')
_CONTEXT = re.compile(r"(<fieldlabel>bank_context_uuid</fieldlabel>\s*<fieldentry>)[^<]*")
_TITLE = re.compile(r"<fieldlabel>bank_title</fieldlabel>\s*<fieldentry>([^<]*)</fieldentry>")


class NotOneBank(ValueError):
    """Canvas's export held no bank, or more than one."""


def bank_xml(export: bytes) -> str:
    """The bank's QTI file from Canvas's export of one bank."""
    z = zipfile.ZipFile(io.BytesIO(export))
    qti = [n for n in z.namelist()
           if n.startswith("non_cc_assessments/") and n.endswith(".qti")]
    if len(qti) != 1:
        raise NotOneBank(f"Canvas's export held {len(qti)} bank files, not one.")
    xml = z.read(qti[0]).decode("utf-8")
    if xml.count("<objectbank") != 1:
        raise NotOneBank("Canvas's export doesn't hold exactly one bank.")
    return xml


_ITEM = re.compile(r"<item\b[^>]*>.*?</item>", re.S)
_ITEM_TITLE = re.compile(r'<item\b[^>]*?\btitle="([^"]*)"')
_MATTEXT = re.compile(r"(<mattext\b[^>]*>)(.*?)(</mattext>)", re.S)
# A setting's number: Canvas's import writes points of 1 back as 1.0 (local Canvas,
# 2026-12-18), so numbers are compared as numbers.
_NUMBER = re.compile(r"(<fieldentry>)(-?\d+(?:\.\d+)?)(</fieldentry>)")


# Canvas adds this list of its own answer numbers; a file written by hand has none (#1115).
_ANSWER_IDS = re.compile(r"<qtimetadatafield>\s*<fieldlabel>original_answer_ids</fieldlabel>\s*"
                         r"<fieldentry>[^<]*</fieldentry>\s*</qtimetadatafield>")


def _shown(text: str) -> str:
    """A text as a student reads it: entities decoded, spacing between tags and a lone
    wrapping <div>/<p> ignored (Canvas's import drops a lone <p>, L56)."""
    s = html.unescape(html.unescape(text)).replace("\xa0", " ").replace("\r\n", "\n")
    s = re.sub(r">\s+<", "><", s).strip()
    while True:
        m = re.fullmatch(r"<(div|p)>(.*)</\1>", s, re.S)
        if not m or re.search(rf"</?{m.group(1)}\b", m.group(2)):
            return s
        s = m.group(2).strip()


def _items(xml: str) -> list[tuple[str, str]]:
    """(title, the question as compared) for each question in the bank file."""
    out = []
    for item in _ITEM.findall(_ANSWER_IDS.sub("", _CONTEXT.sub(r"\1", _IDENT.sub('ident=""', xml)))):
        t = _ITEM_TITLE.search(item)
        body = _MATTEXT.sub(lambda m: m.group(1) + _shown(m.group(2)) + m.group(3), item)
        body = _NUMBER.sub(lambda m: f"{m.group(1)}{float(m.group(2))!r}{m.group(3)}", body)
        body = _ITEM_TITLE.sub("<item", body, count=1)  # compared as its own value
        out.append((html.unescape(t.group(1)) if t else "?", re.sub(r">\s+<", "><", body)))
    return out


def differing(mine: str, canvas: str) -> list[str]:
    """The titles of the questions in `mine` that `canvas` doesn't hold the same; empty
    when every question matches. Import keys and the course exported from are ignored, so
    are a lone wrapping <p>, spacing between tags, and the order: Canvas lists a bank's
    questions by name (#1115)."""
    a, b = _items(mine), _items(canvas)
    left, out = list(b), []
    for q in a:
        if q in left:
            left.remove(q)
        else:
            out.append(q[0])
    if len(b) > len(a):
        out.append(f"{len(b) - len(a)} question(s) fewer than Canvas's")
    return out


def same_bank(a: str, b: str) -> bool:
    """The same questions, apart from import keys, the course exported from, and how a
    text is wrapped and spaced."""
    return not differing(a, b) and name(a) == name(b)


def title(xml: str) -> str | None:
    m = _TITLE.search(xml)
    return m.group(1) if m else None


def name(xml: str) -> str:
    """The bank's name as Canvas shows it."""
    return html.unescape(title(xml) or "").strip()


def export_path(bank_file: Path) -> Path:
    """Where a bank file's whole export is kept, in `.canvas/`."""
    return EXPORTS / (bank_file.name[: -len(SUFFIX)] + ".zip")


# --- A new bank, from a file the instructor writes (#1115) ---------------------------

def new_files(course_dir: Path, index: dict) -> list[str]:
    """Bank files written in the course folder for a bank Canvas doesn't have yet: not
    tracked, and without the mark Canvas puts in every bank it exports, so a file kept
    from another course never becomes a new bank by itself."""
    known = index.get("question_banks") or {}
    out = []
    for f in sorted((course_dir / FOLDER).glob("*" + SUFFIX)):
        if str(f) not in known and "bank_context_uuid" not in f.read_text(encoding="utf-8", errors="replace"):
            out.append(str(f))
    return out


def held(course_dir: Path, index: dict) -> dict:
    """{a bank's Canvas id, or its name: its questions' titles} for every bank file in the
    course folder, so a preview can say what a group draws from."""
    out: dict = {}
    files = {fp: m.get("canvas_bank_id") for fp, m in (index.get("question_banks") or {}).items()}
    for fp, ident in {**files, **dict.fromkeys(new_files(course_dir, index))}.items():
        if Path(fp).exists():
            xml = Path(fp).read_text(encoding="utf-8", errors="replace")
            out[name(xml)] = titles = question_titles(xml)
            if ident is not None:
                out[ident] = titles
    return out


def question_titles(xml: str) -> list[str]:
    return [t for t, _ in _items(xml)]


def describe(xml: str) -> str:
    """A bank in plain words, for a preview."""
    titles = question_titles(xml)
    return f"{name(xml)!r} with {len(titles)} question(s): {', '.join(titles)}"


def problems(xml: str) -> list[str]:
    """Why a written bank file can't be sent, or []."""
    try:
        root = ElementTree.fromstring(xml)
    except ElementTree.ParseError as exc:
        return [f"it isn't valid XML ({exc})"]
    # Forms Canvas may read, but a comparison with its own export wouldn't.
    if "<![CDATA[" in xml or "<!--" in xml or re.search(r"<\w+:|\bident='", xml):
        return ["it uses CDATA, a comment, a tag prefix or single quotes around an ident. Write it "
                "plainly, as Canvas does: escaped text (&lt;p&gt;), no comments, double quotes"]
    if len(root.findall(".//{*}objectbank")) != 1:
        return ["it needs exactly one <objectbank>"]
    if not _KEYED.match(xml, xml.index("<objectbank")):
        return ["its <objectbank> needs an ident"]
    out = [] if name(xml) else ["it has no bank_title"]
    items = root.findall(".//{*}item")
    if not items:
        out.append("it has no questions")
    if len({i.get("ident") for i in items} - {None, ""}) != len(items):
        out.append("each question (<item>) needs an ident of its own")
    for n, i in enumerate(items, 1):
        fields = {(f.findtext("{*}fieldlabel") or "").strip(): (f.findtext("{*}fieldentry") or "").strip()
                  for f in i.iter() if f.tag.endswith("qtimetadatafield")}
        if not i.get("title"):
            out.append(f"question {n} has no title")
        if fields.get("question_type") not in TYPES:
            out.append(f"question {n} needs a question_type Canvas has, such as {TYPES[0]}")
        if not fields.get("points_possible"):
            out.append(f"question {n} needs points_possible")
    return out


_KEYED = re.compile(r'(<(?:objectbank|item)\b[^>]*?\bident=")[^"]*(")')
_MANIFEST = """<?xml version="1.0" encoding="UTF-8"?>
<manifest identifier="new-bank" xmlns="http://www.imsglobal.org/xsd/imsccv1p1/imscp_v1p1">
<metadata><schema>IMS Common Cartridge</schema><schemaversion>1.1.0</schemaversion></metadata>
<organizations/><resources>
<resource identifier="{key}" type="associatedcontent/imscc_xmlv1p1/learning-application-resource" href="{bank}"><file href="{bank}"/></resource>
<resource identifier="settings" type="associatedcontent/imscc_xmlv1p1/learning-application-resource" href="{note}"><file href="{note}"/></resource>
</resources></manifest>"""


def new_package(xml: str) -> bytes:
    """A course file holding only this bank, as Canvas's own export of one would (local
    Canvas, 2026-12-29). The bank and its questions get new import keys: an import updates
    a bank already holding the key (L56). Only the `ident` itself is replaced, since one
    written by hand can be a word used elsewhere in the file."""
    keys = [f"g{uuid.uuid4().hex}" for _ in _KEYED.findall(xml)]
    left = iter(keys)
    xml = _KEYED.sub(lambda m: m.group(1) + next(left) + m.group(2), xml)
    bank, note = f"non_cc_assessments/{keys[0]}.xml.qti", "course_settings/canvas_export.txt"
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("imsmanifest.xml", _MANIFEST.format(key=keys[0], bank=bank, note=note))
        z.writestr(bank, xml)
        z.writestr(note, "A question bank from the course folder\n")
    return out.getvalue()

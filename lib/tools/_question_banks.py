"""A Classic question bank's file in the course folder (#1002).

No Canvas API changes a bank's question (L56), so the course folder keeps Canvas's own
export of the bank: its QTI file, `canvas-copy/question_banks/<bank>.bank.xml`, which
the instructor edits. The whole export is kept in `.canvas/`, beside the course folder's index,
so an update can import the edited bank as Canvas wrote it. Canvas exports a bank the
same way each time, so comparing two exports says whether the bank changed in Canvas.
"""
from __future__ import annotations

import io
import re
import zipfile
from pathlib import Path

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


def same_bank(a: str, b: str) -> bool:
    """The same questions, apart from import keys and the course exported from."""
    def norm(x: str) -> str:
        return _CONTEXT.sub(r"\1", _IDENT.sub('ident=""', x)).strip()
    return norm(a) == norm(b)


def title(xml: str) -> str | None:
    m = _TITLE.search(xml)
    return m.group(1) if m else None


def export_path(bank_file: Path) -> Path:
    """Where a bank file's whole export is kept, in `.canvas/`."""
    return EXPORTS / (bank_file.name[: -len(SUFFIX)] + ".zip")

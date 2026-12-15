"""The cells of the first worksheet of an .xlsx workbook, as rows of text (standard library only)."""
from __future__ import annotations
import io
import re
import zipfile
import xml.etree.ElementTree as ET

from .model import MAX_ROWS, MAX_COLUMNS

NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
MAX_TOTAL = 100 * 1024 * 1024


def _first_sheet(z):
    try:
        sheet = ET.fromstring(z.read("xl/workbook.xml")).find(f"{NS}sheets/{NS}sheet")
        rid = sheet.get(REL + "id")
        for rel in ET.fromstring(z.read("xl/_rels/workbook.xml.rels")):
            if rel.get("Id") == rid:
                target = rel.get("Target").lstrip("/")
                return target if target.startswith("xl/") else "xl/" + target
    except (KeyError, AttributeError, ET.ParseError):
        pass
    return "xl/worksheets/sheet1.xml"


def rows(data: bytes):
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
        if sum(i.file_size for i in z.infolist()) > MAX_TOTAL:
            raise ValueError("the workbook is too large")
        shared = []
        if "xl/sharedStrings.xml" in z.namelist():
            shared = ["".join(t.text or "" for t in si.iter(NS + "t")) for si in ET.fromstring(z.read("xl/sharedStrings.xml"))]
        sheet = ET.fromstring(z.read(_first_sheet(z)))
    except (zipfile.BadZipFile, KeyError, ET.ParseError):
        raise ValueError("this Excel file could not be read; save it as .xlsx or CSV") from None
    out = []
    for row in sheet.iter(NS + "row"):
        line = []
        for c in row.findall(NS + "c"):
            letters = re.match(r"[A-Z]*", c.get("r") or "").group(0)
            at = 0
            for ch in letters:
                at = at * 26 + ord(ch) - 64
            at = at - 1 if letters else len(line)
            if at >= MAX_COLUMNS + 1:
                raise ValueError(f"at most {MAX_COLUMNS} columns")
            kind, v = c.get("t"), c.findtext(NS + "v")
            if kind == "s" and v is not None:
                text = shared[int(v)]
            elif kind == "inlineStr":
                text = "".join(t.text or "" for t in c.iter(NS + "t"))
            elif kind == "e":
                text = ""
            else:
                text = v or ""
            line += [""] * (at - len(line)) + [text]
        if any(cell.strip() for cell in line):
            out.append(line)
        if len(out) > MAX_ROWS + 1:
            raise ValueError(f"at most {MAX_ROWS} rows")
    return out

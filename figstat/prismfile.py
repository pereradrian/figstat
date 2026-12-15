"""Open the data tables of a .prism file (the zip container of newer Prism versions).

document.json lists the data sheets; data/sheets/<id>/sheet.json gives the table type, the data format
and its data sets; data/sets/<id>.json has each data set's title and per-cell marks;
data/tables/<id>/data.csv has no header: row titles (if any), X (if any), then the sub-columns of each
data set in order. Checked against the two sample files of the open-source prism2R project; those have
no excluded values and no contingency, parts-of-whole or multiple-variables table, so those cases are
unverified and the user is told what to check. Analyses and graphs in the file are not read.
"""
from __future__ import annotations
import csv
import io
import json
import zipfile

from .model import Project, MAX_ROWS, MAX_COLUMNS, MAX_SUBCOLUMNS, parse_value

FORMATS = {"y_replicates": None, "y_single": None, "y_sd_n": "SDN", "y_se_n": "SEN", "y_cv_n": "CVN", "y_sd": "SD",
           "y_se": "SE", "y_cv": "CV", "y_plus_minus": "low-high", "y_high_low": "low-high"}
MAX_TOTAL = 200 * 1024 * 1024
NOTE = "Opening .prism files is new: compare the values with your original, especially any you had excluded."
KINDS = (("nest", "nested"), ("xy", "xy"), ("group", "grouped"), ("column", "column"), ("oneway", "column"), ("surviv", "survival"),
         ("contingency", "contingency"), ("part", "parts"), ("multi", "multivar"))


class _Zip:
    def __init__(self, data):
        try:
            self.z = zipfile.ZipFile(io.BytesIO(data))
        except zipfile.BadZipFile:
            raise ValueError("not a .prism file") from None
        if sum(i.file_size for i in self.z.infolist()) > MAX_TOTAL:
            raise ValueError("the file is too large")
        self.names = self.z.namelist()

    def find(self, uid, suffix):
        """The first file ending in `suffix` that lies under a folder (or is a file) called `uid`."""
        for n in self.names:
            parts = n.split("/")
            if n.endswith(suffix) and (uid in parts[:-1] or parts[-1] == uid + suffix):
                return n
        return None

    def json(self, name):
        return json.loads(self.z.read(name).decode("utf-8-sig"))


def loads(data) -> Project:
    z = _Zip(data)
    top = next((n for n in z.names if n.split("/")[-1] == "document.json"), None)
    if top is None:
        raise ValueError("not a .prism file: it has no document.json")
    document = z.json(top)
    proj = Project()
    skipped = []
    for sid in (document.get("sheets") or {}).get("data") or []:
        label = ((document.get("sheetAttributesMap") or {}).get(sid) or {}).get("title") or ""
        before = set(proj.tables)
        try:
            sheet = z.json(z.find(sid, "sheet.json"))
            _table(z, sheet, sheet.get("title") or label or "Data", proj)
        except (KeyError, TypeError, ValueError, AttributeError, IndexError):
            for tid in set(proj.tables) - before:
                proj.tables.pop(tid)
            skipped.append({"id": sid, "type": "not understood", "title": label or sid})
    if not proj.tables:
        raise ValueError("no data table in this file could be read; in Prism, save it as .pzfx and open that")
    proj.file_extra["unmodeled"] = skipped
    proj.file_extra["note"] = NOTE
    return proj


def _dataset(z, uid):
    name = z.find(uid, ".json") if uid else None
    return z.json(name) if name else {}


def _rows(text):
    """"4~5" or "3" (also comma-separated) -> row numbers."""
    for part in str(text).split(","):
        a, _, b = part.partition("~")
        yield from range(int(a), min(int(b or a), MAX_ROWS - 1) + 1)


def _marks(dataset, width):
    """(sub-column, row) of the cells whose attributes say they are excluded (no sample file had one)."""
    groups = [([k], r) for k, r in enumerate(dataset.get("replicates") or [])]
    for g in dataset.get("replicate ranges") or []:
        subs = [k for k in _rows(g.get("range", "0")) if k < width]
        groups.append((subs, g.get("replicate") or {}))
    for subs, replicate in groups:
        for entry in replicate.get("cellAttributes") or []:
            for mark in entry.get("attributes") or []:
                if "EXCLU" in str(mark).upper():
                    for r in _rows(entry.get("rows", "")):
                        for k in subs:
                            yield k, r


def _table(z, sheet, name, proj):
    t = sheet["table"]
    data_format = t.get("dataFormat", "y_replicates")
    if data_format not in FORMATS:
        raise ValueError(data_format)
    yformat = FORMATS[data_format]
    sets = list(t.get("dataSets") or [])
    if yformat:
        width = 3 if (yformat.endswith("N") or yformat == "low-high") else 2
    else:
        width = 1 if data_format == "y_single" else int(t.get("replicatesCount") or 1)
    if not sets or len(sets) > MAX_COLUMNS or not 1 <= width <= MAX_SUBCOLUMNS:
        raise ValueError("size")
    csv_name = z.find(t["uid"], "data.csv") or z.find(t["uid"], ".csv")
    rows = list(csv.reader(io.StringIO(z.z.read(csv_name).decode("utf-8-sig"), newline="")))
    if len(rows) > MAX_ROWS:
        raise ValueError("size")
    x_set, titles_set = t.get("xDataSet"), t.get("rowTitlesDataSet")
    stated = str(t.get("format", "")).lower()
    kind = next((ours for word, ours in KINDS if word in stated), None) or ("xy" if x_set else "grouped" if titles_set or yformat else "column")
    x_width = 0 if not x_set else 1 if t.get("xDataSetFormat", "y_single") == "y_single" else 2
    titles_at = 0 if titles_set else None
    x_at = (1 if titles_set else 0) if x_set else None
    leading = (1 if titles_set else 0) + x_width
    table = proj.add_table(name[:80], kind, width)
    if yformat:
        table.extra["attrib"] = {"YFormat": yformat}
    found = [_dataset(z, uid) for uid in sets]
    for i, dataset in enumerate(found):
        table.add_column(str(dataset.get("title") or f"Column {i + 1}"))
    if table.x is not None:
        table.x.title = str(_dataset(z, x_set).get("title") or "X")
    for r, row in enumerate(rows):
        table.ensure_rows(r + 1)
        if titles_at is not None and titles_at < len(row):
            table.set_row_title(r, row[titles_at])
        if x_at is not None and table.x is not None and x_at < len(row):
            table.set_cell(-1, 0, r, row[x_at])
        for i in range(len(sets)):
            for s in range(width):
                at = leading + i * width + s
                if at < len(row):
                    table.set_cell(i, s, r, row[at])
            if yformat in ("CV", "CVN"):          # the file keeps an SD there; our column is %CV
                mean, spread = table.columns[i].subcolumns[0][r], table.columns[i].subcolumns[1][r]
                if isinstance(mean, float) and isinstance(spread, float) and mean:
                    table.columns[i].subcolumns[1][r] = spread / mean * 100
    for i, dataset in enumerate(found):
        for sub, row in _marks(dataset, width):
            if row < table.n_rows() and sub < len(table.columns[i].subcolumns):
                table.excluded.add((i, sub, row))

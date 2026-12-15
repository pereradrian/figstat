"""Read and write GraphPad Prism-style .pzfx project files (XML).

What is modelled: data tables (OneWay, TwoWay, XY, Survival) with titles, row titles, replicate
sub-columns, blanks and excluded values.
What is preserved verbatim, never interpreted: every other element and attribute in the file
(Prism's own analyses, graphs, layouts, info sheets, unknown table types...). Opening and saving a
file therefore does not drop what this program does not understand.
Our own analyses/graph definitions are stored inside a standard <Info><Constant> pair, so the file
stays a valid Prism document.

IMPORTANT: written from the publicly known structure of the format; it has NOT been validated
against real files produced by GraphPad Prism. See docs/pzfx.md.
"""
from __future__ import annotations
import copy
import io
import json
import xml.etree.ElementTree as ET
from .model import Project, DataTable, Column, parse_value
from . import summary

TYPE_TO_KIND = {"OneWay": "column", "TwoWay": "grouped", "XY": "xy", "Survival": "survival",
                "Contingency": "contingency", "PartsOfWhole": "parts"}
KIND_TO_TYPE = {v: k for k, v in TYPE_TO_KIND.items()}
KIND_TO_TYPE["multivar"] = "OneWay"  # Prism XML has no such type: our definitions remember it
KIND_TO_TYPE["nested"] = "TwoWay"   # written as a grouped table with subcolumns; our definitions remember it
CONST = "FigStat.definitions"
CONSTS = (CONST, "LabStat.definitions")   # the name used before the first public version


def _fmt(v):
    if isinstance(v, float) and v == int(v) and abs(v) < 1e15:
        return str(int(v))
    return repr(v) if isinstance(v, float) else str(v)


def _text(el):
    """The text of an element; Prism may wrap it in formatting such as <TextAlign>."""
    return "" if el is None else "".join(el.itertext()).strip()


def _read_column(el):
    col = Column(title=_text(el.find("Title")), subcolumns=[], extra=dict(el.attrib))
    excl = []
    for si, sub in enumerate(el.findall("Subcolumn")):
        vals = []
        for ri, d in enumerate(sub.findall("d")):
            vals.append(parse_value(_text(d)))
            if d.get("Excluded") == "1":
                excl.append((si, ri))
        col.subcolumns.append(vals)
    if not col.subcolumns:
        col.subcolumns = [[]]
    return col, excl


def loads(data) -> Project:
    if isinstance(data, str):
        data = data.encode("utf-8")
    root = ET.parse(io.BytesIO(data)).getroot()
    if root.tag != "GraphPadPrismFile":
        raise ValueError("not a GraphPad Prism file (root element is %r)" % root.tag)
    proj = Project()
    proj.file_extra["root"] = copy.deepcopy(root)
    defs = None
    for info in root.findall("Info"):
        for const in info.findall("Constant"):
            if const.findtext("Name") in CONSTS:
                try:
                    defs = json.loads(const.findtext("Value") or "{}")
                except json.JSONDecodeError:
                    defs = None
        if proj.name == "Untitled" and info.findtext("Title"):
            proj.name = info.findtext("Title")
    unmodeled = []
    for t in root.findall("Table"):
        ttype = t.get("TableType", "OneWay")
        kind = TYPE_TO_KIND.get(ttype)
        if kind is None:
            unmodeled.append({"id": t.get("ID"), "type": ttype, "title": _text(t.find("Title"))})
            continue
        dt = DataTable(t.get("ID") or proj.new_id("Table"), _text(t.find("Title")) or "Data", kind, int(t.get("Replicates", "1") or 1))
        dt.extra = {"attrib": dict(t.attrib)}
        if summary.yformat(dt):
            dt.replicates = len(summary.FORMATS[summary.yformat(dt)])
        rt = t.find("RowTitlesColumn")
        if rt is not None:
            sub = rt.find("Subcolumn")
            if sub is not None:
                dt.row_titles = [_text(d) for d in sub.findall("d")]
        xc = t.find("XColumn")
        if xc is not None and kind in ("xy", "survival"):
            dt.x, ex = _read_column(xc)
            dt.excluded |= {(-1, s, r) for s, r in ex}
        for ci, yc in enumerate(t.findall("YColumn")):
            col, ex = _read_column(yc)
            dt.columns.append(col)
            dt.excluded |= {(ci, s, r) for s, r in ex}
        dt.ensure_rows(dt.n_rows())
        proj.tables[dt.id] = dt
    proj.file_extra["unmodeled"] = unmodeled
    if defs:
        for tid, extra in defs.get("tables", {}).items():
            if tid in proj.tables:
                if extra.get("kind") in ("multivar", "nested"):
                    proj.tables[tid].kind = extra["kind"]
                if extra.get("frozen"):
                    proj.tables[tid].extra["frozen"] = True
                if extra.get("derived"):
                    proj.tables[tid].extra["derived"] = extra["derived"]
        for a in defs.get("analyses", []):
            if a["table"] in proj.tables:
                proj.add_analysis(a["table"], a["type"], a.get("params"), a.get("name", ""), aid=a["id"])
        for g in defs.get("graphs", []):
            if g["table"] in proj.tables:
                proj.add_graph(g["kind"], g["table"], g.get("analysis") if g.get("analysis") in proj.analyses else None,
                               g.get("style"), g.get("name", ""), gid=g["id"])
    return proj


def load(path) -> Project:
    with open(path, "rb") as f:
        return loads(f.read())


def _build_column(tag, col: DataTable | Column, excluded, ci, dt):
    el = ET.Element(tag, {k: v for k, v in col.extra.items()})
    el.set("Subcolumns", str(len(col.subcolumns)))
    if "Width" not in el.attrib:
        el.set("Width", "81")
    ET.SubElement(el, "Title").text = col.title
    n = dt.n_rows()
    for si, sub in enumerate(col.subcolumns):
        se = ET.SubElement(el, "Subcolumn")
        for r in range(n):
            v = sub[r] if r < len(sub) else None
            d = ET.SubElement(se, "d")
            if v is not None:
                d.text = _fmt(v)
            if (ci, si, r) in excluded:
                d.set("Excluded", "1")
    return el


def _table_element(dt: DataTable, old: ET.Element | None):
    t = ET.Element("Table") if old is None else copy.copy(old)
    if old is not None:
        drop = ["RowTitlesColumn", "XColumn", "YColumn"]
        # Prism's second copy of X (dates, times) must not outlive an edit of X
        x_old = old.find("XColumn")
        if x_old is not None and dt.x is not None and _read_column(x_old)[0].subcolumns != [s[:] for s in dt.x.subcolumns]:
            drop.append("XAdvancedColumn")
        t[:] = [c for c in old if c.tag not in drop]  # keep Title + unknown children
    attrs = dict(dt.extra.get("attrib", {}))
    attrs.update({"ID": dt.id, "TableType": KIND_TO_TYPE[dt.kind], "Replicates": str(max(len(c.subcolumns) for c in dt.columns) if dt.columns else dt.replicates)})
    attrs.setdefault("XFormat", "numbers" if dt.kind in ("xy", "survival") else "none")
    attrs.setdefault("YFormat", "replicates")
    if summary.yformat(dt):
        attrs.pop("Replicates")
    t.attrib.clear()
    t.attrib.update(attrs)
    title = t.find("Title")
    if title is None:
        title = ET.Element("Title")
        t.insert(0, title)
    if _text(title) != dt.name:
        title = ET.Element("Title")
        title.text = dt.name
        t[list(t).index(t.find("Title"))] = title
    pos = list(t).index(title) + 1
    new = []
    rt = ET.Element("RowTitlesColumn", {"Width": "1" if not any(dt.row_titles) else "81"})
    rs = ET.SubElement(rt, "Subcolumn")
    for r in range(dt.n_rows()):
        ET.SubElement(rs, "d").text = dt.row_titles[r] if r < len(dt.row_titles) else ""
    new.append(rt)
    if dt.x is not None:
        new.append(_build_column("XColumn", dt.x, dt.excluded, -1, dt))
        advanced = t.find("XAdvancedColumn")
        if advanced is not None:                     # it belongs between X and the Y columns
            t.remove(advanced)
            new.append(advanced)
    for ci, c in enumerate(dt.columns):
        new.append(_build_column("YColumn", c, dt.excluded, ci, dt))
    t[pos:pos] = new
    return t


def dumps(proj: Project) -> bytes:
    old_root = proj.file_extra.get("root")
    if old_root is None:
        root = ET.Element("GraphPadPrismFile", {"PrismXMLVersion": "5.00"})
        created = ET.SubElement(root, "Created")
        ET.SubElement(created, "OriginalVersion", {"CreatedByProgram": "FigStat", "CreatedByVersion": "0.1"})
    else:
        root = copy.deepcopy(old_root)
    # --- our definitions in a standard Info constant
    defs = json.dumps({
        "tables": {t.id: {"kind": t.kind, "derived": t.extra.get("derived"), "frozen": bool(t.extra.get("frozen"))}
                   for t in proj.tables.values() if t.kind in ("multivar", "nested") or t.extra.get("derived") or t.extra.get("frozen")},
        "analyses": [{"id": a.id, "table": a.table, "type": a.type, "params": a.params, "name": a.name} for a in proj.analyses.values()],
        "graphs": [{"id": g.id, "kind": g.kind, "table": g.table, "analysis": g.analysis, "style": g.style, "name": g.name} for g in proj.graphs.values()],
    }, separators=(",", ":"))
    info = root.find("Info")
    if info is None:
        seq = root.find("InfoSequence")
        if seq is None:
            seq = ET.Element("InfoSequence")
            root.insert(len(root.findall("Created")), seq)
            ET.SubElement(seq, "Ref", {"ID": "Info0", "Selected": "1"})
        info = ET.Element("Info", {"ID": "Info0"})
        ET.SubElement(info, "Title").text = proj.name
        ET.SubElement(info, "Notes")
        root.insert(list(root).index(seq) + 1, info)
    for const in info.findall("Constant"):
        if const.findtext("Name") in CONSTS:
            info.remove(const)
    c = ET.SubElement(info, "Constant")
    ET.SubElement(c, "Name").text = CONST
    ET.SubElement(c, "Value").text = defs
    # --- tables: update modeled ones, drop deleted, append new
    old_by_id = {t.get("ID"): t for t in root.findall("Table")}
    modeled_old = {i for i, t in old_by_id.items() if t.get("TableType", "OneWay") in TYPE_TO_KIND}
    last_idx = max([list(root).index(t) for t in old_by_id.values()], default=len(root) - 1)
    for tid in modeled_old - set(proj.tables):
        root.remove(old_by_id[tid])
    for tid, dt in proj.tables.items():
        if tid in old_by_id and tid in modeled_old:
            el = old_by_id[tid]
            idx = list(root).index(el)
            root.remove(el)
            root.insert(idx, _table_element(dt, el))
        else:
            last_idx = list(root).index(root.findall("Table")[-1]) if root.findall("Table") else last_idx
            root.insert(last_idx + 1, _table_element(dt, None))
    seq = root.find("TableSequence")
    if seq is None:
        seq = ET.Element("TableSequence")
        first_table = root.find("Table")
        root.insert(list(root).index(first_table) if first_table is not None else len(root), seq)
    present = {r.get("ID") for r in seq.findall("Ref")}
    keep_ids = set(proj.tables) | {t.get("ID") for t in root.findall("Table") if t.get("TableType", "OneWay") not in TYPE_TO_KIND}
    for r in list(seq):
        if r.tag == "Ref" and r.get("ID") not in keep_ids:
            seq.remove(r)
    for tid in proj.tables:
        if tid not in present:
            ET.SubElement(seq, "Ref", {"ID": tid})
    buf = io.BytesIO()
    ET.ElementTree(root).write(buf, encoding="UTF-8", xml_declaration=True)
    return buf.getvalue()


def save(proj: Project, path):
    with open(path, "wb") as f:
        f.write(dumps(proj))

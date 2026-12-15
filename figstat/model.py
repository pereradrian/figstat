"""Project model: data tables -> analyses -> graphs, linked and recomputed live.

Every table has a revision counter. Analyses and graphs remember the revision of what they were
computed from, so editing any cell makes every dependent analysis and graph stale; the next read
recomputes it. Nothing is ever copied: results always come from the current table data.
"""
from __future__ import annotations
import itertools
from dataclasses import dataclass, field
from typing import Any

MAX_ROWS, MAX_COLUMNS, MAX_SUBCOLUMNS = 20000, 200, 64   # one request must not exhaust the memory
# Prism: OneWay, XY, TwoWay, Survival, Contingency, PartsOfWhole, Nested; "multivar" = one variable per column;
# "nested" = a column per group, a subcolumn per subgroup (animal, plate), rows = repeated measurements
KINDS = ("column", "xy", "grouped", "survival", "contingency", "parts", "multivar", "nested")


@dataclass
class Column:
    title: str = ""
    # subcolumns[s][r] = value (float, str or None); replicates live in subcolumns
    subcolumns: list = field(default_factory=lambda: [[]])
    extra: dict = field(default_factory=dict)  # attributes kept verbatim for file round-trip

    def n_rows(self):
        return max((len(s) for s in self.subcolumns), default=0)


class DataTable:
    def __init__(self, tid: str, name: str, kind: str = "column", replicates: int = 1):
        assert kind in KINDS, kind
        self.id, self.name, self.kind = tid, name, kind
        self.replicates = max(1, replicates)
        self.x: Column | None = Column("X", [[]]) if kind in ("xy", "survival") else None
        self.row_titles: list[str] = []
        self.columns: list[Column] = []
        self.excluded: set[tuple[int, int, int]] = set()  # (col, sub, row); col -1 = X
        self.rev = 0
        self.extra: dict = {}  # opaque round-trip data (attributes / unknown XML)

    # ---- helpers -------------------------------------------------------------------------
    def n_rows(self):
        cols = list(self.columns) + ([self.x] if self.x else [])
        return max((c.n_rows() for c in cols), default=0)

    def add_column(self, title="", n_sub=None):
        n_sub = n_sub or self.replicates
        if len(self.columns) >= MAX_COLUMNS or n_sub > MAX_SUBCOLUMNS:
            raise ValueError(f"a table holds at most {MAX_COLUMNS} columns with {MAX_SUBCOLUMNS} replicates")
        c = Column(title or f"Column {len(self.columns) + 1}", [[None] * self.n_rows() for _ in range(n_sub)])
        self.columns.append(c)
        self.rev += 1
        return c

    def ensure_rows(self, n):
        for c in self.columns + ([self.x] if self.x else []):
            for s in c.subcolumns:
                s.extend([None] * (n - len(s)))
        self.row_titles.extend([""] * (n - len(self.row_titles)))

    def set_cell(self, col: int, sub: int, row: int, value):
        """col == -1 is the X column. Parses numbers; '' clears the cell."""
        if not (-1 <= col < len(self.columns) and 0 <= sub < MAX_SUBCOLUMNS and 0 <= row < MAX_ROWS):
            raise ValueError("cell outside the table")
        c = self.x if col == -1 else self.columns[col]
        if c is None:
            raise ValueError("table has no X column")
        while sub >= len(c.subcolumns):
            c.subcolumns.append([None] * self.n_rows())
        self.ensure_rows(row + 1)
        c.subcolumns[sub][row] = parse_value(value)
        self.rev += 1

    def set_row_title(self, row, text):
        if not 0 <= row < MAX_ROWS:
            raise ValueError("cell outside the table")
        self.ensure_rows(row + 1)
        self.row_titles[row] = text
        self.rev += 1

    def sort_rows(self, col: int, descending=False):
        """Reorder whole rows by one column (-1 = X, -2 = row titles; first replicate, or the row mean if given
        replicates). Blank and text sort last; excluded marks and row titles move with their rows."""
        n = self.n_rows()
        self.ensure_rows(n)

        def key(r):
            if col == -2:
                t = self.row_titles[r]
                return (t == "", t.lower())
            c = self.x if col == -1 else self.columns[col]
            nums = [s[r] for s in c.subcolumns if r < len(s) and isinstance(s[r], (int, float))]
            if not nums:
                return (True, 0.0)
            m = sum(nums) / len(nums)
            return (False, -m if descending else m)
        order = sorted(range(n), key=key)
        if descending and col == -2:
            filled = [r for r in order if self.row_titles[r]]
            order = filled[::-1] + [r for r in order if not self.row_titles[r]]
        pos = {old: new for new, old in enumerate(order)}
        for c in self.columns + ([self.x] if self.x else []):
            for i, s in enumerate(c.subcolumns):
                s.extend([None] * (n - len(s)))
                c.subcolumns[i] = [s[r] for r in order]
        self.row_titles = [self.row_titles[r] for r in order]
        self.excluded = {(c, s, pos[r]) if r < n else (c, s, r) for c, s, r in self.excluded}
        self.rev += 1

    def values(self, col: int, sub: int | None = None):
        """Numeric values of a Y column (all replicates, or one), excluded/blank dropped."""
        c = self.x if col == -1 else self.columns[col]
        subs = range(len(c.subcolumns)) if sub is None else [sub]
        out = []
        for s in subs:
            for r, v in enumerate(c.subcolumns[s]):
                if isinstance(v, (int, float)) and (col, s, r) not in self.excluded:
                    out.append(float(v))
        return out

    def grid(self):
        """Rows for the UI: list of dict(row_title, x, cells[col][sub])."""
        n = self.n_rows()
        rows = []
        for r in range(n):
            rows.append({
                "title": self.row_titles[r] if r < len(self.row_titles) else "",
                "x": [s[r] if r < len(s) else None for s in self.x.subcolumns] if self.x else None,
                "cells": [[s[r] if r < len(s) else None for s in c.subcolumns] for c in self.columns],
            })
        return rows

    def summary(self):
        return {"id": self.id, "name": self.name, "kind": self.kind, "rev": self.rev,
                "rows": self.n_rows(), "columns": [c.title for c in self.columns],
                "subcolumns": [len(c.subcolumns) for c in self.columns], "derived": self.extra.get("derived"),
                "yformat": self.extra.get("attrib", {}).get("YFormat") if self.extra.get("attrib", {}).get("YFormat") != "replicates" else None}


def parse_value(v):
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip()
    if s == "":
        return None
    try:
        return float(s.replace(",", "."))
    except ValueError:
        return s


@dataclass
class Analysis:
    id: str
    table: str
    type: str
    params: dict = field(default_factory=dict)
    name: str = ""
    _cache: Any = None
    _cache_rev: int = -1
    _cache_params: str = ""


@dataclass
class Graph:
    id: str
    kind: str  # bar | box | scatter | line | survival
    table: str
    analysis: str | None = None  # overlay results (fit curve) from this analysis
    style: dict = field(default_factory=dict)
    name: str = ""
    _cache: dict = field(default_factory=dict)


class Project:
    def __init__(self, name="Untitled"):
        self.name = name
        self.tables: dict[str, DataTable] = {}
        self.analyses: dict[str, Analysis] = {}
        self.graphs: dict[str, Graph] = {}
        self._ids = itertools.count(1)
        self.opaque: list = []  # unknown top-level XML kept verbatim (file round-trip)
        self.file_extra: dict = {}

    def new_id(self, prefix):
        used = set(self.tables) | set(self.analyses) | set(self.graphs)
        n = 0
        while f"{prefix}{n}" in used:
            n += 1
        return f"{prefix}{n}"

    # ---- tables --------------------------------------------------------------------------
    def add_table(self, name, kind="column", replicates=1, columns=(), tid=None):
        t = DataTable(tid or self.new_id("Table"), name, kind, replicates)
        for c in columns:
            t.add_column(c)
        self.tables[t.id] = t
        return t

    def remove_table(self, tid):
        self.tables.pop(tid)
        for a in [a for a in self.analyses.values() if a.table == tid]:
            self.remove_analysis(a.id)
        for g in [g for g in self.graphs.values() if g.table == tid]:
            self.graphs.pop(g.id)

    def sync_derived(self):
        """Recomputes every derived table whose source changed (sources always precede their derived tables)."""
        from . import transforms
        for t in list(self.tables.values()):
            d = t.extra.get("derived")
            if d and d["source"] in self.tables:
                source = self.tables[d["source"]]
                if t.extra.get("source_rev") != source.rev:
                    transforms.rebuild(t, source, d)
                    t.extra["source_rev"] = source.rev

    # ---- analyses ------------------------------------------------------------------------
    def add_analysis(self, table, type, params=None, name="", aid=None):
        from . import stats
        if table not in self.tables:
            raise KeyError(table)
        if type not in stats.ANALYSES:
            raise ValueError(f"unknown analysis {type!r}; choose from {sorted(stats.ANALYSES)}")
        a = Analysis(aid or self.new_id("Analysis"), table, type, dict(params or {}), name or type)
        self.analyses[a.id] = a
        return a

    def remove_analysis(self, aid):
        self.analyses.pop(aid)
        for g in self.graphs.values():
            if g.analysis == aid:
                g.analysis = None
                g._cache.clear()

    def result(self, aid):
        """Results for the *current* data; recomputed only when the table or parameters changed."""
        import json
        from . import stats
        self.sync_derived()
        a = self.analyses[aid]
        t = self.tables[a.table]
        key = json.dumps(a.params, sort_keys=True, default=str)
        if a._cache is None or a._cache_rev != t.rev or a._cache_params != key:
            try:
                a._cache = stats.run(a.type, t, a.params)
            except Exception as e:  # shown to the user, never crash the UI
                a._cache = {"error": f"{type(e).__name__}: {e}"}
            a._cache_rev, a._cache_params = t.rev, key
        return a._cache

    def is_stale(self, aid):
        a = self.analyses[aid]
        """True if data changed since the result was last computed (it will be recomputed on next read)."""
        return a._cache is not None and a._cache_rev != self.tables[a.table].rev

    # ---- graphs --------------------------------------------------------------------------
    def add_graph(self, kind, table, analysis=None, style=None, name="", gid=None):
        if table not in self.tables:
            raise KeyError(table)
        g = Graph(gid or self.new_id("Graph"), kind, table, analysis, dict(style or {}), name or kind)
        self.graphs[g.id] = g
        return g

    def render(self, gid, fmt="png", dpi=None):
        """Render a graph from current data (+ linked analysis). Cached per (revisions, style, fmt)."""
        import json
        from . import plots
        self.sync_derived()
        g = self.graphs[gid]
        t = self.tables[g.table]
        res = self.result(g.analysis) if g.analysis else None
        key = (t.rev, json.dumps(g.style, sort_keys=True, default=str), fmt, dpi, json.dumps(res, sort_keys=True, default=str))
        if g._cache.get("key") != key:
            g._cache = {"key": key, "data": plots.render(g, t, res, fmt=fmt, dpi=dpi)}
        return g._cache["data"]

    def overview(self):
        self.sync_derived()
        return {
            "name": self.name,
            "tables": [t.summary() for t in self.tables.values()],
            "analyses": [{"id": a.id, "name": a.name, "type": a.type, "table": a.table, "params": a.params,
                          "stale": self.is_stale(a.id)} for a in self.analyses.values()],
            "graphs": [{"id": g.id, "name": g.name, "kind": g.kind, "table": g.table, "analysis": g.analysis,
                        "style": g.style} for g in self.graphs.values()],
        }

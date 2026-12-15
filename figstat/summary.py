"""Tables that hold already-summarised values (mean with SD, SEM, %CV or limits, with or without n).

The format names are the ones .pzfx files use. Each data set has, side by side, the sub-columns below.
t tests, ANOVA and curve fitting depend only on the mean, SD and n of every cell, so they are run on
`expanded` data (n values with exactly that mean and SD) and give the exact result.
"""
from __future__ import annotations
import math

import numpy as np
from scipy import stats as st

FORMATS = {"SD": ("Mean", "SD"), "SE": ("Mean", "SEM"), "CV": ("Mean", "%CV"),
           "SDN": ("Mean", "SD", "N"), "SEN": ("Mean", "SEM", "N"), "CVN": ("Mean", "%CV", "N"),
           "low-high": ("Mean", "+Error", "-Error"), "upper-lower-limits": ("Mean", "Upper limit", "Lower limit")}
# everything else needs the individual values
ANALYSES = ("descriptive", "ttest", "anova1", "anova2", "multiple_t", "linreg", "nonlin", "dose_response")
ONE_ROW = ("ttest", "anova1")     # on a grouped table these compare the columns within one row
MAX_N = 100000


def yformat(table):
    f = table.extra.get("attrib", {}).get("YFormat")
    return f if f in FORMATS else None


def _value(table, col, sub, row):
    subs = table.columns[col].subcolumns
    if sub < len(subs) and row < len(subs[sub]) and (col, sub, row) not in table.excluded:
        v = subs[sub][row]
        if isinstance(v, (int, float)):
            return float(v)
    return None


def cell(table, col, row):
    """{mean, sd, n, low, high} of one cell; low/high are the error amounts given for limit formats.
    None when there is no mean."""
    fmt = yformat(table)
    mean = _value(table, col, 0, row)
    if mean is None:
        return None
    second, third = _value(table, col, 1, row), _value(table, col, 2, row)
    out = {"mean": mean, "sd": None, "n": None, "low": None, "high": None}
    if fmt == "low-high":
        out.update(high=second, low=third)
    elif fmt == "upper-lower-limits":
        out.update(high=None if second is None else second - mean, low=None if third is None else mean - third)
    else:
        n = third if fmt.endswith("N") else None
        if n is not None and 1 <= n <= MAX_N and n == int(n):
            out["n"] = int(n)
        if second is not None:
            if fmt.startswith("SD"):
                out["sd"] = abs(second)
            elif fmt.startswith("CV"):
                out["sd"] = abs(second * mean / 100)
            elif out["n"]:
                out["sd"] = abs(second) * math.sqrt(out["n"])
            else:
                out.update(low=abs(second), high=abs(second))     # SEM without n: can only be drawn
    return out


def error_bar(table, col, row, mode):
    """(mean, below, above) for a graph, or None. `mode` is sd | sem | ci95 | none."""
    c = cell(table, col, row)
    if c is None:
        return None
    m = c["mean"]
    if mode == "none":
        return m, 0.0, 0.0
    if c["sd"] is None:
        return m, c["low"] or 0.0, c["high"] or 0.0
    sd, n = c["sd"], c["n"]
    if mode == "sd" or not n:
        return m, sd, sd
    e = sd / math.sqrt(n)
    if mode == "ci95":
        e = e * st.t.ppf(0.975, n - 1) if n > 1 else 0.0
    return m, e, e


def _values(mean, sd, n):
    if n < 2:
        return [mean]
    z = np.arange(n, dtype=float)
    z = (z - z.mean()) / z.std(ddof=1)
    return [float(v) for v in mean + sd * z]


def expanded(table, rows=None):
    """A table of individual values with the same mean, SD and n in every cell. A cell without n or SD
    contributes its mean as a single value."""
    from .model import DataTable, Column
    out = DataTable(table.id, table.name, table.kind, 1)
    chosen = list(range(table.n_rows())) if rows is None else rows
    out.row_titles = [table.row_titles[r] if r < len(table.row_titles) else "" for r in chosen]
    if table.x:
        out.x = Column(table.x.title, [[table.x.subcolumns[0][r] if r < len(table.x.subcolumns[0]) else None for r in chosen]])
        out.excluded = {(-1, 0, k) for k, r in enumerate(chosen) if (-1, 0, r) in table.excluded}
    total = 0
    for i, column in enumerate(table.columns):
        cells = []
        for r in chosen:
            c = cell(table, i, r)
            cells.append([] if c is None else _values(c["mean"], c["sd"], c["n"]) if c["n"] and c["sd"] is not None else [c["mean"]])
            total += len(cells[-1])
        if total > 2 * MAX_N:
            raise ValueError("the group sizes are too large to analyse")
        width = max([len(v) for v in cells] + [1])
        out.columns.append(Column(column.title, [[v[s] if s < len(v) else None for v in cells] for s in range(width)]))
    return out


def descriptive(table, params):
    rows = []
    wanted = params.get("columns")
    for i in range(len(table.columns)) if wanted is None else [int(w) for w in wanted]:
        for r in range(table.n_rows()):
            c = cell(table, i, r)
            if c is None:
                continue
            name = table.row_titles[r] if r < len(table.row_titles) and table.row_titles[r] else str(r + 1)
            line = {"title": table.columns[i].title, "row": name, "mean": c["mean"], "n": c["n"], "sd": c["sd"]}
            if c["sd"] is not None and c["n"]:
                _, e, _ = error_bar(table, i, r, "ci95")
                line.update(sem=c["sd"] / math.sqrt(c["n"]), ci95=[c["mean"] - e, c["mean"] + e])
            rows.append(line)
    return {"columns": rows, "source": "values entered as " + ", ".join(FORMATS[yformat(table)])}


def run(kind, table, params, analyses):
    """Run analysis `kind` (from the `analyses` registry) on a summary table."""
    if kind not in ANALYSES:
        raise ValueError("this analysis needs the individual values; the table holds " + ", ".join(FORMATS[yformat(table)]))
    if kind == "descriptive":
        return descriptive(table, params)
    if kind in ("ttest", "anova1", "anova2", "multiple_t"):
        if "N" not in yformat(table):
            raise ValueError("a statistical test needs n: use a format with mean, SD or SEM, and N")
    if kind == "ttest" and params.get("paired"):
        raise ValueError("a paired test needs the individual values")
    rows, used = None, None
    if kind in ONE_ROW and table.kind != "column":
        row = int(params.get("row") or 1) - 1
        if not 0 <= row < table.n_rows():
            raise ValueError("there is no such row")
        rows = [row]
        used = table.row_titles[row] if row < len(table.row_titles) and table.row_titles[row] else str(row + 1)
    result = analyses[kind](expanded(table, rows), params)
    if used:
        result["row_compared"] = used
    return result

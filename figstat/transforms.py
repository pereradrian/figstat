"""Derived tables (transform, normalise, filter, calculated variable) that follow their source table.

Formulas refer to columns by letter (A is the first column, B the second...). They are parsed with `ast` and only
arithmetic, comparisons and a few functions are evaluated: no names, attributes or arbitrary calls.
"""
from __future__ import annotations
import ast
import math
import operator

import numpy as np

from .model import Column, DataTable

OPERATIONS = {
    "log10": "Log10 of Y", "ln": "Natural log of Y", "sqrt": "Square root of Y", "reciprocal": "1 / Y",
    "add": "Y + constant", "multiply": "Y x constant", "normalize": "Normalise each column to 0-100 %",
    "percent_total": "Percent of column total", "baseline": "Subtract the first row (baseline)",
    "x_log10": "Log10 of X (XY tables)",
    "x_elapsed_days": "Dates or times in X to elapsed days", "x_elapsed_hours": "Dates or times in X to elapsed hours",
    "x_elapsed_minutes": "Dates or times in X to elapsed minutes", "filter": "Keep rows that meet a condition", "formula": "Add a calculated column",
}

_BIN = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv, ast.Pow: operator.pow, ast.Mod: operator.mod}
_CMP = {ast.Lt: operator.lt, ast.LtE: operator.le, ast.Gt: operator.gt, ast.GtE: operator.ge, ast.Eq: operator.eq, ast.NotEq: operator.ne}
_FUN = {"log": math.log10, "log10": math.log10, "ln": math.log, "sqrt": math.sqrt, "exp": math.exp, "abs": abs, "round": round,
        "min": min, "max": max}


def letter(i):
    return chr(65 + i) if i < 26 else chr(64 + i // 26) + chr(65 + i % 26)


def compile_formula(text, n_columns):
    """Returns f(values) for one row, where values[i] belongs to column i."""
    if not text or len(text) > 200:
        raise ValueError("write a formula of at most 200 characters, for example B/A or log(C)")
    try:
        tree = ast.parse(text.replace("^", "**"), mode="eval").body
    except SyntaxError:
        raise ValueError(f"cannot read the formula {text!r}") from None
    names = {letter(i): i for i in range(n_columns)}

    def build(node):
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float, str)):
            value = float(node.value) if not isinstance(node.value, str) else node.value
            return lambda v: value
        if isinstance(node, ast.Name) and node.id.upper() in names:
            i = names[node.id.upper()]
            return lambda v: v[i]
        if isinstance(node, ast.BinOp) and type(node.op) in _BIN:
            a, b, op = build(node.left), build(node.right), _BIN[type(node.op)]
            return lambda v: op(float(a(v)), float(b(v)))
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            a, sign = build(node.operand), -1 if isinstance(node.op, ast.USub) else 1
            return lambda v: sign * float(a(v))
        if isinstance(node, ast.Compare) and len(node.ops) == 1 and type(node.ops[0]) in _CMP:
            a, b, op = build(node.left), build(node.comparators[0]), _CMP[type(node.ops[0])]
            return lambda v: op(a(v), b(v))
        if isinstance(node, ast.BoolOp):
            parts, join = [build(x) for x in node.values], all if isinstance(node.op, ast.And) else any
            return lambda v: join(p(v) for p in parts)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id.lower() in _FUN and not node.keywords:
            fun, args = _FUN[node.func.id.lower()], [build(x) for x in node.args]
            return lambda v: fun(*[float(a(v)) for a in args])
        raise ValueError("formulas may use column letters, numbers, + - * / ^, comparisons and log, ln, sqrt, exp, abs, round, min, max")
    return build(tree)


_NP = {"exp": np.exp, "ln": np.log, "log": np.log10, "log10": np.log10, "sqrt": np.sqrt, "abs": np.abs,
       "sin": np.sin, "cos": np.cos, "tan": np.tan}


def compile_equation(text):
    """"Y0*exp(-K*X)" -> (f(x, *parameters), ["Y0", "K"]). X is the independent variable, pi and e are constants."""
    text = str(text or "").strip()
    if text.lower().startswith("y=") or text.lower().startswith("y ="):
        text = text.split("=", 1)[1].strip()
    if not text or len(text) > 200:
        raise ValueError("write your equation, for example Y0*exp(-K*X)")
    try:
        tree = ast.parse(text.replace("^", "**"), mode="eval").body
    except SyntaxError:
        raise ValueError(f"cannot read the equation {text!r}") from None
    names: list[str] = []

    def build(node):
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            value = float(node.value)
            return lambda x, p: value
        if isinstance(node, ast.Name):
            if node.id in ("X", "x"):
                return lambda x, p: x
            if node.id in ("pi", "e"):
                value = math.pi if node.id == "pi" else math.e
                return lambda x, p: value
            if node.id not in names:
                names.append(node.id)
            i = names.index(node.id)
            return lambda x, p: p[i]
        if isinstance(node, ast.BinOp) and type(node.op) in _BIN:
            a, b, op = build(node.left), build(node.right), _BIN[type(node.op)]
            return lambda x, p: op(a(x, p), b(x, p))
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            a, sign = build(node.operand), -1.0 if isinstance(node.op, ast.USub) else 1.0
            return lambda x, p: sign * a(x, p)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _NP and len(node.args) == 1 and not node.keywords:
            fun, a = _NP[node.func.id], build(node.args[0])
            return lambda x, p: fun(a(x, p))
        raise ValueError("equations may use X, parameter names, numbers, + - * / ^ and exp, ln, log, sqrt, sin, cos, tan, abs")
    body = build(tree)
    if not 1 <= len(names) <= 6:
        raise ValueError("an equation needs between 1 and 6 parameters")

    def f(x, *p):
        with np.errstate(all="ignore"):
            return body(x, [np.float64(v) for v in p]) * np.ones_like(x, dtype=float)
    return f, names


def _safe(fun, *args):
    try:
        out = fun(*args)
        return float(out) if math.isfinite(float(out)) else None
    except (ValueError, TypeError, ZeroDivisionError, OverflowError):
        return None


def copy_into(target: DataTable, source: DataTable):
    target.columns = [Column(c.title, [list(s) for s in c.subcolumns]) for c in source.columns]
    target.x = Column(source.x.title, [list(s) for s in source.x.subcolumns]) if source.x else None
    target.row_titles, target.excluded = list(source.row_titles), set(source.excluded)
    target.rev += 1


DATE_FORMATS = ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M", "%Y-%m-%d",
                "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%d/%m/%Y", "%d-%m-%Y %H:%M", "%d-%m-%Y", "%d.%m.%Y %H:%M", "%d.%m.%Y")
TIME_FORMATS = ("%H:%M:%S", "%H:%M")


def elapsed(values, unit_seconds):
    """Text dates or clock times -> time since the first one. Dates are day first (31/12/2026) or ISO (2026-12-31).
    Clock times without a date roll over midnight when a time is earlier than the one before it."""
    import datetime as dt
    out, first, prev, day = [], None, None, 0
    for v in values:
        stamp = None
        if isinstance(v, str):
            text = v.strip()
            for f in DATE_FORMATS:
                try:
                    stamp = (dt.datetime.strptime(text, f) - dt.datetime(1970, 1, 1)).total_seconds()
                    break
                except ValueError:
                    pass
            if stamp is None:
                for f in TIME_FORMATS:
                    try:
                        t = dt.datetime.strptime(text, f)
                        secs = t.hour * 3600 + t.minute * 60 + t.second
                        if prev is not None and secs + day * 86400 < prev:
                            day += 1
                        stamp = secs + day * 86400
                        break
                    except ValueError:
                        pass
        if stamp is None:
            out.append(None)
            continue
        prev = stamp
        if first is None:
            first = stamp
        out.append((stamp - first) / unit_seconds)
    return out


def rebuild(target: DataTable, source: DataTable, spec: dict):
    """Fills `target` from `source` according to spec = {source, op, value, formula, title}."""
    op = spec["op"]
    n = source.n_rows()
    columns = [Column(c.title, [list(s) for s in c.subcolumns]) for c in source.columns]
    x = Column(source.x.title, [list(s) for s in source.x.subcolumns]) if source.x else None
    row_titles = list(source.row_titles)
    excluded = set(source.excluded)
    k = float(spec.get("value") or 0)

    def each(fun):
        for c in columns:
            for s in c.subcolumns:
                for r, v in enumerate(s):
                    if isinstance(v, (int, float)):
                        s[r] = _safe(fun, v)

    if op == "log10":
        each(math.log10)
    elif op == "ln":
        each(math.log)
    elif op == "sqrt":
        each(math.sqrt)
    elif op == "reciprocal":
        each(lambda v: 1 / v)
    elif op == "add":
        each(lambda v: v + k)
    elif op == "multiply":
        each(lambda v: v * k)
    elif op in ("normalize", "percent_total", "baseline"):
        for ci, c in enumerate(columns):
            values = source.values(ci)
            if not values:
                continue
            low, span, total = min(values), max(values) - min(values), sum(values)
            for s in c.subcolumns:
                first = s[0] if s and isinstance(s[0], (int, float)) else None
                for r, v in enumerate(s):
                    if not isinstance(v, (int, float)):
                        continue
                    if op == "normalize":
                        s[r] = 100 * (v - low) / span if span else None
                    elif op == "percent_total":
                        s[r] = 100 * v / total if total else None
                    else:
                        s[r] = v - first if first is not None else None
    elif op == "x_log10":
        if x is None:
            raise ValueError("this table has no X column")
        x.subcolumns = [[_safe(math.log10, v) if isinstance(v, (int, float)) else None for v in s] for s in x.subcolumns]
        x.title = f"log({x.title})"
    elif op.startswith("x_elapsed_"):
        if x is None:
            raise ValueError("this table has no X column")
        unit = op.rsplit("_", 1)[1]
        x.subcolumns = [elapsed(s, {"days": 86400, "hours": 3600, "minutes": 60}[unit]) for s in x.subcolumns]
        if not any(v is not None for s in x.subcolumns for v in s):
            raise ValueError("no X value reads as a date or time; write 2026-12-31 13:45, 31/12/2026 or 13:45")
        x.title = f"{x.title} (elapsed {unit})"
    elif op in ("filter", "formula"):
        f = compile_formula(str(spec.get("formula", "")), len(columns))
        rows = [[c.subcolumns[0][r] if r < len(c.subcolumns[0]) else None for c in columns] for r in range(n)]
        results = []
        for values in rows:
            try:
                results.append(f(values))
            except (ValueError, TypeError, ZeroDivisionError, OverflowError):
                results.append(None)
        if op == "formula":
            values = [float(v) if isinstance(v, (int, float)) and math.isfinite(float(v)) else None for v in results]
            columns.append(Column(str(spec.get("title") or spec.get("formula")), [values]))
        else:
            keep = [r for r, v in enumerate(results) if v is True]
            for c in columns + ([x] if x else []):
                c.subcolumns = [[s[r] if r < len(s) else None for r in keep] for s in c.subcolumns]
            row_titles = [row_titles[r] if r < len(row_titles) else "" for r in keep]
            where = {old: new for new, old in enumerate(keep)}
            excluded = {(c, s, where[r]) for c, s, r in excluded if r in where}
    else:
        raise ValueError(f"unknown transformation {op!r}")
    target.columns, target.x, target.row_titles, target.excluded = columns, x, row_titles, excluded
    target.rev += 1

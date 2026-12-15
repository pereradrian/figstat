"""Graph rendering with matplotlib (Agg, no GUI). Formats: png, pdf, eps, tiff, svg.

Rendering is serialised with one lock: matplotlib's font and TeX caches are shared between threads.
"""
from __future__ import annotations
import bisect
import io
import math
import re
import threading

import matplotlib
import numpy as np
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.patches import Ellipse
from scipy import stats as st
from scipy.cluster import hierarchy
from scipy.spatial import ConvexHull, QhullError

from . import summary

FORMATS = {"png": "image/png", "pdf": "application/pdf", "eps": "application/postscript",
           "tiff": "image/tiff", "svg": "image/svg+xml"}
PALETTE = ["#3a5f9f", "#9b3a45", "#4d8f7a", "#d19a3f", "#7b6aa8", "#8a6f5a", "#c07aa0", "#4aa3b5"]
PALETTES = {"house": PALETTE,
            "colorblind": ["#0072b2", "#d55e00", "#009e73", "#e69f00", "#cc79a7", "#56b4e9", "#f0e442", "#000000"],
            "grays": ["#222222", "#777777", "#bbbbbb", "#444444", "#999999", "#dddddd"],
            "vivid": ["#1f77b4", "#d62728", "#2ca02c", "#ff7f0e", "#9467bd", "#17becf", "#e377c2", "#bcbd22"]}
LOCK = threading.Lock()


class Style:
    def __init__(self, s):
        self.s = s
        own = [c for c in str(s.get("colors") or "").split() if re.fullmatch(r"#[0-9a-fA-F]{6}", c)]
        self.colors = own or PALETTES.get(s.get("palette"), PALETTE)
        self.error = s.get("error") or "sd"
        self.symbol = s.get("symbol") if s.get("symbol") in ("o", "s", "^", "D", "x") else "o"
        self.size = self.number("symbol_size", 5, 1, 30)
        self.line = self.number("line_width", 1.5, 0.2, 8)

    def color(self, k):
        return self.colors[k % len(self.colors)]

    def number(self, name, default=None, low=None, high=None):
        try:
            v = float(self.s.get(name))
        except (TypeError, ValueError):
            return default
        if not math.isfinite(v):
            return default
        if low is not None:
            v = max(low, v)
        if high is not None:
            v = min(high, v)
        return v

    def get(self, name, default=None):
        return self.s.get(name, default)


def _err(vals, mode):
    v = np.asarray(vals, float)
    if len(v) < 2 or mode == "none":
        return 0.0
    sd = v.std(ddof=1)
    if mode == "sd":
        return sd
    sem = sd / math.sqrt(len(v))
    if mode == "ci95":
        return sem * st.t.ppf(0.975, len(v) - 1)
    return sem


def _point(table, i, r, mode):
    """(centre, below, above) of one cell from its replicates or from its entered summary; None if empty."""
    if summary.yformat(table):
        return summary.error_bar(table, i, r, mode)
    vals = [sub[r] for j, sub in enumerate(table.columns[i].subcolumns)
            if r < len(sub) and isinstance(sub[r], (int, float)) and (i, j, r) not in table.excluded]
    if not vals:
        return None
    e = _err(vals, mode)
    return float(np.mean(vals)), e, e


def render(graph, table, result, fmt="png", dpi=None):
    if fmt not in FORMATS:
        raise ValueError(f"format must be one of {sorted(FORMATS)}")
    with LOCK:
        return _render(graph, table, result, fmt, dpi)


def _render(graph, table, result, fmt, dpi):
    s = Style(graph.style)
    kind = graph.kind
    if kind not in DRAW:
        raise ValueError(f"unknown graph kind {kind!r}")
    if result and "error" in result:
        raise ValueError("the linked analysis failed: " + str(result["error"]))
    rc = {"font.family": s.get("font") if s.get("font") in ("serif", "monospace") else "sans-serif",
          "font.size": s.number("font_size", 10, 5, 40)}
    with matplotlib.rc_context(rc):
        fig = Figure(figsize=(s.number("width", 6.0, 2, 20), s.number("height", 4.2, 2, 20)), dpi=dpi or s.number("dpi", 100, 30, 1200))
        FigureCanvasAgg(fig)
        ax = fig.add_subplot(111)
        extra = DRAW[kind](ax, table, result, s) or {}
        _finish(fig, ax, graph, s, extra)
        buf = io.BytesIO()
        kw = {"format": fmt, "bbox_inches": "tight", "transparent": bool(s.get("transparent"))}
        if fmt in ("png", "tiff"):
            kw["dpi"] = dpi or s.number("dpi", 100, 30, 1200)
        if fmt == "tiff":
            kw["pil_kwargs"] = {"compression": "tiff_lzw"}
            if s.get("cmyk"):
                kw["format"] = "png"
                kw.pop("pil_kwargs")
        try:
            fig.savefig(buf, **kw)
        except ValueError as e:
            if "ParseException" in str(e) or "mathtext" in str(e).lower() or "$" in str(e):
                raise ValueError("a TeX expression in a title, label or annotation could not be read") from None
            raise
        if fmt == "tiff" and s.get("cmyk"):
            from PIL import Image
            img = Image.open(io.BytesIO(buf.getvalue())).convert("RGBA")
            flat = Image.new("RGB", img.size, "white")
            flat.paste(img, mask=img.split()[3])
            out = io.BytesIO()
            flat.convert("CMYK").save(out, "TIFF", compression="tiff_lzw", dpi=(kw["dpi"], kw["dpi"]))
            return out.getvalue()
        return buf.getvalue()


def _finish(fig, ax, graph, s, extra):
    ax.set_title(s.get("title", graph.name if s.get("auto_title", False) else "") or "")
    if s.get("xlabel"):
        ax.set_xlabel(s.get("xlabel"))
    if s.get("ylabel"):
        ax.set_ylabel(s.get("ylabel"))
    if extra.get("no_axes"):
        return
    if s.get("log_y") and not s.get("horizontal"):
        ax.set_yscale("log")
    if s.get("log_x"):
        ax.set_xscale("log")
    for name, setter in (("ymin", ax.set_ylim), ("ymax", ax.set_ylim), ("xmin", ax.set_xlim), ("xmax", ax.set_xlim)):
        v = s.number(name)
        if v is not None:
            setter(**{("bottom" if name == "ymin" else "top" if name == "ymax" else "left" if name == "xmin" else "right"): v})
    if s.get("grid"):
        ax.grid(True, alpha=.35, linewidth=.6)
        ax.set_axisbelow(True)
    if s.get("annotation"):
        ax.text(.02, .98, str(s.get("annotation"))[:200], transform=ax.transAxes, va="top")
    ax.spines[["top", "right"]].set_visible(False)
    handles, labels = ax.get_legend_handles_labels()
    if handles and s.get("legend", True) and extra.get("legend", True):
        ax.legend(frameon=False)


def _stars(p):
    return "****" if p < 1e-4 else "***" if p < 1e-3 else "**" if p < 0.01 else "*" if p < 0.05 else "ns"


def _pairs(result):
    """(column title a, column title b, P) for every comparison an analysis made."""
    if not result:
        return []
    out = [(p["a"], p["b"], p["p"]) for p in result.get("tukey") or result.get("comparisons") or [] if "a" in p]
    if not out and "p" in result and isinstance(result.get("columns"), list) and len(result["columns"]) == 2:
        out = [(result["columns"][0], result["columns"][1], result["p"])]
    return out


def _draw_stars(ax, table, cols, tops, result, s):
    if not s.get("stars", True) or s.get("horizontal"):
        return
    position = {table.columns[i].title: k for k, i in enumerate(cols)}
    pairs = [(position[a], position[b], p) for a, b, p in _pairs(result) if a in position and b in position]
    significant = [x for x in pairs if x[2] < 0.05] or (pairs if len(pairs) == 1 else [])
    if not significant:
        return
    top, low = max(tops), min(min(tops), 0)
    step = (top - low) * 0.09 or 1
    level = top + step * 0.6
    for a, b, p in sorted(significant, key=lambda x: abs(x[1] - x[0]))[:12]:
        ax.plot([a, a, b, b], [level, level + step * .25, level + step * .25, level], color="black", lw=.9)
        ax.text((a + b) / 2, level + step * .25, _stars(p), ha="center", va="bottom")
        level += step
    ax.set_ylim(top=level + step * .3)


def _groups(kind):
    def draw(ax, table, result, s):
        cols = [i for i in s.get("columns", range(len(table.columns))) if i < len(table.columns)]
        data = [table.values(i) for i in cols]
        if not any(data):
            raise ValueError("there is no data to draw")
        pos = np.arange(len(cols))
        horizontal = bool(s.get("horizontal"))
        tops = [max(d) if d else 0 for d in data]
        if kind == "bar":
            means = [np.mean(d) if d else 0 for d in data]
            errs = [_err(d, s.error) for d in data]
            colors = [s.color(k) for k in range(len(cols))]
            if horizontal:
                bars = ax.barh(pos, means, xerr=errs if s.error != "none" else None, capsize=4, color=colors, edgecolor="black", linewidth=.8)
            else:
                bars = ax.bar(pos, means, yerr=errs if s.error != "none" else None, capsize=4, color=colors, edgecolor="black", linewidth=.8)
            if s.get("values_on_bars"):
                ax.bar_label(bars, labels=[f"{m:.3g}" for m in means], label_type="center", color="white")
            tops = [max(top, m + e) for top, m, e in zip(tops, means, errs)]
        elif kind in ("box", "violin"):
            safe = [d or [np.nan] for d in data]
            if kind == "box":
                parts = ax.boxplot(safe, positions=pos, widths=.55, patch_artist=True, orientation="horizontal" if horizontal else "vertical", medianprops=dict(color="black"))
                for k, patch in enumerate(parts["boxes"]):
                    patch.set(facecolor=s.color(k), alpha=.45)
            else:
                if any(len(d) < 2 for d in data):
                    raise ValueError("a violin plot needs at least 2 values per group")
                parts = ax.violinplot(data, positions=pos, showmedians=True, widths=.75, orientation="horizontal" if horizontal else "vertical")
                for k, body in enumerate(parts["bodies"]):
                    body.set(facecolor=s.color(k), edgecolor="black", alpha=.55)
        elif kind == "dots":
            for k, d in enumerate(data):
                if d:
                    centre = float(np.median(d) if s.get("centre") == "median" else np.mean(d))
                    e = _err(d, s.error)
                    if horizontal:
                        ax.plot([centre, centre], [k - .25, k + .25], color="black", lw=s.line)
                        ax.errorbar(centre, k, xerr=e or None, color="black", capsize=4)
                    else:
                        ax.plot([k - .25, k + .25], [centre, centre], color="black", lw=s.line)
                        ax.errorbar(k, centre, yerr=e or None, color="black", capsize=4)
                    tops[k] = max(tops[k], centre + e)
        if s.get("points", True) or kind == "dots":
            rng = np.random.default_rng(0)
            for k, (p, d) in enumerate(zip(pos, data)):
                jitter = p + rng.uniform(-.12, .12, len(d))
                color = s.color(k) if kind == "dots" else "black"
                x, y = (d, jitter) if horizontal else (jitter, d)
                ax.scatter(x, y, s=s.size ** 2 * .7, marker=s.symbol, color=color, zorder=3)
        names = [table.columns[i].title for i in cols]
        (ax.set_yticks if horizontal else ax.set_xticks)(pos)
        (ax.set_yticklabels if horizontal else ax.set_xticklabels)(names)
        _draw_stars(ax, table, cols, tops, result, s)
    return draw


def _before_after(ax, table, result, s):
    cols = [i for i in s.get("columns", range(len(table.columns))) if i < len(table.columns)]
    rows = []
    for r in range(table.n_rows()):
        vals = []
        for i in cols:
            sub = table.columns[i].subcolumns[0]
            vals.append(sub[r] if r < len(sub) and isinstance(sub[r], (int, float)) and (i, 0, r) not in table.excluded else None)
        if all(v is not None for v in vals):
            rows.append(vals)
    if not rows:
        raise ValueError("needs rows with a value in every column")
    for vals in rows:
        ax.plot(range(len(cols)), vals, "-", marker=s.symbol, ms=s.size, lw=s.line * .7, color=s.color(0), alpha=.7)
    ax.set_xticks(range(len(cols)))
    ax.set_xticklabels([table.columns[i].title for i in cols])
    _draw_stars(ax, table, cols, [max(r[k] for r in rows) for k in range(len(cols))], result, s)


def _estimation(ax, table, result, s):
    """Both groups, and beside them the difference of means with its 95 % confidence interval."""
    if len(table.columns) < 2:
        raise ValueError("needs two columns")
    a, b = (np.array(table.values(i)) for i in (0, 1))
    if len(a) < 2 or len(b) < 2:
        raise ValueError("each group needs at least 2 values")
    rng = np.random.default_rng(0)
    for k, d in enumerate((a, b)):
        ax.scatter(k + rng.uniform(-.1, .1, len(d)), d, s=s.size ** 2 * .8, marker=s.symbol, color=s.color(k))
        ax.plot([k - .22, k + .22], [d.mean()] * 2, color="black", lw=s.line)
    se = math.sqrt(a.var(ddof=1) / len(a) + b.var(ddof=1) / len(b))
    df = se ** 4 / ((a.var(ddof=1) / len(a)) ** 2 / (len(a) - 1) + (b.var(ddof=1) / len(b)) ** 2 / (len(b) - 1))
    diff, h = b.mean() - a.mean(), st.t.ppf(.975, df) * se
    ax.errorbar(2, a.mean() + diff, yerr=h, fmt="D", color="black", capsize=5)
    ax.axhline(a.mean(), color="grey", lw=.8, ls=":")
    ax.set_xticks([0, 1, 2])
    ax.set_xticklabels([table.columns[0].title, table.columns[1].title, "Difference\n(95 % CI)"])
    right = ax.secondary_yaxis("right", functions=(lambda y: y - a.mean(), lambda d: d + a.mean()))
    right.set_ylabel("Difference of means")


def _xy(kind):
    def draw(ax, table, result, s):
        if table.kind != "xy":
            raise ValueError("this graph needs an XY table")
        cols = [i for i in s.get("columns", range(len(table.columns))) if i < len(table.columns)]
        xc = table.x.subcolumns[0]
        for k, i in enumerate(cols):
            c = table.columns[i]
            xs, ms, es = [], [], []
            for r in range(table.n_rows()):
                x = xc[r] if r < len(xc) else None
                point = _point(table, i, r, s.error)
                if isinstance(x, (int, float)) and point and not (s.get("log_x") and x <= 0):
                    xs.append(x)
                    ms.append(point[0])
                    es.append(point[1:])
            es = np.array(es).T if es else None
            fmt = s.symbol + ("-" if kind == "line" else "")
            kw = dict(color=s.color(k), ms=s.size + 1, lw=s.line, label=c.title)
            if len(c.subcolumns) > 1 and s.error != "none" and es is not None:
                ax.errorbar(xs, ms, yerr=es, fmt=fmt if kind == "line" else s.symbol, capsize=3, **kw)
            else:
                ax.plot(xs, ms, fmt if kind == "line" else s.symbol, **kw)
        if result and "curve" in result:
            x, y = np.array(result["curve"]["x"]), np.array(result["curve"]["y"])
            keep = x > 0 if s.get("log_x") else np.ones(len(x), bool)
            ax.plot(x[keep], y[keep], "-", color="black", lw=s.line, label="fit")
            c = result["curve"]
            if s.get("bands") and "ci_low" in c:
                ax.fill_between(x[keep], np.array(c["ci_low"])[keep], np.array(c["ci_high"])[keep], color="grey", alpha=.2, label="95 % confidence band")
            elif s.get("bands") and "slope" in result and "error_ratio_sd_x_over_sd_y" not in result:
                _band(ax, table, result, x)
            if s.get("prediction") and "pi_low" in c:
                ax.plot(x[keep], np.array(c["pi_low"])[keep], ":", color="grey", lw=1)
                ax.plot(x[keep], np.array(c["pi_high"])[keep], ":", color="grey", lw=1, label="95 % prediction band")
        for k, f in enumerate(result.get("fits", []) if result else []):
            ax.plot(f["x"], f["y"], "-", color=s.color(k), lw=s.line)
        if s.get("identity"):
            lo, hi = ax.get_xlim()
            ax.plot([lo, hi], [lo, hi], color="grey", ls="--", lw=.9, label="identity")
        return {"legend": len(cols) > 1 or bool(result and "curve" in result)}
    return draw


def _band(ax, table, result, grid):
    from .stats import _xy as points
    ycol = next((i for i, c in enumerate(table.columns) if c.title == result.get("y_column")), 0)
    x, y = points(table, ycol)
    if len(x) < 3:
        return
    res = y - (result["slope"] * x + result["intercept"])
    sy = math.sqrt(res @ res / (len(x) - 2))
    h = st.t.ppf(.975, len(x) - 2) * sy * np.sqrt(1 / len(x) + (grid - x.mean()) ** 2 / ((x - x.mean()) ** 2).sum())
    fit = result["slope"] * grid + result["intercept"]
    ax.fill_between(grid, fit - h, fit + h, color="grey", alpha=.2, label="95 % band")


def _survival(ax, table, result, s):
    if not result or "curves" not in result:
        raise ValueError("a survival graph needs a linked survival analysis")
    for k, c in enumerate(result["curves"]):
        t = [p["t"] for p in c["points"]]
        sv = [p["s"] for p in c["points"]]
        end = max(c["times"]) if c.get("times") else t[-1]
        ax.step(t + [end], sv + [sv[-1]], where="post", color=s.color(k), lw=s.line, label=f"{c['title']} (n={c['n']})")
        if c["censor_times"]:
            y = [sv[max(0, bisect.bisect_right(t, ct) - 1)] for ct in c["censor_times"]]
            ax.plot(c["censor_times"], y, "|", color=s.color(k), ms=9)
    ax.set_ylim(0, 1.05)
    ax.set_ylabel("Fraction surviving")
    if s.get("risk_table", True) and all("times" in c for c in result["curves"]):
        end = max(max(c["times"]) for c in result["curves"])
        ax.set_xlim(0, end * 1.04)
        ticks = [v for v in matplotlib.ticker.MaxNLocator(6).tick_values(0, end) if 0 <= v <= end]
        ax.set_xticks(ticks)
        rows = [[sum(x >= v for x in c["times"]) for v in ticks] for c in result["curves"]]
        trans = ax.get_xaxis_transform()
        ax.text(0, -0.17, "Number at risk", transform=trans, fontweight="bold", ha="left")
        for k, (c, row) in enumerate(zip(result["curves"], rows)):
            y = -0.24 - 0.065 * k
            ax.text(-0.02, y, c["title"], transform=ax.transAxes, ha="right", color=s.color(k))
            for v, n in zip(ticks, row):
                ax.text(v, y, str(n), transform=trans, ha="center", color=s.color(k))


def _grouped(ax, table, result, s):
    n_rows, n_cols = table.n_rows(), len(table.columns)
    stacked = bool(s.get("stacked"))
    w = .8 if stacked else .8 / max(n_cols, 1)
    base = np.zeros(n_rows)
    horizontal = bool(s.get("horizontal"))
    for i, c in enumerate(table.columns):
        points = [_point(table, i, r, s.error) or (0, 0.0, 0.0) for r in range(n_rows)]
        ms = [p[0] for p in points]
        es = np.array([p[1:] for p in points]).T
        at = np.arange(n_rows) + (0 if stacked else i * w)
        kw = dict(color=s.color(i), label=c.title, edgecolor="black", linewidth=.6, capsize=3)
        err = es if s.error != "none" and es.size and es.any() else None
        if horizontal:
            ax.barh(at, ms, w, left=base if stacked else None, xerr=err, **kw)
        else:
            ax.bar(at, ms, w, bottom=base if stacked else None, yerr=err, **kw)
        base = base + np.array(ms)
    centre = np.arange(n_rows) + (0 if stacked else w * (n_cols - 1) / 2)
    names = [table.row_titles[r] if r < len(table.row_titles) and table.row_titles[r] else str(r + 1) for r in range(n_rows)]
    (ax.set_yticks if horizontal else ax.set_xticks)(centre)
    (ax.set_yticklabels if horizontal else ax.set_xticklabels)(names)


def _matrix(table):
    """Rows x columns of means, with their names; text columns are left out."""
    cols = [i for i, c in enumerate(table.columns) if not any(isinstance(v, str) for s_ in c.subcolumns for v in s_)]
    m, names = [], []
    for r in range(table.n_rows()):
        row = []
        for i in cols:
            vals = [s_[r] for j, s_ in enumerate(table.columns[i].subcolumns) if r < len(s_) and isinstance(s_[r], (int, float)) and (i, j, r) not in table.excluded]
            row.append(np.mean(vals) if vals else np.nan)
        if not all(np.isnan(row)):
            m.append(row)
            title = table.row_titles[r] if r < len(table.row_titles) else ""
            if not title and table.x is not None and r < len(table.x.subcolumns[0]):
                title = f"{table.x.subcolumns[0][r]:g}" if isinstance(table.x.subcolumns[0][r], float) else ""
            names.append(title or str(r + 1))
    return np.array(m, float), names, [table.columns[i].title for i in cols]


def _stacked_contingency(ax, table, result, s):
    m, rows, cols = _matrix(table)
    m = np.nan_to_num(m)
    if s.get("percent", True):
        m = 100 * m / np.where(m.sum(1, keepdims=True) == 0, 1, m.sum(1, keepdims=True))
    stacked = s.get("stacked", True)
    w = .7 if stacked else .8 / len(cols)
    base = np.zeros(len(rows))
    for i, name in enumerate(cols):
        at = np.arange(len(rows)) + (0 if stacked else i * w - .4 + w / 2)
        ax.bar(at, m[:, i], w, bottom=base if stacked else None, color=s.color(i), label=name, edgecolor="black", linewidth=.6)
        base += m[:, i]
    ax.set_xticks(range(len(rows)))
    ax.set_xticklabels(rows)
    ax.set_ylabel("Percent" if s.get("percent", True) else "Count")
    if result and "p" in result and s.get("stars", True):
        ax.set_title(f"P = {result['p']:.4g}")


def _pie(ax, table, result, s):
    m, rows, _ = _matrix(table)
    values = np.nan_to_num(m[:, 0])
    if values.sum() <= 0 or (values < 0).any():
        raise ValueError("a pie needs non-negative values with a positive total")
    ax.pie(values, labels=rows, colors=[s.color(k) for k in range(len(rows))], autopct="%1.1f%%", startangle=90, counterclock=False,
           wedgeprops=dict(width=.45 if s.get("donut") else 1, edgecolor="white"), pctdistance=.78 if s.get("donut") else .6)
    ax.set_aspect("equal")
    return {"no_axes": True}


def _heatmap(ax, table, result, s):
    if result and "matrix" in result and "rows" not in result["matrix"]:
        m, rows, cols = np.array(result["matrix"]["values"]), result["matrix"]["names"], result["matrix"]["names"]
    elif result and "linkage" in result:
        order = hierarchy.leaves_list(np.array(result["linkage"]))
        m, rows, cols = np.array(result["values"])[order], [result["labels"][i] for i in order], result["variables"]
    else:
        m, rows, cols = _matrix(table)
    if not m.size:
        raise ValueError("there is no numeric data to draw")
    if s.get("cluster") and not result and not np.isnan(m).any():
        if m.shape[0] > 2:
            order = hierarchy.leaves_list(hierarchy.linkage(m, "average"))
            m, rows = m[order], [rows[i] for i in order]
        if m.shape[1] > 2:
            order = hierarchy.leaves_list(hierarchy.linkage(m.T, "average"))
            m, cols = m[:, order], [cols[i] for i in order]
    cmap = s.get("cmap") if s.get("cmap") in ("RdBu_r", "viridis", "Blues", "magma") else "RdBu_r"
    im = ax.imshow(m, aspect="auto", cmap=cmap)
    ax.set_xticks(range(len(cols)))
    ax.set_xticklabels(cols, rotation=45, ha="right")
    if len(rows) <= 60:
        ax.set_yticks(range(len(rows)))
        ax.set_yticklabels(rows)
    if s.get("annotate") and m.size <= 400:
        for r in range(m.shape[0]):
            for c in range(m.shape[1]):
                if not np.isnan(m[r, c]):
                    ax.text(c, r, f"{m[r, c]:.2g}", ha="center", va="center", fontsize=8,
                            color="white" if abs(im.norm(m[r, c]) - .5) > .3 else "black")
    ax.figure.colorbar(im, ax=ax, shrink=.85)
    return {"no_axes": True}


def _column(table, i):
    sub = table.columns[i].subcolumns[0]
    return [sub[r] if r < len(sub) and (i, 0, r) not in table.excluded else None for r in range(table.n_rows())]


def _index(table, value, default=None):
    try:
        i = int(value)
    except (TypeError, ValueError):
        return default
    return i if 0 <= i < len(table.columns) else default


def _bubble(ax, table, result, s):
    xi, yi = _index(table, s.get("xvar"), 0), _index(table, s.get("yvar"), 1)
    ci, zi = _index(table, s.get("colorvar")), _index(table, s.get("sizevar"))
    if yi is None or xi is None or len(table.columns) < 2:
        raise ValueError("choose an X and a Y variable")
    x, y = _column(table, xi), _column(table, yi)
    rows = [r for r in range(table.n_rows()) if isinstance(x[r], (int, float)) and isinstance(y[r], (int, float))]
    if not rows:
        raise ValueError("the X and Y variables must be numeric")
    groups = _column(table, ci) if ci is not None else [None] * table.n_rows()
    if result and "assignment" in result and ci is None and len(result["assignment"]) == len(rows):
        groups = [None] * table.n_rows()
        for r, g in zip(rows, result["assignment"]):
            groups[r] = f"cluster {g}"
    sizes = np.full(table.n_rows(), s.size ** 2 * 1.2)
    if zi is not None:
        z = _column(table, zi)
        numbers = [v for v in z if isinstance(v, (int, float))]
        if numbers:
            lo, span = min(numbers), (max(numbers) - min(numbers)) or 1
            sizes = np.array([20 + 380 * (v - lo) / span if isinstance(v, (int, float)) else 20 for v in z])
    levels = sorted({str(groups[r]) for r in rows if groups[r] is not None})
    if len(levels) > 12:
        raise ValueError("colour by a variable with at most 12 different values")
    for k, level in enumerate(levels or [None]):
        sel = [r for r in rows if level is None or str(groups[r]) == level]
        px, py = np.array([x[r] for r in sel], float), np.array([y[r] for r in sel], float)
        ax.scatter(px, py, s=sizes[sel], marker=s.symbol, color=s.color(k), alpha=.75, label=level)
        if s.get("ellipses") and len(sel) > 2:
            cov = np.cov(px, py)
            vals, vecs = np.linalg.eigh(cov)
            angle = math.degrees(math.atan2(vecs[1, 1], vecs[0, 1]))
            r95 = math.sqrt(st.chi2.ppf(.95, 2))
            ax.add_patch(Ellipse((px.mean(), py.mean()), 2 * r95 * math.sqrt(max(vals[1], 0)), 2 * r95 * math.sqrt(max(vals[0], 0)),
                                 angle=angle, fill=False, color=s.color(k), lw=s.line))
        if s.get("hulls") and len(sel) > 2:
            pts = np.column_stack([px, py])
            try:
                hull = ConvexHull(pts)
                ax.fill(pts[hull.vertices, 0], pts[hull.vertices, 1], color=s.color(k), alpha=.12)
            except QhullError:
                pass
    if s.get("labels") and len(rows) <= 100:
        for r in rows:
            title = table.row_titles[r] if r < len(table.row_titles) and table.row_titles[r] else str(r + 1)
            ax.annotate(title, (x[r], y[r]), fontsize=8, xytext=(3, 3), textcoords="offset points")
    if result and "curve" in result:
        ax.plot(result["curve"]["x"], result["curve"]["y"], color="black", lw=s.line, label="fitted probability")
    ax.set_xlabel(table.columns[xi].title)
    ax.set_ylabel(table.columns[yi].title)


def _dendrogram(ax, table, result, s):
    if not result or "linkage" not in result:
        raise ValueError("a dendrogram needs a linked hierarchical clustering")
    k = len(set(result["assignment"]))
    z = np.array(result["linkage"])
    threshold = (z[-k, 2] + z[-k + 1, 2]) / 2 if 1 < k <= len(z) else 0
    hierarchy.set_link_color_palette([s.color(i) for i in range(8)])
    hierarchy.dendrogram(z, labels=result["labels"], ax=ax, color_threshold=threshold, above_threshold_color="grey",
                         leaf_rotation=90, leaf_font_size=8)
    ax.set_ylabel("Distance")
    return {"legend": False}


def _silhouette(ax, table, result, s):
    if not result or "silhouettes" not in result:
        raise ValueError("a silhouette plot needs a linked k-means analysis")
    y = 0
    for k, cluster in enumerate(sorted(set(result["assignment"]))):
        values = sorted(v for v, c in zip(result["silhouettes"], result["assignment"]) if c == cluster)
        ax.barh(range(y, y + len(values)), values, height=1.0, color=s.color(k), label=f"cluster {cluster}")
        y += len(values) + 1
    ax.axvline(result["mean_silhouette"], color="black", ls="--", lw=.9, label="mean")
    ax.set_xlabel("Silhouette width")
    ax.set_yticks([])


def _pca(ax, table, result, s):
    if not result or "scores" not in result:
        raise ValueError("this graph needs a linked principal component analysis")
    sc = result["scores"]
    ax.scatter(sc["x"], sc["y"], s=s.size ** 2 * 1.2, marker=s.symbol, color=s.color(0))
    if s.get("labels") and len(sc["x"]) <= 100:
        for label, x, y in zip(sc["labels"], sc["x"], sc["y"]):
            ax.annotate(label, (x, y), fontsize=8, xytext=(3, 3), textcoords="offset points")
    ax.axhline(0, color="grey", lw=.6)
    ax.axvline(0, color="grey", lw=.6)
    ax.set_xlabel(f"PC1 ({result['groups'][0]['percent_of_variance']:.1f} %)")
    ax.set_ylabel(f"PC2 ({result['groups'][1]['percent_of_variance']:.1f} %)")


def _forest(ax, table, result, s):
    rows = []
    for p in (result or {}).get("parameters", []):
        if "hazard_ratio" in p:
            rows.append((p["name"], p["hazard_ratio"], *p["hazard_ratio_ci95"]))
        elif "odds_ratio" in p and p["name"] != "Intercept":
            rows.append((p["name"], p["odds_ratio"], math.exp(p["value"] - 1.96 * p["se"]), math.exp(p["value"] + 1.96 * p["se"])))
    if not rows:
        raise ValueError("a forest plot needs a linked Cox or logistic regression")
    for k, (name, ratio, lo, hi) in enumerate(rows):
        ax.plot([lo, hi], [k, k], color="black", lw=s.line)
        ax.plot(ratio, k, "s", color=s.color(0), ms=s.size + 3)
    ax.axvline(1, color="grey", ls="--", lw=.9)
    ax.set_xscale("log")
    ax.set_yticks(range(len(rows)))
    ax.set_yticklabels([r[0] for r in rows])
    ax.invert_yaxis()
    ax.set_xlabel("Ratio (95 % CI)")


def _histogram(ax, table, result, s):
    if not result or "bins" not in result:
        raise ValueError("a histogram needs a linked frequency distribution")
    bins, series = result["bins"], result["series"]
    width = result["bin_width"]
    k = len(series)
    for j, name in enumerate(series):
        left = [b["bin_start"] + width * j / k for b in bins]
        ax.bar(left, [b.get(name, 0) for b in bins], width=width / k, align="edge", color=s.color(j), edgecolor="white", lw=.5, label=name)
    ax.set_ylabel({"counts": "Count", "percent": "Percent", "cumulative": "Cumulative count", "cumulative_percent": "Cumulative percent"}[result["output"]])
    return {"legend": k > 1}


def _bland_altman(ax, table, result, s):
    if not result or "plot" not in result or "average" not in result["plot"]:
        raise ValueError("this graph needs a linked Bland-Altman analysis")
    ax.plot(result["plot"]["average"], result["plot"]["difference"], s.symbol, color=s.color(0), ms=s.size + 1)
    ax.axhline(result["bias"], color="black", lw=s.line, label=f"bias {result['bias']:.3g}")
    for name in ("lower_limit_of_agreement", "upper_limit_of_agreement"):
        ax.axhline(result[name], color="grey", ls="--", lw=1)
    ax.axhline(0, color="grey", lw=.5)
    ax.set_xlabel("Average of the two methods")
    ax.set_ylabel(result["difference"])
    return {"legend": True}


def _roc(ax, table, result, s):
    if not result or "plot" not in result or "fpr" not in result["plot"]:
        raise ValueError("this graph needs a linked ROC analysis")
    ax.plot(np.array(result["plot"]["fpr"]) * 100, np.array(result["plot"]["tpr"]) * 100, "-", color=s.color(0), lw=s.line,
            label=f"area {result['area']:.3f}")
    ax.plot([0, 100], [0, 100], color="grey", ls="--", lw=.9)
    ax.set_xlabel("100 % - specificity %")
    ax.set_ylabel("Sensitivity %")
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 100)
    return {"legend": True}


def _qq(ax, table, result, s):
    if table.kind != "column":
        raise ValueError("a normal QQ plot needs a column table")
    cols = [i for i in s.get("columns", range(len(table.columns))) if i < len(table.columns)]
    for k, i in enumerate(cols):
        v = np.sort(np.array(table.values(i), float))
        if len(v) < 3:
            continue
        q = st.norm.ppf((np.arange(1, len(v) + 1) - 0.375) / (len(v) + 0.25))
        ax.plot(q, v, s.symbol, color=s.color(k), ms=s.size + 1, label=table.columns[i].title)
        sd = v.std(ddof=1)
        ax.plot(q, v.mean() + sd * q, "-", color=s.color(k), lw=.8)
    ax.set_xlabel("Expected normal quantile")
    ax.set_ylabel("Actual value")
    return {"legend": len(cols) > 1}


def _residuals(ax, table, result, s):
    if not result or "residuals" not in result:
        raise ValueError("a residual plot needs a linked linear or non-linear regression")
    ax.plot(result["residuals"]["x"], result["residuals"]["r"], s.symbol, color=s.color(0), ms=s.size + 1)
    ax.axhline(0, color="black", lw=.8)
    ax.set_ylabel("Residual")
    return {"legend": False}


def _biplot(ax, table, result, s):
    _pca(ax, table, result, s)
    m = result["matrix"]
    sc = np.array([result["scores"]["x"], result["scores"]["y"]])
    load = np.array(m["values"])[:, :2]
    scale = np.abs(sc).max() / max(np.abs(load).max(), 1e-12) * 0.8
    for name, (a, b) in zip(m["rows"], load):
        ax.annotate("", (a * scale, b * scale), (0, 0), arrowprops={"arrowstyle": "->", "color": s.color(1), "lw": 1})
        ax.text(a * scale * 1.08, b * scale * 1.08, name, color=s.color(1), fontsize=8, ha="center", va="center")


def _scree(ax, table, result, s):
    if not result or "groups" not in result or "eigenvalue" not in (result["groups"] or [{}])[0]:
        raise ValueError("a scree plot needs a linked principal component analysis")
    g = result["groups"]
    k = np.arange(1, len(g) + 1)
    ax.bar(k, [x["percent_of_variance"] for x in g], color=s.color(0), label="each component")
    ax.plot(k, np.cumsum([x["percent_of_variance"] for x in g]), "o-", color=s.color(1), lw=s.line, label="cumulative")
    ax.set_xticks(k)
    ax.set_xlabel("Component")
    ax.set_ylabel("% of variance")


def _volcano(ax, table, result, s):
    rows = (result or {}).get("comparisons", [])
    if not rows or "difference" not in rows[0]:
        raise ValueError("a volcano plot needs linked multiple t tests")
    thr = s.number("threshold", 1, 0)
    d = np.array([r["difference"] for r in rows])
    lp = -np.log10(np.clip([r["p_raw"] for r in rows], 1e-300, 1))
    hit = np.array([r["significant_0.05"] for r in rows]) & (np.abs(d) >= thr)
    ax.scatter(d[~hit], lp[~hit], s=s.size ** 2, color="grey", alpha=.6, label="not significant")
    ax.scatter(d[hit], lp[hit], s=s.size ** 2, color=s.color(1), label="significant")
    if s.get("labels", True):
        for r, x, y, h in zip(rows, d, lp, hit):
            if h:
                ax.annotate(str(r["row"]), (x, y), fontsize=7, xytext=(3, 3), textcoords="offset points")
    for v in (-thr, thr):
        ax.axvline(v, color="grey", ls=":", lw=.8)
    ax.set_xlabel(" - ".join(result.get("columns", ["difference"])))
    ax.set_ylabel("-log10(P), uncorrected")


def _nested_dots(ax, table, result, s):
    """Each group a block of subgroup columns: points per subgroup in its own colour, a line at each subgroup centre."""
    cols = [i for i in s.get("columns", range(len(table.columns))) if i < len(table.columns)]
    pos, ticks, names, tops, rng = 0.0, [], [], [], np.random.default_rng(0)
    for i in cols:
        col, start = table.columns[i], pos
        top = None
        for sub in range(len(col.subcolumns)):
            d = table.values(i, sub)
            if d:
                centre = float(np.median(d) if s.get("centre") == "median" else np.mean(d))
                ax.scatter(pos + rng.uniform(-.15, .15, len(d)), d, s=s.size ** 2 * .6, marker=s.symbol, color=s.color(sub), zorder=3)
                ax.plot([pos - .3, pos + .3], [centre, centre], color="black", lw=s.line)
                top = max(d) if top is None else max(top, max(d))
            pos += 1
        ticks.append((start + pos - 1) / 2)
        names.append(col.title)
        tops.append(top or 0)
        pos += 1
    if not ticks:
        raise ValueError("there is no data to draw")
    ax.set_xticks(ticks)
    ax.set_xticklabels(names)
    if result and result.get("p") is not None and len(cols) == 2:
        y = max(tops) * 1.05 if max(tops) > 0 else 1
        ax.plot([ticks[0], ticks[0], ticks[1], ticks[1]], [y, y * 1.02, y * 1.02, y], color="black", lw=1)
        ax.text(sum(ticks) / 2, y * 1.03, _stars(result["p"]), ha="center", va="bottom")


DRAW = {"bar": _groups("bar"), "box": _groups("box"), "violin": _groups("violin"), "dots": _groups("dots"),
        "before_after": _before_after, "estimation": _estimation, "scatter": _xy("scatter"), "line": _xy("line"),
        "grouped": _grouped, "stacked_contingency": _stacked_contingency, "pie": _pie, "survival": _survival, "heatmap": _heatmap,
        "bubble": _bubble, "dendrogram": _dendrogram, "silhouette": _silhouette, "pca": _pca, "forest": _forest,
        "histogram": _histogram, "bland_altman": _bland_altman, "roc": _roc, "qq": _qq, "residuals": _residuals,
        "biplot": _biplot, "scree": _scree, "volcano": _volcano, "nested_dots": _nested_dots}


def layout(images, columns=2, fmt="png", dpi=150, title=""):
    """A page with several graphs (already rendered as PNG) in a grid."""
    if fmt not in FORMATS:
        raise ValueError(f"format must be one of {sorted(FORMATS)}")
    if not images:
        raise ValueError("choose at least one graph for the page")
    columns = max(1, min(int(columns), 4, len(images)))
    rows = math.ceil(len(images) / columns)
    with LOCK:
        fig = Figure(figsize=(5 * columns, 3.7 * rows), dpi=dpi)
        FigureCanvasAgg(fig)
        for k, png in enumerate(images):
            ax = fig.add_subplot(rows, columns, k + 1)
            ax.imshow(matplotlib.image.imread(io.BytesIO(png), format="png"))
            ax.axis("off")
            ax.set_title(chr(65 + k) if k < 26 else str(k + 1), loc="left", fontweight="bold")
        if title:
            fig.suptitle(title)
        fig.tight_layout()
        buf = io.BytesIO()
        fig.savefig(buf, format=fmt, dpi=dpi)
        return buf.getvalue()

"""Statistical analyses. Each takes a DataTable + params and returns a JSON-able dict.

t-test (unpaired Student/Welch, paired), one-way ANOVA (+Tukey), two-way ANOVA (type III),
linear regression, non-linear regression, Kaplan-Meier survival (+log-rank), correlation.
Built on numpy/scipy; the tests cross-check results against independent formulas.
"""
from __future__ import annotations
import math
import numpy as np
from scipy import stats as st
from scipy import optimize

from . import comparisons, summary


def _cols(table, params, minimum=1):
    idx = params.get("columns")
    if idx is None:
        idx = list(range(len(table.columns)))
    if len(idx) < minimum:
        raise ValueError(f"need at least {minimum} column(s)")
    return [int(i) for i in idx]


def describe(v):
    v = np.asarray(v, float)
    n = len(v)
    if n == 0:
        return {"n": 0}
    out = {"n": n, "mean": float(v.mean()), "min": float(v.min()), "max": float(v.max()), "median": float(np.median(v))}
    if n > 1:
        sd = float(v.std(ddof=1))
        sem = sd / math.sqrt(n)
        h = st.t.ppf(0.975, n - 1) * sem
        out.update(sd=sd, sem=sem, ci95=[float(v.mean() - h), float(v.mean() + h)])
    return out


def descriptive(table, params):
    return {"columns": [{"title": table.columns[i].title, **describe(table.values(i))} for i in _cols(table, params)]}


# ------------------------------------------------------------------ t-test
def ttest(table, params):
    a, b = _cols(table, params, 2)[:2]
    paired = bool(params.get("paired", False))
    equal_var = bool(params.get("equal_var", False))  # Prism default: Welch
    alt = params.get("alternative", "two-sided")
    ca, cb = table.columns[a], table.columns[b]
    if paired:
        xs, ys = [], []
        for r in range(table.n_rows()):
            va = _row_mean(table, a, r)
            vb = _row_mean(table, b, r)
            if va is not None and vb is not None:
                xs.append(va); ys.append(vb)
        if len(xs) < 2:
            raise ValueError("paired t-test needs at least 2 complete pairs")
        r = st.ttest_rel(xs, ys, alternative=alt)
        d = np.array(xs) - np.array(ys)
        n = len(d)
        se = d.std(ddof=1) / math.sqrt(n)
        h = st.t.ppf(0.975, n - 1) * se
        return {"test": "Paired t-test", "t": float(r.statistic), "df": n - 1, "p": float(r.pvalue),
                "mean_difference": float(d.mean()), "se_difference": float(se),
                "ci95_difference": [float(d.mean() - h), float(d.mean() + h)], "pairs": n,
                "correlation": float(np.corrcoef(xs, ys)[0, 1]) if n > 2 else None,
                "significant_0.05": bool(r.pvalue < 0.05), "alternative": alt, "columns": [ca.title, cb.title]}
    va, vb = np.array(table.values(a)), np.array(table.values(b))
    if len(va) < 2 or len(vb) < 2:
        raise ValueError("each group needs at least 2 values")
    r = st.ttest_ind(va, vb, equal_var=equal_var, alternative=alt)
    diff = va.mean() - vb.mean()
    v1, v2 = va.var(ddof=1) / len(va), vb.var(ddof=1) / len(vb)
    if equal_var:
        df = len(va) + len(vb) - 2
        sp2 = ((len(va) - 1) * va.var(ddof=1) + (len(vb) - 1) * vb.var(ddof=1)) / df
        se = math.sqrt(sp2 * (1 / len(va) + 1 / len(vb)))
    else:
        se = math.sqrt(v1 + v2)
        df = (v1 + v2) ** 2 / (v1 ** 2 / (len(va) - 1) + v2 ** 2 / (len(vb) - 1))
    h = st.t.ppf(0.975, df) * se
    f = max(va.var(ddof=1), vb.var(ddof=1)) / min(va.var(ddof=1), vb.var(ddof=1)) if min(va.var(ddof=1), vb.var(ddof=1)) > 0 else float("inf")
    pooled = math.sqrt(((len(va) - 1) * va.var(ddof=1) + (len(vb) - 1) * vb.var(ddof=1)) / (len(va) + len(vb) - 2))
    return {"test": "Unpaired t-test" + ("" if equal_var else " with Welch's correction"), "t": float(r.statistic),
            "cohens_d": float(diff / pooled) if pooled > 0 else None,
            "df": float(df), "p": float(r.pvalue), "mean_difference": float(diff), "se_difference": float(se),
            "ci95_difference": [float(diff - h), float(diff + h)], "n": [len(va), len(vb)],
            "means": [float(va.mean()), float(vb.mean())], "f_ratio_variances": float(f),
            "significant_0.05": bool(r.pvalue < 0.05), "alternative": alt, "columns": [ca.title, cb.title]}


def _row_mean(table, col, r):
    c = table.columns[col]
    vals = [s[r] for k, s in enumerate(c.subcolumns) if r < len(s) and isinstance(s[r], (int, float)) and (col, k, r) not in table.excluded]
    return float(np.mean(vals)) if vals else None


# ------------------------------------------------------------------ ANOVA
def anova1(table, params):
    idx = _cols(table, params, 2)
    groups = [np.array(table.values(i)) for i in idx]
    if any(len(g) < 1 for g in groups):
        raise ValueError("every group needs data")
    k, n = len(groups), sum(len(g) for g in groups)
    if n - k < 1:
        raise ValueError("not enough data for ANOVA")
    allv = np.concatenate(groups)
    gm = allv.mean()
    ssb = sum(len(g) * (g.mean() - gm) ** 2 for g in groups)
    ssw = sum(((g - g.mean()) ** 2).sum() for g in groups)
    dfb, dfw = k - 1, n - k
    F = (ssb / dfb) / (ssw / dfw) if ssw > 0 else float("inf")
    p = float(st.f.sf(F, dfb, dfw))
    out = {"test": "Ordinary one-way ANOVA", "F": float(F), "df_between": dfb, "df_within": dfw, "p": p,
           "ss_between": float(ssb), "ss_within": float(ssw), "ms_between": float(ssb / dfb), "ms_within": float(ssw / dfw),
           "r_squared": float(ssb / (ssb + ssw)) if ssb + ssw > 0 else None, "significant_0.05": bool(p < 0.05),
           "groups": [{"title": table.columns[i].title, **describe(g)} for i, g in zip(idx, groups)]}
    posthoc = params.get("posthoc", "tukey")
    if posthoc in ("dunnett", "sidak", "bonferroni", "holm_sidak") and k > 2:
        out["comparisons"] = _post_tests(table, idx, groups, ssw / dfw, dfw, posthoc, params.get("control"))
        out["post_test"] = posthoc.replace("_", "-").title()
    if posthoc == "tukey" and all(len(g) > 0 for g in groups) and k > 2:
        t = st.tukey_hsd(*groups)
        ci = t.confidence_interval(0.95)
        pairs = []
        for i in range(k):
            for j in range(i + 1, k):
                pairs.append({"a": table.columns[idx[i]].title, "b": table.columns[idx[j]].title,
                              "mean_difference": float(groups[i].mean() - groups[j].mean()),
                              "ci95": [float(ci.low[i][j]), float(ci.high[i][j])], "p": float(t.pvalue[i][j]),
                              "significant_0.05": bool(t.pvalue[i][j] < 0.05)})
        out["tukey"] = pairs
    return out


def _post_tests(table, idx, groups, mse, dfw, method, control):
    """Comparisons after ANOVA with the pooled variance; Dunnett compares every column with the control."""
    c = idx.index(int(control)) if control not in (None, "") and int(control) in idx else 0
    if method == "dunnett":
        others = [i for i in range(len(groups)) if i != c]
        res = st.dunnett(*[groups[i] for i in others], control=groups[c], random_state=0)
        return [{"a": table.columns[idx[i]].title, "b": table.columns[idx[c]].title,
                 "mean_difference": float(groups[i].mean() - groups[c].mean()), "p": float(p), "significant_0.05": bool(p < 0.05)}
                for i, p in zip(others, res.pvalue)]
    from .stats_extra import adjust_p
    pairs, raw = [], []
    for i in range(len(groups)):
        for j in range(i + 1, len(groups)):
            diff = groups[i].mean() - groups[j].mean()
            se = math.sqrt(mse * (1 / len(groups[i]) + 1 / len(groups[j])))
            raw.append(2 * st.t.sf(abs(diff / se), dfw) if se > 0 else 0.0)
            pairs.append({"a": table.columns[idx[i]].title, "b": table.columns[idx[j]].title, "mean_difference": float(diff)})
    for pair, p in zip(pairs, adjust_p(raw, method)):
        pair.update({"p": float(p), "significant_0.05": bool(p < 0.05)})
    return pairs


def anova2(table, params):
    """Two-way ANOVA, type III sums of squares. Rows = factor A, columns = factor B, replicates = subcolumns."""
    if table.kind != "grouped":
        raise ValueError("two-way ANOVA needs a grouped table")
    y, a, b = [], [], []
    for i, c in enumerate(table.columns):
        for s, sub in enumerate(c.subcolumns):
            for r, v in enumerate(sub):
                if isinstance(v, (int, float)) and (i, s, r) not in table.excluded:
                    y.append(float(v)); a.append(r); b.append(i)
    y, a, b = np.array(y), np.array(a), np.array(b)
    la, lb = sorted(set(a)), sorted(set(b))
    if len(la) < 2 or len(lb) < 2:
        raise ValueError("need at least 2 rows and 2 columns with data")
    cells = {}
    for ai, bi in zip(a, b):
        cells[(ai, bi)] = cells.get((ai, bi), 0) + 1
    if len(cells) < len(la) * len(lb):
        raise ValueError("two-way ANOVA needs data in every cell")
    replicated = min(cells.values()) >= 2

    def effects(levels, v):  # sum-to-zero coding
        m = np.zeros((len(v), len(levels) - 1))
        pos = {l: k for k, l in enumerate(levels)}
        for r, x in enumerate(v):
            k = pos[x]
            if k < len(levels) - 1:
                m[r, k] = 1
            else:
                m[r, :] = -1
        return m
    A, B = effects(la, a), effects(lb, b)
    AB = np.hstack([A[:, [i]] * B[:, [j]] for i in range(A.shape[1]) for j in range(B.shape[1])]) if replicated else np.zeros((len(y), 0))
    one = np.ones((len(y), 1))
    blocks = {"A": A, "B": B, "AxB": AB}
    full = np.hstack([one, A, B, AB])

    def rss(X):
        beta, *_ = np.linalg.lstsq(X, y, rcond=None)
        r = y - X @ beta
        return float(r @ r), np.linalg.matrix_rank(X)
    rss_full, rank_full = rss(full)
    dfe = len(y) - rank_full
    if dfe < 1:
        raise ValueError("no residual degrees of freedom (need replicates)")
    mse = rss_full / dfe
    names = {"A": params.get("row_name", "Row factor"), "B": params.get("col_name", "Column factor"), "AxB": "Interaction"}
    rows = []
    for key, blk in blocks.items():
        if blk.shape[1] == 0:
            continue
        reduced = np.hstack([one] + [m for k2, m in blocks.items() if k2 != key])
        r_red, rank_red = rss(reduced)
        ss, df = r_red - rss_full, rank_full - rank_red
        ms = ss / df
        F = ms / mse if mse > 0 else float("inf")
        rows.append({"source": names[key], "ss": float(ss), "df": int(df), "ms": float(ms), "F": float(F),
                     "p": float(st.f.sf(F, df, dfe)), "significant_0.05": bool(st.f.sf(F, df, dfe) < 0.05)})
    rows.append({"source": "Residual", "ss": rss_full, "df": int(dfe), "ms": mse})
    out = {"test": "Two-way ANOVA (type III)" + ("" if replicated else ", additive model (no replicates)"),
           "table": rows, "n": int(len(y)), "replicated": bool(replicated)}
    compare = params.get("compare") or "none"
    if compare != "none":
        out.update(_two_way_comparisons(table, params, compare, y, a, b, la, lb, mse, dfe, replicated))
    return out


def _two_way_comparisons(table, params, compare, y, a, b, la, lb, mse, dfe, replicated):
    """Simple effects (cells within a row or a column) or main effects, with the ANOVA's pooled error."""
    method = params.get("posthoc") or "tukey"
    if method not in comparisons.METHODS:
        raise ValueError("unknown multiple comparisons method")
    if not replicated:
        raise ValueError("multiple comparisons here need replicates in every cell")
    row_names = [table.row_titles[r] if r < len(table.row_titles) and table.row_titles[r] else f"Row {r + 1}" for r in la]
    col_names = [table.columns[c].title for c in lb]
    cell = [[y[(a == i) & (b == j)] for j in lb] for i in la]
    mean = np.array([[c.mean() for c in line] for line in cell])
    count = np.array([[len(c) for c in line] for line in cell], float)
    control = int(params.get("control") or 0)
    found = []
    if compare in ("columns_within_rows", "rows_within_columns"):
        by_row = compare == "columns_within_rows"
        m, n = (mean, count) if by_row else (mean.T, count.T)
        within, names = (row_names, col_names) if by_row else (col_names, row_names)
        for k, label in enumerate(within):                       # one family per row (or per column)
            for c in comparisons.family(m[k], 1 / n[k], n[k], names, mse, dfe, method, control):
                found.append({"within": label, **c})
    elif compare in ("column_means", "row_means"):
        by_col = compare == "column_means"
        m, n = (mean.T, count.T) if by_col else (mean, count)
        found = comparisons.family(m.mean(axis=1), (1 / n).sum(axis=1) / m.shape[1] ** 2, n.sum(axis=1),
                                   col_names if by_col else row_names, mse, dfe, method, control)
    else:
        raise ValueError("unknown kind of comparison")
    label = {"none": "Uncorrected (Fisher LSD)", "holm_sidak": "Holm-Sidak"}.get(method, method.title())
    return {"comparisons": found, "post_test": label}


# ------------------------------------------------------------------ regression
def _xy(table, ycol):
    if table.kind != "xy":
        raise ValueError("regression needs an XY table")
    xs, ys = [], []
    xc = table.x.subcolumns[0]
    c = table.columns[ycol]
    for s, sub in enumerate(c.subcolumns):
        for r, v in enumerate(sub):
            x = xc[r] if r < len(xc) else None
            if isinstance(v, (int, float)) and isinstance(x, (int, float)) and (ycol, s, r) not in table.excluded:
                xs.append(float(x)); ys.append(float(v))
    return np.array(xs), np.array(ys)


def linreg(table, params):
    ycol = int(params.get("y", 0))
    x, y = _xy(table, ycol)
    if len(x) < 3 or np.ptp(x) == 0:
        raise ValueError("need at least 3 points with varying X")
    r = st.linregress(x, y)
    n = len(x)
    t = st.t.ppf(0.975, n - 2)
    xg = np.linspace(x.min(), x.max(), 100)
    return {"test": "Simple linear regression", "n": n, "slope": float(r.slope), "intercept": float(r.intercept),
            "se_slope": float(r.stderr), "se_intercept": float(r.intercept_stderr),
            "ci95_slope": [float(r.slope - t * r.stderr), float(r.slope + t * r.stderr)],
            "ci95_intercept": [float(r.intercept - t * r.intercept_stderr), float(r.intercept + t * r.intercept_stderr)],
            "r_squared": float(r.rvalue ** 2), "p": float(r.pvalue), "significant_0.05": bool(r.pvalue < 0.05),
            "x_intercept": float(-r.intercept / r.slope) if r.slope else None,
            "curve": {"x": xg.tolist(), "y": (r.slope * xg + r.intercept).tolist()}, "y_column": table.columns[ycol].title,
            "residuals": {"x": x.tolist(), "r": (y - (r.slope * x + r.intercept)).tolist()}}


MODELS = {
    "one_phase_decay": (lambda x, y0, plateau, k: plateau + (y0 - plateau) * np.exp(-k * x), ["Y0", "Plateau", "K"],
                        lambda x, y: [y[0] if len(y) else 1, y[-1] if len(y) else 0, 1 / max(np.ptp(x), 1e-9)]),
    "exp_growth": (lambda x, y0, k: y0 * np.exp(k * x), ["Y0", "K"], lambda x, y: [max(abs(y[0]), 1e-3), 1 / max(np.ptp(x), 1e-9)]),
    "michaelis_menten": (lambda x, vmax, km: vmax * x / (km + x), ["Vmax", "Km"], lambda x, y: [float(np.max(y)), float(np.median(x))]),
    "hill": (lambda x, bottom, top, ec50, h: bottom + (top - bottom) * x ** h / (ec50 ** h + x ** h), ["Bottom", "Top", "EC50", "HillSlope"],
             lambda x, y: [float(np.min(y)), float(np.max(y)), float(np.median(x)), 1.0]),
    "four_pl": (lambda x, bottom, top, ec50, h: bottom + (top - bottom) / (1 + (ec50 / x) ** h), ["Bottom", "Top", "EC50", "HillSlope"],
                lambda x, y: [float(np.min(y)), float(np.max(y)), float(np.median(x)), 1.0]),
    "polynomial2": (lambda x, a, b, c: a + b * x + c * x ** 2, ["A", "B", "C"], lambda x, y: [0.0, 1.0, 0.0]),
    "polynomial3": (lambda x, a, b, c, d: a + b * x + c * x ** 2 + d * x ** 3, ["A", "B", "C", "D"], lambda x, y: [0.0, 1.0, 0.0, 0.0]),
    "one_site_binding": (lambda x, bmax, kd: bmax * x / (kd + x), ["Bmax", "Kd"], lambda x, y: [float(np.max(y)), float(np.median(x))]),
    "binding_with_nsb": (lambda x, bmax, kd, ns: bmax * x / (kd + x) + ns * x, ["Bmax", "Kd", "NS"],
                         lambda x, y: [float(np.max(y)), float(np.median(x)), 0.0]),
    "allosteric_sigmoidal": (lambda x, vmax, k, h: vmax * x ** h / (k ** h + x ** h), ["Vmax", "Khalf", "h"],
                             lambda x, y: [float(np.max(y)), float(np.median(x)), 1.0]),
    "two_phase_decay": (lambda x, plateau, a, k1, b, k2: plateau + a * np.exp(-k1 * x) + b * np.exp(-k2 * x),
                        ["Plateau", "SpanFast", "KFast", "SpanSlow", "KSlow"],
                        lambda x, y: [float(np.min(y)), float(np.ptp(y)) / 2, 5 / max(np.ptp(x), 1e-9), float(np.ptp(y)) / 2, 0.5 / max(np.ptp(x), 1e-9)]),
    "logistic_growth": (lambda x, y0, ym, k: ym * y0 / ((ym - y0) * np.exp(-k * x) + y0), ["Y0", "YM", "K"],
                        lambda x, y: [max(float(y[0]), 1e-3), float(np.max(y)) * 1.05, 4 / max(np.ptp(x), 1e-9)]),
    "gompertz": (lambda x, ym, y0, k: ym * (y0 / ym) ** np.exp(-k * x), ["YM", "Y0", "K"],
                 lambda x, y: [float(np.max(y)) * 1.05, max(float(y[0]), 1e-3), 3 / max(np.ptp(x), 1e-9)]),
    "gaussian": (lambda x, amp, mean, sd: amp * np.exp(-0.5 * ((x - mean) / sd) ** 2), ["Amplitude", "Mean", "SD"],
                 lambda x, y: [float(np.max(y)), float(x[np.argmax(y)]), float(np.ptp(x)) / 4]),
    "sine": (lambda x, amp, freq, phase, base: amp * np.sin(2 * np.pi * freq * x + phase) + base, ["Amplitude", "Frequency", "Phase", "Baseline"],
             lambda x, y: [float(np.ptp(y)) / 2, 1 / max(np.ptp(x), 1e-9), 0.0, float(np.mean(y))]),
    "power_law": (lambda x, a, b: a * x ** b, ["A", "B"], lambda x, y: [1.0, 1.0]),
    "log_inhibitor": (lambda x, bottom, top, logic50, h: bottom + (top - bottom) / (1 + 10 ** ((logic50 - x) * h)),
                      ["Bottom", "Top", "LogIC50", "HillSlope"], lambda x, y: [float(np.min(y)), float(np.max(y)), float(np.median(x)), -1.0]),
    "five_pl": (lambda x, bottom, top, ec50, h, s: bottom + (top - bottom) / (1 + (ec50 / x) ** h) ** s,
                ["Bottom", "Top", "EC50", "HillSlope", "Asymmetry"], lambda x, y: [float(np.min(y)), float(np.max(y)), float(np.median(x)), 1.0, 1.0]),
    "log_agonist": (lambda x, bottom, top, logec50, h: bottom + (top - bottom) / (1 + 10 ** ((logec50 - x) * h)),
                    ["Bottom", "Top", "LogEC50", "HillSlope"], lambda x, y: [float(np.min(y)), float(np.max(y)), float(np.median(x)), 1.0]),
    "log_agonist_3p": (lambda x, bottom, top, logec50: bottom + (top - bottom) / (1 + 10 ** (logec50 - x)),
                       ["Bottom", "Top", "LogEC50"], lambda x, y: [float(np.min(y)), float(np.max(y)), float(np.median(x))]),
    "log_inhibitor_3p": (lambda x, bottom, top, logic50: bottom + (top - bottom) / (1 + 10 ** (x - logic50)),
                         ["Bottom", "Top", "LogIC50"], lambda x, y: [float(np.min(y)), float(np.max(y)), float(np.median(x))]),
    "biphasic": (lambda x, bottom, top, frac, log1, log2: bottom + (top - bottom) * (frac / (1 + 10 ** (log1 - x)) + (1 - frac) / (1 + 10 ** (log2 - x))),
                 ["Bottom", "Top", "Fraction1", "LogEC50_1", "LogEC50_2"],
                 lambda x, y: [float(np.min(y)), float(np.max(y)), 0.5, float(np.percentile(x, 30)), float(np.percentile(x, 70))]),
    "one_phase_association": (lambda x, y0, plateau, k: y0 + (plateau - y0) * (1 - np.exp(-k * x)), ["Y0", "Plateau", "K"],
                              lambda x, y: [float(y[0]) if len(y) else 0.0, float(y[-1]) if len(y) else 1.0, 1 / max(np.ptp(x), 1e-9)]),
    "two_phase_association": (lambda x, y0, a, k1, b, k2: y0 + a * (1 - np.exp(-k1 * x)) + b * (1 - np.exp(-k2 * x)),
                              ["Y0", "SpanFast", "KFast", "SpanSlow", "KSlow"],
                              lambda x, y: [float(y[0]), float(np.ptp(y)) / 2, 5 / max(np.ptp(x), 1e-9), float(np.ptp(y)) / 2, 0.5 / max(np.ptp(x), 1e-9)]),
    "two_site_binding": (lambda x, b1, k1, b2, k2: b1 * x / (k1 + x) + b2 * x / (k2 + x), ["Bmax1", "Kd1", "Bmax2", "Kd2"],
                         lambda x, y: [float(np.max(y)) / 2, float(np.percentile(x, 25)), float(np.max(y)) / 2, float(np.percentile(x, 75))]),
    "substrate_inhibition": (lambda x, vmax, km, ki: vmax * x / (km + x * (1 + x / ki)), ["Vmax", "Km", "Ki"],
                             lambda x, y: [float(np.max(y)) * 1.5, float(np.median(x)) / 2, float(np.max(x))]),
    "linear": (lambda x, b, m: b + m * x, ["Intercept", "Slope"], lambda x, y: [0.0, 1.0]),
    "boltzmann": (lambda x, bottom, top, v50, slope: bottom + (top - bottom) / (1 + np.exp((v50 - x) / slope)), ["Bottom", "Top", "V50", "Slope"],
                  lambda x, y: [float(np.min(y)), float(np.max(y)), float(np.median(x)), max(float(np.ptp(x)) / 10, 1e-6)]),
    "lorentzian": (lambda x, amp, centre, width: amp / (1 + ((x - centre) / width) ** 2), ["Amplitude", "Center", "Width"],
                   lambda x, y: [float(np.max(y)), float(x[np.argmax(y)]), float(np.ptp(x)) / 6]),
    "lognormal": (lambda x, amp, centre, width: amp * np.exp(-0.5 * (np.log(x / centre) / width) ** 2), ["Amplitude", "Center", "Width"],
                  lambda x, y: [float(np.max(y)), float(x[np.argmax(y)]), 0.5]),
    "segmental_linear": (lambda x, b, m1, m2, x0: np.where(x < x0, b + m1 * x, b + m1 * x0 + m2 * (x - x0)), ["Intercept", "Slope1", "Slope2", "X0"],
                         lambda x, y: [float(y[0]), float((y[len(y) // 2] - y[0]) / max(x[len(x) // 2] - x[0], 1e-9)),
                                       float((y[-1] - y[len(y) // 2]) / max(x[-1] - x[len(x) // 2], 1e-9)), float(np.median(x))]),
    "cumulative_gaussian": (lambda x, amp, mean, sd: amp * st.norm.cdf((x - mean) / sd), ["Amplitude", "Mean", "SD"],
                            lambda x, y: [float(np.max(y)), float(np.median(x)), float(np.ptp(x)) / 4]),
    # ---- added in 0.11 ----
    "log_agonist_normalized": (lambda x, logec50, h: 100 / (1 + 10 ** ((logec50 - x) * h)), ["LogEC50", "HillSlope"],
                               lambda x, y: [float(np.median(x)), 1.0]),
    "log_inhibitor_normalized": (lambda x, logic50, h: 100 / (1 + 10 ** ((x - logic50) * h)), ["LogIC50", "HillSlope"],
                                 lambda x, y: [float(np.median(x)), 1.0]),
    "five_pl_log": (lambda x, bottom, top, logec50, h, s: bottom + (top - bottom) / (1 + 10 ** ((logec50 - x) * h)) ** s,
                    ["Bottom", "Top", "LogEC50", "HillSlope", "Asymmetry"], lambda x, y: [float(np.min(y)), float(np.max(y)), float(np.median(x)), 1.0, 1.0]),
    "bell_shaped": (lambda x, dip, top1, top2, log1, log2, h1, h2: dip + (top1 - dip) / (1 + 10 ** ((log1 - x) * h1)) + (top2 - dip) / (1 + 10 ** ((x - log2) * h2)),
                    ["Dip", "Top1", "Top2", "LogEC50_1", "LogEC50_2", "Slope1", "Slope2"],
                    lambda x, y: [float(np.min(y)), float(np.max(y)), float(np.min(y)), float(np.percentile(x, 25)), float(np.percentile(x, 75)), 1.0, 1.0]),
    "one_site_ki": (lambda x, bottom, top, logki, hot, hotkd: bottom + (top - bottom) / (1 + 10 ** (x - np.log10(10 ** logki * (1 + hot / hotkd)))),
                    ["Bottom", "Top", "LogKi", "Hot", "HotKd"], lambda x, y: [float(np.min(y)), float(np.max(y)), float(np.median(x)), 1.0, 1.0]),
    "two_site_competition": (lambda x, bottom, top, frac, log1, log2: bottom + (top - bottom) * (frac / (1 + 10 ** (x - log1)) + (1 - frac) / (1 + 10 ** (x - log2))),
                             ["Bottom", "Top", "FractionHigh", "LogIC50_High", "LogIC50_Low"],
                             lambda x, y: [float(np.min(y)), float(np.max(y)), 0.5, float(np.percentile(x, 30)), float(np.percentile(x, 70))]),
    "exp_decay": (lambda x, y0, k: y0 * np.exp(-k * x), ["Y0", "K"], lambda x, y: [float(y[0]) if len(y) else 1.0, 1 / max(np.ptp(x), 1e-9)]),
    "three_phase_decay": (lambda x, plateau, a, k1, b, k2, c, k3: plateau + a * np.exp(-k1 * x) + b * np.exp(-k2 * x) + c * np.exp(-k3 * x),
                          ["Plateau", "SpanFast", "KFast", "SpanMedium", "KMedium", "SpanSlow", "KSlow"],
                          lambda x, y: [float(np.min(y)), float(np.ptp(y)) / 3, 10 / max(np.ptp(x), 1e-9), float(np.ptp(y)) / 3, 2 / max(np.ptp(x), 1e-9),
                                        float(np.ptp(y)) / 3, 0.3 / max(np.ptp(x), 1e-9)]),
    "plateau_decay": (lambda x, x0, y0, plateau, k: np.where(x < x0, y0, plateau + (y0 - plateau) * np.exp(-k * np.clip(x - x0, 0, None))),
                      ["X0", "Y0", "Plateau", "K"], lambda x, y: [float(np.percentile(x, 20)), float(np.max(y)), float(np.min(y)), 3 / max(np.ptp(x), 1e-9)]),
    "plateau_association": (lambda x, x0, y0, plateau, k: np.where(x < x0, y0, y0 + (plateau - y0) * (1 - np.exp(-k * np.clip(x - x0, 0, None)))),
                            ["X0", "Y0", "Plateau", "K"], lambda x, y: [float(np.percentile(x, 20)), float(np.min(y)), float(np.max(y)), 3 / max(np.ptp(x), 1e-9)]),
    "polynomial4": (lambda x, a, b, c, d, e: a + b * x + c * x ** 2 + d * x ** 3 + e * x ** 4, ["A", "B", "C", "D", "E"], lambda x, y: [0.0, 1.0, 0.0, 0.0, 0.0]),
    "line_origin": (lambda x, m: m * x, ["Slope"], lambda x, y: [1.0]),
    "logarithmic": (lambda x, a, b: a + b * np.log(x), ["A", "B"], lambda x, y: [float(np.mean(y)), 1.0]),
    "damped_sine": (lambda x, amp, freq, phase, decay, base: amp * np.exp(-x / decay) * np.sin(2 * np.pi * freq * x + phase) + base,
                    ["Amplitude", "Frequency", "Phase", "DecayTime", "Baseline"],
                    lambda x, y: [float(np.ptp(y)) / 2, 1 / max(np.ptp(x), 1e-9), 0.0, float(np.ptp(x)), float(np.mean(y))]),
    "two_gaussians": (lambda x, a1, m1, s1, a2, m2, s2: a1 * np.exp(-0.5 * ((x - m1) / s1) ** 2) + a2 * np.exp(-0.5 * ((x - m2) / s2) ** 2),
                      ["Amplitude1", "Mean1", "SD1", "Amplitude2", "Mean2", "SD2"],
                      lambda x, y: [float(np.max(y)), float(np.percentile(x, 30)), float(np.ptp(x)) / 8, float(np.max(y)), float(np.percentile(x, 70)), float(np.ptp(x)) / 8]),
    "weibull_cdf": (lambda x, amp, scale, shape: amp * (1 - np.exp(-(np.clip(x, 0, None) / scale) ** shape)), ["Amplitude", "Scale", "Shape"],
                    lambda x, y: [float(np.max(y)), float(np.median(x)), 1.5]),
    "exp_plateau_growth": (lambda x, ym, y0, k: ym - (ym - y0) * np.exp(-k * x), ["YM", "Y0", "K"],
                           lambda x, y: [float(np.max(y)), float(y[0]) if len(y) else 0.0, 1 / max(np.ptp(x), 1e-9)]),
}


def _fixed(params, names):
    """Parameters the user holds constant, written as "Bottom=0, Top=100"."""
    out = {}
    for part in str(params.get("fixed") or "").replace(";", ",").split(","):
        if not part.strip():
            continue
        name, eq, value = part.partition("=")
        match = [n for n in names if n.lower() == name.strip().lower()]
        if not eq or not match:
            raise ValueError(f"constraint {part.strip()!r}: use name=value with one of {', '.join(names)}")
        out[match[0]] = float(value)
    return out


def _model(params, key="model"):
    model = params.get(key) or "one_phase_decay"
    if model == "custom":
        from .transforms import compile_equation
        f, names = compile_equation(params.get("equation"))
        return model, f, names, (lambda xs, ys: [1.0] * len(names))
    if model in MODELS:
        f, names, guess = MODELS[model]
        return model, f, names, guess
    raise ValueError(f"unknown model {model!r}; choose from {sorted(MODELS)}")


def _weights(x, y, mode):
    """Standard deviations for curve_fit: weighting by 1/Y^2 means sigma proportional to Y, and so on."""
    mode = mode or "none"
    if mode == "none":
        return None
    base = {"1/y2": np.abs(y), "1/y": np.sqrt(np.abs(y)), "1/x2": np.abs(x), "1/x": np.sqrt(np.abs(x))}.get(mode)
    if base is None:
        raise ValueError(f"unknown weighting {mode!r}")
    if np.any(base == 0):
        raise ValueError("weighting by 1/X or 1/Y needs no zero values")
    return base


def _fit(x, y, f, names, guess, params, sigma):
    order = np.argsort(x)
    p0 = list(params.get("initial") or guess(x[order], y[order]))
    fixed = _fixed(params, names)
    free = [i for i, n_ in enumerate(names) if n_ not in fixed]
    full = [fixed.get(n_, p0[i]) for i, n_ in enumerate(names)]
    if fixed:
        base_f = f

        def f(xv, *args, _full=full):
            values = list(_full)
            for i, a in zip(free, args):
                values[i] = a
            return base_f(xv, *values)
        names = [names[i] for i in free]
        p0 = [p0[i] for i in free]
    if len(x) <= len(names):
        raise ValueError(f"need more than {len(names)} points for this equation")
    lo, hi = _bounds(params, names)
    kw = {"maxfev": 20000}
    robust = params.get("fit_method") == "robust"
    if np.isfinite(lo).any() or np.isfinite(hi).any():
        pad = 1e-6 * (1 + np.abs(np.where(np.isfinite(lo), lo, 0)) + np.abs(np.where(np.isfinite(hi), hi, 0)))
        p0 = np.clip(np.array(p0, float), lo + pad, hi - pad).tolist()
        kw = {"bounds": (lo, hi), "max_nfev": 20000}
    if robust:   # Cauchy (Lorentzian) loss: far-off points pull much less than in least squares
        kw = {"bounds": kw.get("bounds", (-np.inf, np.inf)), "max_nfev": 20000, "method": "trf", "loss": "cauchy",
              "f_scale": float(np.median(np.abs(y - np.median(y)))) or 1.0}
    popt, pcov = optimize.curve_fit(f, x, y, p0=p0, sigma=sigma, **kw)
    res = y - f(x, *popt)
    wres = res / sigma if sigma is not None else res
    return f, names, fixed, popt, pcov, res, float(wres @ wres)


def _bounds(params, names):
    """Limits written as "Bottom>0, HillSlope<5" (>= and <= are read the same way)."""
    lo, hi = np.full(len(names), -np.inf), np.full(len(names), np.inf)
    for part in str(params.get("bounds") or "").replace(";", ",").split(","):
        part = part.strip().replace(">=", ">").replace("<=", "<")
        if not part:
            continue
        op = ">" if ">" in part else "<" if "<" in part else None
        name, _, value = part.partition(op) if op else (part, "", "")
        match = [i for i, n_ in enumerate(names) if n_.lower() == name.strip().lower()]
        if not op or not match:
            raise ValueError(f"limit {part!r}: write name>value or name<value with one of {', '.join(names)}")
        (lo if op == ">" else hi)[match[0]] = float(value.replace(",", "."))
    if np.any(lo >= hi):
        raise ValueError("a lower limit is not below its upper limit")
    return lo, hi


def _aicc(ss, n, k):
    k += 1  # the residual variance counts as a parameter
    return n * math.log(ss / n) + 2 * k + (2 * k * (k + 1) / (n - k - 1) if n - k - 1 > 0 else float("inf"))


def _runs(res):
    signs = np.sign(res[res != 0])
    n1, n2 = int((signs > 0).sum()), int((signs < 0).sum())
    if n1 == 0 or n2 == 0:
        return None
    runs = 1 + int((signs[1:] != signs[:-1]).sum())
    mean = 2 * n1 * n2 / (n1 + n2) + 1
    var = 2 * n1 * n2 * (2 * n1 * n2 - n1 - n2) / ((n1 + n2) ** 2 * (n1 + n2 - 1))
    p = float(st.norm.cdf((runs + 0.5 - mean) / math.sqrt(var))) if var > 0 else 1.0
    return {"runs": runs, "expected_runs": float(mean), "p_too_few_runs": min(p, 1.0)}


def nonlin(table, params):
    model, f, names, guess = _model(params)
    ycol = int(params.get("y", 0))
    x, y = _xy(table, ycol)
    if len(x) <= len(names):
        raise ValueError(f"need more than {len(names)} points for {model}")
    weighting = params.get("weighting") or "none"
    sigma = _weights(x, y, weighting)
    f, names, fixed, popt, pcov, res, ssr = _fit(x, y, f, names, guess, params, sigma)
    dof = len(x) - len(popt)
    sst = float(((y - y.mean()) ** 2).sum())
    raw_ss = float(res @ res)
    se = np.sqrt(np.clip(np.diag(pcov), 0, None))
    t = st.t.ppf(0.975, dof)
    xg = np.linspace(x.min(), x.max(), 200)
    yg = f(xg, *popt)
    unknowns = []
    fine = np.linspace(x.min(), x.max(), 5000)
    fy = f(fine, *popt)
    for token in str(params.get("unknowns") or "").replace(";", " ").split():
        target = float(token.replace(",", "."))
        i = int(np.argmin(np.abs(fy - target)))
        inside = np.nanmin(fy) <= target <= np.nanmax(fy)
        unknowns.append({"y": target, "interpolated_x": float(fine[i]) if inside else "outside the curve"})
    curve = {"x": xg.tolist(), "y": yg.tolist()}
    try:  # confidence and prediction bands by the delta method
        J = np.empty((len(xg), len(popt)))
        for j in range(len(popt)):
            h = 1e-6 * max(abs(popt[j]), 1e-6)
            up, dn = popt.copy(), popt.copy()
            up[j] += h
            dn[j] -= h
            J[:, j] = (f(xg, *up) - f(xg, *dn)) / (2 * h)
        var = np.einsum("ij,jk,ik->i", J, pcov, J)
        if np.all(np.isfinite(var)):
            half = t * np.sqrt(np.clip(var, 0, None))
            curve.update(ci_low=(yg - half).tolist(), ci_high=(yg + half).tolist())
            if sigma is None and dof > 0:
                ph = t * np.sqrt(np.clip(var, 0, None) + raw_ss / dof)
                curve.update(pi_low=(yg - ph).tolist(), pi_high=(yg + ph).tolist())
    except (ValueError, FloatingPointError):
        pass
    order = np.argsort(x, kind="stable")
    out = {"test": ("Robust non-linear regression (Cauchy loss)" if params.get("fit_method") == "robust" else "Non-linear regression (least squares)") + ("" if weighting == "none" else f", weighted by {weighting.replace('2', '^2')}"),
           "model": model, "n": len(x), "df": dof,
           **({"interpolated": unknowns} if unknowns else {}),
           **({"constants": ", ".join(f"{k} = {v:g}" for k, v in fixed.items())} if fixed else {}),
           "parameters": [{"name": n_, "value": float(v), "se": float(s), "ci95": [float(v - t * s), float(v + t * s)]}
                          for n_, v, s in zip(names, popt, se)],
           "r_squared": 1 - raw_ss / sst if sst > 0 else None, "sy_x": math.sqrt(ssr / dof) if dof > 0 else None, "ssr": ssr,
           "aicc": _aicc(ssr, len(x), len(popt)) if ssr > 0 else None,
           "curve": curve, "y_column": table.columns[ycol].title,
           "residuals": {"x": x[order].tolist(), "r": res[order].tolist()}}
    runs = _runs(res[order])
    if runs:
        out["runs_test"] = f"{runs['runs']} runs (expected {runs['expected_runs']:.1f}), P = {runs['p_too_few_runs']:.3g}"
    other = params.get("compare_model") or ""
    if other and other != "none":
        out["model_comparison"] = _compare_models(x, y, sigma, params, model, ssr, len(popt), other)
    return out


def _compare_models(x, y, sigma, params, model, ss1, k1, other):
    """Second equation fitted to the same points: AICc always, extra sum-of-squares F test when the parameter counts differ."""
    m2, f2, names2, guess2 = _model({**params, "model": other}, "model")
    _, names2, _, popt2, _, _, ss2 = _fit(x, y, f2, names2, guess2, {k: v for k, v in params.items() if k not in ("fixed", "initial")}, sigma)
    k2, n = len(popt2), len(x)
    rows = [{"equation": model, "parameters": k1, "ss": ss1, "aicc": _aicc(ss1, n, k1)},
            {"equation": m2, "parameters": k2, "ss": ss2, "aicc": _aicc(ss2, n, k2)}]
    d = rows[1]["aicc"] - rows[0]["aicc"]
    prob_first = 1 / (1 + math.exp(-0.5 * d)) if abs(d) < 1400 else float(d > 0)
    out = {"equations": rows, "aicc_difference_second_minus_first": d,
           "probability_first_is_correct_percent": 100 * prob_first,
           "preferred_by_aicc": model if d > 0 else m2}
    if k1 != k2:
        (sa, ka), (sb, kb) = sorted([(ss1, k1), (ss2, k2)], key=lambda r: r[1])
        dfb = n - kb
        if dfb > 0 and sb > 0:
            F = ((sa - sb) / (kb - ka)) / (sb / dfb)
            out.update(F=float(F), df=[kb - ka, dfb], p=float(st.f.sf(F, kb - ka, dfb)),
                       note="The F test is valid only if the simpler equation is a special case of the other.")
    return out


# ------------------------------------------------------------------ correlation
def correlation(table, params):
    a, b = _cols(table, params, 2)[:2]
    method = params.get("method", "pearson")
    xs, ys = [], []
    for r in range(table.n_rows()):
        va, vb = _row_mean(table, a, r), _row_mean(table, b, r)
        if va is not None and vb is not None:
            xs.append(va); ys.append(vb)
    n = len(xs)
    if n < 3:
        raise ValueError("need at least 3 complete pairs")
    if method == "spearman":
        r = st.spearmanr(xs, ys); rv, p = float(r.statistic), float(r.pvalue)
    else:
        r = st.pearsonr(xs, ys); rv, p = float(r.statistic), float(r.pvalue)
    out = {"test": f"{method.capitalize()} correlation", "n": n, "r": rv, "r_squared": rv * rv, "p": p, "significant_0.05": bool(p < 0.05)}
    if abs(rv) < 1 and n > 3:
        z, se = math.atanh(rv), 1 / math.sqrt(n - 3)
        out["ci95"] = [math.tanh(z - 1.96 * se), math.tanh(z + 1.96 * se)]
    return out


# ------------------------------------------------------------------ survival
def km_curve(times, events):
    """Kaplan-Meier. Returns step points [(t, S)], median, and Greenwood standard errors."""
    times, events = np.asarray(times, float), np.asarray(events, int)
    order = np.argsort(times, kind="stable")
    times, events = times[order], events[order]
    s, var_sum, pts, n_risk = 1.0, 0.0, [(0.0, 1.0, 0.0)], len(times)
    i = 0
    while i < len(times):
        t = times[i]
        d = c = 0
        while i < len(times) and times[i] == t:
            d += events[i]; c += 1 - events[i]; i += 1
        if d:
            s *= 1 - d / n_risk
            if n_risk > d:
                var_sum += d / (n_risk * (n_risk - d))
            pts.append((float(t), float(s), float(s * math.sqrt(var_sum))))
        n_risk -= d + c
    med = next((t for t, sv, _ in pts if sv <= 0.5), None)
    return pts, med


def survival(table, params):
    if table.kind != "survival":
        raise ValueError("survival analysis needs a survival table")
    xc = table.x.subcolumns[0]
    groups = []
    for i, c in enumerate(table.columns):
        t, e = [], []
        for r, v in enumerate(c.subcolumns[0]):
            x = xc[r] if r < len(xc) else None
            if isinstance(v, (int, float)) and isinstance(x, (int, float)) and (i, 0, r) not in table.excluded:
                if v not in (0, 1):
                    raise ValueError(f"event flags must be 1 (event) or 0 (censored); got {v} in column {c.title}")
                t.append(x); e.append(int(v))
        if t:
            groups.append((c.title, np.array(t), np.array(e)))
    if not groups:
        raise ValueError("no survival data")
    curves = []
    for title, t, e in groups:
        pts, med = km_curve(t, e)
        curves.append({"title": title, "n": len(t), "events": int(e.sum()), "censored": int(len(e) - e.sum()), "median": med,
                       "points": [{"t": a, "s": b, "se": c_} for a, b, c_ in pts],
                       "censor_times": [float(x) for x, ev in zip(t, e) if ev == 0], "times": [float(x) for x in t]})
    out = {"test": "Kaplan-Meier survival", "curves": curves}
    if len(groups) >= 2:
        out["logrank"] = logrank([(t, e) for _, t, e in groups])
    if len(groups) == 2:
        o, ex = out["logrank"]["observed"], out["logrank"]["expected"]
        if min(o) > 0 and min(ex) > 0:
            hr = (o[0] / ex[0]) / (o[1] / ex[1])
            se = math.sqrt(1 / ex[0] + 1 / ex[1])
            out["hazard_ratio"] = float(hr)
            out["hazard_ratio_ci95"] = [float(hr * math.exp(-1.96 * se)), float(hr * math.exp(1.96 * se))]
    return out


def logrank(groups):
    allt = np.unique(np.concatenate([t[e == 1] for t, e in groups]))
    k = len(groups)
    O = np.zeros(k); E = np.zeros(k); V = np.zeros((k, k))
    for t in allt:
        n_i = np.array([(g[0] >= t).sum() for g in groups], float)
        d_i = np.array([((g[0] == t) & (g[1] == 1)).sum() for g in groups], float)
        n, d = n_i.sum(), d_i.sum()
        if n < 2:
            continue
        O += d_i
        E += d * n_i / n
        f = d * (n - d) / (n * n * (n - 1))
        V += f * (np.diag(n_i) * n - np.outer(n_i, n_i)) / 1.0
    diff = (O - E)[:-1]
    cov = V[:-1, :-1]
    chi2 = float(diff @ np.linalg.solve(cov, diff)) if k > 1 and np.linalg.det(cov) > 0 else float("nan")
    df = k - 1
    return {"chi_square": chi2, "df": df, "p": float(st.chi2.sf(chi2, df)), "observed": O.tolist(), "expected": E.tolist(),
            "significant_0.05": bool(st.chi2.sf(chi2, df) < 0.05)}


def variances(table, params):
    idx = _cols(table, params, 2)
    groups = [table.values(i) for i in idx]
    if any(len(g) < 3 for g in groups):
        raise ValueError("each group needs at least 3 values")
    bf, bt = st.levene(*groups, center="median"), st.bartlett(*groups)
    return {"test": "Equality of variances", "brown_forsythe_F": float(bf.statistic), "brown_forsythe_p": float(bf.pvalue),
            "bartlett_statistic": float(bt.statistic), "bartlett_p": float(bt.pvalue), "p": float(bf.pvalue),
            "significant_0.05": bool(bf.pvalue < 0.05)}


ANALYSES = {
    "variances": variances, "descriptive": descriptive, "ttest": ttest, "anova1": anova1, "anova2": anova2, "linreg": linreg,
    "nonlin": nonlin, "correlation": correlation, "survival": survival,
}


def run(kind, table, params):
    if summary.yformat(table):
        return summary.run(kind, table, params or {}, ANALYSES)
    return ANALYSES[kind](table, params or {})


# the further analyses live in their own module; it imports helpers from this one, so it is loaded last
from . import stats_extra  # noqa: E402
ANALYSES.update(stats_extra.ANALYSES)
from . import stats_more  # noqa: E402
ANALYSES.update(stats_more.ANALYSES)
from . import stats_nested  # noqa: E402
ANALYSES.update(stats_nested.ANALYSES)

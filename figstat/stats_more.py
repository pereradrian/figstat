"""Analyses added after the second review of what labs use (2026-12-11).

Column tables: one-sample tests, Welch and Brown-Forsythe ANOVA with Games-Howell comparisons, mixed-effects
repeated measures (missing values allowed), frequency distribution, Bland-Altman, ROC curve, ROUT outliers.
XY tables: area under the curve, Deming regression, comparison of straight lines, LOWESS and spline smoothing,
global curve fitting with shared parameters. Multiple variables: Poisson regression.
"""
from __future__ import annotations
import math
import numpy as np
from scipy import optimize
from scipy import stats as st

from .stats import MODELS, _bounds, _cols, _fixed, _row_mean, _xy, describe
from .stats_extra import (_design, _groups, _numeric, _predictors, _sig, _title, _variables, adjust_p)


def _pairs(table, a, b):
    xs, ys = [], []
    for r in range(table.n_rows()):
        va, vb = _row_mean(table, a, r), _row_mean(table, b, r)
        if va is not None and vb is not None:
            xs.append(va)
            ys.append(vb)
    return np.array(xs), np.array(ys)


# ------------------------------------------------------------------ column tables
def one_sample(table, params):
    """One-sample t test and Wilcoxon signed-rank test of each column against a hypothetical value."""
    mu = float(params.get("value") or 0)
    rows = []
    for i in _cols(table, params):
        v = np.array(table.values(i), float)
        if len(v) < 2:
            raise ValueError(f"{_title(table, i)} needs at least 2 values")
        d = describe(v)
        t = st.ttest_1samp(v, mu)
        row = {"title": _title(table, i), "n": len(v), "mean": d["mean"], "sd": d["sd"],
               "mean_minus_value": float(v.mean() - mu), "ci95_of_mean": d["ci95"],
               "t": float(t.statistic), "df": len(v) - 1, "p_t": float(t.pvalue), "median": d["median"]}
        diffs = v - mu
        if np.any(diffs != 0):
            w = st.wilcoxon(diffs[diffs != 0])
            row.update(wilcoxon_W=float(w.statistic), p_wilcoxon=float(w.pvalue))
        rows.append(row)
    out = {"test": f"One-sample t and Wilcoxon tests against {mu:g}", "hypothetical_value": mu, "groups": rows}
    if len(rows) == 1:
        out.update({"p": rows[0]["p_t"], "significant_0.05": _sig(rows[0]["p_t"])})
    return out


def welch_anova(table, params):
    """Welch's and Brown-Forsythe's ANOVA (no equal-variance assumption) with Games-Howell comparisons."""
    idx, groups = _groups(table, params)
    if any(len(g) < 2 for g in groups):
        raise ValueError("every group needs at least 2 values")
    n = np.array([len(g) for g in groups], float)
    m = np.array([g.mean() for g in groups])
    v = np.array([g.var(ddof=1) for g in groups])
    if np.any(v == 0):
        raise ValueError("a group has no variation: Welch's ANOVA needs a variance in every group")
    k, total = len(groups), n.sum()
    w = n / v
    mw = (w * m).sum() / w.sum()
    lam = (((1 - w / w.sum()) ** 2) / (n - 1)).sum()
    F = ((w * (m - mw) ** 2).sum() / (k - 1)) / (1 + 2 * (k - 2) * lam / (k * k - 1))
    df2 = (k * k - 1) / (3 * lam)
    p = float(st.f.sf(F, k - 1, df2))
    gm = (n * m).sum() / total
    denom = ((1 - n / total) * v).sum()
    bf = (n * (m - gm) ** 2).sum() / denom
    c = (1 - n / total) * v / denom
    bf_df2 = 1 / ((c * c) / (n - 1)).sum()
    bf_p = float(st.f.sf(bf, k - 1, bf_df2))
    pairs = []
    t3 = params.get("posthoc") == "dunnett_t3"
    comparisons = k * (k - 1) // 2
    for i in range(k):
        for j in range(i + 1, k):
            se2 = v[i] / n[i] + v[j] / n[j]
            df = se2 ** 2 / ((v[i] / n[i]) ** 2 / (n[i] - 1) + (v[j] / n[j]) ** 2 / (n[j] - 1))
            q = abs(m[i] - m[j]) / math.sqrt(se2 / 2)
            if t3:
                pg = smm_sf(q / math.sqrt(2), comparisons, df)
                crit = smm_ppf(0.95, comparisons, df)
            else:
                pg = float(st.studentized_range.sf(q, k, df)) if k > 2 else float(2 * st.t.sf(q / math.sqrt(2), df))
                crit = st.studentized_range.ppf(0.95, k, df) / math.sqrt(2) if k > 2 else st.t.ppf(0.975, df)
            h = crit * math.sqrt(se2)
            pairs.append({"a": _title(table, idx[i]), "b": _title(table, idx[j]), "mean_difference": float(m[i] - m[j]),
                          "ci95": [float(m[i] - m[j] - h), float(m[i] - m[j] + h)], "df": float(df), "p": min(pg, 1.0),
                          "significant_0.05": _sig(pg)})
    return {"test": "Welch's ANOVA", "F": float(F), "df_numerator": k - 1, "df_denominator": float(df2), "p": p,
            "significant_0.05": _sig(p), "brown_forsythe_F": float(bf), "brown_forsythe_df_denominator": float(bf_df2),
            "brown_forsythe_p": bf_p, "post_test": "Dunnett T3" if t3 else "Games-Howell",
            "groups": [{"title": _title(table, i), **describe(g)} for i, g in zip(idx, groups)], "comparisons": pairs}


def smm_cdf(c, m, df):
    """Studentized maximum modulus: P(max of m |Z_i| / S <= c), with S^2 a chi-square / df estimate (used by Dunnett T3)."""
    from scipy import integrate
    if c <= 0:
        return 0.0
    if not math.isfinite(df) or df > 1e5:
        return float((2 * st.norm.cdf(c) - 1) ** m)
    dens = lambda s: st.chi.pdf(s * math.sqrt(df), df) * math.sqrt(df)
    val = integrate.quad(lambda s: (2 * st.norm.cdf(c * s) - 1) ** m * dens(s), 0, np.inf, limit=200)[0]
    return float(min(max(val, 0.0), 1.0))


def smm_sf(c, m, df):
    return 1.0 - smm_cdf(c, m, df)


def smm_ppf(prob, m, df):
    return float(optimize.brentq(lambda c: smm_cdf(c, m, df) - prob, 1e-6, 100))


def mixed_rm(table, params):
    """Repeated measures with missing values: linear mixed model, conditions fixed, subjects (rows) random intercepts.

    Variance components by REML; the conditions are tested with a Wald F test whose denominator degrees of
    freedom are N - subjects - (conditions - 1). With complete data this equals repeated-measures ANOVA
    (assuming sphericity) whenever the subject variance is positive.
    """
    idx = _cols(table, params, 2)
    y, cond, subj = [], [], []
    for r in range(table.n_rows()):
        for k, i in enumerate(idx):
            v = _row_mean(table, i, r)
            if v is not None:
                y.append(v)
                cond.append(k)
                subj.append(r)
    y = np.array(y)
    subjects = sorted(set(subj))
    k = len(idx)
    if len(set(cond)) < k:
        raise ValueError("every condition (column) needs at least one value")
    N, ns = len(y), len(subjects)
    X = np.zeros((N, k))
    X[:, 0] = 1
    for r, c in enumerate(cond):
        if c > 0:
            X[r, c] = 1
    pos = {s: j for j, s in enumerate(subjects)}
    Z = np.zeros((N, ns))
    for r, s in enumerate(subj):
        Z[r, pos[s]] = 1
    ZZ = Z @ Z.T
    p_ = k
    if N - ns - (k - 1) < 1:
        raise ValueError("not enough repeated values: add subjects or fill in more cells")

    def parts(gamma):
        V = np.eye(N) + gamma * ZZ
        Vi = np.linalg.inv(V)
        xtvx = X.T @ Vi @ X
        beta = np.linalg.solve(xtvx, X.T @ Vi @ y)
        res = y - X @ beta
        s2 = float(res @ Vi @ res) / (N - p_)
        return V, Vi, xtvx, beta, s2

    def neg_reml(log_gamma):
        V, Vi, xtvx, beta, s2 = parts(math.exp(log_gamma))
        return 0.5 * ((N - p_) * math.log(s2) + np.linalg.slogdet(V)[1] + np.linalg.slogdet(xtvx)[1])

    best = optimize.minimize_scalar(neg_reml, bounds=(-20, 12), method="bounded")
    gamma = math.exp(best.x)
    if neg_reml(-20) <= best.fun:
        gamma = 0.0
    V, Vi, xtvx, beta, s2 = parts(gamma)
    cov = s2 * np.linalg.inv(xtvx)
    L = np.zeros((k - 1, k))
    for j in range(1, k):
        L[j - 1, j] = 1
    b = L @ beta
    F = float(b @ np.linalg.solve(L @ cov @ L.T, b) / (k - 1))
    df2 = N - ns - (k - 1)
    p = float(st.f.sf(F, k - 1, df2))
    means = np.array([beta[0]] + [beta[0] + beta[j] for j in range(1, k)])
    full = np.eye(k)
    full[1:, 0] = 1
    cov_means = full @ cov @ full.T
    pairs, raw = [], []
    for i in range(k):
        for j in range(i + 1, k):
            d = means[i] - means[j]
            se = math.sqrt(cov_means[i, i] + cov_means[j, j] - 2 * cov_means[i, j])
            raw.append(float(2 * st.t.sf(abs(d / se), df2)) if se > 0 else 0.0)
            pairs.append({"a": _title(table, idx[i]), "b": _title(table, idx[j]), "mean_difference": float(d)})
    for pair, pa in zip(pairs, adjust_p(raw, "holm_sidak")):
        pair.update({"p": float(pa), "significant_0.05": _sig(pa)})
    missing = ns * k - N
    return {"test": "Mixed-effects model (REML), repeated measures", "F": F, "df_numerator": k - 1, "df_denominator": df2,
            "p": p, "significant_0.05": _sig(p), "subjects": ns, "values_used": N, "missing_values": int(missing),
            "sd_between_subjects": math.sqrt(gamma * s2), "sd_residual": math.sqrt(s2),
            "groups": [{"title": _title(table, i), "estimated_mean": float(mu), "se": math.sqrt(cov_means[j, j])}
                       for j, (i, mu) in enumerate(zip(idx, means))],
            "comparisons": pairs, "post_test": "Holm-Sidak"}


def frequency(table, params):
    """Frequency distribution: counts per bin, as numbers, percentages or cumulative."""
    idx = _cols(table, params)
    data = [np.array(table.values(i), float) for i in idx]
    allv = np.concatenate(data) if data else np.array([])
    if len(allv) < 2:
        raise ValueError("need at least 2 values")
    width = float(params.get("bin_width") or 0)
    start = params.get("bin_start")
    lo = float(start) if start not in (None, "") else float(allv.min())
    if width <= 0:
        edges = np.histogram_bin_edges(allv, bins="auto")
        width = float(edges[1] - edges[0]) if len(edges) > 1 else 1.0
        if width <= 0:
            width = 1.0
        if start in (None, ""):
            lo = float(np.floor(allv.min() / width) * width)
    count = int(math.ceil((allv.max() - lo) / width + 1e-12)) or 1
    if allv.max() >= lo + count * width:
        count += 1
    if count > 1000:
        raise ValueError("more than 1000 bins: choose a wider bin")
    edges = lo + width * np.arange(count + 1)
    mode = params.get("output") or "counts"
    bins = [{"bin_start": float(edges[j]), "bin_end": float(edges[j + 1]), "bin_centre": float((edges[j] + edges[j + 1]) / 2)} for j in range(count)]
    for i, v in zip(idx, data):
        h = np.histogram(v[v >= lo], bins=edges)[0].astype(float)
        if mode == "percent":
            h = 100 * h / max(len(v), 1)
        elif mode == "cumulative":
            h = np.cumsum(h)
        elif mode == "cumulative_percent":
            h = 100 * np.cumsum(h) / max(len(v), 1)
        for j, value in enumerate(h):
            bins[j][_title(table, i)] = float(value) if mode != "counts" and mode != "cumulative" else int(value)
    return {"test": "Frequency distribution", "bin_width": width, "output": mode, "bins": bins,
            "series": [_title(table, i) for i in idx]}


def bland_altman(table, params):
    """Agreement between two methods measuring the same subjects (rows)."""
    a, b = _cols(table, params, 2)[:2]
    x, y = _pairs(table, a, b)
    if len(x) < 3:
        raise ValueError("need at least 3 subjects measured by both methods")
    mode = params.get("mode") or "difference"
    avg = (x + y) / 2
    if mode == "ratio":
        if np.any(y == 0):
            raise ValueError("the second method has zeros: a ratio cannot be computed")
        diff, label = x / y, f"{_title(table, a)} / {_title(table, b)}"
    elif mode == "percent":
        if np.any(avg == 0):
            raise ValueError("an average is zero: the percentage difference cannot be computed")
        diff, label = 100 * (x - y) / avg, f"100 x ({_title(table, a)} - {_title(table, b)}) / average"
    else:
        diff, label = x - y, f"{_title(table, a)} - {_title(table, b)}"
    n = len(diff)
    bias, sd = float(diff.mean()), float(diff.std(ddof=1))
    t = st.t.ppf(0.975, n - 1)
    se_bias, se_loa = sd / math.sqrt(n), sd * math.sqrt(3 / n)
    lo, hi = bias - 1.96 * sd, bias + 1.96 * sd
    return {"test": "Bland-Altman agreement", "difference": label, "n": n, "bias": bias, "sd_of_differences": sd,
            "ci95_bias": [bias - t * se_bias, bias + t * se_bias], "lower_limit_of_agreement": lo, "upper_limit_of_agreement": hi,
            "ci95_lower_limit": [lo - t * se_loa, lo + t * se_loa], "ci95_upper_limit": [hi - t * se_loa, hi + t * se_loa],
            "plot": {"average": avg.tolist(), "difference": diff.tolist()}}


def roc(table, params):
    """ROC curve: first column = controls, second = patients. Area by the Mann-Whitney statistic, SE by Hanley-McNeil."""
    a, b = _cols(table, params, 2)[:2]
    controls, patients = np.array(table.values(a), float), np.array(table.values(b), float)
    if len(controls) < 2 or len(patients) < 2:
        raise ValueError("each column needs at least 2 values")
    higher = (params.get("direction") or "higher") == "higher"
    if not higher:
        controls, patients = -controls, -patients
    n0, n1 = len(controls), len(patients)
    gt = (patients[:, None] > controls[None, :]).sum() + 0.5 * (patients[:, None] == controls[None, :]).sum()
    auc = float(gt / (n0 * n1))
    q1, q2 = auc / (2 - auc), 2 * auc * auc / (1 + auc)
    se = math.sqrt(max((auc * (1 - auc) + (n1 - 1) * (q1 - auc * auc) + (n0 - 1) * (q2 - auc * auc)) / (n0 * n1), 0))
    z = (auc - 0.5) / se if se > 0 else float("inf")
    p = float(2 * st.norm.sf(abs(z)))
    values = np.unique(np.concatenate([controls, patients]))
    cuts = np.concatenate([[values[0] - 1], (values[:-1] + values[1:]) / 2, [values[-1] + 1]])
    rows, fpr, tpr = [], [], []
    for c in cuts[::-1]:
        sens = float((patients > c).mean())
        spec = float((controls <= c).mean())
        fpr.append(1 - spec)
        tpr.append(sens)
        if values[0] < c < values[-1]:
            lr = sens / (1 - spec) if spec < 1 else None
            rows.append({"cutoff": float(c if higher else -c), "sensitivity_percent": 100 * sens,
                         "specificity_percent": 100 * spec, "likelihood_ratio": lr})
    best = max(rows, key=lambda r: r["sensitivity_percent"] + r["specificity_percent"]) if rows else None
    sign = ">" if higher else "<"
    return {"test": "ROC curve", "area": auc, "se_area": se, "ci95_area": [max(auc - 1.96 * se, 0.0), min(auc + 1.96 * se, 1.0)],
            "p": p, "significant_0.05": _sig(p), "controls": n0, "patients": n1,
            "best_cutoff_youden": f"{sign} {best['cutoff']:g} (sensitivity {best['sensitivity_percent']:.1f} %, specificity {best['specificity_percent']:.1f} %)" if best else None,
            "cutoffs": rows[:500], "plot": {"fpr": fpr, "tpr": tpr}}


def rout(values, q=1.0):
    """ROUT outliers for a column (constant model), after Motulsky and Brown (BMC Bioinformatics 2006, 7:123).

    A robust centre is fitted with Lorentzian (Cauchy) weights; residuals are scaled by the robust SD of the
    residuals (68.27th percentile) and tested with a false-discovery-rate threshold Q (in percent).
    Results can differ in detail from other implementations.
    """
    v = np.asarray(values, float)
    n = len(v)
    if n < 3:
        return [], float(np.mean(v)) if n else None
    centre = float(np.median(v))
    for _ in range(50):
        rsdr = float(np.percentile(np.abs(v - centre), 68.27)) * n / (n - 1)
        if rsdr == 0:
            break
        new = optimize.minimize_scalar(lambda c: np.log1p(((v - c) / rsdr) ** 2).sum(), bounds=(v.min(), v.max()), method="bounded").x
        if abs(new - centre) < 1e-12 * (1 + abs(centre)):
            centre = float(new)
            break
        centre = float(new)
    rsdr = float(np.percentile(np.abs(v - centre), 68.27)) * n / (n - 1)
    if rsdr == 0:
        return [float(x) for x in v if x != centre], centre
    order = np.argsort(-np.abs(v - centre))
    pvals = 2 * st.t.sf(np.abs(v[order] - centre) / rsdr, n - 1)
    last = -1
    for i, pv in enumerate(pvals):
        if pv < (q / 100) * (i + 1) / n:  # Benjamini-Hochberg step-up, most extreme residual first
            last = i
    return [float(v[j]) for j in order[:last + 1]], centre


def outliers_rout(table, params):
    q = float(params.get("q") or 1)
    if not 0 < q < 50:
        raise ValueError("Q must be between 0 and 50 %")
    out = []
    for i in _cols(table, params):
        v = table.values(i)
        found, centre = rout(v, q)
        kept = list(v)
        for x in found:
            kept.remove(x)
        out.append({"title": _title(table, i), "n": len(v), "outliers": len(found), "values": ", ".join(f"{x:g}" for x in found) or "none",
                    "robust_centre": centre, "mean_without_outliers": float(np.mean(kept)) if kept else None})
    return {"test": f"ROUT outliers (Q = {q:g} %)", "groups": out}


# ------------------------------------------------------------------ XY tables
def _xy_means(table, i):
    xc = table.x.subcolumns[0]
    pts = []
    for r in range(table.n_rows()):
        x = xc[r] if r < len(xc) else None
        if not isinstance(x, (int, float)) or (-1, 0, r) in table.excluded:
            continue
        vals = [s[r] for k, s in enumerate(table.columns[i].subcolumns)
                if r < len(s) and isinstance(s[r], (int, float)) and (i, k, r) not in table.excluded]
        if vals:
            pts.append((float(x), float(np.mean(vals)), float(np.std(vals, ddof=1) / math.sqrt(len(vals))) if len(vals) > 1 else None, len(vals)))
    pts.sort()
    return pts


def auc(table, params):
    """Area under the curve by the trapezoid rule, above and below a baseline; SE from the replicates."""
    if table.kind != "xy":
        raise ValueError("area under the curve needs an XY table")
    base = float(params.get("baseline") or 0)
    rows = []
    for i in _cols(table, params):
        pts = _xy_means(table, i)
        if len(pts) < 2:
            raise ValueError(f"{_title(table, i)} needs at least 2 points")
        x = np.array([p[0] for p in pts])
        y = np.array([p[1] for p in pts]) - base
        total = pos = neg = 0.0
        for j in range(len(x) - 1):
            dx, y0, y1 = x[j + 1] - x[j], y[j], y[j + 1]
            total += dx * (y0 + y1) / 2
            if y0 >= 0 and y1 >= 0:
                pos += dx * (y0 + y1) / 2
            elif y0 <= 0 and y1 <= 0:
                neg += dx * (y0 + y1) / 2
            else:
                xc = dx * abs(y0) / (abs(y0) + abs(y1))
                part0, part1 = xc * y0 / 2, (dx - xc) * y1 / 2
                pos += max(part0, 0) + max(part1, 0)
                neg += min(part0, 0) + min(part1, 0)
        w = np.zeros(len(x))
        w[:-1] += np.diff(x) / 2
        w[1:] += np.diff(x) / 2
        sems = [p[2] for p in pts]
        row = {"title": _title(table, i), "total_area": float(total), "positive_area": float(pos), "negative_area": float(neg),
               "points": len(x), "peak_x": float(x[int(np.argmax(y))]), "peak_y": float(y.max() + base)}
        if all(s is not None for s in sems):
            se = math.sqrt(float((w ** 2 * np.array(sems) ** 2).sum()))
            df = sum(p[3] - 1 for p in pts)
            h = st.t.ppf(0.975, df) * se
            row.update(se_area=se, ci95_area=[float(total - h), float(total + h)])
        rows.append(row)
    return {"test": f"Area under the curve (baseline {base:g})", "groups": rows}


def deming(table, params):
    """Deming regression: both X and Y measured with error. error_ratio = SD of X errors / SD of Y errors."""
    ycol = int(params.get("y", 0))
    x, y = _xy(table, ycol)
    if len(x) < 3:
        raise ValueError("need at least 3 points")
    ratio = float(params.get("error_ratio") or 1)
    if ratio <= 0:
        raise ValueError("the error ratio must be positive")
    delta = 1 / ratio ** 2

    def fit(x, y):
        mx, my = x.mean(), y.mean()
        sxx, syy, sxy = ((x - mx) ** 2).mean(), ((y - my) ** 2).mean(), ((x - mx) * (y - my)).mean()
        if sxy == 0:
            raise ValueError("X and Y show no relationship: Deming slope undefined")
        b = (syy - delta * sxx + math.sqrt((syy - delta * sxx) ** 2 + 4 * delta * sxy ** 2)) / (2 * sxy)
        return b, my - b * mx
    slope, intercept = fit(x, y)
    n = len(x)
    jack = np.array([fit(np.delete(x, i), np.delete(y, i)) for i in range(n)])
    se = np.sqrt((n - 1) / n * ((jack - jack.mean(0)) ** 2).sum(0))
    t = st.t.ppf(0.975, n - 2)
    xg = np.linspace(x.min(), x.max(), 100)
    return {"test": "Deming regression", "n": n, "error_ratio_sd_x_over_sd_y": ratio, "slope": float(slope),
            "intercept": float(intercept), "se_slope_jackknife": float(se[0]), "se_intercept_jackknife": float(se[1]),
            "ci95_slope": [float(slope - t * se[0]), float(slope + t * se[0])],
            "ci95_intercept": [float(intercept - t * se[1]), float(intercept + t * se[1])],
            "x_intercept": float(-intercept / slope) if slope else None,
            "curve": {"x": xg.tolist(), "y": (slope * xg + intercept).tolist()}, "y_column": table.columns[ycol].title}


def compare_lines(table, params):
    """Straight line for each data set, then: are the slopes equal? If so, are the elevations (intercepts) equal?"""
    idx = _cols(table, params, 2)
    data = [_xy(table, i) for i in idx]
    if any(len(x) < 3 or np.ptp(x) == 0 for x, _ in data):
        raise ValueError("every data set needs at least 3 points with varying X")
    lines, fits, ss_sep, total = [], [], 0.0, 0
    for i, (x, y) in zip(idx, data):
        r = st.linregress(x, y)
        res = y - (r.slope * x + r.intercept)
        ss_sep += float(res @ res)
        total += len(x)
        xg = np.linspace(x.min(), x.max(), 50)
        fits.append({"x": xg.tolist(), "y": (r.slope * xg + r.intercept).tolist()})
        lines.append({"title": _title(table, i), "n": len(x), "slope": float(r.slope), "se_slope": float(r.stderr),
                      "intercept": float(r.intercept), "r_squared": float(r.rvalue ** 2)})
    k = len(idx)
    sxy = sum(((x - x.mean()) * (y - y.mean())).sum() for x, y in data)
    sxx = sum(((x - x.mean()) ** 2).sum() for x, _ in data)
    common = sxy / sxx
    ss_common = sum((((y - y.mean()) - common * (x - x.mean())) ** 2).sum() for x, y in data)
    df_sep, df_common = total - 2 * k, total - k - 1
    if df_sep < 1:
        raise ValueError("not enough points to compare the lines")
    F_slope = ((ss_common - ss_sep) / (k - 1)) / (ss_sep / df_sep) if ss_sep > 0 else float("inf")
    p_slope = float(st.f.sf(F_slope, k - 1, df_sep))
    out = {"test": "Comparison of linear regression lines", "F_slopes": float(F_slope), "df_slopes": [k - 1, df_sep],
           "p_slopes": p_slope, "slopes_differ_0.05": _sig(p_slope), "lines": lines, "fits": fits}
    if p_slope >= 0.05:
        allx = np.concatenate([x for x, _ in data])
        ally = np.concatenate([y for _, y in data])
        r = st.linregress(allx, ally)
        ss_one = float(((ally - (r.slope * allx + r.intercept)) ** 2).sum())
        F_int = ((ss_one - ss_common) / (k - 1)) / (ss_common / df_common) if ss_common > 0 else float("inf")
        p_int = float(st.f.sf(F_int, k - 1, df_common))
        out.update(common_slope=float(common), F_intercepts=float(F_int), df_intercepts=[k - 1, df_common],
                   p_intercepts=p_int)
        out["intercepts_differ_0.05"] = _sig(p_int)
    out["p"] = p_slope
    return out


def lowess(x, y, frac=0.5, iterations=2):
    """Locally weighted linear regression with tricube weights and bisquare robustness steps (Cleveland 1979)."""
    n = len(x)
    r = max(int(math.ceil(frac * n)), 3)
    fitted = np.zeros(n)
    robust = np.ones(n)
    for it in range(iterations + 1):
        for i in range(n):
            d = np.abs(x - x[i])
            h = np.sort(d)[min(r, n) - 1] or 1e-12
            w = np.clip(1 - (d / h) ** 3, 0, None) ** 3 * robust
            sw = w.sum()
            mx, my = (w * x).sum() / sw, (w * y).sum() / sw
            sxx = (w * (x - mx) ** 2).sum()
            b = (w * (x - mx) * (y - my)).sum() / sxx if sxx > 0 else 0.0
            fitted[i] = my + b * (x[i] - mx)
        if it < iterations:
            res = y - fitted
            s = np.median(np.abs(res))
            if s == 0:
                break
            robust = np.clip(1 - (res / (6 * s)) ** 2, 0, None) ** 2
    return fitted


def smooth(table, params):
    ycol = int(params.get("y", 0))
    x, y = _xy(table, ycol)
    if len(x) < 4:
        raise ValueError("need at least 4 points")
    order = np.argsort(x, kind="stable")
    x, y = x[order], y[order]
    method = params.get("method") or "lowess"
    if method == "spline":
        from scipy.interpolate import make_smoothing_spline
        ux = np.unique(x)
        uy = np.array([y[x == u].mean() for u in ux])
        if len(ux) < 5:
            raise ValueError("a smoothing spline needs at least 5 distinct X values")
        lam = params.get("lam")
        spl = make_smoothing_spline(ux, uy, lam=float(lam) if lam not in (None, "") else None)
        xg = np.linspace(ux.min(), ux.max(), 200)
        return {"test": "Smoothing spline (generalised cross-validation)" if lam in (None, "") else "Smoothing spline",
                "n": len(x), "curve": {"x": xg.tolist(), "y": spl(xg).tolist()}, "y_column": table.columns[ycol].title}
    frac = float(params.get("frac") or 0.5)
    if not 0 < frac <= 1:
        raise ValueError("the fraction of points in each window must be between 0 and 1")
    fitted = lowess(x, y, frac)
    return {"test": "LOWESS smoothing", "n": len(x), "fraction_per_window": frac,
            "curve": {"x": x.tolist(), "y": fitted.tolist()}, "y_column": table.columns[ycol].title}


def global_fit(table, params):
    """One equation fitted to several data sets at once, some parameters shared by all of them.

    Also tests whether one curve with all parameters shared fits as well as separate curves (extra sum-of-squares F).
    """
    model = params.get("model", "four_pl")
    if model == "custom":
        from .transforms import compile_equation
        f, names = compile_equation(params.get("equation"))
        guess = lambda xs, ys: [1.0] * len(names)
    elif model in MODELS:
        f, names, guess = MODELS[model]
    else:
        raise ValueError(f"unknown model {model!r}")
    idx = _cols(table, params, 2)
    data = [_xy(table, i) for i in idx]
    fixed = _fixed(params, names)
    shared_text = [s.strip().lower() for s in str(params.get("shared") or "").replace(";", ",").split(",") if s.strip()]
    unknown = [s for s in shared_text if s not in [n.lower() for n in names]]
    if unknown:
        raise ValueError(f"no parameter called {unknown[0]!r}; choose from {', '.join(names)}")
    free = [n for n in names if n not in fixed]
    shared = [n for n in free if n.lower() in shared_text]
    local = [n for n in free if n not in shared]
    guesses = []
    for x, y in data:
        if len(x) < 2:
            raise ValueError("every data set needs points")
        o = np.argsort(x)
        guesses.append(dict(zip(names, guess(x[o], y[o]))))
    p0 = [float(np.mean([g[n] for g in guesses])) for n in shared] + [g[n] for g in guesses for n in local]

    def unpack(theta, k):
        vals = dict(fixed)
        vals.update(zip(shared, theta[:len(shared)]))
        off = len(shared) + k * len(local)
        vals.update(zip(local, theta[off:off + len(local)]))
        return [vals[n] for n in names]

    def residuals(theta):
        with np.errstate(all="ignore"):
            r = np.concatenate([y - f(x, *unpack(theta, k)) for k, (x, y) in enumerate(data)])
        return np.nan_to_num(r, nan=1e6, posinf=1e6, neginf=-1e6)   # steer the search away from impossible values
    total = sum(len(x) for x, _ in data)
    if total <= len(p0):
        raise ValueError("more parameters than points")
    lo_n, hi_n = _bounds(params, free)
    order = shared + [n for _ in data for n in local]
    lo = np.array([lo_n[free.index(n)] for n in order])
    hi = np.array([hi_n[free.index(n)] for n in order])
    if np.isfinite(lo).any() or np.isfinite(hi).any():
        pad = 1e-6 * (1 + np.abs(np.where(np.isfinite(lo), lo, 0)) + np.abs(np.where(np.isfinite(hi), hi, 0)))
        p0 = np.clip(np.array(p0, float), lo + pad, hi - pad)
    sol = optimize.least_squares(residuals, p0, bounds=(lo, hi), max_nfev=20000)
    res = sol.fun
    ssr = float(res @ res)
    dof = total - len(p0)
    J = sol.jac
    try:
        cov = np.linalg.inv(J.T @ J) * ssr / dof
        se = np.sqrt(np.clip(np.diag(cov), 0, None))
    except np.linalg.LinAlgError:
        se = np.full(len(p0), float("nan"))
    t = st.t.ppf(0.975, dof)
    rows = [{"name": n, "data_set": "shared", "value": float(sol.x[j]), "se": float(se[j]),
             "ci95": [float(sol.x[j] - t * se[j]), float(sol.x[j] + t * se[j])]} for j, n in enumerate(shared)]
    fits = []
    for k, (i, (x, y)) in enumerate(zip(idx, data)):
        for m, n in enumerate(local):
            j = len(shared) + k * len(local) + m
            rows.append({"name": n, "data_set": _title(table, i), "value": float(sol.x[j]), "se": float(se[j]),
                         "ci95": [float(sol.x[j] - t * se[j]), float(sol.x[j] + t * se[j])]})
        xg = np.linspace(x.min(), x.max(), 150)
        fits.append({"x": xg.tolist(), "y": f(xg, *unpack(sol.x, k)).tolist()})
    out = {"test": "Global non-linear regression", "model": model, "shared": ", ".join(shared) or "none",
           "n": total, "df": dof, "ssr": ssr, "sy_x": math.sqrt(ssr / dof), "parameters": rows, "fits": fits}
    if fixed:
        out["constants"] = ", ".join(f"{k} = {v:g}" for k, v in fixed.items())
    # one curve for all versus a separate curve for each data set
    try:
        # the separate and single-curve fits below may wander through invalid values; they are only a test
        old_err = np.seterr(all="ignore")
        sep_ss, sep_df = 0.0, 0
        for (x, y), g in zip(data, guesses):
            sub = optimize.least_squares(lambda th, x=x, y=y: y - f(x, *_merge(names, free, th, fixed)),
                                         [g[n] for n in free], max_nfev=20000)
            sep_ss += float(sub.fun @ sub.fun)
            sep_df += len(x) - len(free)
        one = optimize.least_squares(lambda th: np.concatenate([y - f(x, *_merge(names, free, th, fixed)) for x, y in data]),
                                     [float(np.mean([g[n] for g in guesses])) for n in free], max_nfev=20000)
        one_ss, one_df = float(one.fun @ one.fun), total - len(free)
        if sep_df > 0 and sep_ss > 0 and one_df > sep_df:
            F = ((one_ss - sep_ss) / (one_df - sep_df)) / (sep_ss / sep_df)
            pf = float(st.f.sf(F, one_df - sep_df, sep_df))
            out.update(one_curve_for_all_F=float(F), one_curve_for_all_df=[one_df - sep_df, sep_df], one_curve_for_all_p=pf)
            out["curves_differ_0.05"] = _sig(pf)
    except (ValueError, RuntimeError, np.linalg.LinAlgError):
        pass
    finally:
        np.seterr(**old_err)
    return out


def _merge(names, free, theta, fixed):
    vals = dict(fixed)
    vals.update(zip(free, theta))
    return [vals[n] for n in names]


# ------------------------------------------------------------------ multiple variables
def poisson_regression(table, params):
    """Counts as the outcome; log link; coefficients as rate ratios."""
    yi = int(params.get("outcome", 0))
    preds = _predictors(table, params, yi)
    data, _ = _variables(table, [yi] + preds)
    y = _numeric(table, yi, data[0])
    if np.any(y < 0) or np.any(np.abs(y - np.round(y)) > 1e-9):
        raise ValueError(f"{_title(table, yi)} must hold counts (whole numbers, 0 or more)")
    names, X = _design(table, preds, data[1:])
    X = np.column_stack([np.ones(len(y)), X])
    if len(y) <= X.shape[1]:
        raise ValueError("not enough rows for this model")
    beta = np.zeros(X.shape[1])
    beta[0] = math.log(max(y.mean(), 1e-9))
    for _ in range(100):
        mu = np.exp(np.clip(X @ beta, -30, 30))
        h = X.T @ (X * mu[:, None])
        step = np.linalg.solve(h + np.eye(len(beta)) * 1e-10, X.T @ (y - mu))
        beta += step
        if np.max(np.abs(step)) < 1e-9:
            break
    mu = np.exp(np.clip(X @ beta, -30, 30))
    h = X.T @ (X * mu[:, None])
    se = np.sqrt(np.diag(np.linalg.inv(h)))

    def deviance(m):
        with np.errstate(divide="ignore", invalid="ignore"):
            term = np.where(y > 0, y * np.log(y / m), 0.0)
        return float(2 * (term - (y - m)).sum())
    dev, dev0 = deviance(mu), deviance(np.full(len(y), y.mean()))
    df = len(y) - X.shape[1]
    pearson = float(((y - mu) ** 2 / mu).sum())
    return {"test": "Poisson regression", "outcome": _title(table, yi), "n": len(y), "deviance": dev, "null_deviance": dev0,
            "p": float(st.chi2.sf(dev0 - dev, X.shape[1] - 1)), "dispersion": pearson / df if df > 0 else None,
            "parameters": [{"name": nm, "value": float(b), "se": float(s), "rate_ratio": float(math.exp(b)),
                            "rate_ratio_ci95": [float(math.exp(b - 1.96 * s)), float(math.exp(b + 1.96 * s))],
                            "p": float(2 * st.norm.sf(abs(b / s)))} for nm, b, s in zip(["Intercept"] + names, beta, se)]}


def anova_n(table, params):
    """Two-, three- or more-way ANOVA on a multiple-variables table: a numeric outcome and 2-4 factors (text or codes).

    Type III sums of squares with sum-to-zero coding and all interactions; every combination of levels needs data.
    """
    import itertools
    yi = int(params.get("outcome", 0))
    factors = [int(i) for i in params.get("factors") or [] if int(i) != yi]
    if not 2 <= len(factors) <= 4:
        raise ValueError("choose 2 to 4 factors")
    data, _ = _variables(table, [yi] + factors)
    y = _numeric(table, yi, data[0])
    levels = [sorted({str(v) for v in col}) for col in data[1:]]
    for i, lv in zip(factors, levels):
        if len(lv) < 2:
            raise ValueError(f"{_title(table, i)} needs at least 2 levels")
        if len(lv) > 20:
            raise ValueError(f"{_title(table, i)} has more than 20 levels; is it really a factor?")
    cells = {}
    for row in zip(*[[str(v) for v in col] for col in data[1:]]):
        cells[row] = cells.get(row, 0) + 1
    needed = math.prod(len(lv) for lv in levels)
    if len(cells) < needed:
        raise ValueError(f"every combination of factor levels needs data ({len(cells)} of {needed} have some)")

    def coding(values, lv):
        m = np.zeros((len(values), len(lv) - 1))
        for r, v in enumerate(values):
            k = lv.index(str(v))
            if k < len(lv) - 1:
                m[r, k] = 1
            else:
                m[r, :] = -1
        return m
    main = [coding(col, lv) for col, lv in zip(data[1:], levels)]
    names = [_title(table, i) for i in factors]
    blocks = {}
    for size in range(1, len(factors) + 1):
        for combo in itertools.combinations(range(len(factors)), size):
            m = main[combo[0]]
            for c in combo[1:]:
                m = np.einsum("ri,rj->rij", m, main[c]).reshape(len(y), -1)
            blocks[" x ".join(names[c] for c in combo)] = m
    one = np.ones((len(y), 1))
    full = np.hstack([one] + list(blocks.values()))
    if len(y) <= full.shape[1]:
        raise ValueError("no residual degrees of freedom: replicates are needed in the cells")

    def rss(X):
        beta = np.linalg.lstsq(X, y, rcond=None)[0]
        r = y - X @ beta
        return float(r @ r), np.linalg.matrix_rank(X)
    rss_full, rank_full = rss(full)
    dfe = len(y) - rank_full
    mse = rss_full / dfe
    rows = []
    for key, blk in blocks.items():
        reduced = np.hstack([one] + [m for k2, m in blocks.items() if k2 != key])
        r_red, rank_red = rss(reduced)
        ss, df = r_red - rss_full, rank_full - rank_red
        F = (ss / df) / mse if mse > 0 else float("inf")
        p = float(st.f.sf(F, df, dfe))
        rows.append({"source": key, "ss": float(ss), "df": int(df), "ms": float(ss / df), "F": float(F), "p": p, "significant_0.05": _sig(p)})
    rows.append({"source": "Residual", "ss": rss_full, "df": int(dfe), "ms": mse})
    return {"test": f"{len(factors)}-way ANOVA (type III)", "outcome": _title(table, yi), "n": len(y), "table": rows}


ANALYSES = {
    "one_sample": one_sample, "welch_anova": welch_anova, "mixed_rm": mixed_rm, "frequency": frequency,
    "bland_altman": bland_altman, "roc": roc, "rout": outliers_rout, "auc": auc, "deming": deming,
    "compare_lines": compare_lines, "smooth": smooth, "global_fit": global_fit, "poisson_regression": poisson_regression, "anova_n": anova_n,
}

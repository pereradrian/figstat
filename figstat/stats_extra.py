"""Further analyses: non-parametric and repeated-measures tests, checks, contingency tables, dose response,
and the multiple-variables methods (multiple, logistic and Cox regression, PCA, clustering)."""
from __future__ import annotations
import math
import numpy as np
from scipy import optimize
from scipy import stats as st
from scipy.cluster import hierarchy
from scipy.cluster.vq import kmeans2
from scipy.spatial.distance import pdist, squareform

from .stats import _cols, _row_mean, _xy, describe


def _sig(p):
    return bool(p < 0.05)


def _title(table, i):
    return table.columns[i].title


def _groups(table, params, minimum=2):
    idx = _cols(table, params, minimum)
    groups = [np.array(table.values(i)) for i in idx]
    if any(len(g) == 0 for g in groups):
        raise ValueError("every selected column needs data")
    return idx, groups


def _complete_rows(table, idx):
    rows = []
    for r in range(table.n_rows()):
        vals = [_row_mean(table, i, r) for i in idx]
        if all(v is not None for v in vals):
            rows.append(vals)
    return np.array(rows, float)


def adjust_p(ps, method):
    """Multiple-comparison correction of a list of P values."""
    ps = np.asarray(ps, float)
    m = len(ps)
    if method == "bonferroni":
        return np.minimum(ps * m, 1.0)
    if method == "sidak":
        return 1 - (1 - ps) ** m
    order = np.argsort(ps)
    out = np.empty(m)
    if method in ("holm", "holm_sidak"):
        running = 0.0
        for k, i in enumerate(order):
            adj = ps[i] * (m - k) if method == "holm" else 1 - (1 - ps[i]) ** (m - k)
            running = max(running, adj)
            out[i] = min(running, 1.0)
        return out
    if method == "fdr":  # Benjamini-Hochberg
        running = 1.0
        for k in range(m - 1, -1, -1):
            i = order[k]
            running = min(running, ps[i] * m / (k + 1))
            out[i] = running
        return out
    raise ValueError(f"unknown correction {method!r}")


# ------------------------------------------------------------------ two groups
def mannwhitney(table, params):
    (a, b), (x, y) = _cols(table, params, 2)[:2], _groups(table, params)[1][:2]
    r = st.mannwhitneyu(x, y, alternative="two-sided")
    diffs = np.subtract.outer(x, y).ravel()
    return {"test": "Mann-Whitney U test", "U": float(r.statistic), "p": float(r.pvalue), "significant_0.05": _sig(r.pvalue),
            "median_difference_hodges_lehmann": float(np.median(diffs)), "n": [len(x), len(y)],
            "medians": [float(np.median(x)), float(np.median(y))], "columns": [_title(table, a), _title(table, b)]}


def wilcoxon(table, params):
    a, b = _cols(table, params, 2)[:2]
    pairs = _complete_rows(table, [a, b])
    if len(pairs) < 5:
        raise ValueError("Wilcoxon needs at least 5 complete pairs")
    d = pairs[:, 0] - pairs[:, 1]
    r = st.wilcoxon(d)
    return {"test": "Wilcoxon matched-pairs signed rank test", "W": float(r.statistic), "p": float(r.pvalue),
            "significant_0.05": _sig(r.pvalue), "pairs": len(d), "median_of_differences": float(np.median(d)),
            "columns": [_title(table, a), _title(table, b)]}


def ks2(table, params):
    (a, b), groups = _cols(table, params, 2)[:2], _groups(table, params)[1]
    r = st.ks_2samp(groups[0], groups[1])
    return {"test": "Kolmogorov-Smirnov test", "D": float(r.statistic), "p": float(r.pvalue), "significant_0.05": _sig(r.pvalue),
            "columns": [_title(table, a), _title(table, b)]}


# ------------------------------------------------------------------ several groups
def kruskal(table, params):
    idx, groups = _groups(table, params)
    r = st.kruskal(*groups)
    allv = np.concatenate(groups)
    ranks = st.rankdata(allv)
    n = len(allv)
    _, counts = np.unique(allv, return_counts=True)
    tie = float((counts ** 3 - counts).sum())
    var = n * (n + 1) / 12 - tie / (12 * (n - 1))
    means, start = [], 0
    for g in groups:
        means.append(ranks[start:start + len(g)].mean())
        start += len(g)
    pairs, raw = [], []
    for i in range(len(groups)):
        for j in range(i + 1, len(groups)):
            z = (means[i] - means[j]) / math.sqrt(var * (1 / len(groups[i]) + 1 / len(groups[j])))
            raw.append(2 * st.norm.sf(abs(z)))
            pairs.append({"a": _title(table, idx[i]), "b": _title(table, idx[j]), "mean_rank_difference": float(means[i] - means[j]), "z": float(z)})
    for pair, p in zip(pairs, adjust_p(raw, "bonferroni")):
        pair.update(p=float(p), significant_0=_sig(p))
        pair["significant_0.05"] = pair.pop("significant_0")
    return {"test": "Kruskal-Wallis test with Dunn's multiple comparisons", "H": float(r.statistic), "df": len(groups) - 1,
            "p": float(r.pvalue), "significant_0.05": _sig(r.pvalue), "comparisons": pairs,
            "groups": [{"title": _title(table, i), "n": len(g), "median": float(np.median(g)), "mean_rank": float(m)}
                       for i, g, m in zip(idx, groups, means)]}


def rm_anova(table, params):
    """Repeated-measures one-way ANOVA: rows are subjects, columns are conditions."""
    idx = _cols(table, params, 2)
    y = _complete_rows(table, idx)
    if len(y) < 2:
        raise ValueError("need at least 2 subjects (rows) with a value in every column")
    n, k = y.shape
    gm = y.mean()
    ss_cond = n * ((y.mean(0) - gm) ** 2).sum()
    ss_subj = k * ((y.mean(1) - gm) ** 2).sum()
    ss_err = ((y - gm) ** 2).sum() - ss_cond - ss_subj
    df_c, df_s, df_e = k - 1, n - 1, (n - 1) * (k - 1)
    F = (ss_cond / df_c) / (ss_err / df_e) if ss_err > 0 else float("inf")
    cov = np.cov(y, rowvar=False)
    centre = np.eye(k) - np.ones((k, k)) / k
    s = centre @ cov @ centre
    eps = float(np.trace(s) ** 2 / (df_c * (s * s).sum())) if (s * s).sum() > 0 else 1.0
    p, p_gg = float(st.f.sf(F, df_c, df_e)), float(st.f.sf(F, df_c * eps, df_e * eps))
    pairs, raw = [], []
    for i in range(k):
        for j in range(i + 1, k):
            raw.append(float(st.ttest_rel(y[:, i], y[:, j]).pvalue))
            pairs.append({"a": _title(table, idx[i]), "b": _title(table, idx[j]), "mean_difference": float((y[:, i] - y[:, j]).mean())})
    for pair, pa in zip(pairs, adjust_p(raw, "holm_sidak")):
        pair.update({"p": float(pa), "significant_0.05": _sig(pa)})
    return {"test": "Repeated-measures one-way ANOVA", "F": float(F), "df_conditions": df_c, "df_error": df_e, "p": p,
            "greenhouse_geisser_epsilon": eps, "p_greenhouse_geisser": p_gg, "significant_0.05": _sig(p_gg), "subjects": n,
            "table": [{"source": "Conditions", "ss": float(ss_cond), "df": df_c, "F": float(F), "p": p},
                      {"source": "Subjects", "ss": float(ss_subj), "df": df_s},
                      {"source": "Residual", "ss": float(ss_err), "df": df_e}],
            "comparisons": pairs}


def friedman(table, params):
    idx = _cols(table, params, 3)
    y = _complete_rows(table, idx)
    if len(y) < 3:
        raise ValueError("Friedman needs at least 3 complete rows and 3 columns")
    r = st.friedmanchisquare(*y.T)
    return {"test": "Friedman test", "statistic": float(r.statistic), "df": len(idx) - 1, "p": float(r.pvalue),
            "significant_0.05": _sig(r.pvalue), "subjects": len(y),
            "groups": [{"title": _title(table, i), "median": float(np.median(y[:, k]))} for k, i in enumerate(idx)]}


def multiple_t(table, params):
    """One unpaired t test per row of a grouped table, between two columns, corrected for the number of rows."""
    if table.kind != "grouped":
        raise ValueError("multiple t tests need a grouped table with replicates")
    a, b = _cols(table, params, 2)[:2]
    rows = []
    for r in range(table.n_rows()):
        vals = []
        for i in (a, b):
            vals.append([s[r] for k, s in enumerate(table.columns[i].subcolumns)
                         if r < len(s) and isinstance(s[r], (int, float)) and (i, k, r) not in table.excluded])
        if len(vals[0]) > 1 and len(vals[1]) > 1:
            t = st.ttest_ind(vals[0], vals[1], equal_var=False)
            title = table.row_titles[r] if r < len(table.row_titles) and table.row_titles[r] else str(r + 1)
            rows.append({"row": title, "difference": float(np.mean(vals[0]) - np.mean(vals[1])), "t": float(t.statistic), "p_raw": float(t.pvalue)})
    if not rows:
        raise ValueError("each row needs at least 2 replicates in both columns")
    for row, p in zip(rows, adjust_p([x["p_raw"] for x in rows], params.get("correction", "holm_sidak"))):
        row.update({"p": float(p), "significant_0.05": _sig(p)})
    return {"test": "Multiple t tests (Welch), one per row", "columns": [_title(table, a), _title(table, b)], "comparisons": rows}


# ------------------------------------------------------------------ checks
def normality(table, params):
    out = []
    for i in _cols(table, params):
        v = np.array(table.values(i))
        row = {"title": _title(table, i), "n": len(v)}
        if len(v) >= 3 and np.ptp(v) > 0:
            row["shapiro_wilk_p"] = float(st.shapiro(v).pvalue)
            if len(v) >= 8:
                row["dagostino_pearson_p"] = float(st.normaltest(v).pvalue)
            row["passes_0.05"] = bool(row["shapiro_wilk_p"] >= 0.05)
        out.append(row)
    return {"test": "Normality tests", "groups": out}


def grubbs(values, alpha=0.05):
    """Iterative Grubbs outlier test. Returns the values flagged as outliers."""
    v = list(map(float, values))
    found = []
    while len(v) >= 3:
        a = np.array(v)
        sd = a.std(ddof=1)
        if sd == 0:
            break
        i = int(np.argmax(np.abs(a - a.mean())))
        g = abs(a[i] - a.mean()) / sd
        n = len(a)
        t = st.t.ppf(1 - alpha / (2 * n), n - 2)
        crit = (n - 1) / math.sqrt(n) * math.sqrt(t * t / (n - 2 + t * t))
        if g <= crit:
            break
        found.append(v.pop(i))
    return found


def outliers(table, params):
    alpha = float(params.get("alpha", 0.05))
    out = []
    for i in _cols(table, params):
        v = table.values(i)
        found = grubbs(v, alpha)
        out.append({"title": _title(table, i), "n": len(v), "outliers": len(found), "values": ", ".join(f"{x:g}" for x in found) or "none"})
    return {"test": f"Grubbs outlier test (alpha {alpha:g})", "groups": out}


# ------------------------------------------------------------------ contingency and parts of whole
def _counts(table):
    m = np.array([[_row_mean(table, i, r) or 0 for i in range(len(table.columns))] for r in range(table.n_rows())], float)
    keep = m.sum(1) > 0
    m = m[keep]
    if m.shape[0] < 2 or m.shape[1] < 2 or (m < 0).any() or (m.sum(0) == 0).any():
        raise ValueError("a contingency table needs counts in at least 2 rows and 2 columns")
    return m


def contingency(table, params):
    m = _counts(table)
    chi2, p, dof, expected = st.chi2_contingency(m, correction=bool(params.get("yates", False)))
    out = {"test": "Chi-square test", "chi_square": float(chi2), "df": int(dof), "p": float(p), "significant_0.05": _sig(p),
           "smallest_expected_count": float(expected.min()), "cramers_v": float(math.sqrt(chi2 / (m.sum() * (min(m.shape) - 1))))}
    if m.shape == (2, 2):
        a, b, c, d = m.ravel()
        out["fisher_exact_p"] = float(st.fisher_exact(m.astype(int))[1])
        if min(a, b, c, d) > 0:
            orr = a * d / (b * c)
            se = math.sqrt(1 / a + 1 / b + 1 / c + 1 / d)
            out["odds_ratio"] = float(orr)
            out["odds_ratio_ci95"] = [float(orr * math.exp(-1.96 * se)), float(orr * math.exp(1.96 * se))]
            p1, p2 = a / (a + b), c / (c + d)
            out["relative_risk"] = float(p1 / p2)
            out["risk_difference"] = float(p1 - p2)
        out["mcnemar_p_if_paired"] = float(st.binomtest(int(b), int(b + c), 0.5).pvalue) if b + c > 0 else None
    return out


def parts_of_whole(table, params):
    col = int(params.get("y", 0))
    rows, values = [], []
    for r in range(table.n_rows()):
        v = _row_mean(table, col, r)
        if v is not None:
            rows.append(table.row_titles[r] if r < len(table.row_titles) and table.row_titles[r] else str(r + 1))
            values.append(v)
    total = sum(values)
    if not values or total <= 0 or min(values) < 0:
        raise ValueError("needs non-negative values with a positive total")
    out = {"test": "Fraction of total", "total": float(total),
           "groups": [{"title": n, "value": float(v), "percent": float(100 * v / total)} for n, v in zip(rows, values)]}
    if len(values) > 1 and all(v == int(v) for v in values):
        r = st.chisquare(values)
        out.update({"chi_square_equal_parts": float(r.statistic), "p": float(r.pvalue), "significant_0.05": _sig(r.pvalue)})
    return out


# ------------------------------------------------------------------ dose response
def dose_response(table, params):
    cols = _cols(table, params)
    normalize = bool(params.get("normalize", False))
    fits, rows = [], []
    for i in cols:
        x, y = _xy(table, i)
        keep = x > 0
        x, y = x[keep], y[keep]
        if len(np.unique(x)) < 4:
            raise ValueError(f"{_title(table, i)}: need at least 4 different concentrations above zero")
        if normalize:
            y = 100 * (y - y.min()) / (np.ptp(y) or 1)
        lx = np.log10(x)
        order = np.argsort(lx)
        rising = y[order][-1] >= y[order][0]

        def model(l, bottom, top, logec50, hill):
            return bottom + (top - bottom) / (1 + 10 ** ((logec50 - l) * hill))
        p0 = [y.min(), y.max(), float(np.median(lx)), 1.0 if rising else -1.0]
        popt, pcov = optimize.curve_fit(model, lx, y, p0=p0, maxfev=20000)
        se = np.sqrt(np.diag(pcov))
        t = st.t.ppf(0.975, max(len(x) - 4, 1))
        res = y - model(lx, *popt)
        sst = ((y - y.mean()) ** 2).sum()
        grid = np.linspace(lx.min(), lx.max(), 200)
        label = "EC50" if rising else "IC50"
        rows.append({"title": _title(table, i), "measure": label, "value": float(10 ** popt[2]),
                     "ci95": [float(10 ** (popt[2] - t * se[2])), float(10 ** (popt[2] + t * se[2]))], "log_value": float(popt[2]),
                     "hill_slope": float(popt[3]), "bottom": float(popt[0]), "top": float(popt[1]),
                     "r_squared": float(1 - (res @ res) / sst) if sst > 0 else None})
        fits.append({"title": _title(table, i), "x": (10 ** grid).tolist(), "y": model(grid, *popt).tolist()})
    return {"test": "Dose-response, four-parameter logistic" + (" (normalised 0-100)" if normalize else ""), "groups": rows, "fits": fits}


# ------------------------------------------------------------------ multiple variables
def _variables(table, idx):
    """Rows complete in the given variables: list of columns, each a list of values (float or text)."""
    data = [[] for _ in idx]
    used = []
    for r in range(table.n_rows()):
        row = []
        for i in idx:
            s = table.columns[i].subcolumns[0]
            v = s[r] if r < len(s) and (i, 0, r) not in table.excluded else None
            row.append(v)
        if all(v is not None for v in row):
            used.append(r)
            for k, v in enumerate(row):
                data[k].append(v)
    return data, used


def _design(table, predictors, data):
    """Design matrix without intercept; text variables become dummy columns against their first level."""
    names, cols = [], []
    for i, values in zip(predictors, data):
        if any(isinstance(v, str) for v in values):
            levels = sorted({str(v) for v in values})
            if len(levels) > 20:
                raise ValueError(f"{_title(table, i)} has too many text levels")
            for level in levels[1:]:
                names.append(f"{_title(table, i)}[{level}]")
                cols.append([1.0 if str(v) == level else 0.0 for v in values])
        else:
            names.append(_title(table, i))
            cols.append([float(v) for v in values])
    if not cols:
        raise ValueError("choose at least one predictor variable with variation")
    return names, np.array(cols, float).T


def _predictors(table, params, outcome):
    idx = [int(i) for i in params.get("predictors") or [] if int(i) != outcome]
    if not idx:
        idx = [i for i in range(len(table.columns)) if i != outcome]
    return idx


def _numeric(table, i, values):
    if any(isinstance(v, str) for v in values):
        raise ValueError(f"{_title(table, i)} must be numeric")
    return np.array(values, float)


def multiple_regression(table, params):
    yi = int(params.get("outcome", 0))
    preds = _predictors(table, params, yi)
    data, _ = _variables(table, [yi] + preds)
    y = _numeric(table, yi, data[0])
    names, X = _design(table, preds, data[1:])
    X = np.column_stack([np.ones(len(y)), X])
    n, k = X.shape
    if n <= k or np.linalg.matrix_rank(X) < k:
        raise ValueError("not enough independent data for this model")
    beta = np.linalg.lstsq(X, y, rcond=None)[0]
    res = y - X @ beta
    mse = res @ res / (n - k)
    se = np.sqrt(np.diag(np.linalg.inv(X.T @ X)) * mse)
    sst = ((y - y.mean()) ** 2).sum()
    r2 = 1 - res @ res / sst
    F = (r2 / (k - 1)) / ((1 - r2) / (n - k)) if r2 < 1 else float("inf")
    q = st.t.ppf(0.975, n - k)
    return {"test": "Multiple linear regression", "outcome": _title(table, yi), "n": n, "r_squared": float(r2),
            "adjusted_r_squared": float(1 - (1 - r2) * (n - 1) / (n - k)), "F": float(F), "p": float(st.f.sf(F, k - 1, n - k)),
            "parameters": [{"name": nm, "value": float(b), "se": float(s), "ci95": [float(b - q * s), float(b + q * s)],
                            "p": float(2 * st.t.sf(abs(b / s), n - k)) if s > 0 else 0.0}
                           for nm, b, s in zip(["Intercept"] + names, beta, se)]}


def _binary(table, i, values):
    levels = sorted({str(v) for v in values})
    if len(levels) != 2:
        raise ValueError(f"{_title(table, i)} needs exactly two outcomes (for example 0 and 1)")
    return np.array([1.0 if str(v) == levels[1] else 0.0 for v in values]), levels[1]


def logistic_regression(table, params):
    yi = int(params.get("outcome", 0))
    preds = _predictors(table, params, yi)
    data, _ = _variables(table, [yi] + preds)
    y, positive = _binary(table, yi, data[0])
    names, X = _design(table, preds, data[1:])
    X = np.column_stack([np.ones(len(y)), X])
    beta = np.zeros(X.shape[1])
    for _ in range(60):
        prob = 1 / (1 + np.exp(-np.clip(X @ beta, -35, 35)))
        w = prob * (1 - prob)
        h = X.T @ (X * w[:, None])
        step = np.linalg.solve(h + np.eye(len(beta)) * 1e-10, X.T @ (y - prob))
        beta += step
        if np.max(np.abs(step)) < 1e-8:
            break
    if np.max(np.abs(beta)) > 30:
        raise ValueError("the predictors separate the outcomes perfectly: logistic regression has no finite solution")
    se = np.sqrt(np.diag(np.linalg.inv(h)))
    prob = 1 / (1 + np.exp(-np.clip(X @ beta, -35, 35)))
    ll = float((y * np.log(prob + 1e-300) + (1 - y) * np.log(1 - prob + 1e-300)).sum())
    m = y.mean()
    ll0 = float(len(y) * (m * math.log(m) + (1 - m) * math.log(1 - m)))
    order = st.rankdata(prob)
    n1 = y.sum()
    auc = (order[y == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * (len(y) - n1))
    out = {"test": "Logistic regression", "outcome": f"P({_title(table, yi)} = {positive})", "n": len(y),
           "log_likelihood": ll, "pseudo_r_squared": 1 - ll / ll0, "area_under_roc": float(auc),
           "p": float(st.chi2.sf(2 * (ll - ll0), X.shape[1] - 1)),
           "parameters": [{"name": nm, "value": float(b), "se": float(s), "odds_ratio": float(math.exp(b)),
                           "p": float(2 * st.norm.sf(abs(b / s)))} for nm, b, s in zip(["Intercept"] + names, beta, se)]}
    if len(preds) == 1 and len(names) == 1:
        grid = np.linspace(X[:, 1].min(), X[:, 1].max(), 200)
        out["curve"] = {"x": grid.tolist(), "y": (1 / (1 + np.exp(-(beta[0] + beta[1] * grid)))).tolist()}
    return out


def cox_regression(table, params):
    """Cox proportional hazards (Breslow ties), Newton-Raphson."""
    ti, ei = int(params.get("time", 0)), int(params.get("event", 1))
    preds = [int(i) for i in params.get("predictors") or [] if int(i) not in (ti, ei)]
    if not preds:
        preds = [i for i in range(len(table.columns)) if i not in (ti, ei)]
    data, _ = _variables(table, [ti, ei] + preds)
    time = _numeric(table, ti, data[0])
    event = _numeric(table, ei, data[1])
    if not set(event) <= {0.0, 1.0}:
        raise ValueError("the event variable must be 1 (event) or 0 (censored)")
    names, X = _design(table, preds, data[2:])
    X = X - X.mean(0)
    event_times = np.unique(time[event == 1])
    if not len(event_times):
        raise ValueError("no events")

    def likelihood(beta):
        eta = np.clip(X @ beta, -30, 30)
        w = np.exp(eta)
        ll, grad, hess = 0.0, np.zeros(len(beta)), np.zeros((len(beta), len(beta)))
        for t in event_times:
            risk, dead = time >= t, (time == t) & (event == 1)
            d = dead.sum()
            s0 = w[risk].sum()
            s1 = X[risk].T @ w[risk]
            s2 = X[risk].T @ (X[risk] * w[risk, None])
            ll += eta[dead].sum() - d * math.log(s0)
            grad += X[dead].sum(0) - d * s1 / s0
            hess += d * (s2 / s0 - np.outer(s1, s1) / s0 ** 2)
        return ll, grad, hess

    beta = np.zeros(X.shape[1])
    ll0 = likelihood(beta)[0]
    for _ in range(60):
        ll, grad, hess = likelihood(beta)
        step = np.linalg.solve(hess + np.eye(len(beta)) * 1e-10, grad)
        beta = beta + step
        if np.max(np.abs(step)) < 1e-8:
            break
    if np.max(np.abs(beta)) > 25:
        raise ValueError("a predictor separates the events perfectly: no finite solution")
    ll, _, hess = likelihood(beta)
    se = np.sqrt(np.diag(np.linalg.inv(hess)))
    return {"test": "Cox proportional hazards regression", "n": len(time), "events": int(event.sum()),
            "likelihood_ratio_chi_square": float(2 * (ll - ll0)), "p": float(st.chi2.sf(2 * (ll - ll0), len(beta))),
            "parameters": [{"name": nm, "value": float(b), "se": float(s), "hazard_ratio": float(math.exp(b)),
                            "hazard_ratio_ci95": [float(math.exp(b - 1.96 * s)), float(math.exp(b + 1.96 * s))],
                            "p": float(2 * st.norm.sf(abs(b / s)))} for nm, b, s in zip(names, beta, se)]}


def _matrix(table, params, minimum=2):
    """Numeric matrix rows x variables, with row labels, for clustering and PCA."""
    idx = [int(i) for i in params.get("variables") or []]
    if not idx:
        idx = [i for i in range(len(table.columns))
               if not any(isinstance(v, str) for v in table.columns[i].subcolumns[0])]
    if len(idx) < minimum:
        raise ValueError(f"choose at least {minimum} numeric variables")
    data, used = _variables(table, idx)
    m = np.column_stack([_numeric(table, i, d) for i, d in zip(idx, data)])
    if len(m) < 3:
        raise ValueError("need at least 3 complete rows")
    if len(m) > 2000:
        raise ValueError("limit of 2000 rows for this analysis")
    labels = [table.row_titles[r] if r < len(table.row_titles) and table.row_titles[r] else str(r + 1) for r in used]
    if params.get("standardize", True):
        sd = m.std(0, ddof=1)
        m = (m - m.mean(0)) / np.where(sd == 0, 1, sd)
    return m, labels, [_title(table, i) for i in idx]


def correlation_matrix(table, params):
    m, _, names = _matrix(table, {**params, "standardize": False})
    method = params.get("method", "pearson")
    f = st.spearmanr if method == "spearman" else st.pearsonr
    k = m.shape[1]
    r, p = np.eye(k), np.zeros((k, k))
    for i in range(k):
        for j in range(i + 1, k):
            res = f(m[:, i], m[:, j])
            r[i, j] = r[j, i] = res.statistic
            p[i, j] = p[j, i] = res.pvalue
    return {"test": f"{method.capitalize()} correlation matrix", "n": len(m),
            "matrix": {"names": names, "values": r.tolist()}, "p_matrix": {"names": names, "values": p.tolist()}}


def pca(table, params):
    m, labels, names = _matrix(table, params)
    centred = m - m.mean(0)
    u, s, vt = np.linalg.svd(centred, full_matrices=False)
    var = s ** 2 / (len(m) - 1)
    scores = u * s
    return {"test": "Principal component analysis", "n": len(m),
            "groups": [{"component": f"PC{i + 1}", "eigenvalue": float(v), "percent_of_variance": float(100 * v / var.sum())} for i, v in enumerate(var)],
            "matrix": {"names": [f"PC{i + 1}" for i in range(len(vt))], "rows": names, "values": vt.T.tolist()},
            "scores": {"labels": labels, "x": scores[:, 0].tolist(), "y": scores[:, 1].tolist()}}


def silhouette(m, labels):
    d = squareform(pdist(m))
    out = np.zeros(len(m))
    for i in range(len(m)):
        own = labels == labels[i]
        if own.sum() < 2:
            continue
        a = d[i, own].sum() / (own.sum() - 1)
        b = min(d[i, labels == c].mean() for c in set(labels) if c != labels[i])
        out[i] = (b - a) / max(a, b) if max(a, b) > 0 else 0
    return out


def hierarchical(table, params):
    m, labels, names = _matrix(table, params)
    method = params.get("linkage", "ward")
    k = max(2, min(int(params.get("clusters", 3)), len(m)))
    z = hierarchy.linkage(m, method=method)
    groups = hierarchy.fcluster(z, k, criterion="maxclust")
    return {"test": f"Hierarchical clustering ({method} linkage)", "n": len(m), "variables": names,
            "groups": [{"row": lab, "cluster": int(c)} for lab, c in zip(labels, groups)],
            "linkage": z.tolist(), "labels": labels, "values": m.tolist(), "assignment": groups.tolist()}


def kmeans(table, params):
    m, labels, names = _matrix(table, params)
    k = int(params.get("clusters", 3))
    if not 2 <= k < len(m):
        raise ValueError("the number of clusters must be between 2 and the number of rows minus 1")
    best = None
    for seed in range(12):
        centres, lab = kmeans2(m, k, minit="++", seed=seed, iter=100)
        inertia = float(((m - centres[lab]) ** 2).sum())
        if len(set(lab)) == k and (best is None or inertia < best[0]):
            best = (inertia, lab)
    if best is None:
        raise ValueError("could not form that many distinct clusters")
    inertia, lab = best
    sil = silhouette(m, lab)
    return {"test": f"K-means clustering (k = {k})", "n": len(m), "variables": names, "within_cluster_sum_of_squares": inertia,
            "mean_silhouette": float(sil.mean()),
            "groups": [{"row": lb, "cluster": int(c) + 1, "silhouette": float(s)} for lb, c, s in zip(labels, lab, sil)],
            "labels": labels, "values": m.tolist(), "assignment": (lab + 1).tolist(), "silhouettes": sil.tolist()}


def descriptive_extended(table, params):
    out = []
    for i in _cols(table, params):
        v = np.array([x for x in table.values(i)], float)
        row = {"title": _title(table, i), **describe(v)}
        if len(v) > 1:
            q1, q3 = np.percentile(v, [25, 75])
            row.update(q1=float(q1), q3=float(q3), cv_percent=float(100 * v.std(ddof=1) / v.mean()) if v.mean() else None)
        if len(v) > 2:
            row.update(skewness=float(st.skew(v, bias=False)))
        if len(v) > 3:
            row.update(kurtosis=float(st.kurtosis(v, bias=False)))
        if len(v) and (v > 0).all():
            row.update(geometric_mean=float(st.gmean(v)))
        out.append(row)
    return {"test": "Descriptive statistics", "columns": out}


ANALYSES = {
    "descriptive": descriptive_extended, "mannwhitney": mannwhitney, "wilcoxon": wilcoxon, "ks": ks2, "kruskal": kruskal,
    "rm_anova": rm_anova, "friedman": friedman, "multiple_t": multiple_t, "normality": normality, "outliers": outliers,
    "contingency": contingency, "parts": parts_of_whole, "dose_response": dose_response,
    "multiple_regression": multiple_regression, "logistic_regression": logistic_regression, "cox": cox_regression,
    "correlation_matrix": correlation_matrix, "pca": pca, "hierarchical": hierarchical, "kmeans": kmeans,
}

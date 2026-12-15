"""Nested data and simulation (0.11).

Nested tables: each main column is a group (treatment), each of its subcolumns a subgroup (animal, culture,
plate), and the rows the repeated measurements of that subgroup. The nested t test and nested one-way ANOVA fit
a linear mixed model, groups fixed and subgroups random intercepts (REML), so the subgroups, not the single
measurements, are the units compared. With equal numbers of values per subgroup this equals an ordinary t test
or ANOVA on the subgroup means.

Simulation: an XY table made from an equation plus random scatter, and a Monte Carlo analysis that refits a
curve to many data sets simulated from the fitted one (parametric bootstrap), giving percentile intervals.
"""
from __future__ import annotations
import math
import numpy as np
from scipy import optimize
from scipy import stats as st

from .stats import _cols, _fit, _model, _weights, _xy
from .stats_extra import _sig, adjust_p


def _nested_values(table, idx):
    """y, group index, subgroup index (unique over the whole table), subgroup labels."""
    y, grp, sub, labels = [], [], [], []
    for k, i in enumerate(idx):
        col = table.columns[i]
        for s, values in enumerate(col.subcolumns):
            got = [float(v) for r, v in enumerate(values) if isinstance(v, (int, float)) and (i, s, r) not in table.excluded]
            if not got:
                continue
            j = len(labels)
            labels.append(f"{col.title} / {s + 1}")
            y += got
            grp += [k] * len(got)
            sub += [j] * len(got)
    return np.array(y), np.array(grp), np.array(sub), labels


def _reml(y, X, sub, n_sub):
    """Random-intercept mixed model by REML. V = s2 (I + gamma Z Z'), inverted blockwise (Z'Z is diagonal)."""
    N, p = X.shape
    counts = np.bincount(sub, minlength=n_sub).astype(float)
    ZX = np.zeros((n_sub, p))
    np.add.at(ZX, sub, X)
    Zy = np.bincount(sub, weights=y, minlength=n_sub)

    def parts(gamma):
        d = gamma / (1 + gamma * counts)          # V^-1 = I - Z diag(d) Z'
        xtvx = X.T @ X - ZX.T @ (d[:, None] * ZX)
        xtvy = X.T @ y - ZX.T @ (d * Zy)
        beta = np.linalg.solve(xtvx, xtvy)
        r = y - X @ beta
        Zr = np.bincount(sub, weights=r, minlength=n_sub)
        rvr = float(r @ r - (d * Zr) @ Zr)
        s2 = rvr / (N - p)
        logdet_v = float(np.log1p(gamma * counts).sum())
        return xtvx, beta, s2, logdet_v

    def neg(log_gamma):
        xtvx, beta, s2, ld = parts(math.exp(log_gamma))
        if s2 <= 0:
            return 1e300
        return 0.5 * ((N - p) * math.log(s2) + ld + np.linalg.slogdet(xtvx)[1])

    best = optimize.minimize_scalar(neg, bounds=(-20, 12), method="bounded")
    gamma = math.exp(best.x)
    if neg(-20) <= best.fun:
        gamma = 0.0
    xtvx, beta, s2, _ = parts(gamma)
    return beta, s2 * np.linalg.inv(xtvx), s2, gamma


def nested(table, params):
    """Nested t test (two groups) or nested one-way ANOVA (three or more)."""
    idx = _cols(table, params, 2)
    y, grp, sub, labels = _nested_values(table, idx)
    k, S, N = len(idx), len(labels), len(y)
    if len(set(grp.tolist())) < k:
        raise ValueError("every group (main column) needs values")
    if S - k < 1:
        raise ValueError("need more subgroups (subcolumns) than groups: each group needs at least one subgroup, and one group two")
    if N - S < 1:
        raise ValueError("need repeated values within at least one subgroup")
    X = np.zeros((N, k))
    X[:, 0] = 1
    for j in range(1, k):
        X[grp == j, j] = 1
    beta, cov, s2, gamma = _reml(y, X, sub, S)
    df2 = S - k
    full = np.eye(k)
    full[1:, 0] = 1
    means = full @ beta
    cov_means = full @ cov @ full.T
    L = np.zeros((k - 1, k))
    for j in range(1, k):
        L[j - 1, j] = 1
    b = L @ beta
    F = float(b @ np.linalg.solve(L @ cov @ L.T, b) / (k - 1))
    p = float(st.f.sf(F, k - 1, df2))

    # classical nested ANOVA table (sums of squares from the data)
    grand = y.mean()
    sub_mean = np.bincount(sub, weights=y, minlength=S) / np.bincount(sub, minlength=S)
    grp_mean = np.array([y[grp == j].mean() for j in range(k)])
    ss_g = float(sum((grp == j).sum() * (grp_mean[j] - grand) ** 2 for j in range(k)))
    sub_grp = np.array([grp[sub == j][0] for j in range(S)])
    n_sub = np.bincount(sub, minlength=S)
    ss_s = float((n_sub * (sub_mean - grp_mean[sub_grp]) ** 2).sum())
    ss_r = float(((y - sub_mean[sub]) ** 2).sum())
    ms_s, ms_r = ss_s / df2, ss_r / (N - S)
    f_sub = ms_s / ms_r if ms_r > 0 else float("inf")
    p_sub = float(st.f.sf(f_sub, df2, N - S)) if ms_r > 0 else 0.0
    var_sub = gamma * s2
    groups = []
    for j, i in enumerate(idx):
        groups.append({"group": table.columns[i].title, "subgroups": int((sub_grp == j).sum()), "values": int((grp == j).sum()),
                       "mean": float(means[j]), "se": float(math.sqrt(max(cov_means[j, j], 0)))})
    out = {"groups": groups, "n_values": N, "n_subgroups": S,
           "variance_between_subgroups": float(var_sub), "variance_within_subgroups": float(s2),
           "intraclass_correlation": float(var_sub / (var_sub + s2)) if var_sub + s2 > 0 else 0.0,
           "nested_anova_table": [
               {"source": "Between groups", "ss": ss_g, "df": k - 1, "ms": ss_g / (k - 1)},
               {"source": "Between subgroups within groups", "ss": ss_s, "df": df2, "ms": ms_s, "F": f_sub, "p": p_sub},
               {"source": "Within subgroups (residual)", "ss": ss_r, "df": N - S, "ms": ms_r}],
           "subgroup_variation": f"F({df2}, {N - S}) = {f_sub:.3g}, P = {p_sub:.3g}: "
                                 + ("the subgroups differ more than the scatter within them" if p_sub < 0.05 else "no clear variation among subgroups")}
    if k == 2:
        d = float(means[1] - means[0])
        se = float(math.sqrt(cov_means[0, 0] + cov_means[1, 1] - 2 * cov_means[0, 1]))
        t = d / se if se > 0 else float("inf")
        half = st.t.ppf(0.975, df2) * se
        out = {"test": "Nested t test (mixed model, subgroups random)", "t": t, "df": df2, "p": p,
               "significant_0.05": _sig(p), "difference": d, "ci95": [d - half, d + half],
               "difference_of": f"{table.columns[idx[1]].title} - {table.columns[idx[0]].title}", **out}
    else:
        pairs, raw = [], []
        for i in range(k):
            for j in range(i + 1, k):
                d = means[i] - means[j]
                se = math.sqrt(cov_means[i, i] + cov_means[j, j] - 2 * cov_means[i, j])
                raw.append(float(2 * st.t.sf(abs(d / se), df2)) if se > 0 else 0.0)
                pairs.append({"a": table.columns[idx[i]].title, "b": table.columns[idx[j]].title, "mean_difference": float(d)})
        for pair, pa in zip(pairs, adjust_p(raw, "holm_sidak")):
            pair.update({"p": float(pa), "significant_0.05": _sig(pa)})
        out = {"test": "Nested one-way ANOVA (mixed model, subgroups random)", "F": F, "df": [k - 1, df2], "p": p,
               "significant_0.05": _sig(p), **out, "comparisons": pairs, "comparison_method": "Holm-Sidak"}
    return out


def nested_descriptive(table, params):
    """Mean, SD and n of every subgroup, and of every group pooled."""
    idx = _cols(table, params, 1)
    rows = []
    for i in idx:
        col = table.columns[i]
        for s in range(len(col.subcolumns)):
            v = table.values(i, s)
            if v:
                a = np.array(v)
                rows.append({"group": col.title, "subgroup": s + 1, "n": len(a), "mean": float(a.mean()),
                             "sd": float(a.std(ddof=1)) if len(a) > 1 else None})
        a = np.array(table.values(i))
        if len(a):
            rows.append({"group": col.title, "subgroup": "all", "n": len(a), "mean": float(a.mean()),
                         "sd": float(a.std(ddof=1)) if len(a) > 1 else None})
    return {"subgroups": rows}


# ------------------------------------------------------------------ simulation

def _parse_values(text, names):
    got = {}
    for part in str(text or "").replace(";", ",").split(","):
        if "=" in part:
            k, _, v = part.partition("=")
            match = [n for n in names if n.lower() == k.strip().lower()]
            if not match:
                raise ValueError(f"{k.strip()!r} is not a parameter of this equation ({', '.join(names)})")
            got[match[0]] = float(v.strip().replace(",", "."))
    missing = [n for n in names if n not in got]
    if missing:
        raise ValueError("give a value for every parameter, e.g. " + ", ".join(f"{n}=1" for n in names) + f" (missing: {', '.join(missing)})")
    return [got[n] for n in names]


MAX_SIM = 5000


def simulate_xy(params):
    """X values and replicate Y columns from an equation plus Gaussian scatter (constant SD or a % of Y)."""
    model, f, names, _ = _model(params)
    values = _parse_values(params.get("values"), names)
    n = int(params.get("points") or 10)
    reps = int(params.get("replicates") or 3)
    if not (2 <= n <= MAX_SIM and 1 <= reps <= 64):
        raise ValueError(f"choose 2-{MAX_SIM} X values and 1-64 replicates")
    lo, hi = float(params.get("x_start", 0)), float(params.get("x_end", 10))
    x = np.logspace(lo, hi, n) if params.get("spacing") == "log" else np.linspace(lo, hi, n)
    with np.errstate(all="ignore"):
        ideal = np.asarray(f(x, *values), float) * np.ones_like(x)
    if not np.all(np.isfinite(ideal)):
        raise ValueError("the equation gives no value for some X with these parameters")
    sd = float(params.get("sd") or 0)
    rng = np.random.default_rng(None if params.get("seed") in (None, "") else int(params["seed"]))
    scale = np.abs(ideal) * sd / 100 if params.get("scatter") == "percent" else np.full_like(ideal, sd)
    ys = [ideal + rng.normal(0, 1, n) * scale for _ in range(reps)]
    return {"model": model, "x": x.tolist(), "y": [r.tolist() for r in ys], "ideal": ideal.tolist()}


def monte_carlo(table, params):
    """Fit the equation, then refit it to many data sets simulated from the fitted curve with the same X values
    and Gaussian scatter of the fit's residual SD. Reports percentile intervals of every parameter (which need not
    be symmetrical) and how often the fit failed."""
    model, f, names, guess = _model(params)
    ycol = int(params.get("y", 0))
    x, y = _xy(table, ycol)
    sigma = _weights(x, y, params.get("weighting") or "none")
    fit_f, free_names, fixed, popt, pcov, res, ssr = _fit(x, y, f, names, guess, params, sigma)
    dof = len(x) - len(popt)
    if dof < 1:
        raise ValueError("need more points than parameters")
    sd = math.sqrt(ssr / dof)
    n_sim = int(params.get("simulations") or 1000)
    if not 10 <= n_sim <= MAX_SIM:
        raise ValueError(f"choose 10-{MAX_SIM} simulations")
    rng = np.random.default_rng(None if params.get("seed") in (None, "") else int(params["seed"]))
    ideal = fit_f(x, *popt)
    scale = sigma / np.sqrt(np.mean(sigma ** 2)) * sd if sigma is not None else sd   # same relative weights
    draws, failed = [], 0
    p_start = {**params, "initial": None}
    for _ in range(n_sim):
        ys = ideal + rng.normal(0, 1, len(x)) * scale
        try:
            with np.errstate(all="ignore"):
                _, _, _, p_sim, _, _, _ = _fit(x, ys, f, names, lambda *_: _full_start(names, free_names, popt, fixed), p_start, sigma)
            if np.all(np.isfinite(p_sim)):
                draws.append(p_sim)
            else:
                failed += 1
        except (RuntimeError, ValueError, np.linalg.LinAlgError):
            failed += 1
    if len(draws) < 10:
        raise ValueError("almost every simulated fit failed; check the equation and starting values")
    d = np.array(draws)
    rows = []
    for j, name in enumerate(free_names):
        lo, med, hi = np.percentile(d[:, j], [2.5, 50, 97.5])
        rows.append({"name": name, "best_fit": float(popt[j]), "simulated_mean": float(d[:, j].mean()), "simulated_sd": float(d[:, j].std(ddof=1)),
                     "median": float(med), "percentile_95_ci": [float(lo), float(hi)]})
    return {"test": "Monte Carlo simulation of a curve fit (parametric bootstrap)", "model": model, "n": len(x),
            "simulations": n_sim, "failed_fits": failed, "scatter_sd": sd, "parameters": rows,
            **({"constants": ", ".join(f"{k} = {v:g}" for k, v in fixed.items())} if fixed else {}),
            "note": "Percentile intervals from the simulated fits; they can be asymmetrical, unlike the usual +/- t x SE interval."}


def _full_start(names, free_names, popt, fixed):
    """Start every simulated fit at the best-fit values (fixed parameters at their constants)."""
    best = dict(zip(free_names, popt))
    return [best.get(n, fixed.get(n, 1.0)) for n in names]


ANALYSES = {"nested_t": nested, "nested_anova": nested, "nested_descriptive": nested_descriptive, "monte_carlo": monte_carlo}

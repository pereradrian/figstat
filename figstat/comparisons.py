"""Multiple comparisons that use the pooled error of a model (after two-way ANOVA)."""
from __future__ import annotations
import math

import numpy as np
from scipy import stats as st

METHODS = ("tukey", "dunnett", "sidak", "bonferroni", "holm_sidak", "none")


def dunnett_p(t_values, n_treat, n_control, df):
    """Two-sided Dunnett P values (several groups against one control, pooled variance)."""
    lam = np.sqrt(np.asarray(n_treat, float) / (np.asarray(n_treat, float) + n_control))
    z, wz = np.polynomial.hermite_e.hermegauss(120)
    wz = wz / wz.sum()
    u, wu = np.polynomial.legendre.leggauss(80)
    u, wu = (u + 1) / 2, wu / 2
    s = np.sqrt(st.chi2.ppf(u, df) / df)
    root = np.sqrt(1 - lam ** 2)
    out = []
    for t in t_values:
        d = abs(float(t)) * s[:, None, None]
        centre = lam[None, None, :] * z[None, :, None]
        inside = np.prod(st.norm.cdf((centre + d) / root) - st.norm.cdf((centre - d) / root), axis=2)
        out.append(float(min(1.0, max(0.0, 1 - wu @ (inside @ wz)))))
    return out


def family(means, variances_over_mse, sizes, names, mse, df, method, control=0):
    """Comparisons within one family. `variances_over_mse[i]` times mse is the variance of means[i]."""
    from .stats_extra import adjust_p
    k = len(means)
    control = control if 0 <= control < k else 0
    if method == "dunnett":
        pairs = [(i, control) for i in range(k) if i != control]
    else:
        pairs = [(i, j) for i in range(k) for j in range(i + 1, k)]
    diffs = [means[i] - means[j] for i, j in pairs]
    ses = [math.sqrt(mse * (variances_over_mse[i] + variances_over_mse[j])) for i, j in pairs]
    ts = [d / s if s > 0 else math.inf for d, s in zip(diffs, ses)]
    raw = [float(2 * st.t.sf(abs(t), df)) for t in ts]
    if method == "tukey":
        ps = [float(st.studentized_range.sf(abs(t) * math.sqrt(2), k, df)) for t in ts]
    elif method == "dunnett":
        ps = dunnett_p(ts, [sizes[i] for i, _ in pairs], sizes[control], df)
    elif method == "none":
        ps = raw
    else:
        ps = adjust_p(raw, method)
    return [{"a": names[i], "b": names[j], "mean_difference": float(d), "se_difference": float(s), "p": float(p),
             "significant_0.05": bool(p < 0.05)} for (i, j), d, s, p in zip(pairs, diffs, ses, ps)]

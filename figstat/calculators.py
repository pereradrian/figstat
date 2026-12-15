"""Quick calculators that need no project: categorical and continuous summaries, distributions, power and
sample size, randomisation and laboratory chemistry.

Each calculator declares its input fields (the browser builds the form from them) and returns a flat dict.
Field: (name, label, default) is a number; (name, label, default, "text") is free text; a list of pairs is a choice.
"""
from __future__ import annotations
import math
import random
import numpy as np
from scipy import optimize
from scipy import stats as st

from .stats_extra import adjust_p, grubbs

CALCULATORS: dict[str, dict] = {}


def calc(key, group, label, *fields):
    def register(fun):
        CALCULATORS[key] = {"group": group, "label": label, "fields": [_field(f) for f in fields], "run": fun}
        return fun
    return register


def _field(spec):
    name, label, default = spec[:3]
    kind = spec[3] if len(spec) > 3 else "number"
    if isinstance(kind, list):
        return {"name": name, "label": label, "default": default, "type": "select", "options": kind}
    return {"name": name, "label": label, "default": default, "type": kind}


def _numbers(text, minimum=1):
    out = [float(t) for t in str(text).replace(";", " ").replace(",", " ").split()]
    if len(out) < minimum:
        raise ValueError(f"enter at least {minimum} numbers separated by spaces")
    if len(out) > 5000:
        raise ValueError("at most 5000 numbers")
    return np.array(out)


def run(key, inputs):
    c = CALCULATORS[key]
    args = {}
    for f in c["fields"]:
        raw = inputs.get(f["name"], f["default"])
        if f["type"] == "number":
            try:
                args[f["name"]] = float(str(raw).replace(",", "."))
            except ValueError:
                raise ValueError(f"{f['label']}: enter a number") from None
            if not math.isfinite(args[f["name"]]):
                raise ValueError(f"{f['label']}: enter a number")
        else:
            args[f["name"]] = str(raw)[:20000]
    try:
        return c["run"](**args)
    except (ZeroDivisionError, OverflowError, FloatingPointError):
        raise ValueError("these values lead to a division by zero or an impossible number") from None


def _count(*values):
    if any(v < 0 or v != int(v) or v > 1e9 for v in values):
        raise ValueError("counts must be whole numbers of zero or more")
    return [int(v) for v in values]


TWO_BY_TWO = (("a", "Group 1, outcome yes", 12), ("b", "Group 1, outcome no", 5), ("c", "Group 2, outcome yes", 6), ("d", "Group 2, outcome no", 14))


# ------------------------------------------------------------------ categorical
@calc("fisher", "Categorical data", "Fisher's exact and chi-square (2x2)", *TWO_BY_TWO)
def fisher(a, b, c, d):
    m = np.array([_count(a, b), _count(c, d)])
    chi2, p, _, _ = st.chi2_contingency(m, correction=True)
    return {"fisher_exact_p": float(st.fisher_exact(m)[1]), "chi_square_yates": float(chi2), "chi_square_p": float(p),
            "odds_ratio": float(a * d / (b * c))}


@calc("mcnemar", "Categorical data", "McNemar's test (paired yes/no)", ("b", "Pairs yes then no", 15), ("c", "Pairs no then yes", 5))
def mcnemar(b, c):
    b, c = _count(b, c)
    return {"exact_p": float(st.binomtest(b, b + c, 0.5).pvalue), "odds_ratio": b / c}


@calc("sign", "Categorical data", "Sign test", ("plus", "Number of increases", 11), ("minus", "Number of decreases", 3))
def sign(plus, minus):
    plus, minus = _count(plus, minus)
    return {"p": float(st.binomtest(plus, plus + minus, 0.5).pvalue)}


@calc("proportion_ci", "Categorical data", "Confidence interval of a proportion", ("successes", "Successes", 18), ("n", "Total", 50))
def proportion_ci(successes, n):
    k, n = _count(successes, n)
    if not 0 <= k <= n or n == 0:
        raise ValueError("successes must be between 0 and the total")
    exact = st.binomtest(k, n).proportion_ci(0.95, "exact")
    wilson = st.binomtest(k, n).proportion_ci(0.95, "wilson")
    return {"proportion": k / n, "ci95_exact": [float(exact.low), float(exact.high)], "ci95_wilson": [float(wilson.low), float(wilson.high)]}


@calc("nnt", "Categorical data", "Number needed to treat", ("control", "Event rate in controls (%)", 20), ("treated", "Event rate with treatment (%)", 12))
def nnt(control, treated):
    arr = (control - treated) / 100
    return {"absolute_risk_reduction": arr, "relative_risk": treated / control, "number_needed_to_treat": 1 / arr}


@calc("kappa", "Categorical data", "Cohen's kappa (agreement)", ("a", "Both said yes", 20), ("b", "Rater 1 yes, rater 2 no", 5),
      ("c", "Rater 1 no, rater 2 yes", 10), ("d", "Both said no", 15))
def kappa(a, b, c, d):
    a, b, c, d = _count(a, b, c, d)
    n = a + b + c + d
    po = (a + d) / n
    pe = ((a + b) * (a + c) + (c + d) * (b + d)) / n ** 2
    k = (po - pe) / (1 - pe)
    se = math.sqrt(po * (1 - po) / (n * (1 - pe) ** 2))
    return {"kappa": k, "ci95": [k - 1.96 * se, k + 1.96 * se], "observed_agreement": po, "agreement_by_chance": pe}


# ------------------------------------------------------------------ continuous
@calc("describe", "Continuous data", "Descriptive statistics", ("values", "Values", "4.1 3.8 4.5 4.0 4.3 3.9", "text"))
def describe(values):
    v = _numbers(values, 2)
    n, mean, sd = len(v), v.mean(), v.std(ddof=1)
    sem = sd / math.sqrt(n)
    h = st.t.ppf(0.975, n - 1) * sem
    lo, hi = st.chi2.ppf([0.975, 0.025], n - 1)
    return {"n": n, "mean": float(mean), "sd": float(sd), "sem": float(sem), "median": float(np.median(v)),
            "ci95_mean": [float(mean - h), float(mean + h)],
            "ci95_sd": [float(sd * math.sqrt((n - 1) / lo)), float(sd * math.sqrt((n - 1) / hi))]}


@calc("outlier", "Continuous data", "Detect outliers (Grubbs)", ("values", "Values", "4.1 3.8 4.5 4.0 4.3 9.9", "text"), ("alpha", "Alpha", 0.05))
def outlier(values, alpha):
    found = grubbs(_numbers(values, 3), alpha)
    return {"outliers": len(found), "values": ", ".join(f"{x:g}" for x in found) or "none"}


@calc("t_summary", "Continuous data", "t test from mean, SD and n", ("m1", "Mean 1", 10), ("s1", "SD 1", 2), ("n1", "n 1", 12),
      ("m2", "Mean 2", 12), ("s2", "SD 2", 2.5), ("n2", "n 2", 12))
def t_summary(m1, s1, n1, m2, s2, n2):
    welch = st.ttest_ind_from_stats(m1, s1, n1, m2, s2, n2, equal_var=False)
    student = st.ttest_ind_from_stats(m1, s1, n1, m2, s2, n2, equal_var=True)
    v1, v2 = s1 ** 2 / n1, s2 ** 2 / n2
    se = math.sqrt(v1 + v2)
    df = se ** 4 / (v1 ** 2 / (n1 - 1) + v2 ** 2 / (n2 - 1))
    h = st.t.ppf(0.975, df) * se
    return {"difference": m1 - m2, "ci95_difference": [m1 - m2 - h, m1 - m2 + h], "welch_t": float(welch.statistic),
            "welch_p": float(welch.pvalue), "student_t": float(student.statistic), "student_p": float(student.pvalue)}


@calc("ratio_ci", "Continuous data", "Confidence interval of a ratio of means (Fieller)", ("m1", "Mean of numerator", 12), ("se1", "SEM numerator", 0.8),
      ("m2", "Mean of denominator", 10), ("se2", "SEM denominator", 0.6), ("df", "Degrees of freedom", 20))
def ratio_ci(m1, se1, m2, se2, df):
    t = st.t.ppf(0.975, df)
    g = (t * se2 / m2) ** 2
    q = m1 / m2
    if g >= 1:
        raise ValueError("the denominator is not clearly different from zero: no finite interval")
    se = abs(q) * math.sqrt((1 - g) * se1 ** 2 / m1 ** 2 + se2 ** 2 / m2 ** 2)
    return {"ratio": q, "ci95": [(q - t * se) / (1 - g), (q + t * se) / (1 - g)]}


@calc("regression_pairs", "Continuous data", "Linear regression from two lists", ("x", "X values", "1 2 3 4 5", "text"), ("y", "Y values", "2.1 3.9 6.2 7.8 10.1", "text"))
def regression_pairs(x, y):
    x, y = _numbers(x, 3), _numbers(y, 3)
    if len(x) != len(y):
        raise ValueError("X and Y must have the same number of values")
    r = st.linregress(x, y)
    return {"slope": float(r.slope), "intercept": float(r.intercept), "r_squared": float(r.rvalue ** 2), "p": float(r.pvalue)}


# ------------------------------------------------------------------ distributions and P values
STATS = [["z", "z"], ["t", "t"], ["f", "F"], ["chi2", "Chi-square"], ["r", "Pearson r"]]


@calc("p_from_stat", "Distributions and P values", "P value from z, t, F, chi-square or r", ("kind", "Statistic", "t", STATS),
      ("value", "Value", 2.2), ("df1", "df (or n for r)", 20), ("df2", "Second df (F only)", 10))
def p_from_stat(kind, value, df1, df2):
    if kind == "z":
        p = 2 * st.norm.sf(abs(value))
    elif kind == "t":
        p = 2 * st.t.sf(abs(value), df1)
    elif kind == "f":
        p = st.f.sf(value, df1, df2)
    elif kind == "chi2":
        p = st.chi2.sf(value, df1)
    else:
        t = value * math.sqrt((df1 - 2) / (1 - value ** 2))
        p = 2 * st.t.sf(abs(t), df1 - 2)
    return {"p": float(p)}


@calc("critical", "Distributions and P values", "Critical value from a P value", ("kind", "Statistic", "t", STATS[:4]),
      ("p", "P value (two-tailed for z and t)", 0.05), ("df1", "df", 20), ("df2", "Second df (F only)", 10))
def critical(kind, p, df1, df2):
    if not 0 < p < 1:
        raise ValueError("P must be between 0 and 1")
    v = {"z": lambda: st.norm.isf(p / 2), "t": lambda: st.t.isf(p / 2, df1), "f": lambda: st.f.isf(p, df1, df2),
         "chi2": lambda: st.chi2.isf(p, df1)}[kind]()
    return {"critical_value": float(v)}


@calc("binomial", "Distributions and P values", "Binomial distribution", ("n", "Trials", 20), ("prob", "Probability of success", 0.5), ("k", "Successes", 14))
def binomial(n, prob, k):
    n, k = _count(n, k)
    return {"exactly_k": float(st.binom.pmf(k, n, prob)), "at_most_k": float(st.binom.cdf(k, n, prob)), "at_least_k": float(st.binom.sf(k - 1, n, prob))}


@calc("poisson", "Distributions and P values", "Poisson distribution", ("mean", "Expected count", 4), ("k", "Observed count", 7))
def poisson(mean, k):
    k, = _count(k)
    return {"exactly_k": float(st.poisson.pmf(k, mean)), "at_most_k": float(st.poisson.cdf(k, mean)), "at_least_k": float(st.poisson.sf(k - 1, mean))}


@calc("gaussian", "Distributions and P values", "Gaussian distribution", ("mean", "Mean", 100), ("sd", "SD", 15), ("x", "Value", 130))
def gaussian(mean, sd, x):
    z = (x - mean) / sd
    return {"z": z, "fraction_below": float(st.norm.cdf(z)), "fraction_above": float(st.norm.sf(z))}


@calc("correct_p", "Distributions and P values", "Correct a list of P values for multiple comparisons",
      ("values", "P values", "0.001 0.012 0.03 0.2 0.45", "text"),
      ("method", "Method", "fdr", [["bonferroni", "Bonferroni"], ["sidak", "Sidak"], ["holm", "Holm"], ["holm_sidak", "Holm-Sidak"], ["fdr", "False discovery rate (BH)"]]))
def correct_p(values, method):
    p = _numbers(values)
    if ((p < 0) | (p > 1)).any():
        raise ValueError("P values must be between 0 and 1")
    return {"adjusted": [{"p": float(a), "adjusted_p": float(b), "significant_0.05": bool(b < 0.05)} for a, b in zip(p, adjust_p(p, method))]}


@calc("false_positive", "Distributions and P values", "Chance that a 'significant' result is false (Bayes)",
      ("prior", "Prior probability that the effect is real (%)", 10), ("power", "Power of the experiment (%)", 80), ("alpha", "Alpha", 0.05))
def false_positive(prior, power, alpha):
    real = prior / 100 * power / 100
    false = (1 - prior / 100) * alpha
    return {"false_positive_risk_percent": 100 * false / (real + false)}


# ------------------------------------------------------------------ power and sample size
def _power_t(d, n, alpha, groups=2):
    df = groups * (n - 1)
    ncp = d * math.sqrt(n / groups)
    crit = st.t.isf(alpha / 2, df)
    return float(st.nct.sf(crit, df, ncp) + st.nct.cdf(-crit, df, ncp))


def _power_anova(f, n, k, alpha):
    df1, df2 = k - 1, k * (n - 1)
    return float(st.ncf.sf(st.f.isf(alpha, df1, df2), df1, df2, f * f * n * k))


def _power_r(r, n, alpha):
    z = math.atanh(abs(r)) * math.sqrt(n - 3)
    c = st.norm.isf(alpha / 2)
    return float(st.norm.sf(c - z) + st.norm.cdf(-c - z))


def _power_props(p1, p2, n, alpha):
    h = 2 * math.asin(math.sqrt(p1)) - 2 * math.asin(math.sqrt(p2))
    c = st.norm.isf(alpha / 2)
    z = abs(h) * math.sqrt(n / 2)
    return float(st.norm.sf(c - z) + st.norm.cdf(-c - z))


DESIGNS = [["unpaired", "Unpaired t test (effect = difference / SD)"], ["paired", "Paired t test (effect = mean difference / SD)"],
           ["anova", "One-way ANOVA (effect = Cohen's f)"], ["correlation", "Correlation (effect = r)"], ["proportions", "Two proportions (effect = p1, p2 = p1 + effect)"]]


def _power(design, effect, n, alpha, groups, p1):
    if design == "unpaired":
        return _power_t(effect, n, alpha, 2)
    if design == "paired":
        return _power_t(effect, n, alpha, 1)
    if design == "anova":
        return _power_anova(effect, n, int(groups), alpha)
    if design == "correlation":
        return _power_r(effect, n, alpha)
    p2 = p1 + effect
    if not (0 < p1 < 1 and 0 < p2 < 1):
        raise ValueError("both proportions must be between 0 and 1")
    return _power_props(p1, p2, n, alpha)


POWER_FIELDS = (("design", "Design", "unpaired", DESIGNS), ("effect", "Effect size", 0.8), ("alpha", "Alpha", 0.05),
                ("groups", "Groups (ANOVA only)", 3), ("p1", "First proportion (proportions only)", 0.2))


@calc("sample_size", "Power and sample size", "Sample size needed", *POWER_FIELDS, ("power", "Power wanted (%)", 80))
def sample_size(design, effect, alpha, groups, p1, power):
    if effect == 0 or not 0 < power < 100 or not 0 < alpha < 1:
        raise ValueError("use a non-zero effect, alpha between 0 and 1 and power between 0 and 100")
    low = 4 if design == "correlation" else 2
    n = low
    while _power(design, effect, n, alpha, groups, p1) < power / 100:
        n = int(n * 1.5) + 1
        if n > 10_000_000:
            raise ValueError("the effect is too small: more than 10 million would be needed")
    lo, hi = low, n
    while lo < hi:
        mid = (lo + hi) // 2
        if _power(design, effect, mid, alpha, groups, p1) < power / 100:
            lo = mid + 1
        else:
            hi = mid
    per_group = design in ("unpaired", "anova", "proportions")
    return {"n": lo, "meaning": "per group" if per_group else "pairs" if design == "paired" else "points",
            "achieved_power_percent": 100 * _power(design, effect, lo, alpha, groups, p1)}


@calc("power", "Power and sample size", "Power of a planned experiment", *POWER_FIELDS, ("n", "n (per group)", 20))
def power_of(design, effect, alpha, groups, p1, n):
    if n < 4:
        raise ValueError("n must be at least 4")
    return {"power_percent": 100 * _power(design, effect, int(n), alpha, groups, p1)}


@calc("detectable", "Power and sample size", "Smallest detectable effect (t tests)", ("design", "Design", "unpaired", DESIGNS[:2]),
      ("n", "n (per group or pairs)", 8), ("power", "Power wanted (%)", 80), ("alpha", "Alpha", 0.05))
def detectable(design, n, power, alpha):
    d = optimize.brentq(lambda e: _power(design, e, int(n), alpha, 2, 0.2) - power / 100, 1e-6, 50)
    return {"smallest_effect_size": float(d)}


# ------------------------------------------------------------------ random numbers
@calc("assign", "Random numbers", "Assign subjects to groups", ("subjects", "Number of subjects", 24), ("groups", "Number of groups", 3), ("seed", "Seed (same seed, same result)", 1))
def assign(subjects, groups, seed):
    n, k, seed = _count(subjects, groups, seed)
    if not (1 <= k <= n <= 2000):
        raise ValueError("between 1 and 2000 subjects, and no more groups than subjects")
    labels = [i % k + 1 for i in range(n)]
    random.Random(seed).shuffle(labels)
    return {"assignment": [{"subject": i + 1, "group": g} for i, g in enumerate(labels)]}


@calc("simulate", "Random numbers", "Simulate data (Gaussian)", ("n", "How many values", 12), ("mean", "Mean", 100), ("sd", "SD", 15), ("seed", "Seed", 1))
def simulate(n, mean, sd, seed):
    n, seed = _count(n, seed)
    if not 1 <= n <= 2000 or sd < 0:
        raise ValueError("between 1 and 2000 values and an SD of zero or more")
    v = np.random.default_rng(seed).normal(mean, sd, n)
    return {"values": " ".join(f"{x:.4g}" for x in v), "mean": float(v.mean()), "sd": float(v.std(ddof=1)) if n > 1 else 0.0}


# ------------------------------------------------------------------ chemistry and radiochemistry
@calc("solution", "Chemical and radiochemical", "Make a molar solution", ("mw", "Molecular weight (g/mol)", 180.16), ("molar", "Concentration (mM)", 100), ("ml", "Volume (mL)", 50))
def solution(mw, molar, ml):
    return {"grams_to_weigh": mw * molar / 1000 * ml / 1000, "milligrams_to_weigh": mw * molar / 1000 * ml}


@calc("moles", "Chemical and radiochemical", "Convert grams and moles", ("mw", "Molecular weight (g/mol)", 58.44), ("grams", "Mass (g)", 2.5))
def moles(mw, grams):
    return {"moles": grams / mw, "millimoles": 1000 * grams / mw}


@calc("dilution", "Chemical and radiochemical", "Dilute a stock (C1V1 = C2V2)", ("stock", "Stock concentration", 1000), ("final", "Final concentration (same unit)", 10), ("volume", "Final volume (mL)", 10))
def dilution(stock, final, volume):
    if final > stock:
        raise ValueError("the final concentration cannot exceed the stock")
    take = final * volume / stock
    return {"stock_to_take_ml": take, "diluent_ml": volume - take, "dilution_factor": stock / final}


@calc("decay", "Chemical and radiochemical", "Radioactive decay", ("activity", "Initial activity", 100), ("half", "Half-life (days)", 14.3), ("days", "Elapsed days", 30))
def decay(activity, half, days):
    left = 0.5 ** (days / half)
    return {"fraction_remaining": left, "activity_now": activity * left}


@calc("specific", "Chemical and radiochemical", "Concentration of a radioligand from counts", ("cpm", "Counts per minute", 5000), ("efficiency", "Counter efficiency (%)", 45),
      ("sa", "Specific activity (Ci/mmol)", 87), ("ml", "Volume counted (mL)", 0.1))
def specific(cpm, efficiency, sa, ml):
    dpm = cpm / (efficiency / 100)
    mmol = dpm / (sa * 2.22e12)
    return {"dpm": dpm, "femtomoles": mmol * 1e12, "concentration_nM": mmol / ml * 1e9}


def listing():
    return [{"id": k, "group": c["group"], "label": c["label"], "fields": c["fields"]} for k, c in CALCULATORS.items()]

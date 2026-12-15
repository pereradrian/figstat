"""Statistics are checked against independent formulas / textbook values, not just against scipy."""
import math
import numpy as np
import pytest
from scipy import stats as st
from figstat.model import Project
from figstat import stats


def col_table(groups):
    p = Project()
    t = p.add_table("t", "column", columns=[f"G{i}" for i in range(len(groups))])
    for c, vals in enumerate(groups):
        for r, v in enumerate(vals):
            t.set_cell(c, 0, r, v)
    return t


def test_unpaired_welch_matches_hand_formula():
    a, b = [4.1, 3.8, 4.5, 4.0, 4.3, 3.9], [5.2, 5.8, 5.1, 6.0, 5.5, 5.6, 5.9]
    r = stats.ttest(col_table([a, b]), {"columns": [0, 1]})
    va, vb = np.var(a, ddof=1) / len(a), np.var(b, ddof=1) / len(b)
    t = (np.mean(a) - np.mean(b)) / math.sqrt(va + vb)
    df = (va + vb) ** 2 / (va ** 2 / (len(a) - 1) + vb ** 2 / (len(b) - 1))
    assert r["t"] == pytest.approx(t) and r["df"] == pytest.approx(df)
    assert r["p"] == pytest.approx(2 * st.t.sf(abs(t), df))
    lo, hi = r["ci95_difference"]
    assert lo < r["mean_difference"] < hi and "Welch" in r["test"]


def test_student_equal_variance_and_paired():
    a, b = [1, 2, 3, 4, 5.5], [2.1, 2.9, 4.2, 5.1, 6.3]
    t = col_table([a, b])
    s = stats.ttest(t, {"columns": [0, 1], "equal_var": True})
    assert s["df"] == 8 and "Welch" not in s["test"]
    pr = stats.ttest(t, {"columns": [0, 1], "paired": True})
    d = np.array(a) - np.array(b)
    assert pr["t"] == pytest.approx(d.mean() / (d.std(ddof=1) / math.sqrt(5)))
    assert pr["df"] == 4 and pr["pairs"] == 5


def test_ttest_needs_two_values():
    with pytest.raises(ValueError):
        stats.ttest(col_table([[1], [2, 3]]), {"columns": [0, 1]})


def test_anova1_hand_computed_and_tukey():
    g = [[4.1, 3.8, 4.5, 4.0], [5.2, 5.8, 5.1, 6.0], [6.9, 7.4, 6.5, 7.1]]
    r = stats.anova1(col_table(g), {"columns": [0, 1, 2]})
    allv = np.concatenate(g); gm = allv.mean()
    ssb = sum(len(x) * (np.mean(x) - gm) ** 2 for x in g)
    ssw = sum(((np.array(x) - np.mean(x)) ** 2).sum() for x in g)
    F = (ssb / 2) / (ssw / 9)
    assert r["F"] == pytest.approx(F) and r["p"] == pytest.approx(st.f.sf(F, 2, 9))
    assert r["ss_between"] == pytest.approx(ssb) and r["df_within"] == 9
    assert len(r["tukey"]) == 3 and all(x["significant_0.05"] for x in r["tukey"])
    assert r["r_squared"] == pytest.approx(ssb / (ssb + ssw))


def test_anova1_unequal_group_sizes():
    r = stats.anova1(col_table([[1, 2, 3], [2, 3, 4, 5, 6], [7, 8]]), {"columns": [0, 1, 2]})
    assert r["df_between"] == 2 and r["df_within"] == 7


def test_anova2_balanced_matches_closed_form():
    p = Project()
    t = p.add_table("g", "grouped", replicates=3, columns=["Placebo", "Treated"])
    cells = {(0, 0): [10, 11, 9], (0, 1): [12, 13, 12], (1, 0): [10, 9, 11], (1, 1): [18, 19, 20]}
    for (r, c), vals in cells.items():
        for s, v in enumerate(vals):
            t.set_cell(c, s, r, v)
    res = stats.anova2(t, {})
    rows = {x["source"]: x for x in res["table"]}
    # closed form for balanced 2x2 with n=3 per cell
    m = {k: np.mean(v) for k, v in cells.items()}
    gm = np.mean([x for v in cells.values() for x in v])
    n = 3
    ssA = 2 * n * sum((np.mean([m[(r, 0)], m[(r, 1)]]) - gm) ** 2 for r in (0, 1))
    ssB = 2 * n * sum((np.mean([m[(0, c)], m[(1, c)]]) - gm) ** 2 for c in (0, 1))
    ssE = sum(((np.array(v) - np.mean(v)) ** 2).sum() for v in cells.values())
    ssT = sum(((np.array(v) - gm) ** 2).sum() for v in cells.values())
    ssAB = ssT - ssA - ssB - ssE
    assert rows["Row factor"]["ss"] == pytest.approx(ssA)
    assert rows["Column factor"]["ss"] == pytest.approx(ssB)
    assert rows["Interaction"]["ss"] == pytest.approx(ssAB)
    assert rows["Residual"]["ss"] == pytest.approx(ssE) and rows["Residual"]["df"] == 8
    assert rows["Interaction"]["F"] == pytest.approx((ssAB / 1) / (ssE / 8))


def test_anova2_needs_all_cells():
    p = Project(); t = p.add_table("g", "grouped", replicates=2, columns=["A", "B"])
    t.set_cell(0, 0, 0, 1); t.set_cell(0, 0, 1, 2); t.set_cell(1, 0, 0, 3)
    with pytest.raises(ValueError):
        stats.anova2(t, {})


def xy_table(xs, ys, reps=1):
    p = Project(); t = p.add_table("xy", "xy", replicates=reps, columns=["Y"])
    for r, (x, y) in enumerate(zip(xs, ys)):
        t.set_cell(-1, 0, r, x)
        for s, v in enumerate(y if reps > 1 else [y]):
            t.set_cell(0, s, r, v)
    return t


def test_linreg_matches_polyfit():
    x = np.arange(10.0); y = 2.5 * x + 1 + np.array([.1, -.2, .15, 0, -.1, .2, -.15, .05, 0, -.05])
    r = stats.linreg(xy_table(x, y), {"y": 0})
    slope, icpt = np.polyfit(x, y, 1)
    assert r["slope"] == pytest.approx(slope) and r["intercept"] == pytest.approx(icpt)
    assert r["r_squared"] == pytest.approx(np.corrcoef(x, y)[0, 1] ** 2)
    assert r["ci95_slope"][0] < slope < r["ci95_slope"][1]


def test_nonlinear_recovers_parameters_noise_free():
    x = np.array([0.1, 0.3, 1, 3, 10, 30, 100.0])
    y = 5 + (95 - 5) / (1 + (4 / x) ** 1.3)
    r = stats.nonlin(xy_table(x, y), {"model": "four_pl", "y": 0})
    got = {p["name"]: p["value"] for p in r["parameters"]}
    assert got["Bottom"] == pytest.approx(5, rel=1e-4) and got["Top"] == pytest.approx(95, rel=1e-4)
    assert got["EC50"] == pytest.approx(4, rel=1e-4) and got["HillSlope"] == pytest.approx(1.3, rel=1e-4)
    assert r["r_squared"] == pytest.approx(1, abs=1e-9)


def test_nonlinear_decay_and_unknown_model():
    x = np.linspace(0, 10, 12); y = 2 + 8 * np.exp(-0.5 * x)
    r = stats.nonlin(xy_table(x, y), {"model": "one_phase_decay"})
    assert {p["name"]: round(p["value"], 3) for p in r["parameters"]} == {"Y0": 10.0, "Plateau": 2.0, "K": 0.5}
    with pytest.raises(ValueError):
        stats.nonlin(xy_table(x, y), {"model": "nope"})


def test_correlation_pearson_spearman():
    a = [1, 2, 3, 4, 5, 6]; b = [2, 1, 4, 3, 6, 5]
    t = col_table([a, b])
    assert stats.correlation(t, {"columns": [0, 1]})["r"] == pytest.approx(np.corrcoef(a, b)[0, 1])
    assert stats.correlation(t, {"columns": [0, 1], "method": "spearman"})["r"] == pytest.approx(st.spearmanr(a, b).statistic)


# --- Kaplan-Meier / log-rank against the classic Freireich 6-MP leukaemia data (Cox & Oakes; every survival text)
DRUG = [(6, 1), (6, 1), (6, 1), (6, 0), (7, 1), (9, 0), (10, 1), (10, 0), (11, 0), (13, 1), (16, 1), (17, 0), (19, 0), (20, 0), (22, 1), (23, 1), (25, 0), (32, 0), (32, 0), (34, 0), (35, 0)]
PLACEBO = [(t, 1) for t in [1, 1, 2, 2, 3, 4, 4, 5, 5, 8, 8, 8, 8, 11, 11, 12, 12, 15, 17, 22, 23]]


def test_kaplan_meier_textbook_values():
    pts, med = stats.km_curve([t for t, _ in DRUG], [e for _, e in DRUG])
    s = {t: sv for t, sv, _ in pts}
    for t, expected in {6: 0.857, 7: 0.807, 10: 0.753, 13: 0.690, 16: 0.627, 22: 0.538, 23: 0.448}.items():
        assert s[t] == pytest.approx(expected, abs=1e-3), t
    assert med == 23


def test_logrank_textbook_value():
    r = stats.logrank([(np.array([t for t, _ in DRUG], float), np.array([e for _, e in DRUG])),
                       (np.array([t for t, _ in PLACEBO], float), np.array([e for _, e in PLACEBO]))])
    assert r["chi_square"] == pytest.approx(16.79, abs=0.02) and r["df"] == 1 and r["p"] < 1e-4
    assert sum(r["observed"]) == pytest.approx(sum(r["expected"]))


def test_survival_rejects_bad_flags():
    p = Project(); t = p.add_table("s", "survival", columns=["G"])
    t.set_cell(-1, 0, 0, 5); t.set_cell(0, 0, 0, 2)
    with pytest.raises(ValueError):
        stats.survival(t, {})


def test_excluded_values_are_ignored():
    t = col_table([[1, 2, 3, 100], [1, 2, 3, 4]])
    t.excluded.add((0, 0, 3))
    assert stats.describe(t.values(0))["mean"] == 2

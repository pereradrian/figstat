"""Analyses and graphs added from the 2026-12-11 gap review, checked against independent formulas."""
import math
import numpy as np
import pytest
from scipy import stats as st

from figstat import plots, stats
from figstat.model import Graph, Project


def col_table(groups):
    p = Project()
    t = p.add_table("t", "column", columns=[f"G{i}" for i in range(len(groups))])
    for c, vals in enumerate(groups):
        for r, v in enumerate(vals):
            if v is not None:
                t.set_cell(c, 0, r, v)
    return t


def xy_table(xs, columns, reps=1):
    p = Project()
    t = p.add_table("xy", "xy", replicates=reps, columns=[f"Y{i}" for i in range(len(columns))])
    for r, x in enumerate(xs):
        t.set_cell(-1, 0, r, x)
        for c, ys in enumerate(columns):
            vals = ys[r] if reps > 1 else [ys[r]]
            for s, v in enumerate(vals):
                if v is not None:
                    t.set_cell(c, s, r, v)
    return t


def test_one_sample_matches_scipy():
    v = [5.1, 4.8, 5.6, 5.3, 4.9, 5.4]
    r = stats.run("one_sample", col_table([v]), {"value": 5})
    g = r["groups"][0]
    t = (np.mean(v) - 5) / (np.std(v, ddof=1) / math.sqrt(6))
    assert g["t"] == pytest.approx(t) and g["p_t"] == pytest.approx(2 * st.t.sf(abs(t), 5))
    assert g["p_wilcoxon"] == pytest.approx(st.wilcoxon(np.array(v) - 5).pvalue)


def test_welch_and_brown_forsythe_reduce_to_welch_t_for_two_groups():
    a, b = [4.1, 3.8, 4.5, 4.0, 4.3, 3.9], [5.2, 6.8, 5.1, 7.0, 5.5, 5.6, 6.9]
    r = stats.run("welch_anova", col_table([a, b]), {})
    w = st.ttest_ind(a, b, equal_var=False)
    assert r["F"] == pytest.approx(w.statistic ** 2) and r["p"] == pytest.approx(w.pvalue)
    assert r["brown_forsythe_F"] == pytest.approx(w.statistic ** 2) and r["brown_forsythe_p"] == pytest.approx(w.pvalue)
    assert r["comparisons"][0]["p"] == pytest.approx(w.pvalue)


def test_games_howell_three_groups():
    g = [[4.1, 3.8, 4.5, 4.0], [5.2, 6.8, 5.1, 7.0, 5.9], [6.9, 7.4, 6.5, 7.1, 7.3, 7.0]]
    r = stats.run("welch_anova", col_table(g), {})
    assert len(r["comparisons"]) == 3 and r["p"] < 0.01
    first = r["comparisons"][0]
    v = [np.var(x, ddof=1) / len(x) for x in g]
    q = abs(np.mean(g[0]) - np.mean(g[1])) / math.sqrt((v[0] + v[1]) / 2)
    df = (v[0] + v[1]) ** 2 / (v[0] ** 2 / 3 + v[1] ** 2 / 4)
    assert first["p"] == pytest.approx(st.studentized_range.sf(q, 3, df))


def test_mixed_model_equals_rm_anova_with_complete_data():
    rows = [[10, 12, 15], [8, 11, 13], [12, 13, 17], [9, 12, 14], [11, 14, 18]]
    t = col_table([list(c) for c in zip(*rows)])
    mixed, rm = stats.run("mixed_rm", t, {}), stats.run("rm_anova", t, {})
    assert mixed["F"] == pytest.approx(rm["F"], rel=1e-4) and mixed["df_denominator"] == rm["df_error"]
    assert mixed["missing_values"] == 0


def test_mixed_model_with_a_missing_value():
    cols = [[10, 8, 12, 9, 11], [12, 11, None, 12, 14], [15, 13, 17, 14, 18]]
    r = stats.run("mixed_rm", col_table(cols), {})
    assert r["missing_values"] == 1 and r["values_used"] == 14 and r["df_denominator"] == 14 - 5 - 2
    assert r["p"] < 0.001 and len(r["comparisons"]) == 3


def test_frequency_distribution():
    v = [1, 2, 2, 3, 3, 3, 4, 7]
    r = stats.run("frequency", col_table([v]), {"bin_width": 2, "bin_start": 0})
    assert [b["G0"] for b in r["bins"]] == [1, 5, 1, 1] and r["bins"][0]["bin_end"] == 2
    pct = stats.run("frequency", col_table([v]), {"output": "cumulative_percent"})
    assert pct["bins"][-1]["G0"] == pytest.approx(100)


def test_bland_altman():
    a, b = [10, 12, 15, 9, 11, 14], [10.5, 11.6, 15.9, 9.4, 11.2, 14.8]
    r = stats.run("bland_altman", col_table([a, b]), {})
    d = np.array(a) - np.array(b)
    assert r["bias"] == pytest.approx(d.mean()) and r["upper_limit_of_agreement"] == pytest.approx(d.mean() + 1.96 * d.std(ddof=1))


def test_roc_area_is_mann_whitney():
    controls, patients = [1.2, 2.3, 2.9, 3.1, 4.0, 2.2], [2.8, 3.9, 4.4, 5.1, 3.3, 6.0, 4.8]
    r = stats.run("roc", col_table([controls, patients]), {})
    u = st.mannwhitneyu(patients, controls).statistic
    assert r["area"] == pytest.approx(u / (6 * 7))
    assert stats.run("roc", col_table([[1, 2, 3], [4, 5, 6]]), {})["area"] == 1


def test_rout_flags_a_clear_outlier_only():
    rng = np.random.default_rng(0)   # false-positive rate at Q = 1 % is about 1 % of data sets, so a fixed clean sample
    clean = list(rng.normal(10, 1, 20))
    assert stats.run("rout", col_table([clean]), {"q": 1})["groups"][0]["outliers"] == 0
    r = stats.run("rout", col_table([clean + [30.0]]), {"q": 1})["groups"][0]
    assert r["outliers"] == 1 and r["values"] == "30"


def test_area_under_curve_split_and_se():
    r = stats.run("auc", xy_table([0, 1, 2], [[-1, 0, 1]]), {})["groups"][0]
    assert r["total_area"] == pytest.approx(0) and r["positive_area"] == pytest.approx(0.5) and r["negative_area"] == pytest.approx(-0.5)
    rep = stats.run("auc", xy_table([0, 1, 2], [[[1, 3], [2, 4], [1, 1]]], reps=2), {})["groups"][0]
    w, sems = np.array([.5, 1, .5]), np.array([1, 1, 0])
    assert rep["total_area"] == pytest.approx(.5 * 2 + 3 + .5 * 1) and rep["se_area"] == pytest.approx(math.sqrt((w ** 2 * sems ** 2).sum()))


def test_deming_with_equal_errors_is_orthogonal_regression():
    x = np.array([1, 2, 3, 4, 5, 6, 7.0])
    y = np.array([1.3, 1.9, 3.4, 3.8, 5.3, 5.8, 7.4])
    r = stats.run("deming", xy_table(x, [y]), {"error_ratio": 1})
    w, v = np.linalg.eigh(np.cov(x, y))
    major = v[:, np.argmax(w)]
    assert r["slope"] == pytest.approx(major[1] / major[0])
    assert r["intercept"] == pytest.approx(y.mean() - r["slope"] * x.mean())


def test_compare_lines():
    x = np.arange(8.0)
    noise = np.array([.1, -.1, .05, -.05, .08, -.02, 0, -.06])
    r = stats.run("compare_lines", xy_table(x, [2 * x + 1 + noise, 2 * x + 5 - noise]), {})
    assert r["p_slopes"] > 0.05 and r["p_intercepts"] < 0.001 and len(r["fits"]) == 2
    steep = stats.run("compare_lines", xy_table(x, [2 * x + noise, 4 * x - noise]), {})
    assert steep["p_slopes"] < 0.001 and "p_intercepts" not in steep


def test_smoothing():
    x = np.linspace(0, 10, 30)
    r = stats.run("smooth", xy_table(x, [3 * x + 2]), {"frac": 0.4})
    assert np.allclose(r["curve"]["y"], 3 * x + 2)
    s = stats.run("smooth", xy_table(x, [np.sin(x)]), {"method": "spline"})
    assert len(s["curve"]["x"]) == 200


def logistic(x, bottom, top, ec50, h):
    return bottom + (top - bottom) / (1 + (ec50 / x) ** h)


def test_global_fit_shares_parameters():
    x = np.array([0.01, 0.03, 0.1, 0.3, 1, 3, 10, 30.0])
    rng = np.random.default_rng(1)
    a = logistic(x, 5, 100, 0.5, 1.2) + rng.normal(0, 1, 8)
    b = logistic(x, 5, 100, 4.0, 1.2) + rng.normal(0, 1, 8)
    r = stats.run("global_fit", xy_table(x, [a, b]), {"model": "four_pl", "shared": "Bottom, Top, HillSlope"})
    rows = {(p["name"], p["data_set"]): p["value"] for p in r["parameters"]}
    assert rows[("HillSlope", "shared")] == pytest.approx(1.2, rel=0.15)
    assert rows[("EC50", "Y0")] == pytest.approx(0.5, rel=0.2) and rows[("EC50", "Y1")] == pytest.approx(4.0, rel=0.2)
    assert r["df"] == 16 - 5 and r["one_curve_for_all_p"] < 0.001


def test_nonlinear_weighting_bands_and_model_comparison():
    x = np.linspace(0, 5, 15)
    y = 2 + 1.5 * x - 0.4 * x ** 2 + np.array([.05, -.04, .03, 0, -.02, .04, -.05, .01, .02, -.03, .04, -.01, 0, .03, -.02])
    r = stats.run("nonlin", xy_table(x, [y]), {"model": "polynomial2", "compare_model": "polynomial3"})
    c = r["curve"]
    assert all(lo <= m <= hi for lo, m, hi in zip(c["ci_low"], c["y"], c["ci_high"]))
    assert all(lo <= l2 for lo, l2 in zip(c["pi_low"], c["ci_low"]))
    mc = r["model_comparison"]
    ss2, ss3 = (np.polyfit(x, y, d, full=True)[1][0] for d in (2, 3))
    F = (ss2 - ss3) / (ss3 / 11)
    assert mc["F"] == pytest.approx(F, rel=1e-4) and mc["p"] == pytest.approx(st.f.sf(F, 1, 11), rel=1e-3)
    w = stats.run("nonlin", xy_table(x, [y]), {"model": "polynomial2", "weighting": "1/y2"})
    assert "weighted" in w["test"] and "pi_low" not in w["curve"]
    assert len(r["residuals"]["r"]) == 15 and "runs_test" in r


def test_poisson_single_binary_predictor_rate_ratio():
    p = Project()
    t = p.add_table("d", "multivar", columns=["count", "treated"])
    counts, treated = [2, 3, 1, 4, 2, 6, 7, 5, 8, 6], [0] * 5 + [1] * 5
    for r, (c, g) in enumerate(zip(counts, treated)):
        t.set_cell(0, 0, r, c)
        t.set_cell(1, 0, r, g)
    r = stats.run("poisson_regression", t, {"outcome": 0})
    rr = [x for x in r["parameters"] if x["name"] == "treated"][0]["rate_ratio"]
    assert rr == pytest.approx(np.mean(counts[5:]) / np.mean(counts[:5]))


@pytest.mark.parametrize("kind,analysis,table", [
    ("histogram", "frequency", "col"), ("bland_altman", "bland_altman", "col"), ("roc", "roc", "col"),
    ("qq", None, "col"), ("residuals", "nonlin", "xy"), ("scatter", "global_fit", "xy2"), ("scatter", "nonlin", "xy")])
def test_new_graphs_render(kind, analysis, table):
    x = np.array([0.01, 0.03, 0.1, 0.3, 1, 3, 10, 30.0])
    tables = {"col": col_table([[1.2, 2.3, 2.9, 3.1, 4.0], [2.8, 3.9, 4.4, 5.1, 3.3]]),
              "xy": xy_table(x, [logistic(x, 5, 100, 0.5, 1) + np.linspace(-1, 1, 8)]),
              "xy2": xy_table(x, [logistic(x, 5, 100, 0.5, 1), logistic(x, 5, 100, 3, 1) + .5])}
    t = tables[table]
    params = {"model": "four_pl", "shared": "Bottom, Top"} if analysis in ("nonlin", "global_fit") else {}
    result = stats.run(analysis, t, params) if analysis else None
    png = plots.render(Graph("g", kind, t.id, style={"bands": True, "prediction": True}), t, result)
    assert png[:4] == b"\x89PNG"


TRUE = {"log_agonist": [5, 100, -1, 1.2], "log_agonist_3p": [5, 100, -1], "log_inhibitor_3p": [5, 100, -1],
        "biphasic": [0, 100, .4, -2, 1], "one_phase_association": [2, 50, .4], "two_phase_association": [0, 30, 2, 20, .1],
        "two_site_binding": [40, .05, 60, 5], "substrate_inhibition": [100, 2, 20], "linear": [1, 2],
        "boltzmann": [5, 100, -20, 6], "lorentzian": [10, 3, 1], "lognormal": [10, 3, .4], "cumulative_gaussian": [100, 4, 1.5]}
GRID = {"log_agonist": np.linspace(-4, 2, 13), "log_agonist_3p": np.linspace(-4, 2, 13), "log_inhibitor_3p": np.linspace(-4, 2, 13),
        "biphasic": np.linspace(-5, 4, 19), "one_phase_association": np.linspace(0, 15, 12), "two_phase_association": np.linspace(0, 40, 25),
        "two_site_binding": np.geomspace(.001, 100, 16), "substrate_inhibition": np.geomspace(.1, 200, 14), "linear": np.arange(6.0),
        "boltzmann": np.linspace(-70, 30, 15), "lorentzian": np.linspace(-2, 8, 21), "lognormal": np.geomspace(.5, 20, 21),
        "cumulative_gaussian": np.linspace(-2, 10, 15)}


@pytest.mark.parametrize("model", sorted(TRUE))
def test_each_new_equation_recovers_its_parameters(model):
    f = stats.MODELS[model][0]
    x = GRID[model]
    y = f(x, *TRUE[model])
    r = stats.run("nonlin", xy_table(x, [y]), {"model": model})
    assert [p["value"] for p in r["parameters"]] == pytest.approx(TRUE[model], rel=1e-3, abs=1e-6)


def test_limits_keep_parameters_inside():
    x = np.linspace(0, 10, 12)
    y = 50 * (1 - np.exp(-.4 * x)) - 3 + np.linspace(-.5, .5, 12)
    r = stats.run("nonlin", xy_table(x, [y]), {"model": "one_phase_association", "bounds": "Y0>0"})
    assert r["parameters"][0]["value"] >= 0
    with pytest.raises(ValueError):
        stats.run("nonlin", xy_table(x, [y]), {"model": "one_phase_association", "bounds": "Nope>0"})


def test_cmyk_tiff_and_pca_volcano_graphs():
    from io import BytesIO
    from PIL import Image
    t = col_table([[1, 2, 3], [2, 3, 4]])
    tif = plots.render(Graph("g", "bar", t.id, style={"cmyk": True}), t, None, "tiff", 100)
    assert Image.open(BytesIO(tif)).mode == "CMYK"
    from figstat import demo, pzfx
    kinds = set()
    for raw in demo.originals().values():
        p = pzfx.loads(raw)
        for g in p.graphs.values():
            kinds.add(g.kind)
    assert {"biplot", "scree", "volcano"} <= kinds


def test_n_way_anova_matches_two_way_anova():
    cells = {(0, 0): [10, 11, 9], (0, 1): [12, 13, 12], (1, 0): [10, 9, 11], (1, 1): [18, 19, 21.5]}
    p = Project()
    g = p.add_table("g", "grouped", replicates=3, columns=["A", "B"])
    m = p.add_table("m", "multivar", columns=["y", "time", "drug"])
    r_ = 0
    for (r, c), values in cells.items():
        for s, v in enumerate(values):
            g.set_cell(c, s, r, v)
            m.set_cell(0, 0, r_, v)
            m.set_cell(1, 0, r_, f"t{r}")
            m.set_cell(2, 0, r_, f"d{c}")
            r_ += 1
    two = stats.run("anova2", g, {})["table"]
    n = stats.run("anova_n", m, {"outcome": 0, "factors": [1, 2]})["table"]
    assert [x["F"] for x in n[:3]] == pytest.approx([two[0]["F"], two[1]["F"], two[2]["F"]])


def test_three_way_anova_table():
    rng = np.random.default_rng(4)
    p = Project()
    m = p.add_table("m", "multivar", columns=["y", "a", "b", "c"])
    r = 0
    for a in range(2):
        for b in range(3):
            for c in range(2):
                for _ in range(3):
                    m.set_cell(0, 0, r, float(5 + 2 * a + b * c + rng.normal(0, .5)))
                    m.set_cell(1, 0, r, f"a{a}"); m.set_cell(2, 0, r, f"b{b}"); m.set_cell(3, 0, r, f"c{c}")
                    r += 1
    res = stats.run("anova_n", m, {"outcome": 0, "factors": [1, 2, 3]})
    sources = [x["source"] for x in res["table"]]
    assert len(sources) == 8 and sources[-2] == "a x b x c" and res["table"][-1]["df"] == 36 - 12
    ss = {x["source"]: x["ss"] for x in res["table"]}
    y = np.array([m.columns[0].subcolumns[0][i] for i in range(36)]).reshape(2, 3, 2, 3)   # a, b, c, replicate
    grand, cell_bc = y.mean(), y.mean(axis=(0, 3))
    mb, mc = y.mean(axis=(0, 2, 3)), y.mean(axis=(0, 1, 3))
    ss_bc = 2 * 3 * ((cell_bc - mb[:, None] - mc[None, :] + grand) ** 2).sum()   # balanced design: textbook formula
    ss_a = 18 * ((y.mean(axis=(1, 2, 3)) - grand) ** 2).sum()
    assert ss["b x c"] == pytest.approx(ss_bc) and ss["a"] == pytest.approx(ss_a)


def test_powerpoint_export():
    import zipfile
    from io import BytesIO
    from xml.dom import minidom
    from figstat import pptx
    t = col_table([[1, 2, 3], [2, 3, 4]])
    png = plots.render(Graph("g", "bar", t.id), t, None)
    data = pptx.slides([("First <graph>", png), ("Second", png)])
    z = zipfile.ZipFile(BytesIO(data))
    for name in z.namelist():
        if name.endswith((".xml", ".rels")):
            minidom.parseString(z.read(name))
    assert "ppt/slides/slide2.xml" in z.namelist() and b"First &lt;graph&gt;" in z.read("ppt/slides/slide1.xml")


def test_studentized_maximum_modulus_reference_values():
    from figstat.stats_more import smm_cdf, smm_ppf
    # one comparison: |t| with df degrees of freedom
    assert smm_cdf(2.0, 1, 10) == pytest.approx(1 - 2 * st.t.sf(2.0, 10), abs=1e-6)
    # infinite df: max of m independent |Z|
    assert smm_ppf(0.95, 3, 1e9) == pytest.approx(st.norm.ppf(0.5 + 0.5 * 0.95 ** (1 / 3)), abs=1e-4)
    # finite df: against a simulation, and below the Sidak critical value (which ignores the shared S)
    rng = np.random.default_rng(0)
    z = np.abs(rng.standard_normal((400000, 3))).max(axis=1) / np.sqrt(rng.chisquare(20, 400000) / 20)
    c = smm_ppf(0.95, 3, 20)
    assert np.mean(z <= c) == pytest.approx(0.95, abs=0.002)
    assert c < st.t.ppf(1 - (1 - 0.95 ** (1 / 3)) / 2, 20)


def test_dunnett_t3_is_more_conservative_than_uncorrected():
    g = [[4.1, 3.8, 4.5, 4.0], [5.2, 6.8, 5.1, 7.0, 5.9], [6.9, 7.4, 6.5, 7.1, 7.3, 7.0]]
    r = stats.run("welch_anova", col_table(g), {"posthoc": "dunnett_t3"})
    assert r["post_test"] == "Dunnett T3"
    raw = st.ttest_ind(g[0], g[1], equal_var=False).pvalue
    assert raw < r["comparisons"][0]["p"] <= 1 - (1 - raw) ** 3 + 1e-9


def test_robust_fit_resists_an_outlier_and_segmental_line():
    x = np.arange(12.0)
    y = 2 * x + 1
    y[6] += 40
    ls = stats.run("nonlin", xy_table(x, [y]), {"model": "linear"})
    rb = stats.run("nonlin", xy_table(x, [y]), {"model": "linear", "fit_method": "robust"})
    assert abs(rb["parameters"][1]["value"] - 2) < abs(ls["parameters"][1]["value"] - 2) and "Robust" in rb["test"]
    xs = np.linspace(0, 10, 21)
    seg = stats.MODELS["segmental_linear"][0](xs, 1, 2, -1, 6)
    r = stats.run("nonlin", xy_table(xs, [seg + np.tile([.02, -.02], 11)[:21]]), {"model": "segmental_linear"})
    assert r["parameters"][3]["value"] == pytest.approx(6, abs=0.1)

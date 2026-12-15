"""0.11: nested tables, simulation and Monte Carlo, larger equation library, sorting rows, dates as X."""
import io
import math
import zipfile

import numpy as np
import pytest
from scipy import stats as st

from figstat import catalog, pzfx, stats, transforms
from figstat.model import Project
from figstat.stats_nested import monte_carlo, simulate_xy
from test_features_and_demo import server, visitor  # noqa: F401  (fixture)


def nested_table(groups):
    """groups[c][s] = list of values of subgroup s in group c."""
    p = Project()
    t = p.add_table("n", "nested", replicates=max(len(g) for g in groups), columns=[f"G{i}" for i in range(len(groups))])
    for c, subs in enumerate(groups):
        for s, vals in enumerate(subs):
            for r, v in enumerate(vals):
                t.set_cell(c, s, r, v)
    return t


def make_groups(rng, k, n_sub, n_rep, shifts, sd_sub=3.0, sd=2.0):
    return [[(rng.normal(10 + shifts[c], sd_sub) + rng.normal(0, sd, n_rep)).round(3).tolist() for _ in range(n_sub)] for c in range(k)]


def test_nested_t_balanced_equals_t_test_on_subgroup_means():
    rng = np.random.default_rng(1)
    g = make_groups(rng, 2, 5, 4, [0, 4])
    r = stats.run("nested_t", nested_table(g), {})
    means = [[np.mean(s) for s in grp] for grp in g]
    ref = st.ttest_ind(means[1], means[0])
    assert r["df"] == 8
    assert r["t"] == pytest.approx(ref.statistic, rel=1e-4) and r["p"] == pytest.approx(ref.pvalue, rel=1e-3)
    assert r["difference"] == pytest.approx(np.mean(means[1]) - np.mean(means[0]), rel=1e-9)


def test_nested_anova_balanced_equals_anova_on_subgroup_means_and_table_sums():
    rng = np.random.default_rng(2)
    g = make_groups(rng, 3, 4, 3, [0, 2, 6])
    r = stats.run("nested_anova", nested_table(g), {})
    means = [[np.mean(s) for s in grp] for grp in g]
    ref = st.f_oneway(*means)
    assert r["df"] == [2, 9]
    assert r["F"] == pytest.approx(ref.statistic, rel=1e-4) and r["p"] == pytest.approx(ref.pvalue, rel=1e-3)
    y = np.concatenate([np.concatenate(grp) for grp in g])
    total = float(((y - y.mean()) ** 2).sum())
    assert sum(row["ss"] for row in r["nested_anova_table"]) == pytest.approx(total, rel=1e-9)
    assert len(r["comparisons"]) == 3


def test_nested_with_no_subgroup_variation_has_icc_near_zero_and_unbalanced_works():
    rng = np.random.default_rng(3)
    g = [[rng.normal(10, 1, 5).tolist() for _ in range(4)], [rng.normal(10, 1, n).tolist() for n in (3, 6, 2)]]
    r = stats.run("nested_t", nested_table(g), {})
    assert r["n_subgroups"] == 7 and r["df"] == 5
    assert r["intraclass_correlation"] < 0.3
    assert 0 <= r["p"] <= 1


def test_nested_needs_subgroups_and_repeats():
    with pytest.raises(ValueError):
        stats.run("nested_t", nested_table([[[1.0, 2.0]], [[3.0, 4.0]]]), {})   # one subgroup per group: no df


def test_nested_pzfx_round_trip_keeps_kind():
    t = nested_table([[[1, 2], [3, 4]], [[5, 6], [7, 8]]])
    p = Project()
    p.tables[t.id] = t
    back = pzfx.loads(pzfx.dumps(p))
    t2 = next(iter(back.tables.values()))
    assert t2.kind == "nested" and t2.values(1, 1) == [7.0, 8.0]


def test_every_model_has_a_name_and_new_equations_recover_parameters():
    assert set(stats.MODELS) <= set(catalog.MODEL_NAMES) and len(stats.MODELS) >= 49
    cases = {
        "log_agonist_normalized": (np.linspace(-9, -3, 13), [-6.0, 1.2]),
        "exp_decay": (np.linspace(0, 10, 15), [50.0, 0.4]),
        "plateau_decay": (np.linspace(0, 10, 25), [3.0, 80.0, 10.0, 0.7]),
        "logarithmic": (np.linspace(1, 50, 15), [2.0, 3.0]),
        "line_origin": (np.linspace(0, 10, 8), [2.5]),
        "weibull_cdf": (np.linspace(0.1, 10, 20), [100.0, 4.0, 2.0]),
        "two_site_competition": (np.linspace(-11, -3, 25), [0.0, 100.0, 0.4, -8.5, -5.5]),
        "exp_plateau_growth": (np.linspace(0, 10, 15), [90.0, 5.0, 0.5]),
    }
    for model, (x, true) in cases.items():
        f, names, _ = stats.MODELS[model]
        y = f(x, *true) + np.random.default_rng(0).normal(0, 1e-3 * (1 + np.ptp(f(x, *true))), len(x))
        p = Project()
        t = p.add_table("xy", "xy", columns=["Y"])
        for r, (xv, yv) in enumerate(zip(x, y)):
            t.set_cell(-1, 0, r, float(xv))
            t.set_cell(0, 0, r, float(yv))
        r = stats.run("nonlin", t, {"model": model})
        got = [q["value"] for q in r["parameters"]]
        assert got == pytest.approx(true, rel=2e-2, abs=0.1), model


def test_simulated_table_refits_to_the_values_used():
    sim = simulate_xy({"model": "log_agonist", "values": "Bottom=0, Top=100, LogEC50=-6, HillSlope=1",
                       "x_start": -9, "x_end": -3, "points": 25, "replicates": 3, "sd": 2, "seed": 7})
    p = Project()
    t = p.add_table("sim", "xy", replicates=3, columns=["Y"])
    for r, x in enumerate(sim["x"]):
        t.set_cell(-1, 0, r, x)
        for s in range(3):
            t.set_cell(0, s, r, sim["y"][s][r])
    fit = stats.run("nonlin", t, {"model": "log_agonist"})
    logec50 = next(q for q in fit["parameters"] if q["name"] == "LogEC50")
    assert logec50["ci95"][0] < -6 < logec50["ci95"][1]
    assert simulate_xy({"model": "linear", "values": "Intercept=1, Slope=2", "points": 4, "replicates": 1, "sd": 0})["y"][0] == pytest.approx([1, 1 + 2 * 10 / 3, 1 + 4 * 10 / 3, 21])
    with pytest.raises(ValueError):
        simulate_xy({"model": "linear", "values": "Intercept=1"})


def test_monte_carlo_intervals_cover_like_the_asymptotic_ones_for_a_straight_line():
    rng = np.random.default_rng(4)
    x = np.linspace(0, 10, 12)
    p = Project()
    t = p.add_table("xy", "xy", columns=["Y"])
    for r, xv in enumerate(x):
        t.set_cell(-1, 0, r, float(xv))
        t.set_cell(0, 0, r, float(1 + 2 * xv + rng.normal(0, 1)))
    mc = monte_carlo(t, {"model": "linear", "simulations": 2000, "seed": 1})
    fit = stats.run("nonlin", t, {"model": "linear"})
    for a, b in zip(mc["parameters"], fit["parameters"]):
        assert a["simulated_sd"] == pytest.approx(b["se"], rel=0.1)
        assert a["best_fit"] == pytest.approx(b["value"])
    assert mc["failed_fits"] == 0


def test_sort_rows_moves_titles_and_excluded_marks():
    p = Project()
    t = p.add_table("g", "grouped", columns=["A", "B"])
    for r, (a, b, title) in enumerate([(3, 30, "c"), (1, 10, "a"), (None, 99, "z"), (2, 20, "b")]):
        if a is not None:
            t.set_cell(0, 0, r, a)
        t.set_cell(1, 0, r, b)
        t.set_row_title(r, title)
    t.excluded.add((1, 0, 0))          # 30 in row "c"
    t.sort_rows(0)
    assert t.row_titles == ["a", "b", "c", "z"]
    assert t.columns[1].subcolumns[0] == [10, 20, 30, 99]
    assert t.excluded == {(1, 0, 2)}
    t.sort_rows(-2, descending=True)
    assert t.row_titles == ["z", "c", "b", "a"]


def test_dates_in_x_become_elapsed_time():
    p = Project()
    t = p.add_table("d", "xy", columns=["Y"])
    for r, (d, y) in enumerate([("2026-12-01 08:00", 1), ("2026-12-01 20:00", 2), ("03/12/2026", 3)]):
        t.set_cell(-1, 0, r, d)
        t.set_cell(0, 0, r, y)
    new = p.add_table("e", "xy", columns=["Y"])
    transforms.rebuild(new, t, {"op": "x_elapsed_hours"})
    assert new.x.subcolumns[0] == pytest.approx([0, 12, 40])
    assert transforms.elapsed(["23:50", "00:10"], 60) == pytest.approx([0, 20])
    with pytest.raises(ValueError):
        transforms.rebuild(new, p.add_table("n", "xy", columns=["Y"]), {"op": "x_elapsed_days"})


def test_simulate_and_sort_over_http(server):  # noqa: F811
    port, _ = server
    c = visitor(port)
    pid = "Demo-experiment"
    status, body = c.req("POST", f"/api/projects/{pid}/simulate", {"model": "michaelis_menten", "values": "Vmax=100, Km=2",
                                                                   "x_start": 0, "x_end": 20, "points": 8, "replicates": 2, "sd": 3, "seed": 1})
    assert status == 200, body
    tid = body["id"]
    t = c.req("GET", f"/api/projects/{pid}/tables/{tid}")[1]
    assert t["kind"] == "xy" and t["rows"] == 8 and t["colinfo"][0]["subcolumns"] == 2
    assert c.req("POST", f"/api/projects/{pid}/tables/{tid}/sort", {"col": -1, "descending": True})[0] == 200
    t = c.req("GET", f"/api/projects/{pid}/tables/{tid}")[1]
    assert t["rows_data"][0]["x"][0] == 20
    assert c.req("POST", f"/api/projects/{pid}/simulate", {"model": "linear", "values": "Slope=1"})[0] == 400

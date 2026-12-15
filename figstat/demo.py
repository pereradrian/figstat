"""The demo projects: synthetic example data. `originals()` freezes them as bytes for the demo space."""
from __future__ import annotations
import numpy as np

from . import pzfx
from .model import Project



def _fill(table, columns):
    for c, values in enumerate(columns):
        for r, v in enumerate(values):
            table.set_cell(c, 0, r, v)


def build() -> Project:
    """One table of each classic type, with analyses and graphs already linked."""
    p = Project("Demo experiment")
    t = p.add_table("Treatment response", "column", columns=["Control", "Drug A", "Drug B"])
    _fill(t, [[4.1, 3.8, 4.5, 4.0, 4.3, 3.9], [5.2, 5.8, 5.1, 6.0, 5.5, 5.6], [6.9, 7.4, 6.5, 7.1, 7.8, 6.7]])
    anova = p.add_analysis(t.id, "anova1", {"columns": [0, 1, 2], "posthoc": "tukey"}, "One-way ANOVA")
    p.add_analysis(t.id, "ttest", {"columns": [0, 1]}, "Control vs Drug A")
    p.add_graph("bar", t.id, anova.id, {"error": "sem", "ylabel": "Response", "title": "Treatment response"}, "Response bars")
    p.add_graph("box", t.id, anova.id, {"ylabel": "Response"}, "Response boxes")

    xy = p.add_table("Dose response", "xy", replicates=3, columns=["Response"])
    reps = [[2, 3, 1], [5, 4, 6], [14, 16, 15], [38, 41, 36], [66, 70, 64], [88, 85, 90], [95, 97, 94]]
    for r, (dose, values) in enumerate(zip([0.1, 0.3, 1, 3, 10, 30, 100], reps)):
        xy.set_cell(-1, 0, r, dose)
        for s, v in enumerate(values):
            xy.set_cell(0, s, r, v)
    fit = p.add_analysis(xy.id, "nonlin", {"model": "four_pl", "y": 0}, "4PL fit")
    p.add_graph("scatter", xy.id, fit.id, {"xlabel": "Dose (uM)", "ylabel": "Response (%)", "error": "sd"}, "Dose-response + fit")

    g = p.add_table("Two-factor", "grouped", replicates=3, columns=["Placebo", "Treated"])
    for r, name in enumerate(["Day 1", "Day 7"]):
        g.set_row_title(r, name)
    for (r, c), values in {(0, 0): [10, 11, 9], (0, 1): [12, 13, 12], (1, 0): [10, 9, 11], (1, 1): [18, 19, 20]}.items():
        for s, v in enumerate(values):
            g.set_cell(c, s, r, v)
    p.add_analysis(g.id, "anova2", {"row_name": "Time", "col_name": "Treatment"}, "Two-way ANOVA")
    p.add_graph("grouped", g.id, None, {"error": "sd", "ylabel": "Signal"}, "Grouped bars")

    sv = p.add_table("Survival", "survival", columns=["Vehicle", "Treated"])
    vehicle = [(5, 1), (8, 1), (12, 1), (15, 0), (20, 1), (22, 1), (30, 0)]
    treated = [(10, 1), (18, 1), (25, 0), (30, 1), (35, 0), (40, 0), (45, 0)]
    for r, ((a, ea), (b, eb)) in enumerate(zip(vehicle, treated)):
        # one shared time column in a Prism survival table: the two groups are stacked
        sv.set_cell(-1, 0, r, a)
        sv.set_cell(0, 0, r, ea)
        sv.set_cell(-1, 0, r + 7, b)
        sv.set_cell(1, 0, r + 7, eb)
    km = p.add_analysis(sv.id, "survival", {}, "Kaplan-Meier")
    p.add_graph("survival", sv.id, km.id, {"xlabel": "Days"}, "Survival curves")
    return p


def comparisons() -> Project:
    p = Project("Comparing groups")
    rng = np.random.default_rng(11)
    t = p.add_table("Cytokine level (synthetic)", "column", columns=["Vehicle", "Low dose", "High dose", "Antagonist"])
    _fill(t, [np.round(rng.normal(m, 4, 14), 1).tolist() for m in (20, 24, 33, 21)])
    p.add_analysis(t.id, "normality", {}, "Normality")
    p.add_analysis(t.id, "variances", {}, "Equal variances")
    dunnett = p.add_analysis(t.id, "anova1", {"posthoc": "dunnett", "control": 0}, "ANOVA with Dunnett")
    kw = p.add_analysis(t.id, "kruskal", {}, "Kruskal-Wallis")
    p.add_analysis(t.id, "mannwhitney", {"columns": [0, 2]}, "Mann-Whitney vehicle vs high")
    p.add_graph("violin", t.id, dunnett.id, {"ylabel": "pg/mL"}, "Violin with stars")
    p.add_graph("dots", t.id, kw.id, {"ylabel": "pg/mL", "palette": "colorblind"}, "Dot plot")
    p.add_graph("estimation", t.id, None, {"ylabel": "pg/mL"}, "Estimation plot")
    p.add_analysis(t.id, "welch_anova", {}, "Welch ANOVA (unequal variances)")
    p.add_analysis(t.id, "rout", {"q": 1}, "ROUT outliers")
    p.add_analysis(t.id, "one_sample", {"columns": [0], "value": 20}, "Vehicle against 20 pg/mL")
    freq = p.add_analysis(t.id, "frequency", {"columns": [0, 2], "bin_width": 4}, "Frequency distribution")
    p.add_graph("histogram", t.id, freq.id, {"xlabel": "pg/mL"}, "Histogram")
    p.add_graph("qq", t.id, None, {"columns": [0, 2]}, "Normal QQ plot")

    methods = p.add_table("Two assays on the same samples (synthetic)", "column", columns=["Assay A", "Assay B"])
    truth = rng.uniform(10, 60, 20)
    _fill(methods, [np.round(truth + rng.normal(0, 1.5, 20), 1).tolist(), np.round(truth * 1.03 + rng.normal(0.8, 1.5, 20), 1).tolist()])
    ba = p.add_analysis(methods.id, "bland_altman", {}, "Bland-Altman")
    p.add_graph("bland_altman", methods.id, ba.id, {}, "Agreement")

    marker = p.add_table("Diagnostic marker (synthetic)", "column", columns=["Healthy", "Disease"])
    _fill(marker, [np.round(rng.normal(3, 1, 30), 2).tolist(), np.round(rng.normal(4.6, 1.2, 25), 2).tolist()])
    roc = p.add_analysis(marker.id, "roc", {}, "ROC curve")
    p.add_graph("roc", marker.id, roc.id, {}, "ROC curve")

    paired = p.add_table("Before and after (synthetic)", "column", columns=["Before", "After", "Follow-up"])
    before = rng.normal(100, 10, 12)
    _fill(paired, [np.round(x, 1).tolist() for x in (before, before + rng.normal(8, 4, 12), before + rng.normal(5, 4, 12))])
    rm = p.add_analysis(paired.id, "rm_anova", {}, "Repeated-measures ANOVA")
    p.add_analysis(paired.id, "friedman", {}, "Friedman")
    p.add_analysis(paired.id, "mixed_rm", {}, "Mixed-effects model")
    p.add_graph("before_after", paired.id, rm.id, {"ylabel": "Score"}, "Paired lines")

    nest = p.add_table("Neurons per mouse (synthetic, nested)", "nested", replicates=4, columns=["Wild type", "Knock-out"])
    for c, shift in enumerate((0.0, 6.0)):
        for m in range(4):
            mouse = rng.normal(50 + shift, 4)
            for r in range(6):
                nest.set_cell(c, m, r, round(float(mouse + rng.normal(0, 5)), 1))
    nt = p.add_analysis(nest.id, "nested_t", {}, "Nested t test")
    p.add_analysis(nest.id, "nested_descriptive", {}, "Per mouse")
    p.add_graph("nested_dots", nest.id, nt.id, {"ylabel": "Soma area (um2)"}, "Mice side by side")
    return p


def pharmacology() -> Project:
    p = Project("Dose response and kinetics")
    t = p.add_table("Inhibitors (synthetic)", "xy", replicates=3, columns=["Compound A", "Compound B"])
    t.x.title = "Concentration (nM)"
    rng = np.random.default_rng(5)
    for r, dose in enumerate([0.1, 0.3, 1, 3, 10, 30, 100, 300, 1000]):
        t.set_cell(-1, 0, r, dose)
        for c, ic50 in enumerate((8.0, 60.0)):
            for s in range(3):
                t.set_cell(c, s, r, round(float(100 / (1 + (dose / ic50) ** 1.1) + rng.normal(0, 3)), 1))
    dr = p.add_analysis(t.id, "dose_response", {}, "IC50")
    p.add_graph("scatter", t.id, dr.id, {"log_x": True, "xlabel": "Concentration (nM)", "ylabel": "Activity (%)", "annotation": "$IC_{50}$ by 4PL"}, "Inhibition curves")
    glob = p.add_analysis(t.id, "global_fit", {"model": "four_pl", "shared": "Bottom, Top, HillSlope"}, "Global fit, shared slope")
    p.add_graph("scatter", t.id, glob.id, {"log_x": True, "xlabel": "Concentration (nM)", "ylabel": "Activity (%)"}, "Global fit")

    std = p.add_table("Standard curve (synthetic)", "xy", columns=["Absorbance"])
    for r, (x, y) in enumerate([(0, 0.05), (25, 0.21), (50, 0.39), (100, 0.74), (200, 1.46), (400, 2.89)]):
        std.set_cell(-1, 0, r, x)
        std.set_cell(0, 0, r, y)
    line = p.add_analysis(std.id, "linreg", {}, "Linear fit")
    p.add_analysis(std.id, "nonlin", {"model": "custom", "equation": "B + M*X", "unknowns": "0.5 1.2"}, "Read unknowns")
    p.add_graph("scatter", std.id, line.id, {"bands": True, "xlabel": "Protein (ug/mL)", "ylabel": "A562"}, "Standard curve")

    mm = p.add_table("Enzyme kinetics (synthetic)", "xy", replicates=2, columns=["Wild type"])
    for r, s in enumerate([0.5, 1, 2, 4, 8, 16, 32]):
        mm.set_cell(-1, 0, r, s)
        for k in range(2):
            mm.set_cell(0, k, r, round(float(120 * s / (4 + s) + rng.normal(0, 3)), 1))
    fit = p.add_analysis(mm.id, "nonlin", {"model": "michaelis_menten", "compare_model": "allosteric_sigmoidal"}, "Michaelis-Menten")
    p.add_graph("scatter", mm.id, fit.id, {"xlabel": "[S] (mM)", "ylabel": "v (nmol/min)", "bands": True}, "Kinetics")
    p.add_graph("residuals", mm.id, fit.id, {"xlabel": "[S] (mM)"}, "Residuals")
    p.add_analysis(mm.id, "auc", {}, "Area under the curve")
    p.add_analysis(mm.id, "monte_carlo", {"model": "michaelis_menten", "simulations": 200, "seed": 1}, "Monte Carlo intervals")
    return p


def counts() -> Project:
    p = Project("Counts and proportions")
    c = p.add_table("Response by treatment (synthetic)", "contingency", columns=["Improved", "Not improved"])
    for r, (name, a, b) in enumerate([("Treated", 38, 12), ("Placebo", 22, 28)]):
        c.set_row_title(r, name)
        c.set_cell(0, 0, r, a)
        c.set_cell(1, 0, r, b)
    chi = p.add_analysis(c.id, "contingency", {}, "Chi-square and Fisher")
    p.add_graph("stacked_contingency", c.id, chi.id, {}, "Response bars")

    parts = p.add_table("Cell cycle (synthetic)", "parts", columns=["Cells"])
    for r, (name, v) in enumerate([("G1", 540), ("S", 230), ("G2/M", 190), ("Sub-G1", 40)]):
        parts.set_row_title(r, name)
        parts.set_cell(0, 0, r, v)
    p.add_analysis(parts.id, "parts", {}, "Fraction of total")
    p.add_graph("pie", parts.id, None, {"donut": True}, "Phases")
    return p


def cohort() -> Project:
    p = Project("Patient cohort")
    rng = np.random.default_rng(3)
    names = ["Age", "BMI", "Marker", "Treatment", "Months", "Event", "Responder"]
    t = p.add_table("Cohort (synthetic)", "multivar", columns=names)
    for r in range(60):
        age = round(float(rng.normal(58, 9)))
        bmi = round(float(rng.normal(27, 3.5)), 1)
        treated = int(rng.integers(0, 2))
        marker = round(float(rng.normal(12, 3) + 0.08 * (age - 58) + 1.5 * treated), 2)
        months = round(float(rng.exponential(18 + 14 * treated) + 1), 1)
        event = int(months < 36 and rng.random() < 0.8)
        responder = int(rng.random() < 1 / (1 + np.exp(-(0.35 * (marker - 12.5) + 1.1 * treated - 0.6))))
        for c, v in enumerate([age, bmi, marker, "Drug" if treated else "Placebo", min(months, 36.0), event, responder]):
            t.set_cell(c, 0, r, v)
    p.add_analysis(t.id, "multiple_regression", {"outcome": 2, "predictors": [0, 1, 3]}, "Marker model")
    logit = p.add_analysis(t.id, "logistic_regression", {"outcome": 6, "predictors": [2, 3, 0]}, "Who responds")
    cox = p.add_analysis(t.id, "cox", {"time": 4, "event": 5, "predictors": [3, 0, 2]}, "Cox regression")
    p.add_analysis(t.id, "correlation_matrix", {"variables": [0, 1, 2, 4]}, "Correlations")
    p.add_graph("forest", t.id, cox.id, {"title": "Hazard ratios"}, "Forest plot (Cox)")
    p.add_graph("forest", t.id, logit.id, {"title": "Odds ratios"}, "Forest plot (logistic)")
    p.add_graph("bubble", t.id, None, {"xvar": 0, "yvar": 2, "colorvar": 3, "sizevar": 1, "ellipses": True}, "Marker by age")

    omics = p.add_table("Samples profile (synthetic)", "multivar", columns=["Gene A", "Gene B", "Gene C", "Gene D", "Gene E"])
    r = 0
    for group, centre in enumerate(([2, 8, 3, 6, 1], [7, 3, 6, 2, 5], [5, 5, 9, 9, 8])):
        for i in range(8):
            omics.set_row_title(r, f"{'ABC'[group]}{i + 1}")
            for c, mean in enumerate(centre):
                omics.set_cell(c, 0, r, round(float(rng.normal(mean, 0.9)), 2))
            r += 1
    hc = p.add_analysis(omics.id, "hierarchical", {"clusters": 3}, "Hierarchical clustering")
    km = p.add_analysis(omics.id, "kmeans", {"clusters": 3}, "K-means")
    pc = p.add_analysis(omics.id, "pca", {}, "PCA")
    p.add_graph("dendrogram", omics.id, hc.id, {}, "Dendrogram")
    p.add_graph("heatmap", omics.id, hc.id, {}, "Clustered heat map")
    p.add_graph("silhouette", omics.id, km.id, {}, "Silhouette")
    p.add_graph("pca", omics.id, pc.id, {"labels": True}, "PCA scores")
    expr = p.add_table("Gene expression, log2 (synthetic)", "grouped", replicates=3, columns=["Control", "Treated"])
    rng_e = np.random.default_rng(21)
    for r in range(40):
        expr.set_row_title(r, f"Gene {r + 1}")
        shift = [2.5, -2.0, 1.8, -1.6, 3.0][r] if r < 5 else 0.0
        for s in range(3):
            expr.set_cell(0, s, r, round(float(8 + rng_e.normal(0, .4)), 2))
            expr.set_cell(1, s, r, round(float(8 + shift + rng_e.normal(0, .4)), 2))
    mt = p.add_analysis(expr.id, "multiple_t", {"columns": [1, 0], "correction": "fdr"}, "Multiple t tests")
    p.add_graph("volcano", expr.id, mt.id, {}, "Volcano plot")
    p.add_graph("biplot", omics.id, pc.id, {}, "PCA biplot")
    p.add_graph("scree", omics.id, pc.id, {}, "Scree plot")
    p.add_graph("bubble", omics.id, km.id, {"xvar": 0, "yvar": 1, "hulls": True}, "Clusters")
    return p


def originals() -> dict[str, bytes]:
    """Project id -> frozen .pzfx bytes, built once at start-up."""
    out = {}
    for project in (build(), comparisons(), pharmacology(), counts(), cohort()):
        out[project.name.replace(" ", "-")] = pzfx.dumps(project)
    return out

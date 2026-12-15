"""What the browser offers: table types, analyses and graphs with their options, and the built-in help.

The dialogs and side panels are generated from this file, so adding an analysis or a graph option here is enough.
"""
from __future__ import annotations

from . import calculators, stats, summary, transforms

TABLES = {
    "column": ("Column", "One grouping variable: a column per group, replicates stacked.", "Control vs Drug A vs Drug B"),
    "xy": ("XY", "A shared X (dose, time...) and one or more Y data sets with replicates.", "Dose response, time course, standard curve"),
    "grouped": ("Grouped", "Two grouping variables: rows are one factor, columns the other.", "Day x treatment"),
    "contingency": ("Contingency", "Counts of subjects by group (rows) and outcome (columns).", "Treated/placebo x improved/not"),
    "survival": ("Survival", "Time for each subject and 1 (event) or 0 (censored) in its group column.", "Kaplan-Meier curves"),
    "parts": ("Parts of whole", "Values that add up to a total.", "Cell-cycle phases, budget shares"),
    "multivar": ("Multiple variables", "One row per subject, one column per variable; text allowed.", "Age, sex, dose, outcome..."),
    "nested": ("Nested", "A column per group, a subcolumn per subgroup (animal, culture, plate), rows = its repeated measurements.",
               "Neurons measured in several mice per treatment"),
}


def sel(name, label, options, default=None):
    return {"name": name, "label": label, "type": "select", "options": options, "default": default or options[0][0]}


def box(name, label, default=False):
    return {"name": name, "label": label, "type": "bool", "default": default}


def txt(name, label, default=""):
    return {"name": name, "label": label, "type": "text", "default": default}


def num(name, label, default=""):
    return {"name": name, "label": label, "type": "number", "default": default}


COLUMNS = {"name": "columns", "label": "Data sets", "type": "columns"}
Y = {"name": "y", "label": "Data set", "type": "column", "default": 0}
ROW = {**num("row", "Row to compare", 1), "summary_only": True}
VARIABLES = {"name": "variables", "label": "Variables (none ticked = all numeric)", "type": "variables"}
OUTCOME = {"name": "outcome", "label": "Outcome variable", "type": "column", "default": 0}
PREDICTORS = {"name": "predictors", "label": "Predictors (none ticked = all others)", "type": "variables"}
CORRECTIONS = [["holm_sidak", "Holm-Sidak"], ["bonferroni", "Bonferroni"], ["sidak", "Sidak"], ["holm", "Holm"], ["fdr", "False discovery rate"]]
MODEL_NAMES = {
    "one_phase_decay": "One-phase decay", "two_phase_decay": "Two-phase decay", "exp_growth": "Exponential growth",
    "logistic_growth": "Logistic growth", "gompertz": "Gompertz growth", "michaelis_menten": "Michaelis-Menten",
    "allosteric_sigmoidal": "Allosteric sigmoidal", "one_site_binding": "One-site binding", "binding_with_nsb": "One-site + non-specific binding",
    "four_pl": "Sigmoidal 4PL (X = concentration)", "five_pl": "Asymmetric 5PL", "log_inhibitor": "log(agonist/inhibitor), 4 parameters",
    "hill": "Hill", "gaussian": "Gaussian", "sine": "Sine wave", "power_law": "Power law", "polynomial2": "Polynomial 2nd order",
    "polynomial3": "Polynomial 3rd order", "linear": "Straight line",
    "log_agonist": "log(agonist) vs response, variable slope", "log_agonist_3p": "log(agonist) vs response, slope 1",
    "log_inhibitor_3p": "log(inhibitor) vs response, slope -1", "biphasic": "Biphasic dose response",
    "one_phase_association": "One-phase association", "two_phase_association": "Two-phase association",
    "two_site_binding": "Two-site binding", "substrate_inhibition": "Substrate inhibition", "boltzmann": "Boltzmann sigmoid",
    "lorentzian": "Lorentzian", "lognormal": "Log-normal", "cumulative_gaussian": "Cumulative Gaussian", "segmental_linear": "Segmental linear (two lines, breakpoint X0)",
    "log_agonist_normalized": "log(agonist), normalized 0-100, variable slope", "log_inhibitor_normalized": "log(inhibitor), normalized 100-0, variable slope",
    "five_pl_log": "Asymmetric 5PL (X = log concentration)", "bell_shaped": "Bell-shaped dose response",
    "one_site_ki": "Competitive binding, one site, Ki (hold Hot and HotKd constant)", "two_site_competition": "Competitive binding, two sites",
    "exp_decay": "Exponential decay to zero", "three_phase_decay": "Three-phase decay", "plateau_decay": "Plateau, then one-phase decay",
    "plateau_association": "Plateau, then one-phase association", "polynomial4": "Polynomial 4th order", "line_origin": "Straight line through the origin",
    "logarithmic": "Logarithmic (Y = A + B ln X)", "damped_sine": "Damped sine wave", "two_gaussians": "Sum of two Gaussians",
    "weibull_cdf": "Weibull cumulative", "exp_plateau_growth": "Exponential rise to a plateau",
    "custom": "Your own equation",
}

# key: (label, group, table kinds, what it answers, option fields)
ANALYSES = {
    "descriptive": ("Descriptive statistics", "Describe", ["column", "grouped", "xy", "nested"], "Mean, SD, SEM, CI, quartiles, CV, skewness.", [COLUMNS]),
    "normality": ("Normality tests", "Describe", ["column"], "Are the values compatible with a Gaussian distribution?", [COLUMNS]),
    "variances": ("Equal variances test", "Describe", ["column"], "Brown-Forsythe and Bartlett tests.", [COLUMNS]),
    "outliers": ("Identify outliers", "Describe", ["column"], "Grubbs test.", [COLUMNS, num("alpha", "Alpha", 0.05)]),
    "one_sample": ("One-sample t and Wilcoxon tests", "Compare with a value", ["column"], "Does the mean (or median) differ from a value you expect?",
                   [COLUMNS, num("value", "Hypothetical value", 0)]),
    "ttest": ("t test", "Compare two groups", ["column"], "Do two means differ? (Gaussian data)",
              [COLUMNS, box("paired", "Paired (same subjects)"), box("equal_var", "Assume equal variances"), ROW]),
    "mannwhitney": ("Mann-Whitney test", "Compare two groups", ["column"], "Two groups without assuming a Gaussian distribution.", [COLUMNS]),
    "wilcoxon": ("Wilcoxon matched pairs", "Compare two groups", ["column"], "Paired data, non-parametric.", [COLUMNS]),
    "ks": ("Kolmogorov-Smirnov test", "Compare two groups", ["column"], "Do two distributions differ in any way?", [COLUMNS]),
    "anova1": ("One-way ANOVA", "Compare three or more groups", ["column"], "Do several means differ? With multiple comparisons.",
               [COLUMNS, sel("posthoc", "Multiple comparisons", [["tukey", "Tukey (all pairs)"], ["dunnett", "Dunnett (against a control)"], ["sidak", "Sidak"],
                                                                  ["bonferroni", "Bonferroni"], ["holm_sidak", "Holm-Sidak"], ["none", "None"]]),
                {"name": "control", "label": "Control (Dunnett)", "type": "column", "default": 0}, ROW]),
    "welch_anova": ("Welch and Brown-Forsythe ANOVA", "Compare three or more groups", ["column"], "Several means without assuming equal variances.",
                    [COLUMNS, sel("posthoc", "Multiple comparisons", [["games_howell", "Games-Howell (larger samples)"], ["dunnett_t3", "Dunnett T3 (small samples)"]])]),
    "rm_anova": ("Repeated-measures ANOVA", "Compare three or more groups", ["column"], "The same subjects (rows) under each condition.", [COLUMNS]),
    "mixed_rm": ("Mixed-effects model (repeated measures)", "Compare three or more groups", ["column"], "Repeated measures when some values are missing.", [COLUMNS]),
    "nested_t": ("Nested t test", "Nested data", ["nested"], "Two groups, several subgroups each (mice, plates); subgroups are the units.", [COLUMNS]),
    "nested_anova": ("Nested one-way ANOVA", "Nested data", ["nested"], "Three or more groups with subgroups; Holm-Sidak comparisons.", [COLUMNS]),
    "nested_descriptive": ("Nested descriptive statistics", "Nested data", ["nested"], "Mean, SD and n per subgroup and per group.", [COLUMNS]),
    "kruskal": ("Kruskal-Wallis test", "Compare three or more groups", ["column"], "Non-parametric, with Dunn's comparisons.", [COLUMNS]),
    "friedman": ("Friedman test", "Compare three or more groups", ["column"], "Non-parametric repeated measures.", [COLUMNS]),
    "frequency": ("Frequency distribution", "Describe", ["column"], "Counts per bin, for a histogram.",
                  [COLUMNS, num("bin_width", "Bin width (blank = automatic)"), num("bin_start", "First bin starts at (blank = automatic)"),
                   sel("output", "Show", [["counts", "Counts"], ["percent", "Percentages"], ["cumulative", "Cumulative counts"], ["cumulative_percent", "Cumulative percentages"]])]),
    "bland_altman": ("Bland-Altman agreement", "Method comparison", ["column"], "Do two methods agree? Bias and limits of agreement.",
                     [COLUMNS, sel("mode", "Plot", [["difference", "Difference"], ["ratio", "Ratio"], ["percent", "Difference as % of the average"]])]),
    "roc": ("ROC curve", "Method comparison", ["column"], "How well does a test separate patients (second column) from controls (first)?",
            [COLUMNS, sel("direction", "Patients have", [["higher", "Higher values"], ["lower", "Lower values"]])]),
    "rout": ("ROUT outliers", "Describe", ["column"], "Robust outlier detection with a false discovery rate Q.", [COLUMNS, num("q", "Q (%)", 1)]),
    "correlation": ("Correlation", "Relationships", ["column"], "Do two variables move together?", [COLUMNS, sel("method", "Method", [["pearson", "Pearson"], ["spearman", "Spearman"]])]),
    "anova2": ("Two-way ANOVA", "Two factors", ["grouped"], "Effect of two factors and their interaction.",
               [txt("row_name", "Name of the row factor", "Row factor"), txt("col_name", "Name of the column factor", "Column factor"),
                sel("compare", "Multiple comparisons", [["none", "None"], ["columns_within_rows", "Within each row, compare columns"],
                                                         ["rows_within_columns", "Within each column, compare rows"],
                                                         ["column_means", "Compare column means (main effect)"], ["row_means", "Compare row means (main effect)"]]),
                sel("posthoc", "Correction", [["tukey", "Tukey (all pairs)"], ["dunnett", "Dunnett (against a control)"], ["sidak", "Sidak"],
                                              ["bonferroni", "Bonferroni"], ["holm_sidak", "Holm-Sidak"], ["none", "None (Fisher LSD)"]]),
                num("control", "Dunnett control: position, first = 0", 0)]),
    "multiple_t": ("Multiple t tests", "Two factors", ["grouped"], "One test per row, corrected for the number of rows.", [COLUMNS, sel("correction", "Correction", CORRECTIONS)]),
    "linreg": ("Linear regression", "Curves", ["xy"], "Straight line through the points.", [Y]),
    "nonlin": ("Non-linear regression", "Curves", ["xy"], "Fit a built-in or your own equation; interpolate unknowns.",
               [Y, sel("model", "Equation", [[k, v] for k, v in MODEL_NAMES.items()]),
                txt("equation", "Your own equation, e.g. Y0*exp(-K*X)"), txt("fixed", "Hold constant, e.g. Bottom=0, Top=100"),
                txt("bounds", "Limits, e.g. Bottom>0, HillSlope<5"), txt("unknowns", "Interpolate X for these Y values"),
                sel("fit_method", "Fitting method", [["least_squares", "Least squares"], ["robust", "Robust (outliers count less)"]]),
                sel("weighting", "Weighting", [["none", "None (ordinary least squares)"], ["1/y2", "1/Y squared (relative)"], ["1/y", "1/Y (Poisson)"],
                                              ["1/x2", "1/X squared"], ["1/x", "1/X"]]),
                sel("compare_model", "Compare with a second equation", [["none", "No comparison"]] + [[k, v] for k, v in MODEL_NAMES.items() if k != "custom"])]),
    "global_fit": ("Global curve fit (shared parameters)", "Curves", ["xy"], "One equation for several data sets, some parameters shared; tests one curve against separate ones.",
                   [COLUMNS, sel("model", "Equation", [[k, v] for k, v in MODEL_NAMES.items()]), txt("equation", "Your own equation, e.g. Y0*exp(-K*X)"),
                    txt("shared", "Shared parameters, e.g. Bottom, Top"), txt("fixed", "Hold constant, e.g. Bottom=0"),
                    txt("bounds", "Limits, e.g. EC50>0")]),
    "monte_carlo": ("Monte Carlo simulation of a fit", "Curves", ["xy"], "Refit the curve to many simulated data sets: percentile intervals for every parameter.",
                    [Y, sel("model", "Equation", [[k, v] for k, v in MODEL_NAMES.items()]), txt("equation", "Your own equation, e.g. Y0*exp(-K*X)"),
                     txt("fixed", "Hold constant, e.g. Bottom=0"), txt("bounds", "Limits, e.g. EC50>0"), num("simulations", "Simulated data sets", 1000),
                     num("seed", "Random seed (blank = different each time)")]),
    "compare_lines": ("Compare straight lines", "Curves", ["xy"], "Do the slopes, then the intercepts, of several lines differ?", [COLUMNS]),
    "deming": ("Deming regression", "Curves", ["xy"], "Straight line when X and Y both have measurement error.", [Y, num("error_ratio", "SD of X errors / SD of Y errors", 1)]),
    "smooth": ("Smoothing (LOWESS or spline)", "Curves", ["xy"], "A smooth curve without an equation.",
               [Y, sel("method", "Method", [["lowess", "LOWESS"], ["spline", "Smoothing spline"]]), num("frac", "LOWESS: fraction of points per window", 0.5),
                num("lam", "Spline: smoothing (blank = automatic)")]),
    "auc": ("Area under the curve", "Curves", ["xy"], "Total, positive and negative area by the trapezoid rule.", [COLUMNS, num("baseline", "Baseline", 0)]),
    "dose_response": ("Dose response (EC50 / IC50)", "Curves", ["xy"], "Four-parameter fit per data set; X is the concentration.", [COLUMNS, box("normalize", "Normalise to 0-100 %")]),
    "contingency": ("Chi-square and Fisher's test", "Counts", ["contingency"], "Is there an association between rows and columns?", [box("yates", "Yates correction")]),
    "parts": ("Fraction of total", "Counts", ["parts"], "Each value as a share of the whole.", [Y]),
    "survival": ("Kaplan-Meier survival", "Survival", ["survival"], "Survival curves, log-rank test and hazard ratio.", []),
    "multiple_regression": ("Multiple linear regression", "Multiple variables", ["multivar"], "One numeric outcome from several predictors.", [OUTCOME, PREDICTORS]),
    "logistic_regression": ("Logistic regression", "Multiple variables", ["multivar"], "A yes/no outcome from one or more predictors.", [OUTCOME, PREDICTORS]),
    "anova_n": ("Three-way (N-way) ANOVA", "Multiple variables", ["multivar"], "A numeric outcome and 2 to 4 factors, with all interactions.",
                [OUTCOME, {"name": "factors", "label": "Factors (2 to 4)", "type": "variables"}]),
    "poisson_regression": ("Poisson regression", "Multiple variables", ["multivar"], "A count outcome from one or more predictors; rate ratios.", [OUTCOME, PREDICTORS]),
    "cox": ("Cox regression", "Multiple variables", ["multivar"], "Survival with several predictors.",
            [{"name": "time", "label": "Time variable", "type": "column", "default": 0},
             {"name": "event", "label": "Event variable (1/0)", "type": "column", "default": 1}, PREDICTORS]),
    "correlation_matrix": ("Correlation matrix", "Multiple variables", ["multivar", "column"], "All pairs of variables at once.",
                           [VARIABLES, sel("method", "Method", [["pearson", "Pearson"], ["spearman", "Spearman"]])]),
    "pca": ("Principal component analysis", "Multiple variables", ["multivar"], "Reduce many variables to a few components.", [VARIABLES, box("standardize", "Standardise", True)]),
    "hierarchical": ("Hierarchical clustering", "Multiple variables", ["multivar"], "Group similar rows; dendrogram.",
                     [VARIABLES, sel("linkage", "Linkage", [["ward", "Ward"], ["average", "Average"], ["complete", "Complete"], ["single", "Single"]]),
                      num("clusters", "Number of clusters", 3), box("standardize", "Standardise", True)]),
    "kmeans": ("K-means clustering", "Multiple variables", ["multivar"], "Split rows into k groups; silhouette.",
               [VARIABLES, num("clusters", "Number of clusters", 3), box("standardize", "Standardise", True)]),
}

PALETTES = [["house", "FigStat"], ["colorblind", "Colour-blind safe"], ["grays", "Greys"], ["vivid", "Vivid"]]
SYMBOLS = [["o", "Circle"], ["s", "Square"], ["^", "Triangle"], ["D", "Diamond"], ["x", "Cross"]]

# key: (label, table kinds, analysis types that can be linked, extra option fields)
GRAPHS = {
    "bar": ("Bars (mean and error)", ["column"], ["ttest", "anova1", "mannwhitney", "kruskal", "rm_anova", "wilcoxon"],
            [box("points", "Show individual values", True), box("values_on_bars", "Print mean on bars")]),
    "box": ("Box and whiskers", ["column"], ["ttest", "anova1", "mannwhitney", "kruskal", "rm_anova", "wilcoxon"], [box("points", "Show individual values", True)]),
    "violin": ("Violin", ["column"], ["ttest", "anova1", "mannwhitney", "kruskal"], [box("points", "Show individual values", True)]),
    "dots": ("Scatter dot plot", ["column"], ["ttest", "anova1", "mannwhitney", "kruskal"], [sel("centre", "Line at", [["mean", "Mean"], ["median", "Median"]])]),
    "before_after": ("Before-after (paired lines)", ["column"], ["ttest", "wilcoxon", "rm_anova"], []),
    "estimation": ("Estimation plot (difference)", ["column"], [], []),
    "scatter": ("XY points and curves", ["xy"], ["linreg", "nonlin", "dose_response", "deming", "smooth", "global_fit", "compare_lines"],
                [box("log_x", "Logarithmic X"), box("bands", "95 % confidence band"), box("prediction", "95 % prediction band (non-linear fit)"),
                 box("identity", "Line of identity")]),
    "line": ("XY with connecting lines", ["xy"], ["linreg", "nonlin", "dose_response", "smooth", "global_fit", "compare_lines"], [box("log_x", "Logarithmic X")]),
    "residuals": ("Residuals of a fit", ["xy"], ["nonlin", "linreg"], []),
    "histogram": ("Histogram", ["column"], ["frequency"], []),
    "qq": ("Normal QQ plot", ["column"], ["normality"], []),
    "bland_altman": ("Bland-Altman plot", ["column"], ["bland_altman"], []),
    "roc": ("ROC curve", ["column"], ["roc"], []),
    "grouped": ("Grouped bars", ["grouped"], [], [box("stacked", "Stacked")]),
    "stacked_contingency": ("Contingency bars", ["contingency"], ["contingency"], [box("stacked", "Stacked", True), box("percent", "As percentages", True)]),
    "pie": ("Pie / donut", ["parts"], [], [box("donut", "Donut")]),
    "survival": ("Survival curves", ["survival"], ["survival"], [box("risk_table", "Number at risk table", True)]),
    "heatmap": ("Heat map", ["column", "grouped", "multivar", "contingency", "xy"], ["hierarchical", "correlation_matrix"],
                [sel("cmap", "Colours", [["RdBu_r", "Blue-white-red"], ["viridis", "Viridis"], ["Blues", "Blues"], ["magma", "Magma"]]),
                 box("annotate", "Print values"), box("cluster", "Reorder by similarity")]),
    "bubble": ("Variables scatter / bubble", ["multivar"], ["logistic_regression", "kmeans"],
               [{"name": "xvar", "label": "X variable", "type": "column", "default": 0}, {"name": "yvar", "label": "Y variable", "type": "column", "default": 1},
                {"name": "colorvar", "label": "Colour by", "type": "column", "optional": True}, {"name": "sizevar", "label": "Symbol size by", "type": "column", "optional": True},
                box("ellipses", "95 % confidence ellipses"), box("hulls", "Convex hulls"), box("labels", "Label points")]),
    "dendrogram": ("Dendrogram", ["multivar"], ["hierarchical"], []),
    "silhouette": ("Silhouette plot", ["multivar"], ["kmeans"], []),
    "pca": ("PCA scores", ["multivar"], ["pca"], [box("labels", "Label points")]),
    "biplot": ("PCA biplot (scores and loadings)", ["multivar"], ["pca"], [box("labels", "Label points")]),
    "scree": ("PCA scree plot", ["multivar"], ["pca"], []),
    "volcano": ("Volcano plot", ["grouped"], ["multiple_t"], [num("threshold", "Mark differences larger than", 1), box("labels", "Label significant rows", True)]),
    "nested_dots": ("Nested scatter (subgroups side by side)", ["nested"], ["nested_t", "nested_anova"], [sel("centre", "Line at", [["mean", "Mean"], ["median", "Median"]])]),
    "forest": ("Forest plot (ratios)", ["multivar"], ["cox", "logistic_regression"], []),
}

# appearance options shared by every graph (the inspector)
STYLE = [
    txt("title", "Title"), txt("xlabel", "X title"), txt("ylabel", "Y title"),
    sel("error", "Error bars", [["sd", "SD"], ["sem", "SEM"], ["ci95", "95 % CI"], ["none", "None"]]),
    sel("palette", "Colour scheme", PALETTES), txt("colors", "Own colours, e.g. #365ba4 #9b3a45"),
    sel("symbol", "Symbol", SYMBOLS), num("symbol_size", "Symbol size", 5), num("line_width", "Line width", 1.5),
    sel("font", "Font", [["sans-serif", "Sans serif"], ["serif", "Serif"], ["monospace", "Monospace"]]), num("font_size", "Font size", 10),
    num("width", "Width (inches)", 6), num("height", "Height (inches)", 4.2),
    num("ymin", "Y from"), num("ymax", "Y to"), num("xmin", "X from"), num("xmax", "X to"),
    box("log_y", "Logarithmic Y"), box("grid", "Grid lines"), box("legend", "Legend", True), box("horizontal", "Swap axes (horizontal)"),
    box("stars", "Significance stars from the linked analysis", True), box("transparent", "Transparent background"),
    box("cmyk", "TIFF in CMYK colours (for print)"),
    txt("annotation", "Text on the graph (TeX between $ signs)"),
]

GUIDES = [
    ("Coming from Prism", [
        "Open your .pzfx file from the Projects page: its data tables arrive with their titles, replicates, excluded values and mean/SD/n entries, and each gets a first graph. Prism's own analyses and graphs stay inside the file, untouched, but are not shown. The project opens with a list of your tables and the usual analysis for each, one click away; anything else is under Analyse and New graph. You can also drop the file on the Projects page.",
        "Newer .prism files can be opened too. This is new, so compare the values with the original, especially excluded ones. Saving from here always writes .pzfx.",
        "The same ideas, under these names: a project holds data tables, results (here: analyses) and graphs, linked so that a changed value updates them. Table types are the same: column, XY, grouped, contingency, survival, parts of whole, multiple variables.",
        "Apply the same work to new data: on a table, choose Duplicate with analyses and graphs, then paste the new values over the copy.",
        "Excel: paste a block straight into the grid, or import an .xlsx or CSV file as a new table.",
        "Defaults can differ between programs. Before comparing numbers, check the options of the analysis: for example the t test here uses Welch's correction unless you tick 'Assume equal variances'.",
        "Results use Prism's words: P value and its summary (ns, *, **, ***, ****), F (DFn, DFd), Mean Diff., 95% CI of diff., Adjusted P Value.",
        "Not available yet: dragging objects or drawing shapes on a graph, and reading Prism's saved analyses and graph styling.",
    ]),
    ("Getting started", [
        "A project holds data tables, the analyses made from them and the graphs. Change a value and every linked result and graph is recalculated.",
        "Pick the table type from how your data are organised, not from the graph you want. Column: one grouping variable. Grouped: two. XY: a shared X. Multiple variables: one row per subject.",
        "Use New table, then Analyse and New graph. Each opens a list of the choices that fit that table. Paste blocks straight from Excel into the grid.",
        "Alt+click a value to exclude it without deleting it. Freeze a table to stop accidental edits.",
    ]),
    ("Choosing a statistical test", [
        "Two groups, roughly Gaussian: unpaired t test; the same subjects twice: paired t test. Not Gaussian: Mann-Whitney or Wilcoxon.",
        "Three or more groups: one-way ANOVA with Tukey (all pairs) or Dunnett (against a control). Same subjects: repeated-measures ANOVA. Not Gaussian: Kruskal-Wallis or Friedman.",
        "Several values from each animal or plate: a nested table with the nested t test or ANOVA. Two factors: two-way ANOVA; three or four factors: N-way ANOVA on a multiple-variables table. Counts: chi-square or Fisher. Time to an event: Kaplan-Meier, then Cox regression for several predictors.",
        "Check assumptions with the normality and equal-variance tests. Report the effect size and its confidence interval, not only the P value.",
        "Plan before the experiment with Calculators, Power and sample size.",
    ]),
    ("Curve fitting", [
        "Enter X once and replicates side by side. Choose an equation that matches the mechanism; do not choose only by R squared.",
        "For dose response use the Dose response analysis (X = concentration, log axis on the graph).",
        "Hold a parameter constant when you know it (for example Bottom=0). Wide confidence intervals mean the data do not define that parameter.",
        "To read unknowns from a standard curve, write their Y values in 'Interpolate X for these Y values'.",
        "Your own equation: use X for the independent variable and any other names as parameters, with exp, ln, log, sqrt, sin and cos.",
    ]),
    ("Graphs", [
        "Click the title, an axis or the data on a graph to edit that part, or use the panel at the side for everything: colours, symbols, fonts, axes, error bars, legend, swapped axes.",
        "Link a comparison to a bar, box or violin graph to draw significance stars that follow the data.",
        "Write TeX between dollar signs in titles and labels, for example $\\mu$g/mL or $EC_{50}$.",
        "Export as PNG, TIFF, PDF, EPS or SVG at the resolution a journal asks for. A page layout puts several graphs on one page.",
    ]),
    ("Working with others", [
        "Share a project with another person on the same server, or with a group you define, for viewing or editing.",
        "Save a version before a risky change and restore it later. Comments stay with the project.",
        "Download any project as .pzfx.",
    ]),
]


def listing():
    return {
        "tables": [{"id": k, "label": v[0], "description": v[1], "example": v[2]} for k, v in TABLES.items()],
        "analyses": [{"id": k, "label": v[0], "group": v[1], "tables": v[2], "description": v[3], "fields": v[4]} for k, v in ANALYSES.items() if k in stats.ANALYSES],
        "graphs": [{"id": k, "label": v[0], "tables": v[1], "analyses": v[2], "fields": v[3]} for k, v in GRAPHS.items()],
        "style": STYLE,
        "summary": {"analyses": list(summary.ANALYSES), "formats": {k: list(v) for k, v in summary.FORMATS.items()}},
        "transforms": [[k, v] for k, v in transforms.OPERATIONS.items()],
        "calculators": calculators.listing(),
        "guides": [{"title": t, "paragraphs": p} for t, p in GUIDES],
    }

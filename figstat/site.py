"""FigStat's own website and documentation, served at /site/ without signing in.

The reference pages (analyses, graphs, equations, calculators, transforms) are generated from
catalog.py, so they always describe what this version really does. All text is our own.
"""
from __future__ import annotations
import html

from . import SOURCE_URL, __version__, catalog

E = html.escape

CSS = """
:root{--ink:#1d2433;--soft:#5a6375;--line:#dde2ea;--blue:#3a5f9f;--wine:#9b3a45;--bg:#f6f8fb}
*{box-sizing:border-box}body{margin:0;font:16px/1.6 system-ui,-apple-system,"Segoe UI",sans-serif;color:var(--ink);background:#fff}
header{border-bottom:1px solid var(--line);background:#fff;position:sticky;top:0;z-index:2}
.bar{max-width:1080px;margin:0 auto;display:flex;gap:18px;align-items:center;padding:12px 20px;flex-wrap:wrap}
.bar b{font-size:20px;color:var(--blue);margin-right:auto}.bar a{color:var(--ink);text-decoration:none}.bar a:hover{color:var(--blue)}
.btn{display:inline-block;background:var(--blue);color:#fff!important;padding:9px 16px;border-radius:6px;text-decoration:none}
.btn.alt{background:#fff;color:var(--blue)!important;border:1px solid var(--blue)}
main{max-width:1080px;margin:0 auto;padding:24px 20px 60px}
.hero{background:linear-gradient(135deg,#eef3fb,#fbf1f2);padding:56px 20px;border-bottom:1px solid var(--line)}
.hero div{max-width:1080px;margin:0 auto}.hero h1{font-size:40px;line-height:1.15;margin:0 0 12px}.hero p{font-size:19px;color:var(--soft);max-width:720px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:16px;margin:18px 0}
.card{border:1px solid var(--line);border-radius:8px;padding:16px;background:#fff}.card h3{margin:0 0 6px;font-size:17px}
.side{display:grid;grid-template-columns:220px 1fr;gap:32px}.side nav a{display:block;padding:3px 0;color:var(--soft);text-decoration:none;font-size:15px}
.side nav a.on,.side nav a:hover{color:var(--blue)}.side nav h4{margin:14px 0 4px;font-size:13px;text-transform:uppercase;color:var(--soft)}
@media(max-width:760px){.side{grid-template-columns:1fr}.hero h1{font-size:30px}}
table{border-collapse:collapse;width:100%;margin:10px 0}td,th{border-bottom:1px solid var(--line);padding:6px 8px;text-align:left;vertical-align:top}
th{background:var(--bg)}code{background:var(--bg);padding:1px 5px;border-radius:4px}.sm{color:var(--soft);font-size:14px}
.tag{display:inline-block;font-size:12px;padding:1px 7px;border-radius:10px;background:var(--bg);border:1px solid var(--line);margin-right:4px}
footer{border-top:1px solid var(--line);color:var(--soft);font-size:14px}footer div{max-width:1080px;margin:0 auto;padding:18px 20px}
h2{margin-top:32px}
"""

TOP = [("index", "Product"), ("features", "Features"), ("docs", "Documentation"), ("faq", "FAQ")]

DOCS = [
    ("Start", [("docs", "Overview"), ("getting-started", "Getting started"), ("tutorials", "Tutorials"), ("coming-from-prism", "Coming from Prism"), ("data-tables", "Data tables")]),
    ("Analysis", [("statistics-guide", "Statistics guide"), ("choosing-a-test", "Choosing a test"), ("analyses", "Analyses reference"), ("curve-fitting", "Curve fitting"), ("transforms", "Transforms")]),
    ("Results", [("graphs", "Graphs"), ("export", "Export and page layout"), ("calculators", "Calculators")]),
    ("Working", [("collaboration", "Sharing and versions"), ("installed", "Running a shared server"), ("privacy", "Your data")]),
    ("About", [("system-requirements", "System requirements"), ("release-notes", "Release notes"), ("cite", "How to cite"), ("limits", "Known limits")]),
]


def _frame(name, title, body, docs=False):
    top = "".join(f'<a href="/site/{p}">{E(t)}</a>' for p, t in TOP)
    if docs:
        nav = "".join(f"<h4>{E(g)}</h4>" + "".join(f'<a href="/site/{p}"{" class=on" if p == name else ""}>{E(t)}</a>' for p, t in items) for g, items in DOCS)
        body = f'<main class="side"><nav>{nav}</nav><article>{body}</article></main>'
    elif not body.startswith("<section"):
        body = f"<main>{body}</main>"
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{E(title)} · FigStat</title><style>{CSS}</style></head><body>
<header><div class="bar"><b>FigStat</b>{top}<a class="btn" href="/">Open FigStat</a></div></header>
{body}
<footer><div>FigStat {E(__version__)} · free software, AGPL-3.0 · <a href="{SOURCE_URL}">Source code</a> · <a href="/site/release-notes">Release notes</a> · <a href="/site/privacy">Your data</a> · <a href="/site/cite">How to cite</a></div></footer>
</body></html>"""


def _cards(items):
    return '<div class="grid">' + "".join(f'<div class="card"><h3>{E(h)}</h3><p class="sm">{E(t)}</p></div>' for h, t in items) + "</div>"


# ---------------------------------------------------------------- pages
def index():
    lst = catalog.listing()
    return f"""<section class="hero"><div><h1>From raw numbers to a figure you can publish, in one place.</h1>
<p>FigStat keeps your data tables, statistical analyses and graphs linked: change a value and every result and graph follows.
It reads and writes Prism .pzfx files, and runs in the browser on your own computer or your lab's server. Free and open source (AGPL-3.0).</p>
<p><a class="btn" href="/">Open FigStat</a> &nbsp; <a class="btn alt" href="/site/getting-started">Getting started</a></p></div></section>
<main>
{_cards([
    ("Analyses that follow your data", f"{len(lst['analyses'])} analyses, from t tests and ANOVA to Cox regression, PCA and clustering. Results recalculate whenever a cell changes."),
    ("Curve fitting", f"{len(catalog.MODEL_NAMES) - 1} built-in equations plus your own, dose-response EC50/IC50, interpolation from standard curves."),
    ("Graphs for journals", f"{len(lst['graphs'])} graph types with significance stars from the linked test; PNG, TIFF, PDF, EPS and SVG at any resolution."),
    ("Bring your Prism files", "Open .pzfx and .prism data tables, including mean/SD/n entries and excluded values. Save back to .pzfx."),
    ("Your data stay yours", "The calculation runs on your own computer, or on a server your lab runs. Nothing is sent anywhere else."),
    ("Work together", "Share projects with colleagues or groups, keep named versions and discuss in comments."),
])}
<h2>How it works</h2>
<ol><li><b>Enter or import data</b> in a table organised the way your experiment is: columns of groups, XY, two factors, counts, survival times.</li>
<li><b>Analyse</b>: the list offers only the tests that fit that table, each with its options in plain words.</li>
<li><b>Graph</b> the table or the result, adjust the style in the side panel, and export.</li></ol>
</main>"""


def features():
    lst = catalog.listing()
    groups = {}
    for a in lst["analyses"]:
        groups.setdefault(a["group"], []).append(a["label"])
    rows = "".join(f"<tr><th>{E(g)}</th><td>{E(', '.join(v))}</td></tr>" for g, v in groups.items())
    return f"""<h1>Features</h1>
<h2>Data</h2><ul>
<li>Seven table types: column, XY, grouped (two factors), contingency, survival, parts of whole, multiple variables.</li>
<li>Replicates side by side, or already summarised values (mean with SD, SEM or %CV, with or without n; limits).</li>
<li>Paste from a spreadsheet, import Excel .xlsx, CSV or text; open Prism .pzfx and .prism files.</li>
<li>Exclude a value without deleting it; freeze a table; transforms, normalisation, baseline removal and calculated columns that follow the source.</li></ul>
<h2>Analyses</h2><table>{rows}</table>
<h2>Curve fitting</h2><p>{len(catalog.MODEL_NAMES) - 1} built-in equations, your own equation, parameters held constant, interpolation of unknowns, dose-response with EC50/IC50 and confidence intervals. <a href="/site/curve-fitting">Details</a>.</p>
<h2>Graphs</h2><p>{E(', '.join(g['label'] for g in lst['graphs']))}.</p>
<p>Style panel for colours (including colour-blind safe schemes), symbols, fonts, axes, logarithmic scales, legends and swapped axes. Significance stars drawn from the linked analysis. Page layouts that combine several graphs.</p>
<h2>Calculators</h2><p>{len(lst['calculators'])} quick calculators: {E(', '.join(sorted({c['group'] for c in lst['calculators']})))}.</p>
<h2>Working together</h2><p>Sharing with people and groups (view or edit), named versions with restore, comments.</p>
<h2>Where it runs</h2><p>In any modern browser, with the program on your own computer or on your lab's server (Python or Docker). <a href="/site/installed">Running a shared server</a>.</p>"""


def docs():
    items = [(t, p) for g, xs in DOCS for p, t in xs if p != "docs"]
    cards = "".join(f'<div class="card"><h3><a href="/site/{p}">{E(t)}</a></h3></div>' for t, p in items)
    return f"""<h1>Documentation</h1><p>Written for working scientists: what to click, and why. The reference pages are generated from the program itself, so they always match this version ({E(__version__)}).</p>
<div class="grid">{cards}</div>"""


def getting_started():
    return """<h1>Getting started</h1>
<h2>1. Start</h2><p>On your own computer FigStat opens directly on your projects. On a shared server, sign in with the account its administrator created for you.</p>
<h2>2. Create a project</h2><p>A project is one file that holds tables, analyses and graphs. <b>New project</b> starts empty or with example data; <b>Open a Prism file</b> brings in an existing .pzfx or .prism.</p>
<h2>3. Make a data table</h2><p>Choose the type from how the experiment is organised, not from the graph you want (see <a href="/site/data-tables">Data tables</a>). Type values, or paste a block copied from a spreadsheet. Alt+click excludes a value; Alt+click again includes it.</p>
<h2>4. Analyse</h2><p><b>Analyse</b> lists only the analyses that suit the table. Options appear above the results; change one and the results update. Not sure which test? Read <a href="/site/choosing-a-test">Choosing a test</a>.</p>
<h2>5. Graph and export</h2><p><b>New graph</b> offers graph types for the table; link an analysis to draw a fitted curve or significance stars. Adjust everything in the side panel, then export or combine graphs in a page layout.</p>
<h2>6. Keep going</h2><p>Change any value: every linked result and graph follows. To repeat the same work on a new experiment, use <b>Duplicate with analyses and graphs</b> on the table and paste the new values.</p>"""


def coming_from_prism():
    return """<h1>Coming from Prism</h1><p>FigStat is an independent program; it is not made by or affiliated with GraphPad. It is designed so that Prism users find familiar ideas and can bring their files.</p>
<h2>Your files</h2><table><tr><th>What</th><th>What happens</th></tr>
<tr><td>.pzfx data tables</td><td>Opened with titles, row titles, replicates, excluded values, X dates and summarised formats (mean/SD/SEM/%CV/n, limits).</td></tr>
<tr><td>.prism data tables</td><td>Opened (newer format). Check excluded values against the original: this reader is recent.</td></tr>
<tr><td>Prism's analyses and graphs</td><td>Kept inside the file untouched when you save back to .pzfx, but not shown. Each table gets a first graph; run the analyses again here.</td></tr>
<tr><td>Saving</td><td>Always .pzfx, which Prism can open.</td></tr></table>
<h2>Same ideas, these names</h2><table><tr><th>You know</th><th>In FigStat</th></tr>
<tr><td>Data tables, results, graphs, layouts</td><td>Tables, analyses, graphs, page layout</td></tr>
<tr><td>Table formats (column, XY, grouped, contingency, survival, parts of whole, multiple variables)</td><td>The same seven types</td></tr>
<tr><td>Analyze button</td><td>Analyse</td></tr>
<tr><td>Apply the same analysis to new data</td><td>Duplicate with analyses and graphs</td></tr>
<tr><td>Excluding a value</td><td>Alt+click</td></tr>
<tr><td>Freezing a sheet</td><td>Freeze</td></tr>
<tr><td>QuickCalcs</td><td>Calculators</td></tr></table>
<h2>Before comparing numbers</h2><p>Defaults differ between programs. Check the options of each analysis: the t test applies Welch's correction unless you tick <i>Assume equal variances</i>; one-way ANOVA uses Tukey unless you choose another correction; two-way ANOVA uses type III sums of squares.</p>
<p>What is not available yet is listed in <a href="/site/limits">Known limits</a>.</p>"""


def data_tables():
    rows = "".join(f"<tr><td><b>{E(t['label'])}</b></td><td>{E(t['description'])}</td><td class=sm>{E(t['example'])}</td></tr>" for t in catalog.listing()["tables"])
    return f"""<h1>Data tables</h1><p>Pick the type by the design of the experiment. The type decides which analyses and graphs are offered.</p>
<table><tr><th>Type</th><th>Layout</th><th>Example</th></tr>{rows}</table>
<h2>Replicates or summaries</h2><p>XY and grouped tables can hold the individual replicates side by side, or values already summarised elsewhere: mean with SD, SEM or %CV, with or without n, or mean with limits. With summaries, t tests, ANOVA and curve fitting give exact results when n is given; tests that need individual values (normality, non-parametric tests) are not offered.</p>
<h2>Nested data</h2><p>When several values come from each subgroup (cells from each mouse, wells from each plate), the subgroups, not the single values, are the independent units. In a nested table each main column is a group and each of its subcolumns a subgroup; the rows are that subgroup's measurements. The nested t test and nested one-way ANOVA treat subgroups as random (mixed model), and report how much of the variation lies between subgroups.</p>
<h2>Entering values</h2><ul><li>Paste a rectangular block from a spreadsheet into any cell.</li><li>Blank cells are missing values; text in a numeric column is ignored by analyses.</li>
<li>Alt+click excludes a value from every analysis and graph without deleting it.</li><li><b>Sort rows</b> reorders whole rows by a column, X or the row titles; excluded marks move with their rows.</li>
<li>Dates or clock times in X (2026-12-31 13:45, 31/12/2026, 13:45): Transform → <i>Dates or times in X to elapsed days / hours / minutes</i> makes a table with numeric X for fitting and graphs.</li><li>Import Excel (.xlsx, first sheet), CSV or tab-separated text as a new table: the first line holds the column names.</li></ul>"""


def choosing_a_test():
    return """<h1>Choosing a test</h1><p>Start from the question and the design, then check the assumptions.</p>
<table><tr><th>Question</th><th>Data roughly Gaussian</th><th>Not Gaussian or ranks</th></tr>
<tr><td>Do two independent groups differ?</td><td>Unpaired t test (Welch)</td><td>Mann-Whitney</td></tr>
<tr><td>The same subjects measured twice?</td><td>Paired t test</td><td>Wilcoxon matched pairs</td></tr>
<tr><td>Three or more independent groups?</td><td>One-way ANOVA + Tukey or Dunnett</td><td>Kruskal-Wallis + Dunn</td></tr>
<tr><td>Three or more conditions, same subjects?</td><td>Repeated-measures ANOVA</td><td>Friedman</td></tr>
<tr><td>A mean against a known value?</td><td>One-sample t test</td><td>Wilcoxon signed-rank</td></tr>
<tr><td>Groups with very different SDs?</td><td>Welch's ANOVA + Games-Howell</td><td>Kruskal-Wallis</td></tr>
<tr><td>Repeated measures with missing values?</td><td>Mixed-effects model</td><td>—</td></tr>
<tr><td>Two factors at once?</td><td>Two-way ANOVA</td><td>(transform, or multiple t tests with correction)</td></tr>
<tr><td>Several values from each animal, culture or plate?</td><td>Nested t test or nested one-way ANOVA</td><td>(test the subgroup medians)</td></tr>
<tr><td>Three or four factors?</td><td>N-way ANOVA (multiple-variables table)</td><td>—</td></tr>
<tr><td>Do two measurement methods agree?</td><td colspan=2>Bland-Altman; Deming regression</td></tr>
<tr><td>How well does a marker diagnose?</td><td colspan=2>ROC curve</td></tr>
<tr><td>A count as the outcome?</td><td colspan=2>Poisson regression</td></tr>
<tr><td>Association of two categorical variables?</td><td colspan=2>Chi-square, or Fisher's exact test for small counts</td></tr>
<tr><td>Time until an event?</td><td colspan=2>Kaplan-Meier with log-rank; Cox regression for several predictors</td></tr>
<tr><td>Do two variables move together?</td><td>Pearson correlation</td><td>Spearman correlation</td></tr>
<tr><td>A response as a function of dose or time?</td><td colspan=2>Linear or non-linear regression; dose response for EC50/IC50</td></tr></table>
<h2>Good habits</h2><ul><li>Decide the test and the comparisons before seeing the data.</li><li>Report the effect size and its confidence interval, not only P.</li>
<li>Check the normality and equal-variance tests, but with small samples trust the design more than the test.</li>
<li>Correct for multiple comparisons; the correction is chosen in each analysis.</li><li>Plan the sample size with the power calculators before the experiment.</li></ul>
<h2>Significance stars</h2><p>On graphs: ns P ≥ 0.05, * P &lt; 0.05, ** P &lt; 0.01, *** P &lt; 0.001, **** P &lt; 0.0001.</p>"""


def _fields(fields):
    out = []
    for f in fields:
        if f.get("type") == "select":
            out.append(f"{f['label']}: " + ", ".join(o[1] for o in f["options"]))
        elif f.get("type") not in ("columns", "column", "variables"):
            out.append(f["label"])
    return "; ".join(out)


def analyses():
    lst = catalog.listing()
    tables = {t["id"]: t["label"] for t in lst["tables"]}
    parts, last = [], None
    for a in lst["analyses"]:
        if a["group"] != last:
            parts.append(f"<h2>{E(a['group'])}</h2>")
            last = a["group"]
        tags = "".join(f'<span class="tag">{E(tables.get(t, t))}</span>' for t in a["tables"])
        opts = _fields(a["fields"])
        parts.append(f'<h3 id="{E(a["id"])}">{E(a["label"])}</h3><p>{E(a["description"])}</p><p class="sm">Tables: {tags}'
                     + (f"<br>Options: {E(opts)}" if opts else "") + "</p>")
    return f"<h1>Analyses reference</h1><p>{len(lst['analyses'])} analyses in this version.</p>" + "".join(parts)


def curve_fitting():
    rows = "".join(f"<tr><td>{E(v)}</td></tr>" for k, v in catalog.MODEL_NAMES.items())
    return f"""<h1>Curve fitting</h1>
<h2>Steps</h2><ol><li>Enter X once and the replicates of each data set side by side in an XY table.</li>
<li>Analyse → Non-linear regression (or Linear regression, or Dose response).</li>
<li>Choose an equation that matches the mechanism; do not pick it only by R².</li>
<li>Make a graph from the table and link the fit to draw the curve.</li></ol>
<h2>Equations</h2><table><tr><th>Built in</th></tr>{rows}</table>
<h2>Your own equation</h2><p>Write it with <code>X</code> as the independent variable and any other names as parameters, for example <code>Y0*exp(-K*X)+Plateau</code>. Functions: exp, ln, log, sqrt, sin, cos, abs. Up to 6 parameters.</p>
<h2>Holding parameters</h2><p>Write <code>Bottom=0, Top=100</code> to keep parameters fixed. Do this when theory or controls define them; a parameter with a very wide interval is not determined by your data.</p>
<h2>Interpolating unknowns</h2><p>List Y values of unknown samples in <i>Interpolate X for these Y values</i>; the results give the X read from the fitted standard curve.</p>
<h2>Limits</h2><p>Write <code>Bottom&gt;0, HillSlope&lt;5</code> to keep a parameter within a range without fixing it.</p>
<h2>Weighting</h2><p>Ordinary least squares treats every point alike. When the scatter grows with Y, weight by 1/Y² (relative distances) or 1/Y (Poisson-like counts); 1/X and 1/X² are also offered.</p>
<h2>Confidence and prediction bands</h2><p>On an XY graph linked to the fit, tick <i>95 % confidence band</i> (where the true curve probably lies) or <i>95 % prediction band</i> (where new points probably fall). The residual plot and the runs test show whether the curve follows the data systematically.</p>
<h2>Comparing two equations</h2><p>Choose a second equation in <i>Compare with a second equation</i>. The results give AICc for both with the probability that each is correct and, when the equations have different numbers of parameters, the extra sum-of-squares F test (valid only if the simpler equation is a special case of the other).</p>
<h2>Global fitting</h2><p>Analyse → Global curve fit fits one equation to several data sets at once. List the parameters that all data sets share, for example <code>Bottom, Top, HillSlope</code>; the others are fitted per data set. The results also test whether one curve fits all the data sets as well as separate curves.</p>
<h2>Asymmetrical intervals: Monte Carlo</h2><p>Analyse → Monte Carlo simulation of a fit refits the equation to many data sets simulated from the fitted curve, with the same X values and the scatter of your data. The 2.5th and 97.5th percentiles of each parameter form an interval that need not be symmetrical, useful for EC50s, rate constants and other parameters whose usual ± interval misleads.</p>
<h2>Simulating data</h2><p>New table → <i>Simulate XY data</i> makes an XY table from any equation, parameter values, X range and Gaussian scatter (a constant SD or a percentage of Y). Use it to plan an experiment (how many doses, how many replicates define the EC50?) or to check that a fit recovers known values. A seed makes the same numbers again.</p>
<h2>Without an equation</h2><p>Smoothing draws a LOWESS curve or a smoothing spline; Area under the curve gives the total, positive and negative areas. For two methods both measured with error, use Deming regression; to compare several straight lines, Compare straight lines.</p>
<h2>Dose response</h2><p>X is the concentration (not its log). Each data set gets a four-parameter fit with EC50 or IC50 and its 95 % confidence interval. Use a logarithmic X axis on the graph.</p>"""


def transforms_page():
    rows = "".join(f"<tr><td>{E(v)}</td></tr>" for k, v in catalog.listing()["transforms"])
    return f"""<h1>Transforms</h1><p>On a table, <b>Transform</b> creates a new table calculated from it. The new table follows its source: edit the source and it is recalculated. It cannot be edited itself.</p>
<table><tr><th>Operations</th></tr>{rows}</table>
<p>Other table actions: Duplicate, Duplicate with analyses and graphs, Transpose (column, grouped, contingency, parts of whole), Freeze, Rename, export as CSV.</p>"""


def graphs():
    lst = catalog.listing()
    tables = {t["id"]: t["label"] for t in lst["tables"]}
    rows = "".join(f"<tr><td><b>{E(g['label'])}</b></td><td>{''.join(f'<span class=tag>{E(tables.get(t, t))}</span>' for t in g['tables'])}</td><td class=sm>{E(_fields(g['fields']))}</td></tr>" for g in lst["graphs"])
    style = ", ".join(f["label"] for f in lst["style"])
    return f"""<h1>Graphs</h1><table><tr><th>Graph</th><th>From tables</th><th>Own options</th></tr>{rows}</table>
<h2>Style panel (every graph)</h2><p class="sm">{E(style)}.</p>
<h2>Tips</h2><ul><li>Link a comparison (t test, ANOVA, non-parametric test) to a bar, box or violin graph to draw stars that follow the data.</li>
<li>Write TeX between dollar signs in titles: <code>$\\mu$g/mL</code>, <code>$EC_{{50}}$</code>.</li><li>The colour-blind scheme is safe for the common forms of colour blindness.</li></ul>"""


def export():
    return """<h1>Export and page layout</h1><ul><li>Each graph exports as PNG, TIFF (LZW), PDF, EPS or SVG at a resolution from 30 to 1200 dpi; 300 dpi suits most journals, 600 for line art.</li>
<li>Width and height are set in inches in the style panel, so the figure keeps its size in the article.</li>
<li><b>Page layout</b> places several graphs of a project in a grid, lettered A, B, C…, and exports the page in the same formats.</li>
<li><b>PowerPoint</b>: in Page layout choose the format <i>PowerPoint</i> to get one slide per graph, titled with its name.</li>
<li>Tables export as CSV; whole projects as .pzfx.</li></ul><p class="sm">Colours are exported in RGB; tick <i>TIFF in CMYK colours</i> in the graph panel when a printer asks for CMYK.</p>"""


def calculators_page():
    lst = catalog.listing()["calculators"]
    parts, last = [], None
    for c in sorted(lst, key=lambda c: c["group"]):
        if c["group"] != last:
            parts.append(f"<h2>{E(c['group'])}</h2>")
            last = c["group"]
        parts.append(f"<p><b>{E(c['label'])}</b> <span class=sm>— inputs: {E(', '.join(f['label'] for f in c['fields']))}</span></p>")
    return f"<h1>Calculators</h1><p>{len(lst)} quick calculations that need no table. Open them with the Calculators button.</p>" + "".join(parts)


def collaboration():
    return """<h1>Sharing and versions</h1><p>On a shared server:</p><ul>
<li><b>Share</b> a project with a colleague on the same server or with a group you define, to view or to edit. Viewers can still comment.</li>
<li><b>Groups</b> are lists of account e-mail addresses, managed from the Projects page.</li>
<li><b>Versions</b>: save a named version before a risky change; restoring one first saves the current state as a version.</li>
<li><b>Comments</b> stay with the project.</li><li>Two people editing at the same moment: the last change wins.</li></ul>
<p>When FigStat runs on one computer, exchange projects as .pzfx files.</p>"""


def installed():
    return """<h1>Running a shared server</h1><p>One person needs no server: start FigStat and it opens in your browser. For a group, run it on one computer; everybody else only needs a browser.</p>
<ol><li>Create an account for each person: <code>figstat user add ana@example.org</code>. It prints a first password.</li>
<li>Start the server: <code>figstat serve</code>, or use the Docker image.</li>
<li>Put an HTTPS proxy in front before opening it to the network.</li>
<li>People sign in and change their password under <b>Account</b>.</li></ol>
<p>Google, Microsoft and e-mailed-link sign-in are optional. Everything is described in <code>docs/server.md</code> in the source code.</p>
<h2>Security</h2><ul><li>Passwords are stored only as scrypt hashes, and repeated wrong passwords are slowed down.</li>
<li>Each person sees only their own projects and those shared with them.</li></ul>"""


def privacy():
    return """<h1>Your data</h1><ul>
<li><b>On one computer</b>: projects stay on your computer. The program listens only to your own computer and makes no connection to the internet.</li>
<li><b>On a shared server</b>: projects are stored on the server, separately for each user, and are visible only to you and to whoever you share them with. No advertising, no tracking cookies, no analytics.</li>
<li><b>Demo</b>: your changes live in memory for your visit only and are discarded after four hours without activity; uploads are limited to 2 MB.</li>
<li>Sign-in uses your institution's account or a one-time e-mailed link; FigStat never sees a password.</li>
<li>One cookie keeps you signed in. Change requests you send are stored on that server so its administrator can read them.</li></ul>"""


def system_requirements():
    return """<h1>System requirements</h1><table>
<tr><th>Browser</th><td>Current Chrome, Edge, Firefox or Safari</td></tr>
<tr><th>On one computer</th><td>Python 3.11 or newer; about 400 MB of disk with its libraries; 4 GB of memory recommended. Developed on Windows; macOS and Linux need testers.</td></tr>
<tr><th>Shared server</th><td>Python or Docker, 1 CPU and 1 GB of memory for a small group; HTTPS in front for use outside a private network.</td></tr>
<tr><th>Limits per table</th><td>20,000 rows, 200 columns, 64 replicates</td></tr></table>"""


def release_notes():
    return f"""<h1>Release notes</h1>
<h2>{E(__version__)}</h2><ul><li>First open-source release, under the GNU Affero General Public License v3.</li>
<li>FigStat on one computer needs no account. A shared server has accounts with passwords, and optionally Google, Microsoft or e-mailed-link sign-in.</li>
<li>Results use the terms Prism users know; click the title, an axis or the data of a graph to edit it; drop a Prism file on the Projects page to open it.</li></ul>"""


def cite():
    return f"""<h1>How to cite</h1><p>In the methods section, name the program, its version and the tests used, for example:</p>
<p><code>Statistical analyses were performed with FigStat {E(__version__)}. Groups were compared by one-way ANOVA followed by Tukey's multiple comparisons test.</code></p>
<p>The version is shown at the foot of every page of this site.</p>"""


def limits():
    return """<h1>Known limits</h1><p>Not available yet in this version:</p><ul>
<li>A smaller equation library than some programs (about 50 built-in equations plus your own).</li>
<li>Mixed-effects models beyond random intercepts (one random factor: subjects or subgroups).</li>
<li>Drawing or dragging directly on a graph; free placement in page layouts.</li>
<li>Prism's own analyses and graph styling inside imported files are kept but not shown.</li>
<li>macOS package; simultaneous co-editing; scripting; folders inside a workspace.</li></ul>
<p>Need one of these? Use <b>Request a change</b> in the program.</p>"""


def faq():
    qa = [
        ("Is FigStat related to GraphPad Prism?", "No. It is an independent program that can open and save Prism's .pzfx files and opens .prism data tables."),
        ("Will I get the same numbers as in Prism?", "For the same test with the same options, yes within rounding: the methods are standard and our tests check them against reference values. Check options such as Welch's correction, which may differ by default."),
        ("What does it cost?", "Nothing. FigStat is free software under the AGPL-3.0: you may use, study, change and share it."),
        ("Do my data leave my computer?", "Not when FigStat runs on it. On a shared server they are stored on that server; in the program only you and those you share with can see them, and its administrator can read the files."),
        ("How do I report a problem or ask for a feature?", "Open an issue in the project's source repository. On a shared server, Request a change sends a message to its administrator."),
        ("Which file formats?", "Open .pzfx, .prism (data tables), .xlsx, CSV and text. Save .pzfx and CSV. Graphs as PNG, TIFF, PDF, EPS and SVG."),
        ("Is there a guarantee?", "No. It is a spare-time project without warranty or promised support. Check important results with a second program before publishing."),
    ]
    return "<h1>Frequently asked questions</h1>" + "".join(f"<h3>{E(q)}</h3><p>{E(a)}</p>" for q, a in qa)


def statistics_guide():
    return """<h1>Statistics guide</h1><p>The ideas behind the results, in short. Each section ends with what to look at in FigStat.</p>
<h2>P values</h2><p>A P value answers one question: if there were no real difference, how often would random sampling give a difference at least this large? A small P makes "no difference" hard to believe; it does not say how big or how important the difference is, and P &gt; 0.05 does not show that groups are the same. <i>In FigStat:</i> every test reports P; graphs can show it as stars.</p>
<h2>Confidence intervals and effect sizes</h2><p>A 95 % confidence interval is a range that, in 95 % of repeated experiments, would contain the true value. Its width shows how precisely the data define the effect. Report the difference (or ratio, or EC50) with its interval: a narrow interval around a trivial difference and a wide interval that includes large effects mean different things even when P is the same. <i>In FigStat:</i> t tests, ANOVA comparisons and fits list 95 % intervals; the estimation plot draws the difference.</p>
<h2>Paired and repeated designs</h2><p>Measuring the same subject twice removes the variation between subjects, so paired analyses are more powerful, but only when the pairing is real (same animal, same culture, same day). Treating paired data as independent wastes power; treating independent data as paired is wrong. When some repeated values are missing, a mixed-effects model uses all the values that exist instead of dropping whole subjects. <i>In FigStat:</i> paired t test, Wilcoxon, repeated-measures ANOVA, Friedman, mixed-effects model.</p>
<h2>Nested data and pseudoreplication</h2><p>Fifty cells from three mice are three independent observations per group, not fifty: cells from one mouse resemble each other. Testing the cells as if independent makes P far too small. A nested analysis compares the groups using the variation between subgroups, and its intraclass correlation tells how alike values within a subgroup are. <i>In FigStat:</i> nested table, nested t test, nested one-way ANOVA.</p>
<h2>Multiple comparisons</h2><p>Each test at the 5 % level has a 5 % chance of a false positive; with twenty tests, one false positive is expected. Corrections keep the chance of any false positive (Tukey, Dunnett, Sidak, Bonferroni, Holm) or the share of false discoveries (FDR) near the chosen level. Decide which comparisons matter before looking: comparing every group with a control (Dunnett) needs a smaller correction than all pairs (Tukey). <i>In FigStat:</i> the correction is an option in each analysis; results show adjusted P values.</p>
<h2>Gaussian distribution and equal variances</h2><p>t tests and ANOVA assume roughly Gaussian scatter and, in their classic form, similar SDs. With a few values per group, normality tests have little power, so the design and past experience are better guides. When SDs clearly differ, use Welch's t test or Welch's ANOVA; when values are skewed and positive, a log transform often helps; otherwise use the rank tests. <i>In FigStat:</i> normality and equal-variance tests, QQ plot, Transform → log, Welch options.</p>
<h2>Outliers</h2><p>An outlier test only says a value is unlikely under a Gaussian model; it does not say why. Check for typing errors and failed measurements first, keep a record, and never remove values only to reach significance. Excluding (Alt+click) keeps the value visible and reversible. <i>In FigStat:</i> Grubbs and ROUT.</p>
<h2>Correlation and regression</h2><p>Correlation measures how two variables move together and treats them alike; regression predicts Y from X and assumes X is known exactly. When both are measured with error, as when comparing two methods, use Deming regression or Bland-Altman. A high r between two methods does not mean they agree. <i>In FigStat:</i> correlation, linear and Deming regression, Bland-Altman.</p>
<h2>Fitting curves</h2><p>Non-linear regression finds the parameter values that bring the curve closest to the points. Pick the equation from the mechanism, hold parameters that controls define, and look at the result critically: wide intervals mean the data do not define a parameter; a pattern in the residuals or a low runs-test P means the equation misses something. To choose between two equations, compare them (AICc, F test) rather than picking the higher R². Fit related data sets together with shared parameters when theory says they share them. <i>In FigStat:</i> non-linear regression options, residual plot, model comparison, global fit.</p>
<h2>Sample size and power</h2><p>Power is the chance of detecting an effect of a given size. Too small a study is likely to miss real effects and, when it does find one, to overstate it. Plan the number of subjects from the smallest effect worth detecting. <i>In FigStat:</i> Calculators → power and sample size.</p>"""


def tutorials():
    steps = [
        ("Compare three groups", "Demo experiment", ["Open the table <i>Treatment response</i>.", "Analyse → One-way ANOVA; keep Tukey.",
                                                     "Read the overall P, then the table of comparisons with adjusted P values and intervals.",
                                                     "New graph → Bars, link the ANOVA, tick significance stars."]),
        ("Unequal variances and missing repeated values", "Comparing groups", ["Open <i>Cytokine level</i>; run Equal variances test.",
                                                                              "Run Welch and Brown-Forsythe ANOVA and compare its comparisons with the ordinary ANOVA.",
                                                                              "Open <i>Before and after</i>; delete one value, then compare Repeated-measures ANOVA with Mixed-effects model."]),
        ("Nested data", "Comparing groups", ["Open <i>Neurons per mouse</i>: four mice per genotype, six cells each.",
                                             "Run Nested t test and read the P value, the degrees of freedom (mice, not cells) and the intraclass correlation.",
                                             "Run an unpaired t test on the same values from a column table and see how much smaller its P is."]),
        ("Agreement and diagnosis", "Comparing groups", ["Open <i>Two assays on the same samples</i>; run Bland-Altman and make its graph.",
                                                         "Open <i>Diagnostic marker</i>; run ROC curve and read the area and the best cut-off."]),
        ("Dose response and global fitting", "Dose response and kinetics", ["Open <i>Inhibitors</i>; run Dose response and read each IC50.",
                                                                            "Run Global curve fit with shared Bottom, Top and HillSlope; compare the IC50 intervals.",
                                                                            "Graph it with a logarithmic X axis."]),
        ("Choosing an equation", "Dose response and kinetics", ["Open <i>Enzyme kinetics</i> and its Michaelis-Menten fit.",
                                                                "Set <i>Compare with a second equation</i> to Allosteric sigmoidal; read AICc and the F test.",
                                                                "Look at the Residuals graph and the runs test."]),
        ("Planning with simulated data", "any project", ["New table → Simulate XY data; choose log(agonist) vs response, variable slope.",
                                                         "Values Bottom=0, Top=100, LogEC50=-6, HillSlope=1; X from -9 to -3, 7 values, 3 replicates, SD 8.",
                                                         "Fit it, then run Monte Carlo simulation of a fit and compare the intervals; try 12 X values instead."]),
        ("Survival", "Demo experiment", ["Open <i>Survival</i>; run Kaplan-Meier.", "Read the medians, the log-rank P and the hazard ratio; draw the curves with the number-at-risk table."]),
        ("Many variables", "Patient cohort", ["Open the cohort table; run Multiple linear regression and Logistic regression.",
                                              "Draw the forest plots; open the omics table and run PCA, then the biplot and scree plot."]),
    ]
    parts = "".join(f"<h2>{E(t)}</h2><p class='sm'>Demo project: <b>{E(proj)}</b></p><ol>" + "".join(f"<li>{x}</li>" for x in ss) + "</ol>"
                    for t, proj, ss in steps)
    return f"""<h1>Tutorials</h1><p>Short exercises on the demo projects, which open from the sign-in page under <b>Try the demo</b> where the server offers it. Changes in the demo are not saved, so try anything.</p>{parts}"""


PAGES = {"index": (index, "FigStat", False), "features": (features, "Features", False), 
         "faq": (faq, "FAQ", False), "docs": (docs, "Documentation", True), "getting-started": (getting_started, "Getting started", True),
         "coming-from-prism": (coming_from_prism, "Coming from Prism", True), "data-tables": (data_tables, "Data tables", True),
         "choosing-a-test": (choosing_a_test, "Choosing a test", True), "analyses": (analyses, "Analyses reference", True),
         "curve-fitting": (curve_fitting, "Curve fitting", True), "transforms": (transforms_page, "Transforms", True),
         "graphs": (graphs, "Graphs", True), "export": (export, "Export and page layout", True), "calculators": (calculators_page, "Calculators", True),
         "collaboration": (collaboration, "Sharing and versions", True), "installed": (installed, "Running a shared server", True),
         "privacy": (privacy, "Your data", True), "system-requirements": (system_requirements, "System requirements", True),
         "release-notes": (release_notes, "Release notes", True), "cite": (cite, "How to cite", True), "limits": (limits, "Known limits", True),
         "statistics-guide": (statistics_guide, "Statistics guide", True), "tutorials": (tutorials, "Tutorials", True)}


def page(name):
    """HTML of a site page; KeyError for an unknown one."""
    fn, title, side = PAGES[name or "index"]
    return _frame(name or "index", title, fn(), side)

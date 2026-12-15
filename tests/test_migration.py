"""Moving from Prism: summary-data tables, the real .pzfx samples, .prism and .xlsx import, comparisons."""
import io
import json
import os
import zipfile

import numpy as np
import pytest
from scipy import stats as st

from figstat import comparisons, prismfile, pzfx, stats, summary, xlsx
from figstat.model import Project
from figstat.server import parse_csv, starter_graphs

REAL = os.path.join(os.path.dirname(__file__), "..", "demo-data", "prism-real-pzfx")
real = pytest.mark.skipif(not os.path.isdir(REAL), reason="real Prism sample files not present")


def one(name):
    p = pzfx.load(os.path.join(REAL, name + ".pzfx"))
    return p, next(iter(p.tables.values()))


@real
def test_mean_sd_n_is_not_mistaken_for_replicates():
    p, t = one("column_sdn")
    assert summary.yformat(t) == "SDN" and [c.title for c in t.columns] == ["A", "B"]
    result = stats.run("ttest", t, {"columns": [0, 1], "row": 1, "equal_var": True})
    expected = st.ttest_ind_from_stats(100, 10, 2, 10, 1, 10, equal_var=True)
    assert result["p"] == pytest.approx(expected.pvalue) and result["means"] == pytest.approx([100, 10])
    assert result["row_compared"] == "1"
    rows = stats.run("descriptive", t, {})["columns"]
    assert rows[0]["mean"] == 100 and rows[0]["sd"] == 10 and rows[0]["n"] == 2
    with pytest.raises(ValueError, match="individual values"):
        stats.run("normality", t, {})


@real
@pytest.mark.parametrize("name", ["column_sd", "column_se", "column_sen", "column_cv", "column_cvn", "column_low-high",
                                  "column_upper-lower-limits", "column_sdn", "x_error_y_sdn", "x_date", "survival", "contingency"])
def test_real_files_get_a_first_graph_that_draws_and_survive_a_round_trip(name):
    p, t = one(name)
    starter_graphs(p)
    assert p.graphs
    for gid in p.graphs:
        assert len(p.render(gid)) > 1000
    again = pzfx.loads(pzfx.dumps(p))
    u = next(iter(again.tables.values()))
    assert summary.yformat(u) == summary.yformat(t)
    assert [c.title for c in u.columns] == [c.title for c in t.columns]
    assert [c.subcolumns for c in u.columns] == [c.subcolumns for c in t.columns] and u.row_titles == t.row_titles


@real
def test_titles_wrapped_in_formatting_are_read():
    _, t = one("x_error_y_sdn")
    assert all(c.title for c in t.columns) and t.row_titles[:3] == ["A", "B", "C"]


def test_summary_values_give_the_same_answers_as_the_raw_data():
    rng = np.random.default_rng(1)
    groups = [rng.normal(m, 2, n) for m, n in ((10, 6), (13, 5), (11, 7))]
    p = Project()
    raw = p.add_table("raw", "column", 1, ["a", "b", "c"])
    short = p.add_table("summary", "grouped", 3, ["a", "b", "c"])
    short.extra["attrib"] = {"YFormat": "SDN"}
    for i, g in enumerate(groups):
        for r, v in enumerate(g):
            raw.set_cell(i, 0, r, float(v))
        for s, v in enumerate((g.mean(), g.std(ddof=1), len(g))):
            short.set_cell(i, s, 0, float(v))
    a, b = stats.run("anova1", raw, {}), stats.run("anova1", short, {})
    assert b["F"] == pytest.approx(a["F"]) and b["p"] == pytest.approx(a["p"])
    assert [x["p"] for x in b["tukey"]] == pytest.approx([x["p"] for x in a["tukey"]])


def test_dunnett_with_a_pooled_error_matches_scipy():
    rng = np.random.default_rng(2)
    groups = [rng.normal(m, 1, n) for m, n in ((0, 8), (1.0, 6), (0.4, 9))]
    mse = sum(((g - g.mean()) ** 2).sum() for g in groups) / (sum(map(len, groups)) - 3)
    ours = comparisons.family([g.mean() for g in groups], [1 / len(g) for g in groups], [len(g) for g in groups],
                              ["c", "x", "y"], mse, sum(map(len, groups)) - 3, "dunnett")
    theirs = st.dunnett(groups[1], groups[2], control=groups[0], random_state=0).pvalue
    assert [c["p"] for c in ours] == pytest.approx(list(theirs), abs=0.003)


def test_two_way_anova_multiple_comparisons():
    p = Project()
    t = p.add_table("g", "grouped", 3, ["Control", "Drug"])
    data = {(0, 0): [1, 2, 3], (1, 0): [2, 3, 4], (0, 1): [1, 2, 3], (1, 1): [8, 9, 10]}
    for (col, row), values in data.items():
        for s, v in enumerate(values):
            t.set_cell(col, s, row, v)
    result = stats.run("anova2", t, {"compare": "columns_within_rows", "posthoc": "sidak"})
    first, second = result["comparisons"]
    assert first["within"] == "Row 1" and first["mean_difference"] == -1 and second["mean_difference"] == -7
    se = (1.0 * (1 / 3 + 1 / 3)) ** 0.5          # pooled mean square is 1 and one comparison per family
    assert first["p"] == pytest.approx(2 * st.t.sf(1 / se, 8))
    main = stats.run("anova2", t, {"compare": "column_means", "posthoc": "tukey"})["comparisons"]
    assert main[0]["mean_difference"] == pytest.approx(-4)


def make_prism(data_format="y_sd_n", csv_text="Day 1,10,1,3,20,2,3\nDay 2,11,1,3,21,2,3\n", marks=None):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("document.json", json.dumps({"sheets": {"data": ["S1"]}, "sheetAttributesMap": {"S1": {"title": "Weights"}}}))
        z.writestr("data/sheets/S1/sheet.json", json.dumps({"title": "Weights", "table": {
            "uid": "T1", "dataFormat": data_format, "dataSets": ["D1", "D2"], "rowTitlesDataSet": "R1"}}))
        z.writestr("data/sets/D1.json", json.dumps({"uid": "D1", "title": "Control", "replicates": [{"cellAttributes": marks or []}]}))
        z.writestr("data/sets/D2.json", json.dumps({"uid": "D2", "title": "Drug"}))
        z.writestr("data/tables/T1/data.csv", csv_text)
    return out.getvalue()


def test_prism_container_tables_are_read():
    p = prismfile.loads(make_prism())
    t = next(iter(p.tables.values()))
    assert t.name == "Weights" and t.kind == "grouped" and summary.yformat(t) == "SDN"
    assert [c.title for c in t.columns] == ["Control", "Drug"] and t.row_titles == ["Day 1", "Day 2"]
    assert summary.cell(t, 1, 1) == {"mean": 21.0, "sd": 2.0, "n": 3, "low": None, "high": None}
    marked = prismfile.loads(make_prism(marks=[{"rows": "1", "attributes": ["EXCLUDED"]}]))
    assert next(iter(marked.tables.values())).excluded == {(0, 0, 1)}
    with pytest.raises(ValueError, match="not a .prism file"):
        prismfile.loads(b"PK\x03\x04nonsense")


def make_xlsx():
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("xl/sharedStrings.xml", f"<sst {ns}><si><t>Control</t></si><si><t>Drug</t></si></sst>")
        z.writestr("xl/worksheets/sheet1.xml", f'<worksheet {ns}><sheetData>'
                   '<row><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c></row>'
                   '<row><c r="A2"><v>1.5</v></c><c r="B2"><v>2</v></c></row>'
                   '<row><c r="B3"><v>4</v></c></row></sheetData></worksheet>')
    return out.getvalue()


def test_excel_sheet_becomes_a_table():
    assert xlsx.rows(make_xlsx()) == [["Control", "Drug"], ["1.5", "2"], ["", "4"]]
    p = Project()
    t = parse_csv(make_xlsx(), "column", "x", p)
    assert [c.title for c in t.columns] == ["Control", "Drug"] and t.values(1) == [2.0, 4.0] and t.values(0) == [1.5]

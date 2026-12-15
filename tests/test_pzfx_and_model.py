import pytest
from figstat import demo, pzfx, plots
from figstat.model import Project

SAMPLE = """<?xml version="1.0" encoding="UTF-8"?>
<GraphPadPrismFile PrismXMLVersion="5.00">
<Created><OriginalVersion CreatedByProgram="GraphPad Prism" CreatedByVersion="9.0.0.221"/></Created>
<InfoSequence><Ref ID="Info0" Selected="1"/></InfoSequence>
<Info ID="Info0"><Title>Real project</Title><Notes>keep me</Notes><Constant><Name>Experiment Date</Name><Value>2026-01-01</Value></Constant></Info>
<TableSequence><Ref ID="Table0" Selected="1"/><Ref ID="Table1"/><Ref ID="Table2"/></TableSequence>
<Table ID="Table0" XFormat="none" YFormat="replicates" Replicates="1" TableType="OneWay" EVFormat="AsteriskAfterNumber">
<Title>Data 1</Title>
<RowTitlesColumn Width="1"><Subcolumn><d/></Subcolumn></RowTitlesColumn>
<YColumn Width="81" Decimals="1" Subcolumns="1"><Title>Control</Title><Subcolumn><d>1.5</d><d>2</d><d Excluded="1">99</d><d/></Subcolumn></YColumn>
<YColumn Width="81" Decimals="1" Subcolumns="1"><Title>Drug</Title><Subcolumn><d>3</d><d>4.5</d><d>5</d><d>6</d></Subcolumn></YColumn>
<PrismOnlyThing Foo="bar"><Deep>x</Deep></PrismOnlyThing>
</Table>
<Table ID="Table1" XFormat="numbers" YFormat="replicates" Replicates="2" TableType="XY">
<Title>XY data</Title><RowTitlesColumn Width="1"><Subcolumn><d/></Subcolumn></RowTitlesColumn>
<XColumn Width="81" Subcolumns="1"><Title>X</Title><Subcolumn><d>1</d><d>2</d><d>3</d></Subcolumn></XColumn>
<YColumn Width="81" Subcolumns="2"><Title>Y</Title><Subcolumn><d>2</d><d>4</d><d>6</d></Subcolumn><Subcolumn><d>2.2</d><d>3.8</d><d>6.1</d></Subcolumn></YColumn>
</Table>
<Table ID="Table2" TableType="Nested"><Title>Chi-square</Title><Opaque>never touch</Opaque></Table>
<Sheet ID="Graph0"><Title>Prism graph we cannot interpret</Title></Sheet>
</GraphPadPrismFile>"""


def test_load_reads_tables_blanks_and_exclusions():
    p = pzfx.loads(SAMPLE)
    t = p.tables["Table0"]
    assert t.kind == "column" and [c.title for c in t.columns] == ["Control", "Drug"]
    assert t.columns[0].subcolumns[0] == [1.5, 2.0, 99.0, None]
    assert (0, 0, 2) in t.excluded
    assert t.values(0) == [1.5, 2.0]  # excluded and blank dropped
    xy = p.tables["Table1"]
    assert xy.kind == "xy" and len(xy.columns[0].subcolumns) == 2 and xy.x.subcolumns[0] == [1, 2, 3]
    assert p.file_extra["unmodeled"][0]["type"] == "Nested"
    assert p.name == "Real project"


def test_roundtrip_preserves_unknown_content_and_edits_apply():
    p = pzfx.loads(SAMPLE)
    p.tables["Table0"].set_cell(1, 0, 0, 10)
    q = pzfx.loads(pzfx.dumps(p))
    assert q.tables["Table0"].columns[1].subcolumns[0][0] == 10
    root = q.file_extra["root"]
    assert root.find("Table/PrismOnlyThing/Deep").text == "x"
    assert root.find("Table/PrismOnlyThing").get("Foo") == "bar"
    assert root.find("Sheet/Title").text == "Prism graph we cannot interpret"
    assert root.find("Table[@ID='Table2']/Opaque").text == "never touch"
    assert root.find("Info/Notes").text == "keep me"
    assert (0, 0, 2) in q.tables["Table0"].excluded
    assert q.tables["Table0"].columns[0].subcolumns[0][3] is None
    assert root.find("Table[@ID='Table0']").get("EVFormat") == "AsteriskAfterNumber"
    assert [r.get("ID") for r in root.find("TableSequence")] == ["Table0", "Table1", "Table2"]


def test_roundtrip_is_stable():
    once = pzfx.dumps(pzfx.loads(SAMPLE))
    assert pzfx.dumps(pzfx.loads(once)) == once


def test_new_table_and_deleted_table_roundtrip():
    p = pzfx.loads(SAMPLE)
    n = p.add_table("Brand new", "column", columns=["A"])
    n.set_cell(0, 0, 0, 7)
    p.remove_table("Table1")
    q = pzfx.loads(pzfx.dumps(p))
    assert "Table1" not in q.tables and q.tables[n.id].columns[0].subcolumns[0][0] == 7
    root = q.file_extra["root"]
    assert "Table2" in [r.get("ID") for r in root.find("TableSequence")]  # unmodeled stays listed
    assert root.find("Table[@ID='Table2']") is not None


def test_definitions_survive_in_the_file_and_stay_linked():
    p = demo.build()
    q = pzfx.loads(pzfx.dumps(p))
    assert set(q.analyses) == set(p.analyses) and set(q.graphs) == set(p.graphs)
    g = q.graphs["Graph2"]
    assert g.analysis == "Analysis2" and q.analyses[g.analysis].type == "nonlin"
    assert q.result("Analysis0")["F"] == pytest.approx(p.result("Analysis0")["F"])
    from xml.etree import ElementTree as ET
    assert b"FigStat.definitions" in pzfx.dumps(p)
    ET.fromstring(pzfx.dumps(p))  # well-formed


def test_rejects_non_prism_xml():
    with pytest.raises(ValueError):
        pzfx.loads("<other/>")


# --------------------------------------------------------------------- the dynamic-link requirement
def test_editing_data_updates_dependent_analysis_and_graph():
    p = demo.build()
    before = p.result("Analysis0")["F"]
    img1 = p.render("Graph0")
    stale_check = p.analyses["Analysis0"]
    p.tables["Table0"].set_cell(0, 0, 0, 40.0)
    assert p.is_stale("Analysis0")  # flagged until read
    after = p.result("Analysis0")["F"]
    assert after != before and not p.is_stale("Analysis0")
    assert p.render("Graph0") != img1  # graph redrawn from the new data
    assert stale_check.type == "anova1"


def test_fit_overlay_follows_the_data():
    p = demo.build()
    c1 = p.result("Analysis2")["parameters"][2]["value"]  # EC50
    t = p.tables["Table1"]
    for r in range(7):
        for s in range(3):
            t.set_cell(0, s, r, float(t.columns[0].subcolumns[s][r]) * 0.2 + 80 * (r > 3))
    assert p.result("Analysis2").get("error") or p.result("Analysis2")["parameters"][2]["value"] != c1


def test_deleting_a_table_removes_dependents():
    p = demo.build()
    p.remove_table("Table1")
    assert "Analysis2" not in p.analyses and "Graph2" not in p.graphs


def test_cell_parsing():
    p = Project(); t = p.add_table("t", columns=["A"])
    t.set_cell(0, 0, 0, "1,5"); t.set_cell(0, 0, 1, " 2 "); t.set_cell(0, 0, 2, ""); t.set_cell(0, 0, 3, "abc")
    assert t.columns[0].subcolumns[0] == [1.5, 2.0, None, "abc"]


# --------------------------------------------------------------------- export formats
@pytest.mark.parametrize("fmt,magic", [("png", b"\x89PNG"), ("pdf", b"%PDF"), ("eps", b"%!PS-Adobe"), ("tiff", (b"II*\x00", b"MM\x00*")), ("svg", b"<?xml")])
def test_every_graph_exports_in_every_required_format(fmt, magic):
    p = demo.build()
    for gid in p.graphs:
        data = p.render(gid, fmt, 120)
        assert data.startswith(magic), (gid, fmt, data[:12])
        assert len(data) > 1000


def test_dpi_changes_png_size_and_bad_format_rejected():
    from PIL import Image
    import io
    p = demo.build()
    a = Image.open(io.BytesIO(p.render("Graph0", "png", 72))).size
    b = Image.open(io.BytesIO(p.render("Graph0", "png", 300))).size
    assert b[0] > 3 * a[0]
    with pytest.raises(ValueError):
        p.render("Graph0", "bmp")


def test_tiff_is_lzw_compressed_and_readable():
    from PIL import Image
    import io
    im = Image.open(io.BytesIO(demo.build().render("Graph1", "tiff", 200)))
    assert im.format == "TIFF" and im.info.get("compression") == "tiff_lzw"


def test_graph_errors_are_clear():
    p = Project(); t = p.add_table("t", columns=["A"]); t.set_cell(0, 0, 0, 1)
    g = p.add_graph("survival", t.id)
    with pytest.raises(ValueError, match="survival"):
        p.render(g.id)
    assert set(plots.FORMATS) == {"png", "pdf", "eps", "tiff", "svg"}

# `.pzfx` support

`.pzfx` is the XML project format of GraphPad Prism. This implementation is based on the publicly known structure of the format (as used by open-source readers) and is tested with 23 files written by Prism. FigStat is not affiliated with GraphPad.

## What is read and written

```xml
<GraphPadPrismFile PrismXMLVersion="5.00">
  <Created>…</Created>
  <InfoSequence><Ref ID="Info0"/></InfoSequence>
  <Info ID="Info0"><Title/><Notes/><Constant><Name/><Value/></Constant></Info>
  <TableSequence><Ref ID="Table0"/>…</TableSequence>
  <Table ID="Table0" XFormat="none" YFormat="replicates" Replicates="3" TableType="OneWay|TwoWay|XY|Survival">
    <Title/>
    <RowTitlesColumn><Subcolumn><d/>…</Subcolumn></RowTitlesColumn>
    <XColumn Subcolumns="1"><Title/><Subcolumn><d>…</d></Subcolumn></XColumn>      <!-- XY, Survival -->
    <YColumn Subcolumns="3"><Title/><Subcolumn><d>…</d></Subcolumn> …</YColumn>
  </Table>
</GraphPadPrismFile>
```

- `<d/>` is a blank cell; `<d Excluded="1">` is an excluded value (kept, ignored by analyses).
- Column, XY, grouped, contingency, survival, parts-of-whole, multiple-variables and nested tables are editable. Anything else is kept verbatim and listed as "not shown" after import.

## What is preserved, not interpreted

Every other element or attribute (Prism's own analyses, graphs, layouts, extra info sheets, unknown table children) is kept in the file structure and written back. `tests/test_pzfx_and_model.py::test_roundtrip_preserves_unknown_content_and_edits_apply` and `test_roundtrip_is_stable` cover this.

Consequence: opening and saving a Prism file in FigStat does not delete Prism's analyses and graphs, but FigStat does not display, edit or recompute them.

## How FigStat stores its own analyses and graphs

As JSON in one standard `<Info><Constant>` named `FigStat.definitions`. The file stays a valid Prism document; Prism would show it as an ordinary constant.

## How to validate

1. Collect real files: one per table type, with replicates, blanks, excluded values, text row titles.
2. Load and save each with `figstat.pzfx`, then open the result in GraphPad Prism and compare tables, titles and analyses.
3. Add each file as a fixture and a round-trip test.

## Real-file check

23 files written by GraphPad Prism (from the MIT-licensed R package `pzfx`, in `demo-data/prism-real-pzfx/`) load and round-trip with every table kept (`tests/test_real_prism_files.py`). Not yet done: opening FigStat's saved output in Prism itself.

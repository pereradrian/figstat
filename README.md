# FigStat

![Four graphs made with FigStat: bars with significance stars, a dose-response fit, grouped bars and survival curves](docs/example.png)

Statistics and scientific graphs for laboratories, in the browser. Data tables, analyses and graphs stay **linked**: change a value and every result and graph follows. It opens and saves Prism `.pzfx` files.

- **46 analyses**: t tests, ANOVA with multiple comparisons, repeated measures and mixed models, non-parametric tests, nested data, linear and non-linear regression, dose response, survival, Cox, PCA, clustering and more.
- **49 curve equations** plus your own.
- **27 graph types**, with significance stars that follow the data. Export to PNG, TIFF, PDF, EPS and SVG.
- **Imports** `.pzfx`, `.prism` (data tables), Excel, CSV and pasted cells.
- **Your data stay with you**: it runs on your own computer, or on a server your lab runs.

FigStat is an independent project. It is not made by, affiliated with or endorsed by GraphPad. Prism is a trademark of its owner and is named here only to describe file compatibility.

## Start

**Without Python:** download the package for your system from [Releases](https://github.com/pereradrian/figstat/releases), unpack it and start `FigStat`.

The packages are not code-signed yet, so Windows and macOS may ask you to confirm the first start. On Windows choose *More info*, then *Run anyway*. On macOS, allow it under *System Settings, Privacy & Security*.

**With Python 3.11 or newer:**

```
pip install https://github.com/pereradrian/figstat/archive/refs/heads/main.zip
figstat
```

Your browser opens on your projects. There is no account, and only your own computer can reach it. Create a project with *Start with example data* to look around, or drop a `.pzfx` file on the Projects page.

## For a group

Run one shared server with an account for each person; everybody else only needs a browser:

```
figstat user add ana@example.org
figstat serve
```

Docker, HTTPS, Google and Microsoft sign-in and backups: [docs/server.md](docs/server.md).

## Know the limits

- **Check important results with a second program before you publish them.** The methods are standard and tested against reference values, but this is young software.
- Prism's own analyses and graph styling are kept inside a `.pzfx` file and written back, but FigStat does not show or recalculate them. `.prism` files bring data tables only.
- Files saved by FigStat have not yet been tested in Prism itself. Keep your originals.
- Defaults can differ between programs. For example, the t test here uses Welch's correction unless you tick *Assume equal variances*.
- You can click parts of a graph to edit them, but not drag objects or draw shapes.
- Developed and tested on Windows. Reports from macOS and Linux are welcome.

## Contributing

This is a spare-time project, so there is no guaranteed support. The most useful contributions are:

- a `.pzfx` file that opens wrongly, **without confidential data**;
- a result that differs from a reference, with the numbers and the source;
- something a Prism user expected and did not find.

Set up with `pip install -e ".[test]"` and run the tests with `python -m pytest -q`. New statistics need a test against a published or independently calculated value.

## Licence

Copyright (C) 2026 Adrián Muñoz Perera.

FigStat is free software under the [GNU Affero General Public License](LICENSE), version 3 or later. You may use, study, change and share it. If you offer a modified version to others over a network, you must offer them its source code. It comes without any warranty.

The files in `demo-data/prism-real-pzfx/` come from the R package [pzfx](https://github.com/Yue-Jiang/pzfx) and keep their own [MIT licence](demo-data/prism-real-pzfx/LICENSE-pzfx).

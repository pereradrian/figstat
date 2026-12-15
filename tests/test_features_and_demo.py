"""The extended analyses, calculators, graphs, derived tables, the frozen demo and collaboration."""
import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import numpy as np
import pytest
from scipy import stats as st

from figstat import calculators, catalog, demo, plots, pzfx, stats, transforms
from figstat.auth import Store
from figstat.model import Project
from figstat.server import Workspace, make_handler



def column_project(columns):
    p = Project("t")
    t = p.add_table("d", "column", columns=list(columns))
    for c, values in enumerate(columns.values()):
        for r, v in enumerate(values):
            t.set_cell(c, 0, r, v)
    return p, t


def result(p, t, kind, **params):
    r = p.result(p.add_analysis(t.id, kind, params).id)
    assert "error" not in r, r
    return r


# ---------------------------------------------------------------- analyses against independent references
def test_nonparametric_and_post_tests_match_scipy():
    rng = np.random.default_rng(1)
    data = {n: rng.normal(m, 2, 10).round(2).tolist() for n, m in (("a", 10), ("b", 12), ("c", 15))}
    p, t = column_project(data)
    a, b, c = data.values()
    assert result(p, t, "mannwhitney", columns=[0, 1])["p"] == pytest.approx(st.mannwhitneyu(a, b).pvalue)
    assert result(p, t, "kruskal")["H"] == pytest.approx(st.kruskal(a, b, c).statistic)
    assert result(p, t, "friedman")["p"] == pytest.approx(st.friedmanchisquare(a, b, c).pvalue)
    d = result(p, t, "anova1", posthoc="dunnett", control=0)["comparisons"]
    assert [x["b"] for x in d] == ["a", "a"]
    assert d[1]["p"] == pytest.approx(st.dunnett(b, c, control=a, random_state=0).pvalue[1], abs=2e-3)
    assert len(result(p, t, "anova1", posthoc="sidak")["comparisons"]) == 3


def test_repeated_measures_with_two_conditions_equals_paired_t():
    p, t = column_project({"before": [5, 6, 7, 5, 8, 6], "after": [7, 7, 9, 6, 11, 7]})
    paired = result(p, t, "ttest", paired=True)
    rm = result(p, t, "rm_anova")
    assert rm["F"] == pytest.approx(paired["t"] ** 2)
    assert rm["p"] == pytest.approx(paired["p"])


def test_contingency_and_outliers():
    p = Project("c")
    t = p.add_table("d", "contingency", columns=["yes", "no"])
    for r, (a, b) in enumerate([(38, 12), (22, 28)]):
        t.set_cell(0, 0, r, a)
        t.set_cell(1, 0, r, b)
    r = result(p, t, "contingency")
    assert r["fisher_exact_p"] == pytest.approx(st.fisher_exact([[38, 12], [22, 28]])[1])
    assert r["odds_ratio"] == pytest.approx(38 * 28 / (12 * 22))
    p2, t2 = column_project({"v": [4.1, 3.8, 4.5, 4.0, 4.3, 19.0]})
    assert result(p2, t2, "outliers")["groups"][0]["outliers"] == 1


def multivar(columns):
    p = Project("m")
    t = p.add_table("d", "multivar", columns=list(columns))
    for c, values in enumerate(columns.values()):
        for r, v in enumerate(values):
            t.set_cell(c, 0, r, v)
    return p, t


def test_multiple_regression_recovers_coefficients_and_text_predictor():
    x = np.arange(20, dtype=float)
    group = ["a", "b"] * 10
    y = 3 + 2 * x + np.array([0, 5] * 10)
    p, t = multivar({"y": y.tolist(), "x": x.tolist(), "g": group})
    values = {q["name"]: q["value"] for q in result(p, t, "multiple_regression", outcome=0)["parameters"]}
    assert values == pytest.approx({"Intercept": 3, "x": 2, "g[b]": 5})


def test_logistic_and_cox_score_equations_hold():
    rng = np.random.default_rng(2)
    x = rng.normal(0, 1, 200)
    y = (rng.random(200) < 1 / (1 + np.exp(-(0.5 + 1.2 * x)))).astype(float)
    p, t = multivar({"y": y.tolist(), "x": x.tolist()})
    r = result(p, t, "logistic_regression", outcome=0)
    b0, b1 = (q["value"] for q in r["parameters"])
    assert np.sum(y - 1 / (1 + np.exp(-(b0 + b1 * x)))) == pytest.approx(0, abs=1e-6)
    assert 0.8 < b1 < 1.7

    group = rng.integers(0, 2, 300)
    time = rng.exponential(1 / np.where(group == 1, 0.5, 1.0))
    p2, t2 = multivar({"time": time.tolist(), "event": [1.0] * 300, "g": group.astype(float).tolist()})
    cox = result(p2, t2, "cox", time=0, event=1)
    assert 0.35 < cox["parameters"][0]["hazard_ratio"] < 0.7 and cox["p"] < 0.001


def test_clustering_and_pca_find_obvious_groups():
    data = {"a": [1, 1.1, 0.9, 8, 8.1, 7.9], "b": [2, 2.1, 1.9, 9, 9.2, 8.8]}
    p, t = multivar(data)
    for kind in ("hierarchical", "kmeans"):
        assignment = result(p, t, kind, clusters=2)["assignment"]
        assert len(set(assignment[:3])) == 1 and len(set(assignment[3:])) == 1 and assignment[0] != assignment[3]
    assert result(p, t, "pca")["groups"][0]["percent_of_variance"] > 99


def test_dose_response_and_own_equation_recover_parameters():
    p = Project("x")
    t = p.add_table("d", "xy", columns=["y"])
    for r, x in enumerate([0.1, 0.3, 1, 3, 10, 30, 100, 300]):
        t.set_cell(-1, 0, r, x)
        t.set_cell(0, 0, r, 100 / (1 + (x / 7) ** 1.3))
    row = result(p, t, "dose_response")["groups"][0]
    assert row["measure"] == "IC50" and row["value"] == pytest.approx(7, rel=1e-3)

    t2 = p.add_table("e", "xy", columns=["y"])
    for r in range(10):
        t2.set_cell(-1, 0, r, r)
        t2.set_cell(0, 0, r, 2 + 3 * r)
    fit = result(p, t2, "nonlin", model="custom", equation="Y = B + M*X", unknowns="11")
    assert [q["value"] for q in fit["parameters"]] == pytest.approx([2, 3])
    assert fit["interpolated"][0]["interpolated_x"] == pytest.approx(3, abs=0.01)
    held = result(p, t2, "nonlin", model="custom", equation="B + M*X", fixed="B=2")
    assert [q["name"] for q in held["parameters"]] == ["M"]


@pytest.mark.parametrize("text", ["__import__('os')", "X.real", "open('x')", "[1,2]", "lambda: 1", "A if B else C"])
def test_formulas_cannot_run_code(text):
    with pytest.raises(ValueError):
        transforms.compile_equation(text)
    with pytest.raises(ValueError):
        transforms.compile_formula(text, 3)


def test_derived_table_follows_its_source_and_survives_saving():
    p, t = column_project({"a": [10, 100], "b": [1, 2]})
    new = p.add_table("log", "column")
    spec = {"source": t.id, "op": "log10"}
    transforms.rebuild(new, t, spec)
    new.extra.update(derived=spec, source_rev=t.rev)
    assert new.values(0) == [1, 2]
    t.set_cell(0, 0, 0, 1000)
    p.overview()
    assert new.values(0) == [3, 2]
    again = pzfx.loads(pzfx.dumps(p))
    assert again.tables[new.id].extra["derived"]["op"] == "log10"


# ---------------------------------------------------------------- calculators and catalogue
def test_every_calculator_runs_with_its_defaults():
    for c in calculators.listing():
        assert calculators.run(c["id"], {}), c["id"]


def test_sample_size_matches_the_textbook_value():
    r = calculators.run("sample_size", {"design": "unpaired", "effect": 0.5, "power": 80, "alpha": 0.05})
    assert r["n"] == 64


def test_catalogue_covers_every_analysis_and_graph():
    listed = {a["id"] for a in catalog.listing()["analyses"]}
    assert listed == set(stats.ANALYSES)
    assert {g["id"] for g in catalog.listing()["graphs"]} == set(plots.DRAW)


def test_every_demo_analysis_and_graph_works():
    kinds = set()
    for pid, raw in demo.originals().items():
        p = pzfx.loads(raw)
        for a in p.analyses.values():
            assert "error" not in p.result(a.id), (pid, a.name, p.result(a.id))
        for g in p.graphs.values():
            kinds.add(g.kind)
            assert p.render(g.id, "png", 50)[:4] == b"\x89PNG", (pid, g.name)
    assert kinds == set(plots.DRAW) - {"line"}


# ---------------------------------------------------------------- HTTP: demo space and collaboration
class Client:
    def __init__(self, port):
        self.base, self.cookie = f"http://127.0.0.1:{port}", ""

    def req(self, method, path, body=None):
        r = urllib.request.Request(self.base + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                   headers={"X-FigStat": "1", "Content-Type": "application/json", "Cookie": self.cookie})
        try:
            with urllib.request.urlopen(r) as answer:
                raw, headers, status = answer.read(), answer.headers, answer.status
        except urllib.error.HTTPError as e:
            raw, headers, status = e.read(), e.headers, e.code
        if headers.get("Set-Cookie"):
            self.cookie = headers["Set-Cookie"].split(";")[0]
        try:
            return status, json.loads(raw)
        except (ValueError, UnicodeDecodeError):
            return status, raw


@pytest.fixture()
def server(tmp_path):
    store = Store(str(tmp_path))
    for email in ("alice@example.org", "bob@example.org"):
        store.add(email)
    cfg = {"base_url": "http://127.0.0.1", "providers": {}, "dev_login": True, "demo": {"user": "guest", "password": "guest-pass"}}
    srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(store, Workspace(str(tmp_path)), cfg))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv.server_address[1], tmp_path
    srv.shutdown()


def visitor(port):
    c = Client(port)
    assert c.req("POST", "/api/auth/demo", {"user": "guest", "password": "guest-pass"})[0] == 200
    return c


def first_cell(c, pid="Demo-experiment"):
    return c.req("GET", f"/api/projects/{pid}/tables/Table0")[1]["rows_data"][0]["cells"][0][0]


def test_demo_changes_are_private_never_saved_and_resettable(server):
    port, data = server
    assert Client(port).req("POST", "/api/auth/demo", {"user": "guest", "password": "wrong"})[0] == 401
    one, two = visitor(port), visitor(port)
    original = first_cell(one)
    assert one.req("POST", "/api/projects/Demo-experiment/tables/Table0/cell", {"col": 0, "sub": 0, "row": 0, "value": 999})[0] == 200
    assert first_cell(one) == 999 and first_cell(two) == original and first_cell(visitor(port)) == original
    assert one.req("DELETE", "/api/projects/Patient-cohort")[0] == 200
    assert "Patient-cohort" not in [p["id"] for p in one.req("GET", "/api/projects")[1]["projects"]]
    assert "Patient-cohort" in [p["id"] for p in two.req("GET", "/api/projects")[1]["projects"]]
    one.req("POST", "/api/projects", {"name": "mine", "demo": True})
    assert not (data / "users").exists() or not list((data / "users").rglob("*.pzfx"))
    one.req("POST", "/api/demo/reset", {})
    assert first_cell(one) == original and len(one.req("GET", "/api/projects")[1]["projects"]) == len(demo.originals())


def test_demo_cannot_share_or_reach_real_projects(server):
    port, _ = server
    alice = Client(port)
    alice.req("POST", "/api/auth/dev", {"email": "alice@example.org"})
    pid = alice.req("POST", "/api/projects", {"name": "secret", "demo": True})[1]["id"]
    guest = visitor(port)
    assert guest.req("GET", f"/api/projects/alice@example.org~{pid}/overview")[0] == 404
    assert guest.req("GET", f"/api/projects/{pid}/overview")[0] == 404
    assert guest.req("GET", "/api/groups")[0] == 403
    assert guest.req("POST", "/api/projects/Demo-experiment/share", {"with": "bob@example.org", "role": "edit"})[0] == 403


def test_feedback_is_acknowledged_once(server):
    port, data = server
    guest = visitor(port)
    for _ in range(2):
        status, answer = guest.req("POST", "/api/feedback", {"id": "abc", "text": "please add violins"})
        assert status == 200 and answer["received"] == "abc"
    assert len((data / "feedback.jsonl").read_text(encoding="utf-8").splitlines()) == 1


def test_sharing_roles_versions_and_comments(server):
    port, _ = server
    alice, bob = Client(port), Client(port)
    alice.req("POST", "/api/auth/dev", {"email": "alice@example.org"})
    bob.req("POST", "/api/auth/dev", {"email": "bob@example.org"})
    pid = alice.req("POST", "/api/projects", {"name": "joint", "demo": True})[1]["id"]
    shared = f"/api/projects/alice@example.org~{pid}"
    assert bob.req("GET", shared + "/overview")[0] == 404
    assert alice.req("POST", f"/api/projects/{pid}/share", {"with": "bob@example.org", "role": "view"})[0] == 200
    assert bob.req("GET", shared + "/overview")[1]["role"] == "view"
    cell = {"col": 0, "sub": 0, "row": 0, "value": 7}
    assert bob.req("POST", shared + "/tables/Table0/cell", cell)[0] == 403
    assert bob.req("POST", shared + "/comments", {"text": "looks good"})[0] == 200
    alice.req("POST", "/api/groups", {"name": "lab", "members": "bob@example.org"})
    alice.req("POST", f"/api/projects/{pid}/share", {"with": "lab", "role": "edit"})
    alice.req("POST", f"/api/projects/{pid}/versions", {"label": "start"})
    assert bob.req("POST", shared + "/tables/Table0/cell", cell)[0] == 200
    version = alice.req("GET", f"/api/projects/{pid}/versions")[1]["versions"][0]["id"]
    assert alice.req("POST", f"/api/projects/{pid}/versions", {"restore": version})[0] == 200
    assert alice.req("GET", f"/api/projects/{pid}/tables/Table0")[1]["rows_data"][0]["cells"][0][0] != 7
    assert bob.req("DELETE", shared)[0] == 403


def test_table_tools_layout_and_limits(server):
    port, _ = server
    guest = visitor(port)
    base = "/api/projects/Demo-experiment"
    assert guest.req("POST", base + "/tables/Table0/freeze", {"frozen": True})[0] == 200
    assert guest.req("POST", base + "/tables/Table0/cell", {"col": 0, "row": 0, "value": 1})[0] == 400
    assert guest.req("POST", base + "/tables/Table0/duplicate", {})[0] == 200
    assert guest.req("POST", base + "/tables/Table0/transpose", {})[0] == 200
    assert guest.req("GET", base + "/tables/Table0/data.csv")[1].startswith(b"Control,Drug A,Drug B")
    assert guest.req("POST", base + "/derive", {"table": "Table0", "op": "formula", "formula": "B/A"})[0] == 200
    assert guest.req("GET", base + "/layout?graphs=Graph0,Graph1")[1][:4] == b"\x89PNG"
    assert guest.req("POST", base + "/tables/Table1/cell", {"col": 0, "row": 10 ** 9, "value": 1})[0] == 400

"""HTTP server: browser UI + JSON API. Each user has their own projects, stored as .pzfx files."""
from __future__ import annotations
import csv
import hmac
import io
import json
import math
import os
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs, unquote, quote

from . import stats_nested, site, pptx, pzfx, prismfile, xlsx, summary, demo, plots, catalog, calculators, transforms, config as config_mod
from .spaces import DemoSpaces, Collaboration, DEMO_PREFIX, DEMO_UPLOAD
from .auth import Store, norm_email
from .oidc import Oidc, OidcError, LABELS
from .mailer import SmtpMailer, ConsoleMailer
from .model import Project, parse_value, MAX_ROWS, MAX_COLUMNS

HERE = os.path.dirname(os.path.abspath(__file__))
MAX_BODY = 50 * 1024 * 1024
PID_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")


def clean(o):
    if isinstance(o, float):
        return o if math.isfinite(o) else None
    if isinstance(o, dict):
        return {str(k): clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [clean(v) for v in o]
    return o


class Workspace:
    """Projects per user, kept in memory, autosaved to data/users/<user>/<id>.pzfx."""

    def __init__(self, data_dir):
        self.dir = data_dir
        self.cache: dict[tuple[str, str], Project] = {}
        self.lock = threading.RLock()

    def _path(self, user, pid):
        if not PID_RE.match(pid):
            raise KeyError("bad project id")
        return os.path.join(self.dir, "users", user, pid + ".pzfx")

    def list(self, user):
        d = os.path.join(self.dir, "users", user)
        os.makedirs(d, exist_ok=True)
        out = []
        for f in sorted(os.listdir(d)):
            if f.endswith(".pzfx"):
                p = os.path.join(d, f)
                out.append({"id": f[:-5], "bytes": os.path.getsize(p), "modified": os.path.getmtime(p)})
        return out

    def get(self, user, pid) -> Project:
        with self.lock:
            k = (user, pid)
            if k not in self.cache:
                p = self._path(user, pid)
                if not os.path.exists(p):
                    raise KeyError("project not found")
                self.cache[k] = pzfx.load(p)
            return self.cache[k]

    def save(self, user, pid):
        with self.lock:
            p = self._path(user, pid)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            tmp = p + ".tmp"
            pzfx.save(self.cache[(user, pid)], tmp)
            os.replace(tmp, p)

    def create(self, user, name, project):
        with self.lock:
            base = re.sub(r"[^A-Za-z0-9_-]+", "-", name).strip("-")[:36] or "project"
            pid, n = base, 1
            while os.path.exists(self._path(user, pid)):
                n += 1
                pid = f"{base}-{n}"
            project.name = name
            self.cache[(user, pid)] = project
            self.save(user, pid)
            return pid

    def delete(self, user, pid):
        with self.lock:
            p = self._path(user, pid)
            if not os.path.exists(p):
                raise KeyError("project not found")
            os.remove(p)
            self.cache.pop((user, pid), None)


def parse_csv(raw: bytes, kind: str, name: str, proj: Project):
    """A new table from CSV, tab-separated text or an .xlsx sheet whose first line holds the column names."""
    if raw[:2] == b"PK":
        rows = xlsx.rows(raw)
    else:
        text = raw.decode("utf-8-sig", errors="replace")
        first = text.split("\n", 1)[0]
        delimiter = "\t" if "\t" in first else ";" if first.count(";") > first.count(",") else ","
        rows = [r for r in csv.reader(io.StringIO(text, newline=""), delimiter=delimiter) if any(c.strip() for c in r)]
    if len(rows) < 2:
        raise ValueError("the file needs a line of column names and at least one line of data")
    head, body = rows[0], rows[1:]
    if len(body) > MAX_ROWS or len(head) > MAX_COLUMNS:
        raise ValueError(f"at most {MAX_ROWS} rows and {MAX_COLUMNS} columns")
    numeric = lambda v: isinstance(parse_value(v), (float, type(None)))
    labelled = kind != "multivar" and not all(numeric(r[0]) for r in body if r)
    first_data = 1 if labelled or kind in ("xy", "survival") else 0
    t = proj.add_table(name, kind, 1, [h.strip() or f"Column {i + 1}" for i, h in enumerate(head[first_data:])])
    if kind in ("xy", "survival"):
        t.x.title = head[0].strip() or "X"
    for r, row in enumerate(body):
        t.ensure_rows(r + 1)
        if labelled and kind not in ("xy", "survival"):
            t.set_row_title(r, row[0].strip())
        if kind in ("xy", "survival") and row:
            t.set_cell(-1, 0, r, row[0])
        for c, value in enumerate(row[first_data:first_data + len(t.columns)]):
            t.set_cell(c, 0, r, value)
    return t


def table_csv(t) -> str:
    out = io.StringIO()
    w = csv.writer(out)
    head = (["Row"] if any(t.row_titles) else []) + ([t.x.title] if t.x else [])
    for c in t.columns:
        head += [c.title if len(c.subcolumns) == 1 else f"{c.title} {i + 1}" for i in range(len(c.subcolumns))]
    w.writerow(head)
    for r, row in enumerate(t.grid()):
        line = ([row["title"]] if any(t.row_titles) else []) + ([row["x"][0]] if t.x else [])
        line += [v for cell in row["cells"] for v in cell]
        # a text cell that starts with = + @ would run as a formula in a spreadsheet
        w.writerow(["'" + v if isinstance(v, str) and v[:1] in ("=", "+", "@", "-") else "" if v is None else v for v in line])
    return out.getvalue()


def transpose(proj: Project, t):
    if t.x is not None or t.kind == "multivar":
        raise ValueError("only column, grouped, contingency and parts-of-whole tables can be transposed")
    names = [t.row_titles[r] if r < len(t.row_titles) and t.row_titles[r] else str(r + 1) for r in range(t.n_rows())]
    new = proj.add_table(f"{t.name} (transposed)", "column" if t.kind == "parts" else t.kind, 1, names[:MAX_COLUMNS])
    for c, column in enumerate(t.columns):
        new.set_row_title(c, column.title)
        for r in range(len(new.columns)):
            value = column.subcolumns[0][r] if r < len(column.subcolumns[0]) else None
            new.set_cell(r, 0, c, value)
    return new


def starter_graphs(proj: Project):
    """A file from another program arrives with data only: give each table a graph to look at."""
    kinds = {"column": "dots", "xy": "scatter", "grouped": "grouped", "contingency": "stacked_contingency", "parts": "pie"}
    for t in list(proj.tables.values()):
        if not t.columns or not t.n_rows():
            continue
        if t.kind == "survival":
            a = proj.add_analysis(t.id, "survival", {}, "Survival - " + t.name)
            proj.add_graph("survival", t.id, a.id, {}, t.name)
        elif t.kind in kinds:
            kind = "grouped" if summary.yformat(t) and t.kind == "column" else kinds[t.kind]
            proj.add_graph(kind, t.id, None, {}, t.name)


def make_handler(store: Store, ws: Workspace, cfg=None, oidc=None, mailer=None, local=None):
    """`local` (desktop.Local) selects the single-user edition (this computer only, no accounts)."""
    cfg = cfg or {"base_url": "http://127.0.0.1:8780", "providers": {}}
    oidc = oidc or Oidc(cfg)
    demos = None if local else DemoSpaces(demo.originals())
    collab = Collaboration(ws.dir)
    demo_login = cfg.get("demo") or {}

    class H(BaseHTTPRequestHandler):
        server_version = "FigStat"

        def log_message(self, *a):
            pass

        # ---- sign-in helpers ---------------------------------------------------------------
        def session_cookie(self, sid):
            return f"sid={sid}; HttpOnly; SameSite=Lax; Path=/; Max-Age=43200" + ("; Secure" if os.environ.get("FIGSTAT_SECURE") == "1" else "")

        def dev_ok(self):
            """Passwordless sign-in for local demos only: explicit config, loopback client, loopback base URL."""
            return (cfg.get("dev_login") is True and self.client_address[0] in ("127.0.0.1", "::1")
                    and urlparse(cfg["base_url"]).hostname in ("127.0.0.1", "localhost", "::1"))

        def redirect(self, location, cookies=()):
            self.send_response(302)
            self.send_header("Location", location)
            self.send_header("Content-Length", "0")
            self.send_header("Cache-Control", "no-store")
            for c in cookies:
                self.send_header("Set-Cookie", c)
            self.end_headers()

        def fail(self, msg):
            self.redirect("/#error=" + quote(str(msg)), ["oidc_state=; Max-Age=0; Path=/auth"])

        def oidc_begin(self, name):
            try:
                url, state = oidc.begin(name)
            except OidcError as e:
                return self.fail(e)
            self.redirect(url, [f"oidc_state={state}; HttpOnly; SameSite=Lax; Path=/auth; Max-Age=600" + ("; Secure" if os.environ.get("FIGSTAT_SECURE") == "1" else "")])

        def oidc_callback(self, name, q):
            g = lambda k: (q.get(k) or [""])[0]
            if g("error"):
                return self.fail(g("error_description") or g("error"))
            try:
                email = oidc.finish(name, g("code"), g("state"), self.cookie("oidc_state") or "")
                sid = store.start_session(email, name)
            except (OidcError, PermissionError, ValueError) as e:
                return self.fail(e)
            self.redirect("/", [self.session_cookie(sid), "oidc_state=; Max-Age=0; Path=/auth"])

        # ---- helpers ---------------------------------------------------------------------
        def send(self, body, ctype="application/json", code=200, headers=None):
            b = body if isinstance(body, bytes) else body.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", ctype + ("; charset=utf-8" if ctype.startswith("text") or "json" in ctype else ""))
            self.send_header("Content-Length", str(len(b)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' blob: data:; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'")
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(b)

        def js(self, obj, code=200, headers=None):
            self.send(json.dumps(clean(obj), ensure_ascii=False), code=code, headers=headers)

        def err(self, msg, code=400):
            self.js({"error": str(msg)}, code)

        def cookie(self, name):
            # not SimpleCookie: cookies are shared by every service on a host, and one malformed entry made it raise
            for part in self.headers.get("Cookie", "").split(";"):
                key, eq, value = part.strip().partition("=")
                if eq and key == name:
                    return value
            return None

        def sid(self):
            return self.cookie("sid")

        def _read(self):
            if getattr(self, "_raw", None) is None:
                n = int(self.headers.get("Content-Length") or 0)
                if n > MAX_BODY:
                    self._raw = b""
                    raise ValueError("file too large")
                self._raw = self.rfile.read(n) if n else b""
            return self._raw

        def body(self, raw=False):
            data = self._read()
            return data if raw else (json.loads(data) if data else {})

        # ---- dispatch --------------------------------------------------------------------
        def do_GET(self): self.route("GET")
        def do_POST(self): self.route("POST")
        def do_PUT(self): self.route("PUT")
        def do_DELETE(self): self.route("DELETE")

        def local_gate(self, method, u, q):
            """Single-user edition. True when the request was answered here."""
            if self.headers.get("Host", "") not in local.hosts():
                self.send("forbidden", "text/plain", 403)
                return True
            if method == "GET" and u.path == "/health":
                self.js({"status": "ok", "app": "figstat-local"})
                return True
            if method == "GET" and u.path == "/" and q.get("key"):
                if hmac.compare_digest(q["key"][0].encode(), local.key.encode()):
                    self.redirect("/", [f"lsk={local.key}; HttpOnly; SameSite=Strict; Path=/; Max-Age=31536000"])
                else:
                    self.send("This link is from another installation. Start FigStat again.", "text/plain", 403)
                return True
            if not hmac.compare_digest(str(self.cookie("lsk") or "").encode(), local.key.encode()):
                self.send("Start FigStat from its icon: it opens this page for you.", "text/plain", 403)
                return True
            return False

        def local_api(self, method, a, q):
            if method != "GET" and self.headers.get("X-FigStat") != "1":
                return self.err("missing X-FigStat header", 403)
            if a == ["session"]:
                return self.js({"user": "this computer", "demo": False, "local": True, "folder": os.path.join(local.dir, "users", "local")})
            if a == ["quit"] and method == "POST":
                self.js({"ok": True})
                threading.Thread(target=self.server.shutdown, daemon=True).start()
                return
            if a == ["groups"] or a == ["feedback"] or (len(a) > 2 and a[2] == "share") or (len(a) > 1 and "~" in a[1]):
                return self.err("not available when FigStat runs on one computer", 403)
            return self.api(method, a, q, "local")

        def route(self, method):
            u = urlparse(self.path)
            q = parse_qs(u.query)
            seg = [unquote(s) for s in u.path.strip("/").split("/") if s]
            self._raw = None
            try:
                if local:
                    if method != "GET":
                        self._read()
                    if self.local_gate(method, u, q):
                        return
                    if method == "GET" and not seg:
                        with open(os.path.join(HERE, "static", "index.html"), "rb") as f:
                            return self.send(f.read(), "text/html")
                    if method == "GET" and seg[0] == "site":
                        return self.site_page(seg)
                    if not seg or seg[0] != "api":
                        return self.send("not found", "text/plain", 404)
                    return self.local_api(method, seg[1:], q)
                if method == "GET" and u.path == "/health":
                    return self.js({"status": "ok"})
                if method != "GET":
                    self._read()  # always consume the request body first, so early error replies are never cut off
                if method == "GET" and not seg:
                    with open(os.path.join(HERE, "static", "index.html"), "rb") as f:
                        return self.send(f.read(), "text/html")
                if method == "GET" and len(seg) == 3 and seg[0] == "auth" and seg[1] == "login":
                    return self.oidc_begin(seg[2])
                if method == "GET" and len(seg) == 3 and seg[0] == "auth" and seg[1] == "callback":
                    return self.oidc_callback(seg[2], q)
                if method == "GET" and seg and seg[0] == "site":
                    return self.site_page(seg)
                if not seg or seg[0] != "api":
                    return self.send("not found", "text/plain", 404)
                if method != "GET":
                    ct = self.headers.get("Content-Type", "")
                    if self.headers.get("X-FigStat") != "1":
                        return self.err("missing X-FigStat header", 403)
                    if not (ct.startswith("application/json") or ct.startswith("application/octet-stream") or int(self.headers.get("Content-Length") or 0) == 0):
                        return self.err("JSON required", 415)
                a = seg[1:]
                if a == ["auth", "providers"] and method == "GET":
                    return self.js({"providers": [{"id": n, "label": LABELS[n]} for n in oidc.names()], "email": mailer is not None, "dev": self.dev_ok(), "password": True,
                                    "demo": bool(demo_login.get("user") and demo_login.get("password"))})
                if a == ["auth", "demo"] and method == "POST":
                    if not (demo_login.get("user") and demo_login.get("password")):
                        return self.err("the demo is not enabled on this server", 403)
                    if not demos.allow_attempt(self.client_address[0]):
                        return self.err("too many demo sign-ins from here; wait a few minutes", 429)
                    d = self.body()
                    good = [hmac.compare_digest(str(d.get(k, "")).encode(), str(demo_login[k]).encode()) for k in ("user", "password")]
                    if not all(good):
                        return self.err("wrong demo user or password", 401)
                    return self.js({"ok": True}, headers={"Set-Cookie": self.session_cookie(demos.start())})
                if a == ["auth", "password"] and method == "POST":
                    d = self.body()
                    try:
                        sid = store.password_signin(d.get("email"), str(d.get("password", "")), self.client_address[0])
                    except PermissionError as e:
                        return self.err(e, 429 if str(e).startswith("Too many") else 401)
                    return self.js({"ok": True}, headers={"Set-Cookie": self.session_cookie(sid)})
                if a == ["auth", "email"] and method == "POST":
                    if mailer is None:
                        return self.err("E-mail sign-in is not configured on this server.")
                    try:
                        email = norm_email(self.body().get("email"))
                        token = store.issue_link_token(email, self.client_address[0])
                    except ValueError as e:
                        return self.err(e)
                    except PermissionError as e:
                        return self.err(e, 429)
                    if token:  # same answer whether or not an account exists
                        try:
                            mailer.send(email, "Your FigStat sign-in link",
                                        f"Open this link to sign in to FigStat (valid 15 minutes, works once):\n\n{cfg['base_url']}/#signin={token}\n\n"
                                        "If you did not ask for it, ignore this message.")
                        except Exception as e:
                            print("mail error:", type(e).__name__, e, flush=True)
                    return self.js({"ok": True, "message": "If that address has a FigStat account, a sign-in link is on its way."})
                if a == ["auth", "email", "verify"] and method == "POST":
                    try:
                        sid = store.consume_link_token(str(self.body().get("token", "")))
                    except PermissionError as e:
                        return self.err(e, 401)
                    return self.js({"ok": True}, headers={"Set-Cookie": self.session_cookie(sid)})
                if a == ["auth", "dev"] and method == "POST":
                    if not self.dev_ok():
                        return self.err("dev sign-in is disabled", 403)
                    try:
                        sid = store.start_session(norm_email(self.body().get("email")), "dev")
                    except (PermissionError, ValueError) as e:
                        return self.err(e, 401)
                    return self.js({"ok": True}, headers={"Set-Cookie": self.session_cookie(sid)})
                if a == ["logout"] and method == "POST":
                    store.logout(self.sid())
                    demos.end(self.sid())
                    return self.js({"ok": True}, headers={"Set-Cookie": "sid=; Max-Age=0; Path=/"})
                sid = self.sid() or ""
                user = demos.user_for(sid) if sid.startswith(DEMO_PREFIX) else store.user_for(sid)
                if a == ["session"]:
                    is_demo = bool(user) and user.startswith("demo:")
                    return self.js({"user": "demo visitor" if is_demo else user, "demo": is_demo,
                                    "account": store.info(user) if user and not is_demo else None})
                if not user:
                    return self.err("login required", 401)
                if a == ["account", "password"] and method == "POST":
                    if user.startswith("demo:"):
                        return self.err("the demo has no password to change", 403)
                    d = self.body()
                    store.change_password(sid, str(d.get("old", "")), str(d.get("new", "")))
                    return self.js({"ok": True})
                return self.api(method, a, q, user)
            except KeyError as e:
                return self.err(f"not found: {e.args[0] if e.args else ''}", 404)
            except (ValueError, TypeError, json.JSONDecodeError) as e:
                return self.err(e, 400)
            except PermissionError as e:
                return self.err(e, 403)
            except Exception as e:  # never leak a traceback to the browser
                return self.err(f"{type(e).__name__}: {e}", 500)

        def site_page(self, seg):
            if len(seg) > 2:
                return self.send("not found", "text/plain", 404)
            try:
                return self.send(site.page(seg[1] if len(seg) == 2 else "index"), "text/html")
            except KeyError:
                return self.send("not found", "text/plain", 404)

        # ---- API -------------------------------------------------------------------------
        def api(self, method, a, q, user):
            is_demo = user.startswith("demo:")
            space = demos if is_demo else ws
            if a == ["catalog"]:
                return self.js(catalog.listing())
            if len(a) == 2 and a[0] == "calc" and method == "POST":
                return self.js({"result": calculators.run(a[1], self.body())})
            if a == ["feedback"] and method == "POST":
                if is_demo and not demos.allow_attempt("feedback " + user, 10):
                    return self.err("too many messages; wait a few minutes", 429)
                d = self.body()
                fid = collab.add_feedback(d.get("id"), "demo visitor" if is_demo else user, d.get("text"), d.get("context", ""))
                return self.js({"ok": True, "received": fid})
            if a == ["demo", "reset"] and method == "POST":
                if not is_demo:
                    return self.err("only the demo can be reset", 403)
                demos.reset(user)
                return self.js({"ok": True})
            if a == ["groups"]:
                if is_demo:
                    return self.err("sharing is not available in the demo", 403)
                if method == "POST":
                    d = self.body()
                    members = [norm_email(m) for m in str(d.get("members", "")).replace(",", " ").split()]
                    collab.set_group(user, d.get("name"), members)
                return self.js({"groups": collab.groups(user)})
            if a == ["projects"]:
                if method == "GET":
                    return self.js({"projects": space.list(user), "shared": [] if is_demo else collab.shared_with(user)})
                if method == "POST":
                    d = self.body()
                    name = str(d.get("name") or "Untitled").strip()[:80]
                    pid = space.create(user, name, demo.build() if d.get("demo") else Project(name))
                    return self.js({"id": pid})
            if a == ["projects", "upload"] and method == "POST":
                name = (q.get("name") or ["Imported"])[0]
                raw = self.body(raw=True)
                if is_demo and len(raw) > DEMO_UPLOAD:
                    return self.err("the demo accepts files up to 2 MB")
                newer = raw[:2] == b"PK"
                proj = prismfile.loads(raw) if newer else pzfx.loads(raw)
                if not proj.analyses and not proj.graphs:
                    starter_graphs(proj)
                return self.js({"id": space.create(user, os.path.splitext(os.path.basename(name))[0] or "Imported", proj),
                                "unmodeled": proj.file_extra.get("unmodeled", []), "note": proj.file_extra.get("note", "")})
            if len(a) >= 2 and a[0] == "projects":
                pid, rest = a[1], a[2:]
                owner, role = user, "owner"
                if "~" in pid and not is_demo:
                    owner, pid = pid.split("~", 1)
                    role = collab.role(owner, pid, user)
                    if role is None:
                        raise KeyError("project not found")
                    if role == "view" and method != "GET" and rest != ["comments"]:
                        return self.err("this project is shared with you for viewing only", 403)
                if rest == [] and method == "DELETE":
                    if role != "owner":
                        return self.err("only the owner can delete a project", 403)
                    space.delete(user, pid)
                    if not is_demo:
                        collab.forget(user, pid)
                    return self.js({"ok": True})
                with space.lock:
                    proj = space.get(owner, pid)
                    if rest and rest[0] in ("share", "versions", "comments"):
                        if is_demo:
                            return self.err("sharing, versions and comments are not available in the demo", 403)
                        return self.collab_api(method, rest, user, owner, role, pid, proj)
                    return self.project_api(method, rest, q, owner, pid, proj, space, role)
            return self.err("unknown endpoint", 404)

        def collab_api(self, method, r, user, owner, role, pid, proj):
            if r == ["share"]:
                if role != "owner":
                    return self.err("only the owner manages sharing", 403)
                if method == "POST":
                    d = self.body()
                    target = str(d.get("with", "")).strip()
                    if target not in collab.groups(user):
                        target = norm_email(target)
                        if d.get("role") in ("view", "edit") and (target == user or target not in [x["email"] for x in store.list()]):
                            return self.err("that address has no FigStat account, and no group has that name")
                    collab.share(user, pid, target, d.get("role"))
                return self.js({"shares": collab.shares(user, pid), "groups": collab.groups(user)})
            if r == ["comments"]:
                if method == "POST":
                    collab.comment(owner, pid, user, self.body().get("text"))
                return self.js({"comments": collab.comments(owner, pid)})
            if r == ["versions"]:
                if method == "POST":
                    d = self.body()
                    if d.get("restore"):
                        old = collab.load_version(owner, pid, str(d["restore"]))
                        collab.save_version(owner, pid, proj, "before restore")
                        old.name = proj.name
                        ws.cache[(owner, pid)] = old
                        ws.save(owner, pid)
                    else:
                        collab.save_version(owner, pid, proj, d.get("label", ""))
                return self.js({"versions": collab.versions(owner, pid)})
            return self.err("unknown endpoint", 404)

        def mutated(self, user, pid, proj, extra=None, space=None):
            (space or ws).save(user, pid)
            return self.js({"ok": True, "overview": proj.overview(), **(extra or {})})

        def project_api(self, method, r, q, user, pid, proj, space, role):
            done = lambda extra=None: self.mutated(user, pid, proj, extra, space)
            if r == ["overview"]:
                return self.js({**proj.overview(), "role": role})
            if r == ["layout"] and method == "GET":
                ids = [g for g in (q.get("graphs") or [""])[0].split(",") if g][:12]
                fmt = (q.get("format") or ["png"])[0]
                dpi = max(30, min(int((q.get("dpi") or ["150"])[0]), 600))
                if fmt == "pptx":
                    try:
                        data = pptx.slides([(proj.graphs[g].name or "Graph", proj.render(g, "png", 200)) for g in ids if g in proj.graphs])
                    except ValueError as e:
                        return self.err(e)
                    hdr = {"Content-Disposition": 'attachment; filename="graphs.pptx"'} if q.get("download") else {}
                    return self.send(data, pptx.MIME, headers=hdr)
                images = [proj.render(g, "png", min(dpi, 200)) for g in ids]
                data = plots.layout(images, int((q.get("columns") or ["2"])[0]), fmt, dpi)
                hdr = {"Content-Disposition": f'attachment; filename="layout.{fmt}"'} if q.get("download") else {}
                return self.send(data, plots.FORMATS[fmt], headers=hdr)
            if r == ["import-csv"] and method == "POST":
                kind = (q.get("kind") or ["column"])[0]
                name = os.path.splitext(os.path.basename((q.get("name") or ["Imported"])[0]))[0][:80] or "Imported"
                raw = self.body(raw=True)
                if len(raw) > DEMO_UPLOAD:
                    return self.err("text files up to 2 MB")
                t = parse_csv(raw, kind, name, proj)
                return done({"id": t.id})
            if r == ["derive"] and method == "POST":
                d = self.body()
                source = proj.tables[d["table"]]
                if summary.yformat(source):
                    return self.err("transforms work on individual values, not on entered means and errors")
                spec = {"source": source.id, "op": str(d["op"]), "value": d.get("value"), "formula": str(d.get("formula", "")),
                        "title": str(d.get("title", ""))[:80]}
                new = proj.add_table(str(d.get("name") or f"{source.name}: {transforms.OPERATIONS.get(spec['op'], spec['op'])}")[:80], source.kind, source.replicates)
                try:
                    transforms.rebuild(new, source, spec)
                except Exception:
                    proj.tables.pop(new.id)
                    raise
                new.extra.update(derived=spec, source_rev=source.rev)
                return done({"id": new.id})
            if r == ["download.pzfx"]:
                fn = re.sub(r"[^A-Za-z0-9_.-]", "_", proj.name) + ".pzfx"
                return self.send(pzfx.dumps(proj), "application/xml", headers={"Content-Disposition": f'attachment; filename="{fn}"'})
            if r == ["simulate"] and method == "POST":   # an XY table from an equation plus random scatter
                d = self.body()
                sim = stats_nested.simulate_xy(d)
                t = proj.add_table(str(d.get("name") or f"Simulated {catalog.MODEL_NAMES.get(sim['model'], sim['model'])}")[:80], "xy",
                                   len(sim["y"]), ["Simulated Y"])
                t.ensure_rows(len(sim["x"]))
                t.x.subcolumns[0] = list(sim["x"])
                t.columns[0].subcolumns = [list(col) for col in sim["y"]]
                t.extra["simulation"] = {k: d.get(k) for k in ("model", "equation", "values", "x_start", "x_end", "points", "spacing",
                                                                 "replicates", "sd", "scatter", "seed")}
                t.rev += 1
                return done({"id": t.id})
            if r == ["tables"] and method == "POST":
                d = self.body()
                form = d.get("format")
                if form and form not in summary.FORMATS:
                    return self.err("unknown data format")
                reps = len(summary.FORMATS[form]) if form else int(d.get("replicates", 1))
                t = proj.add_table(str(d.get("name") or "Data"), d.get("kind", "column"), reps, d.get("columns") or ["A", "B"])
                if form:
                    t.extra["attrib"] = {"YFormat": form}
                t.ensure_rows(max(0, min(int(d.get("rows", 10)), 500)))
                return done({"id": t.id})
            if len(r) >= 2 and r[0] == "tables":
                proj.sync_derived()
                t = proj.tables[r[1]]
                if r[2:] == ["data.csv"] and method == "GET":
                    fn = re.sub(r"[^A-Za-z0-9_.-]", "_", t.name) + ".csv"
                    return self.send(table_csv(t), "text/csv", headers={"Content-Disposition": f'attachment; filename="{fn}"'})
                if len(r) == 2:
                    if method == "GET":
                        return self.js({**t.summary(), "x": ({"title": t.x.title, "subcolumns": len(t.x.subcolumns)} if t.x else None),
                                        "colinfo": [{"title": c.title, "subcolumns": len(c.subcolumns)} for c in t.columns],
                                        "rows_data": t.grid()[:1000], "excluded": [list(e) for e in t.excluded], "frozen": bool(t.extra.get("frozen"))})
                    if method == "DELETE":
                        proj.remove_table(t.id)
                        return done()
                act = r[2] if len(r) > 2 else ""
                if method == "POST":
                    d = self.body()
                    if act == "freeze":
                        t.extra["frozen"] = bool(d.get("frozen", True))
                        return done()
                    if act in ("duplicate", "transpose"):
                        if act == "transpose":
                            if summary.yformat(t):
                                return self.err("a table of means and errors cannot be transposed")
                            return done({"id": transpose(proj, t).id})
                        new = proj.add_table(f"{t.name} (copy)"[:80], t.kind, t.replicates)
                        transforms.copy_into(new, t)
                        if summary.yformat(t):
                            new.extra["attrib"] = {"YFormat": summary.yformat(t)}
                        if d.get("family"):          # the same analyses and graphs, ready for other data
                            ids = {}
                            for an in [x for x in proj.analyses.values() if x.table == t.id]:
                                ids[an.id] = proj.add_analysis(new.id, an.type, dict(an.params), f"{an.name} (copy)").id
                            for g in [x for x in proj.graphs.values() if x.table == t.id]:
                                proj.add_graph(g.kind, new.id, ids.get(g.analysis), dict(g.style), f"{g.name} (copy)")
                        return done({"id": new.id})
                    if act != "rename" and (t.extra.get("frozen") or t.extra.get("derived")):
                        return self.err("this table is frozen" if t.extra.get("frozen") else "this table is calculated from another one: edit the source")
                    if act == "cell":
                        t.set_cell(int(d["col"]), int(d.get("sub", 0)), int(d["row"]), d.get("value"))
                    elif act == "cells":
                        for c in d["cells"]:
                            t.set_cell(int(c["col"]), int(c.get("sub", 0)), int(c["row"]), c.get("value"))
                    elif act == "row-title":
                        t.set_row_title(int(d["row"]), str(d.get("title", "")))
                    elif act == "columns":
                        t.add_column(str(d.get("title", "")))
                    elif act == "column-title":
                        t.columns[int(d["col"])].title = str(d.get("title", ""))
                        t.rev += 1
                    elif act == "rename":
                        t.name = str(d["name"]).strip()[:80] or t.name
                    elif act == "sort":
                        t.sort_rows(int(d["col"]), bool(d.get("descending")))
                    elif act == "exclude":
                        key = (int(d["col"]), int(d.get("sub", 0)), int(d["row"]))
                        (t.excluded.add if d.get("excluded", True) else t.excluded.discard)(key)
                        t.rev += 1
                    else:
                        return self.err("unknown table action", 404)
                    return done()
            if r == ["analyses"] and method == "POST":
                d = self.body()
                an = proj.add_analysis(d["table"], d["type"], d.get("params"), str(d.get("name", "")))
                return done({"id": an.id})
            if len(r) == 2 and r[0] == "analyses":
                an = proj.analyses[r[1]]
                if method == "GET":
                    return self.js({"id": an.id, "name": an.name, "type": an.type, "table": an.table, "params": an.params,
                                    "stale_before_read": proj.is_stale(an.id), "result": proj.result(an.id)})
                if method == "PUT":
                    d = self.body()
                    if "params" in d: an.params = dict(d["params"])
                    if "name" in d: an.name = str(d["name"])
                    return done()
                if method == "DELETE":
                    proj.remove_analysis(an.id)
                    return done()
            if r == ["graphs"] and method == "POST":
                d = self.body()
                g = proj.add_graph(d["kind"], d["table"], d.get("analysis"), d.get("style"), str(d.get("name", "")))
                return done({"id": g.id})
            if len(r) >= 2 and r[0] == "graphs":
                g = proj.graphs[r[1]]
                if len(r) == 2 and method == "PUT":
                    d = self.body()
                    if "style" in d: g.style = dict(d["style"])
                    if "analysis" in d: g.analysis = d["analysis"] or None
                    if "name" in d: g.name = str(d["name"])
                    if "kind" in d: g.kind = str(d["kind"])
                    return done()
                if len(r) == 2 and method == "DELETE":
                    proj.graphs.pop(g.id)
                    return done()
                if len(r) == 3 and method == "GET" and r[2].startswith("image."):
                    fmt = r[2].split(".", 1)[1]
                    if fmt not in plots.FORMATS:
                        return self.err("format must be one of " + ", ".join(plots.FORMATS))
                    dpi = int(q["dpi"][0]) if q.get("dpi") else None
                    if dpi is not None and not 30 <= dpi <= 1200:
                        return self.err("dpi must be between 30 and 1200")
                    try:
                        data = proj.render(g.id, fmt, dpi)
                    except ValueError as e:
                        return self.err(e)
                    hdr = {}
                    if q.get("download"):
                        hdr["Content-Disposition"] = f'attachment; filename="{re.sub(r"[^A-Za-z0-9_.-]", "_", g.name)}.{fmt}"'
                    return self.send(data, plots.FORMATS[fmt], headers=hdr)
            return self.err("unknown endpoint", 404)

    return H


def serve(data_dir, host="127.0.0.1", port=8780):
    cfg = config_mod.load(data_dir, host, port)
    store = Store(data_dir)
    ws = Workspace(data_dir)
    mailer = SmtpMailer(cfg["smtp"]) if cfg.get("smtp") else (ConsoleMailer() if cfg.get("dev_login") else None)
    srv = ThreadingHTTPServer((host, port), make_handler(store, ws, cfg, Oidc(cfg), mailer))
    methods = [LABELS[n] for n in Oidc(cfg).names()] + (["e-mail link"] if mailer else []) + (["DEV LOGIN (local demos only)"] if cfg.get("dev_login") else [])
    methods = ["password"] + methods + (["demo login"] if cfg["demo"]["user"] and cfg["demo"]["password"] else [])
    print(f"FigStat on {cfg['base_url']} (listening {host}:{port}) | {len(store.list())} account(s) | sign-in: {', '.join(methods)}", flush=True)
    srv.serve_forever()

import http.client
import json
import threading
import time
from urllib.parse import urlparse, parse_qs

import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from figstat import auth, server, config, pzfx
from figstat.oidc import Oidc
from figstat.mailer import ConsoleMailer
from fakeidp import FakeIdP, b64u



# ====================================================================== Store (accounts)
@pytest.fixture
def store(tmp_path):
    return auth.Store(str(tmp_path))


def test_no_seat_limit(store):
    for i in range(60):
        store.add(f"user{i}@example.org")
    assert len(store.list()) == 60


def test_email_normalisation_and_validation(store):
    store.add("  Alice@Example.ORG ")
    assert store.list()[0]["email"] == "alice@example.org"
    for bad in ("nope", "a@b", "../x@e.org", "a..b@e.org", "a b@e.org", "", "a@@e.org"):
        with pytest.raises(ValueError):
            store.add(bad)
    with pytest.raises(ValueError):
        store.add("alice@example.org")  # duplicate
    with pytest.raises(ValueError):
        store.add("b@example.org", "short")


def test_session_requires_an_enabled_account(store):
    with pytest.raises(PermissionError, match="no account"):
        store.start_session("ghost@example.org", "google")
    store.add("a@example.org")
    assert store.user_for(store.start_session("a@example.org", "google")) == "a@example.org"
    store.set_enabled("a@example.org", False)
    with pytest.raises(PermissionError, match="disabled"):
        store.start_session("a@example.org", "google")


def test_one_user_stays_signed_in_on_several_devices(store):
    store.add("a@example.org")
    s1 = store.start_session("a@example.org", "google")
    s2 = store.start_session("a@example.org", "microsoft")  # second device
    assert store.user_for(s1) == store.user_for(s2) == "a@example.org"


def test_disable_and_delete_end_live_sessions(store):
    store.add("a@example.org")
    sid = store.start_session("a@example.org", "google")
    store.set_enabled("a@example.org", False)
    assert store.user_for(sid) is None
    store.set_enabled("a@example.org", True)
    sid = store.start_session("a@example.org", "google")
    store.delete("a@example.org")
    assert store.user_for(sid) is None and store.list() == []


def test_unknown_account_operations_raise_keyerror(store):
    for fn in (lambda: store.delete("x@example.org"), lambda: store.set_enabled("x@example.org", False), lambda: store.set_password("x@example.org", "long enough pw")):
        with pytest.raises(KeyError):
            fn()


def test_login_records_method_and_time(store):
    store.add("a@example.org")
    store.start_session("a@example.org", "microsoft")
    r = store.list()[0]
    assert r["last_method"] == "microsoft" and r["last_login"]


def test_mail_link_single_use_and_expiry(store):
    store.add("a@example.org")
    t = store.issue_link_token("a@example.org")
    sid = store.consume_link_token(t)
    assert store.user_for(sid) == "a@example.org"
    with pytest.raises(PermissionError):
        store.consume_link_token(t)  # burned
    t2 = store.issue_link_token("a@example.org")
    store.links = {h: (e, time.time() - 1) for h, (e, _) in store.links.items()}
    with pytest.raises(PermissionError):
        store.consume_link_token(t2)  # expired
    with pytest.raises(PermissionError):
        store.consume_link_token("garbage")


def test_mail_link_not_issued_for_unknown_accounts_and_tokens_hashed_at_rest(store):
    assert store.issue_link_token("ghost@example.org") is None
    store.add("a@example.org")
    t = store.issue_link_token("a@example.org")
    assert t not in store.links and t not in repr(store.links)


def test_mail_link_rate_limit(store):
    store.add("a@example.org")
    for _ in range(3):
        store.issue_link_token("a@example.org")
    with pytest.raises(PermissionError, match="Too many"):
        store.issue_link_token("a@example.org")


def test_account_disabled_between_link_and_click(store):
    store.add("a@example.org")
    t = store.issue_link_token("a@example.org")
    store.set_enabled("a@example.org", False)
    with pytest.raises(PermissionError, match="disabled"):
        store.consume_link_token(t)


# ====================================================================== config
def test_config_rejects_multitenant_microsoft_and_missing_secrets(tmp_path):
    def write(obj):
        (tmp_path / "config.json").write_text(json.dumps(obj))
    for tenant in ("common", "organizations", "consumers"):
        write({"providers": {"microsoft": {"tenant": tenant, "client_id": "a", "client_secret": "b"}}})
        with pytest.raises(ValueError, match="tenant"):
            config.load(str(tmp_path))
    write({"providers": {"google": {"client_id": "a"}}})
    with pytest.raises(ValueError, match="client_secret"):
        config.load(str(tmp_path))
    write({"providers": {"facebook": {"client_id": "a", "client_secret": "b"}}})
    with pytest.raises(ValueError, match="unknown provider"):
        config.load(str(tmp_path))
    write({"providers": {"microsoft": {"tenant": "contoso.onmicrosoft.com", "client_id": "a", "client_secret": "b"}}})
    assert config.load(str(tmp_path), "127.0.0.1", 9)["base_url"] == "http://127.0.0.1:9"


# ====================================================================== HTTP end to end
class FakeMailer:
    def __init__(self): self.sent = []
    def send(self, to, subject, body): self.sent.append((to, subject, body))


class Client:
    def __init__(self, port):
        self.port, self.cookies = port, {}

    def req(self, method, path, body=None, raw=None, csrf=True, ctype="application/json", cookies=True):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        h = {}
        if csrf: h["X-FigStat"] = "1"
        if cookies and self.cookies: h["Cookie"] = "; ".join(f"{k}={v}" for k, v in self.cookies.items())
        data = raw
        if body is not None:
            data = json.dumps(body).encode(); h["Content-Type"] = ctype
        elif raw is not None:
            h["Content-Type"] = "application/octet-stream"
        c.request(method, path, data, h)
        r = c.getresponse(); out = r.read()
        for sc in r.msg.get_all("Set-Cookie") or []:
            k, v = sc.split(";")[0].split("=", 1)
            if "Max-Age=0" in sc: self.cookies.pop(k, None)
            else: self.cookies[k] = v
        try: j = json.loads(out)
        except Exception: j = None
        return r.status, j, out, r


@pytest.fixture
def env(tmp_path):
    idp = FakeIdP()
    cfg = {"base_url": "",
           "providers": {"google": {"client_id": "cid", "client_secret": "sec", "discovery_url": idp.discovery_url()},
                         "microsoft": {"tenant": "contoso.com", "client_id": "cid", "client_secret": "sec", "discovery_url": idp.discovery_url()}}}
    st, ws, mailer = auth.Store(str(tmp_path)), server.Workspace(str(tmp_path)), FakeMailer()
    oidc = Oidc(cfg)
    httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(st, ws, cfg, oidc, mailer))
    port = httpd.server_address[1]  # bound by the OS: no port race
    cfg["base_url"] = oidc.base = f"http://127.0.0.1:{port}"
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    e = type("Env", (), {})()
    e.idp, e.port, e.cfg, e.st, e.mailer, e.oidc, e.tmp = idp, port, cfg, st, mailer, oidc, tmp_path
    yield e
    httpd.shutdown(); idp.close()


def oidc_login(env, client, provider="google", email="alice@example.org", **kw):
    """Drive the browser side of the flow by hand. Returns (status, location)."""
    st, _, _, r = client.req("GET", f"/auth/login/{provider}")
    assert st == 302
    loc = urlparse(r.getheader("Location")); q = {k: v[0] for k, v in parse_qs(loc.query).items()}
    assert loc.geturl().startswith(env.idp.base + "/authorize")
    code = env.idp.issue_code(q["code_challenge"], kw.get("nonce", q["nonce"]), email)
    state = kw.get("state", q["state"])
    if kw.get("drop_cookie"): client.cookies.pop("oidc_state", None)
    st, _, _, r = client.req("GET", f"/auth/callback/{provider}?code={code}&state={state}")
    return st, r.getheader("Location"), q


def logged_in(client):
    return client.req("GET", "/api/session")[1]["user"]


def test_begin_redirects_with_pkce_state_nonce(env):
    c = Client(env.port)
    st, loc, q = oidc_login(env, c)
    assert q["response_type"] == "code" and q["code_challenge_method"] == "S256" and q["client_id"] == "cid"
    assert q["redirect_uri"] == env.cfg["base_url"] + "/auth/callback/google" and len(q["state"]) > 20 and len(q["nonce"]) > 20


@pytest.mark.parametrize("provider", ["google", "microsoft"])
def test_oidc_login_succeeds_for_a_known_account_and_session_works(env, provider):
    env.st.add("alice@example.org")
    c = Client(env.port)
    st, loc, _ = oidc_login(env, c, provider)
    assert st == 302 and loc == "/" and logged_in(c) == "alice@example.org"
    assert c.req("GET", "/api/projects")[0] == 200
    assert env.st.list()[0]["last_method"] == provider


def test_microsoft_uses_preferred_username_when_no_email_claim(env):
    env.st.add("alice@example.org")
    env.idp.claims_override = {"email": None, "preferred_username": "Alice@Example.org"}
    c = Client(env.port)
    assert oidc_login(env, c, "microsoft")[1] == "/" and logged_in(c) == "alice@example.org"


def test_email_case_is_normalised(env):
    env.st.add("alice@example.org")
    c = Client(env.port)
    assert oidc_login(env, c, email="ALICE@Example.ORG")[1] == "/"


def assert_denied(env, c, loc, fragment=None):
    assert loc.startswith("/#error="), loc
    assert logged_in(c) is None
    if fragment:
        from urllib.parse import unquote
        assert fragment.lower() in unquote(loc).lower(), loc


def test_no_account_is_denied_with_a_clear_message(env):
    c = Client(env.port)
    assert_denied(env, c, oidc_login(env, c, email="stranger@example.org")[1], "no account")


def test_disabled_account_denied(env):
    env.st.add("alice@example.org")
    env.st.set_enabled("alice@example.org", False)
    c = Client(env.port)
    assert_denied(env, c, oidc_login(env, c)[1], "disabled")


def test_wrong_state_and_replayed_state_rejected(env):
    env.st.add("alice@example.org")
    c = Client(env.port)
    assert_denied(env, c, oidc_login(env, c, state="forged")[1])
    # replay: a valid callback works once, never twice
    st, _, _, r = c.req("GET", "/auth/login/google")
    q = {k: v[0] for k, v in parse_qs(urlparse(r.getheader("Location")).query).items()}
    code = env.idp.issue_code(q["code_challenge"], q["nonce"], "alice@example.org")
    assert c.req("GET", f"/auth/callback/google?code={code}&state={q['state']}")[3].getheader("Location") == "/"
    code2 = env.idp.issue_code(q["code_challenge"], q["nonce"], "alice@example.org")
    c2 = Client(env.port); c2.cookies["oidc_state"] = q["state"]
    assert c2.req("GET", f"/auth/callback/google?code={code2}&state={q['state']}")[3].getheader("Location").startswith("/#error=")


def test_login_started_in_another_browser_is_rejected(env):
    env.st.add("alice@example.org")
    c = Client(env.port)
    assert_denied(env, c, oidc_login(env, c, drop_cookie=True)[1])


def test_state_for_other_provider_rejected(env):
    env.st.add("alice@example.org")
    c = Client(env.port)
    _, _, _, r = c.req("GET", "/auth/login/google")
    q = {k: v[0] for k, v in parse_qs(urlparse(r.getheader("Location")).query).items()}
    code = env.idp.issue_code(q["code_challenge"], q["nonce"], "alice@example.org")
    assert c.req("GET", f"/auth/callback/microsoft?code={code}&state={q['state']}")[3].getheader("Location").startswith("/#error=")


def test_provider_error_param_is_shown_not_trusted(env):
    c = Client(env.port)
    st, _, _, r = c.req("GET", "/auth/callback/google?error=access_denied&error_description=User+said+no")
    assert st == 302 and r.getheader("Location").startswith("/#error=") and logged_in(c) is None


def test_unconfigured_provider_rejected(env):
    c = Client(env.port)
    st, _, _, r = c.req("GET", "/auth/login/github")
    assert r.getheader("Location").startswith("/#error=")


@pytest.mark.parametrize("what", ["nonce", "expired", "audience", "issuer", "future"])
def test_bad_id_token_claims_rejected(env, what):
    env.st.add("alice@example.org")
    now = int(time.time())
    env.idp.claims_override = {"nonce": {"nonce": "wrong"}, "expired": {"exp": now - 3600}, "audience": {"aud": "someone-else"},
                               "issuer": {"iss": "https://evil.example"}, "future": {"iat": now + 3600}}[what]
    c = Client(env.port)
    assert_denied(env, c, oidc_login(env, c)[1])


def test_token_signed_with_foreign_key_rejected(env):
    env.st.add("alice@example.org")
    evil = rsa.generate_private_key(65537, 2048)
    env.idp.raw_token = lambda claims: env.idp.sign(claims, key=evil)
    c = Client(env.port)
    assert_denied(env, c, oidc_login(env, c)[1])


def test_alg_none_and_hs256_tokens_rejected(env):
    env.st.add("alice@example.org")
    def none_tok(claims):
        h = b64u(json.dumps({"alg": "none", "kid": "k1"}).encode()); p = b64u(json.dumps(claims).encode())
        return f"{h}.{p}."
    def hs_tok(claims):
        h = b64u(json.dumps({"alg": "HS256", "kid": "k1"}).encode()); p = b64u(json.dumps(claims).encode())
        return f"{h}.{p}.{b64u(b'x' * 32)}"
    for forge in (none_tok, hs_tok):
        env.idp.raw_token = forge
        c = Client(env.port)
        assert_denied(env, c, oidc_login(env, c)[1])


def test_unverified_google_email_rejected(env):
    env.st.add("alice@example.org")
    env.idp.claims_override = {"email_verified": False}
    c = Client(env.port)
    assert_denied(env, c, oidc_login(env, c)[1], "not verified")


def test_pkce_mismatch_rejected_by_provider(env):
    env.st.add("alice@example.org")
    c = Client(env.port)
    _, _, _, r = c.req("GET", "/auth/login/google")
    q = {k: v[0] for k, v in parse_qs(urlparse(r.getheader("Location")).query).items()}
    code = env.idp.issue_code(b64u(b"another-challenge"), q["nonce"], "alice@example.org")
    assert c.req("GET", f"/auth/callback/google?code={code}&state={q['state']}")[3].getheader("Location").startswith("/#error=")


def test_signing_key_rotation_is_handled(env):
    env.st.add("alice@example.org")
    c = Client(env.port)
    assert oidc_login(env, c)[1] == "/"          # discovery + keys cached
    env.idp.rotate_key()
    c2 = Client(env.port)
    assert oidc_login(env, c2)[1] == "/"         # unknown kid -> refresh keys once


def test_provider_list_endpoint(env):
    c = Client(env.port)
    j = c.req("GET", "/api/auth/providers")[1]
    assert [p["id"] for p in j["providers"]] == ["google", "microsoft"] and j["email"] is True and j["dev"] is False


# ---- e-mailed link
def test_mail_link_flow_over_http(env):
    env.st.add("alice@example.org")
    c = Client(env.port)
    st, j, *_ = c.req("POST", "/api/auth/email", {"email": "Alice@example.org"})
    assert st == 200 and len(env.mailer.sent) == 1
    to, subject, body = env.mailer.sent[0]
    assert to == "alice@example.org" and f"{env.cfg['base_url']}/#signin=" in body
    token = body.split("#signin=")[1].split()[0]
    assert logged_in(c) is None                                  # clicking alone does nothing: the page must POST
    assert c.req("POST", "/api/auth/email/verify", {"token": token})[0] == 200 and logged_in(c) == "alice@example.org"
    assert Client(env.port).req("POST", "/api/auth/email/verify", {"token": token})[0] == 401   # single use


def test_mail_link_same_answer_for_unknown_address_and_no_mail(env):
    env.st.add("alice@example.org")
    c = Client(env.port)
    known = c.req("POST", "/api/auth/email", {"email": "alice@example.org"})
    unknown = c.req("POST", "/api/auth/email", {"email": "ghost@example.org"})
    assert known[0] == unknown[0] == 200 and known[1] == unknown[1]
    assert len(env.mailer.sent) == 1


def test_mail_link_validation_rate_limit_and_smtp_failure(env):
    env.st.add("alice@example.org")
    c = Client(env.port)
    assert c.req("POST", "/api/auth/email", {"email": "not-an-email"})[0] == 400
    for _ in range(3):
        assert c.req("POST", "/api/auth/email", {"email": "alice@example.org"})[0] == 200
    assert c.req("POST", "/api/auth/email", {"email": "alice@example.org"})[0] == 429


def test_smtp_failure_does_not_reveal_account_existence(env, capsys):
    env.st.add("alice@example.org")
    def boom(*a): raise OSError("smtp down")
    env.mailer.send = boom
    c = Client(env.port)
    a = c.req("POST", "/api/auth/email", {"email": "alice@example.org"})
    b = c.req("POST", "/api/auth/email", {"email": "ghost@example.org"})
    assert a[0] == b[0] == 200 and a[1] == b[1]


def test_mail_not_configured(tmp_path):
    st = auth.Store(str(tmp_path))
    cfg = {"base_url": "", "providers": {}}
    httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(st, server.Workspace(str(tmp_path)), cfg, None, None))
    port = httpd.server_address[1]
    cfg["base_url"] = f"http://127.0.0.1:{port}"
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        c = Client(port)
        assert c.req("POST", "/api/auth/email", {"email": "a@example.org"})[0] == 400
        assert c.req("GET", "/api/auth/providers")[1] == {"providers": [], "email": False, "dev": False, "password": True, "demo": False}
    finally:
        httpd.shutdown()


# ---- dev login
def dev_server(tmp_path, **cfg_extra):
    st = auth.Store(str(tmp_path)); st.add("alice@example.org")
    base = cfg_extra.pop("base_url", None)
    cfg = {"base_url": base or "", "providers": {}, **cfg_extra}
    httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(st, server.Workspace(str(tmp_path)), cfg, None, ConsoleMailer()))
    port = httpd.server_address[1]
    if not base:
        cfg["base_url"] = f"http://127.0.0.1:{port}"
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, port


def test_dev_login_is_off_by_default_and_never_on_a_public_base_url(tmp_path):
    h1, p1 = dev_server(tmp_path / "a")
    h2, p2 = dev_server(tmp_path / "b", dev_login=True, base_url="https://figstat.example.org")
    h3, p3 = dev_server(tmp_path / "c", dev_login=True)
    try:
        assert Client(p1).req("POST", "/api/auth/dev", {"email": "alice@example.org"})[0] == 403
        assert Client(p2).req("POST", "/api/auth/dev", {"email": "alice@example.org"})[0] == 403
        c = Client(p3)
        assert c.req("POST", "/api/auth/dev", {"email": "ghost@example.org"})[0] == 401
        assert c.req("POST", "/api/auth/dev", {"email": "alice@example.org"})[0] == 200 and logged_in(c) == "alice@example.org"
    finally:
        for h in (h1, h2, h3): h.shutdown()


# ---- the application behind the login
def sign_in(env, email="alice@example.org"):
    env.st.add(email) if email not in {r["email"] for r in env.st.list()} else None
    c = Client(env.port)
    assert oidc_login(env, c, email=email)[1] == "/"
    return c


def test_everything_requires_login(env):
    c = Client(env.port)
    for path in ("/api/projects", "/api/projects/x/overview", "/api/projects/x/download.pzfx"):
        assert c.req("GET", path)[0] == 401


def test_csrf_header_and_content_type_enforced(env):
    c = sign_in(env)
    assert c.req("POST", "/api/projects", {"name": "x"}, csrf=False)[0] == 403
    assert c.req("POST", "/api/projects", {"name": "x"}, ctype="text/plain")[0] == 415
    assert c.req("POST", "/api/auth/email", {"email": "a@example.org"}, csrf=False)[0] == 403


def test_session_cookie_flags(env):
    env.st.add("alice@example.org")
    c = Client(env.port)
    _, _, _, r = c.req("GET", "/auth/login/google")
    q = {k: v[0] for k, v in parse_qs(urlparse(r.getheader("Location")).query).items()}
    code = env.idp.issue_code(q["code_challenge"], q["nonce"], "alice@example.org")
    _, _, _, r = c.req("GET", f"/auth/callback/google?code={code}&state={q['state']}")
    sid = [x for x in r.msg.get_all("Set-Cookie") if x.startswith("sid=")][0]
    assert "HttpOnly" in sid and "SameSite=Lax" in sid


def test_full_project_flow_live_recompute_and_exports(env):
    c = sign_in(env)
    pid = c.req("POST", "/api/projects", {"name": "My demo", "demo": True})[1]["id"]
    ov = c.req("GET", f"/api/projects/{pid}/overview")[1]
    assert len(ov["tables"]) == 4 and len(ov["graphs"]) == 5
    a = c.req("GET", f"/api/projects/{pid}/analyses/Analysis0")[1]["result"]
    assert a["p"] < 1e-6
    c.req("POST", f"/api/projects/{pid}/tables/Table0/cell", {"col": 0, "sub": 0, "row": 0, "value": 40})
    a2 = c.req("GET", f"/api/projects/{pid}/analyses/Analysis0")[1]["result"]
    assert a2["p"] > 0.5 and a2["F"] != a["F"]
    for fmt, m in {"png": b"\x89PNG", "pdf": b"%PDF", "eps": b"%!PS", "svg": b"<?xml"}.items():
        st, _, body, _ = c.req("GET", f"/api/projects/{pid}/graphs/Graph0/image.{fmt}?dpi=150")
        assert st == 200 and body.startswith(m), fmt
    st, _, body, _ = c.req("GET", f"/api/projects/{pid}/graphs/Graph0/image.tiff?dpi=150")
    assert st == 200 and body[:4] in (b"II*\x00", b"MM\x00*")
    assert c.req("GET", f"/api/projects/{pid}/graphs/Graph0/image.bmp")[0] == 400
    assert c.req("GET", f"/api/projects/{pid}/graphs/Graph0/image.png?dpi=99999")[0] == 400


def test_pzfx_download_upload_roundtrip(env):
    c = sign_in(env)
    pid = c.req("POST", "/api/projects", {"name": "src", "demo": True})[1]["id"]
    st, _, body, r = c.req("GET", f"/api/projects/{pid}/download.pzfx")
    assert st == 200 and body.startswith(b"<?xml") and "attachment" in r.getheader("Content-Disposition")
    st, j, *_ = c.req("POST", "/api/projects/upload?name=copy.pzfx", raw=body)
    ov = c.req("GET", f"/api/projects/{j['id']}/overview")[1]
    assert st == 200 and len(ov["tables"]) == 4 and len(ov["analyses"]) == 5
    assert c.req("POST", "/api/projects/upload?name=bad.pzfx", raw=b"<nope/>")[0] == 400


def test_users_cannot_see_each_others_projects(env):
    a, b = sign_in(env, "alice@example.org"), sign_in(env, "bob@example.org")
    pid = a.req("POST", "/api/projects", {"name": "secret", "demo": True})[1]["id"]
    assert b.req("GET", f"/api/projects/{pid}/overview")[0] == 404
    assert b.req("GET", "/api/projects")[1]["projects"] == []
    assert b.req("DELETE", f"/api/projects/{pid}")[0] == 404
    assert a.req("GET", f"/api/projects/{pid}/overview")[0] == 200


def test_path_traversal_blocked(env):
    c = sign_in(env)
    for bad in ("..", "../alice", "a%2F..%2F..%2Fx", "x" * 100):
        assert c.req("GET", f"/api/projects/{bad}/overview")[0] in (400, 404)
    assert c.req("GET", "/../../etc/passwd")[0] == 404


def test_disabled_account_loses_access_immediately(env):
    c = sign_in(env)
    assert c.req("GET", "/api/projects")[0] == 200
    env.st.set_enabled("alice@example.org", False)
    assert c.req("GET", "/api/projects")[0] == 401


def test_second_device_keeps_first_session(env):
    laptop = sign_in(env)
    phone = Client(env.port)
    assert oidc_login(env, phone)[1] == "/"
    assert phone.req("GET", "/api/projects")[0] == 200 and laptop.req("GET", "/api/projects")[0] == 200


def test_logout_ends_session(env):
    c = sign_in(env)
    assert c.req("POST", "/api/logout", {})[0] == 200 and c.req("GET", "/api/projects")[0] == 401


def test_errors_are_json_not_tracebacks(env):
    c = sign_in(env)
    pid = c.req("POST", "/api/projects", {"name": "e", "demo": True})[1]["id"]
    st, j, *_ = c.req("POST", f"/api/projects/{pid}/analyses", {"table": "Table99", "type": "ttest"})
    assert st in (400, 404) and "error" in j and "Traceback" not in json.dumps(j)


def test_edit_persists_to_pzfx_file_on_disk(env):
    c = sign_in(env)
    pid = c.req("POST", "/api/projects", {"name": "persist", "demo": True})[1]["id"]
    c.req("POST", f"/api/projects/{pid}/tables/Table0/cell", {"col": 1, "sub": 0, "row": 0, "value": 123})
    on_disk = pzfx.load(str(env.tmp / "users" / "alice@example.org" / f"{pid}.pzfx"))
    assert on_disk.tables["Table0"].columns[1].subcolumns[0][0] == 123


# ---- passwords
def test_passwords_are_hashed_and_sign_in_gives_one_answer_for_every_failure(store):
    store.add("a@example.org", "correct horse battery")
    store.add("b@example.org")                                  # no password: other methods only
    with open(store.path, encoding="utf-8") as f:
        assert "correct horse" not in f.read()
    assert store.user_for(store.password_signin("A@example.org", "correct horse battery")) == "a@example.org"
    said = set()
    for email, password in (("a@example.org", "wrong password"), ("b@example.org", ""), ("ghost@example.org", "x")):
        with pytest.raises(PermissionError) as e:
            store.password_signin(email, password)
        said.add(str(e.value))
    store.set_enabled("a@example.org", False)
    with pytest.raises(PermissionError) as e:
        store.password_signin("a@example.org", "correct horse battery")
    assert len(said | {str(e.value)}) == 1


def test_password_guessing_is_slowed_down(store):
    store.add("a@example.org", "correct horse battery")
    for _ in range(10):
        with pytest.raises(PermissionError, match="Wrong"):
            store.password_signin("a@example.org", "guess")
    with pytest.raises(PermissionError, match="Too many"):
        store.password_signin("a@example.org", "correct horse battery")


def test_password_change_over_http_ends_other_sessions(env):
    env.st.add("alice@example.org", "first password")
    one, two = Client(env.port), Client(env.port)
    for c in (one, two):
        assert c.req("POST", "/api/auth/password", {"email": "alice@example.org", "password": "first password"})[0] == 200
        assert logged_in(c) == "alice@example.org"
    assert one.req("POST", "/api/account/password", {"old": "nope", "new": "second password"})[0] == 403
    assert one.req("POST", "/api/account/password", {"old": "first password", "new": "short"})[0] == 400
    assert one.req("POST", "/api/account/password", {"old": "first password", "new": "second password"})[0] == 200
    assert logged_in(one) == "alice@example.org" and logged_in(two) is None
    assert two.req("POST", "/api/auth/password", {"email": "alice@example.org", "password": "first password"})[0] == 401
    assert two.req("POST", "/api/auth/password", {"email": "alice@example.org", "password": "second password"})[0] == 200
    env.st.set_password("alice@example.org", "administrator reset")
    assert logged_in(two) is None

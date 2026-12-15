"""FigStat on one computer: no account, and only this computer's launcher can reach it."""
import http.client
import json
import threading
from http.server import ThreadingHTTPServer

import pytest

from figstat.auth import Store
from figstat.desktop import Local
from figstat.server import Workspace, make_handler


@pytest.fixture
def app(tmp_path):
    local = Local(str(tmp_path / "data"), 0)
    handler = make_handler(Store(local.dir), Workspace(local.dir), {"base_url": "http://127.0.0.1", "providers": {}}, local=local)
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    local.port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def call(method, path, body=None, key=True, host=None, header=True):
        c = http.client.HTTPConnection("127.0.0.1", local.port, timeout=30)
        h = {"Host": host or f"127.0.0.1:{local.port}"}
        if key:
            h["Cookie"] = "other={x}; lsk=" + local.key
        if method != "GET" and header:
            h["X-FigStat"] = "1"
            h["Content-Type"] = "application/json"
        c.request(method, path, None if body is None else json.dumps(body), h)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, r.headers, data

    yield local, call
    server.shutdown()
    server.server_close()


def test_only_the_launcher_and_this_computer_can_use_it(app):
    local, call = app
    assert call("GET", "/", key=False)[0] == 403
    assert call("GET", "/api/session", key=False)[0] == 403
    assert call("GET", "/api/session", host="evil.example:80")[0] == 403
    assert call("GET", "/?key=wrong", key=False)[0] == 403
    status, headers, _ = call("GET", "/?key=" + local.key, key=False)
    assert status == 302 and "HttpOnly" in headers["Set-Cookie"] and "SameSite=Strict" in headers["Set-Cookie"]
    assert call("POST", "/api/projects", {}, header=False)[0] == 403


def test_it_opens_without_an_account_and_projects_stay_on_disk(app):
    local, call = app
    session = json.loads(call("GET", "/api/session")[2])
    assert session["local"] and session["user"]
    status, _, data = call("POST", "/api/projects", {"name": "Mine", "demo": True})
    assert status == 200
    with open(f"{local.dir}/users/local/{json.loads(data)['id']}.pzfx", "rb") as f:
        assert b"GraphPadPrismFile" in f.read()
    for path in ("/api/groups", "/api/projects/Mine/share"):
        assert call("GET", path)[0] == 403
    assert call("POST", "/api/auth/demo", {"user": "demo", "password": "demo"})[0] == 404

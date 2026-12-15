"""FigStat on one computer: the engine and the interface on the user's own computer.

Everything stays on this machine: the server listens on 127.0.0.1 only, accepts only requests
addressed to that name (so a web page cannot reach it through DNS tricks) and carrying the key that
the launcher puts in the browser, and makes no connection to anywhere else.
"""
from __future__ import annotations
import json
import os
import secrets
import sys
import urllib.request
import webbrowser
from http.server import ThreadingHTTPServer

USER = "local"
APP_ID = "figstat-local"
PORT = 8781


def data_dir():
    if os.environ.get("FIGSTAT_LOCAL_DATA"):
        return os.environ["FIGSTAT_LOCAL_DATA"]
    if sys.platform == "win32":
        return os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "FigStat")
    if sys.platform == "darwin":
        return os.path.expanduser("~/Library/Application Support/FigStat")
    return os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "figstat")


class Local:
    def __init__(self, directory, port=PORT):
        self.dir = directory
        self.port = port
        os.makedirs(directory, exist_ok=True)
        key_path = os.path.join(directory, "local-key")
        if not os.path.exists(key_path):
            with open(key_path, "w", encoding="ascii") as f:
                f.write(secrets.token_urlsafe(32))
        with open(key_path, encoding="ascii") as f:
            self.key = f.read().strip()

    def hosts(self):
        return {f"127.0.0.1:{self.port}", f"localhost:{self.port}"}

    def url(self):
        return f"http://127.0.0.1:{self.port}/?key={self.key}"


def _already_running(port):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=2) as r:
            return json.load(r).get("app") == APP_ID
    except (OSError, ValueError):
        return False


def run(directory=None, port=PORT, browser=True):
    from .auth import Store
    from .server import Workspace, make_handler

    local = Local(directory or data_dir(), port)
    srv = None
    for candidate in range(port, port + 10):
        if _already_running(candidate):
            local.port = candidate
            print("FigStat is already running; opening it.")
            if browser:
                webbrowser.open(local.url())
            return
        try:
            local.port = candidate
            cfg = {"base_url": f"http://127.0.0.1:{candidate}", "providers": {}}
            handler = make_handler(Store(local.dir), Workspace(local.dir), cfg, local=local)
            srv = ThreadingHTTPServer(("127.0.0.1", candidate), handler)
            break
        except OSError:
            continue
    if srv is None:
        sys.exit("FigStat could not find a free port on this computer.")
    print("FigStat is running on this computer. Your data stays here.\n"
          f"  Projects: {os.path.join(local.dir, 'users', USER)}\n"
          f"  Address:  {local.url()}\n"
          "Close this window to stop FigStat.", flush=True)
    if browser:
        webbrowser.open(local.url())
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()

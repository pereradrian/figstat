"""Start the built program and use it as a browser would: project, every analysis and graph.

    python packaging/smoke.py <FigStat executable>
"""
import http.client
import json
import os
import subprocess
import sys
import tempfile
import time

PORT = 8793


def main(exe):
    folder = tempfile.mkdtemp(prefix="figstat-smoke-")
    proc = subprocess.Popen([exe, "desktop", "--no-browser", "--port", str(PORT), "--folder", folder], stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    key = None

    def call(method, path, body=None):
        c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=120)
        headers = {"Cookie": f"lsk={key}", "X-FigStat": "1"}
        if body is not None:
            headers["Content-Type"] = "application/octet-stream" if isinstance(body, bytes) else "application/json"
        c.request(method, path, body if isinstance(body, (bytes, type(None))) else json.dumps(body), headers)
        r = c.getresponse()
        data = r.read()
        c.close()
        assert r.status in (200, 302), (method, path, r.status, data[:200])
        return json.loads(data) if r.headers.get("Content-Type", "").startswith("application/json") else data

    try:
        key_file = os.path.join(folder, "local-key")
        for _ in range(120):
            try:
                with open(key_file, encoding="ascii") as f:
                    key = f.read().strip()
                call("GET", "/health")
                break
            except OSError:
                time.sleep(0.5)
        assert b"FigStat" in call("GET", "/")
        pid = call("POST", "/api/projects", {"name": "Smoke", "demo": True})["id"]
        overview = call("GET", f"/api/projects/{pid}/overview")
        for a in overview["analyses"]:
            call("GET", f"/api/projects/{pid}/analyses/{a['id']}")
        for g in overview["graphs"]:
            for fmt in ("png", "pdf", "svg", "tiff", "eps"):
                assert len(call("GET", f"/api/projects/{pid}/graphs/{g['id']}/image.{fmt}")) > 500
        call("POST", "/api/quit", {})
        proc.wait(timeout=30)
        print(f"OK: {len(overview['analyses'])} analyses, {len(overview['graphs'])} graphs in 5 formats, quit")
    finally:
        if proc.poll() is None:
            proc.kill()


if __name__ == "__main__":
    main(os.path.abspath(sys.argv[1]))

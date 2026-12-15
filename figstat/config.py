"""Server configuration: data/config.json (+ FIGSTAT_BASE_URL). Example in docs/server.md."""
from __future__ import annotations
import json
import os

BAD_TENANTS = {"common", "organizations", "consumers", ""}


def load(data_dir, host="127.0.0.1", port=8780):
    cfg = {}
    p = os.path.join(data_dir, "config.json")
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            cfg = json.load(f)
    cfg["base_url"] = (os.environ.get("FIGSTAT_BASE_URL") or cfg.get("base_url") or f"http://{host}:{port}").rstrip("/")
    cfg.setdefault("providers", {})
    ms = cfg["providers"].get("microsoft")
    if ms and str(ms.get("tenant", "")).lower() in BAD_TENANTS:
        raise ValueError("microsoft.tenant must be your own tenant id or domain, not common/organizations/consumers: "
                         "with multi-tenant sign-in the e-mail claim can be forged by another tenant's admin")
    for name, pc in cfg["providers"].items():
        if name not in ("google", "microsoft"):
            raise ValueError(f"unknown provider {name!r}")
        if not pc.get("client_id") or not pc.get("client_secret"):
            raise ValueError(f"provider {name}: client_id and client_secret are required")
    # public demo login (frozen example data, nothing saved): both values are needed to enable it
    demo = dict(cfg.get("demo") or {})
    demo["user"] = os.environ.get("FIGSTAT_DEMO_USER") or demo.get("user") or ""
    demo["password"] = os.environ.get("FIGSTAT_DEMO_PASSWORD") or demo.get("password") or ""
    cfg["demo"] = demo
    return cfg

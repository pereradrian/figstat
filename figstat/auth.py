"""Accounts and sessions of a shared server.

An account is one e-mail address the administrator has added. People sign in with a password, or with
Google, Microsoft Entra ID or an e-mailed link when those are configured. Any number of accounts, any
number of devices at once.
"""
from __future__ import annotations
import datetime as dt
import hashlib
import json
import os
import re
import secrets
import threading
import time

from . import passwords

EMAIL_RE = re.compile(r"^[a-z0-9._%+-]{1,64}@[a-z0-9.-]{1,190}\.[a-z]{2,24}$")
SESSION_TTL = 12 * 3600
LINK_TTL = 15 * 60


def norm_email(e: str) -> str:
    e = str(e or "").strip().lower()
    if not EMAIL_RE.match(e) or ".." in e:
        raise ValueError("not a valid e-mail address")
    return e


class Store:
    def __init__(self, data_dir):
        self.dir = data_dir
        os.makedirs(os.path.join(data_dir, "users"), exist_ok=True)
        self.path = os.path.join(data_dir, "accounts.json")
        self.lock = threading.RLock()
        self.sessions: dict[str, tuple[str, float]] = {}
        self.links: dict[str, tuple[str, float]] = {}      # sha256(token) -> (email, expiry)
        self.recent: dict[str, list[float]] = {}           # rate limits

    # ---- storage ------------------------------------------------------------------------
    def _all(self):
        if not os.path.exists(self.path):
            return {}
        with open(self.path, encoding="utf-8") as f:
            return json.load(f)

    def _save(self, d):
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, indent=2)
        os.replace(tmp, self.path)

    # ---- administration (command line) --------------------------------------------------
    def add(self, email, password=None, name=""):
        email = norm_email(email)
        hashed = passwords.hash_password(password) if password else None
        with self.lock:
            d = self._all()
            if email in d:
                raise ValueError("an account for that e-mail already exists")
            d[email] = {"name": name, "created": dt.date.today().isoformat(), "enabled": True, "password": hashed,
                        "last_login": None, "last_method": None}
            self._save(d)
            os.makedirs(os.path.join(self.dir, "users", email), exist_ok=True)

    def list(self):
        return [{"email": e, "name": r.get("name", ""), "status": "active" if r["enabled"] else "disabled",
                 "password": bool(r.get("password")), "last_login": r["last_login"], "last_method": r.get("last_method")}
                for e, r in self._all().items()]

    def _edit(self, email, fn):
        email = norm_email(email)
        with self.lock:
            d = self._all()
            if email not in d:
                raise KeyError(email)
            fn(d[email])
            self._save(d)

    def set_enabled(self, email, enabled):
        self._edit(email, lambda r: r.update(enabled=enabled))
        if not enabled:
            self.drop_sessions(norm_email(email))

    def set_password(self, email, password):
        """Administrator reset: the person's open sessions end."""
        hashed = passwords.hash_password(password)
        self._edit(email, lambda r: r.update(password=hashed))
        self.drop_sessions(norm_email(email))

    def delete(self, email):
        email = norm_email(email)
        with self.lock:
            d = self._all()
            d.pop(email)
            self._save(d)
        self.drop_sessions(email)

    def drop_sessions(self, email, keep=None):
        with self.lock:
            self.sessions = {s: v for s, v in self.sessions.items() if v[0] != email or s == keep}

    # ---- sign-in ------------------------------------------------------------------------
    def check_account(self, email):
        """Raise PermissionError unless this verified e-mail has a usable account."""
        r = self._all().get(email)
        if not r:
            raise PermissionError(f"There is no account for {email}. Ask your administrator to add it.")
        if not r["enabled"]:
            raise PermissionError("This account is disabled.")

    def start_session(self, email, method):
        """Call only with an e-mail that a password, a provider or a mailed link has VERIFIED."""
        email = norm_email(email)
        with self.lock:
            self.check_account(email)
            now = time.time()
            self.sessions = {s: v for s, v in self.sessions.items() if v[1] > now}
            sid = secrets.token_urlsafe(32)
            self.sessions[sid] = (email, now + SESSION_TTL)
            d = self._all()
            d[email]["last_login"] = dt.datetime.now().isoformat(timespec="seconds")
            d[email]["last_method"] = method
            self._save(d)
            return sid

    def _limit(self, rules, window):
        """Count one attempt against each (key, limit); PermissionError once any limit is reached."""
        now = time.time()
        with self.lock:
            if len(self.recent) > 10000:
                self.recent = {k: t for k, t in self.recent.items() if t and now - t[-1] < 900}
            for key, limit in rules:
                times = [t for t in self.recent.get(key, []) if now - t < window]
                if len(times) >= limit:
                    raise PermissionError("Too many attempts; try again in a few minutes.")
                self.recent[key] = times + [now]

    def password_signin(self, email, password, ip="?"):
        """A session id. Unknown address, no password and wrong password all give the same answer."""
        email = norm_email(email)
        self._limit(((f"p|{email}", 10), (f"pi|{ip}", 40)), 900)
        record = self._all().get(email) or {}
        good = passwords.password_ok(password, record.get("password"))
        if not good or not record.get("enabled"):
            raise PermissionError("Wrong e-mail or password.")
        with self.lock:
            self.recent.pop(f"p|{email}", None)
        return self.start_session(email, "password")

    def change_password(self, sid, old, new):
        """The signed-in person's own change: every other session of the account ends."""
        email = self.user_for(sid)
        if not email:
            raise PermissionError("login required")
        self._limit(((f"c|{email}", 10),), 900)
        record = self._all()[email]
        if record.get("password") and not passwords.password_ok(old, record["password"]):
            raise PermissionError("The current password is wrong.")
        hashed = passwords.hash_password(new)
        self._edit(email, lambda r: r.update(password=hashed))
        self.drop_sessions(email, keep=sid)

    def user_for(self, sid):
        with self.lock:
            v = self.sessions.get(sid or "")
            if not v:
                return None
            r = self._all().get(v[0])
            if v[1] < time.time() or not r or not r["enabled"]:
                self.sessions.pop(sid, None)
                return None
            return v[0]

    def info(self, email):
        r = self._all().get(email)
        return {"name": r.get("name", ""), "has_password": bool(r.get("password"))} if r else {}

    def logout(self, sid):
        with self.lock:
            self.sessions.pop(sid or "", None)

    # ---- e-mailed single-use links ------------------------------------------------------
    def issue_link_token(self, email, ip="?"):
        """Returns a token to mail, or None when no mail should be sent (unknown or disabled account).
        The caller answers identically either way so accounts cannot be enumerated."""
        email = norm_email(email)
        self._limit(((f"e|{email}", 3), (f"i|{ip}", 10)), 600)
        with self.lock:
            now = time.time()
            try:
                self.check_account(email)
            except PermissionError:
                return None
            token = secrets.token_urlsafe(32)
            self.links = {h: v for h, v in self.links.items() if v[1] > now}
            self.links[hashlib.sha256(token.encode()).hexdigest()] = (email, now + LINK_TTL)
            return token

    def consume_link_token(self, token):
        with self.lock:
            v = self.links.pop(hashlib.sha256((token or "").encode()).hexdigest(), None)
            if not v or v[1] < time.time():
                raise PermissionError("This sign-in link is invalid or has expired. Request a new one.")
            return self.start_session(v[0], "email")

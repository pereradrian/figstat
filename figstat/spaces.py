"""Where projects live besides a user's own folder: the demo space and what users share.

Demo space: the demo projects are frozen as bytes when the server starts. Each demo visitor works on private
copies held in memory only: nothing a visitor does is written to disk, reaches another visitor or changes the
originals, and "reset" simply loads the frozen bytes again.

Collaboration: sharing (view or edit) with people or groups, saved versions, comments, and change requests to whoever runs the server.
"""
from __future__ import annotations
import datetime as dt
import json
import os
import re
import secrets
import threading
import time

from . import pzfx

DEMO_PREFIX = "demo-"
DEMO_TTL = 4 * 3600          # idle time after which a visitor's copies are dropped
DEMO_SESSIONS = 100
DEMO_PROJECTS = 20
DEMO_UPLOAD = 2 * 1024 * 1024
MAX_VERSIONS = 30


class DemoSpaces:
    """Same interface as server.Workspace; `user` is "demo:<session id>"."""

    def __init__(self, originals: dict[str, bytes]):
        self.originals = dict(originals)      # frozen: bytes cannot be modified in place
        self.lock = threading.RLock()
        self.sessions: dict[str, dict] = {}
        self.attempts: dict[str, list[float]] = {}

    def allow_attempt(self, who, limit=60, window=600):
        now = time.time()
        with self.lock:
            recent = [t for t in self.attempts.get(who, []) if now - t < window]
            if len(recent) >= limit:
                self.attempts[who] = recent
                return False
            self.attempts[who] = recent + [now]
            return True

    def start(self):
        with self.lock:
            self._expire()
            while len(self.sessions) >= DEMO_SESSIONS:
                del self.sessions[min(self.sessions, key=lambda s: self.sessions[s]["seen"])]
            sid = DEMO_PREFIX + secrets.token_urlsafe(32)
            self.sessions[sid] = {"seen": time.time(), "projects": {}, "gone": set()}
            return sid

    def _expire(self):
        now = time.time()
        for sid in [s for s, v in self.sessions.items() if now - v["seen"] > DEMO_TTL]:
            del self.sessions[sid]

    def user_for(self, sid):
        with self.lock:
            self._expire()
            session = self.sessions.get(sid or "")
            if not session:
                return None
            session["seen"] = time.time()
            return "demo:" + sid

    def end(self, sid):
        with self.lock:
            self.sessions.pop(sid or "", None)

    def reset(self, user):
        with self.lock:
            self._session(user).update(projects={}, gone=set())

    def _session(self, user):
        session = self.sessions.get(user.split(":", 1)[1])
        if session is None:
            raise PermissionError("the demo session ended; enter the demo again")
        return session

    def list(self, user):
        with self.lock:
            s = self._session(user)
            ids = [i for i in self.originals if i not in s["gone"]]
            ids += [i for i in s["projects"] if i not in self.originals]
            return [{"id": i, "example": i in self.originals,
                     "bytes": len(self.originals[i]) if i not in s["projects"] else 0, "modified": None} for i in ids]

    def get(self, user, pid):
        with self.lock:
            s = self._session(user)
            if pid not in s["projects"]:
                if pid not in self.originals or pid in s["gone"]:
                    raise KeyError("project not found")
                project = pzfx.loads(self.originals[pid])
                project.name = pid.replace("-", " ")
                s["projects"][pid] = project
            return s["projects"][pid]

    def save(self, user, pid):
        """The visitor's copy is already updated in memory; the demo never writes to disk."""

    def create(self, user, name, project):
        with self.lock:
            s = self._session(user)
            if len([i for i in s["projects"] if i not in self.originals]) >= DEMO_PROJECTS:
                raise ValueError(f"the demo keeps at most {DEMO_PROJECTS} new projects: delete one or reset")
            base = re.sub(r"[^A-Za-z0-9_-]+", "-", name).strip("-")[:36] or "project"
            pid, n = base, 1
            while pid in s["projects"] or pid in self.originals:
                n += 1
                pid = f"{base}-{n}"
            project.name = name
            s["projects"][pid] = project
            return pid

    def delete(self, user, pid):
        with self.lock:
            s = self._session(user)
            self.get(user, pid)
            s["projects"].pop(pid, None)
            if pid in self.originals:
                s["gone"].add(pid)          # hidden for this visitor only


class Collaboration:
    def __init__(self, data_dir):
        self.dir = data_dir
        self.path = os.path.join(data_dir, "collaboration.json")
        self.feedback_path = os.path.join(data_dir, "feedback.jsonl")
        self.lock = threading.RLock()

    # ---- storage -------------------------------------------------------------------------
    def _load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
        except FileNotFoundError:
            data = {}
        for key in ("shares", "groups", "comments"):
            data.setdefault(key, {})
        return data

    def _store(self, data):
        os.makedirs(self.dir, exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1)
        os.replace(tmp, self.path)

    # ---- sharing -------------------------------------------------------------------------
    def groups(self, owner):
        with self.lock:
            return self._load()["groups"].get(owner, {})

    def set_group(self, owner, name, members):
        name = str(name).strip()[:40]
        if not name or "@" in name:
            raise ValueError("give the group a short name without @")
        with self.lock:
            data = self._load()
            mine = data["groups"].setdefault(owner, {})
            if members:
                mine[name] = sorted(set(members))[:100]
            else:
                mine.pop(name, None)
            self._store(data)

    def shares(self, owner, pid):
        with self.lock:
            return self._load()["shares"].get(f"{owner}/{pid}", {})

    def share(self, owner, pid, target, role):
        with self.lock:
            data = self._load()
            entry = data["shares"].setdefault(f"{owner}/{pid}", {})
            if role in ("view", "edit"):
                entry[target] = role
            else:
                entry.pop(target, None)
            if not entry:
                data["shares"].pop(f"{owner}/{pid}")
            self._store(data)

    @staticmethod
    def _role(data, owner, entry, user):
        roles = [role for target, role in entry.items()
                 if target == user or user in data["groups"].get(owner, {}).get(target, [])]
        return "edit" if "edit" in roles else "view" if roles else None

    def role(self, owner, pid, user):
        with self.lock:
            data = self._load()
            return self._role(data, owner, data["shares"].get(f"{owner}/{pid}", {}), user)

    def shared_with(self, user):
        with self.lock:
            data = self._load()
            out = []
            for key, entry in data["shares"].items():
                owner, pid = key.split("/", 1)
                role = self._role(data, owner, entry, user)
                if role and owner != user:
                    out.append({"id": f"{owner}~{pid}", "name": pid, "owner": owner, "role": role})
            return out

    def forget(self, owner, pid):
        with self.lock:
            data = self._load()
            data["shares"].pop(f"{owner}/{pid}", None)
            data["comments"].pop(f"{owner}/{pid}", None)
            self._store(data)
        folder = self._versions(owner, pid)
        if os.path.isdir(folder):
            for name in os.listdir(folder):
                os.remove(os.path.join(folder, name))
            os.rmdir(folder)

    # ---- comments ------------------------------------------------------------------------
    def comments(self, owner, pid):
        with self.lock:
            return self._load()["comments"].get(f"{owner}/{pid}", [])

    def comment(self, owner, pid, author, text):
        text = str(text).strip()[:2000]
        if not text:
            raise ValueError("write a comment")
        with self.lock:
            data = self._load()
            thread = data["comments"].setdefault(f"{owner}/{pid}", [])
            thread.append({"author": author, "text": text, "at": dt.datetime.now().isoformat(timespec="seconds")})
            del thread[:-200]
            self._store(data)

    # ---- versions ------------------------------------------------------------------------
    def _versions(self, owner, pid):
        return os.path.join(self.dir, "versions", owner, pid)

    def versions(self, owner, pid):
        folder = self._versions(owner, pid)
        if not os.path.isdir(folder):
            return []
        return [{"id": n[:-5], "at": n[:19].replace("_", " "), "label": n[20:-5].replace("-", " ")}
                for n in sorted(os.listdir(folder), reverse=True) if n.endswith(".pzfx")]

    def save_version(self, owner, pid, project, label=""):
        folder = self._versions(owner, pid)
        with self.lock:
            os.makedirs(folder, exist_ok=True)
            stamp = dt.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
            tag = re.sub(r"[^A-Za-z0-9]+", "-", str(label)).strip("-")[:40] or "saved"
            pzfx.save(project, os.path.join(folder, f"{stamp}-{tag}.pzfx"))
            for old in sorted(os.listdir(folder))[:-MAX_VERSIONS]:
                os.remove(os.path.join(folder, old))

    def load_version(self, owner, pid, version):
        if version not in [v["id"] for v in self.versions(owner, pid)]:
            raise KeyError("version not found")
        return pzfx.load(os.path.join(self._versions(owner, pid), version + ".pzfx"))

    # ---- change requests to whoever runs the server ----------------------------------------------------------
    def feedback(self):
        try:
            with open(self.feedback_path, encoding="utf-8") as f:
                return [json.loads(line) for line in f if line.strip()]
        except FileNotFoundError:
            return []

    def add_feedback(self, fid, author, text, context=""):
        """Idempotent by id, so the browser can retry until it receives the acknowledgement."""
        fid, text = str(fid)[:64], str(text).strip()[:4000]
        if not fid or not text:
            raise ValueError("write your request")
        with self.lock:
            if any(item["id"] == fid for item in self.feedback()):
                return fid
            if os.path.exists(self.feedback_path) and os.path.getsize(self.feedback_path) > 5 * 1024 * 1024:
                raise ValueError("the feedback box is full")
            os.makedirs(self.dir, exist_ok=True)
            with open(self.feedback_path, "a", encoding="utf-8") as f:
                f.write(json.dumps({"id": fid, "at": dt.datetime.now().isoformat(timespec="seconds"), "from": author,
                                    "context": str(context)[:200], "text": text}, ensure_ascii=False) + "\n")
                f.flush()
                os.fsync(f.fileno())
        print("feedback received", flush=True)
        return fid

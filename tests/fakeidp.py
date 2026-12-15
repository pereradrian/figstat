"""A tiny fake OpenID Connect provider for tests: discovery, JWKS, token endpoint with PKCE check."""
import base64
import hashlib
import json
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa


def b64u(b):
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def int_b64(i):
    return b64u(i.to_bytes((i.bit_length() + 7) // 8, "big"))


class FakeIdP:
    def __init__(self, client_id="cid", client_secret="sec"):
        self.client_id, self.client_secret = client_id, client_secret
        self.key, self.kid = rsa.generate_private_key(65537, 2048), "k1"
        self.codes = {}
        self.claims_override = {}
        self.raw_token = None  # callable(claims) -> str, to forge tokens
        self.token_calls = 0
        idp = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a): pass

            def _json(self, obj, code=200):
                b = json.dumps(obj).encode()
                self.send_response(code); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

            def do_GET(self):
                if self.path.endswith("/.well-known/openid-configuration"):
                    return self._json({"issuer": idp.base, "authorization_endpoint": idp.base + "/authorize", "token_endpoint": idp.base + "/token", "jwks_uri": idp.base + "/jwks"})
                if self.path == "/jwks":
                    n = idp.key.public_key().public_numbers()
                    return self._json({"keys": [{"kty": "RSA", "kid": idp.kid, "use": "sig", "alg": "RS256", "n": int_b64(n.n), "e": int_b64(n.e)}]})
                self._json({"error": "nf"}, 404)

            def do_POST(self):
                form = {k: v[0] for k, v in parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode()).items()}
                idp.token_calls += 1
                if form.get("client_id") != idp.client_id or form.get("client_secret") != idp.client_secret:
                    return self._json({"error": "invalid_client"}, 401)
                info = idp.codes.pop(form.get("code"), None)
                if not info:
                    return self._json({"error": "invalid_grant"}, 400)
                challenge = b64u(hashlib.sha256(form.get("code_verifier", "").encode()).digest())
                if challenge != info["challenge"]:
                    return self._json({"error": "invalid_grant", "error_description": "PKCE mismatch"}, 400)
                now = int(time.time())
                claims = {"iss": idp.base, "aud": idp.client_id, "sub": "u1", "email": info["email"], "email_verified": True, "nonce": info["nonce"], "iat": now, "exp": now + 300}
                claims.update(idp.claims_override)
                claims = {k: v for k, v in claims.items() if v is not None}
                tok = idp.raw_token(claims) if idp.raw_token else idp.sign(claims)
                self._json({"access_token": "x", "id_token": tok})

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def sign(self, claims, key=None, kid=None, alg="RS256"):
        h = b64u(json.dumps({"alg": alg, "kid": kid or self.kid, "typ": "JWT"}).encode())
        p = b64u(json.dumps(claims).encode())
        sig = (key or self.key).sign(f"{h}.{p}".encode(), padding.PKCS1v15(), hashes.SHA256())
        return f"{h}.{p}.{b64u(sig)}"

    def issue_code(self, challenge, nonce, email):
        code = secrets.token_urlsafe(12)
        self.codes[code] = {"challenge": challenge, "nonce": nonce, "email": email}
        return code

    def rotate_key(self):
        self.key, self.kid = rsa.generate_private_key(65537, 2048), "k2"

    def discovery_url(self):
        return self.base + "/.well-known/openid-configuration"

    def close(self):
        self.httpd.shutdown()

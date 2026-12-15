"""OpenID Connect sign-in (authorization code + PKCE) for Google and Microsoft Entra ID.

We never see a password. The provider tells us which e-mail the person controls; auth.Store then
decides whether that e-mail has an account. ID tokens are verified (RS256 only) against the
provider's published keys: signature, issuer, audience, expiry and the per-login nonce.
"""
from __future__ import annotations
import base64
import hashlib
import json
import secrets
import threading
import time
import urllib.parse
import urllib.request

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

DISCOVERY = {
    "google": "https://accounts.google.com/.well-known/openid-configuration",
    "microsoft": "https://login.microsoftonline.com/{tenant}/v2.0/.well-known/openid-configuration",
}
LABELS = {"google": "Google", "microsoft": "Microsoft"}
STATE_TTL = 600


class OidcError(Exception):
    pass


def _b64u(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def http_json(url, data=None):
    req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode() if data else None,
                                 headers={"Accept": "application/json", "User-Agent": "figstat"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise OidcError(f"identity provider returned HTTP {e.code}") from None
    except Exception as e:
        raise OidcError(f"could not reach the identity provider: {e}") from None


def verify_id_token(token, jwks, issuers, audience, nonce, now=None):
    """Return the claims or raise OidcError. Only RS256 is accepted (blocks alg=none / HS256 tricks)."""
    try:
        h64, p64, s64 = token.split(".")
        header, claims = json.loads(_b64u(h64)), json.loads(_b64u(p64))
        sig = _b64u(s64)
    except Exception:
        raise OidcError("malformed ID token") from None
    if header.get("alg") != "RS256":
        raise OidcError("unsupported token algorithm")
    key = next((k for k in jwks.get("keys", []) if k.get("kid") == header.get("kid") and k.get("kty") == "RSA"), None)
    if key is None:
        raise OidcError("unknown signing key")
    pub = rsa.RSAPublicNumbers(int.from_bytes(_b64u(key["e"]), "big"), int.from_bytes(_b64u(key["n"]), "big")).public_key()
    try:
        pub.verify(sig, f"{h64}.{p64}".encode(), padding.PKCS1v15(), hashes.SHA256())
    except InvalidSignature:
        raise OidcError("bad token signature") from None
    now = now or time.time()
    if claims.get("iss") not in issuers:
        raise OidcError("wrong token issuer")
    aud = claims.get("aud")
    if audience not in (aud if isinstance(aud, list) else [aud]):
        raise OidcError("token was issued for another application")
    if not isinstance(claims.get("exp"), (int, float)) or claims["exp"] < now - 60:
        raise OidcError("token expired")
    if isinstance(claims.get("iat"), (int, float)) and claims["iat"] > now + 300:
        raise OidcError("token issued in the future")
    if not secrets.compare_digest(str(claims.get("nonce", "")), nonce):
        raise OidcError("nonce mismatch")
    return claims


class Oidc:
    def __init__(self, cfg, fetch=http_json):
        self.cfg, self.fetch = cfg, fetch
        self.base = cfg["base_url"]
        self.pending: dict[str, dict] = {}
        self.cache: dict[str, tuple[float, dict, dict]] = {}
        self.lock = threading.Lock()

    def names(self):
        return [n for n in ("google", "microsoft") if n in self.cfg["providers"]]

    def _discovery(self, name):
        pc = self.cfg["providers"][name]
        with self.lock:
            hit = self.cache.get(name)
            if hit and hit[0] > time.time():
                return hit[1], hit[2]
        url = pc.get("discovery_url") or DISCOVERY[name].format(tenant=pc.get("tenant", ""))
        disc = self.fetch(url)
        jwks = self.fetch(disc["jwks_uri"])
        with self.lock:
            self.cache[name] = (time.time() + 3600, disc, jwks)
        return disc, jwks

    def redirect_uri(self, name):
        return f"{self.base}/auth/callback/{name}"

    def begin(self, name):
        """Returns (authorization_url, state). The caller also sets state in a cookie."""
        if name not in self.names():
            raise OidcError("that sign-in method is not configured")
        disc, _ = self._discovery(name)
        state, nonce, verifier = secrets.token_urlsafe(24), secrets.token_urlsafe(24), secrets.token_urlsafe(48)
        now = time.time()
        with self.lock:
            self.pending = {k: v for k, v in self.pending.items() if v["exp"] > now}
            self.pending[state] = {"provider": name, "nonce": nonce, "verifier": verifier, "exp": now + STATE_TTL}
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
        q = {"client_id": self.cfg["providers"][name]["client_id"], "response_type": "code", "scope": "openid email profile",
             "redirect_uri": self.redirect_uri(name), "state": state, "nonce": nonce,
             "code_challenge": challenge, "code_challenge_method": "S256"}
        if name == "microsoft":
            q["response_mode"] = "query"
        return disc["authorization_endpoint"] + "?" + urllib.parse.urlencode(q), state

    def finish(self, name, code, state, cookie_state):
        """Exchange the code, verify the ID token, return the VERIFIED e-mail."""
        with self.lock:
            pend = self.pending.pop(state or "", None)  # single use
        if not pend or pend["provider"] != name or pend["exp"] < time.time():
            raise OidcError("sign-in expired or was not started here; try again")
        if not cookie_state or not secrets.compare_digest(cookie_state, state):
            raise OidcError("sign-in was started in another browser; try again")
        if not code:
            raise OidcError("the provider did not return a code")
        pc = self.cfg["providers"][name]
        disc, jwks = self._discovery(name)
        tok = self.fetch(disc["token_endpoint"], {"grant_type": "authorization_code", "code": code, "redirect_uri": self.redirect_uri(name),
                                                  "client_id": pc["client_id"], "client_secret": pc["client_secret"], "code_verifier": pend["verifier"]})
        idt = tok.get("id_token")
        if not idt:
            raise OidcError("the provider returned no ID token")
        issuers = {disc["issuer"]} | ({"accounts.google.com", "https://accounts.google.com"} if name == "google" else set())
        try:
            claims = verify_id_token(idt, jwks, issuers, pc["client_id"], pend["nonce"])
        except OidcError as e:
            if str(e) == "unknown signing key":  # keys rotated: refresh once
                with self.lock:
                    self.cache.pop(name, None)
                _, jwks = self._discovery(name)
                claims = verify_id_token(idt, jwks, issuers, pc["client_id"], pend["nonce"])
            else:
                raise
        if name == "google":
            email = claims.get("email")
            if claims.get("email_verified") is not True:
                raise OidcError("Google says this e-mail address is not verified")
        else:
            email = claims.get("email") or claims.get("preferred_username")
        if not email or "@" not in str(email):
            raise OidcError("the provider did not share an e-mail address")
        return str(email).strip().lower()

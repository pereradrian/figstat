"""Password hashes (scrypt, from the standard library)."""
from __future__ import annotations
import base64
import hashlib
import hmac
import secrets

N, R, P = 2 ** 14, 8, 1
MIN_LENGTH = 10


def _b64u(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _unb64u(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def check_rules(password):
    if not isinstance(password, str) or len(password) < MIN_LENGTH:
        raise ValueError(f"the password needs at least {MIN_LENGTH} characters")
    if len(password) > 200:
        raise ValueError("the password is too long")


def hash_password(password: str) -> str:
    check_rules(password)
    salt = secrets.token_bytes(16)
    h = hashlib.scrypt(password.encode(), salt=salt, n=N, r=R, p=P, dklen=32)
    return f"scrypt${N}${R}${P}${_b64u(salt)}${_b64u(h)}"


def password_ok(password, stored: str | None) -> bool:
    given = str(password)[:200].encode()
    if not stored:
        hashlib.scrypt(given, salt=b"0" * 16, n=N, r=R, p=P, dklen=32)  # same time whether or not the account has one
        return False
    try:
        _, n, r, p, salt, h = stored.split("$")
        got = hashlib.scrypt(given, salt=_unb64u(salt), n=int(n), r=int(r), p=int(p), dklen=32)
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(got, _unb64u(h))

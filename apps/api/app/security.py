"""OTP hashing, JWT access tokens, opaque refresh tokens."""
from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import timedelta

import jwt

from .config import get_settings
from .models import User, utcnow

ALG = "HS256"


def new_otp() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def hash_otp(phone: str, code: str) -> str:
    return hmac.new(get_settings().otp_pepper.encode(), f"{phone}:{code}".encode(), hashlib.sha256).hexdigest()


def otp_matches(phone: str, code: str, code_hash: str) -> bool:
    return hmac.compare_digest(hash_otp(phone, code), code_hash)


def access_token(user: User) -> tuple[str, int]:
    s = get_settings()
    now = utcnow()
    exp = now + timedelta(minutes=s.access_token_minutes)
    claims = {"sub": str(user.id), "role": user.role, "fpoId": str(user.fpoId) if user.fpoId else None,
              "iat": int(now.timestamp()), "exp": int(exp.timestamp()), "jti": secrets.token_hex(8),
              "typ": "access"}
    return jwt.encode(claims, s.jwt_secret, algorithm=ALG), s.access_token_minutes * 60


def decode_access(token: str) -> dict:
    claims = jwt.decode(token, get_settings().jwt_secret, algorithms=[ALG], options={"require": ["exp", "sub"]})
    if claims.get("typ") != "access":
        raise jwt.InvalidTokenError("wrong token type")
    return claims


def new_refresh_token() -> tuple[str, str]:
    token = secrets.token_urlsafe(48)
    return token, hashlib.sha256(token.encode()).hexdigest()


def hash_refresh(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def mask_upi(upi: str | None) -> str | None:
    """ramesh.reddy@okaxis → ra****dy@okaxis (only the masked form is ever stored or shown)."""
    if not upi or "@" not in upi:
        return upi
    name, bank = upi.split("@", 1)
    if "*" in name:
        return upi
    keep = name[:2] + "****" + (name[-2:] if len(name) > 6 else "")
    return f"{keep}@{bank}"


def upload_token(user_id, kind: str, key: str, extra: dict | None = None, hours: int = 24) -> str:
    """Signed receipt for a file the user uploaded before the case exists. The case create call hands it back,
    so the server (not the client) vouches for the file key and any AI suggestion attached to it."""
    now = utcnow()
    claims = {"sub": str(user_id), "typ": "upload", "kind": kind, "key": key, "x": extra or {},
              "iat": int(now.timestamp()), "exp": int((now + timedelta(hours=hours)).timestamp())}
    return jwt.encode(claims, get_settings().jwt_secret, algorithm=ALG)


def read_upload_token(token: str, user_id, kind: str) -> dict:
    claims = jwt.decode(token, get_settings().jwt_secret, algorithms=[ALG], options={"require": ["exp", "sub"]})
    if claims.get("typ") != "upload" or claims.get("kind") != kind or claims.get("sub") != str(user_id):
        raise jwt.InvalidTokenError("wrong upload token")
    return claims

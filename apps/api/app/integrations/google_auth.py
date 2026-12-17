"""Google sign-in: check a Google Identity Services ID token on the server.

The token is a JWT signed by Google. We check the signature against Google's published keys (cached),
the audience (our OAuth client ID), the issuer, the expiry and that the email is verified.
https://developers.google.com/identity/gsi/web/guides/verify-google-id-token
"""
from __future__ import annotations

import json
import time

import httpx
import jwt

from ..config import get_settings
from .http import http

ISSUERS = ("accounts.google.com", "https://accounts.google.com")
_keys: dict[str, jwt.PyJWK] = {}
_keys_until = 0.0


class GoogleTokenError(Exception):
    pass


async def _signing_key(kid: str, client: httpx.AsyncClient | None = None) -> jwt.PyJWK:
    global _keys, _keys_until
    if kid not in _keys or time.time() > _keys_until:
        async with http(client, timeout=10) as c:
            r = await c.get(get_settings().google_certs_url)
            r.raise_for_status()
        _keys = {k["kid"]: jwt.PyJWK(k) for k in r.json().get("keys", []) if k.get("kid")}
        max_age = 3600
        for part in (r.headers.get("cache-control") or "").split(","):
            if part.strip().startswith("max-age="):
                max_age = min(int(part.strip()[8:] or 3600), 86400)
        _keys_until = time.time() + max_age
    if kid not in _keys:
        raise GoogleTokenError("Unknown signing key")
    return _keys[kid]


async def verify_id_token(token: str, client: httpx.AsyncClient | None = None) -> dict:
    """Return the token's claims, or raise GoogleTokenError."""
    audience = get_settings().google_client_id
    if not audience:
        raise GoogleTokenError("Google sign-in is not configured (GOOGLE_CLIENT_ID)")
    try:
        header = jwt.get_unverified_header(token)
        key = await _signing_key(header.get("kid") or "", client)
        claims = jwt.decode(token, key=key, algorithms=["RS256"], audience=audience,
                            options={"require": ["exp", "iat", "iss", "aud", "sub"]}, leeway=30)
    except (jwt.PyJWTError, httpx.HTTPError, json.JSONDecodeError, ValueError) as e:
        raise GoogleTokenError(f"Invalid Google token: {e.__class__.__name__}") from None
    if claims.get("iss") not in ISSUERS:
        raise GoogleTokenError("Invalid Google token issuer")
    if not claims.get("email") or claims.get("email_verified") not in (True, "true"):
        raise GoogleTokenError("Your Google account email is not verified")
    return claims

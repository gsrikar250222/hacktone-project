"""WhatsApp is a client of the Panta Mitra API, like the web and mobile apps.

Every action a WhatsApp user takes is an ordinary HTTP call to the same FastAPI app, made in-process (no
network) with a short-lived access token for the linked user. So role checks, FPO scoping, validation,
idempotency, rate limits, the ledger, DARE re-planning, notifications and the audit log all apply exactly as
they do in the apps, and no business rule is written twice.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

import httpx
from fastapi import FastAPI

from ..models import User
from ..security import access_token

_app: FastAPI | None = None


def bind_app(app: FastAPI) -> None:
    global _app
    _app = app


@dataclass
class ApiResult:
    status: int
    data: Any

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300

    @property
    def detail(self) -> str:
        d = self.data.get("detail") if isinstance(self.data, dict) else None
        if isinstance(d, list) and d:  # pydantic validation errors
            first = d[0]
            loc = ".".join(str(x) for x in first.get("loc", [])[1:])
            return f"{loc}: {first.get('msg')}" if loc else str(first.get("msg"))
        if isinstance(d, str):
            return d
        return f"Request failed ({self.status})"


def _client(wa_id: str) -> httpx.AsyncClient:
    if _app is None:
        raise RuntimeError("WhatsApp channel is not bound to the API app")
    # Per-number client address, so per-IP limits (OTP requests) count each WhatsApp number on its own.
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=_app, client=(f"wa-{wa_id}", 0)),
                             base_url="http://whatsapp.internal", timeout=120)


async def call(user: User | None, wa_id: str, method: str, path: str, *, json: Any = None,
               params: dict | None = None, files: dict | None = None, data: dict | None = None,
               idempotency_key: str | None = None, headers: dict | None = None) -> ApiResult:
    h = {"X-Request-ID": f"wa-{uuid.uuid4().hex[:16]}", "X-Client": "whatsapp", **(headers or {})}
    if user is not None:
        h["Authorization"] = f"Bearer {access_token(user)[0]}"
    if idempotency_key:
        h["Idempotency-Key"] = idempotency_key[:128]
    async with _client(wa_id) as c:
        r = await c.request(method, path, json=json, params=params, files=files, data=data, headers=h)
    try:
        body = r.json() if r.content else None
    except ValueError:
        body = r.text
    return ApiResult(r.status_code, body)

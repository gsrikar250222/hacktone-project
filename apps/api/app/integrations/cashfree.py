"""Cashfree Payment Gateway (PG API v2025-01-01): create orders, read their status, check webhook signatures.

Keys come only from env vars (CASHFREE_APP_ID, CASHFREE_SECRET_KEY, CASHFREE_ENV=test|production).
Docs: https://www.cashfree.com/docs/api-reference/payments/previous/v2025-01-01/orders/create
"""
from __future__ import annotations

import base64
import hashlib
import hmac

import httpx

from ..config import get_settings
from .http import http

HOSTS = {"test": "https://sandbox.cashfree.com/pg", "production": "https://api.cashfree.com/pg"}


class CashfreeError(Exception):
    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status


def configured() -> bool:
    s = get_settings()
    return bool(s.cashfree_app_id and s.cashfree_secret_key)


def sdk_mode() -> str:
    """What the browser SDK calls the environment."""
    return "production" if get_settings().cashfree_env == "production" else "sandbox"


def _headers(idempotency_key: str | None = None) -> dict[str, str]:
    s = get_settings()
    h = {"x-client-id": s.cashfree_app_id or "", "x-client-secret": s.cashfree_secret_key or "",
         "x-api-version": s.cashfree_api_version, "content-type": "application/json", "accept": "application/json"}
    if idempotency_key:
        h["x-idempotency-key"] = idempotency_key
    return h


def _base() -> str:
    return HOSTS["production" if get_settings().cashfree_env == "production" else "test"]


def _error(r: httpx.Response) -> CashfreeError:
    try:
        msg = r.json().get("message") or r.text[:200]
    except ValueError:
        msg = r.text[:200]
    # 4xx from Cashfree means our request was wrong (amount, phone, keys): show it; 5xx: gateway trouble.
    return CashfreeError(f"Payment gateway: {msg}", 400 if 400 <= r.status_code < 500 and r.status_code != 401 else 502)


async def create_order(*, order_id: str, amount_rupees: float, customer_id: str, customer_phone: str,
                       customer_email: str | None, customer_name: str | None, return_url: str,
                       notify_url: str | None, note: str | None = None,
                       client: httpx.AsyncClient | None = None) -> dict:
    if not configured():
        raise CashfreeError("Online payment is not set up yet (CASHFREE_APP_ID / CASHFREE_SECRET_KEY)", 503)
    customer = {"customer_id": customer_id, "customer_phone": customer_phone}
    if customer_email:
        customer["customer_email"] = customer_email
    if customer_name and len(customer_name) >= 3:
        customer["customer_name"] = customer_name[:100]
    meta = {"return_url": return_url[:250]}
    if notify_url:
        meta["notify_url"] = notify_url[:250]
    body = {"order_id": order_id, "order_amount": round(amount_rupees, 2), "order_currency": "INR",
            "customer_details": customer, "order_meta": meta}
    if note:
        body["order_note"] = note[:200]
    async with http(client, timeout=20) as c:
        try:
            r = await c.post(f"{_base()}/orders", json=body, headers=_headers(order_id))
        except httpx.HTTPError:
            raise CashfreeError("Payment gateway did not answer. Try again.") from None
    if r.status_code >= 300:
        raise _error(r)
    return r.json()


async def get_order(order_id: str, client: httpx.AsyncClient | None = None) -> dict:
    if not configured():
        raise CashfreeError("Online payment is not set up yet", 503)
    async with http(client, timeout=20) as c:
        try:
            r = await c.get(f"{_base()}/orders/{order_id}", headers=_headers())
        except httpx.HTTPError:
            raise CashfreeError("Payment gateway did not answer. Try again.") from None
    if r.status_code >= 300:
        raise _error(r)
    return r.json()


async def get_order_payments(order_id: str, client: httpx.AsyncClient | None = None) -> list[dict]:
    async with http(client, timeout=20) as c:
        try:
            r = await c.get(f"{_base()}/orders/{order_id}/payments", headers=_headers())
        except httpx.HTTPError:
            raise CashfreeError("Payment gateway did not answer. Try again.") from None
    if r.status_code >= 300:
        raise _error(r)
    out = r.json()
    return out if isinstance(out, list) else []


def signature(raw_body: bytes, timestamp: str) -> str:
    secret = (get_settings().cashfree_secret_key or "").encode()
    digest = hmac.new(secret, timestamp.encode() + raw_body, hashlib.sha256).digest()
    return base64.b64encode(digest).decode()


def verify_webhook(raw_body: bytes, timestamp: str | None, sig: str | None) -> bool:
    """x-webhook-signature = base64(HMAC-SHA256(secret key, x-webhook-timestamp + raw body))."""
    if not (configured() and timestamp and sig):
        return False
    return hmac.compare_digest(signature(raw_body, timestamp), sig)

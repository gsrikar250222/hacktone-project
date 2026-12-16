"""Structured JSON logs, request ids, request timing, optional Sentry (only when SENTRY_DSN is set)."""
from __future__ import annotations

import contextvars
import json
import logging
import re
import sys
import time
import uuid

from fastapi import FastAPI, Request

request_id: contextvars.ContextVar[str | None] = contextvars.ContextVar("request_id", default=None)
access_log = logging.getLogger("harvest.access")
REDACT = ("phone", "code", "token", "otp")
# Indian mobile numbers with or without +91/91/0, spaces or dashes; keeps the last 2 digits for support lookups.
_PHONE = re.compile(r"(?<![\w])(?:\+?91[\s-]?|0)?[6-9](?:[\s-]?\d){7}[\s-]?(\d[\s-]?\d)(?!\w)")


def mask_phones(text: str) -> str:
    return _PHONE.sub(lambda m: "******" + re.sub(r"\D", "", m.group(1)), text)


class PhoneMaskFilter(logging.Filter):
    """Masks phone numbers in every log line, including exception text from third-party clients."""

    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage()
        masked = mask_phones(msg)
        if masked != msg:
            record.msg, record.args = masked, None
        return True


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        out = {"ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S"), "level": record.levelname,
               "logger": record.name, "msg": record.getMessage()}
        if rid := request_id.get():
            out["requestId"] = rid
        for k in ("method", "path", "status", "ms", "userId", "ip"):
            if hasattr(record, k):
                out[k] = getattr(record, k)
        if record.exc_info:
            out["exc"] = mask_phones(self.formatException(record.exc_info))
        return json.dumps(out, ensure_ascii=False)


_configured = False


def setup_logging(json_logs: bool, level: str = "INFO") -> None:
    global _configured
    if _configured:
        return
    _configured = True
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter() if json_logs else logging.Formatter(
        "%(asctime)s %(levelname)s %(name)s: %(message)s"))
    handler.addFilter(PhoneMaskFilter())
    root = logging.getLogger()
    root.addHandler(handler)
    root.setLevel(level)
    logging.getLogger("uvicorn.access").disabled = True  # replaced by harvest.access (no query strings)
    # httpx logs every outbound URL at INFO, query string included: that put the data.gov.in api-key in the logs.
    for name in ("httpx", "httpcore"):
        logging.getLogger(name).setLevel(logging.WARNING)


def setup_sentry(dsn: str | None, env: str, release: str) -> None:
    if not dsn:
        return
    import sentry_sdk

    def scrub(event, _hint):
        req = event.get("request") or {}
        req.pop("cookies", None)
        req.pop("data", None)  # bodies may hold phone numbers or codes
        if isinstance(req.get("headers"), dict):
            for h in ("authorization", "cookie"):
                req["headers"].pop(h, None)
        return event

    sentry_sdk.init(dsn=dsn, environment=env, release=release, traces_sample_rate=0.1,
                    before_send=scrub)  # PII is off by default in sentry-sdk 3


def install(app: FastAPI) -> None:
    @app.middleware("http")
    async def request_context(request: Request, call_next):
        rid = request.headers.get("x-request-id") or uuid.uuid4().hex[:16]
        rid = "".join(c for c in rid if c.isalnum() or c in "-_")[:64] or uuid.uuid4().hex[:16]
        token = request_id.set(rid)
        start = time.perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            response.headers["X-Request-ID"] = rid
            return response
        finally:
            if request.url.path not in ("/healthz",):
                access_log.info("request", extra={
                    "method": request.method, "path": request.url.path, "status": status,
                    "ms": round((time.perf_counter() - start) * 1000, 1),
                    "ip": request.client.host if request.client else None})
            request_id.reset(token)

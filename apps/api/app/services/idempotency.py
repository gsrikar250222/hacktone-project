"""Idempotency-Key support for every authenticated write (POST/PUT/PATCH/DELETE).

A client sends `Idempotency-Key: <uuid>` with a write. The first request runs and its response (status
+ body) is stored for 24 h under sha256(user id + key). A retry with the same key and the same request
body gets the stored response back (header `Idempotent-Replayed: true`) without running the handler
again. The same key with a different body is rejected (422); a retry while the first is still running
gets 409. A 5xx response is not stored, so the client may retry it.

This is a second line of defence. The first is that every state change is a conditional update or a
unique index (see services/plans.py, services/workflow.py), so even a client that sends no key cannot
apply the same change twice.
"""
from __future__ import annotations

import hashlib
import json
from datetime import timedelta

from pymongo.errors import DuplicateKeyError
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from ..models import IdempotencyRecord, utcnow
from ..security import decode_access

WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
TTL = timedelta(hours=24)
MAX_KEY = 128


def _user_from_scope(scope: Scope) -> str | None:
    for k, v in scope.get("headers", []):
        if k == b"authorization":
            val = v.decode("latin-1")
            if val.lower().startswith("bearer "):
                try:
                    return decode_access(val[7:])["sub"]
                except Exception:  # invalid tokens are rejected by the route itself
                    return None
    return None


def _header(scope: Scope, name: bytes) -> str | None:
    for k, v in scope.get("headers", []):
        if k == name:
            return v.decode("latin-1")
    return None


async def _json_response(send: Send, status: int, payload: dict, extra: list | None = None) -> None:
    body = json.dumps(payload).encode()
    await send({"type": "http.response.start", "status": status,
                "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()),
                            *(extra or [])]})
    await send({"type": "http.response.body", "body": body})


class IdempotencyMiddleware:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] not in WRITE_METHODS:
            return await self.app(scope, receive, send)
        key = _header(scope, b"idempotency-key")
        if not key:
            return await self.app(scope, receive, send)
        if len(key) > MAX_KEY or len(key) < 8:
            return await _json_response(send, 422, {"detail": "Idempotency-Key must be 8 to 128 characters"})
        user = _user_from_scope(scope)
        if user is None:  # unauthenticated writes (OTP) are protected by their own rate limits
            return await self.app(scope, receive, send)

        # Read the whole body so it can be hashed, then replay it to the app.
        chunks, more = [], True
        while more:
            msg = await receive()
            chunks.append(msg.get("body", b""))
            more = msg.get("more_body", False)
        raw = b"".join(chunks)
        req_hash = hashlib.sha256(scope["method"].encode() + b" " + scope["path"].encode() + b"\n" + raw).hexdigest()
        rec_id = hashlib.sha256(f"{user}:{key}".encode()).hexdigest()

        coll = IdempotencyRecord.get_pymongo_collection()
        now = utcnow()
        try:
            await coll.insert_one({"_id": rec_id, "userId": user, "method": scope["method"], "path": scope["path"],
                                   "requestHash": req_hash, "state": "in_progress", "createdAt": now,
                                   "expiresAt": now + TTL})
        except DuplicateKeyError:
            prev = await coll.find_one({"_id": rec_id})
            if prev is None:  # expired between the insert and the read; treat as new next time
                return await _json_response(send, 409, {"detail": "Retry the request"})
            if prev["requestHash"] != req_hash:
                return await _json_response(send, 422, {"detail": "Idempotency-Key was already used for a different request"})
            if prev["state"] != "completed":
                return await _json_response(send, 409, {"detail": "The original request is still being processed"})
            body = (prev.get("body") or "").encode()
            await send({"type": "http.response.start", "status": prev["statusCode"],
                        "headers": [(b"content-type", (prev.get("contentType") or "application/json").encode()),
                                    (b"content-length", str(len(body)).encode()),
                                    (b"idempotent-replayed", b"true")]})
            await send({"type": "http.response.body", "body": body})
            return

        sent = False

        async def replay_receive() -> Message:
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": raw, "more_body": False}
            return await receive()

        status_code, ctype, out = 500, None, []

        async def capture_send(msg: Message) -> None:
            nonlocal status_code, ctype
            if msg["type"] == "http.response.start":
                status_code = msg["status"]
                for k, v in msg.get("headers", []):
                    if k.lower() == b"content-type":
                        ctype = v.decode("latin-1")
            elif msg["type"] == "http.response.body":
                out.append(msg.get("body", b""))
            await send(msg)

        try:
            await self.app(scope, replay_receive, capture_send)
        except Exception:
            await coll.delete_one({"_id": rec_id})
            raise
        if status_code >= 500:
            await coll.delete_one({"_id": rec_id})
        else:
            await coll.update_one({"_id": rec_id}, {"$set": {
                "state": "completed", "statusCode": status_code, "contentType": ctype,
                "body": b"".join(out).decode("utf-8", "replace")}})

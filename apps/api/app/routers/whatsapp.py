"""WhatsApp Business Platform webhook (Meta Cloud API) and linking codes for the apps.

  GET  /api/v1/whatsapp/webhook   Meta's verification handshake (hub.verify_token must match)
  POST /api/v1/whatsapp/webhook   messages + delivery statuses; X-Hub-Signature-256 checked on the raw body
  POST /api/v1/whatsapp/link-code a signed-in user gets a code to send as "LINK 123456" (links without SMS)
  GET  /api/v1/whatsapp/status    super admin: channel health

The webhook answers 200 at once and processes each message in the background, because Meta retries slow
webhooks. Each message id (wamid) is stored once (unique index), so Meta's retries and duplicates are ignored.
Messages from one number are processed one at a time, in order. A message caught by a restart is picked up
again by the job runner (sweep).
"""
from __future__ import annotations

import asyncio
import json
import logging
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from pydantic import BaseModel
from pymongo.errors import DuplicateKeyError

from ..config import get_settings
from ..deps import current_user, require_roles
from ..integrations import whatsapp as wa
from ..models import User, WaContact, WaMessage, utcnow
from ..services.audit import audit
from ..services.ratelimit import hit

log = logging.getLogger("harvest.whatsapp")
router = APIRouter(prefix="/api/v1/whatsapp", tags=["whatsapp"])

PROCESS_INLINE = False  # tests: process before the webhook returns
MAX_AGE = timedelta(hours=24)  # a message older than this (Meta catching up after an outage) is not acted on
_tasks: set[asyncio.Task] = set()


@router.get("/webhook", include_in_schema=False)
async def verify(mode: str = Query(alias="hub.mode", default=""), token: str = Query(alias="hub.verify_token", default=""),
                 challenge: str = Query(alias="hub.challenge", default="")):
    import hmac
    want = get_settings().whatsapp_verify_token
    if mode == "subscribe" and want and hmac.compare_digest(token.encode(), want.encode()):
        return Response(challenge, media_type="text/plain")
    raise HTTPException(status.HTTP_403_FORBIDDEN, "Verification failed")


@router.post("/webhook", include_in_schema=False)
async def receive(request: Request):
    s = get_settings()
    raw = await request.body()
    if s.whatsapp_provider == "none":
        return {"ok": True, "ignored": "whatsapp disabled"}
    if s.whatsapp_app_secret:
        if not wa.verify_signature(s.whatsapp_app_secret, raw, request.headers.get("x-hub-signature-256")):
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Bad signature")
    elif s.whatsapp_provider == "meta" or s.env == "production":
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "WHATSAPP_APP_SECRET is not configured")
    try:
        body = json.loads(raw or b"{}")
    except ValueError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid JSON") from None
    if body.get("object") != "whatsapp_business_account":
        return {"ok": True}
    queued = []
    for entry in body.get("entry") or []:
        for change in entry.get("changes") or []:
            if change.get("field") != "messages":
                continue
            value = change.get("value") or {}
            pnid = (value.get("metadata") or {}).get("phone_number_id")
            if s.whatsapp_phone_number_id and pnid and pnid != s.whatsapp_phone_number_id:
                continue  # another number on the same app
            for st in value.get("statuses") or []:
                await _status(st)
            contacts = value.get("contacts") or []
            for msg in value.get("messages") or []:
                row = await _store(msg, contacts)
                if row is not None:
                    queued.append(row)
    for row in queued:
        if PROCESS_INLINE:
            await process(row)
        else:
            t = asyncio.create_task(process(row))
            _tasks.add(t)
            t.add_done_callback(_tasks.discard)
    return {"ok": True}


async def _store(msg: dict, contacts: list[dict]) -> WaMessage | None:
    wamid, frm = msg.get("id"), msg.get("from", "")
    if not wamid or not frm.isdigit():
        return None
    from ..whatsapp.core import Inbound
    row = WaMessage(direction="in", wamid=wamid, waId=frm, type=msg.get("type", "?")[:40],
                    summary=Inbound.parse(msg, contacts).summary(), payload={"msg": msg, "contacts": contacts})
    try:
        await row.insert()
    except DuplicateKeyError:
        return None  # Meta retried a message we already have
    return row


async def _status(st: dict) -> None:
    wamid, state = st.get("id"), st.get("status")
    if not wamid or state not in ("sent", "delivered", "read", "failed"):
        return
    upd: dict = {"statusAt": utcnow()}
    order = {"sent": 1, "delivered": 2, "read": 3}
    if state == "failed":
        errs = st.get("errors") or [{}]
        upd |= {"status": "failed", "error": f"{errs[0].get('code', '')} {errs[0].get('title', '')}"[:300]}
        await WaMessage.get_pymongo_collection().update_one({"wamid": wamid, "direction": "out"}, {"$set": upd})
        return
    # statuses can arrive out of order: never move "read" back to "delivered"
    lower = [k for k, v in order.items() if v < order[state]]
    await WaMessage.get_pymongo_collection().update_one(
        {"wamid": wamid, "direction": "out", "status": {"$in": [*lower, "skipped"]}},
        {"$set": {**upd, "status": state}})


async def process(row: WaMessage) -> None:
    from ..whatsapp import engine
    from ..whatsapp.core import Ctx, Inbound
    from ..whatsapp.texts import t
    res = await WaMessage.get_pymongo_collection().update_one(
        {"_id": row.id, "status": "received"}, {"$set": {"status": "processing", "statusAt": utcnow()}})
    if res.modified_count == 0:
        return  # another worker has it
    msg, contacts = row.payload["msg"], row.payload.get("contacts") or []
    ib = Inbound.parse(msg, contacts)
    ts = int(msg.get("timestamp") or 0)
    if ts and datetime.fromtimestamp(ts, UTC) < utcnow() - MAX_AGE:
        await _done(row, "skipped", "older than 24 hours")
        return
    try:
        await wa.get_wa_client().mark_read(ib.wamid)
        await engine.handle(ib)
        await _done(row, "processed")
    except Exception as e:  # noqa: BLE001 — tell the user, record it, never crash the worker
        log.exception("whatsapp message failed")
        await _done(row, "failed", f"{type(e).__name__}: {e}")
        try:
            c = await WaContact.find_one(WaContact.waId == ib.wa_id)
            if c:
                await Ctx(contact=c, user=None).say(t(c.language, "error"))
        except Exception:  # noqa: BLE001
            log.exception("could not send the error reply")


async def _done(row: WaMessage, state: str, error: str | None = None) -> None:
    await WaMessage.get_pymongo_collection().update_one(
        {"_id": row.id}, {"$set": {"status": state, "statusAt": utcnow(), "error": error[:300] if error else None,
                                   "payload": None}})


async def sweep(older_than_s: int = 120) -> int:
    """Job runner: messages stored but never processed (the API restarted mid-way) are processed now."""
    cutoff = utcnow() - timedelta(seconds=older_than_s)
    await WaMessage.get_pymongo_collection().update_many(
        {"direction": "in", "status": "processing", "statusAt": {"$lt": cutoff - timedelta(minutes=10)}},
        {"$set": {"status": "received"}})
    n = 0
    for row in await WaMessage.find({"direction": "in", "status": "received", "at": {"$lt": cutoff}}).sort("at").limit(50).to_list():
        await process(row)
        n += 1
    return n


# ── linking from the app ──────────────────────────────────────────────────
class LinkCodeOut(BaseModel):
    code: str
    message: str
    expiresInSeconds: int
    businessNumber: str | None
    linked: bool


@router.post("/link-code", response_model=LinkCodeOut)
async def link_code(request: Request, user: User = Depends(current_user)):
    """Send `LINK <code>` from the WhatsApp account on this same phone number to link it without an SMS."""
    from ..whatsapp.core import issue_code
    if not await hit("wa_link_code", str(user.id), 5, 3600):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many codes; try again later")
    code = await issue_code(user.phone, "link_app", 10)
    linked = await WaContact.find_one(WaContact.userId == user.id) is not None
    await audit(user.id, "whatsapp.link_code_issued", "users", user.id)
    return LinkCodeOut(code=code, message=f"LINK {code}", expiresInSeconds=600,
                       businessNumber=get_settings().whatsapp_business_number, linked=linked)


@router.delete("/link", status_code=204)
async def unlink(user: User = Depends(current_user)):
    """Disconnect WhatsApp from this account (the number must link again with a code to use it)."""
    res = await WaContact.get_pymongo_collection().update_many(
        {"userId": user.id}, {"$set": {"userId": None, "linkedAt": None, "flow": None, "step": None, "data": {}}})
    if res.modified_count:
        await audit(user.id, "whatsapp.unlinked", "users", user.id)
    return Response(status_code=204)


@router.get("/status")
async def channel_status(user: User = Depends(require_roles("super_admin"))):
    s = get_settings()
    since = utcnow() - timedelta(hours=24)
    agg = await WaMessage.get_pymongo_collection().aggregate(
        [{"$match": {"at": {"$gte": since}}}, {"$group": {"_id": {"d": "$direction", "s": "$status"}, "n": {"$sum": 1}}}])
    counts = {f"{r['_id']['d']}:{r['_id']['s']}": r["n"] async for r in agg}
    return {"provider": s.whatsapp_provider, "graphVersion": s.whatsapp_graph_version,
            "signatureCheck": bool(s.whatsapp_app_secret), "linkRequiresSmsOtp": s.whatsapp_link_requires_sms_otp,
            "contacts": await WaContact.count(), "linkedContacts": await WaContact.find({"userId": {"$ne": None}}).count(),
            "optedOut": await WaContact.find({"optedOut": True}).count(), "last24h": counts}

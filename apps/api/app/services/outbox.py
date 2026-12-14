"""Transactional outbox + a small durable job runner (MongoDB-backed, no extra infrastructure).

A state change and the follow-up work it implies (notify the farmer, re-plan the residual, alert the FPO)
are written in the SAME transaction: `enqueue(..., session=s)`. The worker drains pending events with
retries and exponential backoff; after MAX_ATTEMPTS an event is marked failed, written to the audit log and
the FPO admins are alerted, so nothing is lost silently. `dedupeKey` is unique: the same event can never
be queued twice, and handlers must be idempotent because an event may run more than once after a crash.
"""
from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from datetime import timedelta

from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from ..models import AuditLog, OutboxEvent, utcnow

log = logging.getLogger("harvest.outbox")
MAX_ATTEMPTS = 5
LOCK = timedelta(minutes=2)
HANDLERS: dict[str, Callable[[dict], Awaitable[None]]] = {}


def handler(event_type: str):
    def deco(fn):
        HANDLERS[event_type] = fn
        return fn
    return deco


async def enqueue(event_type: str, payload: dict, dedupe_key: str, session=None) -> bool:
    """Queue once. Inside a transaction the existence check is a read (a failed insert would abort it)."""
    if await OutboxEvent.find_one(OutboxEvent.dedupeKey == dedupe_key, session=session):
        return False
    try:
        await OutboxEvent(type=event_type, payload=payload, dedupeKey=dedupe_key).insert(session=session)
        return True
    except DuplicateKeyError:
        if session is not None:
            raise
        return False


async def _claim() -> OutboxEvent | None:
    now = utcnow()
    doc = await OutboxEvent.get_pymongo_collection().find_one_and_update(
        {"$or": [{"status": "pending", "nextAttemptAt": {"$lte": now}},
                 {"status": "processing", "lockedUntil": {"$lt": now}}]},  # a crashed worker's event
        {"$set": {"status": "processing", "lockedUntil": now + LOCK}, "$inc": {"attempts": 1}},
        sort=[("nextAttemptAt", 1)], return_document=ReturnDocument.AFTER)
    return OutboxEvent.model_validate(doc) if doc else None


async def process(max_events: int = 100) -> dict:
    report = {"done": 0, "retried": 0, "failed": 0}
    for _ in range(max_events):
        ev = await _claim()
        if ev is None:
            break
        fn = HANDLERS.get(ev.type)
        try:
            if fn is None:
                raise RuntimeError(f"no handler for {ev.type}")
            await fn(ev.payload)
        except Exception as e:  # noqa: BLE001 — every failure is recorded, none is swallowed
            err = f"{type(e).__name__}: {e}"[:500]
            if ev.attempts >= MAX_ATTEMPTS:
                await OutboxEvent.get_pymongo_collection().update_one(
                    {"_id": ev.id}, {"$set": {"status": "failed", "lastError": err, "lockedUntil": None}})
                await AuditLog(action="job.failed", entity="outbox_events", entityId=str(ev.id),
                               after={"type": ev.type, "error": err, "attempts": ev.attempts}).insert()
                await _alert_failed(ev, err)
                log.error("outbox event %s failed permanently: %s", ev.id, err)
                report["failed"] += 1
            else:
                delay = timedelta(seconds=min(30 * 2 ** (ev.attempts - 1), 3600))
                await OutboxEvent.get_pymongo_collection().update_one(
                    {"_id": ev.id}, {"$set": {"status": "pending", "lastError": err, "nextAttemptAt": utcnow() + delay,
                                              "lockedUntil": None}})
                report["retried"] += 1
            continue
        await OutboxEvent.get_pymongo_collection().update_one(
            {"_id": ev.id}, {"$set": {"status": "done", "processedAt": utcnow(), "lockedUntil": None}})
        report["done"] += 1
    return report


async def _alert_failed(ev: OutboxEvent, err: str) -> None:
    from ..models import User
    from .notify import notify
    fpo_id = ev.payload.get("fpoId")
    q = {"role": "fpo_admin"} | ({"fpoId": __import__("beanie").PydanticObjectId(fpo_id)} if fpo_id else {})
    for u in await User.find(q).to_list():
        try:
            await notify(u.id, "job.failed", "Background task failed",
                         f"{ev.type} failed after {ev.attempts} attempts: {err[:120]}", {"eventId": str(ev.id)})
        except Exception:  # noqa: BLE001 — alerting must not mask the original failure
            log.exception("could not alert FPO admin about failed job")

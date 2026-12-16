"""DARE super admin console: platform-wide oversight. Every route here requires the super_admin role.

* Overview and system health: people by role, lots by status, open loads, overdue payments, open disputes,
  ledger reconciliation across all FPOs, failed background jobs, last mandi price sync, database ping.
* FPOs: create (registration), list with health numbers.
* Accounts: search, suspend/reactivate (suspension also revokes refresh sessions), assign FPO staff roles.
* Disputes past their decision deadline (escalations).
* Alerts: signals that need a person to look, never automatic punishment.
* Audit log viewer and in-app broadcast notifications.

Platform fees and subscriptions are intentionally absent: there is no legal or commercial basis for them yet.
"""
from __future__ import annotations

from datetime import timedelta
from typing import Literal

from beanie import PydanticObjectId
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field

from .. import db as dbmod
from ..deps import client_ip, require_roles
from ..models import (
    AuditLog,
    AuthSession,
    Buyer,
    Dispute,
    Farmer,
    Fpo,
    GeoPoint,
    MandiPrice,
    Notification,
    OutboxEvent,
    Payment,
    RescueCase,
    Shipment,
    Transporter,
    User,
    utcnow,
)
from ..services import ledger
from ..services.audit import audit

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])
admin = require_roles("super_admin")


async def _agg(model, pipeline: list) -> list[dict]:
    cur = await model.get_pymongo_collection().aggregate(pipeline)
    return await cur.to_list(None)


async def _count_by(model, field: str, match: dict | None = None) -> dict[str, int]:
    pipeline = ([{"$match": match}] if match else []) + [{"$group": {"_id": f"${field}", "n": {"$sum": 1}}}]
    rows = await _agg(model, pipeline)
    return {str(r["_id"]): r["n"] for r in rows}


@router.get("/overview")
async def overview(_: User = Depends(admin)):
    now = utcnow()
    try:
        await dbmod.client().admin.command("ping")
        db_ok = True
    except Exception:
        db_ok = False
    rec = await ledger.reconcile(None)
    last_price = await MandiPrice.find({"isDemo": {"$ne": True}}).sort(-MandiPrice.ingestedAt).limit(1).to_list()
    rescued = await _agg(RescueCase, [
        {"$match": {"status": "rescued", "isDemo": {"$ne": True}}},
        {"$group": {"_id": None, "kg": {"$sum": {"$ifNull": ["$qtyWeighedKg", "$qtyKg"]}}, "n": {"$sum": 1}}}])
    return {
        "usersByRole": await _count_by(User, "role"),
        "fpos": await Fpo.find_all().count(),
        "casesByStatus": await _count_by(RescueCase, "status"),
        "openLoads": await Shipment.find({"status": {"$in": ["assigned", "picked_up", "delivered", "disputed"]}}).count(),
        "overduePayments": await Payment.find({"status": {"$in": ["pending", "claimed"]}, "dueAt": {"$lt": now}}).count(),
        "openDisputes": await Dispute.find({"status": "open"}).count(),
        "escalatedDisputes": await Dispute.find({"status": "open", "deadline": {"$lt": now}}).count(),
        "realKgRescued": rescued[0]["kg"] if rescued else 0,
        "realLotsRescued": rescued[0]["n"] if rescued else 0,
        "health": {
            "database": db_ok,
            "ledgerReconciled": rec.get("ok"),
            "ledgerMismatches": len(rec.get("mismatches", [])),
            "failedJobs": await OutboxEvent.find({"status": "failed"}).count(),
            "pendingJobs": await OutboxEvent.find({"status": "pending", "nextAttemptAt": {"$lt": now - timedelta(minutes=5)}}).count(),
            "lastPriceSync": last_price[0].ingestedAt.isoformat() if last_price else None,
        },
    }


# ── mandi price sync ──────────────────────────────────────────────────────
_SYNC_TASKS: set = set()


@router.post("/prices/sync", status_code=202)
async def sync_prices_now(request: Request, user: User = Depends(admin)):
    """Start one AGMARKNET sync in the background (it can take minutes). The result is written to the audit
    log as prices.synced and shows as lastPriceSync on the overview."""
    import asyncio

    from .. import worker
    if any(not t.done() for t in _SYNC_TASKS):
        raise HTTPException(status.HTTP_409_CONFLICT, "A price sync is already running")
    async def run() -> None:
        try:
            await worker.sync_once()
        except Exception:
            worker.log.exception("price sync failed")

    task = asyncio.create_task(run())
    _SYNC_TASKS.add(task)
    task.add_done_callback(_SYNC_TASKS.discard)
    await audit(user.id, "prices.sync_requested", "mandi_prices", "agmarknet", ip=client_ip(request))
    return {"started": True}


# ── FPOs ──────────────────────────────────────────────────────────────────
class FpoIn(BaseModel):
    name: str = Field(min_length=3, max_length=160)
    registrationNo: str | None = Field(default=None, max_length=60)
    district: str = Field(min_length=2, max_length=80)
    state: str = Field(default="Andhra Pradesh", max_length=80)
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)


@router.get("/fpos")
async def fpos(_: User = Depends(admin)):
    now = utcnow()
    out = []
    for f in await Fpo.find_all().to_list():
        out.append({"id": str(f.id), "name": f.name, "district": f.district, "state": f.state,
                    "registrationNo": f.registrationNo, "isDemo": f.isDemo,
                    "farmers": await Farmer.find({"fpoId": f.id}).count(),
                    "staff": await User.find({"fpoId": f.id, "role": {"$in": ["fpo_admin", "fpo_staff"]}}).count(),
                    "openLots": await RescueCase.find({"fpoId": f.id, "status": {"$nin": ["rescued", "cancelled", "expired"]}}).count(),
                    "openDisputes": await Dispute.find({"fpoId": f.id, "status": "open"}).count(),
                    "overduePayments": await Payment.find({"fpoId": f.id, "status": {"$in": ["pending", "claimed"]},
                                                           "dueAt": {"$lt": now}}).count()})
    return out


@router.post("/fpos", status_code=201)
async def create_fpo(body: FpoIn, request: Request, user: User = Depends(admin)):
    if await Fpo.find_one({"name": body.name}):
        raise HTTPException(status.HTTP_409_CONFLICT, "An FPO with this name exists")
    f = await Fpo(name=body.name, registrationNo=body.registrationNo, district=body.district, state=body.state,
                  location=GeoPoint.of(body.lat, body.lng)).insert()
    await audit(user.id, "fpo.created", "fpos", f.id, after=body.model_dump(), ip=client_ip(request))
    return {"id": str(f.id), "name": f.name}


# ── accounts ──────────────────────────────────────────────────────────────
@router.get("/users")
async def users(_: User = Depends(admin), role: str | None = None, q: str | None = Query(None, max_length=40),
                limit: int = Query(100, ge=1, le=500)):
    flt: dict = {}
    if role:
        flt["role"] = None if role == "none" else role
    if q:
        import re
        flt["$or"] = [{"phone": {"$regex": re.escape(q)}}, {"name": {"$regex": re.escape(q), "$options": "i"}}]
    rows = await User.find(flt).sort(-User.createdAt).limit(limit).to_list()
    return [{"id": str(u.id), "name": u.name, "phone": u.phone, "role": u.role, "status": u.status,
             "fpoId": str(u.fpoId) if u.fpoId else None, "createdAt": u.createdAt.isoformat()} for u in rows]


class StatusIn(BaseModel):
    status: Literal["active", "suspended"]
    reason: str = Field(min_length=3, max_length=200)


@router.post("/users/{user_id}/status")
async def set_status(user_id: PydanticObjectId, body: StatusIn, request: Request, me: User = Depends(admin)):
    u = await User.get(user_id)
    if u is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    if u.id == me.id:
        raise HTTPException(status.HTTP_409_CONFLICT, "You cannot suspend your own account")
    before = u.status
    u.status = body.status
    await u.save()
    if body.status == "suspended":  # access tokens stop working at once (current_user checks status); end sessions too
        await AuthSession.get_pymongo_collection().update_many({"userId": u.id, "revokedAt": None},
                                                              {"$set": {"revokedAt": utcnow()}})
    await audit(me.id, f"user.{body.status}", "users", u.id, {"status": before}, {"status": body.status,
                                                                                  "reason": body.reason}, client_ip(request))
    return {"id": str(u.id), "status": u.status}


class RoleIn(BaseModel):
    role: Literal["fpo_admin", "fpo_staff"]
    fpoId: PydanticObjectId


@router.post("/users/{user_id}/fpo-role")
async def assign_fpo_role(user_id: PydanticObjectId, body: RoleIn, request: Request, me: User = Depends(admin)):
    """Make a signed-up account FPO staff. Farmers, buyers and transporters keep their own role."""
    u = await User.get(user_id)
    if u is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    if u.role not in (None, "fpo_admin", "fpo_staff"):
        raise HTTPException(status.HTTP_409_CONFLICT, f"Account is registered as {u.role}")
    fpo = await Fpo.get(body.fpoId)
    if fpo is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "FPO not found")
    before = {"role": u.role, "fpoId": str(u.fpoId) if u.fpoId else None}
    u.role, u.fpoId = body.role, fpo.id
    await u.save()
    if body.role == "fpo_admin" and u.id not in fpo.adminUserIds:
        fpo.adminUserIds.append(u.id)
        await fpo.save()
    await audit(me.id, "user.fpo_role_assigned", "users", u.id, before, {"role": body.role, "fpoId": str(fpo.id)},
                client_ip(request))
    return {"id": str(u.id), "role": u.role, "fpoId": str(u.fpoId)}


# ── escalations and alerts ────────────────────────────────────────────────
@router.get("/disputes")
async def disputes(_: User = Depends(admin), escalated: bool = False):
    flt: dict = {"status": "open"}
    if escalated:
        flt["deadline"] = {"$lt": utcnow()}
    rows = await Dispute.find(flt).sort(+Dispute.deadline).limit(200).to_list()
    fpo_names = {f.id: f.name for f in await Fpo.find({"_id": {"$in": [d.fpoId for d in rows if d.fpoId]}}).to_list()}
    cases = {c.id: c.caseNo for c in await RescueCase.find({"_id": {"$in": [d.caseId for d in rows]}}).to_list()}
    now = utcnow()
    return [{"id": str(d.id), "caseId": str(d.caseId), "caseNo": cases.get(d.caseId), "fpoName": fpo_names.get(d.fpoId),
             "reason": d.reason, "raisedByRole": d.raisedByRole, "deadline": d.deadline.isoformat(),
             "overdueHours": max(0, round((now - d.deadline).total_seconds() / 3600, 1))} for d in rows]


@router.get("/alerts")
async def alerts(_: User = Depends(admin), days: int = Query(7, ge=1, le=90)):
    """Signals for a person to review. Thresholds are deliberately simple and explained in each alert."""
    since = utcnow() - timedelta(days=days)
    out = []
    for a in await AuditLog.find({"action": "auth.refresh_reuse_detected", "at": {"$gte": since}}).to_list():
        out.append({"kind": "token_reuse", "severity": "high", "entity": "users", "entityId": a.entityId,
                    "at": a.at.isoformat(), "detail": "A revoked sign-in token was used again; all sessions were revoked"})
    cancels = await _agg(Shipment, [
        {"$match": {"status": {"$in": ["cancelled", "lapsed"]}, "updatedAt": {"$gte": since}}},
        {"$group": {"_id": "$buyerId", "n": {"$sum": 1}}}, {"$match": {"n": {"$gte": 2}}}])
    names = {b.id: b.businessName for b in await Buyer.find({"_id": {"$in": [c["_id"] for c in cancels]}}).to_list()}
    for c in cancels:
        out.append({"kind": "buyer_cancellations", "severity": "medium", "entity": "buyers", "entityId": str(c["_id"]),
                    "detail": f"{names.get(c['_id'], 'Buyer')} cancelled or let {c['n']} loads lapse in {days} days"})
    fpo_conf = await _agg(Payment, [
        {"$match": {"status": "paid", "paidAt": {"$gte": since}}},
        {"$group": {"_id": "$fpoId", "all": {"$sum": 1},
                    "byFpo": {"$sum": {"$cond": [{"$ne": ["$confirmedByRole", "farmer"]}, 1, 0]}}}}])
    fnames = {f.id: f.name for f in await Fpo.find({"_id": {"$in": [r["_id"] for r in fpo_conf if r["_id"]]}}).to_list()}
    for r in fpo_conf:
        if r["all"] >= 3 and r["byFpo"] / r["all"] > 0.5:
            out.append({"kind": "payments_confirmed_by_staff", "severity": "medium", "entity": "fpos",
                        "entityId": str(r["_id"]),
                        "detail": f"{fnames.get(r['_id'], 'FPO')}: {r['byFpo']} of {r['all']} payments were confirmed by "
                                  "staff, not the farmer. Call a sample of farmers to check the money arrived."})
    shorts = await _agg(Dispute, [
        {"$match": {"reason": "short_weight", "createdAt": {"$gte": since}}},
        {"$lookup": {"from": "shipments", "localField": "shipmentId", "foreignField": "_id", "as": "s"}},
        {"$unwind": "$s"}, {"$group": {"_id": "$s.buyerId", "n": {"$sum": 1}}}, {"$match": {"n": {"$gte": 2}}}])
    snames = {b.id: b.businessName for b in await Buyer.find({"_id": {"$in": [r["_id"] for r in shorts]}}).to_list()}
    for r in shorts:
        out.append({"kind": "repeated_short_weight", "severity": "medium", "entity": "buyers", "entityId": str(r["_id"]),
                    "detail": f"{snames.get(r['_id'], 'Buyer')} reported short weight {r['n']} times in {days} days"})
    failed = await OutboxEvent.find({"status": "failed"}).count()
    if failed:
        out.append({"kind": "failed_jobs", "severity": "high", "entity": "outbox_events", "entityId": "",
                    "detail": f"{failed} background jobs failed permanently (notifications or follow-ups were not sent)"})
    pending_tr = await Transporter.find({"status": "pending"}).count()
    if pending_tr:
        out.append({"kind": "transporters_pending", "severity": "low", "entity": "transporters", "entityId": "",
                    "detail": f"{pending_tr} transporters are waiting for FPO verification"})
    return out


# ── audit log viewer ──────────────────────────────────────────────────────
@router.get("/audit")
async def audit_log(_: User = Depends(admin), entity: str | None = Query(None, max_length=40),
                    action: str | None = Query(None, max_length=60), entityId: str | None = Query(None, max_length=40),
                    limit: int = Query(100, ge=1, le=500)):
    flt: dict = {}
    if entity:
        flt["entity"] = entity
    if action:
        flt["action"] = action
    if entityId:
        flt["entityId"] = entityId
    rows = await AuditLog.find(flt).sort(-AuditLog.at).limit(limit).to_list()
    return [{"at": a.at.isoformat(), "action": a.action, "entity": a.entity, "entityId": a.entityId,
             "actorId": str(a.actorId) if a.actorId else None, "ip": a.ip} for a in rows]


# ── broadcast (in-app only; SMS broadcasts cost money and need consent) ──
class BroadcastIn(BaseModel):
    role: Literal["farmer", "buyer", "transporter", "fpo_admin", "fpo_staff"]
    fpoId: PydanticObjectId | None = None
    title: str = Field(min_length=3, max_length=80)
    body: str = Field(min_length=3, max_length=500)


@router.post("/broadcast", status_code=201)
async def broadcast(body: BroadcastIn, request: Request, me: User = Depends(admin)):
    flt: dict = {"role": body.role, "status": "active"}
    if body.fpoId:
        flt["fpoId"] = body.fpoId
    targets = await User.find(flt).limit(5000).to_list()
    if targets:
        await Notification.insert_many([Notification(userId=u.id, type="broadcast", title=body.title, body=body.body,
                                                     channel="in_app") for u in targets])
    await audit(me.id, "notification.broadcast", "notifications", body.role,
                after={"role": body.role, "fpoId": str(body.fpoId) if body.fpoId else None, "title": body.title,
                       "recipients": len(targets)}, ip=client_ip(request))
    return {"recipients": len(targets)}

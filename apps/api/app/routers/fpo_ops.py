"""Read models for the FPO operations screens: every load that needs a person today, and every payment due.

Both are scoped to the caller's FPO (super_admin sees all). They only read; every action goes through the
workflow and finance endpoints, which carry the state machine, transactions and audit.
"""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from beanie import PydanticObjectId
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from ..deps import require_roles
from ..models import Buyer, Farmer, Payment, RescueCase, Shipment, User, utcnow
from ..services.workflow import planned_kg, planned_transport_paise

router = APIRouter(prefix="/api/v1/fpo", tags=["fpo"])
fpo_user = require_roles("fpo_admin", "fpo_staff", "super_admin")

OPEN = ["assigned", "picked_up", "delivered", "disputed"]


def _scope(user: User) -> dict:
    if user.role == "super_admin":
        return {}
    if not user.fpoId:
        raise HTTPException(403, "No FPO assigned to this account")
    return {"fpoId": user.fpoId}


def _stage(s: Shipment) -> str:
    """The next thing a person has to do for this load."""
    h = s.handover or {}
    if s.status == "assigned":
        if not s.buyerConfirmed:
            return "await_confirmation"
        return "book_truck" if not s.vehicleNo else "weigh_pickup"
    if s.status == "picked_up":
        return "in_transit"
    if s.status == "disputed":
        return "dispute"
    if s.status == "delivered" and h.get("status") == "awaiting_ack":
        return "await_acknowledgement"
    return "done"


class OpsShipment(BaseModel):
    id: str
    caseId: str
    caseNo: str
    crop: str
    farmerName: str | None
    village: str | None
    buyerId: str
    buyerName: str | None
    buyerPhone: str | None
    status: str
    stage: str
    kg: float
    plannedKg: dict[str, int]
    pickupWeighed: dict[str, int] | None
    receivedKg: dict[str, int] | None
    plannedTransportPaise: int
    confirmBy: datetime | None
    buyerConfirmed: bool
    buyerConfirmedVia: str | None
    vehicleNo: str | None
    driverPhone: str | None
    quoteId: str | None
    handoverStatus: str | None
    disputeWindowEndsAt: datetime | None
    spoilageDeadline: datetime | None
    paymentStatus: str | None
    isDemo: bool


@router.get("/shipments", response_model=list[OpsShipment])
async def shipments(user: User = Depends(fpo_user), state: Literal["open", "all"] = "open",
                    caseId: PydanticObjectId | None = None, limit: int = Query(200, ge=1, le=500)):
    cases = await RescueCase.find(_scope(user) | ({"_id": caseId} if caseId else {})).to_list()
    by_case = {c.id: c for c in cases}
    flt: dict = {"caseId": {"$in": list(by_case)}}
    if state == "open":
        flt["status"] = {"$in": OPEN}
    rows = await Shipment.find(flt).sort("confirmBy").limit(limit).to_list()
    buyers = {b.id: b for b in await Buyer.find({"_id": {"$in": list({s.buyerId for s in rows})}}).to_list()}
    buyer_users = {u.id: u for u in await User.find({"_id": {"$in": [b.userId for b in buyers.values() if b.userId]}}).to_list()}
    farmers = {f.id: f for f in await Farmer.find({"_id": {"$in": list({c.farmerId for c in cases})}}).to_list()}
    farmer_users = {u.id: u for u in await User.find({"_id": {"$in": [f.userId for f in farmers.values() if f.userId]}}).to_list()}
    pays = {p.shipmentId: p for p in await Payment.find({"shipmentId": {"$in": [s.id for s in rows]}}).to_list()}
    out = []
    for s in rows:
        c, b = by_case[s.caseId], buyers.get(s.buyerId)
        f = farmers.get(c.farmerId)
        bu = buyer_users.get(b.userId) if b and b.userId else None
        fu = farmer_users.get(f.userId) if f and f.userId else None
        h = s.handover or {}
        if state == "open" and _stage(s) == "done":
            continue
        out.append(OpsShipment(
            id=str(s.id), caseId=str(c.id), caseNo=c.caseNo, crop=c.crop, farmerName=fu.name if fu else None,
            village=f.village if f else None, buyerId=str(s.buyerId), buyerName=b.businessName if b else None,
            buyerPhone=bu.phone if bu else None, status=s.status, stage=_stage(s), kg=s.kg, plannedKg=planned_kg(s),
            pickupWeighed=s.pickupWeighed, receivedKg=h.get("buyerReceivedKg"),
            plannedTransportPaise=planned_transport_paise(s), confirmBy=s.confirmBy, buyerConfirmed=s.buyerConfirmed,
            buyerConfirmedVia=s.buyerConfirmedVia, vehicleNo=s.vehicleNo, driverPhone=s.driverPhone,
            quoteId=str(s.quoteId) if s.quoteId else None, handoverStatus=h.get("status"),
            disputeWindowEndsAt=h.get("windowEndsAt"), spoilageDeadline=c.spoilageDeadline,
            paymentStatus=pays[s.id].status if s.id in pays else None, isDemo=s.isDemo))
    return out


class OpsPayment(BaseModel):
    id: str
    shipmentId: str
    caseId: str
    caseNo: str | None
    buyerName: str | None
    farmerName: str | None
    amountPaise: int
    receivedPaise: int
    status: str
    method: str | None
    reference: str | None
    dueAt: datetime | None
    overdue: bool
    isDemo: bool


@router.get("/payments", response_model=list[OpsPayment])
async def payments(user: User = Depends(fpo_user), status_: Literal["open", "all"] = Query("open", alias="status")):
    flt = _scope(user)
    if status_ == "open":
        flt["status"] = {"$in": ["pending", "claimed", "disputed"]}
    rows = await Payment.find(flt).sort("dueAt").to_list()
    cases = {c.id: c for c in await RescueCase.find({"_id": {"$in": list({p.caseId for p in rows if p.caseId})}}).to_list()}
    buyers = {b.id: b for b in await Buyer.find({"_id": {"$in": list({p.buyerId for p in rows})}}).to_list()}
    farmers = {f.id: f for f in await Farmer.find({"_id": {"$in": list({p.farmerId for p in rows})}}).to_list()}
    fusers = {u.id: u for u in await User.find({"_id": {"$in": [f.userId for f in farmers.values() if f.userId]}}).to_list()}
    now = utcnow()

    def aware(d):
        from datetime import UTC
        return d.replace(tzinfo=UTC) if d is not None and d.tzinfo is None else d

    out = []
    for p in rows:
        f = farmers.get(p.farmerId)
        fu = fusers.get(f.userId) if f and f.userId else None
        c = cases.get(p.caseId) if p.caseId else None
        out.append(OpsPayment(
            id=str(p.id), shipmentId=str(p.shipmentId), caseId=str(p.caseId) if p.caseId else "",
            caseNo=c.caseNo if c else None, buyerName=buyers[p.buyerId].businessName if p.buyerId in buyers else None,
            farmerName=fu.name if fu else None, amountPaise=p.amountPaise, receivedPaise=p.receivedPaise, status=p.status,
            method=p.method, reference=p.reference, dueAt=p.dueAt,
            overdue=bool(p.dueAt and p.status in ("pending", "claimed") and aware(p.dueAt) < now), isDemo=p.isDemo))
    return out

"""Trust features: QR lot tracking, buyer reliability scores, digital payment receipts.

* Every lot (rescue case) has a QR code. Scanning it opens a public page with the lot's history: crop, kg,
  grade mix, status and dated milestones, but never names, phone numbers, prices or locations. The QR carries
  an HMAC token, so lot numbers cannot be enumerated.
* Signed-in parties (the farmer, the FPO, buyers with a load on the lot) see the full timeline.
* Receipts record a payment the buyer made directly to the farmer and the farmer (or FPO) confirmed. DARE
  never holds or moves money; the receipt says so.
"""
from __future__ import annotations

import hashlib
import hmac
import io
from datetime import datetime
from urllib.parse import quote

import segno
from beanie import PydanticObjectId
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel

from ..config import get_settings
from ..deps import FPO_ROLES, current_buyer, current_user, require_roles
from ..models import AuditLog, Buyer, Dispute, Farmer, Fpo, Payment, RescueCase, RescuePlan, Shipment, User
from ..services.cases import load_case_for
from ..services.reliability import Reliability, buyer_reliability

router = APIRouter(prefix="/api/v1", tags=["trust"])

# Milestones a public scan may show (action → plain label). Anything else stays private.
PUBLIC_MILESTONES = {
    "case.created": "Surplus reported",
    "case.triaged": "Checked by FPO staff",
    "plan.created": "Rescue plan made",
    "plan.accepted": "Plan accepted by farmer",
    "load.confirmed": "Buyer confirmed a load",
    "load.confirmed_by_phone": "Buyer confirmed a load",
    "shipment.booked": "Truck booked",
    "shipment.picked_up": "Weighed and picked up",
    "shipment.delivered": "Delivered to buyer",
    "shipment.acknowledged": "Delivery acknowledged",
    "dispute.opened": "Dispute opened",
    "dispute.decided": "Dispute decided",
    "payment.confirmed_received": "Payment received",
    "payment.confirmed_by_fpo": "Payment received",
}


def lot_token(case_no: str) -> str:
    return hmac.new(get_settings().jwt_secret.encode(), f"lot:{case_no}".encode(), hashlib.sha256).hexdigest()[:20]


def lot_url(case_no: str) -> str:
    return f"{get_settings().public_web_url.rstrip('/')}/#/lot/{quote(case_no)}?t={lot_token(case_no)}"


class TimelineEvent(BaseModel):
    at: datetime
    action: str
    label: str
    entity: str


async def _timeline(case: RescueCase, shipment_ids: list[PydanticObjectId] | None = None) -> list[TimelineEvent]:
    ships = await Shipment.find(Shipment.caseId == case.id).to_list()
    if shipment_ids is not None:
        ships = [s for s in ships if s.id in shipment_ids]
    plans = await RescuePlan.find(RescuePlan.caseId == case.id).to_list()
    pays = await Payment.find({"shipmentId": {"$in": [s.id for s in ships]}}).to_list()
    disputes = await Dispute.find({"shipmentId": {"$in": [s.id for s in ships]}}).to_list()
    ids = {
        "rescue_cases": [str(case.id)], "rescue_plans": [str(p.id) for p in plans],
        "shipments": [str(s.id) for s in ships], "payments": [str(p.id) for p in pays],
        "disputes": [str(d.id) for d in disputes],
    }
    flt = {"$or": [{"entity": e, "entityId": {"$in": v}} for e, v in ids.items() if v]}
    logs = await AuditLog.find(flt).sort(+AuditLog.at).to_list()
    return [TimelineEvent(at=lg.at, action=lg.action, label=PUBLIC_MILESTONES.get(lg.action, lg.action.replace(".", " ")
                                                                                     .replace("_", " ")),
                          entity=lg.entity) for lg in logs]


class LotHistory(BaseModel):
    caseId: str
    caseNo: str
    crop: str
    qtyKg: float
    qtyWeighedKg: int | None
    grade: dict[str, float] | None
    status: str
    reportedAt: datetime
    fpoName: str | None
    qrUrl: str
    timeline: list[TimelineEvent]


async def _history(case: RescueCase, timeline: list[TimelineEvent]) -> LotHistory:
    fpo = await Fpo.get(case.fpoId) if case.fpoId else None
    grade = {g: getattr(case.aiGrade, g) for g in "ABC"} if case.aiGrade else None
    return LotHistory(caseId=str(case.id), caseNo=case.caseNo, crop=case.crop, qtyKg=case.qtyKg,
                      qtyWeighedKg=case.qtyWeighedKg, grade=grade, status=case.status, reportedAt=case.createdAt,
                      fpoName=fpo.name if fpo else None, qrUrl=lot_url(case.caseNo), timeline=timeline)


async def _case_for_viewer(user: User, case_id: PydanticObjectId) -> tuple[RescueCase, list[PydanticObjectId] | None]:
    """Farmer/FPO/super admin: the whole lot. Buyer: only lots it has a load on, and only its own loads."""
    if user.role == "buyer":
        buyer = await Buyer.find_one(Buyer.userId == user.id)
        case = await RescueCase.get(case_id)
        mine = [s.id for s in await Shipment.find({"caseId": case_id, "buyerId": buyer.id}).to_list()] if buyer and case else []
        if not mine:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Lot not found")
        return case, mine
    return await load_case_for(user, case_id), None


@router.get("/lots/{case_id}/history", response_model=LotHistory)
async def lot_history(case_id: PydanticObjectId, user: User = Depends(current_user)):
    case, only = await _case_for_viewer(user, case_id)
    return await _history(case, await _timeline(case, only))


class ShareLink(BaseModel):
    url: str


@router.get("/lots/{case_id}/share-link", response_model=ShareLink)
async def lot_share_link(case_id: PydanticObjectId, user: User = Depends(current_user)):
    """The lot's public page link (same as its QR code), for sharing on WhatsApp. No people, prices or places."""
    case, _ = await _case_for_viewer(user, case_id)
    return ShareLink(url=lot_url(case.caseNo))


@router.get("/lots/{case_id}/qr.svg", include_in_schema=False)
async def lot_qr(case_id: PydanticObjectId, user: User = Depends(current_user)):
    case, _ = await _case_for_viewer(user, case_id)
    buf = io.BytesIO()
    segno.make(lot_url(case.caseNo), error="m").save(buf, kind="svg", scale=6, border=2, title=case.caseNo)
    return Response(buf.getvalue(), media_type="image/svg+xml", headers={"Cache-Control": "private, max-age=3600"})


class PublicLot(BaseModel):
    caseNo: str
    crop: str
    qtyKg: float
    qtyWeighedKg: int | None
    grade: dict[str, float] | None
    status: str
    reportedAt: datetime
    fpoName: str | None
    milestones: list[TimelineEvent]


@router.get("/public/lots/{case_no}", response_model=PublicLot, tags=["public"])
async def public_lot(case_no: str, t: str = Query(..., min_length=8, max_length=64)):
    """What anyone holding the lot's QR code may see. No people, prices or places."""
    if not hmac.compare_digest(lot_token(case_no), t):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Lot not found")
    case = await RescueCase.find_one(RescueCase.caseNo == case_no)
    if case is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Lot not found")
    full = await _history(case, await _timeline(case))
    seen: set[tuple[str, str]] = set()
    milestones = []
    for ev in full.timeline:
        if ev.action in PUBLIC_MILESTONES and (ev.label, ev.at.date().isoformat()) not in seen:
            seen.add((ev.label, ev.at.date().isoformat()))
            milestones.append(ev)
    return PublicLot(caseNo=case.caseNo, crop=case.crop, qtyKg=case.qtyKg, qtyWeighedKg=case.qtyWeighedKg,
                     grade=full.grade, status=case.status, reportedAt=case.createdAt, fpoName=full.fpoName,
                     milestones=milestones)


# ── buyer reliability ─────────────────────────────────────────────────────
@router.get("/buyer/reliability", response_model=Reliability)
async def my_reliability(bu=Depends(current_buyer)):
    return await buyer_reliability(bu[1].id)


@router.get("/fpo/buyers/{buyer_id}/reliability", response_model=Reliability, tags=["fpo"])
async def buyer_reliability_for_fpo(buyer_id: PydanticObjectId, _: User = Depends(require_roles(*FPO_ROLES))):
    if await Buyer.get(buyer_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Buyer not found")
    return await buyer_reliability(buyer_id)


# ── receipts ──────────────────────────────────────────────────────────────
class Receipt(BaseModel):
    receiptNo: str
    paymentId: str
    caseNo: str | None
    crop: str | None
    farmerName: str | None
    buyerName: str | None
    fpoName: str | None
    kg: float | None
    amountPaise: int
    receivedPaise: int
    method: str | None
    reference: str | None
    dueAt: datetime | None
    paidAt: datetime | None
    confirmedByRole: str | None
    ledgerJournalId: str | None
    issuedAt: datetime
    note: str = ("Record of a payment made directly by the buyer to the farmer and confirmed by the farmer or the "
                 "FPO. DARE does not hold or transfer money.")


@router.get("/payments/{payment_id}/receipt", response_model=Receipt)
async def receipt(payment_id: PydanticObjectId, user: User = Depends(current_user)):
    p = await Payment.get(payment_id)
    if p is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Payment not found")
    allowed = user.role == "super_admin" or (user.role in ("fpo_admin", "fpo_staff") and user.fpoId and p.fpoId == user.fpoId)
    if user.role == "farmer":
        f = await Farmer.find_one(Farmer.userId == user.id)
        allowed = bool(f and f.id == p.farmerId)
    elif user.role == "buyer":
        b = await Buyer.find_one(Buyer.userId == user.id)
        allowed = bool(b and b.id == p.buyerId)
    if not allowed:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Payment not found")
    if p.status != "paid":
        raise HTTPException(status.HTTP_409_CONFLICT, "A receipt is issued once the payment is confirmed received")
    case = await RescueCase.get(p.caseId) if p.caseId else None
    ship = await Shipment.get(p.shipmentId)
    farmer = await Farmer.get(p.farmerId)
    farmer_user = await User.get(farmer.userId) if farmer else None
    buyer = await Buyer.get(p.buyerId)
    fpo = await Fpo.get(p.fpoId) if p.fpoId else None
    kg = sum((ship.handover or {}).get("buyerReceivedKg", {}).values()) if ship and ship.handover else (ship.kg if ship else None)
    return Receipt(
        receiptNo=f"RCPT-{case.caseNo if case else 'X'}-{str(p.id)[-6:].upper()}", paymentId=str(p.id),
        caseNo=case.caseNo if case else None, crop=case.crop if case else None,
        farmerName=getattr(farmer_user, "name", None), buyerName=buyer.businessName if buyer else None,
        fpoName=fpo.name if fpo else None, kg=kg, amountPaise=p.amountPaise, receivedPaise=p.receivedPaise,
        method=p.method, reference=p.reference, dueAt=p.dueAt, paidAt=p.paidAt, confirmedByRole=p.confirmedByRole,
        ledgerJournalId=str(p.receiptJournalId) if p.receiptJournalId else None, issuedAt=p.paidAt or p.updatedAt)

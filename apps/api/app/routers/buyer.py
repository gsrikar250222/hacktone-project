"""Buyer: daily capacity offers, surplus near me, incoming loads, delivery and payments."""
from __future__ import annotations

from datetime import timedelta
from typing import Literal

from beanie import PydanticObjectId
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field, model_validator

from ..config import get_settings
from ..deps import FPO_ROLES, client_ip, current_buyer, require_roles
from ..models import (
    Buyer,
    BuyerOffer,
    Farmer,
    GeoPoint,
    GradePrices,
    OrgBuyerLink,
    Payment,
    RescueCase,
    RescuePlan,
    Shipment,
    TrackPoint,
    User,
    utcnow,
)
from ..schemas import OfferOut, ShipmentOut
from ..services import plans as plan_svc
from ..services.audit import audit
from ..services.events import on_buyer_cancel, on_offer, on_plan, on_shipment

router = APIRouter(prefix="/api/v1", tags=["buyer"])
OPEN_CASE = ["searching", "plan_ready", "no_feasible_plan"]


# ── offers ────────────────────────────────────────────────────────────────
class OfferIn(BaseModel):
    crop: str = Field(min_length=2, max_length=40)
    pricesPerKg: GradePrices
    capacityKg: float = Field(gt=0, le=500_000)
    validHours: float = Field(default=24, gt=0, le=24 * 14)

    @model_validator(mode="after")
    def _one_price(self):
        if all(v is None for v in self.pricesPerKg.model_dump().values()):
            raise ValueError("Give a price for at least one grade")
        return self


class OfferPatch(BaseModel):
    pricesPerKg: GradePrices | None = None
    capacityKg: float | None = Field(default=None, gt=0, le=500_000)
    status: Literal["open", "paused", "closed"] | None = None
    validHours: float | None = Field(default=None, gt=0, le=24 * 14)


async def _replan_for_offer(offer: BuyerOffer, buyer: Buyer) -> int:
    """A new/raised offer may rescue open cases nearby: publish a new version only if it pays the farmer more."""
    if buyer.status != "active" or offer.status != "open":
        return 0
    # Only lots of FPOs that verified this buyer can use the offer (tenant isolation).
    fpo_ids = [lk.fpoId for lk in await OrgBuyerLink.find(OrgBuyerLink.buyerId == buyer.id,
                                                           OrgBuyerLink.status == "verified").to_list()]
    if not fpo_ids:
        return 0
    near = {"$geoWithin": {"$centerSphere": [buyer.location.coordinates, 400 / 6378.1]}}
    cases = await RescueCase.find({"crop": offer.crop, "status": {"$in": OPEN_CASE}, "location": near,
                                   "fpoId": {"$in": fpo_ids}, "spoilageDeadline": {"$gt": utcnow()}}).to_list()
    improved = 0
    for case in cases:
        if case.aiGrade is None or case.baselinePricePerKg is None:
            continue
        current = await RescuePlan.get(case.activePlanId) if case.activePlanId else None
        try:
            cand = await plan_svc.compute_plan(case, "new_offer", get_settings().default_solver)
        except plan_svc.PlanError:
            continue  # gates (triage, membership, stale price) apply to automatic re-plans too
        if cand.feasible and (current is None or not current.feasible or cand.net > current.net):
            plan = await plan_svc.save_plan(case, cand)
            await on_plan(case, plan, current)
            improved += 1
    return improved


@router.get("/offers", response_model=list[OfferOut])
async def my_offers(bu=Depends(current_buyer)):
    _, buyer = bu
    return [OfferOut.of(o) for o in await BuyerOffer.find(BuyerOffer.buyerId == buyer.id).sort(-BuyerOffer.createdAt).to_list()]


@router.post("/offers", response_model=OfferOut, status_code=201)
async def create_offer(body: OfferIn, request: Request, bu=Depends(current_buyer)):
    user, buyer = bu
    if buyer.acceptedCrops and body.crop not in buyer.acceptedCrops:
        raise HTTPException(422, f"{body.crop} is not in your accepted crops")
    now = utcnow()
    offer = await BuyerOffer(buyerId=buyer.id, crop=body.crop, pricesPerKg=body.pricesPerKg, capacityKg=body.capacityKg,
                             remainingKg=body.capacityKg, validFrom=now, validUntil=now + timedelta(hours=body.validHours)).insert()
    await audit(user.id, "offer.created", "buyer_offers", offer.id, after=offer, ip=client_ip(request))
    await on_offer(offer, buyer)
    await _replan_for_offer(offer, buyer)
    return OfferOut.of(offer)


@router.patch("/offers/{offer_id}", response_model=OfferOut)
async def update_offer(offer_id: PydanticObjectId, body: OfferPatch, request: Request, bu=Depends(current_buyer)):
    user, buyer = bu
    offer = await BuyerOffer.find_one(BuyerOffer.id == offer_id, BuyerOffer.buyerId == buyer.id)
    if offer is None:
        raise HTTPException(404, "Offer not found")
    before = offer.model_dump(mode="json")
    if body.pricesPerKg is not None:
        offer.pricesPerKg = body.pricesPerKg
    if body.capacityKg is not None:
        reserved = offer.capacityKg - offer.remainingKg
        if body.capacityKg < reserved:
            raise HTTPException(409, f"{reserved:g} kg is already booked on this offer")
        offer.remainingKg = body.capacityKg - reserved
        offer.capacityKg = body.capacityKg
    if body.status is not None:
        offer.status = body.status
    if body.validHours is not None:
        offer.validUntil = utcnow() + timedelta(hours=body.validHours)
    await offer.save()
    await audit(user.id, "offer.updated", "buyer_offers", offer.id, before, offer, client_ip(request))
    await _replan_for_offer(offer, buyer)
    return OfferOut.of(offer)


@router.delete("/offers/{offer_id}", status_code=204)
async def close_offer(offer_id: PydanticObjectId, request: Request, bu=Depends(current_buyer)):
    user, buyer = bu
    offer = await BuyerOffer.find_one(BuyerOffer.id == offer_id, BuyerOffer.buyerId == buyer.id)
    if offer is None:
        raise HTTPException(404, "Offer not found")
    offer.status = "closed"
    await offer.save()
    await audit(user.id, "offer.closed", "buyer_offers", offer.id, ip=client_ip(request))


# ── surplus near me ───────────────────────────────────────────────────────
class SurplusLot(BaseModel):
    caseId: str
    caseNo: str
    crop: str
    qtyKg: float
    grade: dict | None
    gradeModel: str | None
    photos: list[str]
    hoursLeft: float | None
    distanceKm: float
    village: str | None
    district: str | None
    status: str
    lat: float
    lng: float


@router.get("/surplus", response_model=list[SurplusLot])
async def surplus(near: str | None = Query(None, pattern=r"^-?\d+(\.\d+)?,-?\d+(\.\d+)?$"),
                  radiusKm: float = Query(300, gt=0, le=1000), crop: str | None = None, bu=Depends(current_buyer)):
    """Stuck lots near the buyer. Farmer identity and phone are never shown, only village and district."""
    _, buyer = bu
    lng, lat = buyer.location.coordinates
    if near:
        lat, lng = (float(x) for x in near.split(","))
    match: dict = {"status": {"$in": OPEN_CASE}, "spoilageDeadline": {"$gt": utcnow()}}
    crops = [crop] if crop else buyer.acceptedCrops
    if crops:
        match["crop"] = {"$in": crops}
    pipeline = [
        {"$geoNear": {"near": {"type": "Point", "coordinates": [lng, lat]}, "distanceField": "dist",
                      "maxDistance": radiusKm * 1000, "query": match, "spherical": True}},
        {"$limit": 100},
    ]
    rows = await RescueCase.get_pymongo_collection().aggregate(pipeline)
    out = []
    async for r in rows:
        farmer = await Farmer.get(r["farmerId"])
        g = r.get("aiGrade")
        hours = (r["spoilageDeadline"] - utcnow()).total_seconds() / 3600 if r.get("spoilageDeadline") else None
        out.append(SurplusLot(
            caseId=str(r["_id"]), caseNo=r["caseNo"], crop=r["crop"], qtyKg=r["qtyKg"],
            grade={k: g[k] for k in ("A", "B", "C")} if g else None, gradeModel=g.get("model") if g else None,
            photos=r.get("photos", []), hoursLeft=round(hours, 1) if hours is not None else None,
            distanceKm=round(r["dist"] / 1000, 1), village=farmer.village if farmer else None,
            district=farmer.district if farmer else None, status=r["status"],
            lat=r["location"]["coordinates"][1], lng=r["location"]["coordinates"][0]))
    return out


class LotOfferIn(BaseModel):
    pricesPerKg: GradePrices
    capacityKg: float = Field(gt=0, le=500_000)
    validHours: float = Field(default=12, gt=0, le=72)


class LotOfferOut(BaseModel):
    offer: OfferOut
    planUpdated: bool


@router.post("/surplus/{case_id}/offer", response_model=LotOfferOut, status_code=201)
async def offer_for_lot(case_id: PydanticObjectId, body: LotOfferIn, request: Request, bu=Depends(current_buyer)):
    """Make an offer on a specific stuck lot. It becomes a normal offer, and DARE re-plans that lot."""
    user, buyer = bu
    case = await RescueCase.get(case_id)
    if case is None or case.status not in OPEN_CASE:
        raise HTTPException(404, "Lot not available")
    link = await OrgBuyerLink.find_one(OrgBuyerLink.fpoId == case.fpoId, OrgBuyerLink.buyerId == buyer.id,
                                       OrgBuyerLink.status == "verified") if case.fpoId else None
    if link is None:
        raise HTTPException(403, "Your business must be verified by this lot's FPO before making offers")
    now = utcnow()
    offer = await BuyerOffer(buyerId=buyer.id, crop=case.crop, pricesPerKg=body.pricesPerKg, capacityKg=body.capacityKg,
                             remainingKg=body.capacityKg, validFrom=now, validUntil=now + timedelta(hours=body.validHours)).insert()
    await audit(user.id, "offer.created_for_lot", "buyer_offers", offer.id, after={**offer.model_dump(mode="json"),
                                                                                  "caseId": str(case.id)}, ip=client_ip(request))
    await on_offer(offer, buyer)
    n = await _replan_for_offer(offer, buyer)
    return LotOfferOut(offer=OfferOut.of(offer), planUpdated=n > 0)


# ── loads (shipments assigned to me) ──────────────────────────────────────
class LoadOut(ShipmentOut):
    crop: str | None = None
    aiGrade: dict | None = None
    photos: list[str] = []
    village: str | None = None
    spoilageDeadline: str | None = None


async def _load_out(s: Shipment, buyer_name: str | None = None) -> LoadOut:
    case = await RescueCase.get(s.caseId)
    farmer = await Farmer.get(case.farmerId) if case else None
    return LoadOut.of(s, buyerName=buyer_name, caseNo=case.caseNo if case else None, crop=case.crop if case else None,
                      aiGrade=case.aiGrade.model_dump() if case and case.aiGrade else None,
                      photos=case.photos if case else [], village=farmer.village if farmer else None,
                      spoilageDeadline=case.spoilageDeadline.isoformat() if case and case.spoilageDeadline else None)


@router.get("/loads", response_model=list[LoadOut])
async def loads(bu=Depends(current_buyer), status_: str | None = Query(None, alias="status")):
    _, buyer = bu
    flt: dict = {"buyerId": buyer.id}
    if status_:
        flt["status"] = status_
    rows = await Shipment.find(flt).sort(-Shipment.createdAt).limit(100).to_list()
    return [await _load_out(s, buyer.businessName) for s in rows]


async def _my_shipment(shipment_id: PydanticObjectId, buyer: Buyer) -> Shipment:
    s = await Shipment.find_one(Shipment.id == shipment_id, Shipment.buyerId == buyer.id)
    if s is None:
        raise HTTPException(404, "Load not found")
    return s


@router.post("/loads/{shipment_id}/confirm", response_model=LoadOut)
async def confirm_load(shipment_id: PydanticObjectId, request: Request, bu=Depends(current_buyer)):
    user, buyer = bu
    s = await _my_shipment(shipment_id, buyer)
    if s.status not in ("assigned", "picked_up"):
        raise HTTPException(409, f"Load is {s.status}")
    if not s.buyerConfirmed:
        s.buyerConfirmed = True
        await s.save()
        await audit(user.id, "load.confirmed", "shipments", s.id, ip=client_ip(request))
        await on_shipment(await RescueCase.get(s.caseId), s)
    return await _load_out(s, buyer.businessName)


class CancelIn(BaseModel):
    reason: str = Field(min_length=3, max_length=200)


class CancelOut(BaseModel):
    load: LoadOut
    newPlanVersion: int
    newPlanNet: float
    feasible: bool


@router.post("/loads/{shipment_id}/cancel", response_model=CancelOut)
async def cancel_load(shipment_id: PydanticObjectId, body: CancelIn, request: Request, bu=Depends(current_buyer)):
    """Buyer cancels → capacity released → DARE re-plans → farmer gets the new version in realtime."""
    user, buyer = bu
    s = await _my_shipment(shipment_id, buyer)
    case = await RescueCase.get(s.caseId)
    previous = await RescuePlan.get(case.activePlanId) if case.activePlanId else None
    plan, changed = await plan_svc.buyer_cancel(s, body.reason, solver=get_settings().default_solver)
    if not changed:  # a retry of a cancel that already happened: same answer, no second release or re-plan
        return CancelOut(load=await _load_out(await Shipment.get(s.id), buyer.businessName), newPlanVersion=plan.version,
                         newPlanNet=plan.net, feasible=plan.feasible)
    await audit(user.id, "load.cancelled_by_buyer", "shipments", s.id, after={"reason": body.reason,
                                                                             "newPlanVersion": plan.version}, ip=client_ip(request))
    case = await RescueCase.get(s.caseId)
    await on_buyer_cancel(case, s, buyer, body.reason)
    await on_plan(case, plan, previous)
    return CancelOut(load=await _load_out(s, buyer.businessName), newPlanVersion=plan.version, newPlanNet=plan.net,
                     feasible=plan.feasible)


class DeliverIn(BaseModel):
    receivedKg: float = Field(ge=0)
    gradeOk: bool = True
    note: str | None = Field(default=None, max_length=500)
    photos: list[str] = Field(default_factory=list, max_length=10)


@router.post("/shipments/{shipment_id}/deliver", response_model=LoadOut)
async def deliver(shipment_id: PydanticObjectId, body: DeliverIn, request: Request, bu=Depends(current_buyer)):
    """Buyer receives the load and checks quality; partial rejection pays only for kg accepted.

    One transaction: shipment status (conditional), the payment due (unique per shipment) and the case
    status. Two concurrent deliver calls cannot create two payments."""
    user, buyer = bu
    s = await _my_shipment(shipment_id, buyer)
    if body.receivedKg > s.kg:
        raise HTTPException(422, f"Received more than the {s.kg:g} kg shipped")
    from ..models import DeliveryProof
    from ..services.tx import TxAbort, run_in_transaction

    async def tx(session):
        cur = await Shipment.get(s.id, session=session)
        proof = DeliveryProof(photos=body.photos, receivedKg=body.receivedKg, gradeOk=body.gradeOk, note=body.note)
        new_status = "delivered" if body.receivedKg > 0 else "rejected_at_delivery"
        res = await Shipment.get_pymongo_collection().update_one(
            {"_id": s.id, "status": {"$in": ["assigned", "picked_up"]}},
            {"$set": {"status": new_status, "deliveryProof": proof.model_dump(), "updatedAt": utcnow()}},
            session=session)
        if res.modified_count == 0:
            raise TxAbort(HTTPException(409, f"Load is {cur.status}"))
        case = await RescueCase.get(s.caseId, session=session)
        from ..services.settlement import settle_shipment, split_received
        accepted = split_received(s.items, int(round(body.receivedKg)))
        pay = await settle_shipment(s, accepted, actor=user.id, actor_role="buyer", session=session)
        amount = pay.amount if pay else 0
        others = await Shipment.find(Shipment.planId == s.planId, {"status": {"$in": ["assigned", "picked_up"]}},
                                     session=session).count()
        if others == 0:
            await RescueCase.get_pymongo_collection().update_one(
                {"_id": case.id}, {"$set": {"status": "rescued", "updatedAt": utcnow()}}, session=session)
        return amount

    amount = await run_in_transaction(tx)
    s = await Shipment.get(s.id)
    case = await RescueCase.get(s.caseId)
    await audit(user.id, "shipment.delivered", "shipments", s.id, after={"receivedKg": body.receivedKg, "gradeOk": body.gradeOk,
                                                                         "paymentDue": amount}, ip=client_ip(request))
    await on_shipment(case, s)
    return await _load_out(s, buyer.businessName)


class PaymentRow(BaseModel):
    id: str
    shipmentId: str
    caseNo: str | None
    amount: float
    status: str
    method: str | None
    reference: str | None
    paidAt: str | None
    createdAt: str


@router.get("/payments", response_model=list[PaymentRow])
async def payments(bu=Depends(current_buyer)):
    _, buyer = bu
    rows = await Payment.find(Payment.buyerId == buyer.id).sort(-Payment.createdAt).to_list()
    out = []
    for p in rows:
        s = await Shipment.get(p.shipmentId)
        c = await RescueCase.get(s.caseId) if s else None
        out.append(PaymentRow(id=str(p.id), shipmentId=str(p.shipmentId), caseNo=c.caseNo if c else None, amount=p.amount,
                              status=p.status, method=p.method, reference=p.reference,
                              paidAt=p.paidAt.isoformat() if p.paidAt else None, createdAt=p.createdAt.isoformat()))
    return out


class PaymentMark(BaseModel):
    method: Literal["upi", "bank_transfer", "cash", "other"]
    reference: str = Field(min_length=3, max_length=80)


@router.post("/payments/{payment_id}/paid", response_model=PaymentRow)
async def mark_paid(payment_id: PydanticObjectId, body: PaymentMark, request: Request, bu=Depends(current_buyer)):
    """The buyer says it paid. This is only a claim: the payment counts as paid when the farmer (or FPO staff
    with evidence) confirms the money arrived. One UPI/bank reference can settle one payment only."""
    from pymongo.errors import DuplicateKeyError
    user, buyer = bu
    p = await Payment.find_one(Payment.id == payment_id, Payment.buyerId == buyer.id)
    if p is None:
        raise HTTPException(404, "Payment not found")
    if p.status == "pending":
        try:
            res = await Payment.get_pymongo_collection().update_one(
                {"_id": p.id, "status": "pending"},
                {"$set": {"status": "claimed", "method": body.method, "reference": body.reference.strip(),
                          "claimedAt": utcnow(), "updatedAt": utcnow()}})
        except DuplicateKeyError:
            raise HTTPException(409, "This payment reference was already used for another payment") from None
        if res.modified_count:
            await audit(user.id, "payment.claimed_by_buyer", "payments", p.id,
                        after={"method": body.method, "reference": body.reference}, ip=client_ip(request))
            from ..services.notify import notify
            farmer = await Farmer.get(p.farmerId)
            await notify(farmer.userId if farmer else None, "payment.claimed", "Buyer says it paid",
                         f"₹{p.amount:,.0f} via {body.method.upper()} (ref {body.reference}). Confirm when it reaches you.",
                         {"paymentId": str(p.id)})
        p = await Payment.get(p.id)
    elif p.status == "claimed" and p.reference != body.reference.strip():
        raise HTTPException(409, "A different payment reference was already recorded")
    s = await Shipment.get(p.shipmentId)
    c = await RescueCase.get(s.caseId) if s else None
    return PaymentRow(id=str(p.id), shipmentId=str(p.shipmentId), caseNo=c.caseNo if c else None, amount=p.amount,
                      status=p.status, method=p.method, reference=p.reference,
                      paidAt=p.paidAt.isoformat() if p.paidAt else None, createdAt=p.createdAt.isoformat())


# ── FPO / transport: pickup + tracking ─────────────────────────────────────
class ShipmentStatusIn(BaseModel):
    status: Literal["picked_up"]
    vehicleNo: str | None = Field(default=None, max_length=20)
    driverPhone: str | None = Field(default=None, pattern=r"^\+[1-9]\d{6,14}$")
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)


@router.post("/shipments/{shipment_id}/status", response_model=ShipmentOut, tags=["fpo"])
async def shipment_status(shipment_id: PydanticObjectId, body: ShipmentStatusIn, request: Request,
                          user: User = Depends(require_roles(*FPO_ROLES))):
    s = await Shipment.get(shipment_id)
    case = await RescueCase.get(s.caseId) if s else None
    if s is None or (user.role != "super_admin" and case.fpoId != user.fpoId):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Shipment not found")
    if s.status != "assigned":
        raise HTTPException(409, f"Shipment is {s.status}")
    s.status = "picked_up"
    s.vehicleNo, s.driverPhone = body.vehicleNo or s.vehicleNo, body.driverPhone or s.driverPhone
    if body.lat is not None and body.lng is not None:
        s.tracking.append(TrackPoint(at=utcnow(), location=GeoPoint.of(body.lat, body.lng)))
    await s.save()
    case.status = "in_transit"
    await case.save()
    await audit(user.id, "shipment.picked_up", "shipments", s.id, ip=client_ip(request))
    await on_shipment(case, s)
    return ShipmentOut.of(s, caseNo=case.caseNo)

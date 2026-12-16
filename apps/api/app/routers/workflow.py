"""Pilot workflow endpoints: FPO triage, buyer confirmation by phone, truck booking, handover
acknowledgement, delivery disputes, transport quotes and the job runner."""
from __future__ import annotations

from datetime import timedelta
from typing import Literal

from beanie import PydanticObjectId
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, model_validator

from ..deps import client_ip, current_user, require_roles
from ..models import Dispute, Farmer, OrgBuyerLink, RescueCase, Shipment, TransportQuote, User, Verification, utcnow
from ..schemas import CaseOut, ShipmentOut
from ..services import workflow
from ..services.audit import audit
from ..services.cases import case_out, load_case_for
from ..services.events import on_shipment

router = APIRouter(prefix="/api/v1", tags=["workflow"])
fpo_user = require_roles("fpo_admin", "fpo_staff", "super_admin")
fpo_admin = require_roles("fpo_admin", "super_admin")


class GradeSplitIn(BaseModel):
    A: float = Field(ge=0, le=100)
    B: float = Field(ge=0, le=100)
    C: float = Field(ge=0, le=100)

    @model_validator(mode="after")
    def _sum(self):
        if abs(self.A + self.B + self.C - 100) > 0.5:
            raise ValueError("A + B + C must add up to 100")
        return self


async def _fpo_shipment(shipment_id: PydanticObjectId, user: User) -> tuple[Shipment, RescueCase]:
    s = await Shipment.get(shipment_id)
    case = await RescueCase.get(s.caseId) if s else None
    if s is None or (user.role != "super_admin" and (not user.fpoId or case.fpoId != user.fpoId)):
        raise HTTPException(404, "Shipment not found")
    return s, case


async def _party_shipment(shipment_id: PydanticObjectId, user: User) -> tuple[Shipment, RescueCase, str]:
    """The farmer who owns the lot, or FPO staff of the lot's FPO (acting for the farmer)."""
    s = await Shipment.get(shipment_id)
    if s is None:
        raise HTTPException(404, "Shipment not found")
    case = await load_case_for(user, s.caseId)  # 404 for anyone else, buyers included
    role = "farmer" if user.role == "farmer" else user.role
    return s, case, role


# ── Triage ────────────────────────────────────────────────────────────────
CORRECTABLE = ("crop", "qtyKg", "variety", "harvestDate", "readyFrom", "packaging", "expectedPricePerKg",
               "minPricePerKg", "notes", "location", "photos", "grade")


class TriageIn(BaseModel):
    weighedKg: int | None = Field(default=None, gt=0, le=200_000)
    grade: GradeSplitIn | None = None
    hoursLeft: float | None = Field(default=None, gt=0, le=24 * 30)
    note: str | None = Field(default=None, max_length=300)
    # approve = verified (quantity/grade/deadline as entered); the other two need a reason the farmer will read.
    decision: Literal["approve", "request_correction", "reject"] = "approve"
    reason: str | None = Field(default=None, max_length=300)
    fields: list[Literal[CORRECTABLE]] = Field(default_factory=list, max_length=len(CORRECTABLE))  # type: ignore[valid-type]

    @model_validator(mode="after")
    def _reason(self):
        if self.decision != "approve" and not (self.reason and len(self.reason.strip()) >= 5):
            raise ValueError("Tell the farmer what is wrong (at least 5 characters)")
        if self.decision == "request_correction" and not self.fields:
            raise ValueError("Pick which details the farmer must correct")
        return self


@router.post("/fpo/cases/{case_id}/triage", response_model=CaseOut, tags=["fpo"])
async def triage(case_id: PydanticObjectId, body: TriageIn, request: Request, user: User = Depends(fpo_user)):
    """FPO staff confirm quantity (weighed if possible), grade and spoilage deadline before any plan."""
    case = await load_case_for(user, case_id)
    if body.decision == "approve":
        case = await workflow.triage(case, user.id, weighed_kg=body.weighedKg,
                                     grade=body.grade.model_dump() if body.grade else None, hours_left=body.hoursLeft,
                                     note=body.note)
        case.verification = Verification(status="approved", by=user.id, at=utcnow())
        await case.save()
        await audit(user.id, "case.triaged", "rescue_cases", case.id, after=body.model_dump(), ip=client_ip(request))
        return await case_out(case)
    if case.status not in ("draft", "searching", "plan_ready", "no_feasible_plan"):
        raise HTTPException(409, f"The lot is {case.status}; it can no longer be sent back or rejected")
    before = case.verification.model_dump() if case.verification else None
    case.verification = Verification(status="correction_requested" if body.decision == "request_correction" else "rejected",
                                     reason=body.reason.strip(), fields=list(body.fields), by=user.id, at=utcnow())
    if body.decision == "reject":
        case.status = "cancelled"
    case.needsFpoAttention = None
    await case.save()
    farmer = await Farmer.get(case.farmerId)
    if farmer:
        from ..models import Notification
        fix = body.decision == "request_correction"
        await Notification(userId=farmer.userId, type="case.correction_requested" if fix else "case.rejected",
                           channel="in_app",
                           title=f"{case.caseNo}: {'please correct your listing' if fix else 'listing not accepted'}",
                           body=body.reason.strip() + (f" (check: {', '.join(body.fields)})" if fix else ""),
                           data={"caseId": str(case.id)}).insert()
    await audit(user.id, f"case.{body.decision}", "rescue_cases", case.id, {"verification": before},
                {"verification": case.verification.model_dump(mode="json")}, client_ip(request))
    return await case_out(case)


class CorrectionIn(BaseModel):
    crop: str | None = Field(default=None, min_length=2, max_length=40)
    qtyKg: float | None = Field(default=None, gt=0, le=200_000)
    variety: str | None = Field(default=None, max_length=60)
    harvestDate: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    readyFrom: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    packaging: Literal["crates", "bags", "loose", "other"] | None = None
    expectedPricePerKg: float | None = Field(default=None, gt=0, le=1000)
    minPricePerKg: float | None = Field(default=None, gt=0, le=1000)
    notes: str | None = Field(default=None, max_length=500)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    grade: GradeSplitIn | None = None
    photoTokens: list[str] = Field(default_factory=list, max_length=6)
    confirmed: bool = False


@router.patch("/cases/{case_id}", response_model=CaseOut)
async def correct_case(case_id: PydanticObjectId, body: CorrectionIn, request: Request, user: User = Depends(current_user)):
    """The farmer fixes what the FPO asked for, reviews and confirms again; the listing goes back to the FPO."""
    if user.role != "farmer":
        raise HTTPException(403, "Only the farmer can correct their listing")
    case = await load_case_for(user, case_id)
    if not case.verification or case.verification.status != "correction_requested":
        raise HTTPException(409, "The FPO has not asked for corrections on this listing")
    if not body.confirmed:
        raise HTTPException(422, "Review the listing and confirm it before sending")
    sent = body.model_dump(exclude_none=True, exclude={"confirmed", "photoTokens"})
    if body.photoTokens:
        sent["photos"] = True
    if body.lat is not None or body.lng is not None:
        sent["location"] = True
    asked = set(case.verification.fields)
    extra = {k for k in sent if k not in ("lat", "lng")} - asked
    if extra:
        raise HTTPException(422, f"Only the details the FPO asked about can change: {', '.join(sorted(asked))}")
    before = case.model_dump(mode="json", include={"crop", "qtyKg", "variety", "harvestDate", "readyFrom", "packaging",
                                                   "expectedPricePerKg", "minPricePerKg", "notes", "location", "photos"})
    for k in ("crop", "qtyKg", "variety", "harvestDate", "readyFrom", "packaging", "expectedPricePerKg", "minPricePerKg",
              "notes"):
        v = getattr(body, k)
        if v is not None:
            setattr(case, k, v)
    if body.lat is not None and body.lng is not None:
        from ..models import GeoPoint
        case.location = GeoPoint.of(body.lat, body.lng)
    if body.grade is not None:
        from ..services.cases import merge_grade
        case.aiGrade = merge_grade(body.grade.model_dump(), None)
    if body.photoTokens:
        from ..models import CasePhoto
        from .uploads import verify_tokens
        _, photos = verify_tokens(user, None, body.photoTokens)
        if len(case.photos) + len(photos) > 8:
            raise HTTPException(422, "A listing can have at most 8 photos")
        case.photos += [p["key"] for p in photos]
        case.photoMeta += [CasePhoto(key=p["key"], kind=p["x"].get("kind") or "other") for p in photos]
    case.confirmedAt = utcnow()
    case.verification = Verification(status="pending")
    case.triagedAt = None
    case.needsFpoAttention = "Farmer sent corrections"
    await case.save()
    await audit(user.id, "case.corrected", "rescue_cases", case.id, before,
                case.model_dump(mode="json", include=set(before)), client_ip(request))
    return await case_out(case)


# ── Buyer confirmation by phone, truck booking ────────────────────────────
class PhoneConfirmIn(BaseModel):
    note: str = Field(min_length=5, max_length=300, description="who confirmed, when, on which number")


@router.post("/fpo/shipments/{shipment_id}/confirm-buyer", response_model=ShipmentOut, tags=["fpo"])
async def confirm_buyer_by_phone(shipment_id: PydanticObjectId, body: PhoneConfirmIn, request: Request,
                                 user: User = Depends(fpo_user)):
    s, case = await _fpo_shipment(shipment_id, user)
    s = await workflow.buyer_confirm(s, user.id, "fpo_phone")
    await audit(user.id, "load.confirmed_by_phone", "shipments", s.id, after=body.model_dump(), ip=client_ip(request))
    await on_shipment(case, s)
    return ShipmentOut.of(s, caseNo=case.caseNo)


class BookIn(BaseModel):
    vehicleNo: str = Field(min_length=4, max_length=20)
    driverPhone: str = Field(pattern=r"^\+[1-9]\d{6,14}$")
    quoteId: PydanticObjectId | None = None
    tripCostPaise: int | None = Field(default=None, ge=0)


@router.post("/fpo/shipments/{shipment_id}/book", response_model=ShipmentOut, tags=["fpo"])
async def book_truck(shipment_id: PydanticObjectId, body: BookIn, request: Request, user: User = Depends(fpo_user)):
    s, case = await _fpo_shipment(shipment_id, user)
    s = await workflow.book(s, user.id, vehicle_no=body.vehicleNo, driver_phone=body.driverPhone, quote_id=body.quoteId,
                            trip_cost_paise=body.tripCostPaise)
    await audit(user.id, "shipment.booked", "shipments", s.id, after=body.model_dump(mode="json"), ip=client_ip(request))
    return ShipmentOut.of(s, caseNo=case.caseNo)


# ── Two-party handover ────────────────────────────────────────────────────
@router.post("/shipments/{shipment_id}/acknowledge", response_model=ShipmentOut)
async def acknowledge(shipment_id: PydanticObjectId, request: Request, user: User = Depends(current_user)):
    """The farmer (or FPO staff for the farmer) agrees with what the buyer recorded → the sale is settled."""
    if user.role not in ("farmer", "fpo_admin", "fpo_staff", "super_admin"):
        raise HTTPException(403, "Only the farmer or the FPO can acknowledge a delivery")
    s, case, role = await _party_shipment(shipment_id, user)
    s, pay = await workflow.acknowledge(s, user.id, role)
    await audit(user.id, "shipment.acknowledged", "shipments", s.id,
                after={"paymentId": str(pay.id) if pay else None}, ip=client_ip(request))
    await on_shipment(case, s)
    return ShipmentOut.of(s, caseNo=case.caseNo)


class DisputeIn(BaseModel):
    reason: Literal["short_weight", "grade", "not_delivered", "damaged", "other"]
    note: str = Field(min_length=3, max_length=500)
    evidence: list[str] = Field(default_factory=list, max_length=10)


class DisputeOut(BaseModel):
    id: str
    shipmentId: str
    caseId: str
    reason: str
    raisedByRole: str
    status: str
    deadline: str
    buyerReceivedKg: dict | None
    pickupWeighedKg: dict | None
    decision: dict | None

    @classmethod
    def of(cls, d: Dispute) -> DisputeOut:
        dec = None
        if d.decision:
            dec = {k: (str(v) if k == "decidedBy" else v.isoformat() if k == "decidedAt" else v) for k, v in d.decision.items()}
        return cls(id=str(d.id), shipmentId=str(d.shipmentId), caseId=str(d.caseId), reason=d.reason,
                   raisedByRole=d.raisedByRole, status=d.status, deadline=d.deadline.isoformat(),
                   buyerReceivedKg=d.buyerReceivedKg, pickupWeighedKg=d.pickupWeighedKg, decision=dec)


@router.post("/shipments/{shipment_id}/disputes", response_model=DisputeOut, status_code=201)
async def raise_dispute(shipment_id: PydanticObjectId, body: DisputeIn, request: Request,
                        user: User = Depends(current_user)):
    if user.role not in ("farmer", "fpo_admin", "fpo_staff", "super_admin"):
        raise HTTPException(403, "Buyers record shortfalls when they record the delivery")
    s, case, role = await _party_shipment(shipment_id, user)
    d = await workflow.open_dispute(s, user.id, role, reason=body.reason, note=body.note, evidence=body.evidence)
    await audit(user.id, "dispute.opened", "disputes", d.id, after=body.model_dump(), ip=client_ip(request))
    return DisputeOut.of(d)


@router.get("/fpo/disputes", response_model=list[DisputeOut], tags=["fpo"])
async def list_disputes(user: User = Depends(fpo_user), status_: Literal["open", "decided", "withdrawn"] | None = None):
    flt: dict = {} if user.role == "super_admin" else {"fpoId": user.fpoId}
    if status_:
        flt["status"] = status_
    return [DisputeOut.of(d) for d in await Dispute.find(flt).sort("deadline").to_list()]


class DecisionIn(BaseModel):
    acceptedKg: dict[Literal["A", "B", "C"], int]
    note: str = Field(min_length=5, max_length=500)


@router.post("/fpo/disputes/{dispute_id}/decision", response_model=DisputeOut, tags=["fpo"])
async def decide(dispute_id: PydanticObjectId, body: DecisionIn, request: Request, user: User = Depends(fpo_admin)):
    flt: dict = {"_id": dispute_id} | ({} if user.role == "super_admin" else {"fpoId": user.fpoId})
    d = await Dispute.find_one(flt)
    if d is None:
        raise HTTPException(404, "Dispute not found")
    await workflow.decide(d, user.id, user.role, accepted=dict(body.acceptedKg), note=body.note)
    d = await Dispute.get(d.id)
    await audit(user.id, "dispute.decided", "disputes", d.id, after=body.model_dump(), ip=client_ip(request))
    return DisputeOut.of(d)


# ── Transport quotes ──────────────────────────────────────────────────────
class QuoteIn(BaseModel):
    transporterName: str = Field(min_length=2, max_length=120)
    transporterId: PydanticObjectId | None = None
    vehicleType: str = Field(min_length=2, max_length=40)
    capacityKg: int = Field(gt=0, le=40_000)
    tripCostPaise: int = Field(gt=0, le=100_000_00)
    stops: list[PydanticObjectId] = Field(min_length=1, max_length=6)
    hoursToStop: list[float] = Field(min_length=1, max_length=6)
    kmToStop: list[float] = Field(default_factory=list, max_length=6)
    maxTrips: int = Field(default=1, ge=1, le=10)
    validHours: float = Field(gt=0, le=24 * 7)
    source: Literal["phone", "written", "rate_card", "app"]

    @model_validator(mode="after")
    def _lens(self):
        if len(self.hoursToStop) != len(self.stops) or (self.kmToStop and len(self.kmToStop) != len(self.stops)):
            raise ValueError("Give one travel time (and distance) per stop")
        if any(h < 0 for h in self.hoursToStop) or self.hoursToStop != sorted(self.hoursToStop):
            raise ValueError("Travel times must be non-negative and in route order")
        return self


@router.post("/fpo/transport-quotes", tags=["fpo"], status_code=201)
async def add_quote(body: QuoteIn, request: Request, user: User = Depends(fpo_user)):
    if not user.fpoId:
        raise HTTPException(403, "No FPO assigned to this account")
    linked = {lk.buyerId for lk in await OrgBuyerLink.find({"fpoId": user.fpoId, "status": "verified"}).to_list()}
    if any(b not in linked for b in body.stops):
        raise HTTPException(422, "Every stop must be a buyer this FPO has verified")
    now = utcnow()
    q = await TransportQuote(fpoId=user.fpoId, transporterId=body.transporterId, transporterName=body.transporterName,
                             vehicleType=body.vehicleType, capacityKg=body.capacityKg, tripCostPaise=body.tripCostPaise,
                             stops=body.stops, hoursToStop=body.hoursToStop, kmToStop=body.kmToStop, maxTrips=body.maxTrips,
                             validFrom=now, validUntil=now + timedelta(hours=body.validHours), source=body.source,
                             enteredBy=user.id).insert()
    await audit(user.id, "transport_quote.created", "transport_quotes", q.id, after=q, ip=client_ip(request))
    return {"id": str(q.id), "validUntil": q.validUntil.isoformat()}


@router.get("/fpo/transport-quotes", tags=["fpo"])
async def list_quotes(user: User = Depends(fpo_user)):
    flt = {} if user.role == "super_admin" else {"fpoId": user.fpoId}
    return [{"id": str(q.id), "transporterName": q.transporterName, "vehicleType": q.vehicleType, "capacityKg": q.capacityKg,
             "tripCostPaise": q.tripCostPaise, "stops": [str(b) for b in q.stops], "hoursToStop": q.hoursToStop,
             "validUntil": q.validUntil.isoformat(), "status": q.status, "source": q.source}
            for q in await TransportQuote.find(flt).sort("-createdAt").to_list()]


@router.post("/fpo/transport-quotes/{quote_id}/withdraw", tags=["fpo"])
async def withdraw_quote(quote_id: PydanticObjectId, request: Request, user: User = Depends(fpo_user)):
    flt = {"_id": quote_id} | ({} if user.role == "super_admin" else {"fpoId": user.fpoId})
    res = await TransportQuote.get_pymongo_collection().update_one({**flt, "status": "open"},
                                                                   {"$set": {"status": "withdrawn", "updatedAt": utcnow()}})
    if res.modified_count == 0 and await TransportQuote.find_one(flt) is None:
        raise HTTPException(404, "Quote not found")
    await audit(user.id, "transport_quote.withdrawn", "transport_quotes", quote_id, ip=client_ip(request))
    return {"withdrawn": True}


# ── Jobs (normally run by the worker every 30 s) ──────────────────────────
@router.post("/admin/jobs/run", tags=["admin"])
async def run_jobs(user: User = Depends(require_roles("super_admin"))):
    return await workflow.run_periodic()


# Keep Farmer imported for type checkers of load_case_for callers.
_ = Farmer

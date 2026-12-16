"""Transporter portal: registration, vehicles, transport requests, quotes, trips, earnings, performance.

A transporter registers with an FPO and can quote or take trips only after that FPO verifies them. Quotes go
into the FPO's normal transport quotes, so the planner and FPO staff use them exactly like quotes entered by
phone. FPO staff still book the truck; booking with a transporter's quote assigns the trip to that transporter,
who accepts it and posts trip updates with photos. Weighing at pickup stays with FPO staff and the receipt
stays with the buyer, so a transporter can never change quantities or money.

Privacy: open requests show villages, buyer cities, kg and times only. Phone numbers and names of farmers are
never shown to transporters; the buyer's business name appears only on an accepted trip.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Literal

from beanie import PydanticObjectId
from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile, status
from pydantic import BaseModel, Field

from ..deps import FPO_ROLES, client_ip, current_user, require_roles
from ..integrations.storage import get_storage, sign_key
from ..models import (
    Buyer,
    Farmer,
    Fpo,
    GeoPoint,
    LedgerJournal,
    RescueCase,
    Shipment,
    Transporter,
    TransportQuote,
    User,
    Vehicle,
    utcnow,
)
from ..services.audit import audit
from ..services.workflow import planned_transport_paise

router = APIRouter(prefix="/api/v1", tags=["transporter"])

TRIP_STEPS = ["at_pickup", "departed", "at_drop", "handed_over"]


class LatLng(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)


class TransporterOnboarding(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    fpoId: PydanticObjectId
    baseLocation: LatLng
    ratePerKm: float = Field(default=0, ge=0, le=1000)
    vehicles: list[Vehicle] = Field(min_length=1, max_length=20)


class TransporterOut(BaseModel):
    id: str
    name: str
    phone: str | None = None
    fpoId: str | None
    fpoName: str | None = None
    status: str
    available: bool
    ratePerKm: float
    vehicles: list[Vehicle]

    @classmethod
    def of(cls, t: Transporter, fpo_name: str | None = None, with_phone: bool = False) -> TransporterOut:
        return cls(id=str(t.id), name=t.name, phone=t.phone if with_phone else None, fpoId=str(t.fpoId) if t.fpoId else None,
                   fpoName=fpo_name, status=t.status, available=t.available, ratePerKm=t.ratePerKm,
                   vehicles=t.vehicles or [Vehicle(vehicleNo="NA00", vehicleType=t.vehicleType, capacityKg=int(t.capacityKg))])


async def _out(t: Transporter) -> TransporterOut:
    fpo = await Fpo.get(t.fpoId) if t.fpoId else None
    return TransporterOut.of(t, fpo.name if fpo else None, with_phone=True)


@router.post("/me/onboarding/transporter", response_model=TransporterOut, tags=["transporter"])
async def onboard_transporter(body: TransporterOnboarding, request: Request, user: User = Depends(current_user)):
    if user.role not in (None, "transporter"):
        raise HTTPException(status.HTTP_409_CONFLICT, f"Account already registered as {user.role}")
    if await Fpo.get(body.fpoId) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "FPO not found")
    t = await Transporter.find_one(Transporter.userId == user.id)
    biggest = max(body.vehicles, key=lambda v: v.capacityKg)
    data = dict(name=body.name, fpoId=body.fpoId, baseLocation=GeoPoint.of(body.baseLocation.lat, body.baseLocation.lng),
                ratePerKm=body.ratePerKm, vehicles=body.vehicles, vehicleType=biggest.vehicleType,
                capacityKg=biggest.capacityKg)
    if t:
        changed_fpo = t.fpoId != body.fpoId
        for k, v in data.items():
            setattr(t, k, v)
        if changed_fpo:
            t.status = "pending"
        await t.save()
    else:
        t = await Transporter(userId=user.id, phone=user.phone, status="pending", **data).insert()
    user.role, user.name = "transporter", body.name
    await user.save()
    await audit(user.id, "transporter.onboarded", "transporters", t.id, after={"fpoId": str(body.fpoId),
                                                                               "vehicles": len(body.vehicles)},
                ip=client_ip(request))
    return await _out(t)


async def current_transporter(user: User = Depends(require_roles("transporter"))) -> tuple[User, Transporter]:
    t = await Transporter.find_one(Transporter.userId == user.id)
    if t is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Finish transporter registration first")
    return user, t


async def verified_transporter(ut=Depends(current_transporter)) -> tuple[User, Transporter]:
    if ut[1].status != "verified":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Your FPO has not verified your account yet"
                            if ut[1].status == "pending" else "Your account is suspended")
    return ut


@router.get("/transporter/profile", response_model=TransporterOut)
async def profile(ut=Depends(current_transporter)):
    return await _out(ut[1])


class AvailabilityIn(BaseModel):
    available: bool


@router.post("/transporter/availability", response_model=TransporterOut)
async def availability(body: AvailabilityIn, ut=Depends(current_transporter)):
    t = ut[1]
    t.available = body.available
    await t.save()
    return await _out(t)


# ── transport requests (confirmed loads of my FPO that still need a truck) ──
class TransportRequest(BaseModel):
    shipmentId: str
    caseNo: str
    crop: str
    kg: float
    pickupVillage: str | None
    dropCity: str | None
    readyBy: datetime | None
    spoilsBy: datetime | None
    plannedTripPaise: int
    myOpenQuote: str | None = None


@router.get("/transporter/requests", response_model=list[TransportRequest])
async def requests(ut=Depends(verified_transporter)):
    _, t = ut
    cases = {c.id: c for c in await RescueCase.find({"fpoId": t.fpoId, "status": {"$in": ["accepted", "in_transit"]}}).to_list()}
    ships = await Shipment.find({"caseId": {"$in": list(cases)}, "status": "assigned", "buyerConfirmed": True,
                                 "bookedAt": None}).to_list()
    farmers = {f.id: f for f in await Farmer.find({"_id": {"$in": [c.farmerId for c in cases.values()]}}).to_list()}
    buyers = {b.id: b for b in await Buyer.find({"_id": {"$in": [s.buyerId for s in ships]}}).to_list()}
    mine = {q.stops[0]: str(q.id) for q in await TransportQuote.find({"transporterId": t.id, "status": "open",
                                                                       "validUntil": {"$gt": utcnow()}}).to_list()}
    out = []
    for s in ships:
        c = cases[s.caseId]
        f, b = farmers.get(c.farmerId), buyers.get(s.buyerId)
        out.append(TransportRequest(shipmentId=str(s.id), caseNo=c.caseNo, crop=c.crop, kg=s.kg,
                                    pickupVillage=f.village if f else None, dropCity=b.city if b else None,
                                    readyBy=s.pickupAt, spoilsBy=c.spoilageDeadline,
                                    plannedTripPaise=planned_transport_paise(s), myOpenQuote=mine.get(s.buyerId)))
    return sorted(out, key=lambda r: r.spoilsBy or datetime.max.replace(tzinfo=utcnow().tzinfo))


class QuoteIn(BaseModel):
    shipmentId: PydanticObjectId
    vehicleNo: str
    tripCostPaise: int = Field(gt=0, le=10_000_000)
    hoursToDrop: float = Field(gt=0, le=72)
    validHours: float = Field(default=12, gt=0, le=72)


@router.post("/transporter/quotes", status_code=201)
async def quote(body: QuoteIn, request: Request, ut=Depends(verified_transporter)):
    user, t = ut
    s = await Shipment.get(body.shipmentId)
    case = await RescueCase.get(s.caseId) if s else None
    if s is None or case is None or case.fpoId != t.fpoId:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Request not found")
    if s.status != "assigned" or s.bookedAt:
        raise HTTPException(status.HTTP_409_CONFLICT, "This load already has a truck")
    v = next((v for v in t.vehicles if v.vehicleNo == body.vehicleNo), None)
    if v is None:
        raise HTTPException(422, "Add this vehicle to your profile first")
    if v.capacityKg < s.kg:
        raise HTTPException(422, f"{v.vehicleNo} carries {v.capacityKg} kg; this load is {s.kg:g} kg")
    now = utcnow()
    q = await TransportQuote(fpoId=t.fpoId, transporterId=t.id, transporterName=t.name, vehicleType=v.vehicleType,
                             capacityKg=v.capacityKg, tripCostPaise=body.tripCostPaise, stops=[s.buyerId],
                             hoursToStop=[body.hoursToDrop], validFrom=now, validUntil=now + timedelta(hours=body.validHours),
                             source="app", enteredBy=user.id).insert()
    await audit(user.id, "transport_quote.created", "transport_quotes", q.id,
                after={"shipmentId": str(s.id), "tripCostPaise": q.tripCostPaise, "by": "transporter"}, ip=client_ip(request))
    return {"id": str(q.id), "tripCostPaise": q.tripCostPaise, "validUntil": q.validUntil.isoformat(), "status": q.status}


@router.get("/transporter/quotes")
async def my_quotes(ut=Depends(current_transporter)):
    qs = await TransportQuote.find({"transporterId": ut[1].id}).sort(-TransportQuote.createdAt).limit(100).to_list()
    now = utcnow()
    return [{"id": str(q.id), "tripCostPaise": q.tripCostPaise, "vehicleType": q.vehicleType, "capacityKg": q.capacityKg,
             "validUntil": q.validUntil.isoformat(),
             "status": "expired" if q.status == "open" and q.validUntil <= now else q.status} for q in qs]


@router.post("/transporter/quotes/{quote_id}/withdraw")
async def withdraw_quote(quote_id: PydanticObjectId, request: Request, ut=Depends(current_transporter)):
    user, t = ut
    res = await TransportQuote.get_pymongo_collection().update_one(
        {"_id": quote_id, "transporterId": t.id, "status": "open"}, {"$set": {"status": "withdrawn", "updatedAt": utcnow()}})
    if res.modified_count == 0:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Open quote not found")
    await audit(user.id, "transport_quote.withdrawn", "transport_quotes", quote_id, ip=client_ip(request))
    return {"id": str(quote_id), "status": "withdrawn"}


# ── trips ─────────────────────────────────────────────────────────────────
class Trip(BaseModel):
    shipmentId: str
    caseNo: str
    crop: str
    kg: float
    status: str
    pickupVillage: str | None
    buyerName: str | None
    dropCity: str | None
    vehicleNo: str | None
    tripCostPaise: int
    accepted: bool
    events: list[dict]
    nextStep: str | None
    bookedAt: datetime | None


def _event_out(e: dict) -> dict:
    return {"kind": e["kind"], "at": e["at"].isoformat() if isinstance(e["at"], datetime) else e["at"],
            "note": e.get("note"), "photos": [sign_key(k) for k in e.get("photos", [])]}


def _next_step(s: Shipment) -> str | None:
    if s.status in ("cancelled", "lapsed"):
        return None
    if not s.transporterAcceptedAt:
        return "accept"
    done = {e["kind"] for e in s.tripEvents}
    return next((k for k in TRIP_STEPS if k not in done), None)


async def _trips(t: Transporter, only: PydanticObjectId | None = None) -> list[Trip]:
    flt: dict = {"transporterId": t.id}
    if only:
        flt["_id"] = only
    ships = await Shipment.find(flt).sort(-Shipment.createdAt).limit(200).to_list()
    cases = {c.id: c for c in await RescueCase.find({"_id": {"$in": [s.caseId for s in ships]}}).to_list()}
    farmers = {f.id: f for f in await Farmer.find({"_id": {"$in": [c.farmerId for c in cases.values()]}}).to_list()}
    buyers = {b.id: b for b in await Buyer.find({"_id": {"$in": [s.buyerId for s in ships]}}).to_list()}
    out = []
    for s in ships:
        c, b = cases.get(s.caseId), buyers.get(s.buyerId)
        f = farmers.get(c.farmerId) if c else None
        accepted = bool(s.transporterAcceptedAt)
        out.append(Trip(shipmentId=str(s.id), caseNo=c.caseNo if c else "", crop=c.crop if c else "", kg=s.kg,
                        status=s.status, pickupVillage=f.village if f else None,
                        buyerName=b.businessName if (b and accepted) else None, dropCity=b.city if b else None,
                        vehicleNo=s.vehicleNo, tripCostPaise=s.transportCostPaise or planned_transport_paise(s),
                        accepted=accepted, events=[_event_out(e) for e in s.tripEvents],
                        nextStep=_next_step(s), bookedAt=s.bookedAt))
    return out


async def _my_trip(t: Transporter, shipment_id: PydanticObjectId) -> Shipment:
    s = await Shipment.get(shipment_id)
    if s is None or s.transporterId != t.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Trip not found")
    return s


@router.get("/transporter/trips", response_model=list[Trip])
async def trips(ut=Depends(current_transporter)):
    return await _trips(ut[1])


@router.post("/transporter/trips/{shipment_id}/accept", response_model=Trip)
async def accept_trip(shipment_id: PydanticObjectId, request: Request, ut=Depends(verified_transporter)):
    user, t = ut
    s = await _my_trip(t, shipment_id)
    if s.status in ("cancelled", "lapsed"):
        raise HTTPException(status.HTTP_409_CONFLICT, f"Load is {s.status}")
    if not s.transporterAcceptedAt:
        await Shipment.get_pymongo_collection().update_one(
            {"_id": s.id, "transporterId": t.id, "transporterAcceptedAt": None},
            {"$set": {"transporterAcceptedAt": utcnow(), "updatedAt": utcnow()}})
        await audit(user.id, "trip.accepted", "shipments", s.id, ip=client_ip(request))
    return (await _trips(t, s.id))[0]


class RejectIn(BaseModel):
    reason: str = Field(min_length=3, max_length=200)


@router.post("/transporter/trips/{shipment_id}/reject")
async def reject_trip(shipment_id: PydanticObjectId, body: RejectIn, request: Request, ut=Depends(verified_transporter)):
    """Before pickup only: the booking is undone and the FPO is alerted to book another truck."""
    user, t = ut
    s = await _my_trip(t, shipment_id)
    res = await Shipment.get_pymongo_collection().update_one(
        {"_id": s.id, "transporterId": t.id, "status": "assigned"},
        {"$set": {"transporterId": None, "transporterAcceptedAt": None, "bookedAt": None, "bookedBy": None,
                  "vehicleNo": None, "driverPhone": None, "quoteId": None, "transportCostPaise": None,
                  "updatedAt": utcnow()}})
    if res.modified_count == 0:
        raise HTTPException(status.HTTP_409_CONFLICT, "Only a trip that has not been picked up can be rejected")
    await RescueCase.get_pymongo_collection().update_one(
        {"_id": s.caseId}, {"$set": {"needsFpoAttention": f"Transporter {t.name} rejected a trip: {body.reason}"[:200],
                                     "updatedAt": utcnow()}})
    await audit(user.id, "trip.rejected", "shipments", s.id, after={"reason": body.reason}, ip=client_ip(request))
    return {"shipmentId": str(s.id), "status": "rejected"}


class TripEventIn(BaseModel):
    kind: Literal["at_pickup", "departed", "at_drop", "handed_over"]
    photos: list[str] = Field(default_factory=list, max_length=6)  # keys from POST /transporter/photos
    note: str | None = Field(default=None, max_length=300)


@router.post("/transporter/trips/{shipment_id}/events", response_model=Trip)
async def trip_event(shipment_id: PydanticObjectId, body: TripEventIn, request: Request, ut=Depends(verified_transporter)):
    user, t = ut
    s = await _my_trip(t, shipment_id)
    step = _next_step(s)
    if step == "accept":
        raise HTTPException(status.HTTP_409_CONFLICT, "Accept the trip first")
    if step != body.kind:
        if any(e["kind"] == body.kind for e in s.tripEvents):  # a retry of an update already recorded
            return (await _trips(t, s.id))[0]
        raise HTTPException(status.HTTP_409_CONFLICT, f"Next update is {step}" if step else "Trip is complete")
    if body.kind == "departed" and s.status == "assigned":
        raise HTTPException(status.HTTP_409_CONFLICT, "FPO staff must weigh the load before the truck leaves")
    for key in body.photos:
        if not key.startswith(f"trips/{user.id}/"):
            raise HTTPException(422, "Upload photos with POST /api/v1/transporter/photos first")
    ev = {"kind": body.kind, "at": utcnow(), "photos": body.photos, "note": body.note, "by": str(user.id)}
    res = await Shipment.get_pymongo_collection().update_one(
        {"_id": s.id, "transporterId": t.id, "tripEvents.kind": {"$ne": body.kind}},
        {"$push": {"tripEvents": ev}, "$set": {"updatedAt": utcnow()}})
    if res.modified_count:
        await audit(user.id, f"trip.{body.kind}", "shipments", s.id, after={"photos": len(body.photos)},
                    ip=client_ip(request))
    return (await _trips(t, s.id))[0]


@router.post("/transporter/photos", status_code=201)
async def trip_photo(file: UploadFile = File(...), ut=Depends(verified_transporter)):
    from .uploads import _key, _read
    user, _ = ut
    data, ct = await _read(file, "image")
    key = _key(f"trips/{user.id}", "photo", ct)
    await get_storage().put(key, data, ct)
    return {"key": key, "url": sign_key(key)}


# ── earnings and performance ──────────────────────────────────────────────
@router.get("/transporter/earnings")
async def earnings(ut=Depends(current_transporter)):
    """Trip costs owed to me per the FPO ledger, and what the FPO has recorded as paid. DARE moves no money."""
    t = ut[1]
    party = f"transporter:{t.id}"
    owed = paid = 0
    rows: dict[str, dict] = {}
    async for j in LedgerJournal.find({"lines.party": party}):
        for ln in j.lines:
            if ln.party != party or ln.account != "transporter_payable":
                continue
            r = rows.setdefault(str(j.shipmentId), {"shipmentId": str(j.shipmentId), "owedPaise": 0, "paidPaise": 0})
            if ln.creditPaise:
                r["owedPaise"] += ln.creditPaise
                owed += ln.creditPaise
            if ln.debitPaise:
                r["paidPaise"] += ln.debitPaise
                paid += ln.debitPaise
    return {"owedPaise": owed, "paidPaise": paid, "outstandingPaise": owed - paid, "trips": list(rows.values()),
            "note": "Amounts come from your FPO's ledger. Transport is paid directly by the farmer or buyer."}


@router.get("/transporter/score")
async def score(ut=Depends(current_transporter)):
    return await transporter_score(ut[1])


async def transporter_score(t: Transporter) -> dict:
    """Accepted vs rejected trips, trips completed with every update, and damage disputes, over 180 days."""
    from ..models import AuditLog, Dispute
    since = utcnow() - timedelta(days=180)
    ships = await Shipment.find({"transporterId": t.id, "createdAt": {"$gte": since}}).to_list()
    rejected = await AuditLog.find({"action": "trip.rejected", "actorId": t.userId, "at": {"$gte": since}}).count() \
        if t.userId else 0
    accepted = sum(bool(s.transporterAcceptedAt) for s in ships)
    complete = sum(len({e["kind"] for e in s.tripEvents}) == len(TRIP_STEPS) for s in ships)
    damaged = await Dispute.find({"shipmentId": {"$in": [s.id for s in ships]}, "reason": "damaged"}).count() if ships else 0
    offered = accepted + rejected
    if offered < 3:
        return {"score": None, "band": "new", "accepted": accepted, "rejected": rejected, "completed": complete,
                "damageDisputes": damaged}
    s_ = round(100 * (0.5 * accepted / offered + 0.3 * (complete / accepted if accepted else 0)
                      + 0.2 * (1 - damaged / accepted if accepted else 1)))
    return {"score": s_, "band": "strong" if s_ >= 85 else "fair" if s_ >= 65 else "weak", "accepted": accepted,
            "rejected": rejected, "completed": complete, "damageDisputes": damaged}


# ── FPO side: verify transporters ─────────────────────────────────────────
class VerifyIn(BaseModel):
    action: Literal["verify", "suspend"]


@router.get("/fpo/transporters/registered", tags=["fpo"])
async def registered(user: User = Depends(require_roles(*FPO_ROLES))):
    flt = {} if user.role == "super_admin" else {"fpoId": user.fpoId}
    rows = await Transporter.find(flt).to_list()
    return [{**TransporterOut.of(t, with_phone=True).model_dump(), "score": await transporter_score(t)} for t in rows]


@router.post("/fpo/transporters/{transporter_id}/verify", tags=["fpo"])
async def verify(transporter_id: PydanticObjectId, body: VerifyIn, request: Request,
                 user: User = Depends(require_roles("fpo_admin", "super_admin"))):
    t = await Transporter.get(transporter_id)
    if t is None or (user.role != "super_admin" and t.fpoId != user.fpoId):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Transporter not found")
    before = t.status
    t.status = "verified" if body.action == "verify" else "suspended"
    t.statusBy, t.statusAt = user.id, utcnow()
    await t.save()
    if t.status == "suspended":  # their open quotes stop being offered to the planner
        await TransportQuote.get_pymongo_collection().update_many(
            {"transporterId": t.id, "status": "open"}, {"$set": {"status": "withdrawn", "updatedAt": utcnow()}})
    await audit(user.id, f"transporter.{t.status}", "transporters", t.id, {"status": before}, {"status": t.status},
                client_ip(request))
    return TransporterOut.of(t, with_phone=True)

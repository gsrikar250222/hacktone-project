"""Map explorer: pick a point, see what is near it, and get ranked lot → buyer → truck matches.

What each role sees (privacy first; farmers are people, not pins):
- Lots: everyone signed in. Crop, kg, grade, hours left, village. Lot pins are rounded to about 1 km for
  anyone outside the lot's FPO; no farmer name or phone ever.
- Farmers: FPO staff see member counts per village (centred on the village) for their own FPO; super admin sees
  all FPOs. Everyone else gets a total count only.
- Buyers with open capacity: farmers, FPO staff, transporters and admins see business name, type, prices and
  reliability band. Buyers do not see competitors (count only).
- Transporters: verified and available, with vehicle, capacity and rate. Never a phone number.
- Matches: an estimate, not a plan. For each lot: each buyer offer that the lot's FPO has verified (the same
  tenant rule the planner uses), scored by estimated net ₹ to the farmer after handling and transport, with the
  nearest available truck big enough. A buyer sees only matches on its own offers; a transporter sees no prices.
  The real plan still comes from the planner and the farmer still approves it.
"""
from __future__ import annotations

import math
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from ..deps import current_user
from ..models import Buyer, BuyerOffer, CostSettings, Farmer, Fpo, OrgBuyerLink, RescueCase, Transporter, User, utcnow
from ..services.reliability import buyer_reliability

router = APIRouter(prefix="/api/v1/map", tags=["map"])

OPEN = ["searching", "plan_ready", "no_feasible_plan"]
FPO_SIDE = ("fpo_admin", "fpo_staff", "super_admin")


def km_between(a: tuple[float, float], b: tuple[float, float], road_factor: float = 1.3) -> float:
    """Haversine (lat, lng) × road factor."""
    (la1, ln1), (la2, ln2) = a, b
    p = math.pi / 180
    h = math.sin((la2 - la1) * p / 2) ** 2 + math.cos(la1 * p) * math.cos(la2 * p) * math.sin((ln2 - ln1) * p / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(h)) * road_factor


def _near(field: str, lat: float, lng: float, radius_km: float) -> dict:
    return {field: {"$geoWithin": {"$centerSphere": [[lng, lat], radius_km / 6378.1]}}}


def _latlng(geo) -> tuple[float, float]:
    lng, lat = geo.coordinates
    return lat, lng


class Pin(BaseModel):
    id: str
    lat: float
    lng: float
    distanceKm: float


class LotPin(Pin):
    caseNo: str
    crop: str
    qtyKg: float
    grade: dict[str, float] | None
    hoursLeft: float | None
    village: str | None
    status: str
    approximate: bool


class VillagePin(BaseModel):
    village: str
    lat: float
    lng: float
    farmers: int


class BuyerPin(Pin):
    businessName: str
    type: str
    crop: str
    pricesPerKg: dict[str, float | None]
    remainingKg: float
    reliability: str


class TruckPin(Pin):
    name: str
    vehicleType: str
    capacityKg: float
    ratePerKm: float


class Match(BaseModel):
    rank: int
    lotId: str
    caseNo: str
    buyerId: str
    buyerName: str
    offerId: str
    kg: float
    lotToBuyerKm: float
    estNetPerKg: float | None
    estNet: float | None
    hoursLeft: float | None
    truck: TruckPin | None
    why: str


class NearbyOut(BaseModel):
    center: dict[str, float]
    radiusKm: float
    lots: list[LotPin]
    farmerCount: int
    villages: list[VillagePin]
    buyers: list[BuyerPin]
    buyerCount: int
    transporters: list[TruckPin]
    matches: list[Match]
    note: str


def _gross_per_kg(grade: dict | None, prices: dict) -> tuple[float, float]:
    """(₹ per kg of the covered share, covered share 0–1) for a lot's grade mix and an offer's per-grade prices."""
    mix = grade or {"A": 100 / 3, "B": 100 / 3, "C": 100 / 3}
    covered = sum(mix.get(g, 0) for g, v in prices.items() if v is not None) / 100
    if covered <= 0:
        return 0.0, 0.0
    gross = sum(mix.get(g, 0) / 100 * v for g, v in prices.items() if v is not None) / covered
    return gross, covered


@router.get("/nearby", response_model=NearbyOut)
async def nearby(lat: float = Query(ge=-90, le=90), lng: float = Query(ge=-180, le=180),
                 radiusKm: float = Query(50, gt=0, le=300), crop: str | None = Query(None, max_length=40),
                 sort: Literal["net", "urgency", "distance"] = "net", user: User = Depends(current_user)):
    here = (lat, lng)
    now = utcnow()
    fpo_side = user.role in FPO_SIDE
    is_buyer = user.role == "buyer"
    is_transporter = user.role == "transporter"
    me_buyer = await Buyer.find_one(Buyer.userId == user.id) if is_buyer else None
    my_fpo = None
    if user.role == "farmer":
        f = await Farmer.find_one(Farmer.userId == user.id)
        my_fpo = f.fpoId if f else None
    elif user.role in ("fpo_admin", "fpo_staff"):
        my_fpo = user.fpoId

    # ── lots ──
    q: dict = {"status": {"$in": OPEN}, "spoilageDeadline": {"$gt": now}, **_near("location", lat, lng, radiusKm)}
    if crop:
        q["crop"] = crop
    cases = await RescueCase.find(q).limit(200).to_list()
    farmers = {f.id: f for f in await Farmer.find({"_id": {"$in": list({c.farmerId for c in cases})}}).to_list()} if cases else {}
    lots: list[LotPin] = []
    for c in cases:
        clat, clng = _latlng(c.location)
        exact = user.role == "super_admin" or (my_fpo is not None and c.fpoId == my_fpo)
        f = farmers.get(c.farmerId)
        hours = (c.spoilageDeadline - now).total_seconds() / 3600 if c.spoilageDeadline else None
        g = c.aiGrade.model_dump() if c.aiGrade else None
        lots.append(LotPin(
            id=str(c.id), caseNo=c.caseNo, crop=c.crop, qtyKg=c.qtyKg, status=c.status,
            grade={k: g[k] for k in ("A", "B", "C")} if g else None, hoursLeft=round(hours, 1) if hours is not None else None,
            village=f.village if f else None, approximate=not exact,
            lat=clat if exact else round(clat, 2), lng=clng if exact else round(clng, 2),
            distanceKm=round(km_between(here, (clat, clng), 1.0), 1)))

    # ── farmers (counts, never people) ──
    fq: dict = _near("location", lat, lng, radiusKm)
    farmer_count = await Farmer.find(fq).count()
    villages: list[VillagePin] = []
    if fpo_side:
        if user.role != "super_admin":
            fq["fpoId"] = user.fpoId
        agg: dict[str, list] = {}
        async for f in Farmer.find(fq).limit(5000):
            agg.setdefault(f.village or "Unknown", []).append(_latlng(f.location))
        villages = [VillagePin(village=v, farmers=len(pts), lat=round(sum(p[0] for p in pts) / len(pts), 3),
                               lng=round(sum(p[1] for p in pts) / len(pts), 3)) for v, pts in agg.items()]
        villages.sort(key=lambda v: -v.farmers)

    # ── buyers with open capacity ──
    bq: dict = {"status": "active", **_near("location", lat, lng, radiusKm)}
    near_buyers = {b.id: b for b in await Buyer.find(bq).limit(300).to_list()}
    oq: dict = {"status": "open", "remainingKg": {"$gt": 0}, "validUntil": {"$gt": now},
                "buyerId": {"$in": list(near_buyers)}}
    if crop:
        oq["crop"] = crop
    offers = await BuyerOffer.find(oq).to_list() if near_buyers else []
    rel: dict = {}
    for bid in {o.buyerId for o in offers}:
        rel[bid] = (await buyer_reliability(bid)).band
    buyers: list[BuyerPin] = []
    if not is_buyer:
        for o in offers:
            b = near_buyers[o.buyerId]
            blat, blng = _latlng(b.location)
            buyers.append(BuyerPin(id=str(o.id), businessName=b.businessName, type=b.type, crop=o.crop,
                                   pricesPerKg=o.pricesPerKg.model_dump(), remainingKg=o.remainingKg,
                                   reliability=rel.get(o.buyerId, "new"), lat=blat, lng=blng,
                                   distanceKm=round(km_between(here, (blat, blng), 1.0), 1)))
        buyers.sort(key=lambda x: x.distanceKm)

    # ── transporters ──
    tq: dict = {"status": "verified", "available": True, **_near("baseLocation", lat, lng, radiusKm)}
    trucks: list[TruckPin] = []
    for t in await Transporter.find(tq).limit(200).to_list():
        tlat, tlng = _latlng(t.baseLocation)
        trucks.append(TruckPin(id=str(t.id), name=t.name, vehicleType=t.vehicleType, capacityKg=t.capacityKg,
                               ratePerKm=t.ratePerKm, lat=round(tlat, 3), lng=round(tlng, 3),
                               distanceKm=round(km_between(here, (tlat, tlng), 1.0), 1)))
    trucks.sort(key=lambda x: x.distanceKm)

    # ── ranked matches ──
    links: dict = {}
    fpo_ids = list({c.fpoId for c in cases if c.fpoId})
    if fpo_ids and offers:
        for lk in await OrgBuyerLink.find({"fpoId": {"$in": fpo_ids}, "status": "verified",
                                           "buyerId": {"$in": list({o.buyerId for o in offers})}}).to_list():
            links.setdefault(lk.fpoId, set()).add(lk.buyerId)
    settings = {f.id: f.settings for f in await Fpo.find({"_id": {"$in": fpo_ids}}).to_list()} if fpo_ids else {}
    raw: list[dict] = []
    for c in cases:
        if not c.fpoId or c.crop is None:
            continue
        cs = settings.get(c.fpoId) or CostSettings()
        clat, clng = _latlng(c.location)
        hours = (c.spoilageDeadline - now).total_seconds() / 3600 if c.spoilageDeadline else None
        g = c.aiGrade.model_dump() if c.aiGrade else None
        for o in offers:
            if o.crop != c.crop or o.buyerId not in links.get(c.fpoId, set()):
                continue
            if me_buyer is not None and o.buyerId != me_buyer.id:
                continue
            b = near_buyers[o.buyerId]
            blat, blng = _latlng(b.location)
            km = km_between((clat, clng), (blat, blng), cs.roadFactor)
            if hours is not None and km / cs.avgSpeedKmh > hours:
                continue  # the truck would arrive after the produce spoils
            gross, covered = _gross_per_kg(g, o.pricesPerKg.model_dump())
            kg = min(c.qtyKg * covered, o.remainingKg)
            if kg <= 0:
                continue
            net_per_kg = gross - cs.handlingPerKg - (cs.transportBase + cs.transportPerKm * km)
            if net_per_kg <= 0:
                continue
            truck = next((t for t in sorted(trucks, key=lambda t: km_between((clat, clng), (t.lat, t.lng), 1.0))
                          if t.capacityKg >= min(kg, cs.vehicleCapacityKg)), None)
            raw.append({"c": c, "o": o, "b": b, "kg": round(kg), "km": round(km, 1), "npk": round(net_per_kg, 2),
                        "net": round(net_per_kg * kg), "hours": round(hours, 1) if hours is not None else None,
                        "truck": truck})
    key = {"net": lambda m: (-m["net"], m["hours"] or 1e9),
           "urgency": lambda m: (m["hours"] if m["hours"] is not None else 1e9, -m["net"]),
           "distance": lambda m: (m["km"], -m["net"])}[sort]
    raw.sort(key=key)
    matches: list[Match] = []
    for i, m in enumerate(raw[:50], start=1):
        why = (f"≈₹{m['npk']}/kg after handling and {m['km']} km transport for {m['kg']:g} kg"
               + (f"; {m['hours']} h before spoilage" if m["hours"] is not None else "")
               + ("; truck available nearby" if m["truck"] else "; no free truck nearby"))
        hide = is_transporter
        matches.append(Match(
            rank=i, lotId=str(m["c"].id), caseNo=m["c"].caseNo, buyerId=str(m["b"].id), buyerName=m["b"].businessName,
            offerId=str(m["o"].id), kg=m["kg"], lotToBuyerKm=m["km"], hoursLeft=m["hours"], truck=m["truck"],
            estNetPerKg=None if hide else m["npk"], estNet=None if hide else m["net"],
            why=why if not hide else f"{m['kg']:g} kg over {m['km']} km" + (f"; {m['hours']} h left" if m["hours"] is not None else "")))

    return NearbyOut(center={"lat": lat, "lng": lng}, radiusKm=radiusKm, lots=lots, farmerCount=farmer_count,
                     villages=villages, buyers=buyers, buyerCount=len({o.buyerId for o in offers}),
                     transporters=trucks, matches=matches,
                     note="Matches are estimates from straight-line distance × road factor and the lot FPO's cost "
                          "settings. The planner makes the real plan, and the farmer approves it.")

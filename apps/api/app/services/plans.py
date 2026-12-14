"""Build, version and accept rescue plans from real database records.

Every plan is a new immutable `rescue_plans` document (version 1, 2, 3 …). The previous
plan is marked `superseded`, never overwritten, and `inputsSnapshot` records every offer,
distance, cost setting and baseline used, so each rupee shown to a farmer is traceable.
"""
from __future__ import annotations

import math
from datetime import timedelta
from typing import Literal

from beanie import PydanticObjectId
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from .. import engine
from ..engine.jsmath import js_round, to_fixed
from ..models import (
    Buyer,
    BuyerOffer,
    CostSettings,
    Fpo,
    PlanItem,
    PlanLine,
    RejectedBuyer,
    RescueCase,
    RescuePlan,
    Shipment,
    utcnow,
)

Trigger = Literal["initial", "buyer_cancelled", "new_offer", "manual"]
ACTIVE_SHIPMENT = ["assigned", "picked_up"]


class PlanError(Exception):
    def __init__(self, code: str, message: str, status: int = 400):
        super().__init__(message)
        self.code, self.status = code, status


async def next_case_no() -> str:
    from ..models import Counter
    coll = Counter.get_pymongo_collection()
    doc = await coll.find_one_and_update({"_id": "caseNo"}, {"$inc": {"seq": 1}}, upsert=True,
                                         return_document=ReturnDocument.AFTER)
    return f"HR-{1000 + doc['seq']:04d}"


async def cost_settings_for(case: RescueCase) -> CostSettings:
    if case.fpoId:
        fpo = await Fpo.get(case.fpoId)
        if fpo:
            return fpo.settings
    return CostSettings()


def _hours_left(case: RescueCase) -> float:
    if case.spoilageDeadline is None:
        return 0
    return max(to_fixed((case.spoilageDeadline - utcnow()).total_seconds() / 3600, 1), 0)


def _grade_split(case: RescueCase) -> dict:
    if case.aiGrade is None:
        raise PlanError("grade_missing", "Grade the lot (photo or manual) before planning", 409)
    g = case.aiGrade
    return {"A": g.A, "B": g.B, "C": g.C}


async def gather_candidates(case: RescueCase, now=None):
    """Open, unexpired offers for this crop from verified, active buyers.

    Capacity = remainingKg + whatever this case already holds with that buyer (so a re-plan can
    keep existing loads). Buyers who cancelled a load of this case are passed as 'cancelled'.
    """
    now = now or utcnow()
    offers = await BuyerOffer.find(
        BuyerOffer.crop == case.crop, BuyerOffer.status == "open", BuyerOffer.validUntil > now,
        BuyerOffer.validFrom <= now,
    ).to_list()
    buyer_ids = list({o.buyerId for o in offers})
    buyers = {b.id: b for b in await Buyer.find({"_id": {"$in": buyer_ids}}).to_list()}

    held: dict[PydanticObjectId, float] = {}
    cancelled: set[PydanticObjectId] = set()
    async for s in Shipment.find(Shipment.caseId == case.id):
        if s.status in ACTIVE_SHIPMENT and s.offerId:
            held[s.offerId] = held.get(s.offerId, 0) + s.kg
        if s.status == "cancelled" and s.cancelReason and s.cancelReason.startswith("buyer:"):
            cancelled.add(s.buyerId)

    candidates, snapshot = [], []
    for o in offers:
        b = buyers.get(o.buyerId)
        if b is None or not b.verified or b.status != "active":
            continue
        cap = o.remainingKg + held.get(o.id, 0)
        if cap <= 0 and b.id not in cancelled:
            continue
        prices = {g: v for g, v in o.pricesPerKg.model_dump().items() if v is not None}
        candidates.append({
            "id": str(o.id), "buyerId": str(b.id), "offerId": str(o.id), "name": b.businessName,
            "type": b.type, "location": b.location.latlng(), "prices": prices, "capacityKg": cap,
            "receiveHours": b.receiveHours, "status": "cancelled" if b.id in cancelled else "confirmed",
        })
        snapshot.append({
            "offerId": str(o.id), "buyerId": str(b.id), "buyerName": b.businessName, "pricesPerKg": prices,
            "remainingKg": o.remainingKg, "heldByThisCaseKg": held.get(o.id, 0),
            "validUntil": o.validUntil.isoformat(), "offerUpdatedAt": o.updatedAt.isoformat(),
            "buyerLocation": b.location.latlng(), "receiveHours": b.receiveHours,
        })
    return candidates, snapshot


async def road_distances(origin: dict, candidates: list[dict], costs) -> tuple[dict, dict]:
    """km per offer from the configured router; any gap falls back to haversine x road factor."""
    from ..integrations.routing import get_router
    router = get_router()
    road = await router.road_km(origin, [c["location"] for c in candidates]) if candidates else []
    distances, methods = {}, {}
    for c, km in zip(candidates, road or [None] * len(candidates), strict=False):
        if km is None:
            distances[c["offerId"]] = engine.distance_km(origin, c["location"], costs)
            methods[c["offerId"]] = "haversine"
        else:
            distances[c["offerId"]] = js_round(km)
            methods[c["offerId"]] = router.name
    return distances, methods


def _method_label(methods: dict, road_factor: float) -> str:
    used = sorted(set(methods.values())) or ["haversine"]
    return " + ".join(f"haversine x{road_factor}" if m == "haversine" else f"{m} road distance" for m in used)


async def build_plan(case: RescueCase, trigger: Trigger = "initial", solver: str = "greedy") -> RescuePlan:
    plan = await compute_plan(case, trigger, solver)
    return await save_plan(case, plan)


async def compute_plan(case: RescueCase, trigger: Trigger = "initial", solver: str = "greedy") -> RescuePlan:
    """Run DARE on the current database state without saving (version is filled in by save_plan)."""
    settings = await cost_settings_for(case)
    if case.baselinePricePerKg is None:
        raise PlanError("baseline_missing", "No mandi price stored for the baseline market", 409)
    lot = {"crop": case.crop, "qtyKg": case.qtyKg, "gradeSplit": _grade_split(case),
           "location": case.location.latlng(), "hoursLeft": _hours_left(case)}
    candidates, offers_snapshot = await gather_candidates(case)
    costs = engine.CostParams(handlingPerKg=settings.handlingPerKg, transportBase=settings.transportBase,
                              transportPerKm=settings.transportPerKm, avgSpeedKmh=settings.avgSpeedKmh,
                              roadFactor=settings.roadFactor)
    trucks = engine.TruckParams(vehicleCapacityKg=settings.vehicleCapacityKg,
                                truckFixedCost=settings.truckFixedCost)
    distances, methods = await road_distances(lot["location"], candidates, costs)
    result = engine.solve(lot, candidates, case.baselinePricePerKg, costs, solver=solver, trucks=trucks,
                          km_of=lambda b: distances[b["offerId"]])
    return RescuePlan(
        caseId=case.id, version=1, trigger=trigger, solver=result.get("solver", "greedy"),
        inputsSnapshot={
            "computedAt": utcnow().isoformat(), "lot": lot, "costSettings": settings.model_dump(),
            "baselinePricePerKg": case.baselinePricePerKg, "baselineSource": case.baselineSource,
            "offers": offers_snapshot, "distancesKm": distances,
            "distanceMethod": _method_label(methods, settings.roadFactor), "distanceMethods": methods,
        },
        lines=[PlanLine(
            buyerId=PydanticObjectId(ln["buyer"]["buyerId"]), offerId=PydanticObjectId(ln["buyer"]["offerId"]),
            buyerName=ln["buyer"]["name"], buyerType=ln["buyer"]["type"], km=ln["km"], travelH=ln["travelH"],
            items=[PlanItem(**i) for i in ln["items"]], kg=ln["kg"], gross=ln["gross"], costs=ln["costs"],
            net=ln["net"], trucks=ln.get("trucks"), truckCost=ln.get("truckCost"),
        ) for ln in result["lines"]],
        rejected=[RejectedBuyer(buyerId=PydanticObjectId(r["buyer"]["buyerId"]), buyerName=r["buyer"]["name"],
                                reason=r["reason"]) for r in result["rejected"]],
        unallocatedKg=result["unallocated"], gross=result["gross"], costs=result["costs"], net=result["net"],
        baseline=result["baseline"], extra=result["extra"], upliftPct=result["upliftPct"],
        feasible=result["feasible"], isDemo=case.isDemo,
    )


async def save_plan(case: RescueCase, plan: RescuePlan) -> RescuePlan:
    """Insert as the next version (optimistic locking on the unique (caseId, version) index)."""
    for attempt in range(3):
        last = await RescuePlan.find(RescuePlan.caseId == case.id).sort(-RescuePlan.version).first_or_none()
        plan.version = (last.version if last else 0) + 1
        plan.id = None
        try:
            await plan.insert()
            break
        except DuplicateKeyError:
            if attempt == 2:
                raise PlanError("version_conflict", "Another plan was created at the same time; retry", 409) from None

    await RescuePlan.find(RescuePlan.caseId == case.id, RescuePlan.version < plan.version,
                          RescuePlan.status == "proposed").update({"$set": {"status": "superseded",
                                                                            "updatedAt": utcnow()}})
    case.activePlanId = plan.id
    if case.status not in ("in_transit", "rescued"):
        case.status = "plan_ready" if plan.feasible else "no_feasible_plan"
    await case.save()
    return plan


async def accept_plan(case: RescueCase, version: int) -> tuple[RescuePlan, list[Shipment]]:
    """Idempotent: accepting an already-accepted plan returns the same shipments."""
    plan = await RescuePlan.find_one(RescuePlan.caseId == case.id, RescuePlan.version == version)
    if plan is None:
        raise PlanError("not_found", "Plan version not found", 404)
    if plan.status == "accepted":
        return plan, await Shipment.find(Shipment.planId == plan.id).to_list()
    if plan.status == "superseded" or case.activePlanId != plan.id:
        raise PlanError("stale_plan", "A newer plan exists; review the latest version", 409)
    if not plan.feasible:
        raise PlanError("not_feasible", "No feasible recovery plan to accept", 409)

    # Atomically flip proposed → accepted (protects against double taps / two devices).
    res = await RescuePlan.get_pymongo_collection().update_one(
        {"_id": plan.id, "status": "proposed"},
        {"$set": {"status": "accepted", "acceptedAt": utcnow(), "updatedAt": utcnow()}})
    if res.modified_count == 0:
        plan = await RescuePlan.get(plan.id)
        if plan and plan.status == "accepted":
            return plan, await Shipment.find(Shipment.planId == plan.id).to_list()
        raise PlanError("stale_plan", "Plan changed while accepting", 409)

    # Release loads held under older plans, then reserve capacity for this plan.
    old = await Shipment.find(Shipment.caseId == case.id, {"status": {"$in": ACTIVE_SHIPMENT}}).to_list()
    for s in old:
        await _release(s, "superseded_by_new_plan")

    shipments, now = [], utcnow()
    for ln in plan.lines:
        ok = await BuyerOffer.get_pymongo_collection().update_one(
            {"_id": ln.offerId, "status": "open", "remainingKg": {"$gte": ln.kg}},
            {"$inc": {"remainingKg": -ln.kg}, "$set": {"updatedAt": now}})
        if ok.modified_count == 0:
            for s in shipments:
                await _release(s, "capacity_conflict")
            await RescuePlan.get_pymongo_collection().update_one(
                {"_id": plan.id}, {"$set": {"status": "superseded", "updatedAt": utcnow()}})
            raise PlanError("capacity_changed", f"{ln.buyerName} no longer has {ln.kg:g} kg free; re-plan", 409)
        s = Shipment(planId=plan.id, caseId=case.id, buyerId=ln.buyerId, offerId=ln.offerId, kg=ln.kg,
                     items=ln.items, pickupAt=now + timedelta(hours=1),
                     eta=now + timedelta(hours=1 + math.ceil(ln.travelH)), isDemo=case.isDemo)
        await s.insert()
        shipments.append(s)
    case.status = "accepted"
    await case.save()
    plan.status, plan.acceptedAt = "accepted", plan.acceptedAt or now
    return plan, shipments


async def _release(s: Shipment, reason: str) -> None:
    s.status, s.cancelReason = "cancelled", reason
    await s.save()
    if s.offerId:
        await BuyerOffer.get_pymongo_collection().update_one(
            {"_id": s.offerId}, {"$inc": {"remainingKg": s.kg}, "$set": {"updatedAt": utcnow()}})


async def buyer_cancel(shipment: Shipment, reason: str, solver: str = "greedy") -> RescuePlan:
    """Buyer cancels a load → release capacity, mark buyer as cancelled for this case, re-plan."""
    if shipment.status not in ACTIVE_SHIPMENT:
        raise PlanError("not_active", "Shipment is not active", 409)
    await _release(shipment, f"buyer:{reason}"[:200])
    case = await RescueCase.get(shipment.caseId)
    case.status = "searching"
    await case.save()
    return await build_plan(case, trigger="buyer_cancelled", solver=solver)

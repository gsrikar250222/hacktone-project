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
    Farmer,
    Fpo,
    OrgBuyerLink,
    PlanItem,
    PlanLine,
    RejectedBuyer,
    RescueCase,
    RescuePlan,
    Shipment,
    utcnow,
)
from . import quantities
from .tx import TxAbort, run_in_transaction

Trigger = Literal["initial", "buyer_cancelled", "new_offer", "manual", "allocation_lapsed", "quantity_changed"]
# Shipments that still hold buyer capacity. Only "assigned" ones may be released by a re-plan; anything
# picked up or delivered is frozen (services/quantities.py).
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
    # Tenant isolation: only buyers this lot's FPO has verified. Another FPO's verification counts for nothing.
    links = {lk.buyerId: lk for lk in await OrgBuyerLink.find(OrgBuyerLink.fpoId == case.fpoId,
                                                                 OrgBuyerLink.status == "verified").to_list()} \
        if case.fpoId else {}
    offers = [o for o in offers if o.buyerId in links]
    # An offer a buyer made for one specific lot (multi-lot cart) is only for that lot.
    offers = [o for o in offers if o.targetCaseId is None or o.targetCaseId == case.id]
    settings = await cost_settings_for(case)
    # Track record: buyer cancellations (any lot) in the last 30 days → hard exclusion at the FPO's limit.
    recent_cancels: dict = {}
    async for s in Shipment.find({"buyerId": {"$in": [o.buyerId for o in offers]}, "status": "cancelled",
                                  "cancelReason": {"$regex": "^buyer:"}, "updatedAt": {"$gte": now - timedelta(days=30)}}):
        recent_cancels[s.buyerId] = recent_cancels.get(s.buyerId, 0) + 1
    buyer_ids = list({o.buyerId for o in offers})
    buyers = {b.id: b for b in await Buyer.find({"_id": {"$in": buyer_ids}}).to_list()}

    held: dict[PydanticObjectId, float] = {}
    cancelled: set[PydanticObjectId] = set()
    async for s in Shipment.find(Shipment.caseId == case.id):
        if s.status in quantities.OPEN_SHIPMENT and s.offerId:
            held[s.offerId] = held.get(s.offerId, 0) + s.kg
        if s.status == "cancelled" and s.cancelReason and s.cancelReason.startswith("buyer:"):
            cancelled.add(s.buyerId)

    candidates, snapshot = [], []
    for o in offers:
        b = buyers.get(o.buyerId)
        if b is None or b.status != "active":
            continue
        cap = o.remainingKg + held.get(o.id, 0)
        if cap <= 0 and b.id not in cancelled:
            continue
        prices = {g: v for g, v in o.pricesPerKg.model_dump().items() if v is not None}
        hrs = lambda t: None if t is None else round((t - now).total_seconds() / 3600, 3)  # noqa: E731
        link = links.get(b.id)
        excluded = None
        if recent_cancels.get(b.id, 0) >= settings.maxBuyerCancels30d:
            excluded = f"{recent_cancels[b.id]} cancellations in 30 days"
        # The farmer's private minimum price is a floor on what a buyer pays per kg: grades priced below it
        # are not offered to that buyer; a buyer below it on every grade is left out.
        if case.minPricePerKg:
            floor_ok = {g: v for g, v in prices.items() if v >= case.minPricePerKg}
            if not floor_ok:
                excluded = excluded or "pays below the farmer's minimum price"
            else:
                prices = floor_ok
        candidates.append({
            "id": str(o.id), "buyerId": str(b.id), "offerId": str(o.id), "name": b.businessName,
            "type": b.type, "location": b.location.latlng(), "prices": prices, "capacityKg": cap,
            "receiveHours": b.receiveHours, "status": "cancelled" if b.id in cancelled else "confirmed",
            "minKg": o.minKg or 0, "windowStartH": hrs(o.deliveryWindowStart), "windowEndH": hrs(o.deliveryWindowEnd),
            "expiresH": hrs(o.validUntil), "excluded": excluded,
            "reliabilityBp": (link.reliabilityBp if link and link.reliabilityBp else settings.newBuyerReliabilityBp),
        })
        snapshot.append({
            "offerId": str(o.id), "buyerId": str(b.id), "buyerName": b.businessName, "pricesPerKg": prices,
            "remainingKg": o.remainingKg, "heldByThisCaseKg": held.get(o.id, 0),
            "validUntil": o.validUntil.isoformat(), "offerUpdatedAt": o.updatedAt.isoformat(),
            "buyerLocation": b.location.latlng(), "receiveHours": b.receiveHours, "minKg": o.minKg,
            "deliveryWindowStart": o.deliveryWindowStart.isoformat() if o.deliveryWindowStart else None,
            "deliveryWindowEnd": o.deliveryWindowEnd.isoformat() if o.deliveryWindowEnd else None,
            "paymentTermsDays": o.paymentTermsDays, "reliabilityBp": candidates[-1]["reliabilityBp"] if candidates else None,
            "excluded": candidates[-1]["excluded"] if candidates else None,
        })
    return candidates, snapshot


async def refresh_baseline(case: RescueCase, settings: CostSettings) -> None:
    """Re-read the mandi baseline at planning time and refuse a stale one: a 3-week-old price would make the
    "extra vs mandi" comparison false. Demo cases keep their seeded baseline."""
    from .prices import baseline_for
    value, source = await baseline_for(case.crop, settings)
    if value is None:
        if case.baselinePricePerKg is None or not case.isDemo:
            raise PlanError("baseline_missing", f"No {case.crop} price stored for {settings.baselineMarket}; sync prices", 409)
        return
    from datetime import datetime
    age_h = (utcnow() - datetime.fromisoformat(source["date"])).total_seconds() / 3600
    if age_h > settings.maxBaselineAgeHours:
        raise PlanError("baseline_stale", f"Latest {settings.baselineMarket} price is {age_h / 24:.1f} days old "
                                          f"(limit {settings.maxBaselineAgeHours:g} h); sync prices before planning", 409)
    if value != case.baselinePricePerKg or source != case.baselineSource:
        case.baselinePricePerKg, case.baselineSource = value, {**source, "ageHours": round(age_h, 1)}
        await RescueCase.get_pymongo_collection().update_one(
            {"_id": case.id}, {"$set": {"baselinePricePerKg": value, "baselineSource": case.baselineSource}})


async def verified_buyer_ids(fpo_id: PydanticObjectId | None) -> set[PydanticObjectId]:
    if fpo_id is None:
        return set()
    return {lk.buyerId for lk in await OrgBuyerLink.find(OrgBuyerLink.fpoId == fpo_id,
                                                          OrgBuyerLink.status == "verified").to_list()}


async def check_can_plan(case: RescueCase) -> None:
    """Gates that must pass before any plan is computed for a lot."""
    if case.fpoId is None:
        raise PlanError("fpo_required", "Join an FPO first: plans only use buyers an FPO has verified", 409)
    if case.status in ("cancelled", "expired", "rescued"):
        raise PlanError("case_closed", f"Case is {case.status}", 409)
    if case.verification and case.verification.status == "correction_requested":
        raise PlanError("correction_pending", "The FPO asked the farmer to correct this listing first", 409)
    fpo = await Fpo.get(case.fpoId)
    if fpo and fpo.settings.requireTriage:
        farmer = await Farmer.get(case.farmerId)
        if farmer is None or farmer.fpoId != case.fpoId or farmer.membershipStatus != "approved":
            raise PlanError("membership_pending", "The FPO has not approved this farmer's membership yet", 409)
        if case.triagedAt is None:
            raise PlanError("triage_pending", "FPO staff must confirm quantity, grade and deadline first", 409)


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


async def build_plan(case: RescueCase, trigger: Trigger = "initial", solver: str | None = None) -> RescuePlan:
    plan = await compute_plan(case, trigger, solver)
    return await save_plan(case, plan)


async def compute_plan(case: RescueCase, trigger: Trigger = "initial", solver: str | None = None) -> RescuePlan:
    """Run DARE on the current database state without saving (version is filled in by save_plan)."""
    inp = await planning_inputs(case, solver)
    return solve_inputs(case, inp, trigger)


async def planning_inputs(case: RescueCase, solver: str | None = None) -> dict:
    """Everything DARE needs for one lot, read from the database: gates, fresh baseline, residual quantities,
    verified offers, road distances and (CP-SAT) transport quotes. Shared by real plans and what-if runs."""
    if solver is None:
        from ..config import get_settings
        solver = get_settings().default_solver
    await check_can_plan(case)
    settings = await cost_settings_for(case)
    await refresh_baseline(case, settings)
    split = _grade_split(case)
    qty = await quantities.residual(case)
    if qty["residualKg"] <= 0:
        raise PlanError("nothing_to_plan", "Every kg of this lot is already picked up or delivered", 409)
    # Plan only the residual: kg on a truck or delivered are fixed facts, never re-planned.
    lot = {"crop": case.crop, "qtyKg": qty["residualKg"], "gradeSplit": split, "supply": qty["residual"],
           "location": case.location.latlng(), "hoursLeft": _hours_left(case)}
    candidates, offers_snapshot = await gather_candidates(case)
    costs = engine.CostParams(handlingPerKg=settings.handlingPerKg, transportBase=settings.transportBase,
                              transportPerKm=settings.transportPerKm, avgSpeedKmh=settings.avgSpeedKmh,
                              roadFactor=settings.roadFactor)
    trucks = engine.TruckParams(vehicleCapacityKg=settings.vehicleCapacityKg,
                                truckFixedCost=settings.truckFixedCost)
    distances, methods = await road_distances(lot["location"], candidates, costs)
    extra = {}
    if solver == "cpsat":
        from .transport import quotes_for
        quotes = await quotes_for(case, candidates, distances, settings)
        extra = {"quotes": quotes, "load_hours": settings.loadHours, "mandi_hours": settings.mandiTravelHours,
                 "loss_bp_per_hour": settings.transitLossBpPerHour,
                 "allow_estimates": not settings.requireQuotedTransport}
    return {"solver": solver, "settings": settings, "qty": qty, "lot": lot, "candidates": candidates,
            "offers": offers_snapshot, "costs": costs, "trucks": trucks, "distances": distances, "methods": methods,
            "extra": extra, "baseline": case.baselinePricePerKg}


def run_engine(inp: dict) -> dict:
    """Solve one set of planning inputs. CP-SAT results carry the independent validator's verdict."""
    distances = inp["distances"]
    return engine.solve(inp["lot"], inp["candidates"], inp["baseline"], inp["costs"], solver=inp["solver"],
                        trucks=inp["trucks"], km_of=lambda b: distances[b["offerId"]], **inp["extra"])


def solve_inputs(case: RescueCase, inp: dict, trigger: Trigger) -> RescuePlan:
    solver, settings, qty, lot = inp["solver"], inp["settings"], inp["qty"], inp["lot"]
    offers_snapshot, distances, methods, extra = inp["offers"], inp["distances"], inp["methods"], inp["extra"]
    result = run_engine(inp)
    if solver == "cpsat" and result["lines"] and not result["validation"]["ok"]:
        import logging
        logging.getLogger("harvest.plans").error("plan failed validation: %s", result["validation"])
        raise PlanError("plan_invalid", "The plan failed independent validation and was not shown", 500)
    return RescuePlan(
        caseId=case.id, version=1, trigger=trigger, solver=result.get("solver", "greedy"),
        inputsSnapshot={
            "computedAt": utcnow().isoformat(), "lot": lot, "costSettings": settings.model_dump(),
            "baselinePricePerKg": case.baselinePricePerKg, "baselineSource": case.baselineSource,
            "offers": offers_snapshot, "distancesKm": distances, "quantities": qty,
            "transportQuotes": extra.get("quotes", []),
            "distanceMethod": _method_label(methods, settings.roadFactor), "distanceMethods": methods,
        },
        lines=[PlanLine(
            buyerId=PydanticObjectId(ln["buyer"]["buyerId"]), offerId=PydanticObjectId(ln["buyer"]["offerId"]),
            buyerName=ln["buyer"]["name"], buyerType=ln["buyer"]["type"], km=ln["km"], travelH=ln["travelH"],
            items=[PlanItem(**i) for i in ln["items"]], kg=ln["kg"], gross=ln["gross"], costs=ln["costs"],
            net=ln["net"], trucks=ln.get("trucks"), truckCost=ln.get("truckCost"), netPaise=ln.get("netPaise"),
            transportBasis=ln.get("transportBasis"), vehicles=ln.get("vehicles", []),
            reliabilityBp=ln.get("reliabilityBp"),
        ) for ln in result["lines"]],
        rejected=[RejectedBuyer(buyerId=PydanticObjectId(r["buyer"]["buyerId"]), buyerName=r["buyer"]["name"],
                                reason=r["reason"]) for r in result["rejected"]],
        unallocatedKg=result["unallocated"], gross=result["gross"], costs=result["costs"], net=result["net"],
        baseline=result["baseline"], extra=result["extra"], upliftPct=result["upliftPct"],
        feasible=result["feasible"], isDemo=case.isDemo,
        mandiKg=result.get("mandiKg", 0), mandiValue=result.get("mandiValue", 0), netPaise=result.get("netPaise"),
        expectedNetPaise=result.get("expectedNetPaise"), baselinePaise=result.get("baselinePaise"),
        transportBasis=result.get("transportBasis"), validation=result.get("validation"),
        solverStats=result.get("solverStats"),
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
    # Conditional update: never move a closed case back to an open state.
    new_status = "plan_ready" if plan.feasible else "no_feasible_plan"
    await RescueCase.get_pymongo_collection().update_one(
        {"_id": case.id}, {"$set": {"activePlanId": plan.id, "updatedAt": utcnow()}})
    await RescueCase.get_pymongo_collection().update_one(
        {"_id": case.id, "status": {"$nin": ["in_transit", "rescued", "cancelled", "expired"]}},
        {"$set": {"status": new_status}})
    fresh = await RescueCase.get(case.id)
    case.activePlanId, case.status = fresh.activePlanId, fresh.status
    return plan


async def accept_plan(case: RescueCase, version: int) -> tuple[RescuePlan, list[Shipment]]:
    """Accept a plan version in ONE transaction: flip the plan, release the case's open (not yet picked up)
    loads from older plans, reserve capacity for every line and create the shipments. Either all of it
    happens or none of it does. Idempotent: accepting an accepted plan returns the same shipments."""

    settings = await cost_settings_for(case)

    async def tx(session):
        plan = await RescuePlan.find_one(RescuePlan.caseId == case.id, RescuePlan.version == version, session=session)
        if plan is None:
            raise TxAbort(PlanError("not_found", "Plan version not found", 404))
        if plan.status == "accepted":
            return plan, await Shipment.find(Shipment.planId == plan.id, session=session).to_list()
        current = await RescueCase.get(case.id, session=session)
        if plan.status == "superseded" or current.activePlanId != plan.id:
            raise TxAbort(PlanError("stale_plan", "A newer plan exists; review the latest version", 409))
        if current.status in ("cancelled", "expired", "rescued"):
            raise TxAbort(PlanError("case_closed", f"Case is {current.status}", 409))
        if not plan.feasible:
            raise TxAbort(PlanError("not_feasible", "No feasible recovery plan to accept", 409))
        now = utcnow()
        res = await RescuePlan.get_pymongo_collection().update_one(
            {"_id": plan.id, "status": "proposed"},
            {"$set": {"status": "accepted", "acceptedAt": now, "updatedAt": now}}, session=session)
        if res.modified_count == 0:
            raise TxAbort(PlanError("stale_plan", "Plan changed while accepting", 409))

        # Open loads from older plans: carry over identical ones (keeps the buyer's confirmation), release the rest.
        old = await Shipment.find({"caseId": case.id, "status": {"$in": list(quantities.OPEN_SHIPMENT)}},
                                  session=session).to_list()
        carried: dict[int, Shipment] = {}
        for s in old:
            idx = next((i for i, ln in enumerate(plan.lines) if i not in carried and ln.offerId == s.offerId
                        and _same_items(ln.items, s.items)), None)
            if idx is not None:
                await Shipment.get_pymongo_collection().update_one(
                    {"_id": s.id, "status": "assigned"}, {"$set": {"planId": plan.id, "updatedAt": now}}, session=session)
                s.planId = plan.id
                carried[idx] = s
            else:
                await _release(s, "superseded_by_new_plan", session)

        shipments: list[Shipment] = []
        for i, ln in enumerate(plan.lines):
            if i in carried:
                shipments.append(carried[i])
                continue
            ok = await BuyerOffer.get_pymongo_collection().update_one(
                {"_id": ln.offerId, "status": "open", "validUntil": {"$gt": now}, "remainingKg": {"$gte": ln.kg}},
                {"$inc": {"remainingKg": -ln.kg}, "$set": {"updatedAt": now}}, session=session)
            if ok.modified_count == 0:
                raise TxAbort(PlanError("capacity_changed",
                                        f"{ln.buyerName} no longer has {ln.kg:g} kg free; re-plan", 409))
            quote = next((v[2:] for v in ln.vehicles if v.startswith("q:")), None)
            s = Shipment(planId=plan.id, caseId=case.id, buyerId=ln.buyerId, offerId=ln.offerId, kg=ln.kg,
                         items=ln.items, pickupAt=now + timedelta(hours=1),
                         eta=now + timedelta(hours=1 + math.ceil(ln.travelH)), isDemo=case.isDemo,
                         confirmBy=now + timedelta(minutes=settings.buyerConfirmMinutes),
                         quoteId=PydanticObjectId(quote) if quote else None,
                         transportCostPaise=(sum(i.transportPaise or 0 for i in ln.items)
                                             if ln.transportBasis == "quoted" else None))
            await s.insert(session=session)
            shipments.append(s)
        await RescueCase.get_pymongo_collection().update_one(
            {"_id": case.id, "status": {"$nin": ["in_transit", "rescued", "cancelled", "expired"]}},
            {"$set": {"status": "accepted", "updatedAt": now}}, session=session)
        plan.status, plan.acceptedAt = "accepted", now
        return plan, shipments

    plan, shipments = await run_in_transaction(tx)
    fresh = await RescueCase.get(case.id)
    case.status = fresh.status
    return plan, shipments


def _same_items(a: list[PlanItem], b: list[PlanItem]) -> bool:
    key = lambda items: sorted((i.grade, round(i.kg, 3), round(i.price, 4)) for i in items)  # noqa: E731
    return key(a) == key(b)


async def _release(s: Shipment, reason: str, session=None) -> bool:
    """assigned → cancelled and give the capacity back, exactly once (conditional on the current status)."""
    res = await Shipment.get_pymongo_collection().update_one(
        {"_id": s.id, "status": "assigned"},
        {"$set": {"status": "cancelled", "cancelReason": reason, "updatedAt": utcnow()}}, session=session)
    if res.modified_count == 0:
        return False
    s.status, s.cancelReason = "cancelled", reason
    if s.offerId:
        await BuyerOffer.get_pymongo_collection().update_one(
            {"_id": s.offerId}, {"$inc": {"remainingKg": s.kg}, "$set": {"updatedAt": utcnow()}}, session=session)
    return True


async def buyer_cancel(shipment: Shipment, reason: str, solver: str | None = None) -> tuple[RescuePlan, bool]:
    """Buyer cancels a load that is not yet picked up → release capacity once → re-plan only the residual.

    Safe under retries and concurrency: the release is conditional on status "assigned", so a second
    cancel (double tap, retry, two devices) releases nothing and gets the current plan back."""

    async def tx(session):
        cur = await Shipment.get(shipment.id, session=session)
        if cur is None:
            raise TxAbort(PlanError("not_found", "Load not found", 404))
        if cur.status == "cancelled" and (cur.cancelReason or "").startswith("buyer:"):
            return False  # already cancelled by the buyer: idempotent
        if cur.status != "assigned":
            raise TxAbort(PlanError("not_cancellable",
                                    f"Load is {cur.status}; once picked up it can only be rejected at delivery or disputed",
                                    409))
        await _release(cur, f"buyer:{reason}"[:200], session)
        await RescueCase.get_pymongo_collection().update_one(
            {"_id": cur.caseId, "status": {"$in": ["accepted", "plan_ready"]}},
            {"$set": {"status": "searching", "updatedAt": utcnow()}}, session=session)
        return True

    changed = await run_in_transaction(tx)
    shipment.status = "cancelled"
    case = await RescueCase.get(shipment.caseId)
    if not changed and case.activePlanId:
        return await RescuePlan.get(case.activePlanId), False
    return await build_plan(case, trigger="buyer_cancelled", solver=solver), True

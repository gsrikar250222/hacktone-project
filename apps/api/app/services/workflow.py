"""Fulfilment workflow after a plan is accepted, as an explicit state machine.

    shipment:  assigned ──buyer confirms (app, or FPO by phone)──▶ assigned+confirmed ──FPO books truck──▶
               booked (still "assigned") ──FPO weighs at pickup──▶ picked_up ──buyer records receipt──▶
               delivered (handover awaiting farmer/FPO acknowledgement, dispute window open)
               ──farmer/FPO acknowledges, or window passes──▶ settled (ledger + payment due)
    side exits: assigned ─(not confirmed in time)─▶ lapsed  (capacity released, residual re-planned)
                assigned ─(buyer cancels)─▶ cancelled       (services/plans.py)
                picked_up ─(shortfall beyond tolerance or grade rejected)─▶ disputed ─FPO decides─▶ settled
                delivered ─(farmer/FPO disputes within the window)─▶ disputed

Every transition is a conditional update on the current status (so a duplicate or concurrent request cannot
apply it twice) and runs in a transaction with the follow-up outbox events.
"""
from __future__ import annotations

from datetime import timedelta

from beanie import PydanticObjectId

from ..models import (
    BuyerOffer,
    CostSettings,
    Dispute,
    RescueCase,
    Shipment,
    TransportQuote,
    utcnow,
)
from . import outbox, quantities
from .plans import PlanError, cost_settings_for
from .settlement import settle_shipment
from .tx import TxAbort, run_in_transaction

GRADES = ("A", "B", "C")
OPEN_CASE = ("draft", "searching", "plan_ready", "no_feasible_plan", "accepted")


def _err(code: str, msg: str, status: int = 409) -> TxAbort:
    return TxAbort(PlanError(code, msg, status))


def planned_kg(s: Shipment) -> dict[str, int]:
    out = dict.fromkeys(GRADES, 0)
    for i in s.items:
        out[i.grade] += int(round(i.kg))
    return out


def tolerance(kg: int, settings: CostSettings) -> int:
    return max(1, kg * settings.weightToleranceBp // 10_000)


async def _settings(case_id) -> CostSettings:
    case = await RescueCase.get(case_id)
    return await cost_settings_for(case)


async def _set(s_id, frm: list[str] | str, update: dict, session, extra: dict | None = None) -> bool:
    flt = {"_id": s_id, "status": {"$in": [frm] if isinstance(frm, str) else frm}, **(extra or {})}
    res = await Shipment.get_pymongo_collection().update_one(flt, {"$set": {**update, "updatedAt": utcnow()}},
                                                            session=session)
    return res.modified_count == 1


# ── Triage ────────────────────────────────────────────────────────────────
async def triage(case: RescueCase, actor, *, weighed_kg: int | None, grade: dict | None, hours_left: float | None,
                 note: str | None) -> RescueCase:
    from ..models import AiGrade
    if case.status not in OPEN_CASE:
        raise PlanError("case_closed", f"Case is {case.status}", 409)
    upd: dict = {"triagedAt": utcnow(), "triagedBy": actor, "updatedAt": utcnow()}
    changed = False
    if weighed_kg is not None:
        upd["qtyWeighedKg"] = weighed_kg
        changed = abs(weighed_kg - (case.qtyWeighedKg or case.qtyKg)) > 0.1 * (case.qtyWeighedKg or case.qtyKg)
    if grade is not None:
        prev = case.aiGrade
        upd["aiGrade"] = AiGrade(**grade, model="fpo_grader", confidence=1.0, notes=(note or "")[:200] or None,
                                 suggested={k: getattr(prev, k) for k in GRADES} if prev else None).model_dump()
        changed = True
    if hours_left is not None:
        upd["spoilageDeadline"] = utcnow() + timedelta(hours=hours_left)
        changed = True
    await RescueCase.get_pymongo_collection().update_one({"_id": case.id}, {"$set": upd})
    if changed and case.activePlanId:
        await outbox.enqueue("case.replan", {"caseId": str(case.id), "trigger": "quantity_changed", "fpoId": str(case.fpoId)},
                             f"replan:{case.id}:triage:{upd['triagedAt'].isoformat()}")
    return await RescueCase.get(case.id)


# ── Buyer confirmation ────────────────────────────────────────────────────
async def buyer_confirm(s: Shipment, actor, via: str) -> Shipment:
    async def tx(session):
        cur = await Shipment.get(s.id, session=session)
        if cur.buyerConfirmed and cur.status not in ("lapsed", "cancelled"):
            return cur
        ok = await _set(cur.id, "assigned", {"buyerConfirmed": True, "buyerConfirmedAt": utcnow(), "buyerConfirmedVia": via},
                        session, {"buyerConfirmed": False, "$or": [{"confirmBy": None}, {"confirmBy": {"$gt": utcnow()}}]})
        if not ok:
            raise _err("not_confirmable", f"Load is {cur.status}" + (" (confirmation window passed)" if
                                                                     cur.status == "assigned" else ""))
        return await Shipment.get(cur.id, session=session)

    return await run_in_transaction(tx)


async def lapse_unconfirmed(now=None) -> int:
    """Allocations the buyer did not confirm in time give their capacity back; the residual is re-planned."""
    now = now or utcnow()
    n = 0
    for s in await Shipment.find({"status": "assigned", "buyerConfirmed": False, "confirmBy": {"$lt": now}}).to_list():
        async def tx(session, s=s):
            ok = await _set(s.id, "assigned", {"status": "lapsed", "cancelReason": "not confirmed in time"}, session,
                            {"buyerConfirmed": False})
            if not ok:
                return False
            if s.offerId:
                await BuyerOffer.get_pymongo_collection().update_one(
                    {"_id": s.offerId}, {"$inc": {"remainingKg": s.kg}, "$set": {"updatedAt": utcnow()}}, session=session)
            case = await RescueCase.get(s.caseId, session=session)
            await outbox.enqueue("case.replan", {"caseId": str(s.caseId), "trigger": "allocation_lapsed",
                                                 "fpoId": str(case.fpoId) if case.fpoId else None},
                                 f"replan:{s.caseId}:lapse:{case.activePlanId}", session=session)  # one re-plan per batch
            return True
        n += int(await run_in_transaction(tx))
    return n


# ── Truck booking and pickup ──────────────────────────────────────────────
def planned_transport_paise(s: Shipment) -> int:
    if s.transportCostPaise is not None:
        return s.transportCostPaise
    from .ledger import to_paise
    return sum(i.transportPaise if i.transportPaise is not None else to_paise(i.transport) for i in s.items)


async def book(s: Shipment, actor, *, vehicle_no: str, driver_phone: str, quote_id: PydanticObjectId | None,
               trip_cost_paise: int | None) -> Shipment:
    case = await RescueCase.get(s.caseId)
    q = None
    if quote_id:
        q = await TransportQuote.find_one({"_id": quote_id, "fpoId": case.fpoId, "status": "open",
                                           "validUntil": {"$gt": utcnow()}})
        if q is None:
            raise PlanError("quote_invalid", "Transport quote not found, withdrawn or expired", 409)
    planned = planned_transport_paise(s)
    if trip_cost_paise is not None and trip_cost_paise > planned * 105 // 100 + 100:
        raise PlanError("transport_cost_changed",
                        f"Truck now costs ₹{trip_cost_paise / 100:,.0f}, plan assumed ₹{planned / 100:,.0f}; "
                        "re-plan so the farmer can approve the new net", 409)

    async def tx(session):
        cur = await Shipment.get(s.id, session=session)
        if not cur.buyerConfirmed:
            raise _err("buyer_not_confirmed", "The buyer has not confirmed this load yet")
        upd = {"vehicleNo": vehicle_no, "driverPhone": driver_phone, "bookedAt": utcnow(), "bookedBy": actor}
        if quote_id:
            upd["quoteId"] = quote_id
            if q.transporterId:  # a quote from the transporter portal: the trip goes to that transporter
                upd["transporterId"], upd["transporterAcceptedAt"] = q.transporterId, None
        if trip_cost_paise is not None:
            upd["transportCostPaise"] = trip_cost_paise
        if not await _set(cur.id, "assigned", upd, session):
            raise _err("not_bookable", f"Load is {cur.status}")
        return await Shipment.get(cur.id, session=session)

    return await run_in_transaction(tx)


async def pickup(s: Shipment, actor, *, weighed: dict[str, int], photos: list[str], vehicle_no: str | None,
                 driver_phone: str | None, track_point=None) -> Shipment:
    settings = await _settings(s.caseId)
    plan_kg = planned_kg(s)
    for g in GRADES:
        w = int(weighed.get(g, 0))
        if w < 0:
            raise PlanError("bad_weight", "Weights cannot be negative", 422)
        if w > plan_kg[g] + tolerance(plan_kg[g], settings):
            raise PlanError("over_weight", f"Grade {g}: {w} kg weighed but the buyer agreed to {plan_kg[g]} kg", 422)
    total_w = sum(int(weighed.get(g, 0)) for g in GRADES)
    if total_w <= 0:
        raise PlanError("bad_weight", "Weigh the load before pickup", 422)

    async def tx(session):
        cur = await Shipment.get(s.id, session=session)
        if not cur.buyerConfirmed:
            raise _err("buyer_not_confirmed", "The buyer has not confirmed this load yet")
        vno, dph = vehicle_no or cur.vehicleNo, driver_phone or cur.driverPhone
        if not vno:
            raise _err("not_booked", "Book the truck (vehicle number and driver) before pickup")
        upd = {"status": "picked_up", "pickupWeighed": {g: int(weighed.get(g, 0)) for g in GRADES},
               "pickupWeighedBy": actor, "pickupPhotos": photos, "vehicleNo": vno, "driverPhone": dph}
        if track_point is not None:
            upd["tracking"] = [*[t.model_dump() for t in cur.tracking], track_point.model_dump()]
        if not await _set(cur.id, "assigned", upd, session):
            raise _err("not_pickable", f"Load is {cur.status}")
        await RescueCase.get_pymongo_collection().update_one(
            {"_id": cur.caseId, "status": {"$in": ["accepted", "searching", "plan_ready", "in_transit"]}},
            {"$set": {"status": "in_transit", "updatedAt": utcnow()}}, session=session)
        if total_w < sum(plan_kg.values()) - tolerance(sum(plan_kg.values()), settings):
            case = await RescueCase.get(cur.caseId, session=session)
            await outbox.enqueue("case.replan", {"caseId": str(cur.caseId), "trigger": "quantity_changed",
                                                 "fpoId": str(case.fpoId) if case.fpoId else None},
                                 f"replan:{cur.caseId}:pickup:{cur.id}", session=session)
        return await Shipment.get(cur.id, session=session)

    return await run_in_transaction(tx)


# ── Delivery, two-party handover, disputes ────────────────────────────────
def spread(total: int, over: dict[str, int]) -> dict[str, int]:
    base = sum(over.values())
    if base == 0 or total <= 0:
        return dict.fromkeys(GRADES, 0)
    total = min(total, base)
    raw = {g: over.get(g, 0) * total / base for g in GRADES}
    out = {g: int(raw[g]) for g in GRADES}
    for g in sorted(GRADES, key=lambda g: raw[g] - out[g], reverse=True)[: total - sum(out.values())]:
        out[g] += 1
    return out


async def deliver(s: Shipment, buyer_user, *, received: dict[str, int] | None, received_total: int | None,
                  grade_ok: bool, photos: list[str], note: str | None) -> tuple[Shipment, Dispute | None]:
    settings = await _settings(s.caseId)
    weighed = s.pickupWeighed or planned_kg(s)
    rec = {g: int((received or {}).get(g, 0)) for g in GRADES} if received is not None else spread(received_total or 0, weighed)
    for g in GRADES:
        if rec[g] < 0 or rec[g] > weighed.get(g, 0):
            raise PlanError("bad_weight", f"Grade {g}: received {rec[g]} kg but {weighed.get(g, 0)} kg were loaded", 422)
    short = any(rec[g] < weighed.get(g, 0) - tolerance(weighed.get(g, 0), settings) for g in GRADES if weighed.get(g, 0))
    now = utcnow()
    handover = {"buyerReceivedKg": rec, "buyerGradeOk": grade_ok, "buyerAt": now, "buyerBy": str(buyer_user),
                "buyerNote": note, "buyerPhotos": photos, "windowEndsAt": now + timedelta(hours=settings.disputeWindowHours),
                "status": "disputed" if (short or not grade_ok) else "awaiting_ack"}

    async def tx(session):
        cur = await Shipment.get(s.id, session=session)
        new = "disputed" if handover["status"] == "disputed" else "delivered"
        from ..models import DeliveryProof
        proof = DeliveryProof(photos=photos, receivedKg=sum(rec.values()), gradeOk=grade_ok, note=note).model_dump()
        if not await _set(cur.id, "picked_up", {"status": new, "handover": handover, "deliveryProof": proof}, session):
            raise _err("not_deliverable", f"Load is {cur.status}" + (" (it must be picked up and weighed first)"
                                                                     if cur.status == "assigned" else ""))
        case = await RescueCase.get(cur.caseId, session=session)
        d = None
        if new == "disputed":
            d = Dispute(shipmentId=cur.id, caseId=cur.caseId, fpoId=case.fpoId, raisedBy=buyer_user, raisedByRole="buyer",
                        reason="grade" if not grade_ok else "short_weight", note=note, buyerReceivedKg=rec,
                        pickupWeighedKg=weighed, evidence=photos, deadline=now + timedelta(hours=48), isDemo=cur.isDemo)
            await d.insert(session=session)
            await outbox.enqueue("fpo.alert", {"fpoId": str(case.fpoId), "title": "Delivery disputed",
                                               "body": f"{case.caseNo}: buyer received {sum(rec.values())} of "
                                                       f"{sum(weighed.values())} kg"}, f"alert:dispute:{d.id}",
                                 session=session)
        return await Shipment.get(cur.id, session=session), d

    return await run_in_transaction(tx)


async def _close_if_done(case_id, session) -> None:
    open_ = await Shipment.find({"caseId": case_id, "status": {"$in": ["assigned", "picked_up", "disputed"]}},
                                session=session).count()
    awaiting = await Shipment.find({"caseId": case_id, "status": "delivered", "handover.status": "awaiting_ack"},
                                   session=session).count()
    res = await quantities.residual(await RescueCase.get(case_id, session=session), session=session)
    if open_ == 0 and awaiting == 0 and res["frozenKg"] > 0:
        await RescueCase.get_pymongo_collection().update_one(
            {"_id": case_id, "status": {"$in": ["in_transit", "accepted"]}},
            {"$set": {"status": "rescued", "updatedAt": utcnow()}}, session=session)


async def acknowledge(s: Shipment, actor, role: str, *, auto: bool = False):
    """The farmer (or FPO staff for the farmer) agrees with the buyer's receipt → settle it."""
    async def tx(session):
        cur = await Shipment.get(s.id, session=session)
        if cur.handover and cur.handover.get("status") in ("acknowledged", "auto_acknowledged", "decided"):
            return cur, None
        ok = await _set(cur.id, "delivered", {"handover.status": "auto_acknowledged" if auto else "acknowledged",
                                              "handover.ackAt": utcnow(), "handover.ackBy": str(actor) if actor else None,
                                              "handover.ackRole": role},
                        session, {"handover.status": "awaiting_ack"})
        if not ok:
            raise _err("not_acknowledgeable", f"Load is {cur.status}")
        pay = await settle_shipment(cur, cur.handover["buyerReceivedKg"], actor=actor, actor_role=role,
                                    reason="auto-acknowledged after dispute window" if auto else "both parties agreed",
                                    session=session)
        await _close_if_done(cur.caseId, session)
        return await Shipment.get(cur.id, session=session), pay

    return await run_in_transaction(tx)


async def open_dispute(s: Shipment, actor, role: str, *, reason: str, note: str | None, evidence: list[str]) -> Dispute:
    async def tx(session):
        cur = await Shipment.get(s.id, session=session)
        now = utcnow()
        if cur.status == "delivered" and cur.handover and cur.handover.get("status") == "awaiting_ack":
            ends = cur.handover["windowEndsAt"]
            if ends.tzinfo is None:
                from datetime import UTC
                ends = ends.replace(tzinfo=UTC)
            if now > ends:
                raise _err("window_closed", "The dispute window has closed")
            ok = await _set(cur.id, "delivered", {"status": "disputed", "handover.status": "disputed"}, session,
                            {"handover.status": "awaiting_ack"})
        elif cur.status == "picked_up" and reason == "not_delivered" and role != "buyer":
            ok = await _set(cur.id, "picked_up", {"status": "disputed"}, session)
        else:
            raise _err("not_disputable", f"Load is {cur.status}")
        if not ok:
            raise _err("not_disputable", "Load changed; retry")
        case = await RescueCase.get(cur.caseId, session=session)
        d = Dispute(shipmentId=cur.id, caseId=cur.caseId, fpoId=case.fpoId, raisedBy=actor, raisedByRole=role,
                    reason=reason, note=note, buyerReceivedKg=(cur.handover or {}).get("buyerReceivedKg"),
                    pickupWeighedKg=cur.pickupWeighed, evidence=evidence, deadline=now + timedelta(hours=48),
                    isDemo=cur.isDemo)
        await d.insert(session=session)
        await outbox.enqueue("fpo.alert", {"fpoId": str(case.fpoId), "title": "Delivery disputed",
                                           "body": f"{case.caseNo}: {reason.replace('_', ' ')} raised by {role}"},
                             f"alert:dispute:{d.id}", session=session)
        return d

    return await run_in_transaction(tx)


async def decide(d: Dispute, actor, role: str, *, accepted: dict[str, int], note: str):
    """FPO decides what was accepted; that, and only that, is settled."""
    async def tx(session):
        cur = await Dispute.get(d.id, session=session)
        s = await Shipment.get(cur.shipmentId, session=session)
        loaded = s.pickupWeighed or planned_kg(s)
        acc = {g: int(accepted.get(g, 0)) for g in GRADES}
        if any(acc[g] < 0 or acc[g] > loaded.get(g, 0) for g in GRADES):
            raise _err("bad_weight", "Accepted kg must be between 0 and the kg loaded at pickup", 422)
        res = await Dispute.get_pymongo_collection().update_one(
            {"_id": cur.id, "status": "open"},
            {"$set": {"status": "decided", "updatedAt": utcnow(),
                      "decision": {"acceptedKg": acc, "note": note, "decidedBy": actor, "decidedAt": utcnow()}}},
            session=session)
        if res.modified_count == 0:
            raise _err("already_decided", f"Dispute is {cur.status}")
        await _set(s.id, ["disputed"], {"status": "delivered" if sum(acc.values()) else "rejected_at_delivery",
                                        "handover.status": "decided", "handover.decidedAt": utcnow()}, session)
        pay = await settle_shipment(s, acc, actor=actor, actor_role=role, reason=f"dispute decided: {note}"[:120],
                                    session=session)
        await _close_if_done(s.caseId, session)
        return pay

    return await run_in_transaction(tx)


# ── Periodic jobs (worker) ────────────────────────────────────────────────
async def auto_acknowledge(now=None) -> int:
    now = now or utcnow()
    n = 0
    for s in await Shipment.find({"status": "delivered", "handover.status": "awaiting_ack",
                                  "handover.windowEndsAt": {"$lt": now}}).to_list():
        try:
            await acknowledge(s, None, "system", auto=True)
            n += 1
        except PlanError:
            pass
    return n


async def expire_offers(now=None) -> int:
    now = now or utcnow()
    res = await BuyerOffer.get_pymongo_collection().update_many(
        {"status": {"$in": ["open", "paused"]}, "validUntil": {"$lt": now}}, {"$set": {"status": "expired", "updatedAt": now}})
    await TransportQuote.get_pymongo_collection().update_many(
        {"status": "open", "validUntil": {"$lt": now}}, {"$set": {"status": "expired", "updatedAt": now}})
    return res.modified_count


async def expire_cases(now=None) -> int:
    """Lots whose spoilage deadline passed with nothing on a truck: expired, capacity released, FPO alerted."""
    now = now or utcnow()
    n = 0
    for c in await RescueCase.find({"status": {"$in": list(OPEN_CASE)}, "spoilageDeadline": {"$lt": now}}).to_list():
        async def tx(session, c=c):
            moving = await Shipment.find({"caseId": c.id, "status": {"$in": list(quantities.FROZEN_SHIPMENT)}},
                                         session=session).count()
            if moving:
                return False
            res = await RescueCase.get_pymongo_collection().update_one(
                {"_id": c.id, "status": {"$in": list(OPEN_CASE)}},
                {"$set": {"status": "expired", "expiredAt": now, "updatedAt": now}}, session=session)
            if res.modified_count == 0:
                return False
            from .plans import _release
            for s in await Shipment.find({"caseId": c.id, "status": "assigned"}, session=session).to_list():
                await _release(s, "case_expired", session)
            await outbox.enqueue("fpo.alert", {"fpoId": str(c.fpoId) if c.fpoId else None, "title": "Lot expired",
                                               "body": f"{c.caseNo}: spoilage deadline passed without a truck"},
                                 f"alert:expired:{c.id}", session=session)
            return True
        n += int(await run_in_transaction(tx))
    return n


async def run_periodic() -> dict:
    return {"offersExpired": await expire_offers(), "lapsed": await lapse_unconfirmed(),
            "casesExpired": await expire_cases(), "autoAcknowledged": await auto_acknowledge(),
            "outbox": await outbox.process()}


# ── Outbox handlers ───────────────────────────────────────────────────────
@outbox.handler("case.replan")
async def _replan(p: dict) -> None:
    from .events import on_plan
    from .plans import build_plan
    case = await RescueCase.get(PydanticObjectId(p["caseId"]))
    if case is None or case.status in ("cancelled", "expired", "rescued"):
        return
    res = await quantities.residual(case)
    if res["residualKg"] <= 0:
        return
    settings = await cost_settings_for(case)
    if case.autoReplanRounds >= settings.maxAutoReplanRounds:
        await RescueCase.get_pymongo_collection().update_one(
            {"_id": case.id}, {"$set": {"needsFpoAttention": f"{case.autoReplanRounds} automatic re-plans; call buyers"}})
        await _fpo_alert({"fpoId": str(case.fpoId), "title": "Lot needs a person",
                          "body": f"{case.caseNo}: automatic re-planning stopped after {case.autoReplanRounds} rounds"})
        return
    await RescueCase.get_pymongo_collection().update_one({"_id": case.id}, {"$inc": {"autoReplanRounds": 1}})
    previous = None
    if case.activePlanId:
        from ..models import RescuePlan
        previous = await RescuePlan.get(case.activePlanId)
    try:
        plan = await build_plan(case, trigger=p.get("trigger", "manual"))
    except PlanError as e:
        if e.status >= 500:
            raise
        await RescueCase.get_pymongo_collection().update_one({"_id": case.id}, {"$set": {"needsFpoAttention": str(e)[:200]}})
        return
    await on_plan(await RescueCase.get(case.id), plan, previous)


@outbox.handler("fpo.alert")
async def _fpo_alert(p: dict) -> None:
    from ..models import User
    from .notify import notify
    if not p.get("fpoId") or p["fpoId"] == "None":
        return
    for u in await User.find({"role": {"$in": ["fpo_admin", "fpo_staff"]}, "fpoId": PydanticObjectId(p["fpoId"])}).to_list():
        await notify(u.id, "fpo.alert", p["title"], p["body"], {})

"""Farmer performance analytics: earnings and participation from real records, plus a transparent guidance
score. The score is shown to the farmer and to their FPO to guide support. It is never used by the planner,
never shown to buyers and never used to block, rank or penalise anyone.

Score = Σ weight × component points over the components that have data (weights re-normalised):
  rescue rate        30   rescued lots ÷ lots whose outcome is known
  listing accuracy   25   100 − average % gap between reported kg and kg weighed at pickup (FPO scale)
  responsiveness     20   hours from plan to the farmer's acceptance: ≤ 2 h → 100, ≥ 24 h → 0, linear between
  participation      15   months with a reported lot in the last 6 months ÷ 6
  payment follow-up  10   settled payments the farmer confirmed (or disputed) ÷ settled payments
"""
from __future__ import annotations

from datetime import timedelta

from ..models import AuditLog, Farmer, Payment, RescueCase, RescuePlan, Shipment, User, utcnow
from . import ledger, money_view

WEIGHTS = {"rescueRate": 30, "listingAccuracy": 25, "responsiveness": 20, "participation": 15, "paymentFollowUp": 10}
DECIDED = ("rescued", "no_feasible_plan", "expired", "cancelled")
DISCLAIMER = ("Guidance only, from your own records. Never used to choose buyers, set prices or penalise anyone.")


def responsiveness_points(hours: float) -> float:
    if hours <= 2:
        return 100.0
    if hours >= 24:
        return 0.0
    return round(100 * (24 - hours) / 22, 1)


def score(components: dict[str, float | None]) -> dict:
    have = {k: v for k, v in components.items() if v is not None}
    if not have:
        return {"score": None, "parts": [], "note": "Not enough records yet"}
    wsum = sum(WEIGHTS[k] for k in have)
    parts = [{"component": k, "points": round(v, 1), "weight": WEIGHTS[k],
              "contribution": round(v * WEIGHTS[k] / wsum, 1)} for k, v in have.items()]
    missing = [k for k in WEIGHTS if k not in have]
    return {"score": round(sum(p["contribution"] for p in parts)), "parts": parts, "missing": missing,
            "note": "Weights re-scaled over components with data" if missing else None}


async def farmer_metrics(farmer: Farmer) -> dict:
    now = utcnow()
    cases = await RescueCase.find(RescueCase.farmerId == farmer.id).to_list()
    ids = [c.id for c in cases]
    rescued = sum(1 for c in cases if c.status == "rescued")
    decided = sum(1 for c in cases if c.status in DECIDED)

    sett = await money_view.settlements({"caseId": {"$in": ids}}) if ids else {"byShipment": {}, "totals": {
        "grossPaise": 0, "farmerNetPaise": 0, "transportPaise": 0, "commissionPaise": 0}}
    from beanie import PydanticObjectId
    kg = await money_view.accepted_kg([PydanticObjectId(s) for s in sett["byShipment"] if s != "None"])
    pays = await Payment.find({"farmerId": farmer.id, "settlementJournalId": {"$ne": None}}).to_list()
    received = sum(p.receivedPaise for p in pays)
    followed = sum(1 for p in pays if p.status in ("paid", "disputed"))

    # extra vs the mandi baseline each plan stored (actual kg × plan baseline)
    ships = {str(s.id): s for s in await Shipment.find({"caseId": {"$in": ids}}).to_list()} if ids else {}
    plans = {p.id: p for p in await RescuePlan.find({"caseId": {"$in": ids}}).to_list()} if ids else {}
    extra = 0
    for sid, row in sett["byShipment"].items():
        s = ships.get(sid)
        p = plans.get(s.planId) if s else None
        lot_kg = (p.inputsSnapshot.get("lot") or {}).get("qtyKg") if p else None
        if p and lot_kg:
            extra += row["farmerNetPaise"] - ledger.to_paise(p.baseline / lot_kg) * kg.get(sid, 0)

    weighed = [c for c in cases if c.qtyWeighedKg is not None and c.qtyKg > 0]
    gaps = [abs(c.qtyWeighedKg - c.qtyKg) / c.qtyKg * 100 for c in weighed]
    accuracy = max(0.0, 100 - sum(gaps) / len(gaps)) if gaps else None
    corrections = await AuditLog.find({"entity": "rescue_cases", "action": "case.request_correction",
                                       "entityId": {"$in": [str(i) for i in ids]}}).count() if ids else 0

    accept_hours = []
    for p in plans.values():
        if p.status == "accepted" and p.acceptedAt:
            accept_hours.append((p.acceptedAt - p.createdAt).total_seconds() / 3600)
    avg_accept = sum(accept_hours) / len(accept_hours) if accept_hours else None

    since = now - timedelta(days=183)
    months = {c.createdAt.strftime("%Y-%m") for c in cases if c.createdAt >= since}
    comps = {
        "rescueRate": rescued / decided * 100 if decided else None,
        "listingAccuracy": accuracy,
        "responsiveness": responsiveness_points(avg_accept) if avg_accept is not None else None,
        "participation": min(len(months), 6) / 6 * 100 if cases else None,
        "paymentFollowUp": followed / len(pays) * 100 if pays else None,
    }
    user = await User.get(farmer.userId)
    return {
        "farmerId": str(farmer.id), "name": user.name if user else None, "village": farmer.village,
        "membershipStatus": farmer.membershipStatus,
        "lots": {"reported": len(cases), "rescued": rescued, "decided": decided,
                 "open": len(cases) - decided, "noPlan": sum(1 for c in cases if c.status == "no_feasible_plan")},
        "earnings": {"label": "Actual (ledger)", "settledNetPaise": sett["totals"]["farmerNetPaise"],
                     "salesGrossPaise": sett["totals"]["grossPaise"], "receivedPaise": received,
                     "kgSold": sum(kg.values()), "extraVsMandiPaise": extra},
        "listing": {"weighedLots": len(weighed), "avgGapPct": round(sum(gaps) / len(gaps), 1) if gaps else None,
                    "correctionsRequested": corrections},
        "responsiveness": {"avgHoursToAccept": round(avg_accept, 1) if avg_accept is not None else None,
                           "acceptedPlans": len(accept_hours)},
        "participation": {"activeMonthsLast6": len(months)},
        "payments": {"settled": len(pays), "followedUp": followed},
        "score": score(comps), "disclaimer": DISCLAIMER,
    }

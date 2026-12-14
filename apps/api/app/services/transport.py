"""Transport quotes for the planner.

FPO staff record real per-trip quotes from transporters (phone, written or rate card) with a validity time.
Each quote becomes a vehicle option for CP-SAT: its stops are this FPO's verified buyers in route order, so one
truck can serve several buyers (shared route). Buyers without a valid quote get a per-kg estimate from the
FPO's rate formula, labelled "estimate" on the plan, unless the FPO requires quoted transport, in which case
such buyers are left out with that reason.
"""
from __future__ import annotations

from ..models import TransportQuote, utcnow


async def quotes_for(case, candidates, distances, settings) -> list[dict]:
    if case.fpoId is None:
        return []
    now = utcnow()
    by_buyer: dict[str, list[str]] = {}
    for c in candidates:
        by_buyer.setdefault(c["buyerId"], []).append(c["offerId"])
    out = []
    for q in await TransportQuote.find({"fpoId": case.fpoId, "status": "open", "validFrom": {"$lte": now},
                                        "validUntil": {"$gt": now}}).to_list():
        stops, hours, kms = [], [], []
        for i, b in enumerate(q.stops):
            for oid in by_buyer.get(str(b), []):
                stops.append(oid)
                hours.append(q.hoursToStop[i])
                kms.append(q.kmToStop[i] if i < len(q.kmToStop) else distances.get(oid))
        if not stops:
            continue
        out.append({"id": f"q:{q.id}", "quoteId": str(q.id), "stops": stops, "hoursToStop": hours, "kmToStop": kms,
                    "capacityKg": q.capacityKg, "tripCostPaise": q.tripCostPaise, "maxTrips": q.maxTrips,
                    "expiresH": round((q.validUntil - now).total_seconds() / 3600, 3),
                    "transporterId": str(q.transporterId) if q.transporterId else None,
                    "transporterName": q.transporterName, "source": q.source})
    return out

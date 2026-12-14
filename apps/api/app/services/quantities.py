"""Lot quantity accounting: reported → weighed → frozen (picked up / delivered) → residual.

The optimizer may only re-plan the residual. Kilograms already on a truck or delivered are facts, not
decisions, so a buyer cancellation or a new offer can never move them again.
"""
from __future__ import annotations

from ..engine.greedy import grade_quantities
from ..models import RescueCase, Shipment

# Shipments whose kilograms have physically left the farm.
FROZEN_SHIPMENT = ("picked_up", "delivered", "rejected_at_delivery", "disputed")
# Shipments that hold buyer capacity but can still be re-planned (nothing loaded yet).
OPEN_SHIPMENT = ("assigned",)
GRADES = ("A", "B", "C")


def base_quantity(case: RescueCase) -> int:
    """Weighed kg once FPO staff weighed the lot, otherwise the farmer's reported kg (whole kg)."""
    return int(case.qtyWeighedKg if case.qtyWeighedKg is not None else round(case.qtyKg))


def grade_supply(case: RescueCase) -> dict[str, int]:
    if case.aiGrade is None:
        return {"A": 0, "B": 0, "C": base_quantity(case)}
    g = case.aiGrade
    q = grade_quantities(base_quantity(case), {"A": g.A, "B": g.B, "C": g.C})
    return {k: int(v) for k, v in q.items()}


def shipment_grade_kg(s: Shipment) -> dict[str, int]:
    """kg per grade a shipment carries: the weighed figures at pickup when present, else the planned items."""
    out = dict.fromkeys(GRADES, 0)
    weighed = getattr(s, "pickupWeighed", None)
    if weighed:
        for g in GRADES:
            out[g] += int(weighed.get(g, 0))
        return out
    for i in s.items:
        out[i.grade] += int(round(i.kg))
    return out


async def residual(case: RescueCase, session=None) -> dict:
    """{supply, frozen, residual (per grade), frozenKg, residualKg, frozenShipments}."""
    supply = grade_supply(case)
    frozen = dict.fromkeys(GRADES, 0)
    frozen_ids = []
    async for s in Shipment.find({"caseId": case.id, "status": {"$in": list(FROZEN_SHIPMENT)}}, session=session):
        frozen_ids.append(str(s.id))
        for g, kg in shipment_grade_kg(s).items():
            frozen[g] += kg
    res = {g: max(supply[g] - frozen[g], 0) for g in GRADES}
    return {"supply": supply, "frozen": frozen, "residual": res, "frozenKg": sum(frozen.values()),
            "residualKg": sum(res.values()), "frozenShipments": frozen_ids}

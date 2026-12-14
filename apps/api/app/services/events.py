"""Domain events: the realtime pushes + notifications that follow each state change."""
from __future__ import annotations

from ..models import Buyer, BuyerOffer, Farmer, RescueCase, RescuePlan, Shipment
from ..realtime import _case_rooms, emit, publish_plan
from .notify import notify


async def farmer_user_id(case: RescueCase):
    f = await Farmer.get(case.farmerId)
    return f.userId if f else None


async def on_plan(case: RescueCase, plan: RescuePlan, previous: RescuePlan | None = None) -> None:
    await publish_plan(case, plan, previous)
    if plan.trigger == "buyer_cancelled":
        title, body = "A buyer cancelled", (f"New plan ready: ₹{plan.net:,.0f}" if plan.feasible else "No feasible recovery plan")
    elif plan.trigger == "new_offer":
        title, body = "Better plan found", f"A new buyer offer raises your income to ₹{plan.net:,.0f}"
    else:
        return
    await notify(await farmer_user_id(case), f"plan.{plan.trigger}", title, body,
                 {"caseId": str(case.id), "version": plan.version})


async def on_accept(case: RescueCase, ships: list[Shipment]) -> None:
    for s in ships:
        b = await Buyer.get(s.buyerId)
        await emit([f"buyer:{s.buyerId}"], "shipment.updated",
                   {"shipmentId": str(s.id), "caseId": str(case.id), "caseNo": case.caseNo, "status": s.status, "kg": s.kg})
        if b:
            await notify(b.userId, "load.new", "New load assigned", f"{case.caseNo}: {s.kg:g} kg {case.crop}",
                         {"shipmentId": str(s.id)},
                         whatsapp=("new_load", [case.caseNo, f"{s.kg:g}", case.crop]))


async def on_buyer_cancel(case: RescueCase, ship: Shipment, buyer: Buyer, reason: str) -> None:
    await emit(await _case_rooms(case), "buyer.cancelled",
               {"caseId": str(case.id), "caseNo": case.caseNo, "shipmentId": str(ship.id), "buyerName": buyer.businessName,
                "reason": reason})


async def on_shipment(case: RescueCase, ship: Shipment) -> None:
    data = {"shipmentId": str(ship.id), "caseId": str(case.id), "caseNo": case.caseNo, "status": ship.status, "kg": ship.kg}
    await emit([*await _case_rooms(case), f"buyer:{ship.buyerId}"], "shipment.updated", data)
    if ship.status in ("delivered", "rejected_at_delivery", "picked_up"):
        await notify(await farmer_user_id(case), f"shipment.{ship.status}", "Delivery update",
                     f"{case.caseNo}: {ship.status.replace('_', ' ')}", {"caseId": str(case.id)})


async def on_offer(offer: BuyerOffer, buyer: Buyer) -> None:
    # Only the offering buyer and admins: other buyers must not see a competitor's capacity.
    await emit([f"buyer:{buyer.id}", "admin"], "offer.created", {"offerId": str(offer.id), "buyerId": str(buyer.id),
                                                      "crop": offer.crop, "capacityKg": offer.capacityKg})

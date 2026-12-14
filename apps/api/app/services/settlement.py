"""Turn an accepted delivery into money records: the sale_settlement journal + the payment due.

Called once a delivery is final (Phase 4: both parties signed off, or the FPO decided a dispute). Runs
inside the caller's transaction. Re-settling a shipment (a dispute decided after settlement) reverses the
previous settlement journal and posts a new version, so history is never edited.
"""
from __future__ import annotations

from datetime import timedelta

from ..models import (
    BuyerOffer,
    Fpo,
    LedgerJournal,
    OrgBuyerLink,
    Payment,
    RescueCase,
    RescuePlan,
    Shipment,
    utcnow,
)
from . import ledger

GRADES = ("A", "B", "C")


def split_received(items, received_kg: int) -> dict[str, int]:
    """Spread a total received kg over the shipment's grades in proportion to what was loaded
    (largest-remainder, so the parts add up exactly)."""
    loaded = {g: 0 for g in GRADES}
    for i in items:
        loaded[i.grade] += int(round(i.kg))
    total = sum(loaded.values())
    if total == 0 or received_kg <= 0:
        return dict.fromkeys(GRADES, 0)
    received_kg = min(received_kg, total)
    raw = {g: loaded[g] * received_kg / total for g in GRADES}
    out = {g: int(raw[g]) for g in GRADES}
    rest = received_kg - sum(out.values())
    for g in sorted(GRADES, key=lambda g: raw[g] - out[g], reverse=True)[:rest]:
        out[g] += 1
    return out


def amounts(ship: Shipment, accepted: dict[str, int], baseline_per_kg: float, commission_bp: int) -> dict:
    """Integer paise for one shipment: gross from the offer prices × accepted kg; transport and truck cost
    for the kg actually loaded (the truck ran either way); commission only on uplift over the mandi."""
    price = {i.grade: ledger.to_paise(i.price) for i in ship.items}
    gross = sum(price.get(g, 0) * kg for g, kg in accepted.items())
    transport = (ship.transportCostPaise if ship.transportCostPaise is not None
                 else sum(ledger.to_paise(i.transport) for i in ship.items))
    handling = sum(ledger.to_paise(i.handling) for i in ship.items)
    mandi_value = ledger.to_paise(baseline_per_kg) * sum(accepted.values())
    commission = ledger.commission_paise(gross, transport, handling, mandi_value, commission_bp)
    return {"grossPaise": gross, "transportPaise": transport, "handlingPaise": handling, "mandiValuePaise": mandi_value,
            "commissionPaise": commission, "acceptedKg": accepted}


async def settle_shipment(ship: Shipment, accepted: dict[str, int], *, actor=None, actor_role=None,
                          reason: str = "delivery accepted", session=None) -> Payment | None:
    case = await RescueCase.get(ship.caseId, session=session)
    fpo = await Fpo.get(case.fpoId, session=session) if case.fpoId else None
    plan = await RescuePlan.get(ship.planId, session=session)
    baseline = (plan.baseline / plan.inputsSnapshot["lot"]["qtyKg"]) if plan and plan.inputsSnapshot["lot"].get("qtyKg") else 0
    bp = fpo.settings.commissionBpOnUplift if fpo else 0
    a = amounts(ship, accepted, baseline, bp)

    prior = await LedgerJournal.find({"shipmentId": ship.id, "kind": "sale_settlement"}, session=session).sort(
        "-postedAt").to_list()
    version = len(prior) + 1
    if prior:
        latest = prior[0]
        reversed_ = await LedgerJournal.find_one({"reversalOf": latest.id}, session=session)
        if reversed_ is None:
            await ledger.reverse(latest.id, f"re-settled: {reason}", actor=actor, actor_role=actor_role, session=session)
    transporter = str(ship.transporterId) if ship.transporterId else "unassigned"
    lines = ledger.settlement_lines(buyer_id=ship.buyerId, farmer_id=case.farmerId, transporter=transporter,
                                    gross=a["grossPaise"], transport=a["transportPaise"], commission=a["commissionPaise"])
    j, _ = await ledger.post("sale_settlement", f"settlement:{ship.id}:v{version}", lines,
                             f"{case.caseNo}: {sum(accepted.values())} kg accepted ({reason})"[:300],
                             fpo_id=case.fpoId, case_id=case.id, shipment_id=ship.id, actor=actor, actor_role=actor_role,
                             is_demo=ship.isDemo, session=session)

    terms = fpo.settings.defaultPaymentTermsDays if fpo else 2
    link = await OrgBuyerLink.find_one({"fpoId": case.fpoId, "buyerId": ship.buyerId}, session=session)
    offer = await BuyerOffer.get(ship.offerId, session=session) if ship.offerId else None
    if offer and offer.paymentTermsDays is not None:
        terms = offer.paymentTermsDays
    elif link and link.creditTermsDays is not None:
        terms = link.creditTermsDays

    pay = await Payment.find_one(Payment.shipmentId == ship.id, session=session)
    if a["grossPaise"] == 0 and pay is None:
        return None
    now = utcnow()
    if pay is None:
        pay = Payment(shipmentId=ship.id, farmerId=case.farmerId, buyerId=ship.buyerId, fpoId=case.fpoId, caseId=case.id,
                      amount=ledger.rupees(a["grossPaise"]), amountPaise=a["grossPaise"], dueAt=now + timedelta(days=terms),
                      settlementJournalId=j.id, isDemo=ship.isDemo)
        await pay.insert(session=session)
    else:
        # A changed amount after money already arrived: more owed → pending again; overpaid → disputed (refund).
        status = pay.status
        if pay.receivedPaise and pay.receivedPaise != a["grossPaise"]:
            status = "pending" if a["grossPaise"] > pay.receivedPaise else "disputed"
        elif pay.receivedPaise and pay.receivedPaise == a["grossPaise"]:
            status = "paid"
        await Payment.get_pymongo_collection().update_one(
            {"_id": pay.id}, {"$set": {"amount": ledger.rupees(a["grossPaise"]), "amountPaise": a["grossPaise"],
                                       "settlementJournalId": j.id, "status": status, "updatedAt": now}}, session=session)
        pay = await Payment.get(pay.id, session=session)
    return pay

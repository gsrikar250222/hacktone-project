"""Read models over the ledger (actual money) and accepted plans (estimates), shared by the farmer profit
calculator, the FPO financial dashboard and performance analytics.

Actual figures come only from ledger journals (sale settlements net of their reversals) and confirmed
payments. Estimates come only from accepted plans whose loads are not settled yet, and are always labelled
as estimates. Nothing here writes.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any

from ..models import Dispute, LedgerJournal, Payment, RescuePlan, Shipment

OPEN_LOAD = ("assigned", "picked_up", "delivered", "disputed")


def _sign_sum(lines, account: str, credit_positive: bool) -> int:
    total = 0
    for ln in lines:
        if ln.account == account:
            total += (ln.creditPaise - ln.debitPaise) if credit_positive else (ln.debitPaise - ln.creditPaise)
    return total


async def settlements(match: dict[str, Any]) -> dict:
    """Effective sale settlements (each settlement plus any reversal of it) for journals matching `match`
    (e.g. {"caseId": {"$in": [...]}} or {"fpoId": id}). Returns per-shipment and total paise."""
    sales = await LedgerJournal.find({**match, "kind": "sale_settlement"}).to_list()
    ids = [j.id for j in sales]
    revs = await LedgerJournal.find({"kind": "reversal", "reversalOf": {"$in": ids}}).to_list() if ids else []
    per: dict[str, dict] = defaultdict(lambda: {"grossPaise": 0, "transportPaise": 0, "commissionPaise": 0,
                                                "farmerNetPaise": 0, "caseId": None, "postedAt": None})
    for j in [*sales, *revs]:
        key = str(j.shipmentId)
        row = per[key]
        row["caseId"] = str(j.caseId) if j.caseId else row["caseId"]
        row["grossPaise"] += _sign_sum(j.lines, "buyer_receivable", credit_positive=False)
        row["transportPaise"] += _sign_sum(j.lines, "transporter_payable", credit_positive=True)
        row["commissionPaise"] += _sign_sum(j.lines, "platform_commission", credit_positive=True)
        row["farmerNetPaise"] += _sign_sum(j.lines, "farmer_payable", credit_positive=True)
        if j.kind == "sale_settlement" and (row["postedAt"] is None or j.postedAt > row["postedAt"]):
            row["postedAt"] = j.postedAt
    totals = {k: sum(r[k] for r in per.values()) for k in ("grossPaise", "transportPaise", "commissionPaise",
                                                           "farmerNetPaise")}
    return {"byShipment": dict(per), "totals": totals, "journals": len(sales) + len(revs)}


async def accepted_kg(shipment_ids: list) -> dict[str, int]:
    """kg the buyer accepted per shipment: the FPO's dispute decision when there was one, otherwise the
    buyer's received weight at handover."""
    out: dict[str, int] = {}
    if not shipment_ids:
        return out
    decided = {str(d.shipmentId): d for d in await Dispute.find({"shipmentId": {"$in": shipment_ids},
                                                                  "status": "decided"}).to_list()}
    for s in await Shipment.find({"_id": {"$in": shipment_ids}}).to_list():
        d = decided.get(str(s.id))
        if d and d.decision and d.decision.get("acceptedKg"):
            out[str(s.id)] = int(sum(d.decision["acceptedKg"].values()))
        elif s.handover and s.handover.get("buyerReceivedKg"):
            out[str(s.id)] = int(sum(s.handover["buyerReceivedKg"].values()))
        else:
            out[str(s.id)] = 0
    return out


async def received(match: dict[str, Any]) -> dict:
    """Money the farmer (or FPO with evidence) confirmed received, and what is still owed on settled loads."""
    rec = owed = 0
    overdue: list[Payment] = []
    from ..models import utcnow
    now = utcnow()
    pays = await Payment.find(match).to_list()
    for p in pays:
        rec += p.receivedPaise
        if p.settlementJournalId is not None:
            owed += max(p.amountPaise - p.receivedPaise, 0)
            if p.status in ("pending", "claimed") and p.dueAt and p.dueAt < now:
                overdue.append(p)
    return {"receivedPaise": rec, "outstandingPaise": owed, "overdue": overdue, "payments": pays}


async def pipeline_estimate(case_ids: list) -> dict:
    """Estimate (not money): accepted-plan value of loads that are booked but not settled yet."""
    if not case_ids:
        return {"estimatedNetPaise": 0, "estimatedKg": 0, "loads": 0}
    settled = {str(j.shipmentId) for j in await LedgerJournal.find({"caseId": {"$in": case_ids},
                                                                     "kind": "sale_settlement"}).to_list()}
    ships = await Shipment.find({"caseId": {"$in": case_ids}, "status": {"$in": list(OPEN_LOAD)}}).to_list()
    net = kg = n = 0
    for s in ships:
        if str(s.id) in settled:
            continue
        gross = sum(i.grossPaise if i.grossPaise is not None else round(i.gross * 100) for i in s.items)
        transport = (s.transportCostPaise if s.transportCostPaise is not None else
                     sum(i.transportPaise if i.transportPaise is not None else round(i.transport * 100) for i in s.items))
        handling = sum(i.handlingPaise if i.handlingPaise is not None else round(i.handling * 100) for i in s.items)
        net += gross - transport - handling
        kg += int(round(s.kg))
        n += 1
    return {"estimatedNetPaise": net, "estimatedKg": kg, "loads": n}


async def accepted_plan_for(case_id) -> RescuePlan | None:
    return await RescuePlan.find_one({"caseId": case_id, "status": "accepted"}, sort=[("version", -1)])

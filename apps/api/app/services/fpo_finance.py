"""FPO financial dashboard: the FPO's money, read from the ledger (actual) with accepted-but-unsettled loads
shown separately (estimate). Everything is integer paise; every total can be traced to journals or payments."""
from __future__ import annotations

from collections import defaultdict
from datetime import UTC, date, datetime, time

from ..models import Buyer, LedgerJournal, Payment, RescueCase, RescuePlan, Shipment, utcnow
from . import ledger, money_view

AGING = (("not_due", None, 0), ("1_7", 1, 7), ("8_30", 8, 30), ("over_30", 31, None))


def _bucket(days_overdue: int) -> str:
    for name, lo, hi in AGING:
        if lo is None and days_overdue <= 0:
            return name
        if lo is not None and days_overdue >= lo and (hi is None or days_overdue <= hi):
            return name
    return "not_due"


def _rng(start: str | None, end: str | None) -> dict:
    out = {}
    if start:
        out["$gte"] = datetime.combine(date.fromisoformat(start), time.min, UTC)
    if end:
        out["$lte"] = datetime.combine(date.fromisoformat(end), time.max, UTC)
    return out


async def summary(fpo_id, start: str | None = None, end: str | None = None) -> dict:
    match: dict = {"fpoId": fpo_id}
    rng = _rng(start, end)
    if rng:
        match["postedAt"] = rng
    sett = await money_view.settlements(match)
    kg = await money_view.accepted_kg(await _ids(sett["byShipment"]))

    # receipts and truck payments posted in the period (ledger)
    received = transport_paid = 0
    monthly: dict[str, dict] = defaultdict(lambda: {"grossPaise": 0, "farmerNetPaise": 0, "receivedPaise": 0})
    async for j in LedgerJournal.find({**match, "kind": {"$in": ["payment_received", "transport_paid", "reversal"]}}):
        m = j.postedAt.strftime("%Y-%m")
        if j.kind == "payment_received":
            amt = sum(ln.debitPaise for ln in j.lines if ln.account == "farmer_payable")
            received += amt
            monthly[m]["receivedPaise"] += amt
        elif j.kind == "transport_paid":
            transport_paid += sum(ln.debitPaise for ln in j.lines if ln.account == "transporter_payable")
        elif j.kind == "reversal":
            orig = await LedgerJournal.get(j.reversalOf) if j.reversalOf else None
            if orig and orig.kind == "payment_received":
                amt = sum(ln.creditPaise for ln in j.lines if ln.account == "farmer_payable")
                received -= amt
                monthly[m]["receivedPaise"] -= amt

    ships = {str(s.id): s for s in await Shipment.find({"_id": {"$in": await _ids(sett["byShipment"])}}).to_list()}
    cases = {c.id: c for c in await RescueCase.find({"_id": {"$in": list({s.caseId for s in ships.values()})}}).to_list()}
    plans = {p.id: p for p in await RescuePlan.find({"_id": {"$in": list({s.planId for s in ships.values()})}}).to_list()}
    by_crop: dict[str, dict] = defaultdict(lambda: {"grossPaise": 0, "farmerNetPaise": 0, "kg": 0})
    by_buyer: dict[str, dict] = defaultdict(lambda: {"grossPaise": 0, "kg": 0, "outstandingPaise": 0, "loads": 0,
                                                     "paidDays": []})
    uplift = mandi_value = 0
    for sid, row in sett["byShipment"].items():
        s = ships.get(sid)
        if s is None:
            continue
        c = cases.get(s.caseId)
        crop = c.crop if c else "?"
        k = kg.get(sid, 0)
        by_crop[crop]["grossPaise"] += row["grossPaise"]
        by_crop[crop]["farmerNetPaise"] += row["farmerNetPaise"]
        by_crop[crop]["kg"] += k
        b = by_buyer[str(s.buyerId)]
        b["grossPaise"] += row["grossPaise"]
        b["kg"] += k
        b["loads"] += 1
        p = plans.get(s.planId)
        lot_kg = (p.inputsSnapshot.get("lot") or {}).get("qtyKg") if p else None
        if p and lot_kg:
            mv = ledger.to_paise(p.baseline / lot_kg) * k
            mandi_value += mv
            uplift += row["farmerNetPaise"] - mv
        if row["postedAt"]:
            mm = row["postedAt"].strftime("%Y-%m")
            monthly[mm]["grossPaise"] += row["grossPaise"]
            monthly[mm]["farmerNetPaise"] += row["farmerNetPaise"]

    # receivables as of now (payments are current state, not period-bound)
    now = utcnow()
    aging = {name: {"count": 0, "amountPaise": 0} for name, _, _ in AGING}
    overdue_rows = []
    outstanding = 0
    async for p in Payment.find({"fpoId": fpo_id, "settlementJournalId": {"$ne": None}}):
        due = max(p.amountPaise - p.receivedPaise, 0)
        if p.paidAt and p.createdAt:
            by_buyer[str(p.buyerId)]["paidDays"].append((p.paidAt - p.createdAt).total_seconds() / 86400)
        if due <= 0 or p.status == "paid":
            continue
        outstanding += due
        by_buyer[str(p.buyerId)]["outstandingPaise"] += due
        days = (now - p.dueAt).days if p.dueAt else 0
        name = _bucket(days if p.dueAt and p.dueAt < now else 0)
        aging[name]["count"] += 1
        aging[name]["amountPaise"] += due
        if name != "not_due":
            overdue_rows.append({"paymentId": str(p.id), "buyerId": str(p.buyerId), "amountPaise": due,
                                 "daysOverdue": days, "status": p.status, "dueAt": p.dueAt.isoformat()})
    names = {str(b.id): b.businessName for b in await Buyer.find(
        {"_id": {"$in": [_oid(x) for x in by_buyer] + [_oid(r["buyerId"]) for r in overdue_rows]}}).to_list()}
    for r in overdue_rows:
        r["buyerName"] = names.get(r["buyerId"])
    buyers = []
    for bid, b in by_buyer.items():
        pd = b.pop("paidDays")
        buyers.append({"buyerId": bid, "buyerName": names.get(bid), **b,
                       "avgDaysToPay": round(sum(pd) / len(pd), 1) if pd else None})
    buyers.sort(key=lambda x: (-x["outstandingPaise"], -x["grossPaise"]))

    open_cases = [c.id for c in await RescueCase.find({"fpoId": fpo_id, "status": {"$in": ["accepted", "in_transit",
                                                                                            "rescued"]}}).to_list()]
    est = await money_view.pipeline_estimate(open_cases)
    recon = await ledger.reconcile(fpo_id)
    t = sett["totals"]
    total_kg = sum(kg.values())
    return {
        "period": {"from": start, "to": end},
        "actual": {
            "label": "Actual: settled sales and confirmed receipts in the ledger",
            "salesGrossPaise": t["grossPaise"], "farmerNetPaise": t["farmerNetPaise"],
            "transportPaise": t["transportPaise"], "commissionPaise": t["commissionPaise"],
            "receivedPaise": received, "transportPaidPaise": transport_paid, "kgSold": total_kg,
            "avgPricePerKgPaise": round(t["grossPaise"] / total_kg) if total_kg else None,
            "farmerExtraVsMandiPaise": uplift, "mandiValuePaise": mandi_value,
            "settledLoads": len(sett["byShipment"]),
        },
        "receivables": {"outstandingPaise": outstanding, "aging": aging,
                        "overdue": sorted(overdue_rows, key=lambda r: -r["amountPaise"])[:10]},
        "estimate": {"label": "Estimate: accepted loads not settled yet (plan values, not money)",
                     "netPaise": est["estimatedNetPaise"], "kg": est["estimatedKg"], "loads": est["loads"]},
        "byCrop": sorted(({"crop": k, **v} for k, v in by_crop.items()), key=lambda x: -x["grossPaise"]),
        "byBuyer": buyers[:20],
        "monthly": [{"month": k, **v} for k, v in sorted(monthly.items())],
        "reconciliation": {"ok": recon["ok"], "trialBalanceZero": recon["trialBalanceZero"],
                           "paymentMismatches": len(recon["paymentMismatches"]),
                           "unbalancedJournals": len(recon["unbalancedJournals"]), "journals": recon["journals"]},
        "generatedAt": now.isoformat(),
    }


def _oid(x):
    from beanie import PydanticObjectId
    return PydanticObjectId(x)


async def _ids(by_shipment: dict) -> list:
    return [_oid(s) for s in by_shipment if s and s != "None"]

"""Fraud and anomaly detection: deterministic rules and robust statistics over stored records.

Each rule returns findings with a 0-100 score, the numbers that triggered it and a plain explanation.
Findings are stored as AnomalyFlag documents for FPO staff to review. **No rule and no flag ever changes a
plan, a status, a reliability figure, an exclusion or money.** Acting on a flag is a separate human step.

Rules
  offer_price_outlier         an open offer's price for a grade is far from what other buyers offer for the same
                              crop and grade: modified z-score 0.6745·(x − median)/MAD beyond ±3.5 (Iglewicz &
                              Hoaglin), needs ≥ 5 peer prices. High prices can be bait; low prices can be errors.
  quantity_overstated         a farmer's reported kg exceeded the FPO-weighed kg by > 25 % on ≥ 2 lots in 90 days
  buyer_short_receipts        a buyer recorded less than was weighed at pickup, beyond the FPO's weight tolerance,
                              on ≥ 3 loads, or on ≥ 40 % of ≥ 3 loads, in 90 days
  payment_claim_disputed      a buyer said it paid but the farmer reported nothing arrived, ≥ 2 times
  buyer_cancels_after_confirm a buyer cancelled loads it had confirmed, ≥ 2 times in 30 days
  listing_burst               a farmer reported > 3 lots within 24 hours
  duplicate_listing           two open lots of one farmer, same crop, kg within 5 %, reported within 48 hours
  ledger_mismatch             the FPO's ledger does not reconcile (unbalanced journal or payment mismatch)
"""
from __future__ import annotations

from collections import defaultdict
from datetime import timedelta
from statistics import median

from ..models import (
    AnomalyFlag,
    Buyer,
    BuyerOffer,
    Farmer,
    Fpo,
    OrgBuyerLink,
    Payment,
    RescueCase,
    Shipment,
    User,
    utcnow,
)
from . import ledger

MAD_Z = 3.5
MIN_PEERS = 5
OPEN_CASE = ("searching", "plan_ready", "no_feasible_plan", "accepted")


def modified_z(x: float, values: list[float]) -> float | None:
    """Robust z-score. None when there are too few peers or they do not vary."""
    if len(values) < MIN_PEERS:
        return None
    med = median(values)
    mad = median([abs(v - med) for v in values])
    if mad == 0:
        return None if x == med else (float("inf") if x > med else float("-inf"))
    return 0.6745 * (x - med) / mad


def severity(score: int) -> str:
    return "high" if score >= 70 else "medium" if score >= 40 else "low"


def finding(rule, subject_type, subject_id, label, score, title, explanation, evidence) -> dict:
    score = int(max(0, min(100, round(score))))
    return {"rule": rule, "subjectType": subject_type, "subjectId": str(subject_id), "subjectLabel": label,
            "score": score, "severity": severity(score), "title": title, "explanation": explanation,
            "evidence": evidence}


def price_outliers(offers: list[dict], peers: dict[tuple[str, str], list[dict]]) -> list[dict]:
    """offers: [{id, buyerId, buyerName, crop, prices:{g:p}}]; peers: (crop, grade) → [{offerId, price}]."""
    out = []
    for o in offers:
        for g, p in (o["prices"] or {}).items():
            if p is None:
                continue
            others = [x["price"] for x in peers.get((o["crop"], g), []) if x["offerId"] != o["id"]]
            z = modified_z(p, others)
            if z is None or abs(z) <= MAD_Z:
                continue
            med = median(others)
            hi = z > 0
            sc = 100 if z in (float("inf"), float("-inf")) else 40 + (abs(z) - MAD_Z) * 10
            out.append(finding(
                "offer_price_outlier", "offer", o["id"], f"{o['buyerName']} · {o['crop']} grade {g}", sc,
                f"{o['crop']} grade {g} offer at ₹{p:g}/kg is far {'above' if hi else 'below'} other buyers",
                f"Other buyers' median is ₹{med:g}/kg over {len(others)} offers (robust z = "
                f"{'∞' if abs(z) == float('inf') else round(z, 1)}). "
                + ("A price far above the market can be bait to win loads." if hi else
                   "A price far below the market may be a typing error or an unfair offer."),
                {"price": p, "medianPeer": med, "peers": len(others), "z": None if abs(z) == float("inf") else round(z, 2),
                 "grade": g, "buyerId": o["buyerId"]}))
    return out


async def scan(fpo_id) -> dict:
    now = utcnow()
    fpo = await Fpo.get(fpo_id)
    settings = fpo.settings if fpo else None
    found: list[dict] = []

    # 1. offer price outliers among buyers this FPO verified, compared with all open offers of the crop
    verified = [lk.buyerId for lk in await OrgBuyerLink.find(OrgBuyerLink.fpoId == fpo_id,
                                                              OrgBuyerLink.status == "verified").to_list()]
    names = {b.id: b.businessName for b in await Buyer.find({"_id": {"$in": verified}}).to_list()}
    recent = await BuyerOffer.find({"validUntil": {"$gte": now - timedelta(days=30)},
                                    "status": {"$in": ["open", "closed", "expired"]}}).to_list()
    peers: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for o in recent:
        for g, p in o.pricesPerKg.model_dump().items():
            if p is not None:
                peers[(o.crop, g)].append({"offerId": str(o.id), "price": p})
    mine = [{"id": str(o.id), "buyerId": str(o.buyerId), "buyerName": names.get(o.buyerId, "Buyer"), "crop": o.crop,
             "prices": o.pricesPerKg.model_dump()} for o in recent
            if o.status == "open" and o.validUntil > now and o.buyerId in names]
    found += price_outliers(mine, peers)

    # farmers of this FPO and their lots
    farmers = {f.id: f for f in await Farmer.find(Farmer.fpoId == fpo_id).to_list()}
    fnames = {u.id: u.name for u in await User.find({"_id": {"$in": [f.userId for f in farmers.values()]}}).to_list()}
    label = lambda f: f"{fnames.get(f.userId) or 'Farmer'} · {f.village}"  # noqa: E731
    cases = await RescueCase.find({"fpoId": fpo_id, "createdAt": {"$gte": now - timedelta(days=90)}}).to_list()
    by_farmer: dict = defaultdict(list)
    for c in cases:
        by_farmer[c.farmerId].append(c)

    for fid, cs in by_farmer.items():
        f = farmers.get(fid)
        if f is None:
            continue
        # 2. quantity overstated (repeated)
        over = [c for c in cs if c.qtyWeighedKg is not None and c.qtyKg > 0 and (c.qtyKg - c.qtyWeighedKg) / c.qtyKg > 0.25]
        if len(over) >= 2:
            gaps = [round((c.qtyKg - c.qtyWeighedKg) / c.qtyKg * 100, 1) for c in over]
            found.append(finding(
                "quantity_overstated", "farmer", fid, label(f), 35 + 15 * len(over),
                f"Reported kg was over 25 % above the weighed kg on {len(over)} lots",
                "Weighing at pickup found much less than reported, more than once. Could be guesswork rather than "
                "fraud: check the farmer's scale or help them estimate.",
                {"lots": [{"caseNo": c.caseNo, "reportedKg": c.qtyKg, "weighedKg": c.qtyWeighedKg} for c in over],
                 "gapsPct": gaps}))
        # 6. listing burst
        times = sorted(c.createdAt for c in cs)
        burst = max((sum(1 for t in times if t0 <= t < t0 + timedelta(hours=24)) for t0 in times), default=0)
        if burst > 3:
            found.append(finding(
                "listing_burst", "farmer", fid, label(f), 30 + 10 * (burst - 3),
                f"{burst} lots reported within 24 hours",
                "Unusual for one farm. May be genuine (several fields) or repeated listings of the same produce.",
                {"lotsIn24h": burst}))
        # 7. duplicate open listings
        open_cs = sorted((c for c in cs if c.status in OPEN_CASE), key=lambda c: c.createdAt)
        for i, a in enumerate(open_cs):
            for b in open_cs[i + 1:]:
                if a.crop == b.crop and abs(a.qtyKg - b.qtyKg) <= 0.05 * max(a.qtyKg, b.qtyKg) and \
                        (b.createdAt - a.createdAt) <= timedelta(hours=48):
                    found.append(finding(
                        "duplicate_listing", "case", b.id, f"{b.caseNo} and {a.caseNo}", 55,
                        f"{b.caseNo} looks like a repeat of {a.caseNo}",
                        "Same farmer, same crop, almost the same kg, both open. Check it is not the same produce "
                        "listed twice (which could sell it twice).",
                        {"caseNos": [a.caseNo, b.caseNo], "kg": [a.qtyKg, b.qtyKg], "crop": a.crop}))

    # buyers' behaviour on this FPO's loads
    ship_cases = [c.id for c in await RescueCase.find({"fpoId": fpo_id}).to_list()]
    ships = await Shipment.find({"caseId": {"$in": ship_cases}, "updatedAt": {"$gte": now - timedelta(days=90)}}).to_list()
    by_buyer: dict = defaultdict(list)
    for s in ships:
        by_buyer[s.buyerId].append(s)
    bnames = {b.id: b.businessName for b in await Buyer.find({"_id": {"$in": list(by_buyer)}}).to_list()}
    tol_bp = settings.weightToleranceBp if settings else 200
    for bid, ss in by_buyer.items():
        # 3. short receipts
        received = [s for s in ss if s.pickupWeighed and s.handover and s.handover.get("buyerReceivedKg")]
        short = []
        for s in received:
            loaded = sum(s.pickupWeighed.values())
            got = sum(s.handover["buyerReceivedKg"].values())
            if loaded and loaded - got > max(1, loaded * tol_bp // 10_000):
                short.append({"shipmentId": str(s.id), "loadedKg": loaded, "receivedKg": got,
                              "shortPct": round((loaded - got) / loaded * 100, 1)})
        if len(received) >= 3 and (len(short) >= 3 or len(short) / len(received) >= 0.4):
            found.append(finding(
                "buyer_short_receipts", "buyer", bid, bnames.get(bid), 30 + 60 * len(short) / len(received),
                f"Recorded less than was loaded on {len(short)} of {len(received)} loads",
                f"Each time more than the FPO's {tol_bp / 100:g} % weight tolerance went missing between pickup "
                "weighing and the buyer's receipt. Check the buyer's scale and transit losses.",
                {"loads": len(received), "short": short[:10]}))
        # 5. cancellations after confirming
        cancels = [s for s in ss if s.status == "cancelled" and (s.cancelReason or "").startswith("buyer:")
                   and s.buyerConfirmedAt and s.updatedAt >= now - timedelta(days=30)]
        if len(cancels) >= 2:
            found.append(finding(
                "buyer_cancels_after_confirm", "buyer", bid, bnames.get(bid), 30 + 15 * len(cancels),
                f"Cancelled {len(cancels)} confirmed loads in 30 days",
                "Confirmed loads were cancelled later, leaving farmers to re-plan. DARE's own exclusion rule is "
                "unchanged by this flag.",
                {"cancelled": [{"shipmentId": str(s.id), "reason": s.cancelReason} for s in cancels]}))

    # 4. payment claims the farmer disputed
    disputed: dict = defaultdict(list)
    async for p in Payment.find({"fpoId": fpo_id, "status": "disputed", "reference": {"$ne": None}}):
        disputed[p.buyerId].append(p)
    pnames = {b.id: b.businessName for b in await Buyer.find({"_id": {"$in": list(disputed)}}).to_list()}
    for bid, ps in disputed.items():
        if len(ps) >= 2:
            found.append(finding(
                "payment_claim_disputed", "buyer", bid, pnames.get(bid), 50 + 15 * len(ps),
                f"Said it paid, farmer saw nothing, {len(ps)} times",
                "The buyer marked these payments as paid with a reference, and the farmers reported no money. "
                "Ask the buyer for bank proof.",
                {"payments": [{"paymentId": str(p.id), "amountPaise": p.amountPaise, "reference": p.reference}
                              for p in ps]}))

    # 8. ledger does not reconcile
    recon = await ledger.reconcile(fpo_id)
    if not recon["ok"]:
        n = len(recon["unbalancedJournals"]) + len(recon["paymentMismatches"])
        found.append(finding(
            "ledger_mismatch", "ledger", fpo_id, "FPO ledger", 90,
            "Ledger does not reconcile",
            "A journal is unbalanced or a payment's status disagrees with the ledger. Fix before paying anyone.",
            {"unbalancedJournals": recon["unbalancedJournals"][:10], "paymentMismatches": recon["paymentMismatches"][:10],
             "issues": n}))

    return await _store(fpo_id, found, now)


async def _store(fpo_id, found: list[dict], now) -> dict:
    keys = set()
    created = updated = 0
    coll = AnomalyFlag.get_pymongo_collection()
    for f in found:
        key = f"{f['rule']}:{f['subjectId']}"
        keys.add(key)
        res = await coll.update_one(
            {"fpoId": fpo_id, "key": key},
            {"$set": {**f, "active": True, "lastSeenAt": now, "updatedAt": now},
             "$setOnInsert": {"fpoId": fpo_id, "key": key, "firstSeenAt": now, "createdAt": now, "status": "open",
                              "isDemo": False}},
            upsert=True)
        created += 1 if res.upserted_id else 0
        updated += 0 if res.upserted_id else 1
    gone = await coll.update_many({"fpoId": fpo_id, "active": True, "key": {"$nin": list(keys)}},
                                  {"$set": {"active": False, "updatedAt": now}})
    return {"found": len(found), "created": created, "updated": updated, "noLongerSeen": gone.modified_count,
            "scannedAt": now.isoformat()}

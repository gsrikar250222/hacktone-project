"""Buyer reliability score: an explainable track record, computed from shipments, disputes and payments.

score = 100 × (0.40 × kept-commitment rate + 0.35 × on-time payment rate + 0.25 × dispute-free delivery rate)

* kept-commitment rate: loads the buyer did not cancel and did not let lapse, out of all loads assigned
* on-time payment rate: payments confirmed received on or before the due date, out of payments that are due
  (still-open payments that are past due count as late)
* dispute-free delivery rate: delivered loads the buyer did not dispute, out of delivered loads

Below MIN_LOADS assigned loads the buyer is "new" and gets no score. The score is shown to people; it never
changes the planner's reliability haircut on its own (each FPO decides that in its buyer settings).
"""
from __future__ import annotations

from datetime import timedelta

from beanie import PydanticObjectId
from pydantic import BaseModel

from ..models import Dispute, Payment, Shipment, utcnow

WINDOW_DAYS = 180
MIN_LOADS = 3
DELIVERED = {"delivered", "disputed"}


class Reliability(BaseModel):
    buyerId: str
    windowDays: int = WINDOW_DAYS
    score: int | None  # 0–100, None for a new buyer
    band: str          # new | strong | fair | weak
    loadsAssigned: int
    loadsCancelled: int
    loadsLapsed: int
    loadsDelivered: int
    loadsDisputed: int
    paymentsDue: int
    paymentsOnTime: int
    paymentsLate: int
    avgDaysToPay: float | None
    explain: list[str]


def _rate(good: int, total: int) -> float:
    return good / total if total else 1.0


async def buyer_reliability(buyer_id: PydanticObjectId) -> Reliability:
    now = utcnow()
    since = now - timedelta(days=WINDOW_DAYS)
    ships = await Shipment.find({"buyerId": buyer_id, "createdAt": {"$gte": since}}).to_list()
    assigned = len(ships)
    cancelled = sum(s.status == "cancelled" for s in ships)
    lapsed = sum(s.status == "lapsed" for s in ships)
    delivered_ids = [s.id for s in ships if s.status in DELIVERED]
    disputed = await Dispute.find({"shipmentId": {"$in": delivered_ids}, "raisedByRole": "buyer"}).count() \
        if delivered_ids else 0
    pays = await Payment.find({"buyerId": buyer_id, "createdAt": {"$gte": since}}).to_list()
    due = [p for p in pays if p.status == "paid" or (p.dueAt and p.dueAt <= now)]
    on_time = [p for p in due if p.status == "paid" and p.paidAt and (p.dueAt is None or p.paidAt <= p.dueAt)]
    paid = [p for p in pays if p.status == "paid" and p.paidAt]
    avg_days = round(sum((p.paidAt - p.createdAt).total_seconds() for p in paid) / 86400 / len(paid), 1) if paid else None

    kept = _rate(assigned - cancelled - lapsed, assigned)
    pay_rate = _rate(len(on_time), len(due))
    clean = _rate(len(delivered_ids) - disputed, len(delivered_ids))
    explain = [f"{assigned - cancelled - lapsed} of {assigned} loads kept (not cancelled or lapsed)",
               f"{len(on_time)} of {len(due)} due payments confirmed on time",
               f"{len(delivered_ids) - disputed} of {len(delivered_ids)} deliveries accepted without a buyer dispute"]
    if assigned < MIN_LOADS:
        score, band = None, "new"
        explain.insert(0, f"New buyer: fewer than {MIN_LOADS} loads in the last {WINDOW_DAYS} days")
    else:
        score = round(100 * (0.40 * kept + 0.35 * pay_rate + 0.25 * clean))
        band = "strong" if score >= 85 else "fair" if score >= 65 else "weak"
    return Reliability(buyerId=str(buyer_id), score=score, band=band, loadsAssigned=assigned, loadsCancelled=cancelled,
                       loadsLapsed=lapsed, loadsDelivered=len(delivered_ids), loadsDisputed=disputed,
                       paymentsDue=len(due), paymentsOnTime=len(on_time), paymentsLate=len(due) - len(on_time),
                       avgDaysToPay=avg_days, explain=explain)
